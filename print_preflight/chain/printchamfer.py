# printchamfer: chamfer a printed part's edges by its print orientation (vt350 owner rule, 2026-11-18, in
# parts/printed/README.md): the edges of the first-layer face get `bottom` (against elephant's foot), the edges of
# every face that looks up get `top` (not sharp). Generic: any part, any print direction `up`; the sizes are the
# printer's data (the VT350's: cad/data/print-profile.json), passed in.
# - `bottom` is ONE size, not stepped: it answers the first layer's squish, which the slicer never sees (the printer's
#   z offset, tuned per filament, is sent at print start), so it's whatever the printer + filament tuning needs. An edge
#   whose face is too narrow for it is skipped and reported, not given a size nobody tested.
# - `top` and its step-downs on narrow faces are whole layers (`step`): the top layers print at their nominal height,
#   and a 45 deg chamfer rises as much as it is wide. exact=True takes `top` as given, for a part whose top edges must
#   match its bed edges (the About Your Part file's top_chamfer, vt350#453); an edge with no room for it still steps down in whole layers.
#
#   import printchamfer as pc
#   new, info = pc.chamfer(shape, FreeCAD.Vector(0, 0, 1), bottom=0.5, top=1.0, step=0.2)
#   new, info = pc.chamfer(shape, up, **pc.profile("cad/data/print-profile.json"))   # the same, from a printer's data
#   left = pc.unchamfered(shape, new, up, 0.5, 1.0, 0.2)             # [] when every bed/top edge got its chamfer
#   new, info = pc.chamfer(shape, up, bottom=0.5, top=0.5, step=0.2, exact=True)     # the top edges as the bed's: the size as given
#   new, info = pc.chamfer(shape, up, bottom=0.5, top=0, step=0.2)                    # the bed edges only
#   new, info = pc.chamfer(shape, up, ..., even=True)              # one size all round each face that looks up: the smallest that fits, or none
#   new, info = pc.chamfer(shape, up, ..., force=f, leave=g)        # the part's own exceptions, per edge (below)
#
# - The part's designer can override the rules for a bed or top edge: `force(edge)` -> a size for an edge the rules
#   would skip or size otherwise (a bearing pocket's lead-in, a thin rim the owner wants chamfered anyway), or None;
#   `leave(edge)` or `leave(edge, "bottom"/"top")` -> True to keep an edge sharp (a seat something runs on). Both see the edge before any rule but the
#   convexity test; their edges are listed in info["forced"] / info["left"].
#
# - Bores are left sharp (owner: "bores do not need chaphers unless its for a flathead screw"): an edge on a hole's
#   wall (is_bore) is skipped. A flat-head screw's countersink is part of the design, not added here.
# - Only CONVEX edges are chamfered (a chamfer on a concave edge would add material), and only where the two faces
#   meet at more than SHARP_DEG (a near-tangent edge isn't sharp).
# - A narrow face can't take the full size on both its edges (a 2 mm rim with 1.0 mm each side would vanish): an edge
#   gets at most NARROW_FRAC of its narrower face's width (2 x area / perimeter): a top edge rounded down to whole
#   layers (`step`, at least one), a first-layer edge its one size or none (skipped and reported). info["reduced"] / info["skipped"] list them, for the pass's log.
# - All edges go in ONE Part::Chamfer (per-edge sizes) in a scratch document, closed afterwards; the input is untouched.
#   OCC can quietly leave edges out of a big chamfer, so every edge still where it was afterwards is then done on its
#   own (longest first), at its size or else a layer or two less; one that takes neither is listed in info["failed"].
# Never saves anything.
import FreeCAD, Part, math, os

SHARP_DEG = 30.0           # faces meeting at more than this (normals apart) make an edge worth chamfering
BLUNT_DEG = 60.1           # an outside edge no sharper than this needs no chamfer. A slope (slope.py) meets the bed at exactly 60:
                           # without the 0.1, the last digit decided, and the check then refused the chamfer it got
NARROW_FRAC = 0.3          # an edge's chamfer <= this x its narrower face's width
STUB_FRAC = 0.5            # and <= this x the edge's own length: OCC segfaulted (a crash, not an exception) on a 1.0 mm
                           # chamfer of a 0.5 mm stub whose end an earlier edge break had already cut (lite-88 slot 5)


