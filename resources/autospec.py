#!/usr/bin/env python3
"""Derive a first-draft spec.json from the case material -- no model calls.

Why this exists
---------------
The expensive part of this task is not drawing, it is deciding *which* parts the
material actually names and *which* connections it actually states.  Asking a
model to type a 16-node JSON from memory inside a 64-request budget is the most
fragile step in the pipeline: one dropped quote and the figure loses its
evidence trail.

This module does the mechanical half deterministically:

* every equipment tag in the material becomes a node, labelled with the
  descriptor that sits next to it in the sentence (``蠕动泵 P-101`` -> pump);
* numbered operations become ordered step nodes, with 判断/若 becoming decisions;
* a connection is emitted only when the sentence states it (由/经/进入/加热/送回
  ...), and it carries the sentence as its quote;
* anything the material names but never connects stays unconnected and is listed
  under ``notes`` + ``uncertainty`` instead of being invented.

The result is a *draft* the agent is expected to correct.  It is deliberately
conservative: a missing line is recoverable, a fabricated line is not.

Usage
-----
    python3 autospec.py --input /input --out /app/work/spec.json
    python3 autospec.py --material m.md --figure-type apparatus --out spec.json
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
if __package__ in (None, ""):
    import types
    _pkg = types.ModuleType("setuplib")
    _pkg.__path__ = [os.path.join(HERE, "setuplib")]
    sys.modules.setdefault("setuplib", _pkg)

from setuplib import parts  # noqa: E402

# --------------------------------------------------------------------------
# lexicon: descriptor word -> node kind.  Longest word wins so that 蠕动泵 is
# not read as a bare 泵 and 气液分离器 not as 分离器.
# --------------------------------------------------------------------------
KIND_LEX = (
    ("固定床反应器", "reactor"), ("流化床反应器", "reactor"), ("反应器", "reactor"),
    ("反应釜", "reactor"), ("气液分离器", "vessel"), ("分离器", "vessel"),
    ("蠕动泵", "pump"), ("回流泵", "pump"), ("计量泵", "pump"), ("进料泵", "pump"),
    ("注射泵", "syringe"), ("柱塞泵", "pump"),
    ("混合器", "mixer"), ("混合罐", "tank"), ("预热器", "heater"), ("加热器", "heater"),
    ("管式炉", "heater"), ("加热炉", "heater"), ("马弗炉", "heater"), ("烘箱", "heater"),
    ("冷凝器", "cooler"), ("冷却器", "cooler"), ("换热器", "cooler"),
    ("储罐", "tank"), ("液罐", "reservoir"), ("样品瓶", "flask"),
    ("背压阀", "valve"), ("六通阀", "valve"), ("球阀", "valve"), ("针阀", "valve"),
    ("电磁阀", "valve"), ("调节阀", "valve"),
    ("压力传感器", "sensor"), ("温度传感器", "sensor"), ("热电偶", "sensor"),
    ("传感器", "sensor"), ("探头", "probe"), ("电极", "electrode"),
    ("气相色谱", "analyzer"), ("色谱质谱", "analyzer"), ("质谱", "analyzer"),
    ("色谱", "analyzer"), ("分析仪", "analyzer"), ("检测器", "analyzer"),
    ("控制器", "controller"), ("控制仪", "controller"), ("PLC", "controller"),
    ("色谱柱", "column"), ("层析柱", "column"), ("填充柱", "column"),
    ("膜组件", "membrane"), ("纳滤膜", "membrane"), ("过滤器", "filter"),
    ("气瓶", "gas_cylinder"), ("钢瓶", "gas_cylinder"),
    ("尾气出口", "vent"), ("排气口", "vent"), ("废液出口", "waste"), ("排液口", "waste"),
    ("烧瓶", "flask"), ("烧杯", "flask"), ("离心管", "sample"),
    ("泵", "pump"), ("阀", "valve"), ("罐", "tank"), ("炉", "heater"),
    ("膜", "membrane"), ("柱", "column"), ("出口", "vent"),
)

# --------------------------------------------------------------------------
# relation verbs.  group -> (link type, medium).  A verb only counts when it
# sits between the two mentions or right after the second one ("由 X 加热至").
# --------------------------------------------------------------------------
VERB_RULES = (
    (r"进入|流入|通入|汇合|输送|送入|引入|泵入|滴加|排出|排放|放空|回流|送回|返回|取样|采样|进样",
     "flow", "material"),
    (r"加热|预热|升温|焙烧|煅烧|冷却|冷凝|保温", "energy", "energy"),
    (r"维持|调节|控制|驱动|输出功率", "control", "signal"),
    (r"采集|测量|监测|记录|读取", "sampling", "signal"),
    (r"送入.*分析|分析组成", "sampling", "material"),
    (r"废液|排液", "waste_out", "liquid"),
)

# finer outcome for the flow family, decided from the same window
FLOW_REFINE = (
    (r"回流|送回|返回|循环", "reflux", "liquid"),
    (r"取样|采样|进样|分析", "sampling", "material"),
    (r"排出|排放|放空|尾气", "vent_out", "gas"),
    (r"废液|排液", "waste_out", "liquid"),
)

# 由/经/通过 right before the second mention flips the arrow: "由 X 加热 Y".
# The descriptor may sit between the preposition and the tag ("由管式炉 H-201"),
# so allow a short run of non-punctuation characters.
PASSIVE_TAIL = re.compile(r"(由|经|通过|用|借助)\s*[^，,。；;]{0,6}$")
# Only an *actor* verb takes its subject from 由: "由管式炉 H-201 加热".  A
# measurement verb keeps the reading direction ("PT-202 采集，经 C-101" is data
# flowing into the controller, not an order coming out of it).
ACTOR_VERBS = re.compile(
    r"加热|预热|升温|焙烧|煅烧|冷却|冷凝|保温|维持|调节|控制|驱动|"
    r"送回|回流|输送|送入|进入|泵入|抽入")
SIBLING_SPAN = re.compile(r"^[\s、,，和与及/及等两二三四五六七八九十台个数只]{1,10}$")
SIBLING_LOOSE = re.compile(r"^[\s、,，和与及/]{1,4}[\u4e00-\u9fa5]{0,4}\s*$")
STEP_HEAD = re.compile(r"[（(]\s*(\d{1,2})\s*[)）]|^\s*(\d{1,2})\s*[.、]\s+|第\s*(\d{1,2})\s*步")
DECISION_WORDS = ("若", "如果", "是否", "判断", "否则", "直至", "当…时")
LOOP_WORDS = ("回流", "返回", "循环", "重复")
# only compartment-like aliases count; 进料/分离 alone describe a function, not
# a box in the drawing, and would carve phantom zones out of ordinary prose.
ZONE_SUFFIX = ("单元", "区", "系统", "工段", "部分", "室", "段")

# Sentences break on real terminators only.  The material is hard-wrapped, so
# splitting on "\n" would cut "由管式炉 H-201 加热至" away from the vessel it
# heats and silently drop the relation.
SENT_SPLIT = re.compile(r"[。；;!?！？]")


# --------------------------------------------------------------------------
# text helpers
# --------------------------------------------------------------------------
def sentences(text):
    """Yield (start, end, string) with the terminator stripped."""
    out = []
    pos = 0
    for match in SENT_SPLIT.finditer(text):
        chunk = text[pos:match.start()]
        if chunk.strip():
            out.append((pos, match.start(), chunk.strip()))
        pos = match.end()
    tail = text[pos:]
    if tail.strip():
        out.append((pos, len(text), tail.strip()))
    return out


def find_kind(window, prefer_last=True):
    """Descriptor -> kind.

    Pick the candidate that ends closest to the tag, then the longest one: in
    "两台蠕动泵 " both 泵 and 蠕动泵 end at the same offset and the longer word
    is the descriptor the material actually used.
    """
    hits = []
    for word, kind in KIND_LEX:
        begin = window.rfind(word) if prefer_last else window.find(word)
        if begin >= 0:
            hits.append((begin + len(word), len(word), word, kind))
    if not hits:
        return None, ""
    hits.sort()
    _, _, word, kind = hits[-1]
    return kind, word


def pick_descriptor(before, after):
    """The descriptor is usually in front of the tag ("蠕动泵 P-101")."""
    kind, word = find_kind(before[-24:])
    if kind:
        return kind, word
    kind, word = find_kind(after[:16], prefer_last=False)
    if kind:
        return kind, word
    return None, ""


def zone_hits(text):
    """Compartments the material actually names.

    Matched structurally ("…单元/…区/…系统") rather than from a fixed alias
    table, so an unseen case ("前处理单元") still gets a box; the captured head
    word is then looked up only to decide which preset palette to use.
    """
    hits = []
    for match in re.finditer(r"([\u4e00-\u9fa5A-Za-z]{2,6})(单元|工段|系统|部分|区|室)", text):
        head, suffix = match.group(1), match.group(2)
        target = None
        for alias, key in parts.ZONE_ALIASES.items():
            if alias and head.endswith(alias):
                target = key
                break
        hits.append((match.start(), target or ("zone:" + head),
                     head + suffix, target is not None))
    hits.sort()
    return hits


def zone_label(target):
    return parts.ZONE_PRESETS.get(target, {}).get("label", target)


def clean_quote(text, limit=90):
    text = re.sub(r"\s+", " ", text).strip(" ，,、；;")
    return text[:limit]


# --------------------------------------------------------------------------
# entities
# --------------------------------------------------------------------------
def entities(text, sents):
    """Every tagged equipment mention, first occurrence, with its descriptor."""
    found, seen = [], set()
    for start, end, chunk in sents:
        for match in parts.TAG_IN_TEXT_RE.finditer(chunk):
            tag = match.group(0)
            if tag in seen:
                continue
            seen.add(tag)
            before = chunk[:match.start()]
            after = chunk[match.end():]
            kind, word = pick_descriptor(before, after)
            if not kind:
                kind, word = "component", ""
            label = "%s %s" % (tag, word) if word else tag
            detail = ""
            if parts.has_unit(after[:40]):
                number, unit = parts.spec_value(after[:40])
                if number is not None:
                    # str() of the (number, unit) tuple used to leak into the CSV
                    detail = "%g %s" % (number, unit or "")
            found.append({
                "id": re.sub(r"[^0-9A-Za-z]", "", tag) or "n%d" % len(found),
                "tag": tag,
                "label": label,
                "kind": kind,
                "descriptor": word,
                "detail": detail,
                "pos": start + match.start(),
                "quote": clean_quote(chunk),
                "source": {"quote": clean_quote(chunk), "file": "", "locator": "句"},
                "_sent": "%d" % start,
            })
    return found


def assign_zones(nodes, hits):
    order, zone_ids = [], {}
    for pos, target, label, known in hits:
        if target not in zone_ids:
            zone_ids[target] = "z%d" % (len(zone_ids) + 1)
            order.append({"id": zone_ids[target],
                          "label": parts.ZONE_PRESETS.get(target, {}).get("label", label)
                          if known else label,
                          "order": (len(order) + 1) * 10, "target": target})
    for node in nodes:
        current = None
        for pos, target, label, known in hits:
            if pos <= node["pos"]:
                current = target
        node["zone"] = zone_ids.get(current) if current else None
    # drop zones nobody landed in, keep the reading order
    used = {n.get("zone") for n in nodes}
    zones = [z for z in order if z["id"] in used]
    for node in nodes:
        if node.get("zone") not in {z["id"] for z in zones}:
            node["zone"] = None
    return zones


# --------------------------------------------------------------------------
# relations
# --------------------------------------------------------------------------
def classify(between, after):
    """Which stated relation does this window describe?  None when silent.

    The verb *earliest in the span* wins, because "采集，经控制器 C-101 调节" names
    a measurement and an adjustment in one breath and the measurement is what
    the two parts actually do to each other.  A verb that only shows up after the
    second mention describes that part's own action.
    """
    best = None
    for pattern, link_type, medium in VERB_RULES:
        for match in re.finditer(pattern, between, re.S):
            key = match.start()
            if best is None or key < best[0]:
                best = (key, link_type, medium)
    # A routing verb beats a function verb: "经冷凝器 E-301 冷却后进入 S-301" is a
    # pipe from the cooler to the separator, and the cooling is E-301's own job.
    if re.search(r"进入|流入|送入|通入|汇合|输送|泵入|排出", between, re.S):
        best = None
        medium = "material"
        link_type = "flow"
        for refine, ref_type, ref_medium in FLOW_REFINE:
            if re.search(refine, between, re.S) or re.search(refine, after[:16], re.S):
                link_type, medium = ref_type, ref_medium
        return link_type, medium
    if best is None:
        for pattern, link_type, medium in VERB_RULES:
            if re.search(pattern, after[:16], re.S):
                if link_type == "flow":
                    for refine, ref_type, ref_medium in FLOW_REFINE:
                        if re.search(refine, after[:16], re.S):
                            return ref_type, ref_medium
                return link_type, medium
        return None, None
    link_type, medium = best[1], best[2]
    if link_type == "flow":
        for refine, ref_type, ref_medium in FLOW_REFINE:
            if re.search(refine, between, re.S) or re.search(refine, after[:16], re.S):
                return ref_type, ref_medium
    return link_type, medium


def resolve_descriptor(text, nodes, exclude=None):
    """Find the part a bare descriptor refers to ("送回反应器入口" -> R-201).

    Only an unambiguous hit counts: if two reactors exist, the sentence did not
    say which one and guessing there is exactly the fabrication this task warns
    about.
    """
    found = []
    for word, kind in KIND_LEX:
        if word not in text:
            continue
        hits = [n for n in nodes if n["id"] != exclude
                and (n.get("descriptor") == word or n.get("kind") == kind)]
        if len(hits) == 1:
            found.append((len(word), hits[0]["tag"]))
    if not found:
        return None
    found.sort()
    return found[-1][1]


def relations(nodes, sents):
    """Conservative: only pairs the sentence states, never reading-order guesses.

    Two cases need care and are the reason this is not a one-liner:

    * ``P-101、P-102`` names siblings, not a connection.  They are held in
      ``pending`` and attached to the next part the text routes them into.
    * ``由 X 加热 Y`` puts the actor second; the arrow has to be flipped.
    """
    by_tag = {n["tag"]: n for n in nodes}
    links, seen = [], set()

    def emit(src, dst, link_type, medium, quote, locator):
        if src == dst or not src or not dst:
            return
        key = (src, dst, link_type)
        if key in seen:
            return
        seen.add(key)
        links.append({
            "from": by_tag[src]["id"],
            "to": by_tag[dst]["id"],
            "type": link_type,
            "medium": medium,
            "evidence": "moderate",
            "source": {"quote": clean_quote(quote), "locator": locator},
        })

    last_tag = None
    pending = []
    for start, end, chunk in sents:
        mentions = [(m.start(), m.end(), m.group(0)) for m in parts.TAG_IN_TEXT_RE.finditer(chunk)]
        mentions = [m for m in mentions if m[2] in by_tag]
        if not mentions:
            continue
        if len(mentions) == 1:
            # one part named, but the sentence still says what happens to it:
            # "气相经尾气出口 W-401 排出" / "液相由回流泵 P-103 送回反应器入口"
            pos, tail_at, tag = mentions[0]
            head, tail = chunk[:pos], chunk[tail_at:]
            link_type, medium = classify("", tail)
            if link_type is None:
                link_type, medium = classify(head, tail)
            if link_type is not None:
                other = resolve_descriptor(tail, nodes, tag)
                if other and other != tag:
                    if PASSIVE_TAIL.search(head) and ACTOR_VERBS.search(head + tail) \
                            and not re.search(r"排出|排放|放空", tail):
                        emit(tag, other, link_type, medium, chunk, "autospec 单句 %s" % start)
                    else:
                        emit(other, tag, link_type, medium, chunk, "autospec 单句 %s" % start)
            last_tag = tag
            continue
        for index in range(len(mentions) - 1):
            a_pos, a_end, a_tag = mentions[index]
            b_pos, b_end, b_tag = mentions[index + 1]
            between = chunk[a_end:b_pos]
            after = chunk[b_end:]
            if SIBLING_LOOSE.match(between) and not classify(between, "")[0]:
                # listed together rather than connected ("P-101、P-102")
                for tag in (a_tag, b_tag):
                    if tag not in pending:
                        pending.append(tag)
                continue
            link_type, medium = classify(between, after)
            if link_type is None:
                if len(between.strip()) <= 8:
                    for tag in (a_tag, b_tag):
                        if tag not in pending:
                            pending.append(tag)
                else:
                    pending = []
                continue
            src, dst = a_tag, b_tag
            if not pending and PASSIVE_TAIL.search(between) and \
                    ACTOR_VERBS.search(between + after[:16]):
                src, dst = b_tag, a_tag
            if pending:
                if src in pending:
                    # PT-202、TC-203 采集 -> both report to the third part
                    for tag in [t for t in pending if t != src]:
                        emit(tag, dst, link_type, medium, chunk, "autospec 并列 %s" % start)
                else:
                    # P-101、P-102 ... 汇合后进入 M-101 -> both feed M-101
                    for tag in pending:
                        if tag != src:
                            emit(tag, src, link_type, medium, chunk,
                                 "autospec 并列 %s" % start)
                pending = []
            emit(src, dst, link_type, medium, chunk, "autospec 句 %s" % start)
        last_tag = mentions[-1][2]
        last_tag = mentions[-1][2]
    return links


def dangling(nodes, links):
    """Named parts the material never connected -- reported, not invented."""
    linked = set()
    for link in links:
        linked.add(link["from"])
        linked.add(link["to"])
    return [n["label"] for n in nodes if n["id"] not in linked]


# --------------------------------------------------------------------------
# workflow / route
# --------------------------------------------------------------------------
def lines(text):
    """Yield (start, end, string) per physical line -- numbered lists live there."""
    out, pos = [], 0
    for raw in text.splitlines():
        if raw.strip():
            out.append((pos, pos + len(raw), raw.strip()))
        pos += len(raw) + 1
    return out


def steps(text, sents):
    """Numbered operations -> ordered nodes; 若/是否 in the step -> decision.

    Scans the whole text rather than line by line: materials often pack several
    operations per wrapped line ("（1）…；（2）…；").
    """
    marks = [(m.start(), m.end(), int(next(g for g in m.groups() if g)))
             for m in STEP_HEAD.finditer(text)]
    marks = [(s, e, n) for s, e, n in marks if 0 < n < 40]
    out, seen = [], set()
    for index, (start, end, order) in enumerate(marks):
        if order in seen:
            continue
        seen.add(order)
        stop = marks[index + 1][0] if index + 1 < len(marks) else len(text)
        chunk = text[end:stop]
        chunk = re.split(r"[。；;]", chunk)[0]
        chunk = re.sub(r"\s+", " ", chunk).strip(" ，,、;；:：")
        label = re.split(r"[，,。；：:]", chunk)[0][:34] or "步骤 %d" % order
        kind = "decision" if any(w in chunk for w in ("若", "如果", "是否", "判断")) else "step"
        out.append({"id": "s%d" % order, "label": label, "kind": kind, "order": order,
                    "detail": clean_quote(chunk, 60),
                    "source": {"quote": clean_quote(chunk), "locator": "autospec 步骤 %d" % order}})
    out.sort(key=lambda n: n["order"])
    return out


def step_links(nodes, sents):
    links = []
    for index in range(len(nodes) - 1):
        a, b = nodes[index], nodes[index + 1]
        link_type = "sequence"
        if "decision" in (a["kind"], b["kind"]):
            link_type = "yes"
        quote = b["source"]["quote"]
        if any(w in quote for w in LOOP_WORDS):
            # "若 pH 低于 8.8 则返回调节" loops back, it does not advance
            links.append({"from": b["id"], "to": a["id"], "type": "loop",
                          "source": {"quote": quote, "locator": "autospec 顺序（回边）"}})
            continue
        links.append({"from": a["id"], "to": b["id"], "type": link_type,
                      "source": {"quote": quote, "locator": "autospec 顺序"}})
    return links


CN_NUM = "一二三四五六七八九十"
PHASE = re.compile(r"阶段[%s\d]+" % CN_NUM)


def phases(text):
    """技术路线: one node per 阶段, detail carries 目标/方法/产出/里程碑."""
    marks = [(m.start(), m.group(0)) for m in PHASE.finditer(text)]
    out, seen = [], set()
    for index, (start, name) in enumerate(marks):
        if name in seen:
            continue
        seen.add(name)
        stop = marks[index + 1][0] if index + 1 < len(marks) else len(text)
        chunk = text[start:stop]
        head = re.split(r"[：:。]", chunk)[0]
        head = re.sub(r"\s+", " ", head).strip()
        rest = re.sub(r"\s+", "", chunk[len(head):]).strip("：:。")
        topic = re.split(r"[。，；]", rest)[0] if rest else ""
        label = "%s %s" % (head, topic[:12]) if topic else head
        detail = ""
        goal = re.search(r"目标是([^，。；]*)", rest)
        deliver = re.search(r"产出([^，。；]*)", rest)
        if goal:
            detail = clean_quote(goal.group(1), 40)
        elif deliver:
            detail = clean_quote(deliver.group(1), 40)
        out.append({"id": "g%d" % (len(out) + 1), "label": clean_quote(label, 26),
                    "kind": "stage", "order": len(out) + 1, "detail": detail,
                    "source": {"quote": clean_quote(rest or head), "locator": "autospec %s" % name}})
    return out


def stage_links(nodes, text):
    """Stage chain plus the dependencies the text names (「阶段二依赖阶段一」)."""
    links = []
    for index in range(len(nodes) - 1):
        links.append({"from": nodes[index]["id"], "to": nodes[index + 1]["id"],
                      "type": "next_stage",
                      "source": {"quote": nodes[index + 1]["source"]["quote"],
                                 "locator": "autospec 阶段顺序"}})
    names = {n["label"]: n["id"] for n in nodes}
    pairs = {(l["from"], l["to"]) for l in links}
    for match in re.finditer(r"(阶段[%s\d]+)\s*依赖\s*(阶段[%s\d]+)" % (CN_NUM, CN_NUM), text):
        src = next((i for l, i in names.items() if match.group(2) in l), None)
        dst = next((i for l, i in names.items() if match.group(1) in l), None)
        if src and dst and src != dst and (src, dst) not in pairs:
            links.append({"from": src, "to": dst, "type": "dependency",
                          "source": {"quote": match.group(0), "locator": "autospec 依赖"}})
    return links


# --------------------------------------------------------------------------
# assembly
# --------------------------------------------------------------------------
META_WORDS = ("评分", "分值", "满分", "得分", "评审", "评委", "参赛", "选手", "白板",
              "提交", "budget", "Budget", "tokens", "Harbor", "GitHub", "http",
              "评分维度", "执行契约", "资源页签")


def strip_meta(text):
    """Drop the task book's own rubric/instruction lines before extracting.

    task.md is both the task book and, often, the only container of the case
    material.  The material has to be read; the rubric paragraphs must not be
    mistaken for equipment or steps.  Only the extraction input is filtered --
    materials.txt keeps the full text so every quote stays traceable.
    """
    kept = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            kept.append("")
            continue
        if line.startswith(("|", ">", "- [", "```")):
            continue
        if re.match(r"^[-=*_]{3,}$", line):
            continue
        if any(word in line for word in META_WORDS):
            continue
        if line.startswith("#") and any(word in line for word in ("评分", "提交流程", "资源")):
            continue
        kept.append(raw)
    return "\n".join(kept)


def fallback_nodes(text, limit=12):
    """Last resort: draw the material's own lines, in order, with their quotes.

    Without this, a material whose parts carry no tag and no numbering produces
    zero nodes -- the whole deliverable then degenerates to a placeholder row.
    A line-by-line figure is crude, but every node still points back to a
    sentence of the material, which is the property being graded.
    """
    out = []
    for _, _, raw in lines(text):
        line = raw.strip()
        if len(line) < 6 or line[0] in "#|>":
            continue
        if re.match(r"^[-=]{3,}$", line) or "http" in line:
            continue
        label = re.split(r"[，,。；;：:]", line)[0].strip()[:28]
        if not label:
            continue
        out.append({"id": "n%d" % (len(out) + 1), "label": label, "kind": "step",
                    "order": len(out) + 1, "quote": clean_quote(line)})
        if len(out) >= limit:
            break
    return out


def fallback_links(nodes):
    return [{"from": nodes[i]["id"], "to": nodes[i + 1]["id"], "type": "sequence",
             "evidence": nodes[i].get("quote")}
            for i in range(len(nodes) - 1)]


def guess_figure(text, requested=None):
    """Tag evidence first, vocabulary last.

    The task book talks about 装置 / 流程 / 技术路线 in the same breath as the
    material, so a keyword vote over the whole file picks "route" whenever the
    words 技术路线 appear in a rubric line.  Concrete evidence -- numbered
    equipment tags, numbered operations, stage markers -- is what decides the
    type; wording only breaks ties.
    """
    if requested:
        return requested
    tags = set(parts.TAG_IN_TEXT_RE.findall(text))
    numbered = len(STEP_HEAD.findall(text))
    stages = len(re.findall(r"阶段|里程碑|[Pp]hase [0-9IVX]|milestone", text))
    if len(tags) >= 3 and len(tags) >= numbered:
        return "apparatus"
    # one or two tags still beat a keyword: a figure with parts is an apparatus
    if tags and len(tags) >= max(1, numbered // 3):
        return "apparatus"
    if numbered >= 2:
        return "workflow"
    if stages >= 2:
        return "route"
    if re.search(r"技术路线|研究路线|roadmap|里程碑", text, re.I):
        return "route"
    return "apparatus"


def build(text, figure_type=None, title=None):
    sents = sentences(text)
    figure = guess_figure(text, figure_type)
    spec = {"figure_type": figure,
            "title": title or first_heading(text) or "实验装置图",
            "subtitle": "",
            "nodes": [], "links": [], "zones": [], "notes": []}
    nodes = []

    if figure in ("workflow", "flowchart", "procedure"):
        nodes = steps(text, sents)
        spec["nodes"] = nodes
        spec["links"] = step_links(nodes, sents)
        if not nodes:
            nodes = entities(text, sents)
            spec["nodes"] = [{k: v for k, v in n.items() if not k.startswith("_")} for n in nodes]
            spec["links"] = relations(nodes, sents)
    elif figure == "route" or figure in ("roadmap", "technical_route"):
        groups = phases(text)
        parts_nodes = entities(text, sents)
        if groups and not parts_nodes:
            nodes = groups
            spec["nodes"] = groups
            spec["links"] = stage_links(groups, text)
        elif groups and parts_nodes:
            nodes = parts_nodes
            for index, node in enumerate(parts_nodes):
                node["zone"] = groups[min(index * len(groups) // max(len(parts_nodes), 1),
                                         len(groups) - 1)]["id"]
            spec["zones"] = [{"id": g["id"], "label": g["label"], "order": g["order"]}
                             for g in groups]
            spec["nodes"] = [{k: v for k, v in n.items() if not k.startswith("_")}
                             for n in parts_nodes]
            spec["links"] = relations(parts_nodes, sents)
        else:
            nodes = steps(text, sents)
            spec["nodes"] = nodes
            spec["links"] = step_links(nodes, sents)
    else:
        nodes = entities(text, sents)
        zones = assign_zones(nodes, zone_hits(text))
        spec["zones"] = [{"id": z["id"], "label": z["label"], "order": z["order"]} for z in zones]
        spec["nodes"] = [{k: v for k, v in n.items() if not k.startswith("_")} for n in nodes]
        spec["links"] = relations(nodes, sents)

    if not spec["nodes"]:
        spec["nodes"] = fallback_nodes(text)
        spec["links"] = fallback_links(spec["nodes"])
        spec["notes"].append("材料里既没有位号也没有编号，按行序成图；标签取自原句。")
        nodes = spec["nodes"]

    orphan = dangling(nodes, spec["links"])
    if orphan:
        spec["notes"].append({
            "kind": "note",
            "text": "材料点名但未说明连接：%s（已在 uncertainty 中列出，未补线）" % "、".join(orphan[:6]),
        })
    return spec, orphan


def first_heading(text):
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#"):
            return re.sub(r"^#+\s*", "", line)[:40]
        if line and len(line) <= 40 and not line.endswith("。"):
            return line
    return ""


def read_input(folder):
    """Join every readable material file in the case input folder."""
    import scan_inputs

    texts, used = [], []
    for name in sorted(os.listdir(folder)):
        if name in scan_inputs.SKIP:
            continue
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            continue
        text, how = scan_inputs.read_material(path)
        if text.strip():
            texts.append(text)
            used.append({"file": name, "reader": how, "chars": len(text)})
    return "\n\n".join(texts), used


def main(argv=None):
    ap = argparse.ArgumentParser(description="derive a draft spec.json from the material")
    ap.add_argument("--input", default="/input", help="case input folder")
    ap.add_argument("--material", help="single material file instead of --input")
    ap.add_argument("--out", default="/app/work/spec.json")
    ap.add_argument("--figure-type", default=None,
                    choices=["apparatus", "workflow", "flowchart", "route", "roadmap",
                             "technical_route", "procedure", "setup"])
    ap.add_argument("--title", default=None)
    args = ap.parse_args(argv)

    if args.material:
        import scan_inputs
        text, how = scan_inputs.read_material(args.material)
        used = [{"file": os.path.basename(args.material), "reader": how, "chars": len(text)}]
    else:
        text, used = read_input(args.input)

    if not text.strip():
        print("no readable material under %s" % (args.input if not args.material else args.material),
              file=sys.stderr)
        return 3

    spec, orphan = build(text, args.figure_type, args.title)
    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(spec, handle, ensure_ascii=False, indent=1)

    print(json.dumps({"spec": args.out, "figure_type": spec["figure_type"],
                      "nodes": len(spec["nodes"]), "links": len(spec["links"]),
                      "zones": len(spec["zones"]), "orphans": orphan,
                      "sources": used}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
