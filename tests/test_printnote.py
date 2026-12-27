#!/usr/bin/env python3
# Tests for printnote.py: plain python3, no FreeCAD (CI: .github/workflows/refresh-chain.yml).
#   python3 tests/test_printnote.py
import math, os, random, sys, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from print_preflight.chain import printnote as pn

GOOD = {"up": [0, 0, 1], "why_up": "largest flat face down, no supports",
        "loads": [{"what": "the jaw flexes over the edge", "stretch": [1, 0, 0]}],
        "fits": [{"what": "M3 screw in its bore", "clearance": 0.4, "why": "free fit"}]}


def note(**kw): return {**GOOD, **kw}


class Note(unittest.TestCase):
    def test_a_complete_note_has_no_problems(self):
        self.assertEqual(pn.problems(GOOD), [])

    def test_the_top_edges_take_the_printers_size_unless_the_note_says_the_beds(self):
        p = {"chamfer": {"first_layer": 0.5, "top": 1.0, "top_step": 0.2}}
        self.assertEqual(pn.top_chamfer(GOOD, p), ("none", 0.0)); self.assertEqual(pn.top_chamfer(note(top_chamfer="none"), p), ("none", 0.0)); self.assertEqual(pn.problems(note(top_chamfer="none")), []); self.assertEqual(pn.top_chamfer(note(top_chamfer="printer"), p), ("printer", 1.0)); self.assertEqual(pn.top_chamfer(note(top_chamfer="bed"), p), ("bed", 0.5))
        self.assertEqual(pn.problems(note(top_chamfer="bed")), []); bad = pn.problems(note(top_chamfer=0.5)); self.assertEqual(len(bad), 1); self.assertIn("top_chamfer", bad[0])

    def test_pads_are_optional_and_need_a_size_and_places(self):
        ok = {"what": "silicone feet", "diameter": 7.7, "height": 1.7, "at": [[10, 10, 0], [40, 10, 0]]}
        self.assertEqual(pn.pads(GOOD), []); self.assertEqual(pn.problems(note(pads=[ok])), []); self.assertEqual([p["at"] for p in pn.pads(note(pads=[ok]))], ok["at"]); self.assertEqual(pn.pads(note(pads=[ok]))[0]["diameter"], 7.7)
        for bad in ({"what": ""}, {"diameter": 0}, {"diameter": "7"}, {"height": -1}, {"height": True}, {"at": []}, {"at": [10, 10, 0]}, {"at": [[1, 2]]}, {"at": "below"}):
            n = note(pads=[{**ok, **bad}]); p = pn.problems(n); self.assertEqual(len(p), 1, bad); self.assertTrue(p[0].startswith("pads: "), p); self.assertEqual(pn.pads(n), [], bad)
        for bad in ("four feet", {}, [3], None): self.assertTrue(pn.problems(note(pads=bad)), bad); self.assertEqual(pn.pads(note(pads=bad)), [])

    def test_an_empty_note_names_everything_missing(self):
        text = " ".join(pn.problems({}))
        for word in ("up", "why_up", "loads", "fits"): self.assertIn(word, text)

    def test_a_part_with_no_load_or_no_fit_must_say_why(self):
        self.assertTrue(pn.problems(note(loads=[])))
        self.assertEqual(pn.problems(note(loads="none: a cover, nothing pushes on it", fits="none: it touches nothing")), [])

    def test_a_load_that_pulls_the_layers_apart_fails(self):
        p = pn.problems(note(loads=[{"what": "the hook's pull", "stretch": [0, 0, 1]}]))
        self.assertEqual(len(p), 1); self.assertIn("across the layers", p[0]); self.assertIn("the hook's pull", p[0])

    def test_a_direction_in_words_is_named_and_not_called_missing(self):
        """the panel keeps what it can't read (vt350#453). "123" is three characters, not a direction"""
        for t in ("sideways", "123"):
            (p,) = pn.problems(note(loads=[{"what": "a push", "stretch": t}])); self.assertIn(f"`stretch` isn't a direction: {t}", p); self.assertNotIn("missing", p)
            (p,) = pn.problems(note(up=t, loads="none: x")); self.assertIn(f"up: not a direction: {t}", p)

    def test_the_sign_and_length_of_the_stretch_do_not_matter(self):
        self.assertTrue(pn.problems(note(loads=[{"what": "x", "stretch": [0, 0, -7]}])))

    def test_it_is_judged_against_the_parts_own_up(self):
        self.assertTrue(pn.problems(note(up=[1, 0, 0])))
        self.assertEqual(pn.problems(note(up=[0, 1, 0])), [])

    def test_a_load_across_the_layers_passes_with_a_reason(self):
        self.assertEqual(pn.problems(note(loads=[{"what": "x", "stretch": [0, 0, 1], "accepted": "0.3 MPa across layers, PETG takes 20"}])), [])

    def test_a_load_without_a_direction_fails(self):
        self.assertTrue(pn.problems(note(loads=[{"what": "x"}])))
        self.assertTrue(pn.problems(note(loads=[{"what": "x", "stretch": [0, 0, 0]}])))

    def test_a_fit_needs_a_clearance_and_a_reason(self):
        self.assertTrue(pn.problems(note(fits=[{"what": "x", "clearance": 0.2}])))
        self.assertTrue(pn.problems(note(fits=[{"what": "x", "why": "y"}])))

    def test_an_exception_needs_a_place_a_rule_and_a_reason(self):
        ok = {"rule": "bore", "at": [1, 2, 3], "why": "a press fit"}
        self.assertEqual(pn.problems(note(exceptions=[ok])), [])
        for k in ok: self.assertTrue(pn.problems(note(exceptions=[{a: b for a, b in ok.items() if a != k}])), k)
        self.assertTrue(pn.problems(note(exceptions=[{**ok, "rule": "everything"}])))

    def test_an_exception_covers_its_own_rule_near_its_own_place(self):
        n = note(exceptions=[{"rule": "bore", "at": [1, 2, 3], "why": "a press fit"}])
        self.assertTrue(pn.excepted(n, "bore", (1.5, 2, 3)))
        self.assertFalse(pn.excepted(n, "bore", (9, 2, 3)))
        self.assertFalse(pn.excepted(n, "wall", (1, 2, 3)))


