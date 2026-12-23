"""What the panels draw over the model. Nothing is added to the project, and a click goes through to the part."""
import FreeCAD as App
import FreeCADGui as Gui
from pivy import coin

from . import where


class Overlay:
    def __init__(self, doc): self.view = Gui.getDocument(doc.Name).ActiveView; self.root = None

    def put(self, root):
        self.wipe(); p = coin.SoPickStyle(); p.style = coin.SoPickStyle.UNPICKABLE; root.insertChild(p, 0); self.root = root; self.view.getSceneGraph().addChild(root)

    def clear(self): self.wipe()

    def wipe(self):
        if self.root is None: return
        try: self.view.getSceneGraph().removeChild(self.root)
        except Exception: App.Console.PrintLog("Print Preflight: the view is gone, and its marks with it\n")
        self.root = None


def _colour(c, see_through=0.0):
    m = coin.SoMaterial(); m.diffuseColor.setValue(*c); m.emissiveColor.setValue(*(x * 0.6 for x in c)); m.transparency = see_through; return m


class Findings(Overlay):
    """balls at the places the check found, over everything"""

    def show(self, spots, r):
        root = coin.SoAnnotation()
        for at, colour, big in spots:
            s = coin.SoSeparator(); t = coin.SoTranslation(); t.translation.setValue(*at); b = coin.SoSphere(); b.radius = r * (2.0 if big else 1.0)
            for n in (_colour(colour), t, b): s.addChild(n)
            root.addChild(s)
        self.put(root)

    def look_at(self, at):
        cam = self.view.getCameraNode(); d = cam.orientation.getValue().multVec(coin.SbVec3f(0, 0, -1))
        cam.position.setValue(coin.SbVec3f(*at) - d * cam.focalDistance.getValue())


class Layers(Overlay):
    """the bed under the part, and some of its layers as lines round it"""
    BED, LINE = (0.2, 0.75, 0.35), (1.0, 0.55, 0.0)

    def show(self, tris, up, n=14):
        orient = where.orient(); h = [sum(a * b for a, b in zip(p, up)) for t in tris for p in t]; lo, hi = min(h), max(h)
        root = coin.SoSeparator(); light = coin.SoLightModel(); light.model = coin.SoLightModel.BASE_COLOR; root.addChild(light)
        a, b = orient._side(up); P = [(sum(x * y for x, y in zip(p, a)), sum(x * y for x, y in zip(p, b))) for t in tris for p in t]
        x0, x1, y0, y1 = min(p[0] for p in P), max(p[0] for p in P), min(p[1] for p in P), max(p[1] for p in P); m = 0.15 * max(x1 - x0, y1 - y0); z = lo - 0.002 * (hi - lo)
        c = coin.SoCoordinate3(); c.point.setValues(0, 4, [tuple(a[i] * x + b[i] * y + up[i] * z for i in range(3)) for x, y in ((x0 - m, y0 - m), (x1 + m, y0 - m), (x1 + m, y1 + m), (x0 - m, y1 + m))])
        s = coin.SoSeparator(); hint = coin.SoShapeHints(); hint.vertexOrdering = coin.SoShapeHints.UNKNOWN_ORDERING
        for q in (hint, _colour(self.BED, 0.5), c, coin.SoFaceSet()): s.addChild(q)
        root.addChild(s)
        pts = [p for i in range(n) for seg in orient.outline(tris, up, lo + (hi - lo) * (i + 0.5) / n) for p in seg]
        if pts:
            s = coin.SoSeparator(); w = coin.SoDrawStyle(); w.lineWidth = 2; c = coin.SoCoordinate3(); c.point.setValues(0, len(pts), pts); l = coin.SoLineSet(); l.numVertices.setValues(0, len(pts) // 2, [2] * (len(pts) // 2))
            for q in (_colour(self.LINE), w, c, l): s.addChild(q)
            root.addChild(s)
        self.put(root)


class OneLayer(Overlay):
    """the model cut open at one layer, and that layer's printed lines on the cut"""
    COLOURS = dict(wall=(1.0, 0.55, 0.0), filler=(0.1, 0.45, 1.0), air=(0.95, 0.05, 0.05)); INSIDE = (0.55, 0.57, 0.6)

    def __init__(self, doc): super().__init__(doc); self.plane = None

    def show(self, s, k, up):
        import Part
        z = s.z0 + (k + 0.5) * s.h
        if self.plane is None: self.plane = coin.SoClipPlane(); self.view.getSceneGraph().insertChild(self.plane, 0)      # first, so it cuts all of the model
        self.plane.plane.setValue(coin.SbPlane(coin.SbVec3f(*(-c for c in up)), -(z + 0.02 * s.h)))
        root = coin.SoSeparator(); light = coin.SoLightModel(); light.model = coin.SoLightModel.BASE_COLOR; root.addChild(light)
        ring = lambda r: Part.makePolygon([App.Vector(*s.back(x, y, (k + 0.48) * s.h)) for x, y in r.coords]); cut = s.cut(k)
        for p in getattr(cut, "geoms", [cut]):
            if p.geom_type != "Polygon" or p.is_empty: continue
            pts, tris = Part.makeFace([ring(p.exterior), *map(ring, p.interiors)], "Part::FaceMakerBullseye").tessellate(0.1)
            c = coin.SoCoordinate3(); c.point.setValues(0, len(pts), [tuple(q) for q in pts]); f = coin.SoIndexedFaceSet(); i = [n for t in tris for n in (*t, -1)]; f.coordIndex.setValues(0, len(i), i)
            a = coin.SoSeparator(); hint = coin.SoShapeHints(); hint.vertexOrdering = coin.SoShapeHints.UNKNOWN_ORDERING
            for q in (hint, _colour(self.INSIDE), c, f): a.addChild(q)
            root.addChild(a)
        for kind, colour in self.COLOURS.items():
            ls = [l for n, l in s.paths(k) if n == kind]
            if not ls: continue
            pts = [q for l in ls for q in l]; c = coin.SoCoordinate3(); c.point.setValues(0, len(pts), pts); n = coin.SoLineSet(); n.numVertices.setValues(0, len(ls), [len(l) for l in ls])
            w = coin.SoDrawStyle(); w.lineWidth = 4 if kind == "air" else 2; a = coin.SoSeparator()
            for q in (_colour(colour), w, c, n): a.addChild(q)
            root.addChild(a)
        self.put(root)

    def clear(self):
        super().clear()
        if self.plane is None: return
        try: self.view.getSceneGraph().removeChild(self.plane)
        except Exception: App.Console.PrintLog("Print Preflight: the view is gone, and its cut with it\n")
        self.plane = None
