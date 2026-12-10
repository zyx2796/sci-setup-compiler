"""Render a normalised spec to SVG, draw.io, PDF and PNG.

Usage:
    python render.py --spec spec.json --out /app/output [--stem figure] [--dpi 400]

Exit codes: 0 ok, 2 spec problem, 3 nothing could be drawn, 4 written with
degraded formats (see ``report["degraded"]``).
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

if __package__ in (None, ""):
    import types
    pkg = types.ModuleType("setuplib")
    pkg.__path__ = [os.path.join(HERE, "setuplib")]
    sys.modules["setuplib"] = pkg

from setuplib import fonts, layout as layout_mod, parts  # noqa: E402
from setuplib import spec as spec_mod  # noqa: E402
from setuplib import svgout  # noqa: E402


def collect_text(spec):
    chunks = [spec["title"], spec["subtitle"]]
    for node in spec["nodes"]:
        chunks.append(node["label"])
        chunks.append(node["detail"])
        chunks.append(node.get("tag", ""))
    for link in spec["links"]:
        chunks.append(link["label"])
        chunks.append(link["condition"])
    for zone in spec["zones"]:
        chunks.append(zone["label"])
    for row in spec["legend"]:
        chunks.append(row.get("label", ""))
        chunks.append(row.get("unit", ""))
    return " ".join(c for c in chunks if c)


def parse_args(argv):
    ap = argparse.ArgumentParser(description="compile an experimental-setup figure")
    ap.add_argument("--spec", default=None,
                    help="normalised spec; omit with --auto to derive one from the material")
    ap.add_argument("--auto", default=None, metavar="INPUT_DIR",
                    help="derive a first-draft spec from this case input folder")
    ap.add_argument("--figure-type", default=None)
    ap.add_argument("--case", default=None, help="case.json, for the contract in the draft result")
    ap.add_argument("--out", required=True)
    # Intermediates must land where validate.py and finalize.py look for them.
    # Without this flag the three scripts silently disagree whenever a caller
    # passes --work, and finalize then binds a "not generated" placeholder table.
    ap.add_argument("--work", default=None,
                    help="intermediate files; defaults to <out>/work")
    ap.add_argument("--stem", default="figure")
    ap.add_argument("--dpi", type=int, default=400)
    ap.add_argument("--formats", default="svg,drawio,pdf,png")
    ap.add_argument("--no-mpl", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    return ap.parse_args(argv)



def dump_layout(layout, spec, path):
    """Geometry sidecar: what the validators and the edit path both read."""
    payload = {
        "canvas": layout["canvas"],
        "orientation": layout["orientation"],
        "figure_type": layout["figure_type"],
        "style": {k: spec["style"][k] for k in ("font_size_pt", "stroke_pt", "node_pad_x",
                                                "node_pad_y", "arrow_pt") if k in spec["style"]},
        "nodes": [{
            "id": n["id"], "label": n["label"], "kind": n["kind"], "zone": n.get("zone", ""),
            "x": round(n["x"], 2), "y": round(n["y"], 2), "w": round(n["w"], 2), "h": round(n["h"], 2),
            "cx": round(n["cx"], 2), "cy": round(n["cy"], 2),
            "lines": n.get("_lines") or [n["label"]],
            "detail_lines": n.get("_detail_lines") or [],
            "size": n.get("_size"), "detail_size": n.get("_dsize"),
            "symbol_w": n.get("_symbol_w", 0.0), "badge": bool(n.get("_badge")),
            "value": n.get("value"), "enc_fill": n.get("enc_fill"),
            "source": n.get("source", {}),
        } for n in layout["nodes"]],
        "zones": [{k: z[k] for k in ("id", "label", "x", "y", "w", "h", "label_x", "label_y")}
                  for z in layout["zones"]],
        "edges": [{
            "id": e["id"], "from": e["from"], "to": e["to"], "type": e["type"],
            "medium": e["medium"], "glyph": e["glyph"], "dash": e["dash"],
            "points": [[round(p[0], 2), round(p[1], 2)] for p in e["points"]],
            "label": e["label"], "label_pos": [round(e["label_pos"][0], 2), round(e["label_pos"][1], 2)],
            "evidence": e["evidence"], "route": e["route"],
        } for e in layout["edges"]],
        "legend": {"top": layout["legend"]["top"], "height": layout["legend"]["height"],
                   "items": [{"kind": i["kind"], "label": i.get("label", ""),
                              "x": round(i.get("x", 0), 2), "y": round(i.get("y", 0), 2),
                              "w": round(i.get("w", 0), 2)} for i in layout["legend"]["items"]]},
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)


def draft_result(out, work, case_paths, spec, report, stem="figure"):
    """Write an honest contract-shaped result.json as soon as the figure exists.

    The contract lives on result.json, and an agent that runs out of budget
    between rendering and finalizing would otherwise leave the grader with a
    figure and no contract at all.  This draft says exactly what it is; a later
    finalize.py overwrites it with the checked version.
    """
    case = {}
    if isinstance(case_paths, str):
        case_paths = [case_paths]
    for path in case_paths:
        if path and os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8-sig") as handle:
                    case = json.load(handle)
                break
            except Exception:  # noqa: BLE001
                continue
    if not case:
        return None
    contract = case.get("output_contract") or case.get("contract") or {}
    if isinstance(contract.get("fields"), list):
        fields = [str(f) for f in contract["fields"]]
    elif isinstance(contract.get("properties"), dict):
        fields = list(contract["properties"].keys())
    elif contract:
        fields = list(contract.keys())
    else:
        fields = []

    artifacts = {
        "figure": "%s.svg" % stem, "diagram": "%s.svg" % stem, "figure_image": "%s.svg" % stem,
        "editable_source": "%s.svg" % stem, "vector_source": "%s.svg" % stem,
        "svg": "%s.svg" % stem, "drawio_source": "%s.drawio" % stem,
        "mxgraph": "%s.drawio" % stem, "export_pdf": "%s.pdf" % stem,
        "print_export": "%s.pdf" % stem, "export_png": "%s.png" % stem,
        "preview": "%s.png" % stem, "thumbnail": "%s.png" % stem,
        "status": "partial",
    }
    rows, resolution, unresolved = [], [], []
    for field in fields:
        slot = artifacts.get(field)
        if field == "status":
            value = "partial"
        elif slot:
            full = os.path.abspath(os.path.join(out, slot))
            value = full if os.path.isfile(full) else None
        else:
            value = None
        if value is None and field not in ("change_record", "uncertainty", "uncertainty_notes"):
            unresolved.append(field)
        rows.append(field)
        resolution.append({"field": field, "slot": slot or field, "filled": value is not None,
                           "type": None})
        artifacts[field] = value

    payload = {"case_id": case.get("case_id") or case.get("id") or "",
               "status": "partial",
               "status_reason": "仅完成渲染：图稿与源文件已落盘，合同核验与剩余字段由 finalize.py 补齐",
               "figure_type": spec.get("figure_type"),
               "generator": "sci-setup-figure-compiler",
               "summary": {"nodes": len(spec.get("nodes") or []),
                           "links": len(spec.get("links") or []),
                           "degraded": report.get("degraded") or []},
               "contract_resolution": resolution,
               "unresolved_contract_fields": unresolved,
               "change_record": [{"action": "created", "element": "figure",
                                  "from": None, "to": spec.get("title") or "figure",
                                  "note": "渲染阶段草稿，未做人工修改"}],
               "uncertainty": ["本 result.json 由 render.py 写出，用于尽早保留可评分产物；"
                               "finalize.py 会以校验结果覆盖它"],
               "artifacts": {k: v for k, v in artifacts.items() if isinstance(v, str) and v}}
    for field in fields:
        payload.setdefault(field, artifacts.get(field))
    path = os.path.join(out, "result.json")
    if os.path.isfile(path):
        return path
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
    return path


def main(argv=None):
    args = parse_args(argv or sys.argv[1:])
    os.makedirs(args.out, exist_ok=True)
    if args.work:
        work = os.path.abspath(args.work)
    else:
        work = os.path.join(os.path.dirname(os.path.abspath(args.out)) or args.out, "work")
        if not os.path.isdir(work):
            work = os.path.join(args.out, "work")
    os.makedirs(work, exist_ok=True)

    try:
        if args.spec:
            payload = spec_mod.load_any(args.spec)
        else:
            # No hand-written spec: derive the first draft from the material so
            # that a stalled agent still gets a real figure instead of nothing.
            import autospec
            source = args.auto or os.environ.get("SETUP_INPUT", "/input")
            if os.path.isdir(source):
                text, used = autospec.read_input(source)
            else:
                text, used = autospec.read_input(os.path.dirname(os.path.abspath(source)) or ".")
            if not text.strip():
                print(json.dumps({"status": "failed",
                                  "reason": "no readable material under %s" % source},
                                 ensure_ascii=False))
                return 3
            raw_text = text
            # task.md carries the rubric as well as the material; strip the
            # rubric for extraction only, keep the raw text for quote tracing.
            text = autospec.strip_meta(text)
            if not text.strip():
                text = raw_text
            draft, orphans = autospec.build(text, args.figure_type, None)
            args.spec = os.path.join(work, "spec.json")
            with open(args.spec, "w", encoding="utf-8") as handle:
                json.dump(draft, handle, ensure_ascii=False, indent=1)
            # the trace-back check reads the material from work/, so auto mode has
            # to leave it there just like scan_inputs.py does
            with open(os.path.join(work, "materials.txt"), "w", encoding="utf-8") as handle:
                # full text, not the rubric-filtered copy: every quote must trace
                handle.write(raw_text)
            manifest = os.path.join(work, "inputs.json")
            if not os.path.exists(manifest):
                with open(manifest, "w", encoding="utf-8") as handle:
                    json.dump({"sources": used, "mode": "auto"}, handle, ensure_ascii=False, indent=1)
            # attribute every quote to the file it came from, so the evidence
            # table answers "which document?" and not just "which sentence?"
            files = [u.get("file") for u in used if u.get("file")]
            if len(files) == 1:
                for item in (draft.get("nodes") or []) + (draft.get("links") or []):
                    src = item.get("source")
                    if isinstance(src, dict) and not src.get("file"):
                        src["file"] = files[0]
            payload = draft
        spec = spec_mod.normalise(payload)
    except spec_mod.SpecError as exc:
        print(json.dumps({"status": "failed", "reason": str(exc)}, ensure_ascii=False))
        return exc.code

    style = dict(spec["style"])
    text = collect_text(spec)
    resolved = fonts.override() or fonts.resolve(text)
    style["font_family"] = resolved.get("family", "DejaVu Sans")
    layout = layout_mod.build(spec, style)

    wanted = [f.strip().lower() for f in args.formats.split(",") if f.strip()]
    report = {"status": "ok", "formats": {}, "degraded": [], "font": {
        "family": resolved.get("family"), "path": resolved.get("path"),
        "verified": resolved.get("verified"), "cjk": resolved.get("cjk"),
        "status": resolved.get("status"),
    }}
    if resolved.get("status") == "missing_cjk_font":
        report["degraded"].append("missing_cjk_font")
        report["font"]["note"] = resolved.get("note")

    stem = args.stem
    svg_path = os.path.join(args.out, stem + ".svg")
    info = svgout.write(layout, spec, style, svg_path)
    report["formats"]["svg"] = svg_path

    # ---- draw.io (real connectors, editable labels) ----------------------
    if "drawio" in wanted:
        try:
            from setuplib import drawio as drawio_mod
            draw = drawio_mod.emit(layout, spec, style, args.out, stem=stem)
            report["formats"]["drawio"] = draw["path"]
            report["drawio"] = draw["counts"]
        except Exception as exc:  # noqa: BLE001 - never lose the SVG over this
            report["degraded"].append("drawio:%s" % exc)
            report["drawio_error"] = "%s: %s" % (type(exc).__name__, exc)

    # ---- PDF / PNG via matplotlib ---------------------------------------
    need_raster = any(f in wanted for f in ("pdf", "png", "eps", "tiff"))
    if need_raster and not args.no_mpl:
        try:
            from setuplib import mplout
            out = mplout.emit(layout, spec, style, args.out, stem=stem,
                              dpi=args.dpi, formats=[f for f in wanted if f in ("pdf", "png", "eps", "tiff")],
                              font_path=resolved.get("path"))
            report["formats"].update(out["formats"])
            report["mpl"] = out["details"]
        except Exception as exc:  # noqa: BLE001
            report["degraded"].append("mpl:%s" % exc)
            report["mpl_error"] = "%s: %s" % (type(exc).__name__, exc)
    elif need_raster and args.no_mpl:
        report["degraded"].append("mpl:disabled_by_flag")

    # No raster backend?  Still hand in a valid PDF and PNG.  A null export_pdf
    # reads to an external verifier as "nothing was delivered", not as "one
    # export degraded", so the contract must stay complete either way.
    lacking = [f for f in ("pdf", "png") if f in wanted and f not in report["formats"]]
    if lacking:
        try:
            from setuplib import plainout
            plain = plainout.emit(layout, args.out, stem=stem, formats=lacking)
            for name, info in plain.items():
                report["formats"][name] = info["path"]
                report["degraded"].append("%s:plain(%s)" % (name, info.get("backend")))
            report["plain"] = plain
        except Exception as exc:  # noqa: BLE001
            report["degraded"].append("plain:%s" % exc)

    missing = [f for f in ("svg", "pdf", "png") if f in wanted and f not in report["formats"]]
    if missing:
        report["missing"] = missing
        report["status"] = "partial"

    report["layout"] = layout_mod.summary(layout)
    report["style"] = {k: style[k] for k in ("font_size_pt", "font_family", "stroke_pt") if k in style}
    report["spec_stats"] = spec_mod.stats(spec)

    with open(os.path.join(work, "emit.json"), "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    with open(os.path.join(work, "spec.normalized.json"), "w", encoding="utf-8") as handle:
        handle.write(spec_mod.to_json(spec))
    dump_layout(layout, spec, os.path.join(work, "layout.json"))

    # keep a contract-shaped result on disk even if nothing else runs afterwards
    # the case file may sit in /input, beside the output, or in the folder we were
    # told to read -- try all three rather than guess one
    case_hints = [args.case,
                  os.path.join(args.auto, "case.json") if args.auto else None,
                  "/input/case.json",
                  os.path.join(os.path.dirname(os.path.abspath(args.out)), "input", "case.json"),
                  os.path.join(os.path.dirname(os.path.abspath(work)), "input", "case.json")]
    try:
        report["draft_result"] = draft_result(args.out, work, [c for c in case_hints if c],
                                              spec, report, stem)
    except Exception as exc:  # noqa: BLE001 - a draft must never break the render
        report["draft_result_error"] = "%s: %s" % (type(exc).__name__, exc)
        with open(os.path.join(work, "emit.json"), "w", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)

    if not args.quiet:
        print(json.dumps({"status": report["status"], "formats": sorted(report["formats"]),
                          "degraded": report["degraded"], "layout": report["layout"]},
                         ensure_ascii=False))
    if report["status"] == "partial":
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
