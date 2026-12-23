# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample ASSEMBLY sheet whose fasteners carry REAL threads — issue
#104.

    python3 samples/sample_thread_blanks.py [outdir]  # default: samples/out

Draws RES-SAMPLE-THREADS at 2:1: a plate clamped by two M3 socket head
cap screws and two M3 nuts, every thread modelled as a real helix
(PartDesign SubtractiveHelix), seen from the side, with a LOCAL section
(issue #45) broken out round the right-hand screw and nut, the screw
left whole in it as ISO 128-50 has a fastener. Projected as modelled, the
helices took most of a minute for two screws and two nuts and drew each
thread as a scribble of its turns; an assembly with a handful of such
fasteners and some detailed supplier models never finished. Every thread
is now drawn as its BLANK (ISO 6410-3's simplified representation: an
external thread at its major diameter, an internal one at its minor),
found by its geometry and made once per part file (src/fc_threads.py),
and /draw says so for each one.

It needs FreeCAD: samples/make_thread_model.py builds the model,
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

DRG_NO = "RES-SAMPLE-THREADS"

PARTS = [("01", "plate", "CLAMP PLATE", "AL 6061-T6", 1, "-"),
         ("02", "screw", "SOCKET HEAD CAP SCREW M3 X 16", "A2-70", 2,
          "ISO 4762"),
         ("03", "nut", "HEX NUT M3", "A2-70", 2, "ISO 4032")]
CENTRE = [12.0, 0.0]                 # the right-hand screw, front view
REGION_R = 6.0


def models(outdir: Path) -> dict:
    """Build the documents (idempotent) and read back where they are."""
    mdir = outdir / "models"
    meta = mdir / "thread_models.json"
    if not meta.exists():
        common.run_freecad(ROOT / "samples" / "make_thread_model.py",
                           str(mdir), timeout=600)
    return json.loads(meta.read_text())


def analyse(meta: dict, outdir: Path) -> Path:
    """The real analysis of the assembly, as /analyse reads it."""
    apath = outdir / "sample_threads_analysis.json"
    if not apath.exists():
        common.run_freecad(ROOT / "src" / "fc_analyse.py",
                           str(Path(meta["assembly"]).parent),
                           "screwed_plate.FCStd", str(apath), timeout=900)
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
                   "description": desc,
                   "drg_no": std if std != "-" else f"{DRG_NO}-{pid}",
                   "material": mat, "qty": qty, "scale": "2:1",
                   "front_view": "+Y", "weight": "-", "sheet": False,
                   "section": {"enabled": False}}
                  for pid, stem, desc, mat, qty, std in PARTS],
        "assembly_sheet": {
            "enabled": True, "description": "SCREWED CLAMP PLATE",
            "drg_no": DRG_NO, "front_view": "+Y", "scale": "2:1",
            "balloons": True, "pictorial": False,
            # broken out round the right-hand screw and nut, the plane
            # through their axis; the screw is not cut along its length
            "local_sections": [{"label": "L1", "center": CENTRE,
                                "radius": REGION_R, "depth_frac": 0.5,
                                "not_sectioned": ["02"]}]},
    }


def build(outdir: Path) -> dict:
    """Project, compose and write the sheet. Returns what /draw would
    know about it."""
    outdir.mkdir(parents=True, exist_ok=True)
    meta = models(outdir)
    apath = analyse(meta, outdir)
    analysis = common.read_json(apath)
    m = manifest(meta, apath)
    with mock.patch.object(draw, "SCRATCH_DIR", outdir / "work"), \
            mock.patch.object(draw, "PROJECTION_CACHE", False):
        proj = draw.run_projections(m, analysis)
    warnings = list(draw.PROJECTION_WARNINGS)
    notes = list(draw.PROJECTION_NOTES)
    ctx, _replaced, lay, report = draw.build_assembly_sheet(m, proj)[0]
    musa = outdir / f"{DRG_NO}.musa"
    musa.write_text(ctx.render())
    return {"musa": musa, "ctx": ctx, "layout": lay, "report": report,
            "manifest": m, "proj": proj, "warnings": warnings,
            "notes": notes,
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
    info = build(outdir / "threads")
    lay, ctx = info["layout"], info["ctx"]
    values, live = check(info)
    said = (list(lay["unresolved"]) + list(lay.get("faults") or [])
            + verify.report(values) + layout_check.report(live))
    print(f"{info['musa']}  ({len(said)} faults)")
    for line in said:
        print(f"  fault: {line}")
    if common.MUSA_PLOT.exists():
        pdf = outdir / "threads" / f"{DRG_NO}.pdf"
        num, den = draw.parse_scale(info["manifest"]["assembly_sheet"]
                                    ["scale"])
        res = common.run_musa_plot(info["musa"], pdf, scale=(num, den),
                                   window=ctx.window, paper=ctx.paper,
                                   orientation=ctx.orientation)
        print(f"{pdf}  {res['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")
    said += [f"projection warning: {w}" for w in info["warnings"]]
    if len(info["notes"]) < 4:
        said.append(f"only {len(info['notes'])} thread(s) drawn as a "
                    "blank, where two screws and two nuts carry one each")
    if said:
        common.die("the sample does not pass its own checks")
    print("every thread is drawn as its blank, and the sheet is clean")


if __name__ == "__main__":
    main()