def profile(path):
    """{bottom, top, step} from a printer's print profile (JSON: {"chamfer": {"first_layer", "top", "top_step"}})"""
    import json
    c = json.load(open(path))["chamfer"]
    return dict(bottom=float(c["first_layer"]), top=float(c["top"]), step=float(c["top_step"]))
PLANE_TOL = 0.01           # mm: a face this close to the lowest point (along up) is on the bed


def _normal_at(face, pt):
    u, v = face.Surface.parameter(pt)
    return face.normalAt(u, v)


def _width(face):
    per = sum(e.Length for e in face.Edges)
    return 2.0 * face.Area / per if per > 0 else 0.0


def _faces_of(shape, edge):
    return shape.ancestorsOfType(edge, Part.Face)


def _edge_info(shape, edge):
    """(f1, f2, n1, n2, convex, angle_deg) for an edge shared by two faces, else None"""
    fs = _faces_of(shape, edge)
    if len(fs) != 2: return None
    a0, a1 = edge.FirstParameter, edge.LastParameter
    m = edge.valueAt((a0 + a1) / 2)
    n1, n2 = _normal_at(fs[0], m), _normal_at(fs[1], m)
    # the sharpest along the edge (a slanted hole's mouth is 45 deg on one side, 135 on the other)
    ang = max(math.degrees(_normal_at(fs[0], q).getAngle(_normal_at(fs[1], q)))
              for q in (edge.valueAt(a0 + (a1 - a0) * k / 8) for k in range(1, 8)))
    d = n2 - n1 * n1.dot(n2)                      # face 2's normal, in face 1's plane
    if d.Length < 1e-9: return None
    d.normalize()
    # convex: face 1 goes on AWAY from face 2's normal (a box's top runs on from its side edge towards -n2);
    # at a concave edge face 1 runs on along +n2 (the step's top runs out from the wall it meets)
    convex = fs[0].distToShape(Part.Vertex(m - d * 0.02))[0] < 1e-6
    return fs[0], fs[1], n1, n2, convex, ang


def is_bore(face):
    """a hole's wall: a cylinder or cone whose surface faces its own axis (an outside curve, like a pipe's or a
    swept corner's, faces away from it). Owner, 2026-11-18: "bores do not need chaphers unless its for a flathead
    screw" (a countersink is designed in, not added here)."""
    srf = face.Surface
    if not isinstance(srf, (Part.Cylinder, Part.Cone)): return False
    u0, u1, v0, v1 = face.ParameterRange
    q = face.valueAt((u0 + u1) / 2, (v0 + v1) / 2); n = face.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
    a = srf.Axis; loc = srf.Center if isinstance(srf, Part.Cylinder) else srf.Apex
    r = q - (loc + a * (q - loc).dot(a))
    return n.dot(r) < 0


def _planar_facing(face, up, sign):
    """face is planar and its outward normal is sign*up"""
    if not isinstance(face.Surface, Part.Plane): return False
    n = _normal_at(face, face.CenterOfMass)
    return n.dot(up) * sign > 1 - 1e-6


def _layers(x, step): return math.floor(x / step + 1e-6) * step


def _tries(d, step, exact=True):
    """the sizes a top edge is tried at when OCC refuses d: d itself, then up to two sizes of whole layers under it
    (exact=False: a layer and two layers less than d, whatever d is, as every part before had it)"""
    if not exact or abs(_layers(d, step) - d) < 1e-6: out = [round(d - k * step, 3) for k in range(3)]
    else: out = [d] + [round(_layers(d, step) - k * step, 3) for k in range(2)]
    return [x for x in out if x >= step - 1e-9]


def _ask(leave, edge, kind):
    try: return leave(edge, kind) if leave.__code__.co_argcount == 2 else leave(edge)
    except AttributeError: return leave(edge)


