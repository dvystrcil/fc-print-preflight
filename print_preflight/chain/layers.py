# SPDX-License-Identifier: GPL-3.0-or-later
"""How a part will be laid down, worked out from the part itself: its layers, the wall lines in each, and what hangs in air.
No slicer. It follows what a slicer with classic walls does (Orca, PrusaSlicer); slice-check.py measures the real G-code.

  from print_preflight.chain import layers
  layers.check(shape, up, profile)          # [{"rule", "text", "at"}], for the print chain and its workbench:
        wall    a wall that isn't a whole number of lines: a thin strip of filler goes in. With the widths that are whole
        layer   a flat face that isn't on a whole layer: it prints higher or lower than drawn
        air     a strand of wall with nothing under it, longer than profile["air"]["max_strand"] (PRINT-RULES.md 9); not in a lying bore (rule 4)
  s = layers.Sliced(shape, up, profile)     # s.count layers
  s.paths(k)                                # layer k's lines, to draw: [(kind, [(x, y, z), ...])], kind: wall, filler, air
  s.air(k), s.lay(k), s.cut(k)              # the same as shapely shapes, in the printed frame
  layers.sizes(profile)                     # {"LAYER": 0.2, "WALL2": 0.8, "WALL4": 1.61, ...} (printnote.py, plain python)

Places and paths are in the shape's own axes; up is the print direction there. It needs numpy and shapely, which FreeCAD brings;
only a FreeCAD shape needs FreeCAD: Sliced((points, triangles), up, profile) takes a mesh in plain python.
What it doesn't know: bridges inside the part, seams, speeds, and how far a strand really sags. The first layer is taken to be as
high as the others. Test: test_layers_fc.py. ../parts/layers-vs-gcode.py compares it with a real slice.
"""
import math
import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import linemerge
from . import printnote as pn

NEAR = 0.3                 # mm: a line this near a line of the layer under it lies on it (as slice-check.py's air_spans)
FLAT = 0.02                # mm: a face this near a whole layer is on it
MITRE = dict(join_style="mitre", mitre_limit=2.0)


sizes = pn.sizes


def _polygons(P):
    return [g for g in getattr(P, "geoms", [P]) if g.geom_type == "Polygon" and not g.is_empty]


def _lines(G):
    if G.is_empty: return []
    if G.geom_type != "LineString":
        ls = [g for g in getattr(G, "geoms", [G]) if g.geom_type in ("LineString", "LinearRing")]
        if not ls: return []
        G = linemerge(ls) if len(ls) > 1 else ls[0]
    return [g for g in getattr(G, "geoms", [G]) if g.length > 1e-6]


def _rings(P):
    return [LineString(r.coords) for g in _polygons(P) for r in (g.exterior, *g.interiors)]


