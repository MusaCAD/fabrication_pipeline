# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A symmetry frame that cannot hang on its width dimension (#103).

    python3 samples/sample_slot_frame.py [outdir]    # default: samples/out

Draws RES-SAMPLE-SLOT, a plate with a 6 mm slot up from its lower edge.
The slot's width is dimensioned at the foot of SECTION A-A, and a
symmetry frame holds the slot central on the plate (datum A, the plate's
own width). The dimension stands just above the section's caption, so
there is no room for the frame to hang on it.

The frame used to step down a rung, land on the caption 8 mm away and
draw no leader, so it read as part of the caption. It now stands in line
with the slot's dimension line, past its extension line, joined to it by
a straight leader whose arrow meets the extension line. That is ISO
1101's picture of a tolerance on a median plane. A frame the engine
hangs without a leader, further off than it touches, is reported on the
finished sheet as `frame-unattached`.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import common                      # noqa: E402
import draw                        # noqa: E402

DRG_NO = "RES-SAMPLE-SLOT"
W, H, T, SLOT, DEPTH = 60.0, 40.0, 10.0, 6.0, 20.0


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def outline(x0, y0, x1, y1):
    loop = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    return [seg(a, b) for a, b in zip(loop, loop[1:] + loop[:1])]


def front_view() -> dict:
    """The plate from the front: the slot up from its lower edge."""
    vis = outline(-W / 2, -H / 2, W / 2, H / 2)
    vis += [seg((-SLOT / 2, -H / 2), (-SLOT / 2, -H / 2 + DEPTH)),
            seg((-SLOT / 2, -H / 2 + DEPTH), (SLOT / 2, -H / 2 + DEPTH)),
            seg((SLOT / 2, -H / 2 + DEPTH), (SLOT / 2, -H / 2))]
    return {"visible": vis, "hidden": [],
            "bounds": [[-W / 2, -H / 2], [W / 2, H / 2]]}


def section_view() -> dict:
    """SECTION A-A, across the slot: the plate's thickness, hatched either
    side of it."""
    vis, groups = [], []
    for x0, x1 in ((-W / 2, -SLOT / 2), (SLOT / 2, W / 2)):
        vis += outline(x0, 0.0, x1, T)
        groups.append({"outer": [[x0, 0.0], [x1, 0.0], [x1, T], [x0, T]],
                       "holes": []})
    return {"visible": vis, "hidden": [], "hatch_groups": groups,
            "bounds": [[-W / 2, 0.0], [W / 2, T]]}


def manifest(analysis_path: Path) -> dict:
    part = {
        "part_id": "01", "file": "/samples/slotted_plate.FCStd",
        "description": "SLOTTED PLATE - SAMPLE", "drg_no": DRG_NO,
        "material": "MILD STEEL", "qty": 1, "front_view": "+Y",
        "scale": "1:1",
        "section": {"enabled": True, "projection": "below",
                    "offset_frac": 0.25, "label": "A"},
        "front_extent_dims": False,
        "location_dims": [
            {"view": "front", "orient": "h", "side": "top", "id": "plate",
             "a": [-W / 2, H / 2], "b": [W / 2, H / 2]},
            {"view": "front", "orient": "v", "side": "right",
             "a": [W / 2, -H / 2], "b": [W / 2, H / 2]},
            {"view": "front", "orient": "v", "side": "left",
             "a": [-SLOT / 2, -H / 2], "b": [-SLOT / 2, -H / 2 + DEPTH]},
            # the slot's width, at the foot of the section
            {"view": "section", "orient": "h", "side": "bottom",
             "id": "slot", "a": [-SLOT / 2, 0.0], "b": [SLOT / 2, 0.0]},
            {"view": "section", "orient": "v", "side": "right",
             "a": [W / 2, 0.0], "b": [W / 2, T]},
        ],
        "gdt": {
            "datums": [{"label": "A", "view": "front",
                        "target": f"plate_w{W:g}"}],
            "frames": [{"symbol": "symmetry", "view": "section",
                        "target": f"slot_w{SLOT:g}", "tol": "0.1",
                        "refs": ["A"]}],
        },
        "fab_notes": ["DEBURR ALL EDGES, 0.3 MAX."],
    }
    return {
        "locked": True, "project": "PIPELINE SAMPLE",
        "drg_no_prefix": "RES-SAMPLE", "drawn_by": "Er. P. PRANAY",
        "rev": "00", "model_dir": "/samples", "assembly_file": "",
        "parts": [part], "assembly_sheet": {"enabled": False},
        "_analysis_path": str(analysis_path),
    }


def analysis() -> dict:
    vol = (W * H - SLOT * DEPTH) * T
    return {"model_dir": "/samples", "freecad_version": "1.1.1",
            "assembly": {"file": "", "document": "", "workbench": "none",
                         "instances": [], "joints": [], "issues": [],
                         "bbox_min": None, "bbox_max": None},
            "parts": [{"file": "/samples/slotted_plate.FCStd",
                       "document": "slotted_plate", "sketches": [],
                       "issues": [],
                       "bodies": [{"label": "Body", "object": "Body",
                                   "type": "PartDesign::Body", "solids": 1,
                                   "faces": 10, "volume_mm3": vol,
                                   "area_mm2": 0.0,
                                   "bbox_min": [-W / 2, 0.0, -H / 2],
                                   "bbox_max": [W / 2, T, H / 2],
                                   "bbox_size": [W, T, H],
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
    return {"musa": musa, "window": ctx.window, "scale": part["scale"],
            "layout": lay, "found": draw.layout_check_found(ctx, text),
            "ctx": ctx}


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
