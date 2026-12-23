# Tests for printcheck.py (the shared print check). Needs FreeCAD:
#
#   APP=/home/dan/FreeCAD/FreeCAD_26.3-Linux-x86_64.AppImage
#   $APP freecadcmd $PWD/platform/freecad-workbench/tests/test_printcheck_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there); the note's rules and the wall arithmetic are (test_printnote.py).
import math, os, sys, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else \
    os.path.join(os.environ.get("VT350_REPO", "/home/dan/Code/vt350"), "platform/freecad-workbench/tests")
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../../freecad")]
import FreeCAD, Part
from print_preflight.chain import printcheck as pk, printchamfer as pc, teardrop as td

V = FreeCAD.Vector
UP = V(0, 0, 1)
PROFILE = {"layer_height": 0.2, "chamfer": {"first_layer": 0.5, "top": 1.0, "top_step": 0.2},
           "teardrop": {"flank_deg": 50, "apex": 0.2, "overhang_deg": 45},
           "wall": {"line_outer": 0.42, "line_inner": 0.45, "min_lines": 2, "min_floor_layers": 3}}
NOTE = {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test"}
TD = dict(flank_deg=50.0, apex=0.2, overhang_deg=45.0)
CH = dict(bottom=0.5, top=1.0, step=0.2)


def block(): return Part.makeBox(30, 20, 20, V(-15, -10, 0))
def bored(r=2.75): return block().cut(Part.makeCylinder(r, 40, V(-20, 0, 10), V(1, 0, 0)))
def ready(s): return pc.chamfer(td.teardrop(s, UP, **TD)[0], UP, **CH)[0]


def pointed(r, deg):
    """the bore with a full point drawn by hand, flanks at deg from horizontal"""
    d = r / math.cos(math.radians(deg))
    return bored(r).cut(td.point(V(-20, 0, 10), V(1, 0, 0), UP, r, 40, d - r))


def rules(shape, note=NOTE): return sorted({f["rule"] for f in pk.check(shape, note, PROFILE)["fails"]})


class PrintCheck(unittest.TestCase):
    def test_a_prepared_part_passes(self):
        self.assertEqual(pk.check(ready(bored()), NOTE, PROFILE)["fails"], [])

    def test_sharp_bed_edges_fail(self):
        self.assertEqual(rules(td.teardrop(bored(), UP, **TD)[0]), ["bed"])

    def test_one_missed_bed_edge_fails_and_is_located(self):
        s = block(); es = [e for e in s.Edges if e.BoundBox.ZMax < 0.01 and e.BoundBox.YMin < 9]
        f = pk.check(s.makeChamfer(0.5, es), NOTE, PROFILE)["fails"]
        self.assertEqual([x["rule"] for x in f], ["bed"]); self.assertAlmostEqual(f[0]["at"][1], 10, places=1)

    def test_a_rounded_bed_edge_fails(self):
        s = block(); self.assertEqual(rules(s.makeFillet(2, [e for e in s.Edges if e.BoundBox.ZMax < 0.01])), ["bed"])

    def test_a_bed_chamfer_of_the_wrong_size_fails(self):
        s = block(); self.assertEqual(rules(s.makeChamfer(0.2, [e for e in s.Edges if e.BoundBox.ZMax < 0.01])), ["bed"])

    def test_an_edge_with_no_room_for_the_chamfer_is_a_warning(self):
        r = pk.check(pc.chamfer(Part.makeBox(30, 1.2, 10), UP, **CH)[0], NOTE, PROFILE)
        self.assertEqual(r["fails"], []); self.assertEqual(len([w for w in r["warns"] if w["rule"] == "bed"]), 4)

    def test_a_hole_in_the_bed_face_needs_no_chamfer(self):
        self.assertEqual(rules(ready(block().cut(Part.makeCylinder(3, 40, V(0, 0, -5), UP)))), [])

    def test_a_round_flat_bore_fails(self):
        self.assertEqual(rules(pc.chamfer(bored(), UP, **CH)[0]), ["bore"])

    def test_a_hand_drawn_steep_point_fails(self):
        for r, deg in ((2.75, 52), (2.75, 45), (1.2, 52), (5.0, 50)):
            f = pk.check(pc.chamfer(pointed(r, deg), UP, **CH)[0], NOTE, PROFILE)["fails"]
            self.assertEqual({x["rule"] for x in f}, {"bore"}, (r, deg, f)); self.assertIn("steep", f[0]["text"])

    def test_a_slot_above_a_bore_is_not_a_steep_point(self):
        s = bored().cut(Part.makeBox(40, 3, 20, V(-20, -1.5, 10)))
        self.assertNotIn("steep", " ".join(x["text"] for x in pk.check(ready(s), NOTE, PROFILE)["fails"]))

    def test_a_thin_wall_fails_and_a_two_line_wall_passes(self):
        def fin(t): return ready(block().fuse(Part.makeBox(30, t, 15, V(-15, 0, 20))))
        f = pk.check(fin(0.5), NOTE, PROFILE)["fails"]
        self.assertEqual({x["rule"] for x in f}, {"wall"}); self.assertAlmostEqual(f[0]["mm"], 0.5, places=1)
        self.assertEqual(rules(fin(0.85)), [])

    def test_a_small_thin_spot_beside_a_bore_is_found(self):
        s = block().cut(Part.makeCylinder(3, 40, V(11.7, 0, -5), UP))          # 0.3 left at X 15
        f = [x for x in pk.check(ready(s), NOTE, PROFILE)["fails"] if x["rule"] == "wall"]
        self.assertTrue(f); self.assertAlmostEqual(f[0]["mm"], 0.3, places=1); self.assertAlmostEqual(f[0]["at"][0], 14.85, places=1)

    def test_a_thin_floor_is_judged_in_layers(self):
        def tray(t): return ready(block().cut(Part.makeBox(24, 14, 30, V(-12, -7, t))))
        self.assertEqual(rules(tray(0.4)), ["wall"]); self.assertEqual(rules(tray(0.8)), [])

    def test_an_exception_in_the_note_excuses_that_place_only(self):
        s = pc.chamfer(bored(), UP, **CH)[0]
        at = pk.check(s, NOTE, PROFILE)["fails"][0]["at"]
        ex = lambda p: {**NOTE, "exceptions": [{"rule": "bore", "at": p, "why": "press fit"}]}
        self.assertEqual(rules(s, ex(list(at))), []); self.assertEqual(rules(s, ex([at[0], at[1] + 9, at[2]])), ["bore"])

    def test_the_notes_own_up_is_used(self):
        s = ready(bored()); s.rotate(V(0, 0, 0), V(1, 0, 0), 90)               # up is now -Y
        self.assertEqual(rules(s, {**NOTE, "up": [0, -1, 0]}), [])
        self.assertNotEqual(rules(s), [])

    def test_an_incomplete_note_fails(self):
        self.assertEqual(rules(ready(bored()), {"up": [0, 0, 1]}), ["note"])

    def test_sharp_inside_corners_are_reported_but_do_not_fail(self):
        r = pk.check(ready(block().cut(Part.makeBox(10, 10, 30, V(-5, -5, -1)))), NOTE, PROFILE)
        self.assertEqual(r["fails"], []); self.assertEqual(len([w for w in r["warns"] if w["rule"] == "corner"]), 4)

    def test_an_edge_that_cannot_be_divided_gives_its_ends(self):
        class E:                                                  # as OCC does on the picture-frame stand's rounds
            Vertexes = [Part.Vertex(1, 2, 3)]
            def discretize(self, n): raise Part.OCCError("Discretization of edge failed")
        self.assertEqual(pk._along(E()), [V(1, 2, 3)])

    def test_the_input_is_untouched(self):
        s = ready(bored()); v = s.Volume; pk.check(s, NOTE, PROFILE); self.assertEqual(s.Volume, v)


try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(PrintCheck)).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
