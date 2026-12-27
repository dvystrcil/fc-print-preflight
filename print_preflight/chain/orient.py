# orient: which way up to print a part, as a suggestion. Plain python3, no FreeCAD: the part is a list of triangles
# (three points each, seen from outside counter-clockwise), in the part file's own axes.
#
# It follows PRINT-RULES.md rule 1: no load across the layers first, then the fewest overhangs. It can't guess a load.
# Until the loads are given it judges the shape alone: a print splits where one layer holds the next by the least
# plastic, so it leaves out the directions whose SMALLEST LAYER is under half of the best one's.
# A person decides: a visible face, a fit or a seam can be a good reason to choose another direction.
import math

from . import printnote as pn

SLICES = 24               # heights at which a layer is measured
END = 0.04                # the first and last bit of the height: a rounded or chamfered end isn't a weak place
HALF = 0.5
SLENDER = 10               # taller than this many times its foot's short side: it wobbles, so it doesn't count as standing


def _dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def _sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def _cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _flux(tri, up):
    """the triangle's area as seen along up, positive when it faces up"""
    return 0.5 * _dot(_cross(_sub(tri[1], tri[0]), _sub(tri[2], tri[0])), up)


def _section(T, h):
    """the layer's area at height h. T: (heights, flux). In a closed solid, what faces up above h less what faces down is the cut"""
    a = 0.0
    for (p, q, r), f in T:
        n = (p > h) + (q > h) + (r > h)
        if n == 3: a += f
        elif n:
            lone = n == 1; x, y, z = (p, q, r)
            if (x > h) == lone and (y > h) != lone and (z > h) != lone: pass
            elif (y > h) == lone and (x > h) != lone and (z > h) != lone: x, y, z = y, z, x
            else: x, y, z = z, x, y
            part = (x - h) / (x - y) * (x - h) / (x - z); a += f * (part if lone else 1 - part)
    return a


def _heights(tris, up): return [((_dot(t[0], up), _dot(t[1], up), _dot(t[2], up)), _flux(t, up)) for t in tris]


def triangles(shape, most=12000):
    """a FreeCAD shape as triangles, coarser for a complex part: a suggestion mustn't take long. (The one function here that needs FreeCAD.)"""
    tol = max(0.1, shape.BoundBox.DiagonalLength / 1000); s = shape.copy(True, False)
    for i in range(4):
        pts, tris = s.tessellate(tol, True)
        if len(tris) <= most: break
        tol *= 3
    P = [tuple(p) for p in pts]; return [(P[a], P[b], P[c]) for a, b, c in tris]


def section(tris, up, h):
    u = pn._vec(up); return _section(_heights(tris, u), h)


def outline(tris, up, h):
    """the layer at height h as line pieces, to draw it"""
    u = pn._vec(up); out = []
    for t in tris:
        d = [_dot(p, u) - h for p in t]; cut = []
        for i in range(3):
            a, b = d[i], d[(i + 1) % 3]
            if (a > 0) != (b > 0): k = a / (a - b); p, q = t[i], t[(i + 1) % 3]; cut.append(tuple(p[j] + k * (q[j] - p[j]) for j in range(3)))
        if len(cut) == 2: out.append(tuple(cut))
    return out


def _hull(P):
    P = sorted(set(P))
    if len(P) < 3: return P
    def half(Q):
        h = []
        for p in Q:
            while len(h) > 1 and (h[-1][0] - h[-2][0]) * (p[1] - h[-2][1]) - (h[-1][1] - h[-2][1]) * (p[0] - h[-2][0]) <= 0: h.pop()
            h.append(p)
        return h[:-1]
    return half(P) + half(P[::-1])


def _side(u):
    """two directions that lie in the bed"""
    a = _cross(u, (1, 0, 0) if abs(u[0]) < 0.9 else (0, 1, 0)); a = pn._vec(a); return a, _cross(u, a)


