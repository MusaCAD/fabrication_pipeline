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


def scene_jobs(m: dict, out_dir: Path = RENDER_DIR,
               places: dict = None) -> list[dict]:
    """Every scene of every RENDER SHEET (issue #83), with the picture
    size its box on the sheet asks for: [{key, out_dir, models, size, box,
    scene}], in manifest order. `places` maps a sheet's place in the
    manifest to the box chosen for it (choose_places); without one, the
    sheet's own `box` or the band."""
    import render
    jobs = []
    for n, spec in enumerate(render.sheets(m)):
        place = (places or {}).get(n) or spec.get("box") or "band"
        geom = draw.render_geometry(m, spec, place)
        for k, (sc, (box, _cap)) in enumerate(zip(spec["scenes"],
                                                  geom["boxes"])):
            jobs.append({
                "key": render.stem(spec, k), "out_dir": str(out_dir),
                "models": [dict(md, document=str(render.document_path(
                    m, md["document"]))) for md in sc["models"]],
                "cut": sc.get("cut"), "sheet": n, "box": place,
                "size": render.pixels(box, geom["mm"]), "scene": sc})
    return jobs


def placed_instances(index: list, sc: dict) -> tuple:
    """(the scene's instances where the picture shows them, the bounds of
    what it shows). AN EXPLODED VIEW (issue #84) puts each part a stated
    offset away from where it is assembled; everything after this — the
    framing, the labels, the arrows — reads the parts from here."""
    import render
    out, bounds = [], None
    for inst in index:
        d = render.explode_shift(sc, inst)
        b = inst["bbox"]
        b = [b[0] + d[0], b[1] + d[1], b[2] + d[2],
             b[3] + d[0], b[4] + d[1], b[5] + d[2]]
        out.append(dict(inst, shift=list(d), bbox=b))
        if render.look(sc, inst)["opacity"] <= 0.0:
            continue
        bounds = b if bounds is None else [
            min(bounds[0], b[0]), min(bounds[1], b[1]), min(bounds[2], b[2]),
            max(bounds[3], b[3]), max(bounds[4], b[4]), max(bounds[5], b[5])]
    return out, bounds


def choose_places(m: dict, jobs: list, out_dir: Path) -> dict:
    """Where each render sheet's pictures print BIGGEST (issue #90): the
    band above the title block or the column beside it, from the scenes'
    own bounds — which are known only once FreeCAD has meshed them — and
    cameras. A tall exploded stack in the full-width band printed at a
    third of the size the sheet had room for."""
    import render
    out = {}
    for n, spec in enumerate(render.sheets(m)):
        mine = [j for j in jobs if j["sheet"] == n]
        bounds = [placed_instances(read_json(
            out_dir / f"{j['key']}.json")["instances"], j["scene"])[1]
            for j in mine]
        if any(b is None for b in bounds):
            continue                       # render_scene names that one
        out[n] = render.best_box(spec, bounds, draw.render_places(m, spec))
    return out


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
    index, bounds = placed_instances(index, sc)
    w, h = job["size"]
    pl = pv.Plotter(off_screen=True, window_size=(w, h),
                    lighting="three lights")
    pl.set_background("white")
    see_through = False
    for inst in index:
        mesh = pv.read(inst["stl"])
        if any(inst.get("shift") or ()):
            mesh = mesh.translate(inst["shift"], inplace=False)
        lk = render.look(sc, inst)
        if lk["opacity"] <= 0.0:
            continue
        see_through |= lk["opacity"] < 1.0
        pl.add_mesh(mesh, color=lk["colour"], opacity=lk["opacity"],
                    smooth_shading=False, specular=0.4, specular_power=12,
                    diffuse=0.9, ambient=0.25)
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
            "box": job.get("box") or "band",
            "instances": [{k: v for k, v in i.items() if k != "stl"}
                          for i in index]}
    if sc.get("labels") or sc.get("arrows"):
        meta.update(label_anchors(sc, index, (w, h), fr, span))
    common_write = __import__("common").write_json
    common_write(out_dir / f"{job['key']}.camera.json", meta)
    return meta


GRID_PX = 8           # the cell the picture's empty background is mapped in


def _id_colour(i: int):
    """A flat colour that names instance i in an ID pass — never white,
    which is the background."""
    n = i + 1
    return (n & 255, (n >> 8) & 255, 17)


