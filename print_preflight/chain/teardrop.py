# teardrop: a slight point on every bore whose top prints as a bridge (vt350#364, owner 2026-12-01: "don't assume
# that printing vertical will make a bore round. The apex of the bore is actually a bridge which means is slightly
# flat. A teardrop would solve this"). Generic: any part, any print direction `up`; the sizes are the printer's data
# (the VT350's: cad/data/print-profile.json, "teardrop"), passed in.
#
#   import teardrop as td
#   new, rep = td.teardrop(shape, FreeCAD.Vector(0, 0, 1), flank_deg=50, apex=0.2, overhang_deg=45)
#   new, rep = td.teardrop(shape, up, **td.profile("cad/data/print-profile.json"))   # the same, from a printer's data
#   left = td.missing(new, up, **td.profile(...))     # [] when no bore that needs a point is left without one
#   cutter = Part.makeCylinder(r, l, c, a).fuse(td.point(c, a, up, r, l, apex))   # a bore drawn pointed
#   new, rep = td.teardrop(shape, up, exclude=lambda centre, axis, r: ..., ...)    # the part's own exclusions
#
# Each bore (a concave cylinder spanning more than SPAN_DEG round its axis; inside fillets span less) is classified by
# its axis against `up`, and `rep` lists every one: {kind, action, r, axis, centre, length}.
# - flat (axis across `up`): the top of the circle is a bridge. A shallow point toward `up`: two straight flanks
#   tangent to the circle, meeting in a tip `apex` above it, with NO flat (owner 2026-12-02, #367: "the requirement is
#   to give a place for the seam or prevent a bridge to happen after slicing"; a flat on top is itself a short bridge,
#   which #366's first version had). The point need not be large: a shallow apex is fine.
# - tilted: the wall's upper side overhangs at 90 deg less the tilt. Past `overhang_deg` from vertical it gets the same
#   point, along its own axis, toward `up` as seen across the axis; otherwise none.
# - upright, open at its top end: walls only, no bridge. Listed, untouched ("upright", "none").
# - upright, ending in a roof (blind from below, a counterbore's step, a pocket's ceiling): the roof is a bridge. A
#   cone over it, flanks at `flank_deg` (steep: a shallow cone would still span the roof), down to the next bore up the axis if there is one (a counterbore's annulus)
#   or to a point ("roof", "cone").
# The point runs out through an open end by `apex`, so a leaning end face keeps no skin over it.
# A counterbore is two bores; each gets its point over its own length, so the larger one's stops at its floor.
# `exclude(centre, axis, r)` -> True keeps a bore round (a magnet pocket, a press fit, an upstream part): "excluded".
# Never saves anything; the input is untouched.
import FreeCAD, Part, json, math

V = FreeCAD.Vector
SPAN_DEG = 200.0            # a concave cylinder wrapping more than this round its axis is a bore, not a fillet
TOL = 1e-6


def profile(path):
    """{flank_deg, apex, overhang_deg} from a printer's print profile (JSON: {"teardrop": {...}})"""
    t = json.load(open(path))["teardrop"]
    return dict(flank_deg=float(t["flank_deg"]), apex=float(t["apex"]), overhang_deg=float(t["overhang_deg"]))


def _canon(a):
    a = V(a); a.normalize()
    for c in (a.x, a.y, a.z):
        if abs(c) > TOL: return a if c > 0 else a * -1
    return a


def bores(sh):
    """[(foot, axis, r, [(t0, t1), ...])]: each bore's axis line (foot = its point nearest the origin), radius and the
    stretches of the axis its wall covers"""
    groups = {}
    for f in sh.Faces:
        s = f.Surface
        if not isinstance(s, Part.Cylinder): continue
        a = _canon(s.Axis); c = V(s.Center); foot = c - a * c.dot(a)
        u0, u1, v0, v1 = f.ParameterRange
        p = f.valueAt((u0 + u1) / 2, (v0 + v1) / 2); n = f.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
        d = p - foot - a * (p - foot).dot(a)
        if n.dot(d) >= 0: continue                               # convex: a boss or an outside round
        ts = [(q - foot).dot(a) for e in f.Edges for q in e.discretize(16)]
        k = (round(s.Radius, 3), round(a.x, 4), round(a.y, 4), round(a.z, 4), round(foot.x, 3), round(foot.y, 3), round(foot.z, 3))
        g = groups.setdefault(k, dict(foot=foot, axis=a, r=s.Radius, span=0.0, iv=[]))
        g["span"] += math.degrees(abs(u1 - u0)); g["iv"].append((min(ts), max(ts)))
    out = []
    for g in groups.values():
        if g["span"] < SPAN_DEG: continue
        iv = []
        for t0, t1 in sorted(g["iv"]):
            if iv and t0 <= iv[-1][1] + 1e-4: iv[-1] = (iv[-1][0], max(iv[-1][1], t1))
            else: iv.append((t0, t1))
        out.append((g["foot"], g["axis"], g["r"], iv))
    return out