def _boxed(H):
    """the smallest rectangle round a hull: (along one of its edges, across it, how many degrees that edge leans)"""
    best = None
    for (x0, y0), (x1, y1) in zip(H, H[1:] + H[:1]):
        L = math.hypot(x1 - x0, y1 - y0)
        if L < 1e-9: continue
        c, s = (x1 - x0) / L, (y1 - y0) / L; A = [x * c + y * s for x, y in H]; B = [y * c - x * s for x, y in H]
        r = (max(A) - min(A), max(B) - min(B), math.degrees(math.atan2(s, c)))
        if best is None or r[0] * r[1] < best[0] * best[1]: best = r
    return best or (0.0, 0.0, 0.0)


def lie(points, bed):
    """how a part lies on the bed, from its (x, y) points: (degrees counter-clockwise, their cos, their sin, low x, high x, low y, high y), or None when it
    fits no way. Straight when that fits; else turned the way that leaves the most room. The one answer for the 3MF, the check and the drawn bed.
    It is the outline that counts: a part can fit from corner to corner where the box round it doesn't"""
    H = _hull(points)
    def way(deg):
        c, s = (round(f(math.radians(deg)), 9) for f in (math.cos, math.sin)); A, B = [c * x - s * y for x, y in H], [s * x + c * y for x, y in H]
        return deg, c, s, min(A), max(A), min(B), max(B)
    full = lambda w: max((w[4] - w[3]) / bed[0], (w[6] - w[5]) / bed[1]); fits = lambda w: w[4] - w[3] <= bed[0] + 1e-3 and w[6] - w[5] <= bed[1] + 1e-3
    if fits(way(0)): return way(0)
    best = min(map(way, range(1, 180)), key=full)
    if fits(best): return best
    w, h, lean = _boxed(H); t = pn.bed_turn(w - 1e-3, h - 1e-3, bed)      # by a hair, between two whole degrees: what the smallest box round it needs
    if t is None: return None
    best = way((t - lean) % 180); return best if fits(best) else None


def crossing(loads, up):
    """how many of the loads pull the layers apart"""
    return sum(1 for d in map(pn._vec, loads) if d and math.degrees(math.acos(min(1.0, abs(_dot(d, up))))) < pn.ACROSS_DEG)


def measure(tris, up, loads=(), overhang_deg=45.0, bed=None, high=None):
    """one direction: weakest (the smallest layer, mm2), overhang and contact (mm2), height, across (loads that pull the layers apart), stands, fits, low (not higher than the printer prints; True when that isn't known)"""
    u = pn._vec(up); T = _heights(tris, u); lo = min(min(h) for h, _ in T); hi = max(max(h) for h, _ in T); tall = hi - lo
    weakest = min(_section(T, lo + tall * (END + (1 - 2 * END) * (i + 0.5) / SLICES)) for i in range(SLICES))
    contact = overhang = 0.0; foot = []; a, b = _side(u); flat = math.sin(math.radians(overhang_deg)); vol = 0.0; mid = [0.0] * 3
    for t, (h, f) in zip(tris, T):
        v = _dot(t[0], _cross(t[1], t[2])) / 6; vol += v
        for j in range(3): mid[j] += v * (t[0][j] + t[1][j] + t[2][j]) / 4
        if f >= 0: continue
        n = _cross(_sub(t[1], t[0]), _sub(t[2], t[0])); area = 0.5 * math.sqrt(_dot(n, n))
        if max(h) - lo < 0.02: contact -= f; foot += [(_dot(p, a), _dot(p, b)) for p in t]
        elif -f > (flat + 1e-6) * area: overhang += area
    H = _hull([(round(x, 6), round(y, 6)) for x, y in foot]); c = [m / vol for m in mid] if vol else mid; x, y = _dot(c, a), _dot(c, b)
    stands = len(H) > 2 and all((q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0]) >= 0 for p, q in zip(H, H[1:] + H[:1])) and tall <= SLENDER * min(_boxed(H)[:2])
    low = not high or tall <= high + 0.01
    return dict(up=tuple(u), weakest=weakest, overhang=overhang, contact=contact, height=tall, across=crossing(loads, u), stands=stands, low=low,
                fits=low and (not bed or lie([(round(_dot(p, a), 4), round(_dot(p, b), 4)) for t in tris for p in t], bed) is not None))


