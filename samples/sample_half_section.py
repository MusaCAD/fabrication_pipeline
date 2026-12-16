# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sample sheet carrying a HALF SECTION — issue #65.

    python3 samples/sample_half_section.py [outdir]   # default: samples/out

Draws RES-SAMPLE-HALF, a flanged bush: the face as the front view and,
below it, a section whose RIGHT half is cut and whose LEFT half is the
outside elevation, divided by the article's own centre line.

Unlike the other samples this one needs FreeCAD: the half cut is made by
fc_project inside it, not synthesised here — which is the whole point, as
the two halves of the view have to come from one solid or they can
disagree about where the part ends. samples/make_half_model.py builds the
model, this script runs the real projections and the real composer
(draw.build_part_sheet), then plots and checks the sheet.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import common                      # noqa: E402
import draw                        # noqa: E402
import layout_check                # noqa: E402
import musa_writer as mw           # noqa: E402
import verify                      # noqa: E402

DRG_NO = "RES-SAMPLE-HALF"
MODEL = "half_bush"

# the article, as make_half_model.py builds it
OD, BOSS_D, BORE, CBORE_D = 70.0, 40.0, 20.0, 28.0
FLANGE_T, BOSS_T, CBORE_T = 10.0, 20.0, 8.0
PCD, HOLE_D = 56.0, 7.0
HEIGHT = FLANGE_T + BOSS_T


def model(outdir: Path) -> dict:
    """Build the .FCStd (idempotent) and read back its bbox and volume."""
    meta = outdir / f"{MODEL}.json"
    if not meta.exists():
        common.run_freecad(ROOT / "samples" / "make_half_model.py",
                           str(outdir), timeout=900)
    return json.loads(meta.read_text())


def manifest(analysis_path: Path, file: str) -> dict:
    """The locked manifest this sheet is drawn from — the real schema."""
    part = {
        "part_id": "01",
        "file": file,
        "description": "FLANGED BUSH - HALF SECTION SAMPLE",
        "drg_no": DRG_NO,
        "material": "IS 2062 E250",
        "density_g_cm3": 7.85,
        "qty": 1,
        "front_view": "+Z",
        "scale": "1:1",
        # THE FEATURE: the right half of the section view is cut, the left
        # half is the outside elevation.
        "section": {"enabled": True, "projection": "below",
                    "offset_frac": 0.5, "label": "A", "half": "right"},
        "front_extent_dims": False,      # a round face: the %%c dims say it
        # every diameter is stated as a callout, as a turned part's are:
        # the face draws five concentric circles and the engine's own
        # automatic leaders would stand on top of one another
        "callouts": [
            {"view": "front", "circle_r": OD / 2.0,
             "text": "%%c70", "suppress_dia_dim": True},
            {"view": "front", "circle_r": BOSS_D / 2.0,
             "text": "%%c40", "suppress_dia_dim": True},
            {"view": "front", "circle_r": BORE / 2.0,
             "text": "%%c20 H8 THRU", "suppress_dia_dim": True},
            {"view": "front", "circle_r": HOLE_D / 2.0,
             "text": "4 X %%c7 THRU, EQUI-SPACED ON %%c56 PCD",
             "suppress_dia_dim": True},
            {"view": "front", "circle_r": CBORE_D / 2.0,
             "text": "%%c28 C'BORE 8 DEEP", "suppress_dia_dim": True},
        ],
        "center_circles": [{"view": "front", "dia": PCD}],
        "location_dims": [
            # read off the OUTSIDE half, which is what that half is for.
            # The overall height and width are the view's own extent dims.
            {"view": "section", "orient": "v", "side": "left",
             "a": [-OD / 2.0, 0.0], "b": [-OD / 2.0, FLANGE_T]},
            # ...and the counterbore depth off the cut half
            {"view": "section", "orient": "v", "side": "right",
             "a": [CBORE_D / 2.0, HEIGHT - CBORE_T],
             "b": [CBORE_D / 2.0, HEIGHT]},
        ],
        "fab_notes": [
            "HALF SECTION: LEFT HALF IS THE OUTSIDE VIEW.",
            "DEBURR ALL EDGES, 0.3 MAX.",
            "SURFACE FINISH N7 ON BORE.",
        ],
        "pictorial": False,
    }
    return {
        "locked": True,
        "project": "PIPELINE SAMPLE",
        "drg_no_prefix": "RES-SAMPLE",
        "drawn_by": "Er. P. PRANAY",
        "rev": "00",
        "model_dir": str(Path(file).parent),
        "assembly_file": "",
        "parts": [part],
        "assembly_sheet": {"enabled": False},
        "_analysis_path": str(analysis_path),
    }


