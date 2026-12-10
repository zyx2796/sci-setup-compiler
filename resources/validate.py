"""Checks for experimental-setup / workflow / roadmap figures.

Three families, in order of how much they matter:

* ``grounded``  -- every part, step, value and pipe can be traced to a sentence
  in the material.  A part that exists only in the model's imagination is the
  most damaging defect in this topic, so this family can block.
* ``semantics`` -- plate order, step numbering, direction of flow, loops, waste
  outlets, stage completeness, interface alignment.  A figure that is traceable
  but draws the flow backwards is still wrong, so the hard ones block and the
  soft ones only hint.
* ``export``    -- editable text, ids, canvas bounds, overflow, embedded fonts,
  dpi, real draw.io connectors, and a live edit round-trip.

Every check returns a dict with id / group / level / ok / detail so the report
can quote the reason instead of a boolean.

Usage:
    python validate.py --out /app/output --material work/materials.txt \
        --case /input/case.json
"""

import argparse
import json
import os
import re
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if __package__ in (None, ""):
    import types
    pkg = types.ModuleType("setuplib")
    pkg.__path__ = [os.path.join(HERE, "setuplib")]
    sys.modules["setuplib"] = pkg

from setuplib import geom, parts  # noqa: E402

STOP_TOKENS = {"的", "与", "和", "及", "或", "以", "上", "下", "内", "中", "后", "前",
               "the", "and", "of", "in", "to", "for", "with", "a", "an"}


def norm(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text))).strip()


def tight(text):
    return re.sub(r"[\s,，;；:：、.。()（）\[\]【】\-—_/]", "", norm(text)).lower()


def tokens(text):
    raw = re.split(r"[\s,，;；:：、.。()（）\[\]【】/|]+", norm(text))
    return [t for t in raw if t and t.lower() not in STOP_TOKENS]


def check(cid, group, level, ok, detail):
    return {"id": cid, "group": group, "level": level, "ok": bool(ok), "detail": detail}


# --------------------------------------------------------------------------
# context
# --------------------------------------------------------------------------
class Ctx(object):
    def __init__(self, out, material, case, spec, layout, emit):
        self.out = out
        self.material = material or ""
        self.case = case or {}
        self.spec = spec or {}
        self.layout = layout or {}
        self.emit = emit or {}
        self.nodes = {n["id"]: n for n in self.layout.get("nodes", [])}
        self.edges = self.layout.get("edges", [])
        self.zones = self.layout.get("zones", [])
        self.files = {}
        for name in os.listdir(out) if os.path.isdir(out) else []:
            path = os.path.join(out, name)
            if os.path.isfile(path):
                self.files[name] = path
        self.svg_text = ""
        svg = self.files.get("figure.svg")
        if svg:
            with open(svg, "r", encoding="utf-8") as handle:
                self.svg_text = handle.read()


def ground_state(label, ctx):
    """exact / partial / ungrounded for a label.

    Equipment tags (P-101) and descriptive words are judged separately: a tag
    that exists in the material does not license an invented device name next to
    it.  "H-101 微波消解仪" where the material says "预热器" is a fabrication, not
    a near miss.
    """
    if not ctx.material:
        return "no_material"
    lbl = norm(label)
    if tight(lbl) and tight(lbl) in tight(ctx.material):
        return "exact"
    words = [t for t in tokens(lbl) if not parts.TAG_RE.match(t)]
    tags = [t for t in tokens(lbl) if parts.TAG_RE.match(t)]
    found = [t for t in words if tight(t) and tight(t) in tight(ctx.material)]
    tag_found = [t for t in tags if tight(t) in tight(ctx.material)]
    if words and len(found) < len(words):
        return "ungrounded"
    if len(tag_found) < len(tags):
        return "partial"
    return "exact"


def quote_in_material(quote, ctx):
    if not quote:
        return False
    return tight(quote)[:60] in tight(ctx.material) if tight(quote) else False


