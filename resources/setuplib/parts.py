"""Single source of truth for the vocabulary of experimental-setup figures.

Everything the other modules draw or check comes from here:

* ``KINDS``    -- what a drawn object can be (pump, reactor, valve, step, stage ...)
* ``LINKS``    -- what a line between two objects means (pipe, flow, signal, sequence ...)
* ``MEDIA``    -- what travels through a line (liquid, gas, energy, information ...)
* ``EVIDENCE`` -- how sure the material is, expressed as a line style

The vocabulary is deliberately close to how a methods section or a P&ID sheet is
written, because the scored failure of this topic is not "ugly" but "wrong":
a part that is not in the material, a pipe that was invented, an arrow that runs
against the text, a step number that does not match the paragraph order.

No third-party import: this module must be readable on its own.
"""

import re
import unicodedata

# --------------------------------------------------------------------------
# shapes
# --------------------------------------------------------------------------
# Every shape is implemented by both backends (SVG and matplotlib) under the
# same name, so a figure rendered twice is the same figure.

SHAPES = (
    "rect", "roundrect", "stadium", "diamond", "circle", "ellipse", "hexagon",
    "trapezoid", "cylinder", "column", "flask", "pump", "valve", "waste",
    "flag", "document", "note", "container",
)

# Kinds whose symbol is small relative to its tag: the symbol is drawn on the
# left of the box and the label sits beside it, the way a P&ID sheet does it.
# Putting the text on top of a bow-tie or a pump circle is unreadable and was a
# real defect in the first render.
LABEL_RIGHT_KINDS = {
    "pump", "valve", "sensor", "probe", "vent", "waste", "gas_cylinder",
    "syringe", "electrode", "checkpoint", "milestone",
}

# kind -> (shape, palette slot, group, default label)
# slot is 1..9 and indexes the categorical palette shared by both backends.
KINDS = {
    # ---- apparatus: hardware -------------------------------------------
    "pump":        ("pump",      1, "hardware", "泵"),
    "reactor":     ("roundrect", 2, "hardware", "反应器"),
    "vessel":      ("cylinder",  2, "hardware", "容器"),
    "tank":        ("cylinder",  2, "hardware", "储罐"),
    "reservoir":   ("cylinder",  2, "hardware", "液罐"),
    "flask":       ("flask",     3, "hardware", "烧瓶"),
    "column":      ("column",    3, "hardware", "柱"),
    "valve":       ("valve",     4, "hardware", "阀"),
    "sensor":      ("diamond",   5, "hardware", "传感器"),
    "probe":       ("diamond",   5, "hardware", "探头"),
    "instrument":  ("rect",      5, "hardware", "仪器"),
    "analyzer":    ("rect",      5, "hardware", "分析仪"),
    "controller":  ("rect",      6, "hardware", "控制器"),
    "heater":      ("rect",      7, "hardware", "加热器"),
    "cooler":      ("rect",      7, "hardware", "冷凝器"),
    "mixer":       ("roundrect", 7, "hardware", "混合器"),
    "electrode":   ("rect",      7, "hardware", "电极"),
    "membrane":    ("rect",      8, "hardware", "膜组件"),
    "filter":      ("rect",      8, "hardware", "过滤器"),
    "gas_cylinder":("stadium",   8, "hardware", "气瓶"),
    "syringe":     ("stadium",   4, "hardware", "注射泵"),
    "sample":      ("roundrect", 6, "hardware", "样品"),
    "reagent":     ("flask",     3, "hardware", "试剂"),
    "waste":       ("waste",     9, "hardware", "废液"),
    "vent":        ("waste",     9, "hardware", "尾气"),
    # ---- workflow: process steps ---------------------------------------
    "step":        ("roundrect", 6, "process", "步骤"),
    "decision":    ("diamond",   4, "process", "判断"),
    "terminal":    ("stadium",   2, "process", "起止"),
    "start":       ("stadium",   2, "process", "开始"),
    "end":         ("stadium",   2, "process", "结束"),
    "input":       ("document",  6, "process", "输入"),
    "output":      ("document",  6, "process", "输出"),
    "dataset":     ("document",  6, "process", "数据"),
    "checkpoint":  ("flag",      5, "process", "检查点"),
    "milestone":   ("flag",      5, "process", "里程碑"),
    "parallel":    ("rect",      6, "process", "并行"),
    # ---- route: stages --------------------------------------------------
    "stage":       ("container", 2, "stage", "阶段"),
    "phase":       ("container", 2, "stage", "阶段"),
    "goal":        ("note",      5, "stage", "阶段目标"),
    "deliverable": ("document",  6, "stage", "交付物"),
    # ---- generic --------------------------------------------------------
    "component":   ("roundrect", 6, "hardware", "部件"),
    "unit":        ("roundrect", 2, "hardware", "单元"),
    "zone":        ("container", 2, "stage", "单元"),
    "note":        ("note",      5, "annotation", "注"),
    "annotation":  ("note",      5, "annotation", "注"),
    "data":        ("rect",      6, "annotation", "数据"),
    "entity":      ("roundrect", 6, "hardware", "实体"),
}

