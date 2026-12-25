#!/usr/bin/env bash
# Every test that needs no FreeCAD. The last line is "plain tests: OK (N files)" (exit 0) or "plain tests: FAILED: ..." (exit 1).
# SPDX-License-Identifier: GPL-3.0-or-later
#
#   tests/run_plain.sh
#
# A new test_*.py runs by itself; one that needs FreeCAD ends in _fc.py or _gui.py. A file that runs no test counts as failed.
set -uo pipefail
cd "$(dirname "$0")/.."; n=0; bad=()
for t in tests/test_*.py; do
    case "$t" in *_fc.py|*_gui.py) continue ;; esac
    n=$((n + 1)); echo "== $t"
    if ! out="$(python3 "$t" 2>&1)" || ! grep -qE '^Ran [1-9][0-9]* tests? ' <<<"$out" || ! grep -qx OK <<<"$out"; then bad+=("$t"); fi
    echo "$out"
done
if (( n == 0 || ${#bad[@]} )); then echo "plain tests: FAILED: ${bad[*]:-no test file found}"; exit 1; fi
echo "plain tests: OK ($n files)"
