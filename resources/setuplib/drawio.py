"""draw.io (mxGraph) export: the second editable source.

An SVG is editable, but a lab that already draws in diagrams.net wants the
apparatus as a *diagram document*: every part a named vertex, every pipe a real
connector carrying ``source`` and ``target`` ids, so dragging a part in the
editor re-routes its pipes instead of detaching them.  The file is generated
from the same layout object as the SVG and the PDF, so the three cannot
disagree about positions, labels or line types.
"""

import os
from xml.sax.saxutils import escape, quoteattr

from . import parts
from .svgout import PALETTE

PT_TO_PX = 96.0 / 72.0

# mxGraph end decorations.  The vocabulary matters: a pipe that carries flow is
# a filled arrow, a signal is dashed, an assembly joint has no head.
END_STYLE = {
    "arrow": "endArrow=block;endFill=1;endSize=6;",
    "hollow": "endArrow=open;endFill=0;endSize=7;",
    "bar": "endArrow=none;",
    "none": "endArrow=none;",
    "tee": "endArrow=block;endFill=0;endSize=7;",
}

SHAPE_STYLE = {
    "rect": "rounded=0;",
    "roundrect": "rounded=1;arcSize=12;",
    "stadium": "rounded=1;arcSize=50;",
    "diamond": "rhombus;",
    "circle": "ellipse;",
    "pump": "ellipse;",
    "ellipse": "ellipse;",
    "hexagon": "shape=hexagon;perimeter=hexagonPerimeter2;size=0.12;",
    "trapezoid": "shape=trapezoid;perimeter=trapezoidPerimeter;size=0.12;",
    "cylinder": "shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=6;",
    "column": "shape=rect;",
    "flask": "shape=trapezoid;perimeter=trapezoidPerimeter;size=0.34;",
    "valve": "shape=triangle;direction=east;",
    "waste": "shape=trapezoid;perimeter=trapezoidPerimeter;size=0.1;direction=south;",
    "flag": "shape=rect;",
    "document": "shape=document;boundedLbl=1;size=0.16;",
    "note": "shape=note;size=10;",
    "container": "rounded=1;dashed=1;dashPattern=6 4;fillColor=none;",
}


def _safe(ident):
    return "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in str(ident)) or "x"


def _hex(slot):
    return PALETTE.get(int(slot) if slot is not None else 0, PALETTE[0])[0]


