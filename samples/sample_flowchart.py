# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample FLOW CHART — issue #74.

    python3 samples/sample_flowchart.py [outdir]   # default: samples/out

Draws RES-SAMPLE-FLOW, an incoming-inspection procedure, with the
shapes ISO 5807 gives a flow chart: the rounded TERMINATOR where the
chart starts and stops, the PROCESS rectangle, the rhombus DECISION
with a labelled branch out of each side, and the INPUT/OUTPUT
parallelogram. A reader of flow charts reads the shape before the
words, and a diagram sheet could draw only uniform rectangles.

The flow runs TOP TO BOTTOM (`"flow": "down"`), which is how a
procedure is read, and each step carries the number the written
procedure refers to it by.

ISO 5807 fixes the shapes, not their proportions: the terminator's
semicircular ends and the parallelogram's lean are the usual
drawing-office figures, from secondary sources rather than the
standard's own text — src/diagram.py says so where they are stated.

It goes through the real builder (draw.build_diagram_sheet), on an A3
PORTRAIT title block — a procedure read top to bottom belongs on a tall
sheet — derived from the pipeline's own A4 one by
tools/widen_template.py, and is then plotted with the real harness — the
same call /export makes.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import common                      # noqa: E402
import diagram                     # noqa: E402
import draw                        # noqa: E402
import layout_check                # noqa: E402
import musa_writer as mw           # noqa: E402
import verify                      # noqa: E402
import widen_template              # noqa: E402

DRG_NO = "RES-SAMPLE-FLOW"

SPEC = {
    "kind": "diagram",
    "drg_no": DRG_NO,
    "description": "INCOMING INSPECTION\nPROCEDURE",
    "paper": {"size": "A3", "orientation": "portrait"},
    "flow": "down",
    "blocks": [
        {"id": "start", "shape": "terminator", "at": [0, 1],
         "label": ["GOODS RECEIVED"]},
        {"id": "docs", "shape": "io", "at": [1, 1], "step": "1",
         "label": ["READ DELIVERY NOTE", "AND TEST CERTIFICATE"]},
        {"id": "ident", "shape": "process", "at": [2, 1], "step": "2",
         "label": ["IDENTIFY THE LOT", "AND TAG IT"]},
        {"id": "sample", "shape": "process", "at": [3, 1], "step": "3",
         "label": ["DRAW THE SAMPLE", "PER IS 2500"]},
        {"id": "measure", "shape": "process", "at": [4, 1], "step": "4",
         "label": ["MEASURE AGAINST", "THE DRAWING"]},
        {"id": "judge", "shape": "decision", "at": [5, 1], "step": "5",
         "label": ["WITHIN TOLERANCE?"]},
        {"id": "hold", "shape": "process", "at": [5, 0], "step": "6",
         "label": ["MOVE TO THE", "HOLD AREA"]},
        {"id": "ncr", "shape": "io", "at": [6, 0], "step": "7",
         "label": ["RAISE AN NCR"]},
        {"id": "accept", "shape": "process", "at": [6, 1], "step": "8",
         "label": ["STAMP AND BOOK", "INTO STORES"]},
        {"id": "record", "shape": "io", "at": [7, 1], "step": "9",
         "label": ["FILE THE", "INSPECTION RECORD"]},
        {"id": "end", "shape": "terminator", "at": [8, 1],
         "label": ["LOT CLEARED"]},
    ],
    "connectors": [
        {"from": "start", "to": "docs"},
        {"from": "docs", "to": "ident"},
        {"from": "ident", "to": "sample"},
        {"from": "sample", "to": "measure"},
        {"from": "measure", "to": "judge"},
        {"from": "judge", "to": "hold", "outcome": "NO"},
        {"from": "judge", "to": "accept", "outcome": "YES"},
        {"from": "hold", "to": "ncr"},
        {"from": "accept", "to": "record"},
        {"from": "record", "to": "end"},
    ],
    "fab_notes": [
        "THE STEP NUMBERS ARE THOSE OF THE WRITTEN PROCEDURE.",
        "A LOT ON HOLD IS NOT RELEASED WITHOUT A CONCESSION.",
    ],
}


def manifest(template: Path) -> dict:
    """A locked, model-free manifest carrying one diagram sheet."""
    return {
        "locked": True,
        "project": "PIPELINE SAMPLE",
        "drg_no_prefix": "RES-SAMPLE",
        "drawn_by": "Er. P. PRANAY",
        "rev": "00",
        "model_dir": "/samples",
        "assembly_file": "",
        "parts": [],
        "assembly_sheet": {"enabled": False},
        "templates": {"A3P": str(template)},
        "diagram_sheets": [SPEC],
    }


def build(outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    tpl = outdir / "template_a3p.musa"
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "portrait")
    m = manifest(tpl)
    spec = diagram.sheets(m)[0]          # the sheet as the lock resolves it
    ctx, replaced, lay, meta = draw.build_diagram_sheet(m, spec)
    musa = outdir / f"{DRG_NO}.musa"
    musa.write_text(ctx.render())
    return {"musa": musa, "window": ctx.window, "paper": ctx.paper,
            "spec": spec,
            "orientation": ctx.orientation, "sheet_area": ctx.sheet_area,
            "blocks": list(ctx.blocks), "furniture": list(ctx.furniture),
            "cells": list(getattr(ctx, "_table_cells", [])),
            "labels": list(getattr(ctx, "_own_labels", [])),
            "wires": getattr(ctx, "_wires", None),
            "units": list(getattr(ctx, "_units", [])),
            "ink_area": getattr(ctx, "_ink_area", None),
            "layout": lay, "replaced": replaced, "report": meta}


def check(info: dict) -> tuple[list, list]:
    text = info["musa"].read_text()
    tpl_texts = [r.content.replace("\\n", "\n")
                 for r in mw.parse_template() if r.kind == "MTEXT"]
    values = verify.check_diagram(info["spec"], text, tpl_texts)
    found = layout_check.check_sheet(
        text, info["sheet_area"], 1.0, blocks=info["blocks"],
        furniture=info["furniture"], cells=info["cells"],
        labels=info["labels"], ink_area=info["ink_area"],
        wires=info["wires"], units=info["units"])
    return values, layout_check.faults(found)


def plot(info: dict, pdf: Path) -> dict:
    return common.run_musa_plot(info["musa"], pdf, scale=(1, 1),
                                window=info["window"], paper=info["paper"],
                                orientation=info["orientation"])


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay, rep = info["layout"], info["report"]
    print(f"{info['musa']}  {info['paper']} {info['orientation']}  "
          f"({rep['blocks']} blocks, {rep['connectors']} connectors, "
          f"{rep['steps']} step numbers, {rep['outcomes']} outcomes; "
          f"nudges={lay['nudges']}, unresolved={lay['unresolved']})")
    for line in lay.get("faults") or []:
        print(f"  fault: {line}")
    if lay["unresolved"] or lay.get("faults"):
        common.die("the sample flow chart did not come out")
    values, faults = check(info)
    for line in verify.report(values):
        print(f"  value: {line}")
    for line in layout_check.report(faults):
        print(f"  layout: {line}")
    if values or faults:
        common.die("the sample does not pass its own checks")
    print("values: every label, step number and outcome prints;  "
          "layout: no faults")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        print(f"{pdf}  {plot(info, pdf)['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
