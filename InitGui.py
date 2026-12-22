# FreeCAD runs this file at its start (no __file__ in here). Everything else is in print_preflight/.
class PrintPreflightWorkbench(Workbench):  # noqa: F821  (FreeCAD defines Workbench)
    from print_preflight import where as _w
    MenuText, ToolTip, Icon = "Print Preflight", "Get a part ready for 3D printing", _w.icon("check")

    def Initialize(self):
        from print_preflight import commands
        self.appendToolbar("Print Preflight", commands.NAMES); self.appendMenu("Print Preflight", commands.NAMES)

    def GetClassName(self): return "Gui::PythonWorkbench"


Gui.addWorkbench(PrintPreflightWorkbench())  # noqa: F821
