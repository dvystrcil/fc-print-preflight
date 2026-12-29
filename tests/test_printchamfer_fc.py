# Tests for printchamfer.py: 0.5 mm on the bed face's edges, 1.0 mm on the top edges. Needs FreeCAD:
#
#   $APP freecadcmd $PWD/tests/test_printchamfer_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there). SPDX-License-Identifier: GPL-3.0-or-later
import os, sys, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["PREFLIGHT_REPO"], "tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD, Part
from print_preflight.chain import printchamfer as pc

V = FreeCAD.Vector
UP = V(0, 0, 1)
P = dict(bottom=0.5, top=1.0, step=0.2)          # a printer's profile


class PrintChamfer(unittest.TestCase):
    def test_block(self):
        """a 20 x 10 x 8 block: 4 bed edges at 0.5, 4 top edges at 1.0, vertical edges untouched"""
        SHAPE = b = Part.makeBox(20, 10, 8)
        new, info = pc.chamfer(b, UP, **P)
        self.assertEqual((info["bottom"], info["top"]), (4, 4))
        self.assertEqual(info["reduced"] + info["skipped"], [])
        # a chamfer of d on an edge of length L removes d^2/2 * L (less at the corners)
        want = 0.5 ** 2 / 2 * 60 + 1.0 ** 2 / 2 * 60
        self.assertAlmostEqual(info["removed_mm3"], want, delta=0.05 * want)
        self.assertEqual(pc.sharp_edges(new, UP), [])
        self.assertEqual(pc.unchamfered(SHAPE, new, UP, **P), [])
        self.assertAlmostEqual(new.BoundBox.ZLength, 8.0, places=9)               # chamfers don't change the outline

    def test_stub_capped_by_its_length(self):
        """a lug flush with a block's top, on its X 0 side from Y 0.5 on: the side face's top edge is left a 0.5 stub
        (Y 0..0.5) between two wide faces, which the width rule alone gives the full 1.0. Capped at half its length: 0.2
        (OCC segfaulted on a 1.0 chamfer of a 0.5 stub)"""
        b = Part.makeBox(20, 10, 8).fuse(Part.makeBox(2, 9.5, 2, V(-2, 0.5, 6))).removeSplitter()
        want, reduced, skipped, bed, tops = pc.select(b, UP, **P)
        for i, (d, kind) in want.items():
            self.assertLessEqual(d, pc.STUB_FRAC * b.Edges[i].Length + 1e-9, (b.Edges[i].Length, d))
        stub = [i for i, e in enumerate(b.Edges) if abs(e.Length - 0.5) < 1e-6 and e.BoundBox.ZMin > 7.9 and abs(e.BoundBox.XMax) < 1e-6]
        self.assertEqual(len(stub), 1)
        self.assertEqual(want.get(stub[0], (None,))[0], 0.2)
        new, info = pc.chamfer(b, UP, **P)
        self.assertTrue(new.isValid())

    def test_turned(self):
        """the same block printed on its side (up = +Y): the bed is the Y = 0 face"""
        b = Part.makeBox(20, 10, 8)
        new, info = pc.chamfer(b, V(0, 1, 0), **P)
        self.assertEqual((info["bottom"], info["top"]), (4, 4))
        f = [x for x in new.Faces if isinstance(x.Surface, Part.Plane) and abs(x.CenterOfMass.y) < 1e-6][0]
        self.assertAlmostEqual(f.Area, (20 - 1) * (8 - 1), places=3)   # the bed face shrank 0.5 all round

    def test_u_channel_rims_reduced(self):
        """a U with 2 mm walls, open at the top: its rims (2 mm wide) get less than 1.0 and are reported"""
        SHAPE = u = Part.makeBox(20, 14, 10).cut(Part.makeBox(22, 10, 9, V(-1, 2, 1)))
        new, info = pc.chamfer(u, UP, **P)
        self.assertTrue(new.isValid())
        self.assertTrue(info["reduced"])
        self.assertTrue(all(d < 1.0 for k, w, d in info["reduced"]))
        self.assertTrue(all(abs(d / 0.2 - round(d / 0.2)) < 1e-6 for k, w, d in info["reduced"]))   # whole layers
        skip = {x for k, x, c in info["skipped"]}             # the U-shaped ends (2 mm walls) are too narrow for 0.5
        self.assertEqual({k for k, x, c in info["skipped"]}, {"bottom"})
        self.assertEqual(pc.sharp_edges(new, UP, skip=skip), [])
        self.assertEqual(pc.unchamfered(SHAPE, new, UP, **P, skip=skip), [])

    def test_the_top_can_have_the_beds_own_size(self):
        """exact=True: the top edges get 0.5 as given, though it is no whole number of layers; a narrow face still steps down in
        whole layers, so nothing gets a size between two layers but the one that was asked for"""
        b = Part.makeBox(20, 10, 8); new, info = pc.chamfer(b, UP, bottom=0.5, top=0.5, step=0.2, exact=True); self.assertEqual((info["bottom"], info["top"], info["reduced"], info["failed"]), (4, 4, [], []))
        top, = [f for f in new.Faces if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).z > 0.99]; bed, = [f for f in new.Faces if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).z < -0.99]
        self.assertAlmostEqual(top.Area, 19 * 9, 5); self.assertAlmostEqual(bed.Area, top.Area, 5); self.assertEqual(pc.unchamfered(b, new, UP, 0.5, 0.5, 0.2), [])
        w = Part.makeBox(20, 1.5, 8); new, info = pc.chamfer(w, UP, bottom=0.5, top=0.5, step=0.2, exact=True); self.assertEqual(sorted({d for k, x, d in info["reduced"] if k == "top"}), [0.2, 0.4]); self.assertEqual([x for x in info["skipped"] if x[0] == "top"], [])

    def test_a_refused_edge_steps_down_in_whole_layers(self):
        self.assertEqual(pc._tries(1.0, 0.2), [1.0, 0.8, 0.6]); self.assertEqual(pc._tries(0.4, 0.2), [0.4, 0.2]); self.assertEqual(pc._tries(0.5, 0.2), [0.5, 0.4, 0.2]); self.assertEqual(pc._tries(0.5, 0.2, exact=False), [0.5, 0.3])

    def test_sizes(self):
        """the top is whole layers (0.5 refused); the first-layer size is one tuned value, never stepped: on a 20 x 2.5 x 8
        fin the long top edges (face 2.5 wide: 0.3 x 2.5 = 0.75) get 0.6, the short ones (the 2.5 x 8 end faces:
        2A/P = 1.9, 0.57) 0.4; the first-layer edges take 0.5 where the face allows 0.5 and are skipped where it doesn't"""
        b = Part.makeBox(20, 10, 8)
        with self.assertRaises(ValueError): pc.chamfer(b, UP, bottom=0.5, top=0.5, step=0.2)
        w = Part.makeBox(20, 2.5, 8)
        new, info = pc.chamfer(w, UP, **P)
        self.assertEqual(sorted({d for k, x, d in info["reduced"] if k == "top"}), [0.4, 0.6])
        self.assertEqual([x for x in info["reduced"] if x[0] == "bottom"], [])
        self.assertEqual(info["skipped"], [])                       # every face here allows 0.5 (narrowest: 0.57)
        self.assertEqual(pc.unchamfered(w, new, UP, **P), [])
        # a 1.5 mm fin: its faces allow 0.42 and 0.38, under the 0.5 first-layer size: those edges are skipped (reported),
        # not given an untested 0.4; its top edges step down to 0.2 (0.38) and 0.4 (0.42)
        t = Part.makeBox(20, 1.5, 8)
        new, info = pc.chamfer(t, UP, **P)
        self.assertEqual(info["bottom"], 0)
        self.assertEqual(sorted({k for k, x, c in info["skipped"]}), ["bottom"])
        self.assertEqual(sorted({d for k, x, d in info["reduced"]}), [0.2, 0.4])
        self.assertEqual(pc.unchamfered(t, new, UP, **P, skip={x for k, x, c in info["skipped"]}), [])

    def test_bore_left_sharp_boss_chamfered(self):
        """a plate with a through hole and a round boss: the hole's mouth stays sharp (owner: bores need none),
        the boss (an outside curve) is chamfered"""
        SHAPE = p = Part.makeBox(20, 20, 5).cut(Part.makeCylinder(2, 7, V(10, 10, -1))).fuse(
            Part.makeCylinder(3, 8, V(30, 10, 0))).removeSplitter()
        new, info = pc.chamfer(p, UP, **P)
        self.assertEqual((info["bottom"], info["top"]), (5, 5))         # the box's 4 + the boss's 1, each
        hole = [f for f in new.Faces if isinstance(f.Surface, Part.Cylinder) and abs(f.Surface.Radius - 2) < 1e-6]
        self.assertTrue(hole and all(abs(f.Area - 2 * 3.14159265 * 2 * 5) < 0.01 for f in hole))   # untouched
        self.assertEqual(pc.sharp_edges(new, UP), [])
        self.assertEqual(pc.unchamfered(SHAPE, new, UP, **P), [])

    def test_force_and_leave(self):
        """the part's own exceptions: a 0.5 lead-in forced on a bore's top mouth (the rules leave bores sharp), and
        one top edge left sharp (a seat): both listed, the rest as the rules say"""
        p = Part.makeBox(20, 20, 5).cut(Part.makeCylinder(2, 7, V(10, 10, -1)))
        mouth = lambda e: 0.5 if (isinstance(e.Curve, Part.Circle) and e.BoundBox.ZMin > 4.9) else None
        seat = lambda e: e.BoundBox.ZMin > 4.9 and e.BoundBox.XMax < 0.1               # the top edge at X 0
        new, info = pc.chamfer(p, UP, force=mouth, leave=seat, **P)
        self.assertEqual((len(info["forced"]), len(info["left"])), (1, 1))
        self.assertEqual((info["bottom"], info["top"]), (4, 4))        # the box's 4 + the mouth; 3 box tops
        hole = [f for f in new.Faces if isinstance(f.Surface, Part.Cylinder) and abs(f.Surface.Radius - 2) < 1e-6]
        self.assertTrue(hole and all(f.Area < 2 * 3.14159265 * 2 * 5 - 1.0 for f in hole))   # the mouth cut back
        self.assertEqual(len(pc.sharp_edges(new, UP)), 1)              # the seat, and only it
        self.assertEqual(pc.unchamfered(p, new, UP, force=mouth, leave=seat, **P), [])

    def test_unchamfered_finds_a_missed_edge(self):
        """unchamfered() names an edge that should have been chamfered and wasn't"""
        b = Part.makeBox(20, 10, 8)
        want = pc.select(b, UP, **P)[0]
        i = sorted(want)[0]
        part = b.makeChamfer(1.0, [b.Edges[k] for k in sorted(want)[1:]])       # all but one
        self.assertEqual(pc.unchamfered(b, part, UP, **P), [pc._mid(b.Edges[i])])

    def test_concave_left_alone(self):
        """an L (step): the inside corner of the step is concave and isn't chamfered"""
        SHAPE = l = Part.makeBox(20, 10, 4).fuse(Part.makeBox(8, 10, 10)).removeSplitter()
        new, info = pc.chamfer(l, UP, **P)
        self.assertTrue(new.isValid())
        self.assertEqual(info["bottom"], 4)
        self.assertEqual(info["top"], 7)                     # the tall top's 4 + the step's 3 outer (not the inside one)
        self.assertEqual(pc.sharp_edges(new, UP), [])
        self.assertEqual(pc.unchamfered(SHAPE, new, UP, **P), [])


s = unittest.defaultTestLoader.loadTestsFromTestCase(PrintChamfer)
try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(s).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