def select(shape, up, bottom, top, step, force=None, leave=None, even=False, most=None):
    """{edge index (0-based): (size, kind)} and the reduced/skipped lists, for `shape` printed with `up` pointing up;
    force / leave: the part's own exceptions (see the header); their edges in select.forced / select.left.
    even: one size round each face that looks up; most: {face index: the size chamfer() found it can really take}"""
    up = FreeCAD.Vector(up); up.normalize()
    lo = min(v.Point.dot(up) for v in shape.Vertexes)
    bed = [f for f in shape.Faces if _planar_facing(f, up, -1) and abs(f.CenterOfMass.dot(up) - lo) < PLANE_TOL]
    tops = [f for f in shape.Faces if _planar_facing(f, up, +1)] if top > 1e-9 else []
    want, reduced, skipped, forced, left, faces_at = {}, [], [], [], [], {}
    for kind, faces, size in (("bottom", bed, bottom), ("top", tops, top)):
        for nf, f in enumerate(faces):
            mine = []                                                # this face's edges that a chamfer belongs on: (index, size, where, room)
            for e in f.Edges:
                i = next((k for k, x in enumerate(shape.Edges) if x.isSame(e)), None)
                if i is None or i in want: continue
                inf = _edge_info(shape, shape.Edges[i])
                if inf is None: continue
                f1, f2, n1, n2, convex, ang = inf
                if not convex: continue
                m = shape.Edges[i].valueAt((shape.Edges[i].FirstParameter + shape.Edges[i].LastParameter) / 2)
                where = tuple(round(c, 1) for c in m)
                if leave and _ask(leave, shape.Edges[i], kind):
                    left.append((kind, where)); want[i] = None; continue
                fd = force(shape.Edges[i]) if force else None
                if fd:
                    forced.append((kind, where, fd)); want[i] = (fd, kind); continue
                if ang < SHARP_DEG or is_bore(f1) or is_bore(f2): continue
                cap = min(NARROW_FRAC * min(_width(f1), _width(f2)), STUB_FRAC * shape.Edges[i].Length)
                if kind == "bottom": d = size if cap >= size - 1e-9 else 0.0       # one size, or none
                else: d = size if cap >= size - 1e-9 else round(_layers(min(size, cap), step), 3)
                if even and kind == "top": mine.append((i, d, where, cap)); continue
                if d < 1e-9 or (kind == "top" and d < step - 1e-9): skipped.append((kind, where, round(cap, 2))); continue
                if d < size - 1e-9: reduced.append((kind, where, d))
                want[i] = (d, kind)
            if mine:
                d = min([x[1] for x in mine] + [(most or {}).get(nf, size)])
                for i, _, where, cap in mine:
                    if d < step - 1e-9: skipped.append((kind, where, round(cap, 2))); continue
                    if d < size - 1e-9: reduced.append((kind, where, d))
                    want[i] = (d, kind); faces_at.setdefault(nf, []).append(i)
    select.forced, select.left, select.faces = forced, left, faces_at
    return {i: w for i, w in want.items() if w}, reduced, skipped, bed, tops


def chamfer(shape, up, bottom, top, step, force=None, leave=None, exact=False, even=False):
    """the chamfered copy of `shape` and info {bottom, top, reduced, skipped, forced, left, removed_mm3}. top=0: the bed edges only"""
    most = {}
    while True:                                                      # FreeCAD can refuse one edge of a face: then the whole face takes what that edge could
        out, info = _chamfer(shape, up, bottom, top, step, force, leave, exact, even, most)
        uneven = {n: min(ds) for n, ds in info.pop("faces").items() if max(ds) - min(ds) > 1e-9}
        if not uneven: return out, info
        most.update(uneven)


