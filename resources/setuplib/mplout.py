"""matplotlib backend: PDF (TrueType-embedded, selectable text) and PNG.

The SVG writer is the reference implementation; this backend must produce the
same figure, not a similar one.  So the shape library is mirrored one-to-one
and the same layout object is consumed.
"""

import math
import os

from . import geom, parts
from .svgout import PALETTE, INK, MUTED, RULE, ZONE_FILL, DASH, _encoding_color

LINESTYLES = {
    "": "solid",
    "dashed": (0, (4.2, 2.6)),
    "dotted": (0, (1.2, 2.2)),
    "dashdot": (0, (6.0, 2.4, 1.2, 2.4)),
}


def _import():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import patches
    from matplotlib.font_manager import FontProperties
    return matplotlib, plt, patches, FontProperties


def _color(slot):
    return PALETTE.get(int(slot) if slot is not None else 0, PALETTE[0])


def _dash(dash):
    return LINESTYLES.get(dash, "solid")


def _pts(points):
    return [p for p in points]


def shape_patch(patches, shape, x, y, w, h, face, edge, lw, ls="solid", zorder=3):
    """One patch per shape, drawn inside the box (x, y, w, h)."""
    common = dict(facecolor=face, edgecolor=edge, linewidth=lw, linestyle=ls, zorder=zorder)
    if shape in ("rect", "container", "column"):
        return [patches.Rectangle((x, y), w, h, **common)]
    if shape in ("roundrect", "note"):
        r = min(8.0, h / 2.0, w / 2.0)
        return [patches.FancyBboxPatch((x + r, y + r), max(w - 2 * r, 0.1), max(h - 2 * r, 0.1),
                                       boxstyle="round,pad=%s,rounding_size=%s" % (_f(r), _f(r)),
                                       mutation_aspect=1.0, **common)]
    if shape == "stadium":
        r = h / 2.0
        return [patches.FancyBboxPatch((x + r, y + r), max(w - 2 * r, 0.1), max(h - 2 * r, 0.1),
                                       boxstyle="round,pad=%s,rounding_size=%s" % (_f(r), _f(r)),
                                       **common)]
    if shape == "diamond":
        return [patches.Polygon([(x + w / 2, y), (x + w, y + h / 2), (x + w / 2, y + h), (x, y + h / 2)],
                                closed=True, **common)]
    if shape == "hexagon":
        cut = w * 0.18
        return [patches.Polygon([(x + cut, y), (x + w - cut, y), (x + w, y + h / 2),
                                 (x + w - cut, y + h), (x + cut, y + h), (x, y + h / 2)],
                                closed=True, **common)]
    if shape == "trapezoid":
        cut = w * 0.12
        return [patches.Polygon([(x + cut, y), (x + w - cut, y), (x + w, y + h), (x, y + h)],
                                closed=True, **common)]
    if shape in ("circle", "pump"):
        r = min(w, h) / 2.0
        out = [patches.Circle((x + w / 2, y + h / 2), r, **common)]
        if shape == "pump":
            r2 = r * 0.62
            out.append(patches.Circle((x + w / 2, y + h / 2), r2, facecolor="none",
                                      edgecolor=edge, linewidth=0.9, zorder=zorder + 1))
            out.append(patches.Polygon([(x + w / 2 - r * 0.28, y + h / 2 - r * 0.3),
                                        (x + w / 2 + r * 0.42, y + h / 2),
                                        (x + w / 2 - r * 0.28, y + h / 2 + r * 0.3)],
                                       closed=True, facecolor=edge, edgecolor="none", zorder=zorder + 2))
        return out
    if shape == "ellipse":
        return [patches.Ellipse((x + w / 2, y + h / 2), w, h, **common)]
    if shape == "cylinder":
        ry = min(h * 0.12, 9.0)
        body = patches.FancyBboxPatch((x + 3, y + ry), max(w - 6, 0.1), max(h - 2 * ry, 0.1),
                                      boxstyle="round,pad=0.1,rounding_size=1.5", **common)
        top = patches.Ellipse((x + w / 2, y + ry), w, 2 * ry, facecolor=face, edgecolor=edge,
                              linewidth=0.9, zorder=zorder + 1)
        return [body, top]
    if shape == "flask":
        neck = w * 0.34
        body_h = h * 0.62
        poly = patches.Polygon([(x + (w - neck) / 2, y), (x + (w + neck) / 2, y),
                                (x + (w + neck) / 2, y + h - body_h), (x + w, y + h),
                                (x, y + h), (x + (w - neck) / 2, y + h - body_h)],
                               closed=True, **common)
        return [poly]
    if shape == "valve":
        poly = patches.Polygon([(x, y), (x + w / 2, y + h / 2), (x, y + h), (x + w, y),
                                (x + w, y + h)], closed=True, **common)
        return [poly]
    if shape == "waste":
        mouth = w * 0.86
        return [patches.Polygon([(x + (w - mouth) / 2, y), (x + (w + mouth) / 2, y),
                                 (x + w * 0.9, y + h), (x + w * 0.1, y + h)], closed=True, **common)]
    if shape == "flag":
        pole = min(h * 0.34, 16.0)
        return [patches.Rectangle((x, y), w, pole, **common)]
    if shape == "document":
        wave = h * 0.16
        xs = [x, x + w * 0.25, x + w * 0.5, x + w * 0.75, x + w, x + w, x, x]
        ys = [y, y, y, y, y, y + h - wave / 2, y + h - wave / 2, y]
        verts = [(x, y), (x + w, y), (x + w, y + h - wave)]
        codes = [1, 2, 2]
        verts += [(x + w * 0.75, y + h - wave * 0.2), (x + w * 0.6, y + h), (x + w * 0.5, y + h - wave / 2)]
        codes += [4, 4, 4]
        verts += [(x + w * 0.3, y + h - wave), (x + w * 0.15, y + h - wave * 0.2), (x, y + h - wave / 2)]
        codes += [4, 4, 4]
        verts += [(x, y)]
        codes += [2]
        from matplotlib.path import Path
        return [patches.PathPatch(Path(verts, codes), **common)]
    return [patches.Rectangle((x, y), w, h, **common)]


