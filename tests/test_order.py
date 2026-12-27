#!/usr/bin/env python3
# Do the treatments run in the order of the print rules (PRINT-RULES.md, "The order"): pads, points, slopes, chamfers? Plain python3: prepare.plan() runs for real,
# with a stand-in for each treatment that writes down when it was called, and on which shape. So it runs in CI, without FreeCAD.
# SPDX-License-Identifier: GPL-3.0-or-later
#
#   python3 tests/test_order.py       # prints "Ran N tests" + "OK", exit 0/1
import os, sys, types, unittest

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, ".."))
ORDER = ["pads", "points", "slopes", "chamfers"]; ran = []


def does(name, *rest):
    """a treatment that puts its name on the shape, a list of names here"""
    def f(shape, *_, **__): ran.append(name); return (shape + [name], *rest)
    return f


CHAMFERED = dict(bottom=0, top=0, skipped=[], reduced=[])
FAKE = {"FreeCAD": dict(Vector=object), "print_preflight.chain.pads": dict(cut=does("pads", []), left=lambda *_: []), "print_preflight.chain.teardrop": dict(teardrop=does("points", []), missing=lambda *_, **__: [], exact=lambda *_, **__: []),
        "print_preflight.chain.slope": dict(slope=does("slopes", [], [])), "print_preflight.chain.printchamfer": dict(chamfer=does("chamfers", CHAMFERED))}
for n, has in FAKE.items(): m = types.ModuleType(n); m.__dict__.update(has); sys.modules[n] = m
from print_preflight.chain import prepare

PROFILE = dict(layer_height=0.2, wall=dict(line_outer=0.42, line_inner=0.45, min_lines=2, min_floor_layers=3), teardrop=dict(flank_deg=50, apex=0.2, overhang_deg=45), chamfer=dict(first_layer=0.5, top=1.0, top_step=0.2))


class Order(unittest.TestCase):
    def test_pads_then_points_then_slopes_then_chamfers_each_on_what_the_last_one_made(self):
        ran.clear(); made = prepare.plan([], None, {}, PROFILE)[0]; self.assertEqual(ran, ORDER); self.assertEqual(made, ORDER)

    def test_the_rules_name_them_in_this_order(self):
        with open(os.path.join(HERE, "../PRINT-RULES.md"), encoding="utf-8") as f: step = f.read().split("## The order")[1].split("\n2. ")[1].split("\n3. ")[0]
        at = [step.index(w) for w in ("places for pads", "points on lying holes", "slopes under", "then the chamfers")]; self.assertEqual(at, sorted(at))


if __name__ == "__main__": unittest.main()
