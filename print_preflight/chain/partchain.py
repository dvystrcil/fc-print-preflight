# partchain: one FreeCAD project through the print chain (vt350#450). By hand: partchain.sh <project.FCStd>.
# Generic: any project, any FDM printer; every size comes from the print profile. The rules: PRINT-RULES.md.
#
#   1 rebuild   open the project, rebuild every feature from its sketches; stop at one with an error
#   2 note      read each part's About Your Part file, .print.json (print direction, loads, fits, exceptions)
#   3 prepare   cut the places for pads the note asks for (pads.py), add the points on lying bores (teardrop.py), slopes under what hangs (slope.py) and the print chamfers
#               (printchamfer.py): prepare.py. A project
#               that carries them as features (treatment.py) gives the same part: they are worked out afresh, unless a
#               person switched one off, changed or moved it. Then the project is right, and the receipt says so
#   4 check     printcheck.py, how the printer will lay it down (layers.py), and pieces that start in mid-air (floating.py)
#   5 write     <part>.step, <part>.stl turned so it lies as printed, and <part>.receipt.json (receipt.py); then <project>.3mf, every part on the bed (threemf.py)
#
#   from print_preflight.chain import partchain as ch
#   receipts = ch.run("bracket.FCStd", notes, profile, "out")      # notes(label, only) -> the note, or None
#
# A part is a PartDesign Body. A project without one: each finished solid nothing else uses. Such a solid can't be
# rebuilt, so it gets a warning; one made of flat facets (an STL turned into a solid) is refused, because its bores aren't
# round any more and no helper can see them. An STL or STEP has one way in: turn it into a project first.
# Never saves the project. A part with failures still gets its STEP, STL and receipt, to look at, unless it can't be built.
import FreeCAD, Part, hashlib, json, os

from . import floating, layers, meshcheck, orient, prepare as pr, printcheck as pk, printnote as pn, receipt as rc, threemf, treatment as tr

V = FreeCAD.Vector
prepare, rebuild = pr.prepare, tr.rebuild
BUILD = ": build the part up to it"
FACET_DEG, FACET_EDGES = (1.0, 25.0), 12      # flat faces meeting this gently, this many times: a curve cut into facets


def _f(rule, text, at=None): return dict(rule=rule, text=text, at=list(at) if at else None)
def _sha(path): return hashlib.sha256(open(path, "rb").read()).hexdigest()


def parts(doc):
    """[(object, has a history)]: the bodies, else the solids nothing else uses"""
    b = [o for o in doc.Objects if o.isDerivedFrom("PartDesign::Body") and o.Group]
    if b: return [(o, True) for o in b]
    return [(o, not o.TypeId == "Part::Feature") for o in doc.Objects
            if o.isDerivedFrom("Part::Feature") and not o.isDerivedFrom("Sketcher::SketchObject") and o.Shape.Solids and not o.InList]


def loose(body):
    """the sketches of a body that aren't fully constrained"""
    return [o.Label for o in body.Group if o.isDerivedFrom("Sketcher::SketchObject") and not getattr(o, "FullyConstrained", True)]


def facets(sh):
    """edges between flat faces that meet at a few degrees"""
    n = 0
    for e in sh.Edges:
        fs = sh.ancestorsOfType(e, Part.Face)
        if len(fs) != 2 or not all(isinstance(f.Surface, Part.Plane) for f in fs): continue
        a = fs[0].normalAt(0, 0).getAngle(fs[1].normalAt(0, 0)) * 57.29578
        n += FACET_DEG[0] < min(a, 180 - a) < FACET_DEG[1]
    return n


def as_printed(sh, up):
    """the placement that puts the part on the bed: up is +Z, the lowest point at 0, the middle at X0 Y0"""
    s = sh.copy(); s.Placement = FreeCAD.Placement(V(), FreeCAD.Rotation(up, V(0, 0, 1))).multiply(s.Placement)
    b = s.optimalBoundingBox(); m = V(-(b.XMin + b.XMax) / 2, -(b.YMin + b.YMax) / 2, -b.ZMin)
    return FreeCAD.Placement(m, FreeCAD.Rotation(up, V(0, 0, 1)))


