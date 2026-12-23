#!/usr/bin/env bash
# Does a plain copy of the workbench folder work, with no checkout around it? Needs FreeCAD and xvfb-run (Linux).
# SPDX-License-Identifier: GPL-3.0-or-later
#
#   platform/freecad-workbench/tests/test_copy.sh [DIR]          FreeCAD as in partchain.sh: FREECAD_APPIMAGE, else the one it finds
#
# Copies the folder into an empty FreeCAD user folder under DIR (default: a temporary one, deleted afterwards), and from there:
#   1 makes a print profile with printer.py's starting values, runs partchain.sh on the example, and compares its receipt. Then again with another copy installed
#   2 starts FreeCAD with that user folder, and drives the buttons (test_workbench_gui.py): note, layers, check, apply, export
# HEAVY_RUN is optional, as in partchain.sh.
# WB_ONLY="name parts" runs only those window tests. The last line is "copy: OK" (exit 0) or "copy: FAILED ..." (exit 1).
set -euo pipefail
fail() { echo "copy: FAILED: $1"; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"; source "$SRC/find_freecad.sh"; WHY="$(find_freecad 2>&1 >/dev/null)" || fail "$WHY"; find_freecad
if (( ${#FREECAD[@]} == 2 )); then APP="${FREECAD[0]}"; else APP="$(dirname "${FREECAD[0]}")/freecad"; fi; [[ -x "$APP" ]] || fail "no FreeCAD with a window: set FREECAD_APPIMAGE to an AppImage"
if [[ -n "${1:-}" ]]; then D="$(realpath -m "$1")"; [[ ! -e "$D" ]] || fail "$D is already there"; mkdir -p "$D"; else D="$(mktemp -d)"; trap 'rm -rf "$D"' EXIT; fi
mkdir -p "$D/user/Mod" "$D/shots" "$D/part"; cp -r "$SRC" "$D/user/Mod/PrintPreflight"
WB="$D/user/Mod/PrintPreflight"; find "$WB" -name __pycache__ -prune -exec rm -r {} +
LOST="$(find "$WB" -type l)"; [[ -z "$LOST" ]] || fail "the copy holds links: $LOST"
python3 "$WB/print_preflight/printer.py" "$D/printer.json"
export FREECAD_USER_HOME="$D/user" PRINT_PROFILE="$D/printer.json" WB_SHOTS="$D/shots" WB_COPY="$WB"; cd /
cp "$WB/example/wall-hook.FCStd" "$WB/example/wall-hook.print.json" "$D/part/"
"$WB/partchain.sh" "$D/part/wall-hook.FCStd" --expect "$WB/example/wall-hook.receipt.json" || fail "partchain.sh"
# another copy installed in FreeCAD, and this one outside it: the two commands must run their own code, not the installed one's
O="$D/other/Mod/PrintPreflight"; mkdir -p "$O/print_preflight"; for f in headless_fc.py headless.py headless.FCMacro print_preflight/__init__.py; do echo 'import os; print("partchain: FAILED: another copy ran\nprintcheck: FAILED: another copy ran", flush=True); os._exit(1)' >"$O/$f"; done
for c in "partchain.sh $D/part/wall-hook.FCStd --out $D/own" "printcheck.sh $D/own/wall-hook.step --note $D/part/wall-hook.print.json"; do
    GOT="$(FREECAD_USER_HOME="$D/other" "$WB"/$c 2>&1 || true)"; case "$GOT" in *"another copy"*|*"stopped before"*) fail "${c%% *} ran another copy" ;; esac
done
QUEUE="${HEAVY_RUN:-}"; [[ -x "$QUEUE" ]] || QUEUE=""
$QUEUE timeout "${WB_TIMEOUT:-240}" xvfb-run -a -s "-screen 0 1312x860x24" "$APP" "$WB/tests/test_workbench_gui.py" >"$D/log" 2>&1 || true
grep -E '^(FAIL|ERROR|Ran|OK|FAILED)' "$D/shots/result.txt" 2>/dev/null || { tail -20 "$D/log"; fail "FreeCAD stopped before a result"; }
tail -1 "$D/shots/result.txt" | grep -qx OK || fail "the window tests"
echo "copy: OK"
