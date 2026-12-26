"""The buttons."""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets

from . import where

# the toolbar and the menu. The middle ones are what most parts need; each of them leads to the next
NAMES = ["PrintPreflight_Sizes", "Separator", "PrintPreflight_Note", "PrintPreflight_Check", "PrintPreflight_Layers", "PrintPreflight_Export", "Separator", "PrintPreflight_Plate", "PrintPreflight_Apply"]


def tell(text): QtWidgets.QMessageBox.information(Gui.getMainWindow(), "Print Preflight", text)


def ready(doc):
    """what stops the chain from reading this project, or None"""
    if not doc.FileName: return "Save your project first. Your answers in About Your Part are saved in a file beside it."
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
    def GetResources(self): return dict(MenuText="About Your Part", Pixmap=where.icon("note"), ToolTip="Asks how your part will be printed and used")

    def panel(self, doc):
        from .notepanel import NotePanel
        return NotePanel(doc)


class Check(_Command):
    def GetResources(self): return dict(MenuText="Print Check", Pixmap=where.icon("check"), ToolTip="Finds places on your part that may not print well, and shows them on the model")

    def panel(self, doc):
        from .checkpanel import CheckPanel
        return CheckPanel(doc)


class Apply(_Command):
    def GetResources(self): return dict(MenuText="Add Printing Treatments", Pixmap=where.icon("apply"), ToolTip="Adds printing treatments to your project as Part Design features: a slight pointed relief in holes that lie on their side, slopes and chamfers")

    def panel(self, doc):
        from .applypanel import ApplyPanel
        return ApplyPanel(doc)


class Export(_Command):
    def GetResources(self): return dict(MenuText="Export for Printing", Pixmap=where.icon("export"), ToolTip="Creates the files for your slicer: an STL, a STEP file and a receipt")

    def panel(self, doc):
        from .exportpanel import ExportPanel
        return ExportPanel(doc)


class Layers(_Command):
    def GetResources(self): return dict(MenuText="Layers", Pixmap=where.icon("layers"), ToolTip="Shows the lines your printer will lay down, one layer at a time")

    def panel(self, doc):
        from .layerspanel import LayersPanel
        return LayersPanel(doc)


class Sizes(_Command):
    needs_part = False                                        # useful before there is a part to print

    def GetResources(self): return dict(MenuText="Printed Sizes", Pixmap=where.icon("sizes"), ToolTip="Adds the sizes your printer prints exactly to your project, for use in your sketches")

    def panel(self, doc):
        from .sizespanel import SizesPanel
        return SizesPanel(doc)


class Plate(_Command):
    needs_part = False                                        # an assembly has links, and often no part of its own

    def GetResources(self): return dict(MenuText="Make a Plate", Pixmap=where.icon("plate"), ToolTip="Puts the parts of an assembly, or of several projects, together in one 3MF for your slicer")

    def Activated(self, *_):
        doc = App.ActiveDocument
        if doc.FileName: super().Activated()
        else: tell("Save your project first. The plate is saved in a folder beside it.")

    def panel(self, doc):
        from .platepanel import PlatePanel
        return PlatePanel(doc)


for _c in (Sizes, Note, Layers, Check, Export, Plate, Apply): Gui.addCommand("PrintPreflight_" + _c.__name__, _c())
