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
    return dict(top="bed" if note.get("top_chamfer") == "bed" else "printer", up=vector_text(note.get("up")), why_up=note.get("why_up", ""),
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
    old = {k: v for k, v in old.items() if k != "top_chamfer" or v == "printer"}           # the printer's size is the default: it needs no line
    if f.get("top") == "bed": old["top_chamfer"] = "bed"
    return dict(old, up=_vector(f["up"]), why_up=f["why_up"].strip(), loads=loads or f["loads_none"].strip(), fits=fits or f["fits_none"].strip(),
                exceptions=old.get("exceptions", []))


def save(path, note):
    """write it whole or not at all"""
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(note, f, indent=2, ensure_ascii=False); f.write("\n")
    os.replace(tmp, path)


LOADS = 'Loads: what pulls or bends the part. Example: "a bag hangs on the arm". If nothing does, write why.'
FITS = 'Fits: what goes in or on the part. Example: "M4 screw, 0.5 mm of room, slides in". If nothing does, write why.'
FIELDS = ("which way up", "loads", "fits", "top edges", "exceptions")          # what a note holds, in the form's order

# each rule's name for a person, and what to do about it
RULES = dict(bed=("Edge on the bed", "The first layer spreads. The edge needs a small chamfer there, or room for one."), bore=("Hole", "The top of a hole that lies on its side sags. It needs a small point there."),
             wall=("Wall", "Change it to a whole number of printed lines. The Printed sizes button has the widths."), air=("Hangs in air", "Build the part up to it, or print it another way up."),
             layer=("Height", "It matters only if this height must be exact."), size=("Size", "Print it another way up, or in pieces."), turn=("Size", "Turn it on the bed in your slicer."), corner=("Inside corner", "A part cracks here first. If a load bends it here, round the corner."),
             source=("Drawing", "Repair it in the sketches."), rebuild=("Drawing", "Repair the project first: the shape can't be checked until then."), solid=("Drawing", "Make the part one solid piece."), mesh=("STL", "Look for thin or crossing faces in the drawing."),
             treatment=("Your project", "Apply to project puts fresh ones in."))


def gap(text):
    """one line of printnote.problems() for a person: ("missing" or "problem", which field, the words). A line it doesn't know stays as it is"""
    field, _, rest = text.partition(": "); m = lambda end: rest[:rest.index(end)] if end in rest else None
    if field == "up": return "missing", FIELDS[0], "Which way up it prints. The form suggests one."
    if field == "why_up": return "missing", FIELDS[0], 'Why it prints that way up. Example: "no overhangs".'
    if field == "loads":
        if m(": pulls across the layers"): return "problem", field, f"{m(': pulls across the layers')}: pulls the layers apart, and a print is weakest there. Print it another way up, or write why it holds."
        if m(": `stretch`"): return "missing", field, f"{m(': `stretch`')}: which way does it pull? Click a face or an edge on the model, then Use the selected face or edge."
        return "missing", field, "A load has no name. Write what pulls or bends the part." if "no `what`" in rest else LOADS
    if field == "fits":
        if m(": `clearance`"): return "missing", field, f"{m(': `clearance`')}: how much room does it have, in mm? A press fit is below 0."
        if m(": `why`"): return "missing", field, f"{m(': `why`')}: why that much room? Example: \"it slides in\"."
        return "missing", field, "A fit has no name. Write what goes in or on the part." if "no `what`" in rest else FITS
    if field == "top_chamfer": return "missing", FIELDS[3], "Top edges: choose a size in the form."
    if field == "exceptions": return "missing", field, "An exception in the note's file isn't complete. It needs a rule, a place and a reason."
    return "problem", "", text


def verdict(r):
    """a receipt, with the part and its note kept apart: {shape, missing: [field], problems: [words], gaps: [words]}"""
    none = [f for f in r["fails"] if f["rule"] == "note" and f["text"].startswith("no print note")]; gaps = [gap(f["text"]) for f in r["fails"] if f["rule"] == "note" and f not in none]
    fails = [f for f in r["fails"] if f["rule"] != "note"]; n, w = len(fails), len(r["warns"]); up = not none and not any(f["text"].startswith("up:") for f in r["fails"] if f["rule"] == "note")
    if fails and ("measured" not in r or any(f["rule"] == "solid" for f in fails)): shape = "not checked. The drawing must be repaired first."
    elif not up: shape = "not checked yet. First say which way up it prints."
    elif "measured" not in r: shape = "not checked."
    elif n: shape = f"{n} to fix" + (f", {w} to look at." if w else ".")
    else: shape = f"nothing to fix, {w} to look at." if w else "no problems found."
    missing = list(FIELDS[:3]) if none else [f for f in FIELDS if any(k == "missing" and g == f for k, g, _ in gaps)]
    words = ["Which way up it prints. The form suggests one.", LOADS, FITS] if none else [t for k, _, t in gaps if k == "missing"]
    return dict(shape="The shape: " + shape, missing=missing, gaps=words, problems=[t for k, _, t in gaps if k == "problem"])


# the checks' own words (printcheck.py, layers.py) -> a person's. One that matches nothing stays as it is
PLAIN = ((r"wall (\S+) thick, the profile's least is (\S+)", r"\1 mm thick. The least that prints well is \2 mm."), (r"floor (\S+) thick, the profile's least is (\S+)", r"\1 mm thick. The least that prints well is \2 mm."),
         (r"about (\S+) thick: (\d+) lines and (\S+) of filler\. Whole lines are (.+)", r"about \1 mm thick, so \2 printed lines leave a strip of \3 mm between them. Widths that fit: \4 mm."),
         (r"\S+ bore r (\S+): its top bridges and has no point", r"radius \1 mm. Its top hangs in air, and it has no point."))


def finding(f, first):
    """one finding for the list; the first of each rule also says what to do"""
    name, do = RULES.get(f["rule"], (f["rule"], "")); name = "Floor or roof" if f["text"].startswith("floor ") else name
    if f["rule"] == "treatment" and "switched off" in f["text"]: do = "To have it again, select it in the tree and set Suppressed to false."
    text = next((re.sub(a, b, f["text"]) for a, b in PLAIN if re.fullmatch(a, f["text"])), f["text"]); return f"{name}: {text}" + (f"\n{do}" if first and do else "")


def top_choices(profile):
    """[(what the note holds, the words)] for the chamfer on the edges that face up"""
    c = profile["chamfer"]; return [("printer", f"The printer's size: {float(c['top']):g} mm"), ("bed", f"The same as the bed side: {float(c['first_layer']):g} mm")]


def top_words(r):
    """what a receipt says about the edges that face up; "" when the part wasn't prepared"""
    if r.get("prepared") is None or r.get("note") is None: return ""
    if "by_hand" in r["prepared"]: return "The points and chamfers are the ones in your project."
    if any(re.fullmatch(r"Top chamfer( \(.*\))?", n) for n in r["prepared"].get("off", [])): return "Top edges: switched off in the project."
    bed = r["note"].get("top_chamfer") == "bed"; c = r["profile"]["chamfer"]; n = r["prepared"].get("top_chamfer", {}).get("smaller")
    room = " Less where an edge has no room." if n is None else f" {n} edge{'s have' if n > 1 else ' has'} no room for it and got less." if n else ""
    return f"Top edges: {float(c['first_layer' if bed else 'top']):g} mm chamfer, " + ("the same as the bed side." if bed else "the printer's size.") + room


def applied(own):
    """(where the points and chamfers of a part stand, the button's words, does the button lose a person's work); own: treatment.look()"""
    if own is None: return "not in the project yet.", "Add them to the project", False
    off = f" Switched off, and {'they stay' if len(own['off_names']) > 1 else 'it stays'} off: {', '.join(own['off_names'])}." if own["off_names"] else ""; old = f"out of date: {', '.join(own['stale'])}"
    if own["by_hand"]: return "in the project, with your own changes: " + "; ".join(own["by_hand"]) + "." + (f" They may be {old}." if own["stale"] else "") + " New ones go to the end of the body, and you lose those changes." + off, "Replace my changes", True
    return (f"in the project, but {old}." if own["stale"] else "in the project, and up to date.") + off, "Renew them" if own["stale"] else "Make them again", False


def headline(r):
    """one part's result, the shape and the note each on its own line"""
    v = verdict(r)
    if r["result"] == "OK": w = len(r["warns"]); return f"{r['part']}: follows the print rules" + (f", {w} to look at." if w else ".")
    return "\n".join([f"{r['part']}. {v['shape']}", *v["problems"], *(["Still to fill in: " + ", ".join(v["missing"]) + "."] if v["missing"] else [])])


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
    """one layer in words; hangs: the lengths of its lines with nothing under them"""
    out = f"Layer {k + 1} of {count}, from {k * h:.4g} to {(k + 1) * h:.4g} mm above the bed."
    if not hangs: return out
    long = max(hangs); n = len(hangs); return out + f"\n{n} line{'s hang' if n > 1 else ' hangs'} in air, the longest {long:.1f} mm: " + ("build the part up to it." if long > most else "short enough to print.")


def next_hanging(k, count, longest, most):
    """the next layer after k, going round, with a strand longer than `most`; None when there is none"""
    return next((n % count for n in range(k + 1, k + count + 1) if longest(n % count) > most), None)


def size_rows(sizes):
    """[(name, mm, what it is)] for the printed sizes"""
    what = dict(LAYER="one layer: make heights a whole number of these", LINE_OUT="an outer line", LINE_IN="an inner line")
    return [(k, v, what.get(k) or f"a wall of {k[4:]} lines") for k, v in sizes.items()]
