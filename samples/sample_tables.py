# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample diagram carrying TABLES — issue #72.

    python3 samples/sample_tables.py [outdir]   # default: samples/out

Draws RES-SAMPLE-TAB, the control scheme of a test rig, with the two
tables such a sheet is really wanted for: a 14-way connector PIN-OUT on
the right and an 8-step STATE TABLE across the bottom. A panel (issue
#63) could only carry a list, and the same few fields over and over —
a way number, a signal, what it does — read as a list far worse than
they read as a table.

Each column is as wide as its own content needs, up to the maximum it
states: DESCRIPTION states 44 mm, so its long cells WRAP inside their
own column instead of stretching the whole table. The text steps down
to the legibility floor before a table gives up, and a table that still
does not fit fails the sheet naming the room it needed, in millimetres.

It goes through the real builder (draw.build_diagram_sheet), on an A3
landscape title block derived from the pipeline's own A4 one by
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

DRG_NO = "RES-SAMPLE-TAB"

# the logger's own 14-way connector, way by way
PINOUT = {
    "at": "right",
    "heading": "-X1 PIN-OUT (14 WAY)",
    "columns": ["WAY", "SIGNAL", {"name": "DESCRIPTION", "max": 44.0}],
    "rows": [
        ["1", "CH1+", "CELL 1 HIGH SIDE, SCREENED PAIR"],
        ["2", "CH1-", "CELL 1 RETURN"],
        ["3", "CH2+", "CELL 2 HIGH SIDE, SCREENED PAIR"],
        ["4", "CH2-", "CELL 2 RETURN"],
        ["5", "CH3+", "CELL 3 HIGH SIDE, SCREENED PAIR"],
        ["6", "CH3-", "CELL 3 RETURN"],
        ["7", "TC1", "TYPE K THERMOCOUPLE, STACK TOP"],
        ["8", "TC2", "TYPE K THERMOCOUPLE, STACK BASE"],
        ["9", "+24V", "SUPPLY IN FROM -G2"],
        ["10", "0V", "SUPPLY RETURN"],
        ["11", "TRIG", "SEQUENCER TRIGGER, VOLT FREE"],
        ["12", "RDY", "READY OUT TO -A3"],
        ["13", "SCN", "SCREEN, EARTHED AT THIS END ONLY"],
        ["14", "PE", "PROTECTIVE EARTH"],
    ],
}

# what the sequencer does, step by step
STATES = {
    "at": "bottom",
    "heading": "SEQUENCE OF OPERATION",
    "columns": ["STEP", "PHASE", "-K1", "-K2", "-K3", "INDICATION"],
    "rows": [
        ["1", "IDLE", "0", "0", "0", "WHITE"],
        ["2", "PRECHARGE", "1", "0", "0", "WHITE + AMBER"],
        ["3", "SOAK", "1", "0", "0", "AMBER"],
        ["4", "LOAD ON", "1", "1", "0", "AMBER"],
        ["5", "MEASURE", "1", "1", "0", "GREEN"],
        ["6", "LOAD OFF", "1", "0", "0", "GREEN"],
        ["7", "DISCHARGE", "0", "0", "1", "AMBER"],
        ["8", "SAFE", "0", "0", "0", "WHITE"],
    ],
}

SPEC = {
    "kind": "diagram",
    "drg_no": DRG_NO,
    "description": "TEST RIG\nCONTROL SCHEME",
    "paper": "A3L",
    "tables": [PINOUT, STATES],
    "blocks": [
        {"id": "stack", "at": [0, 0], "label": ["CELL STACK", "-G1"]},
        {"id": "daq", "at": [0, 1], "label": ["DATA LOGGER", "-A1"]},
        {"id": "plc", "at": [0, 2], "label": ["SEQUENCER", "-A3"]},
        {"id": "psu", "at": [1, 1], "label": ["SUPPLY 24 V", "-G2"]},
    ],
    "connectors": [
        {"from": "stack", "to": "daq", "label": "WAYS 1-8"},
        {"from": "psu", "to": "daq", "label": "WAYS 9-10"},
        {"from": "plc", "to": "daq", "label": "WAYS 11-12"},
    ],
    "fab_notes": [
        "EVERY WAY NOT LISTED IN THE PIN-OUT IS LEFT UNMADE.",
        "THIS SHEET IS A SCHEMATIC: NO DIMENSION IS TO BE SCALED FROM IT.",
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
        "templates": {"A3L": str(template)},
        "diagram_sheets": [SPEC],
    }


def build(outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    tpl = outdir / "template_a3l.musa"
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "landscape")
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
          f"{rep['tables']} tables, {len(info['cells'])} cells; "
          f"nudges={lay['nudges']}, unresolved={lay['unresolved']})")
    for line in lay.get("faults") or []:
        print(f"  fault: {line}")
    if lay["unresolved"] or lay.get("faults"):
        common.die("the sample table diagram did not come out")
    values, faults = check(info)
    for line in verify.report(values):
        print(f"  value: {line}")
    for line in layout_check.report(faults):
        print(f"  layout: {line}")
    if values or faults:
        common.die("the sample does not pass its own checks")
    print("values: every cell of both tables prints;  "
          "layout: no faults, no cell over its column")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        print(f"{pdf}  {plot(info, pdf)['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
