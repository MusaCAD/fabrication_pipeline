# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample interconnection sheet whose wires need lanes of their own —
issue #82.

    python3 samples/sample_wire_lanes.py [outdir]   # default: samples/out

Draws RES-SAMPLE-LANES, a switching rig on A3 landscape:

  * a switching unit's 11-way connector, five of whose channels are
    wired to the ROWS of an 11 x 3 relay matrix (the crossbar selector,
    IS 12032 09-04-12), and the matrix's three COLUMNS wired down to an
    instrument unit below it;
  * a computer with a connector down its left side and another along its
    bottom, where the bottom one's designation used to print over the
    last name of the one down the side;
  * an instrument panel with two connectors on one side, the upper one's
    wires running down past the lower one;
  * a seat switch and a resistor wired to the switching unit's other
    connector.

Before issue #82 a wire that ended on a symbol had no direction, so the
five row wires turned onto the matrix's own terminal column together and
printed as one bar, and they ran through the row names; the layout check
passed the sheet. Here every wire keeps a lane of its own, no word is
struck through, and the checks — the layout check reading the wires,
the units and every word off the finished sheet — find nothing.

It goes through the real builder (draw.build_diagram_sheet) and the
real check (draw.sheet_layout_check), on an A3-landscape title block
derived from the pipeline's own A4 one, and is plotted with the real
harness.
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

DRG_NO = "RES-SAMPLE-LANES"

CH = [f"CH{i}" for i in range(1, 11)] + ["BODY"]
ROWS = CH[:5]

SIGNALS = [
    {"id": "hv", "name": "HV MEASUREMENT", "style": "continuous",
     "weight": 0.5},
    {"id": "ll", "name": "LOW-LEVEL MEASUREMENT", "style": "continuous",
     "weight": 0.25},
    {"id": "ctrl", "name": "CONTROL", "style": "dashed", "weight": 0.35},
    {"id": "data", "name": "DATA", "style": "dash_dot", "weight": 0.35},
]

SPEC = {
    "kind": "diagram",
    "drg_no": DRG_NO,
    "description": "SWITCHING RIG\nINTERCONNECTION",
    "paper": "A3L",
    "legend": {"at": "right", "heading": "LINE TYPES"},
    "blocks": [
        {"id": "sw", "at": [0, 0], "label": ["SWITCHING UNIT", "-A2"],
         "ports": [{"ref": "-X2", "side": "right", "terminals": CH},
                   {"ref": "-X3", "side": "bottom",
                    "terminals": ["ID", "ID RTN", "ILK A", "ILK B"]}]},
        {"id": "inst", "at": [3, 1], "label": ["INSTRUMENTS", "-P1"],
         "ports": [{"ref": "-X4", "side": "top",
                    "terminals": ["HI", "LO", "GUARD"]},
                   {"ref": "J3", "side": "right", "terminals": ["HI", "LO"]},
                   {"ref": "J4", "side": "right",
                    "terminals": ["HV", "RTN"]}]},
        {"id": "meter", "at": [3, 2], "label": ["METER", "-P2"],
         "ports": [{"ref": "-X1", "side": "left",
                    "terminals": ["HI", "LO"]}]},
        {"id": "hvt", "at": [4, 2], "label": ["HV TESTER", "-P3"],
         "ports": [{"ref": "-X1", "side": "left",
                    "terminals": ["HV", "RTN"]}]},
        {"id": "pc", "at": [0, 3], "label": ["PC", "-A4"],
         "ports": [{"ref": "-X1", "side": "left",
                    "terminals": ["P1 DATA", "P2 DATA", "P3 DATA"]},
                   {"ref": "-X2", "side": "bottom", "terminals": ["USB"]}]},
    ],
    "symbols": [
        {"type": "matrix", "ref": "-K1", "at": [0, 1], "rows": CH,
         "cols": ["HI", "LO", "GUARD"], "note": "RELAY MATRIX",
         "span": [3, 1]},
        {"type": "position_switch", "ref": "-S1", "at": [2, 0],
         "note": "SEATED"},
        {"type": "resistor", "ref": "-R1", "at": [3, 0],
         "value": "ADAPTER ID"},
    ],
    "wires": (
        [{"from": f"sw.-X2.{c}", "to": f"-K1.row:{c}", "signal": "hv"}
         for c in ROWS]
        + [{"from": f"-K1.col:{c}", "to": f"inst.-X4.{c}", "signal": "hv"}
           for c in ("HI", "LO", "GUARD")]
        + [{"from": "inst.J3.HI", "to": "meter.-X1.HI", "signal": "ll"},
           {"from": "inst.J3.LO", "to": "meter.-X1.LO", "signal": "ll"},
           {"from": "inst.J4.HV", "to": "hvt.-X1.HV", "signal": "hv"},
           {"from": "inst.J4.RTN", "to": "hvt.-X1.RTN", "signal": "hv"},
           {"from": "sw.-X3.ILK A", "to": "-S1.a", "signal": "ctrl"},
           {"from": "sw.-X3.ILK B", "to": "-S1.b", "signal": "ctrl"},
           {"from": "sw.-X3.ID", "to": "-R1.a", "signal": "ll"},
           {"from": "sw.-X3.ID RTN", "to": "-R1.b", "signal": "ll"}]),
    "fab_notes": [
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
        "templates": {"A3L": str(template)},
        "signal_types": SIGNALS,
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
    return {"musa": musa, "ctx": ctx, "spec": spec, "layout": lay,
            "report": meta, "replaced": replaced}


def check(info: dict) -> tuple[list, list]:
    """The value check and the layout check, as /draw runs them — the
    layout check with the wires and the units the engine hands it."""
    text = info["musa"].read_text()
    tpl_texts = [r.content.replace("\\n", "\n")
                 for r in mw.parse_template() if r.kind == "MTEXT"]
    values = verify.check_diagram(info["spec"], text, tpl_texts)
    live, _waived, _warn = draw.sheet_layout_check(info["ctx"], info["musa"])
    return values, live


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay, rep, ctx = info["layout"], info["report"], info["ctx"]
    print(f"{info['musa']}  {ctx.paper} {ctx.orientation}  "
          f"({rep['blocks']} units, {rep['symbols']} symbols, "
          f"{rep['wires']} wires; unresolved={lay['unresolved']})")
    for line in lay.get("faults") or []:
        print(f"  fault: {line}")
    values, faults = check(info)
    for line in verify.report(values):
        print(f"  value: {line}")
    for line in layout_check.report(faults):
        print(f"  layout: {line}")
    if lay["unresolved"] or lay.get("faults") or values or faults:
        common.die("the sample does not pass its own checks")
    print("values: every designation, name and note prints;  layout: no "
          "wire on a wire, no wire through a word, no word on a word")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        res = common.run_musa_plot(info["musa"], pdf, scale=(1, 1),
                                   window=ctx.window, paper=ctx.paper,
                                   orientation=ctx.orientation)
        print(f"{pdf}  {res['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
