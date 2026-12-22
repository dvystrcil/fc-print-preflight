"""The two buttons."""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets

from . import where

NAMES = ["PrintPreflight_Note", "PrintPreflight_Check"]


def tell(text): QtWidgets.QMessageBox.information(Gui.getMainWindow(), "Print Preflight", text)


def ready(doc):
    """what stops the chain from reading this project, or None"""
    if not doc.FileName: return "Save the project first. Its print note goes beside the file."
    if not where.chain().parts(doc): return "There is no part here yet: draw a Body first."
    return None


class _Command:
    def IsActive(self): return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self, *_):
        doc = App.ActiveDocument
        try: stop = ready(doc)
        except Exception as e: stop = str(e)
        if stop: tell(stop); return
        Gui.Control.showDialog(self.panel(doc))


class Note(_Command):
    def GetResources(self): return dict(MenuText="Print note", Pixmap=where.icon("note"), ToolTip="Say how the part is printed, what pulls on it and what fits in it")

    def panel(self, doc):
        from .notepanel import NotePanel
        return NotePanel(doc)


class Check(_Command):
    def GetResources(self): return dict(MenuText="Check", Pixmap=where.icon("check"), ToolTip="Check the part against the print rules, and show each problem on the model")

    def panel(self, doc):
        from .checkpanel import CheckPanel
        return CheckPanel(doc)


Gui.addCommand(NAMES[0], Note()); Gui.addCommand(NAMES[1], Check())
