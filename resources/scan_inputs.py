"""Step 1: read the case and the material, and write down what can be extracted.

    python3 scan_inputs.py --input /input --work /app/work

This step never decides the figure.  It produces the candidate list a human (or
the next step) can argue with: which equipment tags appear, which steps are
numbered in the text, which unit operations are named, which quantities carry a
unit, and where the material says "loop", "in parallel" or "waste".  Everything
lands in ``work/CANDIDATES.json`` and ``work/TASK_PLAN.md`` so the extraction is
reviewable before a single line is drawn.
"""

import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if __package__ in (None, ""):
    import types
    pkg = types.ModuleType("setuplib")
    pkg.__path__ = [os.path.join(HERE, "setuplib")]
    sys.modules["setuplib"] = pkg

from setuplib import parts  # noqa: E402

TEXT_EXT = {".md", ".markdown", ".txt", ".tex", ".csv", ".tsv", ".json", ".yaml", ".yml", ".rst"}
# task.md is NOT skipped: the execution contract ships the case as /input/case.json
# plus task.md, so the task book is often the only place the material exists.
SKIP = {"case.json", "config.json"}

STEP_PATTERNS = (
    re.compile(r"[（(]\s*(\d{1,2})\s*[)）]"),
    re.compile(r"^\s*(\d{1,2})\s*[.、]\s+", re.M),
    re.compile(r"第\s*(\d{1,2})\s*步"),
)


