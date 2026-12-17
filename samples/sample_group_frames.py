# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Group frames among wires, and corners that share no point — issue #92.

    python3 samples/sample_group_frames.py [outdir]   # default: samples/out

Draws RES-SAMPLE-GROUP, the interconnection diagram of a controller and
a power stage, each inside its own group frame, with six dashed control
wires in the lane between them; a load reached by a heavy wire from the
power stage's upper connector and a thin one from its lower; and a relay
matrix whose rows are heavy wires.

Three things read wrongly on such a sheet and passed every check: a
frame drawn in a signal type's own line pattern ran down the same lane
as the control wires, a thin wire turned in the very corner a heavy one
turned in, and the matrix's row names sat on their wires. A frame has a
linetype no signal can take and keeps clear of every line beside it, two
conductors never share a corner, and the layout check reads all three.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))

import common                      # noqa: E402
import layout_check                # noqa: E402
import sample_wire_lanes as base   # noqa: E402
import verify                      # noqa: E402

DRG_NO = "RES-SAMPLE-GROUP"

CTRL = ["EN", "DIR", "PWM", "FLT", "RST", "RDY"]
ROWS = ["CH1", "CH2", "CH3"]

SPEC = {
    "kind": "diagram",
    "drg_no": DRG_NO,
    "description": "DRIVE RIG\nINTERCONNECTION",
    "paper": "A3L",
    "legend": {"at": "bottom", "heading": "LINE TYPES"},
    "blocks": [
        {"id": "ctl", "at": [0, 0], "label": ["CONTROLLER", "-A1"],
         "ports": [{"ref": "-X1", "side": "right", "terminals": CTRL}]},
        {"id": "pwr", "at": [0, 1], "label": ["POWER STAGE", "-A2"],
         "ports": [{"ref": "-X1", "side": "left",
                    "terminals": list(reversed(CTRL))},
                   {"ref": "-X2", "side": "right",
                    "terminals": ["OUT", "RTN"]},
                   {"ref": "-X3", "side": "right",
                    "terminals": ["T+", "T-"]}]},
        {"id": "load", "at": [0, 2], "label": ["LOAD", "-M1"],
         "ports": [{"ref": "-X1", "side": "left",
                    "terminals": ["T+", "T-"]},
                   {"ref": "-X2", "side": "left",
                    "terminals": ["OUT", "RTN"]},
                   {"ref": "-X3", "side": "bottom", "terminals": ROWS}]},
    ],
    "symbols": [
        {"type": "matrix", "ref": "-K1", "at": [1, 2], "rows": ROWS,
         "cols": ["HI", "LO"], "note": "RELAY MATRIX"},
    ],
    "groups": [
        {"blocks": ["ctl"], "caption": "CONTROL CUBICLE"},
        {"blocks": ["pwr"], "caption": "POWER CUBICLE"},
    ],
    "wires": (
        [{"from": f"ctl.-X1.{c}", "to": f"pwr.-X1.{c}", "signal": "ctrl"}
         for c in CTRL]
        + [{"from": f"pwr.-X2.{c}", "to": f"load.-X2.{c}", "signal": "hv"}
           for c in ("OUT", "RTN")]
        + [{"from": f"pwr.-X3.{c}", "to": f"load.-X1.{c}", "signal": "ll"}
           for c in ("T+", "T-")]
        + [{"from": f"load.-X3.{c}", "to": f"-K1.row:{c}", "signal": "hv"}
           for c in ROWS]),
    "fab_notes": [
        "THIS SHEET IS A SCHEMATIC: NO DIMENSION IS TO BE SCALED FROM IT.",
    ],
}


def build(outdir: Path) -> dict:
    saved = base.SPEC, base.DRG_NO
    base.SPEC, base.DRG_NO = SPEC, DRG_NO
    try:
        return base.build(outdir)
    finally:
        base.SPEC, base.DRG_NO = saved


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay, rep, ctx = info["layout"], info["report"], info["ctx"]
    print(f"{info['musa']}  ({rep['blocks']} units, {rep['wires']} wires, "
          f"{rep['groups']} group frames)")
    values, faults = base.check(info)
    for line in (list(lay.get("faults") or []) + verify.report(values)
                 + layout_check.report(faults)):
        print(f"  fault: {line}")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        res = common.run_musa_plot(info["musa"], pdf, scale=(1, 1),
                                   window=ctx.window, paper=ctx.paper,
                                   orientation=ctx.orientation)
        print(f"{pdf}  {res['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")
    if lay["unresolved"] or lay.get("faults") or values or faults:
        common.die("the sample does not pass its own checks")
    print("no frame along a wire, no shared corner, no name on a wire")


if __name__ == "__main__":
    main()
