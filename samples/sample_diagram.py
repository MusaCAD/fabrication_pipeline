# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample DIAGRAM sheet — issue #63.

    python3 samples/sample_diagram.py [outdir]      # default: samples/out

Draws RES-SAMPLE-DIAG, a block diagram with no model behind it: five
labelled boxes on a two-row grid, five arrows between them (one of them
an elbow), a group frame round two of the boxes, a ten-step numbered
panel down the right-hand side and two general notes.

It goes through the real builder (draw.build_diagram_sheet), on an A3
landscape title block derived from the pipeline's own A4 one by
tools/widen_template.py, and is then plotted with the real harness — the
same call /export makes — so the sample and the pipeline cannot drift
apart. Run it after changing the layout engine and look at the PDF.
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

DRG_NO = "RES-SAMPLE-DIAG"

SPEC = {
    "kind": "diagram",
    "drg_no": DRG_NO,
    "description": "FILTRATION SKID\nSCHEMATIC",
    "paper": "A3L",
    "blocks": [
        {"id": "supply", "at": [0, 0],
         "label": ["RAW WATER", "SUPPLY TANK T-101"]},
        {"id": "filter", "at": [0, 1],
         "label": ["BAG FILTER F-201", "50 MICRON"]},
        {"id": "pump", "at": [0, 2], "label": ["FEED PUMP P-301", "1.5 kW"]},
        {"id": "vessel", "at": [0, 3], "label": ["PRESSURE VESSEL", "V-401"]},
        {"id": "panel", "at": [1, 2], "label": ["CONTROL PANEL", "CP-01"]},
    ],
    "connectors": [
        {"from": "supply", "to": "filter", "label": "DN50"},
        {"from": "filter", "to": "pump", "label": "DN50"},
        {"from": "pump", "to": "vessel", "label": "DN40"},
        {"from": "panel", "to": "pump", "arrow": "two", "label": "4-20 mA"},
        {"from": "panel", "to": "vessel", "label": "PT SIGNAL"},
    ],
    "groups": [
        # the first two blocks of the row: a group round an EDGE block,
        # which the grid has to keep room for before it lays itself out
        # (issue #68)
        {"blocks": ["supply", "filter"], "caption": "INLET SKID"},
    ],
    "panels": [
        {"at": "right", "heading": "COMMISSIONING SEQUENCE", "items": [
            "CLOSE ALL DRAIN VALVES AND OPEN THE SUPPLY ISOLATOR.",
            "FILL THE BAG FILTER HOUSING AND VENT IT AT THE TOP PLUG.",
            "CHECK THE PUMP SHAFT TURNS FREELY BY HAND.",
            "ENERGISE THE CONTROL PANEL AND CONFIRM THE LAMP TEST.",
            "START THE PUMP IN HAND AND CHECK THE DIRECTION OF ROTATION.",
            "RAISE THE VESSEL PRESSURE TO 2 bar AND HOLD FOR 10 MINUTES.",
            "RECORD THE DIFFERENTIAL PRESSURE ACROSS THE FILTER.",
            "SET THE HIGH-PRESSURE TRIP TO 4 bar AND PROVE IT.",
            "RETURN THE PANEL TO AUTO AND RUN FOR ONE HOUR.",
            "SIGN THE COMMISSIONING RECORD AND HAND OVER.",
        ]},
    ],
    "fab_notes": [
        "ALL PIPEWORK SCH 40 UNLESS NOTED.",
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
    """Write the sample sheet. Returns the sheet's metadata."""
    outdir.mkdir(parents=True, exist_ok=True)
    tpl = outdir / "template_a3l.musa"
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "landscape")
    m = manifest(tpl)
    ctx, replaced, lay, meta = draw.build_diagram_sheet(m, SPEC)
    musa = outdir / f"{DRG_NO}.musa"
    musa.write_text(ctx.render())
    return {"musa": musa, "window": ctx.window, "paper": ctx.paper,
            "orientation": ctx.orientation, "sheet_area": ctx.sheet_area,
            "blocks": list(ctx.blocks), "furniture": list(ctx.furniture),
            "labels": list(getattr(ctx, "_own_labels", [])),
            "wires": getattr(ctx, "_wires", None),
            "units": list(getattr(ctx, "_units", [])),
            "ink_area": getattr(ctx, "_ink_area", None),
            "layout": lay, "replaced": replaced, "report": meta}


def check(info: dict) -> tuple[list, list]:
    """Both of the sheet's own checks, as /draw runs them."""
    text = info["musa"].read_text()
    tpl_texts = [r.content.replace("\\n", "\n")
                 for r in mw.parse_template() if r.kind == "MTEXT"]
    values = verify.check_diagram(SPEC, text, tpl_texts)
    found = layout_check.check_sheet(
        text, info["sheet_area"], 1.0, blocks=info["blocks"],
        furniture=info["furniture"], labels=info["labels"],
        ink_area=info["ink_area"],
        wires=info["wires"], units=info["units"])
    return values, layout_check.faults(found)


def plot(info: dict, pdf: Path) -> dict:
    """Plot the sample with the real harness — the call /export makes."""
    return common.run_musa_plot(info["musa"], pdf, scale=(1, 1),
                                window=info["window"], paper=info["paper"],
                                orientation=info["orientation"])


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay, rep = info["layout"], info["report"]
    print(f"{info['musa']}  {info['paper']} {info['orientation']}  "
          f"({rep['blocks']} blocks, {rep['connectors']} connectors, "
          f"{rep['panels']} panels, {rep['groups']} groups; "
          f"nudges={lay['nudges']}, unresolved={lay['unresolved']})")
    if lay["unresolved"]:
        common.die(f"sample layout unresolved: {lay['unresolved']}")
    values, faults = check(info)
    for line in verify.report(values):
        print(f"  value: {line}")
    for line in layout_check.report(faults):
        print(f"  layout: {line}")
    if values or faults:
        common.die("the sample diagram does not pass its own checks")
    print("values: every stated label prints;  layout: no faults")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        print(f"{pdf}  {plot(info, pdf)['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
