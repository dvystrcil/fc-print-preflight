"""Material under what hangs, so that a part needs no support (vt350#453): a slope from the overhang's front edge back down to the wall
beside it, at 60 degrees from horizontal and as wide as the whole feature it holds up. The owner, 2026-12-23: the full width also
reduces tool head moves. Generic: any part, any print direction.

    new, made, left = slope(shape, up, profile, exclude=lambda centre: ...)
    made  [dict(centre, at, points, length)]: each slope as an outline to draw and a length to pad it (solid(), treatment.py)
    left  [dict(at, area, far, why)]: what still hangs, how far it goes from `at`, and why it got no slope. partchain.py says it only where
          layers.py finds a line in air: a narrow step or a short bridge prints

- Hangs: a surface closer to horizontal than the profile's overhang_deg, more than a line out over what is under it. The top of a
  lying bore isn't one: teardrop.py gives it a point.
- No slope where it would do harm or can't work: over or in front of a hole, in a space closed all round (a screw head's recess),
  under a bridge held at both ends, all round a post, with no whole wall beside it. Each slope is tried on the part itself, and only
  kept if the part stays one valid solid and the place doesn't hang any more.
- It knows holes, not every space that must stay free: a person leaves a place out with an exception in the About Your Part file (rule "slope").
Never saves anything; the input is untouched. Test: test_slope_fc.py.
"""
import math

import FreeCAD, Part
import shapely, shapely.affinity, shapely.ops
from shapely.geometry import LineString, Point, Polygon, box

from . import layers, teardrop as td

V = FreeCAD.Vector
DEG = 60.0                 # from horizontal: clear of the 45 at which a slicer starts to add supports
LEAST, SPECK = 0.42, 0.5   # mm: less than a line out lies on something; mm2
INTO = 0.3                 # mm the outline goes into the wall, so that the two become one


class _No(Exception): """no slope here; the text says why"""


def solid(q):
    """a slope as a solid, from its numbers"""
    p = [V(x, y, 0) for x, y in q["points"]]; s = Part.Face(Part.makePolygon(p + p[:1])).extrude(V(0, 0, q["length"])); s.Placement = q["at"]; return s


def _hanging(S, s, deg):
    """[(faces, region)]: the surfaces that hang, those that touch as one place; the region is what they cover, seen from above. S stands as printed"""
    S.tessellate(0.02); lim = -math.cos(math.radians(deg)) - 1e-3; bore = layers._in_a_bore(S, s); at, root, tris = {}, [], []
    def top(i):
        while root[i] != i: i = root[i]
        return i
    for n, f in enumerate(S.Faces):
        ps, ts = f.tessellate(0.02); ids = []
        for p in ps:
            k = tuple(round(c, 3) for c in p)
            if k not in at: at[k] = len(root); root.append(at[k])
            ids.append(at[k])
        for t in ts:
            a, b, c = (ps[i] for i in t); m = (b - a).cross(c - a)
            if m.Length < 1e-9 or m.z / m.Length > lim or max(a.z, b.z, c.z) < s.h + 1e-6 or bore(tuple((a + b + c) / 3)): continue
            i, *more = (top(ids[j]) for j in t)
            for j in more: root[top(j)] = top(i)
            tris.append((ids[t[0]], n, Polygon([(p.x, p.y) for p in (a, b, c)])))
    got = {}
    for i, n, t in tris: g = got.setdefault(top(i), (set(), [])); g[0].add(n); g[1].append(t)
    return [([S.Faces[n] for n in sorted(ns)], shapely.union_all(ts, grid_size=1e-4)) for ns, ts in got.values()]


def _turned(S, d):
    """the turn about the print direction that puts d along X. A wall's own direction, when it is one, to the last digit"""
    near = [n for n in (V(f.Surface.Axis.x, f.Surface.Axis.y, 0) for f in S.Faces if isinstance(f.Surface, (Part.Plane, Part.Cylinder))) if n.Length > 1e-3]
    for n in near:
        n.normalize(); n = n if n.dot(d) > 0 else n * -1
        if n.dot(d) > math.cos(math.radians(3)): d = n; break
    return FreeCAD.Placement(V(), FreeCAD.Rotation(V(0, 0, 1), -math.degrees(math.atan2(d.y, d.x))))


