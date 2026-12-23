# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""What fc_threads makes of each part samples/make_thread_model.py built.
Runs INSIDE FreeCAD (tests/test_thread_blank.py):

    FABPIPE_ARGS='["<thread_models.json>", "<out.json>"]' AppImage -c ...

Writes, per part: the threads found (kind, radii, span), what the blank
is (faces, their surface types, volume), the reason a thread was not
blanked, and whether the shape came back as the very object it went in.
"""

import json
import os
import sys

import FreeCAD
import Part

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
import fc_shapes  # noqa: E402
import fc_threads  # noqa: E402


def guards(shapes):
    """The checks a good blank passes and a bad one does not, each made to
    fire on purpose: a blank that leaves the helix where it was, a band
    stretched into the stud's collar, which the ring would cut away and
    the restore would not put back, and a blank that adds material
    outside the band."""
    res = {}
    screw = shapes["screw"]
    keep = fc_threads.blank_thread, fc_threads.blank_kept
    fc_threads.blank_thread = lambda cur, t: cur
    fc_threads.blank_kept = lambda cur, t: cur
    kept = []
    try:
        _b, _n, problem = fc_threads.blank(screw, kept)
    finally:
        fc_threads.blank_thread, fc_threads.blank_kept = keep
    res["helix_left"] = problem
    res["helix_left_kept"] = len(kept)
    stud = shapes["stud"].Solids[0]
    ts = sorted(fc_threads.find_threads(stud), key=lambda t: t["z0"])
    # into the collar between the two threads, and not as far as the next
    t = dict(ts[0], z1=(ts[0]["z1"] + ts[1]["z0"]) / 2.0)
    try:
        fc_threads.blank_thread(stud, t)
        res["lost"] = None
    except ValueError as e:
        res["lost"] = str(e)
    # a blank that keeps the rest and fills a nut's countersinks, which
    # lie in the ring it cuts out but outside the thread's band: the
    # volume grows, the solid is valid and the helix gone, and only the
    # points it is checked at can say the part has changed
    nut = shapes["slotted_nut"].Solids[0]
    tubes = [Part.makeCylinder(5.6, 0.5, FreeCAD.Vector(0, 0, z0)).cut(
        Part.makeCylinder(5.06, 0.5, FreeCAD.Vector(0, 0, z0)))
        for z0 in (0.0, 4.5)]
    try:
        fc_threads._checked(nut, fc_threads.find_threads(nut),
                            lambda cur, t: fc_threads.blank_kept(cur, t)
                            .fuse(tubes), True)
        res["added"] = None
    except ValueError as e:
        res["added"] = str(e)
    return res


def main():
    meta_path, out_path = json.loads(os.environ["FABPIPE_ARGS"])
    with open(meta_path) as f:
        meta = json.load(f)
    out, shapes = {}, {}
    for name, path in meta["parts"].items():
        doc = FreeCAD.openDocument(path)
        tip, _flat = fc_shapes.tips(doc)
        shape = shapes[name] = tip.Shape
        found = []
        for sol in shape.Solids:
            for t in fc_threads.find_threads(sol):
                found.append({"kind": t["kind"], "r_lo": t["r_lo"],
                              "r_hi": t["r_hi"], "z0": t["z0"],
                              "z1": t["z1"], "faces": len(t["faces"])})
        blank, notes, problem = fc_threads.blank(shape)
        out[name] = {
            "threads": found, "notes": notes, "problem": problem,
            "same": blank is shape, "faces": len(shape.Faces),
            "volume": shape.Volume, "blank_faces": len(blank.Faces),
            "blank_volume": blank.Volume, "blank_valid": blank.isValid(),
            "blank_types": sorted({f.Surface.TypeId for f in blank.Faces}),
        }
    out["_guards"] = guards(shapes)
    with open(out_path, "w") as f:
        json.dump(out, f, indent=1)
    print("PROBE_WRITTEN", out_path, flush=True)


main()
sys.stdout.flush()
os._exit(0)