def point(c, a, up, r, length, apex):
    """the point's prism: from c along a for length, toward `up` seen across a; its tip `apex` above the circle, its
    two flanks straight and tangent to the circle (for a designer cutting a bore and its point together: fuse it with
    the bore's cylinder)"""
    t = up - a * up.dot(a); t.normalize(); n = a.cross(t)
    d = r + apex                                                   # the tip, from the centre
    b = math.acos(r / d)                                           # the tangent points, b either side of `up`
    q = lambda u, v: c + n * u + t * v
    pts = [q(r * math.sin(b), r * math.cos(b)), q(0, d), q(-r * math.sin(b), r * math.cos(b)), q(0, 0)]
    return Part.Face(Part.makePolygon(pts + pts[:1])).extrude(a * length)


def _solid_at(sh, p, r=0.02):
    return Part.makeSphere(r, p).common(sh).Volume > 1e-9


def _run_out(sh, foot, a, t0, t1, up, r, apex):
    """the point's stretch of the axis: the bore's own, and `apex` further at each end that is open, so it also cuts
    through a face that leans out over the bore's end. A closed end, or the step to a narrower bore, stays"""
    t = up - a * up.dot(a); t.normalize()
    shut = lambda s, d: _solid_at(sh, foot + a * (s + d * 0.05) + t * (r * 0.95))
    return t0 - (0.0 if shut(t0, -1) else apex), t1 + (0.0 if shut(t1, 1) else apex)


def classify(sh, up, flank_deg, apex, overhang_deg, exclude=None, room=None):
    """[(report, cutter or None)] for every bore of sh, as teardrop() would treat it. room: a cone that would leave less than this many mm
    of plastic above it isn't made, and the report's action is "no room". Without it every roof gets its cone"""
    return [(rep, cut) for rep, cut, _ in _classify(sh, up, flank_deg, apex, overhang_deg, exclude, room)]


def exact(sh, up, flank_deg, apex, overhang_deg, exclude=None, room=None):
    """the cutters as numbers, not rounded, to draw them as sketches (treatment.py): [dict(kind "point": start,
    axis, r, length, apex | kind "cone": start, axis, r, r_in, height; centre: the bore's middle)]"""
    return [x for _, cut, x in _classify(sh, up, flank_deg, apex, overhang_deg, exclude, room) if cut is not None]


def _has_room(sh, e, ax, r, r_in, h, room):
    """is there plastic everywhere a cone over this roof would cut, and `room` more above it? The hole up the middle (r_in) doesn't count"""
    for up in (0.0, room):
        need = Part.makeCone(r, r_in, h, e + ax * up, ax)
        if r_in: need = need.cut(Part.makeCylinder(r_in + 1e-3, h + 2, e + ax * (up - 1), ax))
        if need.common(sh).Volume < 0.995 * need.Volume: return False
    # a tip has hardly any volume, so its height is measured: along the axis, or all round the hole up the middle
    side = ax.cross(FreeCAD.Vector(1, 0, 0) if abs(ax.x) < 0.9 else FreeCAD.Vector(0, 1, 0)); side.normalize(); H = h + room
    for k in range(8 if r_in else 1):
        p = e + (FreeCAD.Rotation(ax, 45 * k).multVec(side) * (r_in + 0.01) if r_in else FreeCAD.Vector())
        if sh.common(Part.makeLine(p, p + ax * H)).Length < H - 1e-3: return False
    return True


