"""The logic behind the Print note form: a note <-> what the form shows. Plain python3; no FreeCAD, no window.

The form keeps text, as typed. A number it can't read becomes None in the note, so printnote.problems() names it.
"""
import json
import os
import re


def note_path(project, label, only):
    """where partchain.sh looks for a part's note: beside the project; with several parts, named by the part"""
    return os.path.splitext(project)[0] + ("" if only else f"-{label}") + ".print.json"


def _clean(v): return [0.0 if abs(c) < 1e-6 else round(float(c), 6) for c in v]


def up_from_face(normal):
    """the print direction that puts a face on the bed: against the way the face looks"""
    return _clean([-c for c in normal])


def vector_text(v):
    return ", ".join(f"{c:g}" for c in v) if isinstance(v, (list, tuple)) else ""


def _vector(text):
    try: v = [float(c) for c in re.split(r"[,;\s]+", text.strip()) if c]
    except ValueError: return None
    return v if len(v) == 3 else None


def _number(text):
    try: return float(text.strip().replace(",", "."))
    except ValueError: return None


def form(note):
    """what the form shows for a note ({} for a new one)"""
    rows = lambda key, f: [f(r) for r in note[key]] if isinstance(note.get(key), list) else []
    none = lambda key: note[key] if isinstance(note.get(key), str) else ""
    num = lambda x: f"{x:g}" if isinstance(x, (int, float)) else ""
    return dict(up=vector_text(note.get("up")), why_up=note.get("why_up", ""),
                loads=rows("loads", lambda r: (r.get("what", ""), vector_text(r.get("stretch")), r.get("accepted", ""))), loads_none=none("loads"),
                fits=rows("fits", lambda r: (r.get("what", ""), num(r.get("clearance")), r.get("why", ""))), fits_none=none("fits"))


def build(f, old):
    """the note the form stands for. `old` keeps what the form doesn't show: exceptions, and keys it doesn't know"""
    loads = []
    for what, stretch, accepted in f["loads"]:
        if not (what.strip() or stretch.strip() or accepted.strip()): continue
        r = dict(what=what.strip(), stretch=_vector(stretch))
        if accepted.strip(): r["accepted"] = accepted.strip()
        loads.append(r)
    fits = [dict(what=w.strip(), clearance=_number(c), why=y.strip()) for w, c, y in f["fits"] if w.strip() or c.strip() or y.strip()]
    return dict(old, up=_vector(f["up"]), why_up=f["why_up"].strip(), loads=loads or f["loads_none"].strip(), fits=fits or f["fits_none"].strip(),
                exceptions=old.get("exceptions", []))


def save(path, note):
    """write it whole or not at all"""
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(note, f, indent=2, ensure_ascii=False); f.write("\n")
    os.replace(tmp, path)


def headline(r):
    """one part's result in one line"""
    n, w = len(r["fails"]), len(r["warns"]); look = f"{w} to look at" if w else ""
    if n: return f"{r['part']}: {n} to fix" + (f", {look}" if look else "")
    return f"{r['part']}: follows the print rules" + (f", {look}" if look else "")


def up_words(up):
    """a direction in the words of FreeCAD's view cube, by the side that lies on the bed"""
    for v, name in (((0, 0, 1), "bottom"), ((0, 0, -1), "top"), ((0, 1, 0), "front"), ((0, -1, 0), "rear"), ((1, 0, 0), "left side"), ((-1, 0, 0), "right side")):
        if sum(a * b for a, b in zip(up, v)) > 0.999: return f"{name} on the bed"
    return f"up is {vector_text([round(c, 2) + 0.0 for c in up])}"


def facts(m, best, loads):
    """what one direction means for the print, beside the suggestion"""
    out = [f"Smallest layer: {m['weakest']:.0f} mm\u00b2" + (f" (suggested: {best['weakest']:.0f})" if best and abs(best["weakest"] - m["weakest"]) >= 1 else "") + ". That is where a print splits first."]
    out.append(f"Overhang: {m['overhang']:.0f} mm\u00b2" + (f" (suggested: {best['overhang']:.0f})" if best and abs(best["overhang"] - m["overhang"]) >= 1 else "") + ".")
    if m["across"]: out.append(f"{m['across']} of your loads pulls the layers apart this way up.")
    elif not loads: out.append("Judged by the shape alone. Add the loads: they can change the suggestion.")
    if not m["stands"]: out.append("It doesn't stand safely on the bed this way.")
    if not m["fits"]: out.append("It is too big for the bed this way.")
    return "\n".join(out)


def layer_words(k, count, h, hangs, most=5.0):
    """one layer in words; hangs: the lengths of its strands with nothing under them"""
    out = f"Layer {k + 1} of {count}, from {k * h:.4g} to {(k + 1) * h:.4g} mm above the bed."
    if not hangs: return out
    long = max(hangs); n = len(hangs); return out + f"\n{n} strand{'s hang' if n > 1 else ' hangs'} in air, the longest {long:.1f} mm: " + ("build the part up to it." if long > most else "short enough to print.")


def next_hanging(k, count, longest, most):
    """the next layer after k, going round, with a strand longer than `most`; None when there is none"""
    return next((n % count for n in range(k + 1, k + count + 1) if longest(n % count) > most), None)


def size_rows(sizes):
    """[(name, mm, what it is)] for the printed sizes"""
    what = dict(LAYER="one layer: make heights a whole number of these", LINE_OUT="an outer line", LINE_IN="an inner line")
    return [(k, v, what.get(k) or f"a wall of {k[4:]} lines") for k, v in sizes.items()]
