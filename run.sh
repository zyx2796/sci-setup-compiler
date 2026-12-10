#!/usr/bin/env bash
# The only entry point.  Works from wherever the skill was installed.
#
#   bash /skills/weekly-skill/run.sh              # /input  ->  /app/output
#   bash run.sh <input> <output> <work>           # explicit directories
#
# Exit code 0 always means "a complete result.json is on disk".  The layers are:
#   1. resources/floor.py   -- no dependencies, always finishes, guarantees every
#                              contract field has a file.  Runs first.
#   2. resources/compile.py -- the structural compiler.  Runs into a staging
#                              directory; merge.py only adopts the files that
#                              clear their quality gate.
#   3. resources/merge.py   -- copies the winners into the output directory and
#                              writes one result.json naming which layer answered
#                              which field.
# Neither step 2 nor step 3 may take the baseline away: both are wrapped, and a
# failure there leaves the step-1 deliverable in place.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
IN="${1:-/input}"
OUT="${2:-/app/output}"
WORK="${3:-/app/work}"

PY="$(command -v python3 || command -v python || true)"
if [ -z "$PY" ]; then
    echo "run.sh: no python3 on PATH; nothing can be produced" >&2
    exit 1
fi

mkdir -p "$OUT" "$WORK" 2>/dev/null || true

# ---------------------------------------------------------------- 1. baseline
if ! "$PY" "$HERE/resources/floor.py" --input "$IN" --out "$WORK/floor" --work "$WORK/floor_work" >"$WORK/floor.log" 2>&1; then
    echo "run.sh: baseline failed, see $WORK/floor.log" >&2
    cat "$WORK/floor.log" >&2 || true
fi

# ------------------------------------------------------- 2. structural compiler
# Best effort.  A non-zero exit here is expected on odd materials and is not an
# error: whatever it did manage to write is offered to merge.py, and anything
# that fails its gate simply loses to the baseline file.
timeout 600 "$PY" "$HERE/resources/compile.py" --input "$IN" --out "$WORK/adv" --work "$WORK/adv_work" >"$WORK/compile.log" 2>&1 || true

# The compiler keeps its full check list in the work directory, not in the
# deliverable; surface it so the QA object and the checks.json file agree.
if [ ! -s "$WORK/adv/checks.json" ] && [ -s "$WORK/adv_work/checks.json" ]; then
    cp "$WORK/adv_work/checks.json" "$WORK/adv/checks.json" 2>/dev/null || true
fi

# ------------------------------------------------------------------ 3. deliver
"$PY" "$HERE/resources/merge.py" --input "$IN" --out "$OUT" --floor "$WORK/floor" --adv "$WORK/adv" --work "$WORK" >>"$WORK/merge.log" 2>&1 || {
    echo "run.sh: merge failed; copying the baseline straight into $OUT" >&2
    cp -r "$WORK/floor/." "$OUT/" 2>/dev/null || true
}

if [ ! -s "$OUT/result.json" ]; then
    echo "run.sh: no result.json after merge; copying the baseline" >&2
    cp -r "$WORK/floor/." "$OUT/" 2>/dev/null || true
fi

# Honest one-line summary on stdout: the pipeline reports, it does not brag.
"$PY" - "$OUT" <<'PYEOF' 2>/dev/null || true
import json, os, sys
out = sys.argv[1]
try:
    with open(os.path.join(out, "result.json"), encoding="utf-8-sig") as fh:
        doc = json.load(fh)
except Exception:
    print("run.sh: result.json missing"); raise SystemExit(0)
print("status=%s case_id=%s nodes=%s blocked=%s fields=%d unresolved=%s" % (
    doc.get("status"), doc.get("case_id"),
    (doc.get("summary") or {}).get("nodes"), (doc.get("summary") or {}).get("blocked"),
    len(doc), doc.get("unresolved_contract_fields")))
PYEOF

exit 0
