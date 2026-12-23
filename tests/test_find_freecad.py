#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""find_freecad.sh with stand-ins for FreeCAD. Plain python3 and bash. Run: python3 platform/freecad-workbench/tests/test_find_freecad.py"""
import os, shutil, subprocess, tempfile, unittest

WB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Find(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); self.home = os.path.join(t.name, "home"); self.bin = os.path.join(t.name, "bin"); self.opt = os.path.join(t.name, "opt")
        for d in (self.home, self.bin, self.opt): os.mkdir(d)
        for tool in ("bash", "python3", "dirname", "basename", "realpath", "sort", "tail", "grep", "sed", "mkdir", "rm", "mktemp", "cat"): os.symlink(shutil.which(tool), os.path.join(self.bin, tool))

    def program(self, *path):
        p = os.path.join(*path); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write("#!/bin/sh\nexit 0\n"); os.chmod(p, 0o755); return p

    def run_(self, script, **env):
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=dict(HOME=self.home, PATH=self.bin, FREECAD_LOOK=self.opt, **env))

    def find(self, **env):
        r = self.run_(f'source "{WB}/find_freecad.sh"; find_freecad && printf "%s\\n" "${{FREECAD[@]}}"', **env); return r.returncode, r.stdout.split("\n")[:-1], r.stderr

    def test_the_one_you_name_wins(self):
        self.program(self.bin, "freecadcmd"); a = self.program(self.home, "my apps", "FreeCAD.AppImage"); self.assertEqual(self.find(FREECAD_APPIMAGE=a)[:2], (0, [a, "freecadcmd"]))

    def test_a_named_one_that_is_not_there_is_an_error_not_a_reason_to_take_another(self):
        self.program(self.bin, "freecadcmd"); rc, got, err = self.find(FREECAD_APPIMAGE="/gone/FreeCAD.AppImage"); self.assertEqual((rc, got), (1, [])); self.assertIn("/gone/FreeCAD.AppImage", err)

    def test_an_installed_program_can_be_named_too(self):
        cmd = self.program(self.home, "fc", "freecadcmd"); gui = self.program(self.home, "fc", "freecad")
        self.assertEqual(self.find(FREECAD_APPIMAGE=cmd)[1], [cmd]); self.assertEqual(self.find(FREECAD_APPIMAGE=gui)[1], [cmd], "the window's program: the one without a window is beside it")

    def test_an_installed_freecad_is_found(self):
        for name in ("FreeCADCmd", "freecadcmd"): p = self.program(self.bin, name); rc, got, err = self.find(); self.assertEqual((rc, got), (0, [p])); self.assertIn(p, err, "it says which one it took"); os.remove(p)

    def test_an_appimage_in_the_usual_places_is_found_the_newest_release_first(self):
        old = self.program(self.home, "Applications", "FreeCAD_1.0.2-Linux-x86_64.AppImage"); self.assertEqual(self.find()[1], [old, "freecadcmd"])
        self.program(self.home, "Downloads", "FreeCAD_26.3rc2-Linux-x86_64.AppImage"); self.program(self.home, "Downloads", "FreeCADother.txt"); new = self.program(self.home, "FreeCAD", "FreeCAD_26.3-Linux-x86_64.AppImage"); self.assertEqual(self.find()[1], [new, "freecadcmd"])
        self.program(self.home, "FreeCAD", "FreeCAD_weekly-2026.12.16-Linux-x86_64.AppImage"); self.program(self.home, "FreeCAD", "FreeCAD_27.0-Linux-armother_aarch64.AppImage" if os.uname().machine == "x86_64" else "FreeCAD_27.0-Linux-x86_64.AppImage"); self.assertEqual(self.find()[1], [new, "freecadcmd"], "no weekly build, and none for another processor")
        ten = self.program(self.opt, "FreeCAD_26.10-Linux-x86_64.AppImage"); self.assertEqual(self.find()[1], [ten, "freecadcmd"], "26.10 is newer than 26.3")

    def test_an_appimage_that_may_not_run_yet_is_named(self):
        p = self.program(self.home, "Downloads", "FreeCAD_26.3-Linux-x86_64.AppImage"); os.chmod(p, 0o644); rc, got, err = self.find(); self.assertEqual((rc, got), (1, [])); self.assertIn("chmod +x", err); self.assertIn(p, err)

    def test_none_at_all_says_what_to_do(self):
        rc, got, err = self.find(); self.assertEqual((rc, got), (1, [])); self.assertIn("FREECAD_APPIMAGE", err); self.assertIn("freecad.org", err)

    def test_both_scripts_stop_with_that_message(self):
        project = os.path.join(self.home, "a.FCStd"); step = os.path.join(self.home, "a.step"); note = os.path.join(self.home, "a.print.json"); printer = os.path.join(self.home, "p.json")
        for f in (project, step, note, printer): open(f, "w").write("{}")
        for name, f in (("partchain", project), ("printcheck", step)):
            r = subprocess.run(["bash", os.path.join(WB, name + ".sh"), f, "--profile", printer], capture_output=True, text=True, env=dict(HOME=self.home, PATH=self.bin, FREECAD_LOOK=self.opt)); self.assertEqual(r.returncode, 1); self.assertIn("FREECAD_APPIMAGE", r.stderr); self.assertIn(f"{name}: FAILED", r.stderr)


if __name__ == "__main__": unittest.main()
