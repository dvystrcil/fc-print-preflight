"""The logic behind the About Your Part panel: a note <-> what the form shows. Plain python3; no FreeCAD, no window.

The form keeps text, as typed. A number it can't read becomes None in the note, so printnote.problems() names it.
"""
import json
import math
import os
import re

from .chain.orient import side
from .chain.printnote import TOPS
from .chain.receipt import today


def note_path(project, label, only):
    """where partchain.sh looks for a part's note: beside the project; with several parts, named by the part"""
    return os.path.splitext(project)[0] + ("" if only else f"-{label}") + ".print.json"


def _clean(v): return [0.0 if abs(c) < 1e-6 else round(float(c), 6) for c in v]


def up_from_face(normal):
    """the print direction that puts a face on the bed: against the way the face looks"""
    return _clean([-c for c in normal])


def vector_text(v):
    return v if isinstance(v, str) else ", ".join(f"{c:g}" for c in v) if isinstance(v, (list, tuple)) else ""


def _vector(text):
    """a direction as a person writes it: an axis (Z, -X) or three numbers; None when it is neither"""
    m = re.fullmatch(r"\s*([+-]?)\s*([xyz])\s*", text, re.I)
    if m: return [(-1.0 if m[1] == "-" else 1.0) if a == m[2].lower() else 0.0 for a in "xyz"]
    try: v = [float(c) for c in re.split(r"[,;\s]+", text.strip()) if c]
    except ValueError: return None
    return v if len(v) == 3 else None


def _direction(text):
    """what the note holds for a direction: the numbers, or the words as they are when they can't be read, so that nobody's entry is lost"""
    v = _vector(text); return v if v is not None else text.strip() or None


def _number(text):
    try: return float(text.strip().replace(",", "."))
    except ValueError: return None


def form(note):
    """what the form shows for a note ({} for a new one)"""
    rows = lambda key, f: [f(r) for r in note[key]] if isinstance(note.get(key), list) else []
    none = lambda key: note[key] if isinstance(note.get(key), str) else ""
    num = lambda x: f"{x:g}" if isinstance(x, (int, float)) else ""
    return dict(top=note.get("top_chamfer") if note.get("top_chamfer") in TOPS else "none", slopes=note.get("slopes") is not False, up=vector_text(note.get("up")), why_up=note.get("why_up", ""),
                loads=rows("loads", lambda r: (r.get("what", ""), vector_text(r.get("stretch")), r.get("accepted", ""))), loads_none=none("loads"),
                fits=rows("fits", lambda r: (r.get("what", ""), num(r.get("clearance")), r.get("why", ""))), fits_none=none("fits"))


def build(f, old):
    """the note the form stands for. `old` keeps what the form doesn't show: exceptions, and keys it doesn't know"""
    loads = []
    for what, stretch, accepted in f["loads"]:
        if not (what.strip() or stretch.strip() or accepted.strip()): continue
        r = dict(what=what.strip(), stretch=_direction(stretch))
        if accepted.strip(): r["accepted"] = accepted.strip()
        loads.append(r)
    fits = [dict(what=w.strip(), clearance=_number(c), why=y.strip()) for w, c, y in f["fits"] if w.strip() or c.strip() or y.strip()]
    old = {k: v for k, v in old.items() if k != "slopes"}           # slopes are the default: they need no line
    if not f.get("slopes", True): old["slopes"] = False
    old["top_chamfer"] = f.get("top", "none")           # always written: a file without it is older than 0.2.0, where it meant the printer's size
    return dict(old, up=_direction(f["up"]), why_up=f["why_up"].strip(), loads=loads or f["loads_none"].strip(), fits=fits or f["fits_none"].strip(),
                exceptions=old.get("exceptions", []))


def save(path, note):
    """write it whole or not at all"""
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(note, f, indent=2, ensure_ascii=False); f.write("\n")
    os.replace(tmp, path)


