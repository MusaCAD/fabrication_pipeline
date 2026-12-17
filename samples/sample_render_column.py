# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A tall scene beside the title block — issue #90.

    python3 samples/sample_render_column.py [outdir]   # default: samples/out

Locks, renders, draws and exports RES-SAMPLE-RCOL: a stack exploded far
along Z — about three times as tall as it is wide — with a title, a
marking, a caption and three notes. In the full-width band above the
title block, which every render sheet used, it printed at a fraction of
the size the sheet had room for. src/shaded.py compares the two places a
picture can stand and puts this one in the column beside the title
block, the sheet's whole height, with the notes over the title block.

Prints how large the stack comes out in each place.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))
sys.path.insert(0, str(ROOT / "tools"))

import common                      # noqa: E402
import draw                        # noqa: E402
import render                      # noqa: E402
import sample_render as sr         # noqa: E402
import sample_render_explode as sx  # noqa: E402

DRG_NO = "RES-SAMPLE-RCOL"


def manifest(model_dir: Path, template: Path, box: str = None) -> dict:
    sheet = {
        "drg_no": DRG_NO, "paper": "A3L",
        "description": "STACK\nORDER OF ASSEMBLY",
        "title": "THE STACK, EXPLODED",
        "marking": "CONCEPT - NOT FOR MANUFACTURE",
        "scenes": [{
            "caption": "EXPLODED ALONG Z",
            "models": [{"id": "S", "document": "stack.FCStd"}],
            "camera": {"view": "iso"}, "colours": sx.COLOURS,
            "explode": [{"part": "spacer", "offset": [0, 0, 110]},
                        {"part": "cap", "offset": [0, 0, 220]}],
            "arrows": [{"part": "spacer"}, {"part": "cap"}],
            "labels": [{"text": "BASE PLATE", "part": "base"},
                       {"text": "SPACER", "part": "spacer"},
                       {"text": "CAP", "part": "cap"}]}],
        "fab_notes": ["PICTURE NOT TO SCALE.",
                      "SEAT THE SPACER BEFORE THE CAP.",
                      "THE CAP IS A PUSH FIT IN THE SPACER."]}
    if box:
        sheet["box"] = box
    return {
        "project": "PIPELINE SAMPLE", "drg_no_prefix": "RES-SAMPLE",
        "drawn_by": "Er. P. PRANAY", "rev": "00",
        "model_dir": str(model_dir), "assembly_file": "", "parts": [],
        "templates": {"A3L": str(template)}, "render_sheets": [sheet]}


def run(outdir: Path, do_export: bool = True, box: str = None) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    mdir = sr.models(outdir)
    tpl = outdir / "template_a3l.musa"
    import widen_template
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "landscape")
    return sr.run(outdir, manifest(mdir, tpl, box), do_export)


def printed(outdir: Path, got: dict) -> dict:
    """{place: printed mm per model mm} of the scene in each place."""
    m = common.read_json(outdir / "manifest.json")
    spec = render.sheets(m)[0]
    cam = common.read_json(got["render"]
                           / f"{render.stem(spec, 0)}.camera.json")
    return {place: render.printed_scale(spec["scenes"][0], cam["bounds"],
                                        g["boxes"][0][0]) / g["mm"](1.0)
            for place, g in draw.render_places(m, spec).items()}


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    got = run(outdir / "render_column")
    meta = got["sheets"]
    if not (meta["values_ok"] and meta["layout_ok"]):
        common.die("the sample does not pass its own checks: "
                   f"{meta['sheets'][0]['layout_faults']}")
    size = printed(outdir / "render_column", got)
    print("values and layout: clean;  the stack prints at 1:"
          f"{1 / size['band']:.1f} in the band and 1:"
          f"{1 / size['column']:.1f} in the column")
    print(f"drawing: {got['pdf'] / (DRG_NO + '.pdf')}")


if __name__ == "__main__":
    main()