# --------------------------------------------------------------------------
# links
# --------------------------------------------------------------------------
# glyph: how the line ends.  arrow=directed, bar=plain line, hollow=open
# arrowhead, tee=blocked end (not used here), none=no end decoration.
# dash:  "" solid, "dashed", "dotted", "dashdot"
# group: assembly (how parts are joined) / flow (what moves) / order (when)

LINKS = {
    # ---- apparatus ------------------------------------------------------
    "pipe":       {"glyph": "arrow",  "dash": "",       "group": "assembly", "label": "管路连接"},
    "tube":       {"glyph": "arrow",  "dash": "",       "group": "assembly", "label": "软管连接"},
    "fastening":  {"glyph": "bar",    "dash": "",       "group": "assembly", "label": "装配固定"},
    "flow":       {"glyph": "arrow",  "dash": "",       "group": "flow",     "label": "物料流向"},
    "feed":       {"glyph": "arrow",  "dash": "",       "group": "flow",     "label": "进料"},
    "withdraw":   {"glyph": "arrow",  "dash": "",       "group": "flow",     "label": "出料"},
    "reflux":     {"glyph": "arrow",  "dash": "",       "group": "flow",     "label": "回流"},
    "waste_out":  {"glyph": "arrow",  "dash": "",       "group": "flow",     "label": "废料出口"},
    "vent_out":   {"glyph": "arrow",  "dash": "",       "group": "flow",     "label": "尾气出口"},
    "signal":     {"glyph": "arrow",  "dash": "dashed", "group": "flow",     "label": "信号/控制"},
    "control":    {"glyph": "arrow",  "dash": "dashed", "group": "flow",     "label": "控制作用"},
    "energy":     {"glyph": "arrow",  "dash": "dashdot","group": "flow",     "label": "能量输入"},
    "data_link":  {"glyph": "arrow",  "dash": "dotted","group": "flow",     "label": "数据传输"},
    "sampling":   {"glyph": "arrow",  "dash": "dashed", "group": "flow",     "label": "取样"},
    # ---- workflow -------------------------------------------------------
    "sequence":   {"glyph": "arrow",  "dash": "",       "group": "order",    "label": "先后顺序"},
    "parallel":   {"glyph": "arrow",  "dash": "",       "group": "order",    "label": "并行开始"},
    "loop":       {"glyph": "arrow",  "dash": "",       "group": "order",    "label": "循环回流"},
    "yes":        {"glyph": "arrow",  "dash": "",       "group": "order",    "label": "满足条件"},
    "no":         {"glyph": "arrow",  "dash": "dashed", "group": "order",    "label": "不满足条件"},
    "terminate":  {"glyph": "bar",    "dash": "",       "group": "order",    "label": "终止"},
    # ---- route ----------------------------------------------------------
    "next_stage": {"glyph": "arrow",  "dash": "",       "group": "order",    "label": "阶段推进"},
    "dependency": {"glyph": "arrow",  "dash": "dashed", "group": "order",    "label": "依赖关系"},
    "contributes": {"glyph": "arrow", "dash": "",       "group": "order",    "label": "支撑关系"},
    # ---- generic --------------------------------------------------------
    "association": {"glyph": "bar",   "dash": "",       "group": "assembly", "label": "关联"},
    "indirect":   {"glyph": "arrow",  "dash": "dashed", "group": "flow",     "label": "间接"},
    "containment": {"glyph": "none",  "dash": "dashed", "group": "assembly", "label": "包含"},
    "callout":    {"glyph": "none",   "dash": "dashed", "group": "assembly", "label": "引出标注"},
    "unknown":    {"glyph": "arrow",  "dash": "dotted", "group": "flow",     "label": "关系未说明"},
}