POSITION = "Print Position: choose which side of your part lies on the bed. The panel suggests one."
LOADS = 'Loads: write what pulls, pushes or bends your part. Example: "a bag hangs on the arm". If nothing does, explain why.'
FITS = 'Fits: what goes in or on your part. Example: "M4 screw, 0.5 mm of room, slides in". If nothing does, explain why.'
FIELDS = ("print position", "loads", "fits", "top edges", "exceptions")          # what a note holds, in the form's order

# What Print Check and Export for Printing say about a finding. The checks (print_preflight/chain) have their own short words, which also
# stand in receipts; these are the panels'. For each rule: (the check's words, what is wrong, how to fix it). One that matches nothing stays as it is.
_N = r"(\S+?)"; CUTS = "pointed reliefs, slopes and chamfers"
WORDS = dict(
    air=((rf"starts in mid-air, {_N} above the bed(?:: .+)?", r"This area starts in mid-air, \1 mm above the bed.", "Extend the part down to it, or choose another print position in the About Your Part panel."),
         (rf"{_N} mm of wall hangs in air {_N} above the bed(?:, and on (\d+) more layers here)?(?:: .+)?", r"\1 mm of wall will print in mid-air, \2 mm above the bed.", "Change the drawing here, or use a support.")),
    bed=((r"first-layer edge: sharp", "This edge on the bed is sharp, so the first layer can bulge out here.", "Add a small chamfer to the edge."),
         (r"first-layer edge: rounded, not chamfered", "This edge on the bed is rounded, and the first layers print better with a chamfer.", "Replace the round with a small chamfer."),
         (rf"first-layer edge: chamfered {_N}, the profile says {_N}", r"The chamfer on this bed edge is \1 mm, and your printer settings ask for \2 mm.", "Change the chamfer to that size."),
         (r"first-layer edge: no flat face on the bed", "Your part has no flat face on the bed.", "Choose another print position in the About Your Part panel."),
         (r"first-layer edge left sharp: too narrow there for the chamfer", "This edge on the bed stays sharp, because it has no room for a chamfer.", "The first layer can bulge out here. If something has to fit against this edge, make more room.")),
    bore=((rf"upright bore r {_N}: its roof stays flat, because a cone over it would leave less than {_N} above it", r"This hole, with a radius of \1 mm, ends in a flat roof that prints as a bridge. A cone over it would leave less than \2 mm of plastic above it, so none was added.", "A small flat roof prints well. If it is large, make the part thicker above the hole."),
          (rf"\S+ bore r {_N}: its top bridges and has no point", r"This hole lies on its side, with a radius of \1 mm, and its top will print in mid-air.", "Add a slight pointed relief, which is a small peak at the top of the hole."),
          (rf"bore r {_N}: too steep a point; the profile's stands {_N} over the circle", r"The pointed relief in this hole, with a radius of \1 mm, is too steep.", r"Make it lower, so that it stands \2 mm above the circle.")),
    wall=((rf"wall {_N} thick, the profile's least is {_N}", r"This wall is \1 mm thick. It needs at least \2 mm to print well.", "Make the wall thicker. The Printed Sizes panel has widths that print well."),
          (rf"floor {_N} thick, the profile's least is {_N}", r"This floor or roof is \1 mm thick. It needs at least \2 mm to print well.", "Make it thicker."),
          (rf"about {_N} thick: (\d+) lines and {_N} of filler\. Whole lines are (.+)", r"This wall is about \1 mm thick, so \2 printed lines leave a strip of \3 mm between them.", r"Change the wall to a width of whole lines: \4 mm.")),
    layer=((rf"a flat face {_N} above the bed prints at {_N}\. If its height matters, draw it on a whole layer: (.+)", r"This flat face is \1 mm above the bed in your drawing, and will print at \2 mm.", r"If this height has to be exact, change it to \3 mm."),),
    corner=((r"sharp inside corner", "This inside corner is sharp, and a part tends to crack at such a corner first.", "If a load bends the part here, round the corner."),),
    pad=((r"no place for (.+): too near an edge: (.+) from its middle, and it needs (.+)", r"The place for \1 is too near an edge. The edge is \2 mm from its middle, and it has to be at least \3 mm.", "Move the place in your .print.json file, or use a smaller pad."),
         (r"no place for (.+): too near another pad", r"Two places for \1 are too close together.", "Move one of them in your .print.json file."),
         (r"no place for (.+): too thin there: it needs (.+) of plastic behind the face", r"Your part is too thin for \1 here. It needs \2 mm of plastic behind this face.", "Move the place in your .print.json file, or make the part thicker here."),
         (r"no place for (.+): the place isn't on a flat face", r"The place for \1 isn't on a flat face.", "Correct the place in your .print.json file. It is the middle of the pad, on the face it sticks to."),
         (r"no place for (.+): its face hangs over the bed, .+", r"The place for \1 is on a face that hangs over the bed, so a recess would print in mid-air.", "Stick the pad on the face as it is, or choose another print position."),
         (r"no place for (.+): it isn't cut yet", r"The place for \1 isn't in your part yet.", "Open the Add Printing Treatments panel, or click Export for Printing. Both add it."),
         (r"the part can tip over: its middle of mass is outside its (\d+) pads", r"Your part can tip over, because its weight isn't above the area between its \1 pads.", "Move the pads further out in your .print.json file.")),
    turn=((r"(.+) mm fits the (.+) bed only when turned about (\d+) degrees", r"Your part is \1 mm, and fits on the \2 mm bed only when it is turned about \3 degrees.", "The 3MF gets it turned already. If you open the STL instead, turn it counter-clockwise in your slicer."),),
    size=((r"(.+) mm on the bed, and the bed is (.+)", r"Your part takes up \1 mm on the bed, and the bed is \2 mm.", "Choose another print position in the About Your Part panel, or print the part in pieces."),
          (r"(.+) mm high as printed, and the printer prints (.+) mm high", r"Your part is \1 mm high in this print position, and your printer prints up to \2 mm high.", "Choose another print position in the About Your Part panel, or print the part in pieces.")),
    source=((r"a finished solid, no sketches: .+", "This part is a finished solid without sketches, so its sizes can't be changed here.", "You can still print it. To change it, draw it again with sketches."),
            (r"sketch (.+): not fully constrained, .+", r"The sketch \1 isn't fully constrained, so it may move when the project is rebuilt.", "Add the missing constraints to the sketch."),
            (r"its curves are flat facets .+", "The curves of this part are made of flat facets, as in an STL, so its holes can't be found.", "Draw it again with real circles.")),
    mesh=((r"the STL isn't clean: .+", "The STL has errors, and your slicer may read it wrong.", "Look for very thin or crossing faces in the drawing, and repair them."),),
    rebuild=((r"doesn't rebuild: (.+)", r"FreeCAD can't rebuild your project: \1.", "Repair this first. Your part can't be checked until then."),
             (r"no part in it: .+", "This project has no part to check.", "Draw a Body first.")),
    treatment=((r"the About Your Part file says nothing about top chamfers, .+", "The answers for this part are from an older version, and say nothing about top chamfers. Your part gets none now. Before, it got your printer's size.", "Open the About Your Part panel, choose a chamfer for the top edges or none, and click OK."),
               (r"the points, slopes and chamfers are used as they are in the project: (.+)", rf"The {CUTS} in your project are used as they are: \1.", "To replace them with new ones, open the Add Printing Treatments panel."),
               (r"the points, slopes and chamfers in the project are out of date: (.+)\. This check and the exported files use fresh ones", rf"The {CUTS} in your project are out of date: \1. Print Check and the exported files use new ones.", "To update your project, open the Add Printing Treatments panel."),
               (r"(.+ (?:is|are) switched off) in the project, so the part doesn't have (it|them)", r"\1 in your project, so your part doesn't have \2.", r"To have \2 again, select \2 in the tree and set Suppressed to false.")))
