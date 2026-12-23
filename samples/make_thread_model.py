# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Build the screwed-plate assembly samples/sample_thread_blanks.py draws
(issue #104). Runs INSIDE FreeCAD:

    FABPIPE_ARGS='["<out_dir>"]' AppImage -c samples/make_thread_model.py

Every fastener carries its REAL thread, as a fastener library or a
supplier's model does — here a PartDesign SubtractiveHelix, which is how
a thread is modelled in FreeCAD —
which is what made an assembly's projection run for minutes. Writes into
<out_dir>, every part a document of its own and the assembly a real
FreeCAD 1.x Assembly (App::Link instances under an
Assembly::AssemblyObject, which is what fc_tree walks):

  plate    -- 50 x 12 x 6, two clearance holes %%c3.4 along Z at x = +-12
  screw    -- M3 x 16 socket head cap screw: head %%c5.5 x 3 with a hex
              socket, shank %%c3 with a 0.3 x 45 deg chamfer at its tip
              and an ISO 60 deg thread, pitch 0.5, over its last 9 mm
  nut      -- M3 hex nut 5.5 A/F x 2.4, an internal thread through it and
              a 90 deg countersink at each face
  spring   -- a coil spring %%c6 of %%c0.8 wire, 5 turns, on a seat disc:
              a helix about an axis that is NOT a thread (its faces look
              every way), which a blank must leave alone; not in the
              assembly
  plain_screw, plain_nut, plain_stud -- each one's blank, made directly:
              what a blank of that part must come to
  stud     -- %%c3 x 20 with a %%c5 collar in the middle and a thread
              either side of it: two threads
  drilled_screw -- the screw with a %%c0.8 cross hole through its thread,
              which its blank keeps (issue #106)
  dcut     -- a panel connector's body, M10 x 1 (issue #106): %%c10 x 14 on
              a %%c16 flange, a double-D — one flat under the thread's
              root, one inside its band — and a round relief groove the
              thread runs out into at the flange, and a sealing groove
              with a round floor inside the thread's band at z = 10,
              which parts the thread in two
  slotted_nut -- a slotted round nut for it, M10 x 1, %%c16 x 5, a slot
              2.5 wide and 2 deep across one face and through the thread
  plain_dcut, plain_slotted_nut, plain_drilled_screw -- their blanks,
              made directly
  screwed_plate.FCStd -- the plate, two screws through it and a nut on
              each, the screws' axes at x = +-12, y = 6
  panel      -- 36 x 36 x 3, a double-D hole for the connector
  panel_connector.FCStd -- the connector through the panel, its flange
              on the front face and the slotted nut on the back
              (issue #106)

Also writes thread_models.json with each document's path.
"""

import json
import math
import os
import sys

import FreeCAD
import Part

V = FreeCAD.Vector
Z = V(0, 0, 1)

D, P = 3.0, 0.5                     # M3 coarse
R_MAJ = D / 2
H = 0.8660254 * P
R_MIN_EXT = R_MAJ - 0.6134 * P      # external thread, ISO 68-1 d3
R_MIN_INT = R_MAJ - 1.0825 * P / 2  # internal thread, D1
HEAD_D, HEAD_H, SHANK_L, THREAD_L = 5.5, 3.0, 16.0, 9.0
TIP_CHAMFER = 0.3
NUT_AF, NUT_H = 5.5, 2.4


def threaded(doc, name, blank, cuts):
    """A PartDesign Body on `blank` with a SubtractiveHelix per cut, as a
    real thread is modelled in FreeCAD. Each cut is (root, open, z0,
    height): a 60 deg V profile in the XZ plane with its point at radius
    `root`, opening to radius `open`, swept up the Z axis from z0."""
    base = doc.addObject("Part::Feature", name + "_blank")
    base.Shape = blank
    base.Visibility = False
    body = doc.addObject("PartDesign::Body", name.upper())
    body.BaseFeature = base
    xz = [o for o in body.Origin.OriginFeatures if o.Role == "XZ_Plane"][0]
    for k, cut in enumerate(cuts):
        root, opening, z0, height = cut[:4]
        pitch = cut[4] if len(cut) > 4 else P
        sk = body.newObject("Sketcher::SketchObject", f"Profile{k}")
        sk.AttachmentSupport = (xz, [""])
        sk.MapMode = "FlatFace"
        half = abs(opening - root) * math.tan(math.radians(30))
        pts = [V(root, z0, 0), V(opening, z0 - half, 0),
               V(opening, z0 + half, 0)]
        for i in range(3):
            sk.addGeometry(Part.LineSegment(pts[i], pts[(i + 1) % 3]))
        doc.recompute()
        helix = body.newObject("PartDesign::SubtractiveHelix", f"Thread{k}")
        helix.Profile = sk
        helix.ReferenceAxis = (sk, ["V_Axis"])
        helix.Mode = "pitch-height-angle"
        helix.Pitch = pitch
        helix.Height = height
        doc.recompute()
    return body


def screw_blank():
    """Head on top (z 0..HEAD_H), shank down the -Z axis to -SHANK_L,
    with its hex socket and the chamfer at its tip."""
    head = Part.makeCylinder(HEAD_D / 2, HEAD_H, V(0, 0, 0), Z)
    hexagon = Part.makePolygon(
        [V(1.25 / math.cos(math.pi / 6) * math.cos(k * math.pi / 3),
           1.25 / math.cos(math.pi / 6) * math.sin(k * math.pi / 3),
           HEAD_H - 1.5) for k in range(7)])
    socket = Part.Face(hexagon).extrude(V(0, 0, 1.6))
    head = head.cut(socket)
    tip = -SHANK_L
    shank = Part.makeCylinder(R_MAJ, SHANK_L - TIP_CHAMFER,
                              V(0, 0, tip + TIP_CHAMFER), Z)
    cone = Part.makeCone(R_MAJ - TIP_CHAMFER, R_MAJ, TIP_CHAMFER,
                         V(0, 0, tip), Z)
    return head.fuse([shank, cone]).removeSplitter()


SCREW_THREAD = [(R_MIN_EXT, R_MAJ + 0.25, -SHANK_L - P, THREAD_L + P)]


def nut_blank():
    r_corner = NUT_AF / 2 / math.cos(math.pi / 6)
    hexagon = Part.makePolygon(
        [V(r_corner * math.cos(k * math.pi / 3),
           r_corner * math.sin(k * math.pi / 3), 0) for k in range(7)])
    body = Part.Face(hexagon).extrude(V(0, 0, NUT_H))
    body = body.cut(Part.makeCylinder(R_MIN_INT, NUT_H, V(0, 0, 0), Z))
    sink = R_MAJ * 1.1 - R_MIN_INT
    for z0, z1, r0, r1 in ((0.0, sink, R_MAJ * 1.1, R_MIN_INT),
                           (NUT_H - sink, NUT_H, R_MIN_INT, R_MAJ * 1.1)):
        body = body.cut(Part.makeCone(r0, r1, z1 - z0, V(0, 0, z0), Z))
    return body


# tapped as a tap cuts it: the point of the V at the MAJOR diameter, its
# mouth in the bore
NUT_THREAD = [(R_MAJ, R_MIN_INT - 0.2, -P, NUT_H + 2 * P)]


def stud_blank():
    """%%c3 x 20 with a %%c5 collar 2 long in the middle."""
    rod = Part.makeCylinder(R_MAJ, 20, V(0, 0, 0), Z)
    return rod.fuse(Part.makeCylinder(2.5, 2, V(0, 0, 9), Z)).removeSplitter()


# a thread each side of the collar, each stopping short of it
STUD_THREADS = [(R_MIN_EXT, R_MAJ + 0.25, -P, 7 + P),
                (R_MIN_EXT, R_MAJ + 0.25, 13, 7 + P)]


# a panel connector's threaded body, M10 x 1 (issue #106)
DC_R, DC_P, DC_L = 5.0, 1.0, 14.0
DC_FLATS = (4.3, -4.6)           # x of each flat: under the root, in the band


def dcut_blank():
    flange = Part.makeCylinder(8.0, 3.0, V(0, 0, -3.0), Z)
    body = Part.makeCylinder(DC_R, DC_L - 0.5, V(0, 0, 0), Z)
    tip = Part.makeCone(DC_R, DC_R - 0.5, 0.5, V(0, 0, DC_L - 0.5), Z)
    shape = flange.fuse([body, tip]).removeSplitter()
    # the relief groove: a round section the thread runs out into
    shape = shape.cut(Part.makeTorus(4.6, 0.45, V(0, 0, 0.8), Z))
    # a sealing groove with a round floor, inside the thread's band
    shape = shape.cut(Part.makeTorus(DC_R, 0.4, V(0, 0, 10.0), Z))
    for x in DC_FLATS:
        box = Part.makeBox(5.0, 20.0, DC_L, V(x if x > 0 else x - 5.0,
                                               -10.0, 0.0))
        shape = shape.cut(box)
    return shape.removeSplitter()


DCUT_THREAD = [(DC_R - 0.6134 * DC_P, DC_R + 0.25, 0.8,
                DC_L - 0.8 + DC_P, DC_P)]

# a slotted round nut for it, M10 x 1
SN_R, SN_P, SN_H = DC_R, DC_P, 5.0
SN_MIN = SN_R - 1.0825 * SN_P / 2


def slotted_nut_blank():
    body = Part.makeCylinder(8.0, SN_H, V(0, 0, 0), Z)
    body = body.cut(Part.makeCylinder(SN_MIN, SN_H, V(0, 0, 0), Z))
    sink = SN_R * 1.1 - SN_MIN
    for z0, z1, r0, r1 in ((0.0, sink, SN_R * 1.1, SN_MIN),
                           (SN_H - sink, SN_H, SN_MIN, SN_R * 1.1)):
        body = body.cut(Part.makeCone(r0, r1, z1 - z0, V(0, 0, z0), Z))
    slot = Part.makeBox(20.0, 2.5, 2.0, V(-10.0, -1.25, SN_H - 2.0))
    return body.cut(slot).removeSplitter()


SLOTTED_NUT_THREAD = [(SN_R, SN_MIN - 0.2, -SN_P, SN_H + 2 * SN_P, SN_P)]


def panel_shape():
    """36 x 36 x 3, a double-D hole the connector's body passes."""
    plate = Part.makeBox(36.0, 36.0, 3.0, V(-18.0, -18.0, 0.0))
    hole = Part.makeCylinder(DC_R + 0.2, 3.0, V(0, 0, 0), Z)
    keep = Part.makeBox(DC_FLATS[0] + 0.15 - (DC_FLATS[1] - 0.15), 20.0,
                        3.0, V(DC_FLATS[1] - 0.15, -10.0, 0.0))
    return plate.cut(hole.common(keep)).removeSplitter()


def spring_shape():
    """A coil on a seat disc: the disc's rim gives the coil an axis, so
    what must keep it from being read as a thread is that its faces look
    every way."""
    helix = Part.makeHelix(2.0, 10.0, 3.0)
    circle = Part.Wire(Part.makeCircle(0.4, V(3.0, 0, 0), V(0, 1, 0)))
    coil = Part.Wire(helix).makePipeShell([circle], True, True)
    seat = Part.makeCylinder(4.0, 1.0, V(0, 0, -1.2), Z)
    return coil.fuse(seat.fuse(Part.makeCylinder(3.0, 0.4, V(0, 0, -0.3),
                                                 Z))).removeSplitter()


def part(out_dir, name, shape=None, cuts=None):
    """A document of its own: a plain Part::Feature, or with `cuts` a
    PartDesign Body whose helices cut real threads into `shape`."""
    doc = FreeCAD.newDocument(name)
    if cuts:
        obj = threaded(doc, name, shape, cuts)
    else:
        obj = doc.addObject("Part::Feature", name.upper())
        obj.Shape = shape
    doc.recompute()
    path = os.path.join(out_dir, name + ".FCStd")
    doc.saveAs(path)
    return path, obj


def main():
    out_dir = json.loads(os.environ["FABPIPE_ARGS"])[0]
    os.makedirs(out_dir, exist_ok=True)
    holes = [Part.makeCylinder(1.7, 6, V(x, 6, 0), Z) for x in (-12, 12)]
    plate = Part.makeBox(50, 12, 6, V(-25, 0, 0))
    for h in holes:
        plate = plate.cut(h)
    drilled = screw_blank().cut(Part.makeCylinder(
        0.4, 8, V(-4, 0, -13), V(1, 0, 0)))
    made = {"plate": part(out_dir, "plate", plate),
            "screw": part(out_dir, "screw", screw_blank(), SCREW_THREAD),
            "nut": part(out_dir, "nut", nut_blank(), NUT_THREAD),
            "spring": part(out_dir, "spring", spring_shape()),
            "plain_screw": part(out_dir, "plain_screw", screw_blank()),
            "plain_nut": part(out_dir, "plain_nut", nut_blank()),
            "stud": part(out_dir, "stud", stud_blank(), STUD_THREADS),
            "plain_stud": part(out_dir, "plain_stud", stud_blank()),
            "drilled_screw": part(out_dir, "drilled_screw", drilled,
                                  SCREW_THREAD),
            "plain_drilled_screw": part(out_dir, "plain_drilled_screw",
                                        drilled),
            "dcut": part(out_dir, "dcut", dcut_blank(), DCUT_THREAD),
            "plain_dcut": part(out_dir, "plain_dcut", dcut_blank()),
            "slotted_nut": part(out_dir, "slotted_nut", slotted_nut_blank(),
                                SLOTTED_NUT_THREAD),
            "plain_slotted_nut": part(out_dir, "plain_slotted_nut",
                                      slotted_nut_blank())}
    made["panel"] = part(out_dir, "panel", panel_shape())
    doc = FreeCAD.newDocument("screwed_plate")
    path = os.path.join(out_dir, "screwed_plate.FCStd")
    doc.saveAs(path)                 # an XLink needs a file of its own
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    place = [("PLATE", "plate", V(0, 0, 0))]
    for k, x in ((1, -12), (2, 12)):
        # head on the plate's top face, nut under its bottom face
        place.append((f"SCREW{k}", "screw", V(x, 6, 6)))
        place.append((f"NUT{k}", "nut", V(x, 6, -2.4)))
    for name, stem, at in place:
        link = doc.addObject("App::Link", name)
        link.LinkedObject = made[stem][1]
        link.Label = name
        link.Placement = FreeCAD.Placement(at, FreeCAD.Rotation())
        asm.addObject(link)
    doc.recompute()
    doc.save()
    # the connector through the panel: its flange on the front face, the
    # slotted nut on the back, slot outwards
    pdoc = FreeCAD.newDocument("panel_connector")
    ppath = os.path.join(out_dir, "panel_connector.FCStd")
    pdoc.saveAs(ppath)
    pasm = pdoc.addObject("Assembly::AssemblyObject", "Assembly")
    for name, stem, at in (("PANEL", "panel", V(0, 0, 0)),
                           ("BODY", "dcut", V(0, 0, 0)),
                           ("NUT", "slotted_nut", V(0, 0, 3.0))):
        link = pdoc.addObject("App::Link", name)
        link.LinkedObject = made[stem][1]
        link.Label = name
        link.Placement = FreeCAD.Placement(at, FreeCAD.Rotation())
        pasm.addObject(link)
    pdoc.recompute()
    pdoc.save()
    meta = {"assembly": path, "panel_assembly": ppath,
            "parts": {k: p for k, (p, _o) in made.items()}}
    with open(os.path.join(out_dir, "thread_models.json"), "w") as f:
        json.dump(meta, f, indent=1)
    print("MODELS_WRITTEN", path, flush=True)


main()
sys.stdout.flush()
os._exit(0)
