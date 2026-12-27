# printcheck: the shared print check. One finished part (as printed: teardrops and chamfers on it) against its About Your Part file
# and the printer's profile. By hand, no AI: printcheck.sh <part.step>. The rules in words: PRINT-RULES.md.
# Generic: every size comes from the printer's data (the VT350's: cad/data/print-profile.json).
#
#   from print_preflight.chain import printcheck as pk
#   r = pk.check(shape, note, profile)      # {"fails": [...], "warns": [...]}, each {rule, text, at, ...}; [] fails = pass
#
# Fails:
#   note    the About Your Part file is incomplete, or a load pulls the layers apart and nothing says why that holds (printnote.py)
#   bed     an outside edge of the first-layer face is sharp, rounded, or chamfered less than the profile's first_layer
#   bore    a bore whose top bridges has no point, or has a steep one (over the profile's apex: a hand-drawn 45-55 deg point)
#   wall    a wall narrower than the profile's min_lines, or a floor or roof thinner than its min_floor_layers
# Warns:
#   bed     a first-layer edge with no room for the chamfer (printchamfer skips those): look at each, elephant's foot
#           may matter there
#   pad     a place for a stick-on pad that the About Your Part file asks for and the part hasn't got, or pads it would tip over (pads.py)
#   corner  a sharp inside corner standing up from the bed: a crack starts there. Round it, or relieve it with a small
#           cylinder, if the walls stay thick enough
# What it can't judge: whether the loads and fits in the note are true, or are all of them. A person reads those.
# It measures walls straight in from the surface to a face looking the other way, so a wedge's thin edge isn't reported.
# Never saves anything; the input is untouched.
import FreeCAD, Part, json, math
import numpy as np
from . import pads as pd, printchamfer as pc, printnote as pn, teardrop as td

V = FreeCAD.Vector
SAMPLE = 0.8               # mm between the spots where the wall is measured
SPOT = 3.0                 # mm: thin spots closer than this are one finding


def _r(p): return tuple(round(float(c), 2) for c in p)


def _along(e):
    """points along an edge; its ends when OCC can't divide it (an edge with no length, at a cone's tip or a round's end)"""
    try: return e.discretize(9)
    except Exception: return [v.Point for v in e.Vertexes]


def bed(sh, up, size):
    """[(problem, midpoint, room)] for the outside edges of the first-layer face; room: False when printchamfer's own rule
    leaves the edge sharp, because a face beside it is too narrow (or the edge too short) for the profile's one size"""
    lo = min(v.Point.dot(up) for v in sh.Vertexes); out = []
    faces = [f for f in sh.Faces if pc._planar_facing(f, up, -1) and abs(f.CenterOfMass.dot(up) - lo) < pc.PLANE_TOL]
    if not faces: return [("no flat face on the bed", _r(sh.CenterOfMass), True)]
    for f in faces:
        for e in f.Edges:
            inf = pc._edge_info(sh, e); at = _r(pc._midv(e))
            if inf is None:                                       # the faces run on into each other: a round
                fs = [g for g in sh.ancestorsOfType(e, Part.Face) if not g.isSame(f)]
                if fs and not isinstance(fs[0].Surface, Part.Plane) and not pc.is_bore(fs[0]): out.append(("rounded, not chamfered", at, True))
                continue
            f1, f2, _, _, convex, ang = inf
            if not convex or pc.is_bore(f1) or pc.is_bore(f2): continue
            if ang > pc.BLUNT_DEG: out.append(("sharp", at, min(pc.NARROW_FRAC * min(pc._width(f1), pc._width(f2)), pc.STUB_FRAC * e.Length) >= size)); continue
            if ang < 30: out.append(("rounded, not chamfered", at, True)); continue
            g = f2 if f1.isSame(f) else f1
            h = max(p.dot(up) for x in g.Edges for p in _along(x)) - lo
            if h < size - 0.05: out.append((f"chamfered {h:.2f}, the profile says {size}", at, True))
    return out


