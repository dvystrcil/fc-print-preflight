"""The points, slopes and print chamfers as features in the FreeCAD project itself (vt350#453), so a shared file carries them.

    d = tr.apply(body, note, profile)      # one undo step; never saves. Again: takes the old ones out first, never stacks
    tr.remove(body)                        # apply_all(doc, [(body, note)], profile) and remove(*bodies): several parts, one undo
    own, problems = tr.settle(doc, parts, note_of, profile)      # for the chain, on a throwaway copy: changes that document

- Ordinary Part Design features at the end of the body: sketches and pockets (points, recesses for pads), grooves (rings for pads), subtractive
  cones (the roof over a blind bore), sketches and pads (slopes), chamfers. Anybody can open, change, move or switch them off (Suppressed) in a FreeCAD without this code.
- Ours are known by a text property (PROP), not by their name. It also holds what they were made from, and how we left them.
- The sizes depend on the faces next to an edge, so a treatment is always worked out from the shape WITHOUT ours.
- A person's changes win. Switched off stays off; changed or moved by hand is used as it is, and only replaced when they agree.
"""
import json, math, os, tempfile

import FreeCAD, Part, Sketcher
from . import pads as pd, prepare as pr, printchamfer as pc, printnote as pn, slope

V = FreeCAD.Vector
PROP = "PrintPreflight"
CUTS = "the points, slopes and chamfers"


class Refused(Exception): """it can't be done; the text says why, and what to do"""
class Ask(Refused): """a person's own changes would be lost: ask them, then apply(replace=True)"""


# ---- what is in the project

def mark(o):
    """our note on a feature, or None"""
    try: return json.loads(getattr(o, PROP, "") or "null")
    except ValueError: return None


def ours(body): return [o for o in getattr(body, "Group", []) if mark(o)]
def _steps(body): return [o for o in body.Group if o.isDerivedFrom("PartDesign::Feature")]
def _solid(sh): return sh.Solids[0] if len(sh.Solids) == 1 else sh
def _by_hand(r):
    """what a person changed, in words: [text]"""
    return [f"{_names(r[k])} {_was(r[k])} {w}" for k, w in (("edited", "changed by hand"), ("moved", "moved")) if r[k]]


def _names(xs): return ", ".join(xs[:-1]) + " and " + xs[-1] if len(xs) > 1 else "".join(xs)
def _was(xs): return "were" if len(xs) > 1 else "was"


def rebuild(doc):
    """rebuild everything; -> [problem]"""
    for o in doc.Objects: o.touch()
    doc.recompute()
    return [f"{o.Label}: {o.getStatusString()}" for o in doc.Objects if "Invalid" in o.State or not o.isValid()]


def _state(o):
    """a feature's own settings, as a person can change them. The edges' names aren't in it: FreeCAD renames those itself"""
    n = lambda x: round(float(x), 4); s = dict(type=o.TypeId, expr=sorted(map(str, o.ExpressionEngine)))
    if o.TypeId == "PartDesign::Chamfer": s.update(size=n(o.Size), kind=str(o.ChamferType), all=bool(o.UseAllEdges), edges=len(o.Base[1]))
    elif o.TypeId in ("PartDesign::Pocket", "PartDesign::Pad"): s.update(length=n(o.Length), kind=str(o.Type), side=str(o.SideType), reversed=bool(o.Reversed))
    elif o.TypeId == "PartDesign::Groove": s.update(turn=n(o.Angle), kind=str(o.Type), reversed=bool(o.Reversed))
    elif o.TypeId == "PartDesign::SubtractiveCone": s.update(size=[n(o.Radius1), n(o.Radius2), n(o.Height)], at=[n(x) for x in o.Placement.toMatrix().A])
    elif o.TypeId == "Sketcher::SketchObject":
        s.update(at=[n(x) for x in o.Placement.toMatrix().A], drawn=[[n(x) + 0.0 for p in (g.StartPoint, g.EndPoint) for x in p[:2]] if isinstance(g, Part.LineSegment) else [n(g.Radius), n(g.Center.x) + 0.0, n(g.Center.y) + 0.0] if hasattr(g, "Radius") else g.TypeId for g in o.Geometry], held=len(o.Constraints))
    return json.loads(json.dumps(s))


