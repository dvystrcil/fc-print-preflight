#!/usr/bin/env python3
# orient.py: which way up to print a part. Plain python: shapes are triangle lists. python3 platform/freecad/test_orient.py
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from print_preflight.chain import orient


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
