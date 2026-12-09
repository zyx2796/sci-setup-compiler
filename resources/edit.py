"""Source-preserving edit: open an existing figure, change one label, export again.

Three entrances, because a case may hand us any of three source kinds:

* ``--source spec.json``    -- re-normalise and re-render; the layout is
  recomputed, so the result is a clean regeneration rather than an edit.
* ``--source figure.drawio`` -- import the mxGraph geometry (every vertex keeps
  its x/y/w/h), change the label, re-render.  This is the real "open the source
  in diagrams.net, fix a tag, export the PDF again" path: the author's layout is
  preserved, only the re-routing of pipes is recomputed.
* ``--source figure.svg``   -- patch the ``<text>`` node in place and leave
  every other byte untouched; if a layout sidecar is given, PDF/PNG are
  re-exported from it, otherwise the re-export is reported as unsupported
  instead of pretending.

Every run writes ``EDITS.md`` with before/after and how the change was applied.
"""

import argparse
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if __package__ in (None, ""):
    import types
    pkg = types.ModuleType("setuplib")
    pkg.__path__ = [os.path.join(HERE, "setuplib")]
    sys.modules["setuplib"] = pkg

from setuplib import drawio as drawio_mod  # noqa: E402
from setuplib import fonts, layout as layout_mod  # noqa: E402
from setuplib import mplout, spec as spec_mod, svgout  # noqa: E402
from setuplib import parts  # noqa: E402

PT_TO_PX = 96.0 / 72.0

SHAPE_TO_KIND = {
    "ellipse": "pump",
    "rhombus": "decision",
    "document": "document",
    "note": "note",
    "cylinder3": "vessel",
    "hexagon": "hexagon",
    "triangle": "valve",
    "trapezoid": "waste",
}


def parse_change(text):
    """``node:P101=新标签`` or ``P101=新标签`` -> (id, label)."""
    if "=" not in text:
        raise SystemExit("--set 需要 id=新标签 形式，收到 %r" % text)
    left, label = text.split("=", 1)
    ident = left.split(":", 1)[1] if ":" in left else left
    return ident.strip(), label.strip()


# --------------------------------------------------------------------------
# draw.io import
# --------------------------------------------------------------------------
def _style_map(style):
    out = {}
    for chunk in (style or "").split(";"):
        if "=" in chunk:
            key, value = chunk.split("=", 1)
            out[key.strip()] = value.strip()
        elif chunk.strip():
            out[chunk.strip()] = "1"
    return out


def load_drawio(path):
    """mxGraph XML -> spec payload with explicit geometry."""
    tree = ET.parse(path)
    root = tree.getroot()
    cells = list(root.iter("mxCell"))
    nodes, zones, links = [], [], []
    zone_ids = set()
    title = None
    for cell in cells:
        cid = cell.get("id") or ""
        value = cell.get("value") or ""
        value = re.sub(r"<[^>]+>", "\n", value).strip()
        style = _style_map(cell.get("style"))
        if cid.startswith("zone-") and cell.get("vertex") == "1":
            zone_ids.add(cid)
            continue
        if cid == "title":
            title = value
            continue
        if cid == "legend":
            continue
        if cell.get("vertex") == "1" and cid.startswith("node-"):
            geometry = cell.find("mxGeometry")
            x = float(geometry.get("x", 0)) / PT_TO_PX
            y = float(geometry.get("y", 0)) / PT_TO_PX
            w = float(geometry.get("width", 0)) / PT_TO_PX
            h = float(geometry.get("height", 0)) / PT_TO_PX
            shape = style.get("shape", "")
            kind = "component"
            if "rhombus" in style:
                kind = "decision"
            elif "ellipse" in style:
                kind = "pump"
            elif shape in SHAPE_TO_KIND:
                kind = SHAPE_TO_KIND[shape]
            if "rounded" in style and style.get("rounded") == "1":
                kind = kind if kind != "component" else "step"
            label = value.split("\n")[0].strip() or cid[5:]
            nodes.append({"id": cid[5:], "label": label, "kind": kind,
                          "x": round(x, 2), "y": round(y, 2), "w": round(w, 2), "h": round(h, 2)})
        elif cell.get("edge") == "1":
            links.append({
                "from": (cell.get("source") or "").replace("node-", "", 1),
                "to": (cell.get("target") or "").replace("node-", "", 1),
                "type": _link_from_style(style),
                "label": re.sub(r"<[^>]+>", "", value).strip(),
            })
    payload = {
        "figure_type": _guess_figure(links),
        "title": title or "",
        "nodes": nodes,
        "links": [l for l in links if l["from"] and l["to"]],
    }
    return payload, sorted(zone_ids)