def _on_edges(o, lines):
    """is every edge we chose still one of the feature's? lines: a point on each"""
    try: es = [o.Base[0].Shape.getElement(n) for n in o.Base[1]]
    except Exception: return True                                  # it lost them: a changed shape does that, not a hand
    return all(any(e.distToShape(Part.Vertex(V(*p)))[0] < 0.05 for e in es) for p in lines)


def made_from(sh, note, profile):
    """what a treatment depends on, as numbers that can be compared"""
    s = _solid(sh); m = s.MatrixOfInertia.A; c = s.CenterOfMass if hasattr(s, "CenterOfMass") else s.CenterOfGravity
    return json.loads(json.dumps(dict(shape=[s.Volume, s.Area, c.x, c.y, c.z] + [m[i] for i in (0, 1, 2, 5, 6, 10)],
                                      note=[[float(x) for x in note["up"]], pn.top_chamfer(note, profile)[0], [e for e in note.get("exceptions", []) if e.get("rule") in ("bed", "bore", "slope")]] + ([] if pn.slopes(note) else ["no slopes"]) + ([pn.pads(note), profile["wall"], profile["layer_height"]] if pn.pads(note) else []),      # only then: older marks have no such entry
                                      printer=[profile["chamfer"], {k: v for k, v in profile["teardrop"].items() if not k.startswith("_")}] + ([profile["slope"]] if "slope" in profile else []))))


def changed(a, b):
    """what makes a treatment made from a out of date for b: [words]"""
    # each number against its own kind's size: a rebuild moves the last digits, and a number that should be 0 is only noise
    x, y = a["shape"], b["shape"]; size = max(x[0], 1.0) ** (1 / 3); turn = max(map(abs, x[5:])); near = [1e-7 * x[0], 1e-7 * x[1]] + [1e-6 * size] * 3 + [1e-7 * turn] * 6
    out = ["the shape changed"] if any(abs(p - q) > n for p, q, n in zip(x, y, near)) else []
    return out + [w for k, w in (("note", "the answers in About Your Part changed"), ("printer", "the printer's numbers changed")) if a[k] != b[k]]


def read(body):
    """what the project carries: dict(off={role: "all" or [place]}, off_names, edited, moved: [label], input, repicked), or None"""
    mine = ours(body)
    if not mine: return None
    g = body.Group; at = {o.Name: n for n, o in enumerate(g)}; tip = at.get(body.Tip.Name, len(g)) if body.Tip else len(g); r = dict(off={}, off_names=[], edited=[], moved=[], repicked=[], input=None)
    for o in mine:
        m = mark(o); r["input"] = r["input"] or m["input"]; owner = next((p for p in mine if o in p.OutList and p is not o and mark(p)["role"] != "sketch"), o) if m["role"] == "sketch" else o
        if _state(o) != m["left"] and owner.Label not in r["edited"]: r["edited"].append(owner.Label)
        elif m.get("lines") and not _on_edges(o, m["lines"]): r["repicked"].append(o.Label)
        if m["role"] != "sketch" and any(at.get(n, -1) > at[o.Name] for n in m["after"]): r["moved"].append(o.Label)
    for role in pr.ROLES:
        fs = [o for o in mine if mark(o)["role"] == role]; off = [o for o in fs if o.Suppressed or at[o.Name] > tip]
        if off: r["off"][role] = "all" if len(off) == len(fs) else [p for o in off for p in mark(o)["places"]]; r["off_names"] += [o.Label for o in off]
    return r


# ---- for the chain

