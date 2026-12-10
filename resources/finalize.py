#!/usr/bin/env python3
"""Step 3: bind the official contract to real artifacts and write result.json.

    python3 finalize.py --case /input/case.json --output /app/output --work /app/work

The contract is matched semantically (field name -> actual artifact), never typed
by hand.  A field whose artifact does not exist stays null and is listed in
``unresolved_contract_fields``; the delivered status then degrades to ``partial``
instead of pretending the file was produced.
"""

import argparse
import csv
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from setuplib import __version__  # noqa: E402
from setuplib import parts, spec as spec_mod  # noqa: E402

# Longest keyword wins.  No bare "export"/"source": both appear inside longer
# field names and would bind the wrong artifact.
SLOT_KEYWORDS = (
    ("editable_source", ("editable_source", "editable", "source_file", "vector_source",
                         "figure_source", "svg")),
    ("drawio_source", ("drawio", "mxgraph", "diagrams.net", "draw_io")),
    ("export_pdf", ("pdf", "print_export", "vector_export")),
    ("export_png", ("png", "raster", "preview", "thumbnail", "image")),
    ("spec_json", ("spec", "scenegraph", "graph_json", "normalized")),
    ("node_table", ("node_table", "nodes", "node", "part_table", "component_table",
                    "entity_table", "elements", "部件表", "实体表")),
    ("relation_table", ("relation", "edge", "connection", "pipe_table", "link_table", "关系")),
    ("step_table", ("step_table", "steps", "procedure", "步骤")),
    ("stage_table", ("stage_table", "stages", "phase_table", "阶段")),
    ("legend", ("legend", "key", "图例")),
    ("evidence_map", ("evidence", "source_map", "provenance", "traceab", "citation",
                      "来源", "证据")),
    ("change_log", ("change_log", "change_record", "edits", "revision", "diff",
                    "修改", "变更")),
    ("export_checks", ("qa_report", "check_report", "export_checks", "qa", "checks",
                       "validation", "compliance", "导出检查")),
    ("uncertainty", ("uncertain", "limitation", "risk", "caveat", "不确定")),
    ("report", ("report", "summary", "readme", "说明", "报告")),
    ("status", ("status", "状态")),
    ("figure", ("figure", "diagram", "artifact", "deliverable", "figure_image", "图")),
)


def sha256(path):
    try:
        with open(path, "rb") as handle:
            return hashlib.sha256(handle.read()).hexdigest()
    except Exception:  # noqa: BLE001
        return None


def read_json(path, default=None):
    try:
        if path and os.path.isfile(path):
            with open(path, "r", encoding="utf-8-sig") as handle:
                return json.load(handle)
    except Exception:  # noqa: BLE001
        pass
    return default if default is not None else {}


def collect(outdir, workdir):
    def abspath(name):
        path = os.path.join(outdir, name)
        return os.path.abspath(path) if os.path.isfile(path) else None

    return {
        "svg": abspath("figure.svg"),
        "drawio": abspath("figure.drawio"),
        "pdf": abspath("figure.pdf"),
        "png": abspath("figure.png"),
        "nodes_csv": abspath("NODES.csv"),
        "edges_csv": abspath("EDGES.csv"),
        "steps_csv": abspath("STEPS.csv"),
        "stages_csv": abspath("STAGES.csv"),
        "evidence": abspath("EVIDENCE.md"),
        "report": abspath("REPORT.md"),
        "edits": abspath("EDITS.md"),
        "changelog": abspath("CHANGELOG.md"),
        "checks": abspath(os.path.join(workdir, "checks.json")),
        "spec": abspath(os.path.join(workdir, "spec.normalized.json")),
        "layout": abspath(os.path.join(workdir, "layout.json")),
        "candidates": abspath(os.path.join(workdir, "CANDIDATES.json")),
        "plan": abspath(os.path.join(workdir, "TASK_PLAN.md")),
    }