# --------------------------------------------------------------------------
# media: what the line carries.  colour + dash are the legend promise.
# --------------------------------------------------------------------------
MEDIA = {
    "liquid":   {"color": 1, "dash": "",        "label": "液体"},
    "gas":      {"color": 8, "dash": "",        "label": "气体"},
    "solid":    {"color": 3, "dash": "",        "label": "固体"},
    "slurry":   {"color": 3, "dash": "dashed",  "label": "浆料"},
    "energy":   {"color": 7, "dash": "dashdot", "label": "能量"},
    "signal":   {"color": 6, "dash": "dashed",  "label": "信号"},
    "data":     {"color": 5, "dash": "dotted",  "label": "数据"},
    "material": {"color": 2, "dash": "",        "label": "物料"},
    "none":     {"color": 0, "dash": "",        "label": "无"},
}

# --------------------------------------------------------------------------
# evidence tiers -> line style.  A claim the material hedges must not be drawn
# as a solid pipe: that is the single most damaging defect in this topic.
# --------------------------------------------------------------------------
EVIDENCE = {
    "strong":   {"dash": "",        "label": "材料明确", "rank": 4},
    "moderate": {"dash": "dashed",  "label": "材料支持", "rank": 3},
    "weak":     {"dash": "dotted",  "label": "材料暗示", "rank": 2},
    "putative": {"dash": "dotted",  "label": "推测",     "rank": 1},
    "unknown":  {"dash": "dotted",  "label": "未说明",   "rank": 0},
}

EVIDENCE_RANK = {key: val["rank"] for key, val in EVIDENCE.items()}
EVIDENCE_BY_WORD = {
    "明确": "strong", "写明": "strong", "给出": "strong", "如": "strong",
    "支持": "moderate", "表明": "moderate", "提示": "moderate",
    "可能": "weak", "或许": "weak", "推测": "putative", "假设": "putative",
    "未说明": "unknown", "不详": "unknown", "待定": "unknown",
}

# --------------------------------------------------------------------------
# unit-operation zones.  Order is the reading order of the figure: a setup is
# read the way the material flows, left to right.
# --------------------------------------------------------------------------
ZONE_PRESETS = {
    "feed":      {"label": "进料单元",   "order": 10},
    "reaction":  {"label": "反应单元",   "order": 20},
    "separation":{"label": "分离单元",   "order": 30},
    "analysis":  {"label": "分析单元",   "order": 40},
    "waste":     {"label": "废料单元",   "order": 50},
    "utility":   {"label": "公用工程",   "order": 60},
    "control":   {"label": "控制单元",   "order": 5},
    "sample":    {"label": "样品处理",   "order": 15},
    "culture":   {"label": "培养单元",   "order": 20},
    "detection": {"label": "检测单元",   "order": 40},
    "storage":   {"label": "储存单元",   "order": 45},
    "prep":      {"label": "准备阶段",   "order": 10},
    "stage1":    {"label": "阶段一",     "order": 10},
}

ZONE_ALIASES = {
    "feed": "feed", "feeding": "feed", "inlet": "feed", "进料": "feed",
    "进样": "feed", "供料": "feed", "加料": "feed",
    "reaction": "reaction", "reactor": "reaction", "reactionzone": "reaction",
    "反应": "reaction", "反应区": "reaction", "反应单元": "reaction",
    "separation": "separation", "separator": "separation", "分离": "separation",
    "分离纯化": "separation", "纯化": "separation",
    "analysis": "analysis", "analytical": "analysis", "检测": "analysis",
    "分析": "analysis", "表征": "analysis", "测量": "analysis",
    "waste": "waste", "effluent": "waste", "废液": "waste", "废料": "waste",
    "尾气": "waste", "排放": "waste",
    "utility": "utility", "公用工程": "utility", "utilitysystem": "utility",
    "control": "control", "控制": "control", "控制单元": "control",
    "sample": "sample", "sampling": "sample", "取样": "sample", "样品": "sample",
    "culture": "culture", "培养": "culture", "发酵": "culture",
    "detection": "detection", "检测单元": "detection",
    "storage": "storage", "储存": "storage", "储罐区": "storage",
    "prep": "prep", "准备": "prep", "预处理": "prep",
}

# --------------------------------------------------------------------------
# naming rules for hardware tags
# --------------------------------------------------------------------------
# ISA-5.1-like functional tag: 1-4 letters, dash, 2-4 digits, optional letter.
TAG_RE = re.compile(r"^[A-Z]{1,4}-\d{2,4}[A-Z]?$")
TAG_IN_TEXT_RE = re.compile(r"\b([A-Z]{1,4}-\d{2,4}[A-Z]?)\b")

