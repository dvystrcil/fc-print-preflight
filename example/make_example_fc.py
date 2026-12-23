# Draws the chain's example project, wall-hook.FCStd: a sheet, two constrained sketches, a pad and a pocket. No print
# preparation in it: the chain adds that. A person would draw the same thing by hand in FreeCAD.
#   $APP freecadcmd $PWD/platform/freecad-workbench/example/make_example_fc.py
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, "../../freecad"))
import FreeCAD, paramdoc as pd
V = FreeCAD.Vector
doc = FreeCAD.newDocument("wall_hook")
doc.License, doc.LicenseURL = "GPL-3.0-or-later", "https://www.gnu.org/licenses/gpl-3.0.html"      # FreeCAD's default is "All rights reserved"
P = pd.params(doc, {"BACK_H": (50.0, "back plate, height"), "THICK": (6.0, "plate and arm, thickness"), "REACH": (30.0, "arm, from the wall"),
                    "LIP_H": (14.0, "lip at the arm's end, height"), "WIDE": (16.0, "width along the wall"), "INNER": (3.0, "round in the inside corners"),
                    "SCREW_R": (2.25, "M4 screw, clearance radius"), "SCREW_1": (22.0, "lower screw, height"), "SCREW_2": (40.0, "upper screw, height")})
b = doc.addObject("PartDesign::Body", "Hook")
sk = pd.outline(b, "Profile", pd.frame(V(0, 0, 0), (0, 1, 0), (0, 0, 1)),
                [((0, 0), None), ((P.REACH, 0), None), ((P.REACH, P.LIP_H), None), ((P.REACH - P.THICK, P.LIP_H), None), ((P.REACH - P.THICK, P.THICK), P.INNER),
                 ((P.THICK, P.THICK), P.INNER), ((P.THICK, P.BACK_H), None), ((0, P.BACK_H), None)])
pd.pad(b, sk, P.WIDE, name="Hook_pad")
pd.pocket(b, pd.circles(b, "Screws", pd.frame(V(0, 0, 0), (-1, 0, 0), (0, 0, 1)), [(-(P.WIDE * 0.5), P.SCREW_1), (-(P.WIDE * 0.5), P.SCREW_2)], P.SCREW_R), name="Screw_holes")
doc.recompute(); bad = [o.Label for o in doc.Objects if not o.isValid()]
doc.saveAs(os.path.join(HERE, "wall-hook.FCStd"))
print("make_example:", "FAILED " + str(bad) if bad else f"OK {b.Shape.Volume:.1f} mm3"); sys.stdout.flush(); os._exit(1 if bad else 0)
