# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Shaded isometric pictorial renders (Route B of the raster investigation:
MusaCAD has no raster records, so the PNG is stamped onto the PDF page by
tools/bin/musa_plot --stamp in the same painter session).

    python3 src/shaded.py            # renders every manifest part + assembly

FreeCAD exports STL headlessly (fc_shaded.py); pyvista renders offscreen
with a consistent iso camera and white background. Output:
output/work/shaded/<part_id>.png for a part sheet, and one per ASSEMBLY
sheet of the set, named by its tag — shaded/assembly.png for the general
arrangement, shaded/sub0.png ... for each `sub_assembly_sheets` entry
(issue #52), each a render of the document that sheet draws.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import draw  # noqa: E402  (needs the path above)
from common import MANIFESTS_DIR, SCRATCH_DIR, die, read_json, run_freecad

FC_SHADED = Path(__file__).resolve().parent / "fc_shaded.py"
SHADED_DIR = SCRATCH_DIR / "shaded"


SIZE = 700          # square render window; the stamp letterboxes it
FILL = 0.86         # target: longest content side / frame, leaving a margin


def _content_fill(img) -> float:
    """Longest side of the rendered silhouette / frame size. Measured from
    the pixels, so it is right for any part shape."""
    ink = img.astype(int).sum(axis=2) < 720
    ys, xs = ink.nonzero()
    if len(xs) == 0:
        return 0.0
    return max(xs.max() - xs.min() + 1, ys.max() - ys.min() + 1) / img.shape[1]


def render_png(stl: Path, png: Path) -> None:
    """Shaded iso view, framed by MEASUREMENT: the fixed zoom used to clip
    long parts against the window edge (round-7 DEF-B). Render, measure the
    silhouette, correct the zoom, repeat until the part sits inside the
    frame with a margin."""
    import pyvista as pv
    pv.OFF_SCREEN = True
    mesh = pv.read(str(stl))
    pl = pv.Plotter(off_screen=True, window_size=(SIZE, SIZE),
                    lighting="three lights")
    pl.add_mesh(mesh, color="#9aa4b0", smooth_shading=False,
                specular=0.4, specular_power=12,
                diffuse=0.9, ambient=0.25)
    pl.set_background("white")
    pl.camera_position = "iso"
    # parallel projection: a true isometric (matching the sheet caption) and,
    # for the framing loop, a zoom that is exactly linear in the silhouette
    # size, so one correction step converges
    pl.enable_parallel_projection()
    # NB: camera.zoom() does not stick through Plotter.screenshot() in
    # pyvista 0.48 — set parallel_scale (the view half-height) directly and
    # re-render. Under a parallel projection the silhouette size is exactly
    # inversely proportional to it, so one correction lands on target.
    for _ in range(3):
        fill = _content_fill(pl.screenshot(None, return_img=True))
        if fill <= 0.0 or abs(fill - FILL) <= 0.01:
            break
        pl.camera.parallel_scale = pl.camera.parallel_scale * fill / FILL
        pl.render()
    pl.screenshot(str(png))


def mesh_jobs(m: dict) -> list[dict]:
    """One mesh job per sheet that carries a pictorial, by its own stem."""
    jobs = [{"file": part["file"], "assembly": False,
             "out": str(SHADED_DIR / f"{part['part_id']}.stl")}
            for part in m.get("parts") or [] if part.get("sheet", True)]
    # ONE RENDER PER ASSEMBLY SHEET (issue #52): the general arrangement
    # shows the whole product, and every sub_assembly_sheets entry shows
    # the document IT draws, seen the same way. One render for the lot
    # stamped the whole float on a sheet of one of its sub-assemblies,
    # which is not what that sheet is a drawing of. The stem is the
    # sheet's own tag (draw.assembly_sheets: "assembly", "sub0", ...),
    # which is what draw.py stamps and /export plots.
    for asm, tag, doc in draw.assembly_sheets(m):
        if not (asm and asm.get("enabled", True)) or not doc:
            continue
        jobs.append({"file": doc, "assembly": True,
                     "out": str(SHADED_DIR / f"{tag}.stl")})
    return jobs


# ------------------------------------------------------ render sheets

RENDER_DIR = SCRATCH_DIR / "render"
FC_SCENE = Path(__file__).resolve().parent / "fc_scene.py"


def scene_jobs(m: dict, out_dir: Path = RENDER_DIR) -> list[dict]:
    """Every scene of every RENDER SHEET (issue #83), with the picture
    size its box on the sheet asks for: [{key, out_dir, models, size,
    scene}], in manifest order."""
    import render
    jobs = []
    for spec in render.sheets(m):
        geom = draw.render_geometry(m, spec)
        for k, (sc, (box, _cap)) in enumerate(zip(spec["scenes"],
                                                  geom["boxes"])):
            jobs.append({
                "key": render.stem(spec, k), "out_dir": str(out_dir),
                "models": [dict(md, document=str(render.document_path(
                    m, md["document"]))) for md in sc["models"]],
                "size": render.pixels(box, geom["mm"]), "scene": sc})
    return jobs


def render_scene(job: dict) -> dict:
    """One scene, rendered to <out_dir>/<key>.png at exactly its box's
    shape, each part instance in its own colour and opacity, seen from
    the scene's own camera; and <key>.camera.json, the parallel camera
    the picture was made with (render.frame), so the sheet can project a
    3D point onto it."""
    import pyvista as pv
    import render
    pv.OFF_SCREEN = True
    out_dir = Path(job["out_dir"])
    index = read_json(out_dir / f"{job['key']}.json")["instances"]
    sc = job["scene"]
    w, h = job["size"]
    pl = pv.Plotter(off_screen=True, window_size=(w, h),
                    lighting="three lights")
    pl.set_background("white")
    see_through = False
    bounds = None
    for inst in index:
        mesh = pv.read(inst["stl"])
        lk = render.look(sc, inst)
        if lk["opacity"] <= 0.0:
            continue
        see_through |= lk["opacity"] < 1.0
        pl.add_mesh(mesh, color=lk["colour"], opacity=lk["opacity"],
                    smooth_shading=False, specular=0.4, specular_power=12,
                    diffuse=0.9, ambient=0.25)
        b = inst["bbox"]
        bounds = b if bounds is None else [
            min(bounds[0], b[0]), min(bounds[1], b[1]), min(bounds[2], b[2]),
            max(bounds[3], b[3]), max(bounds[4], b[4]), max(bounds[5], b[5])]
    if bounds is None:
        die(f"{job['key']}: the scene shows nothing")
    if see_through:
        # a see-through guard has to be drawn in the right order with
        # what is behind it, which plain z-buffering cannot do
        pl.enable_depth_peeling(number_of_peels=8)
    fr = render.frame(sc["camera"], bounds, w / float(h))
    span = max(fr["depth"], 1.0)
    pl.enable_parallel_projection()
    cam = pl.camera
    cam.focal_point = fr["centre"]
    cam.position = tuple(c + span * 4.0 * d
                         for c, d in zip(fr["centre"], fr["dir"]))
    cam.up = fr["up"]
    cam.parallel_scale = fr["scale"]
    pl.reset_camera_clipping_range()
    png = out_dir / f"{job['key']}.png"
    pl.screenshot(str(png))
    pl.close()
    meta = {"size": [w, h], "frame": fr, "bounds": bounds,
            "instances": [{k: v for k, v in i.items() if k != "stl"}
                          for i in index]}
    common_write = __import__("common").write_json
    common_write(out_dir / f"{job['key']}.camera.json", meta)
    return meta


def render_sheets(m: dict, out_dir: Path = RENDER_DIR) -> list[Path]:
    """Every render sheet's pictures: the meshes from FreeCAD, then the
    renders. Returns the PNGs."""
    jobs = scene_jobs(m, out_dir)
    if not jobs:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    out = run_freecad(FC_SCENE, *[{k: v for k, v in j.items()
                                   if k in ("key", "out_dir", "models")}
                                  for j in jobs], timeout=900)
    if out.count("SCENE_OK") != len(jobs):
        die(f"scene export incomplete:\n{out[-1500:]}")
    pngs = []
    for job in jobs:
        render_scene(job)
        pngs.append(out_dir / f"{job['key']}.png")
        print(f"render: {job['key']}.png  {job['size'][0]} x "
              f"{job['size'][1]} px")
    return pngs


def main() -> None:
    m = read_json(MANIFESTS_DIR / "manifest.json")
    if m.get("template"):
        import musa_writer as mw
        mw.use_template(mw.resolve_template(m["template"]))
    SHADED_DIR.mkdir(parents=True, exist_ok=True)
    # the render sheets' pictures (issue #83) come first: /draw lays the
    # sheet out round them and projects onto them
    render_sheets(m)
    jobs = mesh_jobs(m)
    if not jobs:
        print(f"renders in {RENDER_DIR}")
        return
    out = run_freecad(FC_SHADED, *jobs, timeout=600)
    if out.count("MESH_OK") != len(jobs):
        die(f"mesh export incomplete:\n{out[-1500:]}")
    for job in jobs:
        stl = Path(job["out"])
        png = stl.with_suffix(".png")
        render_png(stl, png)
        print(f"shaded: {png.name}")
    print(f"renders in {SHADED_DIR}")


if __name__ == "__main__":
    main()