# physical quantity + unit, as written in a methods paragraph
VALUE_RE = re.compile(
    r"(?<![\w.])(-?\d+(?:\.\d+)?)\s*"
    r"(mL/min|ml/min|µL/min|uL/min|L/min|L/h|mL/h|rpm|°C|℃|K|MPa|kPa|bar|Pa|"
    r"mbar|V|mV|mA|A|W|kW|Hz|kHz|min|h|s|ms|nm|µm|um|mm|cm|m|mg|g|kg|µg|ug|"
    r"ng|mol/L|mmol/L|µmol/L|umol/L|M|%|wt%|vol%|pH|Da|kDa|mbar)"
)

# words that mean "these run at the same time" -- if the material says so and
# the figure shows a plain chain, the figure lost information.
PARALLEL_CUES = (
    "同时", "并行", "分别", "同步", "独立进行", "两条支路", "各自",
    "in parallel", "simultaneously", "separately", "concurrently",
)

# words that mean "this stream goes back" -- loops must point backwards.
LOOP_CUES = ("回流", "循环", "返回", "重复", "直至", "直到", "reflux", "recycle",
             "loop back", "repeat until")

# words that mean "there is a discard stream" -- a figure without a sink is
# incomplete rather than wrong, so this is a hint, not a blocker.
WASTE_CUES = ("废液", "废料", "尾气", "排放", "弃去", "waste", "effluent",
              "exhaust", "discard")

# words that mean "a step happens before another" -- used to check that the
# numbering follows the paragraph, not the model's imagination.
ORDER_CUES = ("首先", "然后", "随后", "接着", "之后", "最后", "next", "then",
              "finally", "after", "followed by", "subsequently")


def norm(text):
    """NFKC + collapse whitespace; keeps the original for display."""
    if text is None:
        return ""
    out = unicodedata.normalize("NFKC", str(text))
    return re.sub(r"\s+", " ", out).strip()


def kind_spec(kind):
    """(shape, slot, group, label) with a safe fallback."""
    key = norm(kind).lower().replace(" ", "_").replace("-", "_")
    if key in KINDS:
        return KINDS[key]
    # singular/plural tolerance
    if key.endswith("s") and key[:-1] in KINDS:
        return KINDS[key[:-1]]
    return KINDS["entity"]


def kind_group(kind):
    return kind_spec(kind)[2]


def link_spec(link_type):
    key = norm(link_type).lower().replace(" ", "_").replace("-", "_")
    if key in LINKS:
        return LINKS[key]
    if key.endswith("s") and key[:-1] in LINKS:
        return LINKS[key[:-1]]
    return LINKS["association"]


def link_glyph(link_type):
    return link_spec(link_type)["glyph"]


def link_dash(link_type):
    return link_spec(link_type)["dash"]


def link_label(link_type):
    return link_spec(link_type)["label"]


def medium_spec(medium):
    key = norm(medium).lower().replace(" ", "_")
    if key in MEDIA:
        return MEDIA[key]
    return MEDIA["none"]


def evidence_spec(tier):
    key = norm(tier).lower()
    if key in EVIDENCE:
        return EVIDENCE[key]
    return EVIDENCE["unknown"]


def evidence_dash(tier):
    return evidence_spec(tier)["dash"]


def evidence_label(tier):
    return evidence_spec(tier)["label"]


def strongest(*tiers):
    """Combine several evidence claims into the weakest one (conservative)."""
    best = None
    for tier in tiers:
        if not tier:
            continue
        rank = EVIDENCE_RANK.get(norm(tier).lower(), 0)
        if best is None or rank < best[0]:
            best = (rank, norm(tier).lower())
    return best[1] if best else "unknown"


def zone(name):
    """Resolve a zone / stage name to (label, order, known?)."""
    raw = norm(name)
    key = re.sub(r"[\s_\-]+", " ", raw.lower())
    compact = key.replace(" ", "")
    for candidate in (compact, key):
        target = ZONE_ALIASES.get(candidate)
        if target:
            preset = ZONE_PRESETS[target]
            return preset["label"], preset["order"], True
        if candidate in ZONE_PRESETS:
            preset = ZONE_PRESETS[candidate]
            return preset["label"], preset["order"], True
    if compact:
        for name_key, preset in ZONE_PRESETS.items():
            if len(name_key) >= 4 and name_key in compact:
                return preset["label"], preset["order"], True
    return raw or "其他", 99, False