def _chamfer(shape, up, bottom, top, step, force, leave, exact, even, most):
    if not exact and abs(_layers(top, step) - top) > 1e-6: raise ValueError(f"printchamfer: top {top} mm is not a whole number of {step} mm layers (exact=True takes it as it is)")
    want, reduced, skipped, bed, tops = select(shape, up, bottom, top, step, force, leave, even, most)
    round_face = select.faces
    info = dict(faces={}, forced=select.forced, left=select.left, bottom=sum(1 for d, k in want.values() if k == "bottom"), top=sum(1 for d, k in want.values() if k == "top"),
                reduced=reduced, skipped=skipped, bed_faces=len(bed), top_faces=len(tops), removed_mm3=0.0)
    if not want: return shape.copy(), info
    info["failed"] = []
    try: doc = FreeCAD.newDocument("printchamfer_scratch", hidden=True)
    except TypeError: doc = FreeCAD.newDocument("printchamfer_scratch")
    try:
        b = doc.addObject("Part::Feature", "Base"); b.Shape = shape
        c = doc.addObject("Part::Chamfer", "Chamfer"); c.Base = b
        c.Edges = [(i + 1, d, d) for i, (d, k) in sorted(want.items())]
        doc.recompute()
        o = c.Shape
        out = o.copy() if _good(o, shape, shape) else shape.copy()
    finally:
        FreeCAD.closeDocument(doc.Name)
    # OCC can drop edges from a big chamfer without an error: finish each edge still where it was, one at a time on
    # the result (at its size, else half), longest first; an edge that takes neither is listed in info["failed"]
    lost = set()
    for i in sorted(want, key=lambda i: -shape.Edges[i].Length):
        e = shape.Edges[i]; d, kind = want[i]
        cur = _on_line(e, out)
        if cur is None: continue
        tries = [d] if kind == "bottom" else _tries(d, step, exact)      # top: else a layer or two less
        for dd in tries:
            if dd < 1e-9: continue
            if dd > STUB_FRAC * cur.Length + 1e-9: continue           # the edge as it is now (a break may have cut it)
            if os.environ.get("CAST_TRACE"):      # a trace file: each try logged before it runs, so an OCC crash names its edge
                with open(os.environ["CAST_TRACE"], "a") as f_: f_.write(f"printchamfer {dd} {tuple(round(c, 1) for c in cur.valueAt((cur.FirstParameter + cur.LastParameter) / 2))}\n")
            try: o = out.makeChamfer(dd, [cur])
            except Exception: continue
            if _good(o, out, shape) and _on_line(e, o) is None:
                out = o
                if dd < d: info["reduced"].append((kind, _mid(e), dd)); want[i] = (dd, kind)
                break
        else:
            info["failed"].append((kind, _mid(e))); lost.add(i)
    info["bottom"] = sum(1 for i, (d, k) in want.items() if k == "bottom") - sum(1 for k, w in info["failed"] if k == "bottom")
    info["top"] = sum(1 for i, (d, k) in want.items() if k == "top") - sum(1 for k, w in info["failed"] if k == "top")
    info["removed_mm3"] = shape.Volume - out.Volume
    info["faces"] = {n: [0.0 if i in lost else want[i][0] for i in ix] for n, ix in round_face.items()}
    info["applied"] = [(shape.Edges[i], d, k) for i, (d, k) in sorted(want.items()) if i not in lost]      # what each edge got
    return out, info


def _good(o, before, orig):
    return (not o.isNull()) and o.isValid() and len(o.Solids) == len(orig.Solids) and o.Volume < before.Volume - 1e-9


def _on_line(e, shape):
    """the edge of `shape` still lying on edge e's line (trimmed ends allowed), or None"""
    bb = e.BoundBox; bb.enlarge(0.01)
    for n in shape.Edges:
        if n.Length < 0.3 * e.Length or not bb.isInside(_midv(n)): continue
        if e.distToShape(Part.Vertex(_midv(n)))[0] < 1e-4: return n
    return None


def _midv(e): return e.valueAt((e.FirstParameter + e.LastParameter) / 2)


def _mid(e):
    return tuple(round(c, 1) for c in e.valueAt((e.FirstParameter + e.LastParameter) / 2))


def unchamfered(orig, new, up, bottom, top, step, skip=(), force=None, leave=None):
    """edges of `orig` that select() wants chamfered and that `new` still has where they were (an edge on the same
    line, ends possibly trimmed by a neighbour's chamfer): their midpoints (rounded 0.1). `skip`: midpoints to leave
    out (the skipped and failed lists). [] = every bed and top edge got its chamfer."""
    want = select(orig, up, bottom, top, step, force, leave)[0]
    return [_mid(orig.Edges[i]) for i in want if _mid(orig.Edges[i]) not in skip and _on_line(orig.Edges[i], new) is not None]


def sharp_edges(shape, up, skip=()):
    """convex edges of the bed face or an upward face whose faces still meet at > 60 deg (a chamfered 90 deg edge is
    two 45 deg ones); `skip` = midpoints (rounded 0.1) to ignore (the skipped list). Returns their midpoints."""
    up = FreeCAD.Vector(up); up.normalize()
    lo = min(v.Point.dot(up) for v in shape.Vertexes)
    faces = [f for f in shape.Faces if (_planar_facing(f, up, -1) and abs(f.CenterOfMass.dot(up) - lo) < PLANE_TOL)
             or _planar_facing(f, up, +1)]
    out, seen = [], set()
    for f in faces:
        for e in f.Edges:
            m = e.valueAt((e.FirstParameter + e.LastParameter) / 2); key = tuple(round(c, 1) for c in m)
            if key in seen or key in skip: continue
            seen.add(key)
            inf = _edge_info(shape, e)
            if inf and inf[4] and inf[5] > BLUNT_DEG and not (is_bore(inf[0]) or is_bore(inf[1])): out.append(key)
    return out