class Walls(unittest.TestCase):
    W = dict(line_outer=0.42, line_inner=0.45, layer_height=0.2)

    def test_one_line_is_its_own_width(self):
        self.assertAlmostEqual(pn.lines_width(1, **self.W), 0.42, places=3)

    def test_lines_side_by_side_overlap_a_little(self):
        # the slicer spaces lines by width - height * (1 - pi/4)
        self.assertAlmostEqual(pn.lines_width(2, **self.W), 0.42 + 0.42 - 0.2 * (1 - 0.785398), places=3)
        self.assertGreater(pn.lines_width(4, **self.W), pn.lines_width(3, **self.W))

    def test_profile(self):
        p = pn.wall_profile({"layer_height": 0.2, "wall": {"line_outer": 0.42, "line_inner": 0.45, "min_lines": 2, "min_floor_layers": 3}})
        self.assertAlmostEqual(p["min_wall"], 0.797, places=2); self.assertAlmostEqual(p["min_floor"], 0.6)

    def test_sizes_for_a_sketch(self):
        s = pn.sizes({"layer_height": 0.2, "wall": {"line_outer": 0.42, "line_inner": 0.45}})
        self.assertEqual(s, {"LAYER": 0.2, "LINE_OUT": 0.42, "LINE_IN": 0.45, "WALL2": 0.8, "WALL3": 1.21, "WALL4": 1.62, "WALL6": 2.43})
        for n in (2, 3, 4, 6): self.assertTrue(0 <= s[f"WALL{n}"] - pn.lines_width(n, **self.W) < 0.0101)      # never under a whole line


class Bed(unittest.TestCase):
    def test_how_far_a_part_must_turn_to_fit(self):
        sq = [220, 220]
        for x, y, turn in ((220, 220, 0), (280, 5, 45), (5, 280, 45), (221, 220, None), (100, 250, None), (312, 0.1, None), (290, 40, None)): self.assertEqual(pn.bed_turn(x, y, sq) if turn is None else round(pn.bed_turn(x, y, sq)), turn, (x, y))
        self.assertEqual([pn.bed_turn(200, 290, b) for b in ([300, 210], [210, 300])], [90, 0]); self.assertIsNone(pn.bed_turn(220, 290, [300, 210]))      # a quarter turn, only on a bed that isn't square

    def test_the_turn_is_right_and_never_missed(self):
        """against trying every half degree, on square and other beds: turned that far it fits, and None means no angle does"""
        r = random.Random(1); seen = set()
        for _ in range(1500):
            bed = r.choice(([220, 220], [300, 210], [210, 300])); x, y = r.uniform(1, 380), r.uniform(1, 120) if r.random() < 0.7 else r.uniform(1, 380); x, y = r.choice(((x, y), (y, x))); t = pn.bed_turn(x, y, bed)
            def over(d): c, s = abs(math.cos(math.radians(d))), abs(math.sin(math.radians(d))); return max(x * c + y * s - bed[0], x * s + y * c - bed[1])
            if t is None: self.assertGreater(min(over(d / 2) for d in range(181)), 0, (x, y, bed))
            else: self.assertLess(over(t), 1e-6, (x, y, bed, t)); seen.add("straight" if t == 0 else "quarter" if t == 90 else "between")
        self.assertEqual(seen, {"straight", "quarter", "between"})


class Support(unittest.TestCase):
    def test_only_a_known_choice(self):
        n = {"up": [0, 0, 1], "why_up": "a", "loads": "none: a", "fits": "none: a"}
        self.assertEqual(pn.problems(n), []); self.assertEqual(pn.problems(dict(n, support="slicer")), []); self.assertIn("support", " ".join(pn.problems(dict(n, support="magic"))))
        self.assertTrue(pn.slopes(n)); self.assertFalse(pn.slopes(dict(n, slopes=False))); self.assertEqual(pn.problems(dict(n, slopes=False)), []); self.assertIn("slopes", " ".join(pn.problems(dict(n, slopes="no")))); self.assertTrue(pn.slopes(dict(n, slopes="no")))


if __name__ == "__main__": unittest.main(verbosity=1)
