# paramdoc: build a printed part as an editable FreeCAD history, not as a finished solid. Its parameters go in a
# spreadsheet, its outlines and holes in fully constrained sketches whose dimensions are expressions on that sheet, and
# PartDesign features (Pad, Pocket) on the sketches. The saved file opens with a feature tree: change a cell, or a sketch,
# and it rebuilds (owner 2026-12-04: "using freecad primitives ... sketches and parameters at the start so you could
# lean into the history").
#
#   import paramdoc as pd
#   P = pd.params(doc, {"W": (20.0, "width"), "T": 4.0})         # the sheet "Params"; P.W is a Ref (value + expression)
#   body = doc.addObject("PartDesign::Body", "Leg")
#   sk = pd.outline(body, "Profile", pd.frame(origin, u, v), [((P.W, P.T), P.R), ((x, y), None), ...])
#   pad = pd.pad(body, sk, P.W)                                  # the length follows the sheet
#   holes = pd.circles(body, "Bores", plane, [(P.X, P.Y)], P.R)
#   pd.pocket(body, holes)                                       # through all, both ways
#   P.set("W", 25.0); doc.recompute()                            # what a hand edit does
#
# A Ref carries a number and the expression that gives it; + - * and unary - on Refs and numbers make new Refs, so a
# part writes its geometry once (FOOT_Z + FOOT_T) and gets both the value to draw with and the expression to bind.
# Outlines are orthogonal (every edge horizontal or vertical in the sketch) with an optional round at each corner, the
# shape of most printed brackets and clips; that keeps the constraint set exact (DoF 0, tested). An edge its two rounds
# take whole (a 3 mm end with two 1.5 rounds) is refused: its length and both radii would have to agree exactly, so one
# of the three could no longer drive the sketch (the solver calls it redundant). Leave a straight of 0.05 or more.
#
# polygon() is outline() for edges at any angle (an arm's planform, a sloped side), same corners, same rounds; groove() cuts
# a sketch revolved round its own vertical axis.
#
# What stays out of the history, by design: print preparation (teardrops, print chamfers, the cast rounds). Those depend on
# the print orientation and the printer's profile, and OCC refuses some of them on some shapes (LESSONS.md); a feature
# that fails mid-tree breaks every edit after it. A part's script applies them to the body's result and saves that as a
# separate, baked object.
import math

import FreeCAD
import Part
import Sketcher

V = FreeCAD.Vector


def _e(x):
    return x.expr if isinstance(x, Ref) else repr(float(x)) if isinstance(x, float) else str(x)


def _v(x):
    return x.value if isinstance(x, Ref) else float(x)


class Ref:
    """A number and the expression (on the parameter sheet) that gives it."""

    def __init__(self, value, expr):
        self.value, self.expr = float(value), expr

    def _op(self, other, sym, fn, rev=False):
        a, b = (other, self) if rev else (self, other)
        return Ref(fn(_v(a), _v(b)), f"({_e(a)}) {sym} ({_e(b)})")

    def __add__(self, o): return self._op(o, "+", lambda a, b: a + b)
    def __radd__(self, o): return self._op(o, "+", lambda a, b: a + b, True)
    def __sub__(self, o): return self._op(o, "-", lambda a, b: a - b)
    def __rsub__(self, o): return self._op(o, "-", lambda a, b: a - b, True)
    def __mul__(self, o): return self._op(o, "*", lambda a, b: a * b)
    def __rmul__(self, o): return self._op(o, "*", lambda a, b: a * b, True)
    def __truediv__(self, o): return self._op(o, "/", lambda a, b: a / b)
    def __neg__(self): return Ref(-self.value, f"-({self.expr})")
    def __repr__(self): return f"Ref({self.value:g}, {self.expr!r})"


class Params:
    """The parameter sheet: one row per parameter (A: name, B: value under its alias, C: note). P.NAME -> Ref."""

    def __init__(self, sheet, values):
        self.__dict__["sheet"] = sheet
        self.__dict__["_values"] = dict(values)

    def __getattr__(self, name):
        if name not in self._values:
            raise AttributeError(name)
        return Ref(self._values[name], f"{self.sheet.Name}.{name}")

    def set(self, name, value):
        """Change a parameter's cell (what a hand edit in the sheet does); recompute the document afterwards."""
        self._values[name] = float(value)
        self.sheet.set(self.sheet.getCellFromAlias(name), str(value))


