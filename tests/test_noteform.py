#!/usr/bin/env python3
"""Tests for noteform.py, the logic behind the Print note form (no FreeCAD, no window).

Run: python3 platform/freecad-workbench/tests/test_noteform.py
"""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "../../freecad")]
import printnote as pn
from print_preflight import noteform as nf

EXAMPLE = os.path.join(HERE, "../../chain/example/wall-hook.print.json")


class NoteForm(unittest.TestCase):
    def test_the_note_is_where_the_chain_looks_for_it(self):
        self.assertEqual(nf.note_path("/a/hook.FCStd", "Hook", True), "/a/hook.print.json")
        self.assertEqual(nf.note_path("/a/v1.2.FCStd", "Lid", False), "/a/v1.2-Lid.print.json")

    def test_the_face_on_the_bed_looks_down_so_up_is_the_other_way(self):
        self.assertEqual(nf.up_from_face((0, 0, -1)), [0.0, 0.0, 1.0]); self.assertEqual(nf.up_from_face((-1, 1e-9, 0)), [1.0, 0.0, 0.0])
        self.assertAlmostEqual(nf.up_from_face((0, 0.6, -0.8))[2], 0.8)

    def test_an_opened_note_saves_back_the_same(self):
        note = pn.load(EXAMPLE); self.assertEqual(nf.build(nf.form(note), note), note)

    def test_exceptions_and_unknown_keys_survive_the_form(self):
        old = dict(pn.load(EXAMPLE), exceptions=[dict(rule="air", at=[1, 2, 3], why="x")], mine=1)
        new = nf.build(dict(nf.form(old), why_up="other"), old)
        self.assertEqual((new["exceptions"], new["mine"], new["why_up"]), (old["exceptions"], 1, "other"))

    def test_an_empty_form_is_an_incomplete_note(self):
        note = nf.build(nf.form({}), {}); p = " ".join(pn.problems(note))
        for word in ("up:", "why_up", "loads", "fits"): self.assertIn(word, p)

    def test_no_loads_needs_a_reason(self):
        f = dict(nf.form({}), up="0, 0, 1", why_up="flat", loads_none="a cover, nothing pushes on it", fits_none="it lies on the desk")
        self.assertEqual(pn.problems(nf.build(f, {})), [])

    def test_rows_with_text_win_over_the_reason_for_none(self):
        f = dict(nf.form({}), loads=[("a pull", "1 0 0", "")], loads_none="none"); self.assertEqual(nf.build(f, {})["loads"], [dict(what="a pull", stretch=[1.0, 0.0, 0.0])])

    def test_blank_rows_are_dropped_and_bad_numbers_are_reported_not_guessed(self):
        f = dict(nf.form({}), up="0,0,1", why_up="x", loads=[("", "", ""), ("a pull", "sideways", "")], fits=[("a pin", "tight", "press"), ("", "", "")])
        note = nf.build(f, {}); self.assertEqual((len(note["loads"]), len(note["fits"])), (1, 1))
        p = " ".join(pn.problems(note)); self.assertIn("stretch", p); self.assertIn("clearance", p)

    def test_a_comma_as_the_decimal_sign_in_a_clearance(self):
        self.assertEqual(nf.build(dict(nf.form({}), fits=[("a pin", "0,2", "slides")]), {})["fits"][0]["clearance"], 0.2)

    def test_saving_writes_json_the_chain_can_load(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.print.json"); note = pn.load(EXAMPLE); nf.save(p, note); self.assertEqual(pn.load(p), note)
            self.assertEqual(os.listdir(d), ["a.print.json"])

    def test_a_result_says_what_was_checked_in_one_line(self):
        r = dict(part="Hook", result="FAILED", fails=[1, 2], warns=[1]); self.assertEqual(nf.headline(r), "Hook: 2 to fix, 1 to look at")
        self.assertEqual(nf.headline(dict(part="Hook", result="OK", fails=[], warns=[])), "Hook: follows the print rules")

    def test_a_direction_is_named_by_the_view_cube(self):
        self.assertEqual(nf.up_words((1, 0, 0)), "left side on the bed"); self.assertEqual(nf.up_words((0, 1, 0)), "front on the bed"); self.assertIn("0.71", nf.up_words((0.70711, 0.70711, 0)))

    def test_a_weak_direction_is_shown_beside_the_suggested_one(self):
        m = dict(weakest=96, overhang=0, across=1, stands=True, fits=True); best = dict(m, weakest=504, across=0); t = nf.facts(m, best, [(0, 1, 0)])
        self.assertIn("96 mm\u00b2 (suggested: 504)", t); self.assertIn("pulls the layers apart", t); self.assertNotIn("suggested", nf.facts(best, best, []))

    def test_a_layer_says_how_high_it_is_and_what_hangs_in_it(self):
        self.assertEqual(nf.layer_words(0, 60, 0.2, []), "Layer 1 of 60, from 0 to 0.2 mm above the bed.")
        t = nf.layer_words(11, 60, 0.2, [7.25, 1.0], 5.0); self.assertIn("Layer 12 of 60, from 2.2 to 2.4 mm", t); self.assertIn("7.2 mm", t.replace("7.3", "7.2")); self.assertIn("build the part up", t)
        self.assertIn("short enough", nf.layer_words(11, 60, 0.2, [1.0], 5.0))

    def test_the_next_hanging_layer_goes_round_and_leaves_short_strands_out(self):
        air = {3: [6.0], 5: [1.0], 9: [8.0]}; longest = lambda k: max(air.get(k, [0.0]))
        self.assertEqual([nf.next_hanging(k, 12, longest, 5.0) for k in (0, 3, 9)], [3, 9, 3]); self.assertIsNone(nf.next_hanging(0, 12, lambda k: 1.0, 5.0))
        self.assertEqual(nf.next_hanging(9, 12, lambda k: 6.0 if k == 9 else 0.0, 5.0), 9)

    def test_every_printed_size_says_what_it_is_for(self):
        prof = pn.load(os.path.join(HERE, "../../../cad/data/print-profile.json")); rows = nf.size_rows(pn.sizes(prof))
        self.assertEqual([r[0] for r in rows], list(pn.sizes(prof))); self.assertTrue(all(r[2] for r in rows)); self.assertIn("4 lines", dict((r[0], r[2]) for r in rows)["WALL4"])


if __name__ == "__main__":
    unittest.main()
