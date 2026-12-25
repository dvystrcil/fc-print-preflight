"""The receipt a part gets from the print chain (partchain.sh), and how two of them compare. Plain python3; no FreeCAD.

A receipt says what went in (the project, its About Your Part file, the printer's numbers), what came out (the STL's sha256, the
size, volume and area) and every finding. print-rules.py reads it in CI; `partchain.sh --expect` compares a run with an
earlier one, so two people can see that they got the same part.
"""
import json

VERSION = 1
REL = 1e-4                 # volume and area: the same part to 0.01 %
SIZE = 0.01                # mm, each side


# what older receipts say -> what the chain says now. Both mean the same, so an older receipt still compares and reads as before
OLD = (("no print note", "no About Your Part file"), ("Slopes are turned off in the print note", "Slopes are turned off in the About Your Part file"),
       ("the print note changed", "the answers in About Your Part changed"), ("About your part", "About Your Part"))


def today(text):
    """a finding's words as the chain writes them now"""
    for old, new in OLD: text = text.replace(old, new)
    return text


def used(profile):
    """the parts of a print profile the chain works with, without its notes"""
    return {k: {a: b for a, b in v.items() if not a.startswith("_")} if isinstance(v, dict) else v
            for k, v in profile.items() if k in ("layer_height", "chamfer", "teardrop", "wall", "air")}


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _found(r, key): return sorted(f"{f['rule']}: {today(f['text'])}" for f in r.get(key, []))


def differences(a, b):
    """what makes b another part than a, [] when they are the same. The files' own checksums aren't compared: another
    FreeCAD build may cut the same surface into other triangles, and saving a project changes its bytes"""
    out = []
    if a.get("result") != b.get("result"): out.append(f"result {a.get('result')} -> {b.get('result')}")
    for k in ("fails", "warns"):
        if _found(a, k) != _found(b, k): out.append(f"{k}: {_found(a, k)} -> {_found(b, k)}")
    if a.get("profile") != b.get("profile"): out.append("the printer's numbers (profile) differ")
    if a.get("note") != b.get("note"): out.append("the answers in About Your Part (note) differ")
    ma, mb = a.get("measured") or {}, b.get("measured") or {}
    for k in ("volume", "area"):
        x, y = ma.get(k), mb.get(k)
        if x is None or y is None or abs(x - y) > REL * max(abs(x), abs(y)): out.append(f"{k} {x} -> {y}")
    x, y = ma.get("size") or [], mb.get("size") or []
    if len(x) != 3 or len(y) != 3 or any(abs(p - q) > SIZE for p, q in zip(x, y)): out.append(f"size {x} -> {y}")
    return out


if __name__ == "__main__":                                        # python3 receipt.py EXPECTED GOT
    import sys
    diff = differences(load(sys.argv[1]), load(sys.argv[2]))
    print("\n".join(f"  DIFFERS {d}" for d in diff) if diff else "same part as the expected receipt")
    sys.exit(1 if diff else 0)