def one(o, history, label, note, profile, out, name, own=None):
    """one part's receipt; writes its files. own: what the project itself carries of the points, slopes and chamfers (treatment.settle)"""
    r = dict(version=rc.VERSION, part=label, note=note, profile=rc.used(profile), freecad=".".join(FreeCAD.Version()[:3]), fails=[], warns=[], result="FAILED")
    sh = own["shape"] if own else o.Shape.copy(); r["drawn_volume"] = round(sh.Volume, 3)
    if note is None: r["fails"].append(_f("note", "no About Your Part file: make one with partchain.sh --init")); return r
    if len(sh.Solids) != 1 or not sh.isValid(): r["fails"].append(_f("rebuild", f"one valid solid, please: {len(sh.Solids)} solids, valid {sh.isValid()}")); return r
    if len(sh.Solids) == 1: sh = sh.Solids[0]
    if not history: r["warns"].append(_f("source", "a finished solid, no sketches: it can't be changed or rebuilt"))
    else: r["warns"] += [_f("source", f"sketch {s}: not fully constrained, so a rebuild may move it") for s in (loose(o) if hasattr(o, "Group") else [])]
    n = facets(sh)
    if n >= FACET_EDGES: r["fails"].append(_f("source", f"its curves are flat facets ({n} edges), from an STL: no helper can see its bores. Draw it again with real circles")); return r
    try: up = V(*note["up"]); up.normalize()
    except Exception: r["fails"] += [_f("note", p) for p in pn.problems(note)]; return r
    if own and own["by_hand"]: new, r["prepared"], work = sh, dict(by_hand=own["by_hand"]), {}
    else: new, r["prepared"], work = pr.plan(sh, up, note, profile, own and own["off"])
    if own:
        r["warns"] += [_f("treatment", t) for t in own["said"]]
        if own["off_names"]: r["prepared"]["off"] = own["off_names"]
    if "top_chamfer" not in note and not pn.problems(note) and "by_hand" not in r["prepared"]: r["warns"].append(_f("treatment", "the About Your Part file says nothing about top chamfers, so the part gets none. Before version 0.2.0 it got the printer's size"))
    got = tr.allow(pk.check(new, note, profile, work.get("no_place")), own); r["fails"] += got["fails"]; r["warns"] += got["warns"]
    r["warns"] += [f for f in layers.check(new, up, profile) if not pn.excepted(note, f["rule"], f["at"])]
    for f in r["warns"]:                                          # why nothing was built up to it
        q = min((q for q in work.get("left", []) if f["rule"] == "air" and V(*q["at"]).distanceToPoint(V(*f["at"])) < q["far"] + 2), key=lambda q: V(*q["at"]).distanceToPoint(V(*f["at"])), default=None)
        if q: f["say"] = f"It got no slope: {q['why']}. Change the drawing there, or use a support."
        elif f["rule"] == "air" and not pn.slopes(note) and "by_hand" not in r["prepared"]: f["say"] = "Slopes are turned off in the About Your Part file. Change the drawing there, or use a support."
    pl = as_printed(new, up); done = new.copy(); done.Placement = pl.multiply(done.Placement); b = done.optimalBoundingBox()
    r["measured"] = dict(volume=round(done.Volume, 3), area=round(done.Area, 3), size=[round(x, 3) for x in (b.XLength, b.YLength, b.ZLength)])
    bed = [float(x) for x in profile.get("bed_mm") or []]
    os.makedirs(out, exist_ok=True); stl = os.path.join(out, name + ".stl"); done.exportStep(os.path.join(out, name + ".step")); mesh, _, mr, _ = meshcheck.clean_mesh(done, stl); pts, tris = mesh.Topology
    way = orient.lie([(p.x, p.y) for p in pts], bed) if bed else (0,); turn = way and way[0]      # from the STL's points, as the 3MF does it
    if turn: r["warns"].append(_f("turn", f"{b.XLength:.0f} x {b.YLength:.0f} mm fits the {bed[0]:g} x {bed[1]:g} bed only when turned about {turn:.0f} degrees"))
    high = profile.get("height_mm"); big = [f"{b.XLength:.0f} x {b.YLength:.0f} mm on the bed, and the bed is {bed[0]:g} x {bed[1]:g}"] if turn is None else []
    if high and b.ZLength > high + 0.01: big.append(f"{b.ZLength:.0f} mm high as printed, and the printer prints {high:g} mm high")
    if big:      # with what would fit, in the panel's words
        ways = orient.rank(orient.triangles(new), [l["stretch"] for l in note["loads"] if pn._vec(l.get("stretch"))] if isinstance(note.get("loads"), list) else [], float(profile["teardrop"]["overhang_deg"]), bed, high)
        r["warns"] += [dict(_f("size", t), say=orient.too_big(ways, dict(up=pn._vec(tuple(up)), fits=False, low=turn is None), high)) for t in big[:1]] + [_f("size", t) for t in big[1:]]
    if not mr["ok"]: r["fails"].append(_f("mesh", f"the STL isn't clean: {meshcheck.report_text(mr)}"))
    back = pl.inverse()
    for z, (x0, x1, y0, y1), _n in floating.floating_starts([tuple(p) for p in pts], tris):
        at = tuple(round(c, 2) for c in back.multVec(V((x0 + x1) / 2, (y0 + y1) / 2, z)))
        if not pn.excepted(note, "air", at): r["fails"].append(_f("air", f"starts in mid-air, {z:.1f} above the bed{BUILD}", at))
    if note.get("support") == "slicer":      # what still hangs is the slicer's: said, but no fault. No other rule changes
        air = [f for k in ("warns", "fails") for f in r[k] if f["rule"] == "air"]; r["fails"] = [f for f in r["fails"] if f not in air]
        r["warns"] = [f for f in r["warns"] if f not in air] + [dict(f, text=f["text"].replace(BUILD, ""), say="Turn on supports in your slicer for this place.") for f in air]
    r["fails"] = [dict(f, at=list(f["at"]) if f.get("at") else None) for f in r["fails"]]; r["warns"] = [dict(f, at=list(f["at"]) if f.get("at") else None) for f in r["warns"]]
    r["stl_sha256"] = _sha(stl); r["result"] = "FAILED" if r["fails"] else "OK"
    return r