def _tint(slot, amount=0.86):
    color = _hex(slot).lstrip("#")
    r, g, b = (int(color[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02X%02X%02X" % (int(r + (255 - r) * amount),
                              int(g + (255 - g) * amount),
                              int(b + (255 - b) * amount))


def _edge_style(edge, spec):
    glyph = edge.get("glyph") or "arrow"
    piece = [
        "edgeStyle=orthogonalEdgeStyle", "rounded=1", "html=1", "fontSize=%d"
        % int(round(float(spec["style"].get("font_size_pt", 9.0)) * 0.86)),
        "strokeColor=%s" % _hex(edge.get("slot") or 0),
        "strokeWidth=%.1f" % float(spec["style"].get("stroke_pt", 1.1)),
        END_STYLE.get(glyph, END_STYLE["arrow"]),
        "labelBackgroundColor=#ffffff",
    ]
    dash = edge.get("dash") or ""
    if dash == "dashed":
        piece.append("dashed=1;dashPattern=5 3;")
    elif dash == "dotted":
        piece.append("dashed=1;dashPattern=1.5 2.5;")
    elif dash == "dashdot":
        piece.append("dashed=1;dashPattern=7 3 1.5 3;")
    if edge.get("route") == "back":
        piece.append("exitX=1;exitY=0.5;entryX=0;entryY=0.5;")
    return ";".join(p for p in piece if p) + ";"


def emit(layout, spec, style, outdir, stem="figure"):
    os.makedirs(outdir, exist_ok=True)
    w = layout["canvas"]["w"] * PT_TO_PX
    h = layout["canvas"]["h"] * PT_TO_PX
    size = float(style.get("font_size_pt", 9.0))
    cells = ['<mxCell id="0"/>', '<mxCell id="1" parent="0"/>']

    # ---- unit-operation / stage containers -------------------------------
    for zone in layout["zones"]:
        label = zone["label"]
        extra = [x for x in (zone.get("goal"), zone.get("method"), zone.get("output")) if x]
        if extra:
            label = label + "&#10;" + "&#10;".join(extra)
        cstyle = ("rounded=1;arcSize=4;whiteSpace=wrap;html=1;fillColor=none;"
                  "strokeColor=#B0B0B0;dashed=1;dashPattern=6 4;"
                  "verticalAlign=top;align=left;spacingLeft=8;fontStyle=2;"
                  "fontColor=#6B7480;fontSize=%d;" % int(round(size * 0.86)))
        cells.append('<mxCell id="zone-%s" value=%s style="%s" vertex="1" parent="1">'
                     '<mxGeometry x="%.2f" y="%.2f" width="%.2f" height="%.2f" as="geometry"/></mxCell>'
                     % (_safe(zone["id"]), quoteattr(label), cstyle,
                        zone["x"] * PT_TO_PX, zone["y"] * PT_TO_PX,
                        zone["w"] * PT_TO_PX, zone["h"] * PT_TO_PX))

    # ---- parts / steps ----------------------------------------------------
    for node in layout["nodes"]:
        shape, slot, group, _ = parts.kind_spec(node["kind"])
        label_right = parts.norm(node["kind"]).lower() in parts.LABEL_RIGHT_KINDS
        fill = _tint(slot)
        if node.get("enc_fill") is not None and spec["encoding"].get("fill"):
            fill = _tint(slot, 0.7)
        pieces = [
            SHAPE_STYLE.get(shape, "rounded=0;"),
            "whiteSpace=wrap", "html=1",
            "fillColor=%s" % fill, "strokeColor=%s" % _hex(slot),
            "fontSize=%d" % int(round(size)),
            "fontStyle=%d" % (1 if node.get("italic") else 0),
            "verticalAlign=middle",
            "align=%s" % ("left" if label_right else "center"),
        ]
        if label_right:
            pieces.append("spacingLeft=%d" % int(round((node.get("_symbol_w") or 0.0) * PT_TO_PX + 4)))
        cells.append('<mxCell id="node-%s" value=%s style="%s" vertex="1" parent="1">'
                     '<mxGeometry x="%.2f" y="%.2f" width="%.2f" height="%.2f" as="geometry"/></mxCell>'
                     % (_safe(node["id"]), quoteattr(node["label"]), ";".join(pieces) + ";",
                        node["x"] * PT_TO_PX, node["y"] * PT_TO_PX,
                        node["w"] * PT_TO_PX, node["h"] * PT_TO_PX))

    # ---- pipes: real connectors ------------------------------------------
    for index, edge in enumerate(layout["edges"]):
        eid = "edge-%s-%s-%d" % (_safe(edge["from"]), _safe(edge["to"]), index)
        label = edge["label"] or parts.link_label(edge["type"])
        cells.append(
            '<mxCell id="%s" value=%s style="%s" edge="1" parent="1" '
            'source="node-%s" target="node-%s">'
            '<mxGeometry relative="1" as="geometry"/></mxCell>'
            % (eid, quoteattr(label), _edge_style(edge, spec), _safe(edge["from"]),
               _safe(edge["to"])))

    # ---- legend as a text block so the vocabulary travels with the file ---
    items = (layout.get("legend") or {}).get("items") or []
    if items:
        text = "  |  ".join(it["label"] for it in items)
        top = layout["legend"]["top"] if layout["legend"].get("top") else \
            max(n["y"] + n["h"] for n in layout["nodes"]) + 12.0
        cells.append('<mxCell id="legend" value=%s style="text;html=1;align=left;'
                     'verticalAlign=top;fontSize=%d;fontColor=#4A5560;whiteSpace=wrap;" vertex="1" parent="1">'
                     '<mxGeometry x="%.2f" y="%.2f" width="%.2f" height="%.2f" as="geometry"/></mxCell>'
                     % (quoteattr("图例：" + text), int(round(size * 0.9)),
                        (layout.get("legend_box") or {}).get("x", 34) * PT_TO_PX, top * PT_TO_PX,
                        (layout.get("legend_box") or {}).get("w", w - 68) * PT_TO_PX,
                        max(24.0, (layout.get("legend_box") or {}).get("h", 40)) * PT_TO_PX))

    # ---- title -----------------------------------------------------------
    if spec["title"]:
        cells.append('<mxCell id="title" value=%s style="text;html=1;align=center;'
                     'verticalAlign=middle;fontSize=%d;fontStyle=1;fontColor=#1B1F24;" vertex="1" parent="1">'
                     '<mxGeometry x="0" y="%.2f" width="%.2f" height="30" as="geometry"/></mxCell>'
                     % (quoteattr(spec["title"]), int(round(float(style.get("title_size_pt", 15.0)))),
                        (layout["title"]["y"] - 20.0) * PT_TO_PX, w))

    xml = ('<mxfile host="app.diagrams.net" type="device" data-generator="setuplib">\n'
           '  <diagram id="%s" name=%s>\n'
           '    <mxGraphModel dx="%.0f" dy="%.0f" grid="0" gridSize="10" guides="1" '
           'tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" '
           'pageWidth="%.0f" pageHeight="%.0f" math="0" shadow="0">\n'
           '      <root>\n        %s\n      </root>\n'
           '    </mxGraphModel>\n  </diagram>\n</mxfile>\n'
           % (_safe(spec.get("title") or "figure"), quoteattr(spec.get("title") or "figure"),
              w, h, w, h, "\n        ".join(cells)))

    path = os.path.join(outdir, stem + ".drawio")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(xml)
    return {"path": path,
            "formats": {"drawio": path},
            "counts": {"vertices": len(layout["nodes"]) + len(layout["zones"]),
                       "edges": len(layout["edges"]),
                       "connectors": sum(1 for c in cells if 'edge="1"' in c)}}
