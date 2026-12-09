#!/usr/bin/env python3
"""Self-test: does the compiler actually behave, including when it should fail?

    python3 selftest.py [--keep]

Every check below runs the real command line in a temporary directory.  The
adversarial cases matter more than the happy path: a tool that silently accepts
a part which is not in the material, or a loop that points forwards, is worse
than one that refuses to draw.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
RENDER = os.path.join(HERE, "render.py")
VALIDATE = os.path.join(HERE, "validate.py")
FINALIZE = os.path.join(HERE, "finalize.py")
EDIT = os.path.join(HERE, "edit.py")
SCAN = os.path.join(HERE, "scan_inputs.py")
TRACED = os.path.join(HERE, "traced.py")

MATERIAL = """# 3.2 实验装置

进料单元由两台蠕动泵 P-101、P-102 组成，分别输送去离子水（0.5 mL/min）与乙醇
（0.5 mL/min），经混合器 M-101 汇合后进入预热器 H-101，预热至 120 °C。

反应单元为固定床反应器 R-201（内径 20 mm），由管式炉 H-201 加热至 350 °C。

反应器出口经冷凝器 E-301 冷却至 25 °C 后进入气液分离器 S-301；气相经尾气出口
W-401 排出，液相由回流泵 P-103 送回反应器入口，回流量 0.2 mL/min。
"""

APPARATUS = {
    "figure_type": "apparatus",
    "title": "固定床反应装置",
    "zones": [{"id": "feed", "label": "进料单元", "order": 10},
              {"id": "reaction", "label": "反应单元", "order": 20},
              {"id": "separation", "label": "分离单元", "order": 30},
              {"id": "waste", "label": "尾气出口", "order": 40}],
    "nodes": [
        {"id": "P101", "label": "P-101 蠕动泵", "kind": "pump", "zone": "feed",
         "detail": "0.5 mL/min", "source": {"quote": "两台蠕动泵 P-101、P-102 组成", "locator": "3.2"}},
        {"id": "P102", "label": "P-102 蠕动泵", "kind": "pump", "zone": "feed",
         "source": {"quote": "分别输送去离子水（0.5 mL/min）", "locator": "3.2"}},
        {"id": "M101", "label": "M-101 混合器", "kind": "mixer", "zone": "feed",
         "source": {"quote": "经混合器 M-101 汇合", "locator": "3.2"}},
        {"id": "H101", "label": "H-101 预热器", "kind": "heater", "zone": "feed", "detail": "120 °C",
         "source": {"quote": "预热器 H-101，预热至 120 °C", "locator": "3.2"}},
        {"id": "R201", "label": "R-201 反应器", "kind": "reactor", "zone": "reaction",
         "detail": "内径 20 mm", "source": {"quote": "固定床反应器 R-201（内径 20 mm）", "locator": "3.2"}},
        {"id": "H201", "label": "H-201 管式炉", "kind": "heater", "zone": "reaction", "detail": "350 °C",
         "source": {"quote": "由管式炉 H-201 加热至 350 °C", "locator": "3.2"}},
        {"id": "E301", "label": "E-301 冷凝器", "kind": "cooler", "zone": "separation", "detail": "25 °C",
         "source": {"quote": "经冷凝器 E-301 冷却至 25 °C", "locator": "3.2"}},
        {"id": "S301", "label": "S-301 分离器", "kind": "vessel", "zone": "separation",
         "source": {"quote": "进入气液分离器 S-301", "locator": "3.2"}},
        {"id": "P103", "label": "P-103 回流泵", "kind": "pump", "zone": "separation",
         "source": {"quote": "液相由回流泵 P-103 送回反应器入口", "locator": "3.2"}},
        {"id": "W401", "label": "W-401 尾气出口", "kind": "vent", "zone": "waste",
         "source": {"quote": "气相经尾气出口 W-401 排出", "locator": "3.2"}}
    ],
    "links": [
        {"from": "P101", "to": "M101", "type": "feed", "medium": "liquid", "label": "0.5 mL/min",
         "source": {"quote": "分别输送去离子水（0.5 mL/min）", "locator": "3.2"}},
        {"from": "P102", "to": "M101", "type": "feed", "medium": "liquid",
         "source": {"quote": "与乙醇（0.5 mL/min）", "locator": "3.2"}},
        {"from": "M101", "to": "H101", "type": "pipe", "medium": "liquid",
         "source": {"quote": "汇合后进入预热器 H-101", "locator": "3.2"}},
        {"from": "H101", "to": "R201", "type": "pipe", "medium": "liquid",
         "source": {"quote": "预热至 120 °C", "locator": "3.2"}},
        {"from": "H201", "to": "R201", "type": "energy", "medium": "energy",
         "source": {"quote": "由管式炉 H-201 加热至 350 °C", "locator": "3.2"}},
        {"from": "R201", "to": "E301", "type": "pipe", "medium": "gas",
         "source": {"quote": "反应器出口经冷凝器 E-301", "locator": "3.2"}},
        {"from": "E301", "to": "S301", "type": "pipe", "medium": "material",
         "source": {"quote": "冷却至 25 °C 后进入气液分离器 S-301", "locator": "3.2"}},
        {"from": "S301", "to": "W401", "type": "vent_out", "medium": "gas", "label": "气相",
         "source": {"quote": "气相经尾气出口 W-401 排出", "locator": "3.2"}},
        {"from": "S301", "to": "P103", "type": "flow", "medium": "liquid",
         "source": {"quote": "液相由回流泵 P-103 送回", "locator": "3.2"}},
        {"from": "P103", "to": "R201", "type": "reflux", "medium": "liquid", "label": "0.2 mL/min",
         "source": {"quote": "回流量 0.2 mL/min", "locator": "3.2"}}
    ]
}

WORKFLOW = {
    "figure_type": "workflow",
    "title": "制备流程",
    "nodes": [
        {"id": "s1", "label": "称取硝酸盐", "kind": "step", "order": 1,
         "source": {"quote": "分别输送去离子水", "locator": "3.2"}},
        {"id": "s2", "label": "共沉淀", "kind": "step", "order": 2,
         "source": {"quote": "进入预热器 H-101", "locator": "3.2"}},
        {"id": "s3", "label": "检测 pH", "kind": "decision", "order": 3,
         "source": {"quote": "预热至 120 °C", "locator": "3.2"}},
        {"id": "s4", "label": "老化", "kind": "step", "order": 4,
         "source": {"quote": "冷却至 25 °C", "locator": "3.2"}}
    ],
    "links": [
        {"from": "s1", "to": "s2", "type": "sequence", "source": {"quote": "分别输送去离子水", "locator": "3.2"}},
        {"from": "s2", "to": "s3", "type": "sequence", "source": {"quote": "进入预热器 H-101", "locator": "3.2"}},
        {"from": "s3", "to": "s2", "type": "loop", "label": "pH 低时回流",
         "source": {"quote": "预热至 120 °C", "locator": "3.2"}},
        {"from": "s3", "to": "s4", "type": "yes", "source": {"quote": "冷却至 25 °C", "locator": "3.2"}}
    ]
}

ROUTE = {
    "figure_type": "route",
    "title": "技术路线",
    "zones": [
        {"id": "p1", "label": "阶段一", "order": 10, "goal": "方法建立", "method": "共沉淀", "output": "装置"},
        {"id": "p2", "label": "阶段二", "order": 20, "goal": "条件筛选", "method": "正交设计", "output": "数据集"}
    ],
    "nodes": [
        {"id": "a1", "label": "建立方法", "kind": "step", "zone": "p1",
         "source": {"quote": "预热器 H-101", "locator": "3.2"}},
        {"id": "m1", "label": "验收", "kind": "milestone", "zone": "p1",
         "source": {"quote": "预热至 120 °C", "locator": "3.2"}},
        {"id": "b1", "label": "条件筛选", "kind": "step", "zone": "p2",
         "source": {"quote": "冷却至 25 °C", "locator": "3.2"}}
    ],
    "links": [
        {"from": "a1", "to": "m1", "type": "sequence", "source": {"quote": "预热至 120 °C", "locator": "3.2"}},
        {"from": "m1", "to": "b1", "type": "next_stage", "label": "验收通过",
         "source": {"quote": "冷却至 25 °C", "locator": "3.2"}}
    ]
}


def run(args, timeout=300):
    proc = subprocess.run([sys.executable] + args, capture_output=True, text=True, timeout=timeout)
    return proc


def prepare(root, spec, material=MATERIAL, contract=None):
    indir = os.path.join(root, "input")
    out = os.path.join(root, "out")
    work = os.path.join(out, "work")   # the validator reads <out>/work
    for path in (indir, work, out):
        os.makedirs(path, exist_ok=True)
    with open(os.path.join(indir, "material.md"), "w", encoding="utf-8") as handle:
        handle.write(material)
    case = {"case_id": "case-selftest"}
    if contract:
        case["output_contract"] = contract
    with open(os.path.join(indir, "case.json"), "w", encoding="utf-8") as handle:
        json.dump(case, handle, ensure_ascii=False)
    spec_path = os.path.join(work, "spec.json")
    with open(spec_path, "w", encoding="utf-8") as handle:
        json.dump(spec, handle, ensure_ascii=False)
    return indir, work, out, spec_path


def compile_case(root, spec, material=MATERIAL, contract=None, formats="svg,drawio,pdf,png",
                 dpi=300, no_mpl=False):
    indir, work, out, spec_path = prepare(root, spec, material, contract)
    run([SCAN, "--input", indir, "--work", work])
    args = [RENDER, "--spec", spec_path, "--out", out, "--formats", formats, "--dpi", str(dpi)]
    if no_mpl:
        args.append("--no-mpl")
    rendered = run(args)
    run([FINALIZE, "--case", os.path.join(indir, "case.json"), "--output", out, "--work", work])
    validated = run([VALIDATE, "--out", out, "--material", os.path.join(work, "materials.txt"),
                     "--case", os.path.join(indir, "case.json")])
    checks = {}
    checks_path = os.path.join(work, "checks.json")
    if os.path.isfile(checks_path):
        with open(checks_path, encoding="utf-8") as handle:
            checks = json.load(handle)
    return {"indir": indir, "work": work, "out": out, "spec": spec_path,
            "render": rendered, "validate": validated, "checks": checks}


def status_of(result):
    return (result["checks"].get("summary") or {}).get("status")


def failed_ids(result):
    return (result["checks"].get("summary") or {}).get("blocked_ids") or []


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", action="store_true")
    args = ap.parse_args(argv)
    base = tempfile.mkdtemp(prefix="setuptest-")
    results, passes = [], 0

    def record(name, ok, detail):
        nonlocal passes
        passes += 1 if ok else 0
        results.append({"check": name, "ok": bool(ok), "detail": detail})
        print("%s %-48s %s" % ("PASS" if ok else "FAIL", name, detail))

    try:
        # 1 ---- apparatus end to end -------------------------------------
        root = os.path.join(base, "a")
        contract = {"figure": "string", "editable_source": "string", "export_pdf": "string",
                    "node_table": "string", "evidence_map": "string"}
        res = compile_case(root, APPARATUS, contract=contract)
        ok = status_of(res) in ("ok", "ok_with_hints") and res["render"].returncode == 0
        record("apparatus: renders and validates clean", ok,
               "status=%s, blocked=%s, rc=%d" % (status_of(res), failed_ids(res), res["render"].returncode))

        fin = run([FINALIZE, "--case", os.path.join(res["indir"], "case.json"),
                   "--output", res["out"], "--work", res["work"]])
        with open(os.path.join(res["out"], "result.json"), encoding="utf-8") as handle:
            payload = json.load(handle)
        record("apparatus: contract fully bound", payload["status"] == "complete"
               and not payload["unresolved_contract_fields"],
               "status=%s, unresolved=%s" % (payload["status"], payload["unresolved_contract_fields"]))

        # 2 ---- drawio is a real diagram, not a flat export ---------------
        import xml.etree.ElementTree as ET
        tree = ET.parse(os.path.join(res["out"], "figure.drawio"))
        cells = list(tree.getroot().iter("mxCell"))
        real = [c for c in cells if c.get("edge") == "1" and c.get("source") and c.get("target")]
        record("drawio: one real connector per link", len(real) == len(APPARATUS["links"]),
               "%d connectors for %d links" % (len(real), len(APPARATUS["links"])))

        # 3 ---- edit round-trip -------------------------------------------
        edited = run([EDIT, "--source", os.path.join(res["out"], "figure.drawio"),
                      "--set", "node:R201=R-201 主反应器", "--out", os.path.join(res["out"], "edit"),
                      "--stem", "figure", "--formats", "svg,pdf,png"])
        svg_path = os.path.join(res["out"], "edit", "figure.svg")
        text = open(svg_path, encoding="utf-8").read() if os.path.isfile(svg_path) else ""
        record("edit: drawio rename survives re-export",
               edited.returncode == 0 and "R-201 主反应器" in text
               and "R-201 反应器" not in text.replace("R-201 主反应器", ""),
               "rc=%d, new label present=%s" % (edited.returncode, "R-201 主反应器" in text))

        # 4 ---- svg in-place patch ----------------------------------------
        svg_src = os.path.join(res["out"], "figure.svg")
        patched = run([EDIT, "--source", svg_src, "--set", "node:W401=W-401 排空",
                       "--out", os.path.join(res["out"], "svg_edit"), "--stem", "figure"])
        edited_svg = os.path.join(res["out"], "svg_edit", "figure.svg")
        before = open(svg_src, encoding="utf-8").read()
        after = open(edited_svg, encoding="utf-8").read() if os.path.isfile(edited_svg) else ""
        record("edit: svg text replaced, rest untouched",
               patched.returncode == 0 and "W-401 排空" in after
               and abs(len(after) - len(before)) < 200,
               "size delta=%d" % (len(after) - len(before)))

        # 5 ---- trace an element ------------------------------------------
        traced = run([TRACED, "--out", res["out"], "--element", "node:R201"])
        record("trace: element quote found in material",
               traced.returncode == 0 and '"quote_found_in_material": true' in traced.stdout,
               traced.stdout.strip().splitlines()[-1][:60] if traced.stdout.strip() else "no output")

        # 6 ---- invented part must block ----------------------------------
        bad = json.loads(json.dumps(APPARATUS))
        bad["nodes"][3]["label"] = "H-101 微波消解仪"
        bad["nodes"][3]["source"] = {"quote": "", "locator": ""}
        res_bad = compile_case(os.path.join(base, "invented"), bad)
        record("adversarial: invented part is blocked",
               "parts_grounded" in failed_ids(res_bad), "blocked=%s" % failed_ids(res_bad))

        # 7 ---- invented value must block ---------------------------------
        bad2 = json.loads(json.dumps(APPARATUS))
        bad2["nodes"][4]["detail"] = "内径 87 mm"
        res_v = compile_case(os.path.join(base, "value"), bad2)
        record("adversarial: value absent from material is blocked",
               "values_grounded" in failed_ids(res_v), "blocked=%s" % failed_ids(res_v))

        # 8 ---- loop must point backwards ---------------------------------
        wf_ok = compile_case(os.path.join(base, "wf"), WORKFLOW)
        record("workflow: numbered steps + backward loop validate",
               status_of(wf_ok) in ("ok", "ok_with_hints"),
               "status=%s, blocked=%s" % (status_of(wf_ok), failed_ids(wf_ok)))
        wf_bad = json.loads(json.dumps(WORKFLOW))
        wf_bad["links"][2] = {"from": "s2", "to": "s3", "type": "loop",
                              "label": "回边却指向后面",
                              "source": {"quote": "进入预热器 H-101", "locator": "3.2"}}
        res_loop = compile_case(os.path.join(base, "loop"), wf_bad)
        record("adversarial: forward-pointing loop is blocked",
               "flow_direction_consistent" in failed_ids(res_loop), "blocked=%s" % failed_ids(res_loop))

        # 9 ---- numbering gap ---------------------------------------------
        wf_gap = json.loads(json.dumps(WORKFLOW))
        wf_gap["nodes"][3]["order"] = 6
        res_gap = compile_case(os.path.join(base, "gap"), wf_gap)
        record("adversarial: step numbering gap is blocked",
               "step_numbering_continuous" in failed_ids(res_gap), "blocked=%s" % failed_ids(res_gap))

        # 10 ---- stage completeness ---------------------------------------
        route_bad = json.loads(json.dumps(ROUTE))
        route_bad["zones"][1].pop("output")
        res_stage = compile_case(os.path.join(base, "stage"), route_bad)
        record("adversarial: stage without output is blocked",
               "stage_complete" in failed_ids(res_stage), "blocked=%s" % failed_ids(res_stage))

        # 11 ---- text overflow --------------------------------------------
        long_spec = json.loads(json.dumps(APPARATUS))
        long_spec["nodes"][0]["label"] = "P-101 一级进料蠕动泵带变频调速与压力保护装置"
        long_spec["nodes"][0]["width"] = 80
        res_long = compile_case(os.path.join(base, "overflow"), long_spec)
        record("adversarial: label wider than its box is blocked",
               "text_inside_box" in failed_ids(res_long), "blocked=%s" % failed_ids(res_long))

        # 12 ---- no matplotlib -> honest degradation -----------------------
        res_nm = compile_case(os.path.join(base, "nompl"), APPARATUS, formats="svg,drawio", no_mpl=True)
        record("degrade: no raster backend still ships SVG + drawio",
               res_nm["render"].returncode == 0 and "svg" in res_nm["render"].stdout
               and "drawio" in res_nm["render"].stdout,
               res_nm["render"].stdout.strip()[:90])

        # 13 ---- unbound contract field -> partial -------------------------
        res_c = compile_case(os.path.join(base, "contract"), APPARATUS,
                             contract={"figure": "string", "audio_walkthrough": "string"})
        fin2 = run([FINALIZE, "--case", os.path.join(res_c["indir"], "case.json"),
                    "--output", res_c["out"], "--work", res_c["work"]])
        payload2 = json.load(open(os.path.join(res_c["out"], "result.json"), encoding="utf-8"))
        record("contract: unknown field degrades to partial",
               payload2["status"] == "partial"
               and "audio_walkthrough" in payload2["unresolved_contract_fields"],
               "status=%s, unresolved=%s" % (payload2["status"], payload2["unresolved_contract_fields"]))

        # 14 ---- legend derives from drawing ------------------------------
        res_leg = res
        legend_ids = [c for c in res_leg["checks"].get("checks", [])
                      if c["id"] in ("legend_covers_links", "legend_covers_kinds")]
        record("legend: covered kinds and link semantics",
               all(c["ok"] for c in legend_ids) and len(legend_ids) == 2,
               "；".join(c["detail"][:40] for c in legend_ids))

        # 15 ---- empty spec -----------------------------------------------
        res_empty = compile_case(os.path.join(base, "empty"), {"figure_type": "apparatus", "nodes": []})
        record("adversarial: empty spec fails loudly, no traceback",
               res_empty["render"].returncode in (2, 3) and "Traceback" not in res_empty["render"].stderr,
               "rc=%d, stderr=%s" % (res_empty["render"].returncode,
                                     (res_empty["render"].stderr or "").strip().splitlines()[-1][:50]
                                     if res_empty["render"].stderr.strip() else "clean"))

        # 16 ---- material-only draft (no hand-written spec) ----------------
        auto_root = os.path.join(base, "auto")
        auto_in = os.path.join(auto_root, "input")
        auto_out = os.path.join(auto_root, "out")
        auto_work = os.path.join(auto_out, "work")
        for path in (auto_in, auto_work, auto_out):
            os.makedirs(path, exist_ok=True)
        with open(os.path.join(auto_in, "material.md"), "w", encoding="utf-8") as handle:
            handle.write(MATERIAL)
        with open(os.path.join(auto_in, "case.json"), "w", encoding="utf-8") as handle:
            json.dump({"case_id": "case-auto", "output_contract": {"figure": "string",
                                                                   "change_record": "array"}}, handle,
                      ensure_ascii=False)
        auto_render = run([RENDER, "--auto", auto_in, "--out", auto_out, "--formats", "svg,drawio",
                           "--no-mpl"])
        draft_ok = os.path.isfile(os.path.join(auto_out, "result.json"))
        auto_fin = run([FINALIZE, "--case", os.path.join(auto_in, "case.json"),
                        "--output", auto_out, "--work", auto_work])
        auto_val = run([VALIDATE, "--out", auto_out, "--case", os.path.join(auto_in, "case.json")])
        auto_checks = json.load(open(os.path.join(auto_work, "checks.json"), encoding="utf-8")) \
            if os.path.isfile(os.path.join(auto_work, "checks.json")) else {}
        auto_res = json.load(open(os.path.join(auto_out, "result.json"), encoding="utf-8")) \
            if os.path.isfile(os.path.join(auto_out, "result.json")) else {}
        blocked = (auto_checks.get("summary") or {}).get("blocked_ids") or []
        # a draft may honestly lack a loop the material hints at; what it must
        # never do is invent a part, a number or a quote
        fabrication = [b for b in blocked
                       if b in ("parts_grounded", "values_grounded", "links_traceable")]
        record("auto: material-only draft still yields a checked figure",
               auto_render.returncode == 0 and os.path.isfile(os.path.join(auto_out, "figure.svg"))
               and draft_ok and not fabrication and bool(auto_res.get("change_record")),
               "rc=%d, blocked=%s, status=%s"
               % (auto_render.returncode, blocked, auto_res.get("status")))
    finally:
        if not args.keep:
            shutil.rmtree(base, ignore_errors=True)

    total = len(results)
    print(json.dumps({"passed": passes, "total": total,
                      "failed": [r["check"] for r in results if not r["ok"]]},
                     ensure_ascii=False, indent=2))
    return 0 if passes == total else 1


if __name__ == "__main__":
    sys.exit(main())
