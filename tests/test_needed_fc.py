# Tests for what gets a treatment, and what is left alone (vt350#494): only what printing needs, only where there is room. Needs FreeCAD:
#
#   $APP freecadcmd $PWD/tests/test_needed_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there).
import os, sys, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["PREFLIGHT_REPO"], "tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD, Part
from print_preflight import noteform as nf, printer
from print_preflight.chain import prepare as pr, printcheck as pk, printchamfer as pc, teardrop as td

V = FreeCAD.Vector; UP = V(0, 0, 1); PROFILE = printer.profile(printer.START)
NOTE = {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test", "top_chamfer": "none"}
def cyl(r, z0, z1, x=0, y=0): return Part.makeCylinder(r, z1 - z0, V(x, y, z0))


def anvil(floor=0.6):
    """a post with a small raised key, and an upright bore that ends `floor` under the post's top: the part that showed the fault"""
    s = cyl(25, 0, 4).fuse(cyl(13, 0, 22)).fuse(cyl(3.5, 22, 23.6, 0, -6)).fuse(Part.makeBox(4.2, 5, 1.6, V(-2.1, -6, 22)))
    return s.cut(cyl(3.2, 0, 22 - floor)).removeSplitter()
def axis(sh): return sh.common(Part.makeLine(V(0, 0, 0), V(0, 0, 40))).Length
def tops(work): return [d for _, d, k in work["edges"] if k == "top"]
def roof(r): return [f for f in r["warns"] if "stays flat" in f["text"]]


class Needed(unittest.TestCase):
    def test_only_the_bed_side_gets_a_chamfer_unless_asked(self):
        new, did, work = pr.plan(anvil(), UP, NOTE, PROFILE); self.assertEqual(tops(work), []); self.assertGreater(did["bed_chamfers"], 0); self.assertEqual((did["top_chamfers"], did["left_sharp"]), (0, 0))
        self.assertAlmostEqual(new.BoundBox.ZMax, 23.6, 6); self.assertEqual(pk.check(new, NOTE, PROFILE)["fails"], [])

    def test_a_cone_without_room_is_left_out_and_said(self):
        new, did, work = pr.plan(anvil(), UP, NOTE, PROFILE); self.assertEqual((did["points"], work["points"]), (0, [])); self.assertAlmostEqual(axis(new), 0.6, 3)
        f, = roof(pk.check(new, NOTE, PROFILE)); self.assertIn("0.60", f["text"]); self.assertEqual([round(x, 1) for x in f["at"]], [0, 0, 21.4]); self.assertNotEqual(nf.finding(f, True).split("\n")[0], f["text"])

    def test_a_cone_with_room_is_still_made(self):
        for floor, n in ((3.0, 0), (4.2, 0), (5.0, 1)):       # the cone is 3.81 high, and 0.6 must stay over it
            new, did, _ = pr.plan(cyl(13, 0, 22).cut(cyl(3.2, 0, 22 - floor)), UP, NOTE, PROFILE); self.assertEqual(did["points"], n, floor); self.assertGreaterEqual(axis(new), 0.6); self.assertEqual(pk.check(new, NOTE, PROFILE)["fails"], [], floor); self.assertEqual(len(roof(pk.check(new, NOTE, PROFILE))), 1 - n)

    def test_a_screw_heads_recess_keeps_its_cone_when_there_is_room(self):
        for t, n in ((12, 1), (4.5, 0)):                      # recess 3 deep and 2.9 wide round a 1.7 hole: the cone is 1.43 high
            s = Part.makeBox(30, 30, t, V(-15, -15, 0)).cut(cyl(2.9, 0, 3)).cut(cyl(1.7, 0, t)); _, did, _ = pr.plan(s, UP, NOTE, PROFILE); self.assertEqual(did["points"], n, t)

    def test_an_exception_says_nothing_about_that_roof(self):
        n = dict(NOTE, exceptions=[dict(rule="bore", at=[0, 0, 10.7], why="magnets")]); new = pr.plan(anvil(), UP, n, PROFILE)[0]; self.assertEqual(roof(pk.check(new, n, PROFILE)), [])

    def test_one_size_goes_all_round_a_face(self):
        for choice in ("printer", "bed"):
            new, did, work = pr.plan(anvil(), UP, dict(NOTE, top_chamfer=choice), PROFILE); size = {}
            for e, d, k in work["edges"]:
                if k == "top": size.setdefault(round(e.BoundBox.ZMax, 3), set()).add(d)
            self.assertEqual(size[4.0], {did["top_chamfer"]["size"]}); self.assertEqual(size[22.0], size[4.0]); self.assertLessEqual(len(size.get(23.6, set())), 1, size); self.assertTrue(new.isValid())

    def test_an_edge_without_any_room_keeps_its_whole_face_sharp(self):
        fin = Part.makeBox(20, 0.5, 8); _, info = pc.chamfer(fin, UP, bottom=0.5, top=1.0, step=0.2, even=True); self.assertEqual(info["top"], 0)
        w = Part.makeBox(20, 2.5, 8); _, info = pc.chamfer(w, UP, bottom=0.5, top=1.0, step=0.2, even=True); self.assertEqual({d for _, d, k in info["applied"] if k == "top"}, {0.4})

    def test_other_projects_get_what_they_got(self):
        """the shared modules, called as before: every edge its own size, and the cone whatever is above it"""
        _, info = pc.chamfer(Part.makeBox(20, 2.5, 8), UP, bottom=0.5, top=1.0, step=0.2); self.assertEqual({d for _, d, k in info["applied"] if k == "top"}, {0.4, 0.6})
        new, _ = td.teardrop(anvil(), UP, 50.0, 0.2, 45.0); self.assertAlmostEqual(axis(new), 0, 3)

    def test_the_bed_edges_stay_as_they_were(self):
        for s in (anvil(), Part.makeBox(20, 2.5, 8)):
            a = pr.plan(s, UP, NOTE, PROFILE)[1]["bed_chamfers"]; b = pr.plan(s, UP, dict(NOTE, top_chamfer="printer"), PROFILE)[1]["bed_chamfers"]; self.assertEqual(a, b)


try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Needed)).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
