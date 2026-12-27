"""Places for stick-on pads and feet (PRINT-RULES.md 6): only where the About Your Part file asks for one, and in the shape its face can print.

    new, made = cut(shape, up, note, profile, skip=lambda place: ...)
    made   [dict(kind, at, n, up, ...)]: each one's numbers, to draw it as a feature too (treatment.py)
    left(shape, up, note, profile)     # [(text, place)]: the places that got none and why, and a part that would tip. printcheck.py says them

- A face beside the bed, or one that looks up: a recess, a little wider than the pad and about 0.6 of its height deep. On a
  face beside the bed its top would bridge, so it gets teardrop.py's shallow point. This size held the pads of the CYD mount.
- The face on the bed: no recess, because its whole roof would be a bridge. A ring instead, a V 45 degrees on both sides, which closes
  by itself. The pad sits on the face inside it. A flat-topped groove won't do: a line that runs along its curve hangs for 6 mm.
- No place where it can't work: too near an edge, a hole or another pad, too thin behind it, a face that hangs. It stays as drawn.
Never saves anything; the input is untouched. Test: test_pads_fc.py.
"""
import math

import FreeCAD, Part

from . import printnote as pn, teardrop as td

V = FreeCAD.Vector
ROOM = 0.8                 # mm the place is wider than the pad
SUNK = 0.6                 # of the pad's height, in tenths of a mm
RING = 0.6                 # mm deep at least, in whole layers. More than the bed chamfer, or the spread first layer closes it
ON = 0.05                  # mm: this near a face is on it
FLAT = 1e-3                # the cosine of a right angle, with some room


def _across(n, up):
    """`up` as seen across n, or any direction across it"""
    t = up - n * up.dot(n); t = t if t.Length > FLAT else td._perp(n); t.normalize(); return t


def _recessed(sh, at, r, deep):
    """is the recess for this place cut already?"""
    d, pts, _ = sh.distToShape(Part.Vertex(at))
    if abs(d - deep) > ON: return False
    n = at - pts[0][0]; n.normalize(); t = td._perp(n)
    return all(td._solid_at(sh, at - n * 0.1 + FreeCAD.Rotation(n, a).multVec(t) * (r + 0.5)) for a in (0, 90, 180, 270))      # not only a place that is a bit off the part


