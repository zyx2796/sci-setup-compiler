"""Normalise whatever the case hands us into one internal spec, then derive the
legend from that spec instead of trusting whatever legend the model wrote.

The rule that matters: the picture and the legend must be generated from the
same fields.  If the drawing colours a pump by flow rate, the legend cannot
still say "orange = pump"; it has to say "outline = part type, fill = flow rate
(0.2-2.0 mL/min)".  Deriving the legend is therefore a function here, not a
suggestion in the prompt.
"""

import json
import os
import re

from . import parts

FIGURE_TYPES = {
    "apparatus": "实验装置图",
    "setup": "实验装置图",
    "workflow": "步骤流程图",
    "flowchart": "步骤流程图",
    "procedure": "步骤流程图",
    "route": "技术路线图",
    "roadmap": "技术路线图",
    "technical_route": "技术路线图",
}

FIGURE_ALIASES = {
    "装置": "apparatus", "装置图": "apparatus", "实验装置": "apparatus",
    "流程": "workflow", "流程图": "workflow", "步骤": "workflow",
    "步骤图": "workflow", "工艺流程图": "workflow",
    "技术路线": "route", "路线图": "route", "技术路线图": "route",
    "路线": "route",
}

DEFAULT_STYLE = {
    "font_size_pt": 9.0,
    "title_size_pt": 15.0,
    "subtitle_size_pt": 9.5,
    "legend_size_pt": 8.0,
    "node_pad_x": 12.0,
    "node_pad_y": 8.0,
    "min_node_w": 74.0,
    "min_node_h": 40.0,
    "col_gap": 58.0,
    "row_gap": 26.0,
    "margin": 34.0,
    "canvas_min_w": 420.0,
    "canvas_max_w": 1180.0,
    "stroke_pt": 1.1,
    "corner_pt": 7.0,
    "arrow_pt": 7.0,
}

ENCODING_CHANNELS = {
    "fill": "填充色",
    "width": "线宽",
    "size": "节点大小",
    "outline": "轮廓色",
}


class SpecError(Exception):
    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


def _slug(text, fallback="n"):
    raw = parts.norm(text).lower()
    raw = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", raw).strip("-")
    if not raw:
        raw = fallback
    if not re.match(r"^[a-z]", raw):
        raw = fallback + "-" + raw
    return raw[:48]


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _first(mapping, *keys, default=None):
    for key in keys:
        if isinstance(mapping, dict) and key in mapping and mapping[key] not in (None, ""):
            return mapping[key]
    return default


def load(path):
    with open(path, "r", encoding="utf-8") as handle:
        try:
            return json.load(handle)
        except json.JSONDecodeError as exc:
            raise SpecError("spec 不是合法 JSON：%s" % exc)


def load_any(path):
    """Accept a spec, a case file with a spec inside, or a bare node list."""
    data = load(path)
    if isinstance(data, dict):
        for key in ("spec", "pathway_spec", "figure_spec", "setup_spec"):
            if isinstance(data.get(key), dict):
                return data[key]
        return data
    if isinstance(data, list):
        return {"nodes": data}
    raise SpecError("spec 顶层必须是对象或节点数组")


# --------------------------------------------------------------------------
# figure type
# --------------------------------------------------------------------------
def figure_type(raw, payload):
    text = parts.norm(raw).lower().replace(" ", "_").replace("-", "_")
    if text in FIGURE_TYPES:
        return text
    if text in FIGURE_ALIASES:
        return FIGURE_ALIASES[text]
    if payload.get("stages"):
        return "route"
    if payload.get("steps"):
        return "workflow"
    nodes = _as_list(payload.get("nodes")) + _as_list(payload.get("components"))
    kinds = {parts.norm(_first(n, "kind", "type", default="")).lower() for n in nodes if isinstance(n, dict)}
    if kinds & {"decision", "terminal", "start", "end", "checkpoint"}:
        return "workflow"
    if kinds & {"stage", "phase", "milestone"}:
        return "route"
    return "apparatus"


