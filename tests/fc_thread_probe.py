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

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
import fc_shapes  # noqa: E402
import fc_threads  # noqa: E402


def guards(shapes):
    """The checks a good blank passes and a bad one does not, each made to
    fire on purpose: a blank that leaves the helix where it was, and a
    band stretched into the stud's collar, which the ring would cut away
    and the restore would not put back."""
    res = {}
    screw = shapes["screw"]
    keep = fc_threads.blank_thread
    fc_threads.blank_thread = lambda cur, t: cur
    try:
        _b, _n, problem = fc_threads.blank(screw)
    finally:
        fc_threads.blank_thread = keep
    res["helix_left"] = problem
    stud = shapes["stud"].Solids[0]
    ts = sorted(fc_threads.find_threads(stud), key=lambda t: t["z0"])
    # into the collar between the two threads, and not as far as the next
    t = dict(ts[0], z1=(ts[0]["z1"] + ts[1]["z0"]) / 2.0)
    try:
        fc_threads.blank_thread(stud, t)
        res["lost"] = None
    except ValueError as e:
        res["lost"] = str(e)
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