class Sliced:
    def __init__(self, shape, up, profile, deflection=0.02):
        w = profile["wall"]; self.h = h = float(profile["layer_height"]); self.o, self.i = float(w["line_outer"]), float(w["line_inner"]); self.loops = int(w.get("loops", 3))
        lap = h * (1 - math.pi / 4); self.so, self.si = self.o - lap, self.i - lap                  # neighbours are laid this far apart
        u = np.array([float(c) for c in up]); u /= np.linalg.norm(u); x = np.cross(u, np.eye(3)[np.argmin(abs(u))]); x /= np.linalg.norm(x)
        self.R = np.eye(3) if u[2] > 1 - 1e-9 else np.array([x, np.cross(u, x), u])               # the shape's axes -> the printed ones
        pts, tri = shape if isinstance(shape, tuple) else shape.tessellate(deflection)
        p = np.array([tuple(q) for q in pts], float) @ self.R.T; self.z0 = p[:, 2].min(); p[:, 2] -= self.z0
        _, first, same = np.unique(np.round(p, 5), axis=0, return_index=True, return_inverse=True); self.p, self.t = p[first], same.ravel()[np.array(tri)]
        self.top = float(self.p[:, 2].max()); self.count = max(1, int(math.floor(self.top / h + 0.5 - 1e-6))); self._cut, self._done = {}, {}

    def back(self, x, y, z):
        """from the printed layers to the shape's own axes"""
        return tuple(round(float(c), 3) for c in np.array([x, y, z + self.z0]) @ self.R)

    def up_of(self, v):
        """how far along the print direction a point or a normal of the shape is"""
        return float(self.R[2] @ np.array(tuple(v)))

    def cut(self, k):
        """the outline of layer k (0 is on the bed), cut at its middle as a slicer does"""
        if k < 0 or k >= self.count: return Polygon()
        if k in self._cut: return self._cut[k]
        z = (k + 0.5) * self.h + 1.3e-5; Z = self.p[self.t][:, :, 2]; T = self.t[(Z.min(1) < z) & (Z.max(1) > z)]; nxt = {}
        at = {}
        def cross(a, b):
            e = (min(a, b), max(a, b))
            if e not in at: p, q = self.p[e[0]], self.p[e[1]]; at[e] = tuple(p[:2] + (q[:2] - p[:2]) * (z - p[2]) / (q[2] - p[2]))
            return e
        for a, b, c in T.tolist():
            up = [self.p[v, 2] > z for v in (a, b, c)]; e = [cross(u, v) for u, v, s, t in ((a, b, up[0], up[1]), (b, c, up[1], up[2]), (c, a, up[2], up[0])) if s != t]
            for m, n in (e, e[::-1]): nxt.setdefault(m, []).append(n)
        rings, seen = [], set()
        for s in nxt:
            if s in seen: continue
            r, e = [], s
            while e is not None and e not in seen: seen.add(e); r.append(at[e]); e = next((n for n in nxt[e] if n not in seen), None)
            if len(r) > 2: rings.append(Polygon(r))
        P = Polygon()
        for r in sorted(rings, key=lambda r: -r.area): P = P.symmetric_difference(r if r.is_valid else r.buffer(0))
        self._cut[k] = P = shapely.simplify(P, 0.004); return P

    def lay(self, k):
        """(the walls' centre lines, the strips between walls no line fits in: [(polygon, width)]) of layer k"""
        P = self.cut(k); key = P.wkb
        if key in self._done: return self._done[key]
        walls, gaps, last = [], [], P
        for n in range(self.loops):
            d, s = (self.o / 2, self.so) if n == 0 else ((self.so + self.si) / 2 if n == 1 else self.si, self.si); m = 0.6 * s / 2     # a slicer squeezes a line by 40 % at most
            R = last.buffer(-(d + m), **MITRE).buffer(m, **MITRE)
            if n: gaps += _polygons(last.buffer(-d / 2, **MITRE).difference(R.buffer(d / 2 + 0.01, **MITRE)))
            if R.is_empty: last = R; break
            walls += _rings(R); last = R
        if not last.is_empty:
            I = last.buffer(-self.si / 2, **MITRE); gaps += _polygons(I.difference(I.buffer(-self.si * 0.45, **MITRE).buffer(self.si * 0.46, **MITRE)))
        out = []
        for g in gaps:
            for q in _polygons(g.buffer(-0.04, **MITRE).buffer(0.04, **MITRE)):
                wide = 2 * q.area / q.length
                if q.length / 2 > 1.0: out.append((q, wide * (1 + wide / max(q.length / 2, 1e-9))))
        self._done[key] = walls, out; return walls, out

    def held(self, k):
        """where a line of layer k has something under it: the layer below, or one empty layer down (a break-off support)"""
        return shapely.union(self.cut(k - 1), self.cut(k - 2)).buffer(NEAR - self.o / 2)

    def air(self, k):
        """the strands of layer k's walls with nothing under them, longest first"""
        if k == 0 or self.cut(k).difference(self.held(k)).is_empty: return []
        held = self.held(k); return sorted((s for w in self.lay(k)[0] for s in _lines(w.difference(held))), key=lambda s: -s.length)

    def paths(self, k):
        z = (k + 0.5) * self.h; put = lambda kind, l: (kind, [self.back(x, y, z) for x, y in l.coords]); walls, gaps = self.lay(k); hang = self.air(k)
        on = [s for w in walls for s in _lines(w.intersection(self.held(k)))] if hang else walls
        return [put("wall", l) for l in on] + [put("filler", r) for g, _ in gaps for r in _rings(g)] + [put("air", l) for l in hang]


def _groups(rows, near):
    """rows (k, x, y, size, ...) of the same place on neighbouring layers, as lists"""
    out = []
    for r in rows:
        g = next((g for g in out if 0 <= r[0] - g[-1][0] <= 2 and math.hypot(r[1] - g[-1][1], r[2] - g[-1][2]) <= near), None)
        g.append(r) if g else out.append([r])
    return out


def _f(rule, text, at): return dict(rule=rule, text=text, at=list(at))


