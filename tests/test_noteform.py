#!/usr/bin/env python3
"""Tests for noteform.py, the logic behind the About Your Part panel (no FreeCAD, no window).

Run: python3 tests/test_noteform.py
"""
import json
import os
import re
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..")]
from print_preflight import printer
from print_preflight.chain import printnote as pn
from print_preflight import noteform as nf

EXAMPLE = os.path.join(HERE, "../example/wall-hook.print.json")
GOOD = dict(up=[0, 0, 1], why_up="no overhangs", loads="none: a cover", fits="none: a cover")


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

    # --- what Check says. A receipt has `measured` only when the shape was checked to the end (partchain.one)
    def receipt(self, fails=(), warns=(), checked=True):
        return dict(part="Hook", result="FAILED" if fails else "OK", fails=[dict(rule=r, text=t, at=None) for r, t in fails], warns=[dict(rule=r, text=t, at=None) for r, t in warns], **(dict(measured=dict(size=[1, 2, 3])) if checked else {}))

    def noted(self, **note): return [("note", t) for t in pn.problems(dict(dict(up=[1, 0, 0], why_up="no overhangs", loads="none: a cover", fits="none: a cover"), **note))]

    def test_an_unfinished_note_is_not_a_fault_in_the_part(self):
        """the owner's own first try, 2026-12-22: it said "2 to fix", and nothing was wrong with the part"""
        v = nf.verdict(self.receipt(self.noted(loads="", fits=""))); self.assertEqual(v["shape"], "No findings so far."); self.assertEqual(v["missing"], ["loads", "fits"])
        self.assertEqual(v["problems"], []); self.assertNotIn("to fix", nf.headline(self.receipt(self.noted(loads="", fits="")))); self.assertIn("Still missing in the About Your Part panel: loads, fits.", nf.headline(self.receipt(self.noted(loads="", fits=""))))

    def test_a_shape_that_was_not_checked_is_never_called_fine(self):
        for fails in ([("note", "no print note: make one with partchain.sh --init")], self.noted(up=None), [("rebuild", "one valid solid, please: 2 solids, valid True")], [("source", "its curves are flat facets (40 edges), from an STL")]):
            v = nf.verdict(self.receipt(fails, checked=False)); self.assertTrue(v["shape"].startswith("Your part isn't checked"), v); self.assertNotIn("Findings", nf.headline(self.receipt(fails, checked=False)))
        self.assertIn("isn't checked", nf.verdict(self.receipt([("solid", "one valid solid, please: 2 solids, valid True")]))["shape"])        # printcheck.py stopped early, and the chain went on
        self.assertEqual(nf.verdict(self.receipt([("note", "no print note: make one with partchain.sh --init")], checked=False))["missing"], ["print position", "loads", "fits"])

    def test_faults_in_the_shape_are_counted_without_the_note(self):
        v = nf.verdict(self.receipt([("wall", "wall 0.50 thick, the profile's least is 0.80"), *self.noted(loads="")], [("corner", "sharp inside corner")])); self.assertEqual(v["shape"], "Findings: 1 to fix, 1 to review"); self.assertEqual(v["missing"], ["loads"])
        self.assertEqual(nf.verdict(self.receipt(warns=[("corner", "sharp inside corner")]))["shape"], "Nothing to fix, 1 to review.")
        both = lambda r: (nf.verdict(r)["shape"] + " " + nf.verdict(r)["go"]).strip(); c = ("corner", "sharp inside corner")
        self.assertEqual(both(self.receipt()), "No findings. Your part is ready to export."); self.assertEqual(both(self.receipt(warns=[c])), "Nothing to fix, 1 to review. You can export your part when you've looked at it.")
        self.assertEqual(both(self.receipt(warns=[c] * 5)), "Nothing to fix, 5 to review. You can export your part when you've looked at them."); self.assertEqual(both(self.receipt(self.noted(loads=""), warns=[c] * 5)), "Nothing to fix so far, 5 to review.")
        self.assertNotIn("can export", nf.headline(self.receipt(self.noted(loads=""), warns=[c] * 5)))
        w = nf.headline(self.receipt(self.noted(loads=""))); self.assertIn("isn't ready to export. No findings so far.", w); self.assertNotIn("is ready to export", w)

    def test_a_load_across_the_layers_is_a_problem_not_a_gap(self):
        v = nf.verdict(self.receipt(self.noted(loads=[dict(what="a bag: heavy", stretch=[1, 0, 0])]))); self.assertEqual(v["missing"], []); self.assertEqual(len(v["problems"]), 1); self.assertIn("a bag: heavy", v["problems"][0]); self.assertIn("pulls the layers apart", v["problems"][0])
        self.assertEqual(v["shape"], "Findings: 1 to fix"); self.assertTrue(v["problems"][0].startswith("The load 'a bag: heavy'"))      # the panel lists it in red, so the head counts it

    def test_every_gap_in_a_note_is_said_in_plain_words(self):
        """each message printnote can give, through nf.gap: none of the file's own words may reach the form"""
        bad = [dict(up=None), dict(why_up=""), dict(loads=""), dict(fits=""), dict(loads=[dict(stretch=[0, 1, 0])]), dict(loads=[dict(what="a bag")]), dict(loads=[dict(what="a bag", stretch=[1, 0, 0])]),
               dict(fits=[dict(clearance=0.5, why="x")]), dict(fits=[dict(what="M4", why="x")]), dict(fits=[dict(what="M4", clearance=0.5)]), dict(exceptions=[dict(rule="nose")]), dict(top_chamfer="big"), dict(support="magic"), dict(pads="four"), dict(pads=[dict(what="feet")]), dict(slopes="no")]
        for b in bad:
            got = self.noted(**b); self.assertTrue(got, b)
            for _, t in got:
                kind, field, words = nf.gap(t); self.assertNotEqual(words, t); self.assertNotRegex(words, r"`|why_up|top_chamfer|loads:|fits:|list them|a sentence|stretch\b|deg\b", t); self.assertIn(kind, ("missing", "problem"))
        for key, example in (("loads", "a bag hangs on the arm"), ("fits", "M4 screw")): w = nf.gap(self.noted(**{key: ""})[0][1])[2]; self.assertIn(example, w); self.assertIn("explain why", w)
        self.assertEqual(nf.gap("something new")[2], "something new")

    CHAIN = [("air", "starts in mid-air, 8.0 above the bed: build the part up to it"), ("air", "26.3 mm of wall hangs in air 8.0 above the bed, and on 2 more layers here: build the part up to it"), ("air", "26.3 mm of wall hangs in air 8.0 above the bed"),
             ("bed", "first-layer edge: sharp"), ("bed", "first-layer edge: rounded, not chamfered"), ("bed", "first-layer edge: chamfered 0.30, the profile says 0.5"), ("bed", "first-layer edge: no flat face on the bed"), ("bed", "first-layer edge left sharp: too narrow there for the chamfer"),
             ("bore", "cylinder bore r 2.25: its top bridges and has no point"), ("bore", "bore r 2.25: too steep a point; the profile's stands 0.2 over the circle"), ("wall", "wall 0.55 thick, the profile's least is 0.80"), ("wall", "floor 0.40 thick, the profile's least is 0.60"),
             ("wall", "about 1.11 thick: 2 lines and 0.31 of filler. Whole lines are 0.80 or 1.20 or 1.61"), ("layer", "a flat face 10.25 above the bed prints at 10.20. If its height matters, draw it on a whole layer: 10.20 or 10.40"), ("corner", "sharp inside corner"),
             ("turn", "230 x 60 mm fits the 220 x 220 bed only when turned about 40 degrees"), ("size", "250 x 30 mm on the bed, and the bed is 220 x 220"), ("size", "260 mm high as printed, and the printer prints 250 mm high"),
             ("source", "a finished solid, no sketches: it can't be changed or rebuilt"), ("source", "sketch Base: not fully constrained, so a rebuild may move it"), ("source", "its curves are flat facets (40 edges), from an STL: no helper can see its bores. Draw it again with real circles"),
             ("rebuild", "one valid solid, please: 2 solids, valid True"), ("solid", "one valid solid, please: 1 solids, valid False"), ("rebuild", "doesn't rebuild: Pad: it failed"), ("rebuild", "no part in it: no body and no solid"), ("mesh", "the STL isn't clean: mesh closed False"),
             ("treatment", "the points, slopes and chamfers are used as they are in the project: Slope was changed by hand"), ("treatment", "the points, slopes and chamfers in the project are out of date: the shape changed. This check and the exported files use fresh ones"),
             ("treatment", "Top chamfer is switched off in the project, so the part doesn't have it"), ("treatment", "Slope and Bed chamfer are switched off in the project, so the part doesn't have them"),
             ("pad", "no place for silicone feet: too near an edge: 4.0 from its middle, and it needs 6.7"), ("pad", "no place for silicone feet: too near another pad"), ("pad", "no place for silicone feet: too thin there: it needs 1.8 of plastic behind the face"),
             ("pad", "no place for silicone feet: the place isn't on a flat face"), ("pad", "no place for silicone feet: its face hangs over the bed, so a recess in it would print in mid-air"), ("pad", "no place for silicone feet: it isn't cut yet"),
             ("pad", "the part can tip over: its middle of mass is outside its 4 pads")]

    def test_every_finding_says_what_is_wrong_and_then_how_to_fix_it(self):
        for rule, text in self.CHAIN:
            got = nf.finding(dict(rule=rule, text=text), True); self.assertEqual(len(got.split("\n")), 2, text)
            for t in got.split("\n"): self.assertRegex(t, r"^[A-Z0-9].*\.$")
            self.assertNotRegex(got, r"profile|bridges|filler|facets \(|helper|\br \d|fresh|please|\\\d", text)
        self.assertEqual(nf.finding(dict(rule="wall", text="something new"), True), "something new")

    def test_a_part_that_is_turned_for_you(self):
        """the 3MF has it turned, so there is nothing to do, unless the person opens the STL"""
        got = nf.finding(dict(rule="turn", text="146 x 250 mm fits the 235 x 235 bed only when turned about 45 degrees"), True)
        self.assertEqual(got, "Your part is 146 x 250 mm, and fits on the 235 x 235 mm bed only when it is turned about 45 degrees.\nThe 3MF gets it turned already. If you open the STL instead, turn it counter-clockwise in your slicer.")

    def test_one_name_for_the_panel_and_for_the_position(self):
        """the chain still says "way up": the panels don't"""
        big = dict(rule="size", text="250 x 30 mm on the bed, and the bed is 220 x 220", say="Too big for your bed this way up. It fits with the front on the bed.")
        note = dict(rule="treatment", text="the points, slopes and chamfers in the project are out of date: the print note changed. This check and the exported files use fresh ones")
        shown = [nf.finding(dict(rule=r, text=t), True) for r, t in self.CHAIN] + [nf.finding(big, True), nf.finding(note, True), nf.verdict(self.receipt([("note", "no print note: make one with partchain.sh --init")], checked=False))["shape"], nf.applied(dict(off_names=[], by_hand=[], stale=["the print note changed"], said=[]))[0]]
        for t in shown + [nf.gap(p)[2] for p in pn.problems({})]: self.assertNotRegex(t, r"(?i)print note|way up", t)

    def test_old_and_new_receipts_read_the_same(self):
        """the chain said "print note" until 2026-12-24, and receipts from then stay"""
        note = lambda t: nf.verdict(self.receipt([("note", t)], checked=False))
        self.assertEqual(note("no print note: make one"), note("no About Your Part file: make one"))
        off = "Slopes are turned off in the {}. Change the drawing there, or use a support."; self.assertEqual(nf._said(off.format("print note")), nf._said(off.format("About Your Part file"))); self.assertNotIn("print note", nf._said(off.format("print note")))
        self.assertEqual(nf.news("out of date: the print note changed"), nf.news("out of date: the answers in About Your Part changed"))
        for t in ("no print note: x", "no About Your Part file: x"): self.assertEqual(nf.verdict(self.receipt([("note", t)], checked=False))["missing"], ["print position", "loads", "fits"])

    def test_the_same_advice_is_given_once_and_every_other_one_is_there(self):
        """two kinds of wall finding have two kinds of advice; a place that hangs always has its own"""
        thin, strip, air = [dict(rule=r, text=t) for r, t in (self.CHAIN[10], self.CHAIN[12], self.CHAIN[2])]
        self.assertEqual([t.count("\n") for t in nf.findings([thin, thin, strip, strip, air, air])], [1, 0, 1, 0, 1, 1])

    def test_the_agreed_words(self):
        """the owner chose these, 2026-12-23"""
        self.assertEqual(nf.finding(dict(rule="wall", text=self.CHAIN[10][1]), False), "This wall is 0.55 mm thick. It needs at least 0.80 mm to print well."); self.assertEqual(nf.finding(dict(rule="wall", text=self.CHAIN[11][1]), False), "This floor or roof is 0.40 mm thick. It needs at least 0.60 mm to print well.")
        old = "the points, slopes and chamfers in the project are out of date: the print note changed and the printer's numbers changed. This check and the exported files use fresh ones"; t = nf.finding(dict(rule="treatment", text=old), True); self.assertIn("your answers in About Your Part changed and your printer settings changed.", t); self.assertNotIn("numbers", t + nf.finding(dict(rule="bed", text=self.CHAIN[5][1]), True))
        say = lambda text, **k: nf.finding(dict(rule="air", text=text, **k), False)
        self.assertEqual(say(self.CHAIN[0][1]), "This area starts in mid-air, 8.0 mm above the bed.\nExtend the part down to it, or choose another print position in the About Your Part panel.")
        no = lambda why: f"It got no slope: {why}. Change the drawing there, or use a support."; t = "26.3 mm of wall will print in mid-air, 8.0 mm above the bed."
        self.assertEqual(say(self.CHAIN[1][1], say=no("there is nothing beside it to build from")), t + " The same happens on 2 more layers.\nA slope couldn't be added here because there is no wall next to it. Change the drawing here, or use a support.")
        self.assertIn(" on 1 more layer.\n", say(self.CHAIN[1][1].replace("on 2", "on 1"))); self.assertEqual(say(self.CHAIN[2][1], say="Turn on supports in your slicer for this place."), t + "\nTurn on supports in your slicer for this area.")

    def test_slopes_turned_off_are_not_called_impossible(self):
        code = open(os.path.join(HERE, "../print_preflight/chain/partchain.py")).read(); off = "Slopes are turned off in the About Your Part file. Change the drawing there, or use a support."; self.assertIn(off, code)
        self.assertTrue(nf.finding(dict(rule="air", text=self.CHAIN[2][1], say=off), False).endswith("\nSlopes are turned off in the About Your Part panel. Change the drawing here, or use a support."))

    def test_every_reason_for_no_slope_has_its_words(self):
        code = open(os.path.join(HERE, "../print_preflight/chain/slope.py")).read(); why = set(re.findall(r'_No\("([^"]+)"\)', code)); self.assertGreater(len(why), 8); self.assertEqual(why, set(nf.NO_SLOPE))

    def test_the_words_match_what_the_checks_really_write(self):
        """the texts above, against the code that writes them: a new wording there must not quietly bring the jargon back"""
        code = "".join(open(os.path.join(HERE, "../print_preflight/chain", f)).read() for f in ("printcheck.py", "layers.py", "partchain.py", "treatment.py"))
        for part in ("thick, the profile's least is", "of filler. Whole lines are", ": its top bridges and has no point", "too steep a point; the profile's stands", "first-layer edge left sharp: too narrow there for the chamfer", '"rounded, not chamfered"', '"no flat face on the bed"', ", the profile says ", "sharp inside corner",
                     "starts in mid-air, ", "mm of wall hangs in air ", "more layers here", "If its height matters, draw it on a whole layer", "bed only when turned about", "mm on the bed, and the bed is", "mm high as printed, and the printer prints", "a finished solid, no sketches", "not fully constrained, so", "its curves are flat facets",
                     "one valid solid, please", "doesn't rebuild: ", "no part in it: ", "the STL isn't clean: ", "are used as they are in the project: ", "in the project are out of date: ", "switched off in the project, so the part doesn't have", "It got no slope: ", "Turn on supports in your slicer for this place.", "its roof stays flat, because a cone over it would leave less than", "says nothing about top chamfers, so the part gets none"): self.assertIn(part, code)

    def test_a_good_part_is_said_in_one_line(self):
        self.assertEqual(nf.headline(self.receipt()), "Hook follows the print rules."); self.assertEqual(nf.headline(self.receipt(warns=[("corner", "sharp inside corner")])), "Hook follows the print rules. Print Check has 1 finding to review.")

    def test_a_direction_can_be_an_axis_by_its_letter(self):
        for t, v in (("Z", [0, 0, 1]), ("z", [0, 0, 1]), (" -Z ", [0, 0, -1]), ("+x", [1, 0, 0]), ("- y", [0, -1, 0]), ("0, 0, 1", [0, 0, 1])): self.assertEqual(nf._vector(t), v, t)
        for t in ("", "W", "ZZ", "up", "1, 2", "0 0 z"): self.assertIsNone(nf._vector(t), t)
        push = dict(nf.form(GOOD), loads=[("pressure is applied from the top", "Z", "it presses the layers together")]); n = nf.build(push, {}); self.assertEqual(n["loads"][0]["stretch"], [0, 0, 1]); self.assertEqual(pn.problems(n), [])

    def test_what_cannot_be_read_as_a_direction_stays_and_is_said(self):
        f = dict(nf.form(GOOD), loads=[("a push", "sideways", "it's small")]); n = nf.build(f, {}); self.assertEqual(nf.form(n)["loads"][0], ("a push", "sideways", "it's small")); self.assertEqual(nf.build(nf.form(n), n), n)
        (p,) = pn.problems(n); kind, field, words = nf.gap(p); self.assertEqual((kind, field), ("missing", "loads")); self.assertIn("'sideways'", words); self.assertIn("a push", words); self.assertIn("Z", words)
        n = nf.build(dict(nf.form(GOOD), up="flat"), {}); self.assertEqual(nf.form(n)["up"], "flat"); (p,) = pn.problems(n); self.assertIn("'flat'", nf.gap(p)[2])

    def test_the_export_names_the_load_that_has_no_direction(self):
        """not "missing: loads", when a load is there"""
        say = lambda **k: nf.headline(self.receipt(self.noted(**k))); one = say(loads=[dict(what="a push", stretch=None)]); self.assertNotIn("panel: loads", one); self.assertIn("The load 'a push' has no direction", one)
        both = say(loads=[dict(what="a push", stretch="sideways")], fits=""); self.assertIn("Still missing in the About Your Part panel: fits.", both); self.assertIn("'sideways'", both)
        self.assertIn("room", say(fits=[dict(what="M4 screw", why="it slides in")]))

    def test_the_top_edges_start_without_a_chamfer_and_the_choice_is_written_down(self):
        """a file without the line is older than this choice, or written by hand: it gets none, and the check says so until it is saved here"""
        old = {k: v for k, v in pn.load(EXAMPLE).items() if k != "top_chamfer"}; f = nf.form(old); self.assertEqual(f["top"], "none"); self.assertEqual(nf.build(f, old)["top_chamfer"], "none")
        for c in ("bed", "printer", "none"): n = nf.build(dict(f, top=c), old); self.assertEqual(n["top_chamfer"], c); self.assertEqual(nf.form(n)["top"], c); self.assertEqual(pn.problems(n), []); self.assertEqual(nf.build(nf.form(n), n), n)

    def test_the_export_promises_slopes_only_when_a_part_gets_them(self):
        off = dict(slopes=False); self.assertIn("It adds pointed reliefs, slopes and chamfers to a copy", nf.export_words([{}])); self.assertIn("It adds pointed reliefs and chamfers to a copy", nf.export_words([off, off]))
        for n in ([], [None], [off, {}]): self.assertIn("slopes", nf.export_words(n))
        for w in (nf.apply_words, nf.layers_words): self.assertNotIn("slopes", w([off])); self.assertIn("slopes", w([{}]))

    def test_the_slopes_can_be_turned_off_and_the_default_leaves_no_line(self):
        old = pn.load(EXAMPLE); f = nf.form(old); self.assertTrue(f["slopes"]); self.assertNotIn("slopes", nf.build(f, old)); off = nf.build(dict(f, slopes=False), old); self.assertIs(off["slopes"], False); self.assertEqual(pn.problems(off), [])
        self.assertFalse(nf.form(off)["slopes"]); self.assertEqual(nf.build(dict(nf.form(off), slopes=True), off), nf.build(f, old))

    def test_the_top_edges_are_said_with_their_size(self):
        c = dict(first_layer=0.5, top=1.0, top_step=0.2); self.assertEqual(nf.top_choices(dict(chamfer=c)), [("none", "No chamfer"), ("printer", "The printer's size: 1 mm"), ("bed", "The same as the bed side: 0.5 mm")])
        got = lambda **k: dict(note={}, profile=dict(chamfer=c), prepared=k); self.assertEqual(nf.top_words(got(top_chamfer=dict(choice="none", size=0.0, smaller=0), top_chamfers=0)), "The top edges have no chamfer. You can add one in the About Your Part panel.")
        self.assertEqual(nf.top_words(got(top_chamfer=dict(choice="printer", size=1.0, smaller=0))), "The top edges have a chamfer of 1 mm, the printer's size.")
        r = got(top_chamfer=dict(choice="bed", size=0.5, smaller=0)); self.assertEqual(nf.top_words(r), "The top edges have a chamfer of 0.5 mm, the same as the bed side.")
        r["prepared"]["top_chamfer"]["smaller"] = 2; self.assertIn("2 edges have no room for it and got less", nf.top_words(r)); self.assertEqual(nf.top_words(dict(note=None, profile=dict(chamfer=c))), "")
        self.assertEqual(nf.top_words(got(top_chamfers=4)), "The top edges have a chamfer of 1 mm, the printer's size. An edge without enough room gets less.")      # a receipt from before 0.2.0

    def test_what_the_project_carries_is_said_in_words(self):
        c = dict(first_layer=0.5, top=1.0, top_step=0.2); r = dict(note={}, profile=dict(chamfer=c), prepared=dict(off=["Top chamfer"])); self.assertEqual(nf.top_words(r), "The top edges have no chamfer, because it is switched off in your project.")
        self.assertEqual(nf.top_words(dict(r, prepared=dict(by_hand=["x"]))), "The pointed reliefs, slopes and chamfers are the ones in your project.")
        f = dict(rule="treatment", text="Top chamfer is switched off in the project, so the part doesn't have it"); self.assertIn("Suppressed", nf.finding(f, True)); self.assertNotIn("Apply", nf.finding(f, True)); self.assertIn("Add Printing Treatments", nf.finding(dict(f, text="the points, slopes and chamfers in the project are out of date: the shape changed. This check and the exported files use fresh ones"), True))
        say = lambda **k: nf.applied(dict(off_names=[], by_hand=[], stale=[], said=[]) | k)
        self.assertEqual(nf.applied(None), ("aren't in your project yet.", "Add Them to Your Project", False)); self.assertEqual(say(), ("are in your project, and up to date.", "Make Them Again", False))
        self.assertEqual(say(stale=["the shape changed"]), ("are in your project, but they are out of date: the shape changed.", "Renew Them", False)); self.assertEqual(say(off_names=["Bed chamfer"])[0], "are in your project, and up to date. Switched off, and it stays off: Bed chamfer.")
        text, button, ask = say(by_hand=["Bed chamfer was changed by hand"]); self.assertTrue(ask); self.assertIn("Bed chamfer was changed by hand", text); self.assertIn("your changes are lost", text); self.assertEqual(button, "Replace My Changes")

    def test_a_part_too_big_says_what_would_fit(self):
        """the check gives the note's words. A receipt from before has none, and keeps the old advice"""
        f = dict(rule="size", text="250 x 30 mm on the bed, and the bed is 220 x 220", at=None); self.assertIn("in pieces", nf.finding(f, True))
        t = nf.finding(dict(f, say="It fits with the front on the bed."), True); self.assertTrue(t.endswith("\nIt fits with the front on the bed.")); self.assertNotIn("in pieces", t)

    def test_a_direction_is_named_by_the_view_cube(self):
        self.assertEqual(nf.up_words((1, 0, 0)), "left side on the bed"); self.assertEqual(nf.up_words((0, 1, 0)), "front on the bed"); self.assertIn("0.71", nf.up_words((0.70711, 0.70711, 0)))

    def test_a_weak_direction_is_shown_beside_the_suggested_one(self):
        m = dict(weakest=96, overhang=0, across=1, stands=True, fits=True); best = dict(m, weakest=504, across=0); t = nf.facts(m, best, [(0, 1, 0)])
        self.assertIn("The smallest layer is 96 mm\u00b2, and the print is most likely to split there. In the suggested position it is 504 mm\u00b2.", t); self.assertNotIn("In the suggested", nf.facts(best, best, []))

    def test_a_load_across_the_layers_is_named_with_what_to_do(self):
        """once: the list on top of the form has it, so the facts under the choice don't"""
        note = dict(up=[0, 0, 1], why_up="x", loads=[dict(what="a bag hangs on the arm", stretch=[0, 0, 1])], fits="none: x"); (p,) = pn.problems(note)
        self.assertEqual(nf.gap(p), ("problem", "loads", "'a bag hangs on the arm' pulls the layers apart in this print position. Choose another print position, or say why it holds."))
        self.assertNotIn("too big", nf.facts(dict(weakest=96, overhang=0, across=0, stands=True, fits=False), None, [(0, 1, 0)]))      # the top of the form says it, with what would fit
        self.assertNotIn("apart", nf.facts(dict(weakest=96, overhang=0, across=1, stands=True, fits=True), None, [(0, 0, 1)]))

    def test_a_layer_says_how_high_it_is_and_what_hangs_in_it(self):
        self.assertEqual(nf.layer_words(0, 60, 0.2, []), "Layer 1 of 60, from 0 to 0.2 mm above the bed.")
        t = nf.layer_words(11, 60, 0.2, [7.25, 1.0], 5.0); self.assertIn("Layer 12 of 60, from 2.2 to 2.4 mm", t); self.assertIn("2 lines will print in mid-air", t); self.assertIn("7.2 mm", t.replace("7.3", "7.2")); self.assertIn("Change the drawing here, or use a support.", t)
        self.assertIn("short enough", nf.layer_words(11, 60, 0.2, [1.0], 5.0))

    def test_the_next_hanging_layer_goes_round_and_leaves_short_strands_out(self):
        air = {3: [6.0], 5: [1.0], 9: [8.0]}; longest = lambda k: max(air.get(k, [0.0]))
        self.assertEqual([nf.next_hanging(k, 12, longest, 5.0) for k in (0, 3, 9)], [3, 9, 3]); self.assertIsNone(nf.next_hanging(0, 12, lambda k: 1.0, 5.0))
        self.assertEqual(nf.next_hanging(9, 12, lambda k: 6.0 if k == 9 else 0.0, 5.0), 9)

    def test_every_printed_size_says_what_it_is_for(self):
        prof = printer.profile(printer.START); rows = nf.size_rows(pn.sizes(prof))
        self.assertEqual([r[0] for r in rows], list(pn.sizes(prof))); self.assertTrue(all(r[2] for r in rows)); self.assertIn("4 lines", dict((r[0], r[2]) for r in rows)["WALL4"])


