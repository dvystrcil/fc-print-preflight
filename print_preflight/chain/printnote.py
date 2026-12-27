# printnote: what a part's designer must write down before it is printed, and the arithmetic of printed walls.
# Plain python3, no FreeCAD. printcheck.py reads the note beside the part (<part>.print.json) and checks the geometry
# against it; the rules in words are in PRINT-RULES.md.
#
#   {"up": [0, 0, 1],                          the print direction, in the part file's own axes
#    "why_up": "...",                          why it is printed that way up
#    "loads": [{"what": "...", "stretch": [x, y, z], "accepted": "..."}],
#                                              stretch: the direction the load stretches the plastic. Layers are weakest
#                                              pulled apart, so a stretch near `up` fails unless `accepted` says why it holds
#    "fits": [{"what": "...", "clearance": 0.2, "why": "..."}],      mm, total (negative: a press fit)
#    "top_chamfer": "none",                    the edges that face up. A part prints without a chamfer there, so "none" (or no such line)
#                                              leaves them as drawn; "printer" gives them the printer's size, "bed" the bed side's
#    "slopes": false,                          no slopes under what hangs, for a part that has to keep its shape. No such line: they are added
#    "support": "slicer",                      your slicer supports what still hangs after the treatments: "starts in mid-air" is a
#                                              warning then. No such line: not decided. Every place is listed either way
#    "exceptions": [{"rule": "bed|bore|slope|wall|air|layer", "at": [x, y, z], "why": "...", "within": 1.0}]}
# loads and fits may be a sentence instead of a list when there are none ("none: a cover, nothing pushes on it").
import json, math

RULES = ("bed", "bore", "slope", "wall", "air", "layer")
TOPS = ("none", "printer", "bed")
SUPPORTS = ("slicer",)
ACROSS_DEG = 45.0          # a stretch closer than this to `up` pulls the layers apart more than it runs along them


def load(path):
    with open(path) as f: return json.load(f)


def _vec(v):
    """the unit vector, or None when v isn't a direction"""
    if isinstance(v, str): return None                  # words the panel kept, for a person to correct
    try: x = [float(c) for c in v]
    except (TypeError, ValueError): return None
    n = math.sqrt(sum(c * c for c in x))
    return [c / n for c in x] if len(x) == 3 and math.isfinite(n) and n > 1e-9 else None


def _said(v): return isinstance(v, str) and bool(v.strip())


def _rows(note, key, out):
    """the list under key; a sentence stands for "none, because"; anything else is a problem"""
    v = note.get(key)
    if _said(v): return []
    if isinstance(v, list) and v and all(isinstance(r, dict) for r in v): return v
    out.append(f"{key}: list them, or write a sentence that says why there are none")
    return []


def problems(note):
    """[] when the note is complete and no load pulls the layers apart unanswered, else one line per problem"""
    out = []
    up = _vec(note.get("up"))
    if up is None and _said(note.get("up")): out.append(f"up: not a direction: {note['up']}")
    elif up is None: out.append("up: the print direction is missing ([x, y, z], not all 0)")
    if not _said(note.get("why_up")): out.append("why_up: say why it is printed that way up")
    for r in _rows(note, "loads", out):
        name = r.get("what") if _said(r.get("what")) else "a load"
        s = _vec(r.get("stretch"))
        if not _said(r.get("what")): out.append("loads: a load has no `what`")
        if s is None and _said(r.get("stretch")): out.append(f"loads: {name}: `stretch` isn't a direction: {r['stretch']}"); continue
        if s is None: out.append(f"loads: {name}: `stretch` is missing: the direction it stretches the plastic"); continue
        if up is None: continue
        deg = math.degrees(math.acos(min(1.0, abs(sum(a * b for a, b in zip(s, up))))))
        if deg < ACROSS_DEG and not _said(r.get("accepted")):
            out.append(f"loads: {name}: pulls across the layers ({deg:.0f} deg from the print direction): turn the part, or say in `accepted` why it holds")
    for r in _rows(note, "fits", out):
        name = r.get("what") if _said(r.get("what")) else "a fit"
        if not _said(r.get("what")): out.append("fits: a fit has no `what`")
        if isinstance(r.get("clearance"), bool) or not isinstance(r.get("clearance"), (int, float)): out.append(f"fits: {name}: `clearance` is missing (mm)")
        if not _said(r.get("why")): out.append(f"fits: {name}: `why` is missing")
    if "pads" in note:
        rows = note["pads"] if isinstance(note["pads"], list) and note["pads"] else [None]
        for r in rows:
            if not isinstance(r, dict): out.append("pads: list them, each with `what`, `diameter`, `height` and `at`, or leave the line out"); continue
            name = r["what"] if _said(r.get("what")) else "a pad"
            if not _said(r.get("what")): out.append("pads: a pad has no `what`")
            elif not all(_size(r.get(k)) for k in ("diameter", "height")): out.append(f"pads: {name}: `diameter` and `height` must be numbers above 0 (mm)")
            elif not _places(r.get("at")): out.append(f"pads: {name}: `at` is missing: a list of places [x, y, z], the middle of each pad")
    if note.get("top_chamfer", TOPS[0]) not in TOPS: out.append(f"top_chamfer: must be one of {', '.join(TOPS)}, not {note['top_chamfer']!r}")
    if note.get("slopes", False) is not False: out.append(f"slopes: must be false, or leave the line out, not {note['slopes']!r}")
    if "support" in note and note["support"] not in SUPPORTS: out.append(f"support: must be {' or '.join(SUPPORTS)}, or leave the line out, not {note['support']!r}")
    for r in note.get("exceptions", []):
        if r.get("rule") not in RULES: out.append(f"exceptions: rule must be one of {', '.join(RULES)}, not {r.get('rule')!r}")
        try: ok = len([float(c) for c in r["at"]]) == 3
        except (KeyError, TypeError, ValueError): ok = False
        if not ok: out.append("exceptions: `at` is missing ([x, y, z], the place the check printed)")
        if not _said(r.get("why")): out.append("exceptions: `why` is missing")
    return out


