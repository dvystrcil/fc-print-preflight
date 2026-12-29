# Tests for builtin_support.py (break-off supports, PRINT-RULES.md 9). Needs FreeCAD:
#
#   $APP freecadcmd $PWD/tests/test_builtin_support_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there). SPDX-License-Identifier: GPL-3.0-or-later
import json, os, sys, tempfile, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["PREFLIGHT_REPO"], "tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD, Part
from print_preflight import printer
from print_preflight.chain import builtin_support as bs, paramdoc as pd

V = FreeCAD.Vector; PROFILE = printer.profile(printer.START); NAMES = ["Arm", "Toe", "Hole"]; OUT = [(0, -1, 0), (0, -1, 0), (0, 0, -1)]


def part():
    """a block on the bed; an arm out of its side 6.03 up; a hole from the bed with a floor 8.1 up, a smaller one through it"""
    p = Part.makeBox(30, 20, 14).fuse(Part.makeBox(30, 12, 4, V(0, -12, 6.03)))
    return p.cut(Part.makeCylinder(4, 8.1, V(15, 10, 0))).cut(Part.makeCylinder(1.5, 20, V(15, 10, 0))).removeSplitter()


class Supports(unittest.TestCase):
    def setUp(self): self.prof = bs.profile(PROFILE); self.part = part(); self.docs = []
    def tearDown(self): [FreeCAD.closeDocument(d.Name) for d in self.docs]

    def build(self, prof=None, ax=6.0, ay=-9.0, tw=6.0, **k):
        d = FreeCAD.newDocument("t"); self.docs.append(d); P = pd.params(d, {"ARM_Z": 6.03, "HOLE_Z": 8.1, **bs.rows(prof or self.prof)})
        s = [bs.support(d, P, "Arm", "fins", ax, ay, P.ARM_Z, w=4.0, d=3.4, **k), bs.support(d, P, "Toe", "cube", 22.0, -9.0, P.ARM_Z, w=3.0, d=3.0, **k), bs.support(d, P, "Hole", "tube", 15.0, 10.0, P.HOLE_Z, w=tw, **k)]
        d.recompute(); return d, P, s

    def check(self, s, out=OUT, **k): return bs.check(self.part, [x.Shape for x in s], self.prof, out, NAMES, **k)

    # --- the printer's numbers
    def test_a_profile_from_printer_settings_is_enough(self):
        """Print Preflight's own profile says nothing about supports, so the numbers from PRINT-RULES.md stand in"""
        self.assertNotIn("support", PROFILE); self.assertEqual({k: self.prof[k] for k in ("gap_layers", "foot_layers", "fin_lines", "side_clear")}, dict(gap_layers=1, foot_layers=1, fin_lines=2, side_clear=0.5)); self.assertEqual(self.prof["fin"], 0.8)

    def test_a_profile_file_and_its_own_support_numbers_count(self):
        with tempfile.TemporaryDirectory() as t:
            f = os.path.join(t, "p.json"); json.dump({**PROFILE, "support": {"gap_layers": 2}}, open(f, "w")); p = bs.profile(f); self.assertEqual((p["gap_layers"], p["side_clear"]), (2, 0.5))

    def test_lines_side_by_side_overlap(self): self.assertAlmostEqual(bs.lines(4, self.prof), 1.61, 2); self.assertAlmostEqual(bs.lines(6, self.prof), 2.43, 2)

    # --- the three shapes
    def test_all_three_stand_right_under_the_part(self):
        d, P, s = self.build(); self.assertEqual(self.check(s), [])
        for x in s: self.assertTrue(x.Shape.isValid()); self.assertEqual(len(x.Shape.Solids), 1)
        for o in d.Objects:
            if o.isDerivedFrom("Sketcher::SketchObject"): self.assertTrue(o.FullyConstrained, o.Name)
        b = bs.boxes(s); self.assertEqual([x["name"] for x in b], ["Support_Arm", "Support_Toe", "Support_Hole"]); self.assertEqual(b[2]["max"][2], 7.9)

    def test_it_is_solid_so_its_top_is_closed(self):
        """over open walls the part's first layer sinks into the hollows, and a free end curls up. A lid over a hollow has a loop that hangs in air
        itself (seen in the slicer); solid, the slicer's own filling holds the top. Printed that way, 2026-12-27"""
        for x, area in zip(self.build()[2], (4.0 * 3.4, 3.0 * 3.0, 3.14159 * 9)):
            z = x.Shape.BoundBox.ZMax; b = x.Shape.BoundBox.Center; foot = 0.2
            for q in (foot + 0.1, z / 2, z - 0.02): self.assertAlmostEqual(x.Shape.common(Part.makeBox(99, 99, 0.01, V(b.x - 50, b.y - 50, q))).Volume / 0.01, area, 2, f"{x.Name} at {q:.2f}")

    def test_the_closed_top_follows_the_sheet(self):
        d, P, s = self.build(); P.set("HOLE_Z", 7.5); P.set("ARM_Z", 5.03); d.recompute()
        for x, top, area in ((s[2], 7.3, 3.14159 * 9), (s[0], 4.83, 13.6)):
            self.assertAlmostEqual(x.Shape.BoundBox.ZMax, top, 5); self.assertAlmostEqual(sum(f.Area for f in x.Shape.Faces if f.BoundBox.ZMin > top - 1e-5), area, 2)

    def test_an_open_top_can_be_kept_for_an_older_part_and_check_says_so(self):
        s = self.build(closed=False)[2]; q = self.check(s); self.assertEqual(len([x for x in q if "open" in x and "sinks" in x]), 3, q); self.assertEqual(self.check(s, closed=False), [])

    def test_the_example_in_the_readme_works_as_it_stands(self):
        import contextlib, io, types
        with open(os.path.join(HERE, "..", "README.md"), encoding="utf-8") as f: code = f.read().split("### Supports that break off")[1].split("```python\n")[1].split("```")[0]
        d = FreeCAD.newDocument("readme"); self.docs.append(d); said = io.StringIO(); p = Part.makeBox(30, 20, 14).fuse(Part.makeBox(30, 9, 4, V(0, -9, 6))).removeSplitter()
        gui = types.SimpleNamespace(Selection=types.SimpleNamespace(getSelection=lambda: [types.SimpleNamespace(Shape=p)]))
        with contextlib.redirect_stdout(said): exec(code, dict(App=types.SimpleNamespace(ActiveDocument=d), Gui=gui))
        self.assertIn("the support is good", said.getvalue())

    # --- what it refuses, and what check() catches
    def test_walls_with_no_room_between_them_are_refused(self):
        d = FreeCAD.newDocument("t"); self.docs.append(d); P = pd.params(d, bs.rows(self.prof))
        with self.assertRaisesRegex(ValueError, "1 mm between"): bs.support(d, P, "X", "tube", 0, 0, under=6.0, w=2.0, closed=False)
        bs.support(d, P, "Y", "tube", 0, 0, under=6.0, w=2.0)      # solid, there is nothing between

    def test_the_wrong_number_of_empty_layers(self):
        for n in (0, 2): q = self.check(self.build({**self.prof, "gap_layers": n})[2]); self.assertEqual(len([x for x in q if f"{n} empty layers" in x]), 3, q)

    def test_too_near_at_the_side(self):
        for kw, who in ((dict(ay=-2.0), "Arm"), (dict(tw=7.6), "Hole")): self.assertTrue(any("at the side" in x and who in x for x in self.check(self.build(**kw)[2])))

    def test_no_way_out(self): self.assertEqual(sum("can't come out" in x for x in self.check(self.build()[2], [(0, 1, 0), (0, -1, 0), (1, 0, 0)])), 2)
    def test_nothing_over_it(self): self.assertTrue(any("nothing of the part" in x for x in self.check(self.build(ay=-30.0)[2])))


s = unittest.defaultTestLoader.loadTestsFromTestCase(Supports)
try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(s).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
