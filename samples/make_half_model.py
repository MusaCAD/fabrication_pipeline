# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Build the turned part samples/sample_half_section.py draws. Runs INSIDE
FreeCAD:

    FABPIPE_ARGS='["<out_dir>"]' AppImage -c samples/make_half_model.py

Writes <out_dir>/half_bush.FCStd — a flanged bush, axisymmetric about Z:
a 70 flange 10 thick, a 40 boss 20 above it, a 20 bore through, a 28
counterbore 8 deep in the top, and four 7 holes on a 56 pitch circle.

A HALF SECTION (issue #65) is only honest on a symmetric article, so the
sample's part is one, and it is a REAL model: the half cut is made by
fc_project inside FreeCAD, not synthesised on the sheet.
"""

import json
import math
import os
import sys

import FreeCAD
import Part

OD, BOSS_D, BORE, CBORE_D = 70.0, 40.0, 20.0, 28.0
FLANGE_T, BOSS_T, CBORE_T = 10.0, 20.0, 8.0
PCD, HOLE_D = 56.0, 7.0


def main():
    out_dir = json.loads(os.environ["FABPIPE_ARGS"])[0]
    os.makedirs(out_dir, exist_ok=True)
    doc = FreeCAD.newDocument("half_bush")
    shape = Part.makeCylinder(OD / 2.0, FLANGE_T).fuse(
        Part.makeCylinder(BOSS_D / 2.0, FLANGE_T + BOSS_T))
    shape = shape.cut(Part.makeCylinder(BORE / 2.0, FLANGE_T + BOSS_T + 10.0,
                                        FreeCAD.Vector(0, 0, -5)))
    shape = shape.cut(Part.makeCylinder(
        CBORE_D / 2.0, CBORE_T + 1.0,
        FreeCAD.Vector(0, 0, FLANGE_T + BOSS_T - CBORE_T)))
    for i in range(4):
        a = i * math.pi / 2.0 + math.pi / 4.0
        shape = shape.cut(Part.makeCylinder(
            HOLE_D / 2.0, FLANGE_T + 10.0,
            FreeCAD.Vector(PCD / 2.0 * math.cos(a),
                           PCD / 2.0 * math.sin(a), -5.0)))
    obj = doc.addObject("Part::Feature", "Bush")
    obj.Shape = shape.removeSplitter()
    doc.recompute()
    path = os.path.join(out_dir, "half_bush.FCStd")
    doc.saveAs(path)
    bb = obj.Shape.BoundBox
    with open(os.path.join(out_dir, "half_bush.json"), "w") as f:
        json.dump({"file": path, "volume_mm3": obj.Shape.Volume,
                   "bbox_min": [bb.XMin, bb.YMin, bb.ZMin],
                   "bbox_max": [bb.XMax, bb.YMax, bb.ZMax]}, f)
    print("MODEL_WRITTEN", path, flush=True)


main()
sys.stdout.flush()
os._exit(0)
