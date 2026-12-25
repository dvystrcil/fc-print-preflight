"""What the panels draw over the model. Nothing is added to the project, and a click goes through to the part."""
import math

import FreeCAD as App
import FreeCADGui as Gui
from pivy import coin
from PySide import QtCore, QtWidgets as W

from . import where


def canvas(view):
    """the widget that FreeCAD draws this 3D view on, or None: its window isn't among the main window's, or it was closed.
    Not view.graphicsView(): that wrapper can outlive the view, and then FreeCAD can crash when a later panel closes (vt350#491).
    Both lists are in the same order, whichever window is in front (MainWindow::windows() in FreeCAD's source)"""
    mw = Gui.getMainWindow(); area = mw.findChild(W.QMdiArea); views, windows = mw.getWindows(), area.subWindowList() if area else []
    if len(views) != len(windows): return None
    # searched from the main window: PySide calls a widget "deleted" once the wrapper it was found through is gone
    return next((g for v, w in zip(views, windows) if v is view for g in mw.findChildren(W.QGraphicsView) if w.isAncestorOf(g)), None)


class Overlay:
    def __init__(self, doc): self.view = Gui.getDocument(doc.Name).ActiveView; self.root = None

    def put(self, root):
        self.wipe(); p = coin.SoPickStyle(); p.style = coin.SoPickStyle.UNPICKABLE; root.insertChild(p, 0); self.root = root; self.view.getSceneGraph().addChild(root)

    def clear(self): self.wipe()

    # --- the view
    left = None                      # the camera as aim() left it
    form = None                      # the panel, which FreeCAD lays over the view or beside it

    @staticmethod
    def camera(cam): return cam.orientation.getValue().getValue(), cam.position.getValue().getValue(), (cam.height if hasattr(cam, "height") else cam.heightAngle).getValue()

    def free(self):
        """the strip of the view that the panel leaves free: (from, to), 0 to 1 across. All of it when only a sliver is left"""
        g = canvas(self.view); w = self.form
        if g is None: return 0, 1
        while w and w.parentWidget() and not w.parentWidget().isAncestorOf(g): w = w.parentWidget()
        if not w or not w.isVisible(): return 0, 1
        lo = (w.mapToGlobal(QtCore.QPoint(0, 0)).x() - g.mapToGlobal(QtCore.QPoint(0, 0)).x()) / g.width(); hi = lo + w.width() / g.width(); a, b = (0, min(1, lo)) if lo > 1 - hi else (max(0, hi), 1)
        return (a, b) if b - a > 0.2 else (0, 1)

    def mine(self):
        """is the view still as aim() left it? Yes before the first time"""
        return not self.left or self.camera(self.view.getCameraNode()) == self.left

    def aim(self, tris, x, z, fill):
        """look at the part against z, with x to the right: in the middle of what the panel leaves free, and taking `fill` of it on its tighter side"""
        cam = self.view.getCameraNode(); y = z.cross(x)
        P = [[App.Vector(*p) * d for d in (x, y, z)] for p in {p for t in tris for p in t}]; m = [(min(c) + max(c)) / 2 for c in zip(*P)]; w, h = self.view.getSize(); flat = hasattr(cam, "height")
        t = math.tan((math.pi / 4 if flat else cam.heightAngle.getValue()) / 2); wide = t * max(1, w / h); f0, f1 = self.free(); tx, ty = fill * wide * (f1 - f0), fill * t * max(1, h / w)      # the camera's angle is the view's narrower side
        far = max(max(abs(p[0] - m[0]) / tx, abs(p[1] - m[1]) / ty) + (0 if flat else p[2] - m[2]) for p in P)
        if flat: cam.height = 2 * t * far
        cam.orientation.setValue(*App.Rotation(x, y, z).Q); cam.position.setValue(*(x * (m[0] - (f0 + f1 - 1) * wide * far) + y * m[1] + z * (m[2] + far))); cam.focalDistance = far; self.left = self.camera(cam)

    def wipe(self):
        if self.root is None: return
        try: self.view.getSceneGraph().removeChild(self.root)
        except Exception: App.Console.PrintLog("Print Preflight: the view is gone, and its marks with it\n")
        self.root = None


def _colour(c, see_through=0.0):
    m = coin.SoMaterial(); m.diffuseColor.setValue(*c); m.emissiveColor.setValue(*(x * 0.6 for x in c)); m.transparency = see_through; return m


def axes(up):
    """the bed's X and Y in the project's axes, as the export lays the part down (partchain.as_printed)"""
    r = App.Rotation(App.Vector(*up), App.Vector(0, 0, 1)).inverted(); return r.multVec(App.Vector(1, 0, 0)), r.multVec(App.Vector(0, 1, 0))


BED = (0.2, 0.75, 0.35)