# --------------------------------------------------------------------------
# zones
# --------------------------------------------------------------------------
def normalise_zones(payload, nodes):
    raw = _as_list(payload.get("zones")) + _as_list(payload.get("groups")) + _as_list(payload.get("stages"))
    zones, seen = [], set()
    for item in raw:
        if isinstance(item, str):
            label, order, known = parts.zone(item)
            zid = _slug(item, "zone")
            entry = {"id": zid, "label": label or parts.norm(item), "order": order,
                     "known": known, "kind": "zone"}
        elif isinstance(item, dict):
            label_raw = parts.norm(_first(item, "label", "name", "title", default=""))
            zid = parts.norm(_first(item, "id", default="")) or _slug(label_raw, "zone")
            label, order, known = parts.zone(label_raw)
            entry = {
                "id": zid,
                "label": parts.norm(_first(item, "label", "name", "title", default="")) or label,
                "order": int(_first(item, "order", "seq", "stage", default=order) or order),
                "known": known,
                "kind": parts.norm(_first(item, "kind", "type", default="zone")) or "zone",
                "goal": parts.norm(_first(item, "goal", "objective", "aim", default="")),
                "method": parts.norm(_first(item, "method", "means", default="")),
                "output": parts.norm(_first(item, "output", "deliverable", default="")),
                "note": parts.norm(_first(item, "note", "comment", default="")),
            }
        else:
            continue
        if entry["id"] in seen:
            continue
        seen.add(entry["id"])
        zones.append(entry)
    zones.sort(key=lambda z: (z["order"], z["label"]))
    known_ids = {z["id"] for z in zones}
    known_labels = {z["label"]: z["id"] for z in zones}
    # nodes may point at a zone that was never declared: create it, keep the order
    for node in nodes:
        ref = node.get("zone")
        if not ref:
            continue
        if ref in known_ids or ref in known_labels:
            node["zone"] = ref if ref in known_ids else known_labels[ref]
            continue
        label, order, known = parts.zone(ref)
        zid = _slug(ref, "zone")
        if zid not in known_ids:
            zones.append({"id": zid, "label": label or parts.norm(ref), "order": order or 99,
                          "known": known, "kind": "zone", "goal": "", "method": "",
                          "output": "", "note": ""})
            known_ids.add(zid)
        node["zone"] = zid
    zones.sort(key=lambda z: (z["order"], z["label"]))
    return zones


# --------------------------------------------------------------------------
# nodes
# --------------------------------------------------------------------------
NODE_ALIASES = ("nodes", "components", "entities", "steps", "items", "parts")


def normalise_nodes(payload, figure):
    raw = []
    for key in NODE_ALIASES:
        for item in _as_list(payload.get(key)):
            if isinstance(item, dict):
                item = dict(item)
                item.setdefault("_from", key)
                raw.append(item)
            elif isinstance(item, str):
                raw.append({"_from": key, "label": item})
    nodes, by_id, by_label = [], {}, {}
    for index, item in enumerate(raw, start=1):
        label = parts.norm(_first(item, "label", "name", "title", "text", default=""))
        if not label:
            continue
        kind = parts.norm(_first(item, "kind", "type", "role", default=""))
        if not kind:
            source_key = item.get("_from", "")
            kind = {"steps": "step", "parts": "component", "components": "component"}.get(source_key, "component")
            if figure == "workflow" and source_key != "steps":
                kind = "step"
            if figure == "route" and source_key in ("steps", "items"):
                kind = "milestone"
        nid = parts.norm(_first(item, "id", "key", default="")) or _slug(label, "n%d" % index)
        if nid in by_id:
            nid = "%s-%d" % (nid, index)
        order = _first(item, "order", "seq", "step", "index", default=None)
        try:
            order = int(order) if order not in (None, "") else None
        except (TypeError, ValueError):
            order = None
        if order is None and figure == "workflow":
            order = index
        node = {
            "id": nid,
            "label": label,
            "kind": kind,
            "zone": parts.norm(_first(item, "zone", "group", "stage", "lane", default="")),
            "order": order,
            "detail": parts.norm(_first(item, "detail", "spec", "note", "desc", "description", default="")),
            "tag": parts.norm(_first(item, "tag", "pid", "code", default="")),
            "italic": bool(_first(item, "italic", default=False)),
            "value": None,
            "value_text": "",
            "ports": item.get("ports") if isinstance(item.get("ports"), dict) else {},
            # a draft from autospec carries a bare "quote" next to the node, not a
            # {"quote": ...} block; without this fallback every table lost its
            # evidence column and the whole figure became unverifiable.
            "source": normalise_evidence(item.get("source") or item.get("evidence")
                                        or item.get("quote") or {}, label),
            "span": parts.norm(_first(item, "span", "direction", default="")),
            "width": _first(item, "width", "w", default=None),
            "height": _first(item, "height", "h", default=None),
            "branch": parts.norm(_first(item, "branch", "parallel_group", default="")),
            "explicit": {k: _first(item, k, default=None) for k in ("x", "y", "w", "h")
                         if _first(item, k, default=None) is not None},
            "row": _first(item, "row", "lane_index", default=None),
        }
        value = _first(item, "value", "val", default=None)
        if value is not None:
            try:
                node["value"] = float(value)
                node["value_text"] = parts.norm(_first(item, "value_text", "value_label", default=str(value)))
            except (TypeError, ValueError):
                node["value_text"] = parts.norm(value)
        elif node["detail"]:
            number, unit = parts.spec_value(node["detail"])
            if number is not None:
                node["value"] = number
                node["value_text"] = "%g %s" % (number, unit or "")
        nodes.append(node)
        by_id[nid] = node
        by_label.setdefault(label, nid)
    return nodes, by_id, by_label


