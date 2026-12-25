#!/usr/bin/env python3
"""Tests for receipt.py (vt350#450). Run: python3 platform/freecad-workbench/tests/test_receipt.py"""
import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from print_preflight.chain import receipt as rc

A = dict(result="OK", fails=[], warns=[dict(rule="corner", text="sharp", at=[1, 2, 3])], note={"up": [0, 0, 1]}, profile={"layer_height": 0.2},
         measured=dict(volume=1000.0, area=600.0, size=[10.0, 10.0, 10.0]), stl_sha256="a", freecad="26.3")


class Receipt(unittest.TestCase):
    def but(self, **kw): b = copy.deepcopy(A); b.update(kw); return rc.differences(A, b)

    def test_the_same_part_from_another_computer(self):
        self.assertEqual(self.but(stl_sha256="b", freecad="26.4", measured=dict(volume=1000.05, area=600.0, size=[10.0, 10.0, 10.001])), [])

    def test_another_size_volume_or_result_is_named(self):
        self.assertIn("volume", self.but(measured=dict(A["measured"], volume=1001.0))[0])
        self.assertIn("size", self.but(measured=dict(A["measured"], size=[10.0, 10.0, 10.2]))[0])
        self.assertIn("result", self.but(result="FAILED")[0])

    def test_another_finding_note_or_printer_is_named(self):
        self.assertIn("warns", self.but(warns=[])[0]); self.assertIn("note", self.but(note={})[0])
        self.assertIn("profile", self.but(profile={"layer_height": 0.3})[0])

    def test_a_receipt_with_nothing_measured_never_matches(self):
        self.assertTrue(self.but(measured=None))

    def test_a_receipt_from_before_the_new_name_still_compares(self):
        for old, new in (("no print note: make one with partchain.sh --init", "no About Your Part file: make one with partchain.sh --init"), ("the chamfers in the project are out of date: the print note changed. This check", "the chamfers in the project are out of date: the answers in About Your Part changed. This check"), ("no About your part file: make one", "no About Your Part file: make one")):
            a, b = (dict(A, warns=[dict(rule="x", text=t, at=None)]) for t in (old, new)); self.assertEqual(rc.differences(a, b), []); self.assertEqual(rc.differences(b, a), []); self.assertTrue(rc.differences(a, A))

    def test_the_profiles_notes_are_left_out(self):
        self.assertEqual(rc.used({"_about": "x", "layer_height": 0.2, "wall": {"_n": "x", "min_lines": 2}, "bed": 1}), {"layer_height": 0.2, "wall": {"min_lines": 2}})


if __name__ == "__main__":
    unittest.main()
