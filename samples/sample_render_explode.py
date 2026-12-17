# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""An EXPLODED VIEW with motion arrows — issue #84.

    python3 samples/sample_render_explode.py [outdir]  # default: samples/out

Draws RES-SAMPLE-REXP on A3 landscape: the three-part stack of
samples/make_render_model.py (a base plate, a spacer and a cap along Z)
twice, side by side — assembled, and EXPLODED along Z, the spacer 40 mm
and the cap 80 mm above where they sit. Two motion arrows, one per moved
part, start ON the part (on what of it is in sight) and run the way, and
as far, as it moves to go home, through the picture's own camera; three
labels name the parts and keep off the arrows.

It runs the whole pipeline through samples/sample_render.py's own
runner: the lock, src/shaded.py, /draw and /export.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))
sys.path.insert(0, str(ROOT / "tools"))

import common                      # noqa: E402
import sample_render as sr         # noqa: E402

DRG_NO = "RES-SAMPLE-REXP"

COLOURS = [{"part": "base", "colour": "#3a6fc4"},
           {"part": "spacer", "colour": "#e6c229"},
           {"part": "cap", "colour": "#c8352a"}]
EXPLODE = [{"part": "spacer", "offset": [0, 0, 40]},
           {"part": "cap", "offset": [0, 0, 80]}]


def manifest(model_dir: Path, template: Path, explode=None,
             arrows=None) -> dict:
    exp = EXPLODE if explode is None else explode
    arr = [{"part": "spacer"}, {"part": "cap"}] if arrows is None \
        else arrows
    return {
        "project": "PIPELINE SAMPLE", "drg_no_prefix": "RES-SAMPLE",
        "drawn_by": "Er. P. PRANAY", "rev": "00",
        "model_dir": str(model_dir), "assembly_file": "", "parts": [],
        "templates": {"A3L": str(template)},
        "render_sheets": [{
            "drg_no": DRG_NO, "paper": "A3L",
            "description": "STACK\nHOW IT GOES TOGETHER",
            "title": "THE STACK, ASSEMBLED AND EXPLODED",
            "scenes": [
                {"caption": "ASSEMBLED",
                 "models": [{"id": "S", "document": "stack.FCStd"}],
                 "camera": {"view": "iso"}, "colours": COLOURS},
                {"caption": "EXPLODED ALONG Z",
                 "models": [{"id": "S", "document": "stack.FCStd"}],
                 "camera": {"view": "iso", "zoom": 0.9},
                 "colours": COLOURS, "explode": exp, "arrows": arr,
                 "labels": [{"text": "BASE PLATE", "part": "base"},
                            {"text": "SPACER", "part": "spacer"},
                            {"text": "CAP", "part": "cap"}]}]}],
    }


def run(outdir: Path, do_export: bool = True, **kw) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    mdir = sr.models(outdir)
    tpl = outdir / "template_a3l.musa"
    import widen_template
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "landscape")
    return sr.run(outdir, manifest(mdir, tpl, **kw), do_export)


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    got = run(outdir / "render_explode")
    meta = got["sheets"]
    if not (meta["values_ok"] and meta["layout_ok"]):
        common.die("the sample does not pass its own checks")
    print("values and layout: clean — exploded along Z, two arrows")
    print(f"drawing: {got['pdf'] / (DRG_NO + '.pdf')}")


if __name__ == "__main__":
    main()
