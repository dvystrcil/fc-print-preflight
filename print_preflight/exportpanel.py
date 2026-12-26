"""The Export for Printing panel: the whole chain on the saved project. The 3MF, the STL, the STEP and the receipt go to <project>-print/ beside
it, the same as partchain.sh writes. A part that breaks a rule gets no files unless the person asks for them."""
import os
import shutil
import tempfile

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets as W

from . import noteform as nf, plate, slicer, where
from .checkpanel import Said, all_notes, label, open_note


def folder(doc): return os.path.splitext(doc.FileName)[0] + "-print"


def make(doc, profile, tmp):
    """([receipt], where the files are) for an open, saved project"""
    try: return prepare(doc.FileName, profile, tmp)
    finally: App.setActiveDocument(doc.Name)


def prepare(path, profile, tmp):
    """the same for a project on the disk, from a byte-for-byte copy: the receipt names the project's own checksum. Another project may be active afterwards"""
    ch = where.chain(); copy = os.path.join(tmp, os.path.basename(path)); shutil.copyfile(path, copy); out = os.path.join(tmp, "out")
    def note(label, only): p = nf.note_path(path, label, only); return ch.pn.load(p) if os.path.isfile(p) else None
    return ch.run(copy, note, ch.rc.load(profile), out), out


def keep(src, dst):
    """put every file in place, each whole or not at all; the receipts last, so none stands beside an older part"""
    os.makedirs(dst, exist_ok=True); names = sorted(os.listdir(src), key=lambda n: n.endswith(".receipt.json"))
    for n in names:
        old = os.path.join(dst, n)
        if n.endswith(".receipt.json") and os.path.exists(old): os.remove(old)
    for n in names: shutil.copyfile(os.path.join(src, n), os.path.join(dst, n + ".part")); os.replace(os.path.join(dst, n + ".part"), os.path.join(dst, n))
    return names


class ToSlicer:
    """the buttons that open plate(), a 3MF, in the person's slicer"""
    def slicer_buttons(self, v, button):
        self.open = button("Open in My Slicer", self.send); self.open.hide(); self.other = button("Choose Another Slicer…", self.choose); self.other.hide(); self.which = label(); v.addWidget(self.which); self.sent = Said(); v.addWidget(self.sent); self.offer()

    def offer(self): p = where.slicer(); self.which.setText(f"Your slicer: {os.path.basename(p)}"); self.which.setToolTip(p); self.which.setVisible(bool(p)); self.other.setVisible(bool(p) and self.open.isVisibleTo(self.form)); self.open.setToolTip(p or "The first time, you choose your slicer's program file")

    def choose(self):
        """ask for the slicer's program file. True: there is one now"""
        p, _ = W.QFileDialog.getOpenFileName(self.form, "Choose Your Slicer's Program File", os.path.dirname(where.slicer()) or slicer.look_in())
        if p: where.set_slicer(p); self.sent.say(""); self.offer()
        return bool(p)

    def send(self):
        """the slicer starts beside FreeCAD, and the person slices and prints there"""
        if not where.slicer() and not self.choose(): return
        p = where.slicer(); bad = slicer.start(p, self.plate()) if os.path.isfile(self.plate()) else "The 3MF isn't in the folder any more. Create the files again."
        if bad: self.sent.say(bad, bad)
        else: self.sent.say(f"{os.path.basename(p)} is starting with {os.path.basename(self.plate())}. This can take a few seconds. Check the printer and the filament there before you slice.")


