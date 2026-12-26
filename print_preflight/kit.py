"""Which printed parts an assembly holds, and how many of each. FreeCAD without its window is enough.

An assembly links to its parts (App::Link), and each part is a body in a project of its own. Shapes that were copied into the assembly say
nothing about where they came from, so they aren't found: Add Project is for those.
"""
# SPDX-License-Identifier: GPL-3.0-or-later
import os

import FreeCAD as App

from . import plate, where


def _members(o):
    if o.isDerivedFrom("App::LinkGroup"): return o.ElementList
    return o.Group if o.hasExtension("App::GroupExtension") or o.isDerivedFrom("App::DocumentObjectGroup") else []


def parts(doc):
    """({(project file, part): how many}, [the label of every link whose part isn't found])"""
    ch = where.chain(); shown, lost, known = [], [], {}
    linked = any(o.isDerivedFrom("App::Link") for o in doc.Objects)

    def own(d):
        """the parts a document prints. In an assembly only the bodies: a loose solid in it stands for something you buy, or the thing it fits"""
        if d.Name not in known: known[d.Name] = {o.Name: o.Label for o, _ in ch.parts(d) if not (d is doc and linked and not o.isDerivedFrom("PartDesign::Body"))}
        return known[d.Name]

    def visit(o, view, n, seen):
        if (o.Document.Name, o.Name) in seen: return
        seen = seen | {(o.Document.Name, o.Name)}
        if o.isDerivedFrom("App::Link"):
            t = o.LinkedObject
            if t is None: lost.append(o.Label)
            else: visit(t, view, n * max(1, o.ElementCount), seen)
            return
        body = o.getParentGeoFeatureGroup() if o.isDerivedFrom("PartDesign::Feature") else None; o = body or o
        if o.Name in own(o.Document): shown.append((view, (os.path.normpath(o.Document.FileName), own(o.Document)[o.Name]), n)); return
        if not o.isDerivedFrom("PartDesign::Body"):
            for m in _members(o): visit(m, view, n, seen)

    inside = {m.Name for o in doc.Objects for m in _members(o)}
    for o in doc.Objects:
        if o.Name not in inside: visit(o, o.Name if _members(o) and o.Name not in own(doc) else "", 1, frozenset())
    return plate.count(shown), lost


def labels(path):
    """the parts of a project, which may be open already"""
    real = os.path.realpath(path); d = next((d for d in App.listDocuments().values() if d.FileName and os.path.realpath(d.FileName) == real), None); now = App.ActiveDocument
    if d: return [o.Label for o, _ in where.chain().parts(d)]
    d = App.openDocument(path, True)
    try: return [o.Label for o, _ in where.chain().parts(d)]
    finally:
        App.closeDocument(d.Name)
        if now: App.setActiveDocument(now.Name)
