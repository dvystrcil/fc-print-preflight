#!/usr/bin/env bash
# The shared print check, by hand: is this part ready to print on this printer? (printcheck.py; the rules: PRINT-RULES.md)
#
#   printcheck.sh <part.step> [--note part.print.json] [--profile print-profile.json]
#   printcheck.sh --init <part.step>          write an empty About Your Part file beside the part, to fill in
#
#   part      the finished part as printed, teardrops and chamfers on it. Only an STL? stl2solid.sh makes the STEP
#   --note    the part's About Your Part file: how it is printed and used. Default: beside the part, <part>.print.json
#   --profile the printer's data. Default: PRINT_PROFILE
# Prints each finding with its place in the part's own coordinates. The last line is "printcheck: OK ..." (exit 0) or
# "printcheck: FAILED ..." (exit 1). Takes about 5 s a part and under 1 GB.
# FreeCAD: FREECAD_APPIMAGE when it is set, else the one it finds (find_freecad.sh has the places). HEAVY_RUN is optional: a program that starts FreeCAD for you, such as a queue for heavy jobs.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
fail() { echo "printcheck: FAILED: $1" >&2; exit 1; }
PART=""; NOTE=""; INIT=0; PROFILE="${PRINT_PROFILE:-}"
while (( $# )); do
    case "$1" in
        --note) NOTE="$2"; shift 2 ;;
        --profile) PROFILE="$2"; shift 2 ;;
        --init) INIT=1; shift ;;
        -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
        *) [[ -z "$PART" ]] || { echo "printcheck: one part at a time" >&2; exit 2; }; PART="$1"; shift ;;
    esac
done
[[ -n "$PART" ]] || { echo "usage: printcheck.sh [--init] <part.step> [--note F] [--profile F]" >&2; exit 2; }
[[ -f "$PART" ]] || { echo "printcheck: FAILED: no file $PART" >&2; exit 1; }
PART="$(realpath "$PART")"; NOTE="${NOTE:-${PART%.*}.print.json}"
if (( INIT )); then
    [[ ! -e "$NOTE" ]] || { echo "printcheck: $NOTE is already there" >&2; exit 1; }
    cat >"$NOTE" <<'J'
{
  "up": [0, 0, 1],
  "why_up": "",
  "loads": [{"what": "", "stretch": [0, 0, 0]}],
  "fits": [{"what": "", "clearance": null, "why": ""}],
  "top_chamfer": "none",
  "exceptions": []
}
J
    echo "printcheck: wrote $NOTE; fill it in: it says how your part will be printed and used (PRINT-RULES.md, \"The About Your Part file\")"; exit 0
fi
[[ -f "$NOTE" ]] || { echo "printcheck: FAILED: no About Your Part file $NOTE (make one: printcheck.sh --init \"$PART\")" >&2; exit 1; }
[[ -n "$PROFILE" ]] || fail "which printer? Give its numbers with --profile, or set PRINT_PROFILE. To make the file: python3 $HERE/print_preflight/printer.py my-printer.json (--help shows the numbers)"
[[ -f "$PROFILE" ]] || { echo "printcheck: FAILED: no print profile $PROFILE" >&2; exit 1; }
source "$HERE/find_freecad.sh"; WHY="$(find_freecad 2>&1 >/dev/null)" || fail "$WHY"; find_freecad
QUEUE="${HEAVY_RUN:-}"; [[ -x "$QUEUE" ]] || QUEUE=""
LOG="$(mktemp)"; trap 'rm -f "$LOG"' EXIT
PRINTCHECK_PART="$PART" PRINTCHECK_NOTE="$(realpath "$NOTE")" PRINTCHECK_PROFILE="$(realpath "$PROFILE")" \
    PRINT_PREFLIGHT="$HERE" $QUEUE "${FREECAD[@]}" "$HERE/headless.FCMacro" >"$LOG" 2>&1 || true
# FreeCAD exits 0 even when a script fails to load: only the result line counts
grep -q '^printcheck: ' "$LOG" || { echo "printcheck: FAILED: FreeCAD stopped before a result:" >&2; tail -20 "$LOG" >&2; exit 1; }
grep -E '^  (FAIL|warn) |^printcheck: ' "$LOG"
grep -q '^printcheck: OK ' "$LOG"
