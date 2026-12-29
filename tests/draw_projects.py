# Draws the two projects that come with Print Preflight: the example, example/wall-hook.FCStd, and the bracket the tests change,
# tests/bracket.FCStd. A sheet, constrained sketches, pads and pockets, and no print preparation: the chain adds that. A person would
# draw the same by hand in FreeCAD, and can edit the files there. SPDX-License-Identifier: GPL-3.0-or-later
#   $APP freecadcmd $PWD/tests/draw_projects.py        # draws the ones that aren't there; to draw one again, delete it
import os, sys, traceback
HERE = os.path.dirname(os.path.abspath(__file__)); WB = os.path.join(HERE, ".."); sys.path.insert(0, WB)
import FreeCAD
from print_preflight.chain import paramdoc as pd
V = FreeCAD.Vector


def new(name):
    doc = FreeCAD.newDocument(name)
    doc.License, doc.LicenseURL = "GPL-3.0-or-later", "https://www.gnu.org/licenses/gpl-3.0.html"      # FreeCAD's default is "All rights reserved"
    return doc


def hook():
    doc = new("wall_hook")
    P = pd.params(doc, {"BACK_H": (50.0, "back plate, height"), "THICK": (6.0, "plate and arm, thickness"), "REACH": (30.0, "arm, from the wall"),
                        "LIP_H": (14.0, "lip at the arm's end, height"), "WIDE": (16.0, "width along the wall"), "INNER": (3.0, "round in the inside corners"),
                        "SCREW_R": (2.25, "M4 screw, clearance radius"), "SCREW_1": (22.0, "lower screw, height"), "SCREW_2": (40.0, "upper screw, height")})
    b = doc.addObject("PartDesign::Body", "Hook")
    sk = pd.outline(b, "Profile", pd.frame(V(0, 0, 0), (0, 1, 0), (0, 0, 1)),
                    [((0, 0), None), ((P.REACH, 0), None), ((P.REACH, P.LIP_H), None), ((P.REACH - P.THICK, P.LIP_H), None), ((P.REACH - P.THICK, P.THICK), P.INNER),
                     ((P.THICK, P.THICK), P.INNER), ((P.THICK, P.BACK_H), None), ((0, P.BACK_H), None)])
    pd.pad(b, sk, P.WIDE, name="Hook_pad")
    pd.pocket(b, pd.circles(b, "Screws", pd.frame(V(0, 0, 0), (-1, 0, 0), (0, 0, 1)), [(-(P.WIDE * 0.5), P.SCREW_1), (-(P.WIDE * 0.5), P.SCREW_2)], P.SCREW_R), name="Screw_holes")
    return doc


def bracket():
    """an L bracket, 20 wide along X, with one bore through its wall along Y"""
    doc = new("bracket"); P = pd.params(doc, {"WIDE": (20.0, "width"), "FOOT": (30.0, "foot, length"), "TALL": (30.0, "wall, height"), "THICK": (6.0, "foot and wall, thickness")})
    b = doc.addObject("PartDesign::Body", "Bracket")
    sk = pd.outline(b, "Profile", pd.frame(V(0, 0, 0), (0, 1, 0), (0, 0, 1)),
                    [((0, 0), None), ((P.FOOT, 0), None), ((P.FOOT, P.THICK), None), ((P.THICK, P.THICK), 2.0), ((P.THICK, P.TALL), None), ((0, P.TALL), None)])
    pd.pad(b, sk, P.WIDE); pd.pocket(b, pd.circles(b, "Bore", pd.frame(V(0, 0, 0), (-1, 0, 0), (0, 0, 1)), [(-10.0, 20.0)], 2.75)); return doc


said = []
for path, draw in (("example/wall-hook.FCStd", hook), ("tests/bracket.FCStd", bracket)):
    if os.path.exists(os.path.join(WB, path)): said.append(f"{path} is already there"); continue
    try:
        doc = draw(); doc.recompute(); bad = [o.Label for o in doc.Objects if not o.isValid()]
        if bad: raise RuntimeError(f"doesn't build: {bad}")
        doc.saveAs(os.path.join(WB, path)); said.append(f"{path} drawn, {next(o for o in doc.Objects if o.TypeId == 'PartDesign::Body').Shape.Volume:.1f} mm3")
    except Exception: traceback.print_exc(file=sys.stdout); said.append(f"FAILED {path}")
print("\n".join(said)); bad = any(s.startswith("FAILED") for s in said); print("draw_projects:", "FAILED" if bad else "OK"); sys.stdout.flush(); os._exit(1 if bad else 0)
