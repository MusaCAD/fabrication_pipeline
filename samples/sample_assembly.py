# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample ASSEMBLY sheet carrying callouts and feature dimensions —
issue #64.

    python3 samples/sample_assembly.py [outdir]    # default: samples/out

Draws RES-SAMPLE-ASM, a flanged cover assembly: a plan view and a full
section below it, three part numbers with their balloons and parts table,
and — what this sample is for — FOUR text callouts and FOUR stated
feature dimensions, one of them a pitch-circle diameter.

A balloon names a PART: a number in a circle, read against the table. A
callout names a FEATURE and carries words; a location dim sizes one.
Neither could be stated on an assembly sheet before, which dimensioned
only its overall width and height.

The assembly is synthesised here rather than projected from a .FCStd —
the sheet goes through the real composer (draw.build_assembly_sheet), so
the sample and the pipeline cannot drift apart, but it needs no model and
no FreeCAD. Run it after changing the layout engine and look at the PDF.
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
import musa_writer as mw           # noqa: E402
import verify                      # noqa: E402
import widen_template              # noqa: E402

DRG_NO = "RES-SAMPLE-ASM"

# --- the article ------------------------------------------------------
# A flanged cover: a flange 120 outside, 40 bore, 12 thick, and a cover
# 120 outside, 8 thick, held by six M8 bolts on a 96 pitch circle.
OD, BORE, FLANGE_T, COVER_T = 120.0, 40.0, 12.0, 8.0
PCD, HOLE_D, HEAD_D, NBOLT = 96.0, 9.0, 13.0, 6
BOLTS = [(PCD / 2.0 * math.cos(i * 2 * math.pi / NBOLT),
          PCD / 2.0 * math.sin(i * 2 * math.pi / NBOLT))
         for i in range(NBOLT)]

FLANGE = "/samples/flange.FCStd"
COVER = "/samples/cover.FCStd"
BOLT = "/samples/bolt.FCStd"


def circle(cx, cy, r, n=72):
    pts = [(cx + r * math.cos(i * 2 * math.pi / n),
            cy + r * math.sin(i * 2 * math.pi / n)) for i in range(n)]
    return {"t": "poly", "pts": [list(p) for p in pts + [pts[0]]]}


def rect(x0, y0, x1, y1):
    return {"t": "poly", "pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1],
                                 [x0, y0]]}


