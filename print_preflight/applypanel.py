"""The Apply to project panel: the points, slopes and print chamfers as ordinary features in the project (platform/chain/treatment.py), so a
shared file has them for anybody with FreeCAD. One undo takes them out. It never saves the project."""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets as W

from . import noteform as nf, where
from .checkpanel import label, notes, open_note


class ApplyPanel:
    shown = None

    def __init__(self, doc):
        ApplyPanel.shown = self; self.doc = doc; self.parts = [o for o, _ in where.chain().parts(doc)]; self.part = None; self.form = W.QWidget(); self.form.setWindowTitle("Apply to project"); v = W.QVBoxLayout(self.form)
        def text(): l = label(); v.addWidget(l); return l
        def button(name, f): b = W.QPushButton(name); b.clicked.connect(lambda *_: f()); v.addWidget(b); return b
        text().setText("Use this when others should get them too, or to change them yourself: it puts the points, slopes and chamfers that help the part print into your project, as ordinary Part Design features at the end of the body. Anybody can open the file, and change them or switch them off. Your own features and sketches stay as they are.")
        self.state = text(); self.go = button("", self.run); self.out = button("Take them out", self.remove); self.note = button("Open the print note", lambda: open_note(doc, self.part, ApplyPanel))
        text().setText("Prepare and export doesn't need this. Its files have them either way, unless you switched one off here."); v.addStretch(); self.look()

    def look(self, after=""):
        """where each part stands, in words"""
        tr = where.chain().tr; note = notes(self.doc); one = len(self.parts) == 1; self.todo, lines, words, self.asks, stop = [], [], [], False, False; self.part = None
        W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            profile = self.profile = where.chain().rc.load(where.profile())
            for o in self.parts:
                n = note(o.Label, one) or {}; name = "" if one else f"{o.Label}: "
                if not o.isDerivedFrom("PartDesign::Body"): stop = True; lines.append(f"{name}{o.Label} is a finished solid without a Body, so there is no history to add to. Select it, and make a new Body in Part Design: the Body starts from it."); continue
                if where.chain().pn._vec(n.get("up")) is None: stop = True; self.part = self.part or o.Label; lines.append(f"{name}First say which way up it prints, in the print note."); continue
                s, w, ask = nf.applied(tr.look(o, n, profile)); lines.append(f"{name}The points, slopes and chamfers are {s}"); words.append(w); self.asks |= ask; self.todo.append((o, n))
        except Exception as e: stop = True; lines.append(f"The project can't be read: {e}"); App.Console.PrintError(f"Print Preflight: {type(e).__name__}: {e}\n")
        finally: W.QApplication.restoreOverrideCursor()
        order = ["Replace my changes", "Renew them", "Add them to the project", "Make them again"]; self.go.setText(min(words, key=order.index) if words else order[2]); self.go.setEnabled(bool(words) and not stop)
        self.out.setEnabled(any(tr.ours(o) for o in self.parts)); self.note.setVisible(self.part is not None); self.state.setText("\n\n".join(lines + ([after] if after else [])))

    def act(self, do):
        tr = where.chain().tr; W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try: after = do(tr)
        except tr.Ask: after = "Nothing was changed: the project has changes of yours that a renewal would lose. The button now says so."
        except tr.Refused as e: after = str(e)
        except Exception as e: after = f"Nothing was changed: {type(e).__name__}: {e}"; App.Console.PrintError(f"Print Preflight: {type(e).__name__}: {e}\n")
        finally: W.QApplication.restoreOverrideCursor(); App.setActiveDocument(self.doc.Name)
        self.look(after)

    def run(self):
        def do(tr):
            got = tr.apply_all(self.doc, self.todo, self.profile, replace=self.asks); lost = sum(d["dropped"] for d in got); out = "Added: " + ", ".join(n for d in got for n in d["made"]) + "."
            if lost: out += f"\nFreeCAD couldn't chamfer {lost} edge{'s' if lost > 1 else ''} here. Prepare and export has {'them' if lost > 1 else 'it'}."
            return out + "\nOne undo takes this back. The project isn't saved: that is up to you."
        self.act(do)

    def remove(self):
        self.act(lambda tr: tr.remove(*[o for o in self.parts if tr.ours(o)]) or "They are out of the project. One undo brings them back.")

    def reject(self): ApplyPanel.shown = None; Gui.Control.closeDialog(); return True
    def getStandardButtons(self): return W.QDialogButtonBox.Close