def _f(value):
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


def _arrow(ax, patches, point, previous, color, size=7.0, hollow=False):
    px, py = previous
    x, y = point
    angle = math.atan2(y - py, x - px)
    back = size * 0.45
    p1 = (x - size * math.cos(angle) + back * math.sin(angle),
          y - size * math.sin(angle) - back * math.cos(angle))
    p2 = (x - size * math.cos(angle) - back * math.sin(angle),
          y - size * math.sin(angle) + back * math.cos(angle))
    ax.add_patch(patches.Polygon([(x, y), p1, p2], closed=True,
                                 facecolor="#ffffff" if hollow else color,
                                 edgecolor=color, linewidth=0.9, zorder=6))


def emit(layout, spec, style, outdir, stem="figure", dpi=400, formats=None, font_path=None):
    matplotlib, plt, patches, FontProperties = _import()
    matplotlib.rcParams["svg.fonttype"] = "none"
    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    matplotlib.rcParams["axes.linewidth"] = 0
    matplotlib.rcParams["savefig.transparent"] = False

    canvas = layout["canvas"]
    w, h = canvas["w"], canvas["h"]
    family = style.get("font_family") or "DejaVu Sans"
    if font_path:
        try:
            from matplotlib import font_manager
            font_manager.fontManager.addfont(font_path)
            family = font_manager.FontProperties(fname=font_path).get_name()
        except Exception:
            pass
    prop = FontProperties(family=family)
    size = float(style.get("font_size_pt", 9.0))
    stroke = float(style.get("stroke_pt", 1.1))

    fig = plt.figure(figsize=(w / 72.0, h / 72.0))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, w)
    ax.set_ylim(h, 0)
    ax.set_axis_off()
    ax.set_facecolor("#ffffff")
    fig.patch.set_facecolor("#ffffff")

    # zones
    for zone in layout["zones"]:
        ax.add_patch(patches.FancyBboxPatch(
            (zone["x"] + 2, zone["y"] + 2), max(zone["w"] - 4, 1), max(zone["h"] - 4, 1),
            boxstyle="round,pad=2,rounding_size=5", facecolor=ZONE_FILL, edgecolor=RULE,
            linewidth=0.9, linestyle=(0, (5, 3.5)), zorder=1))
        ax.text(zone["label_x"], zone["label_y"], zone["label"], fontsize=size * 0.92,
                color=MUTED, fontproperties=prop, fontweight="bold", va="baseline", zorder=2)
        body_lines = []
        for key, prefix in (("goal", "目标："), ("method", "方法："), ("output", "产出：")):
            if zone.get(key):
                body_lines += geom.wrap_text(prefix + zone[key], zone["w"] - 18.0, size * 0.8)[:2]
        ty = zone["label_y"] + 11.0
        for line in body_lines:
            ax.text(zone["label_x"], ty, line, fontsize=size * 0.8, color=MUTED,
                    fontproperties=prop, va="baseline", zorder=2)
            ty += size * 0.8 * 1.28

    # edges
    for edge in layout["edges"]:
        color, _ = _color(edge["slot"]) if edge["slot"] else (INK, None)
        xs = [p[0] for p in edge["points"]]
        ys = [p[1] for p in edge["points"]]
        ax.plot(xs, ys, color=color, linewidth=stroke, linestyle=_dash(edge["dash"]),
                solid_capstyle="round", solid_joinstyle="round",
                dash_capstyle="butt", zorder=4, gid="edge-%s" % edge["id"])
        if edge["glyph"] == "arrow" and len(xs) >= 2:
            _arrow(ax, patches, edge["points"][-1], edge["points"][-2], color,
                   size=float(style.get("arrow_pt", 7.0)))
        elif edge["glyph"] == "hollow" and len(xs) >= 2:
            _arrow(ax, patches, edge["points"][-1], edge["points"][-2], color, hollow=True)
        if edge["label"]:
            lx, ly = edge["label_pos"]
            lsize = size * 0.86
            half = geom.text_width(edge["label"], lsize) / 2.0
            lx = min(max(lx, half + 6.0), w - half - 6.0)
            ax.text(lx, ly, edge["label"], fontsize=lsize, color=color, fontproperties=prop,
                    ha="center", va="center", zorder=7,
                    bbox=dict(boxstyle="round,pad=0.12", facecolor="#ffffff",
                              edgecolor="none", alpha=0.92))

    # nodes
    for node in layout["nodes"]:
        shape, slot, group, _ = parts.kind_spec(node["kind"])
        stroke_c, fill_c = _color(slot)
        fill = fill_c
        if node.get("enc_fill") is not None and spec["encoding"].get("fill"):
            fill = _encoding_color(spec, "fill", node["enc_fill"])
        outline_only = bool(spec["encoding"].get("fill"))
        face = "none" if outline_only else fill
        lw = stroke + (0.7 if outline_only else 0.2)
        ls = (0, (4, 3)) if shape == "container" else "solid"
        label_right = parts.norm(node["kind"]).lower() in parts.LABEL_RIGHT_KINDS
        sym_w = float(node.get("_symbol_w") or 0.0)
        if label_right and sym_w > 0:
            bx, by, bw, bh = node["x"] + 1.0, node["y"] + 1.0, sym_w - 2.0, node["h"] - 2.0
        else:
            bx, by, bw, bh = node["x"], node["y"], node["w"], node["h"]
        for patch in shape_patch(patches, shape, bx, by, bw, bh, face, stroke_c, lw, ls):
            patch.set_gid("node-%s" % node["id"])
            ax.add_patch(patch)
        if shape == "column":
            n = max(3, int(node["h"] / 9.0))
            for i in range(1, n):
                yy = node["y"] + node["h"] * i / n
                ax.plot([node["x"] + 3, node["x"] + node["w"] - 3], [yy, yy],
                        color=stroke_c, linewidth=0.6, alpha=0.55, zorder=4)
        if shape == "note":
            cut = min(9.0, node["w"] * 0.2, node["h"] * 0.3)
            ax.plot([node["x"] + node["w"] - cut, node["x"] + node["w"] - cut, node["x"] + node["w"]],
                    [node["y"], node["y"] + cut, node["y"] + cut],
                    color=stroke_c, linewidth=0.8, zorder=4)
        if shape == "flag":
            ax.plot([node["x"] + 1.5, node["x"] + 1.5], [node["y"], node["y"] + node["h"]],
                    color=stroke_c, linewidth=0.9, zorder=4)
        if node.get("_badge") and node.get("order"):
            r = 8.0
            ax.add_patch(patches.Circle((node["x"] + 2 + r, node["y"] + 2 + r), r,
                                        facecolor=stroke_c, edgecolor="none", zorder=8))
            ax.text(node["x"] + 2 + r, node["y"] + 2 + r, str(node["order"]), fontsize=size * 0.82,
                    color="#ffffff", fontproperties=prop, ha="center", va="center",
                    fontweight="bold", zorder=9)
        lines = node.get("_lines") or [node["label"]]
        nsize = node.get("_size", size)
        dsize = node.get("_dsize", size * 0.82)
        line_h = nsize * 1.26
        detail_lines = node.get("_detail_lines") or []
        detail_h = dsize * 1.25 * len(detail_lines) + 2.0 if detail_lines else 0.0
        total = line_h * len(lines) + detail_h
        ty = node["cy"] - total / 2.0 + nsize * 0.72
        style_kw = dict(fontstyle="italic") if node.get("italic") else {}
        text_x = node["cx"]
        align = "center"
        if label_right and sym_w > 0:
            text_x = node["x"] + sym_w + 6.0
            align = "left"
        halo = dict(boxstyle="round,pad=0.10", facecolor="#ffffff", edgecolor="none", alpha=0.9) \
            if (label_right and sym_w > 0) else None
        for line in lines:
            ax.text(text_x, ty, line, fontsize=nsize, color=INK, fontproperties=prop,
                    ha=align, va="center", zorder=5, bbox=halo, **style_kw)
            ty += line_h
        if detail_lines:
            ty += 0.5
            for line in detail_lines:
                ax.text(text_x, ty, line, fontsize=dsize, color=MUTED, fontproperties=prop,
                        ha=align, va="center", zorder=5, bbox=halo)
                ty += dsize * 1.25

    # title
    if layout["title"]["text"]:
        ax.text(layout["title"]["x"], layout["title"]["y"], layout["title"]["text"],
                fontsize=layout["title"]["size"], color=INK, fontproperties=prop,
                ha="center", va="baseline", fontweight="bold", zorder=9)
    if layout["subtitle"]["text"]:
        ax.text(layout["subtitle"]["x"], layout["subtitle"]["y"], layout["subtitle"]["text"],
                fontsize=layout["subtitle"]["size"], color=MUTED, fontproperties=prop,
                ha="center", va="baseline", zorder=9)

    # legend
    lsize = float(style.get("legend_size_pt", 8.0))
    for item in layout["legend"]["items"]:
        _legend(ax, patches, prop, item, lsize, spec)

    notes = layout.get("notes") or {}
    if notes.get("lines"):
        ty = notes["y"] + notes["size"]
        for index, line in enumerate(notes["lines"]):
            prefix = "注：" if index == 0 else "　　"
            ax.text(notes["x"], ty, prefix + line, fontsize=notes["size"], color=MUTED,
                    fontproperties=prop, va="baseline", zorder=5)
            ty += notes["size"] * 1.32

    paths = {}
    wanted = formats or ["pdf", "png"]
    details = {}
    for fmt in wanted:
        path = os.path.join(outdir, "%s.%s" % (stem, fmt))
        kwargs = dict(facecolor="white")
        if fmt in ("png", "tiff"):
            kwargs["dpi"] = dpi
        fig.savefig(path, format=fmt, **kwargs)
        paths[fmt] = path
        details[fmt] = {"path": path, "bytes": os.path.getsize(path)}
        if fmt == "png":
            try:
                from PIL import Image
                with Image.open(path) as img:
                    details[fmt]["pixels"] = list(img.size)
                    details[fmt]["dpi"] = [round(v) for v in img.info.get("dpi", (dpi, dpi))]
            except Exception:
                pass
        elif fmt == "pdf":
            details[fmt]["font_objects"] = _pdf_font_count(path)
    plt.close(fig)
    return {"formats": paths, "details": details}


