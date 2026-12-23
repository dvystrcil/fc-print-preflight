# The chain without the window: partchain.sh and printcheck.sh run this inside FreeCAD (freecadcmd has no real __main__,
# so what to do comes in the environment). The last line printed is the result.
# SPDX-License-Identifier: GPL-3.0-or-later
import os, sys, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
E = os.environ


def _partchain():
    from print_preflight.chain import partchain as ch
    path = E["PARTCHAIN_PROJECT"]
    def note(label, only):
        p = os.path.splitext(path)[0] + ("" if only else f"-{label}") + ".print.json"
        return ch.pn.load(p) if os.path.isfile(p) else None
    return ch.report(ch.run(path, note, ch.rc.load(E["PARTCHAIN_PROFILE"]), E["PARTCHAIN_OUT"]))


def _printcheck():
    import Part
    from print_preflight.chain import printcheck as pk
    part = E["PRINTCHECK_PART"]
    return pk.report(os.path.basename(part), pk.check(Part.read(part), pk.pn.load(E["PRINTCHECK_NOTE"]), pk.pn.load(E["PRINTCHECK_PROFILE"])))


for _key, _name, _do in (("PARTCHAIN_PROJECT", "partchain", _partchain), ("PRINTCHECK_PART", "printcheck", _printcheck)):
    if E.get(_key):
        try: _lines = _do()
        except Exception as e: traceback.print_exc(file=sys.stdout); _lines = [f"{_name}: FAILED: {type(e).__name__}: {e}"]
        print("\n".join(_lines)); sys.stdout.flush(); os._exit(0 if _lines[-1].startswith(f"{_name}: OK") else 1)
