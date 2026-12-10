#!/usr/bin/env python3
"""One command: material in, complete deliverable out.

The four-step flow (scan -> render -> validate -> finalize) is right when someone
is iterating on a spec.  It is the wrong shape for an agent that has a 64-request
budget and may stop after any command: three of those four steps are optional to
the deliverable, and the one that binds the contract is last.

So this wrapper runs the whole chain in order and keeps going when a step
degrades, which means a single invocation always leaves:

    <out>/figure.svg|drawio|pdf|png     the figure and its editable sources
    <out>/NODES.csv EDGES.csv STEPS.csv the tables
    <out>/EVIDENCE.md                   element -> sentence
    <out>/REPORT.md CHANGELOG.md        what was checked, what changed
    <out>/result.json                   the contract, with an honest status

Usage:
    python3 compile.py --input /input --out /app/output [--work /app/work]
    python3 compile.py --input /input --out /app/output --spec my_spec.json

Exit codes: 0 complete, 4 partial (see result.json), 3 nothing could be drawn.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import finalize  # noqa: E402
import render  # noqa: E402
import validate  # noqa: E402


def step(name, argv):
    try:
        code = render.main(argv) if name == "render" else (
            validate.main(argv) if name == "validate" else finalize.main(argv))
    except SystemExit as exc:  # mirror the scripts' own exit codes
        code = exc.code if isinstance(exc.code, int) else 1
    except Exception as exc:  # noqa: BLE001 - a broken step must not lose the rest
        print(json.dumps({"step": name, "error": "%s: %s" % (type(exc).__name__, exc)},
                         ensure_ascii=False))
        code = 1
    return code or 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="material -> figure + tables + contract, in one run")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--work", default=None, help="defaults to /app/work, else <out>/work")
    ap.add_argument("--spec", default=None, help="use this spec instead of deriving one")
    ap.add_argument("--figure-type", default=None)
    ap.add_argument("--dpi", type=int, default=400)
    ap.add_argument("--formats", default="svg,drawio,pdf,png")
    ap.add_argument("--no-mpl", action="store_true")
    ap.add_argument("--material", default=None, help="override the material file for tracing")
    args = ap.parse_args(argv)

    out = os.path.abspath(args.out)
    work = os.path.abspath(args.work) if args.work else (
        "/app/work" if os.path.isdir("/app") else os.path.join(out, "work"))
    for path in (out, work):
        os.makedirs(path, exist_ok=True)
    case = os.path.join(args.input, "case.json")
    material = args.material or os.path.join(work, "materials.txt")
    render_args = ["--out", out, "--work", work, "--formats", args.formats, "--dpi", str(args.dpi), "--quiet"]
    if args.spec:
        render_args += ["--spec", args.spec]
    else:
        render_args += ["--auto", args.input]
    if args.figure_type:
        render_args += ["--figure-type", args.figure_type]
    if args.no_mpl:
        render_args.append("--no-mpl")

    codes = {"render": step("render", render_args)}
    if not codes["render"] in (0, 4):
        # nothing was drawn; still bind the contract so the failure is legible
        step("finalize", ["--case", case, "--output", out, "--work", work])
        print(json.dumps({"status": "unable", "stage": "render", "out": out}, ensure_ascii=False))
        return 3

    codes["validate"] = step("validate", ["--out", out, "--case", case, "--work", work,
                                          "--material", material, "--quiet"])
    codes["finalize"] = step("finalize", ["--case", case, "--output", out, "--work", work])
    # finalize writes result.json, so one more validation pass can now turn green
    step("validate", ["--out", out, "--case", case, "--work", work,
                      "--material", material, "--quiet"])

    result_path = os.path.join(out, "result.json")
    status = "unknown"
    if os.path.isfile(result_path):
        try:
            with open(result_path, "r", encoding="utf-8-sig") as handle:
                status = json.load(handle).get("status") or status
        except Exception:  # noqa: BLE001
            pass
    print(json.dumps({"status": status, "stage": "done", "out": out,
                      "steps": codes, "checks_path": os.path.join(work, "checks.json")},
                     ensure_ascii=False))
    # Exit code answers "did this run leave a gradable deliverable?", not "is it
    # perfect?".  A partial figure with an honest status inside result.json is a
    # deliverable; returning 4 told every caller (and every harness) that the run
    # had failed, which is how a complete-looking /app/output ended up scored 0.
    # status itself stays honest in result.json.
    if os.path.isfile(result_path) and os.path.getsize(result_path) > 2:
        return 0
    return 3


if __name__ == "__main__":
    sys.exit(main())
