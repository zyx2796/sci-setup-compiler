"""Deterministic layered layout for setup / workflow / route figures.

One engine, three presets:

* ``apparatus`` -- layers are unit-operation zones, read left to right, the way
  the material flows.  Parts are stacked inside their zone box, so every pipe
  that leaves a zone enters the next one at the same height whenever the
  geometry allows: that is what "接口对齐" means on a real P&ID sheet.
* ``workflow``  -- layers are step numbers, read top to bottom.  Parallel
  branches share a layer and sit side by side; a loop is routed below the band
  and comes back into the earlier step from underneath.
* ``route``     -- layers are stages, drawn as stage containers with their
  goal / method / deliverable written inside; milestones sit between stages.

The engine works in a left-to-right coordinate system and transposes the whole
result for top-to-bottom figures, so edge routing only has to be written once.
All units are PostScript points, origin top-left, y grows downwards.
"""

from . import geom, parts

DEFAULTS = {
    "node_pad_x": 12.0,
    "node_pad_y": 8.0,
    "min_node_w": 78.0,
    "max_node_w": 190.0,
    "min_node_h": 40.0,
    "col_gap": 62.0,
    "row_gap": 22.0,
    "margin": 34.0,
    "zone_pad": 14.0,
    "zone_head": 19.0,
    "label_gap": 3.0,
    "legend_row_h": 17.0,
    "legend_col_w": 168.0,
    "legend_gap": 14.0,
    "canvas_min_w": 420.0,
    "canvas_max_w": 1180.0,
}


def _cfg(style):
    out = dict(DEFAULTS)
    for key in out:
        if key in style:
            try:
                out[key] = float(style[key])
            except (TypeError, ValueError):
                pass
    return out


# --------------------------------------------------------------------------
# layers
# --------------------------------------------------------------------------
def _layer_of(spec, node, index):
    figure = spec["figure_type"]
    zones = spec["zones"]
    zone_index = {z["id"]: i for i, z in enumerate(zones)}
    if zones and node.get("zone") in zone_index:
        return zone_index[node["zone"]], node.get("order")
    if node.get("order") is not None:
        return int(node["order"]), node.get("order")
    if figure == "workflow":
        return index, index
    # longest path from sources over declared links
    return None, node.get("order")


def assign_layers(spec):
    """layer index per node, plus the reading order inside a layer."""
    nodes = spec["nodes"]
    links = spec["links"]
    explicit = {}
    for index, node in enumerate(nodes):
        layer, order = _layer_of(spec, node, index)
        node["_layer_hint"] = layer
        node["_order_hint"] = order
    # graph longest path for nodes without a hint
    indeg = {n["id"]: 0 for n in nodes}
    out = {n["id"]: [] for n in nodes}
    for link in links:
        if link["from"] == link["to"]:
            continue
        out[link["from"]].append(link["to"])
        indeg[link["to"]] = indeg.get(link["to"], 0) + 1
    depth = {}
    queue = [n["id"] for n in nodes if indeg.get(n["id"], 0) == 0]
    for nid in queue:
        depth[nid] = 0
    guard = 0
    while queue and guard < 10000:
        guard += 1
        nid = queue.pop(0)
        for nxt in out.get(nid, []):
            depth[nxt] = max(depth.get(nxt, 0), depth[nid] + 1)
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    for node in nodes:
        if node["_layer_hint"] is None:
            node["_layer_hint"] = depth.get(node["id"], 0)
    # a hint may be sparse (orders 10,20,30): compress to 0..k
    values = sorted({n["_layer_hint"] for n in nodes})
    remap = {value: i for i, value in enumerate(values)}
    for node in nodes:
        node["_layer"] = remap[node["_layer_hint"]]
    layers = {}
    for node in nodes:
        layers.setdefault(node["_layer"], []).append(node)
    # reading order: explicit order first, then declaration order, then the
    # barycenter of already placed neighbours (one pass, enough to cut crossings)
    for key in layers:
        layers[key].sort(key=lambda n: (
            n["_order_hint"] if n["_order_hint"] is not None else 10 ** 6,
            nodes.index(n),
        ))
    position = {}
    for key in sorted(layers):
        for index, node in enumerate(layers[key]):
            position[node["id"]] = (key, index)
    for _ in range(2 if spec["figure_type"] == "apparatus" else 0):
        for key in sorted(layers):
            group = layers[key]
            if len(group) < 3:
                continue
            score = {}
            for node in group:
                ys = []
                for link in links:
                    if link["to"] == node["id"] and link["from"] in position:
                        ys.append(position[link["from"]][1])
                    elif link["from"] == node["id"] and link["to"] in position:
                        ys.append(position[link["to"]][1])
                score[node["id"]] = sum(ys) / len(ys) if ys else position[node["id"]][1]
            group.sort(key=lambda n: (n.get("branch") and 0 or 1, score[n["id"]], position[n["id"]][1]))
    return sorted(layers), layers


# --------------------------------------------------------------------------
# text sizing
# --------------------------------------------------------------------------
def node_text(node, style):
    size = float(style.get("font_size_pt", 9.0))
    detail_size = size * 0.82
    label = node["label"]
    if node.get("tag") and node["tag"] not in label:
        label = "%s %s" % (node["tag"], label)
    lines = geom.wrap_text(label, 150.0, size)
    detail_lines = []
    if node["detail"]:
        detail_lines = geom.wrap_text(node["detail"], 150.0, detail_size)
        detail_lines = detail_lines[:1] if len(detail_lines) > 2 else detail_lines
    width = max([geom.text_width(line, size) for line in lines] +
                [geom.text_width(line, detail_size) for line in detail_lines] + [0.0])
    return lines, detail_lines, width, size, detail_size


