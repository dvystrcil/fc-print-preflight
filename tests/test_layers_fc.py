# SPDX-License-Identifier: GPL-3.0-or-later
# layers.py on parts whose answer is known by hand.   $APP freecadcmd $PWD/platform/freecad-workbench/tests/test_layers_fc.py   (needs FreeCAD; exit 0/1)
import os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["VT350_REPO"], "platform/freecad-workbench/tests"); sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD, Part
from print_preflight.chain import layers, printnote as pn
V = FreeCAD.Vector; box = lambda x, y, z, *at: Part.makeBox(x, y, z, V(*at))
P = pn.load(os.path.join(HERE, "../../../cad/data/print-profile.json")); UP = (0, 0, 1)
def rules(sh, up=UP): return [f["rule"] for f in layers.check(sh, up, P)]
def bridge(gap): return box(gap + 10, 6, 10).cut(box(gap, 6, 6, 5, 0, 0))


class Layers(unittest.TestCase):
    def test_whole_lines_are_right_and_filler_is_found(self):
        s = pn.sizes(P)
        for t in (s["WALL2"], s["WALL3"], s["WALL4"], s["WALL6"], 8.0): self.assertEqual(rules(box(30, t, 4)), [], t)
        f, = layers.check(box(30, 1.38, 4), UP, P); self.assertEqual(f["rule"], "wall"); self.assertIn("2 lines and", f["text"]); self.assertIn("1.61", f["text"])
        self.assertTrue(abs(float(f["text"].split()[1]) - 1.38) < 0.06, f["text"]); self.assertTrue(0 <= f["at"][1] <= 1.38 and 0 <= f["at"][0] <= 30, f["at"])

    def test_the_lines_lie_where_the_slicer_puts_them(self):
        w = [p for k, p in layers.paths(box(30, 8, 4), UP, P, 3) if k == "wall"]; self.assertEqual(len(w), 3)
        self.assertEqual([round(min(q[1] for q in p), 3) for p in w], [0.21, 0.602, 1.009]); self.assertTrue(all(q[2] == 0.7 for p in w for q in p))

    def test_a_face_between_two_layers(self):
        f, = layers.check(box(20, 20, 5.5), UP, P); self.assertEqual(f["rule"], "layer"); self.assertIn("5.40 or 5.60", f["text"]); self.assertEqual(rules(box(20, 20, 5.6)), [])
        f, = [f for f in layers.check(box(20, 20, 8).cut(box(8, 8, 3.1, 6, 6, 4.9)), UP, P)]; self.assertIn("4.90", f["text"])

    def test_a_strand_in_air_and_what_holds_it(self):
        self.assertEqual(rules(bridge(5)), []); r = layers.check(bridge(12), UP, P); f = r[0]; self.assertEqual([q["rule"] for q in r], ["air", "air"]);      # its two edges
        n = float(f["text"].split()[0]); self.assertTrue(11 <= n <= 12.1, n)
        self.assertTrue(5 <= f["at"][0] <= 17 and abs(f["at"][2] - 6.1) < 0.01, f["at"])
        built = bridge(12).fuse(Part.Face(Part.makePolygon([V(5, 0, 0), V(5, 0, 6), V(11, 0, 6), V(5, 0, 0)])).extrude(V(0, 6, 0))).removeSplitter()
        self.assertTrue(all("6.0 above" in f["text"] and float(f["text"].split()[0]) < 7 for f in layers.check(built, UP, P)), layers.check(built, UP, P))      # built up to half: half as long
        post = lambda top: layers.Sliced(Part.makeCompound([bridge(12), box(0.8, 6, top, 10.6, 0, 0)]), UP, P).air(30)[0].length
        self.assertLess(post(5.8), 6.5); self.assertGreater(post(5.6), 11)             # one empty layer under it holds, two don't

    def test_a_lying_bore_is_left_to_the_teardrop_rule(self):
        bore = box(30, 20, 20).cut(Part.makeCylinder(6, 20, V(15, 0, 10), V(0, 1, 0))); s = layers.Sliced(bore, UP, P)
        self.assertTrue(layers.hanging(s, 5.0)); self.assertEqual(rules(bore), [])
        self.assertEqual(set(rules(bore.fuse(bridge(12).translated(V(0, 30, 0))))), {"air"})

    def test_any_print_direction(self):
        a = layers.check(box(30, 1.38, 4), UP, P); t = box(30, 1.38, 4); t.Placement = FreeCAD.Placement(V(7, -3, 2), FreeCAD.Rotation(V(1, 2, 3), 77))
        up = t.Placement.Rotation.multVec(V(0, 0, 1)); b = layers.check(t, tuple(up), P); self.assertEqual([f["text"] for f in a], [f["text"] for f in b])
        self.assertLess(t.distToShape(Part.Vertex(V(*b[0]["at"])))[0], 0.01)             # the place is on the part as drawn

    def test_paths_mark_the_strand(self):
        k = {n for n, _ in layers.Sliced(bridge(12), UP, P).paths(30)}; self.assertEqual(k, {"wall", "air"}); self.assertEqual({n for n, _ in layers.Sliced(box(30, 1.38, 4), UP, P).paths(5)}, {"wall", "filler"})


LOG = open(os.environ.get("LAYERS_TEST_LOG", "/tmp/test_layers.log"), "w"); r = unittest.TextTestRunner(LOG, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Layers))
print("test_layers:", "OK" if r.wasSuccessful() else "FAILED"); LOG.close(); sys.stdout.flush(); os._exit(0 if r.wasSuccessful() else 1)
