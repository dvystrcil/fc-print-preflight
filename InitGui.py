# FreeCAD runs this file at its start (no __file__ in here). Everything else is in printchain_wb/.
class PrintChainWorkbench(Workbench):  # noqa: F821  (FreeCAD defines Workbench)
    from printchain_wb import where as _w
    MenuText, ToolTip, Icon = "Print Chain", "Get a part ready for 3D printing", _w.icon("check")

    def Initialize(self):
        from printchain_wb import commands
        self.appendToolbar("Print Chain", commands.NAMES); self.appendMenu("Print Chain", commands.NAMES)

    def GetClassName(self): return "Gui::PythonWorkbench"


Gui.addWorkbench(PrintChainWorkbench())  # noqa: F821
