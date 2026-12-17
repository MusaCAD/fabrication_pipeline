# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A title block whose DESCRIPTION runs to three lines — issue #80.

    python3 samples/sample_titleblock.py [outdir]   # default: samples/out

Draws RES-SAMPLE-TB, a small diagram on A3 landscape (the widened title
block) whose description is three lines long. Before issue #80 the third
line printed over the REF. DRG. NO. row under it and both checks passed;
here the field is measured against the cell its own rules draw, its text
steps down until all of it fits, and the layout check reads every filled
field back against its cell.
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
import widen_template              # noqa: E402

DRG_NO = "RES-SAMPLE-TB"
DESCRIPTION = "SWITCHING RIG\nINTERCONNECTION OF THE TEST BAY\nCONCEPT"


def build(outdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    tpl = outdir / "template_a3l.musa"
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "landscape")
    spec_ = {"kind": "diagram", "drg_no": DRG_NO, "paper": "A3L",
             "description": DESCRIPTION,
             "blocks": [{"id": "a", "label": ["SUPPLY"]},
                        {"id": "b", "label": ["TEST BAY"]}],
             "connectors": [{"from": "a", "to": "b"}]}
    m = {"parts": [], "templates": {"A3L": str(tpl)},
         "diagram_sheets": [spec_]}
    spec = diagram.sheets(m)[0]
    ctx, _r, lay, _meta = draw.build_diagram_sheet(m, spec)
    musa = outdir / f"{DRG_NO}.musa"
    musa.write_text(ctx.render())
    return {"musa": musa, "ctx": ctx, "layout": lay}


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    ctx = info["ctx"]
    live, _w, _warn = draw.sheet_layout_check(ctx, info["musa"])
    for line in layout_check.report(live):
        print(f"  layout: {line}")
    for line in ctx.field_overflow:
        print(f"  title block: {line}")
    if live or ctx.field_overflow:
        common.die("the title block does not hold its fields")
    print("title block: every field inside its own cell")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        res = common.run_musa_plot(info["musa"], pdf, scale=(1, 1),
                                   window=ctx.window, paper=ctx.paper,
                                   orientation=ctx.orientation)
        print(f"{pdf}  {res['raw']}")


if __name__ == "__main__":
    main()