def build_slots(files, spec, checks_doc, edit_record):
    summary = (checks_doc or {}).get("summary") or {}
    checks = (checks_doc or {}).get("checks") or []
    failed = [c for c in checks if not c["ok"]]
    return {
        "figure": files["svg"] or files["png"] or files["pdf"],
        "editable_source": files["svg"],
        "drawio_source": files["drawio"],
        "export_pdf": files["pdf"],
        "export_png": files["png"],
        "spec_json": files["spec"],
        "node_table": files["nodes_csv"],
        "relation_table": files["edges_csv"],
        "step_table": files["steps_csv"] or files["stages_csv"],
        "stage_table": files["stages_csv"],
        "legend": [{"label": row.get("label", ""), "kind": row.get("kind", "")}
                   for row in spec.get("legend", [])],
        "evidence_map": files["evidence"],
        "change_log": change_rows(edit_record, spec),
        "change_log_file": files["edits"] or files["changelog"],
        "export_checks": {"status": summary.get("status"), "total": summary.get("total"),
                          "passed": summary.get("passed"), "blocked": summary.get("blocked"),
                          "blocked_ids": summary.get("blocked_ids", []),
                          "hint_ids": summary.get("hint_ids", []),
                          "file": files["checks"]},
        "uncertainty": _uncertainty(spec, checks_doc, edit_record),
        "report": files["report"],
        "status": None,
    }



def _uncertainty(spec, checks_doc, edit_record):
    """What the figure does *not* claim, stated instead of hidden.

    An empty list looks like "no limitations", which is never true for an
    auto-generated engineering drawing, so the standing caveats below are always
    reported together with anything the checks or the material raised.
    """
    items = [c["detail"] for c in ((checks_doc or {}).get("checks") or [])
             if not c["ok"] and c["level"] == "hint"]
    # spec notes are sometimes {"kind": ..., "text": ...} and sometimes strings.
    # Str()'ing the dict printed repurposed Python into the deliverable's
    # uncertainty list, which reads to a reviewer as a crash, not a caveat.
    for note in (spec.get("notes") or []):
        text = note.get("text") or note.get("note") or "" if isinstance(note, dict) else str(note)
        if text and any(w in text for w in ("未", "推定", "假设", "按单套")):
            items.append(text)
    items += [
        "布局与管线走向由确定性算法生成：交叉与穿框已做几何校验，但不等于现场安装图，施工前需人工复核。",
        "图中数值均按材料原样标注，未做单位换算，也未补材料没给的单位。",
    ]
    if not (edit_record or {}).get("changes"):
        items.append("本次为首版生成，没有人工改图记录；改图请用 edit.py 并保留 EDITS.md。")
    seen, out = set(), []
    for item in items:
        if isinstance(item, dict):
            item = item.get("text") or item.get("note") or ""
            if isinstance(item, str) is False:
                item = ""
        item = str(item or "").strip()
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def match_slot(field):
    low = str(field).lower()
    best, best_len = None, 0
    for slot, keys in SLOT_KEYWORDS:
        for key in keys:
            if key in low and len(key) > best_len:
                best, best_len = slot, len(key)
    return best


def coerce(value, type_hint):
    if value is None or value == [] or value == {} or value == "":
        return value
    kind = (type_hint or "").lower()
    if kind in ("array", "list"):
        return value if isinstance(value, list) else [value]
    if kind in ("object", "dict"):
        return value if isinstance(value, dict) else {"items": value}
    if kind in ("string", "str"):
        return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return value


def is_empty(value):
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    if isinstance(value, (list, dict, tuple)):
        return len(value) == 0
    return False


