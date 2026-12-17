# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample diagram with ONE BIG UNIT among small boxes — issue #78.

    python3 samples/sample_grid.py [outdir]   # default: samples/out

Draws RES-SAMPLE-GRID, a test bench: a controller with a 16-way and an
11-way connector among six plain boxes, a pin-out of its 16-way
connector and the signal-type legend, both BESIDE the diagram.

Each grid column is as wide as its widest item and each row as tall as
its tallest. Before issue #78 every cell was the size of the biggest
unit on the sheet, so the controller made each of the plain boxes'
cells as big as its own and the diagram needed more width than the
sheet has: the sample prints both widths. A band beside the diagram is
as wide as the table or legend standing in it needs, so the pin-out
prints at its full text size and not stepped down to fit a fixed share
of the sheet.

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

DRG_NO = "RES-SAMPLE-GRID"

SIGNALS = [
    {"id": "pwr", "name": "SUPPLY, 24 V DC", "style": "continuous",
     "weight": 0.5},
    {"id": "meas", "name": "MEASUREMENT", "style": "continuous",
     "weight": 0.25},
    {"id": "ctrl", "name": "CONTROL", "style": "dashed", "weight": 0.35},
]

X1 = ["CH1+", "CH1-", "CH2+", "CH2-", "CH3+", "CH3-", "CH4+", "CH4-",
      "TC1", "TC2", "TC3", "TC4", "+24V", "0V", "SCN", "PE"]
X2 = ["K1", "K2", "K3", "K4", "K5", "K6", "COM", "RDY", "TRIG", "+24V",
      "0V"]

PINOUT = {
    "at": "right",
    "heading": "-A1-X1 PIN-OUT (16 WAY)",
    "columns": ["WAY", "SIGNAL", {"name": "FROM", "max": 30.0}],
    "rows": [[str(i), name, frm] for i, (name, frm) in enumerate(
        [(n, "CELL STACK -G1") for n in X1[:8]]
        + [(n, "CELL STACK -G1") for n in X1[8:12]]
        + [("+24V", "SUPPLY -G2"), ("0V", "SUPPLY -G2"),
           ("SCN", "EARTH BAR"), ("PE", "EARTH BAR")], start=1)],
}

SPEC = {
    "kind": "diagram",
    "drg_no": DRG_NO,
    "description": "TEST BENCH\nCONTROLLER CONNECTIONS",
    "paper": "A3L",
    "legend": {"at": "right", "heading": "SIGNAL TYPES"},
    "tables": [PINOUT],
    "blocks": [
        {"id": "stack", "at": [0, 0], "label": ["CELL STACK", "-G1"]},
        {"id": "ctl", "at": [0, 1], "label": ["CONTROLLER", "-A1"],
         "ports": [{"ref": "-X1", "side": "left", "terminals": X1},
                   {"ref": "-X2", "side": "right", "terminals": X2}]},
        {"id": "relay", "at": [0, 2], "label": ["RELAY BOARD", "-K1"]},
        {"id": "load", "at": [0, 3], "label": ["LOAD BANK", "-R1"]},
        {"id": "meter", "at": [0, 4], "label": ["POWER METER", "-P1"]},
        {"id": "pc", "at": [0, 5], "label": ["TEST PC", "-A2"]},
        {"id": "stop", "at": [1, 0], "label": ["EMERGENCY STOP", "-S1"]},
        {"id": "psu", "at": [1, 1], "label": ["SUPPLY 24 V", "-G2"]},
        {"id": "fan", "at": [1, 2], "label": ["COOLING FAN", "-M1"]},
        {"id": "earth", "at": [2, 1], "label": ["EARTH BAR", "-W1"]},
    ],
    "connectors": [
        {"from": "stack", "to": "ctl", "signal": "meas",
         "label": "WAYS 1-12"},
        {"from": "ctl", "to": "relay", "signal": "ctrl",
         "label": "K1-K6"},
        {"from": "relay", "to": "load", "signal": "pwr"},
        {"from": "load", "to": "meter", "signal": "meas"},
        {"from": "meter", "to": "pc", "signal": "ctrl"},
        {"from": "stop", "to": "psu", "signal": "ctrl"},
        {"from": "psu", "to": "ctl", "signal": "pwr"},
        {"from": "relay", "to": "fan", "signal": "pwr"},
        {"from": "earth", "to": "psu", "signal": "pwr", "arrow": "none"},
    ],
    "fab_notes": [
        "WAYS NOT NAMED ON -X2 ARE LEFT UNMADE.",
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
        "signal_types": SIGNALS,
        "diagram_sheets": [SPEC],
    }


def grid_need(spec: dict, u, uniform: bool) -> tuple:
    """(width, height) the boxes of this sheet need at the narrowest gap
    an arrow reads in: with one cell the size of the biggest unit, as
    every cell was before issue #78, or with each column and row sized
    to its own items."""
    blocks = list(spec.get("blocks") or [])
    places = diagram.grid_places(blocks)
    cols = max(c for _r, c in places.values()) + 1
    rows = max(r for r, _c in places.values()) + 1
    g = u(diagram.MIN_GAP_MM)
    if uniform:
        bw, bh = diagram.box_size(blocks, u)
        return cols * bw + (cols - 1) * g, rows * bh + (rows - 1) * g
    pw, ph = diagram.plain_size(blocks, u)
    need_c, need_r = diagram.item_needs(blocks, u)
    return (sum(max(pw, need_c.get(c, 0.0)) for c in range(cols))
            + (cols - 1) * g,
            sum(max(ph, need_r.get(r, 0.0)) for r in range(rows))
            + (rows - 1) * g)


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
            "spec": spec, "ctx": ctx,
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
          f"{rep['tables']} table, legend={rep['legend']}; "
          f"nudges={lay['nudges']}, unresolved={lay['unresolved']})")
    for line in lay.get("faults") or []:
        print(f"  fault: {line}")
    if lay["unresolved"] or lay.get("faults"):
        common.die("the sample grid diagram did not come out")
    ctx = info["ctx"]
    spec = info["spec"]
    panels = [diagram.legend_spec(spec)] + diagram.tables(spec)
    _bands, free = diagram.panel_regions(panels, ctx.draw_area, ctx.mm)
    geom, _p = diagram.grid_geom(spec["blocks"], free, ctx.mm)
    mm = ctx.mm(1.0)
    room = ((free[2] - free[0]) / mm - 2 * diagram.BOX_MARGIN_MM,
            (free[3] - free[1]) / mm - 2 * diagram.BOX_MARGIN_MM)
    old = [v / mm for v in grid_need(spec, ctx.mm, True)]
    new = [v / mm for v in grid_need(spec, ctx.mm, False)]
    print(f"grid: columns {', '.join(f'{v / mm:.0f}' for v in geom['cw'])}"
          f" mm, rows {', '.join(f'{v / mm:.0f}' for v in geom['rh'])} mm."
          f" At the narrowest gaps the boxes need {new[0]:.0f} x "
          f"{new[1]:.0f} mm of the {room[0]:.0f} x {room[1]:.0f} mm beside "
          f"the bands; one cell for all would need {old[0]:.0f} x "
          f"{old[1]:.0f} mm")
    values, faults = check(info)
    for line in verify.report(values):
        print(f"  value: {line}")
    for line in layout_check.report(faults):
        print(f"  layout: {line}")
    if values or faults:
        common.die("the sample does not pass its own checks")
    print("values: every label, terminal and cell prints;  "
          "layout: no faults")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        print(f"{pdf}  {plot(info, pdf)['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