def settle(doc, parts, note_of, profile):
    """({part name: dict(shape, off, off_names, by_hand, stale, said)} for the parts that carry a treatment, [rebuild problem]).
    `shape` is the part without ours; with by_hand, the part as it stands. Works in `doc` itself: give it a throwaway copy"""
    got = {o.Name: read(o) for o in parts}; got = {k: v for k, v in got.items() if v}
    if not got: return {}, rebuild(doc)
    was = {o.Name: o.Suppressed for p in parts for o in ours(p) if hasattr(o, "Suppressed")}
    def switch(f):
        for n in was: doc.getObject(n).Suppressed = f(n)
        return rebuild(doc)
    own, bad = {}, switch(lambda n: True); on = [b.split(":")[0] for b in bad]; stand = []
    for o in parts:
        r = got.get(o.Name)
        if not r: continue
        note = note_of(o); stale = []
        if not bad and note is not None:
            try:
                stale = changed(r["input"], made_from(o.Shape, note, profile))
                if min(mark(f).get("v", 1) for f in ours(o)) < 2 and pn.slopes(note) and slope.slope(o.Shape, V(*note["up"]), profile)[1]: stale.append("this version adds slopes under what hangs")
            except (KeyError, TypeError, ValueError): pass         # an unfinished note: the check names that
        if "the shape changed" not in stale: r["edited"] += r["repicked"]
        hand = _by_hand(r)
        if bad: hand.append(f"{_names(on)} {'are' if len(on) > 1 else 'is'} built on them")
        if hand: said = [f"{CUTS} are used as they are in the project: " + "; ".join(hand)]
        elif stale: said = [f"{CUTS} in the project are out of date: {_names(stale)}. This check and the exported files use fresh ones"]
        else: said = []
        if hand and stale: said[0] += f". They may be out of date: {_names(stale)}"
        off = r["off_names"]; said += [f"{_names(off)} {'are' if len(off) > 1 else 'is'} switched off in the project, so the part doesn't have {'them' if len(off) > 1 else 'it'}"] if off else []
        own[o.Name] = dict(shape=o.Shape.copy(), off=r["off"], off_names=off, by_hand=hand, stale=stale, said=said)
        if hand: stand.append(o)
    if stand:
        bad = switch(lambda n: was[n])
        for o in stand: own[o.Name]["shape"] = o.Shape.copy()
    return own, bad


def allow(found, own):
    """a check's findings without the faults a person chose by switching a feature off"""
    if not own or not own["off"]: return found
    def chosen(f):
        role = "pads" if f["rule"] == "pad" and "isn't cut" in f["text"] else "points" if f["rule"] == "bore" and "has no point" in f["text"] else "bottom" if f["rule"] == "bed" and "sharp" in f["text"] else None
        return role is not None and f.get("at") and pr.is_off(own["off"], role, f["at"])
    return {k: [f for f in v if not chosen(f)] for k, v in found.items()}


def look(o, note, profile):
    """settle() for one part of an open project, on a copy of it; None when the part carries nothing of ours"""
    if not ours(o): return None
    doc = o.Document
    with tempfile.TemporaryDirectory(prefix="print-preflight-") as d:
        p = os.path.join(d, "copy.FCStd"); doc.saveCopy(p); c = FreeCAD.openDocument(p, True)
        try: return settle(c, [c.getObject(o.Name)], lambda _: note, profile)[0][o.Name]
        finally: FreeCAD.closeDocument(c.Name); FreeCAD.setActiveDocument(doc.Name)


# ---- into the project

def _new(body, kind, label):
    if any(o.Label == label for o in body.Document.Objects): label = f"{label} ({body.Label})"      # another part's: a project has each label once
    o = body.newObject(kind, label.replace(" ", "_").replace(".", "_")); o.Label = label; return o