_ONE = ((r"one valid solid, please: 1 solids, valid False", "Your part is one solid, but FreeCAD finds errors in its shape.", "Repair the drawing. Your part can't be checked until then."),
        (r"one valid solid, please: (\d+) solids, .+", r"Your part has to be one solid, and FreeCAD finds \1.", "Join them, or repair the drawing. Your part can't be checked until then."))
WORDS["solid"] = _ONE; WORDS["rebuild"] += _ONE

# why a place got no slope: slope.py's words -> the panel's, after "because"
NO_SLOPE = {"there is nothing beside it to build from": "there is no wall next to it", "the wall beside it has a hole there, or is narrower": "the wall next to it has a hole, or is too narrow",
            "the wall beside it isn't flat": "the wall next to it isn't flat", "a slope would close a hole": "it would block a hole", "it is closed all round, like the recess of a screw's head": "this area is enclosed, like the recess for a screw head",
            "it is held at both ends": "this area is a bridge, held at both ends", "it hangs on more than one side": "this area overhangs on more than one side", "its front isn't straight, and a slope would stick out": "the front edge isn't straight, so the slope would stick out",
            "it would still hang with a slope": "a slope wouldn't hold all of it", "FreeCAD can't join a slope to it": "FreeCAD couldn't join the slope to your part"}