def read_material(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in TEXT_EXT:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(), "text"
    if ext == ".pdf":
        for tool in ("pdftotext",):
            try:
                import subprocess
                out = subprocess.run([tool, "-layout", path, "-"], capture_output=True, text=True, timeout=120)
                if out.returncode == 0 and out.stdout.strip():
                    return out.stdout, "pdftotext"
            except Exception:  # noqa: BLE001
                continue
        try:
            import pypdf  # noqa: F401
            from pypdf import PdfReader
            reader = PdfReader(path)
            return "\n".join((page.extract_text() or "") for page in reader.pages), "pypdf"
        except Exception:  # noqa: BLE001
            return "", "unreadable"
    return "", "unsupported"


def scan_text(text):
    flat = re.sub(r"[ \t]+", " ", text)
    tags = sorted(set(parts.TAG_IN_TEXT_RE.findall(text)))
    values = []
    for match in parts.VALUE_RE.finditer(flat):
        begin = max(0, match.start() - 22)
        values.append({"value": float(match.group(1)), "unit": match.group(2),
                       "context": flat[begin:match.end() + 6].strip()})
    steps = []
    for index, pattern in enumerate(STEP_PATTERNS):
        for match in pattern.finditer(flat):
            order = int(match.group(1))
            tail = flat[match.end():match.end() + 46].split("；")[0].split("。")[0]
            label = tail.strip(" ，,、;；")
            if label:
                steps.append({"order": order, "label": label, "pattern": index})
    seen, unique_steps = set(), []
    for step in sorted(steps, key=lambda s: s["order"]):
        if step["order"] in seen:
            continue
        seen.add(step["order"])
        unique_steps.append(step)
    zones = []
    lowered = flat.lower()
    for alias, target in parts.ZONE_ALIASES.items():
        if alias and len(alias) >= 2 and alias in lowered and target not in zones:
            zones.append(parts.ZONE_PRESETS.get(target, {}).get("label", target))
    cues = {
        "loop": [c for c in parts.LOOP_CUES if c in flat],
        "waste": [c for c in parts.WASTE_CUES if c in flat],
        "parallel": [c for c in parts.PARALLEL_CUES if c in flat],
    }
    interfaces = [w for w in ("接口", "接头", "法兰", "卡套", "管路", "管线", "bar", "MPa")
                  if w in flat]
    return {"tags": tags, "values": values, "steps": unique_steps, "zones": zones,
            "cues": cues, "interfaces": interfaces}


def main(argv=None):
    ap = argparse.ArgumentParser(description="scan the case input and material")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--work", default="/app/work")
    args = ap.parse_args(argv)

    os.makedirs(args.work, exist_ok=True)
    case = {}
    case_path = os.path.join(args.input, "case.json")
    if os.path.isfile(case_path):
        try:
            with open(case_path, "r", encoding="utf-8-sig") as handle:
                case = json.load(handle)
        except json.JSONDecodeError as exc:
            case = {"_error": "case.json 不是合法 JSON：%s" % exc}

    texts, sources, unreadable = [], [], []
    for name in sorted(os.listdir(args.input)):
        if name in SKIP:
            continue
        path = os.path.join(args.input, name)
        if not os.path.isfile(path):
            continue
        text, how = read_material(path)
        if text.strip():
            texts.append(text)
            sources.append({"file": name, "reader": how, "chars": len(text)})
        else:
            unreadable.append({"file": name, "reader": how})

    joined = "\n\n".join(texts)
    with open(os.path.join(args.work, "materials.txt"), "w", encoding="utf-8") as handle:
        handle.write(joined)

    scan = scan_text(joined)
    candidates = {
        "case_id": case.get("case_id") or case.get("id"),
        "figure_type_hint": case.get("figure_type") or case.get("kind") or "",
        "sources": sources,
        "unreadable": unreadable,
        "equipment_tags": scan["tags"],
        "quantities": scan["values"],
        "numbered_steps": scan["steps"],
        "unit_operations": scan["zones"],
        "cues": scan["cues"],
        "interface_words": scan["interfaces"],
        "contract_fields": list((case.get("output_contract") or {}).keys())
        if isinstance(case.get("output_contract"), dict) else [],
    }
    with open(os.path.join(args.work, "CANDIDATES.json"), "w", encoding="utf-8") as handle:
        json.dump(candidates, handle, ensure_ascii=False, indent=2)
    with open(os.path.join(args.work, "inputs.json"), "w", encoding="utf-8") as handle:
        json.dump({"inputs": sources, "unreadable": unreadable,
                   "chars": len(joined), "case_id": candidates["case_id"]},
                  handle, ensure_ascii=False, indent=2)

    plan = ["# 作图计划（由材料扫描得到，供人工核对）", ""]
    plan.append("- 案例：`%s`" % (candidates["case_id"] or "未提供"))
    plan.append("- 材料：%d 个文件、%d 字符（%s）"
                % (len(sources), len(joined), "、".join(s["file"] for s in sources) or "无"))
    if unreadable:
        plan.append("- **读不出正文**：%s（这些文件没有参与作图，报告里会写明）"
                    % "、".join(u["file"] for u in unreadable))
    plan.append("")
    plan.append("## 材料里出现的设备位号")
    plan.append("")
    plan.append("、".join("`%s`" % t for t in scan["tags"]) or "（没有位号；同类部件需要用编号区分）")
    plan.append("")
    plan.append("## 编号步骤（编号必须与正文一致）")
    plan.append("")
    for step in scan["steps"][:20]:
        plan.append("%d. %s" % (step["order"], step["label"]))
    if not scan["steps"]:
        plan.append("（材料没有显式编号；若做成流程图，顺序只能标为按段落推定）")
    plan.append("")
    plan.append("## 单元/阶段线索")
    plan.append("")
    plan.append("、".join("`%s`" % z for z in scan["zones"]) or "（没有识别到单元名）")
    plan.append("")
    plan.append("## 必须表达的语义")
    plan.append("")
    plan.append("- 回流/循环线索：%s" % ("、".join(scan["cues"]["loop"]) or "无"))
    plan.append("- 废料/尾气线索：%s" % ("、".join(scan["cues"]["waste"]) or "无"))
    plan.append("- 并行线索：%s" % ("、".join(scan["cues"]["parallel"]) or "无"))
    plan.append("- 接口线索：%s" % ("、".join(scan["interfaces"]) or "无"))
    plan.append("")
    plan.append("## 带单位的数值（图上一旦标出就必须能回到材料）")
    plan.append("")
    for item in scan["values"][:20]:
        plan.append("- %g %s —— %s" % (item["value"], item["unit"], item["context"]))
    plan.append("")
    with open(os.path.join(args.work, "TASK_PLAN.md"), "w", encoding="utf-8") as handle:
        handle.write("\n".join(plan) + "\n")

    print(json.dumps({"materials": len(sources), "chars": len(joined),
                      "tags": len(scan["tags"]), "steps": len(scan["steps"]),
                      "values": len(scan["values"]), "unreadable": len(unreadable)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
