# Tests for brace.py (break-off fins with teeth, PRINT-RULES.md 9). Needs FreeCAD:
#
#   $APP freecadcmd $PWD/tests/test_brace_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there). SPDX-License-Identifier: GPL-3.0-or-later
import os, sys, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["PREFLIGHT_REPO"], "tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD, Part
from shapely.geometry import box
from print_preflight import printer
from print_preflight.chain import brace, layers

V = FreeCAD.Vector; PROFILE = printer.profile(printer.START); H = 0.2; Y = V(0, 1, 0)


def wall(high=60):
    """the printed test: a wall two lines thick on a foot 8 wide"""
    return Part.makeBox(50, 8, 1.6, V(-25, -4, 0)).fuse(Part.makeBox(50, 0.8, high, V(-25, -0.4, 0))).removeSplitter()


def slope():
    """a block whose side leans out over the bed at 45 degrees"""
    return Part.Face(Part.makePolygon([V(-20, y, z) for y, z in ((-20, 0), (2, 0), (16, 14), (-20, 14), (-20, 0))])).extrude(V(40, 0, 0))


def cutter(sh): s = layers.Sliced(sh, V(0, 0, 1), PROFILE, 0.005); return lambda top: s.cut(round(top / H) - 1)
def apart(a, b, top): return cutter(a)(top).distance(cutter(b)(top))