def _symbol_width(shape, height):
    """Width reserved for a left-hand symbol; keeps the symbol's aspect sane."""
    if shape in ("pump", "circle"):
        return max(26.0, min(height, 40.0))
    if shape == "diamond":
        return max(24.0, min(height * 0.8, 34.0))
    if shape == "valve":
        return max(26.0, min(height * 1.15, 42.0))
    if shape == "waste":
        return max(22.0, min(height * 0.8, 30.0))
    return max(24.0, min(height, 34.0))


def node_size(spec, node, cfg, style):
    lines, detail_lines, text_w, size, detail_size = node_text(node, style)
    has_badge = (spec["figure_type"] == "workflow" and bool(node.get("order"))
                 and parts.norm(node["kind"]).lower() in
                 ("step", "decision", "parallel", "start", "end", "checkpoint"))
    shape = parts.kind_spec(node["kind"])[0]
    label_right = parts.norm(node["kind"]).lower() in parts.LABEL_RIGHT_KINDS
    pad_x = cfg["node_pad_x"] + (13.0 if has_badge else 0.0)
    line_h = size * 1.26
    text_h = line_h * len(lines)
    if detail_lines:
        text_h += detail_size * 1.25 * len(detail_lines) + 2.0
    height = max(cfg["min_node_h"], 2 * cfg["node_pad_y"] + text_h)
    if node.get("height"):
        try:
            height = float(node["height"])
        except (TypeError, ValueError):
            pass
    if label_right:
        symbol = _symbol_width(shape, height)
        width = symbol + 6.0 + text_w + 2 * pad_x
        width = max(cfg["min_node_w"], min(cfg["max_node_w"] + 40.0, width))
        node["_symbol_w"] = symbol
    else:
        width = max(cfg["min_node_w"], min(cfg["max_node_w"], text_w + 2 * pad_x))
        node["_symbol_w"] = 0.0
    if node.get("width"):
        try:
            width = float(node["width"])
        except (TypeError, ValueError):
            pass
    if shape in ("diamond", "valve") and not label_right:
        width = max(width, height * 1.5)
        height = max(height, width / 1.5)
    return float(width), float(height), lines, detail_lines, size, detail_size, has_badge


