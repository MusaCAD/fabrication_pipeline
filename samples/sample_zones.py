# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample sheet carrying PHANTOM-OUTLINE ZONES — issue #66.

    python3 samples/sample_zones.py [outdir]       # default: samples/out

Draws RES-SAMPLE-ZONE, the flanged cover of samples/sample_assembly.py
with four regions that are NOT parts added to it:

  * the plan view: an ANNULUS over the gasket face, and a CYLINDER
    keep-out seen along the sight — a circle, because that is what a
    cylinder's silhouette is from that direction;
  * the section: a CYLINDER keep-out seen side-on — its silhouette
    rectangle, the spanner envelope above the bolt heads — and a RECT
    contact zone on the flange face.

Each is drawn in a long-dashed double-dashed (phantom) outline and
labelled, and none of them takes a balloon, a parts-table row or a hatch:
nobody makes a keep-out. A ring is drawn where a ring is SEEN as a ring;
an annulus in the side view would be a misdrawing, not a feature.

The assembly is synthesised (see sample_assembly.py): the sheet goes
through the real composer, with no model and no FreeCAD.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))
sys.path.insert(0, str(ROOT / "tools"))

import common                      # noqa: E402
import draw                        # noqa: E402
import layout_check                # noqa: E402
import musa_writer as mw           # noqa: E402
import sample_assembly as sa       # noqa: E402
import verify                      # noqa: E402
import widen_template              # noqa: E402

DRG_NO = "RES-SAMPLE-ZONE"

OD, BORE, PCD = sa.OD, sa.BORE, sa.PCD
FLANGE_T, COVER_T = sa.FLANGE_T, sa.COVER_T

ZONES = [
    # the gasket face: a ring on the plan view, seen as a ring
    {"view": "front", "shape": "annulus", "center": [0.0, 0.0],
     "r": BORE / 2.0 + 6.0, "r2": PCD / 2.0 - 8.0,
     "label": "GASKET FACE"},
    # a keep-out cylinder down the axis: from this view, a circle
    {"view": "front", "shape": "cylinder", "center": [0.0, 0.0],
     "r": OD / 2.0 + 14.0, "axis": "sight", "label": "KEEP CLEAR"},
    # the same kind of thing seen side-on in the section: a silhouette
    {"view": "section", "shape": "cylinder", "center": [0.0, 0.0],
     "r": PCD / 2.0 - 2.0, "axis": "v", "from": 1.0, "to": 11.0,
     "label": "SPANNER CLEARANCE"},
    # and a contact zone on the flange's own bottom face
    {"view": "section", "shape": "rect",
     "a": [-OD / 2.0 - 2.0, -FLANGE_T - COVER_T - 0.5],
     "b": [OD / 2.0 + 2.0, -FLANGE_T - COVER_T + 5.0],
     "label": "CLAMP ZONE - DO NOT MACHINE"},
]


def manifest(analysis_path: Path, template: Path) -> dict:
    m = sa.manifest(analysis_path, template)
    asm = dict(m["assembly_sheet"])
    asm["zones"] = ZONES
    # one feature at a time: the callouts and dims are sample_assembly's
    asm.pop("callouts", None)
    asm.pop("location_dims", None)
    asm.pop("detail_views", None)
    m = dict(m, assembly_sheet=asm, drg_no_prefix="RES-SAMPLE")
    return m


def build(outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    apath = outdir / "sample_zone_analysis.json"
    common.write_json(apath, sa.analysis())
    tpl = outdir / "template_a2l.musa"
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A2", "landscape")
    m = manifest(apath, tpl)
    m["assembly_sheet"]["drg_no"] = DRG_NO
    proj = {"assembly:front": sa.plan_view(),
            "assembly:section": sa.section_view()}
    ctx, replaced, lay, meta = draw.build_assembly_sheet(m, proj)[0]
    musa = outdir / f"{DRG_NO}.musa"
    musa.write_text(ctx.render())
    return {"musa": musa, "window": ctx.window, "paper": ctx.paper,
            "orientation": ctx.orientation, "sheet_area": ctx.sheet_area,
            "blocks": list(ctx.blocks), "furniture": list(ctx.furniture),
            "cells": list(getattr(ctx, "_table_cells", [])),
            "table_band": getattr(ctx, "_table_band", None),
            "labels": list(getattr(ctx, "_own_labels", [])),
            "manifest": m, "layout": lay, "replaced": replaced,
            "report": meta}


def check(info: dict) -> tuple[list, list]:
    text = info["musa"].read_text()
    tpl_texts = [r.content.replace("\\n", "\n")
                 for r in mw.parse_template() if r.kind == "MTEXT"]
    dims = common.dump_dims(info["musa"]) if common.MUSA_PLOT.exists() else []
    cells = ((info["report"].get("parts_table") or {}).get("cells"))
    values = verify.check_assembly(info["manifest"],
                                   info["manifest"]["assembly_sheet"],
                                   text, dims, None, tpl_texts, rows=cells)
    found = layout_check.check_sheet(
        text, info["sheet_area"], 1.0, table_band=info["table_band"],
        blocks=info["blocks"], furniture=info["furniture"],
        cells=info["cells"], labels=info["labels"])
    return values, layout_check.faults(found)


def plot(info: dict, pdf: Path) -> dict:
    return common.run_musa_plot(info["musa"], pdf, scale=(1, 1),
                                window=info["window"], paper=info["paper"],
                                orientation=info["orientation"])


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay = info["layout"]
    print(f"{info['musa']}  {info['paper']} {info['orientation']}  "
          f"({len(ZONES)} zones; nudges={lay['nudges']}, "
          f"unresolved={lay['unresolved']})")
    for line in lay.get("faults") or []:
        print(f"  fault: {line}")
    if lay["unresolved"]:
        common.die(f"sample layout unresolved: {lay['unresolved']}")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        print(f"{pdf}  {plot(info, pdf)['raw']}")
        values, faults = check(info)
        print(f"values: {verify.report(values) or 'clean'}")
        print(f"layout: {layout_check.report(faults) or 'clean'}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
