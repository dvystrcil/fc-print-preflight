#!/usr/bin/env python3
"""Make a Plate (plate.py): which parts are ready, and one 3MF from several projects. Plain python3, no FreeCAD. python3 tests/test_plate.py"""
import hashlib, json, os, sys, tempfile, unittest, zipfile

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "..")); sys.path.insert(0, HERE)
from print_preflight import noteform, plate, printer
from print_preflight.chain import receipt as rc
from test_threemf import box, on_bed, on_plates

PROFILE = printer.profile(printer.START)
NOTE = {"up": [0, 0, 1], "why_up": "a test", "loads": "none: a test", "fits": "none: a test", "top_chamfer": "none"}
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()


class Case(unittest.TestCase):
    def setUp(self): t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.d = t.name
    def at(self, *n): return os.path.join(self.d, *n)

    def part(self, name, label="Part", size=(30, 20, 10), only=True, **more):
        """a project with a finished export, as Export for Printing leaves it"""
        p = self.at(name + ".FCStd"); stem = name if only else f"{name}-{label}"; os.makedirs(self.at(name + "-print"), exist_ok=True)
        if not os.path.exists(p):
            with open(p, "w") as f: f.write("project " + name)
        noteform.save(noteform.note_path(p, label, only), NOTE); stl = box(self.at(name + "-print", os.path.basename(stem) + ".stl"), *size)
        r = dict(version=1, project=os.path.basename(p), project_sha256=sha(p), part=label, note=json.load(open(noteform.note_path(p, label, only))), profile=rc.used(PROFILE), fails=[], warns=[], result="OK",
                 measured={"size": list(size)}, stl_sha256=sha(stl)); r.update(more)
        with open(self.at(name + "-print", os.path.basename(stem) + ".receipt.json"), "w") as f: json.dump(r, f)
        return p

    def state(self, p, label="Part", profile=PROFILE): return plate.state(p, label, profile)


class State(Case):
    def test_an_export_that_matches_is_ready(self):
        s = self.state(self.part("plug")); self.assertEqual((s.ready, s.export, s.why), (True, False, "")); self.assertEqual(s.receipt["part"], "Part")

    def test_each_body_of_a_project_has_its_own_state(self):
        p = self.part("two", "A", only=False); self.part("two", "B", only=False, result="FAILED", fails=[{"rule": "wall", "text": "thin"}])
        self.assertTrue(self.state(p, "A").ready); b = self.state(p, "B"); self.assertEqual((b.ready, b.export), (False, False)); self.assertIn("1 finding needs a fix", b.why); self.assertTrue(self.state(p, "C").export)

    def test_what_an_export_can_put_right_is_said(self):
        def saved(p): open(p, "a").write("more")
        def note(p): noteform.save(noteform.note_path(p, "Part", True), dict(NOTE, loads="none: another answer"))
        def stl(p): box(p[:-6] + "-print/a.stl", 1, 1, 1)
        def gone(p): os.remove(p[:-6] + "-print/a.stl")
        def none(p): os.remove(p[:-6] + "-print/a.receipt.json")
        for change, word in ((saved, "changed since"), (note, "About Your Part"), (stl, "STL"), (gone, "STL"), (none, "Not exported yet")):
            with self.subTest(word): p = self.part("a"); change(p); s = self.state(p); self.assertEqual((s.ready, s.export), (False, True)); self.assertIn(word, s.why)
        other = json.loads(json.dumps(PROFILE)); other["layer_height"] = 0.28; s = self.state(self.part("a"), profile=other); self.assertTrue(s.export); self.assertIn("printer settings", s.why)

    def test_a_project_that_changed_since_a_failed_export_can_be_exported_again(self):
        p = self.part("a", result="FAILED", fails=[{"rule": "wall", "text": "thin"}]); open(p, "a").write("fixed"); self.assertTrue(self.state(p).export)

    def test_a_project_that_is_gone(self): s = self.state(self.at("no.FCStd")); self.assertEqual((s.ready, s.export), (False, False)); self.assertIn("isn't there", s.why)