def loop(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _inst(name, label, edges, bbox):
    return {"name": name, "label": label, "edges": edges, "bbox": list(bbox),
            "center": [(bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0]}


def plan_view() -> dict:
    """Looking down the axis: the flange, the cover inside it and the six
    bolt heads on their pitch circle."""
    flange = [circle(0, 0, OD / 2), circle(0, 0, BORE / 2)]
    flange += [circle(x, y, HOLE_D / 2) for x, y in BOLTS]
    cover = [circle(0, 0, OD / 2 - 5.0)]
    heads = [circle(x, y, HEAD_D / 2) for x, y in BOLTS]
    inst = [_inst("FLANGE", "FLANGE", flange,
                  (-OD / 2, -OD / 2, OD / 2, OD / 2)),
            _inst("COVER", "COVER", cover,
                  (-OD / 2 + 5, -OD / 2 + 5, OD / 2 - 5, OD / 2 - 5))]
    for i, ((x, y), e) in enumerate(zip(BOLTS, heads), start=1):
        inst.append(_inst(f"BOLT{i}", "HEX BOLT M8 x 30", [e],
                          (x - HEAD_D / 2, y - HEAD_D / 2,
                           x + HEAD_D / 2, y + HEAD_D / 2)))
    return {"bounds": [[-OD / 2, -OD / 2], [OD / 2, OD / 2]],
            "visible": flange + cover + heads, "hidden": [], "instances": inst}


def section_view() -> dict:
    """SECTION A-A, cut on the axis: the flange hatched, the cover hatched
    the other way, and the bolts left whole (ISO 128-50)."""
    h = COVER_T + FLANGE_T
    # the flange: y -h .. -COVER_T, bored through the middle
    fl = [rect(-OD / 2, -h, -BORE / 2, -COVER_T),
          rect(BORE / 2, -h, OD / 2, -COVER_T)]
    cv = [rect(-OD / 2, -COVER_T, OD / 2, 0.0)]
    bolts = [rect(x - 4.0, -h, x + 4.0, 0.0) for x, y in BOLTS
             if abs(y) < 1e-6]
    bolts += [rect(x - 4.0, -h, x + 4.0, COVER_T / 2) for x, y in BOLTS
              if abs(y) < 1e-6]
    inst = [_inst("FLANGE", "FLANGE", fl, (-OD / 2, -h, OD / 2, -COVER_T)),
            _inst("COVER", "COVER", cv, (-OD / 2, -COVER_T, OD / 2, 0.0))]
    for i, (x, y) in enumerate(BOLTS, start=1):
        if abs(y) < 1e-6:
            inst.append(_inst(f"BOLT{i}", "HEX BOLT M8 x 30", [],
                              (x - 4.0, -h, x + 4.0, COVER_T / 2)))
    return {"bounds": [[-OD / 2, -h], [OD / 2, COVER_T / 2]],
            "visible": fl + cv + bolts, "hidden": [],
            "hatch_groups": [
                {"outer": loop(-OD / 2, -h, -BORE / 2, -COVER_T),
                 "holes": [], "instance": "FLANGE", "label": "FLANGE"},
                {"outer": loop(BORE / 2, -h, OD / 2, -COVER_T),
                 "holes": [], "instance": "FLANGE", "label": "FLANGE"},
                {"outer": loop(-OD / 2, -COVER_T, OD / 2, 0.0),
                 "holes": [], "instance": "COVER", "label": "COVER"}],
            "instances": inst}


# --- what the sheet states --------------------------------------------

CALLOUTS = [
    {"view": "front", "at": [0.0, OD / 2], "text": "ALIGN MARK"},
    {"view": "front", "at": [-BORE / 2, 0.0], "text": "KEEP CLEAR"},
    {"view": "section", "at": [-OD / 2, -COVER_T], "text": "GASKET FACE"},
    {"view": "section", "at": [PCD / 2, 0.0], "text": "TIGHTEN TO 25 Nm"},
]

LOCATION_DIMS = [
    # the pitch circle, said as a pitch circle: the value is still the
    # distance between the def points, the post says what it measures
    {"view": "front", "orient": "h", "a": [-PCD / 2, 0.0],
     "b": [PCD / 2, 0.0], "side": "bottom", "post": "%%c<> PCD"},
    # on the DETAIL, authored in the PLAN's own true millimetres and
    # read true there through the detail's own DIMLFAC
    {"view": "detail:B", "orient": "v", "a": [PCD / 2, -HOLE_D / 2],
     "b": [PCD / 2, HOLE_D / 2], "side": "right", "post": "%%c<>"},
    {"view": "section", "orient": "v", "a": [-OD / 2, -COVER_T - FLANGE_T],
     "b": [-OD / 2, 0.0], "side": "left"},
    {"view": "section", "orient": "v", "a": [OD / 2, -COVER_T - FLANGE_T],
     "b": [OD / 2, -COVER_T], "side": "right"},
]

PARTS = [
    {"part_id": "01", "file": FLANGE, "description": "FLANGE",
     "drg_no": "RES-SAMPLE-ASM-01", "material": "MILD STEEL", "qty": 1,
     "scale": "1:1", "front_view": "+Z", "sheet": False},
    {"part_id": "02", "file": COVER, "description": "COVER",
     "drg_no": "RES-SAMPLE-ASM-02", "material": "MILD STEEL", "qty": 1,
     "scale": "1:1", "front_view": "+Z", "sheet": False},
    {"part_id": "03", "file": BOLT, "description": "HEX BOLT M8 x 30",
     "drg_no": "IS 1364-1", "material": "A4-70", "qty": NBOLT,
     "scale": "1:1", "front_view": "+Z", "sheet": False,
     "size": "M8 x 30", "weight": "20 g"},
]

ASSEMBLY = {
    "enabled": True,
    "drg_no": DRG_NO,
    "description": "FLANGED COVER\nASSEMBLY",
    "scale": "1:1",
    "paper": "A2L",
    "front_view": "+Z",
    "pictorial": False,
    "section": {"enabled": True, "projection": "below", "offset_frac": 0.5,
                "label": "A", "not_sectioned": ["03"]},
    "extent_dims": {"view": "section", "which": ["w"],
                    "width_side": "bottom"},
    "detail_views": [{"label": "B", "scale": "2:1", "of": "front",
                      "center": [PCD / 2, 0.0], "radius": 11.0}],
    "parts_table": {"total": True},
    "callouts": CALLOUTS,
    "location_dims": LOCATION_DIMS,
    "fab_notes": ["TIGHTEN THE BOLTS EVENLY, CROSSWISE."],
}


def analysis() -> dict:
    """Just enough analysis for the table, the balloons and the weights."""
    def body(vol):
        return [{"label": "Body", "object": "Body",
                 "type": "PartDesign::Body", "solids": 1, "faces": 10,
                 "volume_mm3": round(vol, 3), "area_mm2": 0.0,
                 "bbox_min": [-OD / 2, -OD / 2, 0.0],
                 "bbox_max": [OD / 2, OD / 2, FLANGE_T],
                 "bbox_size": [OD, OD, FLANGE_T], "material": None}]

    def node(name, target):
        return {"name": name, "label": name, "path": name, "kind": "part",
                "target_file": target, "children": [],
                "position": [0.0, 0.0, 0.0],
                "bbox_min": [-OD / 2, -OD / 2, 0.0],
                "bbox_max": [OD / 2, OD / 2, FLANGE_T + COVER_T]}

    ring = math.pi / 4.0 * (OD ** 2 - BORE ** 2)
    return {
        "model_dir": "/samples", "freecad_version": "1.1.1",
        "assembly": {
            "file": "/samples/cover_assembly.FCStd",
            "document": "cover_assembly", "workbench": "Assembly",
            "instances": [node("FLANGE", FLANGE), node("COVER", COVER)]
            + [node(f"BOLT{i}", BOLT) for i in range(1, NBOLT + 1)],
            "joints": [], "issues": [],
            "bbox_min": [-OD / 2, -OD / 2, 0.0],
            "bbox_max": [OD / 2, OD / 2, FLANGE_T + COVER_T],
            "part_usage": {
                FLANGE: {"qty": 1, "used_in": ["FLANGE"]},
                COVER: {"qty": 1, "used_in": ["COVER"]},
                BOLT: {"qty": NBOLT,
                       "used_in": [f"BOLT{i}" for i in range(1, NBOLT + 1)]}},
            "sub_assembly_files": []},
        "parts": [
            {"file": FLANGE, "document": "flange", "sketches": [],
             "issues": [], "bodies": body(ring * FLANGE_T)},
            {"file": COVER, "document": "cover", "sketches": [],
             "issues": [], "bodies": body(math.pi / 4 * OD ** 2 * COVER_T)},
            {"file": BOLT, "document": "bolt", "sketches": [],
             "issues": [], "bodies": body(math.pi / 4 * 64 * 30)}],
        "visibility": []}


def manifest(analysis_path: Path, template: Path) -> dict:
    return {
        "locked": True,
        "project": "PIPELINE SAMPLE",
        "drg_no_prefix": "RES-SAMPLE",
        "drawn_by": "Er. P. PRANAY",
        "rev": "00",
        "model_dir": "/samples",
        "assembly_file": "/samples/cover_assembly.FCStd",
        "parts": PARTS,
        "assembly_sheet": ASSEMBLY,
        "templates": {"A2L": str(template)},
        "_analysis_path": str(analysis_path),
    }


def build(outdir: Path) -> dict:
    """Write the sample sheet. Returns the sheet's metadata."""
    outdir.mkdir(parents=True, exist_ok=True)
    apath = outdir / "sample_assembly_analysis.json"
    common.write_json(apath, analysis())
    tpl = outdir / "template_a2l.musa"
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A2", "landscape")
    m = manifest(apath, tpl)
    proj = {"assembly:front": plan_view(), "assembly:section": section_view()}
    built = draw.build_assembly_sheet(m, proj)
    ctx, replaced, lay, meta = built[0]
    musa = outdir / f"{DRG_NO}.musa"
    musa.write_text(ctx.render())
    return {"musa": musa, "window": ctx.window, "paper": ctx.paper,
            "orientation": ctx.orientation, "sheet_area": ctx.sheet_area,
            "blocks": list(ctx.blocks), "furniture": list(ctx.furniture),
            "cells": list(getattr(ctx, "_table_cells", [])),
            "table_band": getattr(ctx, "_table_band", None),
            "labels": list(getattr(ctx, "_own_labels", [])),
            "manifest": m, "layout": lay, "replaced": replaced,
            "report": meta, "sheets": len(built)}


def check(info: dict) -> tuple[list, list]:
    """Both of the sheet's own checks, as /draw runs them."""
    text = info["musa"].read_text()
    tpl_texts = [r.content.replace("\\n", "\n")
                 for r in mw.parse_template() if r.kind == "MTEXT"]
    dims = common.dump_dims(info["musa"]) if common.MUSA_PLOT.exists() else []
    cells = ((info["report"].get("parts_table") or {}).get("cells"))
    values = verify.check_assembly(info["manifest"], ASSEMBLY, text, dims,
                                   None, tpl_texts, rows=cells)
    found = layout_check.check_sheet(
        text, info["sheet_area"], 1.0, table_band=info["table_band"],
        blocks=info["blocks"], furniture=info["furniture"],
        cells=info["cells"], labels=info["labels"])
    return values, layout_check.faults(found)


def plot(info: dict, pdf: Path) -> dict:
    """Plot the sample with the real harness — the call /export makes."""
    return common.run_musa_plot(info["musa"], pdf, scale=(1, 1),
                                window=info["window"], paper=info["paper"],
                                orientation=info["orientation"])


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay = info["layout"]
    print(f"{info['musa']}  {info['paper']} {info['orientation']}  "
          f"({len(CALLOUTS)} callouts, {len(LOCATION_DIMS)} feature dims; "
          f"nudges={lay['nudges']}, unresolved={lay['unresolved']})")
    if lay["unresolved"]:
        common.die(f"sample layout unresolved: {lay['unresolved']}")
    for line in lay.get("faults") or []:
        print(f"  placement: {line}")
    values, faults = check(info)
    for line in verify.report(values):
        print(f"  value: {line}")
    for line in layout_check.report(faults):
        print(f"  layout: {line}")
    if values or faults:
        common.die("the sample assembly does not pass its own checks")
    print("values: every stated callout and dimension prints;  "
          "layout: no faults")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        print(f"{pdf}  {plot(info, pdf)['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