def _far(sh, n):
    """the point of sh furthest along n"""
    b = sh.BoundBox; r = b.DiagonalLength + 10; return sh.distToShape(Part.makePlane(8 * r, 8 * r, b.Center + n * r - (lambda x: x[0] * 4 * r + x[1] * 4 * r)(_square(n)), n))[1][0][0]


def _square(n):
    """the X and Y that Part.makePlane gives a plane with this normal"""
    p = Part.makePlane(1, 1, V(), n); o = V(); vs = [v.Point for v in p.Vertexes if v.Point.distanceToPoint(o) > 1e-9]; e = [v for v in vs if abs(v.Length - 1) < 1e-6]; return e[0], e[1]


def _place(S, s, faces, H, wall_z, deg):
    """the outline for one place, in S's axes as printed: dict(centre, at, points, length); _No when it can't have one"""
    k0 = max(int(math.floor(wall_z / s.h + 0.5)) - 1, 0); below = s.cut(k0); c = H.representative_point() if not H.contains(H.centroid) else H.centroid
    for p in layers._polygons(below):
        if any(Polygon(r).buffer(0.05).contains(H) for r in p.interiors): raise _No("it is closed all round, like the recess of a screw's head")
    if below.is_empty or H.distance(below) > 0.1: raise _No("there is nothing beside it to build from")
    if any(Polygon(p.exterior).intersection(below).area > SPECK for p in layers._polygons(H.difference(below.buffer(0.01)))): raise _No("it hangs on more than one side")
    n = shapely.ops.nearest_points(c, below)[1]; d = V(c.x - n.x, c.y - n.y, 0)
    if d.Length < 0.05: raise _No("it hangs on more than one side")
    d.normalize(); turn = _turned(S, d); T = lambda sh: (lambda t: (setattr(t, "Placement", turn.multiply(t.Placement)), t)[1])(sh.copy())
    F = T(Part.Compound(faces)); b = F.optimalBoundingBox(False); y0, y1 = b.YMin, b.YMax; m = turn.toMatrix(); flat = lambda g: shapely.affinity.affine_transform(g, [m.A11, m.A12, m.A21, m.A22, 0, 0])
    H = flat(H); cut = lambda k: flat(s.cut(k)); base = flat(below); hx = H.bounds[2]
    end = H.intersection(box(hx - 0.5, y0 - 1, hx + 1, y1 + 1))
    if end.intersection(base.buffer(0.7)).area > end.area / 2: raise _No("it is held at both ends")
    tan = math.tan(math.radians(deg)); a = _far(F, V(tan, 0, -1).normalize()); line = lambda z: a.x - (a.z - z) / tan
    # the feature's two sides, where it is at its widest: the slope goes up to them
    side = [v.Point for v in F.Vertexes] + [_far(e, V(0, q, 0)) for e in F.Edges for q in (1, -1)]; side = [p for p in side if p.y > y1 - 0.01 or p.y < y0 + 0.01]
    front, back = max(side, key=lambda p: (round(p.x, 3), -p.z)), min(side, key=lambda p: (round(p.x, 3), -p.z)); ys = [y0 + 0.05 + (y1 - y0 - 0.1) * i / 6 for i in range(7)]
    def walls(k):
        """how far out the wall is in layer k, at places across the width; None: no wall there. In front of the slope doesn't count"""
        out = []; P = cut(k); x = line((k + 0.5) * s.h)
        for y in ys:
            l = LineString([(x - 1e4, y), (x, y)]).intersection(P); out.append(None if l.is_empty else l.bounds[2])
        return out, x
    k = max(int(math.floor(min(a.z, back.z) / s.h + 0.5)) - 1, 0); first = None
    while True:
        ws, x = walls(k)
        if None in ws: raise _No("the wall beside it has a hole there, or is narrower")
        first = min(ws) if first is None else first; met = all(w > x - 1e-6 for w in ws)
        if met or k == 0: break
        low = min(ws); k -= 1
    low = min(ws) if not met or k == k0 else low; zb = (k + 0.5) * s.h - INTO if met else 0.0
    if zb < INTO: zb = 0.0
    up_ = (front.z - back.z) / (front.x - back.x) if front.x - back.x > 0.05 else 0.0; x = first - INTO
    pts = [(a.x, a.z), (line(zb), zb), (low - INTO, zb), (x, back.z + (x - back.x) * up_), (front.x, front.z)]; o = pts[0]; out = []
    for p in ((p[0] - o[0], p[1] - o[1]) for p in pts):
        if all(math.dist(p, q) > 0.01 for q in out): out.append(p)
    at = turn.inverse().multiply(FreeCAD.Placement(V(a.x, y1, a.z), FreeCAD.Rotation(V(1, 0, 0), V(0, 0, 1), V(0, -1, 0), "ZXY")))
    return dict(centre=at.multVec(V(0, 0, (y1 - y0) / 2)), at=at, points=out, length=y1 - y0, steep=front.z - a.z >= a.x - front.x - 0.01), turn, first