def _size(v): return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v) and v > 0


def _places(v):
    return isinstance(v, list) and bool(v) and all(isinstance(p, (list, tuple)) and len(p) == 3 and all(not isinstance(c, bool) and isinstance(c, (int, float)) and math.isfinite(c) for c in p) for p in v)


def pads(note):
    """[dict(what, diameter, height, at)], one per place. Entries that aren't complete are left out; problems() names them"""
    rows = note.get("pads"); rows = rows if isinstance(rows, list) else []
    return [dict(what=r["what"], diameter=float(r["diameter"]), height=float(r["height"]), at=at) for r in rows
            if isinstance(r, dict) and _said(r.get("what")) and _size(r.get("diameter")) and _size(r.get("height")) and _places(r.get("at")) for at in r["at"]]


def top_chamfer(note, profile):
    """(the choice, mm) for the edges that face up. No choice means none, and so does one it doesn't know; problems() names it"""
    c = profile["chamfer"]; return {"bed": ("bed", float(c["first_layer"])), "printer": ("printer", float(c["top"]))}.get(note.get("top_chamfer"), ("none", 0.0))


def slopes(note):
    """does the part get slopes under what hangs? Only a plain false says no; problems() names anything else"""
    return note.get("slopes") is not False


def excepted(note, rule, at):
    """True when the note excuses this rule at this place (within `within` mm, 1.0 if not given)"""
    return any(r.get("rule") == rule and math.dist(r["at"], at) <= float(r.get("within", 1.0)) for r in note.get("exceptions", []))


def lines_width(n, line_outer, line_inner, layer_height):
    """the width of n lines side by side: outer lines on both sides, inner ones between. The slicer lets neighbours
    overlap (it spaces a line by its width less height x (1 - pi/4)), so n lines are a little under n widths"""
    if n < 1: return 0.0
    if n == 1: return line_outer
    lap = layer_height * (1 - math.pi / 4)
    return 2 * line_outer - lap + (n - 2) * (line_inner - lap)


def bed_turn(x, y, bed):
    """how far to turn a rectangle x by y so that it fits on the bed, in degrees: 0, 90, the middle of what works in between, or None"""
    if x <= bed[0] and y <= bed[1]: return 0.0
    if x <= bed[1] and y <= bed[0]: return 90.0
    p, q = max(x, y), min(x, y); a, b = max(bed), min(bed); r = math.hypot(p, q)
    if p <= a or q > b: return None
    lo = math.atan2(q, p) + math.acos(a / r); hi = math.asin(b / r) - math.atan2(q, p)      # turned less, it is too long for a; more, for b
    if lo > hi: return None
    t = math.degrees((lo + hi) / 2); return t if (x >= y) == (bed[0] >= bed[1]) else 90 - t


def wall_profile(profile):
    """{min_wall, min_floor} in mm from a printer's print profile"""
    w = profile["wall"]; h = float(profile["layer_height"])
    return dict(min_wall=lines_width(int(w["min_lines"]), float(w["line_outer"]), float(w["line_inner"]), h),
                min_floor=int(w["min_floor_layers"]) * h)


def sizes(profile):
    """{name: mm}: the printer's own sizes, for a sketch to use: a layer, a line, and walls of whole lines"""
    w, h = profile["wall"], float(profile["layer_height"]); o, i = float(w["line_outer"]), float(w["line_inner"])
    up = lambda v: math.ceil(v * 100 - 1e-6) / 100              # never under: a hair too thin and the slicer drops a line
    return {"LAYER": h, "LINE_OUT": o, "LINE_IN": i, **{f"WALL{n}": up(lines_width(n, o, i, h)) for n in (2, 3, 4, 6)}}
