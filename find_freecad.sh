# Which FreeCAD to use, for partchain.sh and printcheck.sh (they source this). Linux.
# SPDX-License-Identifier: GPL-3.0-or-later
#
# find_freecad fills FREECAD: the command that runs a script without a window. It looks for, in this order:
#   1 FREECAD_APPIMAGE: an AppImage, or an installed freecadcmd. When it is set, nothing else is tried
#   2 freecadcmd or FreeCADCmd on the PATH
#   3 the newest FreeCAD*.AppImage in ~/FreeCAD, ~/Applications, ~/Downloads, ~/.local/bin, ~/bin, ~ and /opt (a release before an rc or a weekly build).
#     FREECAD_LOOK: another folder instead of /opt
_as_command() {   # an AppImage takes the program's name first; an installed one is the program
    case "$(basename "$1")" in
        [Ff]ree[Cc][Aa][Dd][Cc]md*|freecad-cli) FREECAD=("$1") ;;
        freecad|FreeCAD) local d c; d="$(dirname "$1")"; FREECAD=("$1" freecadcmd)
            for c in freecadcmd FreeCADCmd; do if [[ -x "$d/$c" ]]; then FREECAD=("$d/$c"); break; fi; done ;;
        *) FREECAD=("$1" freecadcmd) ;;
    esac
}

find_freecad() {
    local c d f best="" asleep=""; FREECAD=()
    if [[ -n "${FREECAD_APPIMAGE:-}" ]]; then
        [[ -f "$FREECAD_APPIMAGE" && -x "$FREECAD_APPIMAGE" ]] || { echo "FREECAD_APPIMAGE is $FREECAD_APPIMAGE, and there is no program there" >&2; return 1; }
        _as_command "$FREECAD_APPIMAGE"; return 0
    fi
    for c in freecadcmd FreeCADCmd; do
        if f="$(type -P "$c")"; then FREECAD=("$f"); echo "FreeCAD: $f" >&2; return 0; fi
    done
    for d in "$HOME/FreeCAD" "$HOME/Applications" "$HOME/Downloads" "$HOME/.local/bin" "$HOME/bin" "$HOME" "${FREECAD_LOOK:-/opt}"; do
        for f in "$d"/[Ff]ree[Cc][Aa][Dd]*.[Aa]pp[Ii]mage; do
            [[ -f "$f" ]] || continue
            case "$f" in *x86_64*|*aarch64*) [[ "$f" == *"$HOSTTYPE"* ]] || continue ;; esac      # made for another kind of computer
            if [[ -x "$f" ]]; then best+="$(_rank "$f")"$'\t'"$f"$'\n'; else asleep="$f"; fi
        done
    done
    if [[ -n "$best" ]]; then f="$(printf '%s' "$best" | sort -V | tail -n 1)"; f="${f#*$'\t'}"; _as_command "$f"; echo "FreeCAD: $f" >&2; return 0; fi
    if [[ -n "$asleep" ]]; then echo "$asleep may not run yet. Allow it: chmod +x \"$asleep\"" >&2; return 1; fi
    echo "no FreeCAD found. Set FREECAD_APPIMAGE to your FreeCAD AppImage or freecadcmd. To get one: https://www.freecad.org/downloads.php" >&2; return 1
}

_rank() {   # 26.3 -> 26.3.1, 26.3rc2 -> 26.3.0.2: sort -V then puts a release after its rc's
    local n; n="$(basename "$1")"
    if [[ "$n" == *[Ww]eekly* ]]; then echo 0; return; fi                  # a test build only when there is nothing else
    if [[ "$n" =~ ([0-9]+(\.[0-9]+)*)(rc([0-9]+))? ]]; then
        if [[ -n "${BASH_REMATCH[3]}" ]]; then echo "${BASH_REMATCH[1]}.0.${BASH_REMATCH[4]}"; else echo "${BASH_REMATCH[1]}.1"; fi
    else echo 0; fi
}
