#!/usr/bin/env bash
# Does a plain copy of the workbench folder work, with no checkout around it? Needs FreeCAD and xvfb-run (Linux).
# SPDX-License-Identifier: GPL-3.0-or-later
#
#   FREECAD_APPIMAGE=... PRINT_PROFILE=... platform/freecad-workbench/tests/test_copy.sh [DIR]
#
# Copies the folder into an empty FreeCAD user folder under DIR (default: a temporary one, deleted afterwards), and from there:
#   1 runs partchain.sh on the example and compares its receipt
#   2 starts FreeCAD with that user folder, and drives the buttons (test_workbench_gui.py): note, layers, check, apply, export
# The example's receipt was made with the VT350's numbers, so PRINT_PROFILE must hold those. HEAVY_RUN is optional, as in partchain.sh.
# WB_ONLY="name parts" runs only those window tests. The last line is "copy: OK" (exit 0) or "copy: FAILED ..." (exit 1).
set -euo pipefail
fail() { echo "copy: FAILED: $1"; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"; APP="${FREECAD_APPIMAGE:-}"; [[ -x "$APP" ]] || fail "set FREECAD_APPIMAGE to your FreeCAD AppImage"
[[ -f "${PRINT_PROFILE:-}" ]] || fail "set PRINT_PROFILE to the VT350's print-profile.json"
if [[ -n "${1:-}" ]]; then D="$(realpath -m "$1")"; [[ ! -e "$D" ]] || fail "$D is already there"; mkdir -p "$D"; else D="$(mktemp -d)"; trap 'rm -rf "$D"' EXIT; fi
mkdir -p "$D/user/Mod" "$D/shots" "$D/part"; cp -r "$SRC" "$D/user/Mod/PrintPreflight"; cp "$PRINT_PROFILE" "$D/printer.json"
WB="$D/user/Mod/PrintPreflight"; find "$WB" -name __pycache__ -prune -exec rm -r {} +
LOST="$(find "$WB" -type l)"; [[ -z "$LOST" ]] || fail "the copy holds links: $LOST"
export FREECAD_USER_HOME="$D/user" PRINT_PROFILE="$D/printer.json" WB_SHOTS="$D/shots" WB_COPY="$WB"; cd /
cp "$WB/example/wall-hook.FCStd" "$WB/example/wall-hook.print.json" "$D/part/"
"$WB/partchain.sh" "$D/part/wall-hook.FCStd" --expect "$WB/example/wall-hook.receipt.json" || fail "partchain.sh"
QUEUE="${HEAVY_RUN:-}"; [[ -x "$QUEUE" ]] || QUEUE=""
$QUEUE timeout "${WB_TIMEOUT:-240}" xvfb-run -a -s "-screen 0 1312x860x24" "$APP" "$WB/tests/test_workbench_gui.py" >"$D/log" 2>&1 || true
grep -E '^(FAIL|ERROR|Ran|OK|FAILED)' "$D/shots/result.txt" 2>/dev/null || { tail -20 "$D/log"; fail "FreeCAD stopped before a result"; }
tail -1 "$D/shots/result.txt" | grep -qx OK || fail "the window tests"
echo "copy: OK"
