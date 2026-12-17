# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A diagram sheet carrying the GRAPHICAL SYMBOLS — issue #73.

    python3 samples/sample_symbols.py [outdir]     # default: samples/out

Draws RES-SAMPLE-SYM: every symbol of src/symbols.py placed once, each
with its reference designation (IEC 81346-2 letter code) and the number
of the symbol in IS 12032 / IEC 617 printed under it, so the sheet can be
held against the standard's own figures; an 11 x 3 switching matrix drawn
as the crossbar selector of 09-04-12; and wires running from a unit to a
symbol's own named connection points.

There is no model behind a diagram sheet, so this sample needs no
FreeCAD: it goes through the real builder, the real value check and the
real layout check, and is plotted with the real harness.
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
import symbols as sy               # noqa: E402
import verify                      # noqa: E402
import widen_template              # noqa: E402

DRG_NO = "RES-SAMPLE-SYM"

# the reference designation each symbol is given on this sheet: the
# letter code of IEC 81346-2 for what the symbol is (X a terminal or
# connector, W a conductor, R a resistor, S a switch, K a relay, G a
# battery, Q nothing here) with a serial number
REFS = {
    "terminal": "-X1", "junction": "-W1", "junction_open": "-W2",
    "socket": "-X2", "plug": "-X3", "plug_socket": "-X4",
    "multipole": "-X5", "link": "-X6", "link_box": "-X7",
    "link_open": "-X8", "resistor": "-R1", "make_contact": "-S1",
    "break_contact": "-S2", "changeover": "-S3", "position_switch": "-S4",
    "position_switch_break": "-S5", "relay_coil": "-K1",
    "relay_coil_slow": "-K2", "earth": "-W3", "earth_protective": "-W4",
    "earth_functional": "-W5", "frame_earth": "-W6", "screen": "-W7",
    "cell": "-G1", "battery": "-G2", "crossbar": "-K3",
}
VALUES = {"resistor": "10 kOHM", "multipole": "14 WAY",
          "battery": "2 x 1.5 V"}
COLS = 7


def symbol_specs() -> list[dict]:
    """Every symbol the library draws, one to a cell, with its own
    designation and its symbol number under it."""
    out = []
    for i, kind in enumerate(sy.KINDS):
        spec = {"type": kind, "ref": REFS[kind], "at": [i // COLS, i % COLS],
                "note": sy.SYMBOLS[kind][0]}
        if kind in VALUES:
            spec["value"] = VALUES[kind]
        if kind == "multipole":
            spec["ways"] = 14
        out.append(spec)
    # the switching matrix: eleven channels by three rails, drawn as the
    # crossbar selector's own arrangement (09-04-12)
    out.append({"type": "matrix", "ref": "-K4",
                "rows": [f"CH{i + 1}" for i in range(11)],
                "cols": ["HI", "LO", "GND"],
                "at": [0, COLS], "span": [4, 1],
                "note": "09-04-12"})
    return out


SPEC = {
    "kind": "diagram",
    "drg_no": DRG_NO,
    "description": "GRAPHICAL SYMBOLS\nIS 12032 / IEC 617",
    "paper": "A2L",
    "blocks": [
        {"id": "unit", "at": [4, 0], "label": ["TEST SET", "-A1"]},
    ],
    "symbols": symbol_specs(),
    "connectors": [
        # a wire ending on a symbol's own connection point
        {"from": "unit", "to": "-X1.a", "arrow": "none", "label": "L1"},
        {"from": "unit", "to": "-R1.a", "arrow": "none", "label": "L2"},
    ],
    "panels": [
        {"at": "bottom", "heading": "NOTES ON THE SYMBOLS", "items": [
            "EACH SYMBOL IS DRAWN TO THE FIGURE OF ITS OWN STANDARD; THE "
            "NUMBER UNDER IT IS THE IS 12032 PART AND SYMBOL NUMBER, "
            "WHICH IS THE IEC 617 NUMBER AS WELL.",
            "THE MATRIX IS THE CROSSBAR SELECTOR OF 09-04-12. NO "
            "CROSSPOINT OR SWITCHING-MATRIX SYMBOL IS DEFINED BY THE "
            "STANDARD; THE N x M ARRANGEMENT IS THE DESIGNER'S OWN.",
            "A CROSSING CARRIES NO DOT: A DOT IS 03-02-01, A CONNECTION "
            "OF CONDUCTORS, WHICH A MATRIX DOES NOT HAVE UNTIL IT IS "
            "OPERATED.",
        ]},
    ],
    "fab_notes": [
        "THIS SHEET IS A SYMBOL LIBRARY, NOT A CIRCUIT.",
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
        "templates": {"A2L": str(template)},
        "diagram_sheets": [SPEC],
    }


def build(outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    tpl = outdir / "template_a2l.musa"
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A2", "landscape")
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
    rep = info["report"]
    print(f"{info['musa']}  {info['paper']} {info['orientation']}  "
          f"({rep['symbols']} symbols, {rep['blocks']} blocks, "
          f"{rep['connectors']} connectors; "
          f"unresolved={info['layout']['unresolved']})")
    if info["layout"]["unresolved"]:
        common.die(f"sample layout unresolved: {info['layout']['unresolved']}")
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