def steep(sh, up, apex):
    """the bores whose point stands well over the profile's apex: [report]"""
    out = []
    for foot, a, r, ivs in td.bores(sh):
        if abs(a.dot(up)) > 1 - td.TOL: continue
        t = up - a * up.dot(a); t.normalize(); n = a.cross(t)
        for t0, t1 in ivs:
            for k in (0.5, 0.25, 0.75):
                c = foot + a * (t0 + (t1 - t0) * k); h = r + apex + 0.08
                solid = lambda x, y: td._solid_at(sh, c + n * x + t * y)
                # empty over the shallow point's tip, material either side, and closed not far above: a tall point (a slot
                # or another hole over the bore has no such roof, or no such sides)
                if not solid(0, h) and solid(0.9 * r, h) and solid(-0.9 * r, h) and any(solid(0, r * x) for x in (1.25, 1.45, 1.6, 1.75, 1.9)):
                    out.append(dict(r=round(r, 2), at=_r(foot + a * ((t0 + t1) / 2)))); break
    return out


def _samples(P, F, N):
    """spots spread over the triangles, SAMPLE apart: (points, normals)"""
    pts, nrm = [], []
    for tri, n in zip(P[F], N):
        L = [np.linalg.norm(tri[(i + 1) % 3] - tri[i]) for i in range(3)]; i = int(np.argmax(L))
        a, b, c = tri[i], tri[(i + 1) % 3], tri[(i + 2) % 3]
        nv = max(1, math.ceil(np.linalg.norm(np.cross(b - a, c - a)) / max(L[i], 1e-9) / SAMPLE))
        for j in range(nv):
            v = (j + 0.5) / nv; nu = max(1, math.ceil(L[i] * (1 - v) / SAMPLE))
            u = ((np.arange(nu) + 0.5) / nu * (1 - v))[:, None]
            pts.append(a + u * (b - a) + v * (c - a)); nrm.append(np.repeat(n[None], nu, 0))
    return np.concatenate(pts), np.concatenate(nrm)


def thin(sh, up, min_wall, min_floor, tol=0.02):
    """[(kind, thickness, middle)], thinnest first: wherever the way straight in from the surface comes out of an
    opposite face too soon"""
    vs, fs = sh.tessellate(0.03); P = np.array([tuple(v) for v in vs]); F = np.array(fs)
    X = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]]); A = np.linalg.norm(X, axis=1)
    F, N = F[A > 1e-7], X[A > 1e-7] / A[A > 1e-7][:, None]
    S, D = _samples(P, F, N); U = np.array(tuple(up)); far = max(min_wall, min_floor)
    o = np.argsort(S[:, 0], kind="stable"); S, D = S[o], D[o]      # by X, so each facet looks at its own slice only
    best = np.full(len(S), np.inf)
    for tri, n in zip(P[F], N):
        lo, hi = tri.min(0) - far, tri.max(0) + far
        i0, i1 = np.searchsorted(S[:, 0], (lo[0], hi[0])); s = S[i0:i1]
        k = i0 + np.nonzero((s[:, 1] >= lo[1]) & (s[:, 1] <= hi[1]) & (s[:, 2] >= lo[2]) & (s[:, 2] <= hi[2]))[0]
        k = k[D[k] @ n < -0.9]                                    # a face looking the other way
        if not len(k): continue
        d = ((S[k] - tri[0]) @ n) / (D[k] @ n)                    # how far in along -D the facet's plane is
        q = S[k] - D[k] * d[:, None]; ok = (d > 1e-4) & (d < far)
        for i in range(3): ok &= np.cross(tri[(i + 1) % 3] - tri[i], q - tri[i]) @ n >= -1e-9
        best[k[ok]] = np.minimum(best[k[ok]], d[ok])
    flat = np.abs(D @ U) > 0.7
    bad = np.nonzero(best < np.where(flat, min_floor, min_wall) - tol)[0]; out = []
    for i in bad[np.argsort(best[bad], kind="stable")]:
        m = S[i] - D[i] * best[i] / 2; kind = "floor" if flat[i] else "wall"
        if all(k != kind or math.dist(m, q) > SPOT for k, _, q in out): out.append((kind, float(best[i]), _r(m)))
    return out