def params(doc, values, name="Params"):
    """The sheet `name` with each parameter in its own row, aliased; values: {name: value or (value, note)}."""
    sh = doc.addObject("Spreadsheet::Sheet", name)
    sh.set("A1", "")
    plain = {}
    for i, (k, v) in enumerate(values.items(), start=1):
        val, note = (v if isinstance(v, tuple) else (v, ""))
        sh.set(f"A{i}", k)
        sh.set(f"B{i}", str(float(val)))
        try:
            sh.setAlias(f"B{i}", k)
        except ValueError as e:
            raise ValueError(f"params: {k!r} can't be a spreadsheet alias ({e}): FreeCAD refuses unit symbols (W, T, H, "
                             f"L, m, s, g ...) and names that read as a cell address (R1, AB12): use a longer name") from None
        if note:
            sh.set(f"C{i}", note)
        plain[k] = float(val)
    doc.recompute()
    return Params(sh, plain)


def frame(origin, u, v):
    """A sketch placement: the sketch's x along u, its y along v, its normal u x v, its origin at `origin`."""
    u, v = V(u), V(v)
    return FreeCAD.Placement(V(origin), FreeCAD.Rotation(u, v, u.cross(v), "ZXY"))


def _sketch(body, name, placement):
    sk = body.newObject("Sketcher::SketchObject", name)
    sk.MapMode = "Deactivated"
    sk.Placement = placement
    return sk


def _bind(sk, i, value, name=None):
    """Bind constraint i to a Ref's expression (a plain number stays a plain dimension)."""
    if name:
        sk.renameConstraint(i, name)
    if isinstance(value, Ref):
        sk.setExpression(f"Constraints[{i}]", value.expr)


def _distance(sk, kind, geo, pos, value, name=None):
    """DistanceX / DistanceY from the sketch origin to (geo, pos), signed, bound to value. A zero distance is a
    PointOnObject on the matching axis instead (the solver takes a 0 distance badly); bound to a Ref, the expression
    can't then move it off the axis, so a Ref whose value is 0 must stay 0."""
    if abs(_v(value)) < 1e-12:
        axis = -2 if kind == "DistanceX" else -1     # x = 0: on the V axis (-2); y = 0: on the H axis (-1)
        return sk.addConstraint(Sketcher.Constraint("PointOnObject", geo, pos, axis))
    i = sk.addConstraint(Sketcher.Constraint(kind, -1, 1, geo, pos, _v(value)))
    _bind(sk, i, value, name)
    return i


def outline(body, name, placement, corners):
    """A closed orthogonal outline, its corners counter-clockwise in the sketch, each ((x, y), r): x, y, r numbers or
    Refs; r None or 0 for a sharp corner. Fully constrained: each edge horizontal/vertical and placed by a distance
    from the origin, each round a radius tangent to both its edges."""
    pts = [V(_v(x), _v(y), 0) for (x, y), r in corners]
    n = len(pts)
    rs = [r for _, r in corners]
    for i in range(n):
        d = pts[(i + 1) % n] - pts[i]
        if not (abs(d.x) < 1e-9) ^ (abs(d.y) < 1e-9):
            raise ValueError(f"outline {name}: edge {i} is not horizontal or vertical: {pts[i]} -> {pts[(i + 1) % n]}")
    sk = _sketch(body, name, placement)
    ends = []      # per corner: (point the corner's incoming edge ends at, outgoing starts at, arc geo or None, in pos, out pos)
    arcs = []
    for i in range(n):
        a, c, b = pts[i - 1], pts[i], pts[(i + 1) % n]
        r = _v(rs[i]) if rs[i] else 0.0
        din = c - a; din.normalize()
        dout = b - c; dout.normalize()
        if r <= 0:
            ends.append([c, c, None, None, None])
            continue
        centre = c + (dout - din) * r
        p_in, p_out = c - din * r, c + dout * r
        left = din.cross(dout).z > 0                   # a left turn: convex in a counter-clockwise outline
        s, e = (p_in, p_out) if left else (p_out, p_in)
        a0 = math.atan2(s.y - centre.y, s.x - centre.x)
        a1 = math.atan2(e.y - centre.y, e.x - centre.x)
        while a1 <= a0:
            a1 += 2 * math.pi
        arc = Part.ArcOfCircle(Part.Circle(centre, V(0, 0, 1), r), a0, a1)
        ends.append([p_in, p_out, arc, 1 if left else 2, 2 if left else 1])
    geo_lines = []
    for i in range(n):
        p, q = ends[i][1], ends[(i + 1) % n][0]
        if (q - p).Length < 0.05:
            raise ValueError(f"outline {name}: edge {i} ({pts[i]} -> {pts[(i + 1) % n]}) is all rounds (or under 0.05 "
                             f"long between them): its length and both radii would have to agree exactly, so one of the "
                             f"three dimensions could no longer drive the sketch. Shrink a round to leave a straight.")
        geo_lines.append(sk.addGeometry(Part.LineSegment(p, q), False))
    for i in range(n):
        if ends[i][2] is not None:
            ends[i][2] = sk.addGeometry(ends[i][2], False)
    for i in range(n):
        line = geo_lines[i]
        horiz = abs(pts[(i + 1) % n].y - pts[i].y) < 1e-9
        kind, val = ("DistanceY", corners[i][0][1]) if horiz else ("DistanceX", corners[i][0][0])
        sk.addConstraint(Sketcher.Constraint("Horizontal" if horiz else "Vertical", line))
        _distance(sk, kind, line, 1, val, f"{name}_e{i}_{kind[-1].lower()}")
    for i in range(n):
        line_in, line_out = geo_lines[i - 1], geo_lines[i]
        arc, pin, pout = ends[i][2], ends[i][3], ends[i][4]
        if arc is None:
            sk.addConstraint(Sketcher.Constraint("Coincident", line_in, 2, line_out, 1))
            continue
        sk.addConstraint(Sketcher.Constraint("Tangent", line_in, 2, arc, pin))
        sk.addConstraint(Sketcher.Constraint("Tangent", arc, pout, line_out, 1))
        k = sk.addConstraint(Sketcher.Constraint("Radius", arc, _v(rs[i])))
        _bind(sk, k, rs[i], f"{name}_r{i}")
    return sk


