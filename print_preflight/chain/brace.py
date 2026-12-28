"""Break-off fins that hold a tall thin wall, or a side that leans out, while it prints (PRINT-RULES.md 9). Each is a body of its own, held by small teeth.

    f = fin(part, at, out, profile)            # part: a solid as it stands on the bed. at: a point on the bed line of the side to hold. out: sideways, away from it
    check(part, [f, ...], profile)             # what is wrong with them, in words; [] = nothing
    together(part, [f, ...])                   # one shape for the slicer. Two files, or two objects, would be laid out apart

- The fin stays 1 mm from the part. A tooth is part of the fin's own outline and narrows towards the part, so it breaks at the part and leaves no stub there.
  A tab the slicer draws into the part, or against it as one line, breaks at the fin instead.
- Only a tooth's top layer comes near: 0.06 from the part's wall, two lines wide. Of the four kinds printed, it came off cleanest of those that held.
- A groove down the outer edge draws the slicer's seam there. A blob on a tooth can make it stick.
- The slicer must not close the gap: set OrcaSlicer's slice_closing_radius to 0.01. At its own 0.049 every tooth is welded to the part.
Never saves anything; the input is untouched. Test: test_brace_fc.py.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import math

import FreeCAD, Part

from . import layers, printnote as pn

V = FreeCAD.Vector; UP = V(0, 0, 1)
SHORT = 0.06               # mm a tooth stops short of the part, in its top layer
CLEAR = 0.35               # mm the layer under that one stays away
GAP = 1.0                  # mm from the fin to the part
HANG = 0.3                 # mm one layer may reach past the one below
TOP, SPREAD = 4.0, 0.3     # mm the fin is deep at its top; how much deeper at the bed, as a part of its height
BASE, PLATE = 8.0, 1.6     # the round base: its radius and height
NOTCH = (0.7, 0.5)         # the groove for the seam: wide, deep
WIDE, CLOSE = 8.0, 4.0     # mm between teeth, in the lower half and in the upper one. A bare wall sways more the higher it is
FLAT = 0.02                # mm a side may be uneven where a tooth meets it


def sizes(profile):
    """{fin, tip, layer} in mm: the fin is four lines thick and a tooth's tip two, in the printer's own line widths"""
    s = pn.sizes(profile); return dict(fin=s["WALL4"], tip=s["WALL2"], layer=s["LAYER"])


def places(height, layer):
    """the tops of a fin's teeth, from low to high, in whole layers"""
    out = [height]
    while out[-1] - (CLOSE if out[-1] - CLOSE >= height / 2 - 1e-6 else WIDE) >= 3: out.append(out[-1] - (CLOSE if out[-1] - CLOSE >= height / 2 - 1e-6 else WIDE))
    return sorted({round(round(z / layer) * layer, 6) for z in out})


class _Side:
    """how far the part reaches along `out`, layer by layer, where the fin will stand: read from upright cuts through the fin's middle and both its sides"""
    def __init__(self, part, at, out, w, h):
        self.out, self.h = out, h; self.across = UP.cross(out); b = part.BoundBox; self.at = V(at.x, at.y, b.ZMin); self.n = int(math.floor(b.ZLength / h + 1e-6)); self.cuts = []
        for x in (-w, 0, w):
            P = [[((p - self.at).dot(out), p.z - b.ZMin) for p in q.discretize(Deflection=0.005)] for q in part.slice(self.across, self.at.dot(self.across) + x)]; self.cuts.append([s for q in P for s in zip(q, q[1:])])

    def __call__(self, k):
        """[reach] at each of the three in layer k, None where there is no part"""
        z = (k + 0.5) * self.h; return [max((a[0] + (b[0] - a[0]) * (z - a[1]) / (b[1] - a[1]) for a, b in c if (a[1] <= z) != (b[1] <= z)), default=None) for c in self.cuts]

    def reach(self, k): return max((r for r in self(k) if r is not None), default=None) if 0 <= k < self.n else None


def _front(side, n):
    """[how far out the fin's front stands in each of n layers]: GAP from the part, and no layer reaching back over air by more than its height"""
    h, out = side.h, []; m = math.ceil(GAP / h) + 1; r = [side.reach(k) for k in range(n + m)]
    for k in range(n):
        near = [r[j] + math.sqrt(GAP ** 2 - d ** 2) for j in range(max(0, k - m), k + m + 1) for d in [max(0, abs(j - k) - 0.5) * h] if r[j] is not None and d < GAP]
        out.append(max(near + ([out[-1] - h] if out else []), default=None))
        if out[-1] is None: raise ValueError(f"there is no part beside this place at {(k + 0.5) * h:.1f} mm")
    return out


def _tooth(side, front, k, tip, w):
    """[(layer, how near the part it comes)] of a tooth whose top layer is k, from there down to where it has grown into the fin"""
    r = side(k)
    if None in r or max(r) - min(r) > FLAT: raise ValueError(f"the side isn't flat at {(k + 1) * side.h:.1f} mm, or doesn't face the fin squarely, so a tooth can't stop just short of it")
    out = [(k, max(r) + SHORT)]
    while True:
        j = out[-1][0] - 1; was = out[-1][1]; q = side.reach(j) if j >= 0 else None; y = None if j < 0 else max(was, q + CLEAR + side.h * (len(out) - 1)) if q is not None else was
        if y is None or min(y, front[j]) - was > HANG + 1e-6: raise ValueError(f"no room for a tooth at {(k + 1) * side.h:.1f} mm: the part or its foot is in the way below it")
        if y >= front[j] - 1e-6: return out
        out.append((j, y))


