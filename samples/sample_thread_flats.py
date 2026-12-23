# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample ASSEMBLY sheet of bought-in parts whose threads have
something else in their band — issue #106.

    python3 samples/sample_thread_flats.py [outdir]  # default: samples/out

Draws RES-SAMPLE-DCUT at 2:1: a panel connector's threaded body through
a panel, its flange on the front face and a slotted round nut on the
back, both threads modelled as real helices (PartDesign
SubtractiveHelix). The body is a double-D — one flat under the thread's
root, one inside its band — with a round relief groove the thread runs
out into and a sealing groove with a round floor; the nut's slot runs
through its thread. A blank that fills the band all the way round would
fill every one of those, so v0.54.2 refused both parts and projected
them as modelled. Seen from the flange side, the turns of both helices
lay behind the flange and the panel, and their hidden edges printed as a
solid black ring over the front view. Each is now drawn as its blank
with the flats, the grooves and the slot kept (src/fc_threads.py,
blank_kept), and /draw says so for each.

It needs FreeCAD: samples/make_thread_model.py builds the model,
fc_analyse reads it, draw.run_projections projects it, the real composer
(draw.build_assembly_sheet) draws it, and both checks read it back —
the layout check's `hidden-lines-solid` among them, which reads the
sheet v0.54.2 drew as a fault.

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

DRG_NO = "RES-SAMPLE-DCUT"

PARTS = [("01", "panel", "FRONT PANEL", "AL 5052-H32", 1, "-"),
         ("02", "dcut", "PANEL CONNECTOR BODY M10 X 1", "BRASS, NI PLATED",
          1, "SUPPLIER"),
         ("03", "slotted_nut", "SLOTTED ROUND NUT M10 X 1", "BRASS", 1,
          "DIN 546")]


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
    apath = outdir / "sample_dcut_analysis.json"
    if not apath.exists():
        common.run_freecad(ROOT / "src" / "fc_analyse.py",
                           str(Path(meta["panel_assembly"]).parent),
                           "panel_connector.FCStd", str(apath), timeout=900)
    return apath


def manifest(meta: dict, apath: Path) -> dict:
    """The locked manifest the sheet is drawn from — the real schema."""
    mdir = Path(meta["panel_assembly"]).parent
    return {
        "locked": True, "project": "PIPELINE SAMPLE",
        "drg_no_prefix": "RES-SAMPLE", "drawn_by": "Er. P. PRANAY",
        "rev": "00", "model_dir": str(mdir),
        "assembly_file": meta["panel_assembly"],
        "_analysis_path": str(apath),
        "parts": [{"part_id": pid, "file": meta["parts"][stem],
                   "description": desc,
                   "drg_no": std if std != "-" else f"{DRG_NO}-{pid}",
                   "material": mat, "qty": qty, "scale": "2:1",
                   "front_view": "-Z", "weight": "-", "sheet": False,
                   "section": {"enabled": False}}
                  for pid, stem, desc, mat, qty, std in PARTS],
        "assembly_sheet": {
            "enabled": True, "description": "PANEL CONNECTOR, MOUNTED",
            "drg_no": DRG_NO, "front_view": "-Z", "scale": "2:1",
            "balloons": True, "pictorial": False,
            # seen from the flange side, cut through the connector's axis
            "section": {"enabled": True, "projection": "below",
                        "label": "A"}},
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
            "notes": notes, "meta": meta, "analysis": analysis}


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
    info = build(outdir / "dcut")
    lay, ctx = info["layout"], info["ctx"]
    values, live = check(info)
    said = (list(lay["unresolved"]) + list(lay.get("faults") or [])
            + verify.report(values) + layout_check.report(live))
    print(f"{info['musa']}  ({len(said)} faults)")
    for line in said:
        print(f"  fault: {line}")
    for line in info["notes"]:
        print(f"  projection: {line}")
    if common.MUSA_PLOT.exists():
        pdf = outdir / "dcut" / f"{DRG_NO}.pdf"
        num, den = draw.parse_scale(info["manifest"]["assembly_sheet"]
                                    ["scale"])
        res = common.run_musa_plot(info["musa"], pdf, scale=(num, den),
                                   window=ctx.window, paper=ctx.paper,
                                   orientation=ctx.orientation)
        print(f"{pdf}  {res['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")
    said += [f"projection warning: {w}" for w in info["warnings"]]
    blanked = {n.split(": ")[1] for n in info["notes"]
               if n.endswith("drawn as its blank")}
    if not any(b.startswith("BODY") for b in blanked) \
            or not any(b.startswith("NUT") for b in blanked):
        said.append(f"the body and the nut are not both drawn as their "
                    f"blank: {sorted(blanked)}")
    if said:
        common.die("the sample does not pass its own checks")
    print("the connector and its nut are drawn as their blanks, flats, "
          "grooves and slot kept, and the sheet is clean")


if __name__ == "__main__":
    main()