def _try(S, q, turn, wall, F, H, profile, deg):
    """S with the slope on it; _No when that does harm, or doesn't help"""
    P = solid(q); new = S.fuse(P); new = new.removeSplitter(); more = P.cut(S)
    if not new.isValid() or len(new.Solids) != 1 or more.Volume < 1.0: raise _No("FreeCAD can't join a slope to it")
    for foot, a, r, ivs in td.bores(S):
        for t0, t1 in ivs:
            if Part.makeCylinder(r, t1 - t0 + 4 * r, foot + a * (t0 - 2 * r), a).common(more).Volume > 0.01: raise _No("a slope would close a hole")
    shade = lambda sh: shapely.union_all([Polygon([(ps[i].x, ps[i].y) for i in t]) for f in sh.Faces for ps, ts in [f.tessellate(0.02)] for t in ts], grid_size=1e-4)
    over = shade(more).difference(shade(F).buffer(0.1)); m = turn.toMatrix(); over = shapely.affinity.affine_transform(over, [m.A11, m.A12, m.A21, m.A22, 0, 0])
    if not q["steep"] and over.intersection(box(wall, -1e5, 1e5, 1e5)).area > SPECK: raise _No("its front isn't straight, and a slope would stick out")
    if len(more.Solids) > 1: raise _No("the wall beside it isn't flat")
    new = new.Solids[0]; s = layers.Sliced(new, (0, 0, 1), profile)
    if any(h.intersection(H).area > SPECK and _out(new, s, fs, h) for fs, h in _hanging(new, s, float(profile["teardrop"]["overhang_deg"]))): raise _No("it would still hang with a slope")
    return new


def _out(S, s, faces, H):
    """does it reach further out than a line over what is under it? -> the height it starts at, or None"""
    z = max(min(f.optimalBoundingBox(False).ZMin for f in faces), 0.0)
    k = max(int(math.floor(z / s.h + 0.5)) - 1, 0); return z if H.difference(s.cut(k).buffer(LEAST)).area > SPECK else None


def slope(sh, up, profile, exclude=lambda centre: False):
    """(the part with its slopes, made, left): see the top"""
    up = V(up); up.normalize(); deg = float(profile.get("slope", {}).get("deg", DEG)); stand = FreeCAD.Placement(V(), FreeCAD.Rotation(up, V(0, 0, 1))); S = sh.copy(); S.Placement = stand.multiply(S.Placement)
    z = S.optimalBoundingBox(False).ZMin; stand = FreeCAD.Placement(V(0, 0, -z), stand.Rotation); S.Placement = FreeCAD.Placement(V(0, 0, -z), FreeCAD.Rotation()).multiply(S.Placement); back = stand.inverse(); s = layers.Sliced(S, (0, 0, 1), profile); made, left = [], []
    for faces, H in sorted(_hanging(S, s, float(profile["teardrop"]["overhang_deg"])), key=lambda g: tuple(round(x, 2) for x in g[1].bounds)):
        if H.area < SPECK: continue
        z = _out(S, s, faces, H)
        if z is None: continue
        try:
            q, turn, wall = _place(S, s, faces, H, z, deg); centre = back.multVec(q["centre"])
            if exclude(centre): continue
            S = _try(S, q, turn, wall, Part.Compound(faces), H, profile, deg); s = layers.Sliced(S, (0, 0, 1), profile); made.append(dict(q, centre=centre, at=back.multiply(q["at"])))
        except _No as e:
            c = H.representative_point(); at = back.multVec(V(c.x, c.y, z))
            if not exclude(at): left.append(dict(at=[round(x, 2) for x in at], area=round(H.area, 1), far=round(float(shapely.hausdorff_distance(H, c)), 1), why=str(e)))
    if not made: return sh, made, left
    S = S.copy(); S.Placement = back.multiply(S.Placement); return S, made, left