# --------------------------------------------------------------------------
# checks: grounded
# --------------------------------------------------------------------------
def grounded_checks(ctx):
    out = []
    ungrounded, partial = [], []
    for node in ctx.nodes.values():
        state = ground_state(node["label"], ctx)
        quote = (node.get("source") or {}).get("quote", "")
        if state == "ungrounded" and not quote_in_material(quote, ctx):
            ungrounded.append(node["label"])
        elif state == "partial":
            partial.append(node["label"])
    out.append(check("parts_grounded", "grounded", "block", not ungrounded,
                     "全部 %d 个部件/步骤都能回到材料" % len(ctx.nodes) if not ungrounded
                     else "以下标签在材料中找不到，也没有可核对的原文：%s" % "、".join(ungrounded[:6])))
    out.append(check("labels_partial_match", "grounded", "hint", not partial,
                     "无部分匹配标签" if not partial
                     else "以下标签只能部分匹配材料（可能是概括性命名）：%s" % "、".join(partial[:6])))

    bad_quotes, no_quote = [], []
    for edge in ctx.edges:
        link = next((l for l in ctx.spec.get("links", []) if l["id"] == edge["id"]), None)
        if not link:
            continue
        quote = (link.get("source") or {}).get("quote", "")
        if not quote:
            no_quote.append("%s→%s" % (edge["from"], edge["to"]))
        elif not quote_in_material(quote, ctx):
            bad_quotes.append("%s→%s" % (edge["from"], edge["to"]))
    out.append(check("links_traceable", "grounded", "block", not bad_quotes,
                     "全部 %d 条连线都有可在材料中查到的原句" % len(ctx.edges) if not bad_quotes
                     else "以下连线的原句在材料中查不到：%s" % "、".join(bad_quotes[:6])))
    out.append(check("links_have_quote", "grounded", "hint", not no_quote,
                     "每条连线都标了原句" if not no_quote
                     else "%d 条连线未标原句：%s" % (len(no_quote), "、".join(no_quote[:6]))))

    bad_values = []
    for node in ctx.nodes.values():
        text = node.get("label", "") + " " + " ".join(node.get("detail_lines") or [])
        number, unit = parts.spec_value(text)
        if number is None:
            continue
        needle = ("%g" % number)
        if needle not in norm(ctx.material):
            bad_values.append("%s（%s %s）" % (node["label"], needle, unit or ""))
    out.append(check("values_grounded", "grounded", "block", not bad_values,
                     "图中标注的数值都能在材料中找到" if not bad_values
                     else "以下数值在材料中找不到：%s" % "、".join(bad_values[:6])))
    return out


