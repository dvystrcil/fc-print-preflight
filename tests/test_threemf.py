#!/usr/bin/env python3
"""The 3MF for the slicer (threemf.py): plain python3, no FreeCAD. python3 tests/test_threemf.py"""
import os, struct, sys, tempfile, unittest, zipfile
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from print_preflight.chain import threemf as mf

NS = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"


def box(path, x, y, z, at=(0, 0, 0)):
    """a binary STL of a box"""
    c = [(at[0] + x * (i & 1), at[1] + y * (i >> 1 & 1), at[2] + z * (i >> 2)) for i in range(8)]
    t = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4), (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]
    with open(path, "wb") as f:
        f.write(b" " * 80 + struct.pack("<I", 12))
        for a in t: f.write(struct.pack("<12fH", 0, 0, 0, *c[a[0]], *c[a[1]], *c[a[2]], 0))
    return path


def on_bed(path):
    """[(name, (x0, x1), (y0, y1), z0)] of every part where the file puts it, the triangles, and the file's own entries"""
    with zipfile.ZipFile(path) as z: root = ET.fromstring(z.read("3D/3dmodel.model"))
    objs = {o.get("id"): o for o in root.iter(NS + "object")}; got, tris = [], 0
    for i in root.iter(NS + "item"):
        o = objs[i.get("objectid")]; m = [float(v) for v in i.get("transform").split()]; assert m[:9] == [1, 0, 0, 0, 1, 0, 0, 0, 1]
        p = [[float(v.get(k)) + d for k, d in zip("xyz", m[9:])] for v in o.iter(NS + "vertex")]; a = list(zip(*p)); tris += len(list(o.iter(NS + "triangle")))
        got.append((o.get("name"), (min(a[0]), max(a[0])), (min(a[1]), max(a[1])), min(a[2])))
    return got, tris, {m.get("name"): m.text for m in root.iter(NS + "metadata")}


class File(unittest.TestCase):
    def setUp(self): t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.at = lambda n: os.path.join(t.name, n)
    def make(self, parts, settings=None, bed=(235, 235)): p = self.at("a.3mf"); mf.write(p, "a <b> & c", parts, bed, settings or {}); return p

    def test_a_part_lies_in_the_middle_of_the_bed(self):
        (one,), tris, _ = on_bed(self.make([("Hook & <eye>", box(self.at("a.stl"), 50, 30, 16, (-25, 7, 3)))]))
        self.assertEqual(one, ("Hook & <eye>", (92.5, 142.5), (102.5, 132.5), 0)); self.assertEqual(tris, 12)

    def test_several_parts_lie_apart_on_the_bed(self):
        got, tris, _ = on_bed(self.make([(f"p{i}", box(self.at(f"{i}.stl"), 60, 40 + i, 5)) for i in range(5)])); self.assertEqual((len(got), tris), (5, 60))
        for i, (n, x, y, z) in enumerate(got):
            self.assertTrue(x[0] >= 0 and x[1] <= 235 and y[0] >= 0 and y[1] <= 235, got)
            for _, u, v, _ in got[:i]: self.assertTrue(x[0] >= u[1] + 4 or u[0] >= x[1] + 4 or y[0] >= v[1] + 4 or v[0] >= y[1] + 4, got)

    def test_without_settings_it_is_a_plain_3mf(self):
        self.assertEqual(on_bed(self.make([("p", box(self.at("a.stl"), 9, 9, 9))]))[2], {"Title": "a <b> & c"})

    def test_the_settings_are_written_as_orca_publishes_them(self):
        """OrcaSlicer 2.5 lays these over the presets that are chosen there (File > Publish 3MF). No slicer name in the file: with one, it is taken for an old project"""
        m = on_bed(self.make([("p", box(self.at("a.stl"), 9, 9, 9))], {"layer_height": "0.2", "enable_support": "1"}))[2]
        self.assertEqual(m, {"Title": "a <b> & c", "orca_published": "1", "orca_published_keys": '["layer_height", "enable_support"]', "orca_published_material_keys": "[]",
                             "orca_published_config": "layer_height = 0.2\nenable_support = 1\n"})

    def test_the_same_part_gives_the_same_bytes(self):
        s = [("p", box(self.at("a.stl"), 9, 9, 9))]; a = open(self.make(s), "rb").read(); os.utime(self.at("a.stl"), (1e9, 1e9)); self.assertEqual(a, open(self.make(s), "rb").read())

    def test_a_file_that_is_no_binary_stl_is_refused(self):
        with open(self.at("a.stl"), "w") as f: f.write("solid x\nendsolid x\n" * 20)
        with self.assertRaises(ValueError): self.make([("p", self.at("a.stl"))])


class Settings(unittest.TestCase):
    def r(self, **k): return dict(dict(note={}, profile={"layer_height": 0.28}, warns=[]), **k)
    HANGS = {"rule": "air", "text": "starts in mid-air", "say": "Turn on supports in your slicer for this place."}

    def test_the_layer_height_the_part_was_checked_with(self): self.assertEqual(mf.settings([self.r()]), {"layer_height": "0.28"})

    def test_supports_only_when_chosen_and_needed(self):
        yes = self.r(note={"support": "slicer"}, warns=[self.HANGS]); self.assertEqual(mf.settings([self.r(), yes])["enable_support"], "1")
        for no in (self.r(note={"support": "slicer"}), self.r(warns=[dict(self.HANGS, say="It got no slope")]), self.r(note=None)): self.assertNotIn("enable_support", mf.settings([no]))


if __name__ == "__main__":
    unittest.main()