# --------------------------------------------------------------------------
# main layout
# --------------------------------------------------------------------------
def build(spec, style):
    cfg = _cfg(style)
    style = dict(style)
    layers_order, layers = assign_layers(spec)
    figure = spec["figure_type"]
    orientation = parts.norm(style.get("orientation", "")).lower()
    if orientation not in ("lr", "tb"):
        orientation = "tb" if figure == "workflow" else "lr"

    # ---- sizes -----------------------------------------------------------
    for node in spec["nodes"]:
        width, height, lines, detail_lines, size, dsize, badge = node_size(spec, node, cfg, style)
        node["w"], node["h"] = width, height
        node["_lines"], node["_detail_lines"] = lines, detail_lines
        node["_size"], node["_dsize"] = size, dsize
        node["_badge"] = badge

    if orientation == "tb":
        return _build_rows(spec, cfg, style, layers_order, layers)

    fixed = [n for n in spec["nodes"] if n.get("explicit")]
    if fixed and len(fixed) == len(spec["nodes"]):
        return _build_fixed(spec, cfg, style, layers_order)

    # ---- column geometry -------------------------------------------------
    col_w, col_x = {}, {}
    x = cfg["margin"]
    for key in layers_order:
        width = max(n["w"] for n in layers[key])
        col_w[key] = width
        col_x[key] = x + width / 2.0
        x += width + cfg["col_gap"]
    content_w = x - cfg["col_gap"] - cfg["margin"]

    # ---- rows ------------------------------------------------------------
    tallest = 0.0
    for key in layers_order:
        total = sum(n["h"] for n in layers[key]) + cfg["row_gap"] * (len(layers[key]) - 1)
        tallest = max(tallest, total)
    top = cfg["margin"] + (28.0 if spec["title"] else 0.0) + (14.0 if spec["subtitle"] else 0.0)
    if figure in ("apparatus", "route") and spec["zones"]:
        top += cfg["zone_head"] + 8.0
        if figure == "route":
            top += 58.0
    for key in layers_order:
        total = sum(n["h"] for n in layers[key]) + cfg["row_gap"] * (len(layers[key]) - 1)
        y = top + (tallest - total) / 2.0
        for node in layers[key]:
            node["x"] = col_x[key] - node["w"] / 2.0
            node["y"] = y
            node["cx"] = col_x[key]
            node["cy"] = y + node["h"] / 2.0
            y += node["h"] + cfg["row_gap"]

    # ---- zone containers -------------------------------------------------
    zone_boxes = []
    if figure in ("apparatus", "route") and spec["zones"]:
        for zone in spec["zones"]:
            members = [n for n in spec["nodes"] if n.get("zone") == zone["id"]]
            if not members:
                continue
            left = min(n["x"] for n in members) - cfg["zone_pad"]
            right = max(n["x"] + n["w"] for n in members) + cfg["zone_pad"]
            head = cfg["zone_head"] + (58.0 if figure == "route" else 0.0)
            upper = min(n["y"] for n in members) - head - cfg["zone_pad"] * 0.5
            lower = max(n["y"] + n["h"] for n in members) + cfg["zone_pad"]
            zone_boxes.append({
                "id": zone["id"], "label": zone["label"], "kind": zone["kind"],
                "goal": zone.get("goal", ""), "method": zone.get("method", ""),
                "output": zone.get("output", ""),
                "x": left, "y": upper, "w": right - left, "h": lower - upper,
                "label_x": left + 9.0, "label_y": upper + 13.0,
                "members": [n["id"] for n in members],
            })

    # ---- edges -----------------------------------------------------------
    cols = []
    for key in layers_order:
        members = layers[key]
        cols.append({
            "layer": key,
            "left": min(n["x"] for n in members),
            "right": max(n["x"] + n["w"] for n in members),
            "center": col_x[key],
        })
    edges = _route_edges(spec, cfg, zone_boxes, top, tallest, cols)

    # ---- canvas width, legend, title -------------------------------------
    # The legend must be laid out against the *final* canvas width, which is
    # the content height when the figure is transposed.  Laying it out before
    # transposing produced a 303 x 1855 pt strip: unreadable and unprintable.
    layout = {
        "canvas": {"w": 0.0, "h": 0.0},
        "orientation": orientation,
        "nodes": spec["nodes"],
        "zones": zone_boxes,
        "edges": edges,
        "legend": {"items": [], "height": 0.0, "rows_per_col": 0, "row_h": cfg["legend_row_h"],
                   "col_w": 0.0, "n_cols": 1, "top": 0.0, "left": cfg["margin"]},
        "legend_box": {"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0},
        "figure_type": figure,
        "title": {"text": spec["title"], "x": 0.0,
                  "y": cfg["margin"] + float(style.get("title_size_pt", 15.0)),
                  "size": float(style.get("title_size_pt", 15.0))},
        "subtitle": {"text": spec["subtitle"], "x": 0.0, "y": 0.0,
                     "size": float(style.get("subtitle_size_pt", 9.5))},
    }
    if orientation == "tb":
        layout = _transpose(layout, cfg)

    body_right = max([n["x"] + n["w"] for n in layout["nodes"]] or [0.0]) + cfg["margin"]
    edge_bottom = max([p[1] for e in layout["edges"] for p in e["points"]] or [0.0])
    body_bottom = max(max([n["y"] + n["h"] for n in layout["nodes"]] or [top]), edge_bottom) + cfg["margin"]
    canvas_w = max(body_right, cfg["canvas_min_w"])
    span = max(n["x"] + n["w"] for n in layout["nodes"]) - min(n["x"] for n in layout["nodes"])
    _shift_h(layout, (canvas_w - span) / 2.0 - min(n["x"] for n in layout["nodes"]))
    _place_labels(layout, style, canvas_w, cfg)

    legend, _box, _h = _layout_legend(spec, cfg, style, canvas_w)
    legend_top = body_bottom + 10.0
    _place_legend(legend, cfg, style, canvas_w, legend_top)
    layout["legend"] = legend
    layout["legend_box"] = {"x": cfg["margin"], "y": legend_top,
                            "w": canvas_w - 2 * cfg["margin"], "h": legend["height"]}
    _add_notes(layout, spec, cfg, style, canvas_w, legend_top)
    layout["title"]["x"] = canvas_w / 2.0
    if spec["subtitle"]:
        layout["subtitle"]["x"] = canvas_w / 2.0
        layout["subtitle"]["y"] = layout["title"]["y"] + float(style.get("subtitle_size_pt", 9.5)) + 8.0
    return layout



# --------------------------------------------------------------------------
# top-to-bottom layout: one row per step, parallel branches side by side
# --------------------------------------------------------------------------
def _build_rows(spec, cfg, style, layers_order, layers):
    """Vertical flow: rows are steps, a row can hold a parallel branch.

    Transposing a left-to-right layout looks equivalent but is not: it turns a
    wide process box into a tall thin one, because the transposition swaps the
    box, not the reading direction.  So rows get their own geometry.
    """
    figure = spec["figure_type"]
    head = cfg["margin"] + (28.0 if spec["title"] else 0.0) + (14.0 if spec["subtitle"] else 0.0)
    row_h, row_w, row_y = {}, {}, {}
    y = head
    for key in layers_order:
        members = layers[key]
        row_h[key] = max(n["h"] for n in members)
        row_w[key] = sum(n["w"] for n in members) + cfg["row_gap"] * (len(members) - 1)
        row_y[key] = y
        y += row_h[key] + max(cfg["row_gap"] * 1.5, 26.0)
    body_w = max(row_w.values()) if row_w else cfg["canvas_min_w"] - 2 * cfg["margin"]
    for key in layers_order:
        members = layers[key]
        x = cfg["margin"] + max(0.0, (body_w - row_w[key]) / 2.0)
        for node in members:
            node["x"] = x
            node["y"] = row_y[key] + (row_h[key] - node["h"]) / 2.0
            node["cx"] = node["x"] + node["w"] / 2.0
            node["cy"] = node["y"] + node["h"] / 2.0
            x += node["w"] + cfg["row_gap"]

    zone_boxes = []
    if spec["zones"] and figure in ("apparatus", "route"):
        for zone in spec["zones"]:
            members = [n for n in spec["nodes"] if n.get("zone") == zone["id"]]
            if not members:
                continue
            left = min(n["x"] for n in members) - cfg["zone_pad"]
            right = max(n["x"] + n["w"] for n in members) + cfg["zone_pad"]
            upper = min(n["y"] for n in members) - cfg["zone_head"] - cfg["zone_pad"]
            lower = max(n["y"] + n["h"] for n in members) + cfg["zone_pad"]
            zone_boxes.append({
                "id": zone["id"], "label": zone["label"], "kind": zone["kind"],
                "goal": zone.get("goal", ""), "method": zone.get("method", ""),
                "output": zone.get("output", ""),
                "x": left, "y": upper, "w": right - left, "h": lower - upper,
                "label_x": left + 8.0, "label_y": upper + cfg["zone_head"] - 4.0,
                "members": [n["id"] for n in members],
            })

    nodes = {n["id"]: n for n in spec["nodes"]}
    layer_of = {n["id"]: n["_layer"] for n in spec["nodes"]}
    edges = []
    corridor = body_w + cfg["margin"] + 10.0
    for index, link in enumerate(spec["links"]):
        src, dst = nodes.get(link["from"]), nodes.get(link["to"])
        if not src or not dst:
            continue
        sr, dr = layer_of.get(src["id"], 0), layer_of.get(dst["id"], 0)
        glyph = parts.link_glyph(link["type"])
        dash = parts.link_dash(link["type"])
        ev = parts.evidence_dash(link["evidence"])
        if ev:
            dash = ev
        slot = parts.medium_spec(link["medium"])["color"] if link["medium"] not in ("", "none") else 0
        kind = "forward"
        if sr == dr:
            kind = "same-row"
            if dst["cx"] > src["cx"]:
                points = [(src["x"] + src["w"], src["cy"]), (dst["x"], dst["cy"])]
            else:
                points = [(src["x"], src["cy"]), (dst["x"] + dst["w"], dst["cy"])]
        elif dr > sr:
            sx, sy = src["cx"], src["y"] + src["h"]
            tx, ty = dst["cx"], dst["y"]
            if dr > sr + 1:
                # skipping rows: a straight drop would cut through them
                side = body_w + cfg["margin"] + 8.0 + (index % 3) * 7.0
                points = [(sx, sy), (sx, sy + 9.0), (side, sy + 9.0),
                          (side, dst["cy"]), (dst["x"] + dst["w"], dst["cy"])]
                kind = "detour"
            elif abs(sx - tx) < 1.0:
                points = [(sx, sy), (tx, ty)]
            else:
                mid = sy + max((ty - sy) / 2.0, 8.0)
                points = [(sx, sy), (sx, mid), (tx, mid), (tx, ty)]
        else:
            kind = "back"
            points = [(src["x"] + src["w"], src["cy"]), (corridor, src["cy"]),
                      (corridor, dst["cy"]), (dst["x"] + dst["w"], dst["cy"])]
        if link.get("via"):
            mid_points = [(float(p["x"]), float(p["y"])) for p in link["via"]
                          if isinstance(p, dict) and "x" in p and "y" in p]
            if mid_points:
                points = [points[0]] + mid_points + [points[-1]]
        edges.append({
            "id": link["id"], "from": link["from"], "to": link["to"], "type": link["type"],
            "medium": link["medium"], "glyph": glyph, "dash": dash, "slot": slot,
            "points": points, "label": link["label"] or link["condition"],
            "label_pos": _label_position(points, kind), "evidence": link["evidence"],
            "route": kind, "known": link.get("known", True),
        })

    layout = {
        "canvas": {"w": 0.0, "h": 0.0},
        "orientation": "tb",
        "nodes": spec["nodes"],
        "zones": zone_boxes,
        "edges": edges,
        "legend": {"items": [], "height": 0.0, "rows_per_col": 0, "row_h": cfg["legend_row_h"],
                   "col_w": 0.0, "n_cols": 1, "top": 0.0, "left": cfg["margin"]},
        "legend_box": {"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0},
        "figure_type": figure,
        "title": {"text": spec["title"], "x": 0.0,
                  "y": cfg["margin"] + float(style.get("title_size_pt", 15.0)),
                  "size": float(style.get("title_size_pt", 15.0))},
        "subtitle": {"text": spec["subtitle"], "x": 0.0, "y": 0.0,
                     "size": float(style.get("subtitle_size_pt", 9.5))},
    }
    body_right = max([n["x"] + n["w"] for n in layout["nodes"]] + [corridor]) + cfg["margin"]
    edge_bottom = max([p[1] for e in layout["edges"] for p in e["points"]] or [0.0])
    body_bottom = max(max([n["y"] + n["h"] for n in layout["nodes"]]), edge_bottom) + cfg["margin"]
    canvas_w = max(body_right, cfg["canvas_min_w"])
    span = max(n["x"] + n["w"] for n in layout["nodes"]) - min(n["x"] for n in layout["nodes"])
    _shift_h(layout, (canvas_w - span) / 2.0 - min(n["x"] for n in layout["nodes"]))
    _place_labels(layout, style, canvas_w, cfg)
    legend, _box, _h = _layout_legend(spec, cfg, style, canvas_w)
    legend_top = body_bottom + 8.0
    _place_legend(legend, cfg, style, canvas_w, legend_top)
    layout["legend"] = legend
    layout["legend_box"] = {"x": cfg["margin"], "y": legend_top,
                            "w": canvas_w - 2 * cfg["margin"], "h": legend["height"]}
    _add_notes(layout, spec, cfg, style, canvas_w, legend_top)
    layout["title"]["x"] = canvas_w / 2.0
    if spec["subtitle"]:
        layout["subtitle"]["x"] = canvas_w / 2.0
        layout["subtitle"]["y"] = layout["title"]["y"] + float(style.get("subtitle_size_pt", 9.5)) + 8.0
    return layout




def _shift_h(layout, dx):
    """Centre a narrow drawing body inside the canvas instead of left-packing it."""
    if abs(dx) < 0.5:
        return
    for node in layout["nodes"]:
        node["x"] += dx
        node["cx"] += dx
    for zone in layout["zones"]:
        zone["x"] += dx
        zone["label_x"] += dx
    for edge in layout["edges"]:
        edge["points"] = [(p[0] + dx, p[1]) for p in edge["points"]]
        edge["label_pos"] = (edge["label_pos"][0] + dx, edge["label_pos"][1])



def _build_fixed(spec, cfg, style, layers_order):
    """Every node carries x/y/w/h: keep the incoming geometry and only re-route.

    This is the "open the source file, change a label, export again" path: an
    imported draw.io diagram brings its own coordinates, and an edit must not
    silently rearrange the author's layout.
    """
    for node in spec["nodes"]:
        for key in ("x", "y", "w", "h"):
            value = node.get("explicit", {}).get(key)
            if value is not None:
                node[key] = float(value)
        node["cx"] = node["x"] + node["w"] / 2.0
        node["cy"] = node["y"] + node["h"] / 2.0
        node["_lines"] = [node["label"]]
        node["_detail_lines"] = []
        node["_size"] = float(style.get("font_size_pt", 9.0))
        node["_dsize"] = node["_size"] * 0.82
        node["_badge"] = False
        node["_symbol_w"] = 0.0
    figure = spec["figure_type"]
    zone_boxes = []
    for zone in spec["zones"]:
        members = [n for n in spec["nodes"] if n.get("zone") == zone["id"]]
        if not members:
            continue
        head = cfg["zone_head"]
        left = min(n["x"] for n in members) - cfg["zone_pad"]
        right = max(n["x"] + n["w"] for n in members) + cfg["zone_pad"]
        upper = min(n["y"] for n in members) - head - 4.0
        lower = max(n["y"] + n["h"] for n in members) + cfg["zone_pad"]
        zone_boxes.append({
            "id": zone["id"], "label": zone["label"], "kind": zone["kind"],
            "goal": zone.get("goal", ""), "method": zone.get("method", ""),
            "output": zone.get("output", ""),
            "x": left, "y": upper, "w": right - left, "h": lower - upper,
            "label_x": left + 9.0, "label_y": upper + 13.0,
            "members": [n["id"] for n in members],
        })
    bottom = max([n["y"] + n["h"] for n in spec["nodes"]]) + cfg["row_gap"]
    top_band = min([n["y"] for n in spec["nodes"]]) - cfg["row_gap"]
    cols, gaps = [], []
    for key in layers_order:
        members = [n for n in spec["nodes"] if n["_layer"] == key]
        if not members:
            continue
        cols.append({"layer": key, "left": min(n["x"] for n in members),
                     "right": max(n["x"] + n["w"] for n in members),
                     "center": sum(n["cx"] for n in members) / len(members)})
    for left, right in zip(cols, cols[1:]):
        gaps.append(((left["right"] + right["left"]) / 2.0, left["right"], right["left"]))
    edges = _route_edges(spec, cfg, zone_boxes, top_band, bottom, cols)
    layout = {
        "canvas": {"w": 0.0, "h": 0.0},
        "orientation": "lr",
        "nodes": spec["nodes"],
        "zones": zone_boxes,
        "edges": edges,
        "legend": {"items": [], "height": 0.0, "rows_per_col": 0, "row_h": cfg["legend_row_h"],
                   "col_w": 0.0, "n_cols": 1, "top": 0.0, "left": cfg["margin"]},
        "legend_box": {"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0},
        "figure_type": figure,
        "title": {"text": spec["title"], "x": 0.0,
                  "y": cfg["margin"] + float(style.get("title_size_pt", 15.0)),
                  "size": float(style.get("title_size_pt", 15.0))},
        "subtitle": {"text": spec["subtitle"], "x": 0.0, "y": 0.0,
                     "size": float(style.get("subtitle_size_pt", 9.5))},
    }
    body_right = max([n["x"] + n["w"] for n in layout["nodes"]]) + cfg["margin"]
    edge_bottom = max([p[1] for e in layout["edges"] for p in e["points"]] or [0.0])
    body_bottom = max(max([n["y"] + n["h"] for n in layout["nodes"]]), edge_bottom) + cfg["margin"]
    canvas_w = max(body_right, cfg["canvas_min_w"])
    _place_labels(layout, style, canvas_w, cfg)
    legend, _box, _h = _layout_legend(spec, cfg, style, canvas_w)
    legend_top = body_bottom + 8.0
    _place_legend(legend, cfg, style, canvas_w, legend_top)
    layout["legend"] = legend
    layout["legend_box"] = {"x": cfg["margin"], "y": legend_top,
                            "w": canvas_w - 2 * cfg["margin"], "h": legend["height"]}
    _add_notes(layout, spec, cfg, style, canvas_w, legend_top)
    layout["title"]["x"] = canvas_w / 2.0
    if spec["subtitle"]:
        layout["subtitle"]["x"] = canvas_w / 2.0
        layout["subtitle"]["y"] = layout["title"]["y"] + float(style.get("subtitle_size_pt", 9.5)) + 8.0
    return layout



def _add_notes(layout, spec, cfg, style, canvas_w, legend_top):
    """Author footnotes belong on the figure, not only in the report."""
    notes = [n for n in spec.get("notes", []) if n]
    size = float(style.get("font_size_pt", 9.0)) * 0.86
    lines = []
    for note in notes:
        wrapped = geom.wrap_text(note, canvas_w - 2 * cfg["margin"] - 18.0, size)
        lines.extend(wrapped or [])
    top = legend_top + layout["legend"]["height"] + 4.0
    layout["notes"] = {
        "x": cfg["margin"],
        "y": top,
        "w": canvas_w - 2 * cfg["margin"],
        "size": size,
        "lines": lines,
        "height": (len(lines) * size * 1.32 + 4.0) if lines else 0.0,
    }
    layout["canvas"] = {"w": canvas_w,
                        "h": top + layout["notes"]["height"] + cfg["margin"]}


def _route_edges(spec, cfg, zones, top, tallest, cols):
    nodes = {n["id"]: n for n in spec["nodes"]}
    edges = []
    zone_by_node = {}
    for box in zones:
        for nid in box["members"]:
            zone_by_node[nid] = box
    bottom_band = max([n["y"] + n["h"] for n in spec["nodes"]] or [top]) + cfg["row_gap"]
    top_band = min([n["y"] for n in spec["nodes"]] or [top]) - cfg["row_gap"]
    col_of = {}
    for index, col in enumerate(cols):
        for node in spec["nodes"]:
            if col["left"] - 0.5 <= node["x"] and node["x"] + node["w"] <= col["right"] + 0.5:
                col_of.setdefault(node["id"], index)
    gaps = []
    for left, right in zip(cols, cols[1:]):
        gaps.append(((left["right"] + right["left"]) / 2.0, left["right"], right["left"]))
    for index, link in enumerate(spec["links"]):
        src = nodes.get(link["from"])
        dst = nodes.get(link["to"])
        if not src or not dst:
            continue
        glyph = parts.link_glyph(link["type"])
        dash = parts.link_dash(link["type"])
        if link.get("evidence"):
            ev = parts.evidence_dash(link["evidence"])
            if ev:
                dash = ev
        if link["type"] in ("signal", "control", "energy", "data_link", "sampling") and not link.get("evidence"):
            dash = parts.link_dash(link["type"])
        slot = 0
        if link["medium"] and link["medium"] != "none":
            slot = parts.medium_spec(link["medium"])["color"]
        same_col = abs(src["cx"] - dst["cx"]) < 1.0
        forward = dst["x"] > src["x"] + src["w"] - 1.0
        back = dst["x"] + dst["w"] < src["x"] + 1.0
        si, di = col_of.get(src["id"], 0), col_of.get(dst["id"], 0)
        points, kind = _route(spec, src, dst, si, di, gaps, top_band, bottom_band,
                              cfg, index, same_col, forward, back)
        if link.get("via"):
            mid_points = []
            for point in link["via"]:
                if isinstance(point, dict) and "x" in point and "y" in point:
                    mid_points.append((float(point["x"]), float(point["y"])))
            if mid_points:
                points = [points[0]] + mid_points + [points[-1]]
        label = link["label"] or link["condition"]
        pos = _label_position(points, kind)
        edges.append({
            "id": link["id"],
            "from": link["from"],
            "to": link["to"],
            "type": link["type"],
            "medium": link["medium"],
            "glyph": glyph,
            "dash": dash,
            "slot": slot,
            "points": points,
            "label": label,
            "label_pos": pos,
            "evidence": link["evidence"],
            "route": kind,
            "known": link.get("known", True),
        })
    return edges


def _clean(points):
    out = []
    for point in points:
        if not out or abs(point[0] - out[-1][0]) > 0.6 or abs(point[1] - out[-1][1]) > 0.6:
            out.append(point)
    return out


def _blocked(nodes, a, b, exclude, pad=3.0):
    """Does an axis-aligned segment pass through a node box (other than its ends)?"""
    x1, y1 = a
    x2, y2 = b
    for node in nodes:
        if node["id"] in exclude:
            continue
        left, right = node["x"] - pad, node["x"] + node["w"] + pad
        top, bottom = node["y"] - pad, node["y"] + node["h"] + pad
        if abs(y1 - y2) < 0.6:                      # horizontal run
            if top <= y1 <= bottom and min(x1, x2) < right and max(x1, x2) > left:
                return True
        elif abs(x1 - x2) < 0.6:                    # vertical run
            if left <= x1 <= right and min(y1, y2) < bottom and max(y1, y2) > top:
                return True
    return False


def _lane_candidates(nodes, src, dst, ty, sy, top_band, bottom_band):
    """Where a long horizontal run can pass: target row first, then nearby gaps."""
    lanes = {round(ty, 1), round(sy, 1)}
    for node in nodes:
        lanes.add(round(node["y"] - 9.0, 1))
        lanes.add(round(node["y"] + node["h"] + 9.0, 1))
    lanes.add(round(top_band, 1))
    lanes.add(round(bottom_band + 4.0, 1))
    return sorted(lanes, key=lambda y: (abs(y - ty), y))


def _route(spec, src, dst, si, di, gaps, top_band, bottom_band, cfg, index,
           same_col, forward, back):
    """Orthogonal routing that only turns inside the gap between two columns.

    Turning inside a column is what puts a pipe through a neighbouring part:
    a column stacks three parts vertically, so a vertical run at the column
    centre cuts through whichever part sits in between.  Every turn therefore
    happens in a corridor, and each corridor is tested against the parts.
    """
    nodes = spec["nodes"]
    exclude = (src["id"], dst["id"])
    sx, sy = src["x"] + src["w"], src["cy"]
    tx, ty = dst["x"], dst["cy"]
    right_gap = gaps[si][0] if si < len(gaps) else None
    left_gap = gaps[si - 1][0] if si > 0 else None
    dst_gap = gaps[di - 1][0] if di > 0 else None

    if same_col:
        straight = ([(src["cx"], src["y"] + src["h"]), (dst["cx"], dst["y"])]
                    if ty > sy else
                    [(src["cx"], src["y"]), (dst["cx"], dst["y"] + dst["h"])])
        if not _blocked(nodes, straight[0], straight[-1], exclude):
            return _clean(straight), "vertical"
        corridor = right_gap if right_gap is not None else left_gap
        if corridor is None:
            corridor = sx + 14.0
        if abs(corridor - dst["cx"]) < abs(corridor - src["cx"]):
            entry_x, entry_side = dst["x"] + dst["w"], "right"
        else:
            entry_x, entry_side = dst["x"], "left"
        points = [(sx if corridor >= src["cx"] else src["x"], sy),
                  (corridor, sy), (corridor, ty),
                  (entry_x, ty)]
        if not any(_blocked(nodes, a, b, exclude) for a, b in zip(points, points[1:])):
            return _clean(points), "vertical"
        # fall back to a straight line if a corridor does not exist
        straight = [(src["cx"], src["y"] + src["h"] if ty > sy else src["y"]),
                    (dst["cx"], dst["y"] if ty > sy else dst["y"] + dst["h"])]
        return _clean(straight), "vertical"

    if back:
        band = bottom_band + 6.0 + (index % 4) * 4.5
        if dst_gap is not None:
            for corridor, start_x in ((right_gap, sx), (left_gap, src["x"])):
                if corridor is None:
                    continue
                points = [(start_x, sy), (corridor, sy), (corridor, band),
                          (dst_gap, band), (dst_gap, ty), (tx, ty)]
                if not any(_blocked(nodes, a, b, exclude) for a, b in zip(points, points[1:])):
                    return _clean(points), "back"
            corridor = right_gap if right_gap is not None else (left_gap or sx + 14.0)
            start_x = sx if right_gap is not None else src["x"]
            return _clean([(start_x, sy), (corridor, sy), (corridor, band),
                           (dst_gap, band), (dst_gap, ty), (tx, ty)]), "back"
        return _clean([(sx, sy), (sx + 14.0, sy), (sx + 14.0, band),
                       (dst["cx"], band), (dst["cx"], dst["y"] + dst["h"])]), "back"

    if abs(ty - sy) < 1.2 and di == si + 1:
        if not _blocked(nodes, (sx, sy), (tx, ty), exclude):
            return [(sx, sy), (tx, ty)], "forward"

    x1 = right_gap if right_gap is not None else sx + 22.0
    x2 = dst_gap if dst_gap is not None else tx - 22.0
    if abs(x1 - x2) < 1.0:
        x2 = x1
    for lane in _lane_candidates(nodes, src, dst, ty, sy, top_band, bottom_band):
        head = [(sx, sy), (x1, sy), (x1, lane), (x2, lane), (x2, ty), (tx, ty)]
        if not any(_blocked(nodes, a, b, exclude) for a, b in zip(head, head[1:])):
            return _clean(head), "forward"
    band = bottom_band + 12.0
    return _clean([(sx, sy), (x1, sy), (x1, band), (x2, band), (x2, ty), (tx, ty)]), "back"


def _along(points, frac):
    """Point at a fraction of the polyline's length."""
    if not points:
        return (0.0, 0.0)
    if len(points) == 1:
        return points[0]
    lengths = [abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in zip(points, points[1:])]
    total = sum(lengths) or 1.0
    target = total * frac
    walked = 0.0
    for (a, b), length in zip(zip(points, points[1:]), lengths):
        if walked + length >= target:
            t = (target - walked) / (length or 1.0)
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        walked += length
    return points[-1]


def _overlaps(a, b):
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def _place_labels(layout, style, canvas_w, cfg):
    """Move each edge label to a spot that hits no part, no zone title, no label."""
    size = float(style.get("font_size_pt", 9.0)) * 0.86
    occupied = [(n["x"] - 3, n["y"] - 3, n["x"] + n["w"] + 3, n["y"] + n["h"] + 3)
                for n in layout["nodes"]]
    for zone in layout["zones"]:
        occupied.append((zone["x"], zone["y"], zone["x"] + zone["w"], zone["y"] + 22.0))
    placed = []
    for edge in layout["edges"]:
        label = edge["label"]
        if not label:
            continue
        width = geom.text_width(label, size)
        height = size * 1.25
        best = None
        for frac in (0.5, 0.38, 0.62, 0.28, 0.72, 0.18, 0.82):
            x, y = _along(edge["points"], frac)
            x = min(max(x, width / 2.0 + 6.0), canvas_w - width / 2.0 - 6.0)
            rect = (x - width / 2.0 - 2.0, y - height / 2.0 - 1.0,
                    x + width / 2.0 + 2.0, y + height / 2.0 + 1.0)
            score = sum(1 for other in occupied if _overlaps(rect, other))
            score += 2 * sum(1 for other in placed if _overlaps(rect, other))
            score += 0.6 * abs(frac - 0.5)
            if best is None or score < best[0]:
                best = (score, x, y, rect)
            if score <= 0.01:
                break
        edge["label_pos"] = (best[1], best[2])
        placed.append(best[3])


def _label_position(points, kind):
    """A readable spot for the edge label: middle of the longest segment."""
    if len(points) == 1:
        return points[0]
    best, best_len = points[0], -1.0
    for a, b in zip(points, points[1:]):
        length = abs(b[0] - a[0]) + abs(b[1] - a[1])
        if length > best_len:
            best_len = length
            best = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
    if kind in ("vertical", "back") and len(points) >= 3:
        # vertical labels read better beside the line than on top of it
        best = (best[0] + 6.0, best[1])
    return best


# --------------------------------------------------------------------------
# legend
# --------------------------------------------------------------------------
def _layout_legend(spec, cfg, style, canvas_w):
    rows = spec["legend"]
    size = float(style.get("legend_size_pt", 8.0))
    per_row = max(1, int((canvas_w - 2 * cfg["margin"] + cfg["legend_gap"]) /
                         (cfg["legend_col_w"] + cfg["legend_gap"])))
    per_row = min(per_row, 4)
    if len(rows) <= per_row:
        per_row = max(1, len(rows))
    columns = []
    count = len(rows)
    n_cols = max(1, min(4, (count + 3) // 4 if count > per_row else per_row))
    rows_per_col = (count + n_cols - 1) // n_cols
    col_w = (canvas_w - 2 * cfg["margin"] - (n_cols - 1) * cfg["legend_gap"]) / n_cols
    items = []
    for index, row in enumerate(rows):
        col = index // rows_per_col if rows_per_col else 0
        line = index % rows_per_col if rows_per_col else 0
        item = dict(row)
        item["_col"] = col
        item["_row"] = line
        item["_w"] = col_w
        item["_size"] = size
        items.append(item)
    notes = [dict(r, _note=True, _w=canvas_w - 2 * cfg["margin"]) for r in rows if r["kind"] == "note"]
    items = [i for i in items if i["kind"] != "note"] + notes
    height = (rows_per_col if count else 0) * cfg["legend_row_h"] + len(notes) * cfg["legend_row_h"] + 6.0
    legend = {
        "items": items,
        "height": height,
        "rows_per_col": rows_per_col,
        "row_h": cfg["legend_row_h"],
        "col_w": col_w,
        "n_cols": n_cols,
        "top": 0.0,
        "left": cfg["margin"],
    }
    return legend, {"x": cfg["margin"], "y": 0.0, "w": canvas_w - 2 * cfg["margin"], "h": height}, height


def _place_legend(legend, cfg, style, canvas_w, top):
    """Place grid rows first, then the note rows across the full width."""
    legend["top"] = top
    note_row = legend["rows_per_col"]
    for item in legend["items"]:
        if item.get("_note"):
            continue
        item["x"] = cfg["margin"] + item["_col"] * (legend["col_w"] + cfg["legend_gap"])
        item["y"] = top + item["_row"] * legend["row_h"] + legend["row_h"] - 3.0
        item["w"] = legend["col_w"] - 6.0
    for index, item in enumerate([i for i in legend["items"] if i.get("_note")]):
        item["x"] = cfg["margin"]
        item["y"] = top + (note_row + index) * legend["row_h"] + legend["row_h"] - 3.0
        item["w"] = canvas_w - 2 * cfg["margin"]


def _transpose(layout, cfg):
    """Swap the axes: the figure was laid out left-to-right, read top-down."""
    for node in layout["nodes"]:
        node["x"], node["y"] = node["y"], node["x"]
        node["w"], node["h"] = node["h"], node["w"]
        node["cx"] = node["x"] + node["w"] / 2.0
        node["cy"] = node["y"] + node["h"] / 2.0
    for zone in layout["zones"]:
        zone["x"], zone["y"] = zone["y"], zone["x"]
        zone["w"], zone["h"] = zone["h"], zone["w"]
        zone["label_x"], zone["label_y"] = zone["x"] + 8.0, zone["y"] + 13.0
    for edge in layout["edges"]:
        edge["points"] = [(p[1], p[0]) for p in edge["points"]]
        edge["label_pos"] = (edge["label_pos"][1], edge["label_pos"][0])
    return layout


def summary(layout):
    return {
        "canvas_w": round(layout["canvas"]["w"], 1),
        "canvas_h": round(layout["canvas"]["h"], 1),
        "nodes": len(layout["nodes"]),
        "edges": len(layout["edges"]),
        "zones": len(layout["zones"]),
        "legend_items": len(layout["legend"]["items"]),
        "orientation": layout["orientation"],
    }