def normalise_evidence(raw, fallback_text=""):
    out = {"quote": "", "locator": "", "file": "", "tier": ""}
    if isinstance(raw, str):
        # verbatim characters, whitespace collapsed only (see the dict branch)
        out["quote"] = re.sub(r"\s+", " ", str(raw)).strip()
    elif isinstance(raw, dict):
        # quotes must stay byte-faithful to the material: NFKC would rewrite
        # （） and ， into ASCII and break a literal "is this in the source?" test
        quote = _first(raw, "quote", "text", "sentence", default="")
        out["quote"] = re.sub(r"\s+", " ", str(quote or "")).strip()
        out["locator"] = parts.norm(_first(raw, "locator", "where", "position", default=""))
        out["file"] = parts.norm(_first(raw, "file", "source_file", "path", default=""))
        out["tier"] = parts.norm(_first(raw, "tier", "confidence", "evidence", default=""))
    elif isinstance(raw, list) and raw:
        return normalise_evidence(raw[0], fallback_text)
    return out


# --------------------------------------------------------------------------
# links
# --------------------------------------------------------------------------
LINK_ALIASES = ("links", "edges", "connections", "relations", "pipes", "flows")


def normalise_links(payload, nodes, by_id, by_label, figure):
    raw = []
    for key in LINK_ALIASES:
        for item in _as_list(payload.get(key)):
            if isinstance(item, dict):
                raw.append(dict(item, _from=key))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                raw.append({"from": item[0], "to": item[1], "_from": key})
    links = []
    for index, item in enumerate(raw, start=1):
        src = parts.norm(_first(item, "from", "source", "src", "start", default=""))
        dst = parts.norm(_first(item, "to", "target", "dst", "end", default=""))
        src = by_label.get(src, src)
        dst = by_label.get(dst, dst)
        if not src or not dst:
            continue
        ltype = parts.norm(_first(item, "type", "kind", "relation", default=""))
        if not ltype:
            group = item.get("_from", "")
            ltype = {"pipes": "pipe", "flows": "flow", "connections": "pipe"}.get(group, "sequence" if figure == "workflow" else "pipe")
        medium = parts.norm(_first(item, "medium", "carrier", "fluid", default=""))
        evidence = normalise_evidence(item.get("source") or item.get("evidence") or {})
        # "evidence": "moderate" is a sibling of "source": {"quote": ...} and must
        # survive it: a hedge in the material has to stay a hedge in the drawing,
        # so the explicit tier is read before the (usually tier-less) source dict.
        tier = parts.norm(_first(item, "evidence_tier", "tier", default=""))
        if not tier and isinstance(item.get("evidence"), str):
            tier = parts.norm(item["evidence"])
        if not tier:
            tier = evidence["tier"]
        link = {
            "id": parts.norm(_first(item, "id", default="")) or "e%d" % index,
            "from": src,
            "to": dst,
            "type": ltype,
            "medium": medium,
            "label": parts.norm(_first(item, "label", "text", "caption", default="")),
            "condition": parts.norm(_first(item, "condition", "if", default="")),
            "evidence": tier,
            "direction": parts.norm(_first(item, "direction", default="")),
            "via": _as_list(item.get("via") or item.get("waypoints")),
            "source": evidence,
            "width_scale": _first(item, "width_scale", "width", default=None),
            "style": parts.norm(_first(item, "style", default="")),
            "known": bool(_first(item, "known", default=True)),
            "sign": _first(item, "sign", "polarity", default=None),
        }
        if not link["evidence"]:
            link["evidence"] = "strong"
        links.append(link)
    # workflow without explicit edges: a numbered chain is implied by the order
    if figure == "workflow" and not links:
        ordered = sorted([n for n in nodes if n["order"]], key=lambda n: n["order"])
        for prev, nxt in zip(ordered, ordered[1:]):
            links.append({
                "id": "e%d" % (len(links) + 1), "from": prev["id"], "to": nxt["id"],
                "type": "sequence", "medium": "", "label": "", "condition": "",
                "evidence": "moderate", "direction": "forward", "via": [],
                "source": {"quote": "", "locator": "", "file": "", "tier": ""},
                "width_scale": None, "style": "", "known": True, "sign": None,
                "implied": True,
            })
    return links


