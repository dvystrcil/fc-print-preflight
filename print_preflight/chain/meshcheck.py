# Is a printable mesh a closed solid, and does the CAD shape behind it mesh cleanly? (vt350#357)
#
# FreeCAD's Shape.isValid() can say True for a shape whose mesh is open, non-manifold or self-intersecting: a tiny
# B-spline blend that folds back on itself is a valid face, but its triangles fold over each other and the slicer gets a
# broken STL. Two checks:
#   mesh_report(mesh)      -> the written mesh: closed solid, manifold, self-intersections, facets, volume
#   folded_faces(shape)    -> the faces whose own mesh intersects itself (a fold or loop in the surface)
#   clean_mesh(shape, path) -> writes the mesh at the finest setting of LADDER that comes out clean (lite-90)
# Generic (platform): no printer names. Needs FreeCAD (Mesh, Part); the tests are test_meshcheck_fc.py.
import FreeCAD


def mesh_report(mesh):
    """the mesh's health (pass the STL as read back, Mesh.Mesh(path): an in-memory mesh from meshFromShape keeps
    duplicate points along the face seams and can read as open where the written file is closed): dict(closed, manifold, selfint, ok, facets, volume); ok = closed and manifold and no
    self-intersection (what a slicer takes without repair)"""
    closed = bool(mesh.isSolid())
    manifold = not mesh.hasNonManifolds()
    selfint = bool(mesh.hasSelfIntersections())
    return dict(closed=closed, manifold=manifold, selfint=selfint, ok=closed and manifold and not selfint,
                crossings=len(mesh.getSelfIntersections()) if selfint else 0,
                facets=mesh.CountFacets, volume=round(mesh.Volume, 2))


def report_text(r):
    """one log line: 'mesh closed True, manifold True, self-intersecting False (facets N, volume V)'"""
    return (f"mesh closed {r['closed']}, manifold {r['manifold']}, self-intersecting {r['selfint']}"
            + (f" ({r['crossings']} crossings)" if r.get("crossings") else "") + " "
            f"(facets {r['facets']}, volume {r['volume']})")


def folded_faces(shape, linear=0.01, angular=0.1):
    """faces whose own mesh intersects itself: a surface that folds or loops back over itself (a valid face to
    Shape.isValid(), a broken STL to a slicer). Each face is meshed alone with the printed part's settings.
    -> [(index, surface type, area, self-intersections, (xmin, ymin, zmin))]"""
    import MeshPart
    out = []
    for i, f in enumerate(shape.Faces):
        try: m = MeshPart.meshFromShape(Shape=f, LinearDeflection=linear, AngularDeflection=angular)
        except Exception: continue
        if m.CountFacets and m.hasSelfIntersections():
            b = f.BoundBox
            out.append((i, type(f.Surface).__name__, round(f.Area, 3), len(m.getSelfIntersections()),
                        (round(b.XMin, 1), round(b.YMin, 1), round(b.ZMin, 1))))
    return out


def shape_mesh(shape, linear=0.01, angular=0.1):
    """the mesh a printed part is written with (derive_stls's settings)"""
    import MeshPart
    return MeshPart.meshFromShape(Shape=shape, LinearDeflection=linear, AngularDeflection=angular)


# Finest first. At 0.01 mm the mesher packs needle triangles against a CAD part's sliver faces (a 0.001 mm2 plane
# left by a boolean, a 0.3 mm2 blend), and they cross their neighbours: a closed B-rep, a self-intersecting STL. A
# coarser chord tolerance spans the sliver instead (vt350#357: 7 of 9 broken parts came out clean at 0.05 / 0.2).
# 0.1 mm is a quarter of a 0.4 mm nozzle's line, half a 0.2 mm layer.
LADDER = [(0.01, 0.1), (0.02, 0.1), (0.05, 0.2), (0.1, 0.3)]


SLIVER_MM2 = 0.002      # a face smaller than this is a boolean's leftover, not a feature (0.045 x 0.045 mm)
SLIVER_DV = 0.01        # mm3: removing the slivers may change the solid by at most this


def without_slivers(shape, area=SLIVER_MM2, max_dv=SLIVER_DV):
    """shape with its sliver faces (under `area` mm2) removed by Shape.defeaturing: all of them, else the smallest k
    (halving) that leave one valid solid within max_dv of the shape's volume; None when none do. An open seam beside a 0.0006 mm2 plane (the
    right A4Tv2 duct, vt350#357) meshes closed once the plane is gone."""
    tiny = sorted((f for f in shape.Faces if f.Area < area), key=lambda f: f.Area)
    ks, k = [], len(tiny)                      # all of them, else fewer, halving: the smallest k (one may fill a real
    while k:                                   # recess). Halving keeps a part with 100+ slivers to ~8 defeaturings
        ks.append(k); k //= 2
    for k in ks:
        try: r = shape.defeaturing(tiny[:k])
        except Exception: continue
        if len(r.Solids) == 1 and r.isValid() and abs(r.Volume - shape.Volume) <= max_dv:
            return r.Solids[0]
    return None


def _rank(r):
    """a broken mesh's badness: open first, then non-manifold, then crossings (lower is better)"""
    return (not r["closed"], not r["manifold"], r.get("crossings", 0))


def clean_mesh(shape, path, ladder=LADDER, max_dv=0.005, slivers=True):
    """write shape's mesh to path at the first (linear, angular) of ladder whose written STL is clean (mesh_report ok)
    and holds the shape's volume to max_dv (a fraction). None clean: the shape's sliver faces are removed
    (without_slivers) and the ladder walked again. Still none: the best mesh tried is written (closed, then manifold,
    then fewest crossings; within max_dv), and the caller reports it. A larger B-rep defect (faceted faces fused to true
    ones) stays broken: fix the part.
    -> (mesh as read back, (linear, angular), report, [(linear, angular, report) tried]); the report carries
    "slivers_removed" (a face count) when the mesh written is of the shape without its slivers"""
    import Mesh
    tried, cands = [], []
    def walk(sh, tag):
        for ld, ad in ladder:
            shape_mesh(sh, ld, ad).write(path)
            m = Mesh.Mesh(path); r = mesh_report(m)
            r["dv"] = (m.Volume - shape.Volume) / shape.Volume if shape.Volume else 0.0
            if tag: r["slivers_removed"] = tag
            tried.append((ld, ad, r))
            if abs(r["dv"]) <= max_dv: cands.append((sh, (ld, ad), r))
            if r["ok"] and abs(r["dv"]) <= max_dv:
                return m, (ld, ad), r
        return None
    got = walk(shape, 0)
    if got is None and slivers:
        fixed = without_slivers(shape)
        if fixed is not None: got = walk(fixed, len(shape.Faces) - len(fixed.Faces) or 1)
    if got is not None: return got[0], got[1], got[2], tried
    if not cands: cands = [(shape, ladder[0], tried[0][2])]
    sh, s, r = min(cands, key=lambda c: _rank(c[2]))
    shape_mesh(sh, *s).write(path)
    return Mesh.Mesh(path), s, r, tried