def _points_sketch(body, label, group):
    """one sketch, square to the bores' axis at their start: a kite per bore, two sides from its centre square to the two flanks"""
    a, up, O = group[0]["axis"], group[0]["up"], group[0]["start"]; C = Sketcher.Constraint
    t = up - a * up.dot(a); t.normalize(); n = a * -1; u = t.cross(n); sk = _new(body, "Sketcher::SketchObject", label + " sketch"); sk.MapMode = "Deactivated"
    sk.Placement = FreeCAD.Placement(O, FreeCAD.Rotation(u, t, n, "ZXY"))
    for q in group:
        d = q["start"] - O; x, y, r, h = d.dot(u), d.dot(t), q["r"], q["r"] + q["apex"]; cos = r / h; sin = (1 - cos * cos) ** 0.5
        P = [V(x, y), V(x + r * sin, y + r * cos), V(x, y + h), V(x - r * sin, y + r * cos)]
        g = [sk.addGeometry(Part.LineSegment(P[i], P[(i + 1) % 4]), False) for i in range(4)]
        for i in range(4): sk.addConstraint(C("Coincident", g[i], 2, g[(i + 1) % 4], 1))
        if abs(x) < 1e-7 and abs(y) < 1e-7: sk.addConstraint(C("Coincident", g[0], 1, -1, 1))
        else:
            for k, v, axis in (("DistanceX", x, -2), ("DistanceY", y, -1)): sk.addConstraint(C("PointOnObject", g[0], 1, axis) if abs(v) < 1e-7 else C(k, -1, 1, g[0], 1, v))
        sk.addConstraint(C("Vertical", g[0], 1, g[1], 2)); sk.addConstraint(C("DistanceY", g[0], 1, g[1], 2, h)); sk.addConstraint(C("Distance", g[0], r))
        sk.addConstraint(C("Equal", g[0], g[3])); sk.addConstraint(C("Perpendicular", g[0], g[1])); sk.addConstraint(C("Perpendicular", g[2], g[3]))
    sk.Visibility = False; return sk


def _pad_sketch(body, label, q):
    """a recess's outline, looking into its face: a circle, or with a shallow point one arc and its two flanks. A ring's: the V, beside the line it turns about"""
    C = Sketcher.Constraint; sk = _new(body, "Sketcher::SketchObject", label + " sketch"); sk.MapMode = "Deactivated"; up = q["up"]; r = q["r"]
    if q["kind"] == "ring":
        u = pd._across(up, V(0, 0, 1)); sk.Placement = FreeCAD.Placement(q["at"], FreeCAD.Rotation(u, up, u.cross(up), "ZXY")); P = [V(x, y) for x, y in pd._profile(q)]
        g = [sk.addGeometry(Part.LineSegment(P[i], P[(i + 1) % 3]), False) for i in range(3)]
        for i in range(3): sk.addConstraint(C("Coincident", g[i], 2, g[(i + 1) % 3], 1))
        for end in (1, 2): sk.addConstraint(C("PointOnObject", g[0], end, -1))
        sk.addConstraint(C("DistanceX", -1, 1, g[0], 1, r)); sk.addConstraint(C("Perpendicular", g[1], g[2])); sk.addConstraint(C("Equal", g[1], g[2])); sk.addConstraint(C("DistanceY", -1, 1, g[1], 2, q["deep"]))
    else:
        sk.Placement = FreeCAD.Placement(q["at"], FreeCAD.Rotation(up.cross(q["n"]), up, q["n"], "ZXY")); round_ = Part.Circle(V(), V(0, 0, 1), r)
        if q["apex"]:
            h = r + q["apex"]; b = math.asin(r / h); L, R, T = V(-r * math.cos(b), r * math.sin(b)), V(r * math.cos(b), r * math.sin(b)), V(0, h)      # b: how high the flanks touch the circle
            a = sk.addGeometry(Part.ArcOfCircle(round_, math.pi - b, 2 * math.pi + b), False); f1 = sk.addGeometry(Part.LineSegment(R, T), False); f2 = sk.addGeometry(Part.LineSegment(T, L), False)
            sk.addConstraint(C("Coincident", f1, 2, f2, 1)); sk.addConstraint(C("Tangent", a, 2, f1, 1)); sk.addConstraint(C("Tangent", f2, 2, a, 1)); sk.addConstraint(C("PointOnObject", f1, 2, -2)); sk.addConstraint(C("DistanceY", -1, 1, f1, 2, h))
        else: a = sk.addGeometry(round_, False)
        sk.addConstraint(C("Coincident", a, 3, -1, 1)); sk.addConstraint(C("Radius", a, r))
    sk.Visibility = False; return sk


