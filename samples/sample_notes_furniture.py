# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A notes block beside a widened title block — issue #87.

    python3 samples/sample_notes_furniture.py [outdir]   # default: samples/out

The signal-type diagram of sample_signals.py with two more units in its
bottom row and three long notes. The boxes take the bottom left of the
sheet, so the notes go where an A3-landscape title block leaves room:
beside the legend, directly ABOVE the parts list. Its last line used to
print ON the parts list's top rule — the text model still described the
way MusaCAD measured an MTEXT block before bdf02a5 — and the layout
check, reading the same model and dropping any word on the furniture as
the furniture's own, passed it.

Prints the gap between the notes' lowest ink and the title block's top
edge, as MusaCAD itself lays the text out (musa_plot --dump-mtext), and
plots the sheet with the real harness.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))

import common                      # noqa: E402
import layout_check                # noqa: E402
import sample_signals as base      # noqa: E402
import verify                      # noqa: E402

DRG_NO = "RES-SAMPLE-NOTES"

NOTES = [
    "EVERY HV LINE IS RATED 2 kV AND RUN APART FROM THE REST OF THE "
    "CABLING.",
    "THIS SHEET IS A SCHEMATIC: NO DIMENSION IS TO BE SCALED FROM IT, "
    "EVER.",
    "ALL CONNECTORS ARE TO BE LABELLED WITH THEIR DESIGNATION AT BOTH "
    "ENDS.",
]


def spec() -> dict:
    s = dict(base.SPEC)
    s["drg_no"] = DRG_NO
    s["description"] = "TEST RIG\nNOTES BESIDE THE TITLE BLOCK"
    s["blocks"] = list(base.SPEC["blocks"]) + [
        {"id": "spare1", "at": [3, 0], "label": ["SPARE", "-X1"]},
        {"id": "spare2", "at": [3, 2], "label": ["SPARE", "-X2"]},
    ]
    s["fab_notes"] = NOTES
    return s


def build(outdir: Path) -> dict:
    saved = base.SPEC, base.DRG_NO
    base.SPEC, base.DRG_NO = spec(), DRG_NO
    try:
        return base.build(outdir)
    finally:
        base.SPEC, base.DRG_NO = saved


def notes_gap(info: dict) -> float:
    """The lowest notes ink over the title block's top edge, in mm, as
    MusaCAD lays the text out."""
    tb = dict(info["blocks"])["title block"]
    recs = [r for r in layout_check.parse(info["musa"].read_text())
            if r.kind == "MTEXT"]
    real = common.dump_mtext(info["musa"])
    x_notes = [r.nums[0] for r in recs if r.content == "NOTES:"][0]
    low = min(d["ink"][1] for r, d in zip(recs, real)
              if r.nums[0] == x_notes)
    return low - tb[3]


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay = info["layout"]
    if lay["unresolved"] or lay.get("faults"):
        common.die(f"the sample did not come out: {lay}")
    values, faults = base.check(info)
    for line in verify.report(values):
        print(f"  value: {line}")
    for line in layout_check.report(faults):
        print(f"  layout: {line}")
    if values or faults:
        common.die("the sample does not pass its own checks")
    if common.MUSA_PLOT.exists():
        gap = notes_gap(info)
        print(f"notes: lowest ink {gap:.2f} mm over the title block's top "
              "edge (as MusaCAD lays it out)")
        if gap < layout_check.FURNITURE_TEXT_CLEAR_MM:
            common.die("the notes stand on the parts list")
        pdf = outdir / f"{DRG_NO}.pdf"
        print(f"{pdf}  {base.plot(info, pdf)['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
