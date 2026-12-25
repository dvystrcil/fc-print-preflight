"""The Add Printing Treatments panel: the points, slopes and print chamfers as ordinary features in the project (platform/chain/treatment.py), so a
shared file has them for anybody with FreeCAD. One undo takes them out. It never saves the project."""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets as W

from . import noteform as nf, where
from .checkpanel import all_notes, label, notes, open_note


class ApplyPanel:
    NAME = "Add Printing Treatments"
    shown = None

    def __init__(self, doc):
        ApplyPanel.shown = self; self.doc = doc; self.parts = [o for o, _ in where.chain().parts(doc)]; self.part = None; self.form = W.QWidget(); self.form.setWindowTitle(self.NAME); self.form.setWindowIcon(QtGui.QIcon(where.icon("apply"))); v = W.QVBoxLayout(self.form)
        def text(): l = label(); v.addWidget(l); return l
        def button(name, f): b = W.QPushButton(name); b.clicked.connect(lambda *_: f()); v.addWidget(b); return b
        text().setText(nf.apply_words(all_notes(doc)))
        self.state = text(); self.go = button("", self.run); self.out = button("Take Them Out", self.remove); self.note = button("Open the About Your Part Panel", lambda: open_note(doc, self.part, ApplyPanel))
        text().setText("Export for Printing doesn't need this step. It adds them to its files anyway, except the ones you switched off in your project."); v.addStretch(); self.look()

    def look(self, after=""):
        """where each part stands, in words"""
        tr = where.chain().tr; note = notes(self.doc); one = len(self.parts) == 1; self.todo, lines, words, self.asks, stop = [], [], [], False, False; self.part = None
        W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            profile = self.profile = where.chain().rc.load(where.profile())
            for o in self.parts:
                n = note(o.Label, one) or {}; name = "" if one else f"{o.Label}: "
                if not o.isDerivedFrom("PartDesign::Body"): stop = True; lines.append(f"{name}{o.Label} is a finished solid without a Body, so nothing can be added to it. Select it, and make a new Body in Part Design. The Body then starts from your solid."); continue
                if where.chain().pn._vec(n.get("up")) is None: stop = True; self.part = self.part or o.Label; lines.append(f"{name}First choose a print position in the About Your Part panel."); continue
                own = tr.look(o, n, profile); s, w, ask = nf.applied(own); lines.append(f"{name}The {nf.CUTS if own else nf.cuts([n])} {s}"); words.append(w); self.asks |= ask; self.todo.append((o, n))
        except Exception as e: stop = True; lines.append(f"FreeCAD can't read your project: {e}"); App.Console.PrintError(f"Print Preflight: {type(e).__name__}: {e}\n")
        finally: W.QApplication.restoreOverrideCursor()
        order = ["Replace My Changes", "Renew Them", "Add Them to Your Project", "Make Them Again"]; self.go.setText(min(words, key=order.index) if words else order[2]); self.go.setEnabled(bool(words) and not stop)
        self.out.setEnabled(any(tr.ours(o) for o in self.parts)); self.note.setVisible(self.part is not None); self.state.setText("\n\n".join(lines + ([after] if after else [])))

    def act(self, do):
        tr = where.chain().tr; W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try: after = do(tr)
        except tr.Ask: after = "Nothing was changed, because your project has changes of yours that would be lost. To replace them, click Replace My Changes."
        except tr.Refused as e: after = str(e)
        except Exception as e: after = f"Nothing was changed: {type(e).__name__}: {e}"; App.Console.PrintError(f"Print Preflight: {type(e).__name__}: {e}\n")
        finally: W.QApplication.restoreOverrideCursor(); App.setActiveDocument(self.doc.Name)
        self.look(after)

    def run(self):
        def do(tr):
            got = tr.apply_all(self.doc, self.todo, self.profile, replace=self.asks); lost = sum(d["dropped"] for d in got); out = "These were added: " + ", ".join(n for d in got for n in d["made"]) + "."
            if lost: out += f"\nFreeCAD couldn't add a chamfer to {lost} edge{'s' if lost > 1 else ''} in your project. The files from Export for Printing have {'them' if lost > 1 else 'it'}."
            return out + "\nYou can take this back with one undo. Your project isn't saved yet."
        self.act(do)

    def remove(self):
        self.act(lambda tr: tr.remove(*[o for o in self.parts if tr.ours(o)]) or "They are out of your project. You can bring them back with one undo.")

    def reject(self): ApplyPanel.shown = None; Gui.Control.closeDialog(); return True
    def getStandardButtons(self): return W.QDialogButtonBox.Close
