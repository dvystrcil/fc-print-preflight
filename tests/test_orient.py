#!/usr/bin/env python3
# orient.py: which way up to print a part. Plain python: shapes are triangle lists. python3 tests/test_orient.py
import math, os, random, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from print_preflight.chain import orient, printnote as pn


def prism(poly, x0, x1):
    """a (y, z) outline, counter-clockwise seen from +X, convex pieces given as a list of outlines sharing whole edges"""
    out = []; edges = {}
    for p in poly:
        for i in range(1, len(p) - 1):
            a, b, c = p[0], p[i], p[i + 1]
            out += [((x1, *a), (x1, *b), (x1, *c)), ((x0, *a), (x0, *c), (x0, *b))]
        for a, b in zip(p, p[1:] + p[:1]): edges[(a, b)] = 1
    for a, b in edges:
        if (b, a) in edges: continue
        out += [((x0, *a), (x0, *b), (x1, *b)), ((x0, *a), (x1, *b), (x1, *a))]
    return out


def box(x, y, z): return prism([[(0, 0), (y, 0), (y, z), (0, z)]], 0, x)


# a wall hook: a back plate (z), an arm (y) and a lip, 16 wide in x
HOOK = prism([[(0, 0), (6, 0), (6, 6), (0, 6)], [(0, 6), (6, 6), (6, 50), (0, 50)], [(6, 0), (24, 0), (24, 6), (6, 6)],
              [(24, 0), (30, 0), (30, 6), (24, 6)], [(24, 6), (30, 6), (30, 16), (24, 16)]], 0, 16)
# a hanging hoop's outline, 146 x 250: its corners are cut, so it fits a 235 bed from corner to corner, and a 146 x 250 rectangle doesn't
HOOP = [(0, 0), (30, 0), (146, 100), (146, 150), (30, 250), (0, 250)]
X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)


def along(up, axis): return abs(sum(a * b for a, b in zip(up, axis))) > 0.99


