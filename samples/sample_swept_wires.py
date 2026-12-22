# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample ASSEMBLY sheet with ROUTED WIRES — issue #96.

    python3 samples/sample_swept_wires.py [outdir]   # default: samples/out

Draws RES-SAMPLE-WIRE, a terminal base with a connector on a pillar and
two hook-up wires swept from the base up into the connector, each with
two rounded bends: the front view and a horizontal section below it, the
wires left whole in the cut (`not_sectioned`), as a wire is drawn.

One bend of wire 04 is the face issue #96 was filed for — a torus whose v
range starts part way round, which OCC cannot convert to a B-spline — so
the general arrangement used to die in fc_project with
Convert_TorusToBSplineSurface. Unlike the synthesised assembly samples
this one needs FreeCAD: the fault is in the projection, so the sample
runs the real ones. samples/make_wire_model.py builds the model,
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

DRG_NO = "RES-SAMPLE-WIRE"

PARTS = [("01", "base", "TERMINAL BASE", "PA66 GF30"),
         ("02", "pillar", "STANDOFF", "PA66 GF30"),
         ("03", "connector", "CONNECTOR HOUSING", "PBT"),
         ("04", "wire_a", "HOOK-UP WIRE, RED", "PTFE / AG CU"),
         ("05", "wire_b", "HOOK-UP WIRE, BLACK", "PTFE / AG CU")]


def models(outdir: Path) -> dict:
    """Build the documents (idempotent) and read back where they are."""
    mdir = outdir / "models"
    meta = mdir / "wire_models.json"
    if not meta.exists():
        common.run_freecad(ROOT / "samples" / "make_wire_model.py",
                           str(mdir), timeout=600)
    return json.loads(meta.read_text())


def analyse(meta: dict, outdir: Path) -> Path:
    """The real analysis of the assembly, as /analyse reads it."""
    apath = outdir / "sample_wire_analysis.json"
    if not apath.exists():
        common.run_freecad(ROOT / "src" / "fc_analyse.py",
                           str(Path(meta["assembly"]).parent),
                           "harness.FCStd", str(apath), timeout=900)
    return apath


def manifest(meta: dict, apath: Path) -> dict:
    """The locked manifest the sheet is drawn from — the real schema."""
    mdir = Path(meta["assembly"]).parent
    return {
        "locked": True, "project": "PIPELINE SAMPLE",
        "drg_no_prefix": "RES-SAMPLE", "drawn_by": "Er. P. PRANAY",
        "rev": "00", "model_dir": str(mdir),
        "assembly_file": meta["assembly"], "_analysis_path": str(apath),
        "parts": [{"part_id": pid, "file": meta["parts"][stem],
                   "description": desc, "drg_no": f"{DRG_NO}-{pid}",
                   "material": mat, "qty": 1, "scale": "2:1",
                   "front_view": "+Y", "weight": "-", "sheet": False,
                   "section": {"enabled": False}}
                  for pid, stem, desc, mat in PARTS],
        "assembly_sheet": {
            "enabled": True, "description": "WIRED TERMINAL BASE",
            "drg_no": DRG_NO, "front_view": "+Y", "scale": "2:1",
            "balloons": True, "pictorial": False,
            # a cut across the wire legs, the wires left whole in it
            "section": {"enabled": True, "projection": "below",
                        "offset_frac": 0.55, "label": "A",
                        "not_sectioned": ["04", "05"]}},
    }


def build(outdir: Path) -> dict:
    """Project, compose and write the sheet. Returns what /draw would
    know about it."""
    outdir.mkdir(parents=True, exist_ok=True)
    meta = models(outdir)
    apath = analyse(meta, outdir)
    analysis = common.read_json(apath)
    m = manifest(meta, apath)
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
    info = build(outdir / "wires")
    lay, ctx = info["layout"], info["ctx"]
    values, live = check(info)
    said = (list(lay["unresolved"]) + list(lay.get("faults") or [])
            + verify.report(values) + layout_check.report(live))
    print(f"{info['musa']}  ({len(info['warnings'])} projection "
          f"warning(s), {len(said)} faults)")
    for line in said:
        print(f"  fault: {line}")
    if common.MUSA_PLOT.exists():
        pdf = outdir / "wires" / f"{DRG_NO}.pdf"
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
    print("both wires drawn, every bend of them, and the sheet is clean")


if __name__ == "__main__":
    main()
