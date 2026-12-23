#!/usr/bin/env python3
"""The workbench folder stands on its own (vt350#465): plain python3, no FreeCAD (CI: .github/workflows/refresh-chain.yml).

  python3 platform/freecad-workbench/tests/test_standalone.py        # last line "standalone: OK" / "standalone: FAILED"

What needs FreeCAD (a copy in an empty user folder, driven through its buttons) is test_copy.sh, beside this."""
import ast, glob, os, re, subprocess, sys, unittest, zipfile

WB = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); PACK = os.path.join(WB, "print_preflight"); CHAIN = os.path.join(PACK, "chain")
OLD = os.path.join(WB, "../freecad")                               # vt350's own scripts import the shared modules from here
SHARED = ("floating", "meshcheck", "printchamfer", "printnote", "teardrop")
KNOWN = {"FreeCAD", "FreeCADGui", "Mesh", "MeshPart", "Part", "Sketcher", "PySide", "pivy", "numpy", "shapely"}      # what FreeCAD brings


def code(): return sorted(glob.glob(PACK + "/**/*.py", recursive=True)) + [os.path.join(WB, "InitGui.py")]
def rel(p): return os.path.relpath(p, WB)


def imports(p):
    """[(level, first name)] of every import in a file, also those inside functions"""
    out = []
    for n in ast.walk(ast.parse(open(p, encoding="utf-8").read())):
        if isinstance(n, ast.Import): out += [(0, a.name.split(".")[0]) for a in n.names]
        elif isinstance(n, ast.ImportFrom): out.append((n.level, (n.module or "").split(".")[0]))
    return out


class Standalone(unittest.TestCase):
    def test_it_imports_only_itself_and_what_freecad_brings(self):
        ok = KNOWN | set(sys.stdlib_module_names) | {"print_preflight"}
        for p in code(): self.assertEqual([m for level, m in imports(p) if not level and m not in ok], [], rel(p))

    def test_nothing_goes_on_the_shared_import_path(self):
        """another addon may have a module called layers too"""
        for p in code(): self.assertNotRegex(open(p, encoding="utf-8").read(), r"sys\.path", rel(p))

    def test_no_path_from_one_computer(self):
        """a home folder in the code, the docs or the example only works for its owner; platform/chain's own scripts too"""
        seen = 0
        for d, ds, fs in list(os.walk(WB)) + [(os.path.join(WB, "../chain"), [], [os.path.basename(p) for p in glob.glob(os.path.join(WB, "../chain/*.sh"))])]:
            for n in fs:
                p = os.path.join(d, n)
                if n.endswith((".pyc", ".png")) or n == os.path.basename(__file__): continue
                if n.endswith(".FCStd"):
                    with zipfile.ZipFile(p) as z: data = b"".join(z.read(i) for i in z.namelist())
                else: data = open(p, "rb").read()
                seen += 1; self.assertIsNone(re.search(rb"/home/\w|/Users/\w|C:\\Users", data), rel(p))
        self.assertGreater(seen, 40)

    def test_no_link_leads_out_of_the_folder(self):
        for d, ds, fs in os.walk(WB):
            for n in ds + fs: q = os.path.join(d, n); self.assertTrue(os.path.realpath(q).startswith(os.path.realpath(WB) + os.sep), rel(q))

    def test_the_shared_modules_have_one_home(self):
        if not os.path.isdir(OLD): self.skipTest("a copy outside vt350: nothing to share with")
        for m in SHARED:
            old, new = os.path.join(OLD, m + ".py"), os.path.join(CHAIN, m + ".py"); self.assertTrue(os.path.islink(old), f"{m}: platform/freecad must hold a link, not a second copy")
            self.assertFalse(os.path.isabs(os.readlink(old)), f"{m}: a full path works on one computer only"); self.assertEqual(os.path.realpath(old), os.path.realpath(new)); self.assertTrue(os.path.isfile(new), m)
        mine = {os.path.basename(p) for p in glob.glob(CHAIN + "/*.py")} - {"__init__.py"}
        for d in (OLD, os.path.join(WB, "../chain")): self.assertEqual([n for n in sorted(mine) if os.path.isfile(os.path.join(d, n)) and not os.path.islink(os.path.join(d, n))], [], d)

    def test_scripts_can_import_the_shared_modules_from_the_old_place(self):
        """only platform/freecad on the path, as in vt350's own scripts; stand-ins for the modules that need FreeCAD"""
        if not os.path.isdir(OLD): self.skipTest("a copy outside vt350: no old place")
        run = f"import sys; from unittest import mock; sys.modules.update(FreeCAD=mock.MagicMock(), Part=mock.MagicMock()); sys.path.insert(0, {os.path.abspath(OLD)!r})\n" + "".join(f"import {m}\n" for m in SHARED) + "print(floating.floating_starts, meshcheck.clean_mesh, printchamfer.chamfer, printnote.problems, teardrop.V)"
        r = subprocess.run([sys.executable, "-B", "-c", run], cwd="/", capture_output=True, text=True); self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_shared_module_works_by_itself(self):
        """scripts import it by its bare name, and one is sent to the cluster as a single file: so it can't need another of ours"""
        for m in SHARED: self.assertEqual([x for x in imports(os.path.join(CHAIN, m + ".py")) if x[0]], [], m)

    def test_the_readme_and_the_package_file_need_no_checkout(self):
        for n in ("README.md", "package.xml"):
            for link in re.findall(r"\]\(([^)#\s]+)|file=\"([^\"]+)\"|<icon>([^<]+)", open(os.path.join(WB, n), encoding="utf-8").read()):
                link = next(x for x in link if x)
                if not link.startswith("http"): self.assertTrue(os.path.realpath(os.path.join(WB, link)).startswith(os.path.realpath(WB)) and os.path.exists(os.path.join(WB, link)), f"{n}: {link}")


if __name__ == "__main__":
    ok = unittest.main(exit=False, verbosity=2 if "-v" in sys.argv else 1, argv=sys.argv[:1]).result.wasSuccessful()
    print("standalone:", "OK" if ok else "FAILED"); sys.exit(0 if ok else 1)