def _id_pass(sc, index, size, fr, span, see_through: bool):
    """(ids, depth): which instance each pixel shows (-1 for background)
    and how far the camera is from it, in a pass with no lighting and
    every part one flat colour of its own. With `see_through`, a part
    the picture draws see-through is drawn here as a part like any other;
    without, it is left out, so it hides nothing."""
    import numpy as np
    import pyvista as pv
    import render
    w, h = size
    pl = pv.Plotter(off_screen=True, window_size=(w, h))
    pl.set_background("white")
    try:
        pl.disable_anti_aliasing()
    except Exception:            # noqa: BLE001 — older pyvista: none to off
        pass
    for i, inst in enumerate(index):
        lk = render.look(sc, inst)
        if lk["opacity"] <= 0.0 or (lk["opacity"] < 1.0
                                    and not see_through):
            continue
        r, g, b = _id_colour(i)
        mesh = pv.read(inst["stl"])
        if any(inst.get("shift") or ()):
            mesh = mesh.translate(inst["shift"], inplace=False)
        pl.add_mesh(mesh, color=(r / 255.0, g / 255.0, b / 255.0),
                    lighting=False, smooth_shading=False)
    pl.enable_parallel_projection()
    cam = pl.camera
    cam.focal_point = fr["centre"]
    cam.position = tuple(c + span * 4.0 * d
                         for c, d in zip(fr["centre"], fr["dir"]))
    cam.up = fr["up"]
    cam.parallel_scale = fr["scale"]
    pl.reset_camera_clipping_range()
    img = pl.screenshot(None, return_img=True).astype(int)
    depth = pl.get_image_depth(fill_value=np.nan)
    pl.close()
    code = img[:, :, 0] + 256 * img[:, :, 1]
    ids = np.where((img[:, :, 2] == 17) & (code > 0), code - 1, -1)
    return ids, depth


def _along_uv(p0, p1, other, size, gap_px=24.0) -> bool:
    """Whether an arrow from p0 to p1 (picture fractions) would lie along
    an arrow already placed: parallel, less than `gap_px` apart, and
    overlapping in extent."""
    w, h = size
    a = (p0[0] * w, p0[1] * h)
    b = (p1[0] * w, p1[1] * h)
    c = (other["u0"] * w, other["v0"] * h)
    d = (other["u1"] * w, other["v1"] * h)
    ux, uy = b[0] - a[0], b[1] - a[1]
    ln = (ux * ux + uy * uy) ** 0.5
    vx, vy = d[0] - c[0], d[1] - c[1]
    lm = (vx * vx + vy * vy) ** 0.5
    if ln < 1e-9 or lm < 1e-9:
        return False
    if abs(ux * vy - uy * vx) / (ln * lm) > 0.05:
        return False                       # not parallel
    off = abs((c[0] - a[0]) * uy - (c[1] - a[1]) * ux) / ln
    if off >= gap_px:
        return False
    t = [((q[0] - a[0]) * ux + (q[1] - a[1]) * uy) / ln for q in (c, d)]
    return min(max(t), ln) - max(min(t), 0.0) > 0.0


