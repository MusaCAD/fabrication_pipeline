# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample diagram with SIGNAL TYPES and a legend — issue #71.

    python3 samples/sample_signals.py [outdir]   # default: samples/out

Draws RES-SAMPLE-SIG, the measurement scheme of a test rig, as
IEC 61082-1 draws one: every line carries the style and the weight of
the signal it is, and a legend on the sheet says what each one means. A
line style nobody can decode says nothing, so the two go together and
the lock refuses one without the other.

Five signal types: high-voltage measurement (heavy continuous),
low-level measurement (thin continuous), control (dashed), data link
(dash-dot) and protective earth (dotted). The last two of those are
LTYPEDEF patterns loaded into the sheet, authored in printed
millimetres so they read the same at any sheet scale.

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
import draw                        # noqa: E402
import layout_check                # noqa: E402
import musa_writer as mw           # noqa: E402
import verify                      # noqa: E402
import widen_template              # noqa: E402

DRG_NO = "RES-SAMPLE-SIG"

# the five signal types, each in its own line type and weight
SIGNALS = [
    {"id": "hv", "name": "HV MEASUREMENT, 1 kV", "style": "continuous",
     "weight": 0.6},
    {"id": "ll", "name": "LOW-LEVEL MEASUREMENT", "style": "continuous",
     "weight": 0.25},
    {"id": "ctrl", "name": "CONTROL", "style": "dashed", "weight": 0.35},
    {"id": "data", "name": "DATA LINK, RS-485", "style": "dash_dot",
     "weight": 0.35},
    {"id": "pe", "name": "PROTECTIVE EARTH", "style": "dotted",
     "weight": 0.5},
]

SPEC = {
    "kind": "diagram",
    "drg_no": DRG_NO,
    "description": "TEST RIG\nMEASUREMENT SCHEME",
    "paper": "A3L",
    "signal_types": SIGNALS,
    "legend": {"at": "right", "heading": "SIGNAL TYPES"},
    "blocks": [
        {"id": "stack", "at": [0, 0], "label": ["CELL STACK", "-G1"]},
        {"id": "divider", "at": [0, 1], "label": ["HV DIVIDER", "-T1"]},
        {"id": "daq", "at": [0, 2], "label": ["DATA LOGGER", "-A1"]},
        {"id": "psu", "at": [1, 0], "label": ["SUPPLY", "-G2"]},
        {"id": "plc", "at": [1, 1], "label": ["SEQUENCER", "-A3"]},
        {"id": "pc", "at": [1, 2], "label": ["TEST PC", "-A4"]},
        {"id": "earth", "at": [2, 1], "label": ["EARTH BAR", "-W1"]},
    ],
    "connectors": [
        {"from": "stack", "to": "divider", "signal": "hv", "label": "1 kV"},
        {"from": "divider", "to": "daq", "signal": "ll", "label": "0-10 V"},
        {"from": "psu", "to": "plc", "signal": "ctrl", "label": "24 V"},
        {"from": "plc", "to": "pc", "signal": "data"},
        {"from": "daq", "to": "pc", "signal": "data", "label": "RS-485"},
        {"from": "plc", "to": "divider", "signal": "ctrl"},
        {"from": "earth", "to": "plc", "signal": "pe", "arrow": "none"},
        {"from": "earth", "to": "psu", "signal": "pe", "arrow": "none"},
    ],
    "groups": [{"blocks": ["stack", "divider"],
                "caption": "INSIDE THE TEST CELL"}],
    "fab_notes": [
        "EVERY HV LINE IS RATED 2 kV AND RUN APART FROM THE REST.",
        "THIS SHEET IS A SCHEMATIC: NO DIMENSION IS TO BE SCALED FROM IT.",
    ],
}


def manifest(template: Path) -> dict:
    """A locked, model-free manifest carrying one diagram sheet. The
    signal types are stated at the TOP, as a set states them once, and
    the sheet inherits them."""
    spec = {k: v for k, v in SPEC.items() if k != "signal_types"}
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
        "diagram_sheets": [spec],
    }


def build(outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    tpl = outdir / "template_a3l.musa"
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "landscape")
    m = manifest(tpl)
    import diagram
    spec = diagram.sheets(m)[0]          # the sheet as the lock resolves it
    ctx, replaced, lay, meta = draw.build_diagram_sheet(m, spec)
    musa = outdir / f"{DRG_NO}.musa"
    musa.write_text(ctx.render())
    return {"musa": musa, "window": ctx.window, "paper": ctx.paper,
            "spec": spec,
            "orientation": ctx.orientation, "sheet_area": ctx.sheet_area,
            "blocks": list(ctx.blocks), "furniture": list(ctx.furniture),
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
        furniture=info["furniture"], labels=info["labels"],
        ink_area=info["ink_area"],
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
          f"{rep['signals']} signal types, legend={rep['legend']}; "
          f"nudges={lay['nudges']}, unresolved={lay['unresolved']})")
    for line in lay.get("faults") or []:
        print(f"  fault: {line}")
    if lay["unresolved"] or lay.get("faults"):
        common.die("the sample signal-type diagram did not come out")
    values, faults = check(info)
    for line in verify.report(values):
        print(f"  value: {line}")
    for line in layout_check.report(faults):
        print(f"  layout: {line}")
    if values or faults:
        common.die("the sample does not pass its own checks")
    print("values: every signal name in the legend prints;  "
          "layout: no faults")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        print(f"{pdf}  {plot(info, pdf)['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
