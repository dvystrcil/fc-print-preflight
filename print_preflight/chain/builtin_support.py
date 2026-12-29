# SPDX-License-Identifier: GPL-3.0-or-later
"""Break-off supports: small bodies drawn beside a part, that stand on the bed, stop one empty layer under what they hold up, and snap off
by hand. The LAST choice: build the part up to the overhang first (PRINT-RULES.md 9). They are paramdoc sketches and pads on the part's own
parameter sheet, so they stay editable. For a tall thin wall, or a side that leans out, see brace.py.

  from print_preflight.chain import builtin_support as bs, paramdoc as pd
  prof = bs.profile("<your print profile>.json")
  P = pd.params(doc, {**my_values, **bs.rows(prof)})                      # adds LAYER, FIN_T, SUP_GAP ... to the sheet
  s = bs.support(doc, P, "Lip", "tube", x, y, under=P.LIP_Z, w=4.8)      # under: the height of the face it holds up
  s = bs.support(doc, P, "Arm", "fins", x, y, under=3.8, w=3.0, d=2.6)   # a U, open towards -Y (turn: 90, 180, 270)
  s = bs.support(doc, P, "Toe", "cube", x, y, under=2.7, w=2.6, d=3.0)   # a small cube
  doc.recompute(); problems = bs.check(part_shape, [s.Shape], prof, out=(0, -1, 0))

The part is in its print frame: Z up, the bed at Z = 0. x, y is the middle of the support. Numbers or sheet Refs both work.
It is drawn solid: the slicer fills it loosely and closes its top, and the part's first layer lies flat on that. closed=False draws the bare
walls, open at the top, for a curve or an edge that comes down to a line, or a part that was printed that way. Over a flat underside that layer sinks into the hollows.
check() returns a list of problems, [] when it is right. boxes([...]) gives [{"name", "min", "max"}] for a wall check to skip.
Export the part and its supports as one compound and slice that with automatic supports off.
"""
import json, math
import FreeCAD, Part
from shapely.geometry import Polygon
from shapely.ops import unary_union
from . import paramdoc as pd
V = FreeCAD.Vector; OPENING = 1.0      # mm: the widest opening the first layer of the part may be laid over
KINDS = ("tube", "fins", "cube")
USUAL = dict(gap_layers=1, foot_layers=1, fin_lines=2, side_clear=0.5)      # PRINT-RULES.md 9


def lines(n, prof):
    """what n (2, 4, 6 ...) wall lines side by side come to: neighbours overlap by layer x (1 - pi/4)"""
    o, i, lap = prof["line_outer"], prof["line_inner"], prof["layer"] * (1 - math.pi / 4)
    return 2 * o - lap if n == 2 else 2 * o - lap + (n - 2) * (i - lap)


def profile(p):
    """the numbers support() and check() use, from a print profile: the file, or what printer.profile() gives. Its "support" may be missing, or name only some"""
    if not isinstance(p, dict):
        with open(p, encoding="utf-8") as f: p = json.load(f)
    d, s, w = p, {**USUAL, **p.get("support", {})}, p["wall"]
    p = dict(layer=d["layer_height"], line_outer=w["line_outer"], line_inner=w["line_inner"], **{k: s[k] for k in ("gap_layers", "foot_layers", "fin_lines", "side_clear")})
    p["fin"] = math.ceil(lines(p["fin_lines"], p) * 100 - 1e-6) / 100 if p["fin_lines"] > 1 else p["line_outer"]
    return p


def rows(prof):
    """the sheet rows support() reads"""
    return {"LAYER": (prof["layer"], "slicer: layer height"), "FIN_T": (prof["fin"], f"support fins: {prof['fin_lines']} lines"),
            "SUP_GAP": (prof["gap_layers"], "empty layers between a support and the part"), "SUP_FOOT_N": (prof["foot_layers"], "support foot, layers"),
            "SUP_FOOT_W": (0.5, "support foot, wider than the fins by this")}


