"""Which printer's numbers to use, and the way to the chain (chain/, loaded at the first click)."""
import os

HERE = os.path.dirname(os.path.realpath(__file__))
CHECKOUT = os.path.realpath(os.path.join(HERE, "../../../cad/data/print-profile.json"))      # there when the folder is linked from vt350
PREFS = "User parameter:BaseApp/Preferences/Mod/PrintPreflight"


def icon(name): return os.path.join(HERE, "icons", name + ".svg")


def chain():
    from .chain import partchain
    return partchain


def orient():
    """the suggestion for the print direction"""
    from .chain import orient
    return orient


def profile():
    """the print profile's path: chosen in the Check panel, else PRINT_PROFILE, else the checkout's (the VT350's)"""
    import FreeCAD
    p = FreeCAD.ParamGet(PREFS).GetString("Profile", "") or os.environ.get("PRINT_PROFILE") or CHECKOUT
    if not os.path.isfile(p): raise RuntimeError(f"There is no print profile at {p}. Start FreeCAD with PRINT_PROFILE set to your printer's (README.md).")
    return p


def set_profile(path):
    import FreeCAD
    FreeCAD.ParamGet(PREFS).SetString("Profile", path)