def gap(text):
    """one line of printnote.problems() for a person: ("missing" or "problem", which field, the words). A line it doesn't know stays as it is"""
    field, _, rest = text.partition(": "); m = lambda end: rest[:rest.index(end)] if end in rest else None
    unread = lambda name, t: f"{name}: '{t}' isn't a direction that can be read. Write X, Y, Z or -Z, or three numbers such as 0, 0, 1."
    if field == "up" and rest.startswith("not a direction: "): return "missing", FIELDS[0], unread("Print Position", rest.partition(": ")[2])
    if field == "up": return "missing", FIELDS[0], POSITION
    if field == "why_up": return "missing", FIELDS[0], 'Print Position: write why you chose it. Example: "no overhangs".'
    if field == "loads":
        if m(": pulls across the layers"): return "problem", field, f"'{m(': pulls across the layers')}' pulls the layers apart in this print position. Choose another print position, or say why it holds."
        if m(": `stretch` isn't"): return "missing", field, unread(f"The load '{m(': `stretch`')}'", rest.partition(": `stretch` isn't a direction: ")[2])
        if m(": `stretch`"): return "missing", field, f"The load '{m(': `stretch`')}' has no direction. Write X, Y or Z, or click a face or an edge on the model, then Use the Selected Face or Edge."
        return "missing", field, "A load has no name. Write what pulls or bends the part." if "no `what`" in rest else LOADS
    if field == "fits":
        if m(": `clearance`"): return "missing", field, f"{m(': `clearance`')}: how much room does it have, in mm? A press fit is below 0."
        if m(": `why`"): return "missing", field, f"{m(': `why`')}: why that much room? Example: \"it slides in\"."
        return "missing", field, "A fit has no name. Write what goes in or on the part." if "no `what`" in rest else FITS
    if field == "pads": return "missing", FIELDS[4], "The pads in your .print.json file aren't complete. Each one needs a name, a diameter, a height and its places."
    if field == "top_chamfer": return "missing", FIELDS[3], "Top Edges: choose a size in the panel."
    if field == "support": return "missing", FIELDS[4], 'The support choice in your .print.json file isn\'t a known one. Write "slicer", or take the line out.'
    if field == "slopes": return "missing", FIELDS[4], 'The slopes line in your .print.json file isn\'t a known one. Write false, or take the line out.'
    if field == "exceptions": return "missing", field, "An exception in your .print.json file isn't complete. It needs a rule, a place and a reason."
    return "problem", "", text


