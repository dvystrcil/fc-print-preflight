"""A printer's numbers from a few questions: the print profile the chain reads. Plain python3; no FreeCAD, no window.

    python3 printer.py my-printer.json [--nozzle 0.4] [--line-outer 0.42] [--line-inner 0.45] [--layer-height 0.2] [--bed 220 220] [--height 250]

writes one for partchain.sh --profile. The Printer form (printerpanel.py) asks the same. The starting values are the usual ones for a
0.4 mm nozzle; the chamfers and points follow from the layer height. Whoever knows better can change any number in the file.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import collections, copy, json, math, os

Q = collections.namedtuple("Q", "key label start why")
QUESTIONS = [
    Q("nozzle", "Nozzle", "0.4", "The diameter of your printer's nozzle. Most printers come with a 0.4 mm nozzle."),
    Q("line_outer", "Outer wall line width", "0.42", "The width of the outermost line of a wall. Your slicer lists this under line width."),
    Q("line_inner", "Inner wall line width", "0.45", "The width of the other lines in a wall. Your slicer lists this under line width too."),
    Q("layer_height", "Layer height", "0.2", "The thickness of one layer. Use the same layer height as in your slicer."),
    Q("bed_x", "Bed width", "220", "The largest size your printer can print from left to right."),
    Q("bed_y", "Bed depth", "220", "The largest size your printer can print from front to back."),
    Q("height", "Print height", "", "The tallest part your printer can print. If you leave this empty, Print Check won't check the height of your part."),
]

START = {q.key: q.start for q in QUESTIONS}


def _num(text):
    try: v = float(str(text).strip().replace(",", "."))
    except ValueError: return None
    return v if math.isfinite(v) else None


def _t(v): return f"{v:g}"


def lines(nozzle):
    """the usual line widths for a nozzle, (outer, inner) as text; None when it isn't a nozzle"""
    n = _num(nozzle); return (_t(round(n * 1.05 + 1e-9, 2)), _t(round(n * 1.125 + 1e-9, 2))) if n and 0.1 <= n <= 2 else None


def problems(a):
    """{question: what is wrong with its answer}"""
    v = {q.key: _num(a.get(q.key, "")) for q in QUESTIONS}; out = {k: "Type a number." for k, x in v.items() if x is None and (k != "height" or str(a.get(k, "")).strip())}
    def want(key, lo, hi, text):
        if key not in out and not lo - 1e-9 <= v[key] <= hi + 1e-9: out[key] = text.format(lo=_t(round(lo, 3)), hi=_t(round(hi, 3)))
    want("nozzle", 0.1, 2, "A nozzle is between {lo} and {hi} mm.")
    if "nozzle" not in out:
        for k in ("line_outer", "line_inner"): want(k, v["nozzle"] * 0.6, v["nozzle"] * 2, "With this nozzle, a line is between {lo} and {hi} mm.")
        want("layer_height", 0.02, v["nozzle"], "With this nozzle, a layer is between {lo} and {hi} mm.")
    for k in ("bed_x", "bed_y", "height"):
        if v[k] is not None: want(k, 50, 5000, "In millimetres, between {lo} and {hi}.")
    return out


def answers(p):
    """the questions' answers in a profile, as text"""
    w = p["wall"]; bed = p.get("bed_mm") or [_num(q.start) for q in QUESTIONS[4:6]]
    return dict(nozzle=_t(p.get("nozzle") or round(float(w["line_outer"]) / 1.05, 1)), line_outer=_t(w["line_outer"]), line_inner=_t(w["line_inner"]), layer_height=_t(p["layer_height"]), bed_x=_t(bed[0]), bed_y=_t(bed[1]), height=_t(p["height_mm"]) if p.get("height_mm") else "")


def profile(a, old=None):
    """the profile for these answers. old: the profile they were changed in. What wasn't asked stays, and so do the sizes that
    follow from the layer height, until that changes"""
    bad = problems(a)
    if bad: raise ValueError("; ".join(f"{next(q.label for q in QUESTIONS if q.key == k)}: {t}" for k, t in bad.items()))
    v = {k: _num(x) for k, x in a.items()}; was = answers(old) if old else {}; p = copy.deepcopy(old) if old else {}; h = v["layer_height"]
    new = lambda *keys: any(_num(was.get(k, "")) != v[k] for k in keys)
    if new("nozzle"): p["nozzle"] = v["nozzle"]
    if new("layer_height"):
        p["layer_height"] = h
        p["chamfer"] = dict(p.get("chamfer", {}), first_layer=round(max(0.5, 2.5 * h), 2), top=round(math.ceil(1 / h - 1e-6) * h, 3), top_step=h)      # the bed side covers the squeezed first layers; the top is whole layers
        p["teardrop"] = dict(dict(flank_deg=50), **dict(p.get("teardrop", {}), apex=h)); p["teardrop"].setdefault("overhang_deg", 45)
    if new("line_outer", "line_inner"): p["wall"] = dict(dict(loops=3, min_lines=2, min_floor_layers=3), **dict(p.get("wall", {}), line_outer=v["line_outer"], line_inner=v["line_inner"]))
    if new("bed_x", "bed_y"): p["bed_mm"] = [v["bed_x"], v["bed_y"]]
    if new("height"): p["height_mm"] = v["height"]
    if not p.get("height_mm"): p.pop("height_mm", None)
    p.setdefault("air", dict(max_strand=5.0)); return p


def unusable(path):
    """why the chain can't use this file, in words; None when it can"""
    name = os.path.basename(path)
    if not os.path.isfile(path): return f"There is no file {name} any more ({path})."
    try: p = json.load(open(path, encoding="utf-8")); answers(p); [float(p["chamfer"][k]) for k in ("first_layer", "top", "top_step")]; [float(p["teardrop"][k]) for k in ("flank_deg", "apex", "overhang_deg")]; [int(p["wall"][k]) for k in ("loops", "min_lines", "min_floor_layers")]
    except (ValueError, KeyError, TypeError, AttributeError, OSError): return f"{name} doesn't hold printer settings."
    return None


def save(path, p):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True); tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(p, f, indent=1); f.write("\n")
    os.replace(tmp, path)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Write a print profile: the printer's numbers for partchain.sh --profile."); ap.add_argument("file"); ap.add_argument("--bed", nargs=2, metavar=("WIDTH", "DEPTH"))
    for q in QUESTIONS[:4] + QUESTIONS[6:]: ap.add_argument("--" + q.key.replace("_", "-"), help=q.why)
    g = ap.parse_args(); a = dict(START)
    if g.nozzle and lines(g.nozzle): a["line_outer"], a["line_inner"] = lines(g.nozzle)
    a.update({k: v for k, v in vars(g).items() if k in a and v is not None})
    if g.bed: a["bed_x"], a["bed_y"] = g.bed
    if os.path.exists(g.file): ap.error(f"{g.file} is already there")
    try: save(g.file, profile(a))
    except ValueError as e: ap.error(str(e))
    print(f"wrote {g.file}")