def _pdf_font_count(path):
    try:
        with open(path, "rb") as handle:
            raw = handle.read()
        return raw.count(b"/FontFile2") + raw.count(b"/FontFile3")
    except Exception:
        return 0


def _legend(ax, patches, prop, item, size, spec):
    x, y, w = item["x"], item["y"], item.get("w", 150.0)
    kind = item["kind"]
    key = item.get("key", "")
    if kind == "node":
        shape = item.get("shape", "roundrect")
        slot = item.get("slot", 6)
        stroke_c, fill_c = _color(slot)
        face = "none" if item.get("outline") else fill_c
        bw, bh = 24.0, 13.0
        for patch in shape_patch(patches, shape, x, y - bh, bw, bh, face, stroke_c, 1.0, "solid", zorder=3):
            patch.set_gid("legend-node-%s" % key)
            ax.add_patch(patch)
        ax.text(x + bw + 6, y - 3.0, item["label"], fontsize=size, color=INK,
                fontproperties=prop, va="baseline", zorder=5)
        return
    if kind == "edge":
        color = _color(item.get("slot", 0))[0]
        ax.plot([x, x + 22], [y - 4, y - 4], color=color, linewidth=1.2,
                linestyle=_dash(item.get("dash", "")), zorder=4)
        glyph = item.get("glyph", "arrow")
        if glyph in ("arrow", "hollow"):
            _arrow(ax, patches, (x + 26, y - 4), (x + 18, y - 4), color, size=6.0,
                   hollow=(glyph == "hollow"))
        ax.text(x + 31, y - 3.0, item["label"], fontsize=size, color=INK,
                fontproperties=prop, va="baseline", zorder=5)
        return
    if kind == "evidence":
        color = "#8a4b2f"
        ax.plot([x, x + 22], [y - 4, y - 4], color=color, linewidth=1.2,
                linestyle=_dash(item.get("dash", "")), zorder=4)
        ax.text(x + 27, y - 3.0, item["label"], fontsize=size, color=INK,
                fontproperties=prop, va="baseline", zorder=5)
        return
    if kind == "scale":
        channel = item.get("channel")
        lo, hi = spec["encoding_ranges"].get(channel, (None, None))
        if channel in ("fill", "size"):
            cells, cw = 6, 14.0
            for i in range(cells):
                t = i / float(cells - 1)
                value = None if lo is None else float(lo) + (float(hi) - float(lo)) * t
                ax.add_patch(patches.Rectangle((x + i * cw, y - 13), cw, 10,
                                               facecolor=_encoding_color(spec, "fill" if channel == "size" else channel, value),
                                               edgecolor=RULE, linewidth=0.5, zorder=4))
            ax.text(x + cells * cw + 6, y - 4.0, item["label"], fontsize=size, color=INK,
                    fontproperties=prop, va="baseline", zorder=5)
        else:
            for i, width in enumerate((0.7, 1.4, 2.4)):
                ax.plot([x, x + 20], [y - 4 - i * 3.4, y - 4 - i * 3.4], color=INK,
                        linewidth=width, zorder=4)
            ax.text(x + 26, y - 4.0, item["label"], fontsize=size, color=INK,
                    fontproperties=prop, va="baseline", zorder=5)
        return
    ax.text(x, y - 3.0, item["label"], fontsize=size * 0.96, color=MUTED,
            fontproperties=prop, fontstyle="italic", va="baseline", zorder=5)
