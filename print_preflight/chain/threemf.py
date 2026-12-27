"""A 3MF of the exported parts, for the slicer. Plain python3, no FreeCAD.

It holds the shapes, side by side on the bed, on as many plates as they need, and at most a few settings in the way OrcaSlicer publishes them (its File > Publish 3MF, since
2.5.0): OrcaSlicer keeps the printer, the filament and the presets that are chosen in it, and changes only those few. A slicer that doesn't
know these entries should load the shapes alone, those of a second plate beside its bed. The file must not name a slicer: OrcaSlicer would take it for an old project of its own.
"""
import json, math, struct, zipfile
from xml.sax.saxutils import escape, quoteattr

from .orient import _hull

GAP = 5.0                        # mm between two parts
STEP = 1.2                       # from one plate to the next, in beds: OrcaSlicer's own (PartPlate.cpp, LOGICAL_PART_PLATE_GAP)
BED = (220, 220)                 # for a profile that doesn't say
WHEN = (1980, 1, 1, 0, 0, 0)     # no real time in it: the same part gives the same file
TYPES = ('<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
         '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
RELS = ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel-1" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')


def settings(receipts):
    """what the slicer should take over: the layer height the parts were checked with, and supports when the person chose the slicer's and
    something still hangs. OrcaSlicer turns supports on for every part in the file"""
    out = {"layer_height": f"{float(receipts[0]['profile']['layer_height']):g}"}
    if any((r.get("note") or {}).get("support") == "slicer" and any(f["rule"] == "air" for f in r["warns"]) for r in receipts): out["enable_support"] = "1"
    return out


def _stl(path):
    """(points, triangles) of a binary STL, each point once"""
    with open(path, "rb") as f: d = f.read()
    n = struct.unpack_from("<I", d, 80)[0] if len(d) >= 84 else 0
    if not n or len(d) != 84 + 50 * n: raise ValueError(f"{path} isn't a binary STL")
    ids, tris = {}, []
    for i in range(n): v = struct.unpack_from("<9f", d, 96 + 50 * i); tris.append([ids.setdefault(v[k:k + 3], len(ids)) for k in (0, 3, 6)])
    return list(ids), tris


def _places(sizes, bed):
    """the middle of each part: rows as wide as the bed, the deepest parts first, all of it in the middle of the bed"""
    rows = []
    for i in sorted(range(len(sizes)), key=lambda i: -sizes[i][1]):
        if not rows or sum(sizes[j][0] + GAP for j in rows[-1]) + sizes[i][0] > bed[0]: rows.append([])
        rows[-1].append(i)
    deep = [max(sizes[i][1] for i in r) for r in rows]; y = (bed[1] - sum(deep) - GAP * (len(rows) - 1)) / 2; at = {}
    for r, d in zip(rows, deep):
        x = (bed[0] - sum(sizes[i][0] for i in r) - GAP * (len(r) - 1)) / 2
        for i in r: at[i] = (x + sizes[i][0] / 2, y + d / 2); x += sizes[i][0] + GAP
        y += d + GAP
    return [at[i] for i in range(len(sizes))]


def _lie(pts, bed):
    """(cos, sin, low x, high x, low y, high y): how a part lies on the bed. Straight, unless it fits only turned: then the way that leaves the most room"""
    P = _hull((x, y) for x, y, _ in pts)
    def way(deg):
        c, s = (round(f(math.radians(deg)), 9) for f in (math.cos, math.sin)); X, Y = [c * x - s * y for x, y in P], [s * x + c * y for x, y in P]
        return c, s, min(X), max(X), min(Y), max(Y)
    fits = lambda w: _fits([_size(w)], bed); as_is = way(0)
    if fits(as_is): return as_is
    best = min(map(way, range(1, 180)), key=lambda w: max(a / b for a, b in zip(_size(w), bed))); return best if fits(best) else as_is


def _size(lie): return lie[3] - lie[2], lie[5] - lie[4]


def _fits(sizes, bed):
    """do they fit on one bed, where _places() puts them?"""
    return all(c - w / 2 >= -1e-3 and c + w / 2 <= b + 1e-3 for mid, size in zip(_places(sizes, bed), sizes) for c, w, b in zip(mid, size, bed))


def too_big(paths, bed):
    """which of these STLs don't fit on the bed, not even alone and turned"""
    bad = {p for p in set(paths) if not _fits([_size(_lie(_stl(p)[0], bed))], bed)}; return [i for i, p in enumerate(paths) if p in bad]


def _plates(sizes, bed):
    """[[which parts]], a list for each plate: the deepest parts first, each on the first plate that has room"""
    out = []
    for i in sorted(range(len(sizes)), key=lambda i: -sizes[i][1]):
        on = next((p for p in out if _fits([sizes[j] for j in p + [i]], bed)), None)
        if on is None: out.append([i])
        else: on.append(i)
    return out


def _corner(i, n, bed):
    """where OrcaSlicer puts the corner of plate i of n: a square of plates, the next row in front"""
    row, col = divmod(i, math.ceil(math.sqrt(n))); return col * STEP * int(bed[0]), -row * STEP * int(bed[1])      # it keeps whole millimetres


def write(path, title, parts, bed=None, settings=None):
    """parts: [(name, its STL, lying as printed)]. One that is there more than once is stored once. What doesn't fit on one bed goes on a next
    plate. Returns [[which parts]], a list for each plate"""
    once = {q: i for i, q in reversed(list(enumerate(parts)))}; first = [once[q] for q in parts]; bed = bed or BED; meta = {"Title": title}
    read = {p: _stl(p) for _, p in once}; lies = {p: _lie(pts, bed) for p, (pts, _) in read.items()}; meshes = [read[p] for _, p in parts]
    sizes = [_size(lies[p]) for _, p in parts]; plates = _plates(sizes, bed); at = {}
    for k, on in enumerate(plates):
        dx, dy = _corner(k, len(plates), bed); at.update((i, (x + dx, y + dy)) for i, (x, y) in zip(on, _places([sizes[i] for i in on], bed)))
    if settings:
        meta.update(orca_published="1", orca_published_keys=json.dumps(list(settings)), orca_published_material_keys="[]", orca_published_config="".join(f"{k} = {v}\n" for k, v in settings.items()))
    x = ['<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n']
    x += [f' <metadata name="{k}">{escape(v)}</metadata>\n' for k, v in meta.items()] + [" <resources>\n"]      # the entries come first: OrcaSlicer reads them before the shapes
    for i, ((name, _), (pts, tris)) in enumerate(zip(parts, meshes), 1):
        if first[i - 1] != i - 1: continue
        x += [f'  <object id="{i}" type="model" name={quoteattr(name)}><mesh><vertices>\n'] + [f'<vertex x="{a:.9g}" y="{b:.9g}" z="{c:.9g}"/>\n' for a, b, c in pts]
        x += ["</vertices><triangles>\n"] + [f'<triangle v1="{a}" v2="{b}" v3="{c}"/>\n' for a, b, c in tris] + ["</triangles></mesh></object>\n"]
    x.append(" </resources>\n <build>\n")
    for i, (_, p) in enumerate(parts):
        (cx, cy), (c, s, x0, x1, y0, y1) = at[i], lies[p]; z = min(q[2] for q in read[p][0])
        x.append(f'  <item objectid="{first[i] + 1}" transform="{c:.9g} {s:.9g} 0 {0 - s:.9g} {c:.9g} 0 0 0 1 {cx - (x0 + x1) / 2:.6f} {cy - (y0 + y1) / 2:.6f} {-z:.6f}"/>\n')
    x.append(" </build>\n</model>\n")
    files = [("[Content_Types].xml", TYPES), ("_rels/.rels", RELS), ("3D/3dmodel.model", "".join(x))]
    if len(plates) > 1:      # only how many there are: OrcaSlicer looks itself on which one each part lies
        files.append(("Metadata/model_settings.config", '<?xml version="1.0" encoding="UTF-8"?>\n<config>\n' + "".join(f'  <plate>\n    <metadata key="plater_id" value="{k}"/>\n  </plate>\n' for k in range(1, len(plates) + 1)) + "</config>\n"))
    with zipfile.ZipFile(path, "w") as z:
        for n, t in files:
            i = zipfile.ZipInfo(n, WHEN); i.compress_type = zipfile.ZIP_DEFLATED; z.writestr(i, t)
    return plates
