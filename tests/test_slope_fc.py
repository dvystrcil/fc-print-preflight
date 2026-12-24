# Tests for slope.py (material under an overhang, so that a part needs no support, vt350#453). Needs FreeCAD:
#
#   $APP freecadcmd $PWD/platform/freecad-workbench/tests/test_slope_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there).
import math, os, sys, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["VT350_REPO"], "platform/freecad-workbench/tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD, Part
from print_preflight import printer
from print_preflight.chain import layers, prepare as pr, printcheck as pk, slope as sl

V = FreeCAD.Vector; Z = V(0, 0, 1); T60 = math.tan(math.radians(60))
PROFILE = printer.profile(printer.START)
NOTE = {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test"}
WALL = Part.makeBox(5, 40, 40)                                       # its face at X 5 looks along +X


def arm(out=8, wide=10, high=5, z=25, y=15): return Part.makeBox(out + 1, wide, high, V(4, y, z))
def join(*s): return s[0].fuse(list(s[1:])).removeSplitter()


class Slopes(unittest.TestCase):
    def go(self, sh, up=Z, **k): new, made, left = sl.slope(sh, up, PROFILE, **k); self.assertTrue(new.isValid()); self.assertEqual(len(new.Solids), 1); return new, made, left
    def one(self, sh, volume, up=Z, near=0.05):
        """one slope, of this volume; nothing hangs any more"""
        new, made, left = self.go(sh, up); self.assertEqual((len(made), left), (1, [])); self.assertAlmostEqual(new.Volume - sh.Volume, volume, delta=near); self.assertEqual(layers.hanging(layers.Sliced(new, tuple(up), PROFILE), 1.0), []); self.assertEqual(self.go(new, up)[1:], ([], [])); return new, made[0]

    def test_an_arm_gets_a_slope_of_60_degrees_as_wide_as_itself(self):
        new, m = self.one(join(WALL, arm()), 8 * 8 * T60 / 2 * 10); b = new.cut(join(WALL, arm())).BoundBox
        for got, want in ((b.XMin, 5), (b.XMax, 13), (b.YMin, 15), (b.YMax, 25), (b.ZMax, 25), (b.ZMin, 25 - 8 * T60)): self.assertAlmostEqual(got, want, 3)
        self.assertEqual([round(x, 3) for x in m["centre"]], [13, 20, 25])

    def test_a_low_arm_gets_a_slope_that_stands_on_the_bed(self):
        new, _ = self.one(join(WALL, arm(z=6)), (8 + 8 - 6 / T60) / 2 * 6 * 10); self.assertAlmostEqual(new.BoundBox.ZMin, 0, 6)

    def test_a_slope_on_the_bed_passes_the_check_whichever_way_the_part_lies(self):
        """it meets the bed at 60 degrees exactly, the limit for a chamfer: the last digit decided, and the check refused the chamfer it then got (the owner's tree holder, on its sloped top)"""
        s = join(WALL, arm(z=6)); bad = {}
        for deg in range(0, 180, 7):
            turn = FreeCAD.Rotation(V(0.3, 1, 0.2), deg); t = s.copy(); t.Placement = FreeCAD.Placement(V(), turn); up = turn.multVec(Z); note = dict(NOTE, up=list(up)); new, did = pr.prepare(t, up, note, PROFILE); self.assertEqual(did["slopes"], 1)
            f = [f["text"] for f in pk.check(new, note, PROFILE)["fails"] if f["rule"] == "bed"]
            if f: bad[deg] = f
        self.assertEqual(bad, {})

    def test_a_round_standoff_gets_one_as_wide_as_the_standoff(self):
        """like the owner's chin: straight down from its widest place"""
        r, n = 3.0, 6.0; s = join(WALL, Part.makeCylinder(r, n + 1, V(4, 20, 25), V(1, 0, 0))); side = n * n * T60 / 2 * 2 * r + (2 * r * r - math.pi * r * r / 2) * n
        new, _ = self.one(s, side); b = new.cut(s).BoundBox; self.assertAlmostEqual(b.YLength, 6, 3); self.assertAlmostEqual(b.ZMax, 25, 2)

    def test_a_leaning_wall_with_a_standoff(self):
        """the ESP32 stand's own case: the plate leans back, and the standoff points up a little"""
        s = join(Part.makeBox(4, 40, 40), Part.makeCylinder(3, 6, V(3, 20, 25), V(1, 0, 0))); s.rotate(V(), V(0, 1, 0), -20); s = join(s, Part.makeBox(40, 40, 4, V(-20, 0, -1)))
        new, made, left = self.go(s); self.assertEqual((len(made), left), (1, [])); self.assertEqual(layers.hanging(layers.Sliced(new, (0, 0, 1), PROFILE), 1.0), []); self.assertAlmostEqual(new.cut(s).BoundBox.YLength, 6, 2)

    def test_any_print_direction_and_any_place_give_the_same(self):
        s = join(WALL, arm()); want = 8 * 8 * T60 / 2 * 10
        for a, b in ((V(1, 0, 0), 90), (V(1, 2, 3), 77), (V(0, 1, 0), 180)):
            t = s.copy(); t.rotate(V(3, 4, 5), a, b); t.translate(V(-20, 7, 90)); self.one(t, want, FreeCAD.Rotation(a, b).multVec(Z))

    def test_the_numbers_draw_the_same_solid(self):
        s = join(WALL, arm()); new, made, _ = self.go(s); self.assertAlmostEqual(s.fuse(sl.solid(made[0])).Volume, new.Volume, 6)

    def left(self, sh, why, **k):
        new, made, left = self.go(sh, **k); self.assertEqual(made, []); self.assertEqual(len(left), 1, left); self.assertIn(why, left[0]["why"]); self.assertGreater(left[0]["area"], 0); self.assertAlmostEqual(new.Volume, sh.Volume, 6); return left[0]

    def test_what_gets_no_slope_and_why(self):
        self.left(join(WALL, Part.makeBox(5, 40, 40, V(20, 0, 0)), Part.makeBox(17, 10, 5, V(4, 15, 25))), "held at both ends")
        self.left(join(WALL, arm()).cut(Part.makeCylinder(1.5, 20, V(9, 20, 20))), "close a hole")                         # a screw through the arm
        self.left(join(WALL, arm()).cut(Part.makeCylinder(1.5, 20, V(-5, 20, 18), V(1, 0, 0))), "has a hole")              # in the wall under it
        self.left(join(Part.makeCylinder(4, 30, V(20, 20, 0)), Part.makeCylinder(10, 4, V(20, 20, 30))), "more than one side")
        two = self.go(join(WALL, arm(), Part.makeBox(3, 10, 6, V(10, 15, 19))))[1:]; self.assertEqual((two[0], [q["why"] for q in two[1]]), ([], ["it is held at both ends", "there is nothing beside it to build from"]))      # a tip that starts in the air
        self.left(join(WALL, arm(out=3), Part.makeCylinder(5, 5, V(8, 20, 25))), "stick out")
        self.left(join(Part.makeBox(5, 4, 40, V(0, 18, 0)), arm()), "narrower")                                             # a wall narrower than the arm

    def test_what_already_prints_gets_nothing_and_no_words(self):
        for s in (WALL, join(WALL, arm(out=0.4)), WALL.cut(Part.makeCylinder(3, 20, V(-5, 20, 20), V(1, 0, 0))),
                  join(WALL, Part.Face(Part.makePolygon([V(4, 15, 30), V(13, 15, 30), V(4, 15, 20.9), V(4, 15, 30)])).extrude(V(0, 10, 0)))): self.assertEqual(self.go(s)[1:], ([], []))

    def test_a_screw_heads_recess_is_left_alone(self):
        s = Part.makeBox(22, 22, 10, V(-11, -11, 0)).cut(Part.makeCylinder(2.75, 12, V(0, 0, -1))).cut(Part.makeCylinder(4.75, 6.2, V(0, 0, -1))); self.left(s, "closed all round")

    def test_two_arms_get_two_and_one_can_be_left_out(self):
        s = join(WALL, arm(y=2), arm(y=28)); new, made, _ = self.go(s); self.assertEqual(len(made), 2); at = made[0]["centre"]
        new, one, left = self.go(s, exclude=lambda c: c.distanceToPoint(at) < 1); self.assertEqual((len(one), left), (1, []))

    def test_the_part_is_prepared_with_it_before_the_chamfers(self):
        s = join(WALL, arm()); up = V(0, 0, 1); new, did, work = pr.plan(s, up, NOTE, PROFILE); self.assertEqual(did["slopes"], 1); self.assertEqual(len(work["slopes"]), 1); self.assertGreater(new.Volume, s.Volume); at = list(map(float, work["slopes"][0]["centre"]))
        self.assertNotIn("slopes", pr.plan(s, up, dict(NOTE, exceptions=[dict(rule="slope", at=at, why="a lead runs here")]), PROFILE)[1]); self.assertNotIn("slopes", pr.plan(WALL, up, NOTE, PROFILE)[1])
        self.assertNotIn("slopes", pr.plan(s, up, NOTE, PROFILE, dict(slope="all"))[1])

    def test_an_arm_in_a_corner_between_two_walls_is_no_bridge(self):
        self.one(join(WALL, Part.makeBox(30, 5, 40), arm(y=4)), 8 * 8 * T60 / 2 * 9)


try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Slopes)).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
