"""What the chain adds to a part before it is printed: points on lying bores (teardrop.py), slopes
under what hangs (slope.py), then print chamfers (printchamfer.py).
Both ways out use this one plan: the files partchain.py writes, and the features treatment.py puts in the project."""
import FreeCAD
from . import printchamfer as pc, printnote as pn, slope as sl, teardrop as td

V = FreeCAD.Vector
ROLES = {"points": "Pointed relief", "slope": "Slope", "bottom": "Bed chamfer", "top": "Top chamfer"}


def is_off(off, role, place):
    """has the project this one switched off? off: {role: "all" or [place]} (treatment.py)"""
    o = (off or {}).get(role, []); return o == "all" or any(V(*p).distanceToPoint(V(*place)) < 0.05 for p in o)


def plan(sh, up, note, profile, off=None):
    """the part as printed. The note's exceptions stay as drawn, and an edge or a bore the designer already treated isn't
    treated twice. -> (shape, info, dict(points=[teardrop.py's exact numbers per bore], slopes, left=[slope.py's], edges=[(edge, mm, "bottom"/"top")]))"""
    ex = dict(exceptions=note.get("exceptions", []))
    t = {k: float(profile["teardrop"][k]) for k in ("flank_deg", "apex", "overhang_deg")}; c = profile["chamfer"]
    need = {(tuple(b["centre"]), b["r"]) for b in td.missing(sh, up, **t) if not is_off(off, "points", b["centre"])}
    near = lambda p, q: V(*p).distanceToPoint(V(*q)) < 0.05
    skip = lambda ctr, a, r: pn.excepted(ex, "bore", tuple(ctr)) or not any(near(q, tuple(ctr)) and abs(s - r) < 0.02 for q, s in need)
    new, rep = td.teardrop(sh, up, exclude=skip, **t)
    slopes, hangs = [], []
    if pn.slopes(note): new, slopes, hangs = sl.slope(new, up, profile, lambda at: pn.excepted(ex, "slope", tuple(at)) or is_off(off, "slope", tuple(at)))
    def leave(e, kind):
        inf = pc._edge_info(new, e)
        return (inf is not None and inf[5] <= pc.BLUNT_DEG) or pn.excepted(ex, "bed", tuple(pc._midv(e))) or is_off(off, kind, tuple(pc._midv(e)))
    choice, top = pn.top_chamfer(note, profile)
    out, info = pc.chamfer(new, up, float(c["first_layer"]), top, float(c["top_step"]), leave=leave, exact=choice == "bed")
    did = dict(points=len(need) - sum(pn.excepted(ex, "bore", q) for q, _ in need), bed_chamfers=info["bottom"], top_chamfers=info["top"],
               left_sharp=len(info["skipped"]), chamfers_refused=len(info.get("failed", [])))
    if slopes: did["slopes"] = len(slopes)              # a part without an overhang gets the same receipt as before there were slopes
    # only for a note that makes the choice: a note without one gives the same receipt as before there was a choice
    if "top_chamfer" in note: did["top_chamfer"] = dict(choice=choice, size=top, smaller=sum(k == "top" for k, *_ in info["reduced"]))
    return out, did, dict(points=td.exact(sh, up, exclude=skip, **t), slopes=slopes, left=hangs, edges=info.get("applied", []))


def prepare(sh, up, note, profile, off=None):
    """(the part as printed, info)"""
    return plan(sh, up, note, profile, off)[:2]
