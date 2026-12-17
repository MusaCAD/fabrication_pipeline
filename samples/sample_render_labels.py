# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A render sheet with LABELS and a MARKING — issue #86.

    python3 samples/sample_render_labels.py [outdir]  # default: samples/out

Draws RES-SAMPLE-RLBL on A3 landscape: the unit under its see-through
guard and, beside it, the sleeve with its pin, in ONE scene — and five
labels on the picture, each a leader from the part it names to its
words, which stand on the picture's own empty background:

  BASE PLATE, POST and GUARD (see-through) on the unit; SLEEVE and PIN
  on the turned assembly.

Each label names its part by FILE, INSTANCE or MODEL, as a colours entry
does, and points at that part's VISIBLE centroid, worked out from the
render itself, so the arrow lands on the part. The sheet also carries a
boxed marking, "CONCEPT - NOT FOR MANUFACTURE", at the top.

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

DRG_NO = "RES-SAMPLE-RLBL"

LABELS = [
    {"text": "BASE PLATE", "part": "base"},
    {"text": "POST", "part": "post"},
    {"text": "GUARD (SEE-THROUGH)", "instance": "GUARD"},
    {"text": "SLEEVE", "model": "T", "part": "sleeve"},
    {"text": "PIN", "model": "T", "part": "pin"},
]


def manifest(model_dir: Path, template: Path, labels=None) -> dict:
    return {
        "project": "PIPELINE SAMPLE", "drg_no_prefix": "RES-SAMPLE",
        "drawn_by": "Er. P. PRANAY", "rev": "00",
        "model_dir": str(model_dir), "assembly_file": "", "parts": [],
        "templates": {"A3L": str(template)},
        "render_sheets": [{
            "drg_no": DRG_NO, "paper": "A3L",
            "description": "TEST UNIT\nWHAT IS WHAT",
            "marking": "CONCEPT - NOT FOR MANUFACTURE",
            "scenes": [{
                "caption": "THE UNIT AND THE SLEEVE",
                "models": [{"id": "U", "document": "unit.FCStd"},
                           {"id": "T", "document": "turned.FCStd",
                            "offset": [150, 30, 0]}],
                "camera": {"azimuth": -60, "elevation": 22, "zoom": 0.8},
                "colours": [
                    {"model": "T", "part": "pin", "colour": "orange"},
                    {"model": "T", "colour": "#3f9a4a"},
                    {"part": "guard", "colour": "steel", "opacity": 0.3},
                    {"part": "base", "colour": "#3a6fc4"},
                    {"part": "post", "colour": "#c8352a"}],
                "labels": labels if labels is not None else LABELS}]}],
    }


def run(outdir: Path, labels=None, do_export: bool = True) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    mdir = sr.models(outdir)
    tpl = outdir / "template_a3l.musa"
    import widen_template
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "landscape")
    return sr.run(outdir, manifest(mdir, tpl, labels), do_export)


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    got = run(outdir / "render_labels")
    meta = got["sheets"]
    if not (meta["values_ok"] and meta["layout_ok"]):
        common.die("the sample does not pass its own checks")
    print("values and layout: clean — five labels, each on its part")
    print(f"drawing: {got['pdf'] / (DRG_NO + '.pdf')}")


if __name__ == "__main__":
    main()
