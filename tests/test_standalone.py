#!/usr/bin/env python3
"""The workbench folder stands on its own (vt350#465): plain python3, no FreeCAD (CI: .github/workflows/tests.yml).

  python3 tests/test_standalone.py        # last line "standalone: OK" / "standalone: FAILED"

What needs FreeCAD (a copy in an empty user folder, driven through its buttons) is test_copy.sh, beside this."""
import ast, glob, os, re, sys, unittest, zipfile

WB = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); PACK = os.path.join(WB, "print_preflight"); CHAIN = os.path.join(PACK, "chain")
# other projects import these by their bare name, and vt350 sends one to its cluster as a single file
SHARED = ("floating", "meshcheck", "printchamfer", "printnote", "teardrop")
KNOWN = {"FreeCAD", "FreeCADGui", "Mesh", "MeshPart", "Part", "Sketcher", "PySide", "shiboken6", "pivy", "numpy", "shapely"}      # what FreeCAD brings

ALLOWED = {"print_preflight/where.py": "the owner's printer: the profile of the vt350 checkout the folder is linked from. A copy hasn't got it, and asks"}

def code(): return sorted(glob.glob(PACK + "/**/*.py", recursive=True)) + [os.path.join(WB, "InitGui.py")]
def rel(p): return os.path.relpath(p, WB)


def walk():
    """os.walk of the folder, without git's own files: in a worktree .git names a folder of this computer"""
    for d, ds, fs in os.walk(WB): ds[:] = [x for x in ds if x != ".git"]; yield d, ds, [f for f in fs if f != ".git"]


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

    def test_nothing_in_the_folder_reaches_outside_it(self):
        """the tests, the example and the scripts too, not only the buttons: a plain copy must be able to run and change all of it.
        A module nobody brings, or a path with ../ that leads out, fails here. ALLOWED says what may, and why.
        It reads the text, so a path built in another way (dirname of dirname) gets past it: running the tests from a plain copy is the full proof"""
        mine = {os.path.basename(p)[:-3] for p in glob.glob(WB + "/tests/*.py")}; ok = KNOWN | set(sys.stdlib_module_names) | {"print_preflight"} | mine; bad, used = [], set()
        for d, ds, fs in walk():
            for n in fs:
                p = os.path.join(d, n)
                if not n.endswith((".py", ".sh")) or n == os.path.basename(__file__): continue      # this file names what it looks for
                if n.endswith(".py"): bad += [f"{rel(p)}: imports {m}" for level, m in imports(p) if not level and m not in ok]
                with open(p, encoding="utf-8") as f: text = re.sub(r"""["'],\s*["']""", "/", f.read())      # join("..", "..", "x") reads as ../../x
                for out in re.findall(r"(?:\.\./)+[\w./-]*", text):
                    if os.path.realpath(os.path.join(d, out)).startswith(os.path.realpath(WB)): continue
                    if rel(p) in ALLOWED: used.add(rel(p))
                    else: bad.append(f"{rel(p)}: {out}")
        self.assertEqual(bad, []); self.assertEqual(used, set(ALLOWED), "an exception nobody needs any more")

    def test_nothing_goes_on_the_shared_import_path(self):
        """another addon may have a module called layers too"""
        for p in code(): self.assertNotRegex(open(p, encoding="utf-8").read(), r"sys\.path", rel(p))

    def test_no_path_from_one_computer(self):
        """a home folder in the code, the docs or the example only works for its owner"""
        seen = 0
        for d, ds, fs in walk():
            for n in fs:
                p = os.path.join(d, n)
                if n.endswith((".pyc", ".png")) or n == os.path.basename(__file__): continue
                if n.endswith(".FCStd"):
                    with zipfile.ZipFile(p) as z: data = b"".join(z.read(i) for i in z.namelist())
                else: data = open(p, "rb").read()
                seen += 1; self.assertIsNone(re.search(rb"/home/\w|/Users/\w|C:\\Users", data), rel(p))
        self.assertGreater(seen, 40)

    def test_no_link_leads_out_of_the_folder(self):
        for d, ds, fs in walk():
            for n in ds + fs: q = os.path.join(d, n); self.assertTrue(os.path.realpath(q).startswith(os.path.realpath(WB) + os.sep), rel(q))

    def test_a_shared_module_works_by_itself(self):
        """so it can't need another of ours"""
        for m in SHARED: self.assertEqual([x for x in imports(os.path.join(CHAIN, m + ".py")) if x[0]], [], m)

    def test_the_docs_and_the_package_file_need_no_checkout(self):
        for n in ("README.md", "PRINT-RULES.md", "WORKED-EXAMPLE.md", "AGENTS.md", "package.xml"):
            for link in re.findall(r"\]\(([^)#\s]+)|file=\"([^\"]+)\"|<icon>([^<]+)", open(os.path.join(WB, n), encoding="utf-8").read()):
                link = next(x for x in link if x)
                if not link.startswith("http"): self.assertTrue(os.path.realpath(os.path.join(WB, link)).startswith(os.path.realpath(WB)) and os.path.exists(os.path.join(WB, link)), f"{n}: {link}")

    def test_a_link_to_a_heading_of_the_rules_finds_it(self):
        """a rule that gets a new number or name breaks the links to it"""
        with open(os.path.join(WB, "PRINT-RULES.md"), encoding="utf-8") as f: text = f.read()
        there = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", text, re.M)}
        asked = set(re.findall(r"\]\(#([^)]+)\)", text))
        for n in ("README.md", "AGENTS.md", "WORKED-EXAMPLE.md"):
            with open(os.path.join(WB, n), encoding="utf-8") as f: asked |= set(re.findall(r"PRINT-RULES\.md#([^)\s]+)", f.read()))
        self.assertGreater(len(asked), 4); self.assertEqual(asked - there, set())


if __name__ == "__main__":
    ok = unittest.main(exit=False, verbosity=2 if "-v" in sys.argv else 1, argv=sys.argv[:1]).result.wasSuccessful()
    print("standalone:", "OK" if ok else "FAILED"); sys.exit(0 if ok else 1)
