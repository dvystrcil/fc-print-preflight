# Tests for pads.py (places for stick-on pads, PRINT-RULES.md 6). Needs FreeCAD:
#
#   $APP freecadcmd $PWD/tests/test_pads_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there). SPDX-License-Identifier: GPL-3.0-or-later
import json, os, sys, tempfile, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["PREFLIGHT_REPO"], "tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD, Part
from print_preflight import printer
from print_preflight.chain import partchain as ch, prepare as pr, printcheck as pk, teardrop as td, treatment as tr

V = FreeCAD.Vector; PROFILE = printer.profile(printer.START); BED = [[12, 12, 0], [48, 12, 0], [12, 38, 0], [48, 38, 0]]; FRONT = [[12, 0, 10], [48, 0, 10]]
BLOCK = Part.makeBox(60, 50, 20); PLAIN = {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test", "top_chamfer": "none"}


def pads(at, **kw): return dict(PLAIN, pads=[dict(what="silicone feet", diameter=7.7, height=1.7, at=at)], **kw)


class Pads(unittest.TestCase):
    def setUp(self): self.t = tempfile.TemporaryDirectory()
    def tearDown(self):
        for n in list(FreeCAD.listDocuments()): FreeCAD.closeDocument(n)
        self.t.cleanup()

    def plan(self, note, sh=BLOCK): return pr.plan(sh, V(*note["up"]), note, PROFILE)
    def empty(self, sh, *p): return not td._solid_at(sh, V(*p))
    def said(self, sh, note): r = pk.check(sh, note, PROFILE); return [f["text"] for f in r["warns"] + r["fails"] if f["rule"] == "pad"]
    def doc(self, sh, turn=None):
        self.d = FreeCAD.newDocument("m"); self.d.UndoMode = 1; o = self.d.addObject("Part::Feature", "Solid"); o.Shape = sh; self.b = self.d.addObject("PartDesign::Body", "Body"); self.b.BaseFeature = o
        if turn: self.b.Placement = turn
        self.d.recompute(); return self.b
    def chain(self, note):
        c = os.path.join(self.t.name, "copy.FCStd"); self.d.saveCopy(c); r, = ch.run(c, lambda l, o: note, PROFILE, os.path.join(self.t.name, "out")); FreeCAD.setActiveDocument(self.d.Name); return r
    def features(self): return [o.Label for o in self.b.Group if o.isDerivedFrom("PartDesign::Feature")]

    def test_a_part_without_pads_stays_as_it_was(self):
        a, i, w = self.plan(PLAIN); self.assertEqual(w["pads"], []); self.assertFalse([k for k in i if "pad" in k]); self.assertEqual(self.said(a, PLAIN), [])

    def test_a_face_beside_the_bed_gets_a_recess_with_a_shallow_point(self):
        """the size that worked on the CYD mount: a pad of 7.7 x 1.7 in a recess of 8.5 x 1.0"""
        a, i, _ = self.plan(pads(FRONT)); self.assertEqual(i["pad_recesses"], 2); self.assertNotIn("pad_rings", i); self.assertEqual(i["points"], 0); self.assertTrue(a.isValid())
        for x, y, z in FRONT:
            self.assertTrue(self.empty(a, x, 0.95, z)); self.assertFalse(self.empty(a, x, 1.05, z)); self.assertTrue(self.empty(a, x + 4.2, 0.5, z)); self.assertFalse(self.empty(a, x + 4.3, 0.5, z))
            self.assertTrue(self.empty(a, x, 0.5, z + 4.35)); self.assertFalse(self.empty(a, x, 0.5, z + 4.5))
        r = pk.check(a, pads(FRONT), PROFILE); self.assertEqual((r["fails"], self.said(a, pads(FRONT))), ([], []))

    def test_the_face_on_the_bed_gets_a_ring_that_closes_by_itself(self):
        a, i, _ = self.plan(pads(BED)); self.assertEqual(i["pad_rings"], 4); self.assertNotIn("pad_recesses", i); self.assertTrue(a.isValid()); self.assertEqual(len(a.Solids), 1)
        for x, y, z in BED:
            self.assertFalse(self.empty(a, x, y, 0.05)); self.assertTrue(self.empty(a, x + 4.85, y, 0.3))      # the pad sits on the bed face itself, inside the ring
            self.assertFalse(self.empty(a, x + 4.85, y, 0.65)); self.assertFalse(self.empty(a, x + 4.85 + 0.35, y, 0.3)); self.assertFalse(self.empty(a, x + 4.85 - 0.35, y, 0.3))      # 45 degrees on both sides
        r = pk.check(a, pads(BED), PROFILE); self.assertEqual((r["fails"], r["warns"]), ([], []))

    def test_a_face_that_looks_up_gets_a_plain_recess(self):
        a, i, _ = self.plan(pads([[30, 25, 20]])); self.assertEqual(i["pad_recesses"], 1); self.assertTrue(self.empty(a, 30, 25, 19.05)); self.assertFalse(self.empty(a, 30, 25, 18.95)); self.assertFalse(self.empty(a, 30, 25 + 4.35, 19.5))

    def refused(self, at, why, sh=BLOCK, n=1):
        note = pads(at); a, i, w = self.plan(note, sh); t = [x for x, _ in w["no_place"]]; self.assertEqual(len([x for x in t if why in x]), n, t); return i, w

    def test_a_place_that_does_not_work_is_left_as_drawn_and_said(self):
        i, w = self.refused([[4, 12, 0]], "too near an edge"); self.assertEqual(w["pads"], []); self.refused([[12, 0, 5]], "too near an edge"); self.refused([[12, 12, -1]], "isn't on a flat face"); self.refused([[12, 12, 5]], "isn't on a flat face")
        self.refused([[12, 0, 10]], "too thin", Part.makeBox(60, 1.5, 20)); self.refused([[20, 20, 0], [27, 20, 0]], "too near another pad"); i, w = self.refused([[4, 12, 0], [30, 25, 0]], "too near an edge"); self.assertEqual(len(w["pads"]), 1)
        table = Part.makeBox(60, 50, 10, V(0, 0, 20)).fuse(Part.makeBox(20, 50, 20)).removeSplitter(); self.refused([[40, 25, 20]], "hangs", table)

    def test_the_reason_reaches_the_receipt_when_a_slope_hides_it(self):
        self.doc(Part.makeBox(60, 50, 10, V(0, 0, 20)).fuse(Part.makeBox(20, 50, 20)).removeSplitter()); r = self.chain(pads([[40, 25, 20]])); self.assertEqual(r["prepared"]["slopes"], 1); f, = [f for f in r["warns"] if f["rule"] == "pad"]; self.assertIn("hangs", f["text"])

    def test_a_hole_beside_it_counts_as_an_edge(self): self.refused([[12, 12, 0]], "too near an edge", BLOCK.cut(Part.makeCylinder(2, 20, V(19, 12, 0))))

    def test_a_part_that_would_tip_over_its_pads_is_said(self):
        near = [[8, 8, 0], [20, 8, 0], [8, 20, 0]]; a = self.plan(pads(near))[0]; self.assertTrue(any("tip" in t for t in self.said(a, pads(near)))); a = self.plan(pads(BED))[0]; self.assertFalse(self.said(a, pads(BED)))
        a = self.plan(pads(BED[:2]))[0]; self.assertFalse(self.said(a, pads(BED[:2])))      # two feet: the rest of the part stands on something else

    def test_a_part_checked_by_itself_says_when_its_recess_is_missing(self): self.assertTrue(any("isn't cut" in t for t in self.said(BLOCK, pads(FRONT))))

    def test_the_features_make_the_same_part_as_the_export(self):
        for turn, at, up in ((None, BED + FRONT, [0, 0, 1]), (FreeCAD.Placement(V(5, 6, 7), FreeCAD.Rotation(V(1, 0, 0), 90)), BED + FRONT, [0, -1, 0])):
            self.doc(BLOCK, turn); at = [list(turn.multVec(V(*p))) for p in at] if turn else at; n = dict(pads(at), up=up); r = self.chain(n); self.assertEqual(r["result"], "OK", r["fails"]); self.assertEqual((r["prepared"]["pad_rings"], r["prepared"]["pad_recesses"]), (4, 2)); self.assertEqual(r["warns"], [w for w in r["warns"] if w["rule"] == "source"])
            d = tr.apply(self.b, n, PROFILE); self.assertEqual(d["differs"], 0); self.assertEqual([x for x in d["made"] if x.startswith("Pad")], ["Pad ring", "Pad ring 2", "Pad ring 3", "Pad ring 4", "Pad recess", "Pad recess 2"]); self.assertTrue(d["made"][0].startswith("Pad"))
            self.assertTrue(all(o.FullyConstrained for o in self.b.Group if o.TypeId == "Sketcher::SketchObject")); q = self.chain(n); self.assertAlmostEqual(q["measured"]["volume"], r["measured"]["volume"], 2); self.assertEqual([w for w in q["warns"] if w["rule"] == "treatment"], [])
            tr.apply(self.b, n, PROFILE); self.assertEqual(self.features().count("Pad ring"), 1); tr.remove(self.b); self.assertFalse(tr.ours(self.b))

    def test_one_switched_off_stays_off_and_a_change_by_hand_is_known(self):
        self.doc(BLOCK); n = pads(FRONT); tr.apply(self.b, n, PROFILE); whole = self.b.Shape.Volume; f = next(o for o in self.b.Group if o.Label == "Pad recess 2"); f.Suppressed = True; self.d.recompute(); self.assertTrue(self.b.Shape.isValid())
        r = self.chain(n); self.assertEqual(r["prepared"]["pad_recesses"], 1); self.assertEqual([w for w in r["warns"] if w["rule"] == "pad"], []); self.assertGreater(self.b.Shape.Volume, whole); tr.apply(self.b, n, PROFILE); self.assertTrue(next(o for o in self.b.Group if o.Label == "Pad recess 2").Suppressed)
        sk = next(o for o in self.b.Group if o.Label == "Pad recess sketch"); i = next(i for i, c in enumerate(sk.Constraints) if c.Type == "Radius"); sk.setDatum(i, FreeCAD.Units.Quantity("4.3 mm")); self.d.recompute(); self.assertIn("Pad recess", tr.read(self.b)["edited"])

    def test_other_pads_later_make_the_project_out_of_date(self):
        self.doc(BLOCK); tr.apply(self.b, PLAIN, PROFILE); self.assertEqual(tr.look(self.b, PLAIN, PROFILE)["stale"], []); self.assertEqual(tr.look(self.b, pads(FRONT), PROFILE)["stale"], ["the answers in About Your Part changed"])


names = os.environ.get("PADS_ONLY"); s = unittest.TestSuite(Pads(n) for n in names.split(",")) if names else unittest.defaultTestLoader.loadTestsFromTestCase(Pads)
try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(s).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