def plate(tris, up, bed=None):
    """the green bed under the part, for About Your Part and Layers. bed: its size (x, y); without one, a plate a bit larger than the part.
    From below it is fainter, because the part is behind it there"""
    h = [sum(a * b for a, b in zip(p, up)) for t in tris for p in t]; lo, hi = min(h), max(h); a, b = axes(up); P = [(sum(x * y for x, y in zip(p, a)), sum(x * y for x, y in zip(p, b))) for t in tris for p in t]
    x0, x1, y0, y1 = min(p[0] for p in P), max(p[0] for p in P), min(p[1] for p in P), max(p[1] for p in P); m = 0.15 * max(x1 - x0, y1 - y0); z = lo - 0.002 * (hi - lo); corners = [(x0 - m, y0 - m), (x1 + m, y0 - m), (x1 + m, y1 + m), (x0 - m, y1 + m)]
    if bed:                      # the bed itself, the part in its middle. A part that fits only turned: the bed turns, the part stays
        t = math.radians(where.chain().pn.bed_turn(x1 - x0, y1 - y0, bed) or 0); k, s = math.cos(t), math.sin(t); corners = [((x0 + x1) / 2 + u * k + v * s, (y0 + y1) / 2 - u * s + v * k) for u, v in ((i * bed[0] / 2, j * bed[1] / 2) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1)))]
    c = coin.SoCoordinate3(); c.point.setValues(0, 4, [tuple(a[i] * x + b[i] * y + up[i] * z for i in range(3)) for x, y in corners])
    s = coin.SoSeparator(); s.addChild(c)
    for side, see_through in ((coin.SoShapeHints.COUNTERCLOCKWISE, 0.5), (coin.SoShapeHints.CLOCKWISE, 0.85)):
        hint = coin.SoShapeHints(); hint.vertexOrdering = side; hint.shapeType = coin.SoShapeHints.SOLID           # so each is drawn from its own side only
        for q in (hint, _colour(BED, see_through), coin.SoFaceSet()): s.addChild(q)
    return s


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
    LINE = (1.0, 0.55, 0.0)
    FILL, ABOVE = 0.5, 30.0          # the view: how much of it the part takes on its tighter side (of what is free), and from how many degrees above the bed
    def look(self, tris, up):
        """the part standing on the bed, seen from the bed's front right corner. Not when the person has changed the view since the last time"""
        if not self.mine(): return
        (a, b), e = axes(up), math.radians(self.ABOVE); z = (a - b) * (math.cos(e) * math.sqrt(0.5)) + App.Vector(*up) * math.sin(e); self.aim(tris, App.Vector(*up).cross(z).normalize(), z, self.FILL)

    def show(self, tris, up, bed=None, n=14):
        orient = where.orient(); h = [sum(a * b for a, b in zip(p, up)) for t in tris for p in t]; lo, hi = min(h), max(h)
        root = coin.SoSeparator(); light = coin.SoLightModel(); light.model = coin.SoLightModel.BASE_COLOR; root.addChild(light)
        root.addChild(plate(tris, up, bed))
        pts = [p for i in range(n) for seg in orient.outline(tris, up, lo + (hi - lo) * (i + 0.5) / n) for p in seg]
        if pts:
            s = coin.SoSeparator(); w = coin.SoDrawStyle(); w.lineWidth = 2; c = coin.SoCoordinate3(); c.point.setValues(0, len(pts), pts); l = coin.SoLineSet(); l.numVertices.setValues(0, len(pts) // 2, [2] * (len(pts) // 2))
            for q in (_colour(self.LINE), w, c, l): s.addChild(q)
            root.addChild(s)
        self.put(root)


class OneLayer(Overlay):
    """the model cut open at one layer, and that layer's printed lines on the cut"""
    COLOURS = dict(wall=(1.0, 0.55, 0.0), filler=(0.1, 0.45, 1.0), air=(0.95, 0.05, 0.05)); INSIDE = (0.55, 0.57, 0.6)

    def __init__(self, doc): super().__init__(doc); self.plane = self.bed = None      # bed: the plate() under this part

    def show(self, s, k, up):
        import Part
        z = s.z0 + (k + 0.5) * s.h
        if self.plane is None: self.plane = coin.SoClipPlane(); self.view.getSceneGraph().insertChild(self.plane, 0)      # first, so it cuts all of the model
        self.plane.plane.setValue(coin.SbPlane(coin.SbVec3f(*(-c for c in up)), -(z + 0.02 * s.h)))
        root = coin.SoSeparator(); light = coin.SoLightModel(); light.model = coin.SoLightModel.BASE_COLOR; root.addChild(light)
        if self.bed: root.addChild(self.bed)                    # below layer 1, so the cut leaves it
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
        super().clear(); self.bed = None
        if self.plane is None: return
        try: self.view.getSceneGraph().removeChild(self.plane)
        except Exception: App.Console.PrintLog("Print Preflight: the view is gone, and its cut with it\n")
        self.plane = None
