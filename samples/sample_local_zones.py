# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Zones inside a broken-out region — issue #81.

    python3 samples/sample_local_zones.py [outdir]   # default: samples/out

Draws RES-SAMPLE-LZONE, a lid under a cover, on A4 portrait at 1:1. The
front view carries a LOCAL (broken-out) section (issue #45) of radius 21
at its middle: the cover is broken away there and the face of the lid
under it is seen. On that face stand two ZONES (issue #66) — a contact
circle of radius 5 and a seal ring from radius 11.6 to 15 — which is
exactly where a zone is needed and exactly where one could not be
placed: stated on the front view it "reached into" the local section,
and stated on the local section it "reached into" the front view,
because the check took a region of the view for a view beside it.

A local section is drawn IN PLACE, inside its own freehand boundary, so
a zone that lies inside that boundary is the region's and a zone that
lies clear of it is the front view's; only one whose outline CROSSES the
boundary is refused. Here the circle is stated on the local section and
the ring on the front view — both inside the region — and a keep-out on
the front view clear of it.

The assembly is synthesised (as the local-section tests build it), so
the sheet goes through the real composer with no model and no FreeCAD.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import common                      # noqa: E402
import draw                        # noqa: E402
import layout_check                # noqa: E402

DRG_NO = "RES-SAMPLE-LZONE"
LID = (0.0, 0.0, 120.0, 60.0)          # the lid, as the front view draws it
COVER = (10.0, 6.0, 110.0, 54.0)       # the cover over it
CENTRE = [60.0, 30.0]
REGION_R = 21.0


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def rect_segs(r):
    x0, y0, x1, y1 = r
    return [seg((x0, y0), (x1, y0)), seg((x1, y0), (x1, y1)),
            seg((x1, y1), (x0, y1)), seg((x0, y1), (x0, y0))]


def box(r):
    x0, y0, x1, y1 = r
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def ring_segs(c, r, n=72):
    pts = [(c[0] + r * math.cos(2 * math.pi * i / n),
            c[1] + r * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]
    return [seg(a, b) for a, b in zip(pts, pts[1:])]


def front_job():
    """The cover over the lid: the cover's outline is all the view draws
    in the middle."""
    insts = [{"name": "LID", "center": [60.0, 30.0],
              "edges": rect_segs(LID)},
             {"name": "COVER", "center": [60.0, 30.0],
              "edges": rect_segs(COVER)}]
    return {"visible": rect_segs(LID) + rect_segs(COVER), "hidden": [],
            "instances": insts, "bounds": [[0.0, 0.0], [120.0, 60.0]]}


def local_job():
    """The same article with the cover cut away in front of the lid's
    face: the lid's terminal boss (a circle) is seen, and the cover's
    cut edge is hatched."""
    boss = ring_segs(CENTRE, 4.0)
    return {"visible": rect_segs(LID) + rect_segs(COVER) + boss,
            "hidden": [], "bounds": [[0.0, 0.0], [120.0, 60.0]],
            "instances": [{"name": "LID", "center": [60.0, 30.0],
                           "edges": rect_segs(LID) + boss},
                          {"name": "COVER", "center": [60.0, 30.0],
                           "edges": rect_segs(COVER)}],
            "hatch_groups": [
                {"outer": box(COVER), "holes": [box((14.0, 10.0, 106.0,
                                                     50.0))],
                 "instance": "COVER"}]}


def manifest(tmp: Path) -> dict:
    parts = [{"part_id": "01", "file": "/m/lid.FCStd",
              "description": "LID", "drg_no": "RES-SAMPLE-LZ-01",
              "material": "PA66-GF30", "qty": 1},
             {"part_id": "02", "file": "/m/cover.FCStd",
              "description": "COVER", "drg_no": "RES-SAMPLE-LZ-02",
              "material": "PC", "qty": 1}]
    nodes = [{"name": n, "path": n, "label": n, "kind": "part",
              "target_file": f, "children": []}
             for n, f in (("LID", "/m/lid.FCStd"),
                          ("COVER", "/m/cover.FCStd"))]
    usage = {"/m/lid.FCStd": {"qty": 1, "used_in": ["LID"]},
             "/m/cover.FCStd": {"qty": 1, "used_in": ["COVER"]}}
    apath = tmp / "analysis.json"
    common.write_json(apath, {
        "parts": [], "assembly": {
            "instances": nodes, "part_usage": usage, "joints": [],
            "issues": [], "file": "", "document": "",
            "workbench": "Assembly", "bbox_min": [0, 0, 0],
            "bbox_max": [120, 60, 20]}})
    asm = {"enabled": True, "drg_no": DRG_NO,
           "description": "LID UNDER COVER\nCONTACT AND SEAL ZONES",
           "scale": "1:1", "front_view": "+Y", "balloons": True,
           "front_extent_dims": False, "pictorial": False,
           "local_sections": [{"label": "L1", "center": CENTRE,
                               "radius": REGION_R, "depth_frac": 0.5,
                               "balloons": ["01"]}],
           "zones": [
               {"view": "local:L1", "shape": "circle", "center": [0, 0],
                "r": 5.0, "label": "CONTACT ZONE"},
               {"view": "front", "shape": "annulus", "center": CENTRE,
                "r": 11.6, "r2": 15.0, "label": "SEAL FACE"},
               {"view": "front", "shape": "rect", "a": [92.0, 12.0],
                "b": [106.0, 24.0], "label": "KEEP CLEAR"}]}
    return {"locked": True, "project": "PIPELINE SAMPLE",
            "drg_no_prefix": "RES-SAMPLE", "drawn_by": "Er. P. PRANAY",
            "rev": "00", "model_dir": str(tmp), "assembly_file": "",
            "parts": parts, "assembly_sheet": asm,
            "_analysis_path": str(apath)}


def build(outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    m = manifest(outdir)
    proj = {"assembly:front": front_job(), "assembly:local:L1": local_job()}
    ctx, _replaced, lay, meta = draw.build_assembly_sheet(m, proj)[0]
    musa = outdir / f"{DRG_NO}.musa"
    musa.write_text(ctx.render())
    return {"musa": musa, "ctx": ctx, "layout": lay, "report": meta}


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay, ctx = info["layout"], info["ctx"]
    print(f"{info['musa']}  ({len(ctx.entities)} records; "
          f"unresolved={lay['unresolved']})")
    zone = [f for f in lay.get("faults") or [] if f.startswith("zone-")]
    for line in zone:
        print(f"  fault: {line}")
    live, _w, _warn = draw.sheet_layout_check(ctx, info["musa"])
    for line in layout_check.report(live):
        print(f"  layout: {line}")
    if zone or lay["unresolved"]:
        common.die("the zones did not come out")
    print("zones: the contact circle on the local section, the seal ring "
          "and the keep-out on the front view — no placement fault")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        res = common.run_musa_plot(info["musa"], pdf, scale=(1, 1),
                                   window=ctx.window, paper=ctx.paper,
                                   orientation=ctx.orientation)
        print(f"{pdf}  {res['raw']}")


if __name__ == "__main__":
    main()
