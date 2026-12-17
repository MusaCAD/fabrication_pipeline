# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""FreeCAD-side export of a RENDER SHEET's scenes (issue #83). Runs
INSIDE FreeCAD:

    FABPIPE_ARGS='[{"key": "...", "out_dir": "...",
                    "models": [{"id": "A", "document": "/abs/x.FCStd",
                                "offset": [0, 0, 0]}]}, ...]'

For every scene, every PART INSTANCE of every model is meshed to an STL
of its own — in top-assembly coordinates (fc_tree, so a part of a
sub-assembly lands where the assembly puts it) and moved by its model's
offset — and the scene's index is written beside them:

    <out_dir>/<key>.json = {"instances": [{"stl", "path", "label",
                            "file", "model", "bbox"}]}

One mesh per instance is what lets the render colour each part its own
colour, see through one of them, and move one without the rest
(issue #84). A CUTAWAY (issue #85) cuts every instance but the ones the
scene keeps whole, and meshes each one's cut faces apart from the rest,
listed in the index as `cut_face` entries of the same instance. A model that is a part
document, not an assembly, is one instance: its tip solid. Read-only:
no document is saved.
"""

import json
import os
import sys

import FreeCAD
import MeshPart
import Part

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fc_shapes  # noqa: E402  (needs the path above)
import fc_tree  # noqa: E402
import render  # noqa: E402  (pure: the matcher the render reads too)


def p(*a):
    print(*a, flush=True)


def is_assembly_doc(doc):
    return any(getattr(o, "TypeId", "") == "Assembly::AssemblyObject"
               for o in doc.Objects)


def instances(model):
    """[(path, label, file, shape)] for every part instance of a model,
    in top-assembly coordinates."""
    path = model["document"]
    doc = FreeCAD.openDocument(path)
    out = []
    if is_assembly_doc(doc):
        for node in fc_tree.leaves(fc_tree.walk(doc)):
            sh = node.get("_shape")
            if node.get("broken") or sh is None or sh.isNull():
                continue
            out.append((node["path"], node["label"],
                        node.get("target_file") or "", sh))
    else:
        tip, _flat = fc_shapes.tips(doc)
        if tip is None:
            raise ValueError("no solid in " + path)
        out.append((tip.Name, tip.Label, path, tip.Shape))
    return out


def removal(planes, size):
    """The solid a CUTAWAY takes away (issue #85): the side each plane's
    normal points to, and with two planes only where both sides meet —
    a quarter. Each side is a box `size` big standing on its plane."""
    out = None
    for pl in planes:
        n = FreeCAD.Vector(*pl["normal"])
        n.normalize()
        box = Part.makeBox(2 * size, 2 * size, size,
                           FreeCAD.Vector(-size, -size, 0))
        box.Placement = FreeCAD.Placement(
            FreeCAD.Vector(*pl["point"]),
            FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), n))
        out = box if out is None else out.common(box)
    return out


def on_a_plane(face, planes, tol):
    """Whether a face lies on one of the cut planes — a CUT face."""
    surf = face.Surface
    if not isinstance(surf, Part.Plane):
        return False
    try:
        fn = face.normalAt(0, 0)
    except Exception:            # noqa: BLE001 — a face with no normal
        return False
    c = face.CenterOfMass
    for pl in planes:
        n = FreeCAD.Vector(*pl["normal"])
        n.normalize()
        if abs(fn.dot(n)) < 0.999:
            continue
        if abs((c - FreeCAD.Vector(*pl["point"])).dot(n)) <= tol:
            return True
    return False


def mesh_to(shape, stl):
    mesh = MeshPart.meshFromShape(Shape=shape, LinearDeflection=0.1,
                                  AngularDeflection=0.3)
    mesh.write(stl)


def main():
    jobs = json.loads(os.environ["FABPIPE_ARGS"])
    for job in jobs:
        os.makedirs(job["out_dir"], exist_ok=True)
        index = []
        n = 0
        placed = []
        for model in job["models"]:
            off = FreeCAD.Vector(*model.get("offset", [0, 0, 0]))
            for path, label, pfile, shape in instances(model):
                sh = shape.copy()
                sh.translate(off)
                placed.append(({"path": path, "label": label,
                                "file": pfile, "model": model["id"]}, sh))
        cut = job.get("cut")
        take = None
        if cut and placed:
            bb = placed[0][1].BoundBox
            for _i, sh in placed[1:]:
                bb.add(sh.BoundBox)
            size = max(bb.DiagonalLength, 1.0) * 4.0
            take = removal(cut["planes"], size)
            tol = max(bb.DiagonalLength, 1.0) * 1e-5
        sc = {"cut": cut} if cut else {}
        for inst, sh in placed:
            n += 1
            stl = os.path.join(job["out_dir"], f"{job['key']}_{n}.stl")
            entry = dict(inst)
            cutf = []
            if take is not None and not render.kept_whole(sc, inst):
                sh = sh.cut(take)
                faces = sh.Faces
                cutf = [f for f in faces if on_a_plane(f, cut["planes"], tol)]
                rest = [f for f in faces
                        if not on_a_plane(f, cut["planes"], tol)]
                if cutf:
                    # the cut faces are meshed APART from the rest, so
                    # they take the cut's own colour with no face of the
                    # same solid fighting them for the same pixels
                    mesh_to(Part.makeCompound(rest), stl)
                    cstl = os.path.join(job["out_dir"],
                                        f"{job['key']}_{n}_cut.stl")
                    mesh_to(Part.makeCompound(cutf), cstl)
                entry["cut"] = True
            if not cutf:
                if sh.isNull() or not sh.Faces:
                    continue                  # taken away entirely
                mesh_to(sh, stl)
            bb = sh.BoundBox
            entry.update({"stl": stl, "bbox": [bb.XMin, bb.YMin, bb.ZMin,
                                               bb.XMax, bb.YMax, bb.ZMax]})
            index.append(entry)
            if cutf:
                cb = Part.makeCompound(cutf).BoundBox
                index.append(dict(inst, stl=cstl, cut_face=True,
                                  bbox=[cb.XMin, cb.YMin, cb.ZMin,
                                        cb.XMax, cb.YMax, cb.ZMax]))
        with open(os.path.join(job["out_dir"], job["key"] + ".json"),
                  "w") as f:
            json.dump({"instances": index}, f, indent=1)
        p("SCENE_OK", job["key"], len(index))


if "FABPIPE_ARGS" in os.environ:
    main()
    sys.stdout.flush()
    os._exit(0)