def label_anchors(sc, index, size, fr, span) -> dict:
    """Where each LABEL of a scene points (issue #86), as (u, v) on the
    picture, and whether the reader can SEE that point; and a map of the
    picture's empty background, which is where a label may stand.

    A label naming a part points at that part's VISIBLE centroid — the
    middle of the pixels it shows, moved onto the nearest of them, so the
    leader lands on the part and not beside it. A label at a 3D point is
    visible where nothing nearer the camera covers it. A part drawn
    see-through hides nothing; a label naming one points at what of it
    is in front."""
    import numpy as np
    import render
    w, h = size
    solid_ids, depth = _id_pass(sc, index, size, fr, span, False)
    all_ids, _d = _id_pass(sc, index, size, fr, span, True)
    eye = tuple(c + span * 4.0 * d for c, d in zip(fr["centre"], fr["dir"]))
    out = []
    for lb in sc.get("labels") or []:
        rec = {"text": lb["text"], "u": 0.5, "v": 0.5, "visible": False,
               "why": ""}
        if lb.get("at") is not None:
            p = lb["at"]
            u, v = render.image_point(fr, p)
            rec.update(u=u, v=v)
            col, row = int(u * w), int((1.0 - v) * h)
            if not (0 <= col < w and 0 <= row < h):
                rec["why"] = "it falls outside the picture"
            elif solid_ids[row, col] < 0:
                rec["visible"] = True
            else:
                mine = sum((e - q) * d for e, q, d in zip(eye, p, fr["dir"]))
                surf = -float(depth[row, col])
                tol = max(fr["scale"] * 0.01, 0.2)
                rec["visible"] = mine <= surf + tol
                if not rec["visible"]:
                    rec["why"] = (f"the point is behind "
                                  f"{index[int(solid_ids[row, col])]['label']}")
            out.append(rec)
            continue
        mine = [i for i, inst in enumerate(index) if render.matches(lb, inst)]
        if not mine:
            rec["why"] = "it names no part of this scene"
            out.append(rec)
            continue
        clear = all(render.look(sc, index[i])["opacity"] < 1.0 for i in mine)
        ids = all_ids if clear else solid_ids
        rows, cols = np.nonzero(np.isin(ids, mine))
        if len(rows) == 0:
            b = [index[i]["bbox"] for i in mine]
            cen = ((min(x[0] for x in b) + max(x[3] for x in b)) / 2.0,
                   (min(x[1] for x in b) + max(x[4] for x in b)) / 2.0,
                   (min(x[2] for x in b) + max(x[5] for x in b)) / 2.0)
            u, v = render.image_point(fr, cen)
            rec.update(u=u, v=v,
                       why="no pixel of it is in sight: another part "
                           "covers it")
            out.append(rec)
            continue
        cr, cc = rows.mean(), cols.mean()
        k = int(((rows - cr) ** 2 + (cols - cc) ** 2).argmin())
        rec.update(u=(cols[k] + 0.5) / w, v=1.0 - (rows[k] + 0.5) / h,
                   visible=True)
        out.append(rec)
    # THE MOTION ARROWS (issue #84): one stated by its two points is
    # projected as it stands; one for a part starts ON that part — on
    # what of it is in sight — and runs as far, and the way, the part
    # moves to go home: its explode offset, reversed, through the same
    # camera
    arrows = []
    for a in sc.get("arrows") or []:
        rec = {"u0": 0.5, "v0": 0.5, "u1": 0.5, "v1": 0.5,
               "visible": True, "why": ""}
        if a.get("from") is not None:
            rec["u0"], rec["v0"] = render.image_point(fr, a["from"])
            rec["u1"], rec["v1"] = render.image_point(fr, a["to"])
            arrows.append(rec)
            continue
        sel = {k: a[k] for k in render.MATCH_KEYS if k in a}
        mine = [i for i, inst in enumerate(index)
                if render.matches(sel, inst)]
        if not mine:
            rec.update(visible=False, why="it names no part of this scene")
            arrows.append(rec)
            continue
        d = index[mine[0]]["shift"]
        # a part drawn SEE-THROUGH is in sight, as it is for a label
        # (issue #91): the pass without it has no pixel of it at all, and
        # an arrow on a guard in plain view was refused as hidden. It
        # starts where the guard alone is seen, if it is anywhere: over a
        # part showing through it, it would read as that part's arrow
        clear = all(render.look(sc, index[i])["opacity"] < 1.0 for i in mine)
        seen = np.isin(all_ids if clear else solid_ids, mine)
        if clear and (seen & (solid_ids < 0)).any():
            seen = seen & (solid_ids < 0)
        rows, cols = np.nonzero(seen)
        b = index[mine[0]]["bbox"]
        cen = ((b[0] + b[3]) / 2.0, (b[1] + b[4]) / 2.0, (b[2] + b[5]) / 2.0)
        u0, v0 = render.image_point(fr, cen)
        if len(rows):
            cr, cc = rows.mean(), cols.mean()
            k = int(((rows - cr) ** 2 + (cols - cc) ** 2).argmin())
            u0, v0 = (cols[k] + 0.5) / w, 1.0 - (rows[k] + 0.5) / h
        else:
            rec.update(visible=False,
                       why="no pixel of the part is in sight")
        home = tuple(c - x for c, x in zip(cen, d))
        hu, hv = render.image_point(fr, home)
        cu, cv = render.image_point(fr, cen)
        du, dv = hu - cu, hv - cv
        # parts that move along ONE axis — a stack, a pin in a bore —
        # would put every arrow on the same line, which prints as one
        # line: an arrow that would lie along one already placed starts
        # elsewhere on its own part, across its width
        if len(rows):
            starts = [(u0, v0)]
            row = int(round(cr))
            band = cols[np.abs(rows - row) <= 2]
            if len(band):
                lo, hi = band.min(), band.max()
                for f in (0.3, 0.7, 0.15, 0.85):
                    starts.append(((lo + f * (hi - lo) + 0.5) / w,
                                   1.0 - (row + 0.5) / h))
            for su, sv in starts:
                if not any(_along_uv((su, sv), (su + du, sv + dv), a2,
                                     (w, h)) for a2 in arrows):
                    u0, v0 = su, sv
                    break
        rec.update(u0=u0, v0=v0, u1=u0 + du, v1=v0 + dv)
        arrows.append(rec)
    occ = all_ids >= 0
    grid = []
    for r0 in range(0, h, GRID_PX):
        grid.append("".join("1" if occ[r0:r0 + GRID_PX,
                                       c0:c0 + GRID_PX].any() else "0"
                            for c0 in range(0, w, GRID_PX)))
    return {"labels": out, "arrows": arrows,
            "grid": {"cell": GRID_PX, "rows": grid}}


def render_sheets(m: dict, out_dir: Path = RENDER_DIR) -> list[Path]:
    """Every render sheet's pictures: the meshes from FreeCAD, then the
    renders. Returns the PNGs."""
    jobs = scene_jobs(m, out_dir)
    if not jobs:
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    out = run_freecad(FC_SCENE, *[{k: v for k, v in j.items()
                                   if k in ("key", "out_dir", "models",
                                            "cut")}
                                  for j in jobs], timeout=900)
    if out.count("SCENE_OK") != len(jobs):
        die(f"scene export incomplete:\n{out[-1500:]}")
    # the bounds are known now, so each sheet's pictures go where they
    # print biggest (issue #90)
    jobs = scene_jobs(m, out_dir, choose_places(m, jobs, out_dir))
    pngs = []
    for job in jobs:
        render_scene(job)
        pngs.append(out_dir / f"{job['key']}.png")
        print(f"render: {job['key']}.png  {job['size'][0]} x "
              f"{job['size'][1]} px, in the {job['box']}")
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
