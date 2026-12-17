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
colour, see through one of them, and — for the issues that build on
this one — move or cut one without the rest. A model that is a part
document, not an assembly, is one instance: its tip solid. Read-only:
no document is saved.
"""

import json
import os
import sys

import FreeCAD
import MeshPart

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fc_shapes  # noqa: E402  (needs the path above)
import fc_tree  # noqa: E402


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


def main():
    jobs = json.loads(os.environ["FABPIPE_ARGS"])
    for job in jobs:
        os.makedirs(job["out_dir"], exist_ok=True)
        index = []
        n = 0
        for model in job["models"]:
            off = FreeCAD.Vector(*model.get("offset", [0, 0, 0]))
            for path, label, pfile, shape in instances(model):
                sh = shape.copy()
                sh.translate(off)
                n += 1
                stl = os.path.join(job["out_dir"], f"{job['key']}_{n}.stl")
                mesh = MeshPart.meshFromShape(Shape=sh, LinearDeflection=0.1,
                                              AngularDeflection=0.3)
                mesh.write(stl)
                bb = sh.BoundBox
                index.append({"stl": stl, "path": path, "label": label,
                              "file": pfile, "model": model["id"],
                              "bbox": [bb.XMin, bb.YMin, bb.ZMin,
                                       bb.XMax, bb.YMax, bb.ZMax]})
        with open(os.path.join(job["out_dir"], job["key"] + ".json"),
                  "w") as f:
            json.dump({"instances": index}, f, indent=1)
        p("SCENE_OK", job["key"], len(index))


if "FABPIPE_ARGS" in os.environ:
    main()
    sys.stdout.flush()
    os._exit(0)