def _tips(sh, feet):
    """does the part's middle of mass lie outside the places it stands on? Three or more in one plane are taken as its feet"""
    n = feet[0]["n"]; x = _across(n, V(0, 0, 1)); y = n.cross(x); flat = lambda p: (p.dot(x), p.dot(y))
    P = sorted(flat(f["at"]) for f in feet); c = flat(sh.Solids[0].CenterOfMass); side = lambda a, b, p: (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    def half(ps):
        out = []
        for p in ps:
            while len(out) > 1 and side(out[-2], out[-1], p) <= 0: out.pop()
            out.append(p)
        return out[:-1]
    hull = half(P) + half(P[::-1]); return any(side(a, b, c) <= 0 for a, b in zip(hull, hull[1:] + hull[:1]))


def look(sh, up, note, profile):
    """[dict(at, what, state, ...)] for every place the note asks for. state: "cut" (it is there), "todo" (with its numbers), or "no" (with `why`)"""
    up = V(up); up.normalize(); lo = min(v.Point.dot(up) for v in sh.Vertexes); wall = pn.wall_profile(profile); h, c = float(profile["layer_height"]), float(profile["chamfer"]["first_layer"]); out = []
    ring = math.ceil(max(RING, c) / h - 1e-6) * h
    for p in pn.pads(note):
        at = V(*p["at"]); r = (p["diameter"] + ROOM) / 2; deep = max(round(SUNK * p["height"], 1), 0.1); q = dict(at=at, what=p["what"], r=r, out=r); out.append(q)
        def no(why): q.update(state="no", why=why)
        f = next((f for f in sh.Faces if isinstance(f.Surface, Part.Plane) and f.distToShape(Part.Vertex(at))[0] < ON), None)
        if f is None:
            if _recessed(sh, at, r, deep): q["state"] = "cut"
            else: no("the place isn't on a flat face")
            continue
        n = f.normalAt(0, 0); n.normalize(); look_up = n.dot(up); bed = look_up < -1 + FLAT and abs(at.dot(up) - lo) < ON; q["n"] = n
        if bed: q.update(kind="ring", up=up, deep=ring, out=r + 2 * ring); least = wall["min_floor"]
        else: q.update(kind="recess", up=_across(n, up), deep=deep, out=r); least = wall["min_floor" if abs(look_up) > 0.7 else "min_wall"]
        if bed and not td._solid_at(sh, at + _across(n, up) * (r + ring) + up * ring / 2): q["state"] = "cut"; continue
        if not bed and look_up < -FLAT: no("its face hangs over the bed, so a recess in it would print in mid-air"); continue
        near = min((at.distanceToPoint(o["at"]) - o["out"] for o in out[:-1] if o["state"] != "no"), default=1e9)
        if near < q["out"] + wall["min_wall"]: no("too near another pad"); continue
        room, need = min(e.distToShape(Part.Vertex(at))[0] for e in f.Edges), q["out"] + wall["min_wall"] + c
        if room < need - 1e-6: no(f"too near an edge: {room:.1f} from its middle, and it needs {need:.1f}"); continue
        behind = Part.makeCylinder(q["out"], q["deep"] + least, at, n * -1)
        if behind.common(sh).Volume < 0.995 * behind.Volume: no(f"too thin there: it needs {q['deep'] + least:.1f} of plastic behind the face"); continue
        q["state"] = "todo"
    return out


def _profile(q):
    """a ring's outline in its own axes: X out from the middle, Y up from the bed"""
    return [(q["r"], 0.0), (q["out"], 0.0), (q["r"] + q["deep"], q["deep"])]


def _cutter(q):
    if q["kind"] == "recess": return Part.makeCylinder(q["r"], q["deep"], q["at"], q["n"] * -1)
    x = _across(q["up"], V(0, 0, 1)); P = [q["at"] + x * a + q["up"] * b for a, b in _profile(q)]; return Part.Face(Part.makePolygon(P + P[:1])).revolve(q["at"], q["up"], 360)


def cut(sh, up, note, profile, skip=lambda place: False):
    """(the part with its places, their numbers): see the top"""
    made = []
    if not pn.pads(note): return sh, made
    new = sh; t = {k: float(profile["teardrop"][k]) for k in ("flank_deg", "apex", "overhang_deg")}
    for q in look(sh, up, note, profile):
        if q["state"] == "todo" and not skip(tuple(q["at"])): new = new.cut(_cutter(q)); made.append(q)
    flat = [(V(*b["centre"]), b["r"]) for b in td.missing(new, up, **t)] if made else []
    for q in made:                                               # the point comes with the recess, so the two are one feature, and go together
        q["apex"] = t["apex"] if q["kind"] == "recess" and any(c.distanceToPoint(q["at"] - q["n"] * (q["deep"] / 2)) < 0.01 and abs(r - q["r"]) < 0.01 for c, r in flat) else 0.0
        if q["apex"]: new = new.cut(td.point(q["at"], q["n"] * -1, q["up"], q["r"], q["deep"], q["apex"]))
    return (new.removeSplitter() if made else new), made


def left(sh, up, note, profile):
    """[(text, place)]: what a person must know about the pads of a part as it will be printed"""
    ps = look(sh, up, note, profile); at = lambda q: tuple(round(x, 2) for x in q["at"])
    out = [(f"no place for {q['what']}: " + (q["why"] if q["state"] == "no" else "it isn't cut yet"), at(q)) for q in ps if q["state"] != "cut"]
    planes = []
    for q in (q for q in ps if q["state"] != "no" and "n" in q or q["state"] == "cut"):
        n = q.get("n") or _way_out(sh, q); g = next((g for g in planes if g[0]["n"].dot(n) > 1 - FLAT and abs((q["at"] - g[0]["at"]).dot(n)) < ON), None)
        if g: g.append(dict(q, n=n))
        else: planes.append([dict(q, n=n)])
    return out + [(f"the part can tip over: its middle of mass is outside its {len(g)} pads", at(g[0])) for g in planes if len(g) > 2 and _tips(sh, g)]


def _way_out(sh, q):
    n = q["at"] - sh.distToShape(Part.Vertex(q["at"]))[1][0][0]; n.normalize(); return n