class Orient(unittest.TestCase):
    def test_a_layers_area(self):
        self.assertAlmostEqual(orient.section(box(10, 20, 30), Z, 7), 200, places=6); self.assertAlmostEqual(orient.section(HOOK, Y, 15), 96, places=6)

    def test_a_hook_is_suggested_on_its_side(self):
        r = orient.rank(HOOK); self.assertTrue(along(r[0]["up"], X), r[0]); self.assertAlmostEqual(r[0]["weakest"], 30 * 6 + 44 * 6 + 60, delta=1)
        front = next(o for o in r if along(o["up"], Y)); self.assertAlmostEqual(front["weakest"], 96, delta=1)

    def test_a_load_decides_over_the_shape(self):
        r = orient.rank(HOOK, loads=[X]); self.assertFalse(along(r[0]["up"], X)); self.assertEqual(r[0]["across"], 0); self.assertEqual(next(o for o in r if along(o["up"], X))["across"], 1)

    def test_a_plate_lies_flat(self): self.assertTrue(along(orient.rank(box(60, 40, 4))[0]["up"], Z))

    def test_the_fewest_overhangs_among_the_strong_ones(self):
        tee = prism([[(0, 0), (10, 0), (10, 20), (0, 20)], [(-20, 20), (0, 20), (10, 20), (30, 20), (30, 26), (-20, 26)]], 0, 40)
        up = next(o for o in orient.rank(tee) if o["up"][2] > 0.9); down = next(o for o in orient.rank(tee) if o["up"][2] < -0.9)
        self.assertAlmostEqual(up["overhang"], 40 * 40, delta=1); self.assertAlmostEqual(down["overhang"], 0, delta=1)

    def test_it_must_stand_by_itself(self):
        lean = prism([[(0, 0), (5, 0), (45, 40), (40, 40)]], 0, 10)
        self.assertFalse([o for o in orient.rank(lean) if o["up"][2] > 0.99 and o["stands"]])

    def test_too_big_for_the_bed_comes_last(self):
        r = orient.rank(box(320, 40, 4), bed=(220, 220)); self.assertFalse(r[0]["fits"]); self.assertTrue(orient.rank(box(100, 40, 4), bed=(220, 220))[0]["fits"])
        self.assertTrue(orient.rank(box(280, 5, 4), bed=(220, 220))[0]["fits"])          # from corner to corner

    def test_the_outline_counts_not_the_box_round_it(self):
        r = orient.rank(prism([HOOP], 0, 8), bed=(235, 235)); flat = [o for o in r if along(o["up"], X)]; self.assertEqual([o["fits"] for o in flat], [True, True]); self.assertEqual(orient.too_big(r, flat[0]), "")
        self.assertFalse(next(o for o in orient.rank(box(146, 250, 8), bed=(235, 235)) if along(o["up"], Z))["fits"])

    def test_how_a_part_lies_on_the_bed(self):
        """straight when that fits; else turned the way that leaves the most room, counter-clockwise; None when no way fits"""
        self.assertEqual(orient.lie([(0, 0), (200, 0), (200, 100), (0, 100)], (220, 220))[0], 0); self.assertIsNone(orient.lie([(0, 0), (146, 0), (146, 250), (0, 250)], (235, 235)))
        way = lambda P: orient.lie(P, (235, 235))[0]; lean = [(0, 0), (30, 0), (146, 116), (146, 250), (116, 250), (0, 134)]; other = [(-x, y) for x, y in lean]
        self.assertEqual((way(lean) + way(other)) % 90, 0); self.assertNotEqual(way(lean), way(other))      # its mirror image turns the other way (a quarter turn more is the same on a square bed)

    def test_no_rectangle_that_fits_is_missed(self):
        """one that fits by a hair too, however it lies in the drawing: as good as printnote.bed_turn(), which knows rectangles only"""
        r = random.Random(2); n = 0
        for _ in range(400):
            bed = r.choice(([220, 220], [300, 210])); a = math.radians(r.uniform(0, 180)); x, y = r.uniform(200, 312), r.uniform(0.1, 60); fits = pn.bed_turn(x, y, bed) is not None; n += fits
            P = [(u * math.cos(a) - v * math.sin(a), u * math.sin(a) + v * math.cos(a)) for u, v in ((0, 0), (x, 0), (x, y), (0, y))]; got = orient.lie(P, bed); self.assertEqual(got is not None, fits, (x, y, bed, a))
            if got: _, c, s, x0, x1, y0, y1 = got; self.assertTrue(all(x0 - 1e-6 <= c * u - s * v <= x1 + 1e-6 and y0 - 1e-6 <= s * u + c * v <= y1 + 1e-6 for u, v in P)); self.assertTrue(x1 - x0 <= bed[0] + 2e-3 and y1 - y0 <= bed[1] + 2e-3)
        self.assertTrue(50 < n < 350, n)

    def test_the_height_counts_when_it_is_known(self):
        up = lambda **k: next(o for o in orient.rank(box(60, 40, 250), bed=(220, 220), **k) if o["up"][2] > 0.9)
        self.assertTrue(up()["fits"]); self.assertTrue(up(high=250)["fits"]); m = up(high=249); self.assertEqual((m["fits"], m["low"]), (False, False)); self.assertTrue(up(high=300)["low"])

    def test_a_part_that_does_not_fit_says_what_would(self):
        """in four ways: another side fits; only one where it tips over; none; and without a print height the words don't claim one"""
        def said(part, up, **k): r = orient.rank(part, bed=(220, 220), **k); return orient.too_big(r, next(o for o in r if along(o["up"], up)), k.get("high")).replace("rear", "front")      # a plain box is the same from both
        self.assertEqual(said(box(100, 40, 40), Z), "")
        self.assertEqual(said(box(150, 260, 200), Z, high=265), "Too big for your bed this way up. It fits with the front on the bed.")
        self.assertEqual(said(box(150, 260, 200), Z), "Too big for your bed this way up. The bed has room for it with the front down. It is 260 mm high then.")
        tall = said(box(100, 40, 210), Z, high=200); self.assertTrue(tall.startswith("Too high for your printer this way up. It fits with the "), tall)
        self.assertEqual(said(box(60, 400, 10), Z, high=500), "Too big for your bed this way up. It fits only with the front on the bed, and may tip over there. Printing it in pieces is safer.")
        self.assertEqual(said(box(400, 400, 400), Z, high=265), "This part is too big for your printer on every flat side that was tried. Make it smaller, or cut it into pieces.")
        self.assertEqual(said(box(400, 400, 400), Z), "This part is too big for your bed on every flat side that was tried. Make it smaller, or cut it into pieces.")

    def test_any_direction_can_be_measured(self):
        self.assertAlmostEqual(orient.measure(HOOK, (0, 1, 0))["weakest"], 96, delta=1)

    def test_layer_lines(self):
        a = orient.outline(box(10, 20, 30), Z, 15); self.assertTrue(a); self.assertTrue(all(abs(p[2] - 15) < 1e-9 for s in a for p in s))

    def test_it_says_why(self):
        r = orient.rank(HOOK); self.assertIn("smallest layer", orient.why(r[0], [])); self.assertIn("no load", orient.why(r[0], [Y]))


if __name__ == "__main__": unittest.main()
