#!/usr/bin/env python3
"""Starting the slicer (slicer.py): plain python3, no FreeCAD. python3 tests/test_slicer.py"""
import os, sys, tempfile, time, unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from print_preflight import slicer


class Start(unittest.TestCase):
    def setUp(self): t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.at = lambda n: os.path.join(t.name, n)

    def program(self, body, mode=0o755):
        p = self.at("my slicer.sh")
        with open(p, "w") as f: f.write("#!/bin/sh\n" + body)
        os.chmod(p, mode); return p

    def test_it_gets_the_file_and_runs_by_itself(self):
        p = self.program(f'printf "%s|" "$@" >"{self.at("new")}"; ps -o sid= $$ >>"{self.at("new")}"; mv "{self.at("new")}" "{self.at("got")}"\n'); self.assertEqual(slicer.start(p, self.at("a b.3mf")), "")
        for _ in range(100):
            if os.path.exists(self.at("got")): break
            time.sleep(0.05)
        got = open(self.at("got")).read().split("|"); self.assertEqual(got[0], self.at("a b.3mf")); self.assertNotEqual(int(got[1]), os.getsid(0))      # closing FreeCAD leaves it open

    def test_what_is_wrong_is_said(self):
        for p, words in ((self.at("gone"), "isn't there any more"), (self.program("", 0o644), "may not run"), (self.at(""), "is a folder")): self.assertIn(words, slicer.start(p, self.at("x.3mf")), p)
        p = self.at("text"); open(p, "w").write("no program"); os.chmod(p, 0o755); self.assertIn("couldn't be started", slicer.start(p, self.at("x.3mf")))

    def test_a_mac_app_is_opened_the_mac_way(self):
        self.assertEqual(slicer.command("/Applications/OrcaSlicer.app", "a.3mf", "darwin"), ["open", "-n", "-a", "/Applications/OrcaSlicer.app", "a.3mf"]); self.assertEqual(slicer.command("/x/orca", "a.3mf", "linux"), ["/x/orca", "a.3mf"])

    def test_freecads_own_libraries_stay_out_of_it(self):
        """an AppImage points its programs at its own libraries. A slicer that gets those may not start"""
        had = dict(APPDIR="/tmp/.mount_F", APPIMAGE="/x/F.AppImage", ARGV0="F", OWD="/x", LD_LIBRARY_PATH="/tmp/.mount_F/usr/lib:/opt/lib", PYTHONHOME="/tmp/.mount_F/usr", PATH="/tmp/.mount_F/usr/bin:/usr/bin", HOME="/h", X="/tmp/.mount_Fother/y")
        self.assertEqual(slicer.environment(had), dict(LD_LIBRARY_PATH="/opt/lib", PATH="/usr/bin", HOME="/h", X="/tmp/.mount_Fother/y")); plain = dict(PATH="/usr/bin", PYTHONHOME="/p", OWD="/x"); self.assertEqual(slicer.environment(plain), plain)


if __name__ == "__main__":
    unittest.main()
