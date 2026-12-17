# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A CUTAWAY render — issue #85.

    python3 samples/sample_render_cutaway.py [outdir]  # default: samples/out

Draws RES-SAMPLE-RCUT on A3 landscape: the turned assembly of
samples/make_render_model.py — a flanged sleeve with a pin through its
bore — whole, and beside it with a QUARTER taken away so the pin is seen
in its bore. The pin is kept WHOLE (`not_cut`), as a drawn section
leaves a pin uncut, and the cut faces of the sleeve are drawn in the
cut's own colour, so the reader sees at once where material was taken
away. Two labels name the parts.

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

DRG_NO = "RES-SAMPLE-RCUT"

COLOURS = [{"part": "sleeve", "colour": "#3f9a4a"},
           {"part": "pin", "colour": "orange"}]
# the quarter that faces the iso camera (from +X, -Y, +Z): x > 0 and
# y < 0, through the sleeve's own axis
QUARTER = {"planes": [{"point": [0, 0, 0], "normal": [1, 0, 0]},
                      {"point": [0, 0, 0], "normal": [0, -1, 0]}],
           "not_cut": [{"part": "pin"}]}


def manifest(model_dir: Path, template: Path, cut=None) -> dict:
    return {
        "project": "PIPELINE SAMPLE", "drg_no_prefix": "RES-SAMPLE",
        "drawn_by": "Er. P. PRANAY", "rev": "00",
        "model_dir": str(model_dir), "assembly_file": "", "parts": [],
        "templates": {"A3L": str(template)},
        "render_sheets": [{
            "drg_no": DRG_NO, "paper": "A3L",
            "description": "SLEEVE AND PIN\nCUTAWAY",
            "title": "THE PIN IN ITS SLEEVE",
            "scenes": [
                {"caption": "WHOLE",
                 "models": [{"id": "T", "document": "turned.FCStd"}],
                 "camera": {"view": "iso"}, "colours": COLOURS},
                {"caption": "A QUARTER CUT AWAY, THE PIN WHOLE",
                 "models": [{"id": "T", "document": "turned.FCStd"}],
                 "camera": {"view": "iso"}, "colours": COLOURS,
                 "cut": QUARTER if cut is None else cut,
                 "labels": [{"text": "SLEEVE (CUT)", "part": "sleeve"},
                            {"text": "PIN (WHOLE)", "part": "pin"}]}]}],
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
    got = run(outdir / "render_cutaway")
    meta = got["sheets"]
    if not (meta["values_ok"] and meta["layout_ok"]):
        common.die("the sample does not pass its own checks")
    print("values and layout: clean — a quarter cut away, the pin whole")
    print(f"drawing: {got['pdf'] / (DRG_NO + '.pdf')}")


if __name__ == "__main__":
    main()