def polygon(body, name, placement, corners):
    """A closed outline with edges at any angle, its corners counter-clockwise in the sketch, each ((x, y), r) as in
    outline(). Fully constrained: each corner is a construction point placed by its distances from the origin, each edge
    runs through its two corners, each round is a radius tangent to both its edges (so a corner's x and y stay on the
    sheet even where the round takes the corner itself off the outline)."""
    pts = [V(_v(x), _v(y), 0) for (x, y), r in corners]
    n = len(pts)
    if sum(pts[i].x * pts[(i + 1) % n].y - pts[(i + 1) % n].x * pts[i].y for i in range(n)) <= 0:
        raise ValueError(f"polygon {name}: the corners must run counter-clockwise in the sketch")
    rs = [r for _, r in corners]
    din = [(pts[i] - pts[i - 1]).normalize() for i in range(n)]
    dout = [din[(i + 1) % n] for i in range(n)]
    turn = [math.atan2(din[i].cross(dout[i]).z, din[i].dot(dout[i])) for i in range(n)]
    cut = [(_v(rs[i]) * math.tan(abs(turn[i]) / 2)) if rs[i] else 0.0 for i in range(n)]     # what each round takes off its edges
    for i in range(n):
        j = (i + 1) % n
        if abs(turn[i]) < 1e-6:
            raise ValueError(f"polygon {name}: corner {i} {pts[i]} lies on a straight line")
        if (pts[j] - pts[i]).Length - cut[i] - cut[j] < 0.05:
            raise ValueError(f"polygon {name}: edge {i} ({pts[i]} -> {pts[j]}) is all rounds (or under 0.05 long between "
                             f"them): shrink a round to leave a straight.")
    sk = _sketch(body, name, placement)
    lines = [sk.addGeometry(Part.LineSegment(pts[i] + dout[i] * cut[i], pts[(i + 1) % n] - dout[i] * cut[(i + 1) % n]), False)
             for i in range(n)]
    arcs = {}
    for i in range(n):
        if not cut[i]:
            continue
        r, left = _v(rs[i]), turn[i] > 0
        p_in, p_out = pts[i] - din[i] * cut[i], pts[i] + dout[i] * cut[i]
        centre = p_in + V(-din[i].y, din[i].x, 0) * (r if left else -r)
        s, e = (p_in, p_out) if left else (p_out, p_in)
        a0, a1 = (math.atan2(q.y - centre.y, q.x - centre.x) for q in (s, e))
        while a1 <= a0:
            a1 += 2 * math.pi
        arcs[i] = (sk.addGeometry(Part.ArcOfCircle(Part.Circle(centre, V(0, 0, 1), r), a0, a1), False), 1 if left else 2, 2 if left else 1)
    for i in range(n):
        line_in, line_out = lines[i - 1], lines[i]
        if i not in arcs:
            sk.addConstraint(Sketcher.Constraint("Coincident", line_in, 2, line_out, 1))
            geo, pos = line_out, 1
        else:
            geo, pos = sk.addGeometry(Part.Point(pts[i]), True), 1
            sk.addConstraint(Sketcher.Constraint("PointOnObject", geo, 1, line_in))
            sk.addConstraint(Sketcher.Constraint("PointOnObject", geo, 1, line_out))
            arc, pin, pout = arcs[i]
            sk.addConstraint(Sketcher.Constraint("Tangent", line_in, 2, arc, pin))
            sk.addConstraint(Sketcher.Constraint("Tangent", arc, pout, line_out, 1))
            _bind(sk, sk.addConstraint(Sketcher.Constraint("Radius", arc, _v(rs[i]))), rs[i], f"{name}_r{i}")
        _distance(sk, "DistanceX", geo, pos, corners[i][0][0], f"{name}_c{i}_x")
        _distance(sk, "DistanceY", geo, pos, corners[i][0][1], f"{name}_c{i}_y")
    return sk


