# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A RENDER SHEET — issue #83.

    python3 samples/sample_render.py [outdir]   # default: samples/out

Draws RES-SAMPLE-REN, a 3D picture as a sheet of its own, on A3
landscape, through the whole pipeline a project runs:

  1. samples/make_render_model.py builds real FreeCAD assemblies;
  2. the manifest's `render_sheets` states two SCENES side by side:
     the unit seen iso, its base, post and guard each in its own colour
     and the guard 25 % opaque so the parts inside it stay in sight; and
     a second scene with TWO assemblies placed apart by an offset, seen
     from a stated azimuth and elevation;
  3. the real lock (manifest.lock), src/shaded.py's render step, the
     real /draw and the real /export, which stamps each picture into its
     box and puts the sheet into the print set.

Every path it writes is under `outdir`; the manifest names no delivery
folder.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import common                      # noqa: E402
import draw                        # noqa: E402
import export                      # noqa: E402
import manifest as manifest_mod    # noqa: E402
import shaded                      # noqa: E402
import widen_template              # noqa: E402

DRG_NO = "RES-SAMPLE-REN"

SCENES = [
    {"caption": "THE UNIT UNDER ITS GUARD",
     "models": [{"id": "U", "document": "unit.FCStd"}],
     "camera": {"view": "iso"},
     "default": {"colour": "grey"},
     "colours": [
         {"part": "base", "colour": "#3a6fc4"},
         {"part": "post", "colour": "#c8352a"},
         {"instance": "GUARD", "colour": "steel", "opacity": 0.25}]},
    {"caption": "TWO ASSEMBLIES, SIDE BY SIDE",
     "models": [{"id": "U", "document": "unit.FCStd"},
                {"id": "T", "document": "turned.FCStd",
                 "offset": [150, 30, 0]}],
     "camera": {"azimuth": -60, "elevation": 25},
     "colours": [
         {"model": "T", "part": "pin", "colour": "orange"},
         {"model": "T", "colour": "#3f9a4a"},
         {"part": "guard", "colour": "steel", "opacity": 0.35},
         {"model": "U", "colour": "#9aa4b0"}]},
]


def manifest(model_dir: Path, template: Path) -> dict:
    """A model-free manifest carrying one render sheet, ready for the
    lock. The documents are named relative to model_dir."""
    return {
        "project": "PIPELINE SAMPLE", "drg_no_prefix": "RES-SAMPLE",
        "drawn_by": "Er. P. PRANAY", "rev": "00",
        "model_dir": str(model_dir), "assembly_file": "", "parts": [],
        "templates": {"A3L": str(template)},
        "render_sheets": [{
            "drg_no": DRG_NO, "paper": "A3L",
            "description": "TEST UNIT\nHOW IT GOES TOGETHER",
            "title": "THE TEST UNIT", "scenes": SCENES,
            "fab_notes": ["PICTURES ARE NOT TO SCALE."]}],
    }


def models(outdir: Path) -> Path:
    mdir = outdir / "models"
    if not (mdir / "render_models.json").exists():
        common.run_freecad(ROOT / "samples" / "make_render_model.py",
                           str(mdir), timeout=300)
    return mdir


def run(outdir: Path, man: dict = None, do_export: bool = True) -> dict:
    """Lock, render, draw and export into `outdir` (with `do_export`
    false, stop after /draw: a sheet with a fault is refused by /export,
    and a test may want to read the fault)."""
    outdir.mkdir(parents=True, exist_ok=True)
    mdir = models(outdir)
    tpl = outdir / "template_a3l.musa"
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "landscape")
    draft = outdir / "manifest_draft.json"
    draft.write_text(json.dumps(man or manifest(mdir, tpl), indent=1))
    rdir, musa, pdf = outdir / "render", outdir / "musa", outdir / "pdf"
    with mock.patch.object(manifest_mod, "MANIFESTS_DIR", outdir):
        manifest_mod.lock(draft)
    m = common.read_json(outdir / "manifest.json")
    shaded.render_sheets(m, rdir)
    with mock.patch.object(draw, "OUTPUT_MUSA_DIR", musa), \
            mock.patch.object(draw, "RENDER_DIR", rdir), \
            mock.patch.object(sys, "argv", ["draw.py", "--manifest",
                                            str(outdir / "manifest.json")]):
        draw.main()
    meta = common.read_json(musa / "sheets.json")
    if meta.get("deliver_to"):
        common.die("the sample must not deliver anywhere")
    if not do_export:
        return {"sheets": meta, "export": None, "render": rdir, "pdf": pdf,
                "manifest": m}
    with mock.patch.object(export, "OUTPUT_MUSA_DIR", musa), \
            mock.patch.object(export, "OUTPUT_PDF_DIR", pdf):
        export.main()
    return {"sheets": meta, "export": common.read_json(pdf / "export.json"),
            "render": rdir, "pdf": pdf, "manifest": m}


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    got = run(outdir / "render")
    meta = got["sheets"]
    if not (meta["values_ok"] and meta["layout_ok"]):
        common.die("the sample does not pass its own checks")
    print("values and layout: clean")
    print(f"drawing: {got['pdf'] / (DRG_NO + '.pdf')}")


if __name__ == "__main__":
    main()