def _slope_sketch(body, label, q):
    """a slope's outline, square to its width; its first corner, the overhang's front edge, is the sketch's origin"""
    sk = _new(body, "Sketcher::SketchObject", label + " sketch"); sk.MapMode = "Deactivated"; sk.Placement = q["at"]; C = Sketcher.Constraint; P = [V(x, y) for x, y in q["points"]]; n = len(P)
    g = [sk.addGeometry(Part.LineSegment(P[i], P[(i + 1) % n]), False) for i in range(n)]
    for i in range(n): sk.addConstraint(C("Coincident", g[i], 2, g[(i + 1) % n], 1))
    sk.addConstraint(C("Coincident", g[0], 1, -1, 1))
    for i in range(1, n):
        for k, v, axis in (("DistanceX", P[i].x, -2), ("DistanceY", P[i].y, -1)): sk.addConstraint(C("PointOnObject", g[i], 1, axis) if abs(v) < 1e-7 else C(k, -1, 1, g[i], 1, v))
    sk.Visibility = False; return sk


def _index(edge, sh):
    """the name of the edge of sh that lies on `edge`, or None"""
    e = pc._on_line(edge, sh); return None if e is None else next(f"Edge{i}" for i, x in enumerate(sh.Edges, 1) if x.isSame(e))


def _run(sh, edges):
    """the length of some edges and of all that run on smoothly from them: a chamfer goes on along those"""
    at = {}; key = lambda p: (round(p.x, 3), round(p.y, 3), round(p.z, 3))
    def ends(e):
        for t in (e.FirstParameter, e.LastParameter): yield key(e.valueAt(t)), e.tangentAt(t)
    for i, e in enumerate(sh.Edges, 1):
        if not e.Degenerated:
            for k, t in ends(e): at.setdefault(k, []).append((i, t))
    todo = [int(n[4:]) for n in edges]; seen = set(todo)
    while todo:
        for k, t in ends(sh.Edges[todo.pop() - 1]):
            for j, u in at.get(k, []):
                if j not in seen and abs(t.dot(u)) > 0.99: seen.add(j); todo.append(j)
    return sum(sh.Edges[i - 1].Length for i in seen)


def _plausible(f, prev, size):
    """did a chamfer take off no more than its size and its edges say? FreeCAD can call a shape valid that lost, or gained, a piece.
    The body is a copy of its last feature, and a borderline shape can come out damaged in the copy only: so both are looked at"""
    if not f.isValid() or f.Shape.isNull() or not f.Shape.isValid() or len(f.Shape.Solids) != 1: return False
    most = size * size / 2 * _run(prev.Shape, f.Base[1]); gone = prev.Shape.Volume - f.Shape.Volume
    return 0 < gone < 1.5 * most + 1.0 and _sound(f.getParentGeoFeatureGroup(), f)


def _sound(body, last):
    """does the body come out as its last feature?"""
    s, v = body.Shape, last.Shape.Volume; return not s.isNull() and s.isValid() and len(s.Solids) == 1 and abs(s.Volume - v) < 1e-5 * v