class ExportPanel(ToSlicer):
    NAME = "Export for Printing"

    def __init__(self, doc):
        self.doc = doc; self.tmp = None; self.form = W.QWidget(); self.form.setWindowTitle(self.NAME); self.form.setWindowIcon(QtGui.QIcon(where.icon("export"))); v = W.QVBoxLayout(self.form)
        def text(): l = label(); v.addWidget(l); return l
        def button(name, f): b = W.QPushButton(name); b.clicked.connect(lambda *_: f()); v.addWidget(b); return b
        self.what = text()
        self.go = button("", self.run); self.state = Said(); v.addWidget(self.state); self.anyway = button("Save the Files Anyway", self.write); self.anyway.hide()
        self.note = button("Open the About Your Part Panel", lambda: open_note(doc, self.part, ExportPanel)); self.note.hide(); self.part = None
        self.slicer_buttons(v, button)
        self.folder = button("Open the Folder", lambda: QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(folder(doc)))); self.printer = text(); v.addStretch(); self.look(); self.open.setVisible(self.fresh()); self.offer()

    def look(self):
        self.what.setText(nf.export_words(all_notes(self.doc)))
        p = where.profile(); self.printer.setText(f"Printer settings: {os.path.basename(p)}. To change them, open Print Check and click Printer Settings."); self.printer.setToolTip(p); self.folder.setEnabled(os.path.isdir(folder(self.doc)))
        self.go.setText("Save the Project and Create the Files" if Gui.getDocument(self.doc.Name).Modified else "Create the Files")

    def run(self):
        self.drop(); self.anyway.hide(); self.note.hide(); self.open.hide(); self.other.hide(); self.sent.say(""); self.receipts = []; W.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            if Gui.getDocument(self.doc.Name).Modified: self.doc.save(); Gui.getDocument(self.doc.Name).Modified = False
            self.tmp = tempfile.TemporaryDirectory(prefix="print-preflight-"); self.receipts, self.made = make(self.doc, where.profile(), self.tmp.name)
        except Exception as e: bad = f"Export for Printing stopped with an error, so no files were saved: {type(e).__name__}: {e}"; self.state.say(bad, *bad.split("\n")); App.Console.PrintError(f"Print Preflight: {type(e).__name__}: {e}\n"); self.look(); return
        finally: W.QApplication.restoreOverrideCursor()
        if all(r["result"] == "OK" for r in self.receipts): self.write(); return
        stl = os.path.isdir(self.made) and any(n.endswith(".stl") for n in os.listdir(self.made)); self.anyway.setVisible(stl)
        vs = [nf.verdict(r) for r in self.receipts]; self.part = next((r["part"] for r, v in zip(self.receipts, vs) if v["missing"] or v["problems"]), None); self.note.setVisible(self.part is not None)
        look = "\nOpen Print Check to see each finding on the model." if any(f["rule"] != "note" for r in self.receipts for f in r["fails"]) else ""
        old = "\nThe files in the folder are from an earlier export." if os.path.isdir(folder(self.doc)) else ""
        self.state.say("\n".join(map(nf.headline, self.receipts)) + "\n\nNo files were saved." + look + old, *self.refused()); self.look()

    def refused(self):
        """the lines that say a part isn't ready"""
        return [nf.headline(r).split("\n")[0] for r in self.receipts if r["result"] != "OK"]

    def write(self):
        bad = any(r["result"] != "OK" for r in self.receipts)
        try: names = keep(self.made, folder(self.doc))
        except OSError as e: bad = f"The files can't be saved: {e}"; self.state.say(bad, *bad.split("\n")); return
        self.anyway.hide(); self.note.hide(); self.drop(); size = lambda r: "The printed part measures {:.1f} x {:.1f} x {:.1f} mm.".format(*r["measured"]["size"]) if r.get("measured") else ""
        self.state.say("\n".join(f"{nf.headline(r)}\n{size(r)}\n{nf.top_words(r)}" + (f"\n\n{nf.support_words(r)}" if nf.support_words(r) else "") + "".join("\n" + nf.finding(f, False) for f in r["warns"] if f["rule"] == "treatment") for r in self.receipts) + f"\n\nSaved in the folder {os.path.basename(folder(self.doc))}:\n" + "\n".join(names) +
                           ("\n\nThis export has findings that need a fix, so its receipt says FAILED." if bad else "\n\nClick Open in My Slicer, or open the 3MF or the STL yourself. The part is already the right way up."), *self.refused()); self.look()
        self.open.setVisible(os.path.isfile(self.plate())); self.offer()

    def fresh(self):
        """the 3MF in the folder is what a new export would give"""
        if Gui.getDocument(self.doc.Name).Modified or not os.path.isfile(self.plate()): return False
        p = where.chain().rc.load(where.profile()); return all(plate.state(self.doc.FileName, o.Label, p).ready for o, _ in where.chain().parts(self.doc))

    def plate(self): return os.path.join(folder(self.doc), os.path.splitext(os.path.basename(self.doc.FileName))[0] + ".3mf")

    def drop(self):
        if self.tmp: self.tmp.cleanup(); self.tmp = None

    def reject(self): self.drop(); Gui.Control.closeDialog(); return True
    def getStandardButtons(self): return W.QDialogButtonBox.Close
