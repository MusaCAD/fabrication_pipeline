# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample ASSEMBLY sheet with a THIN SLEEVE cut in a local section —
issue #98.

    python3 samples/sample_thin_collar.py [outdir]   # default: samples/out

Draws RES-SAMPLE-COLLAR at 1:1: a housing with a sleeve PRESSED into its
bore and a shaft through the sleeve, seen end on, with a LOCAL section
(issue #45) broken out round the three and cut half way through the
housing. The sleeve's wall is 0.265 mm: cut across its axis it is a ring
0.27 mm wide whose outside edge IS the housing's bore and whose inside
edge runs 0.005 mm off the shaft's, so no view draws an edge of the
sleeve's own and the balloon can only name it by a DOT in its own cut
area (ISO 6433). cut_area_spots laid its grid over the ring's 2.2 mm box
at 0.55 mm and stepped clean over the wall, so the balloon fell back to
an edge the sleeve shares and /draw reported it; the dot now stands on
the middle of the wall.

It needs FreeCAD: samples/make_collar_model.py builds the model,
fc_analyse reads it, draw.run_projections projects it, the real composer
(draw.build_assembly_sheet) draws it, and both checks read it back.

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

import common                      # noqa: E402
import draw                        # noqa: E402
import layout_check                # noqa: E402
import musa_writer as mw           # noqa: E402
import verify                      # noqa: E402

DRG_NO = "RES-SAMPLE-COLLAR"

PARTS = [("01", "housing", "HOUSING", "AL 6061-T6"),
         ("02", "sleeve", "SLEEVE, PRESS FIT", "PHOSPHOR BRONZE"),
         ("03", "shaft", "SHAFT", "SS 304")]
CENTRE = [0.0, 0.0]                  # the three axes, in the front view
REGION_R = 6.5


def models(outdir: Path) -> dict:
    """Build the documents (idempotent) and read back where they are."""
    mdir = outdir / "models"
    meta = mdir / "collar_models.json"
    if not meta.exists():
        common.run_freecad(ROOT / "samples" / "make_collar_model.py",
                           str(mdir), timeout=600)
    return json.loads(meta.read_text())


def analyse(meta: dict, outdir: Path) -> Path:
    """The real analysis of the assembly, as /analyse reads it."""
    apath = outdir / "sample_collar_analysis.json"
    if not apath.exists():
        common.run_freecad(ROOT / "src" / "fc_analyse.py",
                           str(Path(meta["assembly"]).parent),
                           "sleeve_asm.FCStd", str(apath), timeout=900)
    return apath


def manifest(meta: dict, apath: Path, depth_frac: float = 0.5) -> dict:
    """The locked manifest the sheet is drawn from — the real schema."""
    mdir = Path(meta["assembly"]).parent
    return {
        "locked": True, "project": "PIPELINE SAMPLE",
        "drg_no_prefix": "RES-SAMPLE", "drawn_by": "Er. P. PRANAY",
        "rev": "00", "model_dir": str(mdir),
        "assembly_file": meta["assembly"], "_analysis_path": str(apath),
        "parts": [{"part_id": pid, "file": meta["parts"][stem],
                   "description": desc, "drg_no": f"{DRG_NO}-{pid}",
                   "material": mat, "qty": 1, "scale": "1:1",
                   "front_view": "+Y", "weight": "-", "sheet": False,
                   "section": {"enabled": False}}
                  for pid, stem, desc, mat in PARTS],
        "assembly_sheet": {
            "enabled": True, "description": "SLEEVED HOUSING",
            "drg_no": DRG_NO, "front_view": "+Y", "scale": "1:1",
            "balloons": True, "pictorial": False,
            # broken out round the sleeve, the plane through its wall
            "local_sections": [{"label": "L1", "center": CENTRE,
                                "radius": REGION_R, "depth_frac": depth_frac,
                                "not_sectioned": []}]},
    }


def build(outdir: Path, depth_frac: float = 0.5) -> dict:
    """Project, compose and write the sheet. Returns what /draw would
    know about it. `depth_frac` is the local section's: 0.5 cuts the
    sleeve, and one short of the housing's face misses it."""
    outdir.mkdir(parents=True, exist_ok=True)
    meta = models(outdir)
    apath = analyse(meta, outdir)
    analysis = common.read_json(apath)
    m = manifest(meta, apath, depth_frac)
    with mock.patch.object(draw, "SCRATCH_DIR", outdir / "work"):
        proj = draw.run_projections(m, analysis)
    warnings = list(draw.PROJECTION_WARNINGS)
    ctx, _replaced, lay, report = draw.build_assembly_sheet(m, proj)[0]
    musa = outdir / f"{DRG_NO}.musa"
    musa.write_text(ctx.render())
    return {"musa": musa, "ctx": ctx, "layout": lay, "report": report,
            "manifest": m, "proj": proj, "warnings": warnings,
            "meta": meta, "analysis": analysis}


def check(info: dict) -> tuple[list, list]:
    """Both checks, as /draw runs them."""
    text = info["musa"].read_text()
    tpl_texts = [r.content.replace("\\n", "\n")
                 for r in mw.parse_template() if r.kind == "MTEXT"]
    dims = common.dump_dims(info["musa"]) if common.MUSA_PLOT.exists() else []
    ana = info["analysis"]["assembly"]
    size = [hi - lo for hi, lo in zip(ana["bbox_max"], ana["bbox_min"])]
    values = verify.check_assembly(
        info["manifest"], info["manifest"]["assembly_sheet"], text, dims,
        size, tpl_texts, rows=info["report"]["parts_table"].get("cells"))
    live, _waived, _warn = draw.sheet_layout_check(info["ctx"], info["musa"])
    return values, live


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir / "collar")
    lay, ctx = info["layout"], info["ctx"]
    values, live = check(info)
    said = (list(lay["unresolved"]) + list(lay.get("faults") or [])
            + verify.report(values) + layout_check.report(live))
    print(f"{info['musa']}  ({len(said)} faults)")
    for line in said:
        print(f"  fault: {line}")
    if common.MUSA_PLOT.exists():
        pdf = outdir / "collar" / f"{DRG_NO}.pdf"
        num, den = draw.parse_scale(info["manifest"]["assembly_sheet"]
                                    ["scale"])
        res = common.run_musa_plot(info["musa"], pdf, scale=(num, den),
                                   window=ctx.window, paper=ctx.paper,
                                   orientation=ctx.orientation)
        print(f"{pdf}  {res['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")
    if said:
        common.die("the sample does not pass its own checks")
    print("the sleeve is ballooned by a dot on its own wall, and the "
          "sheet is clean")


if __name__ == "__main__":
    main()