# --------------------------------------------------------------------------
# tables
# --------------------------------------------------------------------------
def write_tables(outdir, spec):
    with open(os.path.join(outdir, "NODES.csv"), "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["node_id", "label", "kind", "zone", "order", "detail",
                         "source_file", "locator", "quote"])
        for node in spec["nodes"]:
            src = node.get("source") or {}
            writer.writerow([node["id"], node["label"], node["kind"], node.get("zone", ""),
                             node.get("order") or "", node.get("detail", ""),
                             src.get("file") or "", src.get("locator") or "", src.get("quote") or ""])
    with open(os.path.join(outdir, "EDGES.csv"), "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["from", "to", "type", "glyph", "dash", "medium", "evidence",
                         "label", "source_file", "locator", "quote"])
        for edge in spec["links"]:
            src = edge.get("source") or {}
            writer.writerow([edge["from"], edge["to"], edge["type"],
                             parts.link_glyph(edge["type"]), parts.link_dash(edge["type"]),
                             edge.get("medium", ""), edge.get("evidence", ""),
                             edge.get("label") or "", src.get("file") or "",
                             src.get("locator") or "", src.get("quote") or ""])
    if spec["figure_type"] == "route":
        with open(os.path.join(outdir, "STAGES.csv"), "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["stage_id", "label", "order", "goal", "method", "output", "nodes"])
            for zone in spec["zones"]:
                members = [n["label"] for n in spec["nodes"] if n.get("zone") == zone["id"]]
                writer.writerow([zone["id"], zone["label"], zone.get("order", ""),
                                 zone.get("goal", ""), zone.get("method", ""),
                                 zone.get("output", ""), "；".join(members)])
    numbered = [n for n in spec["nodes"] if n.get("order")]
    if numbered:
        with open(os.path.join(outdir, "STEPS.csv"), "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["order", "node_id", "label", "kind", "detail",
                             "locator", "quote"])
            for node in sorted(numbered, key=lambda n: n["order"]):
                src = node.get("source") or {}
                writer.writerow([node["order"], node["id"], node["label"], node["kind"],
                                 node.get("detail", ""), src.get("locator") or "",
                                 src.get("quote") or ""])


