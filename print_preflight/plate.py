"""One 3MF from several projects, on as many plates as they need, for Make a Plate: which parts are ready, and the files. Plain python3; no FreeCAD, no window.

A part counts as ready when its last export (<project>-print/) passed, and still belongs to the project, the answers in About Your Part and the
printer settings of now. The plate goes to <assembly>-plate/: the 3MF, the receipt of every part on it, and <assembly>.plate.json, which says what
is on it, from which version of each project. The panel reads that file to offer the same plate again.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import collections, glob, hashlib, json, os, shutil

from . import noteform as nf
from .chain import receipt as rc, threemf

State = collections.namedtuple("State", "ready export why receipt stl")      # export: a new export may put it right


class NotReady(Exception): """the plate can't be made, in words for a person"""


def _sha(path):
    with open(path, "rb") as f: return hashlib.sha256(f.read()).hexdigest()


def _json(path):
    """what the file holds, or None"""
    try: return rc.load(path)
    except (OSError, ValueError): return None


def _stem(path): return os.path.splitext(os.path.basename(path))[0]
def _beside(stl): return stl[:-len(".stl")] + ".receipt.json"
def export_folder(project): return os.path.splitext(project)[0] + "-print"
def folder(assembly): return os.path.splitext(assembly)[0] + "-plate"


def _receipt(project, part):
    """(the part's receipt, its path), or (None, "")"""
    for p in sorted(glob.glob(os.path.join(glob.escape(export_folder(project)), "*.receipt.json"))):
        r = _json(p)
        if isinstance(r, dict) and r.get("part") == part and r.get("project") == os.path.basename(project): return r, p
    return None, ""


def state(project, part, profile):
    """can this part go on a plate?"""
    no = lambda why, export=True, r=None: State(False, export, why, r, "")
    if not os.path.isfile(project): return no(f"{os.path.basename(project)} isn't there any more.", False)
    r, path = _receipt(project, part)
    if not r: return no("Not exported yet.")
    if r.get("project_sha256") != _sha(project): return no("The project changed since its last export.", r=r)
    if r.get("note") != _json(nf.note_path(project, part, os.path.basename(path) == _stem(project) + ".receipt.json")): return no("The answers in About Your Part changed since its last export.", r=r)
    if r.get("profile") != json.loads(json.dumps(rc.used(profile))): return no("It was exported with other printer settings.", r=r)
    if r.get("result") != "OK": n = len(r.get("fails", [])); return no(f"{n} finding{' needs' if n == 1 else 's need'} a fix. Open the project and click Print Check.", False, r)
    stl = path[:-len(".receipt.json")] + ".stl"
    if not os.path.isfile(stl) or _sha(stl) != r.get("stl_sha256"): return no("Its STL isn't the one from its last export.", r=r)
    return State(True, False, "", r, stl)


def count(shown):
    """{part: how many}, from [(view, part, how many)]. An assembly often shows itself twice, put together and taken apart: the fullest view counts"""
    each = collections.defaultdict(collections.Counter)
    for view, part, n in shown: each[part][view] += n
    return {part: max(c.values()) for part, c in each.items()}


def saved(assembly):
    """{(project, part): how many} of the last plate"""
    d = os.path.dirname(os.path.abspath(assembly)); r = _json(os.path.join(folder(assembly), _stem(assembly) + ".plate.json"))
    try: return {(os.path.normpath(os.path.join(d, p["project"])), str(p["part"])): max(1, int(p["count"])) for p in r["parts"]}
    except (TypeError, KeyError, ValueError): return {}


def current(assembly, profile):
    """is the last plate still what these projects would give? Then it can go to the slicer as it is"""
    out = folder(assembly); r = _json(os.path.join(out, _stem(assembly) + ".plate.json")); path = os.path.join(out, _stem(assembly) + ".3mf"); rows = saved(assembly)
    if not rows or not os.path.isfile(path) or r.get("plate_sha256") != _sha(path) or r.get("project_sha256") != _sha(assembly): return False
    for (p, n), was in zip(rows, r["parts"]):
        s = state(p, n, profile)
        if not s.ready or _sha(_beside(s.stl)) != was.get("receipt_sha256"): return False
    return True


def _from(d, path):
    """the project as the list names it: from the assembly's folder, so the two can move together"""
    try: return os.path.relpath(path, d).replace(os.sep, "/")
    except ValueError: return os.path.abspath(path)          # another drive


def write(assembly, rows, profile):
    """rows: [(project, part, how many)]. (the 3MF's path, [[(part, how many)]], a list for each plate in it). Everything is checked first, so an
    older plate stays when this one can't be made"""
    if not rows: raise NotReady("Tick at least one part.")
    d = os.path.dirname(os.path.abspath(assembly)); got = [(p, n, k, state(p, n, profile)) for p, n, k in rows]
    bad = [f"{n} ({os.path.basename(p)}): {s.why}" for p, n, _, s in got if not s.ready]
    if bad: raise NotReady("\n".join(bad))
    bed = profile.get("bed_mm") or threemf.BED; every = [(n, s.stl) for _, n, k, s in got for _ in range(k)]
    big = list(dict.fromkeys(every[i][0] for i in threemf.too_big([p for _, p in every], bed)))
    if big: raise NotReady("\n".join(f"{n} is too big for your bed ({bed[0]:g} x {bed[1]:g} mm), even when it is turned. Take it off." for n in big))
    out = folder(assembly); stem = _stem(assembly); tmp = out + ".new"; shutil.rmtree(tmp, ignore_errors=True); os.makedirs(tmp)
    try:
        path = os.path.join(tmp, stem + ".3mf"); plates = threemf.write(path, stem, every, bed, threemf.settings([s.receipt for *_, s in got])); names = set()
        for _, _, _, s in got:
            src = _beside(s.stl); base = os.path.basename(src)[:-len(".receipt.json")]; name = base; i = 2
            while name in names: name = f"{base}-{i}"; i += 1
            names.add(name); shutil.copyfile(src, os.path.join(tmp, name + ".receipt.json"))
        with open(os.path.join(tmp, stem + ".plate.json"), "w", encoding="utf-8") as f:
            json.dump(dict(version=1, project=os.path.basename(assembly), project_sha256=_sha(assembly), plate_sha256=_sha(path),
                           parts=[dict(project=_from(d, p), project_sha256=s.receipt["project_sha256"], part=n, count=k, receipt_sha256=_sha(_beside(s.stl))) for p, n, k, s in got]), f, indent=1); f.write("\n")
        os.makedirs(out, exist_ok=True); new = set(os.listdir(tmp))
        for n in os.listdir(out):                             # only what an earlier plate left: other files in there are the person's own
            if n not in new and n.endswith(".receipt.json"): os.remove(os.path.join(out, n))
        for n in sorted(new, key=lambda n: n.endswith(".plate.json")): os.replace(os.path.join(tmp, n), os.path.join(out, n))
    finally: shutil.rmtree(tmp, ignore_errors=True)
    return os.path.join(out, stem + ".3mf"), [list(collections.Counter(every[i][0] for i in sorted(on)).items()) for on in plates]