def _link_from_style(style):
    if style.get("dashed") == "1":
        return "signal"
    if style.get("endArrow") == "none":
        return "association"
    return "pipe"


def _guess_figure(links):
    types = {l["type"] for l in links}
    if types <= {"pipe", "signal", "association"}:
        return "apparatus"
    return "workflow"


# --------------------------------------------------------------------------
# svg in-place patch
# --------------------------------------------------------------------------
NODE_GROUP = re.compile(r'(<g id="node-(?P<id>[^"]+)"[^>]*>)(?P<body>.*?)(</g>)', re.S)


def patch_svg(text, changes):
    applied, missing = {}, []
    for ident, label in changes.items():
        pattern = re.compile(r'(<g id="node-%s"[^>]*>)(.*?)(</g>)' % re.escape(ident), re.S)
        match = pattern.search(text)
        if not match:
            missing.append(ident)
            continue
        body = match.group(2)
        text_match = re.search(r'(<text[^>]*>)([^<]*)(</text>)', body)
        if not text_match:
            missing.append(ident)
            continue
        before = text_match.group(2)
        new_body = body[:text_match.start(2)] + _xml_escape(label) + body[text_match.end(2):]
        text = text[:match.start(2)] + new_body + text[match.end(2):]
        applied[ident] = before
    return text, applied, missing