def verdict(r):
    """a receipt, with the part and its note kept apart: {shape: the head's words, go: that it can be exported (only when it can), missing: [field], problems: [words], gaps: [words]}. A load that pulls the layers apart is a finding too"""
    none = [f for f in r["fails"] if f["rule"] == "note" and today(f["text"]).startswith("no About Your Part file")]; gaps = [gap(f["text"]) for f in r["fails"] if f["rule"] == "note" and f not in none]
    problems = ["The load " + t.replace("or say why it holds", "or say in the About Your Part panel why it holds") if g == "loads" else t for k, g, t in gaps if k == "problem"]
    ok = r["result"] == "OK"; fails = [f for f in r["fails"] if f["rule"] != "note"]; n, w = len(fails) + len(problems), len(r["warns"]); up = not none and not any(f["text"].startswith("up:") for f in r["fails"] if f["rule"] == "note")
    if fails and ("measured" not in r or any(f["rule"] == "solid" for f in fails)): shape = "Your part isn't checked. Repair the drawing first."
    elif not up: shape = "Your part isn't checked yet. First choose a print position in the About Your Part panel."
    elif "measured" not in r: shape = "Your part isn't checked."
    elif n: shape = f"Findings: {n} to fix" + (f", {w} to review" if w else "")
    else: shape = ("Nothing to fix" if w else "No findings") + ("" if ok else " so far") + (f", {w} to review." if w else ".")
    missing = list(FIELDS[:3]) if none else [f for f in FIELDS if any(k == "missing" and g == f for k, g, _ in gaps)]
    words = [POSITION, LOADS, FITS] if none else [t for k, _, t in gaps if k == "missing"]
    named = [] if none else [t for k, g, t in gaps if k == "missing" and g in FIELDS[1:3] and t not in (LOADS, FITS)]      # an entry that is there, but not complete
    whole = missing if none else [f for f in missing if any(k == "missing" and g == f and t not in named for k, g, t in gaps)]
    go = "" if not ok else f"You can export your part when you've looked at {'them' if w > 1 else 'it'}." if w else "Your part is ready to export."
    return dict(shape=shape, go=go, missing=missing, gaps=words, problems=problems, named=named, whole=whole)


def news(text):
    """why a treatment is out of date (treatment.changed), in the panels' names"""
    return today(text).replace("the printer's numbers changed", "your printer settings changed").replace("the answers in About Your Part changed", "your answers in About Your Part changed")


def position(text):
    """orient.too_big()'s words with the panels' name for it"""
    return text.replace("this way up", "in this print position")


def _said(say):
    """what the chain says to do about one finding, in the panel's words"""
    say = today(say); m = re.fullmatch(r"It got no slope: (.+)\. Change the drawing there, or use a support\.", say)
    if m: return f"A slope couldn't be added here because {NO_SLOPE.get(m[1], m[1])}. Change the drawing here, or use a support."
    if say.startswith("Slopes are turned off in the About Your Part file."): return "Slopes are turned off in the About Your Part panel. Change the drawing here, or use a support."
    return "Turn on supports in your slicer for this area." if say == "Turn on supports in your slicer for this place." else position(say)


def findings(fs):
    """the list's texts. The same advice isn't given twice, but for what hangs: there each place has its own"""
    seen, out = set(), []
    for f in fs: do = finding(f, True).partition("\n")[2]; out.append(finding(f, do not in seen)); seen.add(do)
    return out


def finding(f, first):
    """one finding: what is wrong, and below it how to fix it (`first`: this advice wasn't given yet)"""
    what, do = f["text"], ""
    for a, b, c in WORDS.get(f["rule"], ()):
        m = re.fullmatch(a, f["text"])
        if m: what, do = m.expand(b), m.expand(c); break
    if f["rule"] == "air" and m and m.re.groups == 3 and m[3]: what += f" The same happens on {m[3]} more layer{'' if m[3] == '1' else 's'}."
    what = news(what); do = _said(f["say"]) if f.get("say") else do; return what + (f"\n{do}" if do and (first or f.get("say") or f["rule"] == "air") else "")


