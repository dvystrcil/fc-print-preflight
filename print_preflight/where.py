"""Where the chain is, and which printer's numbers to use. The workbench folder is linked into FreeCAD's Mod folder; the
chain is found from where the folder really is, so it always runs the checkout's own code."""
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.realpath(os.path.join(HERE, "../../.."))
PREFS = "User parameter:BaseApp/Preferences/Mod/PrintPreflight"


def icon(name): return os.path.join(HERE, "icons", name + ".svg")


def chain():
    """partchain.py, imported from the checkout"""
    p = os.path.join(ROOT, "platform/chain")
    if not os.path.isfile(os.path.join(p, "partchain.py")):
        raise RuntimeError(f"The print chain isn't at {p}. Link this folder into FreeCAD's Mod folder, don't copy it (README.md).")
    for d in (os.path.join(ROOT, "platform/freecad"), p):
        if d not in sys.path: sys.path.insert(0, d)
    import partchain
    return partchain


def orient():
    """orient.py: the suggestion for the print direction"""
    chain()
    import orient
    return orient


def profile():
    """the print profile's path: chosen in the Check panel, else PRINT_PROFILE, else the checkout's (the VT350's)"""
    import FreeCAD
    return FreeCAD.ParamGet(PREFS).GetString("Profile", "") or os.environ.get("PRINT_PROFILE") or os.path.join(ROOT, "cad/data/print-profile.json")


def set_profile(path):
    import FreeCAD
    FreeCAD.ParamGet(PREFS).SetString("Profile", path)