# --------------------------------------------------------------------------
# checks: semantics
# --------------------------------------------------------------------------
def semantic_checks(ctx):
    out = []
    figure = ctx.spec.get("figure_type", "apparatus")
    orders = {n["id"]: (n.get("value"), i) for i, n in enumerate(ctx.nodes.values())}
    spec_orders = {}
    for i, node in enumerate(ctx.spec.get("nodes", [])):
        spec_orders[node["id"]] = (node.get("order"), i)

    # ---- numbering -------------------------------------------------------
    if figure == "workflow":
        numbered = [(nid, o) for nid, (o, _i) in spec_orders.items() if o is not None]
        numbers = sorted(o for _nid, o in numbered)
        dupes = sorted({o for o in numbers if numbers.count(o) > 1})
        expected = list(range(1, len(numbers) + 1))
        continuous = numbers == expected
        out.append(check("step_numbering_continuous", "semantics", "block",
                         continuous and not dupes,
                         "编号 1..%d 连续无重复" % len(numbers) if continuous and not dupes
                         else "编号不连续或有重复：实际 %s%s"
                              % (numbers[:12], ("，重复 %s" % dupes) if dupes else "")))
        # numbering follows the paragraph, not the model's taste
        positions, missing = [], []
        material_flat = norm(ctx.material)
        for nid, order in numbered:
            spec_node = next((n for n in ctx.spec.get("nodes", []) if n["id"] == nid), {})
            quote = (spec_node.get("source") or {}).get("quote", "")
            hit = None
            if quote:
                idx = material_flat.find(norm(quote)[:18])
                if idx >= 0:
                    hit = idx
            if hit is None:
                # numbers and units repeat all over a methods section; only
                # distinctive words are used as an order signal
                for token in tokens(ctx.nodes[nid]["label"]):
                    if len(token) < 2 or re.match(r"^[0-9.]+", token) or parts.has_unit(token):
                        continue
                    idx = material_flat.find(norm(token))
                    if idx >= 0:
                        hit = idx if hit is None else min(hit, idx)
            if hit is None:
                missing.append(ctx.nodes[nid]["label"])
            else:
                positions.append((order, hit))
        inversions = [(a, b) for (a, pa), (b, pb) in zip(sorted(positions), sorted(positions)[1:])
                      if pa > pb]
        out.append(check("step_numbering_matches_text", "semantics", "hint", not inversions,
                         "编号顺序与材料出现顺序一致" if not inversions
                         else "编号顺序与材料出现顺序不一致（%d 处），材料可能并非按步骤书写" % len(inversions)))
    else:
        out.append(check("step_numbering_continuous", "semantics", "info", True,
                         "非流程类图，编号非必需"))

    # ---- direction -------------------------------------------------------
    backward = []
    for edge in ctx.edges:
        so = spec_orders.get(edge["from"], (None, 0))[0]
        do = spec_orders.get(edge["to"], (None, 0))[0]
        if so is None or do is None:
            continue
        if edge["type"] in ("loop",):
            if do >= so:
                backward.append("%s→%s（回边却指向更晚的步骤）" % (edge["from"], edge["to"]))
        elif edge["type"] in ("sequence", "yes", "next_stage", "parallel", "terminate"):
            if do < so:
                backward.append("%s→%s（前进边却指回更早的步骤）" % (edge["from"], edge["to"]))
    # apparatus: zone order
    zone_order = {z["id"]: i for i, z in enumerate(ctx.zones)}
    for edge in ctx.edges:
        a = ctx.nodes.get(edge["from"], {}).get("zone")
        b = ctx.nodes.get(edge["to"], {}).get("zone")
        if a in zone_order and b in zone_order and edge["type"] not in (
                "loop", "reflux", "signal", "control", "sampling", "dependency", "data_link"):
            if zone_order[b] < zone_order[a]:
                backward.append("%s→%s（逆着单元顺序走）" % (edge["from"], edge["to"]))
    out.append(check("flow_direction_consistent", "semantics", "block", not backward,
                     "连线方向与步骤/单元顺序一致" if not backward
                     else "方向矛盾：%s" % "；".join(backward[:5])))

    # ---- loops / parallel / waste ---------------------------------------
    text = norm(ctx.material)
    back_edges = [e for e in ctx.edges if e["route"] == "back" or e["type"] in ("loop", "reflux")]
    if figure == "route":
        out.append(check("loop_present", "semantics", "info", True,
                         "技术路线图按阶段推进，不表达回流"))
    elif any(cue in text for cue in parts.LOOP_CUES):
        out.append(check("loop_present", "semantics", "block", bool(back_edges),
                         "材料提到回流/循环，图中已画出 %d 条回边" % len(back_edges) if back_edges
                         else "材料提到回流/循环，但图中没有回边"))
    else:
        out.append(check("loop_present", "semantics", "info", True, "材料未提回流"))

    if any(cue in text for cue in parts.WASTE_CUES):
        sinks = [n for n in ctx.nodes.values() if n["kind"] in ("waste", "vent")]
        out.append(check("waste_outlet_present", "semantics", "hint", bool(sinks),
                         "材料提到废料/尾气，图中已画出口" if sinks
                         else "材料提到废料/尾气，但图中没有废料/尾气出口"))
    else:
        out.append(check("waste_outlet_present", "semantics", "info", True, "材料未提废料"))

    note_text = norm(" ".join(ctx.spec.get("notes", [])))
    if any(cue in text for cue in parts.PARALLEL_CUES):
        parallel = [e for e in ctx.edges if e["type"] == "parallel"] or \
                   [n for n in ctx.nodes.values() if n.get("branch")] or \
                   [1 for cue in parts.PARALLEL_CUES if cue in note_text]
        out.append(check("parallel_declared", "semantics", "hint", bool(parallel),
                         "材料提到并行，图中已表达（分支或脚注）" if parallel
                         else "材料提到「同时/分别/并行」，但图中没有并行支路，也没有脚注说明"))
    else:
        out.append(check("parallel_declared", "semantics", "info", True, "材料未提并行"))

    # ---- control loop closed --------------------------------------------
    controllers = [n for n in ctx.nodes.values() if n["kind"] in ("controller", "instrument")]
    open_loops = []
    for ctrl in controllers:
        has_in = any(e["to"] == ctrl["id"] for e in ctx.edges)
        has_out = any(e["from"] == ctrl["id"] for e in ctx.edges)
        if not (has_in and has_out):
            open_loops.append(ctrl["label"])
    out.append(check("control_loop_closed", "semantics", "hint", not open_loops,
                     "控制回路的入口与出口都在图内" if not open_loops and controllers
                     else ("控制器缺少入口或出口：%s" % "、".join(open_loops) if open_loops
                           else "图中无控制器，跳过")))

    # ---- stage completeness --------------------------------------------
    if figure == "route":
        incomplete = []
        for zone in ctx.layout.get("zones", []):
            spec_zone = next((z for z in ctx.spec.get("zones", []) if z["id"] == zone["id"]), {})
            if not all(spec_zone.get(k) for k in ("goal", "method", "output")):
                incomplete.append(zone["label"])
        out.append(check("stage_complete", "semantics", "block", not incomplete,
                         "每个阶段都写了目标、方法、产出" if not incomplete
                         else "以下阶段缺少目标/方法/产出：%s" % "、".join(incomplete)))
        milestones = [n for n in ctx.nodes.values() if n["kind"] in ("milestone", "checkpoint")]
        out.append(check("milestones_present", "semantics", "hint", bool(milestones),
                         "图中标了 %d 个里程碑" % len(milestones) if milestones
                         else "技术路线图没有里程碑节点"))
    else:
        out.append(check("stage_complete", "semantics", "info", True, "非技术路线图"))

    # ---- geometry: interfaces and crossings ----------------------------
    misaligned = []
    for edge in ctx.edges:
        target = ctx.nodes.get(edge["to"])
        if not target:
            continue
        point = edge["points"][-1]
        on_x = abs(point[0] - target["x"]) < 2.0 or abs(point[0] - (target["x"] + target["w"])) < 2.0
        on_y = abs(point[1] - target["y"]) < 2.0 or abs(point[1] - (target["y"] + target["h"])) < 2.0
        if not (on_x or on_y):
            misaligned.append("%s→%s" % (edge["from"], edge["to"]))
    out.append(check("interface_attached", "semantics", "block", not misaligned,
                     "所有连线端点都落在目标部件边界上" if not misaligned
                     else "端点没接到目标边界：%s" % "、".join(misaligned[:6])))

    crossings = []
    for edge in ctx.edges:
        for a, b in zip(edge["points"], edge["points"][1:]):
            for node in ctx.nodes.values():
                if node["id"] in (edge["from"], edge["to"]):
                    continue
                left, right = node["x"] - 2, node["x"] + node["w"] + 2
                top, bottom = node["y"] - 2, node["y"] + node["h"] + 2
                if abs(a[1] - b[1]) < 0.6 and top <= a[1] <= bottom and min(a[0], b[0]) < right and max(a[0], b[0]) > left:
                    crossings.append("%s→%s 穿过 %s" % (edge["from"], edge["to"], node["label"]))
                elif abs(a[0] - b[0]) < 0.6 and left <= a[0] <= right and min(a[1], b[1]) < bottom and max(a[1], b[1]) > top:
                    crossings.append("%s→%s 穿过 %s" % (edge["from"], edge["to"], node["label"]))
    out.append(check("no_edge_through_node", "semantics", "block", not crossings,
                     "没有连线穿过部件" if not crossings else "穿框：%s" % "；".join(crossings[:5])))

    # ---- legend ---------------------------------------------------------
    items = ctx.spec.get("legend", [])
    kinds_drawn = {parts.kind_spec(n["kind"])[3] for n in ctx.nodes.values()}
    kinds_legend = {i.get("label") for i in items if i.get("kind") == "node"}
    link_drawn = {parts.link_label(e["type"]) for e in ctx.edges}
    link_legend = {i.get("label") for i in items if i.get("kind") == "edge"}
    missing_kinds = sorted(kinds_drawn - kinds_legend)
    out.append(check("legend_covers_kinds", "semantics", "block", not missing_kinds,
                     "图例覆盖全部 %d 类实体" % len(kinds_drawn) if not missing_kinds
                     else "图例缺实体类型：%s" % "、".join(missing_kinds)))
    missing_links = sorted(x for x in link_drawn - link_legend if x)
    out.append(check("legend_covers_links", "semantics", "block", not missing_links,
                     "图例覆盖全部连线语义" if not missing_links
                     else "图例缺连线语义：%s" % "、".join(missing_links)))
    media_drawn = {parts.medium_spec(e["medium"])["label"] for e in ctx.edges
                   if e.get("medium") not in ("", "none", None)}
    media_legend = {i.get("label") for i in items if i.get("kind") == "edge"}
    missing_media = sorted(media_drawn - media_legend)
    out.append(check("legend_covers_media", "semantics", "hint", not missing_media,
                     "介质全部有图例" if not missing_media
                     else "图例缺介质：%s" % "、".join(missing_media)))
    return out