def fin(part, at, out, profile, tops=None, height=None):
    """a break-off fin with its teeth, beside `part`: see the top. height: of the fin (2 mm under the top of the side). tops: the teeth's flat tops (places()).
    ValueError, in words, where it can't work"""
    at, out = V(at), V(out)
    if out.Length < 1e-9 or abs(out.z) > 1e-6 * out.Length: raise ValueError("`out` must point sideways, along the bed")
    out.normalize(); s = sizes(profile); h, w = s["layer"], s["fin"] / 2; side = _Side(part, at, out, w, h); have = [k for k in range(side.n) if side.reach(k) is not None]
    if not have: raise ValueError("there is no part beside this place")
    n = round((height if height is not None else (max(have) + 1) * h - 2) / h)
    if n > max(have) + 1: raise ValueError(f"the fin is higher than the side it holds, {(max(have) + 1) * h:.1f} mm")
    if n * h < 6: raise ValueError("under 6 mm a side needs no fin")
    front = _front(side, n); ks = [round(z / h) - 1 for z in (tops if tops is not None else places(n * h, h))]
    if max(ks) >= n: raise ValueError(f"a tooth is higher than the fin, {n * h:.1f} mm")
    teeth = []
    for k in ks:
        try: teeth.append(_tooth(side, front, k, s["tip"], w))
        except ValueError:
            if tops is not None: raise                              # the places it chose itself may give way: a foot, a hole
    if not teeth: raise ValueError("no tooth finds a flat place on this side")
    o0 = V(side.at); P = lambda x, y, z: o0 + side.across * x + out * y + UP * z
    high = n * h; back1 = front[-1] + TOP; low = max(front[k] for k in range(min(n, round(PLATE / h)))); back0 = max(back1 + 1.5, front[0] + SPREAD * high); edge = lambda z: back0 + (back1 - back0) * z / high
    line = [(front[0], 0.0)] + [(y, (k + 0.5) * h) for k, y in enumerate(front)] + [(front[-1], high)]
    line = [q for i, q in enumerate(line) if i in (0, len(line) - 1) or abs((q[0] - line[i - 1][0]) * (line[i + 1][1] - q[1]) - (line[i + 1][0] - q[0]) * (q[1] - line[i - 1][1])) > 1e-6]
    ring = [P(-w, y, z) for y, z in line + [(back1, high), (back0, 0.0)]]; body = Part.Face(Part.makePolygon(ring + ring[:1])).extrude(side.across * 2 * w)
    plate = math.ceil(PLATE / h - 1e-6) * h; body = body.fuse(Part.makeCylinder(BASE, plate, P(0, max(back0 - 3, low + BASE), 0), UP))
    a, d = NOTCH[0] / 2, NOTCH[1]; cut = [Part.makePolygon([P(-a, edge(z) + 0.01, z), P(a, edge(z) + 0.01, z), P(0, edge(z) - d, z), P(-a, edge(z) + 0.01, z)]) for z in (plate, high + 1)]
    body = body.cut(Part.makeLoft(cut, True, True)); slabs = []
    for t in teeth:
        k0, y0 = t[0]; far = front[k0]; near = min(y0 + 0.34, far - 0.1); half = lambda y: s["tip"] / 2 + (w - s["tip"] / 2) * min(1, max(0, (y - near) / (far - near)))
        for k, y in t:
            ys = sorted({y, max(y, near), max(y, far), max(front[k], far) + 0.5}); q = [P(half(v), v, k * h) for v in ys] + [P(-half(v), v, k * h) for v in reversed(ys)]
            slabs.append(Part.Face(Part.makePolygon(q + q[:1])).extrude(UP * h))
    return body.multiFuse(slabs).removeSplitter()


def check(part, fins, profile):
    """[what is wrong], in words: fins that would weld to the part, hold nothing, or not stand. It measures layer by layer, as the slicer cuts them"""
    h = sizes(profile)["layer"]; bad = []; lo = part.BoundBox.ZMin; whole = layers.Sliced(part, UP, profile, 0.005)
    for i, f in enumerate(fins, 1):
        say = lambda t: bad.append(f"fin {i} {t}")
        if not f.isValid() or len(f.Solids) != 1: say("isn't one solid body"); continue
        if abs(f.BoundBox.ZMin - lo) > 1e-4: say("doesn't stand on the bed"); continue
        if any(f.distToShape(o)[0] < GAP / 2 for o in fins[:i - 1]): bad.append(f"fin {i} and another stand too near each other")
        mine = layers.Sliced(f, UP, profile, 0.005); near, into = {}, []
        for k in range(min(mine.count, whole.count)):
            a, b = mine.cut(k), whole.cut(k); d = 1e9 if a.is_empty or b.is_empty else a.distance(b)
            if d < CLEAR - 0.1: near[k] = d
            if d <= 0 and a.intersection(b).area > 1e-4: into.append(k)                   # by layers: beside a slope the solids may overlap inside a layer, and no line does
        top = lambda k: f"{(k + 1) * h:.1f} mm"; weld = [k for k, d in near.items() if d < SHORT - 0.02]; high = [k for k in near if k - 1 in near]
        if into: say(f"runs into the part at {top(into[0])}"); continue
        if weld: say(f"comes too near the part at {top(weld[0])}: {near[weld[0]]:.2f}, so it would weld to it")
        if high: say(f"has two layers near the part, one above the other, at {top(high[0])}: they won't break off clean")
        if not any(d < SHORT + 0.02 for d in near.values()): say("holds nothing: no tooth comes near enough to the part")
    return bad


def together(part, fins):
    """the part and its fins as one shape, to export as one file"""
    return Part.makeCompound([part, *fins])