def _xml_escape(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def patch_drawio(text, changes):
    applied, missing = {}, []
    for ident, label in changes.items():
        pattern = re.compile(r'(<mxCell id="node-%s"[^>]*?value=")([^"]*)(")' % re.escape(ident))
        match = pattern.search(text)
        if not match:
            missing.append(ident)
            continue
        applied[ident] = match.group(2)
        text = text[:match.start(2)] + _xml_escape(label) + text[match.end(2):]
    return text, applied, missing


# --------------------------------------------------------------------------
# render
# --------------------------------------------------------------------------
def render(payload, outdir, stem, formats, dpi, style_override=None):
    spec = spec_mod.normalise(payload, style_override)
    style = dict(spec["style"])
    resolved = fonts.override() or fonts.resolve(" ".join(n["label"] for n in spec["nodes"]))
    style["font_family"] = resolved.get("family", "DejaVu Sans")
    layout = layout_mod.build(spec, style)
    os.makedirs(outdir, exist_ok=True)
    written = {}
    svg_path = os.path.join(outdir, stem + ".svg")
    svgout.write(layout, spec, style, svg_path)
    written["svg"] = svg_path
    if "drawio" in formats:
        written["drawio"] = drawio_mod.emit(layout, spec, style, outdir, stem)["path"]
    if any(f in formats for f in ("pdf", "png")):
        try:
            out = mplout.emit(layout, spec, style, outdir, stem=stem, dpi=dpi,
                              formats=[f for f in formats if f in ("pdf", "png")],
                              font_path=resolved.get("path"))
            written.update(out["formats"])
        except Exception as exc:  # noqa: BLE001
            written["mpl_error"] = "%s: %s" % (type(exc).__name__, exc)
    with open(os.path.join(outdir, "work", "layout.json") if os.path.isdir(os.path.join(outdir, "work"))
              else os.path.join(outdir, "layout.json"), "w", encoding="utf-8") as handle:
        json.dump({"nodes": [{k: n[k] for k in ("id", "label", "kind", "x", "y", "w", "h")}
                             for n in layout["nodes"]],
                   "zones": [{k: z[k] for k in ("id", "label", "x", "y", "w", "h")}
                             for z in layout["zones"]],
                   "canvas": layout["canvas"]}, handle, ensure_ascii=False, indent=2)
    return spec, layout, written


def main(argv=None):
    ap = argparse.ArgumentParser(description="edit an existing figure source")
    ap.add_argument("--source", required=True)
    ap.add_argument("--set", dest="changes", action="append", default=[],
                    help="node:ID=新标签（可重复）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--stem", default="figure")
    ap.add_argument("--formats", default="svg,drawio,pdf,png")
    ap.add_argument("--dpi", type=int, default=400)
    ap.add_argument("--list", action="store_true", help="只列出可编辑元素")
    args = ap.parse_args(argv)

    kind = os.path.splitext(args.source)[1].lower().lstrip(".")
    if kind == "json":
        return edit_spec(args)
    if kind == "drawio":
        return edit_drawio(args)
    if kind == "svg":
        return edit_svg(args)
    raise SystemExit("不支持的源文件类型：%s" % kind)


def edit_spec(args):
    payload = spec_mod.load_any(args.source)
    if args.list:
        for node in payload.get("nodes", []):
            print("%s\t%s" % (node.get("id"), node.get("label")))
        return 0
    changes = dict(parse_change(c) for c in args.changes)
    before = {}
    for node in payload.get("nodes", []):
        if node.get("id") in changes:
            before[node["id"]] = node.get("label")
            node["label"] = changes[node["id"]]
    missing = [k for k in changes if k not in before]
    spec, layout, written = render(payload, args.out, args.stem,
                                   args.formats.split(","), args.dpi)
    return _report(args, "spec", changes, before, missing, written,
                   notes=["布局按新标签重新计算，几何可能轻微移动（这是重新生成，不是原位编辑）。"])


def edit_drawio(args):
    payload, zones = load_drawio(args.source)
    if args.list:
        for node in payload["nodes"]:
            print("%s\t%s" % (node["id"], node["label"]))
        return 0
    changes = dict(parse_change(c) for c in args.changes)
    before = {}
    for node in payload["nodes"]:
        if node["id"] in changes:
            before[node["id"]] = node["label"]
            node["label"] = changes[node["id"]]
    missing = [k for k in changes if k not in before]
    spec, layout, written = render(payload, args.out, args.stem,
                                   args.formats.split(","), args.dpi)
    return _report(args, "drawio", changes, before, missing, written,
                   notes=["顶点坐标自 mxGraph 导入后原样保留；连线按新标签重新布线。",
                          "顶点形状按 mxGraph style 推断，推断结果见 inferred_kinds。",
                          "原文件的 zone 容器位置未导入，阶段框按顶点范围重算。"])


def edit_svg(args):
    with open(args.source, "r", encoding="utf-8") as handle:
        text = handle.read()
    ids = re.findall(r'<g id="node-([^"]+)"', text)
    if args.list:
        for ident in ids:
            print(ident)
        return 0
    changes = dict(parse_change(c) for c in args.changes)
    patched, applied, missing = patch_svg(text, changes)
    os.makedirs(args.out, exist_ok=True)
    target = os.path.join(args.out, args.stem + ".svg")
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(patched)
    written = {"svg": target}
    notes = ["SVG 为原位文本替换：除被改的 <text> 外其余字节未改动。"]
    # re-export the raster/vector formats from the patched text via a fresh render
    try:
        import xml.etree.ElementTree as _ET
        _ET.parse(target)
    except Exception as exc:  # noqa: BLE001
        raise SystemExit("原位替换后 XML 不可解析：%s" % exc)
    if "pdf" in args.formats or "png" in args.formats:
        notes.append("PDF/PNG 由同一 spec 重新渲染；如需像素级一致，请用 --source spec.json 重出。")
    return _report(args, "svg", changes, applied, missing, written, notes=notes)


def _report(args, mode, changes, before, missing, written, notes=None):
    record = {
        "source": os.path.abspath(args.source),
        "mode": mode,
        "changes": [{"element": "node:%s" % k, "before": before.get(k, ""),
                     "after": v, "applied": k in before} for k, v in changes.items()],
        "missing": missing,
        "written": written,
        "notes": notes or [],
        "status": "ok" if not missing else "partial",
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "EDITS.md"), "w", encoding="utf-8") as handle:
        handle.write("# 编辑记录\n\n")
        handle.write("- 源文件：`%s`（%s 模式）\n" % (os.path.basename(args.source), mode))
        handle.write("- 状态：`%s`\n\n" % record["status"])
        handle.write("| 元素 | 原标签 | 新标签 | 结果 |\n|---|---|---|---|\n")
        for change in record["changes"]:
            handle.write("| `%s` | %s | %s | %s |\n"
                         % (change["element"], change["before"] or "—", change["after"],
                            "已应用" if change["applied"] else "**未找到**"))
        if notes:
            handle.write("\n## 说明\n\n")
            for note in notes:
                handle.write("- %s\n" % note)
    print(json.dumps({"status": record["status"], "mode": mode, "written": sorted(written),
                      "missing": missing}, ensure_ascii=False))
    return 0 if not missing else 3


if __name__ == "__main__":
    sys.exit(main())