def corners(sh, up):
    """the sharp inside corners that stand up from the bed: their midpoints"""
    out = []
    for e in sh.Edges:
        try: straight = isinstance(e.Curve, Part.Line)
        except TypeError: continue                                # a curve FreeCAD has no name for (some STEP blends)
        if not straight or e.Length < 1.0: continue
        if abs((e.valueAt(e.LastParameter) - e.valueAt(e.FirstParameter)).dot(up)) < 0.9 * e.Length: continue
        inf = pc._edge_info(sh, e)
        if inf and not inf[4] and inf[5] > 60: out.append(_r(pc._midv(e)))
    return out


def check(sh, note, profile, no_place=None):
    """{"fails": [...], "warns": [...]}. no_place: what prepare.plan() said about the pads, when it made this part"""
    fails = [dict(rule="note", text=p, at=None) for p in pn.problems(note)]; warns = []
    try: up = V(*note["up"]); up.normalize()
    except Exception: return dict(fails=fails, warns=warns)
    if len(sh.Solids) != 1 or not sh.isValid():
        return dict(fails=fails + [dict(rule="solid", text=f"one valid solid, please: {len(sh.Solids)} solids, valid {sh.isValid()}", at=None)], warns=warns)
    ex = note.get("exceptions", []) if not any(f["text"].startswith("exceptions") for f in fails) else []
    def add(rule, text, at, **kw):
        if not pn.excepted(dict(exceptions=ex), rule, at): fails.append(dict(rule=rule, text=text, at=at, **kw))
    for what, at, room in bed(sh, up, float(profile["chamfer"]["first_layer"])):
        if room: add("bed", f"first-layer edge: {what}", at)
        elif not pn.excepted(dict(exceptions=ex), "bed", at): warns.append(dict(rule="bed", text="first-layer edge left sharp: too narrow there for the chamfer", at=at))
    t = profile["teardrop"]; T = dict(flank_deg=float(t["flank_deg"]), apex=float(t["apex"]), overhang_deg=float(t["overhang_deg"]))
    room = pn.wall_profile(profile)["min_floor"]
    for b in td.missing(sh, up, room=room, **T): add("bore", f"{b['kind']} bore r {b['r']}: its top bridges and has no point", _r(b["centre"]))
    for b in td.flat_roofs(sh, up, room=room, **T):
        if not pn.excepted(dict(exceptions=ex), "bore", _r(b["centre"])): warns.append(dict(rule="bore", text=f"upright bore r {b['r']}: its roof stays flat, because a cone over it would leave less than {room:.2f} above it", at=_r(b["roof"])))
    for b in steep(sh, up, T["apex"]): add("bore", f"bore r {b['r']}: too steep a point; the profile's stands {T['apex']} over the circle", b["at"])
    w = pn.wall_profile(profile)
    for kind, mm, at in thin(sh, up, **w):
        lim = w["min_wall"] if kind == "wall" else w["min_floor"]
        add("wall", f"{kind} {mm:.2f} thick, the profile's least is {lim:.2f}", at, mm=mm)
    warns += [dict(rule="corner", text="sharp inside corner", at=at) for at in corners(sh, up)]
    warns += [dict(rule="pad", text=text, at=at) for text, at in (pd.left(sh, up, note, profile) if no_place is None else no_place)]
    return dict(fails=fails, warns=warns)


def report(name, r):
    """the lines a person reads; the last one is the result"""
    row = lambda k, f: f"  {k} {f['rule']:<7}{f['text']}" + (f"  at {f['at']}" if f["at"] else "")
    out = [row("FAIL", f) for f in r["fails"]] + [row("warn", f) for f in r["warns"]]
    return out + [f"printcheck: {'FAILED' if r['fails'] else 'OK'} {name}: {len(r['fails'])} fails, {len(r['warns'])} warnings"]
