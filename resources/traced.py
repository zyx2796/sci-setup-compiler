#!/usr/bin/env python3
"""Trace one element of the finished figure back to the sentence that justifies it.

    python3 traced.py --out /app/output --element node:P101
    python3 traced.py --out /app/output --element edge:S301->W401
    python3 traced.py --out /app/output --list nodes|edges

The reviewer's question is always "where does this box come from".  This prints
the quote, the locator, and whether the quote is actually present in the material
that was read -- a quote that cannot be found is a fabrication, not a source.
"""

import argparse
import json
import os
import re
import sys
import unicodedata


def norm(text):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(text or ""))).strip()


def tight(text):
    return re.sub(r"[\s,，;；:：、.。()（）\[\]【】\-—_/]", "", norm(text)).lower()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", default=None)
    ap.add_argument("--element", default="")
    ap.add_argument("--list", default="")
    args = ap.parse_args(argv)

    work = args.work or os.path.join(args.out, "work")
    spec_path = os.path.join(work, "spec.normalized.json")
    if not os.path.isfile(spec_path):
        raise SystemExit("找不到 %s：先跑 render.py" % spec_path)
    with open(spec_path, "r", encoding="utf-8") as handle:
        spec = json.load(handle)
    material = ""
    mat_path = os.path.join(work, "materials.txt")
    if os.path.isfile(mat_path):
        with open(mat_path, "r", encoding="utf-8", errors="replace") as handle:
            material = handle.read()

    nodes = {n["id"]: n for n in spec["nodes"]}
    links = {(l["from"], l["to"]): l for l in spec["links"]}

    if args.list:
        if args.list.startswith("node"):
            for nid, node in nodes.items():
                print("%s\t%s\t%s" % (nid, node["kind"], node["label"]))
        else:
            for (a, b), link in links.items():
                print("%s->%s\t%s\t%s" % (a, b, link["type"], link.get("label") or ""))
        return 0

    element = args.element or ""
    if not element:
        raise SystemExit("用 --element node:ID 或 edge:A->B，或用 --list")
    if element.startswith("node:"):
        nid = element.split(":", 1)[1]
        node = nodes.get(nid)
        if not node:
            raise SystemExit("没有节点 %r" % nid)
        src = node.get("source") or {}
        payload = {"element": "node:%s" % nid, "label": node["label"], "kind": node["kind"],
                   "zone": node.get("zone", ""), "detail": node.get("detail", ""),
                   "quote": src.get("quote", ""), "locator": src.get("locator", ""),
                   "quote_found_in_material": bool(src.get("quote")) and tight(src["quote"])[:60] in tight(material)}
    elif element.startswith("edge:"):
        body = element.split(":", 1)[1]
        if "->" not in body:
            raise SystemExit("edge 需要 A->B 形式")
        a, b = body.split("->", 1)
        link = links.get((a.strip(), b.strip()))
        if not link:
            raise SystemExit("没有连线 %r" % body)
        src = link.get("source") or {}
        payload = {"element": "edge:%s->%s" % (a, b), "type": link["type"],
                   "glyph": link["type"], "evidence": link.get("evidence"),
                   "medium": link.get("medium"), "label": link.get("label", ""),
                   "quote": src.get("quote", ""), "locator": src.get("locator", ""),
                   "quote_found_in_material": bool(src.get("quote")) and tight(src["quote"])[:60] in tight(material)}
    else:
        raise SystemExit("不认识的元素形式：%s" % element)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["quote_found_in_material"] else 3


if __name__ == "__main__":
    sys.exit(main())