SUPPORTS = (("", "Not decided yet"), ("slicer", "Use my slicer's supports"))
SUPPORT_WHY = ("Some areas still require supports to print properly. It's best to change the drawing, because slicer supports can be hard to remove, especially from holes. "
               "If an area has to stay as it is, use your slicer's supports.")


def hanging(r): return [f for k in ("fails", "warns") for f in r[k] if f["rule"] == "air"]


def support(r):
    """the choice for what still hangs after the treatments ("" when there is none yet); None when nothing hangs, so there is nothing to ask"""
    return (r["note"].get("support") or "") if r.get("note") is not None and hanging(r) else None


def with_support(note, choice):
    """the note with that choice; none leaves no line"""
    return dict({k: v for k, v in note.items() if k != "support"}, **({"support": choice} if choice else {}))


def support_words(r):
    """what the export says when the slicer must do something; "" when nothing hangs"""
    if support(r) != "slicer": return ""
    n = len(hanging(r)); return (f"Turn on supports in your slicer. Print Check has {n} finding{'s' if n > 1 else ''} that show{'' if n > 1 else 's'} where they're needed. "
                                 "The 3MF turns them on by itself in OrcaSlicer 2.5 or newer. Review the slicer's preview too, because it may also fill holes that don't need support.")


def top_choices(profile):
    """[(what the note holds, the words)] for the chamfer on the edges that face up"""
    c = profile["chamfer"]; return [("none", "No chamfer"), ("printer", f"The printer's size: {float(c['top']):g} mm"), ("bed", f"The same as the bed side: {float(c['first_layer']):g} mm")]


def top_words(r):
    """what a receipt says about the edges that face up; "" when the part wasn't prepared"""
    if r.get("prepared") is None or r.get("note") is None: return ""
    if "by_hand" in r["prepared"]: return f"The {CUTS} are the ones in your project."
    if any(re.fullmatch(r"Top chamfer( \(.*\))?", n) for n in r["prepared"].get("off", [])): return "The top edges have no chamfer, because it is switched off in your project."
    t = r["prepared"].get("top_chamfer", {}); bed = t.get("choice") == "bed"; c = r["profile"]["chamfer"]; n = t.get("smaller")      # no choice in it: a receipt from before 0.2.0
    if t.get("choice") == "none": return "The top edges have no chamfer. You can add one in the About Your Part panel."
    room = " An edge without enough room gets less." if n is None else f" {n} edge{'s have' if n > 1 else ' has'} no room for it and got less." if n else ""
    return f"The top edges have a chamfer of {float(c['first_layer' if bed else 'top']):g} mm, " + ("the same as the bed side." if bed else "the printer's size.") + room


def applied(own):
    """(where the points, slopes and chamfers of a part stand, the button's words, does the button lose a person's work); own: treatment.look()"""
    if own is None: return "aren't in your project yet.", "Add Them to Your Project", False
    off = f" Switched off, and {'they stay' if len(own['off_names']) > 1 else 'it stays'} off: {', '.join(own['off_names'])}." if own["off_names"] else ""; old = f"out of date: {', '.join(own['stale'])}"; old = news(old)
    if own["by_hand"]: return "are in your project, with your own changes: " + "; ".join(own["by_hand"]) + "." + (f" They may be {old}." if own["stale"] else "") + " If you replace them, the new ones go to the end of the body and your changes are lost." + off, "Replace My Changes", True
    return (f"are in your project, but they are {old}." if own["stale"] else "are in your project, and up to date.") + off, "Renew Them" if own["stale"] else "Make Them Again", False


def cuts(notes):
    """what the parts get, in words: no slopes when every part has them turned off"""
    return "pointed reliefs and chamfers" if notes and all((n or {}).get("slopes") is False for n in notes) else CUTS


