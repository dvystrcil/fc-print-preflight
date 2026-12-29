# Tests for paramdoc.py (a part as an editable FreeCAD history: a parameter sheet, constrained sketches, PartDesign features). Needs FreeCAD:
#
#   $APP freecadcmd $PWD/tests/test_paramdoc_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there). SPDX-License-Identifier: GPL-3.0-or-later
import math, os, sys, tempfile, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["PREFLIGHT_REPO"], "tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD
from print_preflight.chain import paramdoc as pd

V = FreeCAD.Vector
CUT = 1 - math.pi / 4          # a corner rounded by r loses (convex) or gains (concave) r^2 * CUT of area


def l_shape(P):
    """An L (counter-clockwise), corners as Refs, with a concave corner and a 0 coordinate: area 20*4 + 4*(10-4)."""
    return [((P.ZERO, P.ZERO), P.RAD_A), ((P.WID, P.ZERO), P.RAD_A), ((P.WID, P.THK), None), ((P.THK, P.THK), P.RAD_B),
            ((P.THK, P.HGT), P.RAD_A), ((P.ZERO, P.HGT), None)]


def l_area(w, t, h, r1, r2):
    return w * t + t * (h - t) - 3 * r1 * r1 * CUT + r2 * r2 * CUT


class Params(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("t_params")

    def tearDown(self):
        FreeCAD.closeDocument(self.doc.Name)

    def test_sheet_values_and_aliases(self):
        P = pd.params(self.doc, {"WID": (20.0, "width"), "THK": 4.0})
        self.doc.recompute()
        self.assertEqual(P.WID.value, 20.0)
        self.assertEqual(P.WID.expr, "Params.WID")
        self.assertEqual(float(P.sheet.get("WID")), 20.0)
        self.assertEqual(P.sheet.getAlias("B1"), "WID")

    def test_ref_arithmetic_keeps_value_and_expression(self):
        P = pd.params(self.doc, {"ALPHA": 3.0, "BETA": 2.0})
        r = -(P.ALPHA + P.BETA * 2) + 1
        self.assertAlmostEqual(r.value, -6.0)
        self.assertEqual(r.expr, "(-((Params.ALPHA) + ((Params.BETA) * (2)))) + (1)")
        self.assertAlmostEqual(eval(r.expr.replace("Params.", ""), {"ALPHA": 3.0, "BETA": 2.0}), -6.0)

    def test_a_unit_symbol_is_refused_by_name(self):
        # FreeCAD refuses W, T, H, L ... as aliases (watt, tesla, henry, litre): say which parameter and why
        with self.assertRaises(ValueError) as cm:
            pd.params(self.doc, {"OK_NAME": 1.0, "W": 2.0})
        self.assertIn("'W'", str(cm.exception))
        self.assertIn("unit", str(cm.exception))

    def test_set_changes_the_cell(self):
        P = pd.params(self.doc, {"ALPHA": 3.0})
        P.set("ALPHA", 5.0)
        self.doc.recompute()
        self.assertEqual(float(P.sheet.get("ALPHA")), 5.0)


class Sketches(unittest.TestCase):
    def setUp(self):
        self.doc = FreeCAD.newDocument("t_sketch")
        self.P = pd.params(self.doc, {"ZERO": 0.0, "WID": 20.0, "THK": 4.0, "HGT": 10.0, "RAD_A": 1.0, "RAD_B": 1.5, "LEN": 7.0,
                                      "CX": 12.0, "CY": 2.0, "CR": 1.0})
        self.body = self.doc.addObject("PartDesign::Body", "Body")

    def tearDown(self):
        if self.doc is not None:
            FreeCAD.closeDocument(self.doc.Name)

    def test_outline_is_fully_constrained_and_right(self):
        sk = pd.outline(self.body, "Outline", FreeCAD.Placement(), l_shape(self.P))
        self.doc.recompute()
        self.assertTrue(sk.FullyConstrained, f"DoF {sk.DoF}")
        self.assertEqual(list(sk.ConflictingConstraints), [])
        self.assertEqual(list(sk.RedundantConstraints), [])
        self.assertEqual(len(sk.Shape.Wires), 1)
        self.assertTrue(sk.Shape.Wires[0].isClosed())
        import Part
        self.assertAlmostEqual(Part.Face(sk.Shape.Wires[0]).Area, l_area(20, 4, 10, 1, 1.5), places=6)

    def test_an_edge_taken_whole_by_its_two_rounds_is_refused(self):
        # a 3 mm end with two 1.5 rounds: its length and both radii would have to agree, one dimension can't drive
        P = self.P
        with self.assertRaises(ValueError) as cm:
            pd.outline(self.body, "Bar", FreeCAD.Placement(), [((P.ZERO, P.ZERO), None), ((P.WID, P.ZERO), 1.5),
                                                               ((P.WID, 3.0), 1.5), ((P.ZERO, 3.0), None)])
        self.assertIn("edge 1", str(cm.exception))
        self.assertIn("Shrink a round", str(cm.exception))

    def test_a_short_straight_between_rounds_is_fine(self):
        P = self.P
        sk = pd.outline(self.body, "Bar", FreeCAD.Placement(), [((P.ZERO, P.ZERO), None), ((P.WID, P.ZERO), 1.45),
                                                                  ((P.WID, 3.0), 1.45), ((P.ZERO, 3.0), None)])
        self.doc.recompute()
        self.assertTrue(sk.FullyConstrained, f"DoF {sk.DoF}")
        import Part
        self.assertAlmostEqual(Part.Face(sk.Shape.Wires[0]).Area, 20 * 3 - 2 * 1.45 * 1.45 * CUT, places=6)

    def test_pad_follows_the_sheet(self):
        sk = pd.outline(self.body, "Outline", FreeCAD.Placement(), l_shape(self.P))
        pad = pd.pad(self.body, sk, self.P.LEN)
        self.doc.recompute()
        self.assertAlmostEqual(pad.Shape.Volume, l_area(20, 4, 10, 1, 1.5) * 7, places=4)
        self.P.set("WID", 25.0)
        self.P.set("RAD_B", 2.0)
        self.P.set("LEN", 9.0)
        self.doc.recompute()
        self.assertTrue(sk.FullyConstrained)
        self.assertAlmostEqual(pad.Shape.Volume, l_area(25, 4, 10, 1, 2.0) * 9, places=4)

    def test_sketch_in_another_plane(self):
        # the profile in the YZ plane, padded along +X: sketch x -> Y, sketch y -> Z
        pl = pd.frame(V(-5, 0, 0), V(0, 1, 0), V(0, 0, 1))
        sk = pd.outline(self.body, "Outline", pl, l_shape(self.P))
        pad = pd.pad(self.body, sk, self.P.LEN)
        self.doc.recompute()
        bb = pad.Shape.BoundBox
        self.assertAlmostEqual(bb.XMin, -5, places=6)
        self.assertAlmostEqual(bb.XMax, 2, places=6)
        self.assertAlmostEqual(bb.YMax, 20, places=6)
        self.assertAlmostEqual(bb.ZMax, 10, places=6)

    def test_symmetric_pad(self):
        sk = pd.outline(self.body, "Outline", pd.frame(V(0, 0, 0), V(0, 1, 0), V(0, 0, 1)), l_shape(self.P))
        pad = pd.pad(self.body, sk, self.P.LEN, symmetric=True)
        self.doc.recompute()
        self.assertAlmostEqual(pad.Shape.BoundBox.XMin, -3.5, places=6)
        self.assertAlmostEqual(pad.Shape.BoundBox.XMax, 3.5, places=6)

    def test_circles_pocket_through(self):
        sk = pd.outline(self.body, "Outline", FreeCAD.Placement(), l_shape(self.P))
        pad = pd.pad(self.body, sk, self.P.LEN)
        holes = pd.circles(self.body, "Holes", FreeCAD.Placement(), [(self.P.CX, self.P.CY), (self.P.CX + 4, self.P.CY)], self.P.CR)
        pocket = pd.pocket(self.body, holes)
        self.doc.recompute()
        self.assertTrue(holes.FullyConstrained, f"DoF {holes.DoF}")
        self.assertAlmostEqual(pocket.Shape.Volume, l_area(20, 4, 10, 1, 1.5) * 7 - 2 * math.pi * 7, places=4)
        self.assertIs(self.body.Tip, pocket)

    def test_saved_file_reopens_with_its_history(self):
        sk = pd.outline(self.body, "Outline", FreeCAD.Placement(), l_shape(self.P))
        pd.pad(self.body, sk, self.P.LEN)
        self.doc.recompute()
        path = os.path.join(tempfile.mkdtemp(), "t.FCStd")
        self.doc.saveAs(path)
        FreeCAD.closeDocument(self.doc.Name)
        self.doc = None
        d2 = FreeCAD.openDocument(path)
        try:
            d2.getObject("Params").set("LEN", "11")
            d2.recompute()
            self.assertAlmostEqual(d2.getObject("Body").Shape.Volume, l_area(20, 4, 10, 1, 1.5) * 11, places=4)
        finally:
            FreeCAD.closeDocument(d2.Name)


s = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in (Params, Sketches))
try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(s).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