def _add(body, work, up, sizes):
    """the features for a plan; -> ([(feature, role, places, lines)], how many edges stayed sharp)"""
    doc = body.Document; back = body.Placement.inverse(); L = back.multVec; turn = back.Rotation.multVec; made, every = [], []
    for kind, name in (("ring", "Pad ring"), ("recess", pr.ROLES["pads"])):
        for i, q in enumerate((q for q in work["pads"] if q["kind"] == kind), 1):
            label = name + (f" {i}" if i > 1 else ""); v = _solid(_steps(body)[-1].Shape).Volume; sk = _pad_sketch(body, label, dict(q, at=L(q["at"]), n=turn(q["n"]), up=turn(q["up"])))
            f = _new(body, "PartDesign::Groove" if kind == "ring" else "PartDesign::Pocket", label); f.Profile = sk
            if kind == "ring": f.ReferenceAxis = (sk, ["V_Axis"]); f.Angle = 360
            else: f.Type = "Length"; f.Length = q["deep"]
            doc.recompute(); made += [(sk, "sketch", [], []), (f, "pads", [[round(x, 4) for x in q["at"]]], [])]
            if not f.isValid() or len(f.Shape.Solids) != 1 or f.Shape.Volume >= v: raise Refused(f"FreeCAD can't cut {label}: {f.getStatusString()}. Nothing was changed.")
    groups = {}
    for q in work["points"]:
        q = dict(q, start=L(q["start"]), axis=turn(q["axis"]), up=turn(up))
        k = ("cone", len(groups)) if q["kind"] == "cone" else tuple(round(x, 4) for x in (*q["axis"], q["start"].dot(q["axis"]), q["length"])); groups.setdefault(k, []).append(q)
    names = iter([pr.ROLES["points"]] + [f"{pr.ROLES['points']} {i}" for i in range(2, len(groups) + 2)])
    for g in groups.values():
        label = next(names); places = [[round(x, 4) for x in q["centre"]] for q in g]
        if g[0]["kind"] == "cone":
            q = g[0]; f = _new(body, "PartDesign::SubtractiveCone", label); f.Radius1, f.Radius2, f.Height = q["r"], q["r_in"], q["height"]; f.Placement = FreeCAD.Placement(q["start"], FreeCAD.Rotation(V(0, 0, 1), q["axis"]))
        else:
            sk = _points_sketch(body, label, g); f = _new(body, "PartDesign::Pocket", label); f.Profile = sk; f.Type = "Length"; f.Length = g[0]["length"]; made.append((sk, "sketch", [], []))
        doc.recompute(); made.append((f, "points", places, []))
        if not f.isValid(): raise Refused(f"FreeCAD can't cut {label}: {f.getStatusString()}. Nothing was changed.")
    for i, q in enumerate(work["slopes"], 1):
        label = pr.ROLES["slope"] + (f" {i}" if i > 1 else ""); v = _solid(_steps(body)[-1].Shape).Volume; sk = _slope_sketch(body, label, dict(q, at=back.multiply(q["at"])))
        f = _new(body, "PartDesign::Pad", label); f.Profile = sk; f.Type = "Length"; f.Length = q["length"]; doc.recompute(); made += [(sk, "sketch", [], []), (f, "slope", [[round(x, 4) for x in q["centre"]]], [])]
        if not f.isValid() or len(f.Shape.Solids) != 1 or f.Shape.Volume <= v: raise Refused(f"FreeCAD can't add {label}: {f.getStatusString()}. Nothing was changed.")
    for role in ("bottom", "top"):
        mine = [(e, d) for e, d, k in work["edges"] if k == role]
        for size in sorted({d for _, d in mine}, reverse=True):
            label = pr.ROLES[role] + ("" if abs(size - sizes[role]) < 1e-6 else f" {size:g} mm"); todo = []
            for e, d in mine:
                if d == size: x = e.copy(); x.Placement = back.multiply(x.Placement); todo.append((x, [round(c, 4) for c in pc._midv(e)])); every.append(x)
            prev = _steps(body)[-1]; found = [(n, x, p) for n, x, p in ((_index(x, prev.Shape), x, p) for x, p in todo) if n]
            if not found: continue
            f = _new(body, "PartDesign::Chamfer", label); f.Size = size
            def use(some): f.Base = (prev, [n for n, _, _ in some]); doc.recompute(); return _plausible(f, prev, size)
            if not use(found):                                     # one edge can spoil it for all: keep those that go together
                keep = []
                for one in sorted(found, key=lambda t: -t[1].Length):
                    if use(keep + [one]): keep.append(one)
                found = keep
                if not keep: _drop(body, f); continue
                use(keep)
            made.append((f, role, [p for _, _, p in found], [[round(c, 4) for c in pc._midv(prev.Shape.getElement(n))] for n in f.Base[1]]))
    end = _solid(_steps(body)[-1].Shape); return made, sum(pc._on_line(x, end) is not None for x in every)      # an edge can go with its neighbour


