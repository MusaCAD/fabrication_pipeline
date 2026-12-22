# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Build the small wired assembly samples/sample_swept_wires.py draws
(issue #96). Runs INSIDE FreeCAD:

    FABPIPE_ARGS='["<out_dir>"]' AppImage -c samples/make_wire_model.py

Writes into <out_dir>, every part a document of its own and the assembly
a real FreeCAD 1.x Assembly (App::Link instances under an
Assembly::AssemblyObject, which is what fc_tree walks):

  base       -- a terminal base, 42 x 24 x 10
  pillar     -- a round standoff on the base
  connector  -- a connector housing on the pillar
  wire_a     -- a hook-up wire of 1.35 diameter swept along a path with two
                ROUNDED bends, one of them out of every axis plane. Its
                second bend is a torus face whose v range starts part way
                round, which OCC cannot convert to a B-spline
                (Convert_TorusToBSplineSurface): the face issue #96 was
                filed for, at the sizes it was found at
  wire_b     -- a second wire with two bends in axis planes, which
                converts like any other solid
  harness.FCStd -- the four parts and both wires in place

Also writes wire_models.json: each document's path and, for the wires,
whether OCC refuses to convert them, so a test can tell the fixture
still reproduces the fault before it says the fault is handled.
"""

import json
import os
import sys

import FreeCAD
import Part

V = FreeCAD.Vector
WIRE_R = 0.675
BEND_R = 1.998


def corner(p0, p1, p2, r):
    """The rounded corner at p1 of the polyline p0-p1-p2: where the
    straight legs stop and the arc between them."""
    d1 = p1 - p0
    d1.normalize()
    d2 = p2 - p1
    d2.normalize()
    s, e = p1 - d1 * r, p1 + d2 * r
    mid = d1 - d2
    mid.normalize()
    return s, Part.Arc(s, s + d2 * r + mid * r, e).toShape(), e


def swept_wire(pts, r=WIRE_R, bend=BEND_R):
    """A round wire swept along the polyline `pts`, every corner rounded
    to `bend` — a pipe shell, as a routed hook-up wire is modelled."""
    edges, start = [], pts[0]
    for i in range(1, len(pts) - 1):
        s, arc, e = corner(pts[i - 1], pts[i], pts[i + 1], bend)
        edges += [Part.LineSegment(start, s).toShape(), arc]
        start = e
    edges.append(Part.LineSegment(start, pts[-1]).toShape())
    d = pts[1] - pts[0]
    d.normalize()
    ring = Part.Wire([Part.makeCircle(r, pts[0], d)])
    return Part.Wire(edges).makePipeShell([ring], True, False)


def refuses(shape):
    try:
        shape.transformGeometry(FreeCAD.Matrix())
        return False
    except Exception:  # noqa: BLE001 - OCC raises its own types
        return True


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
    shapes = {
        "base": Part.makeBox(42, 24, 10, V(-12, -12, 34)),
        "pillar": Part.makeCylinder(2.5, 8.4, V(-6.5, 3.0, 44)),
        "connector": Part.makeBox(14, 16, 7.6, V(-11, -9, 52.4)),
        # the wire issue #96 was found on, point for point
        "wire_a": swept_wire([V(19.0, 0.0, 44.0), V(19.0, 0.0, 46.3),
                              V(-3.1113, -3.1113, 46.3),
                              V(-3.1113, -3.1113, 52.4)]),
        "wire_b": swept_wire([V(24.0, -7.0, 44.0), V(24.0, -7.0, 48.5),
                              V(1.0, -7.0, 48.5), V(1.0, -7.0, 52.4)]),
    }
    made = {k: part(out_dir, k, s) for k, s in shapes.items()}
    doc = FreeCAD.newDocument("harness")
    path = os.path.join(out_dir, "harness.FCStd")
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
            "parts": {k: p for k, (p, _o) in made.items()},
            "refuses": {k: refuses(shapes[k]) for k in ("wire_a", "wire_b")}}
    with open(os.path.join(out_dir, "wire_models.json"), "w") as f:
        json.dump(meta, f, indent=1)
    print("MODELS_WRITTEN", path, flush=True)


main()
sys.stdout.flush()
os._exit(0)
