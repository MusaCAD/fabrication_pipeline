# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A datum and a flatness frame on a face that is not continuous (#102).

    python3 samples/sample_padded_plate.py [outdir]   # default: samples/out

Draws RES-SAMPLE-PADS, a round plate standing on three small pads. The
plate's lowest face is the three pad faces together, so in SECTION A-A it
is drawn as two short lines with nothing between them, and nothing
beyond them out to the plate's rim. Datum A and a flatness frame both
name that face (`bottom_face`). The datum's triangle has to stand on a
pad and the frame's arrow has to end on one. Put anywhere else along
the view's lower edge, they would stand in line with the faces but on
no material.

The part is synthesised, as in sample_sheet.py: the sheet goes through
the real composer (draw.build_part_sheet), and the finished sheet is read
back by the layout check, which reports a mark that touches no material
as `gdt-mark-off-feature`.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import common                      # noqa: E402
import draw                        # noqa: E402

DRG_NO = "RES-SAMPLE-PADS"

# A plate 80 across and 6 thick, bored 20, on three pads 10 across and
# 2 high, equally spaced on a 60 PCD with one at 12 o'clock.
D, T, BORE = 80.0, 6.0, 20.0
PCD, PAD_D, PAD_H = 60.0, 10.0, 2.0
PAD_ANGLES = (90.0, 210.0, 330.0)


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def pads():
    return [(PCD / 2.0 * math.cos(math.radians(a)),
             PCD / 2.0 * math.sin(math.radians(a))) for a in PAD_ANGLES]


def front_view() -> dict:
    """The plan from above: the rim and the bore, the pads hidden under."""
    vis = [{"t": "circle", "c": [0.0, 0.0], "r": D / 2.0},
           {"t": "circle", "c": [0.0, 0.0], "r": BORE / 2.0}]
    hid = [{"t": "circle", "c": list(p), "r": PAD_D / 2.0} for p in pads()]
    return {"visible": vis, "hidden": hid,
            "bounds": [[-D / 2.0, -D / 2.0], [D / 2.0, D / 2.0]]}


def section_view() -> dict:
    """SECTION A-A, cut across the middle and looking at the two lower
    pads: the plate hatched either side of the bore, the pads seen
    beyond the plane."""
    vis, groups = [], []
    for x0, x1 in ((-D / 2.0, -BORE / 2.0), (BORE / 2.0, D / 2.0)):
        loop = [(x0, 0.0), (x1, 0.0), (x1, T), (x0, T)]
        vis += [seg(a, b) for a, b in zip(loop, loop[1:] + loop[:1])]
        groups.append({"outer": [list(p) for p in loop], "holes": []})
    for x, y in pads():
        if y > 0:
            continue                    # in front of the plane: cut away
        a, b = x - PAD_D / 2.0, x + PAD_D / 2.0
        vis += [seg((a, 0.0), (a, -PAD_H)), seg((a, -PAD_H), (b, -PAD_H)),
                seg((b, -PAD_H), (b, 0.0))]
    return {"visible": vis, "hidden": [], "hatch_groups": groups,
            "bounds": [[-D / 2.0, -PAD_H], [D / 2.0, T]]}


def manifest(analysis_path: Path) -> dict:
    part = {
        "part_id": "01",
        "file": "/samples/padded_plate.FCStd",
        "description": "PLATE ON THREE PADS - SAMPLE",
        "drg_no": DRG_NO,
        "material": "MILD STEEL",
        "qty": 1,
        "front_view": "+Z",
        "scale": "1:1",
        "section": {"enabled": True, "projection": "below",
                    "offset_frac": 0.5, "label": "A"},
        "front_extent_dims": False,
        "callouts": [
            {"view": "front", "circle_r": BORE / 2.0, "text": "%%c20 THRU",
             "suppress_dia_dim": True},
            {"view": "front", "circle_r": D / 2.0, "text": "%%c80",
             "suppress_dia_dim": True},
        ],
        "center_circles": [{"view": "front", "dia": PCD}],
        "location_dims": [
            {"view": "section", "orient": "v", "side": "left",
             "a": [-D / 2.0, 0.0], "b": [-D / 2.0, T]},
        ],
        "gdt": {
            "datums": [{"label": "A", "view": "section",
                        "target": "bottom_face"}],
            "frames": [{"symbol": "flatness", "view": "section",
                        "target": "bottom_face", "tol": "0.05"}],
        },
        "fab_notes": [
            "3 PADS %%c10 X 2 HIGH, EQUI-SPACED ON %%c60 PCD.",
            "DATUM A IS THE PLANE OF THE THREE PAD FACES.",
            "DEBURR ALL EDGES, 0.3 MAX.",
        ],
    }
    return {
        "locked": True, "project": "PIPELINE SAMPLE",
        "drg_no_prefix": "RES-SAMPLE", "drawn_by": "Er. P. PRANAY",
        "rev": "00", "model_dir": "/samples", "assembly_file": "",
        "parts": [part], "assembly_sheet": {"enabled": False},
        "_analysis_path": str(analysis_path),
    }


def analysis() -> dict:
    vol = math.pi / 4.0 * (D ** 2 - BORE ** 2) * T \
        + 3 * math.pi / 4.0 * PAD_D ** 2 * PAD_H
    return {"model_dir": "/samples", "freecad_version": "1.1.1",
            "assembly": {"file": "", "document": "", "workbench": "none",
                         "instances": [], "joints": [], "issues": [],
                         "bbox_min": None, "bbox_max": None},
            "parts": [{"file": "/samples/padded_plate.FCStd",
                       "document": "padded_plate", "sketches": [],
                       "issues": [],
                       "bodies": [{"label": "Body", "object": "Body",
                                   "type": "PartDesign::Body", "solids": 1,
                                   "faces": 16, "volume_mm3": round(vol, 3),
                                   "area_mm2": 0.0,
                                   "bbox_min": [-D / 2.0, -D / 2.0, -PAD_H],
                                   "bbox_max": [D / 2.0, D / 2.0, T],
                                   "bbox_size": [D, D, T + PAD_H],
                                   "material": None}]}]}


def build(outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    apath = outdir / "sample_analysis.json"
    common.write_json(apath, analysis())
    m = manifest(apath)
    part = m["parts"][0]
    proj = {"01:front": front_view(), "01:section": section_view()}
    ctx, _replaced, lay = draw.build_part_sheet(m, part, proj)
    musa = outdir / f"{DRG_NO}.musa"
    text = ctx.render()
    musa.write_text(text)
    found = draw.layout_check_found(ctx, text)
    return {"musa": musa, "window": ctx.window, "scale": part["scale"],
            "layout": lay, "found": found}


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay = info["layout"]
    print(f"{info['musa']}  (unresolved={lay['unresolved']}, "
          f"faults={lay['faults']})")
    for f in info["found"]:
        print(f"layout: {f['kind']}: {f['what']}")
    if lay["unresolved"] or lay["faults"] or [
            f for f in info["found"] if f.get("severity") == "fail"]:
        common.die("the sample sheet is not clean")
    if common.MUSA_PLOT.exists():
        num, den = draw.parse_scale(info["scale"])
        pdf = outdir / f"{DRG_NO}.pdf"
        res = common.run_musa_plot(info["musa"], pdf, scale=(num, den),
                                   window=info["window"])
        print(f"{pdf}  {res['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
