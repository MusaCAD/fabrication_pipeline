# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Build the small pressed-sleeve assembly samples/sample_thin_collar.py
draws (issue #98). Runs INSIDE FreeCAD:

    FABPIPE_ARGS='["<out_dir>"]' AppImage -c samples/make_collar_model.py

Writes into <out_dir>, every part a document of its own and the assembly
a real FreeCAD 1.x Assembly (App::Link instances under an
Assembly::AssemblyObject, which is what fc_tree walks):

  housing  -- a block 40 x 10 x 30 with a 2.2 bore along Y through it
  sleeve   -- a tube OD 2.2, bore 1.67, PRESSED into that bore: its wall
              is 0.265 thick, so cut across its axis it is a ring 0.27
              wide whose outside edge is the housing's bore and whose
              inside edge runs 0.005 off the shaft's
  shaft    -- a 1.66 shaft through the sleeve, proud of the housing on
              both faces
  sleeve_asm.FCStd -- the three in place, every axis on X = Z = 0

Also writes collar_models.json with each document's path.
"""

import json
import os
import sys

import FreeCAD
import Part

V = FreeCAD.Vector
Y = V(0, 1, 0)
SLEEVE_OD, SLEEVE_ID, SHAFT_D = 2.2, 1.67, 1.66


def part(out_dir, name, shape):
    doc = FreeCAD.newDocument(name)
    obj = doc.addObject("Part::Feature", name.upper())
    obj.Shape = shape
    doc.recompute()
    path = os.path.join(out_dir, name + ".FCStd")
    doc.saveAs(path)
    return path, obj


def main():
    out_dir = json.loads(os.environ["FABPIPE_ARGS"])[0]
    os.makedirs(out_dir, exist_ok=True)
    bore = Part.makeCylinder(SLEEVE_OD / 2, 10, V(0, 0, 0), Y)
    shapes = {
        "housing": Part.makeBox(40, 10, 30, V(-20, 0, -15)).cut(bore),
        "sleeve": Part.makeCylinder(SLEEVE_OD / 2, 10, V(0, 0, 0), Y).cut(
            Part.makeCylinder(SLEEVE_ID / 2, 10, V(0, 0, 0), Y)),
        "shaft": Part.makeCylinder(SHAFT_D / 2, 16, V(0, -3, 0), Y),
    }
    made = {k: part(out_dir, k, s) for k, s in shapes.items()}
    doc = FreeCAD.newDocument("sleeve_asm")
    path = os.path.join(out_dir, "sleeve_asm.FCStd")
    doc.saveAs(path)                 # an XLink needs a file of its own
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    for name, (_p, obj) in made.items():
        link = doc.addObject("App::Link", name.upper())
        link.LinkedObject = obj
        link.Label = name.upper()
        asm.addObject(link)
    doc.recompute()
    doc.save()
    meta = {"assembly": path,
            "parts": {k: p for k, (p, _o) in made.items()}}
    with open(os.path.join(out_dir, "collar_models.json"), "w") as f:
        json.dump(meta, f, indent=1)
    print("MODELS_WRITTEN", path, flush=True)


main()
sys.stdout.flush()
os._exit(0)