def export_words(notes):
    """the panels' first words, for the parts' notes"""
    return (f"Export for Printing creates the files for your slicer. It adds {cuts(notes)} to a copy of your part, checks the result, then saves a 3MF, an STL, a STEP file and a receipt. Your sketches don't change.")


def apply_words(notes):
    return (f"Add Printing Treatments adds {cuts(notes)} to your project, as Part Design features at the end of the body. Use it to share the project with them in it, or to change them yourself. Your own features and sketches don't change.")


def layers_words(notes):
    return (f"Layers shows the lines your printer will lay down, one layer at a time. Use it to see which lines will print in mid-air. The part is shown with its {cuts(notes)}, and your project doesn't change.")


def headline(r):
    """one part's result for Export for Printing: the findings and the note each on their own line"""
    v = verdict(r); w = len(r["warns"])
    if r["result"] == "OK": return f"{r['part']} follows the print rules." + (f" Print Check has {w} finding{'s' if w > 1 else ''} to review." if w else "")
    return "\n".join([f"{r['part']} isn't ready to export. {v['shape'].rstrip('.')}.", *v["problems"], *(["Still missing in the About Your Part panel: " + ", ".join(v["whole"]) + "."] if v["whole"] else []), *v["named"]])


def up_words(up):
    """a direction in the words of FreeCAD's view cube, by the side that lies on the bed"""
    s = side(up); return f"{s} on the bed" if s else f"up is {vector_text([round(c, 2) + 0.0 for c in up])}"


def prints(up):
    """the same as a sentence"""
    s = side(up); return f"The part prints with the {s} on the bed." if s else f"The part prints with the direction {vector_text([round(c, 2) + 0.0 for c in up])} facing up."


def facts(m, best, loads):
    """what one direction means for the print, beside the suggestion"""
    beside = lambda k, words: f" In the suggested position {words} {best[k]:.0f} mm\u00b2." if best and abs(best[k] - m[k]) >= 1 else ""
    out = [f"The smallest layer is {m['weakest']:.0f} mm\u00b2, and the print is most likely to split there." + beside("weakest", "it is"), f"The overhangs add up to {m['overhang']:.0f} mm\u00b2." + beside("overhang", "they add up to")]
    if not loads: out.append("The suggested position is based only on the shape of your part. Adding loads below may change it.")
    if not m["stands"]: out.append("Your part may tip over in this print position.")
    return "\n".join(out)


def layer_words(k, count, h, hangs, most=5.0):
    """one layer in words; hangs: the lengths of its lines with nothing under them"""
    out = f"Layer {k + 1} of {count}, from {k * h:.4g} to {(k + 1) * h:.4g} mm above the bed."
    if not hangs: return out
    long = max(hangs); n = len(hangs); return out + "\n" + (f"{n} lines will print in mid-air. The longest is {long:.1f} mm. " if n > 1 else f"1 line of {long:.1f} mm will print in mid-air. ") + ("Change the drawing here, or use a support." if long > most else "That is short enough to print.")


def layer_at(z, h, count):
    """the layer (0 is on the bed) that a finding z mm above the bed is on: the first one whose middle is there or higher, for a place rounded to 0.01"""
    return min(max(math.ceil(z / h - 0.6), 0), count - 1)


def next_hanging(k, count, longest, most):
    """the next layer after k, going round, with a strand longer than `most`; None when there is none"""
    return next((n % count for n in range(k + 1, k + count + 1) if longest(n % count) > most), None)


def size_rows(sizes):
    """[(name, mm, what it is)] for the printed sizes"""
    what = dict(LAYER="one layer (make heights a whole number of these)", LINE_OUT="an outer line", LINE_IN="an inner line")
    return [(k, v, what.get(k) or f"a wall of {k[4:]} lines") for k, v in sizes.items()]