def _take_out(body):
    _drop(body, *reversed(ours(body)))
    bad = [o.Label for o in body.Group if not o.isValid()]
    if bad: raise Refused(f"{_names(bad)} {'are' if len(bad) > 1 else 'is'} built on the pointed reliefs, slopes and chamfers, and would break without them. Move {'them' if len(bad) > 1 else 'it'} to edges of your own first. Nothing was changed.")
    _show(body)


def _drop(body, *features):
    """take features out, last first. The body must be told: else it keeps the shape of the one that went"""
    for o in features: body.removeObject(o); body.Document.removeObject(o.Name)
    body.touch(); body.Document.recompute()


def _show(body):
    for o in _steps(body):
        if o.Visibility != (o is body.Tip): o.Visibility = o is body.Tip


def _step(doc, name, do):
    """do() as one undo step, or not at all"""
    doc.openTransaction(name)
    try: r = do()
    except Exception: doc.abortTransaction(); doc.recompute(); raise
    doc.commitTransaction(); return r


def remove(*bodies): _step(bodies[0].Document, "Take the pointed reliefs, slopes and chamfers out", lambda: [_take_out(b) for b in bodies])


def apply(body, note, profile, replace=False):
    """put the points, slopes and chamfers into the project, in place of any we made before; -> dict(made=[label], off=[label], dropped, differs)"""
    return apply_all(body.Document, [(body, note)], profile, replace)[0]


def apply_all(doc, parts, profile, replace=False):
    return _step(doc, "Add printing treatments", lambda: [_apply(b, n, profile, replace) for b, n in parts])


def _apply(body, note, profile, replace):
    if not body.isDerivedFrom("PartDesign::Body"): raise Refused(f"{body.Label} is a finished solid without a Body, so it has no history to add features to. Select it, and make a new Body in Part Design: the Body starts from it. Then try again.")
    try: up = V(*note["up"]); up.normalize()
    except Exception: raise Refused("The About Your Part file doesn't say which way up the part is printed.")
    old = read(body) or dict(off={}, edited=[], moved=[], repicked=[], input=None)
    if _by_hand(old) and not replace: raise Ask("; ".join(_by_hand(old)))
    if ours(body): _take_out(body)
    steps = _steps(body)
    if steps and body.Tip is not steps[-1]: raise Refused(f"The body's tip is {body.Tip.Label}, and features come after it. Set the tip to the last feature first.")
    base = _solid(body.Shape)
    if len(base.Solids) != 1 or not base.isValid(): raise Refused("The body isn't one valid solid. Repair it first.")
    want, _, work = pr.plan(base, up, note, profile); start = made_from(base, note, profile)
    # other edges than ours are a person's choice only on the shape we knew: FreeCAD finds them again itself when it changes
    if old["repicked"] and not replace and "the shape changed" not in changed(old["input"], start): raise Ask(f"{_names(old['repicked'])} {_was(old['repicked'])} changed by hand")
    made, dropped = _add(body, work, up, dict(bottom=float(profile["chamfer"]["first_layer"]), top=pn.top_chamfer(note, profile)[1])); differs = abs(body.Shape.Volume - want.Volume)
    for f, role, places, lines in made:
        g = [o.Name for o in _steps(body)]; f.addProperty("App::PropertyString", PROP, "Print Preflight", "Made by Print Preflight. Clear this text to make the feature your own.")
        setattr(f, PROP, json.dumps(dict(v=2, role=role, places=places, lines=lines, after=g[:g.index(f.Name)] if f.Name in g else [], input=start, left=_state(f))))
    if not _sound(body, body.Tip): raise Refused("The part doesn't come out whole with the pointed reliefs, slopes and chamfers in it. Nothing was changed.")
    off = [f for f, role, places, _ in made if role != "sketch" and places and all(pr.is_off(old["off"], role, p) for p in places)]
    for f in off: f.Suppressed = True
    body.touch(); body.Document.recompute(); _show(body)
    return dict(made=[f.Label for f, role, *_ in made if role != "sketch"], off=[f.Label for f in off], dropped=dropped, differs=round(differs, 3))