class Brace(unittest.TestCase):
    def near(self, part, f, top): p, q = cutter(part), cutter(f); return [k for k in range(1, round(top / H) + 1) if p(k * H).distance(q(k * H)) < 0.3]

    def test_beside_an_upright_wall_only_the_top_layer_of_each_tooth_comes_near(self):
        a = wall(); f = brace.fin(a, V(12, 0, 0), Y, PROFILE, tops=[10, 18, 26]); self.assertTrue(f.isValid()); self.assertEqual(len(f.Solids), 1); self.assertEqual(self.near(a, f, 30), [50, 90, 130])
        for t in (10, 18, 26): self.assertAlmostEqual(apart(f, a, t), 0.06, 3)
        self.assertEqual(brace.check(a, [f], PROFILE), [])

    def test_beside_a_slope_too(self):
        a = slope(); f = brace.fin(a, V(0, 0, 0), Y, PROFILE, tops=[3.8, 7.8, 11.8], height=14); self.assertEqual(self.near(a, f, 14), [19, 39, 59]); self.assertAlmostEqual(apart(f, a, 7.8), 0.06, 3); self.assertEqual(brace.check(a, [f], PROFILE), [])

    def test_it_stands_by_itself_and_nothing_of_it_hangs(self):
        for a, kw in ((wall(), {}), (slope(), dict(height=14))):
            f = brace.fin(a, V(5, 0, 0), Y, PROFILE, **kw); b = f.BoundBox; self.assertAlmostEqual(b.ZMin, 0, 6); self.assertGreater(b.XLength, 15); at = cutter(f); below = at(H)
            for k in range(2, round(b.ZMax / H) + 1): now = at(k * H); over = now.difference(below.buffer(0.31)); self.assertLess(over.area, 0.01, f"layer {k} at {over.bounds}"); below = now

    def test_away_from_its_teeth_it_keeps_clear_of_the_part_and_its_foot(self):
        a = wall(); f = brace.fin(a, V(12, 0, 0), Y, PROFILE, tops=[40]); low = f.common(Part.makeBox(99, 99, 38, V(-50, -50, 0))); self.assertGreater(low.distToShape(a)[0], 0.95); self.assertLess(low.distToShape(a)[0], 1.1)

    def test_teeth_stand_closer_together_in_the_upper_half(self):
        t = brace.places(58, 0.2); self.assertEqual((t[-1], t[-2]), (58, 54)); self.assertEqual(sorted({round(b - a, 6) for a, b in zip(t, t[1:]) if a >= 29}), [4]); self.assertEqual({round(b - a, 6) for a, b in zip(t, t[1:]) if b < 29}, {8}); self.assertGreaterEqual(t[0], 3)
        for x in brace.places(57.3, 0.28): self.assertAlmostEqual(x / 0.28, round(x / 0.28), 6)      # whole layers

    def test_a_groove_down_its_outer_edge_for_the_seam(self):
        a = wall(); f = brace.fin(a, V(12, 0, 0), Y, PROFILE); s = cutter(f)(30); x0, y0, x1, y1 = s.bounds; mid = s.intersection(box(11.97, -50, 12.03, 99)).bounds[3]; self.assertGreater(y1 - mid, 0.35); self.assertLess(y1 - mid, 0.55); self.assertAlmostEqual(x1 - x0, brace.sizes(PROFILE)["fin"], 3)

    def test_it_can_look_any_way_and_stand_at_any_height(self):
        f = brace.fin(wall(), V(12, 0, 0), Y, PROFILE); put = FreeCAD.Placement(V(7, 8, 9), FreeCAD.Rotation(V(0, 0, 1), 30)); a = wall(); a.Placement = put
        g = brace.fin(a, put.multVec(V(12, 0, 0)), put.Rotation.multVec(Y), PROFILE); self.assertAlmostEqual(f.Volume, g.Volume, 2); self.assertAlmostEqual(g.BoundBox.ZMin, 9, 6); self.assertEqual(brace.check(a, [g], PROFILE), [])

    def test_a_place_where_it_cannot_work_is_refused_and_says_why(self):
        for part, at, out, kw, why in ((Part.makeCylinder(5, 40), V(0, 0, 0), Y, {}, "flat"), (wall(), V(80, 0, 0), Y, {}, "no part"), (wall(), V(12, 0, 0), V(0, 0, 1), {}, "sideways"), (wall(), V(12, 0, 0), Y, dict(tops=[2.0]), "foot"), (wall(), V(12, 0, 0), Y, dict(tops=[70]), "higher")):
            with self.assertRaises(ValueError) as e: brace.fin(part, at, out, PROFILE, **kw)
            self.assertIn(why, str(e.exception))

    def test_the_check_says_what_is_wrong(self):
        a = wall(); f = brace.fin(a, V(12, 0, 0), Y, PROFILE, tops=[10, 18]); said = lambda s: " ".join(brace.check(a, [s], PROFILE))
        self.assertIn("runs into", said(f.translated(V(0, -0.2, 0)))); self.assertIn("too near", said(f.translated(V(0, -0.05, 0)))); self.assertIn("holds nothing", said(f.translated(V(0, 0.4, 0)))); self.assertIn("bed", said(f.translated(V(0, 0, 0.4))))
        block = f.fuse(Part.makeBox(0.8, 1.5, 3, V(11.6, 0.46, 20))); self.assertIn("one above the other", said(block))
        g = brace.fin(a, V(8, 0, 0), Y, PROFILE, tops=[10]); self.assertIn("each other", " ".join(brace.check(a, [f, g], PROFILE)))

    def test_the_part_and_its_fins_go_to_the_slicer_as_one_shape(self):
        a = wall(); f = brace.fin(a, V(12, 0, 0), Y, PROFILE); c = brace.together(a, [f]); self.assertEqual(len(c.Solids), 2); self.assertAlmostEqual(c.Volume, a.Volume + f.Volume, 3)

    def test_the_example_in_the_readme_works(self):
        """pasted as it stands, with this wall selected"""
        import contextlib, io, tempfile, types
        with open(os.path.join(HERE, "..", "README.md"), encoding="utf-8") as f: code = f.read().split("### Fins that break off")[1].split("```python\n")[1].split("```")[0]
        d = FreeCAD.newDocument("readme"); said = io.StringIO()
        with tempfile.TemporaryDirectory() as t:
            app = types.SimpleNamespace(Vector=V, getUserAppDataDir=lambda: t + "/"); gui = types.SimpleNamespace(Selection=types.SimpleNamespace(getSelection=lambda: [types.SimpleNamespace(Shape=wall())]))
            with contextlib.redirect_stdout(said): exec(code, dict(App=app, Gui=gui))
            self.assertIn("the fins are good", said.getvalue()); self.assertGreater(os.path.getsize(t + "/part-with-fins.stl"), 10000)
        self.assertEqual(len(d.Objects), 1); FreeCAD.closeDocument(d.Name)


names = os.environ.get("BRACE_ONLY"); s = unittest.TestSuite(Brace(n) for n in names.split(",")) if names else unittest.defaultTestLoader.loadTestsFromTestCase(Brace)
try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(s).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