def run(path, notes, profile, out):
    """[receipt], one per part, each also written to out/<name>.receipt.json"""
    stem = os.path.splitext(os.path.basename(path))[0]; src = dict(project=os.path.basename(path), project_sha256=_sha(path))
    doc = FreeCAD.openDocument(path, True); got, made = [], []
    try:
        ps = parts(doc); own, bad = tr.settle(doc, [o for o, _ in ps], lambda o: notes(o.Label, len(ps) == 1), profile)
        if bad or not ps:
            text = [_f("rebuild", f"doesn't rebuild: {b}") for b in bad] or [_f("rebuild", "no part in it: no body and no solid")]
            return [dict(src, version=rc.VERSION, part=stem, fails=text, warns=[], result="FAILED")]
        for o, h in ps:
            name = stem if len(ps) == 1 else f"{stem}-{o.Label}".replace("/", "_")
            r = json.loads(json.dumps(dict(src, **one(o, h, o.Label, notes(o.Label, len(ps) == 1), profile, out, name, own.get(o.Name))))); got.append(r)
            os.makedirs(out, exist_ok=True)
            with open(os.path.join(out, name + ".receipt.json"), "w") as f: json.dump(r, f, indent=1); f.write("\n")
            if "stl_sha256" in r: made.append((o.Label, os.path.join(out, name + ".stl"), r))
        if made: threemf.write(os.path.join(out, stem + ".3mf"), stem, [(n, p) for n, p, _ in made], profile.get("bed_mm"), threemf.settings([r for _, _, r in made]))
    finally: FreeCAD.closeDocument(doc.Name)
    return got


def report(rs):
    """the lines a person reads; the last one is the result"""
    out = []
    for r in rs:
        out.append(f"{r['part']}: {r['result']}")
        if r.get("prepared"):
            t = r["prepared"].get("top_chamfer"); t = t if t and t["size"] else None; size = f" ({t['size']:g} mm, " + ("the same as the bed side" if t["choice"] == "bed" else "the printer's size") + (f"; {t['smaller']} smaller for lack of room" if t["smaller"] else "") + ")" if t else ""
            if "by_hand" in r["prepared"]: out.append("  added nothing: the project's own points, slopes and chamfers were changed by hand, and are used as they are")
            else: out.append("  added " + ", ".join(f"{v} {k.replace('_', ' ')}" + (size if k == "top_chamfers" else "") for k, v in r["prepared"].items() if k not in ("top_chamfer", "off")))
        if r.get("measured"): out.append("  size {} x {} x {} mm as printed, {:.1f} cm3".format(*r["measured"]["size"], r["measured"]["volume"] / 1000))
        for k, key in (("FAIL", "fails"), ("warn", "warns")):
            out += [f"  {k} {f['rule']:<8}{f['text']}" + (f"  at {tuple(f['at'])}" if f.get("at") else "") + (f"\n                {f['say']}" if f.get("say") else "") for f in r[key]]
    bad = sum(r["result"] != "OK" for r in rs)
    return out + [f"partchain: {'FAILED' if bad or not rs else 'OK'} {len(rs)} part(s), {bad} with failures"]
