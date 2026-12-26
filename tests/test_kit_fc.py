# Tests for kit.py: the printed parts of an assembly, from its links. Needs FreeCAD:
#
#   $APP freecadcmd $PWD/tests/test_kit_fc.py     # prints "Ran N tests" + "OK"/"FAILED", exit 0/1
import os, sys, tempfile, traceback, unittest

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.path.join(os.environ["PREFLIGHT_REPO"], "tests")
sys.path.insert(0, os.path.join(HERE, ".."))
import FreeCAD as App, Part
from print_preflight import kit


class Kit(unittest.TestCase):
    def setUp(self): t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.d = t.name; self.addCleanup(lambda: [App.closeDocument(n) for n in list(App.listDocuments())])
    def at(self, n): return os.path.join(self.d, n)

    def project(self, name, *labels):
        d = App.newDocument(name)
        for l in labels: b = d.addObject("PartDesign::Body", "Body"); b.Label = l; x = b.newObject("PartDesign::AdditiveBox", "Box"); x.Length = x.Width = x.Height = 10
        d.recompute(); d.saveAs(self.at(name + ".FCStd")); return d

    def assembly(self): d = App.newDocument("kit"); d.saveAs(self.at("kit.FCStd")); return d

    def link(self, d, to, group=None, n=0):
        o = d.addObject("App::Link", "Link"); o.LinkedObject = to
        if n: o.ElementCount = n
        if group: group.addObject(o)
        return o

    def body(self, d, label): return next(o for o in d.Objects if o.Label == label)

    def test_links_say_which_parts_and_how_many(self):
        a, b = self.project("anvil", "Anvil"), self.project("feet", "Foot", "Cap"); k = self.assembly()
        self.link(k, self.body(a, "Anvil")); self.link(k, self.body(b, "Foot"), n=4); self.link(k, self.body(b, "Cap")); self.link(k, self.body(b, "Cap")); k.addObject("Part::Box", "Magnet"); k.recompute()
        want = {(self.at("anvil.FCStd"), "Anvil"): 1, (self.at("feet.FCStd"), "Foot"): 4, (self.at("feet.FCStd"), "Cap"): 2}; self.assertEqual(kit.parts(k), (want, []))
        k.save()                                              # and after opening it from the disk, with nothing else open
        for n in list(App.listDocuments()): App.closeDocument(n)
        self.assertEqual(kit.parts(App.openDocument(self.at("kit.FCStd"))), (want, []))

    def test_put_together_and_taken_apart_is_one_kit(self):
        a = self.project("anvil", "Anvil"); k = self.assembly()
        for t in ("In use", "Taken apart"): g = k.addObject("App::DocumentObjectGroup", "Group"); g.Label = t; self.link(k, self.body(a, "Anvil"), g)
        self.assertEqual(kit.parts(k)[0], {(self.at("anvil.FCStd"), "Anvil"): 1})

    def test_an_assembly_in_an_assembly(self):
        a = self.project("foot", "Foot"); s = App.newDocument("sub"); s.saveAs(self.at("sub.FCStd")); p = s.addObject("App::Part", "Side"); self.link(s, self.body(a, "Foot"), p); self.link(s, self.body(a, "Foot"), p); s.recompute(); s.save()
        k = self.assembly(); self.link(k, p); self.link(k, p); self.assertEqual(kit.parts(k)[0], {(self.at("foot.FCStd"), "Foot"): 4})

    def test_a_link_to_the_last_feature_means_its_body(self):
        a = self.project("anvil", "Anvil"); k = self.assembly(); self.link(k, self.body(a, "Anvil").Tip); self.assertEqual(kit.parts(k)[0], {(self.at("anvil.FCStd"), "Anvil"): 1})

    def test_bodies_of_the_open_project_count_too(self):
        k = self.project("two", "A", "B"); self.assertEqual(kit.parts(k)[0], {(self.at("two.FCStd"), "A"): 1, (self.at("two.FCStd"), "B"): 1})
        a = self.project("anvil", "Anvil"); self.link(k, self.body(a, "Anvil")); self.assertEqual(len(kit.parts(k)[0]), 3)

    def test_a_part_file_that_is_gone_is_named(self):
        a = self.project("anvil", "Anvil"); k = self.assembly(); self.link(k, self.body(a, "Anvil")).Label = "Anvil (in use)"; k.recompute(); k.save()
        for n in list(App.listDocuments()): App.closeDocument(n)
        os.remove(self.at("anvil.FCStd")); self.assertEqual(kit.parts(App.openDocument(self.at("kit.FCStd"))), ({}, ["Anvil (in use)"]))

    def test_the_parts_of_a_project_from_the_disk(self):
        d = self.project("two", "A", "B"); self.assertEqual(kit.labels(d.FileName), ["A", "B"]); App.closeDocument(d.Name); k = self.assembly()
        self.assertEqual(kit.labels(self.at("two.FCStd")), ["A", "B"]); self.assertEqual((list(App.listDocuments()), App.ActiveDocument.Name), ([k.Name], k.Name))


try: r = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(unittest.defaultTestLoader.loadTestsFromTestCase(Kit)); code = 0 if r.wasSuccessful() and r.testsRun else 1
except Exception: traceback.print_exc(file=sys.stdout); code = 1
sys.stdout.flush(); os._exit(code)