def filler(s, least=2.0):
    """walls that leave a strip no line fits in, at least `least` mm long, on 3 layers or more"""
    whole = [pn.lines_width(n, s.o, s.i, s.h) for n in (2, 3, 4, 6)]; rows, seen = [], {}
    for k in range(s.count):
        P = s.cut(k); key = P.wkb
        if key not in seen:
            seen[key] = []
            for g, wide in s.lay(k)[1]:
                c = g.representative_point(); t = 2 * c.distance(P.boundary) if not P.is_empty else 0
                n = 2 * round((t - wide) / 2 / s.si); w = pn.lines_width(max(n, 2), s.o, s.i, s.h) + wide
                if g.length / 2 - wide >= least and wide > 0.08 and abs(wide - s.si) > 0.05 and w < whole[-1] + s.si:      # one more whole line fits: not filler
                    seen[key].append((c.x, c.y, w, wide, max(n, 2)))
        rows += [(k, *r) for r in seen[key]]
    out = []
    for g in _groups(rows, 1.5):
        if len(g) < 3: continue
        k, x, y, w, wide, n = g[len(g) // 2]; fit = [v for v in whole if abs(v - w) < 0.75] or whole[-1:]
        out.append(_f("wall", f"about {w:.2f} thick: {n} lines and {wide:.2f} of filler. Whole lines are {' or '.join(f'{v:.2f}' for v in fit)}", s.back(x, y, (k + 0.5) * s.h)))
    return out


def heights(shape, s, least=2.0):
    """flat faces that aren't on a whole layer, one finding a height"""
    got = {}
    for f in shape.Faces:
        if f.Surface.TypeId != "Part::GeomPlane" or f.Area < least: continue
        if abs(s.up_of(f.normalAt(*[(a + b) / 2 for a, b in zip(f.ParameterRange[::2], f.ParameterRange[1::2])]))) < 0.9999: continue
        z = s.up_of(f.CenterOfMass) - s.z0; off = z / s.h - round(z / s.h)
        if abs(off) * s.h > FLAT: got.setdefault(round(z, 2), []).append(f)
    out = []
    for z, fs in sorted(got.items()):
        f = max(fs, key=lambda f: f.Area); lo = math.floor(z / s.h) * s.h; at = f.CenterOfMass
        if not f.isInside(at, 1e-3, True): at = min((v.Point for v in f.Vertexes), key=lambda p: p.distanceToPoint(at))
        got_ = math.floor(z / s.h + 0.5 - 1e-6) * s.h
        out.append(_f("layer", f"a flat face {z:.2f} above the bed prints at {got_:.2f}. If its height matters, draw it on a whole layer: {lo:.2f} or {lo + s.h:.2f}", [round(c, 3) for c in at]))
    return out


def _in_a_bore(shape, s):
    """whether a place is on the wall of a bore lying in print: teardrop.py's shallow point is the answer there, not a build-up"""
    from . import teardrop as td
    lying = [(foot, a, r, ivs) for foot, a, r, ivs in td.bores(shape) if abs(s.up_of(a)) < 0.9]
    def on(at):
        for foot, a, r, ivs in lying:
            d = [p - q for p, q in zip(at, tuple(foot))]; t = sum(p * q for p, q in zip(d, tuple(a)))
            if math.sqrt(max(0.0, sum(p * p for p in d) - t * t)) < r * 1.05 + s.o * s.loops and any(lo - 0.5 <= t <= hi + 0.5 for lo, hi in ivs): return True
        return False
    return on


def hanging(s, most, skip=lambda at: False):
    rows = []
    for k in range(1, s.count):
        a = s.air(k)
        for l in a:
            if l.length <= most: break                            # longest first
            m = l.interpolate(0.5, normalized=True)
            if not skip(s.back(m.x, m.y, (k + 0.5) * s.h)): rows.append((k, m.x, m.y, l.length))
    out = []
    for g in _groups(rows, 4.0):
        k, x, y, n = max(g, key=lambda r: r[3]); also = f", and on {len(g) - 1} more layers here" if len(g) > 1 else ""
        out.append(_f("air", f"{n:.1f} mm of wall hangs in air {k * s.h:.1f} above the bed{also}: build the part up to it", s.back(x, y, (k + 0.5) * s.h)))
    return out


def paths(shape, up, profile, layer):
    """one layer's lines. Moving through the layers, keep a Sliced: it remembers what it has cut"""
    return Sliced(shape, up, profile).paths(layer)


def check(shape, up, profile):
    s = Sliced(shape, up, profile); return filler(s) + heights(shape, s) + hanging(s, float(profile.get("air", {}).get("max_strand", 5.0)), _in_a_bore(shape, s))
