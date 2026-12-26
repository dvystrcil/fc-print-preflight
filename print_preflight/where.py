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


def _prefs():
    import FreeCAD
    return FreeCAD.ParamGet(PREFS)


def printer():
    """(the print profile's path, ""), or (None, why the chosen one can't be used; "" when nobody chose yet). In this order: chosen in
    the Printer form, PRINT_PROFILE, the checkout this folder is linked from (then remembered, so it stays when the folder moves)"""
    from . import printer as pr
    p = _prefs().GetString("Profile", "") or os.environ.get("PRINT_PROFILE")
    if not p and os.path.isfile(CHECKOUT): p = CHECKOUT; set_profile(p)
    bad = pr.unusable(p) if p else ""
    return (None, bad) if bad or not p else (p, "")


def profile():
    p, why = printer()
    if not p: raise RuntimeError(why or "Fill in your printer settings first. Open Print Check to get there.")
    return p


def set_profile(path): _prefs().SetString("Profile", path)


def slicer():
    """the slicer's program file, "" when nobody chose one yet"""
    return _prefs().GetString("Slicer", "")


def set_slicer(path): _prefs().SetString("Slicer", path)


def _own():
    import FreeCAD
    return os.path.join(FreeCAD.getUserAppDataDir(), "PrintPreflight")


def is_own(path):
    """did the Printer form make this file? Then it may change it"""
    return os.path.realpath(os.path.dirname(path)) == os.path.realpath(_own())


def new_own():
    """a free file name for a printer of your own"""
    n = 1
    while os.path.exists(p := os.path.join(_own(), f"my-printer{'' if n == 1 else f'-{n}'}.json")): n += 1
    return p
