"""A 3MF of the exported parts, for the slicer. Plain python3, no FreeCAD.

It holds the shapes, side by side on the bed, and at most a few settings in the way OrcaSlicer publishes them (its File > Publish 3MF, since
2.5.0): OrcaSlicer keeps the printer, the filament and the presets that are chosen in it, and changes only those few. A slicer that doesn't
know these entries should load the shapes alone. The file must not name a slicer: OrcaSlicer would take it for an old project of its own.
"""
import json, struct, zipfile
from xml.sax.saxutils import escape, quoteattr

GAP = 5.0                        # mm between two parts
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


def _sizes(paths):
    """[(x, y)] of each STL"""
    of = {p: _stl(p)[0] for p in set(paths)}; return [tuple(max(q[a] for q in of[p]) - min(q[a] for q in of[p]) for a in (0, 1)) for p in paths]


def fits(paths, bed):
    """do these STLs fit on the bed, where write() puts them?"""
    s = _sizes(paths); at = _places(s, bed)
    return all(c - w / 2 >= -1e-3 and c + w / 2 <= b + 1e-3 for mid, size in zip(at, s) for c, w, b in zip(mid, size, bed))


def write(path, title, parts, bed=None, settings=None):
    """parts: [(name, its STL, lying as printed)]. One that is there more than once is stored once"""
    once = {q: i for i, q in reversed(list(enumerate(parts)))}; first = [once[q] for q in parts]
    read = {p: _stl(p) for _, p in once}; meshes = [read[p] for _, p in parts]; low = [[min(p[a] for p in pts) for a in range(3)] for pts, _ in meshes]; high = [[max(p[a] for p in pts) for a in range(3)] for pts, _ in meshes]
    at = _places([(h[0] - l[0], h[1] - l[1]) for l, h in zip(low, high)], bed or BED); meta = {"Title": title}
    if settings:
        meta.update(orca_published="1", orca_published_keys=json.dumps(list(settings)), orca_published_material_keys="[]", orca_published_config="".join(f"{k} = {v}\n" for k, v in settings.items()))
    x = ['<?xml version="1.0" encoding="UTF-8"?>\n<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n']
    x += [f' <metadata name="{k}">{escape(v)}</metadata>\n' for k, v in meta.items()] + [" <resources>\n"]      # the entries come first: OrcaSlicer reads them before the shapes
    for i, ((name, _), (pts, tris)) in enumerate(zip(parts, meshes), 1):
        if first[i - 1] != i - 1: continue
        x += [f'  <object id="{i}" type="model" name={quoteattr(name)}><mesh><vertices>\n'] + [f'<vertex x="{a:.9g}" y="{b:.9g}" z="{c:.9g}"/>\n' for a, b, c in pts]
        x += ["</vertices><triangles>\n"] + [f'<triangle v1="{a}" v2="{b}" v3="{c}"/>\n' for a, b, c in tris] + ["</triangles></mesh></object>\n"]
    x.append(" </resources>\n <build>\n")
    for i, ((cx, cy), l, h) in enumerate(zip(at, low, high), 1): x.append(f'  <item objectid="{first[i - 1] + 1}" transform="1 0 0 0 1 0 0 0 1 {cx - (l[0] + h[0]) / 2:.6f} {cy - (l[1] + h[1]) / 2:.6f} {-l[2]:.6f}"/>\n')
    x.append(" </build>\n</model>\n")
    with zipfile.ZipFile(path, "w") as z:
        for n, t in (("[Content_Types].xml", TYPES), ("_rels/.rels", RELS), ("3D/3dmodel.model", "".join(x))):
            i = zipfile.ZipInfo(n, WHEN); i.compress_type = zipfile.ZIP_DEFLATED; z.writestr(i, t)