def _place(sk, x, y, z=None):
    for k, r in (("x", x), ("y", y), ("z", z)):
        if isinstance(r, pd.Ref): sk.setExpression(f"Placement.Base.{k}", r.expr)
    return sk


def support(doc, P, name, kind, x, y, under, w, d=None, turn=0, foot=None, closed=True):
    """a body Support_<name>: w x d outside (a tube: w its diameter), standing at x, y under a face `under` high. foot: how much
    wider than the fins its foot is, each side (default the sheet's SUP_FOOT_W). closed: drawn solid, for a flat underside; False: bare walls."""
    if kind not in KINDS: raise ValueError(f"support {name}: kind {kind!r}, not one of {KINDS}")
    d = w if d is None else d; t, top = P.FIN_T, under - P.LAYER * P.SUP_GAP; grow = P.SUP_FOOT_W if foot is None else foot
    if not closed and min(pd._v(w), pd._v(d)) < 2 * t.value + 1.0: raise ValueError(f"support {name}: {pd._v(w):g} x {pd._v(d):g} leaves under 1 mm between {t.value:g} fins")
    b = doc.addObject("PartDesign::Body", "Support_" + name); a = math.radians(turn); u, v = V(math.cos(a), math.sin(a), 0), V(-math.sin(a), math.cos(a), 0)
    fr = lambda z=0.0: pd.frame(V(pd._v(x), pd._v(y), pd._v(z)), u, v); rect = lambda x0, y0, x1, y1: [((x0, y0), None), ((x1, y0), None), ((x1, y1), None), ((x0, y1), None)]
    W, D = w / 2, d / 2
    if kind == "tube":
        pd.pad(b, _place(pd.circles(b, name + "Tube", fr(), [(0.0, 0.0)] * (1 if closed else 2), [W] if closed else [W, W - t]), x, y), top, name=f"Pad_{name}Tube")
        if not closed: pd.pad(b, _place(pd.outline(b, name + "Web", fr(), rect(-(W - t / 2), -(t / 2), W - t / 2, t / 2)), x, y), top, name=f"Pad_{name}Web")
        ft = pd.circles(b, name + "Foot", fr(), [(0.0, 0.0)], W + grow)
    else:
        if closed: pd.pad(b, _place(pd.outline(b, name + "Block", fr(), rect(-W, -D, W, D)), x, y), top, name=f"Pad_{name}Block")
        elif kind == "fins":       # a U: its back along +y, open towards -y
            c = [((-W, -D), None), ((t - W, -D), None), ((t - W, D - t), None), ((W - t, D - t), None), ((W - t, -D), None), ((W, -D), None), ((W, D), None), ((-W, D), None)]
            pd.pad(b, _place(pd.outline(b, name + "Fins", fr(), c), x, y), top, name=f"Pad_{name}Fins")
        else:
            pd.pad(b, _place(pd.outline(b, name + "Cube", fr(), rect(-W, -D, W, D)), x, y), top, name=f"Pad_{name}Cube")
            pd.pocket(b, _place(pd.outline(b, name + "Core", fr(), rect(t - W, t - D, W - t, D - t)), x, y), name=f"Cut_{name}Core")
        ft = pd.outline(b, name + "Foot", fr(), rect(-W - grow, -D - grow, W + grow, D + grow))
    pd.pad(b, _place(ft, x, y), P.LAYER * P.SUP_FOOT_N, name=f"Pad_{name}Foot")
    return b


def _tops(s, step=0.4):
    """points on a support's highest faces"""
    z = s.BoundBox.ZMax; P = []
    for f in s.Faces:
        if abs(f.BoundBox.ZMin - z) > 1e-6: continue
        b = f.BoundBox; nx, ny = max(2, int(b.XLength / step)), max(2, int(b.YLength / step))
        P += [q for i in range(nx + 1) for j in range(ny + 1) for q in [V(b.XMin + b.XLength * i / nx, b.YMin + b.YLength * j / ny, z)] if f.isInside(q, 1e-6, False)]
    return P