# --------------------------------------------------------------------------
# checks: export
# --------------------------------------------------------------------------
def export_checks(ctx):
    out = []
    svg = ctx.svg_text
    out.append(check("svg_present", "export", "block", bool(svg), "SVG 已生成" if svg else "缺 SVG"))

    if svg:
        text_count = len(re.findall(r"<text\b", svg))
        out.append(check("svg_text_editable", "export", "block", text_count >= len(ctx.nodes),
                         "SVG 含 %d 个可编辑 <text>，文字未转曲" % text_count if text_count >= len(ctx.nodes)
                         else "SVG 只有 %d 个 <text>，少于节点数 %d：部分文字可能被转成了路径"
                              % (text_count, len(ctx.nodes))))
        missing_ids = [n["id"] for n in ctx.nodes.values() if ('id="node-%s"' % n["id"]) not in svg]
        out.append(check("svg_ids_complete", "export", "block", not missing_ids,
                         "每个部件都有稳定 id" if not missing_ids
                         else "缺 id：%s" % "、".join(missing_ids[:6])))
        rel_count = len(re.findall(r'data-relation="', svg))
        out.append(check("svg_relations_annotated", "export", "hint", rel_count >= len(ctx.edges),
                         "连线带 data-relation 语义（%d 条）" % rel_count if rel_count >= len(ctx.edges)
                         else "只有 %d 条连线带语义属性，共 %d 条" % (rel_count, len(ctx.edges))))

        box = re.search(r'viewBox="0 0 ([0-9.]+) ([0-9.]+)"', svg)
        if box:
            cw, ch = float(box.group(1)), float(box.group(2))
            outside = []
            for node in ctx.nodes.values():
                if node["x"] < 0 or node["y"] < 0 or node["x"] + node["w"] > cw or node["y"] + node["h"] > ch:
                    outside.append(node["label"])
            out.append(check("content_in_canvas", "export", "block", not outside,
                             "全部部件在画布内（%.0f x %.0f）" % (cw, ch) if not outside
                             else "超出画布：%s" % "、".join(outside[:6])))

        overflow = []
        for node in ctx.nodes.values():
            size = float(node.get("size") or 9.0)
            width = node["w"] - 8.0
            if node.get("symbol_w"):
                width = node["w"] - node["symbol_w"] - 12.0
            for line in list(node.get("lines") or []) + list(node.get("detail_lines") or []):
                need = geom.text_width(line, size if line in (node.get("lines") or []) else size * 0.82)
                if need > width:
                    overflow.append("%s（需要 %.0fpt，可用 %.0fpt）" % (line, need, width))
        out.append(check("text_inside_box", "export", "block", not overflow,
                         "所有标签在框内" if not overflow else "文字溢出：%s" % "；".join(overflow[:5])))

    pdf = ctx.files.get("figure.pdf")
    if pdf:
        with open(pdf, "rb") as handle:
            raw = handle.read()
        fonts = raw.count(b"/FontFile2") + raw.count(b"/FontFile3")
        # the pure-stdlib backend has no font file to embed: base14 is used and the
        # CJK labels live in the SVG.  Recorded as a hint, not hidden as a block.
        plain_pdf = bool((ctx.emit.get("plain") or {}).get("pdf"))
        out.append(check("pdf_fonts_embedded", "export",
                         "hint" if plain_pdf and not fonts else "block", fonts > 0,
                         "PDF 嵌入 %d 个字体流，文字可选中" % fonts if fonts
                         else "PDF 没有嵌入字体流：换机器打开可能变方框"))
    else:
        out.append(check("pdf_fonts_embedded", "export", "hint", False, "未生成 PDF"))

    png = ctx.files.get("figure.png")
    if png:
        try:
            from PIL import Image
            with Image.open(png) as img:
                px = img.size
                dpi = img.info.get("dpi", (0, 0))[0]
            out.append(check("png_resolution", "export", "block", round(dpi) >= 299 and min(px) >= 800,
                             "PNG %dx%d @%d dpi" % (px[0], px[1], round(dpi)) if round(dpi) >= 299
                             else "PNG 只有 %d dpi（%dx%d），低于投稿要求的 300 dpi" % (round(dpi), px[0], px[1])))
        except Exception as exc:  # noqa: BLE001
            out.append(check("png_resolution", "export", "hint", False, "PNG 无法读取：%s" % exc))
    else:
        out.append(check("png_resolution", "export", "hint", False, "未生成 PNG"))

    drawio = ctx.files.get("figure.drawio")
    if drawio:
        try:
            tree = ET.parse(drawio)
            cells = list(tree.getroot().iter("mxCell"))
            connectors = [c for c in cells if c.get("edge") == "1"]
            real = [c for c in connectors if c.get("source") and c.get("target")]
            out.append(check("drawio_valid", "export", "block", True, "draw.io XML 可解析"))
            out.append(check("drawio_connectors", "export", "block", len(real) == len(ctx.edges),
                             "%d 条连线全部是带 source/target 的真连接线" % len(real)
                             if len(real) == len(ctx.edges)
                             else "draw.io 有 %d 条真连接线，应为 %d 条（有边被降级成折线）"
                                  % (len(real), len(ctx.edges))))
            ids = {c.get("id") for c in cells}
            missing = [n["id"] for n in ctx.nodes.values() if ("node-%s" % n["id"]) not in ids]
            out.append(check("drawio_vertices_complete", "export", "block", not missing,
                             "全部部件都是独立顶点" if not missing
                             else "缺顶点：%s" % "、".join(missing[:6])))
        except Exception as exc:  # noqa: BLE001
            out.append(check("drawio_valid", "export", "block", False, "drawio 解析失败：%s" % exc))
    else:
        out.append(check("drawio_valid", "export", "hint", False, "未生成 drawio 源文件"))

    # ---- live edit round-trip -------------------------------------------
    out.append(edit_roundtrip(ctx))
    return out