def _classify(sh, up, flank_deg, apex, overhang_deg, exclude=None, room=None):
    up = V(up); up.normalize()
    bs = bores(sh); res = []
    for foot, a, r, ivs in bs:
        for t0, t1 in ivs:
            c = abs(a.dot(up))
            ax = a if a.dot(up) >= 0 else a * -1                     # along the axis, upward
            mid = foot + a * ((t0 + t1) / 2)
            rep = dict(r=round(r, 3), axis=tuple(round(x, 4) for x in ax), centre=tuple(round(x, 3) for x in mid), length=round(t1 - t0, 3))
            cut = None; num = dict(kind="point", start=foot + a * t0, axis=a, r=r, length=t1 - t0, apex=apex, centre=mid)
            if c < TOL:
                rep["kind"] = "flat"; s0, s1 = _run_out(sh, foot, a, t0, t1, up, r, apex); num.update(start=foot + a * s0, length=s1 - s0); cut = point(foot + a * s0, a, up, r, s1 - s0, apex)
            elif c > 1 - TOL:
                e = foot + a * (t1 if a.dot(up) > 0 else t0)            # the bore's upper end
                # material just above it, near the rim (a counterbore's annulus) or on the axis (a blind roof)
                if _solid_at(sh, e + ax * 0.05 + _perp(ax) * (r * 0.9)) or _solid_at(sh, e + ax * 0.05):
                    rep["kind"] = "roof"
                    r_in = max([r2 for f2, a2, r2, iv2 in bs if r2 < r - 1e-3 and (f2 - foot).Length < 1e-3 and abs(abs(a2.dot(a)) - 1) < TOL
                                and any(abs((f2 + a2 * s).dot(ax) - e.dot(ax)) < 1e-3 for s0, s1 in iv2 for s in (s0, s1))] or [0.0])
                    rep["r_in"] = round(r_in, 3)
                    h = (r - r_in) * math.tan(math.radians(flank_deg))
                    cut = Part.makeCone(r, r_in, h, e, ax); num = dict(kind="cone", start=e, axis=ax, r=r, r_in=r_in, height=h, centre=mid)
                else:
                    rep["kind"] = "upright"
            else:
                rep["kind"] = "tilted"
                wall = 90.0 - math.degrees(math.acos(c))              # the upper wall's angle from horizontal
                if wall < overhang_deg:
                    s0, s1 = _run_out(sh, foot, a, t0, t1, up, r, apex); num.update(start=foot + a * s0, length=s1 - s0); cut = point(foot + a * s0, a, up, r, s1 - s0, apex)
            if exclude is not None and exclude(mid, ax, r):
                rep["action"] = "excluded"; cut = None
            elif room is not None and num["kind"] == "cone" and not _has_room(sh, e, ax, r, r_in, h, room):
                rep["action"] = "no room"; rep["roof"] = tuple(round(x, 3) for x in e); cut = None
            else:
                rep["action"] = {"flat": "teardrop", "tilted": "teardrop", "roof": "cone"}.get(rep["kind"]) if cut is not None else "none"
            res.append((rep, cut, num))
    return res


def _perp(a):
    p = a.cross(V(1, 0, 0)) if abs(a.x) < 0.9 else a.cross(V(0, 1, 0))
    p.normalize(); return p


def teardrop(sh, up, flank_deg, apex, overhang_deg, exclude=None, room=None):
    """(new shape, report): every bore that bridges gets its point (above); the rest listed"""
    res = classify(sh, up, flank_deg, apex, overhang_deg, exclude, room)
    new = sh
    for rep, cut in res:
        if cut is not None: new = new.cut(cut)
    if new is not sh: new = new.removeSplitter()
    return new, [rep for rep, _ in res]


def missing(sh, up, flank_deg, apex, overhang_deg, exclude=None, room=None):
    """the bores that need a point and have none: [report]. A flat or tilted bore is pointed when the spot apex/2 above
    its circle, toward up, is empty along its middle; a roof when the spot just above it is empty"""
    up = V(up); up.normalize(); out = []
    for rep, cut in classify(sh, up, flank_deg, apex, overhang_deg, exclude, room):
        if cut is None: continue
        c = V(*rep["centre"]); a = V(*rep["axis"])
        if rep["kind"] == "roof":
            rr = (rep["r"] + rep["r_in"]) / 2 if rep["r_in"] else 0.0
            e = c + a * (rep["length"] / 2)
            p = e + a * 0.05 + _perp(a) * rr
        else:
            t = up - a * up.dot(a); t.normalize()
            p = c + t * (rep["r"] + apex / 2)
        if _solid_at(sh, p): out.append(rep)
    return out


def flat_roofs(sh, up, flank_deg, apex, overhang_deg, room, exclude=None):
    """the roofs that stay flat because a cone has no room there: [report], its "roof" the middle of the flat"""
    return [rep for rep, _ in classify(sh, up, flank_deg, apex, overhang_deg, exclude, room) if rep["action"] == "no room"]
