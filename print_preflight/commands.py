"""The buttons."""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets

from . import where

NAMES = ["PrintPreflight_Sizes", "PrintPreflight_Note", "PrintPreflight_Layers", "PrintPreflight_Check", "PrintPreflight_Apply", "PrintPreflight_Export"]


def tell(text): QtWidgets.QMessageBox.information(Gui.getMainWindow(), "Print Preflight", text)


def ready(doc):
    """what stops the chain from reading this project, or None"""
    if not doc.FileName: return "Save the project first. Its print note goes beside the file."
    if not where.chain().parts(doc): return "There is no part here yet: draw a Body first."
    return None


class _Command:
    needs_part = True

    def IsActive(self): return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self, *_):
        doc = App.ActiveDocument
        try: stop = ready(doc) if self.needs_part else None
        except Exception as e: stop = str(e)
        if stop: tell(stop); return
        if where.printer()[0]: Gui.Control.showDialog(self.panel(doc)); return
        from .printerpanel import PrinterPanel                # the first time: which printer? Then on to what was clicked
        Gui.Control.showDialog(PrinterPanel(doc, self.panel))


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


class Apply(_Command):
    def GetResources(self): return dict(MenuText="Apply to project", Pixmap=where.icon("apply"), ToolTip="Put the points, slopes and print chamfers into the project as features, so a file you share has them")

    def panel(self, doc):
        from .applypanel import ApplyPanel
        return ApplyPanel(doc)


class Export(_Command):
    def GetResources(self): return dict(MenuText="Prepare and export", Pixmap=where.icon("export"), ToolTip="Add the points, slopes and print chamfers, check the part, and write its STL, STEP and receipt")

    def panel(self, doc):
        from .exportpanel import ExportPanel
        return ExportPanel(doc)


class Layers(_Command):
    def GetResources(self): return dict(MenuText="Layers", Pixmap=where.icon("layers"), ToolTip="Go through the part layer by layer: the printed lines, and what hangs in air")

    def panel(self, doc):
        from .layerspanel import LayersPanel
        return LayersPanel(doc)


class Sizes(_Command):
    needs_part = False                                        # useful before there is a part to print

    def GetResources(self): return dict(MenuText="Printed sizes", Pixmap=where.icon("sizes"), ToolTip="Add this printer's line, wall and layer sizes to the project, for sketches to use")

    def panel(self, doc):
        from .sizespanel import SizesPanel
        return SizesPanel(doc)


for _n, _c in zip(NAMES, (Sizes, Note, Layers, Check, Apply, Export)): Gui.addCommand(_n, _c())