def candidates(tris, most=12):
    """the directions that put a flat face on the bed, the biggest faces first; only faces at the very outside can touch it"""
    by = {}
    for t in tris:
        n = _cross(_sub(t[1], t[0]), _sub(t[2], t[0])); L = math.sqrt(_dot(n, n))
        if L < 1e-9: continue
        u = tuple(round(-c / L, 9) + 0.0 for c in n); k = tuple(round(c, 3) + 0.0 for c in u); e = by.setdefault(k, [u, {}]); h = round(_dot(t[0], u), 2); e[1][h] = e[1].get(h, 0.0) + L / 2
    P = {p for t in tris for p in t}; out = []
    for u, faces in sorted(by.values(), key=lambda e: -max(e[1].values()))[:60]:
        lo = min(_dot(p, u) for p in P); a = sum(A for h, A in faces.items() if h - lo < 0.02)
        if a > 1.0: out.append((a, u))
    return [u for a, u in sorted(out, key=lambda e: -e[0])[:most]]


def order(found):
    """best first: fits the bed and stands, no load across the layers, not weak, then the fewest overhangs, then the biggest face down"""
    best = max((o["weakest"] for o in found if o["stands"] and o["fits"]), default=0.0)
    return sorted(found, key=lambda o: (not (o["fits"] and o["stands"]), o["across"], o["weakest"] < HALF * best, round(o["overhang"], 0), -round(o["contact"], 0), o["height"]))


def rank(tris, loads=(), overhang_deg=45.0, bed=None, high=None):
    """[measure(...)] for every direction that puts a flat face on the bed, best first"""
    return order([measure(tris, u, loads, overhang_deg, bed, high) for u in candidates(tris)])


def side(up):
    """the side that lies on the bed, by the names on FreeCAD's view cube; None for a slanted one"""
    return next((name for v, name in (((0, 0, 1), "bottom"), ((0, 0, -1), "top"), ((0, 1, 0), "front"), ((0, -1, 0), "rear"), ((1, 0, 0), "left side"), ((-1, 0, 0), "right side")) if _dot(up, v) > 0.999), None)


def too_big(found, m, high=None):
    """for a direction that doesn't fit: what would, in words; "" when it fits. found: rank()'s. Only flat sides were tried, and without
    `high` (the print height) nothing knows whether it is too high, so the words say no more than that"""
    if m["fits"]: return ""
    ok = [o for o in found if o["fits"] and _dot(o["up"], m["up"]) < 0.9999]; best = next((o for o in ok if o["stands"]), ok[0] if ok else None)
    if not best: return f"This part is too big for your {'printer' if high else 'bed'} on every flat side that was tried. Make it smaller, or cut it into pieces."
    s = side(best["up"]); on = f"the {s}" if s else "the slanted side (up is " + ", ".join(f"{c:.2f}" for c in best["up"]) + ")"
    head = "Too big for your bed this way up. " if m["low"] else "Too high for your printer this way up. "; then = "" if high else f" It is {best['height']:.0f} mm high then."
    if not best["stands"]: return head + f"It fits only with {on} on the bed, and may tip over there.{then} Printing it in pieces is safer."
    return head + (f"It fits with {on} on the bed." if high else f"The bed has room for it with {on} down.{then}")


def why(o, loads):
    """the reason in one sentence, from what was measured"""
    a = "no load pulls the layers apart" if loads and not o["across"] else f"{o['across']} of the loads pulls the layers apart" if loads else "judged by its shape, before any loads were given"
    return f"{a}; the smallest layer is {o['weakest']:.0f} mm2; {o['overhang']:.0f} mm2 of overhang"