def edit_roundtrip(ctx):
    """Actually open the generated source, rename one label, and re-export.

    A figure that claims to be editable but cannot survive a one-word change is
    not editable, so this check runs the edit script instead of asserting it.
    """
    drawio = ctx.files.get("figure.drawio")
    if not drawio:
        return check("edit_roundtrip", "export", "hint", False, "没有 drawio 源文件可供编辑验证")
    probe = os.path.join(ctx.out, "work", "edit_probe")
    os.makedirs(probe, exist_ok=True)
    try:
        node = next(n for n in ctx.nodes.values() if n["kind"] not in ("waste", "vent"))
    except StopIteration:
        return check("edit_roundtrip", "export", "hint", False, "没有合适的节点做编辑验证")
    new_label = node["label"] + "·改"
    cmd = [sys.executable, os.path.join(HERE, "edit.py"), "--source", drawio,
           "--set", "node:%s=%s" % (node["id"], new_label), "--out", probe,
           "--stem", "figure", "--formats", "svg,pdf,png"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    except Exception as exc:  # noqa: BLE001
        return check("edit_roundtrip", "export", "hint", False, "编辑脚本超时：%s" % exc)
    svg_out = os.path.join(probe, "figure.svg")
    ok = proc.returncode == 0 and os.path.isfile(svg_out)
    detail = "改 `%s` → `%s` 后重导出成功" % (node["label"], new_label)
    if ok:
        with open(svg_out, "r", encoding="utf-8") as handle:
            text = handle.read()
        if new_label not in text:
            ok, detail = False, "重导出的 SVG 里找不到新标签"
        elif node["label"] in text.replace(new_label, ""):
            ok, detail = False, "旧标签仍残留在重导出的图里"
    else:
        detail = "编辑脚本失败：%s" % (proc.stderr or proc.stdout or "")[:160]
    return check("edit_roundtrip", "export", "block", ok, detail)


# --------------------------------------------------------------------------
# contract
# --------------------------------------------------------------------------
def contract_checks(ctx):
    out = []
    result_path = ctx.files.get("result.json")
    if not result_path:
        out.append(check("result_json_present", "export", "block", False, "缺 result.json"))
        return out
    with open(result_path, "r", encoding="utf-8") as handle:
        try:
            result = json.load(handle)
        except json.JSONDecodeError as exc:
            out.append(check("result_json_present", "export", "block", False, "result.json 不是合法 JSON：%s" % exc))
            return out
    out.append(check("result_json_present", "export", "block", True, "result.json 可解析"))
    contract = (ctx.case.get("output_contract") or {}) if isinstance(ctx.case, dict) else {}
    fields = list(contract.keys()) if isinstance(contract, dict) else list(contract or [])
    missing = [f for f in fields if f not in result]
    out.append(check("contract_fields", "export", "block", not missing,
                     "合同 %d 个字段全部落实" % len(fields) if not missing and fields
                     else ("缺字段：%s" % "、".join(missing[:8]) if missing else "案例未声明 output_contract")))
    case_id = ctx.case.get("case_id") if isinstance(ctx.case, dict) else None
    if case_id:
        out.append(check("case_id_kept", "export", "block", result.get("case_id") == case_id,
                         "case_id 与输入一致" if result.get("case_id") == case_id
                         else "result.json 的 case_id=%r，输入是 %r" % (result.get("case_id"), case_id)))
    return out


# --------------------------------------------------------------------------
def run(out, material, case, spec, layout, emit):
    ctx = Ctx(out, material, case, spec, layout, emit)
    checks = []
    checks += grounded_checks(ctx)
    checks += semantic_checks(ctx)
    checks += export_checks(ctx)
    checks += contract_checks(ctx)
    blocked = [c for c in checks if c["level"] == "block" and not c["ok"]]
    hints = [c for c in checks if c["level"] == "hint" and not c["ok"]]
    summary = {
        "total": len(checks),
        "passed": sum(1 for c in checks if c["ok"]),
        "blocked": len(blocked),
        "hints": len(hints),
        "status": "blocked" if blocked else ("ok" if not hints else "ok_with_hints"),
        "blocked_ids": [c["id"] for c in blocked],
        "hint_ids": [c["id"] for c in hints],
    }
    return {"checks": checks, "summary": summary}


def main(argv=None):
    ap = argparse.ArgumentParser(description="validate a rendered setup figure")
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default="", help="where checks.json goes; defaults to <out>/work")
    ap.add_argument("--material", default="")
    ap.add_argument("--case", default="")
    ap.add_argument("--spec", default="")
    ap.add_argument("--layout", default="")
    ap.add_argument("--emit", default="")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    work = os.path.abspath(args.work) if args.work else os.path.join(args.out, "work")

    def _stage(name):
        """Same tolerance as finalize.py: <out>/work is a legitimate location."""
        for base in (work, os.path.join(args.out, "work")):
            path = os.path.join(base, name)
            if os.path.isfile(path):
                return path
        return os.path.join(work, name)

    spec_path = args.spec or _stage("spec.normalized.json")
    layout_path = args.layout or _stage("layout.json")
    emit_path = args.emit or _stage("emit.json")

    spec = json.load(open(spec_path, encoding="utf-8")) if os.path.isfile(spec_path) else {}
    layout = json.load(open(layout_path, encoding="utf-8")) if os.path.isfile(layout_path) else {}
    emit = json.load(open(emit_path, encoding="utf-8")) if os.path.isfile(emit_path) else {}
    case = json.load(open(args.case, encoding="utf-8")) if args.case and os.path.isfile(args.case) else {}
    material = ""
    if args.material and os.path.isfile(args.material):
        with open(args.material, "r", encoding="utf-8", errors="replace") as handle:
            material = handle.read()
    if not material:
        # scan_inputs.py leaves the joined material in work/; fall back to it so a
        # forgotten --material does not turn every quote into "not traceable".
        for candidate in (os.path.join(work, "materials.txt"),
                          os.path.join(args.out, "materials.txt")):
            if os.path.isfile(candidate):
                with open(candidate, "r", encoding="utf-8", errors="replace") as handle:
                    material = handle.read()
                break

    report = run(args.out, material, case, spec, layout, emit)
    os.makedirs(work, exist_ok=True)
    with open(os.path.join(work, "checks.json"), "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    if not args.quiet:
        print(json.dumps(report["summary"], ensure_ascii=False))
    return 0 if report["summary"]["status"] != "blocked" else 2


if __name__ == "__main__":
    sys.exit(main())
