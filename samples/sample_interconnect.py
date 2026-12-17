# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample INTERCONNECTION diagram — issue #70.

    python3 samples/sample_interconnect.py [outdir]   # default: samples/out

Draws RES-SAMPLE-WIRE, three units with their connectors and twelve
pin-to-pin wires, as IEC 61082-1 draws one: each unit carries a
reference designation, each connector its own designation and its ways,
every terminal used is named beside its connection point, and each wire
runs from a named terminal to a named terminal so the reader can follow
one signal pin to pin.

The data logger has a 14-way connector; the junction box has two 4-way
ones on opposite sides and a third on its top for the supply; the sensor
head has a 4-way one. Every wire leaves its terminal square to its own
unit, each one that has to jog takes a lane of its own, and the screen
and the protective earth land on ONE earth terminal, which is where the
sheet carries its connection dot (IS 12032 / IEC 617 03-02-01).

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

DRG_NO = "RES-SAMPLE-WIRE"

# the twelve wires, pin to pin: four signal cores from the head to the
# junction box, the same four on to the logger, and the supply, the
# screen and the earth from the box's own supply connector. The screen
# and the protective earth share the logger's earth terminal, which is
# ordinary practice and is where the sheet draws its connection dot.
WIRES = [
    ("head.-X1.1", "box.-X2.1", "CH1+"),
    ("head.-X1.2", "box.-X2.2", "CH1-"),
    ("head.-X1.3", "box.-X2.3", "CH2+"),
    ("head.-X1.4", "box.-X2.4", "CH2-"),
    ("box.-X3.1", "logger.-X1.1", "CH1+"),
    ("box.-X3.2", "logger.-X1.2", "CH1-"),
    ("box.-X3.3", "logger.-X1.3", "CH2+"),
    ("box.-X3.4", "logger.-X1.4", "CH2-"),
    ("box.-X4.1", "logger.-X1.9", "24V"),
    ("box.-X4.2", "logger.-X1.10", "0V"),
    ("box.-X4.3", "logger.-X1.14", "SCN"),
    ("box.-X4.4", "logger.-X1.14", "PE"),
]

SPEC = {
    "kind": "diagram",
    "drg_no": DRG_NO,
    "description": "TEST RIG\nINTERCONNECTION DIAGRAM",
    "paper": "A3L",
    "blocks": [
        {"id": "head", "at": [0, 0], "label": ["SENSOR HEAD", "-B1"],
         "ports": [{"ref": "-X1", "side": "right", "ways": 4,
                    "terminals": ["1", "2", "3", "4"]}]},
        {"id": "box", "at": [0, 1], "label": ["JUNCTION BOX", "-A2"],
         "ports": [
             {"ref": "-X2", "side": "left", "ways": 4,
              "terminals": ["1", "2", "3", "4"]},
             {"ref": "-X3", "side": "right", "ways": 4,
              "terminals": ["1", "2", "3", "4"]},
             {"ref": "-X4", "side": "top", "ways": 4,
              "terminals": ["1", "2", "3", "4"]},
         ]},
        {"id": "logger", "at": [0, 2], "label": ["DATA LOGGER", "-A1"],
         "ports": [{"ref": "-X1", "side": "left", "ways": 14,
                    "terminals": [str(i) for i in range(1, 15)]}]},
    ],
    "wires": [{"from": a, "to": b, "label": lab} for a, b, lab in WIRES],
    "panels": [
        {"at": "right", "heading": "WIRING SCHEDULE", "items": [
            "CH1 AND CH2 IN ONE SCREENED PAIR CABLE EACH.",
            "SCREEN EARTHED AT THE LOGGER END ONLY, ON -X1.14 WITH PE.",
            "24 V SUPPLY IN 1.5 sq mm, ALL SIGNALS IN 0.5 sq mm.",
            "FERRULE EVERY CORE AT BOTH ENDS WITH THE WIRE NAME.",
            "TORQUE EVERY TERMINAL TO 0.5 Nm AND MARK IT.",
        ]},
    ],
    "fab_notes": [
        "TERMINAL NAMES ARE THOSE MARKED ON THE UNITS THEMSELVES.",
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
    return common.run_musa_plot(info["musa"], pdf, scale=(1, 1),
                                window=info["window"], paper=info["paper"],
                                orientation=info["orientation"])


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay, rep = info["layout"], info["report"]
    print(f"{info['musa']}  {info['paper']} {info['orientation']}  "
          f"({rep['blocks']} units, {rep['ports']} connectors, "
          f"{rep['terminals']} terminals, {rep['wires']} wires; "
          f"nudges={lay['nudges']}, unresolved={lay['unresolved']})")
    for line in lay.get("faults") or []:
        print(f"  fault: {line}")
    if lay["unresolved"] or lay.get("faults"):
        common.die("the sample interconnection diagram did not come out")
    values, faults = check(info)
    for line in verify.report(values):
        print(f"  value: {line}")
    for line in layout_check.report(faults):
        print(f"  layout: {line}")
    if values or faults:
        common.die("the sample does not pass its own checks")
    print("values: every designation and terminal name prints;  "
          "layout: no faults")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        print(f"{pdf}  {plot(info, pdf)['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
