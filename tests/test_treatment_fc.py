# Tests for treatment.py (the points and print chamfers as features in the project itself, vt350#453). Needs FreeCAD:
#
#   $APP freecadcmd $PWD/tests/test_treatment_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there). It never loads the workbench: what it opens, a person without it can open.
import json, os, shutil, sys, tempfile, traceback, unittest, zipfile

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["PREFLIGHT_REPO"], "tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD, Part
from print_preflight import printer
from print_preflight.chain import partchain as ch, prepare as pr, receipt as rc, treatment as tr

V = FreeCAD.Vector
PROFILE = printer.profile(printer.START); NOTE = rc.load(os.path.join(HERE, "../example/wall-hook.print.json"))
PLAIN = {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test", "top_chamfer": "printer"}
NAMES = ["Pointed relief", "Bed chamfer", "Top chamfer"]


class Treat(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(); self.p = os.path.join(self.t.name, "hook.FCStd"); shutil.copy(os.path.join(HERE, "../example/wall-hook.FCStd"), self.p); self.open()

    def tearDown(self):
        for n in list(FreeCAD.listDocuments()): FreeCAD.closeDocument(n)
        self.t.cleanup()

    def open(self):
        for n in list(FreeCAD.listDocuments()): FreeCAD.closeDocument(n)
        self.doc = FreeCAD.openDocument(self.p); self.doc.UndoMode = 1; self.b = next(o for o in self.doc.Objects if o.TypeId == "PartDesign::Body"); return self.doc

    def f(self, label): return next(o for o in self.b.Group if o.Label == label)
    def solids(self): return [o.Label for o in self.b.Group if o.isDerivedFrom("PartDesign::Feature")]
    def set(self, alias, v): s = self.doc.getObject("Params"); s.set(s.getCellFromAlias(alias), str(v)); self.doc.recompute()
    def apply(self, note=NOTE, profile=PROFILE, **kw): return tr.apply(self.b, note, profile, **kw)
    def chain(self, note=NOTE, profile=PROFILE):
        c = os.path.join(self.t.name, "copy.FCStd"); self.doc.saveCopy(c); r, = ch.run(c, lambda l, o: note, profile, os.path.join(self.t.name, "out")); FreeCAD.setActiveDocument(self.doc.Name); return r
    def said(self, r): return " | ".join(w["text"] for w in r["warns"] if w["rule"] == "treatment")
    def same(self, a, b, stl=False):
        """the same receipt but for the project's checksum. The STL's own is compared only for the example as drawn: after an edit
        FreeCAD's sketch solver differs in a last digit from run to run, with or without a treatment"""
        cut = ("project_sha256",) if stl else ("project_sha256", "stl_sha256"); self.assertEqual({k: v for k, v in a.items() if k not in cut}, {k: v for k, v in b.items() if k not in cut})

    def test_it_adds_plain_features_that_make_the_same_part_and_export(self):
        plain = self.chain(); before = self.solids(); self.assertEqual(self.apply()["made"], NAMES); self.assertEqual(self.solids(), before + NAMES); self.assertEqual(self.b.Tip.Label, "Top chamfer")
        self.assertAlmostEqual(self.b.Shape.Volume, plain["measured"]["volume"], 3); self.same(plain, self.chain(), stl=True)
        self.assertEqual({o.TypeId for o in self.b.Group if tr.mark(o)}, {"Sketcher::SketchObject", "PartDesign::Pocket", "PartDesign::Chamfer"}); self.assertFalse([o for o in self.b.Group if hasattr(o, "Proxy")])
        self.assertTrue(all(o.FullyConstrained for o in self.b.Group if o.TypeId == "Sketcher::SketchObject"))

    def test_one_undo_takes_it_all_away_and_the_file_is_not_saved(self):
        raw = open(self.p, "rb").read(); names = [o.Name for o in self.doc.Objects]; v = self.b.Shape.Volume; n = self.doc.UndoCount; self.apply(); self.assertEqual(self.doc.UndoCount, n + 1); self.assertEqual(open(self.p, "rb").read(), raw)
        self.doc.undo(); self.assertEqual([o.Name for o in self.doc.Objects], names); self.assertAlmostEqual(self.b.Shape.Volume, v, 6); self.assertEqual(self.b.Tip.Label, self.solids()[-1])

    def test_again_replaces_it_and_never_stacks(self):
        self.apply(); v = self.b.Shape.Volume; self.apply(); self.assertEqual(self.solids()[-3:], NAMES); self.assertEqual(len(self.solids()), 5); self.assertAlmostEqual(self.b.Shape.Volume, v, 6)
        n = dict(NOTE, top_chamfer="bed"); self.apply(n); self.assertEqual(len(self.solids()), 5); self.assertEqual(self.f("Top chamfer").Size.Value, 0.5); self.assertAlmostEqual(self.b.Shape.Volume, self.chain(n)["measured"]["volume"], 3)      # the 1.0 mm ones are gone, not under it

    def test_without_a_top_chamfer_only_the_rest_is_added_and_a_renewal_takes_the_old_one_out(self):
        n = dict(NOTE, top_chamfer="none"); old = {k: v for k, v in NOTE.items() if k != "top_chamfer"}; self.apply(); self.assertEqual(self.solids()[-3:], NAMES)
        self.assertIn("the answers in About Your Part changed", self.said(self.chain(n))); self.assertIn("says nothing about top chamfers", self.said(self.chain(old)))
        self.assertEqual(self.apply(n)["made"], NAMES[:2]); self.assertEqual(self.solids()[-2:], NAMES[:2]); self.assertNotIn("Top chamfer", self.solids()); r = self.chain(n); self.assertEqual(self.said(r), ""); self.assertAlmostEqual(self.b.Shape.Volume, r["measured"]["volume"], 3)

    def test_a_project_with_the_older_name_is_known_and_renewed(self):
        """the feature was called "Hole points" until 2026-12-24. The mark on it says what it is, not its label"""
        now = pr.ROLES["points"]; pr.ROLES["points"] = "Hole points"
        try: self.apply()
        finally: pr.ROLES["points"] = now
        self.doc.save(); self.open(); self.assertIn("Hole points", self.solids()); n = len(self.solids()); v = self.b.Shape.Volume; r = self.chain(); self.assertEqual(self.said(r), ""); self.assertAlmostEqual(r["measured"]["volume"], v, 3)
        self.f("Hole points").Suppressed = True; self.doc.recompute(); self.assertIn("Hole points is switched off", self.said(self.chain())); self.assertEqual(self.apply()["off"], ["Pointed relief"])
        self.assertEqual(self.solids()[-3:], NAMES); self.assertEqual(len(self.solids()), n); self.f("Pointed relief").Suppressed = False; self.doc.recompute(); self.assertAlmostEqual(self.b.Shape.Volume, v, 6)

    def plain(self):
        """the saved file opens in a FreeCAD without this code: only FreeCAD's own object types, and no Python of ours named in it"""
        self.assertFalse([o.Name for o in self.doc.Objects if "Python" in o.TypeId or hasattr(o, "Proxy")])
        with zipfile.ZipFile(self.p) as z: self.assertNotRegex(z.read("Document.xml").decode(), r"print_preflight|FeaturePython|<Python")

    def test_a_reopened_file_follows_an_edit_and_a_renewal_equals_a_fresh_start(self):
        self.set("WIDE", 20); self.set("THICK", 7); fresh = self.chain(); self.open(); self.apply(); self.doc.save(); self.open(); self.plain()
        self.set("WIDE", 20); self.assertFalse([o.Label for o in self.doc.Objects if not o.isValid()]); self.set("THICK", 7); self.assertFalse([o.Label for o in self.doc.Objects if not o.isValid()])
        r = self.chain(); self.assertIn("the shape changed", self.said(r)); self.assertEqual(r["measured"], fresh["measured"]); self.apply(); self.same(fresh, self.chain()); self.assertAlmostEqual(self.b.Shape.Volume, fresh["measured"]["volume"], 3)

    def test_a_change_in_the_note_or_the_printer_is_out_of_date(self):
        self.apply(); self.assertEqual(self.said(self.chain()), ""); self.assertIn("the answers in About Your Part changed", self.said(self.chain(dict(NOTE, top_chamfer="bed")))); self.assertEqual(self.said(self.chain(dict(NOTE, why_up="other words"))), "")
        p = json.loads(json.dumps(PROFILE)); p["chamfer"]["top"] = 0.8; self.assertIn("the printer's numbers changed", self.said(self.chain(profile=p)))

    def test_another_print_direction_moves_everything(self):
        self.apply(); n = dict(NOTE, up=[-1, 0, 0]); self.assertIn("the answers in About Your Part changed", self.said(self.chain(n))); self.apply(n); r = self.chain(n); self.assertEqual(self.said(r), ""); self.assertAlmostEqual(self.b.Shape.Volume, r["measured"]["volume"], 3)
        self.doc.undo(); self.doc.undo(); self.same(r, self.chain(n))

    def test_a_feature_that_is_switched_off_stays_off(self):
        whole = self.chain()
        for name in NAMES:
            self.open(); self.apply(); self.f(name).Suppressed = True; self.doc.recompute(); r = self.chain(); self.assertIn(f"{name} is switched off", self.said(r)); self.assertEqual(r["result"], "OK", r["fails"]); self.assertGreater(r["measured"]["volume"], whole["measured"]["volume"] + 0.5)
            self.assertAlmostEqual(self.b.Shape.Volume, r["measured"]["volume"], 3); self.apply(); self.assertEqual([o.Label for o in self.b.Group if getattr(o, "Suppressed", False)], [name]); self.same(r, self.chain())
            self.f(name).Suppressed = False; self.doc.recompute(); self.same(whole, self.chain())

    def test_a_hand_edit_is_kept_until_the_person_agrees(self):
        self.apply(); self.f("Bed chamfer").Size = 0.7; self.doc.recompute(); v = self.b.Shape.Volume; r = self.chain(); self.assertIn("Bed chamfer was changed by hand", self.said(r)); self.assertAlmostEqual(r["measured"]["volume"], v, 3)
        with self.assertRaises(tr.Ask) as e: self.apply()
        self.assertIn("Bed chamfer", str(e.exception)); self.assertAlmostEqual(self.b.Shape.Volume, v, 6); self.apply(replace=True); self.assertEqual(self.said(self.chain()), ""); self.assertEqual(self.f("Bed chamfer").Size.Value, 0.5)

    def test_other_edges_and_a_moved_point_are_hand_edits_too(self):
        self.apply(); c = self.f("Top chamfer"); c.Base = (c.Base[0], c.Base[1][:-1]); self.doc.recompute(); self.assertRaises(tr.Ask, self.apply)
        self.doc.undo(); self.open(); self.apply(); sk = self.f("Pointed relief").Profile[0]; i = next(i for i, k in enumerate(sk.Constraints) if k.Type == "DistanceY" and k.Value > 2); sk.setDatum(i, 2.6); self.doc.recompute(); self.assertRaises(tr.Ask, self.apply)

    def test_a_moved_feature_is_used_where_it_is_and_asked_about(self):
        self.apply(); t = self.f("Top chamfer"); holes = self.f("Screw_holes"); first = self.solids()[0]; self.b.removeObject(t); self.b.insertObject(t, self.f(first), True); s = self.f(first).Shape
        t.Base = (self.f(first), [f"Edge{i}" for i, e in enumerate(s.Edges, 1) if all(abs(v.X - 16) < 1e-6 for v in e.Vertexes)]); self.doc.recompute(); self.assertTrue(t.isValid() and holes.isValid())
        r = self.chain(); self.assertIn("Top chamfer was moved", self.said(r)); self.assertAlmostEqual(r["measured"]["volume"], self.b.Shape.Volume, 3); self.assertRaises(tr.Ask, self.apply); self.apply(replace=True); self.assertEqual(self.solids()[-3:], NAMES); self.assertEqual(self.said(self.chain()), "")

    def hole(self):
        sk = self.b.newObject("Sketcher::SketchObject", "Mine"); sk.MapMode = "Deactivated"; sk.Placement = FreeCAD.Placement(V(8, 20, 0), FreeCAD.Rotation()); sk.addGeometry(Part.Circle(V(), V(0, 0, 1), 1.5)); p = self.b.newObject("PartDesign::Pocket", "MyHole"); p.Profile = sk; p.Type = "ThroughAll"; p.Reversed = True; self.doc.recompute(); return p

    def test_a_feature_drawn_after_it_counts_as_a_changed_shape(self):
        v = self.b.Shape.Volume; self.apply(); p = self.hole(); self.assertLess(self.b.Shape.Volume, v); r = self.chain(); self.assertIn("the shape changed", self.said(r)); self.assertEqual(r["prepared"]["points"], 3); self.apply(); self.assertEqual(self.solids()[-4:], ["Pointed relief", "Pointed relief 2", "Bed chamfer", "Top chamfer"]); self.assertTrue(p.isValid()); self.same(dict(r, warns=[]), dict(self.chain(), warns=[]))

    def test_a_feature_built_on_it_is_not_broken(self):
        self.apply(); c = self.b.newObject("PartDesign::Fillet", "MyRound"); s = self.b.Group[-2].Shape; e = max((e for e in self.f("Top chamfer").Shape.Edges if isinstance(e.Curve, Part.Line)), key=lambda e: min(v.X for v in e.Vertexes)); c.Base = (self.f("Top chamfer"), ["Edge%d" % (1 + next(i for i, x in enumerate(self.f("Top chamfer").Shape.Edges) if x.isSame(e)))]); c.Radius = 0.2; self.doc.recompute(); self.assertTrue(c.isValid()); names = self.solids()
        with self.assertRaises(tr.Refused) as x: self.apply(replace=True)
        self.assertIn("MyRound", str(x.exception)); self.assertEqual(self.solids(), names); self.assertTrue(all(o.isValid() for o in self.doc.Objects)); self.assertIn("MyRound", self.said(self.chain()))

    def test_several_parts_are_one_undo(self):
        b = self.doc.addObject("PartDesign::Body", "Second"); x = b.newObject("PartDesign::AdditiveBox", "Box"); x.Length = x.Width = x.Height = 20; self.doc.recompute(); n = self.doc.UndoCount; names = [o.Name for o in self.doc.Objects]
        tr.apply_all(self.doc, [(self.b, NOTE), (b, PLAIN)], PROFILE); self.assertEqual(self.doc.UndoCount, n + 1); self.assertEqual((self.b.Tip.Label, b.Tip.Label), ("Top chamfer", "Top chamfer (Second)")); self.doc.undo(); self.assertEqual([o.Name for o in self.doc.Objects], names)

    def test_a_chamfer_that_goes_wrong_is_left_out_and_said(self):
        """FreeCAD can give back a shape it calls valid that gained a piece; seen on a real part. Here every 1.0 mm chamfer fails so"""
        real = tr._plausible; tr._plausible = lambda f, prev, size: size < 1 and real(f, prev, size)
        try: d = self.apply()
        finally: tr._plausible = real
        self.assertEqual(d["made"], NAMES[:2]); self.assertEqual(d["dropped"], 8); self.assertEqual(self.b.Tip.Label, "Bed chamfer"); self.assertAlmostEqual(self.b.Shape.Volume, self.f("Bed chamfer").Shape.Volume, 6); self.assertTrue(real(self.f("Bed chamfer"), self.f("Pointed relief"), 0.5))
        self.assertFalse(real(self.f("Bed chamfer"), self.f("Pointed relief"), 0.2))

    def arms(self):
        s = Part.makeBox(6, 40, 40).fuse([Part.makeBox(9, 8, 6, V(5, 4, 25)), Part.makeCylinder(3, 9, V(5, 30, 25), V(1, 0, 0))]).removeSplitter(); self.make(s); self.b.Placement = FreeCAD.Placement(V(5, 6, 7), FreeCAD.Rotation(V(0, 0, 1), 30)); self.doc.recompute(); return self.b.Shape.Volume

    def test_slopes_are_pads_that_make_the_same_part_as_the_export(self):
        v = self.arms(); r = self.chain(PLAIN); self.assertEqual(r["prepared"]["slopes"], 2); d = self.apply(PLAIN); self.assertEqual(d["made"][:2], ["Slope", "Slope 2"]); self.assertAlmostEqual(self.b.Shape.Volume, r["measured"]["volume"], 2); self.assertGreater(self.b.Shape.Volume, v)
        self.assertTrue(all(o.FullyConstrained for o in self.b.Group if o.TypeId == "Sketcher::SketchObject")); q = self.chain(PLAIN); self.assertEqual(self.said(q), ""); self.same(r, q); self.apply(PLAIN); self.assertEqual(self.solids().count("Slope"), 1); tr.remove(self.b); self.assertAlmostEqual(self.b.Shape.Volume, v, 6)

    def test_the_features_stand_in_the_order_of_the_rules(self):
        """PRINT-RULES.md, "The order": points, slopes, chamfers"""
        s = Part.makeBox(6, 40, 40).fuse(Part.makeBox(9, 8, 6, V(5, 4, 25))).cut(Part.makeCylinder(3, 20, V(-5, 30, 20), V(1, 0, 0))).removeSplitter(); self.make(s); self.assertEqual(self.apply(PLAIN)["made"][:3], ["Pointed relief", "Slope", "Bed chamfer"])

    def test_one_slope_switched_off_stays_off(self):
        self.arms(); self.apply(PLAIN); whole = self.b.Shape.Volume; self.f("Slope 2").Suppressed = True; self.doc.recompute(); r = self.chain(PLAIN); self.assertIn("Slope 2 is switched off", self.said(r)); self.assertEqual(r["prepared"]["slopes"], 1); self.assertLess(r["measured"]["volume"], whole - 50)
        self.apply(PLAIN); self.assertEqual([o.Label for o in self.b.Group if getattr(o, "Suppressed", False)], ["Slope 2"]); self.same(r, self.chain(PLAIN))

    def test_slopes_turned_off_later_leave_the_project_until_it_is_renewed(self):
        """never without a word: the project keeps its slopes and is out of date; a renewal takes them out, and the box on again brings them back"""
        v = self.arms(); no = dict(PLAIN, slopes=False); self.apply(PLAIN); had = self.solids(); whole = self.b.Shape.Volume; r = self.chain(no); self.assertIn("the answers in About Your Part changed", self.said(r)); self.assertNotIn("slopes", r["prepared"]); self.assertLess(r["measured"]["volume"], v)
        self.assertEqual(tr.look(self.b, no, PROFILE)["stale"], ["the answers in About Your Part changed"]); self.assertEqual((self.solids(), self.b.Shape.Volume), (had, whole))
        self.apply(no); self.assertFalse([n for n in self.solids() if n.startswith("Slope")]); self.assertIn("Bed chamfer", self.solids()); q = self.chain(no); self.assertEqual(self.said(q), ""); self.assertAlmostEqual(self.b.Shape.Volume, r["measured"]["volume"], 2)
        self.apply(PLAIN); self.assertEqual(self.solids(), had); self.assertAlmostEqual(self.b.Shape.Volume, whole, 6)

    def test_an_old_treatment_without_slopes_is_up_to_date_when_they_are_turned_off(self):
        no = dict(PLAIN, slopes=False); self.arms(); self.apply(no)
        for o in tr.ours(self.b): setattr(o, tr.PROP, json.dumps(dict(tr.mark(o), v=1)))
        self.assertEqual(self.said(self.chain(no)), "")

    def test_a_project_from_before_there_were_slopes_is_out_of_date_only_when_it_needs_one(self):
        def old():
            for o in tr.ours(self.b): setattr(o, tr.PROP, json.dumps(dict(tr.mark(o), v=1)))
        self.apply(); old(); self.assertEqual(self.said(self.chain()), ""); self.arms(); self.apply(PLAIN); old(); self.assertIn("this version adds slopes", self.said(self.chain(PLAIN)))

    def test_a_tiny_change_counts_and_noise_does_not(self):
        a = tr.made_from(self.b.Shape, NOTE, PROFILE); b = json.loads(json.dumps(a)); b["shape"] = [x * (1 + 1e-9) + 1e-5 * (abs(x) < 1e-3) for x in b["shape"]]; self.assertEqual(tr.changed(a, b), []); self.set("SCREW_1", 22.01); self.assertEqual(tr.changed(a, tr.made_from(self.b.Shape, NOTE, PROFILE)), ["the shape changed"])

    def test_take_it_out(self):
        v = self.b.Shape.Volume; n = self.solids(); self.apply(); tr.remove(self.b); self.assertEqual(self.solids(), n); self.assertAlmostEqual(self.b.Shape.Volume, v, 6); self.assertEqual(self.b.Tip.Label, n[-1]); self.assertFalse(any(tr.mark(o) for o in self.doc.Objects))

    def make(self, shape, body=True):
        FreeCAD.closeDocument(self.doc.Name); self.doc = FreeCAD.newDocument("m"); self.doc.UndoMode = 1; o = self.doc.addObject("Part::Feature", "Solid"); o.Shape = shape
        self.b = o
        if body: self.b = self.doc.addObject("PartDesign::Body", "Body"); self.b.BaseFeature = o
        self.doc.recompute(); return self.b

    def test_a_solid_without_a_body_is_refused_with_a_way_on(self):
        self.make(Part.makeBox(20, 20, 10), body=False)
        with self.assertRaises(tr.Refused) as e: self.apply(PLAIN)
        self.assertIn("Body", str(e.exception)); self.make(Part.makeBox(20, 20, 10)); self.apply(PLAIN); self.assertTrue(self.b.Shape.isValid()); self.assertEqual(self.said(self.chain(PLAIN)), "")

    def test_roofs_narrow_faces_and_a_turned_body_give_the_same_part_as_the_export(self):
        s = Part.makeBox(40, 30, 12).fuse(Part.makeBox(40, 2.5, 6, V(0, 0, 12))).fuse(Part.makeBox(1.8, 20, 6, V(20, 8, 12))).cut(Part.makeCylinder(3.0123, 6, V(8, 20, 0))).cut(Part.makeCylinder(1.5, 12, V(8, 20, 0))).cut(Part.makeCylinder(2, 60, V(-5, 12, 6), V(1, 0, 0))).removeSplitter()
        self.make(s); plain = self.chain(PLAIN); d = self.apply(PLAIN); self.assertIn("Top chamfer 0.6 mm", d["made"]); self.assertIn("PartDesign::SubtractiveCone", {o.TypeId for o in self.b.Group}); self.assertEqual(d["dropped"], 0); self.assertAlmostEqual(self.b.Shape.Volume, plain["measured"]["volume"], 1); self.same(plain, self.chain(PLAIN))
        self.make(s); self.b.Placement = FreeCAD.Placement(V(5, 6, 7), FreeCAD.Rotation(V(1, 0, 0), 90)); self.doc.recompute(); n = dict(PLAIN, up=[0, -1, 0]); r = self.chain(n); self.apply(n); self.assertAlmostEqual(self.b.Shape.Volume, r["measured"]["volume"], 1); self.assertAlmostEqual(r["measured"]["volume"], plain["measured"]["volume"], 1); self.same(r, self.chain(n))


try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Treat) if not os.environ.get("TREAT_ONLY") else unittest.TestSuite(Treat(n) for n in unittest.defaultTestLoader.getTestCaseNames(Treat) if any(w in n for w in os.environ["TREAT_ONLY"].split()))).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