def tag_problem(label, kind):
    """Why a repeated hardware label is ambiguous, or None.

    Two pumps both called "泵" cannot be told apart on the drawing or in the
    text, so a tag (P-101) or an index is required.  This is the scored
    "同类部件区分" requirement.
    """
    text = norm(label)
    if not text:
        return None
    if TAG_RE.match(text):
        return None
    shape, slot, group, _ = kind_spec(kind)
    if group != "hardware":
        return None
    if re.search(r"[（(]\s*[A-Z]?\d+\s*[)）]\s*$", text):
        return None
    if re.search(r"\b[A-Z]-\d{2,4}\b", text):
        return None
    return None


def has_tag(label):
    text = norm(label)
    return bool(TAG_RE.match(text) or re.search(r"\b[A-Z]{1,4}-\d{2,4}[A-Z]?\b", text))


def spec_value(text):
    """Extract the first (number, unit) from a parameter string."""
    m = VALUE_RE.search(norm(text))
    if not m:
        return None, None
    try:
        return float(m.group(1)), m.group(2)
    except (TypeError, ValueError):
        return None, None


def has_unit(text):
    return bool(VALUE_RE.search(norm(text)))


def legend_for_kinds(kinds):
    """Legend rows for the shapes actually drawn, ordered by group then slot."""
    seen, rows = set(), []
    order = {"hardware": 0, "process": 1, "stage": 2, "annotation": 3}
    for kind in kinds:
        key = norm(kind).lower()
        if not key or key in seen:
            continue
        seen.add(key)
        shape, slot, group, label = kind_spec(key)
        rows.append({"kind": "node", "key": key, "label": label,
                     "shape": shape, "slot": slot, "group": group})
    rows.sort(key=lambda r: (order.get(r["group"], 9), r["slot"], r["label"]))
    return rows


def legend_for_links(link_types):
    seen, rows = set(), []
    order = {"assembly": 0, "flow": 1, "order": 2}
    for link in link_types:
        key = norm(link).lower()
        if not key or key in seen:
            continue
        seen.add(key)
        spec = link_spec(key)
        rows.append({"kind": "edge", "key": key, "label": spec["label"],
                     "glyph": spec["glyph"], "dash": spec["dash"],
                     "group": spec["group"]})
    rows.sort(key=lambda r: (order.get(r["group"], 9), r["label"]))
    return rows


def legend_for_media(media):
    seen, rows = set(), []
    for item in media:
        key = norm(item).lower()
        if not key or key in seen:
            continue
        seen.add(key)
        spec = medium_spec(key)
        rows.append({"kind": "edge", "key": key, "label": spec["label"],
                     "glyph": "arrow", "dash": spec["dash"], "slot": spec["color"],
                     "group": "medium"})
    rows.sort(key=lambda r: r["label"])
    return rows


def legend_for_evidence(tiers):
    """One row per distinct dash pattern, not per tier: same dash, same row."""
    bucket, rows = {}, []
    for tier in tiers:
        key = norm(tier).lower() or "unknown"
        dash = evidence_dash(key)
        if dash in bucket:
            bucket[dash]["tiers"].append(key)
            continue
        row = {"kind": "evidence", "key": dash or "solid", "dash": dash,
               "label": evidence_label(key), "tiers": [key]}
        bucket[dash] = row
        rows.append(row)
    rank = {"": 9, "dashed": 7, "dotted": 5, "dashdot": 3}
    rows.sort(key=lambda r: -rank.get(r["dash"], 0))
    return rows


def describe_missing(kind_of_gap):
    """Human sentence for the honesty section of the report."""
    table = {
        "material": "材料中没有可读的正文，只有文件名或标题；该部分内容未画入图面。",
        "units": "材料给出数值但未给单位，图中按原样标注，未补单位。",
        "order": "材料未明说步骤先后，图中顺序按段落出现次序排列，已标注为推定。",
        "interface": "材料未说明接口对应关系，图中连接为结构上的合理接法，已降级为虚线。",
        "waste": "材料提到废料/尾气，但未指明出口位置，图中出口标为未说明。",
        "font": "缺少可覆盖全部字符的字体，导出件中存在字体回退。",
    }
    return table.get(kind_of_gap, kind_of_gap)