def analysis(meta: dict) -> dict:
    """Just enough analysis for the title block's WEIGHT cell."""
    return {"model_dir": str(Path(meta["file"]).parent),
            "freecad_version": "1.1.1",
            "assembly": {"file": "", "document": "", "workbench": "none",
                         "instances": [], "joints": [], "issues": [],
                         "bbox_min": None, "bbox_max": None},
            "parts": [{"file": meta["file"], "document": MODEL,
                       "sketches": [], "issues": [],
                       "bodies": [{"label": "Bush", "object": "Bush",
                                   "type": "Part::Feature", "solids": 1,
                                   "faces": 0,
                                   "volume_mm3": round(meta["volume_mm3"], 3),
                                   "area_mm2": 0.0,
                                   "bbox_min": meta["bbox_min"],
                                   "bbox_max": meta["bbox_max"],
                                   "bbox_size": [
                                       meta["bbox_max"][i] - meta["bbox_min"][i]
                                       for i in range(3)],
                                   "material": None}]}]}


def project(m: dict, meta: dict, outdir: Path) -> dict:
    """The two real projections — the front view and the HALF section —
    built with the pipeline's own job functions and run inside FreeCAD."""
    part = m["parts"][0]
    jobs = [j for j in draw.collect_jobs(m) if "_defer_section" not in j]
    sec = draw.section_job(part)
    lo, hi = meta["bbox_min"], meta["bbox_max"]
    nrm = sec["section"]["plane_normal"]
    ax = max(range(3), key=lambda i: abs(nrm[i]))
    centre = [lo[i] + (hi[i] - lo[i]) * 0.5 for i in range(3)]
    frac = part["section"].get("offset_frac", 0.5)
    centre[ax] = lo[ax] + (hi[ax] - lo[ax]) * frac
    sec["section"]["plane_point"] = centre
    sec["section"]["half"] = draw.half_plane(sec, part["section"]["half"],
                                             lo, hi)
    jobs.append(sec)
    req, out = outdir / "half_req.json", outdir / "half_out.json"
    common.write_json(req, {"jobs": jobs})
    common.run_freecad(ROOT / "src" / "fc_project.py", str(req), str(out),
                       timeout=900)
    res = {}
    for j in common.read_json(out)["jobs"]:
        if "error" in j:
            common.die(f"projection {j['id']} failed: {j['error']}")
        res[j["id"]] = j
    return res


def build(outdir: Path) -> dict:
    """Write the sample sheet. Returns the sheet's metadata."""
    outdir.mkdir(parents=True, exist_ok=True)
    meta = model(outdir)
    apath = outdir / "sample_half_analysis.json"
    common.write_json(apath, analysis(meta))
    m = manifest(apath, meta["file"])
    part = m["parts"][0]
    proj = project(m, meta, outdir)
    ctx, replaced, lay = draw.build_part_sheet(m, part, proj)
    musa = outdir / f"{DRG_NO}.musa"
    musa.write_text(ctx.render())
    return {"musa": musa, "window": ctx.window, "scale": part["scale"],
            "layout": lay, "replaced": replaced, "ctx": ctx, "m": m,
            "part": part, "proj": proj}


def check(info: dict) -> tuple:
    """Both checks the pipeline runs inside /draw."""
    text = info["musa"].read_text()
    ctx = info["ctx"]
    dims = common.dump_dims(info["musa"]) if common.MUSA_PLOT.exists() else []
    tpl = [r.content.replace("\\n", "\n") for r in mw.parse_template()
           if r.kind == "MTEXT"]
    vals = verify.check_sheet(info["m"], info["part"], text, dims=dims,
                              template_texts=tpl)
    live, _waived, warn = draw.sheet_layout_check(ctx, info["musa"])
    return vals, live + warn


def plot(info: dict, pdf: Path) -> dict:
    """Plot the sample with the real harness — the call /export makes."""
    num, den = draw.parse_scale(info["scale"])
    return common.run_musa_plot(info["musa"], pdf, scale=(num, den),
                                window=info["window"])


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay = info["layout"]
    print(f"{info['musa']}  (nudges={lay['nudges']}, "
          f"unresolved={lay['unresolved']}, faults={lay['faults']})")
    if lay["unresolved"]:
        common.die(f"sample layout unresolved: {lay['unresolved']}")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        print(f"{pdf}  {plot(info, pdf)['raw']}")
        vals, lc = check(info)
        print(f"values: {verify.report(vals) or 'clean'}")
        print(f"layout: {layout_check.report(lc) or 'clean'}")
    else:
        print("harness not built (tools/build.sh) — .musa only")


if __name__ == "__main__":
    main()