# --------------------------------------------------------------------------
# encodings
# --------------------------------------------------------------------------
def normalise_encoding(payload):
    raw = payload.get("encoding") or payload.get("encodings") or {}
    out = {}
    if not isinstance(raw, dict):
        return out
    for channel in ("fill", "width", "size"):
        entry = raw.get(channel)
        if isinstance(entry, str):
            entry = {"field": entry}
        if not isinstance(entry, dict):
            continue
        field = parts.norm(_first(entry, "field", "column", "key", "by", default=""))
        if not field:
            continue
        values = entry.get("values")
        if isinstance(values, dict):
            try:
                values = {str(k): float(v) for k, v in values.items()}
            except (TypeError, ValueError):
                values = None
        elif isinstance(values, list):
            try:
                values = {str(i): float(v) for i, v in enumerate(values)}
            except (TypeError, ValueError):
                values = None
        out[channel] = {
            "field": field,
            "unit": parts.norm(_first(entry, "unit", default="")),
            "values": values,
            "scale": parts.norm(_first(entry, "scale", "type", default="") or "sequential"),
            "min": _first(entry, "min", default=None),
            "max": _first(entry, "max", default=None),
            "label": parts.norm(_first(entry, "label", default=field)),
        }
    return out


def apply_encoding(spec):
    """Attach encoded values to nodes/links; returns per-channel ranges."""
    nodes = spec["nodes"]
    links = spec["links"]
    ranges = {}
    for channel, conf in spec["encoding"].items():
        target = links if channel == "width" and conf.get("field", "").lower() in (
            "flow", "flow_rate", "rate", "flux", "velocity") else nodes
        collected = []
        for obj in target:
            raw = None
            if conf.get("values") and obj["id"] in conf["values"]:
                raw = conf["values"][obj["id"]]
            elif conf.get("values") and obj["label"] in conf["values"]:
                raw = conf["values"][obj["label"]]
            elif obj.get("value") is not None:
                raw = obj["value"]
            obj["enc_" + channel] = raw
            if raw is not None:
                collected.append(float(raw))
        lo = conf.get("min")
        hi = conf.get("max")
        if collected:
            lo = min(collected) if lo is None else float(lo)
            hi = max(collected) if hi is None else float(hi)
        if lo is not None and hi is not None and hi < lo:
            lo, hi = hi, lo
        ranges[channel] = (lo, hi)
    return ranges


# --------------------------------------------------------------------------
# legend
# --------------------------------------------------------------------------
def derive_legend(spec):
    """Build the legend from what is drawn. Never from what was claimed."""
    nodes = spec["nodes"]
    links = spec["links"]
    rows = []

    fill = spec["encoding"].get("fill")
    outline = bool(fill)
    kind_rows = parts.legend_for_kinds([n["kind"] for n in nodes])
    for row in kind_rows:
        row["outline"] = outline
    rows.extend(kind_rows)

    rows.extend(parts.legend_for_links([l["type"] for l in links]))

    media = [l["medium"] for l in links if l["medium"] and l["medium"] != "none"]
    rows.extend(parts.legend_for_media(media))

    tiers = [l["evidence"] for l in links if l["evidence"]]
    evidence_rows = parts.legend_for_evidence(tiers)
    if evidence_rows and any(r["dash"] for r in evidence_rows):
        rows.extend(evidence_rows)

    for channel in ("fill", "width", "size"):
        conf = spec["encoding"].get(channel)
        if not conf:
            continue
        lo, hi = spec["encoding_ranges"].get(channel, (None, None))
        rows.append({
            "kind": "scale",
            "channel": channel,
            "key": "%s:%s" % (channel, conf["field"]),
            "label": scale_label(conf, lo, hi),
            "slot": 5,
        })

    if outline:
        rows.append({
            "kind": "note",
            "key": "fill",
            "label": "轮廓色 = 部件/步骤类型；填充色 = %s" % spec["encoding"]["fill"]["label"],
        })
    if spec["figure_type"] == "workflow":
        rows.append({"kind": "note", "key": "numbering", "label": "节点左上角编号 = 材料中的步骤次序"})
    if any(l["type"] in ("loop",) for l in links):
        rows.append({"kind": "note", "key": "loop", "label": "回边指向更早的步骤 = 循环/回流，不是前进"})
    return rows


