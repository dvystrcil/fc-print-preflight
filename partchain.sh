#!/usr/bin/env bash
# Send a FreeCAD project through the print chain, on your own computer. How-to:
# https://github.com/dvystrcil/vt350/blob/main/platform/chain/README.md
#
#   partchain.sh --init <project.FCStd> [--body LABEL]    write an empty About your part file, to fill in: how the part is printed and used
#   partchain.sh <project.FCStd> [--out DIR] [--profile print-profile.json] [--expect old.receipt.json]
#
#   --body    the project holds more than one body: the label of the one this file is for
#   --out     where the STEP, STL and receipt go. Default: <project>-print/ beside the project
#   --profile the printer's data. Default: PRINT_PROFILE
#   --expect  a receipt from an earlier run (yours or somebody else's): fail if this isn't the same part (one-part projects)
# The project is never changed. The last line is "partchain: OK ..." (exit 0) or "partchain: FAILED ..." (exit 1).
# FreeCAD: FREECAD_APPIMAGE when it is set, else the one it finds (find_freecad.sh has the places). HEAVY_RUN is optional: a program that starts FreeCAD for you, such as a queue for heavy jobs.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
P=""; OUT=""; INIT=0; BODY=""; EXPECT=""; PROFILE="${PRINT_PROFILE:-}"
while (( $# )); do
    case "$1" in
        --out) OUT="$2"; shift 2 ;;
        --profile) PROFILE="$2"; shift 2 ;;
        --expect) EXPECT="$2"; shift 2 ;;
        --body) BODY="$2"; shift 2 ;;
        --init) INIT=1; shift ;;
        -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
        *) [[ -z "$P" ]] || { echo "partchain: one project at a time" >&2; exit 2; }; P="$1"; shift ;;
    esac
done
[[ -n "$P" ]] || { echo "usage: partchain.sh [--init] <project.FCStd>  (--help for more)" >&2; exit 2; }
fail() { echo "partchain: FAILED: $1" >&2; exit 1; }
[[ -f "$P" ]] || fail "no file $P"
case "${P,,}" in
    *.fcstd) ;;
    *.stl|*.step|*.stp) fail "$P is a finished shape. The chain starts from a FreeCAD project: draw it again as one (https://github.com/dvystrcil/vt350/blob/main/platform/chain/README.md, \"I only have an STL or a STEP\")" ;;
    *) fail "$P isn't a FreeCAD project (.FCStd)" ;;
esac
P="$(realpath "$P")"
if (( INIT )); then exec "$HERE/printcheck.sh" --init "$P" --note "${P%.*}${BODY:+-$BODY}.print.json"; fi
[[ -n "$PROFILE" ]] || fail "which printer? Give its numbers with --profile, or set PRINT_PROFILE. To make the file: python3 $HERE/print_preflight/printer.py my-printer.json (--help shows the numbers)"
[[ -f "$PROFILE" ]] || fail "no print profile $PROFILE"
[[ -z "$EXPECT" || -f "$EXPECT" ]] || fail "no receipt $EXPECT"
OUT="${OUT:-${P%.*}-print}"; mkdir -p "$OUT"; OUT="$(realpath "$OUT")"; NAME="$(basename "${P%.*}")"
source "$HERE/find_freecad.sh"; WHY="$(find_freecad 2>&1 >/dev/null)" || fail "$WHY"; find_freecad
QUEUE="${HEAVY_RUN:-}"; [[ -x "$QUEUE" ]] || QUEUE=""
LOG="$OUT/partchain.log"; rm -f "$LOG" "$OUT/$NAME.receipt.json"      # an old receipt must not stand in for this run's
PARTCHAIN_PROJECT="$P" PARTCHAIN_PROFILE="$(realpath "$PROFILE")" PARTCHAIN_OUT="$OUT" \
    PRINT_PREFLIGHT="$HERE" $QUEUE "${FREECAD[@]}" "$HERE/headless.FCMacro" >"$LOG" 2>&1 || true
# FreeCAD exits 0 even when a script fails to load: only the result line counts
grep -q '^partchain: ' "$LOG" || { tail -20 "$LOG" >&2; fail "FreeCAD stopped before a result (all of it: $LOG)"; }
sed -n '/^[^ ].*: \(OK\|FAILED\)$/,$p' "$LOG" | grep -E '^  (added|size|FAIL|warn) |^ {16}|: (OK|FAILED)' | grep -v '^partchain: ' || true
RESULT="$(grep '^partchain: ' "$LOG" | tail -1)"
if [[ -n "$EXPECT" ]]; then
    [[ -f "$OUT/$NAME.receipt.json" ]] || fail "no receipt to compare: $RESULT"
    python3 "$HERE/print_preflight/chain/receipt.py" "$EXPECT" "$OUT/$NAME.receipt.json" || fail "not the part $EXPECT describes"
fi
echo "files: $OUT"; echo "$RESULT"
[[ "$RESULT" == "partchain: OK "* ]]
