#!/usr/bin/env python3
"""One name for a thing in everything a person reads: "About Your Part" was "Print note" until 2026-12-24, and "Export for Printing"
was "Prepare and export" (the owner, vt350#453). "Add Printing Treatments" was "Apply to Project". The names of buttons and panels are in title case, as FreeCAD asks (FEP-0007).
An old name came back in new parts through our docs and messages. Plain python3: python3 tests/test_names.py

Reads the docs, the shell scripts (their first comment is their --help) and every string in the python files. Comments, tests
and the names of files, keys and commands may keep the old word.
"""
import ast
import glob
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.join(HERE, "..")
OLD = re.compile(r"\b(?i:print\s+note)\b|\b(?i:prepare\s+and\s+export)\b|\bAbout\s+your\s+part\b|\bApply\s+to\s+[Pp]roject\b|\bPrint\s+check\b|\bPrinted\s+sizes\b(?!\s+are\b)|\bPrinter\s+settings\.\.\.")
DOCS = ("**/*.md", "**/*.xml", "**/*.sh")


def files(*patterns):
    return sorted({os.path.normpath(p) for q in patterns for p in glob.glob(os.path.join(ROOT, q), recursive=True)})


def strings(code):
    """[(line, text)] of every string in the code, but not of receipt.py's OLD: the words that old receipts hold"""
    tree = ast.parse(code); skip = {id(n) for a in ast.walk(tree) if isinstance(a, ast.Assign) and any(getattr(t, "id", "") == "OLD" for t in a.targets) for n in ast.walk(a)}
    return [(n.lineno, n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip]


class Names(unittest.TestCase):
    def read(self, path):
        with open(path, encoding="utf-8") as f: return f.read()

    def test_the_docs_and_scripts_use_the_new_name(self):
        found = files(*DOCS); self.assertGreater(len(found), 5)
        self.assertEqual([f"{os.path.relpath(p, ROOT)}:{t[:m.start()].count(chr(10)) + 1}" for p in found for t in [self.read(p)] for m in OLD.finditer(t)], [])

    def test_the_messages_use_the_new_name(self):
        found = [p for p in files("**/*.py") if not os.path.basename(p).startswith("test_")]; self.assertGreater(len(found), 20)
        self.assertEqual([f"{os.path.relpath(p, ROOT)}:{n}" for p in found for n, s in strings(self.read(p)) if OLD.search(s)], [])

    def test_it_finds_a_message_and_a_wrapped_line(self):
        self.assertEqual([n for n, s in strings('OLD = ("print note",)\nx = f"no print note {1}"') if OLD.search(s)], [2]); self.assertTrue(OLD.search("the print\nnote")); self.assertFalse(OLD.search("Material / print notes"))
        for old in ("Click Prepare and\nexport", "the About your part panel", "**Print check**", "Printer settings...", "the Apply to Project panel"): self.assertTrue(OLD.search(old), old)
        for fine in ("Export for Printing", "the About Your Part panel", "Printed sizes are the sizes", "the shared print check", "Printer settings: my-printer.json"): self.assertFalse(OLD.search(fine), fine)


if __name__ == "__main__":
    unittest.main()
