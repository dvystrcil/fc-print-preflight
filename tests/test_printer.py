#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The printer's numbers from a few questions (print_preflight/printer.py, vt350#465). Run: python3 platform/freecad-workbench/tests/test_printer.py"""
import json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, ".."))
from print_preflight import printer as pr

def text(**k): return dict({q.key: q.start for q in pr.QUESTIONS}, **k)


class Printer(unittest.TestCase):
    def test_every_question_starts_filled_in_and_is_explained(self):
        self.assertEqual({q.key for q in pr.QUESTIONS}, {"nozzle", "line_outer", "line_inner", "layer_height", "bed_x", "bed_y", "height"})
        for q in pr.QUESTIONS: self.assertTrue(q.label and len(q.why) > 30 and (q.start or q.key == "height"), q.key)
        self.assertEqual(pr.problems(text()), {})

    def test_the_starting_values_give_a_whole_profile(self):
        p = pr.profile(text()); self.assertEqual(p["layer_height"], 0.2); self.assertEqual(p["wall"], dict(line_outer=0.42, line_inner=0.45, loops=3, min_lines=2, min_floor_layers=3))
        self.assertEqual(p["chamfer"], dict(first_layer=0.5, top=1.0, top_step=0.2)); self.assertEqual(p["teardrop"], dict(flank_deg=50, apex=0.2, overhang_deg=45)); self.assertEqual((p["air"], p["bed_mm"]), (dict(max_strand=5.0), [220.0, 220.0]))

    def test_the_sizes_follow_the_layer(self):
        """whole layers, and never smaller than a chamfer that does its work"""
        for h, first, top in ((0.1, 0.5, 1.0), (0.12, 0.5, 1.08), (0.16, 0.5, 1.12), (0.28, 0.7, 1.12), (0.3, 0.75, 1.2)):
            c = pr.profile(text(nozzle="0.6", line_outer="0.6", line_inner="0.65", layer_height=str(h))); self.assertEqual((c["chamfer"]["first_layer"], c["chamfer"]["top"], c["chamfer"]["top_step"], c["teardrop"]["apex"]), (first, top, h, h), h)

    def test_a_new_nozzle_suggests_its_line_widths(self):
        self.assertEqual(pr.lines("0.4"), ("0.42", "0.45")); self.assertEqual(pr.lines("0,6"), ("0.63", "0.68")); self.assertIsNone(pr.lines("abc")); self.assertIsNone(pr.lines("0"))

    def test_a_comma_is_a_decimal_point(self): self.assertEqual(pr.profile(text(layer_height="0,2"))["layer_height"], 0.2)

    def test_what_cannot_be_right_is_named_at_its_question(self):
        for bad in (dict(nozzle=""), dict(nozzle="4"), dict(line_outer="x"), dict(line_outer="0.1"), dict(line_inner="1.2"), dict(layer_height="0.5"), dict(layer_height="0"), dict(layer_height="nan"), dict(bed_x="22"), dict(bed_y="-1")):
            got = pr.problems(text(**bad)); self.assertEqual(list(got), list(bad), bad); self.assertTrue(got[list(bad)[0]].endswith("."), bad)
            with self.assertRaises(ValueError): pr.profile(text(**bad))

    def test_an_existing_profile_keeps_what_was_not_asked(self):
        old = dict(pr.profile(text()), filament="PETG"); old["wall"]["min_lines"] = 3; old["chamfer"]["first_layer"] = 0.4
        same = pr.profile(pr.answers(old), old); self.assertEqual({k: v for k, v in same.items()}, old)
        new = pr.profile(dict(pr.answers(old), bed_x="300"), old); self.assertEqual(new, dict(old, bed_mm=[300.0, 220.0]))
        thick = pr.profile(dict(pr.answers(old), layer_height="0.28"), old); self.assertEqual((thick["wall"]["min_lines"], thick["filament"], thick["teardrop"]["apex"], thick["chamfer"]["top"]), (3, "PETG", 0.28, 1.12))
        self.assertEqual(old["layer_height"], 0.2)

    def test_the_print_height_may_stay_empty(self):
        """a profile from before has none: it stays the same, and nothing asks for one"""
        old = pr.profile(text()); self.assertNotIn("height_mm", old); self.assertEqual(pr.answers(old)["height"], ""); self.assertEqual(pr.profile(pr.answers(old), old), old)
        new = pr.profile(dict(pr.answers(old), height="265"), old); self.assertEqual(new, dict(old, height_mm=265.0)); self.assertEqual(pr.answers(new)["height"], "265"); self.assertEqual(pr.profile(dict(pr.answers(new), height=" "), new), old)
        self.assertEqual(list(pr.problems(text(height="tall"))), ["height"]); self.assertEqual(list(pr.problems(text(height="2"))), ["height"])

    def test_a_file_that_is_no_profile_is_refused_in_words(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.json")
            for what in ("{}", "[1]", "not json", '{"layer_height": 0.2}'):
                open(p, "w").write(what); self.assertIn("a.json", pr.unusable(p))
            pr.save(p, pr.profile(text())); self.assertIsNone(pr.unusable(p)); self.assertIn("gone.json", pr.unusable(os.path.join(d, "gone.json")))

    def test_from_a_terminal(self):
        """for partchain.sh, without FreeCAD's window"""
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "mine.json"); run = lambda *a: subprocess.run([sys.executable, pr.__file__, out, *a], capture_output=True, text=True)
            r = run("--layer-height", "0.16", "--bed", "256", "256", "--height", "250"); self.assertEqual(r.returncode, 0, r.stderr); got = json.load(open(out)); self.assertEqual(got["height_mm"], 250.0); self.assertEqual((got["layer_height"], got["bed_mm"], got["wall"]["line_outer"]), (0.16, [256.0, 256.0], 0.42))
            self.assertNotEqual(run().returncode, 0, "it must not write over a file"); os.remove(out)
            r = run("--layer-height", "2"); self.assertNotEqual(r.returncode, 0); self.assertIn("layer", r.stderr); self.assertFalse(os.path.exists(out))
            self.assertEqual(run("--nozzle", "0.6", "--layer-height", "0.3").returncode, 0); self.assertEqual(json.load(open(out))["wall"]["line_outer"], 0.63)


if __name__ == "__main__": unittest.main()