def scale_label(conf, lo, hi):
    unit = (" " + conf["unit"]) if conf["unit"] else ""
    field = conf["label"] or conf["field"]
    if lo is None or hi is None:
        return "%s%s" % (field, unit)
    if abs(hi - lo) < 1e-9:
        return "%s = %g%s" % (field, hi, unit)
    fmt = "%g-%g" if (hi - lo) >= 1 else "%.2g-%.2g"
    return "%s %s%s" % (field, fmt % (lo, hi), unit)


# --------------------------------------------------------------------------
# main entry
# --------------------------------------------------------------------------
def _note_text(note):
    if isinstance(note, dict):
        note = note.get("text") or note.get("note") or note.get("detail") or ""
    return parts.norm(str(note or "")) if note else ""


def normalise(payload, style=None):
    if not isinstance(payload, dict):
        raise SpecError("spec 顶层必须是对象")
    payload = dict(payload)
    figure = figure_type(payload.get("figure_type") or payload.get("type"), payload)
    nodes, by_id, by_label = normalise_nodes(payload, figure)
    if not nodes:
        raise SpecError("spec 里没有任何节点：至少需要一个部件/步骤", code=3)
    zones = normalise_zones(payload, nodes)
    links = normalise_links(payload, nodes, by_id, by_label, figure)

    known = {n["id"] for n in nodes}
    dropped = []
    for link in links:
        for end in (link["from"], link["to"]):
            if end not in known:
                dropped.append(link)
                break
    links = [l for l in links if l not in dropped]

    st = dict(DEFAULT_STYLE)
    for key, value in (style or {}).items():
        if key in st:
            st[key] = value
    for key, value in (payload.get("style") or {}).items():
        if key in st:
            st[key] = value

    spec = {
        "figure_type": figure,
        "figure_label": FIGURE_TYPES.get(figure, figure),
        "title": parts.norm(payload.get("title") or ""),
        "subtitle": parts.norm(payload.get("subtitle") or payload.get("caption") or ""),
        "zones": zones,
        "nodes": nodes,
        "links": links,
        "encoding": normalise_encoding(payload),
        "style": st,
        "source": payload.get("source") or {},
        # a note may be {"kind": ..., "text": ...} or a plain string; norm() on a
        # dict str()'s it, which put Python reprs into the deliverable's
        # uncertainty list ("{'kind': 'note', ...}") -- a reviewer reads that as a
        # crash rather than as the caveat it was meant to be.
        "notes": [_note_text(n) for n in _as_list(payload.get("notes")) if _note_text(n)],
        "dropped_links": len(dropped),
    }
    spec["encoding_ranges"] = apply_encoding(spec)
    spec["legend"] = derive_legend(spec)
    return spec


def stats(spec):
    nodes = spec["nodes"]
    kinds, groups = {}, {}
    for node in nodes:
        shape, slot, group, label = parts.kind_spec(node["kind"])
        kinds[label] = kinds.get(label, 0) + 1
        groups[group] = groups.get(group, 0) + 1
    link_types, media, tiers = {}, {}, {}
    for link in spec["links"]:
        name = parts.link_label(link["type"])
        link_types[name] = link_types.get(name, 0) + 1
        if link["medium"] and link["medium"] != "none":
            media[parts.medium_spec(link["medium"])["label"]] = media.get(parts.medium_spec(link["medium"])["label"], 0) + 1
        tiers[parts.evidence_label(link["evidence"])] = tiers.get(parts.evidence_label(link["evidence"]), 0) + 1
    untraced = [n["label"] for n in nodes if not n["source"]["quote"]]
    untraced_links = [l["id"] for l in spec["links"] if not (l.get("source") or {}).get("quote")]
    return {
        "nodes": len(nodes),
        "links": len(spec["links"]),
        "zones": len(spec["zones"]),
        "kinds": kinds,
        "groups": groups,
        "link_types": link_types,
        "media": media,
        "evidence_tiers": tiers,
        "encodings": sorted(spec["encoding"].keys()),
        "legend_rows": len(spec["legend"]),
        "untraced_nodes": untraced,
        "untraced_links": untraced_links,
        "figure_type": spec["figure_type"],
        "dropped_links": spec["dropped_links"],
    }


def to_json(spec):
    """Stable serialisation for spec.normalized.json (no sets, sorted keys)."""
    return json.dumps(spec, ensure_ascii=False, indent=2, sort_keys=True)
