# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Build the small assemblies the render-sheet samples show (issues #83
to #86). Runs INSIDE FreeCAD:

    FABPIPE_ARGS='["<out_dir>"]' AppImage -c samples/make_render_model.py

Writes into <out_dir>, every part a document of its own and every
assembly a real FreeCAD 1.x Assembly (App::Link instances under an
Assembly::AssemblyObject, which is what fc_tree walks):

  base, post, guard, sleeve, pin, cap, spacer   -- the parts
  unit.FCStd     -- a base plate, a post standing on it and a GUARD over
                    both: the guard is what a render shows see-through
  stack.FCStd    -- base, spacer and cap stacked along Z: what an
                    exploded view pulls apart
  turned.FCStd   -- a sleeve with a pin through its bore: what a cutaway
                    opens, leaving the pin whole
"""

import json
import os

import FreeCAD
import Part

V = FreeCAD.Vector


def part(out_dir, name, shape):
    doc = FreeCAD.newDocument(name)
    obj = doc.addObject("Part::Feature", name.upper())
    obj.Shape = shape
    doc.recompute()
    path = os.path.join(out_dir, name + ".FCStd")
    doc.saveAs(path)
    return path, obj


def assembly(out_dir, name, members):
    doc = FreeCAD.newDocument(name)
    path = os.path.join(out_dir, name + ".FCStd")
    doc.saveAs(path)                 # an XLink needs a file of its own
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    for label, (_p, obj), pos in members:
        link = doc.addObject("App::Link", label)
        link.LinkedObject = obj
        link.Label = label
        link.Placement = FreeCAD.Placement(V(*pos), FreeCAD.Rotation())
        asm.addObject(link)
    doc.recompute()
    doc.save()
    return path


def main():
    out_dir = json.loads(os.environ["FABPIPE_ARGS"])[0]
    os.makedirs(out_dir, exist_ok=True)
    base = part(out_dir, "base", Part.makeBox(80, 60, 10))
    post = part(out_dir, "post", Part.makeCylinder(10, 40, V(0, 0, 0)))
    outer = Part.makeBox(90, 70, 60)
    inner = Part.makeBox(86, 66, 58, V(2, 2, 0))
    guard = part(out_dir, "guard", outer.cut(inner))
    spacer = part(out_dir, "spacer", Part.makeCylinder(25, 12)
                  .cut(Part.makeCylinder(8, 12)))
    cap = part(out_dir, "cap", Part.makeCylinder(30, 8)
               .fuse(Part.makeCylinder(12, 14, V(0, 0, 8))))
    sleeve = part(out_dir, "sleeve", Part.makeCylinder(25, 60)
                  .cut(Part.makeCylinder(10, 60))
                  .fuse(Part.makeCylinder(35, 8).cut(
                      Part.makeCylinder(10, 8))))
    pin = part(out_dir, "pin", Part.makeCylinder(10, 80, V(0, 0, -10)))
    written = {
        "unit": assembly(out_dir, "unit", [
            ("BASE", base, (0, 0, 0)), ("POST", post, (40, 30, 10)),
            ("GUARD", guard, (-5, -5, 10))]),
        "stack": assembly(out_dir, "stack", [
            ("BASE", base, (-40, -30, 0)), ("SPACER", spacer, (0, 0, 10)),
            ("CAP", cap, (0, 0, 22))]),
        "turned": assembly(out_dir, "turned", [
            ("SLEEVE", sleeve, (0, 0, 0)), ("PIN", pin, (0, 0, 0))]),
    }
    with open(os.path.join(out_dir, "render_models.json"), "w") as f:
        json.dump(written, f, indent=1)
    print("MODELS_WRITTEN", out_dir, flush=True)


main()
