# Tests for partchain.py (a FreeCAD project through the print chain, vt350#450). Needs FreeCAD:
#
#   $APP freecadcmd $PWD/tests/test_partchain_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there); receipt.py and print-rules.py are.
import json, os, sys, tempfile, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["PREFLIGHT_REPO"], "tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD, Mesh, Part
from print_preflight import printer
from print_preflight.chain import partchain as ch, receipt as rc

V = FreeCAD.Vector
PROFILE = printer.profile(printer.START)
NOTE = {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test"}


def bracket(path, wall=6.0, second=False, broken=False):
    """bracket.FCStd, saved as path: an L, 20 wide along X, with one bore through its wall along Y; no chamfers, no teardrops"""
    doc = FreeCAD.openDocument(os.path.join(HERE, "bracket.FCStd")); sheet = doc.getObject("Params")
    if second: doc.copyObject(doc.getObject("Bracket"), True).Label = "Other"
    if wall != 6.0 or broken: sheet.set("THICK", "40" if broken else str(wall))      # 40 is thicker than the bracket: the outline crosses itself
    doc.recompute(); doc.saveAs(path); FreeCAD.closeDocument(doc.Name); return path


class Chain(unittest.TestCase):
    def setUp(self): self.t = tempfile.TemporaryDirectory(); self.d = self.t.name
    def tearDown(self): self.t.cleanup()
    def at(self, n): return os.path.join(self.d, n)
    def go(self, path, notes=None): return ch.run(path, notes or (lambda label, only: NOTE), PROFILE, self.at("out"))
    def text(self, r): return " | ".join(f"{f['rule']}: {f['text']}" for f in r["fails"])

    def test_a_drawn_project_comes_out_with_its_point_and_chamfers(self):
        r, = self.go(bracket(self.at("b.FCStd")))
        self.assertEqual(r["fails"], [], self.text(r)); self.assertEqual(r["result"], "OK")
        self.assertEqual(r["prepared"]["points"], 1); self.assertGreater(r["prepared"]["bed_chamfers"], 0)
        self.assertLess(r["measured"]["volume"], r["drawn_volume"])
        m = Mesh.Mesh(self.at("out/b.stl")); self.assertTrue(m.isSolid()); self.assertAlmostEqual(m.BoundBox.ZMin, 0, 3)
        self.assertTrue(os.path.isfile(self.at("out/b.step"))); self.assertEqual(rc.load(self.at("out/b.receipt.json")), r)

    def plate(self, name="b"):
        """the names in the 3MF, and its settings"""
        import re, zipfile
        with zipfile.ZipFile(self.at(f"out/{name}.3mf")) as z: t = z.read("3D/3dmodel.model").decode()
        return re.findall('<object id="[0-9]+" type="model" name="([^"]*)"', t), re.search('orca_published_config">([^<]*)<', t)[1]

    def test_the_slicer_gets_every_part_on_one_plate(self):
        self.go(bracket(self.at("b.FCStd"))); self.assertEqual(self.plate(), (["Bracket"], "layer_height = 0.2\n"))
        self.go(bracket(self.at("b.FCStd"), second=True)); self.assertEqual(self.plate()[0], ["Bracket", "Other"])

    def test_the_top_edges_can_have_the_beds_size(self):
        p = bracket(self.at("b.FCStd")); a, = self.go(p); self.assertEqual(a["prepared"]["top_chamfer"], dict(choice="none", size=0.0, smaller=0)); self.assertEqual(a["prepared"]["top_chamfers"], 0); self.assertNotIn("top chamfers (", "\n".join(ch.report([a]))); b, = self.go(p, lambda l, o: dict(NOTE, top_chamfer="bed")); self.assertEqual(b["result"], "OK", self.text(b))
        self.assertEqual(b["prepared"]["top_chamfer"], dict(choice="bed", size=0.5, smaller=0)); self.assertGreater(b["prepared"]["top_chamfers"], 0); self.assertLess(b["measured"]["volume"], a["measured"]["volume"])
        self.assertIn("top chamfers (0.5 mm, the same as the bed side)", "\n".join(ch.report([b]))); self.assertTrue(rc.differences(a, b))
        c, = self.go(p, lambda l, o: dict(NOTE, top_chamfer="printer")); self.assertEqual((c["prepared"]["top_chamfers"], c["prepared"]["top_chamfer"]["size"]), (b["prepared"]["top_chamfers"], 1.0)); self.assertLess(c["measured"]["volume"], b["measured"]["volume"])

    def test_a_file_without_the_choice_is_said_until_it_is_made(self):
        """such a file meant the printer's size until 0.2.0. The part gets none, and the check says so; it still comes out"""
        p = bracket(self.at("b.FCStd")); said = lambda r: [w["text"] for w in r["warns"] if "says nothing about top chamfers" in w["text"]]; a, = self.go(p); b, = self.go(p, lambda l, o: dict(NOTE, top_chamfer="none")); self.assertEqual((len(said(a)), said(b), a["result"]), (1, [], "OK")); self.assertEqual(a["stl_sha256"], b["stl_sha256"])
        c, = self.go(p, lambda l, o: {k: v for k, v in NOTE.items() if k != "loads"}); self.assertEqual((said(c), c["result"]), ([], "FAILED"))      # not filled in yet: a new file, not an old one

    def test_a_part_too_big_for_the_bed_is_said(self):
        """a warning: the same files come out. A profile without a bed says nothing"""
        p = bracket(self.at("b.FCStd")); said = lambda **k: (lambda r: (r["result"], r["stl_sha256"], [f["text"] for f in r["warns"] if f["rule"] == "size"]))(ch.run(p, lambda l, o: NOTE, dict(PROFILE, **k), self.at("out"))[0])
        ok, stl, none = said(); self.assertEqual((ok, none), ("OK", [])); ok, small, one = said(bed_mm=[29, 20]); self.assertEqual((ok, small, len(one)), ("OK", stl, 1)); self.assertIn("the bed is 29 x 20", one[0]); self.assertEqual(said(bed_mm=None)[2], [])

    def test_a_part_that_does_not_fit_says_what_would(self):
        """the receipt keeps its line and gets the words beside it, so an old receipt still compares as the same part. The height counts only when the profile has one"""
        p = bracket(self.at("b.FCStd"))          # 20 x 30 on the bed and 30 high; on its side 30 x 30, and 20 high
        def run(up=(0, 0, 1), **k): return ch.run(p, lambda l, o: dict(NOTE, up=list(up)), dict(PROFILE, **k), self.at("out"))[0]
        size = lambda r: [f for f in r["warns"] if f["rule"] == "size"]
        r = run((1, 0, 0), bed_mm=[35, 25], height_mm=200); f, = size(r); self.assertEqual(r["result"], "OK"); self.assertTrue(f["say"].startswith("Too big for your bed this way up. It fits with the "), f["say"]); self.assertIn(f["say"], "\n".join(ch.report([r])))
        old = json.loads(json.dumps(r)); del [f for f in old["warns"] if f["rule"] == "size"][0]["say"]; self.assertEqual(rc.differences(old, r), [])
        f, = size(run(bed_mm=[100, 100], height_mm=25)); self.assertIn("30 mm high as printed, and the printer prints 25 mm high", f["text"]); self.assertTrue(f["say"].startswith("Too high for your printer this way up. It fits with the "), f["say"])
        f, = size(run(bed_mm=[100, 100], height_mm=5)); self.assertIn("too big for your printer on every flat side", f["say"]); self.assertEqual(size(run(bed_mm=[100, 100])), [])

    def test_a_part_that_fits_only_turned_says_how_far(self):
        """the bracket is 30 x 20 as printed. A warning: the same files come out"""
        p = bracket(self.at("b.FCStd")); said = lambda bed: (lambda r: (r["result"], [(f["rule"], f["text"]) for f in r["warns"] if f["rule"] in ("size", "turn")]))(ch.run(p, lambda l, o: NOTE, dict(PROFILE, bed_mm=bed), self.at("out"))[0])
        size = ch.run(p, lambda l, o: NOTE, PROFILE, self.at("out"))[0]["measured"]["size"]; x, y = round(size[0]), round(size[1]); self.assertEqual(sorted((x, y)), [20, 30])
        ok, ((rule, words),) = said([y + 1, x + 1]); self.assertEqual((ok, rule), ("OK", "turn")); self.assertIn("only when turned about 90 degrees", words); self.assertEqual(said([x + 1, y + 1]), ("OK", []))

    def test_the_outline_decides_whether_a_part_fits_turned(self):
        """146 x 250 with its corners cut: too big as a rectangle, and it fits a 235 bed from corner to corner. What is said is what the 3MF does, whichever way it has to turn"""
        import math, re, zipfile
        outline = [(0, 0), (30, 0), (146, 116), (146, 250), (116, 250), (0, 134)]; turns = []
        for side in (1, -1):
            doc = FreeCAD.newDocument("lean"); P = [V(side * x, y, 0) for x, y in outline]; doc.addObject("Part::Feature", "Lean").Shape = Part.Face(Part.makePolygon(P + P[:1])).extrude(V(0, 0, 8)); doc.recompute(); path = self.at("lean.FCStd"); doc.saveAs(path); FreeCAD.closeDocument(doc.Name)
            r, = ch.run(path, lambda l, o: NOTE, dict(PROFILE, bed_mm=[235, 235]), self.at("out")); found = [(f["rule"], f["text"]) for f in r["warns"] if f["rule"] in ("size", "turn")]
            self.assertEqual([k for k, _ in found], ["turn"], found); turns.append(int(re.search(r"^146 x 250 mm fits the 235 x 235 bed only when turned about (\d+) degrees$", found[0][1])[1]))
            with zipfile.ZipFile(self.at("out/lean.3mf")) as z: c, s = map(float, re.search('<item [^>]*transform="(\\S+) (\\S+)', z.read("3D/3dmodel.model").decode()).groups())
            self.assertAlmostEqual(math.degrees(math.atan2(s, c)), turns[-1], delta=0.51)
        self.assertEqual(sum(turns) % 90, 0, turns); self.assertNotEqual(*turns)

    def test_twice_gives_the_same_part(self):
        p = bracket(self.at("b.FCStd")); a, = self.go(p); b, = self.go(p)
        self.assertEqual(rc.differences(a, b), []); self.assertEqual(a["stl_sha256"], b["stl_sha256"])

    def test_the_project_file_is_not_changed(self):
        p = bracket(self.at("b.FCStd")); before = open(p, "rb").read(); self.go(p); self.assertEqual(open(p, "rb").read(), before)

    def test_the_stl_is_turned_to_its_print_direction(self):
        r, = self.go(bracket(self.at("b.FCStd")), lambda l, o: dict(NOTE, up=[1, 0, 0]))
        self.assertEqual(r["fails"], [], self.text(r)); self.assertAlmostEqual(r["measured"]["size"][2], 20.0, 2)

    def test_a_broken_feature_fails_and_is_named(self):
        r, = self.go(bracket(self.at("b.FCStd"), broken=True)); self.assertEqual(r["result"], "FAILED"); self.assertIn("rebuild", self.text(r))
        self.assertFalse(os.path.exists(self.at("out/b.stl")))

    def test_a_thin_wall_fails(self):
        r, = self.go(bracket(self.at("b.FCStd"), wall=0.5)); self.assertIn("wall", self.text(r)); self.assertEqual(r["result"], "FAILED")

    def test_no_note_fails(self):
        r, = self.go(bracket(self.at("b.FCStd")), lambda l, o: None); self.assertIn("no About Your Part file", self.text(r))

    def test_each_body_is_a_part(self):
        rs = self.go(bracket(self.at("b.FCStd"), second=True)); self.assertEqual(sorted(r["part"] for r in rs), ["Bracket", "Other"])
        self.assertTrue(os.path.isfile(self.at("out/b-Other.stl")))

    def solid(self, name, shape):
        d = FreeCAD.newDocument("s"); d.addObject("Part::Feature", "Solid").Shape = shape; d.recompute(); d.saveAs(self.at(name)); FreeCAD.closeDocument(d.Name); return self.at(name)

    def test_a_solid_without_sketches_passes_with_a_warning(self):
        r, = self.go(self.solid("s.FCStd", Part.makeBox(20, 20, 10))); self.assertEqual(r["fails"], [], self.text(r))
        self.assertTrue(any("no sketches" in w["text"] for w in r["warns"]))

    def test_a_faceted_conversion_is_refused_because_its_bores_cannot_be_seen(self):
        m = Mesh.Mesh(Part.makeBox(20, 20, 20).cut(Part.makeCylinder(3, 40, V(-10, 10, 10), V(1, 0, 0))).tessellate(0.02))
        s = Part.Shape(); s.makeShapeFromMesh(m.Topology, 0.01); s = Part.makeSolid(s).removeSplitter()
        r, = self.go(self.solid("f.FCStd", s)); self.assertIn("facets", self.text(r))

    def test_a_piece_that_starts_in_the_air_fails_unless_the_note_says_why(self):
        s = Part.makeBox(10, 10, 30).fuse(Part.makeBox(10, 10, 5, V(10, 0, 15))).fuse(Part.makeBox(4, 10, 8, V(16, 0, 8))).removeSplitter()
        p = self.solid("a.FCStd", s); r, = self.go(p); self.assertIn("air", self.text(r))
        at = next(f["at"] for f in r["fails"] if f["rule"] == "air")
        r, = self.go(p, lambda l, o: dict(NOTE, exceptions=[dict(rule="air", at=at, why="a break-off support", within=3)])); self.assertNotIn("air", self.text(r))

    def test_the_slicers_support_makes_what_hangs_a_warning_and_nothing_else(self):
        s = Part.makeBox(10, 10, 30).fuse(Part.makeBox(10, 10, 5, V(10, 0, 15))).fuse(Part.makeBox(4, 10, 8, V(16, 0, 8))).removeSplitter(); p = self.solid("a.FCStd", s); mine = lambda l, o: dict(NOTE, support="slicer")
        a, = self.go(p); self.assertNotIn("enable_support", self.plate("a")[1]); b, = self.go(p, mine); self.assertIn("enable_support = 1\n", self.plate("a")[1]); air = lambda r, k: [f for f in r[k] if f["rule"] == "air"]; rest = lambda r: [f for k in ("fails", "warns") for f in r[k] if f["rule"] != "air"]
        self.assertEqual((a["result"], b["result"]), ("FAILED", "OK"), self.text(b)); self.assertTrue(air(a, "fails")); self.assertFalse(air(b, "fails")); self.assertEqual(rest(a), rest(b))
        self.assertEqual(sorted(f["at"] for k in ("fails", "warns") for f in air(a, k)), sorted(f["at"] for f in air(b, "warns"))); self.assertTrue(all("your slicer" in f["say"] and "build" not in f["text"] for f in air(b, "warns")))
        self.assertEqual({k: a[k] for k in ("stl_sha256", "prepared", "measured")}, {k: b[k] for k in ("stl_sha256", "prepared", "measured")})          # the same part
        t = self.solid("t.FCStd", s.fuse(Part.makeBox(0.3, 10, 5, V(0, 0, 30))).removeSplitter()); r, = self.go(t, mine); self.assertIn("wall", self.text(r)); self.assertEqual(r["result"], "FAILED")

    def test_the_choice_changes_nothing_where_nothing_hangs(self):
        p = bracket(self.at("b.FCStd")); a, = self.go(p); b, = self.go(p, lambda l, o: dict(NOTE, support="slicer")); a.pop("note"); b.pop("note"); self.assertEqual(a, b)


    def test_an_arm_gets_its_slope_and_a_place_without_one_says_why(self):
        s = Part.makeBox(6, 40, 40).fuse(Part.makeBox(9, 12, 6, V(5, 14, 25))).removeSplitter(); r, = self.go(self.solid("g.FCStd", s)); self.assertEqual((r["result"], r["prepared"]["slopes"]), ("OK", 1), self.text(r)); self.assertGreater(r["measured"]["volume"], r["drawn_volume"])
        self.assertFalse([f for f in r["warns"] if f["rule"] == "air"]); self.assertIn("1 slopes", "\n".join(ch.report([r])))
        r, = self.go(self.solid("h.FCStd", s.cut(Part.makeCylinder(2, 20, V(10, 20, 20))))); self.assertNotIn("slopes", r["prepared"]); f = [f for f in r["warns"] if f["rule"] == "air"][0]; self.assertIn("a slope would close a hole", f["say"])

    def test_slopes_turned_off_leave_the_part_as_drawn(self):
        """the points and chamfers stay, and the finding doesn't say that a slope couldn't be added"""
        s = Part.makeBox(6, 40, 40).fuse(Part.makeBox(9, 12, 6, V(5, 14, 25))).cut(Part.makeCylinder(2.5, 20, V(-5, 8, 15), V(1, 0, 0))).removeSplitter(); p = self.solid("g.FCStd", s); on, = self.go(p); off, = self.go(p, lambda l, o: dict(NOTE, slopes=False)); air = lambda r: [f for f in r["warns"] if f["rule"] == "air"]
        self.assertEqual((on["prepared"]["slopes"], off["result"]), (1, "OK"), self.text(off)); self.assertNotIn("slopes", off["prepared"]); self.assertEqual(off["prepared"]["points"], 1); self.assertGreater(off["prepared"]["bed_chamfers"], 0); self.assertLess(off["measured"]["volume"], off["drawn_volume"])
        self.assertTrue(air(off)); self.assertEqual({f["say"] for f in air(off)}, {"Slopes are turned off in the About Your Part file. Change the drawing there, or use a support."})
        both, = self.go(p, lambda l, o: dict(NOTE, slopes=False, support="slicer")); self.assertEqual({f["say"] for f in air(both)}, {"Turn on supports in your slicer for this place."}); self.assertEqual(both["stl_sha256"], off["stl_sha256"])

    def test_the_slopes_choice_changes_nothing_where_nothing_hangs(self):
        p = bracket(self.at("b.FCStd")); a, = self.go(p); b, = self.go(p, lambda l, o: dict(NOTE, slopes=False)); a.pop("note"); b.pop("note"); self.assertEqual(a, b)


try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Chain)).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
