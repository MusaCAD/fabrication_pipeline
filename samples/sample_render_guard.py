# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A see-through guard lifted off, and labels close together — issue #91.

    python3 samples/sample_render_guard.py [outdir]   # default: samples/out

Locks, renders, draws and exports RES-SAMPLE-RGRD: the test unit with
its 25 % guard exploded along Z and an arrow showing it going back on,
beside the turned assembly, with seven labels, several of whose anchors
lie close together. The guard's arrow was refused as starting on a part
"no pixel of which is in sight", though it is in plain view; and labels
this close were placed where the sheet's own check then failed them —
too near on one line, stacked too tight, or with one's words across
another's leader.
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

DRG_NO = "RES-SAMPLE-RGRD"

LABELS = [
    {"text": "GUARD LIFTS OFF", "instance": "GUARD"},
    {"text": "POST", "part": "post"},
    {"text": "POST TOP", "at": [50, 30, 49]},
    {"text": "BASE PLATE", "part": "base"},
    {"text": "BASE EDGE", "at": [0, 0, 5]},
    {"text": "SLEEVE", "model": "T", "part": "sleeve"},
    {"text": "PIN, PUSH FIT", "model": "T", "part": "pin"},
]


def manifest(model_dir: Path, template: Path) -> dict:
    return {
        "project": "PIPELINE SAMPLE", "drg_no_prefix": "RES-SAMPLE",
        "drawn_by": "Er. P. PRANAY", "rev": "00",
        "model_dir": str(model_dir), "assembly_file": "", "parts": [],
        "templates": {"A3L": str(template)},
        "render_sheets": [{
            "drg_no": DRG_NO, "paper": "A3L",
            "description": "TEST UNIT\nGUARD REMOVAL",
            "scenes": [{
                "caption": "THE GUARD LIFTED OFF THE UNIT",
                "models": [{"id": "U", "document": "unit.FCStd"},
                           {"id": "T", "document": "turned.FCStd",
                            "offset": [150, 30, 0]}],
                "camera": {"azimuth": -60, "elevation": 20, "zoom": 0.85},
                "colours": [
                    {"model": "T", "part": "pin", "colour": "orange"},
                    {"model": "T", "colour": "#3f9a4a"},
                    {"part": "guard", "colour": "steel", "opacity": 0.25},
                    {"part": "base", "colour": "#3a6fc4"},
                    {"part": "post", "colour": "#c8352a"}],
                "explode": [{"instance": "GUARD", "offset": [0, 0, 70]}],
                "arrows": [{"instance": "GUARD"}],
                "labels": LABELS}]}],
    }


def run(outdir: Path, do_export: bool = True) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    mdir = sr.models(outdir)
    tpl = outdir / "template_a3l.musa"
    import widen_template
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "landscape")
    return sr.run(outdir, manifest(mdir, tpl), do_export)


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    got = run(outdir / "render_guard")
    meta = got["sheets"]
    if not (meta["values_ok"] and meta["layout_ok"]):
        common.die("the sample does not pass its own checks: "
                   f"{meta['sheets'][0]['layout_faults']}")
    print("values and layout: clean — seven labels, and an arrow on a "
          "see-through guard")
    print(f"drawing: {got['pdf'] / (DRG_NO + '.pdf')}")


if __name__ == "__main__":
    main()
