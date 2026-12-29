# Tests for meshcheck.py: is a printable mesh a closed solid, and which faces of a CAD shape fold. Needs FreeCAD:
#
#   $APP freecadcmd $PWD/tests/test_meshcheck_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there). Fixtures: a box (clean); its mesh with one facet removed (open); a face swept from a
# cubic whose control polygon crosses itself, so the curve loops and the surface passes through itself (a fold).
# SPDX-License-Identifier: GPL-3.0-or-later
import os, sys, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["PREFLIGHT_REPO"], "tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD, Part, Mesh
from print_preflight.chain import meshcheck

V = FreeCAD.Vector


def looped_face():
    """a cubic in XZ whose control polygon crosses itself (a loop), swept 5 mm along Y"""
    c = Part.BezierCurve(); c.setPoles([V(0, 0, 0), V(20, 0, 10), V(-10, 0, 10), V(10, 0, 0)])
    return c.toShape().extrude(V(0, 5, 0)).Faces[0]


class MeshCheck(unittest.TestCase):
    def test_box_is_clean(self):
        b = Part.makeBox(10, 20, 30)
        r = meshcheck.mesh_report(meshcheck.shape_mesh(b))
        self.assertTrue(r["ok"], r); self.assertTrue(r["closed"]); self.assertAlmostEqual(r["volume"], 6000, delta=1)
        self.assertEqual(meshcheck.folded_faces(b), [])

    def test_clean_mesh_keeps_the_finest_clean_setting(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            m, s, r, tried = meshcheck.clean_mesh(Part.makeCylinder(5, 10), os.path.join(d, "c.stl"))
            self.assertTrue(r["ok"], r); self.assertEqual(s, meshcheck.LADDER[0]); self.assertEqual(len(tried), 1)
            self.assertLess(abs(r["dv"]), 0.005)

    def test_clean_mesh_steps_down_the_ladder_and_falls_back_to_the_first(self):
        # a volume guard nothing can meet: every setting is tried, and the finest one is what gets written
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.stl")
            m, s, r, tried = meshcheck.clean_mesh(Part.makeCylinder(5, 10), p, max_dv=-1)
            self.assertEqual(len(tried), len(meshcheck.LADDER)); self.assertEqual(s, meshcheck.LADDER[0])   # all equal
            self.assertEqual(Mesh.Mesh(p).CountFacets, meshcheck.shape_mesh(Part.makeCylinder(5, 10)).CountFacets)

    def test_rank_prefers_closed_then_manifold_then_fewer_crossings(self):
        r = lambda c, m, n: dict(closed=c, manifold=m, crossings=n)
        got = sorted([r(False, True, 0), r(True, True, 9), r(True, False, 0), r(True, True, 2)], key=meshcheck._rank)
        self.assertEqual(got, [r(True, True, 2), r(True, True, 9), r(True, False, 0), r(False, True, 0)])

    def test_without_slivers(self):
        # a box with a 0.05 x 0.01 x 0.01 mm nub on one face: faces of 0.0005 mm2 and less
        b = Part.makeBox(10, 10, 10).fuse(Part.makeBox(0.05, 0.01, 0.01, V(10, 5, 5))).removeSplitter()
        self.assertTrue(any(f.Area < meshcheck.SLIVER_MM2 for f in b.Faces))
        r = meshcheck.without_slivers(b, max_dv=1.0)
        self.assertIsNotNone(r); self.assertTrue(r.isValid())
        self.assertFalse(any(f.Area < meshcheck.SLIVER_MM2 for f in r.Faces))
        self.assertIsNone(meshcheck.without_slivers(Part.makeBox(10, 10, 10)))     # nothing to remove
        self.assertIsNone(meshcheck.without_slivers(b, max_dv=-1.0))               # the volume guard

    def test_open_mesh_is_not_closed(self):
        m = meshcheck.shape_mesh(Part.makeBox(10, 20, 30))
        m.removeFacets([0])
        r = meshcheck.mesh_report(m)
        self.assertFalse(r["closed"]); self.assertFalse(r["ok"])
        self.assertIn("mesh closed False", meshcheck.report_text(r))

    def test_looped_face_is_found(self):
        f = looped_face()
        self.assertTrue(f.isValid())                       # valid to Part: the point of the check
        sh = Part.makeCompound([Part.makeBox(5, 5, 5, V(40, 0, 0)), f])
        got = meshcheck.folded_faces(sh)
        self.assertEqual([g[0] for g in got], [6], got)    # the box's 6 faces are clean; face 6 loops
        self.assertGreater(got[0][3], 0)


s = unittest.defaultTestLoader.loadTestsFromTestCase(MeshCheck)
try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(s).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