def write_evidence(outdir, spec):
    lines = ["# 元素来源对照表", "",
             "每个图面元素对应到来源文件与位置；`quote` 是材料原文，可直接检索。", "",
             "| 元素 | 图中文字 | 来源文件 | 位置 | 原文片段 |", "|---|---|---|---|---|"]
    for node in spec["nodes"]:
        src = node.get("source") or {}
        lines.append("| `node:%s` | %s | %s | %s | %s |"
                     % (node["id"], node["label"], src.get("file") or "—",
                        src.get("locator") or "—", (src.get("quote") or "—")[:70]))
    for edge in spec["links"]:
        src = edge.get("source") or {}
        lines.append("| `edge:%s→%s` | %s | %s | %s | %s |"
                     % (edge["from"], edge["to"], edge.get("label") or edge["type"],
                        src.get("file") or "—", src.get("locator") or "—",
                        (src.get("quote") or "—")[:70]))
    lines.append("")
    missing = [n["id"] for n in spec["nodes"] if not (n.get("source") or {}).get("quote")]
    lines.append("未标注原文片段的元素：%s" % ("、".join(missing) if missing else "无"))
    with open(os.path.join(outdir, "EVIDENCE.md"), "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


# --------------------------------------------------------------------------
# change record
# --------------------------------------------------------------------------
def change_rows(edit_record, spec):
    """What changed, in a form the contract can point at.

    A first version still needs a record: "nothing was edited yet" is a fact the
    reviewer has to be able to read, not a missing field.
    """
    rows = (edit_record or {}).get("changes") or []
    if rows:
        return rows
    return [{"action": "created", "element": "figure",
             "from": None, "to": spec.get("title") or "figure",
             "note": "首版由材料生成，未做人工修改"}]


def write_changelog(outdir, rows):
    lines = ["# 修改记录", "",
             "改一个标注后重跑 `finalize.py`，本表会按 `work/edit_record.json` 追加前后对照。", "",
             "| # | 动作 | 元素 | 原值 | 现值 | 说明 |", "|---|---|---|---|---|---|"]
    for index, row in enumerate(rows, start=1):
        lines.append("| %d | %s | %s | %s | %s | %s |"
                     % (index, row.get("action") or "edit", row.get("element") or "—",
                        row.get("from") if row.get("from") is not None else "—",
                        row.get("to") if row.get("to") is not None else "—",
                        row.get("note") or ""))
    lines.append("")
    with open(os.path.join(outdir, "CHANGELOG.md"), "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


# --------------------------------------------------------------------------
# report
# --------------------------------------------------------------------------
def write_report(outdir, spec, checks_doc, status, reason, context, edit_record):
    summary = (checks_doc or {}).get("summary") or {}
    checks = (checks_doc or {}).get("checks") or []
    lines = ["# 实验装置图 / 流程步骤图 / 技术路线图 交付报告", ""]
    lines.append("- 案例：`%s`" % (context.get("case_id") or "未提供"))
    lines.append("- 图形类型：`%s`（%s）" % (spec["figure_type"], spec.get("figure_label", "")))
    lines.append("- 画布：%s pt，约 %.0f × %.0f mm"
                 % (context.get("canvas_pt") or "-",
                    (context.get("canvas_pt") or [0, 0])[0] / 72.0 * 25.4,
                    (context.get("canvas_pt") or [0, 0])[1] / 72.0 * 25.4))
    lines.append("- 字体：`%s`（字形覆盖 %s）"
                 % (context.get("font", {}).get("family", "unknown"),
                    "已证" if context.get("font", {}).get("verified") else "未验证"))
    lines.append("- 状态：**%s** — %s" % (status, reason))
    lines.append("")
    lines.append("## 1. 图面内容")
    lines.append("")
    stats = spec_mod.stats(spec)
    lines.append("部件/步骤 %d 个、连线 %d 条、单元/阶段 %d 个。"
                 % (stats["nodes"], stats["links"], stats["zones"]))
    lines.append("")
    if stats["kinds"]:
        lines.append("类型分布：" + "、".join("%s %d" % (k, v) for k, v in sorted(stats["kinds"].items())))
        lines.append("")
    if stats["link_types"]:
        lines.append("连线语义：" + "、".join("%s %d" % (k, v) for k, v in sorted(stats["link_types"].items())))
        lines.append("")
    if stats["media"]:
        lines.append("介质：" + "、".join("%s %d" % (k, v) for k, v in sorted(stats["media"].items())))
        lines.append("")
    if spec["zones"]:
        lines.append("单元顺序（按物料/阶段推进）：" + " → ".join(z["label"] for z in spec["zones"]))
        lines.append("")
    untraced = stats["untraced_nodes"]
    lines.append("来源覆盖：%d/%d 个元素带原文片段%s"
                 % (stats["nodes"] - len(untraced), stats["nodes"],
                    "；未覆盖：" + "、".join(untraced[:6]) if untraced else ""))
    lines.append("")
    lines.append("## 2. 自查（%d 项，通过 %d，阻断 %d，提示 %d）"
                 % (summary.get("total", 0), summary.get("passed", 0),
                    summary.get("blocked", 0), summary.get("hints", 0)))
    lines.append("")
    lines.append("| 检查项 | 分组 | 结果 | 级别 | 说明 |")
    lines.append("|---|---|---|---|---|")
    for c in checks:
        lines.append("| `%s` | %s | %s | %s | %s |"
                     % (c["id"], c["group"], "✅" if c["ok"] else "❌", c["level"], c["detail"]))
    lines.append("")
    if summary.get("blocked_ids"):
        lines.append("### 未通过的阻断项")
        for cid in summary["blocked_ids"]:
            item = next((c for c in checks if c["id"] == cid), None)
            if item:
                lines.append("- `%s`：%s" % (cid, item["detail"]))
        lines.append("")
    if summary.get("hint_ids"):
        lines.append("### 提示项（写入 uncertainty，不阻断）")
        for cid in summary["hint_ids"]:
            item = next((c for c in checks if c["id"] == cid), None)
            if item:
                lines.append("- `%s`：%s" % (cid, item["detail"]))
        lines.append("")
    lines.append("## 3. 交付物")
    lines.append("")
    lines.append("| 文件 | 用途 | 大小 |")
    lines.append("|---|---|---|")
    for name, note in (("figure.svg", "可编辑矢量源文件（文字为 <text>，layer-* 分层，逐元素 id）"),
                       ("figure.drawio", "draw.io 源文件（顶点=部件，连接线=真实 connector）"),
                       ("figure.pdf", "印刷导出件（TrueType 子集嵌入，文字可选中）"),
                       ("figure.png", "预览位图（按声明 dpi）"),
                       ("NODES.csv", "部件表：类型/单元/参数/来源位置"),
                       ("EDGES.csv", "连线表：语义/线型/介质/证据/来源位置"),
                       ("STEPS.csv", "步骤表：编号 → 材料位置（流程类图）"),
                       ("STAGES.csv", "阶段表：目标/方法/产出/成员（技术路线图）"),
                       ("EVIDENCE.md", "元素 → 原文对照"),
                       ("REPORT.md", "本报告"),
                       ("spec.normalized.json", "语义规格，可重渲染")):
        path = os.path.join(outdir, name)
        if os.path.isfile(path):
            lines.append("| `%s` | %s | %d B |" % (name, note, os.path.getsize(path)))
    lines.append("")
    lines.append("## 4. 复现方式")
    lines.append("")
    lines.append("```bash")
    lines.append("python3 scan_inputs.py --input /input --work /app/work")
    lines.append("python3 render.py --spec /app/work/spec.normalized.json --out /app/output --dpi 400")
    lines.append("python3 validate.py --out /app/output --material /app/work/materials.txt --case /input/case.json")
    lines.append("python3 finalize.py --case /input/case.json --output /app/output --work /app/work")
    lines.append("```")
    lines.append("")
    lines.append("改一个标签再导出（不改动其余图面）：")
    lines.append("")
    lines.append("```bash")
    lines.append("python3 edit.py --source /app/output/figure.drawio --set 'node:P101=P-101 进料泵' \\")
    lines.append("        --out /app/output/edit --stem figure --formats svg,pdf,png")
    lines.append("```")
    lines.append("")
    if edit_record and edit_record.get("changes"):
        lines.append("## 5. 编辑记录")
        lines.append("")
        for change in edit_record["changes"]:
            lines.append("- `%s`：%s → %s（%s）"
                         % (change.get("element"), change.get("before") or "-",
                            change.get("after") or "-",
                            "已应用" if change.get("applied") else "未找到"))
        lines.append("")
    with open(os.path.join(outdir, "REPORT.md"), "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def write_manifest(outdir):
    entries = []
    for name in sorted(os.listdir(outdir)):
        path = os.path.join(outdir, name)
        if os.path.isfile(path) and name not in ("MANIFEST.json", "result.json"):
            entries.append({"file": name, "bytes": os.path.getsize(path), "sha256": sha256(path)})
    with open(os.path.join(outdir, "MANIFEST.json"), "w", encoding="utf-8") as handle:
        json.dump({"generator": "setuplib %s" % __version__, "files": entries},
                  handle, ensure_ascii=False, indent=2)
    return entries


# --------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--case", default="/input/case.json")
    ap.add_argument("--output", default="/app/output")
    ap.add_argument("--work", default=None)
    args = ap.parse_args(argv)

    outdir = os.path.abspath(args.output)
    workdir = os.path.abspath(args.work or os.path.join(outdir, "work"))
    os.makedirs(outdir, exist_ok=True)

    case = read_json(args.case, {})
    if not isinstance(case, dict):
        case = {}
    case_id = str(case.get("case_id") or case.get("id") or "")
    contract = case.get("output_contract") or {}
    fields, types = [], {}
    if isinstance(contract, dict):
        if isinstance(contract.get("fields"), list):
            fields = [str(f) for f in contract["fields"]]
        elif isinstance(contract.get("properties"), dict):
            fields = list(contract["properties"].keys())
            for name, meta in contract["properties"].items():
                if isinstance(meta, dict):
                    types[name] = str(meta.get("type") or "")
        else:
            fields = [k for k in contract.keys()]

    def _stage(name):
        """Intermediates may sit in <out>/work even when --work points elsewhere.

        render.py used to hard-code <out>/work, so a caller that passed --work
        made the two directories disagree and every table below fell back to a
        single "not generated" row.  Looking in both places is cheaper than
        trusting one.
        """
        for base in (workdir, os.path.join(outdir, "work")):
            path = os.path.join(base, name)
            if os.path.isfile(path):
                return path
        return os.path.join(workdir, name)

    checks_doc = read_json(_stage("checks.json"), {})
    spec_path = _stage("spec.normalized.json")
    spec = spec_mod.normalise(read_json(spec_path, {"nodes": [{"label": "未生成"}]})) \
        if os.path.isfile(spec_path) else spec_mod.normalise({"nodes": [{"label": "未生成"}]})
    emit = read_json(_stage("emit.json"), {})
    edit_record = read_json(_stage("edit_record.json"), {})

    write_tables(outdir, spec)
    write_evidence(outdir, spec)
    rows = change_rows(edit_record, spec)
    write_changelog(outdir, rows)
    files = collect(outdir, workdir)

    summary = (checks_doc or {}).get("summary") or {}
    # result.json cannot be checked before it is written: that one check is
    # re-run by validate.py afterwards and must not decide this status.
    summary = dict(summary)
    summary["blocked_ids"] = [c for c in summary.get("blocked_ids", [])
                              if c != "result_json_present"]
    if not summary["blocked_ids"]:
        summary["status"] = "ok" if not summary.get("hint_ids") else "ok_with_hints"
    have_figure = any(files[k] for k in ("svg", "pdf", "png"))
    if not spec["nodes"]:
        status, reason = "unable", "规格为空：没有解析出任何部件或步骤"
    elif not have_figure:
        status, reason = "unable", "未能生成任何图稿文件（见 work/emit.json）"
    elif summary.get("status") == "blocked":
        status = "partial"
        reason = "未通过阻断项：%s" % "、".join(summary.get("blocked_ids", [])[:6])
    else:
        status, reason = "complete", "全部阻断性检查通过，源文件与导出件均已生成"

    context = {
        "case_id": case_id,
        "canvas_pt": [round(emit.get("layout", {}).get("canvas_w", 0), 1),
                      round(emit.get("layout", {}).get("canvas_h", 0), 1)],
        "font": emit.get("font", {}),
        "renderer": "setuplib %s" % __version__,
    }

    slots = build_slots(files, spec, checks_doc, edit_record)
    resolution, unresolved, result = [], [], {}
    for field in fields:
        slot = match_slot(field)
        value = status if slot == "status" else (slots.get(slot) if slot else None)
        value = coerce(value, types.get(field))
        empty = is_empty(value)
        if empty:
            unresolved.append(field)
        result[field] = value if not empty else None
        resolution.append({"field": field, "slot": slot, "filled": not empty,
                           "type": types.get(field) or None})

    if status == "complete" and unresolved:
        status = "partial"
        reason = "合同字段未全部落实：%s" % "、".join(unresolved[:6])
        # the field loop above already bound the old value into result["status"];
        # left as is, result.json claimed "complete" while listing unresolved
        # fields in the same object.
        if "status" in result:
            result["status"] = status

    write_report(outdir, spec, checks_doc, status, reason, context, edit_record)
    manifest = write_manifest(outdir)

    payload = {
        "case_id": case_id,
        "status": status,
        "status_reason": reason,
        "figure_type": spec["figure_type"],
        "spec_version": __version__,
        "generator": "sci-setup-figure-compiler",
        "summary": {
            "nodes": len(spec["nodes"]),
            "links": len(spec["links"]),
            "zones": len(spec["zones"]),
            "checks_total": summary.get("total", 0),
            "checks_passed": summary.get("passed", 0),
            "blocked": summary.get("blocked", 0),
            "hints": summary.get("hints", 0),
        },
        "contract_resolution": resolution,
        "unresolved_contract_fields": unresolved,
        "sources": {
            "case": os.path.abspath(args.case) if os.path.isfile(args.case) else None,
            "material": (read_json(os.path.join(workdir, "inputs.json"), {})
                         .get("inputs") or []),
            "spec": files["spec"],
            "evidence": files["evidence"],
        },
        "uncertainty": slots["uncertainty"],
        "change_record": rows,
        "artifacts": manifest,
        "figure_status": emit.get("status"),
        "degraded": emit.get("degraded") or [],
    }
    payload.update(result)
    with open(os.path.join(outdir, "result.json"), "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=False)

    # a second validation pass now that result.json exists
    print(json.dumps({"status": status, "reason": reason,
                      "unresolved": unresolved,
                      "checks": [summary.get("passed"), summary.get("total")]},
                     ensure_ascii=False))
    return 0 if status in ("complete", "partial") else 3


if __name__ == "__main__":
    sys.exit(main())