class Support(unittest.TestCase):
    AIR, WALL = dict(rule="air", text="x", at=[0, 0, 0]), dict(rule="wall", text="x", at=[0, 0, 0])

    def test_the_question_is_there_only_when_something_hangs(self):
        r = lambda f, w, **n: dict(fails=f, warns=w, note=n)
        self.assertIsNone(nf.support(r([], []))); self.assertIsNone(nf.support(r([self.WALL], [self.WALL], support="slicer")))
        self.assertEqual(nf.support(r([self.AIR], [])), ""); self.assertEqual(nf.support(r([], [self.AIR], support="slicer")), "slicer")
        self.assertIsNone(nf.support(dict(fails=[self.AIR], warns=[])))                            # a part that couldn't be checked has no note in its receipt

    def test_not_decided_leaves_no_line_in_the_note(self):
        old = dict(up=[0, 0, 1], mine=1); new = nf.with_support(old, "slicer"); self.assertEqual(new, dict(old, support="slicer")); self.assertEqual(nf.with_support(new, ""), old); self.assertNotIn("support", old)

    def test_the_form_keeps_the_choice(self):
        old = dict(pn.load(EXAMPLE), support="slicer"); self.assertEqual(nf.build(nf.form(old), old)["support"], "slicer")

    def test_the_export_says_to_turn_it_on_only_when_it_is_needed(self):
        r = dict(fails=[], warns=[self.AIR, self.AIR], note=dict(support="slicer")); self.assertIn("Print Check has 2 findings that show where they're needed.", nf.support_words(r)); self.assertIn("Turn on supports", nf.support_words(r))
        self.assertEqual(nf.support_words(dict(r, warns=[self.WALL])), ""); self.assertEqual(nf.support_words(dict(r, note={})), "")

    def test_a_height_is_on_the_layer_that_starts_there(self):
        at = lambda z, h=0.2, n=100: nf.layer_at(z, h, n)
        self.assertEqual([at(8.0), at(7.996), at(8.1), at(8.004)], [40, 40, 40, 40]); self.assertEqual(at(8.15), 41); self.assertEqual(at(0), 0); self.assertEqual(at(999), 99); self.assertEqual(at(15.0, 0.12, 999), 125)


if __name__ == "__main__":
    unittest.main()
