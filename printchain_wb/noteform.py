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