def opening(s):
    """is there room for a disc of OPENING mm in a support's top, between or beside its walls?"""
    z = s.BoundBox.ZMax; line = lambda w: [(p.x, p.y) for p in w.discretize(Deflection=0.01)]
    top = unary_union([Polygon(line(f.OuterWire), [line(w) for w in f.Wires if not w.isSame(f.OuterWire)]) for f in s.Faces if f.BoundBox.ZMin > z - 1e-6])
    return not top.convex_hull.difference(top).buffer(-OPENING / 2 - 0.01).is_empty


def empty_layers(part, s, prof):
    """over each point of the support's top, how many layers print neither support nor part. The slicer cuts each layer at its middle."""
    h = prof["layer"]; k0 = math.ceil(s.BoundBox.ZMax / h - 0.5 - 1e-6); out = []
    for q in _tops(s):
        c = part.common(Part.makeLine(q, V(q.x, q.y, part.BoundBox.ZMax + 1)))
        if c.Vertexes: out.append(math.ceil(min(v.Z for v in c.Vertexes) / h - 0.5 - 1e-6) - k0)
    return out


def check(part, supports, prof, out=(0, 0, -1), names=None, side=None, closed=True):
    """problems with these supports under this part, [] = none. out: the direction each one leaves in (one, or a list).
    closed=False: an open top is meant"""
    bad = []; bed = part.BoundBox.ZMin; h = prof["layer"]; side = prof["side_clear"] if side is None else side
    outs = [V(*o) for o in (out if isinstance(out, list) else [out] * len(supports))]
    for i, (s, o) in enumerate(zip(supports, outs)):
        n = names[i] if names else f"support {i + 1}"; b = s.BoundBox; say = lambda m: bad.append(f"{n}: {m}")
        if not s.isValid() or len(s.Solids) != 1: say("not one valid solid"); continue
        if abs(b.ZMin - bed) > 1e-4: say(f"stands at Z {b.ZMin:.2f}, not on the bed"); continue
        e = empty_layers(part, s, prof)
        if not e: say("nothing of the part is over it"); continue
        if min(e) != prof["gap_layers"]: say(f"{min(e)} empty layers under the part, not {prof['gap_layers']}")
        if closed and opening(s): say(f"its top is open for more than {OPENING:g} mm: the part's first layer sinks in there")
        # beside it: the fins below their top layer, clear of the part all round
        fins = s.common(Part.makeBox(b.XLength + 2, b.YLength + 2, b.ZLength - side, V(b.XMin - 1, b.YMin - 1, b.ZMin + h * prof["foot_layers"] + 1e-3)).common(Part.makeBox(1e3, 1e3, b.ZLength - side, V(b.Center.x - 500, b.Center.y - 500, bed))))
        g = fins.distToShape(part)[0]
        if g < side - 1e-3: say(f"only {g:.2f} mm from the part at the side, not {side}")
        if s.distToShape(part)[0] < 0.1: say("touches the part")
        o.normalize(); far = max(part.BoundBox.DiagonalLength, 1); hit = 0.0
        for k in range(1, 13):
            t = b.ZLength * k / 6 if abs(o.z) > 0.9 else far * k / 24
            m = s.copy(); m.translate(o * t); hit = max(hit, m.common(part).Volume)
        if hit > 1e-3: say(f"can't come out along ({o.x:g}, {o.y:g}, {o.z:g}): the part is in the way ({hit:.2f} mm3)")
    return bad


def boxes(bodies):
    """[{"name", "min", "max"}] of each support, in the coordinates of its shape"""
    q = [(getattr(b, "Name", f"support {i + 1}"), getattr(b, "Shape", b).BoundBox) for i, b in enumerate(bodies)]
    return [{"name": n, "min": [round(c, 3) for c in (b.XMin, b.YMin, b.ZMin)], "max": [round(c, 3) for c in (b.XMax, b.YMax, b.ZMax)]} for n, b in q]