def _turn(body, kind, sketch, name, angle):
    g = body.newObject(f"PartDesign::{kind}", name)
    g.Profile = sketch
    g.ReferenceAxis = (sketch, ["V_Axis"])
    if angle < 360.0:
        if hasattr(g, "SideType"): g.SideType = "Symmetric"       # 26.3
        else: g.Midplane = True
    g.Angle = angle
    sketch.Visibility = False
    return g


def groove(body, sketch, name=None, angle=360.0):
    """Cut the sketch revolved round its own vertical axis (the sketch's y axis, through its origin): a full turn, or
    `angle` degrees, half to each side of the sketch."""
    return _turn(body, "Groove", sketch, name or f"Groove_{sketch.Name}", angle)


def revolve(body, sketch, name=None, angle=360.0):
    """groove()'s opposite: the same turn, added."""
    return _turn(body, "Revolution", sketch, name or f"Revolve_{sketch.Name}", angle)


def boolean(body, tools, kind="Cut", name=None):
    """Cut (or Fuse, Common) whole bodies from this one, as a feature of its tree: for a cutter that needs shaping of
    its own first. Add it when `body` already has a solid."""
    b = body.newObject("PartDesign::Boolean", name or kind)
    b.Type = kind
    b.setObjects(tools)
    for t in tools: t.Visibility = False
    return b


def circles(body, name, placement, centres, r):
    """Circles at centres [(x, y)] (numbers or Refs), radius r (number or Ref; or a list, one per circle), fully
    constrained."""
    sk = _sketch(body, name, placement)
    radii = r if isinstance(r, (list, tuple)) else [r] * len(centres)
    for j, ((x, y), rr) in enumerate(zip(centres, radii)):
        g = sk.addGeometry(Part.Circle(V(_v(x), _v(y), 0), V(0, 0, 1), _v(rr)), False)
        _distance(sk, "DistanceX", g, 3, x, f"{name}_{j}_x")
        _distance(sk, "DistanceY", g, 3, y, f"{name}_{j}_y")
        k = sk.addConstraint(Sketcher.Constraint("Radius", g, _v(rr)))
        _bind(sk, k, rr, f"{name}_{j}_r")
    return sk


def pad(body, sketch, length, reversed=False, symmetric=False, name=None):
    """Pad the sketch along its normal by length (number or Ref; reversed: the other way; symmetric: length/2 each way)."""
    p = body.newObject("PartDesign::Pad", name or f"Pad_{sketch.Name}")
    p.Profile = sketch
    if symmetric:
        p.SideType = "Symmetric"
    p.Length = _v(length)
    if isinstance(length, Ref):
        p.setExpression("Length", length.expr)
    p.Reversed = reversed
    sketch.Visibility = False
    return p


def pocket(body, sketch, depth=None, reversed=False, name=None):
    """Pocket the sketch: through all both ways (depth None), or to depth (number or Ref) against its normal."""
    p = body.newObject("PartDesign::Pocket", name or f"Pocket_{sketch.Name}")
    p.Profile = sketch
    if depth is None:
        p.Type = "ThroughAll"
        p.SideType = "Symmetric"          # 26.3: Midplane is deprecated for SideType
    else:
        p.Type = "Length"
        p.Length = _v(depth)
        if isinstance(depth, Ref):
            p.setExpression("Length", depth.expr)
    p.Reversed = reversed
    sketch.Visibility = False
    return p