class Plate(Case):
    def make(self, *rows, bed=(235, 235)): path, self.on = plate.write(self.at("kit.FCStd"), rows, dict(PROFILE, bed_mm=list(bed))); return path

    def setUp(self):
        super().setUp()
        with open(self.at("kit.FCStd"), "w") as f: f.write("the assembly")

    def test_parts_of_several_projects_lie_on_one_plate_as_often_as_asked(self):
        a, b = self.part("anvil", "Anvil", (60, 60, 20)), self.part("plug", "Plug", (12, 12, 9)); path = self.make((a, "Anvil", 2), (b, "Plug", 1)); self.assertEqual(path, self.at("kit-plate", "kit.3mf"))
        got, _, meta = on_bed(path); self.assertEqual(sorted(g[0] for g in got), ["Anvil", "Anvil", "Plug"]); self.assertIn("layer_height", meta["orca_published_keys"])
        with zipfile.ZipFile(path) as z: self.assertEqual(z.read("3D/3dmodel.model").count(b"<object "), 2, "the second anvil is the same object")
        for i, (_, x, y, z) in enumerate(got):
            self.assertEqual(round(z, 6), 0)
            for _, u, v, _ in got[:i]: self.assertTrue(x[0] >= u[1] + 4 or u[0] >= x[1] + 4 or y[0] >= v[1] + 4 or v[0] >= y[1] + 4, got)

    def test_it_is_known_whether_the_last_plate_still_counts(self):
        a, k = self.part("a"), self.at("kit.FCStd"); now = lambda: plate.current(k, PROFILE); self.assertFalse(now()); self.make((a, "Part", 1)); self.assertTrue(now())
        with open(k, "a") as f: f.write("moved a part")
        self.assertFalse(now()); self.make((a, "Part", 1)); self.assertTrue(now()); open(a, "a").write("more"); self.assertFalse(now()); self.part("a"); self.assertFalse(now(), "exported again: the plate has the old one"); self.make((a, "Part", 1)); self.assertTrue(now())
        with open(self.at("kit-plate", "kit.3mf"), "ab") as f: f.write(b"x")
        self.assertFalse(now())

    def test_the_receipts_and_the_list_are_kept_with_it(self):
        a, b = self.part("anvil", "Anvil"), self.part("plug", "Plug"); self.make((a, "Anvil", 2), (b, "Plug", 1)); d = self.at("kit-plate")
        self.assertEqual(sorted(os.listdir(d)), ["anvil.receipt.json", "kit.3mf", "kit.plate.json", "plug.receipt.json"])
        r = rc.load(os.path.join(d, "kit.plate.json")); self.assertEqual((r["project"], r["project_sha256"], r["plate_sha256"]), ("kit.FCStd", sha(self.at("kit.FCStd")), sha(os.path.join(d, "kit.3mf"))))
        self.assertEqual(r["parts"], [dict(project="anvil.FCStd", project_sha256=sha(a), part="Anvil", count=2, receipt_sha256=sha(self.at("anvil-print", "anvil.receipt.json"))), dict(project="plug.FCStd", project_sha256=sha(b), part="Plug", count=1, receipt_sha256=sha(self.at("plug-print", "plug.receipt.json")))])
        self.assertEqual(plate.saved(self.at("kit.FCStd")), {(a, "Anvil"): 2, (b, "Plug"): 1}); self.make((b, "Plug", 1)); self.assertEqual(sorted(os.listdir(d)), ["kit.3mf", "kit.plate.json", "plug.receipt.json"])

    def test_no_list_or_a_broken_one_is_an_empty_choice(self):
        self.assertEqual(plate.saved(self.at("kit.FCStd")), {}); os.makedirs(self.at("kit-plate"))
        for bad in ("[", "[]", '{"parts": 3}', '{"parts": [{"project": 1}]}'):
            with open(self.at("kit-plate", "kit.plate.json"), "w") as f: f.write(bad)
            self.assertEqual(plate.saved(self.at("kit.FCStd")), {})

    def test_two_projects_with_the_same_file_name_keep_both_receipts(self):
        os.makedirs(self.at("x")); a = self.part("plug"); b = self.part("x/plug"); self.make((a, "Part", 1), (b, "Part", 1)); self.assertEqual(sum(n.endswith(".receipt.json") for n in os.listdir(self.at("kit-plate"))), 2)

    def test_a_part_that_is_not_ready_stops_it_and_the_old_plate_stays(self):
        a = self.part("a"); before = open(self.make((a, "Part", 1)), "rb").read(); open(a, "a").write("more")
        with self.assertRaises(plate.NotReady) as e: self.make((a, "Part", 1))
        self.assertIn("changed since", str(e.exception)); self.assertEqual(open(self.at("kit-plate", "kit.3mf"), "rb").read(), before)

    def test_too_much_for_one_bed_goes_on_more_plates(self):
        """the owner, 2026-12-26: "Print Preflight should allow for multiple plates". Still one 3MF, and one list"""
        a, b = self.part("a", "Big", (100, 100, 5)), self.part("b", "Small", (20, 20, 5)); self.make((a, "Big", 4)); self.assertEqual(self.on, [[("Big", 4)]])
        path = self.make((b, "Small", 1), (a, "Big", 5)); self.assertEqual(self.on, [[("Small", 1), ("Big", 4)], [("Big", 1)]]); self.assertEqual(on_plates(path), 2)
        self.assertEqual(plate.saved(self.at("kit.FCStd")), {(b, "Small"): 1, (a, "Big"): 5}); self.assertTrue(plate.current(self.at("kit.FCStd"), PROFILE))

    def test_a_part_that_fits_no_plate_is_named(self):
        a, b = self.part("a", "Long", (300, 100, 5)), self.part("b", "Small", (20, 20, 5))
        with self.assertRaises(plate.NotReady) as e: self.make((b, "Small", 1), (a, "Long", 2))
        self.assertEqual(str(e.exception), "Long is too big for your bed (235 x 235 mm), even when it is turned. Take it off."); self.assertFalse(os.path.exists(self.at("kit-plate")))

    def test_nothing_chosen_is_said(self):
        with self.assertRaises(plate.NotReady): self.make()


class Count(unittest.TestCase):
    def test_a_part_shown_in_two_views_is_needed_once(self):
        """an assembly often shows itself put together and taken apart"""
        self.assertEqual(plate.count([("In use", "anvil", 1), ("In use", "screw", 4), ("Apart", "anvil", 1), ("Apart", "screw", 4), ("Apart", "nut", 1)]), {"anvil": 1, "screw": 4, "nut": 1})
        self.assertEqual(plate.count([("In use", "a", 1), ("In use", "a", 2)]), {"a": 3})


if __name__ == "__main__":
    unittest.main()
