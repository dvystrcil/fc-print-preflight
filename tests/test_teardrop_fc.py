# Tests for teardrop.py: a slight point on every bore whose top or roof prints as a bridge. Needs FreeCAD:
#
#   $APP freecadcmd $PWD/tests/test_teardrop_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
#
# Not in CI (no FreeCAD there). SPDX-License-Identifier: GPL-3.0-or-later
import math, os, sys, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["PREFLIGHT_REPO"], "tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD, Part
from print_preflight.chain import teardrop as td

V = FreeCAD.Vector
UP = V(0, 0, 1)
P = dict(flank_deg=50.0, apex=0.2, overhang_deg=45.0)     # a printer's profile


def block():
    return Part.makeBox(30, 20, 20, V(-15, -10, 0))


def solid_at(sh, p, r=0.02):
    """True when a small ball at p lies inside sh"""
    return Part.makeSphere(r, p).common(sh).Volume > 1e-9


class Teardrop(unittest.TestCase):
    def test_flat_bore(self):
        """a bore along X: a shallow point toward UP, its tip 0.2 above the circle, no flat; the bottom half untouched"""
        r = 2.75
        b = block().cut(Part.makeCylinder(r, 40, V(-20, 0, 10), V(1, 0, 0)))
        new, rep = td.teardrop(b, UP, **P)
        self.assertTrue(new.isValid())
        self.assertEqual([x["kind"] for x in rep], ["flat"])
        self.assertEqual(rep[0]["action"], "teardrop")
        self.assertFalse(solid_at(new, V(0, 0, 10 + r + 0.15)))          # under the tip: cut
        self.assertTrue(solid_at(new, V(0, 0, 10 + r + 0.25)))           # past the tip: solid
        self.assertTrue(solid_at(new, V(0, 0, 10 - r - 0.1)))            # below the circle: solid
        # no flat: just below the tip, 0.3 to either side is solid (a flat cap 0.2 above the circle would be cut there)
        self.assertTrue(solid_at(new, V(0, 0.3, 10 + r + 0.15)))
        self.assertTrue(solid_at(new, V(0, -0.3, 10 + r + 0.15)))
        # the flanks: straight from the tip to the circle's tangent points. Halfway along one (outside the circle), just
        # inside it is cut and just outside is solid
        d = r + 0.2; ang = math.acos(r / d)
        tp = V(0, r * math.sin(ang), 10 + r * math.cos(ang)); tip = V(0, 0, 10 + d)
        m = (tp + tip) * 0.5; f = tip - tp; f.normalize(); n = V(0, -f.z, f.y)      # n: into the point
        self.assertGreater((m - V(0, 0, 10)).Length, r + 0.02)
        self.assertFalse(solid_at(new, m + n * 0.03))
        self.assertTrue(solid_at(new, m - n * 0.03))
        self.assertLess(new.Volume, b.Volume)
        self.assertAlmostEqual(new.BoundBox.XLength, 30, places=6)       # no change outside the part

    def test_upright_through(self):
        """a hole along UP, open both ends: walls only, untouched and listed"""
        b = block().cut(Part.makeCylinder(2.75, 30, V(0, 0, -5), UP))
        new, rep = td.teardrop(b, UP, **P)
        self.assertEqual([(x["kind"], x["action"]) for x in rep], [("upright", "none")])
        self.assertAlmostEqual(new.Volume, b.Volume, places=6)

    def test_tilted(self):
        """tilted 30 deg from UP: its wall overhangs at 60 deg, fine; tilted 60: 30 deg, so it gets a point"""
        for tilt, want in ((30.0, "none"), (60.0, "teardrop")):
            t = math.radians(tilt); a = V(math.sin(t), 0, math.cos(t))
            b = block().cut(Part.makeCylinder(2.0, 60, V(0, 0, 10) - a * 30, a))
            new, rep = td.teardrop(b, UP, **P)
            self.assertEqual([(x["kind"], x["action"]) for x in rep], [("tilted", want)], tilt)
            self.assertTrue(new.isValid())
            if want == "none": self.assertAlmostEqual(new.Volume, b.Volume, places=6)
            else: self.assertLess(new.Volume, b.Volume)

    def test_blind_from_below(self):
        """an upright hole from the bed ending in a roof: a cone over the roof, flanks at 50 deg"""
        r = 3.0
        b = block().cut(Part.makeCylinder(r, 8, V(0, 0, -1), UP))     # roof at Z 7
        new, rep = td.teardrop(b, UP, **P)
        self.assertEqual([(x["kind"], x["action"]) for x in rep], [("roof", "cone")])
        h = r * math.tan(math.radians(50.0))
        self.assertFalse(solid_at(new, V(0, 0, 7 + h - 0.2)))           # inside the cone, on its axis
        self.assertTrue(solid_at(new, V(0, 0, 7 + h + 0.3)))            # past its tip
        self.assertTrue(solid_at(new, V(r - 0.2, 0, 7.5)))              # outside the cone near the rim
        self.assertTrue(new.isValid())

    def test_counterbore_flat(self):
        """a counterbored bore along Y: both diameters get a point, each over its own length"""
        b = block().cut(Part.makeCylinder(2.75, 30, V(0, -15, 10), V(0, 1, 0)))
        b = b.cut(Part.makeCylinder(4.75, 6, V(0, -11, 10), V(0, 1, 0))).removeSplitter()   # c'bore Y -10..-5
        new, rep = td.teardrop(b, UP, **P)
        self.assertEqual(sorted((x["kind"], round(x["r"], 2)) for x in rep), [("flat", 2.75), ("flat", 4.75)])
        self.assertFalse(solid_at(new, V(0, -7, 10 + 4.75 + 0.1)))     # the counterbore's point
        self.assertFalse(solid_at(new, V(0, 5, 10 + 2.75 + 0.1)))      # the bore's point
        self.assertTrue(solid_at(new, V(0, 5, 10 + 4.75 + 0.1)))       # the counterbore's point stops at its floor
        self.assertTrue(new.isValid())

    def test_counterbore_from_below(self):
        """an upright counterbore from the bed: its annular roof gets a cone down to the bore, the bore goes on through"""
        b = block().cut(Part.makeCylinder(2.75, 30, V(0, 0, -5), UP)).cut(Part.makeCylinder(4.75, 6, V(0, 0, -1), UP))
        new, rep = td.teardrop(b.removeSplitter(), UP, **P)
        got = sorted((x["kind"], round(x["r"], 2), x["action"]) for x in rep)
        self.assertEqual(got, [("roof", 4.75, "cone"), ("upright", 2.75, "none")])
        self.assertFalse(solid_at(new, V(3.5, 0, 5.3)))                 # the cone over the annulus
        self.assertTrue(new.isValid())

    def test_excluded(self):
        """a bore the designer names (a magnet pocket) is listed and left round"""
        b = block().cut(Part.makeCylinder(2.75, 40, V(-20, 0, 10), V(1, 0, 0)))
        new, rep = td.teardrop(b, UP, exclude=lambda c, axis, r: abs(r - 2.75) < 0.01, **P)
        self.assertEqual([(x["kind"], x["action"]) for x in rep], [("flat", "excluded")])
        self.assertAlmostEqual(new.Volume, b.Volume, places=6)

    def test_missing(self):
        """missing() names a flat bore left without its point, and nothing once teardrop() has run"""
        b = block().cut(Part.makeCylinder(2.75, 40, V(-20, 0, 10), V(1, 0, 0)))
        self.assertEqual(len(td.missing(b, UP, **P)), 1)
        new, _ = td.teardrop(b, UP, **P)
        self.assertEqual(td.missing(new, UP, **P), [])

    def test_leaning_end_face(self):
        """a bore ending on a face that leans out over it: the point runs out through that face too, no skin left in it"""
        lean = Part.Face(Part.makePolygon([V(-15, -10, 0), V(8, -10, 0), V(13, -10, 20), V(-15, -10, 20), V(-15, -10, 0)])).extrude(V(0, 20, 0))
        b = lean.cut(Part.makeCylinder(0.4, 60, V(-30, 0, 10), V(1, 0, 0)))
        new, _ = td.teardrop(b, UP, **P)
        z = 10 + 0.4 + 0.1; x = 8 + z / 4                                # the face there, halfway up the point
        self.assertFalse(solid_at(new, V(x - 0.012, 0, z), 0.01))
        self.assertEqual(td.missing(new, UP, **P), [])
        self.assertEqual(len(new.Solids), 1)

    def test_blind_and_stepped_ends_stay(self):
        """a bore's closed end, or the step down to a narrower one, isn't dug into"""
        blind = block().cut(Part.makeCylinder(2.75, 20, V(-20, 0, 10), V(1, 0, 0)))
        step = blind.cut(Part.makeCylinder(1.0, 40, V(-20, 0, 10), V(1, 0, 0)))
        for b in (blind, step):
            new, _ = td.teardrop(b, UP, **P)
            self.assertTrue(solid_at(new, V(0.05, 0, 10 + 2.6)))
            self.assertTrue(solid_at(new, V(0.05, 0, 10 + 2.85)))

    def test_the_numbers_say_what_was_cut(self):
        """exact(), which the workbench draws its sketches from, gives the same point as the cutter, ends included"""
        for sh in (block().cut(Part.makeCylinder(2.75, 40, V(-20, 0, 10), V(1, 0, 0))), block().cut(Part.makeCylinder(2.75, 20, V(-20, 0, 10), V(1, 0, 0)))):
            cut = [c for _, c in td.classify(sh, UP, **P) if c is not None]; num = td.exact(sh, UP, **P)
            self.assertEqual((len(cut), len(num)), (1, 1)); n = num[0]
            again = td.point(n["start"], n["axis"], UP, n["r"], n["length"], n["apex"])
            self.assertAlmostEqual(cut[0].cut(again).Volume + again.cut(cut[0]).Volume, 0, places=6)

    def test_profile(self):
        """the settings from a printer's print profile"""
        import json, tempfile
        f = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        json.dump({"teardrop": {"flank_deg": 50, "apex": 0.2, "overhang_deg": 45}}, f); f.close()
        self.assertEqual(td.profile(f.name), dict(flank_deg=50.0, apex=0.2, overhang_deg=45.0))
        os.unlink(f.name)


s = unittest.defaultTestLoader.loadTestsFromTestCase(Teardrop)
try: ok = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(s).wasSuccessful()
except Exception: traceback.print_exc(file=sys.stdout); ok = False
sys.stdout.flush(); os._exit(0 if ok else 1)
