# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Stage 4 — /draw: generate .musa sheets from the locked manifest.

    python3 src/draw.py [--manifest manifests/manifest.json]

Per part: ONE sheet, TWO views (front, fully dimensioned; full section below
it with cutting-plane line/arrows/labels on the front view and ANSI31 hatch).
Assembly: ONE sheet with front view, balloon leaders (P.NO.) and the filled
parts table. Layout style: reference/0982_001-1.pdf.

Writes output/musa/<drg_no>.musa per sheet + output/musa/sheets.json
(metadata consumed by /export and qa-checker).
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (MANIFESTS_DIR, MUSA_PLOT, OUTPUT_MUSA_DIR,
                    SCRATCH_DIR, analysis_for, die, dump_dims, paper_key,
                    png_size, read_json, run_freecad, today, write_json)
import diagram
import render
import fc_tree
import layout_check
import musa_writer as mw
import symbols as sym
import verify
from manifest import VIEW_DIRS

FC_PROJECT = Path(__file__).resolve().parent / "fc_project.py"

# props tails beyond the default
P_HIDDEN = "0 5 255 255 255 3 25"   # explicit Hidden linetype, rest ByLayer
P_CUTLINE = layout_check.P_CUTLINE  # explicit Center linetype
P_THICK = layout_check.P_THICK      # explicit 0.5 mm lineweight


def parse_scale(s: str) -> tuple[int, int]:
    num, den = (int(x) for x in s.split(":"))
    return num, den


# ------------------------------------------------------------ projection

def table_band(ctx, rows_h):
    """The parts-table band along the bottom of the drawing area, across
    the TABLE's own columns: on a wider sheet the title block travels with
    the right edge, so the left of the drawing area is free (issue #10)."""
    x0 = max(ctx.draw_area[0], ctx.tx(ctx.fx(mw.PARTS_COLS[0][1])))
    return (x0, ctx.draw_area[1], ctx.draw_area[2],
            ctx.draw_area[1] + rows_h)


def sheet_paper(spec: dict):
    """The paper one sheet asks for: `"paper": "A3"` (portrait unless the
    name says otherwise, e.g. "A3L"), or the long form
    `{"size": "A3", "orientation": "landscape"}`. None = the set's own
    default, whatever the manifest's template is drawn on."""
    p = (spec or {}).get("paper")
    if not p:
        return None
    if isinstance(p, dict):
        return (str(p.get("size", "A4")).upper(),
                str(p.get("orientation", "portrait")))
    s = str(p).upper().replace(" ", "")
    if s.endswith(("P", "L")) and s[:-1] in ("A4", "A3", "A2"):
        return (s[:-1], "landscape" if s.endswith("L") else "portrait")
    return (s, "portrait")


def sheet_template(m: dict, spec: dict):
    """The title block one sheet draws on: the manifest's `templates` entry
    for the paper it asks for (keyed "A3L", "A4P", ...), else the set's
    default `template`. Returns (path or None, problem or None)."""
    want = sheet_paper(spec)
    default = m.get("template")
    if want is None:
        return default, None
    key = paper_key(*want)
    table = {str(k).upper(): v for k, v in (m.get("templates") or {}).items()}
    if key in table:
        return table[key], None
    # the set's own template may already be that paper
    if default is not None:
        try:
            geom = mw.template_geom(mw.resolve_template(default))
        except Exception:                               # reported elsewhere
            geom = None
        if geom and (geom["paper"], geom["orientation"]) == want:
            return default, None
    if want == mw.DEFAULT_PAPER and default is None:
        return None, None                                # the pipeline's own
    return None, (f"no template for {key}: add it to the manifest's "
                  f"\"templates\" ({key}: /abs/path/template_{key.lower()}"
                  ".musa)")


def sheet_context(m: dict, spec: dict, num, den):
    """A SheetContext on the paper this sheet asks for, with the title
    block that belongs to it (issue #10). Fails loudly: a sheet drawn on
    the wrong template is a sheet with somebody else's frame."""
    path, problem = sheet_template(m, spec)
    if problem:
        die(f"{spec.get('drg_no', spec.get('file', '?'))}: {problem}")
    tpl = mw.resolve_template(path) if path else None
    geom = mw.template_geom(tpl) if tpl else mw.template_geom()
    return mw.SheetContext(num, den, geom=geom, template=tpl)


def sheet_parts(m: dict) -> list[dict]:
    """Parts that get their own sheet. A bought-out item ("sheet": false —
    a standard fastener, say) still occupies a P.NO. row and a balloon on the
    assembly, but nobody fabricates it, so it is not drawn."""
    return [p for p in m["parts"] if p.get("sheet", True)]


# Which annotation keys carry a "view" and so belong to one view's sheet
_VIEW_KEYED = ("callouts", "location_dims", "threads", "angle_refs")


def _for_view(part: dict, keep, rename=None) -> dict:
    """A copy of `part` carrying only the annotations whose view is in
    `keep`, with those views renamed if asked.

    A split sheet must state what IT draws and nothing else: the value
    check reads the part it is given, so a sheet carrying its sibling's
    callouts in the manifest and not on the paper would be reported as
    missing them."""
    out = dict(part)
    for key in _VIEW_KEYED:
        items = part.get(key)
        if not items:
            continue
        got = []
        for it in items:
            v = it.get("view", "front")
            if v not in keep:
                continue
            got.append(dict(it, view=(rename or {}).get(v, v))
                       if rename else it)
        out[key] = got
    g = part.get("gdt")
    if g:
        out["gdt"] = {k: list(v) for k, v in g.items()}
    return out


def part_sheets(part: dict) -> list[tuple[dict, str]]:
    """One part, and the continuation sheet it asks for (issue #35).

    A sheet-metal part can run out of callout COLUMN long before it runs
    out of paper: the folded views and the developed blank are stacked on
    one sheet and share one column, and it is the blank's hole families
    that need naming. E-101 reached eleven of them, and no arrangement of
    eleven leaders reads — every spare rung is somebody else's.

    `"split": "flat"` gives the blank a sheet of its own under the SAME
    drawing number, which is what CLAUDE.md's "i OF n" has always meant:
    SHEET 1 OF 2 keeps the folded views and whatever is authored for them,
    SHEET 2 OF 2 is the blank ALONE, full height, with the callouts and
    dimensions authored for it and the bend table that belongs with it.
    Each sheet is plotted to its own PDF and the two merge back into the
    drawing's own file, exactly as a two-sheet drawing already did."""
    want = part.get("split")
    if not want:
        return [(part, "")]
    if want != "flat":
        die(f"{part['drg_no']}: \"split\": {want!r} — only \"flat\" is "
            "understood (the developed blank is the view that earns a "
            "sheet of its own)")
    if not (part.get("flat_pattern") or {}).get("enabled"):
        die(f"{part['drg_no']}: \"split\": \"flat\" but this part has no "
            "flat pattern to put on the second sheet")
    first = _for_view(part, {"front", "section", "aux", "detail"})
    first["flat_pattern"] = dict(part["flat_pattern"], enabled=False)
    if not part["section"].get("enabled") and not part.get("aux_view"):
        # nothing else would be the second view, so say so: the composer
        # takes the flat PROJECTION whenever one exists and never asks
        # whether the flat pattern is enabled
        first["_single_view"] = "front"
    first["sheet_of"] = [1, 2]
    # the blank alone: its own view becomes the sheet's only view, so the
    # annotations authored against "flat" are read as that view's
    second = _for_view(part, {"flat"}, rename={"flat": "front"})
    second["_single_view"] = "flat"
    second["section"] = {"enabled": False}
    second.pop("aux_view", None)
    second["sheet_of"] = [2, 2]
    return [(first, ""), (second, "_SH2")]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0]]


def _parallel(a, b):
    return all(abs(x) < 1e-9 for x in _cross(a, b))


def aligned_up(front_dir, front_up, aux_dir, aux_up):
    """`up` for an aux view that keeps it feature-aligned under the front view.

    An aux view is placed BELOW the front view, so the two must share the
    front's HORIZONTAL axis. The canonical `up` from VIEW_DIRS is about the
    world, not about the view it sits under: for front "+X" (horizontal = world
    Y) with aux "+Z", the canonical up put world X horizontal and world Y
    vertical, so the end view of a 0.2 mm pad rendered as a 20 mm tall hairline
    instead of a 20 mm wide edge. Rotate the aux 90 degrees when that happens,
    and leave it alone when the canonical up already shares the axis -- the
    views that were already aligned keep the exact orientation they had.
    """
    right_f = _cross(front_up, front_dir)
    if _parallel(_cross(aux_up, aux_dir), right_f):
        return aux_up                      # already shares the axis
    fixed = _cross(aux_dir, right_f)
    if all(abs(x) < 1e-9 for x in fixed):   # aux looks along the shared axis
        return aux_up                       # nothing to align to; leave it
    return [int(x) if abs(x - round(x)) < 1e-9 else x for x in fixed]


def collect_jobs(m: dict) -> list[dict]:
    jobs = []
    for part in sheet_parts(m):
        d, u = VIEW_DIRS[part["front_view"]]
        pf = part.get("project_feature")
        jobs.append({"id": f"{part['part_id']}:front", "file": part["file"],
                     "view_dir": d, "up": u, "section": None,
                     "project_feature": pf})
        if part["section"]["enabled"]:
            jobs.append({"id": f"{part['part_id']}:section",
                         "file": part["file"],
                         "_defer_section": part, })
        elif part.get("aux_view"):
            # agreed two-view deviation (e.g. end view for a plain rod):
            # a second plain projection instead of a meaningless section
            ad, au = VIEW_DIRS[part["aux_view"]]
            au = aligned_up(d, u, ad, au)
            jobs.append({"id": f"{part['part_id']}:aux", "file": part["file"],
                         "view_dir": ad, "up": au, "section": None,
                         "project_feature": pf})
        elif (part.get("flat_pattern") or {}).get("enabled"):
            # sheet metal: the second view is the developed blank, which is
            # a separate solid in the same document. A section through 2 mm
            # plate would show a hatched sliver and tell the shop nothing.
            fp = part["flat_pattern"]
            fd, fu = VIEW_DIRS[fp["view"]]
            jobs.append({"id": f"{part['part_id']}:flat", "file": part["file"],
                         "view_dir": fd, "up": fu, "section": None,
                         "project_object": fp["object"]})
    blanks = {p["file"]: p["project_feature"] for p in m["parts"]
              if p.get("project_feature")}
    for asm, tag, file in assembly_sheets(m):
        if not asm.get("enabled", True):
            continue
        if asm.get("view") == "iso":
            k = 1.0 / 3.0 ** 0.5
            d, u = [-k, -k, -k], [0, 0, 1]  # classic iso: viewer at (1,1,1)
        else:
            d, u = VIEW_DIRS[asm["front_view"]]
        jobs.append({"id": f"{tag}:front", "file": file,
                     "assembly": True, "view_dir": d, "up": u,
                     "section": None, "link_features": blanks})
        if (asm.get("section") or {}).get("enabled"):
            jobs.append({"id": f"{tag}:section", "file": file,
                         "assembly": True, "link_features": blanks,
                         "_defer_section": asm})
        for spec in asm.get("local_sections") or []:
            # a local section is the whole assembly projected along the
            # parent view's own sight with the near material removed; the
            # sheet clips it to the region (issue #45)
            jobs.append({"id": f"{tag}:{local_key(spec)}",
                         "file": file, "assembly": True,
                         "link_features": blanks,
                         "_defer_section": asm, "_local": spec})
    return jobs


def sheet_manifest(m: dict, asm: dict, analysis: dict) -> dict:
    """The manifest as ONE assembly sheet sees it (issue #46).

    Every helper on the way down reads `m["assembly_sheet"]` and
    `m["parts"]` — balloon_plan, not_shown_ids, extent_dims_spec, the
    table plan — so a sheet of the set is drawn by handing them a
    manifest whose assembly sheet is THIS one and whose parts are the
    ones its own document uses. The rest of the product's parts belong to
    the other sheets of the set: listed here they would be rows nothing
    on the sheet points at, and balloons the sheet could not place.

    The general arrangement gets the manifest itself, unchanged, so it
    draws byte for byte as it always did."""
    if asm is m.get("assembly_sheet"):
        return m
    out = dict(m)
    out["assembly_sheet"] = asm
    usage = (analysis.get("assembly") or {}).get("part_usage") or {}
    if usage:
        out["parts"] = [p for p in m.get("parts") or []
                        if p.get("file") in usage]
    return out


_ANALYSIS_CACHE: dict = {}


def sheet_analysis(m: dict, asm: dict) -> dict:
    """The analysis one assembly sheet is drawn against (issue #46).

    The general arrangement's is the manifest's own. A SUB-ASSEMBLY
    sheet's is the one /analyse wrote for that document — `"analysis"` on
    the entry — because its instance paths, its part_usage and its bbox
    are that document's own, and the cut plane and the scale are chosen
    from them. An entry that names none says so, rather than drawing a
    sub-assembly against the whole product's bbox."""
    want = asm.get("analysis") if asm is not m.get("assembly_sheet") else None
    if not want:
        return read_json(Path(m["_analysis_path"]))
    path = analysis_for(asm)
    key = str(path)
    if key not in _ANALYSIS_CACHE:
        if not path.exists():
            die(f"sub_assembly_sheets: {asm.get('drg_no') or '?'} names "
                f"analysis {want!r}, which is not there ({path}). Run "
                f"/analyse on {Path(str(asm.get('document'))).name} with "
                "--out, and name the copy it writes")
        _ANALYSIS_CACHE[key] = read_json(path)
    return _ANALYSIS_CACHE[key]


def assembly_sheets(m: dict) -> list:
    """Every assembly sheet this manifest draws, as (spec, tag, document).

    The general arrangement first, then one per `sub_assembly_sheets`
    entry (issue #46) — each a sheet of its own kind, drawn by the same
    builder against its own document and its own analysis. A manifest
    with no such list is the one sheet it always was."""
    out = []
    asm = m.get("assembly_sheet")
    if asm:
        out.append((asm, "assembly", m.get("assembly_file")))
    for i, spec in enumerate(sub_sheets(m)):
        out.append((spec, sub_tag(spec, i), sub_document(m, spec)))
    return out


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0]]


def section_basis(front_view: str, projection: str, who: str = ""):
    """(sight direction, up, plane normal) for a section of `front_view`.

    Bases are chosen so the section view stays feature-ALIGNED with the
    front view (shared sheet axis, reference style). The removed half is
    always the -sight side, so plane_normal = -sight."""
    d, u = VIEW_DIRS[front_view]
    r = cross(d, u)                          # front-view sheet right, world
    if projection == "below":                # horizontal cut line
        s, uv = u, [-x for x in d]
    elif projection == "right":              # vertical cut, view to the right
        s, uv = [-x for x in r], u
    elif projection == "left":               # vertical cut, view to the left
        s, uv = r, u
    else:
        die(f"{who}: bad section.projection {projection!r}")
    return s, uv, [-x for x in s]


# A HALF SECTION (issue #65) states which half of the SECTION VIEW is cut.
HALVES = ("left", "right", "top", "bottom")


def half_plane(job: dict, half: str, lo, hi) -> dict:
    """The symmetry plane of a half section, in world coordinates.

    The half is named in the SECTION view's own frame — its screen right
    is cross(sight, up), as fc_project.view_basis builds it — and the
    plane passes through the middle of the article, which is where a
    half section is cut. fc_project removes the material in front of the
    cutting plane on the +normal side of THIS plane only, so the same
    view shows the inside on that side and the outside on the other."""
    r = cross(job["view_dir"], job["up"])            # section view right
    uv = job["up"]
    vec = {"right": r, "left": [-x for x in r],
           "top": list(uv), "bottom": [-x for x in uv]}[half]
    return {"point": [lo[i] + (hi[i] - lo[i]) * 0.5 for i in range(3)],
            "normal": vec}


def half_cut_side(projection: str, half=None) -> int:
    """Which way along the cutting-plane LINE the cut half lies as the
    FRONT view sees it: +1, -1, or 0.

    0 means the symmetry plane is parallel to the front view's screen —
    a left/right half of a section projected below, say — so it appears
    there as an area and not as a line, and the cutting plane is drawn
    full length. Otherwise the plane stops at the article's centre line
    (ASME Y14.3 / ISO 128-50: a half section's cutting plane runs half
    way across the view, with one sight arrow)."""
    if not half:
        return 0
    if projection == "below":                 # horizontal line: the view's x
        return {"right": 1, "left": -1}.get(half, 0)
    return {"top": 1, "bottom": -1}.get(half, 0)   # vertical: the view's y


def assembly_section_job(m: dict, asm=None, tag="assembly", file=None,
                         analysis=None) -> dict:
    """The assembly sheet's own section job: the same geometry rules as a
    part's, plus the instances the section must NOT cut (shafts, screws,
    pins, O-rings — ISO 128-50), resolved from part ids to instance paths.

    `asm`/`tag`/`file`/`analysis` let a SUB-ASSEMBLY sheet ask the same
    question of its own document (issue #46)."""
    asm = asm if asm is not None else m["assembly_sheet"]
    file = file or m["assembly_file"]
    sec = asm["section"]
    s, uv, nrm = section_basis(asm["front_view"],
                               sec.get("projection", "below"),
                               f"{tag}_sheet")
    return {"id": f"{tag}:section", "file": file,
            "assembly": True, "view_dir": s, "up": uv,
            "link_features": {p["file"]: p["project_feature"]
                              for p in m["parts"]
                              if p.get("project_feature")},
            "section_exempt": not_sectioned_paths(m, None, asm, analysis),
            "section": {"plane_point": None, "plane_normal": nrm}}


def assembly_local_job(m: dict, spec: dict, asm=None, tag="assembly",
                       file=None, analysis=None) -> dict:
    """A local (broken-out) section's projection job (issue #45).

    The cutting plane is PARALLEL to the parent view's own screen, at a
    depth through the assembly, and the material between the reader and
    it is removed — which is what shows a part the views do not: a vent
    screw inside an end plug, a hinge pin in a boss, a radial screw the
    main section's one plane never passes through. The sight and the up
    vector are the parent view's, so the cut is drawn in place on it."""
    asm = asm if asm is not None else m["assembly_sheet"]
    file = file or m["assembly_file"]
    d, u = VIEW_DIRS[asm["front_view"]]
    return {"id": f"{tag}:{local_key(spec)}", "file": file,
            "assembly": True, "view_dir": d, "up": u,
            "link_features": {p["file"]: p["project_feature"]
                              for p in m["parts"]
                              if p.get("project_feature")},
            "section_exempt": not_sectioned_paths(
                m, spec.get("not_sectioned"), asm, analysis),
            # material between the viewer and the plane comes away, so the
            # normal points back out of the sheet
            "section": {"plane_point": None,
                        "plane_normal": [-x for x in d]}}


def not_sectioned_paths(m: dict, ids=None, asm=None, analysis=None) -> list:
    """Instance paths of the parts the manifest says not to cut.

    Stated as part ids (`"not_sectioned": ["02", "05"]`), because that is
    how the user thinks of them; resolved here through the analysis tree,
    so every instance of such a part is left whole however deep it sits.

    `asm` and `analysis` are the sheet's own and the analysis of the
    document it draws: a sub-assembly sheet resolves its ids in ITS tree
    (issue #46), where the paths are that document's own."""
    if asm is None:
        asm = m.get("assembly_sheet") or {}
    sec = asm.get("section") or {}
    ids = set(ids if ids is not None else sec.get("not_sectioned") or [])
    if not ids:
        return []
    files = {p["file"] for p in m["parts"] if p["part_id"] in ids}
    if analysis is None:
        analysis = read_json(Path(m["_analysis_path"]))
    return [n["path"] for n in fc_tree.flatten(analysis["assembly"]
                                               ["instances"])
            if n.get("target_file") in files]


def section_job(part: dict) -> dict:
    """Section basis per manifest section.projection (below|right|left).

    Bases are chosen so the section view stays feature-ALIGNED with the
    front view (shared sheet axis, reference style). Consequence: the sight
    direction is away from the placed view (third-angle arrows); if the
    user prefers first-angle arrow convention, flip `s` and the arrowheads
    in cutting_plane() together. The removed half is always the -sight side
    (material between the section viewer and the plane), so plane_normal =
    -s."""
    s, uv, nrm = section_basis(part["front_view"],
                               part["section"].get("projection", "below"),
                               part["part_id"])
    return {"id": f"{part['part_id']}:section", "file": part["file"],
            "project_feature": part.get("project_feature"),
            "view_dir": s, "up": uv,
            "section": {"plane_point": None,   # filled after bbox known
                        "plane_normal": nrm}}


# What fc_project had to draw another way in the last run_projections
# (issue #96): a solid whose faces OCC cannot convert to a B-spline is
# projected from its exact surfaces instead, and each one is named here,
# printed by /draw and recorded in sheets.json.
PROJECTION_WARNINGS: list = []


def projection_record(has_model: bool) -> dict:
    """What sheets.json records of the last projections: the faces drawn
    another way (issue #96), under `projection_warnings` — not a fault,
    since nothing is left out, but the record says which. Nothing at all
    where there are none, so a set that projects cleanly writes the
    sheets.json it always did."""
    rec = {}
    if has_model and PROJECTION_WARNINGS:
        rec["projection_warnings"] = list(PROJECTION_WARNINGS)
    if has_model and PROJECTION_NOTES:
        # what was drawn by convention: a modelled thread as its blank
        # (issue #104)
        rec["projection_notes"] = list(PROJECTION_NOTES)
    return rec


# HOW LONG A PROJECTION MAY TAKE (issue #104). The limit is on ONE JOB —
# one view of one sheet — and its clock starts again with each job, so a
# set of many sheets is not cut off for being many. An assembly with
# detailed bought-out parts may need more: `/draw --projection-timeout N`.
PROJECTION_TIMEOUT_S = 600
# the jobs of a pass are shared among this many FreeCAD processes at once
PROJECTION_WORKERS = 4
# a step that takes longer than this is said, with the part it was on
SLOW_STEP_S = 5.0
# what was drawn by convention rather than as modelled — a thread as its
# blank (issue #104) — printed by /draw and recorded in sheets.json
PROJECTION_NOTES: list = []
# a job whose request, model files and FreeCAD-side code are all as they
# were when it last finished is not projected again (issue #104): a run
# cut off in its section pass keeps its front views. `/draw --fresh`
# projects everything again.
PROJECTION_CACHE = True
FC_SOURCES = ("fc_project.py", "fc_tree.py", "fc_shapes.py", "fc_threads.py")


def projection_key(job: dict) -> str:
    """What a projection result depends on, short of the model files
    themselves (which the record lists and checks): the request and the
    FreeCAD-side code."""
    import hashlib
    from common import FREECAD_APPIMAGE
    h = hashlib.sha256(json.dumps(job, sort_keys=True).encode())
    for name in FC_SOURCES:
        h.update((FC_PROJECT.parent / name).read_bytes())
    h.update(str(FREECAD_APPIMAGE).encode())
    return h.hexdigest()


def projection_cache_dir() -> Path:
    return SCRATCH_DIR / "projections"


def cached_projection(job: dict):
    """The result this job had the last time it finished, or None when
    anything it was made from has changed since: the request, the code,
    or any model document that run had open (path, size, mtime)."""
    if not PROJECTION_CACHE:
        return None
    path = projection_cache_dir() / f"{projection_key(job)}.json"
    try:
        rec = read_json(path)
    except (OSError, ValueError):
        return None
    docs = rec.get("documents")
    if not docs or "result" not in rec:
        return None
    for fn, size, mtime in docs:
        try:
            st = os.stat(fn)
        except OSError:
            return None
        if st.st_size != size or st.st_mtime_ns != mtime:
            return None
    return rec["result"]


def store_projection(job: dict, rec: dict) -> None:
    if not rec.get("documents"):
        return
    d = projection_cache_dir()
    d.mkdir(parents=True, exist_ok=True)
    write_json(d / f"{projection_key(job)}.json", rec)


def _step_words(st: dict) -> str:
    """A progress record as the reader is told it."""
    what = {"load": "loading the model and drawing its threads as blanks",
            "thread blank": "drawing a thread as its blank",
            "cut": "cutting a part with the section plane",
            "view": "projecting the whole view",
            "instance": "projecting one part alone (for its balloon)"}.get(
                st.get("step"), st.get("step") or "starting")
    if st.get("instance"):
        what += f" — {st['instance']}"
    if st.get("faces"):
        what += f" ({st['faces']} faces)"
    return what


class _Progress:
    """Reads one worker's progress lines (fc_project.Step): says the
    slow steps as they finish, remembers the step in progress, and starts
    the job clock again at each new job."""

    def __init__(self):
        self.job = None
        self.step: dict = {}
        self.loaded: dict = {}

    def __call__(self, line: str) -> bool:
        if not line.startswith("PROGRESS "):
            return False
        try:
            rec = json.loads(line[len("PROGRESS "):])
        except ValueError:
            return False
        state = rec.get("state")
        if state == "job":
            self.job, self.step = rec.get("job"), {}
            return True
        if state == "begin":
            self.step = rec
        elif state == "loaded":
            self.loaded = rec
            if rec.get("instances"):
                most = ", ".join(rec.get("heaviest") or [])
                print(f"projection: {rec['job']}: {rec['instances']} parts, "
                      f"{rec['faces']} faces" +
                      (f"; the most in {most}" if most else ""), flush=True)
        elif state == "done":
            if (rec.get("seconds") or 0) >= SLOW_STEP_S:
                print(f"projection: {rec['job']}: "
                      f"{_step_words(dict(self.step, **rec))} took "
                      f"{rec['seconds']:.0f} s", flush=True)
            self.step = {}
        return False

    def doing(self) -> str:
        words = _step_words(self.step) if self.step else "starting"
        if self.step.get("step") == "view" and self.loaded.get("heaviest"):
            words += "; the most faces are in " + ", ".join(
                self.loaded["heaviest"])
        return words


def _done_records(out: Path) -> list:
    """The jobs a worker finished, as fc_project wrote them one by one."""
    done = Path(str(out) + ".done")
    recs = []
    if done.exists():
        for line in done.read_text().splitlines():
            try:
                recs.append(json.loads(line))
            except ValueError:
                pass  # the line being written when the worker was stopped
    return recs


def _share(jobs: list, n: int) -> list:
    """The jobs dealt among n workers, the assembly views (which take most
    of the time) first, one each, then the rest to the least loaded."""
    piles = [[] for _ in range(n)]
    load = [0] * n
    for j in sorted(jobs, key=lambda j: not j.get("assembly")):
        k = load.index(min(load))
        piles[k].append(j)
        load[k] += 10 if j.get("assembly") else 1
    return [p for p in piles if p]


def project_jobs(jobs: list, tag: str) -> dict:
    """Project `jobs` (fc_project), each at most PROJECTION_TIMEOUT_S, in
    up to PROJECTION_WORKERS FreeCAD processes; {id: result} in the order
    the jobs were given. A job finished in an earlier run and unchanged
    since is reused; each one finished here is kept for the next run,
    including when another job of the pass runs out of time."""
    from concurrent.futures import ThreadPoolExecutor
    import subprocess
    by_id: dict = {}
    todo = []
    for j in jobs:
        hit = cached_projection(j)
        if hit is not None:
            by_id[j["id"]] = hit
            print(f"projection: {j['id']}: kept from the last run (the "
                  "model and the request are as they were)", flush=True)
        else:
            todo.append(j)
    piles = _share(todo, max(1, min(PROJECTION_WORKERS, len(todo))))
    want = {j["id"]: j for j in todo}

    def work(k, pile):
        req = SCRATCH_DIR / f"proj_req_{tag}_{k}.json"
        out = SCRATCH_DIR / f"proj_out_{tag}_{k}.json"
        done = Path(str(out) + ".done")
        for f in (out, done):
            if f.exists():
                f.unlink()
        req.write_text(json.dumps({"jobs": pile}))
        prog = _Progress()
        failure = None
        try:
            run_freecad(FC_PROJECT, str(req), str(out),
                        timeout=PROJECTION_TIMEOUT_S, on_line=prog)
        except subprocess.TimeoutExpired:
            failure = (f"projection {prog.job or pile[0]['id']} did not "
                       f"finish in {PROJECTION_TIMEOUT_S} s: it was "
                       f"{prog.doing()}")
        recs = _done_records(out)
        for rec in recs:
            j = want.get(rec["result"]["id"])
            if j is not None:
                store_projection(j, rec)
        if failure:
            return {r["result"]["id"]: r["result"] for r in recs}, failure
        return {j["id"]: j for j in read_json(out)["jobs"]}, None

    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    got: dict = {}
    failures = []
    if piles:
        with ThreadPoolExecutor(max_workers=len(piles)) as pool:
            for res, failure in pool.map(lambda a: work(*a),
                                         enumerate(piles)):
                got.update(res)
                if failure:
                    failures.append(failure)
    if failures:
        kept = len(got) + len(by_id)
        die("\n".join(failures) + "\n" +
            f"The {kept} projection(s) finished are kept: the next /draw "
            "starts from them and projects only the rest. Levers: a "
            "longer limit (/draw --projection-timeout <seconds>, the "
            "limit is per view); a lighter model of the slow part (a "
            "supplier model with fewer faces, or its own `project_feature` "
            "blank); or that part left out of the view it is slow in.")
    for j in jobs:
        res = by_id.get(j["id"]) or got.get(j["id"])
        if res is None:
            die(f"projection {j['id']} returned nothing")
        if "error" in res:
            die(f"projection {j['id']} failed: {res['error']}")
        for w in res.get("warnings") or []:
            print(f"projection: warning: {w}")
            PROJECTION_WARNINGS.append(w)
        for n in res.get("notes") or []:
            print(f"projection: {n}")
            PROJECTION_NOTES.append(n)
        by_id[j["id"]] = res
    return {j["id"]: by_id[j["id"]] for j in jobs}


def run_projections(m: dict, analysis: dict) -> dict:
    """Two fc_project passes: front views first (their bounds fix the cut
    plane point), then sections."""
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    PROJECTION_WARNINGS.clear()
    PROJECTION_NOTES.clear()
    run = project_jobs

    front_jobs = [j for j in collect_jobs(m) if "_defer_section" not in j]
    results = run(front_jobs, "front")

    bbox_by_file = {p["file"]: p["bodies"][0] for p in analysis["parts"]}
    sec_jobs = []
    for part in sheet_parts(m):
        if not part["section"]["enabled"]:
            continue
        job = section_job(part)
        b = bbox_by_file[part["file"]]
        lo, hi = b["bbox_min"], b["bbox_max"]
        frac = part["section"].get("offset_frac", 0.5)
        centre = [lo[i] + (hi[i] - lo[i]) * 0.5 for i in range(3)]
        nrm = job["section"]["plane_normal"]
        ax = max(range(3), key=lambda i: abs(nrm[i]))
        centre[ax] = lo[ax] + (hi[ax] - lo[ax]) * frac
        job["section"]["plane_point"] = centre
        if part["section"].get("half"):
            job["section"]["half"] = half_plane(
                job, part["section"]["half"], lo, hi)
        sec_jobs.append(job)
    for asm, tag, file in assembly_sheets(m):
        if not asm.get("enabled", True):
            continue
        # a SUB-ASSEMBLY sheet's cut plane is stated in ITS OWN document's
        # coordinates, which the top assembly's analysis does not carry:
        # the entry names the analysis /analyse wrote for that document
        # and the plane is placed in that bbox (issue #46)
        sub_ana = analysis if tag == "assembly" else sheet_analysis(m, asm)
        lo = sub_ana["assembly"]["bbox_min"]
        hi = sub_ana["assembly"]["bbox_max"]
        if (asm.get("section") or {}).get("enabled"):
            job = assembly_section_job(m, asm, tag, file, sub_ana)
            frac = asm["section"].get("offset_frac", 0.5)
            centre = [lo[i] + (hi[i] - lo[i]) * 0.5 for i in range(3)]
            nrm = job["section"]["plane_normal"]
            ax = max(range(3), key=lambda i: abs(nrm[i]))
            centre[ax] = lo[ax] + (hi[ax] - lo[ax]) * frac
            job["section"]["plane_point"] = centre
            if asm["section"].get("half"):
                job["section"]["half"] = half_plane(
                    job, asm["section"]["half"], lo, hi)
            sec_jobs.append(job)
        for spec in asm.get("local_sections") or []:
            job = assembly_local_job(m, spec, asm, tag, file, sub_ana)
            centre = [lo[i] + (hi[i] - lo[i]) * 0.5 for i in range(3)]
            nrm = job["section"]["plane_normal"]
            ax = max(range(3), key=lambda i: abs(nrm[i]))
            frac = float(spec.get("depth_frac", 0.5))
            if nrm[ax] > 0:
                # the depth is measured from the reader inward, whichever
                # way the sight runs through the model
                frac = 1.0 - frac
            centre[ax] = lo[ax] + (hi[ax] - lo[ax]) * frac
            job["section"]["plane_point"] = centre
            sec_jobs.append(job)
    if sec_jobs:
        results.update(run(sec_jobs, "section"))
    return results


# ------------------------------------------------------------- placement

def _prim_key(pr, ox, oy):
    r3 = lambda v: round(v, 3)
    if pr["t"] == "seg":
        pts = sorted(((r3(pr["a"][0]), r3(pr["a"][1])),
                      (r3(pr["b"][0]), r3(pr["b"][1]))))
        return ("seg", tuple(pts))
    if pr["t"] == "circle":
        return ("circle", r3(pr["c"][0]), r3(pr["c"][1]), r3(pr["r"]))
    if pr["t"] == "arc":
        return ("arc", r3(pr["c"][0]), r3(pr["c"][1]), r3(pr["r"]),
                r3(pr["a0"]), r3(pr["a1"]))
    pts = [(r3(x), r3(y)) for x, y in pr["pts"]]
    rev = list(reversed(pts))
    # a FILL is not the outline of the same shape (issue #73)
    return (pr["t"], tuple(min(pts, rev)))


def thread_lines(ctx, threads, view_jobs, offs):
    """ISO 6410 simplified thread convention.

    The solid carries only the CREST (major dia) — a thread blank looks like
    a plain cylinder, so a threaded length has to be drawn: a continuous ROOT
    line at the minor diameter running the full thread length, plus the
    thread-end line across the major dia where the thread stops in open
    material (omitted where a diameter step already draws that edge).

    A TAPPED hole is the other way round (`"kind": "internal"`, issue #12).
    It is modelled as its tap drill, so the solid's own edge is the MINOR
    diameter and what has to be drawn is the MAJOR one: a thin continuous
    line each side over the threaded length, the thread-end line where the
    usable thread stops — short of the drill depth — and, in a view that
    shows the hole as a circle, a three-quarter thin arc at the major
    diameter, open in the upper-right quadrant.

    Specs are in the view's own coordinates, like location_dims:
      kind   - "external" (default) or "internal" (a tapped hole)
      views  - which views to draw it in ("front", "section", "aux")
      orient - "v" if the thread axis runs up the view, "h" across it
      axis   - the axis coordinate across the thread (view x when "v")
      span   - [start, end] along the axis: the threaded length
      major / minor - crest and root diameters (M2.5 x 0.45: 2.5 / 2.013;
               a tapped M6 x 1: 6 major, 5 tap drill)
      end_line - draw the thread-end line where the usable thread STOPS
               (default false for an external thread, where a diameter step
               already puts an edge there; default TRUE for an internal
               one, whose thread ends inside the drilled hole with nothing
               else to mark it)
      end_at   - that coordinate, when the span does not read end-first.
               `span` is [thread end, mouth] by convention, so the end is
               span[0]; a span written the other way round (ascending into
               the part, which reads better) names the end here instead.
               Issue #16: the line used to be drawn at the LOWER span
               coordinate, so a hole threaded toward +x got it across the
               mouth and the place the thread really stops was unmarked.
      circles - [{"view": v, "center": [x, y]}] for an internal thread:
               where the hole is drawn as a circle, so the 3/4 arc goes on
    Threads in section keep their hatch where the solid put it — out to
    the crest for an external thread, to the drill wall for a tapped hole
    (ISO 6410 6.2) — so these lines simply overlay it.
    """
    recs = []
    for t in threads:
        rmin, rmaj = t["minor"] / 2.0, t["major"] / 2.0
        internal = str(t.get("kind", "external")) == "internal"
        # the line that is DRAWN is the one the solid does not already
        # carry: an external thread's root, a tapped hole's major dia
        rline = rmaj if internal else rmin
        a, b = sorted(t["span"])
        vert = t.get("orient", "v") == "v"
        for view in t.get("views", ["front"]):
            job = view_jobs.get(view)
            if job is None:
                continue
            ox, oy = offs["section" if view in ("section", "aux") else view]
            for s in (-1, 1):
                if vert:
                    x = t["axis"] + s * rline + ox
                    recs.append(mw.line((x, a + oy), (x, b + oy)))
                else:
                    y = t["axis"] + s * rline + oy
                    recs.append(mw.line((a + ox, y), (b + ox, y)))
            if t.get("end_line", internal):
                e = float(t["end_at"]) if t.get("end_at") is not None \
                    else float(t["span"][0])
                if vert:
                    recs.append(mw.line((t["axis"] - rmaj + ox, e + oy),
                                        (t["axis"] + rmaj + ox, e + oy),
                                        P_THICK))
                else:
                    recs.append(mw.line((e + ox, t["axis"] - rmaj + oy),
                                        (e + ox, t["axis"] + rmaj + oy),
                                        P_THICK))
        for spec in (t.get("circles") or []) if internal else ():
            view = spec.get("view", "front")
            if view not in view_jobs:
                continue
            ox, oy = offs["section" if view in ("section", "aux") else view]
            cx, cy = spec.get("center", [t["axis"], 0.0])
            # three quarters of a circle, open in the upper-right quadrant
            recs.append(mw.arc((cx + ox, cy + oy), rmaj,
                               math.pi / 2, 2.0 * math.pi))
    return recs


def emit_center_circles(ctx: mw.SheetContext, specs, view_jobs, offs,
                        view="front"):
    """Centre-linetype construction circles from the manifest, e.g. the PCD
    a hole pattern sits on:  "center_circles": [{"view": "front", "dia": 130}]
    Drawn in the same Center linetype as the cutting plane, per ISO 128."""
    recs = []
    for spec in specs or []:
        v = spec.get("view", view)
        if v not in view_jobs:
            continue
        ox, oy = offs[v]
        cx, cy = spec.get("at", [0.0, 0.0])
        recs.append(mw.circle((cx + ox, cy + oy),
                              spec["dia"] / 2.0, P_CUTLINE))
    return recs


# ------------------------------------------------------------------ zones
# A ZONE is a region the drawing shows that is NOT a part (issue #66): a
# keep-out envelope nothing may enter, a contact or clamping zone on a
# face, the space an adjacent item takes. ISO 128-2 draws such a region
# in a long-dashed double-dashed (PHANTOM) outline — and it takes no
# balloon, no parts-table row and no hatching, because nobody makes it.
ZONE_SHAPES = ("circle", "annulus", "rect", "cylinder")
ZONE_AXES = ("h", "v", "sight")
PHANTOM_NAME = "PHANTOM"
PHANTOM_DESC = "Phantom ____ __ __ ____ __ __"
# the printed pattern in mm: one long dash and two short ones
PHANTOM_MM = (8.0, -1.5, 1.5, -1.5, 1.5, -1.5)
ZONE_TEXT_MM = 2.5
# how far outside its own outline a zone's label is tried, in printed mm
ZONE_LABEL_RINGS = (1.5, 3.5, 6.0, 9.5, 14.0, 20.0, 28.0, 40.0, 55.0, 75.0)
# ...and past this a thin line TIES it back to the outline it names
ZONE_TIE_MM = 9.5


def phantom_props(ctx) -> str:
    """The props tail a zone's outline is drawn with: a LOADED PHANTOM
    linetype (MusaCAD's own enum has only Continuous, Dashed, Center and
    Hidden), whose pattern is authored so that it PRINTS the same on
    every sheet scale — LTSCALE already carries den/num, so the pattern
    states the printed millimetres divided by its base."""
    idx = ctx.use_linetype(PHANTOM_NAME, PHANTOM_DESC,
                           [v / mw.LTSCALE_BASE for v in PHANTOM_MM])
    return mw.loaded_props(idx)


def zone_prims(spec: dict) -> list:
    """A zone's outline in its view's OWN coordinates, as projected
    primitives — so it goes through the same emit, the same segment
    reader and the same collision tests as the drawing's own ink."""
    shape = str(spec.get("shape", "rect"))
    cx, cy = spec.get("center", [0.0, 0.0])

    def ring(r):
        return {"t": "circle", "c": [float(cx), float(cy)], "r": float(r)}

    def box(x0, y0, x1, y1):
        x0, x1 = sorted((float(x0), float(x1)))
        y0, y1 = sorted((float(y0), float(y1)))
        return {"t": "poly", "pts": [[x0, y0], [x1, y0], [x1, y1],
                                     [x0, y1], [x0, y0]]}

    if shape == "circle":
        return [ring(spec["r"])]
    if shape == "annulus":
        return [ring(spec["r"]), ring(spec["r2"])]
    if shape == "rect":
        return [box(spec["a"][0], spec["a"][1], spec["b"][0], spec["b"][1])]
    # a CYLINDER projected into this view: a circle where its axis runs
    # along the sight, its silhouette where the axis lies in the view
    r, axis = float(spec["r"]), str(spec.get("axis", "sight"))
    if axis == "sight":
        return [ring(r)]
    a, b = float(spec["from"]), float(spec["to"])
    if axis == "h":
        return [box(a, cy - r, b, cy + r)]
    return [box(cx - r, a, cx + r, b)]


def zone_encloses(spec: dict, pt, off, tol=1e-6) -> bool:
    """Whether a zone's outline goes all the way round this point (issue
    #88): inside a circle, a cylinder's silhouette or a rectangle, and
    anywhere inside an annulus's OUTER ring — the hole in the middle
    included, since a leader out of it has both rings to cross. A point
    ON the outline is not enclosed: that arrow names the outline."""
    x, y = pt[0] - off[0], pt[1] - off[1]
    rings = [pr for pr in zone_prims(spec) if pr["t"] == "circle"]
    if rings:
        r = max(pr["r"] for pr in rings)
        c = rings[0]["c"]
        return math.hypot(x - c[0], y - c[1]) < r - tol
    xs = [q[0] for pr in zone_prims(spec) for q in pr["pts"]]
    ys = [q[1] for pr in zone_prims(spec) for q in pr["pts"]]
    return (min(xs) + tol < x < max(xs) - tol
            and min(ys) + tol < y < max(ys) - tol)


def zone_label_spots(ctx, layout, rect, lines, h, ink=()):
    """The spots for a zone's label, best first, as (ring, rect): tried in rings just outside its own
    outline — right, left, above, below — and only then stepped further
    out. The text names that region, so it belongs beside it.

    A zone deep INSIDE a view has nothing free that near, and a label
    across the sheet from its own outline names nothing. So the same
    rings are tried again over the view, where the label may sit as a
    section letter does (issue #32's rule), provided it lands clear of
    the view's own ink."""
    w = max(mw.text_w(l, h) for l in lines)
    th = h * mw.MTEXT_LINE_SPACING * len(lines)
    x0, y0, x1, y1 = rect
    pad = ctx.mm(0.8)

    def spots():
        for ring in ZONE_LABEL_RINGS:
            g = ctx.mm(ring)
            for sp in ((x1 + g, y1 - th), (x0 - g - w, y1 - th),
                       (x0, y1 + g), (x0, y0 - g - th),
                       (x1 + g, y0), (x0 - g - w, y0)):
                yield ring, (sp[0], sp[1], sp[0] + w, sp[1] + th)

    # every ring is tried clear of EVERYTHING first — a label over a view
    # is read against that view's own ink, so it is the last resort and
    # not the near one — and a label far enough out is tied back to its
    # own outline by the caller
    for over_view in (False, True):
        for ring, r in spots():
            if not layout.inside(r) or layout.on_block(r):
                continue
            if layout.collides(r, ignore=("view",) if over_view else ()):
                continue
            if over_view and any(_seg_rect_dist(a, b, r) <= pad
                                 for a, b in ink):
                continue
            if zone_label_crossed(ctx, layout, r):
                continue
            yield ring, r


def zone_label_spot(ctx, layout, rect, lines, h, ink=()):
    """The first of zone_label_spots, as (rect, ring), or (None, 0)."""
    for ring, r in zone_label_spots(ctx, layout, rect, lines, h, ink):
        return r, ring
    return None, 0.0


def zone_label_crossed(ctx, layout, r):
    """Which line of somebody else's runs through this label, or None
    (issue #88): a dimension line, an extension line or a leader. None of
    them is a claim a label is tested against — they are lines, and the
    claims are boxes — so a keep-out's name was set down between the two
    extension lines of the pitch circle above it, and the finished sheet
    was refused for ink through a word."""
    pad = ctx.mm(0.8)
    for a, b, what in (list(layout.dim_lines) + list(layout.ext_lines)
                       + [(t, k, f"the leader of {w!r}")
                          for t, k, w in layout.leaders]):
        if _seg_rect_dist(a, b, r) <= pad:
            return what
    return None


# a tie meets the outline it names at no less than this, and not at its
# corner, so it can be told from the outline (issue #88)
ZONE_TIE_MIN_DEG = 35.0


def _tie_segment(label_rect, segs, avoid=()):
    """The short line from a zone's label to its own outline: the shortest
    that MEETS the outline at an angle.

    It used to run from the label's nearest corner to the nearest of a few
    points on the outline, its corners included. Where a label stood under
    a keep-out cylinder, level with its side, that line ran up the
    cylinder's own left edge for most of its height: it lay on the very
    outline it points at, and could not be seen there (issue #88). The end
    is taken away from a corner now, the line crosses the outline nowhere
    else, and `avoid` — the other lines and words on the sheet, as
    segments — is crossed as little as can be."""
    x0, y0, x1, y1 = label_rect
    xm, ym = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    starts = [(x0, y0), (x1, y0), (x0, y1), (x1, y1), (xm, y0), (xm, y1),
              (x0, ym), (x1, ym)]
    least = math.sin(math.radians(ZONE_TIE_MIN_DEG))
    # an outline drawn as many short chords (a circle) has no corners to
    # keep off: only its long edges have
    whole = sum(math.dist(a, b) for a, b in segs) or 1.0
    best = None
    for a, b in segs:
        ln = math.dist(a, b)
        if ln < 1e-9:
            continue
        ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
        for t in ((0.5,) if ln < 0.1 * whole
                  else (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)):
            q = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            for st in starts:
                d = math.dist(st, q)
                if d < 1e-9 or abs((q[0] - st[0]) * uy
                                   - (q[1] - st[1]) * ux) / d < least:
                    continue
                if any((c, e) != (a, b) and _segs_cross(st, q, c, e, 0.0)
                       for c, e in segs):
                    continue
                inner = [(min(v, w), max(v, w)) for v, w in
                         ((st[0], q[0]), (st[1], q[1]))]
                if inner[0][0] < x1 - 1e-9 and inner[0][1] > x0 + 1e-9 \
                        and inner[1][0] < y1 - 1e-9 \
                        and inner[1][1] > y0 + 1e-9:
                    continue               # back across its own words
                key = (sum(1 for c, e in avoid
                           if _segs_cross(st, q, c, e, 0.0)), d)
                if best is None or key < best[0]:
                    best = (key, st, q)
    return (best[1], best[2], best[0][0]) if best else None


def zone_inside(segs, centre, r, tol=1e-6):
    """True when a zone's whole outline lies inside the circle, False
    when none of it does, None when it crosses the circle (issue #81).

    Read off the SEGMENTS, not only their ends: a rectangle can cross a
    circle with every corner outside it."""
    def near(a, b):
        ax, ay = a[0] - centre[0], a[1] - centre[1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        ll = dx * dx + dy * dy
        t = 0.0 if ll < 1e-18 else max(0.0, min(1.0, -(ax * dx + ay * dy)
                                                / ll))
        return math.hypot(ax + t * dx, ay + t * dy)

    far = [max(math.dist(a, centre), math.dist(b, centre)) for a, b in segs]
    close = [near(a, b) for a, b in segs]
    if all(f <= r + tol for f in far):
        return True
    if all(c >= r - tol for c in close):
        return False
    return None


def place_zones(ctx, layout, specs, offs, ink=(), views=None, view="front"):
    """(records, segments, faults) — the zones of one sheet.

    Drawn with the views and before every annotation, and its outline
    handed on as the drawing's own ink (`keep_off` and the view geometry
    the dimensions are tested against), so leaders, dimensions and
    balloons all keep off a region that is not theirs. A zone is not a
    part: nothing here touches a balloon, a parts row or a hatch.

    The LABELS go down later (place_zone_labels), once the dimensions
    they must keep clear of are on the sheet (issue #88)."""
    recs, segs, faults = [], [], []
    for i, spec in enumerate(specs or []):
        v = str(spec.get("view", view))
        if v not in offs:
            faults.append(f"zone-{i}: no view {v!r} on this sheet")
            continue
        off = offs[v]
        prims = zone_prims(spec)
        props = phantom_props(ctx)
        for pr in prims:
            if pr["t"] == "circle":
                recs.append(mw.circle((pr["c"][0] + off[0],
                                       pr["c"][1] + off[1]), pr["r"], props))
            else:
                recs.append(mw.polyline(
                    [(x + off[0], y + off[1]) for x, y in pr["pts"]],
                    props=props))
        zsegs = prim_segments(prims, off)
        segs += zsegs
        # a zone may be bigger than the part it stands round — a keep-out
        # envelope usually is — but it belongs to ONE view: reaching into
        # the next one, it reads as a feature of that one
        xs0 = [q[0] for sg in zsegs for q in sg]
        ys0 = [q[1] for sg in zsegs for q in sg]
        zbox = (min(xs0), min(ys0), max(xs0), max(ys0))
        mine = (views or {}).get(v) or {}
        nm = str(spec.get("label") or f"#{i + 1}")
        for other, job in (views or {}).items():
            if other == v or other not in offs:
                continue
            # A LOCAL SECTION IS A REGION OF ITS VIEW (issue #81), drawn
            # in place inside its freehand boundary, so the two are not
            # neighbours and their boxes always overlap. A zone on the
            # front view is refused only where its outline CROSSES that
            # boundary — half of it would read as the cut and half as
            # the outside — and a zone on the local section only where
            # it reaches out past it.
            if job.get("nested_in") == v and "region_r" in job:
                inside = zone_inside(zsegs, offs[other], job["region_r"])
                if inside not in (True, False):
                    faults.append(
                        f"zone-{nm}: its outline crosses the boundary of "
                        f"{other}, so part of it reads as the cut and part "
                        "as the outside (state it inside the region, on "
                        f"{other}, or wholly outside it)")
                    break
                continue
            if mine.get("nested_in") == other and "region_r" in mine:
                if zone_inside(zsegs, offs[v], mine["region_r"]) is not True:
                    faults.append(
                        f"zone-{nm}: its outline reaches out of {v} into "
                        f"the {other} view (state it smaller, or on the "
                        f"{other} view)")
                    break
                continue
            mn, mx = job["bounds"]
            o = offs[other]
            rect = (mn[0] + o[0], mn[1] + o[1], mx[0] + o[0], mx[1] + o[1])
            if Layout._overlap(zbox, rect, 0.0):
                faults.append(f"zone-{nm}: its outline reaches into the "
                              f"{other} view, where it reads as a feature "
                              "of that view (state it smaller, or on that "
                              "view)")
                break
        name = str(spec.get("label") or "").strip()
        for a, b in zsegs:
            layout.keep_off.append((a, b, f"the zone {name!r}" if name
                                    else "a zone outline"))
        layout.zones.append({"spec": spec, "off": off, "segs": zsegs,
                             "keys": {(a, b) for a, b in zsegs}})
        if name:
            layout.zone_labels.append({"name": name, "segs": zsegs,
                                       "box": zbox})
    return recs, segs, faults


def place_zone_labels(ctx, layout, ink=(), last=False):
    """Each zone's LABEL beside its own outline (issue #66), and its tie.

    Called twice (issue #88): once the feature dimensions are down,
    because a label set before them stood wherever their extension lines
    would later run; and at the `last`, when every dimension and callout
    is, where a label one of THOSE lines crosses is taken up and set down
    clear. A label with nowhere clear is named, so the sheet says so
    before its own check does.

    THE TIES ARE DRAWN LAST (issue #89). A tie can end anywhere on its
    outline and a callout's leader starts at one spot, so it is the tie
    that goes round: drawn first, it lay across a pin's only way out and
    ran through a note's words. A label whose tie can only cross
    something is moved where it need not."""
    h = ctx.mm(ZONE_TEXT_MM)
    for z in layout.zone_labels:
        name, zsegs, box = z["name"], z["segs"], z["box"]
        if z.get("lost"):
            continue
        lines = name.split("\n")
        moved = False
        if z.get("rect") is not None:
            if zone_label_crossed(ctx, layout, z["rect"]) is not None:
                _lift_zone_label(ctx, layout, z)
                moved = True
        if z.get("rect") is None:
            r, ring = zone_label_spot(ctx, layout, box, lines, h, ink)
            if r is None:
                z["lost"] = True
                layout.faults.append(
                    f"zone-{name}: nowhere clear beside its own outline "
                    "for the label (a bigger sheet, a smaller scale, or a "
                    "shorter name)")
                continue
            layout.nudges += moved
            _set_zone_label(ctx, layout, z, r, ring, lines, h)
        if not last or z["ring"] <= ZONE_TIE_MM:
            continue
        # far enough out to be read as somebody else's: a thin line ties
        # it back to the outline it names, as a detail's letter is tied
        # to its own circle (issue #32)
        tie = _zone_tie(layout, z["rect"], zsegs, name)
        if tie is None or tie[2]:
            was = (z["rect"], z["ring"])
            _lift_zone_label(ctx, layout, z)
            for ring, r in zone_label_spots(ctx, layout, box, lines, h,
                                            ink):
                t = _zone_tie(layout, r, zsegs, name) \
                    if ring > ZONE_TIE_MM else (None, None, 0)
                if t is not None and not t[2]:
                    was, tie = (r, ring), t
                    break
            _set_zone_label(ctx, layout, z, *was, lines, h)
        if tie is not None and tie[0] is not None:
            ctx.entities.append(mw.line(tie[0], tie[1], mw.P_ANNO))
            layout.keep_off.append((tie[0], tie[1], f"the zone {name!r}"))


def _zone_tie(layout, rect, zsegs, name):
    """(start, end, what it crosses) of the tie from a label here: every
    other line on the sheet, and every other label's box."""
    others = [(a, b) for a, b, _w in
              list(layout.dim_lines) + list(layout.ext_lines)
              + list(layout.leaders)]
    others += [e for r, t in layout.labels if t != name
               for e in _rect_edges(r)]
    # ... and every OTHER view: through one, it ties the label to that
    q = zsegs[0][0]
    others += [e for c in layout.claims
               if (str(c[4]).startswith("callout-") and c[5] == "anno")
               or (c[5] == "view" and not (c[0] <= q[0] <= c[2]
                                           and c[1] <= q[1] <= c[3]))
               for e in _rect_edges(c[:4])]
    return _tie_segment(rect, zsegs, others)


def _set_zone_label(ctx, layout, z, r, ring, lines, h):
    name = z["name"]
    layout.claim(r, f"zone-{name}")
    z["recs"] = [mw.mtext((r[0], r[3]), name, h, attach=0,
                          props=mw.P_ANNO)]
    z["label"] = (mw.mtext_ink((r[0], r[3]), lines, h, attach=0), name)
    layout.labels.append(z["label"])
    z["rect"], z["ring"] = r, ring
    ctx.entities += z["recs"]


def _lift_zone_label(ctx, layout, z):
    layout.unclaim(z["rect"], f"zone-{z['name']}")
    for rec in z["recs"]:
        ctx.entities.remove(rec)
    layout.labels.remove(z["label"])
    z["rect"] = None


def _rect_edges(r) -> list:
    """A rect's four sides, as segments."""
    c = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
    return list(zip(c, c[1:] + c[:1]))


def prim_records(prims, offset=(0.0, 0.0), props=mw.P):
    """The .musa records that DRAW these primitives, offset into place.

    One place turns a primitive into ink, whether it came off a
    projection or out of the symbol library (issue #73), so a kind the
    engine draws is drawn the same way wherever it came from."""
    ox, oy = offset
    out = []
    for pr in prims:
        if pr["t"] == "seg":
            out.append(mw.line((pr["a"][0] + ox, pr["a"][1] + oy),
                               (pr["b"][0] + ox, pr["b"][1] + oy), props))
        elif pr["t"] == "circle":
            out.append(mw.circle((pr["c"][0] + ox, pr["c"][1] + oy),
                                 pr["r"], props))
        elif pr["t"] == "arc":
            out.append(mw.arc((pr["c"][0] + ox, pr["c"][1] + oy), pr["r"],
                              pr["a0"], pr["a1"], props))
        elif pr["t"] == "poly":
            out.append(mw.polyline([(x + ox, y + oy) for x, y in pr["pts"]],
                                   props=props))
        elif pr["t"] == "fill":
            # a solid-filled shape: the only thing a graphical symbol
            # draws filled is small — a connection dot, a plug's heavy
            # bar (issue #73)
            out.append(mw.hatch([[(x + ox, y + oy) for x, y in pr["pts"]]],
                                "SOLID", props=props))
    return out


def emit_prims(ctx: mw.SheetContext, prims, offset, props=mw.P):
    """Emit projected primitives, deduping coincident duplicates (HLR often
    projects a feature's top and bottom edges onto the SAME segment in
    opposite directions — overlapping dashed strokes phase-fill each
    other's gaps and print as solid lines)."""
    seen = set()
    deduped = []
    for pr in prims:
        k = _prim_key(pr, *offset)
        if k in seen:
            continue
        seen.add(k)
        deduped.append(pr)
    for rec in prim_records(deduped, offset, props):
        ctx.add(rec)


def round_outline(job) -> bool:
    """True if this view's outline IS a circle, so its width and height are
    the same diameter the %%c leader already states.

    CLAUDE.md: a round feature takes a circumference leader, never a linear
    width dim. Without this, a toroid pad got "45" horizontally, "45"
    vertically and a leader reading %%c45 -- the same dimension three times.
    Geometry decides it, not the manifest: a 45 x 45 SQUARE pad has the same
    bounding box and does need both linear dims.
    """
    w, h, _, _ = view_size(job)
    if w <= 0 or h <= 0 or abs(w - h) > 0.01 * max(w, h):
        return False
    for pr in job.get("visible", []):
        if pr.get("t") == "circle" and abs(2.0 * pr["r"] - w) <= 0.01 * w:
            return True
    return False


def round_view(job, tol=0.01) -> bool:
    """Is this view's outline one circle, drawn as a circle or — as an
    assembly's projection mostly is — as a ring of short chords?"""
    if round_outline(job):
        return True
    w, h, mn, mx = view_size(job)
    if w <= 0 or h <= 0 or abs(w - h) > tol * max(w, h):
        return False
    c, r = ((mn[0] + mx[0]) / 2.0, (mn[1] + mx[1]) / 2.0), w / 2.0
    rim = [(a, b) for a, b in prim_segments(job.get("visible", []))
           if abs(math.dist(a, c) - r) <= tol * r
           and abs(math.dist(b, c) - r) <= tol * r
           and math.dist(a, b) < r]
    return sum(math.dist(a, b) for a, b in rim) > 0.9 * 2 * math.pi * r


def view_size(job) -> tuple[float, float, list, list]:
    mn, mx = job["bounds"]
    return mx[0] - mn[0], mx[1] - mn[1], mn, mx


def dim_levels(specs, view, side):
    """How many dim-line columns a side needs: chained dims (touching but not
    overlapping spans) share one line, overlapping ones stack outward."""
    spans = []
    for sp in specs:
        if sp.get("view") != view or sp.get("side") != side:
            continue
        j = 1 if sp["orient"] == "v" else 0
        spans.append(sorted((sp["a"][j], sp["b"][j])))
    levels = 0
    for s in spans:                       # max overlap depth
        levels = max(levels, sum(1 for o in spans
                                 if o[0] < s[1] and s[0] < o[1]))
    return levels


def dim_gutter(ctx, part, view, side):
    """Printed width the dimension gutter on one side of a view needs: the
    first dim line stands 10 mm off, each further column 6.6 mm beyond it,
    plus the label height and a margin to the frame. place_views uses this to
    centre the view GROUP with its gutters, not just its outlines; the
    pictorial box uses it to keep out of a gutter that is still empty when
    the box is placed."""
    n = dim_levels(part.get("location_dims", []), view, side)
    ext = part.get("extents_sides", {})
    if view == "front" and part.get("front_extent_dims", True):
        if side in ("left", "right") and ext.get("height", "left") == side:
            n += 1
        elif side in ("top", "bottom") and ext.get("width", "top") == side:
            n += 1
    if view == "front" and part.get("section", {}).get("enabled"):
        # the cutting plane overshoots the view by 9 mm and parks its arrow
        # and letter there, i.e. it occupies the first dimension column on
        # the two sides its line runs out of (round-8: the 55 height dim on
        # sheet 03 was pushed off the frame by the A-A label)
        proj = part["section"].get("projection", "below")
        if (side in ("left", "right")) == (proj == "below"):
            n += 1
    if view == "section" and part.get("section", {}).get("enabled"):
        # the section repeats only the extent dim the front view does NOT
        # carry for the shared axis (see _compose_part_sheet): height on the
        # left below the front view, width underneath beside it
        proj = part["section"].get("projection", "below")
        if proj == "below" and side == "left":
            n += 1
        elif proj in ("right", "left") and side == "bottom":
            n += 1
    if view == "flat" and side in ("bottom", "left"):
        # the blank carries its own width and height: it shares neither with
        # the folded view above it
        n += 1
    return ctx.mm(10.0 + 6.6 * (n - 1) + 4.2 + 1.0) if n else 0.0


# Two views of one sheet never come closer than this (printed mm): the
# vertical packer is allowed to eat the preferred gap to make a tall part's
# dimension bands fit, but not to the point where the views read as one.
MIN_VIEW_GAP = 16.0


def place_views(ctx: mw.SheetContext, front, section, projection="below",
                right_band=False, bottom_reserve=0.0, top_reserve=0.0,
                band_w=0.0, band_inboard=False, gutters=(0.0, 0.0),
                band_gap_w=0.0, bottom_hard=0.0):
    """Offsets placing the views in the drawing area. `below`: front upper
    band, section under it, SHARED x offset (feature alignment). right/left:
    side by side, SHARED y offset. Errors if they don't fit.

    The group is placed by DEMAND, never by the view outlines alone:
      * `gutters` (left, right) — printed width the dimension columns beside
        the group need (dim_gutter);
      * `band_w` — width of the right-hand annotation column (callouts, FCF
        stacks, balloons), and `band_inboard` — its leaders start at a view
        that is NOT the outermost one. Either that flag or a sheet too
        narrow for the column outside the group opens the inter-view gap up
        to hold it instead, so no leader has to cross the far view;
      * `band_gap_w` — width the INNER view of a side-by-side pair needs
        for its own callouts, which land in the gap. Both columns are
        reserved and the group is centred with both, so a sheet with
        leaders on both views has room for each (issue #13);
      * `top_reserve` / `bottom_reserve` — printed height the dimension band
        above the front view and the label/notes/parts-rows band below the
        last view need. A part too tall for both bands gives the inter-view
        gap back (down to MIN_VIEW_GAP) rather than losing a dimension off
        the top of the sheet;
      * `bottom_hard` — the part of that bottom band which is FURNITURE and
        cannot be given away: the parts table's own rows (issue #47). A
        crowded sheet used to keep its top headroom and let the last view
        down into the table, printing a view across the vendor's parts
        list; the top band gives way first now, and when even that is not
        enough the sheet fails naming the table."""
    ax0, ay0, ax1, ay1 = ctx.draw_area
    aw, ah = ax1 - ax0, ay1 - ay0
    fw, fh, fmn, fmx = view_size(front)
    # sections keep a wide gap (cutting-plane arrows + SECTION label live
    # there); a plain aux/end view needs less
    gap = ctx.mm(25.0 if projection != "below" or section is None
                 or "hatch_groups" in (section or {}) else 18.0)
    margin = ctx.mm(15.0)
    sw = sh = 0.0
    if section:
        sw, sh, smn, smx = view_size(section)
    lg, rg = gutters
    if right_band and band_w <= 0.0 and band_gap_w <= 0.0:
        # an unmeasured band (the assembly sheet's balloons). A part sheet
        # that measured ZERO for one of its two columns means it, and must
        # not have 32 mm invented for it (issue #13)
        band_w = ctx.mm(32.0)
    side_by_side = bool(section) and projection in ("right", "left")

    def sizes(g):
        return ((fw + g + sw, max(fh, sh)) if side_by_side
                else (max(fw, sw), fh + ((section and (g + sh)) or 0)))

    total_w, total_h = sizes(gap)
    band_in_gap = False
    want_gap = band_gap_w
    if side_by_side and band_w > 0.0 and not band_gap_w:
        # one column, no side stated: it belongs OUTSIDE the group whenever
        # the sheet is wide enough for it AND nothing is in the way; a
        # callout whose own view is not the outermost one has to land in
        # the inter-view gap instead, because its leader would otherwise
        # cross the far view
        if band_inboard or aw - lg - total_w - rg - band_w < 0.0:
            want_gap = band_w
    if side_by_side and want_gap > 0.0:
        gap = max(gap, min(want_gap, aw - lg - rg - fw - sw))
        total_w, total_h = sizes(gap)
        band_in_gap = gap >= want_gap
    need_l = lg
    # the outer column holds what the gap does not: with band_gap_w stated,
    # the two are different callouts and both are reserved (issue #13)
    need_r = rg + (band_w if band_gap_w or not band_in_gap else 0.0)
    # a band wider than the sheet can hold is capped, not honoured: the
    # callout stack wraps to the width it really gets (place_callouts)
    if need_l + total_w + need_r > aw:
        need_r = max(rg, aw - need_l - total_w - ctx.mm(2.0))

    # vertical: give the dimension bands what they need, take it out of the
    # inter-view gap first (never below MIN_VIEW_GAP), and only then squeeze
    need_top = max(ctx.mm(12.0), top_reserve)
    over = need_top + total_h + bottom_reserve - ah
    if over > 0 and section and not side_by_side:
        gap = max(ctx.mm(MIN_VIEW_GAP), gap - over)
        total_w, total_h = sizes(gap)
    # the views' OWN size, at the tightest gap they would ever be given:
    # what is left over is the annotation columns' problem, not the scale's
    views_w, views_h = sizes(ctx.mm(MIN_VIEW_GAP)) if side_by_side \
        else (total_w, total_h)
    if views_w > aw - 2 * margin or views_h > ah - 2 * margin:
        die(f"views ({views_w:.0f}x{views_h:.0f} sheet-units) exceed drawing "
            f"area ({aw:.0f}x{ah:.0f}); pick a smaller scale, a bigger "
            "sheet, or split the part across sheets")
    if total_w > aw - 2 * margin or total_h > ah - 2 * margin:
        # the views fit; the callout columns beside them do not. Say which
        # ones and by how much, because shortening a callout or moving it
        # to the other view is the fix — not a smaller scale (issue #13)
        room = aw - 2 * margin - views_w
        die(f"the callout columns do not fit beside the views: the inner "
            f"one needs {band_gap_w:.0f} and the outer one {band_w:.0f} "
            f"sheet-units, with {max(room, 0.0):.0f} left of "
            f"{aw:.0f}; shorten a callout, move it to the other view, or "
            "use a bigger sheet")
    free = ah - total_h
    centered = free / 2 - ctx.mm(6.0)
    # roomy sheets get >= 24 mm top headroom (two-tier dim chains: inner
    # feature dim + outer overall dim); a crowded one keeps exactly the
    # headroom its own dimension columns asked for
    vpad = min(max(centered, ctx.mm(24.0)), max(need_top,
                                                free - bottom_reserve))
    vpad = max(ctx.mm(14.0), min(max(vpad, need_top), free))
    # the PARTS TABLE is furniture, not headroom (issue #30 reserved it,
    # issue #47 made it hold). `bottom_reserve` is the table's rows plus
    # the band the section label and the notes want, and the second of
    # those may be given away — but `bottom_hard` may not: a view drawn
    # into the table's own rows runs through the vendor's parts list, and
    # the sheet said nothing about it. The top band gives way first
    # (a dimension has the whole sheet above it to move into); only when
    # even that is not enough does the sheet fail, naming the table.
    if bottom_hard > 0.0:
        room = free - bottom_hard
        if room < 0.0:
            die(f"the views ({total_h:.0f} sheet-units tall) reach into the "
                f"parts table: the table's {bottom_hard:.0f} units of rows "
                f"and the {ah:.0f} of drawing area leave {max(room, 0.0):.0f} "
                "for them. Pick a smaller scale, a bigger sheet, move rows "
                "to a continuation sheet, or split the drawing")
        vpad = min(vpad, room)
    top_y = ay1 - vpad
    # horizontal: centre the group WITH its gutters — the two sides are not
    # symmetric (a height-dim column on one side, an annotation band on the
    # other), and centring the outlines alone starves the narrow one
    slack = aw - need_l - total_w - need_r
    if slack >= 0:
        left_x = ax0 + need_l + slack / 2
    else:                       # over-subscribed: share the deficit
        share = need_l / (need_l + need_r) if need_l + need_r > 0 else 0.5
        left_x = min(max(ax0, ax0 + need_l + slack * share), ax1 - total_w)
    if side_by_side:
        fx = left_x if projection == "right" else left_x + sw + gap
        sx = left_x + fw + gap if projection == "right" else left_x
        f_off = (fx - fmn[0], top_y - fmx[1])
        # shared y offset keeps world features level across both views
        offs = {"front": f_off, "section": (sx - smn[0], f_off[1])}
    else:
        cx = left_x + total_w / 2
        f_off = (cx - (fmn[0] + fmx[0]) / 2, top_y - fmx[1])
        offs = {"front": f_off}
        if section:
            s_top = top_y - fh - gap
            # shared x offset keeps features vertically aligned
            offs["section"] = (f_off[0], s_top - smx[1])
    return offs


# ------------------------------------------------------------ detail views
# An enlarged DETAIL view (ISO 128-34 / ASME Y14.3): a circled region of the
# front view or the section, redrawn larger beside it. The region is CLIPPED
# out of the parent view's already-projected primitives — the detail is the
# parent's own ink, enlarged, so the two can never disagree.
#
# A DIM always displays the distance between its own def points (MusaCAD
# measures them; nothing can fake the value), so geometry drawn at k times
# size would read k times the truth. The detail's dimensions therefore run
# through a DIMSTYLE carrying DIMLFAC = 1/k (musa_writer.dimunits): the def
# points stay on the enlarged geometry and the value reads true millimetres.

# Clear ring reserved round a detail view for its OWN dimensions: the
# nearest stand-off a location dim uses (LOCDIM_STANDOFFS[0]) plus its label
# and a margin. Reserve less and the detail's dims have nowhere to go.
DETAIL_PAD_MM = 15.0
# An assembly's detail has no dimensions of its own — only balloons, which
# go to the sheet's own column — so it needs clearance, not a dimension band
DETAIL_ASSEMBLY_PAD_MM = 4.0


def detail_factor(part: dict, spec: dict) -> float:
    """Sheet units per true mm inside the detail view.

    The sheet prints at num:den and the detail must print at its own
    dnum:dden, so its geometry is drawn k = (dnum/dden) * (den/num) times
    full size: a 2:1 detail on a 1:5 sheet is 10x, with DIMLFAC 0.1."""
    num, den = parse_scale(part["scale"])
    dnum, dden = parse_scale(spec["scale"])
    return (dnum / dden) * (den / num)


def _span_in_circle(a, b, c, r):
    """(t0, t1) of the segment a->b that lies inside circle (c, r), or None."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    fx, fy = a[0] - c[0], a[1] - c[1]
    A = dx * dx + dy * dy
    if A <= 1e-12:                       # degenerate: a point
        return (0.0, 1.0) if math.hypot(fx, fy) <= r else None
    B = 2.0 * (fx * dx + fy * dy)
    C = fx * fx + fy * fy - r * r
    disc = B * B - 4.0 * A * C
    if disc <= 0.0:
        return None
    sq = math.sqrt(disc)
    t0 = max(0.0, (-B - sq) / (2.0 * A))
    t1 = min(1.0, (-B + sq) / (2.0 * A))
    return (t0, t1) if t1 - t0 > 1e-9 else None


def clip_seg(a, b, c, r):
    """The part of segment a->b inside circle (c, r), or None."""
    sp = _span_in_circle(a, b, c, r)
    if sp is None:
        return None
    t0, t1 = sp
    return ((a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0),
            (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1))


def _circle_span_in_circle(cc, rr, c, r):
    """Angle span of the circle (cc, rr) inside circle (c, r), or None.

    Three degenerate cases come first: wholly inside, wholly outside, and
    the clip circle swallowed by the feature circle (whose circumference
    then never enters it)."""
    d = math.hypot(c[0] - cc[0], c[1] - cc[1])
    if d + rr <= r:
        return "all"
    if d >= r + rr or d + r <= rr:
        return None
    cosv = (d * d + rr * rr - r * r) / (2.0 * d * rr)
    half = math.acos(max(-1.0, min(1.0, cosv)))
    base = math.atan2(c[1] - cc[1], c[0] - cc[0])
    return (base - half, base + half)


def clip_arc(cc, rr, a0, a1, c, r):
    """Pieces (a0, a1) of the CCW arc a0->a1 on circle (cc, rr) inside the
    clip circle (c, r). A full circle is a0 == a1 (or a 2 pi sweep)."""
    span = _circle_span_in_circle(cc, rr, c, r)
    if span is None:
        return []
    w = (a1 - a0) % (2.0 * math.pi)
    if w <= 1e-12:
        w = 2.0 * math.pi
    if span == "all":
        return [(a0, a0 + w)]
    lo_s, hi_s = span
    out = []
    for k in (-1, 0, 1, 2):              # the span, turned into the arc's range
        lo = max(a0, lo_s + 2.0 * math.pi * k)
        hi = min(a0 + w, hi_s + 2.0 * math.pi * k)
        if hi - lo > 1e-9:
            out.append((lo, hi))
    return out


def clip_prims(prims, c, r):
    """Projected primitives clipped to the circle (c, r). Polylines come
    back as their clipped legs: emit_prims draws a poly open, so its legs
    carry exactly the same ink."""
    out = []
    for pr in prims:
        t = pr["t"]
        if t == "seg":
            sg = clip_seg(pr["a"], pr["b"], c, r)
            if sg:
                out.append({"t": "seg", "a": list(sg[0]), "b": list(sg[1])})
        elif t == "poly":
            pts = pr["pts"]
            for q0, q1 in zip(pts, pts[1:]):
                sg = clip_seg(q0, q1, c, r)
                if sg:
                    out.append({"t": "seg", "a": list(sg[0]),
                                "b": list(sg[1])})
        elif t in ("circle", "arc"):
            cc, rr = pr["c"], pr["r"]
            a0 = pr.get("a0", 0.0)
            a1 = pr.get("a1", 0.0) if t == "arc" else 0.0
            pieces = clip_arc(cc, rr, a0, a1, c, r)
            if t == "circle" and pieces == [(a0, a0 + 2.0 * math.pi)]:
                out.append({"t": "circle", "c": list(cc), "r": rr})
                continue
            for lo, hi in pieces:
                out.append({"t": "arc", "c": list(cc), "r": rr,
                            "a0": lo, "a1": hi})
    return out


def _arc_gaps(a0, w, pieces):
    """The parts of the CCW sweep a0 -> a0+w that `pieces` leaves out."""
    out, cur = [], a0
    for lo, hi in sorted(pieces):
        if lo - cur > 1e-9:
            out.append((cur, lo))
        cur = max(cur, hi)
    if a0 + w - cur > 1e-9:
        out.append((cur, a0 + w))
    return out


def clip_prims_outside(prims, c, r):
    """Projected primitives with everything INSIDE the circle (c, r) taken
    away — the hole a local section punches in the view it is cut from
    (issue #45).

    A broken-out section is drawn IN PLACE: the material between the
    reader and the cutting plane is gone, so the outside edges that were
    drawn there are gone with it. Left in, the region would show the
    outer surface and the cut through it at once, and read as neither."""
    out = []
    for pr in prims:
        t = pr["t"]
        if t == "seg":
            legs = [(pr["a"], pr["b"])]
        elif t == "poly":
            legs = list(zip(pr["pts"], pr["pts"][1:]))
        else:
            legs = None
        if legs is not None:
            for a, b in legs:
                sp = _span_in_circle(a, b, c, r)
                spans = [(0.0, 1.0)] if sp is None \
                    else _arc_gaps(0.0, 1.0, [sp])
                for t0, t1 in spans:
                    q0 = (a[0] + (b[0] - a[0]) * t0,
                          a[1] + (b[1] - a[1]) * t0)
                    q1 = (a[0] + (b[0] - a[0]) * t1,
                          a[1] + (b[1] - a[1]) * t1)
                    if math.hypot(q1[0] - q0[0], q1[1] - q0[1]) > 1e-9:
                        out.append({"t": "seg", "a": list(q0),
                                    "b": list(q1)})
            continue
        cc, rr = pr["c"], pr["r"]
        a0 = pr.get("a0", 0.0)
        w = ((pr.get("a1", 0.0) - a0) % (2.0 * math.pi)) if t == "arc" \
            else 2.0 * math.pi
        if t == "arc" and w <= 1e-12:
            w = 2.0 * math.pi
        inside = clip_arc(cc, rr, a0, a0 + w, c, r)
        if not inside:
            out.append(dict(pr))
            continue
        for lo, hi in _arc_gaps(a0, w, inside):
            out.append({"t": "arc", "c": list(cc), "r": rr,
                        "a0": lo, "a1": hi})
    return out


def _circle_polygon(c, r, n=72):
    return [(c[0] + r * math.cos(2.0 * math.pi * i / n),
             c[1] + r * math.sin(2.0 * math.pi * i / n)) for i in range(n)]


def clip_loop_to_circle(loop, c, r, n=72):
    """Sutherland-Hodgman clip of a hatch loop against the detail circle
    (approximated by a regular n-gon, which is convex — the algorithm's one
    requirement). Returns [] when nothing of the loop is inside."""
    poly = list(loop)
    for i in range(n):
        if not poly:
            return []
        e0 = (c[0] + r * math.cos(2.0 * math.pi * i / n),
              c[1] + r * math.sin(2.0 * math.pi * i / n))
        e1 = (c[0] + r * math.cos(2.0 * math.pi * (i + 1) / n),
              c[1] + r * math.sin(2.0 * math.pi * (i + 1) / n))
        ex, ey = e1[0] - e0[0], e1[1] - e0[1]

        def inside(p):
            return (ex * (p[1] - e0[1]) - ey * (p[0] - e0[0])) >= -1e-12

        def cut(p, q):
            px, py = q[0] - p[0], q[1] - p[1]
            den = ex * py - ey * px
            if abs(den) < 1e-15:
                return p
            t = (ex * (p[1] - e0[1]) - ey * (p[0] - e0[0])) / den
            return (p[0] - px * t, p[1] - py * t)

        nxt = []
        for k, cur in enumerate(poly):
            prv = poly[k - 1]
            if inside(cur):
                if not inside(prv):
                    nxt.append(cut(prv, cur))
                nxt.append(cur)
            elif inside(prv):
                nxt.append(cut(prv, cur))
        poly = nxt
    return poly


# A SECTION draws its visible edges and its hatch, never its hidden ones:
# the cut is what the reader is looking at, and dashed lines behind it say
# nothing about it. A FLAT PATTERN draws no hidden lines either — in a flat
# slab they are the opposite face of every edge. The views that do draw
# them are the ones projected whole: the front view and the end view.
HIDDEN_EDGE_VIEWS = ("front", "aux")


def draws_hidden(view: str) -> bool:
    """Does the view called `view` draw its hidden edges? (issue #40)"""
    return str(view) in HIDDEN_EDGE_VIEWS


def detail_job(parent: dict, spec: dict, k: float) -> dict:
    """The detail view as a projected job: the parent's primitives clipped
    to the detail circle, moved so the region centre is the origin, and
    scaled by k. Its bounds ARE the circle (radius r*k) — the boundary is
    drawn, so the view occupies that square whatever ink falls inside.

    A detail is "the parent's own ink enlarged, so the two can never
    disagree" — so it draws the parent's HIDDEN edges only where the
    parent draws them (issue #40). A detail of a SECTION used to clip the
    hidden list along with the visible one and emit it: a 0.5 mm ring
    turned on a domed end, enlarged 5:1, had the far side of its own
    circular edges drawn dashed straight through the cut face, and the
    ring read as an insert sunk into the part. The section omits those
    lines; its detail omits them now too."""
    cen = [float(spec["center"][0]), float(spec["center"][1])]
    r = float(spec["radius"])

    def xf(prims):
        out = []
        for pr in clip_prims(prims, cen, r):
            q = dict(pr)
            if pr["t"] == "seg":
                q["a"] = [(pr["a"][0] - cen[0]) * k, (pr["a"][1] - cen[1]) * k]
                q["b"] = [(pr["b"][0] - cen[0]) * k, (pr["b"][1] - cen[1]) * k]
            else:
                q["c"] = [(pr["c"][0] - cen[0]) * k, (pr["c"][1] - cen[1]) * k]
                q["r"] = pr["r"] * k
            out.append(q)
        return out

    groups = []
    for g in parent.get("hatch_groups", []):
        outer = clip_loop_to_circle(g["outer"], cen, r)
        if len(outer) < 3:
            continue
        sc = lambda lp: [[(x - cen[0]) * k, (y - cen[1]) * k] for x, y in lp]
        holes = [clip_loop_to_circle(h, cen, r) for h in g.get("holes", [])]
        grp = {"outer": sc(outer),
               "holes": [sc(h) for h in holes if len(h) >= 3]}
        # WHOSE cut area this is, carried through the clip (issue #31): an
        # assembly detail hatches each part as the section does, and
        # without the name every group here was one unnamed instance and
        # took one style, so two parts that meet inside the circle read
        # as one solid. A part sheet's section has no instances and the
        # key stays absent, exactly as it was.
        if g.get("instance"):
            grp["instance"] = g["instance"]
        groups.append(grp)
    rk = r * k
    hidden = parent.get("hidden", []) \
        if draws_hidden(spec.get("of", "front")) else []
    return {"visible": xf(parent.get("visible", [])),
            "hidden": xf(hidden),
            "hatch_groups": groups,
            "bounds": [[-rk, -rk], [rk, rk]], "detail": True}


# ------------------------------------------------- local (broken-out) sections
# ISO 128-50: a local section is drawn IN PLACE on the view it is cut from,
# bounded by a continuous thin FREEHAND line, and carries no cutting-plane
# indication and no letter — the reader sees where it is because it is
# there. The boundary is drawn as a closed wavy loop for exactly that
# reason: a true circle would read as a detail view's boundary.
LOCAL_BREAK_WAVES = 11
LOCAL_BREAK_AMPLITUDE = 0.025            # of the region's radius


def local_region(spec):
    """((x, y), r) of a local section's region, in its parent view's own
    coordinates — the same frame a detail view's region is stated in."""
    return ((float(spec["center"][0]), float(spec["center"][1])),
            float(spec["radius"]))


def local_key(spec) -> str:
    return f"local:{str(spec.get('label', 'S'))}"


def local_section_job(src, spec):
    """A local section as a job drawn in place (issue #45).

    `src` is the whole assembly projected along the parent view's own
    sight with the material between the reader and the cutting plane
    removed; this clips it to the region and leaves it where it is (the
    detail machinery at k = 1, so the clipping, the hatch loops and the
    per-instance edges are the ones a detail view has always used).

    It draws no hidden edges: it is a cut, and a cut draws what it cuts
    (issue #40)."""
    job = detail_job(src, spec, 1.0)
    job.pop("detail", None)
    job["hidden"] = []
    job["local"] = True
    return job


def punch_regions(job, regions):
    """A copy of `job` with every region in `regions` taken out of its ink
    — the view's visible and hidden edges and each instance's own edges
    alike.

    The material in front of a local section's plane is gone, so the
    outside edges drawn there are gone with it; and because an instance's
    edges go with them, a balloon cannot land in that region on ink the
    sheet no longer draws."""
    if not regions:
        return job
    out = dict(job)
    for key in ("visible", "hidden"):
        prims = job.get(key) or []
        for c, r in regions:
            prims = clip_prims_outside(prims, c, r)
        out[key] = prims
    if job.get("instances") is not None:
        insts = []
        for inst in job["instances"]:
            edges = inst.get("edges") or []
            for c, r in regions:
                edges = clip_prims_outside(edges, c, r)
            insts.append(dict(inst, edges=edges))
        out["instances"] = insts
    return out


def break_line(center, r, props=mw.P):
    """The freehand boundary of a local section: one closed thin loop,
    wavy, so it cannot be read as a detail view's circle."""
    n = 8 * LOCAL_BREAK_WAVES
    pts = []
    for i in range(n):
        a = 2.0 * math.pi * i / n
        rr = r * (1.0 + LOCAL_BREAK_AMPLITUDE
                  * math.sin(LOCAL_BREAK_WAVES * a))
        pts.append((center[0] + rr * math.cos(a),
                    center[1] + rr * math.sin(a)))
    return [mw.polyline(pts, closed=True, props=props)]


def _same_view(a, b) -> bool:
    """Are these two jobs one view's ink? A local section and the view it
    is cut from are (issue #45): its balloons point into the view it sits
    on, and a leader reaching them is not crossing anything of somebody
    else's."""
    if a is b:
        return True
    # other_ink's owners are bare sentinels, not jobs
    of_a = a.get("of_view") if isinstance(a, dict) else None
    of_b = b.get("of_view") if isinstance(b, dict) else None
    return (of_a is not None and of_a is b) \
        or (of_b is not None and of_b is a)


def _free_spot(ctx, layout, w, h, zones=(), prefer_top=True):
    """Free rectangle of w x h in the drawing area, clear of every claim AND
    of the views' dimension gutters (`zones`, as pictorial_box uses them —
    the gutters are still empty at this point and a block parked in one
    takes a dimension's only spot). Scans the upper sheet first and from the
    right, where the reference drawings put a detail; the bottom band is the
    last resort.

    The band between the furniture is searched first and the whole sheet
    only if nothing fits there (`ctx.areas`), so a sheet that fits as it
    always did is drawn as it always was, and the space a widened title
    block leaves at the left is there for the one that does not
    (issue #28)."""
    pad, step = ctx.mm(3.0), ctx.mm(4.0)
    for ax0, ay0, ax1, ay1 in ctx.areas:
        ny = max(0, int((ay1 - pad - h - (ay0 + pad)) / step))
        nx = max(0, int((ax1 - pad - w - (ax0 + pad)) / step))
        rows = range(ny, -1, -1) if prefer_top else range(ny + 1)
        for j in rows:
            yy = ay0 + pad + j * step
            for i in range(nx, -1, -1):
                xx = ax0 + pad + i * step
                r = (xx, yy, xx + w, yy + h)
                if not layout.inside(r) or layout.collides(r):
                    continue
                if any(Layout._overlap(r, z, 0.0) for z in zones):
                    continue
                return r
    return None


def place_detail_view(ctx, layout, part, spec, parent_job, parent_off,
                      zones=(), pad_mm=None):
    """Reserve and draw an enlarged detail view.

    `pad_mm` is the clear ring reserved round it, DETAIL_PAD_MM by default
    — enough for the detail's own dimensions. An ASSEMBLY detail carries no
    dimensions (its balloons go to the sheet's own column), so it asks for
    much less and fits where a dimensioned one would not.

    Returns (records, job, offset) or (records, None, None) when the sheet
    has no room for it — which fails the sheet, like any other annotation
    that cannot be placed."""
    k = detail_factor(part, spec)
    job = detail_job(parent_job, spec, k)
    rk = float(spec["radius"]) * k
    label = str(spec.get("label", "B"))
    if not job["visible"]:
        # the region caught no geometry: the centre is off the view, or the
        # radius is too small. An empty circle on the sheet tells the vendor
        # nothing, so fail loudly rather than ship it.
        layout.unresolved.append(f"detail-{label}-no-geometry")
        return [], None, None
    pad = ctx.mm(DETAIL_PAD_MM if pad_mm is None else pad_mm)
    cap = detail_caption(spec.get("scale", "1:1"), label)
    cap_th = ctx.mm(4.0)
    cap_w = mw.text_w(cap, cap_th)
    cap_h = cap_th + ctx.mm(8.0)           # caption height + its stand-off
    side = 2.0 * rk
    # the island has to hold the CAPTION too: it is wider than the circle
    # on a small detail, and a band nobody reserved is a band the callouts
    # fill, leaving the caption nowhere to go (it then failed the sheet)
    spot = _free_spot(ctx, layout, max(side + 2 * pad, cap_w + ctx.mm(2.0)),
                      side + 2 * pad + cap_h, zones)
    if spot is None:
        layout.unresolved.append(f"detail-{label}-noroom")
        return [], None, None
    # the island: geometry square centred in it, caption band underneath
    cx = (spot[0] + spot[2]) / 2.0
    cy = spot[1] + cap_h + pad + rk
    off = (cx, cy)                 # the detail's own origin is its centre
    layout.claim((cx - rk, cy - rk, cx + rk, cy + rk),
                 f"detail-{label}-view", "view")
    # the caption's own room, claimed with the view it names: one
    # stand-off under it, where _view_label would have put it
    cap_rect = (cx - cap_w / 2.0, cy - rk - cap_h,
                cx + cap_w / 2.0, cy - rk - cap_h + cap_th)
    # kind "caption": a reservation that YIELDS. A callout with nowhere
    # else to go may take it, and the caption then walks its own ladder
    # like any other view label — the band it reserved is the one spot it
    # is sure of, not the only one it can use
    layout.claim(cap_rect, f"label-{cap}", "caption")
    job["caption"] = (cap, cap_rect)
    recs = []
    # boundary: the detail is bounded by the same circle that marks it on
    # the parent view (ISO 128-34 continuous thin line)
    recs.append(mw.circle((cx, cy), rk))
    # the island's own boundary, for the finished sheet to be read against
    # (issue #62): a label standing inside a circle that is not its own
    # reads as part of that enlargement, and nothing on the sheet itself
    # says which circle is a detail's
    ctx._detail_circles = list(getattr(ctx, "_detail_circles", [])) + [
        (cx, cy, rk, label)]
    return recs, job, off


def detail_sheet(spec) -> int:
    """Which sheet of the set a detail view is drawn on (issue #19).

    An assembly's details and the rest of its parts table can go on the
    CONTINUATION sheet: sheet 1 then carries the views and the section,
    sheet 2 the enlargements and their balloons. The region is still
    marked on the view it comes from, on sheet 1, and the letter there
    says which sheet to turn to."""
    try:
        return max(1, int(spec.get("sheet", 1)))
    except (TypeError, ValueError):
        return 1


DETAIL_LETTER_NEAR_MM = 2.0     # how far past its own circle a detail's
                                # letter may sit and still read as its


def detail_marker(ctx, layout, spec, parent_job, parent_off, sheet=None):
    """The circle round the region on the PARENT view, with its letter.

    The circle is ink laid over the view BY DESIGN (it encloses features),
    so it is not collision-tested; the letter is, like every other label.

    And the letter has to stay NEXT TO its own circle (issue #32). A
    letter is placed clear of the view's claim, which a big circle at the
    edge of a view leaves room for — but a small one deep inside it, or
    one NESTED in another detail's circle, has nothing free anywhere near,
    and the ladder walked out to its last rung: a 1.2 mm circle with its
    letter 7 mm away, in a row with the letter of the detail it sits
    inside, naming neither. So a spot further out than the circle's own
    ring is taken only when the letter can be put nowhere nearer; before
    that, the near rings are tried again OVER the view, where a letter
    may go as a section letter does, as long as it lands clear of the
    view's own drawn ink."""
    cen = spec["center"]
    r = float(spec["radius"])
    label = str(spec.get("label", "B"))
    if sheet and sheet > 1:
        label = f"{label} (SH {sheet})"
    cx = cen[0] + parent_off[0]
    cy = cen[1] + parent_off[1]
    recs = [mw.circle((cx, cy), r)]
    h = ctx.mm(4.0)
    tw = mw.text_w(label, h)
    gap = ctx.mm(1.6)
    # upper right of the circle first, then round it: the letter sits
    # OUTSIDE the boundary so it never lands on the detailed features
    cands = []
    for d in (0.0, 2.0, 5.0):
        rr = r + gap + ctx.mm(d)
        for ang in (45, 135, 225, 315, 90, 0, 180, 270):
            a = math.radians(ang)
            px = cx + rr * math.cos(a)
            py = cy + rr * math.sin(a)
            cands.append((px - tw / 2 if abs(math.cos(a)) < 0.3 else
                          (px if math.cos(a) > 0 else px - tw),
                          py - h / 2 if abs(math.sin(a)) < 0.3 else
                          (py if math.sin(a) > 0 else py - h)))
    name = f"detail-letter-{label}"
    # "next to its circle": within the ring the circle itself asks for —
    # a couple of millimetres, or a third of its radius on a big one
    near = r + gap + max(ctx.mm(DETAIL_LETTER_NEAR_MM), 0.35 * r)

    def beside(rect):
        return _seg_rect_dist((cx, cy), (cx, cy), rect) <= near

    rect = layout.place([c for c in cands if beside((c[0], c[1],
                                                     c[0] + tw, c[1] + h))],
                        tw, h, name)
    if rect is None:
        layout.unresolved.pop()
        # over the view, but in a gap in its ink: the letter belongs to
        # the region it circles, and a view's claim is a box, not its ink
        ink = prim_segments(parent_job.get("visible", []), parent_off) \
            + prim_segments(parent_job.get("hidden", []), parent_off)
        for x, y in cands:
            cand = (x, y, x + tw, y + h)
            if not beside(cand) or not layout.inside(cand):
                continue
            if layout.collides(cand, ignore=("view",)):
                continue
            if any(_seg_rect_dist(a, b, cand) < ctx.mm(0.5) for a, b in ink):
                continue
            layout.claim(cand, name)
            rect = cand
            break
    tie = False
    if rect is None:
        # nowhere near it is free — a small circle deep inside a crowded
        # view. The letter then goes where it can be read and a thin line
        # TIES it to its circle, so it still names that region and not
        # the detail it happens to sit beside
        rect = layout.place(cands, tw, h, name)
        tie = rect is not None
    if rect is None:
        return recs                       # already recorded as unresolved
    # WHERE THE LETTER REALLY IS (issue #53): the fan keeps off the
    # pipeline's own labels (knee_spoilt), and what was recorded here was
    # the CLAIM — the box the ladder reserved — not the letter's ink,
    # which mtext draws two thirds of a millimetre lower. So the fan was
    # tested against a box the letter is not in: it avoided rows the
    # letter does not spoil and took rows it does.
    # an attach=3 letter is centred on its point (MusaCAD bdf02a5), so the
    # point is the middle of the box the ladder claimed for it (issue #87)
    at = (rect[0], (rect[1] + rect[3]) / 2.0)
    layout.labels.append((mw.mtext_ink(at, [label], h, attach=3), label))
    if tie:
        # from the circle's edge to the side of the letter it faces
        lx = min(max(cx, rect[0]), rect[2])
        ly = min(max(cy, rect[1]), rect[3])
        ang = math.atan2(ly - cy, lx - cx)
        recs.append(mw.line((cx + r * math.cos(ang), cy + r * math.sin(ang)),
                            (lx, ly), mw.P_ANNO))
    recs.append(mw.mtext(at, label, h, attach=3, props=mw.P_ANNO))
    return recs


def detail_specs(specs, dspec, k, view="detail"):
    """Location dims for a detail view, moved into its enlarged frame.

    A detail's dims are AUTHORED in the parent view's coordinates — true
    millimetres, the same frame as detail_view.center and .radius — so the
    manifest never has to do the k arithmetic. Here they are moved onto the
    enlarged geometry they actually dimension; the value stays true because
    the style carries DIMLFAC = 1/k.

    `view` is which name this detail answers to: a part sheet draws one
    and calls it "detail", an assembly sheet draws several and names each
    "detail:<label>" (issue #64), as its balloons do."""
    cen = dspec["center"]
    out = []
    for sp in specs:
        if sp.get("view") != view:
            out.append(sp)
            continue
        q = dict(sp)
        for key in ("a", "b"):
            q[key] = [(sp[key][0] - cen[0]) * k, (sp[key][1] - cen[1]) * k]
        out.append(q)
    return out


def callout_targets(layout, callouts, offs) -> list:
    """Where the manifest puts each placed callout's arrow, for the
    finished sheet to be read against (issue #89): (words, point, None).
    One that names a SIZE may stand on another point of the same feature
    (feature_edge_anchors), so only a stated spot is asked about."""
    down = {str(w) for _t, _k, w in layout.leaders}
    out = []
    for co in callouts:
        words = str((co.get("lines") or [co])[0].get("text") or "")
        off = offs.get(co.get("view"))
        if "at" not in co or "circle_r" in co or off is None \
                or f"callout-{words[:18]}" not in down:
            continue
        out.append((words, (co["at"][0] + off[0], co["at"][1] + off[1]),
                    None))
    return out


def balloon_targets(plan, views, offs, skip=(), id_by_path=None) -> list:
    """The cut areas each balloon's part has in the view it is ballooned
    in, over every instance of it there, since one balloon stands for them
    all: (its name on the sheet, None, loops)."""
    out = []
    for pid, (view, k) in plan.items():
        job, off = views.get(view), offs.get(view)
        if view in skip or job is None or off is None:
            continue
        name = job["instances"][k].get("name")
        mine = (id_by_path or {}).get(name)
        names = {name} | {i.get("name") for i in job["instances"]
                          if mine is not None
                          and id_by_path.get(i.get("name")) == mine}
        loops = [[(x + off[0], y + off[1]) for x, y in g["outer"]]
                 for g in job.get("hatch_groups", [])
                 if g.get("instance") in names]
        if loops:
            out.append((f"balloon {disp_no(pid)}", None, loops))
    return out


def detail_callouts(callouts, dspec, k, view="detail"):
    """A detail view's callouts, with each `at` moved onto the enlarged
    geometry (issue #89).

    A detail's dimensions, its centre and its radius are all authored in
    the parent view's own millimetres; a callout's `at` was the one thing
    on it that was not, and one stated at the edge of a pin landed in the
    hatch of the part beside it. Read as the parent's it is moved as a
    dimension's points are. An `at` that is NOT in the region read that
    way is in the detail's own enlarged frame, measured from its centre,
    which is how such a callout has had to be written until now: it stays
    where it is, so a sheet drawn before this is the sheet it was."""
    cen, r = dspec["center"], float(dspec["radius"])
    out = []
    for co in callouts:
        if co.get("view") != view or "at" not in co:
            out.append(co)
            continue
        x, y = co["at"][0] - cen[0], co["at"][1] - cen[1]
        if math.hypot(x, y) <= r * (1.0 + 1e-6):
            co = dict(co, at=[x * k, y * k], at_stated=co["at"])
        out.append(co)
    return out


# The stand-offs (printed mm) of a caption placed after the GD&T under its
# view (issue #42): the usual ones, and on past a dimension with a stack of
# frames hung on it
LATE_STANDOFFS = (8.0, 12.0, 16.0, 20.0, 24.0, 28.0, 32.0, 36.0, 40.0, 46.0)


def width_slots(ctx, gdt, anchors) -> list:
    """The room each WIDTH dimension needs under its label for the frames
    hung there (issue #42), as place_fcfs will ask for it: what
    gdt_reserve keeps under a size callout."""
    h, gap = ctx.mm(3.0), ctx.mm(1.2)
    stacks: dict = {}
    for f in gdt.get("frames", []):
        if _target_width(f.get("target"))[0] is not None:
            stacks.setdefault((f.get("view", "front"), f["target"]),
                              []).append(f)
    out = []
    for (view, tgt), frames in stacks.items():
        anc, _problem = resolve_width_anchor(anchors, view, tgt)
        if anc is None:
            continue                # place_fcfs says what is wrong
        x0, y0 = anc["rect"][0], anc["rect"][1]
        w = max(mw.fcf((0, 0), f["symbol"], f["tol"], f.get("refs", []),
                       h)[1] for f in frames)
        tall = len(frames) * 1.8 * h + (len(frames) - 1) * gap
        out.append((x0, y0 - tall - ctx.mm(2.5), x0 + w, y0))
    return out


def detail_caption_records(ctx, layout, job, off, late=False):
    """The caption of a detail view: in the band place_detail_view kept
    for it, or — if a callout with nowhere else to go took that band —
    wherever the view-label ladder can put it. `late` is a caption that
    gave its band up to the GD&T (issue #42) and has none to give back."""
    cap, rect = job.get("caption", (None, None))
    if not cap:
        return []
    if not late:
        layout.unclaim(rect, f"label-{cap}")
    if not layout.collides(rect):
        layout.claim(rect, f"label-{cap}")
        layout.labels.append((rect, cap))
        return [mw.mtext(((rect[0] + rect[2]) / 2.0, rect[3]), cap,
                         ctx.mm(4.0), attach=1)]
    # the band it was kept was taken, so: a shorter stand-off first (a
    # detail's caption may sit closer than a view's), then the ladder,
    # and at the end a caption shifted along under its own circle rather
    # than no caption at all
    mark = len(layout.unresolved)
    recs = _view_label(ctx, layout, job, off, cap,
                       standoffs=((5.0,) + LATE_STANDOFFS if late else
                                  (5.0, 8.0, 12.0, 16.0, 20.0, 24.0)),
                       shifts=(0.0, 0.25, -0.25, 0.45, -0.45))
    if len(layout.unresolved) > mark:
        del layout.unresolved[mark:]
        layout.unresolved.append(
            f"label-{cap}: the detail's caption has nowhere to go — the "
            "band under it is full of leader notes. Move the detail "
            "(`detail_view.center`), shorten or move a callout, or draw "
            "this part on a bigger sheet")
    return recs


def detail_caption(scale: str, label: str) -> str:
    """"DETAIL B (2:1)" — the caption every detail view carries, naming its
    own scale because it differs from the sheet's."""
    return f"DETAIL {label} ({scale})"


# ---------------------------------------------------- layout / annotation

class Layout:
    """Bounding-box claim registry for one sheet's drawing area.

    Everything an annotation places goes through claim()/place(); place()
    walks candidate positions and takes the first that is inside the
    drawing area and clear of prior claims (auto-nudge). Anything that
    cannot be placed is recorded in `unresolved` and fails the sheet."""

    def __init__(self, ctx: mw.SheetContext):
        self.ctx = ctx
        # the whole sheet inside the border, with the title block and the
        # revision table reserved in it: on a widened sheet each of them
        # keeps its A4 width, so the band it leaves at the left is
        # drawing area too (issue #28). On an A4 sheet the two are the
        # same rect and there are no blocks, so nothing here changes.
        self.area = ctx.sheet_area
        self.blocks = tuple(getattr(ctx, "blocks", ()))
        self.claims: list[tuple] = []   # (x0,y0,x1,y1,label,kind)
        # every leader drawn so far, as (tip, knee, label): a bounding box
        # cannot tell a leader crossing another from one running beside it,
        # and two leaders that cross read as pointing at each other's
        # features (issue #18)
        self.leaders: list[tuple] = []
        # the dimension ink, as segments: a leader may not cross a
        # dimension LINE (it reads as part of the dimension), and
        # crossing an extension line is a warning (issue #25)
        self.dim_lines: list[tuple] = []
        self.ext_lines: list[tuple] = []
        # the cutting plane's sight arrows and the pictorial box: ink a
        # leader has no business crossing either
        self.keep_off: list[tuple] = []
        # the sheet's ZONES, so a leader out of one may cross it, and the
        # labels they still have to be given (issue #88)
        self.zones: list[dict] = []
        self.zone_labels: list[dict] = []
        # the pipeline's own LABELS, as (ink rect, what it says): the
        # view captions, the cutting plane's letters, a detail's own
        # letter on the view it came from. A leader through one of these
        # reads as naming it, so a balloon fan keeps off their rows
        # (issue #51). Their own INK, not the room they were claimed —
        # a cutting plane's letter claims the whole sight arrow with it
        self.labels: list[tuple] = []
        self.unresolved: list[str] = []
        # the views' own drawn ink, set by the composer: what a finished
        # pass is weighed against when two of them are compared (#33)
        self.geom: list = []
        # placed, but not as it should be: a leader with nowhere clean to
        # go is still DRAWN — a dropped callout tells the vendor nothing,
        # while a crossing one tells them something imperfectly — and the
        # fault is recorded here, reported per sheet and found again by
        # the layout check on the finished sheet, which stops /export
        # (issue #18)
        self.faults: list[str] = []
        self.flips: list[str] = []      # dims moved to the view's near edge
        self.nudges = 0
        # ask the column's own LINE PITCH between two callouts, and not
        # only the clearance (issue #34); the composer turns it on
        self.keep_pitch = False
        for name, b in self.blocks:
            self.claim(b, name, "reserved")

    @staticmethod
    def _overlap(a, b, pad):
        return not (a[2] + pad <= b[0] or b[2] + pad <= a[0]
                    or a[3] + pad <= b[1] or b[3] + pad <= a[1])

    def inside(self, r) -> bool:
        ax0, ay0, ax1, ay1 = self.area
        if not (r[0] >= ax0 and r[1] >= ay0
                and r[2] <= ax1 and r[3] <= ay1):
            return False
        # the title block and the revision table are inside the sheet's
        # own area and are not drawing area (issue #28)
        return not any(self._overlap(r, b, 0.0) for _n, b in self.blocks)

    def collides(self, r, ignore=(), pad=None) -> bool:
        """0.8 mm from every claim, unless the caller asks for more.

        0.8 mm is enough to keep two pieces of ink apart, and for most
        claims that is the whole question. It is NOT enough to keep two
        LABELS reading as two labels: a stranger that lands within
        ANNO_READ_FRAC of a label's own height reads as a line of the
        column it fell into, which is what the layout check measures
        (issue #33). The check's threshold was written as "the clearance
        the engine keeps", so the engine has to keep it — and with a flat
        0.8 it did not, so on a 3.2 mm label it could place a callout
        1.20 mm from a view caption and then fail its own sheet for it,
        with nothing in the manifest able to move either one."""
        pad = self.ctx.mm(0.8) if pad is None else pad
        return any(self._overlap(r, c[:4], pad) for c in self.claims
                   if c[5] not in ignore)

    # what reads_as_one never counts: claims that are not LABELS — the
    # drawing's own ink, a view, a reservation, a slot kept for a frame,
    # and the pipeline's own pictorial box, which is a PICTURE: a label
    # beside it cannot be read on with it, because there are no words
    # there to read on into (a leader or a label UNDER it is hidden, and
    # layout_check reports that as leader-hidden / annotation-hidden)
    READ_IGNORE = ("line", "view", "reserved", "slot", "pictorial")

    def reads_as_one(self, r, h, ignore=()):
        """Which label standing on this one's LINE it would be read as
        part of, or None (issues #59, #77).

        Crowding is measured in every direction at the clearance two
        blocks of text need; along a line the eye runs from one to the
        next, so the gap there is a READING gap and it scales with the
        letters (layout_check.READ_GAP_FRAC). A `%%c50` dropped 1.87 mm
        from the `THRU` of the bore beside it prints as `%%c50 THRU` — a
        bore the part does not have — and the plain clearance every claim
        keeps is nowhere near enough to stop it.

        `h` is the text's own height, `ignore` further claim kinds the
        caller may stand on (a view caption it is allowed to overprint).
        """
        read_clear = max(self.ctx.mm(0.8), ANNO_READ_FRAC * h)
        wide = layout_check.READ_GAP_FRAC * h
        if wide <= read_clear:
            return None           # the plain clearance already covers it
        grown = (r[0] - wide, r[1], r[2] + wide, r[3])
        skip = tuple(self.READ_IGNORE) + tuple(ignore)
        for c in self.claims:
            if c[5] in skip:
                continue
            if self._overlap(grown, c[:4], 0.0):
                return c[4]
        return None

    def called_out(self) -> list:
        """The words of every callout on the sheet, as (rect, label): the
        claims a leader of the same name runs to. A datum's box, a
        dimension's own label and a note have no leader of their own."""
        names = {lab for _t, _k, lab in self.leaders
                 if str(lab).startswith(("callout-", "dim-"))}
        return [(c[:4], c[4]) for c in self.claims
                if c[5] == "anno" and c[4] in names]

    def reads_as_next(self, r):
        """Which callout this one would be read as one more LINE of, over
        it or under it, or None (issue #34).

        The clearance two labels need not to crowd each other is less
        than the white between the lines of one note, so a diameter that
        cleared the note above it by 1.38 mm stood nearer to it than the
        note's own two lines stand, flush with them, and printed as its
        third. In one column two callouts keep at least the pitch their
        own lines keep; stepped a knee out, a label is in a column of its
        own and may stand closer (layout_check.reads_as_next_line)."""
        h = self.ctx.mm(CALLOUT_TEXT_MM)
        lead = layout_check.STACK_LEADING * h
        for c, name in self.called_out():
            if layout_check.reads_as_next_line(c, r, h, lead) \
                    or layout_check.reads_as_next_line(r, c, h, lead):
                return name
        return None

    def hits(self, r, kinds=("line",)) -> bool:
        """Touch test against one class of claims only (no clearance pad) —
        used to keep leaders from running ALONG dimension ink."""
        return any(self._overlap(r, c[:4], 0.0) for c in self.claims
                   if c[5] in kinds)

    def claim(self, r, label, kind="anno"):
        self.claims.append((r[0], r[1], r[2], r[3], label, kind))

    def snapshot(self):
        """Everything this layout has decided so far, to put back when a
        TRIAL placement is not the one that is kept (issue #20: the
        balloons are placed once to see which of them would have to cross
        a view, and then again with those moved to the view that shows
        them)."""
        return (list(self.claims), list(self.unresolved),
                list(self.leaders), list(self.flips), list(self.faults),
                self.nudges)

    def on_block(self, r) -> bool:
        """Does this rect lie on the template's own furniture — the
        title block or the revision table (issue #57)?

        `inside` asks it of a TEXT rect, and every annotation goes
        through that; a dimension's own LINE did not, because the band
        test ignores the "reserved" claims the blocks are made as (the
        parts-table band is reserved too, and a dimension line may run
        past that). So an overall dimension on the top side of a view
        drew its line and its extension lines straight through the
        revision table's rows, and nothing on either side said so."""
        return any(self._overlap(r, b, 0.0) for _n, b in self.blocks)

    def crossing_ink(self, tip, knee):
        """What this leader would cross that belongs to something else:
        a dimension line, a sight arrow, the pictorial box (issue #25).
        Extension lines are not here — crossing one is a warning, and
        `crosses_extension` asks about those."""
        mine = self.zones_round(tip)
        for a, b, what in list(self.dim_lines) + list(self.keep_off):
            if (a, b) in mine:
                continue
            if _segs_cross(tip, knee, a, b, 0.0):
                return what
        return None

    def zones_round(self, tip) -> set:
        """The outline segments of every zone that goes all the way round
        this arrow's target (issue #88). A leader from inside one to words
        outside HAS to cross it, as a leader to an inner part crosses the
        outlines round it — but a zone is nobody's part, so its outline
        was ink that could never be the leader's own, every knee on the
        sheet was refused, and four pins inside a contact ring could not
        be called out at all."""
        out: set = set()
        for z in self.zones:
            if zone_encloses(z["spec"], tip, z["off"], self.ctx.mm(0.1)):
                out |= z["keys"]
        return out

    def zone_slant(self, tip, knee) -> int:
        """How many of those outlines this leader crosses at a SLANT: it
        may cross one it cannot avoid, as squarely as a knee allows."""
        n, ln = 0, math.dist(tip, knee) or 1.0
        for a, b in self.zones_round(tip):
            d = math.dist(a, b)
            if d < 1e-9 or not _segs_cross(tip, knee, a, b, 0.0):
                continue
            sine = abs((knee[0] - tip[0]) * (b[1] - a[1])
                       - (knee[1] - tip[1]) * (b[0] - a[0])) / (ln * d)
            n += sine < 0.5
        return n

    def near_label(self, tip, knee, clear):
        """The pipeline's own labels this leader passes within `clear` of,
        the ones standing at its own knee excepted (issue #61).

        A leader that ENTERS a label's ink is a fault the layout check
        has reported since issue #36, but entering it is already too
        late: at print resolution, with the pen's own width, a shaft a
        tenth of a millimetre outside the letter reads as touching it.
        So the engine keeps a reading gap, and a rung that cannot is
        turned down by the strict pass before the old ladder runs."""
        out = []
        for r, name in self.labels:
            if layout_check._rect_near(r, knee, clear):
                continue                  # its own words, at its own knee
            g = (r[0] - clear, r[1] - clear, r[2] + clear, r[3] + clear)
            if inside_run(tip, knee, g) > 0.0:
                out.append(name)
        return out

    def crosses_extension(self, tip, knee) -> bool:
        return any(_segs_cross(tip, knee, a, b, 0.0)
                   for a, b, _w in self.ext_lines)

    def arrow_clash(self, tip, knee):
        """The label of a leader whose ARROWHEAD this one would meet, or
        None (issue #29).

        Two arrowheads in one place say nothing: neither arrow can be
        told from the other, and a leader through the tip of somebody
        else's arrow looks like part of it. The crossing is AT that
        leader's end point, which is exactly where leader_crossing does
        not look — a leader legitimately touches the outline it points
        at and the knees of its neighbours."""
        size = self.ctx.mm(DIM_ARROW_MM)
        mine = dim_arrow_tri(tip, knee, size)
        for t, k, lab in self.leaders:
            if math.dist(tip, t) <= size:
                return lab               # the two arrows land together
            if _seg_meets_tri(tip, knee, dim_arrow_tri(t, k, size)) \
                    or _seg_meets_tri(t, k, mine):
                return lab
        return None

    def restore(self, snap) -> None:
        (claims, unresolved, leaders, flips, faults, nudges) = snap
        self.claims = list(claims)
        self.unresolved = list(unresolved)
        self.leaders = list(leaders)
        self.flips = list(flips)
        self.faults = list(faults)
        self.nudges = nudges

    def release(self, kind) -> int:
        """Drop every claim of one kind. The GD&T slots (place_callouts'
        `reserve`) exist to keep a callout's column free while the frames
        and datums find their places; once those are down, what they did
        not use belongs to the notes block like any other free space."""
        n = len(self.claims)
        self.claims = [c for c in self.claims if c[5] != kind]
        return n - len(self.claims)

    def unclaim(self, r, label) -> bool:
        """Give back a claim this label took: a candidate that was free but
        failed a LATER test (a frame that fits under a callout but does not
        read as that callout's, issue #7). Only the exact rect goes."""
        if r is None:
            return False
        for i in range(len(self.claims) - 1, -1, -1):
            c = self.claims[i]
            if c[4] == label and c[:4] == tuple(r):
                del self.claims[i]
                return True
        return False

    def place(self, cands, w, h, label, kind="anno", ignore=()):
        for i, (x, y) in enumerate(cands):
            r = (x, y, x + w, y + h)
            if self.inside(r) and not self.collides(r, ignore):
                if i > 0:
                    self.nudges += 1
                self.claim(r, label, kind)
                return r
        self.unresolved.append(label)
        return None

    def leader_crossing(self, tip, knee):
        """The label of the first leader this one would cross, or None."""
        for t, k, label in self.leaders:
            if _segs_cross(tip, knee, t, k, self.ctx.mm(0.5)):
                return label
        return None

    def leader_crossings(self, tip, knee) -> list:
        """Every leader this one would cross. A leader that has to cross
        one is still better than one that crosses five, so the last-resort
        knee is chosen by this count (issue #18)."""
        return [label for t, k, label in self.leaders
                if _segs_cross(tip, knee, t, k, self.ctx.mm(0.5))]

    def anno_clearance(self, r, ignore=None) -> float:
        """Distance from `r` to the nearest TEXT claim. A symbol that must
        read as belonging to one annotation (a datum box on its callout's
        shoulder) has to stand clear of every other one, or the reader
        pairs it with the wrong label — "%%c60 [A]" when A is the bore's.

        `ignore` is a rect whose claim does not count: the annotation the
        symbol BELONGS to, so the distance measured is to the strangers
        (issue #27)."""
        best = float("inf")
        for c in self.claims:
            if c[5] != "anno":
                continue
            if ignore is not None and all(
                    abs(c[i] - ignore[i]) < 1e-6 for i in range(4)):
                continue
            best = min(best, rect_gap(r, c[:4]))
        return best

    def report(self):
        return {"nudges": self.nudges, "unresolved": self.unresolved,
                "faults": self.faults,
                "flips": self.flips, "claims": len(self.claims)}




# ------------------------------------------------- linear-dim label geometry
# MusaCAD centers a linear dim's label on the dim-line MIDPOINT, baseline
# 0.4h clear of the line, glyphs growing along the TEXT's own up-vector
# (core/dimension.cpp compute_dim_geometry + Justify::Center). For a vertical
# dim the label reads bottom-to-top, so its up-vector is -x: the value always
# sits to the LEFT of the dim line, whichever side of the view the dim is on.
# Model the ink exactly — a boxed (basic) dim has to be framed where the
# glyphs really are.

def rect_gap(a, b) -> float:
    """Shortest distance between two rects (0 when they touch)."""
    dx = max(b[0] - a[2], 0.0, a[0] - b[2])
    dy = max(b[1] - a[3], 0.0, a[1] - b[3])
    return math.hypot(dx, dy)


def dim_label_ink(label, h):
    """Width of a dim label's INK: the pen advance minus the last glyph's
    trailing gap (kAdvance 0.62 vs kGlyphW 0.52 of the height)."""
    return mw.glyph_w(label, h) - 0.1 * h


def dim_label_rect(a, b, line_pt, orient, label, h):
    """Ink rect of the label DIM(a, b, line_pt) will render."""
    w = mw.glyph_w(label, h)
    ink = dim_label_ink(label, h)
    if orient == "h":
        mid = (a[0] + b[0]) / 2.0
        y0 = line_pt[1] + 0.4 * h
        return (mid - w / 2.0, y0, mid - w / 2.0 + ink, y0 + h)
    mid = (a[1] + b[1]) / 2.0
    x1 = line_pt[0] - 0.4 * h
    return (x1 - h, mid - w / 2.0, x1, mid - w / 2.0 + ink)


# ISO 3098 character heights a cramped value may drop to, largest first.
# 1.8 mm is the smallest size in the series and the hard floor: below it the
# value stops being reliably legible on a printed A4 sheet, and the answer
# is then a DRAWING decision (re-dimension from a datum, split the view, or
# waive), never a smaller glyph.
CRAMPED_TEXT_HEIGHTS = (2.5, 1.8)
CRAMPED_TICK_SIZES = (1.6, 1.2, 0.9, 0.7, 0.6, 0.5)   # oblique strokes, mm
CRAMPED_DIMSTYLE = 1        # index of the cut-back-extension style (sheet_dimstyles)
INK_CLEAR = 0.35            # required WHITE gap, printed mm
DIM_PEN = 0.25              # dimension-line pen width, printed mm (lw 25)
# a thresholded raster counts antialiased edge pixels as ink, so a measured
# clearance runs ~0.05 mm tighter than the geometric one (checked at 1200 dpi)
RASTER_AA = 0.05


# DIMSTYLE defaults, printed mm (musa_writer.dimstyle's own derivation)
EXT_OFFSET = 0.6 * 3.0 / 2.5        # gap from the def point to the ext line
EXT_EXTENSION = 1.25 * 3.0 / 2.5    # overshoot past the dim line
EXT_EXTENSION_CRAMPED = 0.15


def sheet_dimstyles(ctx):
    """The dim styles a sheet starts with: index 0 the house ISO style,
    index 1 (CRAMPED_DIMSTYLE) the same with the extension-line overshoot cut
    back to a hairline, for values too wide to sit between their own
    extension lines. dim_style_index() appends more on demand (extension
    lines that have to start further out)."""
    ctx.dimunits = []
    ctx._dimstyle_index = {(EXT_OFFSET, EXT_EXTENSION, 1.0, ""): 0,
                           (EXT_OFFSET, EXT_EXTENSION_CRAMPED, 1.0, ""): 1}
    return [mw.dimstyle(ctx.mm(3.0), ctx.mm(2.5), color=(255, 0, 255)),
            mw.dimstyle(ctx.mm(3.0), ctx.mm(2.5), color=(255, 0, 255),
                        name="Cramped",
                        ext_extension=ctx.mm(EXT_EXTENSION_CRAMPED))]


# DIMPOST for an auxiliary (REFERENCE) dimension: ISO 129-1 prints a value
# other dimensions already define in brackets, without a tolerance. The
# measurement goes where the "<>" is (core/dimension.cpp split_post), so
# the sheet can never print a bracketed value that is not the real one.
REF_POST = "(<>)"


def tol_text(val, symmetric=False) -> str:
    """A tolerance as it is printed after the measurement (issue #41).

    `"tol": "+0.2/0"` is written as it stands — deviations, upper over
    lower, on the one line MusaCAD's dimension text gives us — and
    `"tol_sym": 0.05` is written "%%p0.05", the symmetrical form of
    ISO 14405-1. A value that already carries the sign is left alone, so
    a manifest may spell either out in full."""
    if val is None or val == "":
        return ""
    txt = fmt_val(float(val)) if isinstance(val, (int, float)) \
        else str(val).strip()
    if not txt:
        return ""
    if symmetric and not txt.startswith("%%p"):
        txt = f"%%p{txt}"
    return txt


def dim_tol_text(sp) -> str:
    """The tolerance a location dim or an extent states, or ""."""
    return tol_text(sp.get("tol")) or tol_text(sp.get("tol_sym"), True)


def dim_tol_post(txt: str) -> str:
    """The DIMPOST that prints `txt` after the measurement (issue #41).

    The measurement itself still comes from the def points — MusaCAD
    composes prefix + measurement + suffix and nothing replaces the
    middle (core/dimension.cpp split_post) — so the tolerance can no
    more be faked than the size it qualifies. A tolerance in a leader
    note could be: that is where one had to go before, away from the
    extension lines that show what is measured."""
    return f"<> {txt}" if txt else ""


def dim_post(post=None, ref: bool = False, tol: str = "") -> str:
    """The DIMPOST a location dim composes its measurement into.

    A DIM always prints the distance between its own def points — MusaCAD
    composes prefix + measurement + suffix and nothing replaces the
    middle — so everything a dimension says round its value goes here and
    the value itself can no more be faked than before. The manifest may
    state a `post` of its own (issue #64): "%%c<>" prints a diameter,
    "<> PCD" a pitch circle, "%%c<> PCD" both, which is how a feature
    dimension on an ASSEMBLY sheet says what it measures. A prefix
    replaces the type's own decoration, so it belongs on a linear
    dimension, which is what a location dim is.

    Reference brackets and a tolerance compose INTO that post rather than
    replacing it, so a stated post reduces to exactly today's string when
    there is none: "(<>)" for a reference value (issue #37, ISO 129-1)
    and "<> +0.2/0" for a toleranced one (issue #41)."""
    base = str(post or "").strip() or "<>"
    if ref:
        base = base.replace("<>", "(<>)")
    if tol:
        base = base.replace("<>", f"<> {tol}")
    return "" if base == "<>" else base


def dim_shown(value: str, post: str) -> str:
    """What the reader sees: the measurement composed into its DIMPOST.

    The ENGINE lays this out, not the bare value — the label is what has
    to fit between the extension lines and what every report names."""
    return post.replace("<>", value) if post else value


def extents_tols(src, view) -> dict:
    """{axis: tolerance text} for a view's overall dimensions (#41).

      "extents_tol":     {"w": "+0.2/0"}             the front view
      "extents_tol_sym": {"h": "0.05"}               written %%p0.05
      "extents_tol":     {"section": {"w": "+0.2/0"}}  that view

    A map of AXES means the front view, where the overall dimensions
    normally stand; a map of anything else names the views, as
    `extents_ref` does."""
    out: dict = {}
    for key, sym in (("extents_tol", False), ("extents_tol_sym", True)):
        spec = src.get(key)
        if not isinstance(spec, dict) or not spec:
            continue
        if set(spec) <= {"w", "h"}:
            per = spec if view == "front" else {}
        else:
            per = spec.get(view) or {}
        for ax, val in per.items():
            txt = tol_text(val, sym)
            if txt:
                out[ax] = txt
    return out


def dim_style_index(ctx, ext_offset=EXT_OFFSET, ext_extension=EXT_EXTENSION,
                    lfac=1.0, post=""):
    """Index of a DIMSTYLE with this (ext_offset, ext_extension, lfac), in
    printed mm; created on first use. ext_offset is how far from the def
    point the extension line STARTS — the ISO 129-1 interrupted extension
    line, used when a full-length one would run along drawn edges (a
    cutting-plane line's overshoot, say) that the dim itself cannot move
    away from. `lfac` is DIMLFAC, the factor every measured length is
    multiplied by before it is written: 1/k inside a detail view drawn at k
    times size, so its dimensions read true millimetres."""
    key = (round(ext_offset, 3), round(ext_extension, 3), round(lfac, 6),
           post)
    idx = ctx._dimstyle_index.get(key)
    if idx is None:
        idx = len(ctx.dimstyles)
        ctx.dimstyles.append(
            mw.dimstyle(ctx.mm(3.0), ctx.mm(2.5), color=(255, 0, 255),
                        name=f"Ext{idx}", ext_offset=ctx.mm(ext_offset),
                        ext_extension=ctx.mm(ext_extension)))
        if abs(lfac - 1.0) > 1e-9 or post:
            ctx.dimunits.append(mw.dimunits(idx, lfac, post))
        ctx._dimstyle_index[key] = idx
    return idx


def dot_style_index(ctx):
    """Index of a DIMSTYLE whose leader ends in a filled DOT instead of an
    arrowhead (issue #32).

    ISO 6433: a leader that ends INSIDE the outline of the part it refers
    to ends in a dot, not an arrow — which is where a balloon has to end
    when the part shares every edge it draws. The style is otherwise the
    house one, and it is only created on the sheets that use it, so every
    other sheet writes the dimstyles it always did."""
    key = ("dot",)
    idx = ctx._dimstyle_index.get(key)
    if idx is None:
        idx = len(ctx.dimstyles)
        ctx.dimstyles.append(
            mw.dimstyle(ctx.mm(3.0), ctx.mm(2.5), color=(255, 0, 255),
                        name="Dot", arrow_type=3))
        ctx._dimstyle_index[key] = idx
    return idx


# ------------------------------------------- dimension ink vs view geometry
# A dimension's extension lines are INK, drawn by the renderer from the def
# points to the dim line. Nothing in the placer used to look at them, so a
# dim line parked far from its feature dragged 60-120 mm of magenta across
# the views — along outlines, through hatch, through other features (round-8
# QA). Reconstruct exactly what dimension.cpp will draw and test THAT.

COLLINEAR_ANGLE = 0.026     # sin of ~1.5 deg: "running along", not crossing
COLLINEAR_GAP = 0.45        # printed mm: closer than this reads as one line
COLLINEAR_OK = 1.0          # printed mm of incidental overlap tolerated


def dim_segments(a, b, line_pt, orient, ext_offset, ext_extension):
    """(extension segments, dim-line segment) exactly as core/dimension.cpp
    computes them: feet are the def points projected onto the dim line, the
    extension line runs def+n*ext_offset -> foot+n*ext_extension."""
    d = (1.0, 0.0) if orient == "h" else (0.0, 1.0)

    def foot(p):
        t = (p[0] - line_pt[0]) * d[0] + (p[1] - line_pt[1]) * d[1]
        return (line_pt[0] + d[0] * t, line_pt[1] + d[1] * t)

    exts = []
    for p in (a, b):
        f = foot(p)
        vx, vy = f[0] - p[0], f[1] - p[1]
        ln = math.hypot(vx, vy)
        if ln < 1e-9:
            continue
        nx, ny = vx / ln, vy / ln
        exts.append(((p[0] + nx * ext_offset, p[1] + ny * ext_offset),
                     (f[0] + nx * ext_extension, f[1] + ny * ext_extension)))
    return exts, (foot(a), foot(b))


def _collinear_overlap(p0, p1, q0, q1, gap):
    """Length of q that runs ALONG p (near-parallel and within `gap`)."""
    ux, uy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(ux, uy)
    vx, vy = q1[0] - q0[0], q1[1] - q0[1]
    M = math.hypot(vx, vy)
    if L < 1e-9 or M < 1e-9:
        return 0.0
    ux, uy, vx, vy = ux / L, uy / L, vx / M, vy / M
    if abs(ux * vy - uy * vx) > COLLINEAR_ANGLE:
        return 0.0
    for q in (q0, q1):
        if abs((q[0] - p0[0]) * -uy + (q[1] - p0[1]) * ux) > gap:
            return 0.0
    t0, t1 = sorted(((q0[0] - p0[0]) * ux + (q0[1] - p0[1]) * uy,
                     (q1[0] - p1[0]) * ux + (q1[1] - p1[1]) * uy + L))
    return max(0.0, min(L, t1) - max(0.0, t0))


def _proper_crossing(p0, p1, q0, q1, skip):
    """True if the segments cross transversely, away from p's endpoints by
    more than `skip` (an extension line legitimately starts on an outline)."""
    rx, ry = p1[0] - p0[0], p1[1] - p0[1]
    sx, sy = q1[0] - q0[0], q1[1] - q0[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return False
    qpx, qpy = q0[0] - p0[0], q0[1] - p0[1]
    t = (qpx * sy - qpy * sx) / den
    u = (qpx * ry - qpy * rx) / den
    if not (0.0 <= u <= 1.0 and 0.0 <= t <= 1.0):
        return False
    L = math.hypot(rx, ry)
    return skip / L < t < 1.0 - 1e-9 if L > 0 else False


def dim_ink_conflict(ctx, geom, segs, soft=(), skip=1.2):
    """(worst collinear overlap in printed mm, transverse crossings) between
    a dimension's own segments and the drawn geometry.

    `geom` is part geometry and the cutting-plane line: dimension ink may
    neither run along it nor cross it. `soft` is annotation ink a dimension
    is allowed to CROSS transversely but not run along (the cutting-plane
    arrow strokes: a section arrow stands in every dimension gutter on its
    side, and a 0.5 mm crossing reads as normal drafting)."""
    gap = ctx.mm(COLLINEAR_GAP)
    sk = ctx.mm(skip)
    worst, crossings = 0.0, 0
    for p0, p1 in segs:
        lo = min(p0[0], p1[0]) - gap, min(p0[1], p1[1]) - gap
        hi = max(p0[0], p1[0]) + gap, max(p0[1], p1[1]) + gap
        for q0, q1, hard in [(q[0], q[1], True) for q in geom] + \
                            [(q[0], q[1], False) for q in soft]:
            if (max(q0[0], q1[0]) < lo[0] or min(q0[0], q1[0]) > hi[0]
                    or max(q0[1], q1[1]) < lo[1] or min(q0[1], q1[1]) > hi[1]):
                continue
            ov = _collinear_overlap(p0, p1, q0, q1, gap)
            if ov > worst:
                worst = ov
            if hard and ov == 0.0 and _proper_crossing(p0, p1, q0, q1, sk):
                crossings += 1
    return worst / ctx.mm(1.0), crossings


def ext_clear_offset(ctx, geom, a, b, line_pt, orient):
    """How far from the def points the extension lines must START so they no
    longer run along drawn geometry (0 = the house offset is fine). Used for
    the one conflict a dimension cannot dodge: a def point sitting ON another
    line the drawing must keep (the cutting-plane line through the slots on
    sheet 03 shares the slot centreline the 50 dim references)."""
    gap = ctx.mm(COLLINEAR_GAP)
    need = 0.0
    exts, _ = dim_segments(a, b, line_pt, orient, 0.0, ctx.mm(EXT_EXTENSION))
    for p0, p1 in exts:
        ux, uy = p1[0] - p0[0], p1[1] - p0[1]
        L = math.hypot(ux, uy)
        if L < 1e-9:
            continue
        ux, uy = ux / L, uy / L
        for q0, q1 in geom:
            if _collinear_overlap(p0, p1, q0, q1, gap) <= ctx.mm(COLLINEAR_OK):
                continue
            for q in (q0, q1):
                t = (q[0] - p0[0]) * ux + (q[1] - p0[1]) * uy
                need = max(need, min(t, L))
    return need / ctx.mm(1.0) + (1.0 if need > 0 else 0.0)


def view_geometry(ctx, view_jobs, offs, extra=()):
    """Every black line the sheet draws for its views, as segments: visible
    and hidden edges, section hatch boundaries, plus `extra` (the
    cutting-plane line). This is what dimension ink must not run along."""
    segs = list(extra)
    for name, job in view_jobs.items():
        off = offs.get(name, offs.get("section"))
        segs += prim_segments(job.get("visible", []), off)
        segs += prim_segments(job.get("hidden", []), off)
        for g in job.get("hatch_groups", []):
            for loop in [g["outer"]] + list(g.get("holes", [])):
                pts = [(x + off[0], y + off[1]) for x, y in loop]
                segs += list(zip(pts, pts[1:] + pts[:1]))
    return segs


def _seg_pt_dist(a, b, p):
    vx, vy = b[0] - a[0], b[1] - a[1]
    L2 = vx * vx + vy * vy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * vx
                                               + (p[1] - a[1]) * vy) / L2))
    return math.hypot(p[0] - (a[0] + t * vx), p[1] - (a[1] + t * vy))


def _seg_rect_dist(a, b, r):
    """Distance between a segment and an axis-aligned rect (0 if they meet).
    Exact for convex shapes: where they do not meet, the minimum is
    attained at a vertex of one against the other. Where a segment runs
    clean THROUGH the rect there is no such vertex, so that is asked
    first — it used to come back as the distance to the nearest corner,
    and a label went down across a line longer than itself (issue #88)."""
    if diagram.segs_hit_rect([(a, b)], r):
        return 0.0

    def pt_rect(p):
        dx = max(r[0] - p[0], 0.0, p[0] - r[2])
        dy = max(r[1] - p[1], 0.0, p[1] - r[3])
        return math.hypot(dx, dy)
    corners = ((r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3]))
    return min(pt_rect(a), pt_rect(b),
               min(_seg_pt_dist(a, b, c) for c in corners))


def cramped_dim_style(ctx, label, span, h):
    """ISO 129-1 narrow-dimension treatment, sized by real glyph ink.

    A linear dim's value is ALWAYS centred on the midpoint of the feet
    (core/dimension.cpp:216, unconditional) and its arrowheads always point
    inwards, so a short span has exactly one lever: character height. Step
    down the ISO 3098 series until the drawn ink clears both extension lines
    by INK_CLEAR of white — measuring ink to ink, i.e. allowing for the
    extension line's own 0.25 mm pen — and replace the filled arrowheads
    with oblique strokes short enough to stay clear of the value too.
    Returns (text_height, dim kwargs)."""
    # white + half the extension line's pen + the raster allowance
    need = ctx.mm(INK_CLEAR + DIM_PEN / 2.0 + RASTER_AA)

    def gaps(hh):
        """(left, right) ink-to-extension-line clearances at height hh."""
        adv = mw.glyph_w(label, hh)
        l, r = mw.glyph_ink_span(label, hh)
        return (span / 2.0 - (adv / 2.0 - l), span / 2.0 - (r - adv / 2.0))

    if min(gaps(h)) >= need and span >= ctx.mm(6.0):
        return h, {}
    hh = h
    for cand in CRAMPED_TEXT_HEIGHTS:
        if ctx.mm(cand) < h:
            hh = ctx.mm(cand)
            if min(gaps(hh)) >= need:
                break
    # oblique strokes sit ON the feet at 45 deg and reach up TOWARDS the
    # value, so size them to keep their ink — pen width AND round cap, which
    # extend past the stroke's end point — clear of the value's whole ink
    # BOX. Measuring to its lower-left corner alone is only right while the
    # value fits between its feet: a value WIDER than its own span (2.55 in
    # a 2.55 mm gap, sheet 04) sits over both ticks, and then the vertical
    # gap to the digits' underside is what decides (round-8 QA).
    adv = mw.glyph_w(label, hh)
    l, r = mw.glyph_ink_span(label, hh)
    ink_box = (-adv / 2.0 + l, 0.4 * hh, -adv / 2.0 + r, 1.4 * hh)
    # both pens (the tick's and the glyph's) plus the raster allowance stand
    # between the two centre lines and the white the reader sees
    need_tick = ctx.mm(INK_CLEAR + DIM_PEN + RASTER_AA)
    asz = ctx.mm(CRAMPED_TICK_SIZES[-1])
    for cand in CRAMPED_TICK_SIZES:
        a = ctx.mm(cand)
        # core/dimension.cpp append_arrowhead Tick: d = (u + perp)*size*0.5,
        # i.e. HALF the arrow size along each axis (total length size*sqrt2)
        d = 0.5 * a
        if _seg_rect_dist((-span / 2 - d, -d), (-span / 2 + d, d),
                          ink_box) >= need_tick:
            asz = a
            break
    # the caller resolves the DIMSTYLE (dim_style_index): a cramped value
    # needs the extension lines to STOP at the dim line, because a value
    # wider than its own span (2.55 in a 2.55 mm gap, sheet 04) is centred
    # over its feet by the renderer and cannot dodge them, so the 0.5 h ISO
    # overshoot would print through the digits.
    kw = {"arrow_type": mw.ARROW_TICK, "arrow_size": asz}
    if hh < h:
        kw["text_height"] = hh
    return hh, kw


def dim_line_band(ctx, a, b, line_pt, orient):
    """The dim line's own ink band. Arrowheads are drawn INSIDE the span
    (dimension.cpp append_arrowhead: base = tip + u*size), so the band stops
    at the feet + a hairline margin; claiming an arrow's length BEYOND each
    end used to make neighbouring dims of one chain reject each other."""
    bandw, endw = ctx.mm(1.6), ctx.mm(0.5)
    if orient == "h":
        return (min(a[0], b[0]) - endw, line_pt[1] - bandw,
                max(a[0], b[0]) + endw, line_pt[1] + bandw)
    return (line_pt[0] - bandw, min(a[1], b[1]) - endw,
            line_pt[0] + bandw, max(a[1], b[1]) + endw)


def label_on_geom(ctx, geom, rect, pad_mm=0.3) -> int:
    """How many drawn segments a dimension's LABEL would print over.

    _place_dim tests a label against other ANNOTATIONS and never against the
    drawing's own ink, so a value was free to print across a slot or a hole:
    on one pack a diameter read straight through a keyhole and the layout
    check passed the sheet. Candidates whose label lands on clear paper are
    tried first; a sheet that already had one keeps exactly what it had,
    because the ordering is stable.
    """
    pad = ctx.mm(pad_mm)
    x0, y0 = rect[0] - pad, rect[1] - pad
    x1, y1 = rect[2] + pad, rect[3] + pad
    eps = ctx.mm(0.01)
    edges = (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)),
             ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0)))
    n = 0
    for q0, q1 in geom:
        if (max(q0[0], q1[0]) < x0 or min(q0[0], q1[0]) > x1
                or max(q0[1], q1[1]) < y0 or min(q0[1], q1[1]) > y1):
            continue
        if (x0 <= q0[0] <= x1 and y0 <= q0[1] <= y1) or \
                (x0 <= q1[0] <= x1 and y0 <= q1[1] <= y1):
            n += 1                      # an end of it lies in the text
            continue
        if any(_segs_cross(q0, q1, e0, e1, eps) for e0, e1 in edges):
            n += 1                      # it runs through the text
    return n


def _clear_labels_first(ctx, geom, cands, layout=None, label=""):
    """Stable: candidates whose label is clear of the drawn ink come first.

    When not one of them is clear the dimension still goes down -- a value
    the vendor can read badly beats a dimension the drawing does not carry --
    but the sheet says so, because layout_check cannot: a DIM's label is
    composed by MusaCAD at plot time and is not in the .musa at all.
    """
    if not geom:
        return cands
    scored = sorted((label_on_geom(ctx, geom, c[1]), i, c)
                    for i, c in enumerate(cands))
    if scored and scored[0][0] and layout is not None:
        layout.faults.append(
            f"dim-label-on-ink: {label} has no position whose value lands "
            f"clear of the drawn geometry; it prints over the part")
    return [c for _, _, c in scored]


def _place_dim(ctx, layout, cands, label, grow=0.0):
    """Try (line_pt, text_ink_rect, line_band) candidates: accept the first
    whose TEXT rect — grown by `grow` when the value is boxed (basic) — fits
    AND whose dim-line band does not cross existing text/annotation claims.
    Line-vs-line crossings are normal drafting and ignored.
    Returns (line_pt, ink_rect, claimed_rect)."""
    for i, (lp, rect, band) in enumerate(cands):
        claim = (rect[0] - grow, rect[1] - grow, rect[2] + grow, rect[3] + grow)
        if not layout.inside(claim) or layout.collides(claim):
            continue
        # NOT the pictorial: its stamp is opaque, so a dimension line or an
        # extension line ending inside that frame is simply not printed. It
        # used to claim kind "reserved" with the parts-table band, which this
        # ignores by design, and a 196 dimension ran its extension line into
        # the frame and stopped there.
        if layout.collides(band, ignore=("line", "view", "reserved")):
            continue
        # ... but the TEMPLATE's own furniture is not drawing area at all
        # (issue #57): the vendor reads the revision table and the title
        # block, and a dimension line through either is ink in the
        # furniture, which `inside` has always refused for the label and
        # nothing refused for the line
        if layout.on_block(band):
            continue
        if i > 0:
            layout.nudges += 1
        layout.claim(claim, label)
        return lp, rect, claim
    layout.unresolved.append(label)
    return None, None, None


def _claim_dim_ink(ctx, layout, a, b, line_pt, orient, label):
    """Claim the dim line band and the two extension-line corridors so later
    annotations cannot be overprinted by dim ink — and remember both as
    SEGMENTS, which is what a leader has to be kept off (issue #25)."""
    exts, dline = dim_segments(a, b, line_pt, orient,
                               ctx.mm(EXT_OFFSET), ctx.mm(EXT_EXTENSION))
    layout.dim_lines.append((dline[0], dline[1], f"the dimension {label}"))
    for e in exts:
        layout.ext_lines.append((e[0], e[1], f"an extension line of {label}"))
    band = ctx.mm(1.6)
    # rendered extension lines OVERSHOOT the dim line by ext_extension
    # (1.5 sheet units for our dimstyle) — claim past it
    over = ctx.mm(2.2)
    layout.claim(dim_line_band(ctx, a, b, line_pt, orient),
                 f"dimline-{label}", "line")
    if orient == "h":
        y = line_pt[1]
        for px, py in (a, b):
            yy0, yy1 = sorted((py, y))
            layout.claim((px - band / 4, yy0 - (over if yy0 == y else 0),
                          px + band / 4, yy1 + (over if yy1 == y else 0)),
                         f"dimext-{label}", "line")
    else:
        x = line_pt[0]
        for px, py in (a, b):
            xx0, xx1 = sorted((px, x))
            layout.claim((xx0 - (over if xx0 == x else 0), py - band / 4,
                          xx1 + (over if xx1 == x else 0), py + band / 4),
                         f"dimext-{label}", "line")


def _leader_path_clear(ctx, layout, tip, knee, max_frac=0.25):
    """A leader may CROSS dimension/extension ink — that is normal drafting —
    but must never run ALONG it (a level leader out of a dimensioned hole row
    lands exactly on that row's extension line and the two merge into one
    stroke), and must never cross TEXT at all. Sample the tip->knee segment:
    reject on any text hit, and on spending more than `max_frac` of the
    length inside claimed line ink."""
    length = math.hypot(knee[0] - tip[0], knee[1] - tip[1])
    steps = max(4, round(length / ctx.mm(2.0)))
    tol = ctx.mm(0.4)           # ink-overlap tolerance (running ALONG)
    clr = ctx.mm(0.8)           # text clearance — the registry's own pad
    hit = 0
    for i in range(steps + 1):
        f = i / steps
        px = tip[0] + (knee[0] - tip[0]) * f
        py = tip[1] + (knee[1] - tip[1]) * f
        if layout.hits((px - clr, py - clr, px + clr, py + clr), ("anno",)):
            return False
        if layout.hits((px - tol, py - tol, px + tol, py + tol)):
            hit += 1
    return hit <= max_frac * (steps + 1)


def _segs_cross(a0, a1, b0, b1, eps) -> bool:
    """Do two segments cross TRANSVERSELY, away from both their ends?

    A leader legitimately starts on the outline it points at and ends in a
    column of knees beside its neighbours, so a touch at an endpoint is
    not a crossing; `eps` is how far from either end the intersection has
    to be before it counts."""
    rx, ry = a1[0] - a0[0], a1[1] - a0[1]
    sx, sy = b1[0] - b0[0], b1[1] - b0[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return False                      # parallel: never a crossing
    qpx, qpy = b0[0] - a0[0], b0[1] - a0[1]
    t = (qpx * sy - qpy * sx) / den
    u = (qpx * ry - qpy * rx) / den
    la = math.hypot(rx, ry) or 1.0
    lb = math.hypot(sx, sy) or 1.0
    return (eps / la < t < 1.0 - eps / la
            and eps / lb < u < 1.0 - eps / lb)


# Every dimstyle this pipeline writes carries the same arrow size, and a
# LEADER's arrowhead is drawn at its style's (scene_snapshot.cpp hands
# knee - tip and the size to append_arrowhead).
DIM_ARROW_MM = 2.5


def dim_arrow_tri(tip, knee, size):
    """The triangle MusaCAD fills at a leader's tip: apex on the tip, base
    `size` towards the knee, half-width 0.18*size — dim_arrowhead's own
    proportions, which are core/dimension.cpp's."""
    ux, uy = knee[0] - tip[0], knee[1] - tip[1]
    ln = math.hypot(ux, uy)
    if ln < 1e-9 or size <= 0.0:
        return []
    ux, uy = ux / ln, uy / ln
    px, py = -uy, ux
    bx, by = tip[0] + ux * size, tip[1] + uy * size
    return [(tip[0], tip[1]),
            (bx + px * size * 0.18, by + py * size * 0.18),
            (bx - px * size * 0.18, by - py * size * 0.18)]


def _seg_meets_tri(a, b, tri) -> bool:
    """Does a segment cross into a filled triangle?"""
    if not tri:
        return False
    edges = list(zip(tri, tri[1:] + tri[:1]))
    if any(_segs_cross(a, b, p, q, 0.0) for p, q in edges):
        return True
    return any(_point_in_poly(tri, p) for p in (a, b))


def _crossing_other(layout, tip, knee, label):
    """The label of a leader this one crosses, other than its own."""
    for t, k, lab in layout.leaders:
        if lab != label and _segs_cross(tip, knee, t, k,
                                        layout.ctx.mm(0.5)):
            return lab
    return None


def leader_runs_along(ctx, geom, tip, knee) -> float:
    """Printed millimetres this leader would run ALONG drawn geometry.

    A leader that lies on the outline it points at cannot be told from it
    (ISO 128-22): the arrow stops being an arrow and becomes part of the
    part. Crossing geometry transversely is ordinary drafting and is not
    measured here — only the collinear run (issue #18)."""
    worst, _ = dim_ink_conflict(ctx, geom, [(tuple(tip), tuple(knee))])
    return worst


VIEW_INK_OWN_MM = 2.5       # ink this near the arrow is the feature's own
# Two annotations closer than this FRACTION of their text height read as
# one block: the lines of one callout's own stack stand 0.8 of a height
# apart (place_callouts' 1.8h pitch), so a stranger nearer than half of
# that is read as one of them (issue #33).
ANNO_READ_FRAC = 0.4
CALLOUT_TEXT_MM = 3.2       # a callout's own letters, printed


def view_ink_crossings(ctx, segs, tip, knee) -> int:
    """How many drawn lines of its OWN view this leader crosses on its way
    out, not counting the ink at the arrow itself (issue #33).

    A leader that leaves its feature through the shortest way out crosses
    the silhouette it comes from and nothing else. One that starts on the
    far side of the part — a diameter anchored on the TOP edge with its
    column on the right — crosses the whole view: the outline, the centre
    line and every hidden line between, and arrives saying that it points
    at all of them. That is what this counts, so a rung from the feature's
    near edge is preferred while one exists."""
    n = 0
    own = ctx.mm(VIEW_INK_OWN_MM)
    for a, b in segs:
        if _seg_pt_dist(a, b, tip) <= own:
            continue
        if _segs_cross(tip, knee, a, b, 0.0):
            n += 1
    return n


def _claim_leader_ink(ctx, layout, tip, knee, label):
    """Claim a thin corridor of small rects along a leader's tip->knee
    segment (sampled — a diagonal's single bbox would over-claim) so later
    annotations (FCF stacks, datum boxes, note blocks) cannot sit on
    leader ink. Mirrors _claim_dim_ink; kind "line" keeps line-vs-line
    crossings legal."""
    band = ctx.mm(0.9)
    steps = max(1, round(math.hypot(knee[0] - tip[0], knee[1] - tip[1])
                         / ctx.mm(4.0)))
    for i in range(steps + 1):
        f = i / steps
        px = tip[0] + (knee[0] - tip[0]) * f
        py = tip[1] + (knee[1] - tip[1]) * f
        layout.claim((px - band, py - band, px + band, py + band),
                     f"leader-{label}", "line")
    layout.leaders.append((tuple(tip), tuple(knee), label))


def fmt_val(v: float) -> str:
    return str(round(v)) if abs(v - round(v)) < 0.005 else f"{v:.2f}"


# A dimension's def points are placed full size, so the measured length
# is a difference of two large floats and its last bits depend on where
# the view happens to sit. A value exactly halfway between two printed
# ones then rounds one way on A4 and the other on A3 (issue #26): the
# same 362.625 tube printed "362.63" and "362.62". These snap the def
# points so the measurement is the value and nothing else, and carry a
# tie away from zero, which is how a drawing is read.
TIE_WINDOW = 1e-6           # of the printed step: inside this, a value
                            # IS the tie and the float noise is noise
TIE_NUDGE = 1e-3            # of the printed step: invisible, decisive


def snap_value(v: float, precision: int):
    """The value a dimension on a tie should measure, or None when it is
    not on one.

    Only a tie is touched. Anywhere else the float error (about 1e-10 mm
    on a 362 mm length) cannot reach the rounding boundary, so the value
    prints the same wherever the view sits and the sheet is left exactly
    as it was."""
    step = 10.0 ** -precision
    half = abs(v) / step % 1.0 - 0.5
    if abs(half) > TIE_WINDOW:
        return None
    # exactly halfway: round half AWAY FROM ZERO, whatever the C library's
    # own rounding mode would have made of it
    tie = (round(abs(v) / step - 0.5) + 0.5 + TIE_NUDGE) * step
    return tie if v >= 0 else -tie


def snap_def_points(a, b, orient, precision, lfac=1.0):
    """`b` moved so the dimension measures `snap_value` exactly.

    `orient` is the axis the value is measured along ("h" or "v"), or
    None for a length measured along the line itself (an aligned or
    diameter dim). The move is at most a micrometre of sheet, which no
    paper and no plot can show."""
    if not lfac:
        return b
    axis = {"h": 0, "v": 1}.get(orient)
    if axis is None:
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy)
        snapped = snap_value(ln * lfac, precision) if ln > 1e-12 else None
        if snapped is None:
            return b
        want = snapped / lfac
        return (a[0] + dx * want / ln, a[1] + dy * want / ln)
    d = b[axis] - a[axis]
    snapped = snap_value(abs(d) * lfac, precision)
    if snapped is None:
        return b
    want = snapped / lfac
    want = want if d >= 0 else -want
    return (a[0] + want, b[1]) if axis == 0 else (b[0], a[1] + want)


def prec_for(v: float) -> int:
    """Decimal places a linear DIM needs to print its TRUE measured value.

    The DIMSTYLE default is 0 places, which silently rounded every non-integer
    dimension: three graded clamp shims (4.5, 5.5, 6.5) all printed as one
    integer and a 332.80 blank printed 333. A drawing that states a value it
    does not mean is worse than no drawing, so match fmt_val exactly -- the
    layout already reserves space for that string.
    """
    return 0 if abs(v - round(v)) < 0.005 else 2


def _outboard(steps, floor_mm):
    """Keep only stand-offs clear of an inner (feature) dim line: an overall
    dim always sits OUTSIDE the feature dims on the same side of the view."""
    out = tuple(d for d in steps if d >= floor_mm + 3.0)
    return out or steps


def extents_ref(spec, view) -> tuple:
    """Which of a view's overall dimensions are REFERENCE (issue #37).

    `front_extent_dims: false` is all or nothing, and an overall size the
    feature dimensions already fix is not a requirement — it is given for
    information, in brackets. The manifest says which:

      "extents_ref": ["h"]                  the front view's height
      "extents_ref": {"section": ["w"]}     that view's width

    A bare list means the front view, where the overall dimensions
    normally stand."""
    if not spec:
        return ()
    if isinstance(spec, dict):
        return tuple(spec.get(view) or ())
    return tuple(spec) if view == "front" else ()


def dim_extents(ctx, layout, job, off, *, width_side="top",
                height_side="left", which=("w", "h"), floors=None, geom=(),
                soft=(), ref=(), tol=None):
    """Overall width/height linear dims, auto-nudged offsets. `which`
    restricts the set — a shared-axis section view must not repeat the
    front view's dim for the shared direction. `floors` maps
    "width"/"height" -> the outermost stand-off (printed mm) already taken
    by a feature dim on that side, so the overall dim starts beyond it.
    `geom` is the sheet's drawn view geometry: a candidate whose extension
    or dimension line would run along it (a stacked view's outline, say) is
    rejected the same way a feature dim's is."""
    mn, mx = job["bounds"]
    ox, oy = off
    x0, y0, x1, y1 = mn[0] + ox, mn[1] + oy, mx[0] + ox, mx[1] + oy
    floors = floors or {}
    tols = {ax: t for ax, t in (tol or {}).items() if ax not in ref}
    h = ctx.mm(3.0)
    recs = []
    # coarse reference offsets first (existing sheets keep their spot), then
    # a fine 0.5 mm fallback sweep — a crowded gutter (an inner feature dim
    # whose rotated label eats the next slot) can leave only sub-step gaps
    steps = (8.0, 11.0, 14.0, 17.0, 18.5, 20.0, 24.0, 28.0, 32.0, 36.0)
    steps += tuple(d for d in (8.0 + 0.5 * k for k in range(57))
                   if d not in steps)

    def build(a, b, orient, lps, label):
        cands = []
        for lp in lps:
            exts, dline = dim_segments(a, b, lp, orient, ctx.mm(EXT_OFFSET),
                                       ctx.mm(EXT_EXTENSION))
            worst, cross = dim_ink_conflict(ctx, geom, exts + [dline], soft)
            if worst > COLLINEAR_OK or cross:
                continue
            cands.append((lp, dim_label_rect(a, b, lp, orient, label, h),
                          dim_line_band(ctx, a, b, lp, orient)))
        return cands

    def ref_style(axis):
        """The dim's style when the manifest says something about it: a
        reference value in brackets, or a tolerance after the
        measurement — both through DIMPOST, so what stands between them
        is the measured def-point distance and nothing else."""
        post = REF_POST if axis in ref else dim_tol_post(tols.get(axis, ""))
        return {"style": dim_style_index(ctx, post=post)} if post else {}

    if "w" in which:
        label = fmt_val(x1 - x0)
        if "w" in ref:
            label = f"({label})"
        elif "w" in tols:
            # the label is what the reader sees, so the tolerance is part
            # of it here: it sizes the gap the dimension line leaves
            label = f"{label} {tols['w']}"
        sign = 1 if width_side == "top" else -1
        ybase = y1 if width_side == "top" else y0
        a, b = (x0, ybase), (x1, ybase)
        lps = [((x0 + x1) / 2, ybase + sign * ctx.mm(d))
               for d in _outboard(steps, floors.get("width", 0.0))]
        lp, _, _ = _place_dim(ctx, layout,
                              _clear_labels_first(ctx, geom,
                                                  build(a, b, "h", lps, label),
                                                  layout, f"dim-w-{label}"),
                              f"dim-w-{label}")
        if lp is not None:
            prec = prec_for(x1 - x0)
            recs.append(mw.dim(0, a, snap_def_points(a, b, "h", prec), lp,
                               precision=prec, **ref_style("w")))
            _claim_dim_ink(ctx, layout, a, b, lp, "h", label)
    if "h" in which:
        label = fmt_val(y1 - y0)
        if "h" in ref:
            label = f"({label})"
        elif "h" in tols:
            label = f"{label} {tols['h']}"
        sign = -1 if height_side == "left" else 1
        xbase = x0 if height_side == "left" else x1
        a, b = (xbase, y0), (xbase, y1)
        lps = [(xbase + sign * ctx.mm(d), (y0 + y1) / 2)
               for d in _outboard(steps, floors.get("height", 0.0))]
        lp, _, _ = _place_dim(ctx, layout,
                              _clear_labels_first(ctx, geom,
                                                  build(a, b, "v", lps, label),
                                                  layout, f"dim-h-{label}"),
                              f"dim-h-{label}")
        if lp is not None:
            prec = prec_for(y1 - y0)
            recs.append(mw.dim(0, a, snap_def_points(a, b, "v", prec), lp,
                               precision=prec, **ref_style("h")))
            _claim_dim_ink(ctx, layout, a, b, lp, "v", label)
    return recs


def view_rects(views: dict, offs: dict) -> list:
    """Each view's box on the sheet."""
    return [(j["bounds"][0][0] + offs[v][0], j["bounds"][0][1] + offs[v][1],
             j["bounds"][1][0] + offs[v][0], j["bounds"][1][1] + offs[v][1])
            for v, j in views.items()]


def side_pinned_one(asm: dict) -> bool:
    """Does the manifest ask for ONE balloon column? It stands on the
    right, where that word has always put it."""
    return asm.get("balloon_sides") == "one"


def extent_dims_spec(asm: dict):
    """Where an assembly sheet's overall dimensions go, or None for none
    (issue #30).

    The balloon columns stand on both sides of the views and the fan
    reaches across the top of the drawing area — which is exactly where
    the front view's own overall dims are placed, so seven balloon
    leaders crossed a dimension line and the only way out was to drop
    the overall dimensions altogether. A test facility asks for them, so
    the manifest says where they go instead:

      "extent_dims": "front" | "section" | "none"
      "extent_dims": {"view": ..., "which": ["w"], "width_side": "bottom",
                      "height_side": "right"}

    The section carries no balloons when every part is ballooned on the
    front view, and the room below it is free. Omitted = "front", today's
    sheet exactly; `front_extent_dims: false` still means none."""
    if not asm.get("front_extent_dims", True):
        return None
    spec = asm.get("extent_dims", "front")
    if isinstance(spec, str):
        spec = {"view": spec}
    view = spec.get("view") or "front"
    if view == "none":
        return None
    return {"view": view,
            "which": tuple(spec.get("which") or ("w", "h")),
            # which of them are REFERENCE values, in brackets (issue #37)
            "ref": tuple(spec.get("ref") or ()),
            # and which carry a tolerance after the measurement (#41)
            "tol": {ax: txt for ax, txt in
                    ((ax, tol_text(v)) for ax, v in
                     (spec.get("tol") or {}).items())
                    if txt} | {ax: txt for ax, txt in
                               ((ax, tol_text(v, True)) for ax, v in
                                (spec.get("tol_sym") or {}).items())
                               if txt},
            # the outer side of a section drawn below the front view is
            # its bottom: the inter-view gap is the front view's
            "width_side": spec.get("width_side")
            or ("bottom" if view == "section" else "top"),
            "height_side": spec.get("height_side") or "left"}


def detail_covered_radii(parent_job, det_job, spec, k, suppressed=(),
                        limit=4):
    """TRUE-mm radii the DETAIL dimensions, which the view it was taken
    from must not dimension again (issue #36).

    A small round feature is called out on the detail, where it is
    legible — `suppress_dia_dim` and all — and the parent still got the
    engine's own diameter dim for the same circle: the feature was
    dimensioned twice, to two different precisions, and on a small parent
    view the automatic label's leader had nowhere to go but past the
    detail's own circle and letter (in the case found, straight through
    the letter B). `suppress_radii` could not reach it: a detail's
    callout silences a radius in the DETAIL, and the parent has no
    callout of its own to carry the list.

    The detail circle on the parent already sends the reader there, so
    every radius the detail dimensions — by a callout of its own
    (`suppressed`, the radii its callouts name) or by its own automatic
    diameter dim — is covered here. A radius is only covered when EVERY
    circle of that size in the parent lies inside the region: four holes
    of one size with one of them enlarged are still three holes the
    parent has to dimension.
    """
    cen = (float(spec["center"][0]), float(spec["center"][1]))
    reg = float(spec["radius"])
    circles = sorted((pr for pr in det_job.get("visible", [])
                      if pr["t"] == "circle"), key=lambda c: -c["r"])
    out, seen, auto = [], set(), 0
    for c in circles:
        key = round(c["r"], 3)
        if key in seen:
            continue
        seen.add(key)
        named = any(abs(c["r"] - sr) < 0.05 for sr in suppressed)
        if not named:
            if auto >= limit:
                continue          # the detail's own dim budget is spent
            auto += 1
        true_r = c["r"] / k
        if any(math.hypot(pr["c"][0] - cen[0], pr["c"][1] - cen[1])
               + pr["r"] > reg + 1e-6
               for pr in parent_job.get("visible", [])
               if pr["t"] == "circle" and abs(pr["r"] - true_r) < 0.05):
            continue              # another of that size is outside the ring
        out.append(round(true_r, 3))
    return out


def dim_circles(ctx, layout, job, off, suppress=(), limit=4, lfac=1.0,
                geom=()):
    """Diameter dims for distinct hole radii; angle candidates dodge
    collisions; radii in `suppress` are handled by callouts instead.
    `lfac` is the view's DIMLFAC (1/k in a detail view), so the label reads
    the true diameter of geometry drawn at k times size.
    Returns (records, {radius_key: text_rect}) — the rects anchor FCFs."""
    ox, oy = off
    h = ctx.mm(3.0)
    mnb, mxb = job["bounds"]
    vrect = (mnb[0] + ox, mnb[1] + oy, mxb[0] + ox, mxb[1] + oy)
    seen, recs, rects = set(), [], {}
    circles = sorted((pr for pr in job["visible"] if pr["t"] == "circle"),
                     key=lambda c: -c["r"])
    for c in circles:
        key = round(c["r"], 3)
        if key in seen or len(recs) >= limit:
            continue
        if any(abs(c["r"] - s) < 0.05 for s in suppress):
            continue
        seen.add(key)
        # every failed attempt below records itself as unresolved; the ones
        # that were only a rejected FIRST CHOICE get rolled back once this
        # radius lands somewhere, so the sheet is not failed for a dim it
        # actually carries (a ring too narrow for its own label fell into
        # the leader fallback, succeeded, and still failed the sheet)
        mark = len(layout.unresolved)
        cx, cy = c["c"][0] + ox, c["c"][1] + oy
        dia = 2.0 * c["r"]
        shown = dia * lfac            # what the reader sees (detail: dia/k)
        label = "%%c" + fmt_val(shown)
        tw = mw.text_w(label, h)
        placed = None
        for deg in (45, 135, 315, 225):
            ang = math.radians(deg)
            ex = cx + c["r"] * math.cos(ang)
            ey = cy + c["r"] * math.sin(ang)
            # MusaCAD renders the label LEFT-JUSTIFIED at edge + 0.4h
            # outward (dimension.cpp) — model that exact rect
            tx = ex + math.cos(ang) * 0.4 * h
            ty = ey + math.sin(ang) * 0.4 * h
            rect = (tx, ty, tx + tw, ty + 1.4 * h)
            # text must sit fully inside or fully outside the view box,
            # never straddling its outline (glyphs clipped by edges)
            fully_in = (rect[0] >= vrect[0] and rect[1] >= vrect[1]
                        and rect[2] <= vrect[2] and rect[3] <= vrect[3])
            fully_out = (rect[2] < vrect[0] or rect[0] > vrect[2]
                         or rect[3] < vrect[1] or rect[1] > vrect[3])
            if not (fully_in or fully_out):
                continue
            # ...and keep clear of the arc being dimensioned: a horizontal
            # label grazing its own circle reads badly (round-4 QA). Fully
            # inside or fully outside the arc, with clearance.
            clr = ctx.mm(1.0)
            near_x = min(max(cx, rect[0]), rect[2])
            near_y = min(max(cy, rect[1]), rect[3])
            far = max(math.hypot(px - cx, py - cy)
                      for px in (rect[0], rect[2])
                      for py in (rect[1], rect[3]))
            if not (far < c["r"] - clr
                    or math.hypot(near_x - cx, near_y - cy) > c["r"] + clr):
                continue
            # ...and off the drawn ink. layout.place ignores "view" here, so
            # nothing else stops the value printing across a slot or a hole:
            # on one pack a diameter read straight through a keyhole. When no
            # angle leaves the label on clear paper the loop falls through to
            # the leader below, which is the standard answer anyway.
            if label_on_geom(ctx, geom, rect):
                continue
            r = layout.place([(tx, ty)], tw, 1.4 * h, f"dim-{label}",
                             ignore=("view",))
            if r is not None:
                prec = None if abs(shown - round(shown)) < 0.005 else 2
                # line_pt ON the circle = MusaCAD's edge-label layout (the
                # rect modelled above); a line_pt off the circle is taken as
                # the label position itself (dimension.cpp), so never (0, 0)
                # a diameter measures twice the radius vector, so the
                # vector carries half the snapped value (issue #26)
                e2 = snap_def_points((cx, cy), (ex, ey), None,
                                     prec if prec is not None else 0,
                                     2.0 * lfac)
                recs.append(mw.dim(3, (cx, cy), e2, e2,
                                   style=dim_style_index(
                                       ctx, lfac=lfac) if lfac != 1.0 else 0,
                                   precision=prec))
                rects[key] = r
                placed = r
                break
        if placed is None:
            # edge feature: no angle clears the outline — standard leader
            # callout into the right band instead of a diameter dim
            # angled leaders first — a 0-deg leader rides the feature's
            # own centerline mark — and the knee steps further out when
            # the near column is taken, as a callout's does (issue #18:
            # one column of knees is not enough once a leader may not
            # cross another)
            # ... and READING room first (issue #33): this label is a
            # stranger in the callout column, and dropped between two
            # notes at the bare 0.8 mm the engine keeps between claims it
            # reads as a line of whichever it is nearest — the column's
            # own notes stand 2.5 mm apart. So a rung that leaves it
            # ANNO_READ_FRAC of its own height clear of every other
            # annotation is taken first, and one that crosses the view it
            # points into is passed over while a cleaner one is left.
            for strict in (True, False):
                if placed is not None:
                    break
                for kdx, dy in ((kdx, dy)
                                for kdx in (8.0, 16.0, 24.0)
                                for dy in (8.0, -8.0, 14.0, -14.0, 20.0,
                                           -20.0, 26.0, -26.0, 0.0)):
                    kx = vrect[2] + ctx.mm(kdx)
                    ky = cy + ctx.mm(dy)
                    # the LEADER's label sits with its BASELINE on the knee
                    ink = mw.leader_text_ink((kx, ky), label, h, ctx.mm(2.5))
                    ang = math.atan2(ky - cy, kx - cx)
                    tip = (cx + c["r"] * math.cos(ang),
                           cy + c["r"] * math.sin(ang))
                    if geom and leader_runs_along(ctx, geom, tip,
                                                  (kx, ky)) > COLLINEAR_OK:
                        continue         # along an outline (issue #18)
                    if layout.leader_crossing(tip, (kx, ky)):
                        continue
                    if layout.crossing_ink(tip, (kx, ky)):
                        continue         # a dim line, a sight arrow, the
                                         # pictorial box (issue #25)
                    if strict:
                        if layout.anno_clearance(ink) < ANNO_READ_FRAC * h:
                            continue
                        # ...and not on the LINE of a label already
                        # there (issue #77). Clearance is a DISTANCE and
                        # says nothing about direction: a %%c50 dropped
                        # 1.87 mm to the right of the THRU of the bore
                        # beside it stood a comfortable 1.87 mm from
                        # every claim and printed "%%c50 THRU", a bore
                        # the part does not have. The ladder asks what
                        # layout_check asks (labels-read-as-one) — as
                        # place_callouts has since issue #59, while this
                        # fallback, which drops a stranger into the
                        # callout column, did not.
                        if layout.reads_as_one(ink, h):
                            continue
                        if layout.keep_pitch and layout.reads_as_next(ink):
                            continue         # (issue #34)
                        if geom and view_ink_crossings(ctx, geom, tip,
                                                       (kx, ky)):
                            continue
                        # ...and the VALUE itself off the drawn ink. The
                        # angled path above tests this; this fallback did
                        # not, so a %%c6 printed across the hole cluster it
                        # pointed at, on both views of a real sheet.
                        if geom and label_on_geom(ctx, geom, ink):
                            continue
                    # asked BEFORE the claim is made, or the label
                    # would be found to read as one with itself
                    reads = layout.reads_as_one(ink, h)
                    r = layout.place([(ink[0], ink[1])], ink[2] - ink[0],
                                     ink[3] - ink[1], f"dim-{label}")
                    if r is not None:
                        if geom and label_on_geom(ctx, geom, ink):
                            layout.faults.append(
                                f"dim-label-on-ink: {label} prints over the "
                                f"view it points into; no knee on this sheet "
                                f"keeps its value clear of the part")
                        if reads:
                            # no rung on this sheet keeps it off the line
                            # of another label, so it is drawn where it
                            # reads least badly and the sheet says what
                            # that costs (issue #77)
                            layout.faults.append(
                                f"dim-label-reads-as-one: {label} prints on "
                                f"the same line as {reads!r}, near enough "
                                "to read as one callout — dimension this "
                                "feature with a callout of its own "
                                "(`callouts` with `suppress_radii`), "
                                "shorten the note beside it, or give the "
                                "sheet a bigger paper")
                        recs.append(mw.leader(tip, (kx, ky), label, h,
                                         props=mw.P_ANNO))
                        _claim_leader_ink(ctx, layout, tip, (kx, ky),
                                          f"dim-{label}")
                        rects[key] = r
                        placed = r
                        break
        if placed is not None:
            del layout.unresolved[mark:]
        else:
            del layout.unresolved[mark:]
            layout.unresolved.append(f"dim-{label}")
    return recs, rects


# Knee stand-offs a callout may use, printed mm out from the view edge. The
# LAST one sizes the annotation band (annotation_band_width): every extra
# step widens the band and eats the opposite gutter, where the height dim
# lives, so keep the ladder short.
CALLOUT_KNEE_STEPS = (10.0, 18.0, 26.0)
KNEE_BESIDE_MM = 16.0       # how far past its own view a callout's knee
                            # may step before it is in another view's column


def annotation_band_width(ctx, callouts, gdt, views=None):
    """Width (sheet units) an annotation column needs: the widest callout
    stack / feature-control-frame stack that lands there, plus the leader
    knee stand-off and a clearance. Stacked views share one column, so by
    default every view's callouts are counted; `views` narrows it to one
    side of a side-by-side pair, which gets its OWN column (issue #13).
    Mirrors the sizing inside place_callouts()/place_fcfs() — keep the
    three in step."""
    h_co, h_f = ctx.mm(3.2), ctx.mm(3.0)
    need = 0.0
    if views is not None:
        callouts = [co for co in callouts
                    if co.get("view", "front") in views]
        gdt = {"frames": [f for f in gdt.get("frames", [])
                          if f.get("view", "front") in views]}
    for co in callouts:
        lines = co.get("lines") or [{"text": co["text"]}]
        s, gap = 1.2 * h_co, 0.45 * h_co
        # the same INK metric place_callouts claims with — text_w's
        # over-estimate would inflate the band by a couple of glyphs and
        # steal that width from the opposite gutter
        need = max(need, max((s + gap if ln.get("sym") else 0.0)
                             + mw.glyph_ink_w(ln["text"], h_co)
                             for ln in lines))
    for f in gdt.get("frames", []):
        if f["target"] == "datum_A_face":
            continue
        need = max(need, mw.fcf((0, 0), f["symbol"], f["tol"],
                                f.get("refs", []), h_f)[1])
    # the column has to hold the widest stack AT THE OUTERMOST knee step
    # (place_callouts walks its knee past the view's own dim column and tag
    # tags), plus the knee->text offset and breathing space
    return need + ctx.mm(CALLOUT_KNEE_STEPS[-1] + 1.5 + 3.0) if need else 0.0


def fit_lines(s, h, avail):
    """Break one callout string on its spaces so every piece's INK fits
    `avail` — a note is re-flowed to the column it gets, never truncated and
    never shrunk (ASME Y14.5 hole notes routinely run two or three lines).
    A single word wider than the column is kept whole."""
    if avail <= 0 or mw.glyph_ink_w(s, h) <= avail:
        return [s]
    out, cur = [], ""
    for w in s.split(" "):
        trial = f"{cur} {w}" if cur else w
        if cur and mw.glyph_ink_w(trial, h) > avail:
            out.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        out.append(cur)
    return out or [s]


def size_callouts(part, view, rad, target=None):
    """The callouts in `view` carrying the size of a feature of radius
    `rad` (TRUE millimetres), narrowed by the target's selector when it has
    one. A detail view draws its geometry k times size, so its circle_r is
    k times the true radius and the comparison follows it."""
    k = 1.0
    if view == "detail":
        spec = part.get("detail_view") or {}
        if spec:
            k = detail_factor(part, spec)
    out = [co for co in part.get("callouts") or []
           if co.get("view", "front") == view and "circle_r" in co
           and abs(float(co["circle_r"]) - rad * k) < 0.0015]
    sel = _target_parts(target)[1] if target else None
    if sel is not None:
        out = [co for co in out
               if _anchor_matches(feature_anchor(view, co["circle_r"],
                                                 (0, 0, 0, 0),
                                                 cid=co.get("id"),
                                                 at=co.get("at")), sel)]
    return out


def gdt_reserve(ctx, part) -> dict:
    """Room each size callout must keep BELOW its text for the GD&T hung on
    it: the frame stack that has to touch it, and the datum box on its
    shoulder, as {(view, circle_r): height}.

    A column of `at` callouts stacks 8 mm apart, which leaves no slot for
    either (issue #7). Reserving it makes the room the drawing needs, so
    this runs on a RETRY pass: a sheet whose GD&T already placed keeps the
    layout it had."""
    g = part.get("gdt") or {}
    h, gap = ctx.mm(3.0), ctx.mm(1.2)
    need: dict = {}
    frames_by: dict = {}
    for f in g.get("frames", []):
        tgt = f.get("target", "")
        rad = _target_radius(tgt)
        if rad is None:
            continue
        view = f.get("view", "front")
        for co in size_callouts(part, view, rad, tgt):
            frames_by.setdefault((view, round(co["circle_r"], 3)),
                                 []).append(f)
    for key, frames in frames_by.items():
        need[key] = need.get(key, 0.0) + (len(frames) * 1.8 * h
                                          + (len(frames) - 1) * gap
                                          + ctx.mm(3.5))
    for d in g.get("datums", []):
        tgt = d.get("target", "")
        rad = _target_radius(tgt)
        if rad is None:
            continue
        view = d.get("view", "front")
        for co in size_callouts(part, view, rad, tgt):
            key = (view, round(co["circle_r"], 3))
            need[key] = need.get(key, 0.0) + 1.7 * ctx.mm(3.2) + ctx.mm(3.5)
    return need


def callout_anchor(co, job, off):
    """(x, y, feature radius) this callout's leader points at, in sheet
    coordinates — an `at` point as given, else the circle of that radius
    in the topmost row and, within it, the one NEAREST the right-hand band
    (the shortest leader crosses the least other annotation). None when
    the view draws no such circle."""
    ox, oy = off
    if "at" in co:
        return (co["at"][0] + ox, co["at"][1] + oy, 0.0)
    matches = [p for p in job["visible"] if p["t"] == "circle"
               and abs(p["r"] - co["circle_r"]) < 0.05]
    if not matches:
        return None
    top = max(p["c"][1] for p in matches)
    row = [p for p in matches if abs(p["c"][1] - top) < 0.05]
    c = max(row, key=lambda p: p["c"][0])
    return (c["c"][0] + ox, c["c"][1] + oy, c["r"])


def feature_edge_anchors(co, job, off, anchor, tol=0.05):
    """Other points on the SAME feature this callout's arrow may land on
    (issue #29).

    A diameter callout anchored by `at` points at one of the two lines a
    cylinder is drawn as. Its leader may have to cross the extension
    lines of the length dimensions above the view, where one from the
    other END of that edge, or from the feature's other edge, crosses
    nothing — and it is the same circle either way, so the callout still
    names the feature the designer named. Only a callout carrying
    `circle_r` gets them: with no size there is no feature for another
    point to be ON, and a note's arrow means the spot it was put on.

    The candidates come off the DRAWN ink: the segment the stated point
    lies on gives its two ends (stepped a little inside, so the arrow
    lands on the edge and not on its corner) and its middle, then a
    segment parallel to it 2r away — a cylinder's other silhouette line
    — gives the same three."""
    if "at" not in co or "circle_r" not in co:
        return []
    try:
        r = float(co["circle_r"])
    except (TypeError, ValueError):
        return []
    if r <= 0.0:
        return []
    ax, ay = anchor[0], anchor[1]
    segs = [(a, b) for a, b in prim_segments(job.get("visible", []), off)
            if math.dist(a, b) > tol]
    home = None
    for a, b in segs:
        if _seg_pt_dist(a, b, (ax, ay)) > tol:
            continue
        if home is None or math.dist(a, b) > math.dist(*home):
            home = (a, b)
    if home is None:
        return []
    out = []
    for edge in [home] + _parallel_edges(segs, home, 2.0 * r, tol):
        a, b = edge
        length = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        inset = min(length * 0.1, 2.0)
        # the end nearest the annotation band first: the shortest leader
        # crosses the least, which is callout_anchor's own rule
        pts = sorted(((a[0] + ux * s, a[1] + uy * s)
                      for s in (inset, length - inset, length / 2.0)),
                     key=lambda p: -p[0])
        out += [(p[0], p[1], 0.0) for p in pts
                if math.dist(p, (ax, ay)) > tol]
    return out


def _parallel_edges(segs, home, dist, tol):
    """The segments parallel to `home` and `dist` away from it, overlapping
    it along its own direction: a cylinder's other silhouette line."""
    a, b = home
    length = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    out = []
    for p, q in segs:
        ln = math.dist(p, q)
        vx, vy = (q[0] - p[0]) / ln, (q[1] - p[1]) / ln
        if abs(ux * vy - uy * vx) > 0.01:
            continue                      # not parallel
        across = abs((p[0] - a[0]) * -uy + (p[1] - a[1]) * ux)
        if abs(across - dist) > max(tol, 0.01 * dist):
            continue
        t0 = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy
        t1 = (q[0] - a[0]) * ux + (q[1] - a[1]) * uy
        if min(t0, t1) > length - tol or max(t0, t1) < tol:
            continue                      # alongside, not beside
        out.append((p, q))
    out.sort(key=lambda e: -math.dist(*e))
    return out


def fan_order(ctx, callouts, view_jobs, offs, by_view=True):
    """The callouts of a sheet in the order their arrows appear FROM THE
    COLUMN their knees share (issue #18).

    Knees are handed out from each callout's own level outward, so when
    two callouts are placed in an order that disagrees with the order
    their arrows are seen in, the second reaches past the first and the
    two leaders cross. Seen from the middle of the column, the arrows lie
    at different ANGLES, and taking them in that order makes a fan, which
    cannot cross itself. The angle is what matters rather than the height:
    the callouts of a turned part all sit on one bore line, where height
    says nothing and the arrow nearest the column must still be served
    last. (The balloon fan is ordered the same way, for the same reason.)

    The manifest's own order is the tie-break and the fallback for
    anything the views do not place, so this is a REORDERING, never a
    dropping."""
    anchors, keys = {}, {}
    for i, co in enumerate(callouts):
        view = co.get("view", "front")
        job = view_jobs.get(view)
        if job is None:
            continue
        anc = callout_anchor(co, job, offs[view])
        if anc is not None:
            anchors[i] = (view, anc)
    for view in {v for v, _ in anchors.values()}:
        job = view_jobs[view]
        mine = [(i, a) for i, (v, a) in anchors.items() if v == view]
        kx = job["bounds"][1][0] + offs[view][0] \
            + ctx.mm(CALLOUT_KNEE_STEPS[0])
        py = sum(a[1] for _, a in mine) / len(mine)
        for i, a in mine:
            keys[i] = -math.atan2(a[1] - py, -(a[0] - kx) or 1e-9)
    # by VIEW first: each view's callouts share a column of their own, so
    # an angle measured at one of them says nothing about the other
    rank = {}
    for i, co in enumerate(callouts):
        view = co.get("view", "front")
        if view in view_jobs:
            rank.setdefault(view, len(rank))
    unplaced = len(rank) + 1
    order = sorted(range(len(callouts)),
                   key=lambda i: ((rank.get(callouts[i].get("view",
                                                             "front"),
                                            unplaced),)
                                  if by_view else ()) +
                   (i not in keys, keys.get(i, 0.0), i))
    return [callouts[i] for i in order]


# which side of its view a callout's words may stand on (issue #89)
CALLOUT_SIDES = ("left", "right", "top", "bottom")
CALLOUT_EDGE_FRAC = 0.25       # of the view's width, from its left edge
CALLOUT_TEXT_GAP_MM = 0.9      # between a left-hand knee and its words


def callout_sides(co, job, anchor, off, near=False) -> tuple:
    """The sides of its view this callout's words are tried on, in order
    (issue #89).

    A callout's own `side` is a decision and is the only one tried. With
    none, the RIGHT, where every callout has always stood — or, `near`,
    the side its target is nearest first: a lid face on the left edge of
    a section had its words on the right, and its leader ran across the
    whole section to reach them while the room beside the target stood
    empty. The opposite side is next, and above and below after that.
    `near` = "edge" moves only a target in the outer CALLOUT_EDGE_FRAC of
    its view and leaves every other on the right: one in the middle has
    as far to go either way, and sent left it takes the column the
    balloons may need. A DETAIL is an island with room on every side of
    it, so its callouts take whichever is clear."""
    own = str(co.get("side") or "")
    if own in CALLOUT_SIDES:
        return (own,)
    if not near:
        return ("right",)
    (x0, y0), (x1, y1) = job["bounds"]
    x, y = anchor[0] - off[0], anchor[1] - off[1]
    if near == "edge" and not job.get("detail") \
            and x - x0 > CALLOUT_EDGE_FRAC * (x1 - x0):
        return ("right",)
    across = ("left", "right") if x - x0 < x1 - x - 1e-6 \
        else ("right", "left")
    over = ("bottom", "top") if y - y0 < y1 - y - 1e-6 \
        else ("top", "bottom")
    if job.get("detail"):
        # the far side is nearer the next view, or the detail's balloons
        return (across[0], over[0], across[1], over[1])
    return across + over


def place_callouts(ctx, layout, callouts, view_jobs, offs, reserve=None,
                   limits=None, geom=(), ext_ahead=(), avoid_view_ink=False,
                   near=False):
    """Leader callouts (fit specs, hole callouts) landing in the right-hand
    band. A callout carries either a single "text" or a "lines" stack
    (ASME Y14.5 hole note: optional per-line "sym" prefix glyph, cbore /
    depth); the leader knee meets the FIRST line, the rest stack below,
    left-aligned. The claimed rect covers the whole stack incl. glyphs.
    `limits` caps a view's text column at an x of its own: the INNER
    view of a side-by-side pair wraps to the inter-view gap, not to the
    sheet edge, so its note stays in its own column (issue #13).

    `geom` is the drawn view geometry: a rung whose leader would run ALONG
    an outline, or cross a leader already on the sheet, is passed over for
    the next one (issue #18). The level knee is tried first as it always
    was, so a leader that was already clear keeps what it had; it is the
    ones that rode the silhouette of a turned part — on a roomy sheet the
    level spot is nearly always free — that now step up or down until they
    meet the feature at an angle. When NO rung is clear the least bad one
    is drawn and the fault recorded: a callout the vendor never sees is
    worse than one whose leader crosses another, and the layout check
    reports it on the finished sheet either way.

    Returns (records, {(view, circle_r): full_rect}, suppress_radii,
    {(view, circle_r): (knee, text_left, arrow)}, anchors) — the landing is
    where a datum on that feature of size attaches, carrying the leader's
    own ARROW point so the datum triangle can be set back ALONG the leader
    and clear the text (issue #17), and `near` lets a callout stand on
    whichever side of its view is nearest its target (callout_sides,
    issue #89), and `anchors` lists EVERY callout as
    its own annotation, so two features of one size stay distinguishable
    (issue #7; the dicts keep only the last of them)."""
    h = ctx.mm(3.2)
    recs, rects, suppress, lands = [], {}, {}, {}
    anchors: list = []
    view_ink: dict = {}      # each view's own drawn ink, measured once

    for co in callouts:
        spec_lines = co.get("lines") or [{"text": co["text"]}]
        lines = spec_lines
        first = lines[0]["text"]
        label = f"callout-{first[:18]}"
        view = co["view"]
        job = view_jobs.get(view)
        if job is None:
            layout.unresolved.append(f"callout-view-{view}")
            continue
        anchor = callout_anchor(co, job, offs[view])
        if anchor is None:
            layout.unresolved.append(f"callout-nocircle-{first[:18]}")
            continue
        ox, oy = offs[view]
        # the arrow's own feature point. An alternative pass may move it
        # to another point of the SAME feature when no rung from the
        # stated one leaves the leader clean (issue #29)
        here = [anchor]
        mnb, mxb = job["bounds"]
        sides = callout_sides(co, job, anchor, offs[view], near)
        face = [sides[0]]                # the side being tried

        def own_ink(view=view, job=job):
            """This view's drawn ink, visible and hidden."""
            if view not in view_ink:
                view_ink[view] = (
                    prim_segments(job.get("visible", []), offs[view])
                    + prim_segments(job.get("hidden", []), offs[view]))
            return view_ink[view]

        s = 1.2 * h                      # prefix glyph cell side
        gap = 0.45 * h                   # glyph-to-text gap
        lh = 1.8 * h                     # line pitch (glyph cells breathe)
        arrow = ctx.mm(2.5)              # dimstyle arrow (leader text offset)
        first_sym = lines[0].get("sym")

        def line_x(ln, x1, knee):
            """Where one line's words START: at the column's left edge,
            or — on the left of a view — far enough back for them to END
            beside the knee."""
            if not leftward(knee):
                return x1
            return (x1 - mw.glyph_w(ln["text"], h)
                    - ((s + gap) if ln.get("sym") else 0.0))

        def leftward(knee):
            """Do this rung's words run back from the knee, not on from
            it? On the left of a view; and above or below one where the
            knee stands left of the arrow."""
            return face[0] == "left" or (face[0] in ("top", "bottom")
                                         and knee[0] < here[0][0] - 1e-9)

        def stack_ink(lines_, x1, knee):
            """Ink of everything this callout draws right of the knee: the
            LEADER's own label (baseline AT the knee, 0.4*arrow clear of it)
            or a first-line glyph cell, plus the attach=3 stacked lines.
            Takes its lines, so a rung can be MEASURED without taking it."""
            ky = knee[1]
            # a LEADER's own label always runs on to the right of its
            # knee, so words that run back are drawn line by line
            sym0 = lines_[0].get("sym") or leftward(knee)
            boxes = []
            if not sym0:
                boxes.append(mw.leader_text_ink(knee, lines_[0]["text"], h,
                                                arrow))
            for k, ln in enumerate(lines_):
                if k == 0 and not sym0:
                    continue
                cy_l = ky - k * lh + h / 2.0      # this line's cap middle
                tx = lx = line_x(ln, x1, knee)
                if ln.get("sym"):
                    boxes.append((lx, cy_l - s / 2, lx + s, cy_l + s / 2))
                    tx = lx + s + gap
                boxes.append(mw.mtext_ink((tx, cy_l), [ln["text"]], h,
                                          attach=3))
            return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                    max(b[2] for b in boxes), max(b[3] for b in boxes))

        state = {}

        def rung(dy, kdx):
            """Everything a rung determines: where the knee goes, where the
            arrow lands, how the note wraps to the column that knee leaves,
            and the ink it would claim."""
            cx, cy, crad = here[0]
            if face[0] in ("top", "bottom"):
                # over or under the view: the ladder's steps ALONG the
                # side move the knee across, its steps outward up or down
                knee_x = cx + ctx.mm(dy)
                ky = (mxb[1] + oy + ctx.mm(kdx) if face[0] == "top"
                      else mnb[1] + oy - ctx.mm(kdx) - h)
            else:
                knee_x = (mnb[0] + ox - ctx.mm(kdx) if face[0] == "left"
                          else mxb[0] + ox + ctx.mm(kdx))
                ky = cy + ctx.mm(dy)         # knee = first-line centre
            back = leftward((knee_x, ky))
            x1 = (knee_x - ctx.mm(CALLOUT_TEXT_GAP_MM) if back
                  else knee_x + ctx.mm(1.5))    # left edge of every line
            # re-flow to the column this knee actually leaves: a band too
            # narrow for the note makes it two or three lines, never a
            # dropped callout (round-8: the 3X %%c27 bore note on sheet 03)
            avail = (x1 - ctx.draw_area[0] if back
                     else (limits or {}).get(view, ctx.draw_area[2])
                     - x1) - ctx.mm(1.0)
            lines_ = []
            for ln in spec_lines:
                room = avail - ((s + gap) if ln.get("sym") else 0.0)
                parts = fit_lines(ln["text"], h, room)
                lines_.append({**ln, "text": parts[0]})
                lines_ += [{"text": p} for p in parts[1:]]
            ang = math.atan2(ky - cy, knee_x - cx)
            tip = (cx + crad * math.cos(ang), cy + crad * math.sin(ang))
            return (knee_x, ky), x1, tip, lines_

        def harm_of(knee, tip, ky):
            """How bad this rung's LEADER is, smallest first: clear, then
            crossing another leader or running along an outline, then
            parked beside another view altogether (issue #18)."""
            beside = (mnb[1] + oy - ctx.mm(KNEE_BESIDE_MM) <= ky
                      <= mxb[1] + oy + ctx.mm(KNEE_BESIDE_MM)
                      if face[0] in ("left", "right")
                      else mnb[0] + ox - ctx.mm(KNEE_BESIDE_MM) <= knee[0]
                      <= mxb[0] + ox + ctx.mm(KNEE_BESIDE_MM))
            along = leader_runs_along(ctx, geom, tip, knee) if geom else 0.0
            crossed = layout.leader_crossings(tip, knee)
            # a dimension line, a sight arrow or the pictorial box is ink
            # that belongs to something else: crossing it is as bad as
            # crossing another leader (issue #25). An extension line only
            # ranks the rung — a crowded sheet sometimes has no way round
            over = layout.crossing_ink(tip, knee)
            # an extension line and another leader's ARROWHEAD only RANK a
            # rung: the engine tries every rung that avoids them first
            # (`strict`), and a crowded sheet sometimes has no way round
            # one — which the layout check then reports (issue #29)
            ext = layout.crosses_extension(tip, knee) or any(
                _segs_cross(tip, knee, a, b, 0.0) for a, b in ext_ahead)
            clash = layout.arrow_clash(tip, knee)
            # ... and so does passing too near somebody else's label
            # (issue #61): the strict pass turns such a rung down, and a
            # crowded sheet that has no way round one says so through the
            # layout check's `leader-near-text`
            near = layout.near_label(tip, knee,
                                    ctx.mm(layout_check.LEADER_TEXT_CLEAR_MM))
            # ... and its OWN VIEW's ink is ranked the same way (issue
            # #33): a leader that dives across the view, through the
            # centre line and the hidden bores, ranks below one that
            # leaves the feature by the near edge, and the strict pass
            # turns it down while any rung or any other point of the same
            # feature avoids it
            vink = (view_ink_crossings(ctx, own_ink(), tip, knee)
                    if avoid_view_ink else 0)
            bad = along > COLLINEAR_OK or crossed or over
            return ((0 if not bad else 1) if beside else 2,
                    len(crossed) + (1 if over else 0),
                    round(along / ctx.mm(1.0), 1),
                    (1 if ext else 0) + (1 if clash else 0) + vink
                    + len(near) + layout.zone_slant(tip, knee)), \
                along, (crossed[0] if crossed else
                        (f"over:{over}" if over else
                         (f"head:{clash}" if clash else
                          (f"near:{near[0]}" if near else None))))

        # what two labels need between them to read as two (issue #34);
        # never less than the 0.8 mm every claim keeps
        read_clear = max(ctx.mm(0.8), ANNO_READ_FRAC * h)

        def fits(ink, over_caption, reading=True):
            r = (ink[0], ink[1], ink[2], ink[3])
            if not (layout.inside(r) and not layout.collides(
                    r, ignore=("caption",) if over_caption else (),
                    pad=read_clear)):
                return False
            # TWO LABELS ON ONE LINE READ AS ONE (issue #59): the pad
            # above is the clearance two blocks of text need not to
            # overlap, and along a LINE the eye needs more — it runs
            # from one label to the next and reads them as a sentence.
            # So the gap is asked for sideways only, which is where a
            # neighbour sharing this line is. Layout.reads_as_one holds
            # that question, because the diameter leader asks it too
            # (issue #77). `reading` turns it off for the LAST RESORT,
            # where a callout the vendor never sees would be worse.
            return not reading or not layout.reads_as_one(
                r, h, ignore=("caption",) if over_caption else ())

        # the reading-gap neighbour of the rung actually taken, if any:
        # the ladder refuses one, so this is only ever set on the last
        # resort, and it is what the fault below names (issue #77)
        taken: dict = {}

        def try_rung(dy, kdx, last_resort=False, over_caption=False,
                     strict=False, off_dims=False, pitch=False):
            """Place this callout with its knee at (kdx, dy) from the
            feature, unless its leader would be unreadable there.
            `strict` also turns down a rung that would cross an extension
            line or meet another leader's arrowhead (issue #29)."""
            nonlocal lines, first, first_sym
            knee, x1, tip, lines_ = rung(dy, kdx)
            if not _leader_path_clear(ctx, layout, tip, knee):
                return None              # would run along existing dim ink
            score = harm_of(knee, tip, knee[1])[0]
            if not last_resort and score[0] > 0:
                return None
            if strict and score[3]:
                return None
            lines = lines_
            first = lines[0]["text"]
            first_sym = lines[0].get("sym") or leftward(knee)
            ink = stack_ink(lines_, x1, knee)
            if (strict or off_dims) and any(
                    _seg_rect_dist(a, b, ink) <= ctx.mm(0.8)
                    for a, b in ext_ahead):
                return None          # under a dimension still to come
            if layout.keep_pitch and (strict or off_dims or pitch) \
                    and layout.reads_as_next(ink):
                return None          # one more line of a note (issue #34)
            # A LABEL ON THE LINE OF ANOTHER READS AS ONE WITH IT
            # (issue #77). The ladder asked `layout.place`, which keeps
            # the clearance two blocks of ink need and says nothing
            # about DIRECTION, so a note dropped 1.87 mm to the right of
            # a `%%c50` printed "%%c50 THRU" — a bore the part does not
            # have — and only the layout check said so. The question
            # layout_check asks is asked here, and the LAST RESORT is
            # the one rung allowed to fail it, because a callout the
            # vendor never sees is worse than one that is hard to read.
            reads = layout.reads_as_one(
                ink, h, ignore=("caption",) if over_caption else ())
            if reads and not last_resort:
                return None
            r = layout.place([(ink[0], ink[1])], ink[2] - ink[0],
                             ink[3] - ink[1], label,
                             ignore=("caption",) if over_caption else ())
            if r is None:
                layout.unresolved.pop()
                return None
            taken["reads"] = reads
            # a first-line glyph would sit under the leader's own text,
            # so render such a line ourselves (empty leader content)
            recs.append(mw.leader(tip, knee, "" if first_sym else first, h,
                                  props=mw.P_ANNO))
            _claim_leader_ink(ctx, layout, tip, knee, label)
            for k, ln in enumerate(lines):
                if k == 0 and not first_sym:
                    continue
                # line k's BASELINE sits k pitches under the knee, as the
                # leader's own label sits on it; an attach=3 line is
                # centred on its point (MusaCAD bdf02a5), so the point is
                # the middle of its caps, and the symbol cell is centred
                # there with it (issue #87)
                cy_l = knee[1] - k * lh + h / 2.0
                tx = lx = line_x(ln, x1, knee)
                if ln.get("sym"):
                    recs.extend(mw.callout_sym(ln["sym"],
                                               (lx, cy_l - s / 2), s,
                                               props=mw.P_ANNO))
                    tx = lx + s + gap
                recs.append(mw.mtext((tx, cy_l), ln["text"], h, attach=3,
                                     props=mw.P_ANNO))
            state["knee"] = knee
            state["x1"] = x1
            state["tip"] = tip
            return r

        placed = None
        # step OUTWARD before stepping along: the near column of the band
        # belongs to the view's own location dims (placed first), so a
        # callout parks its knee past them and keeps its short level leader
        rungs = [(dy, kdx)
                 for dy in (0.0, 8.0, -8.0, -16.0, -24.0, -32.0,
                            -40.0, -48.0, -56.0, 16.0, 24.0, 32.0,
                            -64.0, -72.0, -80.0, 40.0, 48.0)
                 for kdx in CALLOUT_KNEE_STEPS]
        # the strictest pass first: a rung clear of the extension lines
        # and of every other arrowhead as well. A callout that was
        # already clear of those takes the same rung it always did; it is
        # the ones that had to cross a length dimension's extension line
        # that now step, or move the arrow to the feature's other edge
        # (issue #29).
        def ladder(**kw):
            """The first rung that places this callout, over its sides in
            order (one side, for a callout that stands where every
            callout always has)."""
            for sd in sides:
                face[0] = sd
                for dy, kdx in rungs:
                    r = try_rung(dy, kdx, **kw)
                    if r is not None:
                        return r
            return None

        placed = ladder(strict=True)
        if placed is None:
            for alt in feature_edge_anchors(co, job, offs[view], anchor):
                here[0] = alt
                placed = ladder(strict=True)
                if placed is not None:
                    break
                here[0] = anchor
        if placed is None and ext_ahead:
            placed = ladder(off_dims=True)
        if placed is None and layout.keep_pitch:
            placed = ladder(pitch=True)
        if placed is None:
            placed = ladder()
        if placed is None:
            # nowhere left: a detail view's caption band is a reservation
            # that yields — a caption has a ladder of its own to fall back
            # on, a leader note has not
            placed = ladder(over_caption=True)
        if placed is None:
            # no rung leaves this leader clear. Take the LEAST BAD of the
            # ones that fit and say what is wrong with it: a callout the
            # vendor never sees is worse than one whose leader crosses
            # another, and the layout check reports it on the finished
            # sheet either way (issue #18)
            # the rungs that keep the reading gap first, and only then
            # the ones that do not: the gap is worth a crossing, but it
            # is not worth losing the callout (issue #77)
            best = None
            for reading in (True, False):
                for sd, dy, kdx in [(sd, dy, kdx) for sd in sides
                                    for dy, kdx in rungs]:
                    face[0] = sd
                    knee, x1, tip, lines_ = rung(dy, kdx)
                    if not _leader_path_clear(ctx, layout, tip, knee):
                        continue
                    if not fits(stack_ink(lines_, x1, knee), True, reading):
                        continue
                    score_, along, crosses = harm_of(knee, tip, knee[1])
                    if best is None or score_ < best[0]:
                        best = (score_, dy, kdx, along, crosses, sd)
                if best is not None:
                    break
            if best is not None:
                _, dy, kdx, along, crosses, face[0] = best
                placed = try_rung(dy, kdx, last_resort=True,
                                  over_caption=True)
            if placed is not None:
                why = (crosses[5:] + " — ink that is not its own"
                       if crosses and crosses.startswith("over:")
                       else f"runs through the arrowhead of "
                            f"{crosses[5:][8:]!r}"
                       if crosses and crosses.startswith("head:")
                       else f"crosses the leader of {crosses[8:]!r}"
                       if crosses
                       else f"runs {along:.0f} mm along an outline"
                       if along > COLLINEAR_OK
                       else "lands beside another view, so its leader "
                            "crosses that view's own column")
                layout.faults.append(
                    f"{label}: its leader {why} — no knee on this sheet "
                    "avoids it. Move the callout's arrow (`at`), put it on "
                    "the other view, or make room beside this one")
        if taken.get("reads"):
            # the last resort took a rung on another label's line
            # (issue #77): drawn, and said out loud, because printed the
            # two read as one callout
            layout.faults.append(
                f"{label}: it prints on the same line as "
                f"{taken['reads']!r}, near enough to read as one callout "
                "— no knee on this sheet keeps it off. Shorten the note, "
                "move its arrow (`at`), put it on the other view, or give "
                "the sheet a bigger paper")
        if placed is not None:
            knee_x, ky = state["knee"]
            x1 = state["x1"]
            # a column narrower than the note's own words wraps it to a
            # word a line, and its leader then has to cross the view to
            # reach it. The fix is not another knee: it is a bigger
            # sheet, so the sheet says so (issue #25).
            run = 0
            for ln in lines:
                run = run + 1 if len(ln["text"].split()) == 1 else 0
                if run >= 3:
                    layout.faults.append(
                        f"{label}: the column beside the views is "
                        "narrower than this note's own words, so it comes "
                        "out one word a line ("
                        + " / ".join(x["text"] for x in lines[:4])
                        + "). Shorten the note or draw this part on a "
                          "bigger sheet")
                    break
            if "circle_r" in co:
                key = (view, round(co["circle_r"], 3))
                rects[key] = placed
                lands[key] = ((knee_x, ky), (x1, ky), state["tip"])
                anchors.append(feature_anchor(
                    view, co["circle_r"], placed, lands[key],
                    cid=co.get("id"),
                    at=co.get("at_stated") or co.get("at")
                    or (anchor[0] - ox, anchor[1] - oy)))
                extra = (reserve or {}).get(key)
                if extra:
                    # keep the slot under this callout free for the datum or
                    # the frame hung on it: kind "slot", which only those two
                    # may place into (issue #7)
                    layout.claim((knee_x - ctx.mm(8.0), placed[1] - extra,
                                  placed[2], placed[1]),
                                 f"slot-{key[0]}-{key[1]:g}", "slot")
            # BOTH, not either (issue #34): a callout that lists the radii
            # to silence in its view still silences its OWN, which is what
            # `suppress_dia_dim` asks for. Taken as alternatives, a callout
            # carrying a list plus a circle_r the list did not name kept the
            # engine's own diameter dim for that circle — a SECOND leader
            # onto the feature the callout already names, pointing at it
            # from the other side of the view and crossing whatever lay
            # between. The sheet then reported the stray's crossing, so the
            # fault named a leader nobody had asked for.
            if "suppress_radii" in co:
                suppress.setdefault(view, []).extend(co["suppress_radii"])
            if co.get("suppress_dia_dim") and "circle_r" in co:
                suppress.setdefault(view, []).append(co["circle_r"])
        else:
            layout.unresolved.append(label)
    return recs, rects, suppress, lands, anchors


_TARGET_R = {"holes": None, "bores": None, "bosses": None}


# A plane face is drawn EDGE-ON: in the view that shows it, it is a line,
# not an area. A frame on such a face (perpendicularity, flatness,
# parallelism) therefore attaches to that line or to an extension of it,
# with a leader — ISO 1101 5.2. The manifest names the line two ways:
#   face_x12.5 / face_y-30  a face at that coordinate in the VIEW's own
#                           axes (x: a vertical line, y: a horizontal one)
#   bottom_face / top_face / left_edge / right_edge
#                           the view's own bounding edges, the same names
#                           datums use for a surface
FACE_EDGES = {"bottom_face": ("y", "min"), "top_face": ("y", "max"),
              "left_edge": ("x", "min"), "right_edge": ("x", "max"),
              "short_edge": ("y", "min"), "long_edge": ("x", "max")}


def face_target(target):
    """(axis, coordinate or "min"/"max") for a face target, else None."""
    t = str(target or "")
    if t in FACE_EDGES:
        return FACE_EDGES[t]
    for axis in ("x", "y"):
        if t.startswith("face_" + axis):
            try:
                return (axis, float(t[len("face_" + axis):]))
            except ValueError:
                return None
    return None


def face_lines(job, off, target, tol=0.05):
    """EVERY drawn line a face target names, in sheet coordinates, longest
    first.

    One face can show as several segments: a shoulder on a turned part is
    one short line each side of the axis, and both ARE that face. The
    frame goes beside the nearest of them — a leader to the far one runs
    right across the view and through its section hatch (issue #7) — so
    the caller is given all of them and picks.
    """
    spec = face_target(target)
    if spec is None:
        return []
    axis, coord = spec
    ox, oy = off
    mn, mx = job["bounds"]
    if isinstance(coord, str):
        value = (mn if coord == "min" else mx)[0 if axis == "x" else 1]
        if axis == "x":
            return [((value + ox, mn[1] + oy), (value + ox, mx[1] + oy))]
        return [((mn[0] + ox, value + oy), (mx[0] + ox, value + oy))]
    found = []
    for (x0, y0), (x1, y1) in prim_segments(job.get("visible", [])):
        if axis == "x" and abs(x0 - coord) <= tol and abs(x1 - coord) <= tol:
            length = abs(y1 - y0)
        elif axis == "y" and abs(y0 - coord) <= tol \
                and abs(y1 - coord) <= tol:
            length = abs(x1 - x0)
        else:
            continue
        found.append((length, ((x0 + ox, y0 + oy), (x1 + ox, y1 + oy))))
    found.sort(key=lambda f: -f[0])
    return [f[1] for f in found]


def face_line(job, off, target, tol=0.05):
    """The longest line a face target names — a face reads as its longest
    line, and a short coincident edge (a chamfer, a hidden step) is not
    what the frame is about. None when the view draws no edge there."""
    lines = face_lines(job, off, target, tol)
    return lines[0] if lines else None


def face_stretches(job, off, target, tol=0.05):
    """The parts of a face target's line the view really DRAWS, merged,
    in sheet coordinates (issue #102).

    A named edge (bottom_face, long_edge, ...) is the view's BOUNDING
    line, and a plane is not always continuous along it: three pads under
    a plate, two feet, a land each side of a slot all lie on it with
    nothing between them. A datum triangle or a frame's arrow put
    anywhere along that line stood, in a gap, in line with the faces and
    on no material. [] when the view draws no straight edge there."""
    spec = face_target(target)
    if spec is None:
        return []
    axis, coord = spec
    mn, mx = job["bounds"]
    across = 0 if axis == "x" else 1      # the coordinate the line is at
    along = 1 - across
    value = ((mn if coord == "min" else mx)[across]
             if isinstance(coord, str) else coord)
    spans = []
    for p0, p1 in prim_segments(job.get("visible", [])):
        if abs(p0[across] - value) <= tol and abs(p1[across] - value) <= tol:
            lo, hi = sorted((p0[along], p1[along]))
            if hi - lo > 1e-9:
                spans.append([lo, hi])
    spans.sort()
    merged = []
    for lo, hi in spans:
        if merged and lo <= merged[-1][1] + tol:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    o = off[across]
    out = []
    for lo, hi in merged:
        a, b = [0.0, 0.0], [0.0, 0.0]
        a[across] = b[across] = value + o
        a[along], b[along] = lo + off[along], hi + off[along]
        out.append((tuple(a), tuple(b)))
    return out


def on_stretch(pt, stretches, tol) -> bool:
    """Is `pt` on one of a face's drawn stretches?"""
    return any(_seg_dist(a, b, pt) <= tol for a, b in stretches)


def _seg_dist(a, b, p) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln2 = dx * dx + dy * dy
    t = 0.0 if ln2 <= 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx
                                                 + (p[1] - a[1]) * dy) / ln2))
    return math.hypot(a[0] + dx * t - p[0], a[1] + dy * t - p[1])


def _in_line(line, p, tol) -> bool:
    """Does `p` lie on the line through `line`, beyond or on it?"""
    (ax, ay), (bx, by) = line
    ln = math.hypot(bx - ax, by - ay)
    if ln <= 0:
        return False
    return abs((bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)) / ln <= tol


def _covers(stretches, line, tol) -> bool:
    """Is the whole of `line` one drawn stretch (a continuous face)?"""
    a, b = line
    return any(on_stretch(a, [st], tol) and on_stretch(b, [st], tol)
               for st in stretches)


def snap_to_stretch(pt, stretches, inset):
    """The point of the stretches nearest `pt`, kept `inset` in from the
    ends of a stretch long enough to allow it, so the mark meets the face
    and not its corner."""
    best = None
    for a, b in stretches:
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy)
        if ln <= 0:
            q = a
        else:
            e = min(inset, ln / 2.0) / ln
            t = ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / (ln * ln)
            t = max(e, min(1.0 - e, t))
            q = (a[0] + dx * t, a[1] + dy * t)
        d = math.dist(q, pt)
        if best is None or d < best[0]:
            best = (d, q)
    return best[1] if best else pt


def hatch_polys(job, off):
    """A view's hatched cut areas (outer loops) in sheet coordinates: the
    SOLID, which a leader must not be routed through — a leader crossing a
    hatched cut reads as part of the hatch (ISO 128-50)."""
    return [[(x + off[0], y + off[1]) for x, y in g["outer"]]
            for g in job.get("hatch_groups", [])]


def _point_in_poly(poly, p) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > p[1]) != (y1 > p[1]):
            xx = x0 + (p[1] - y0) * (x1 - x0) / (y1 - y0)
            if p[0] < xx:
                inside = not inside
    return inside


def crosses_polys(ctx, polys, a, b) -> bool:
    """True if segment a-b passes through any of `polys`. Sampled, and the
    ends are skipped: a leader's tip SITS on the hatch boundary."""
    if not polys:
        return False
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    steps = max(4, round(length / ctx.mm(1.5)))
    for i in range(1, steps):
        f = i / steps
        p = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
        if any(_point_in_poly(poly, p) for poly in polys):
            return True
    return False


def leader_point_on_line(ctx, layout, line, land, samples=9, avoid=(),
                         on=None):
    """Where on a face's edge-on line a frame's leader should land.

    Walks the line from the end nearest the frame inwards and takes the
    first point whose leader runs clear; the ends are tried first because a
    leader meeting the face near its middle crosses whatever sits beside
    it. A frame's leader may CROSS ink — that is ordinary drafting — so the
    second pass tolerates more of it; crossing TEXT is refused in both,
    which is what _leader_path_clear never relaxes. `avoid` holds areas no
    route may pass through at all (the section's own hatch, issue #7).

    `on` holds the stretches of the line the view really draws (issue
    #102): a point in a gap between them is on no material and is never
    taken, and when no point of the whole line is, each stretch is walked
    in its turn, the nearest first.
    """
    (ax, ay), (bx, by) = line
    near_first = math.dist((ax, ay), land) <= math.dist((bx, by), land)
    tol = ctx.mm(0.05)
    if on and _in_line(line, land, tol) and not _covers(on, line, tol):
        # a frame IN LINE with a face that has gaps: its leader is the
        # face's own extension line, and the arrow meets the near end of
        # the nearest stretch (ISO 1101) — inside it, the leader would lie
        # along the very edge it points at
        ends = sorted((p for st in on for p in st),
                      key=lambda p: math.dist(p, land))
        for pt in ends[:1]:
            if _leader_path_clear(ctx, layout, pt, land, max_frac=0.7) \
                    and not crosses_polys(ctx, avoid, pt, land):
                return pt
    for max_frac in (0.35, 0.7):
        for i in range(samples):
            f = (i + 1) / (samples + 1)
            t = f if near_first else 1.0 - f
            pt = (ax + (bx - ax) * t, ay + (by - ay) * t)
            if on and not on_stretch(pt, on, tol):
                continue
            if _leader_path_clear(ctx, layout, pt, land, max_frac=max_frac) \
                    and not crosses_polys(ctx, avoid, pt, land):
                return pt
    if on:
        for st in sorted(on, key=lambda st: _seg_dist(st[0], st[1], land)):
            pt = leader_point_on_line(ctx, layout, st, land, samples, avoid)
            if pt is not None:
                return pt
    return None


def _step_towards(ctx, frm, to, mm=1.5):
    """A point `mm` along frm->to: where a leader's clearance check starts
    when its tip sits on the very ink it points at."""
    dx, dy = to[0] - frm[0], to[1] - frm[1]
    ln = math.hypot(dx, dy) or 1.0
    f = min(1.0, ctx.mm(mm) / ln)
    return (frm[0] + dx * f, frm[1] + dy * f)


def _frame_edge_towards(rect, pt):
    """The midpoint of the frame edge that faces `pt` — where its leader
    leaves the frame."""
    cx, cy = (rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0
    if abs(pt[0] - cx) >= abs(pt[1] - cy):
        return (rect[0] if pt[0] < cx else rect[2], cy)
    return (cx, rect[1] if pt[1] < cy else rect[3])


def place_frame_near_face(ctx, layout, flines, vrect, w, h, label, avoid=(),
                          on=None):
    """Put a frame beside the face it controls, leader first.

    A frame on an edge-on face belongs NEXT to that face, square to it: the
    leader is then short and perpendicular, as ISO 1101 draws it. Parking
    the stack in the sheet's annotation band instead means a leader right
    across the view and through whatever callouts stand between — which is
    how this used to fail.

    The frame steps outward from the VIEW, not from the short line itself:
    a shoulder face is a 6 mm line in the middle of the part, and "just
    below" it is inside the view.

    `flines` holds every segment that face is drawn as (one each side of
    the axis, on a turned part): each is tried and the SHORTEST clear
    route wins, so the leader goes to the near edge and not across the
    view (issue #7). Routes through `avoid` — the section hatch — are
    taken only when there is no clear one at all.
    Returns (rect, tip) or (None, None).
    """
    if flines and isinstance(flines[0][0], (int, float)):
        flines = [flines]
    best = None
    for fline in flines:
        (ax, ay), (bx, by) = fline
        mid = ((ax + bx) / 2.0, (ay + by) / 2.0)
        vertical = abs(bx - ax) <= abs(by - ay)
        cands = []
        for d in (6.0, 10.0, 16.0, 24.0, 32.0):
            gap = ctx.mm(d)
            for step in (0.0, 6.0, -6.0, 12.0, -12.0, 20.0, -20.0):
                off = ctx.mm(step)
                if vertical:                  # the face is a vertical line
                    x = ax - w / 2.0 + off
                    cands += [(x, vrect[3] + gap), (x, vrect[1] - gap - h)]
                else:                         # a horizontal one
                    y = ay - h / 2.0 + off
                    cands += [(vrect[2] + gap, y), (vrect[0] - gap - w, y)]
        for x, y in cands:
            rect = (x, y, x + w, y + h)
            if not layout.inside(rect) or layout.collides(rect):
                continue
            # the leader leaves the frame by the edge FACING the face —
            # the same landing place_fcfs draws it to
            land = _frame_edge_towards(rect, mid)
            tip, through = None, 0
            for keep_out in (avoid, ()):
                tip = leader_point_on_line(ctx, layout, fline, land,
                                           avoid=keep_out, on=on)
                if tip is not None:
                    break
                through = 1
            if tip is None:
                continue
            score = (through, math.dist(tip, land))
            if best is None or score < best[0]:
                best = (score, rect, tip)
            if not through:
                break    # this line's nearest free spot is its best one
            # a route through the hatch is the last resort, and a spot
            # further out may have a clear one: an interrupted face
            # (issue #102) leaves the near spot nothing to reach but a pad
            # behind the cut
    if best is None:
        return None, None
    layout.claim(best[1], label)
    return best[1], best[2]


def _target_key(view, rad, lfacs=None):
    """(view, radius) key for a radius target, which is authored in TRUE
    millimetres whatever view it lands in. A detail view's geometry is k
    times size (k = 1/DIMLFAC), so inside it the same feature has radius
    rad * k — the key callouts and diameter dims filed it under."""
    lf = (lfacs or {}).get(view, 1.0)
    return (view, round(rad / lf, 3), lf)


def _target_parts(target: str):
    """(radius, selector) of a feature-of-size target.

    Two features of the SAME size in one view cannot be told apart by size
    alone — a tube with a bore at each end has two r35.75 callouts, and
    whichever was authored last used to win silently (issue #7). The
    target therefore carries a selector that names WHICH one:

      bore_r35.75         the only feature of that size in the view
      bore_r35.75@tail    the callout whose manifest "id" is "tail"
      bore_r35.75@y500    the feature at that coordinate in the VIEW's own
                          axes, written exactly as a callout's "at" is
    """
    t = str(target or "")
    sel = None
    if "@" in t:
        t, _, sel = t.partition("@")
        sel = sel.strip() or None
    if "_r" not in t:
        return None, sel
    try:
        return float(t.rsplit("_r", 1)[1]), sel
    except ValueError:
        return None, sel


def _target_radius(target: str):
    return _target_parts(target)[0]


def feature_anchor(view, rad, rect, land=None, cid=None, at=None,
                   source="callout"):
    """One size annotation a GD&T target may attach to: `rad` is the radius
    as the view DRAWS it (the manifest's own circle_r), `rect` its ink,
    `land` its leader landing (knee, text left) when it has one, `cid` the
    manifest "id" that names it and `at` the feature's position in the
    view's own axes."""
    return {"view": view, "r": round(rad, 3), "rect": rect, "land": land,
            "id": cid, "at": tuple(at) if at is not None else None,
            "source": source}


def width_anchor(view, width, rect, dline, cid=None, at=None):
    """A WIDTH feature of size (issue #38): two parallel faces — a plate's
    thickness, a slot's width, a tongue — whose datum and whose symmetry
    tolerance belong to its MEDIAN PLANE.

    A feature of size was a RADIUS and nothing else, so a width could not
    be named at all and the only way to hold a plate central on a boss
    was a note. The annotation that carries a width is its own location
    dimension, so that is what a frame attaches under and what a datum
    triangle stands in line with (ISO 1101) — `rect` is its label's ink
    and `dline` its (a, b, line_pt, orient), the dimension line itself.
    `width` is in TRUE millimetres, as the reader sees it."""
    return {"view": view, "r": None, "w": round(width, 3), "rect": rect,
            "dim": dline, "land": None, "id": cid,
            "at": tuple(at) if at is not None else None, "source": "locdim"}


def legacy_anchors(callout_rects=None, dim_rects=None, callout_lands=None):
    """Anchor records from the old (view, radius) dicts — what a direct
    caller still passes when it has no anchor list of its own."""
    out = []
    for key, rect in (callout_rects or {}).items():
        out.append(feature_anchor(key[0], key[1], rect,
                                  (callout_lands or {}).get(key)))
    for key, rect in (dim_rects or {}).items():
        out.append(feature_anchor(key[0], key[1], rect, source="dim"))
    return out


def _anchor_name(a) -> str:
    if a.get("id"):
        return f"@{a['id']}"
    if a.get("at"):
        return f"at {a['at'][0]:g},{a['at'][1]:g}"
    return a["source"]


def _anchor_matches(a, sel: str) -> bool:
    if a.get("id") is not None and str(a["id"]) == sel:
        return True
    axis = sel[:1].lower()
    if axis in ("x", "y") and a.get("at") is not None:
        try:
            want = float(sel[1:])
        except ValueError:
            return False
        return abs(a["at"][0 if axis == "x" else 1] - want) <= 0.5
    return False


def _target_width(target):
    """(width, selector) of a WIDTH feature-of-size target, e.g.
    `width_w6.35@slot` — the same shape as `<kind>_r<radius>`, read the
    same way (issue #38). The width is in true millimetres."""
    t = str(target or "")
    sel = None
    if "@" in t:
        t, _, sel = t.partition("@")
        sel = sel.strip() or None
    if "_w" not in t:
        return None, sel
    try:
        return float(t.rsplit("_w", 1)[1]), sel
    except ValueError:
        return None, sel


def resolve_width_anchor(anchors, view, target):
    """The ONE width dimension a width target names (issue #38).

    The same rule as a radius target: the view must carry exactly one
    annotation of that size, and a selector says which when it carries
    two. A datum triangle on a width nothing dimensions would point at a
    feature the drawing does not state, so nothing is a failure too."""
    wid, sel = _target_width(target)
    if wid is None:
        return None, None
    cands = [a for a in anchors if a.get("w") is not None
             and a["view"] == view and abs(a["w"] - wid) < 0.0015]
    if sel is not None:
        named = [a for a in cands if _anchor_matches(a, sel)]
        if not named:
            how = ", ".join(_anchor_name(a) for a in cands) or "nothing"
            return None, (f"{target}: no width dimension in view {view!r} "
                          f"matches @{sel} ({how} there)")
        cands = named
    if not cands:
        return None, (f"{target}: view {view!r} carries no dimension of "
                      f"that width — dimension the feature there, or name "
                      f"the view that does")
    if len(cands) > 1:
        how = ", ".join(_anchor_name(a) for a in cands)
        return None, (f"{target}: view {view!r} carries {len(cands)} "
                      f"dimensions of that width ({how}) — say which with "
                      f"@<dim id> or @x<coord>/@y<coord>")
    return cands[0], None


def resolve_feature_anchor(anchors, view, target, lfacs=None):
    """The ONE size annotation a feature-of-size target names.

    Returns (anchor, problem): the anchor, or a message when the target
    names nothing in that view or more than one thing. Ambiguity FAILS the
    sheet — a datum or a frame on the wrong one of two same-size features
    is a drawing that says something the designer did not (issue #7).
    """
    if _target_width(target)[0] is not None:
        return resolve_width_anchor(anchors, view, target)
    rad, sel = _target_parts(target)
    if rad is None:
        return None, None
    lf = (lfacs or {}).get(view, 1.0)
    want = round(rad / lf, 3)
    cands = [a for a in anchors
             if a.get("r") is not None
             and a["view"] == view and abs(a["r"] - want) < 0.0015]
    if sel is not None:
        named = [a for a in cands if _anchor_matches(a, sel)]
        if not named:
            how = ", ".join(_anchor_name(a) for a in cands) or "nothing"
            return None, (f"{target}: no size annotation in view {view!r} "
                          f"matches @{sel} ({how} there)")
        cands = named
    # a callout is the feature's own size note; a diameter dim is the
    # fallback, exactly as it was before there were selectors
    cands = [a for a in cands if a["source"] == "callout"] or cands
    if len(cands) > 1:
        how = ", ".join(_anchor_name(a) for a in cands)
        return None, (f"{target}: view {view!r} carries {len(cands)} "
                      f"annotations of that size ({how}) — say which with "
                      f"@<callout id> or @x<coord>/@y<coord>")
    return (cands[0] if cands else None), None


def _feature_circle(job, rad, off):
    """The circle of radius `rad` a size annotation was hung on: topmost
    row, rightmost within it — place_callouts' and dim_circles' own choice,
    so a datum lands on the SAME feature its size dimension does."""
    ox, oy = off
    matches = [pr for pr in job.get("visible", [])
               if pr["t"] == "circle" and abs(pr["r"] - rad) < 0.05]
    if not matches:
        return None
    top = max(pr["c"][1] for pr in matches)
    row = [pr for pr in matches if abs(pr["c"][1] - top) < 0.05]
    c = max(row, key=lambda pr: pr["c"][0])
    return (c["c"][0] + ox, c["c"][1] + oy, c["r"])


def _cell_ink(box_rect, letter, h):
    """The ink of the letter mw.datum_label centres in its box."""
    w = mw.glyph_ink_w(letter, h)
    cx = (box_rect[0] + box_rect[2]) / 2.0
    cy = (box_rect[1] + box_rect[3]) / 2.0
    return (cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0)


def datum_triangle_rect(box_rect, tip, h):
    """Ink rect of the filled triangle mw.datum_label draws at `tip`, for a
    stem coming from `box_rect`: base 0.9 x h back along the stem, half
    that across it (musa_writer.datum_label's own proportions)."""
    b = 0.9 * h
    cx = (box_rect[0] + box_rect[2]) / 2.0
    cy = box_rect[3] if tip[1] > box_rect[3] else box_rect[1]
    dx, dy = tip[0] - cx, tip[1] - cy
    ln = math.hypot(dx, dy) or 1.0
    ux, uy = dx / ln, dy / ln
    px, py = -uy, ux
    base = (tip[0] - ux * b, tip[1] - uy * b)
    pts = [tip, (base[0] + px * b * 0.5, base[1] + py * b * 0.5),
           (base[0] - px * b * 0.5, base[1] - py * b * 0.5)]
    return (min(q[0] for q in pts), min(q[1] for q in pts),
            max(q[0] for q in pts), max(q[1] for q in pts))


def _stem_clear(ctx, layout, box_rect, tip) -> bool:
    """Does the datum box's stem reach `tip` without crossing text? The box
    is not claimed yet, so the sampling stops short of it, as every other
    stem check here does."""
    stem = ((box_rect[0] + box_rect[2]) / 2.0,
            box_rect[3] if tip[1] > box_rect[3] else box_rect[1])
    ln = math.hypot(stem[0] - tip[0], stem[1] - tip[1]) or 1.0
    f = max(0.0, 1.0 - ctx.mm(1.5) / ln)
    near = (tip[0] + (stem[0] - tip[0]) * f, tip[1] + (stem[1] - tip[1]) * f)
    return _leader_path_clear(ctx, layout, tip, near, max_frac=1.0)


def _leader_unit(knee, arrow):
    """Unit vector from the knee back along the leader, toward its arrow
    (an older landing carries no arrow: a level leader, which is the one
    place the fault was seen), and how far back the triangle may go."""
    if arrow is not None:
        dx, dy = arrow[0] - knee[0], arrow[1] - knee[1]
        ln = math.hypot(dx, dy)
        if ln > 1e-9:
            return (dx / ln, dy / ln), 0.4 * ln
    return (-1.0, 0.0), None


TRI_SETBACKS = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.5, 8.0)


def datum_on_landing(ctx, layout, letter, landing, stack=None, why=None):
    """Datum symbol on a leader-directed size callout.

    When the feature of size is called out by a leader (`%%c25 H7 THRU`),
    ISO 1101 and ASME Y14.5 put the datum triangle on that leader — at its
    shoulder, where the text starts — not on a line of its own. The box
    then hangs directly off the shoulder: a 1.2 mm stem, nothing dragged
    across the sheet.

    `stack` is the callout's whole ink rect, which does two jobs. It opens
    two further placements for a CROWDED column (issue #7: several `at`
    callouts in one view stack 8 mm apart, and the next one's text sits
    exactly where the box would go, leaving the datum unresolved whatever
    order they are in): off the far end of the landing — ISO 1101 5.3
    allows the triangle on an extension of the dimension line — and under
    the whole stack, where the stem runs down the knee column and crosses
    no text at all.

    And it is what the TRIANGLE is kept clear of (issue #17). The tip used
    to sit exactly on the knee, where the leader's own label starts 0.4 x
    arrow further on, so the filled triangle covered the lower left of the
    first glyph — the diameter sign of a size callout, which is the one
    glyph a vendor cannot afford to read wrong. The triangle now walks
    BACK along the leader, which is where ISO 1101 puts it anyway, until
    its own ink stands clear of that text; the box keeps the spot it
    always had, so a datum that already read correctly is untouched.
    Returns (records, box_rect) or ([], None)."""
    (kx, ky), _, *rest = landing
    arrow = rest[0] if rest else None
    h = ctx.mm(3.2)
    sq = 1.7 * h
    gap = ctx.mm(1.2)
    (ux, uy), cap = _leader_unit((kx, ky), arrow)
    if cap is None:
        cap = ctx.mm(6.0)
    # a WHITE gap, not a touch: the triangle is a filled shape and the
    # glyph a 0.3 mm stroke, so the two have to stand visibly apart
    clr = ctx.mm(0.6)
    want = None if stack is None else (stack[0] - clr, stack[1] - clr,
                                       stack[2] + clr, stack[3] + clr)

    def tip_for(rect, tip0, dirv, lim):
        """Where this box's triangle goes: `tip0` when its ink already
        stands clear of the callout's text, else the SHORTEST step from
        there along `dirv` — back along the leader, or further out along
        the dimension line's extension — that does clear it. None when
        there is no room for it on that line at all."""
        if want is None:
            return tip0
        for d in TRI_SETBACKS:
            dd = ctx.mm(d)
            if d > 0.0 and dd > lim:
                break
            t = (tip0[0] + dirv[0] * dd, tip0[1] + dirv[1] * dd)
            tri = datum_triangle_rect(rect, t, h)
            if Layout._overlap(tri, want, 0.0):
                continue
            if Layout._overlap(tri, _cell_ink(rect, letter, h), clr):
                # the triangle reaches back into its own box, over the
                # LETTER in it: the stem is shorter than the triangle is
                # long, which is no datum at all (issue #17)
                continue
            if d > 0.0 and not _stem_clear(ctx, layout, rect, t):
                # stepping the triangle round the text only to drag the
                # STEM across it is not progress: this box cannot carry a
                # set-back triangle, so another one must
                continue
            return t
        return None

    cands = []
    for dx in (0.0, 4.0, 8.0, -4.0, 12.0):
        for below in (True, False):
            x = kx + ctx.mm(dx) - sq / 2.0
            y = ky - gap - sq if below else ky + gap
            cands.append((x, y, (kx, ky), (ux, uy), cap))
    # a datum box 1 mm from a foreign label reads as that label's, so the
    # first legal spot is not good enough: take the first one that stands
    # CLEAR of other text, else the clearest one there is
    clear_enough = ctx.mm(4.0)

    why = [] if why is None else why

    def mine(rect) -> bool:
        """Is this spot beside the callout the datum BELONGS to?

        A box reads as belonging to the nearest label, so one that ends
        up nearer the next callout's text than its own says that the
        wrong feature is the datum — "SR25.4 (TIP) [A]" when A is the
        spigot's (issue #27). Its own text has to be the nearest one."""
        if stack is None:
            return True
        return rect_gap(rect, stack) <= \
            layout.anno_clearance(rect, ignore=stack) + 1e-9

    def legal_spots(spots):
        out = []
        for bx, by, tip0, dirv, lim in spots:
            rect = (bx, by, bx + sq, by + sq)
            if not layout.inside(rect) \
                    or layout.collides(rect, ignore=("slot",)):
                continue
            if not mine(rect):
                # it would read as another callout's datum
                taken.append("another callout's text is nearer that spot "
                             "than its own")
                continue
            tip = tip_for(rect, tip0, dirv, lim)
            if tip is None:
                continue            # its triangle cannot clear the text
            clr_ = layout.anno_clearance(rect, ignore=stack)
            if clr_ >= clear_enough:
                return [(clr_, rect, tip)]
            out.append((clr_, rect, tip))
        return out

    taken: list = []
    legal = legal_spots(cands)
    if not legal and stack is not None:
        more = []
        # in line past the text: ISO 1101 5.3's extension of the dimension
        # line, so the triangle sits at the far END of the landing and
        # steps further out along it, never back toward the text
        for dx in (1.5, 4.0, 8.0):
            more.append((stack[2] + ctx.mm(dx), ky - sq / 2.0,
                         (stack[2], ky), (1.0, 0.0), ctx.mm(8.0)))
        for dy in (2.0, 6.0):                    # below the whole stack
            more.append((kx - sq / 2.0, stack[1] - ctx.mm(dy) - sq,
                         (kx, ky), (ux, uy), cap))
        for dy in (1.5, 5.0):                    # above it
            more.append((kx - sq / 2.0, stack[3] + ctx.mm(dy),
                         (kx, ky), (ux, uy), cap))
        legal = legal_spots(more)
    if not legal:
        if taken:
            why.append(
                "every spot beside its own callout is taken — "
                + taken[0] + ". Shorten or re-order the callouts in that "
                "column, or give the sheet more room")
        return [], None
    clr_, rect, tip = max(legal, key=lambda g: g[0])
    layout.claim(rect, f"datum-{letter}")
    if math.dist(((rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0),
                 tip) > ctx.mm(2.5):
        # a box hung off the end of the landing or below the stack draws a
        # stem back to it: that stem is ink like any other
        _claim_leader_ink(ctx, layout, tip,
                          ((rect[0] + rect[2]) / 2.0,
                           (rect[1] + rect[3]) / 2.0), f"datum-{letter}")
    # the triangle is ink too (issue #17): claimed, so no later annotation
    # can land on it either
    layout.claim(datum_triangle_rect(rect, tip, h), f"datum-{letter}-tri")
    recs, _ = mw.datum_label((rect[0], rect[1]), letter, tip, h,
                             props=mw.P_ANNO)
    return recs, rect


def datum_on_feature(ctx, layout, letter, circle, size_rect):
    """Datum on a FEATURE OF SIZE — a bore or a spigot, whose datum is its
    AXIS, not a face (ISO 1101 / ASME Y14.5).

    The triangle therefore goes on that feature's own size annotation: in
    line with its diameter dimension line, or on its callout's leader. Both
    run radially from the feature to their text, so the rule is one rule —
    the triangle sits on the feature where that annotation leaves it, and
    the box stands further out along the same line. A triangle parked on a
    view edge instead would call out a surface, which is a different datum.

    `circle` is (cx, cy, r) of the feature in sheet coordinates and
    `size_rect` the ink rect of its annotation (a callout stack or a %%c dim
    label). Returns (records, box_rect) or ([], None)."""
    cx, cy, r = circle
    h = ctx.mm(3.2)
    sq = 1.7 * h
    mx = (size_rect[0] + size_rect[2]) / 2.0
    my = (size_rect[1] + size_rect[3]) / 2.0
    ang = math.atan2(my - cy, mx - cx)
    ux, uy = math.cos(ang), math.sin(ang)
    tip = (cx + r * ux, cy + r * uy)
    # how far along the ray the annotation itself reaches
    reach = max(math.hypot(px - cx, py - cy)
                for px in (size_rect[0], size_rect[2])
                for py in (size_rect[1], size_rect[3]))
    cands = []
    for d in (2.0, 5.0, 8.0, 12.0, 16.0, 20.0):
        px = cx + (reach + ctx.mm(d)) * ux
        py = cy + (reach + ctx.mm(d)) * uy
        cands.append((px - sq / 2, py - sq / 2))
    # then flanking the annotation, square to the ray (a crowded band)
    for d in (3.0, 7.0, 11.0):
        for sgn in (-1, 1):
            px = mx - uy * sgn * (ctx.mm(d) + sq)
            py = my + ux * sgn * (ctx.mm(d) + sq)
            cands.append((px - sq / 2, py - sq / 2))
    for bx, by in cands:
        rect = (bx, by, bx + sq, by + sq)
        if not layout.inside(rect) or layout.collides(rect):
            continue
        # the stem is ink: sample it short of the box, as the edge datums do
        stem = ((rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0)
        ln = math.hypot(stem[0] - tip[0], stem[1] - tip[1]) or 1.0
        f = max(0.0, 1.0 - ctx.mm(1.5) / ln)
        near = (tip[0] + (stem[0] - tip[0]) * f,
                tip[1] + (stem[1] - tip[1]) * f)
        if not _leader_path_clear(ctx, layout, tip, near, max_frac=1.0):
            continue
        layout.claim(rect, f"datum-{letter}")
        _claim_leader_ink(ctx, layout, tip, stem, f"datum-{letter}")
        recs, _ = mw.datum_label((rect[0], rect[1]), letter, tip, h,
                                 props=mw.P_ANNO)
        return recs, rect
    return [], None


def datum_on_dim_line(ctx, layout, letter, dline, size_rect):
    """Datum on a WIDTH feature of size (issue #38), whose datum is the
    MEDIAN PLANE between its two faces.

    ISO 1101: the triangle then stands IN LINE with that width's own
    dimension line — in place of one of its arrowheads — and the box
    beyond it along the same line. Nothing else on the sheet says
    "the middle of these two faces"; a triangle on either face would
    call out that surface, which is a different datum.

    `dline` is the dimension's (a, b, line_pt, orient) and `size_rect`
    its label's ink. Returns (records, box_rect) or ([], None)."""
    a, b, lp, orient = dline
    h = ctx.mm(3.2)
    sq = 1.7 * h
    d = (1.0, 0.0) if orient == "h" else (0.0, 1.0)

    def foot(p):
        t = (p[0] - lp[0]) * d[0] + (p[1] - lp[1]) * d[1]
        return (lp[0] + d[0] * t, lp[1] + d[1] * t)

    feet = [foot(a), foot(b)]
    mid = ((feet[0][0] + feet[1][0]) / 2.0, (feet[0][1] + feet[1][1]) / 2.0)
    for tip in feet:
        # outward: away from the other foot, along the dimension line
        ux = tip[0] - mid[0]
        uy = tip[1] - mid[1]
        ln = math.hypot(ux, uy) or 1.0
        ux, uy = ux / ln, uy / ln
        for dd in (2.0, 5.0, 8.0, 12.0, 16.0, 20.0):
            px = tip[0] + ux * (ctx.mm(dd) + sq / 2.0)
            py = tip[1] + uy * (ctx.mm(dd) + sq / 2.0)
            rect = (px - sq / 2, py - sq / 2, px + sq / 2, py + sq / 2)
            if not layout.inside(rect) or layout.collides(rect):
                continue
            stem = ((rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0)
            lnn = math.hypot(stem[0] - tip[0], stem[1] - tip[1]) or 1.0
            f = max(0.0, 1.0 - ctx.mm(1.5) / lnn)
            near = (tip[0] + (stem[0] - tip[0]) * f,
                    tip[1] + (stem[1] - tip[1]) * f)
            if not _leader_path_clear(ctx, layout, tip, near, max_frac=1.0):
                continue
            layout.claim(rect, f"datum-{letter}")
            _claim_leader_ink(ctx, layout, tip, stem, f"datum-{letter}")
            recs, _ = mw.datum_label((rect[0], rect[1]), letter, tip, h,
                                     props=mw.P_ANNO)
            return recs, rect
    return [], None


def place_datums(ctx, layout, gdt, view_jobs, offs, callout_rects=None,
                 dim_rects=None, lfacs=None, callout_lands=None,
                 anchors=None):
    """Datum boxes (A/B/C). A target naming a view edge (bottom_face,
    short_edge, long_edge) anchors to that edge; one naming a radius
    (`bore_r12.5`, `boss_r20`) is a feature of size and anchors to that
    feature's size annotation instead — see datum_on_feature. A radius
    shared by two features in one view needs a selector naming which
    (`bore_r35.75@tail`), else the target is ambiguous and fails.

    A WIDTH feature of size (`width_w6.35`, issue #38) is the third form:
    its datum is the median plane between two parallel faces, so the
    triangle goes in line with that width's own dimension line.
    Returns (recs, pos)."""
    if anchors is None:
        anchors = legacy_anchors(callout_rects, dim_rects, callout_lands)
    h = ctx.mm(3.2)
    recs, pos = [], {}
    for d in gdt.get("datums", []):
        view = d["view"]
        job = view_jobs.get(view)
        if job is None:
            layout.unresolved.append(f"datum-{d['label']}-noview")
            continue
        ox, oy = offs[view]
        mnb, mxb = job["bounds"]
        x0, y0 = mnb[0] + ox, mnb[1] + oy
        x1, y1 = mxb[0] + ox, mxb[1] + oy
        s = 1.7 * h
        tgt = d["target"]
        wid = _target_width(tgt)[0]
        if wid is not None:
            # a WIDTH feature of size: the datum is the median plane
            # between its two faces, and it stands on that width's own
            # dimension (issue #38)
            anc, problem = resolve_width_anchor(anchors, view, tgt)
            if problem is not None:
                layout.unresolved.append(f"datum-{d['label']}: {problem}")
                continue
            frecs, frect = datum_on_dim_line(ctx, layout, d["label"],
                                             anc["dim"], anc["rect"])
            if frect is None:
                layout.unresolved.append(f"datum-{d['label']}")
                continue
            recs += frecs
            pos[d["label"]] = frect
            continue
        rad = _target_radius(tgt)
        if rad is not None:
            # a feature of size: the datum is the bore's or spigot's axis
            lf = (lfacs or {}).get(view, 1.0)
            anc, problem = resolve_feature_anchor(anchors, view, tgt, lfacs)
            if problem is not None:
                layout.unresolved.append(f"datum-{d['label']}: {problem}")
                continue
            land = anc["land"] if anc is not None else None
            size_rect = anc["rect"] if anc is not None else None
            circle = _feature_circle(job, rad / lf, (ox, oy))
            if land is not None:
                # Called out by a leader: the triangle goes on that leader,
                # and NO circle is needed (issue #6). A turned part drawn as
                # a side view and a section shows its spigot as two lines,
                # never as a circle, but ISO 1101 / ISO 5459 ask only that
                # the datum sit on the feature's SIZE dimension — which the
                # callout is.
                why: list = []
                frecs, frect = datum_on_landing(ctx, layout, d["label"],
                                                land, stack=size_rect,
                                                why=why)
            elif size_rect is not None and circle is not None:
                # dimensioned by a diameter dim: in line with that dim
                frecs, frect = datum_on_feature(ctx, layout, d["label"],
                                                circle, size_rect)
            else:
                # Nothing on the sheet carries the size of this feature, so
                # there is nowhere a datum triangle would MEAN anything.
                # Say what is missing and what would fix it.
                layout.unresolved.append(
                    f"datum-{d['label']}: no size dimension for r{rad:g} in "
                    f"view {view!r} — add a %%c callout for it there, or a "
                    f"view showing the feature as a circle")
                continue
            if frect is None:
                layout.unresolved.append(
                    f"datum-{d['label']}"
                    + (f": {why[0]}" if why else ""))
                continue
            recs += frecs
            pos[d["label"]] = frect
            continue
        if tgt in ("bottom_face", "short_edge"):
            # outside the view corners first (clear of the centered SECTION
            # caption), then under the edge, then walking sideways along the
            # band — the caption plus a notes block can leave only a gap at
            # one end of it
            cands = []
            for dd in (8.0, 12.0, 16.0, 22.0):
                yy = y0 - ctx.mm(dd) - s
                cands += [(x0 - s - ctx.mm(2.0), yy), (x1 + ctx.mm(2.0), yy)]
                cands += [((x0 + (x1 - x0) * f) - s / 2, yy)
                          for f in (0.12, 0.88, 0.3, 0.7, 0.5)]
                cands += [(x1 + ctx.mm(2.0 + 3.0 * k), yy) for k in range(1, 8)]
                cands += [(x0 - s - ctx.mm(2.0 + 3.0 * k), yy)
                          for k in range(1, 8)]
            tip_of = lambda r: (min(max((r[0] + r[2]) / 2, x0), x1), y0)
        else:  # long_edge
            # the near column belongs to that side's location dims; a datum
            # box just walks further out (its connector line grows with it)
            cands = [(x1 + ctx.mm(dx), y0 + (y1 - y0) * f - s / 2)
                     for dx in (6.0, 3.0, 12.0, 16.0, 20.0, 24.0)
                     for f in (0.75, 0.6, 0.9, 0.45, 0.3, 0.15)]
            tip_of = lambda r: (x1, (r[1] + r[3]) / 2)
        # a datum box also draws a STEM to the feature it identifies; that
        # stem is ink like any other and must not be routed across a caption
        # (round-8 QA: datum A's stem crossed "SECTION A-A" on sheet 01), so
        # each candidate is accepted only if its stem runs clear
        label = f"datum-{d['label']}"
        placed = None
        # the triangle meets the face where the view DRAWS it (issue
        # #102): a plane in pads, feet or lands has gaps along the view's
        # edge, and a triangle in one stands on no material. A spot whose
        # triangle meets a drawn stretch is taken as it always was; failing
        # every one, each box is slid along the face onto the nearest
        # stretch, the shortest slide first, so its stem stays square.
        stretches = face_stretches(job, (ox, oy), tgt)
        tol = ctx.mm(0.05)
        boxes = [(cx_c, cy_c, cx_c + s, cy_c + s) for cx_c, cy_c in cands]
        if stretches:
            on = [r for r in boxes if on_stretch(tip_of(r), stretches, tol)]
            slid = []
            for k, r in enumerate(boxes):
                t0 = tip_of(r)
                if on_stretch(t0, stretches, tol):
                    continue
                q = snap_to_stretch(t0, stretches, ctx.mm(1.0))
                # the box's own middle goes over that point
                if face_target(tgt)[0] == "y":      # a horizontal face
                    dx, dy = q[0] - (r[0] + r[2]) / 2.0, 0.0
                else:
                    dx, dy = 0.0, q[1] - (r[1] + r[3]) / 2.0
                slid.append((math.hypot(dx, dy), k,
                             (r[0] + dx, r[1] + dy, r[2] + dx, r[3] + dy)))
            boxes = on + [r for _d, _k, r in sorted(slid)]
        for r in boxes:
            if not layout.inside(r) or layout.collides(r):
                continue
            tip = tip_of(r)
            if stretches and not on_stretch(tip, stretches, tol):
                continue
            stem = ((r[0] + r[2]) / 2, r[3] if tip[1] > r[3] else r[1])
            # sample the stem short of its own box (the box is not yet
            # claimed, but its corner would still read as a hit later)
            ln = math.hypot(stem[0] - tip[0], stem[1] - tip[1]) or 1.0
            f = max(0.0, 1.0 - ctx.mm(1.5) / ln)
            near = (tip[0] + (stem[0] - tip[0]) * f,
                    tip[1] + (stem[1] - tip[1]) * f)
            if not _leader_path_clear(ctx, layout, tip, near, max_frac=1.0):
                continue
            layout.claim(r, label)
            _claim_leader_ink(ctx, layout, tip, stem, label)
            placed = r
            break
        if placed is None:
            layout.unresolved.append(label)
            continue
        dl, _ = mw.datum_label((placed[0], placed[1]), d["label"],
                               tip_of(placed), h, props=mw.P_ANNO)
        recs += dl
        pos[d["label"]] = placed
    return recs, pos


FRAME_ATTACH_MM = 16.0      # printed mm: a frame further from its own size
                            # annotation than this is a separate note
FRAME_TOUCH_MM = 3.0        # printed mm: a frame this close HANGS on its
                            # annotation; further off it needs a leader to
                            # it (issue #103), the nearest rung being 2.5


def frame_gap(rect, anchor) -> float:
    """How far a frame stack stands from its own annotation, edge to edge."""
    dx = max(anchor[0] - rect[2], rect[0] - anchor[2], 0.0)
    dy = max(anchor[1] - rect[3], rect[1] - anchor[3], 0.0)
    return math.hypot(dx, dy)


def _dim_feet(dline):
    """The two feet of a linear dimension (where its extension lines meet
    its dimension line), each with the unit vector pointing OUT of the
    dimension along its line."""
    a, b, lp, orient = dline
    d = (1.0, 0.0) if orient == "h" else (0.0, 1.0)

    def foot(p):
        t = (p[0] - lp[0]) * d[0] + (p[1] - lp[1]) * d[1]
        return (lp[0] + d[0] * t, lp[1] + d[1] * t)

    fa, fb = foot(a), foot(b)
    out = []
    for f, g in ((fa, fb), (fb, fa)):
        ux, uy = f[0] - g[0], f[1] - g[1]
        ln = math.hypot(ux, uy) or 1.0
        out.append((f, (ux / ln, uy / ln)))
    return out


def frame_in_line(ctx, layout, dline, w, h, label):
    """A frame IN LINE with a width's dimension line, past one of its
    extension lines, its leader running along the dimension line to an
    arrow on that extension line (ISO 1101, a tolerance on a median plane;
    issue #103). Returns (rect, [land, tip]) with the rect claimed, or
    (None, None)."""
    for foot, (ux, uy) in _dim_feet(dline):
        for dd in (6.0, 9.0, 13.0, 18.0, 24.0):
            g = ctx.mm(dd)
            if abs(ux) >= abs(uy):          # a horizontal dimension line
                x0 = foot[0] + g if ux > 0 else foot[0] - g - w
                rect = (x0, foot[1] - h / 2.0, x0 + w, foot[1] + h / 2.0)
            else:
                y0 = foot[1] + g if uy > 0 else foot[1] - g - h
                rect = (foot[0] - w / 2.0, y0, foot[0] + w / 2.0, y0 + h)
            if not layout.inside(rect) or layout.collides(rect):
                continue
            land = _frame_edge_towards(rect, foot)
            if not _leader_path_clear(ctx, layout,
                                      _step_towards(ctx, foot, land),
                                      _step_towards(ctx, land, foot),
                                      max_frac=1.0):
                continue
            layout.claim(rect, label)
            return rect, [land, foot]
    return None, None


def width_leader(ctx, layout, dline, land):
    """A frame's leader to a WIDTH dimension (issue #103): ISO 1101 draws
    a tolerance on a median plane with its leader IN LINE with that
    width's dimension line, its arrow on the extension line from outside,
    as one of the dimension's own arrows is. `dline` is the dimension's
    (a, b, line_pt, orient). Returns the leader's points, the frame end
    first and the arrow's point last, or None."""
    a, b, lp, orient = dline
    d = (1.0, 0.0) if orient == "h" else (0.0, 1.0)

    def foot(p):
        t = (p[0] - lp[0]) * d[0] + (p[1] - lp[1]) * d[1]
        return (lp[0] + d[0] * t, lp[1] + d[1] * t)

    feet = sorted((foot(a), foot(b)), key=lambda f: math.dist(f, land))
    other = {feet[0]: feet[1], feet[1]: feet[0]}
    for tip in feet:
        ux, uy = tip[0] - other[tip][0], tip[1] - other[tip][1]
        ln = math.hypot(ux, uy) or 1.0
        ux, uy = ux / ln, uy / ln
        for run in (6.0, 9.0, 13.0):
            knee = (tip[0] + ux * ctx.mm(run), tip[1] + uy * ctx.mm(run))
            # from just clear of the frame, which is claimed already
            if _leader_path_clear(ctx, layout, knee,
                                  _step_towards(ctx, land, knee),
                                  max_frac=0.7) \
                    and _leader_path_clear(ctx, layout,
                                           _step_towards(ctx, tip, knee),
                                           knee, max_frac=1.0):
                return [land, knee, tip]
    return None


def _frame_attached(ctx, layout, rect, anchor) -> bool:
    """Does a frame stack at `rect` READ as the annotation at `anchor`'s?

    Only if it sits directly under or over it, overlapping it across,
    close enough to pair with by eye, and with no OTHER annotation in the
    gap between them. A frame parked under a NEIGHBOUR's callout belongs
    to that callout as far as the reader is concerned, which is how a
    runout frame ended up on the wrong feature (issue #7)."""
    if rect is None or anchor is None:
        return False
    if min(rect[2], anchor[2]) - max(rect[0], anchor[0]) <= 0.0:
        return False
    gap = max(anchor[1] - rect[3], rect[1] - anchor[3])
    if gap > ctx.mm(FRAME_ATTACH_MM):
        return False
    if gap <= 0.0:
        return True
    lo, hi = ((rect[3], anchor[1]) if anchor[1] >= rect[3]
              else (anchor[3], rect[1]))
    band = (max(rect[0], anchor[0]), lo, min(rect[2], anchor[2]), hi)
    for c in layout.claims:
        if c[5] != "anno" or c[:4] == tuple(rect) or c[:4] == tuple(anchor):
            continue
        if Layout._overlap(band, c[:4], 0.0):
            return False
    return True


def place_fcfs(ctx, layout, gdt, view_jobs, offs, callout_rects, datum_pos,
               dim_rects=None, lfacs=None, anchors=None):
    """Feature control frames: stacked under the matching callout or the
    feature's own diameter-dim text when either exists, else leadered to
    the feature into the right band; flatness frames sit beside their
    datum box.

    A frame is only ever emitted ATTACHED to its own feature's size
    annotation or with a leader to the feature — never floating (issue
    #7); and a target that names two features of one size fails rather
    than taking whichever came last."""
    dim_rects = dim_rects or {}
    if anchors is None:
        anchors = legacy_anchors(callout_rects, dim_rects)
    h = ctx.mm(3.0)
    gap = ctx.mm(1.2)
    recs = []

    def emit_stack(frames, rect):
        """Emit frames top-down inside `rect`: common left edge, uniform
        cell heights and gaps (round-2 alignment requirement)."""
        y = rect[3]
        for f in frames:
            frecs, fw, fh = mw.fcf((rect[0], y - 1.8 * h), f["symbol"],
                                   f["tol"], f.get("refs", []), h,
                                   props=mw.P_ANNO)
            recs.extend(frecs)
            y -= 1.8 * h + gap

    # flatness (datum-face) frames sit beside their datum box, alone
    groups: dict = {}
    for f in gdt.get("frames", []):
        view = f.get("view", "front")
        if view not in view_jobs:
            layout.unresolved.append(f"fcf-{f['symbol']}-noview")
            continue
        if f["target"] == "datum_A_face":
            _, fw, fh = mw.fcf((0, 0), f["symbol"], f["tol"],
                               f.get("refs", []), h)
            if "A" not in datum_pos:
                layout.unresolved.append(f"fcf-{f['symbol']}-nodatum")
                continue
            a = datum_pos["A"]
            # beside the box first, then rings under/over it walking
            # sideways — leader-ink corridors (claimed since round 3) and
            # dim ink can rule every near spot out on a crowded sheet
            step = ctx.mm(6.0)
            rows = (a[1] - fh - ctx.mm(2.0),   # under the box
                    a[3] + ctx.mm(1.2),        # over it (view gaps are snug)
                    a[1] - fh - ctx.mm(8.0))   # deeper under
            cands = [(a[2] + ctx.mm(2.5), a[1]),
                     (a[0] - fw - ctx.mm(2.5), a[1])]
            cands += [(a[0] + k * step, y)
                      for y in rows for k in (0, -1, 1, -2, 2, -3, 3, 4)]
            r = layout.place(cands, fw, fh, f"fcf-{f['symbol']}")
            if r is not None:
                emit_stack([f], r)
            continue
        groups.setdefault((view, f["target"]), []).append(f)

    for (view, tgt), frames in groups.items():
        job = view_jobs[view]
        ox, oy = offs[view]
        sizes = [mw.fcf((0, 0), f["symbol"], f["tol"], f.get("refs", []),
                        h)[1] for f in frames]
        stack_w = max(sizes)
        stack_h = len(frames) * 1.8 * h + (len(frames) - 1) * gap
        rad = _target_radius(tgt)
        anc, problem = resolve_feature_anchor(anchors, view, tgt, lfacs)
        if problem is not None:
            layout.unresolved.append(f"fcf-{problem}")
            continue
        anchor = anc["rect"] if anc is not None else None
        # a face seen edge-on: the frame leaders to that line (issue #6),
        # to the NEAREST of its segments and clear of the hatch (issue #7)
        flines = face_lines(job, (ox, oy), tgt) if rad is None else []
        fline = flines[0] if flines else None
        # where along that line the face has material (issue #102)
        stretches = (face_stretches(job, (ox, oy), tgt) or None) \
            if fline is not None else None
        keep_out = hatch_polys(job, (ox, oy))
        if rad is None and fline is None and face_target(tgt) is not None:
            layout.unresolved.append(
                f"fcf-{tgt}: view {view!r} draws no edge there — the face is "
                "not shown edge-on in it; add a view that shows it")
            continue
        rect = None
        attached = False
        # A WIDTH's frame hangs on its dimension only where it TOUCHES it
        # (issue #103); a rung further off is kept for last, with a leader
        is_width = anc is not None and anc.get("dim") is not None
        touch = ctx.mm(FRAME_TOUCH_MM)
        near_only = (lambda cs: [c for c in cs if frame_gap(
            (c[0], c[1], c[0] + stack_w, c[1] + stack_h), anchor) <= touch]) \
            if is_width else (lambda cs: cs)
        far = None
        inline = None
        if anchor is not None:
            # clear of the anchor's own leader ink (claimed as a corridor
            # half a leader-width around the knee) before stepping down
            cand = near_only([(anchor[0], anchor[1] - stack_h - ctx.mm(k))
                              for k in (2.5, 8.0, 15.0)])
            rect = layout.place(cand, stack_w, stack_h, f"fcf-stack-{tgt}",
                                ignore=("slot",))
            if rect is None and layout.unresolved:
                layout.unresolved.pop()   # fall through to the band
            attached = _frame_attached(ctx, layout, rect, anchor)
            if rect is not None and not attached:
                # under another callout, not its own: give the spot back
                # and look for a placement that can carry a leader
                layout.unclaim(rect, f"fcf-stack-{tgt}")
                rect = None
        face_tip = None
        if rect is None and fline is not None:
            # a face frame goes BESIDE its face, with a short square leader
            mnb, mxb = job["bounds"]
            vrect = (mnb[0] + ox, mnb[1] + oy, mxb[0] + ox, mxb[1] + oy)
            rect, face_tip = place_frame_near_face(
                ctx, layout, flines, vrect, stack_w, stack_h,
                f"fcf-stack-{tgt}", avoid=keep_out, on=stretches)
        if rect is None and face_tip is None and anchor is not None \
                and not [p for p in job["visible"] if p["t"] == "circle"
                         and rad is not None and abs(p["r"] - rad) < 0.1]:
            # Nothing in this view can carry a leader — the feature is drawn
            # edge-on (issue #6) — so the frame has to TOUCH its own size
            # callout. Only then is the ladder widened: a view that does
            # show the feature keeps the placement it always had.
            wider = [(anchor[0], anchor[3] + ctx.mm(k)) for k in (1.5, 7.0)]
            wider += [(anchor[0] + ctx.mm(dx),
                       anchor[1] - stack_h - ctx.mm(k))
                      for k in (2.5, 8.0) for dx in (6.0, -6.0, 12.0)]
            wider += [(anchor[0], anchor[1] - stack_h - ctx.mm(k))
                      for k in (22.0, 30.0)]
            rect = layout.place(near_only(wider), stack_w, stack_h,
                                f"fcf-stack-{tgt}", ignore=("slot",))
            if rect is None and layout.unresolved:
                layout.unresolved.pop()
            attached = _frame_attached(ctx, layout, rect, anchor)
            if rect is not None and not attached:
                layout.unclaim(rect, f"fcf-stack-{tgt}")
                rect = None
            if rect is None and is_width:
                # in line with its dimension line, past the extension
                # line, joined by a straight leader (ISO 1101)
                rect, inline = frame_in_line(ctx, layout, anc["dim"],
                                             stack_w, stack_h,
                                             f"fcf-stack-{tgt}")
                attached = rect is not None
            if rect is None and is_width:
                # the old rungs, further off: kept, with a leader to the
                # dimension (#103)
                for cs in ([(anchor[0], anchor[1] - stack_h - ctx.mm(k))
                            for k in (2.5, 8.0, 15.0)], wider):
                    rect = layout.place(cs, stack_w, stack_h,
                                        f"fcf-stack-{tgt}", ignore=("slot",))
                    if rect is None and layout.unresolved:
                        layout.unresolved.pop()
                    attached = _frame_attached(ctx, layout, rect, anchor)
                    if rect is not None and not attached:
                        layout.unclaim(rect, f"fcf-stack-{tgt}")
                        rect = None
                    if rect is not None:
                        break
        need_leader = rect is None or face_tip is not None or not attached \
            or inline is not None
        if is_width and rect is not None and (inline is not None or
                                              frame_gap(rect, anchor) > touch):
            # drawn, but not hung on its dimension: the sheet is drawn
            # again with the caption placed last (issue #42), and keeps
            # whichever drawing hangs it
            layout.unhung = list(getattr(layout, "unhung", ())) + [tgt]
        if rect is not None and attached and anchor is not None \
                and frame_gap(rect, anchor) > ctx.mm(FRAME_TOUCH_MM):
            # It reads as its annotation's only when it TOUCHES it: a frame
            # stepped a rung or two away — past a caption, another label,
            # another dimension — stands alone and the reader has to guess
            # which dimension it controls (issue #103). It keeps its place
            # and is tied to its own annotation by a leader.
            need_leader = True
        if rect is None:
            mnb, mxb = job["bounds"]
            ax1 = layout.area[2]
            # step the column outward past the view's own dimension lines,
            # and never past the frame — a stack as wide as the band has to
            # right-align inside it instead of hanging off the sheet
            for dx in (12.0, 18.0, 26.0, 34.0):
                band_x = min(mxb[0] + ox + ctx.mm(dx),
                             ax1 - stack_w - ctx.mm(1.0))
                for dy in (0.0, -10.0, 10.0, -20.0, -30.0, -40.0, 20.0,
                           30.0):
                    cy_t = (mnb[1] + mxb[1]) / 2 + oy + ctx.mm(dy)
                    rect = layout.place([(band_x, cy_t)], stack_w, stack_h,
                                        f"fcf-stack-{tgt}")
                    if rect is not None:
                        break
                    layout.unresolved.pop()
                if rect is not None:
                    break
        if rect is None:
            layout.unresolved.append(f"fcf-stack-{tgt}")
            continue
        if not need_leader:
            emit_stack(frames, rect)
            # what it hangs on, for the finished sheet's check (#103)
            if anchor is not None:
                ctx._hung_frames = list(getattr(ctx, "_hung_frames", ())) \
                    + [(tuple(rect), tuple(anchor), tgt)]
        else:
            # leader from the feature to the stack MID-LEFT (standard)
            land = (rect[0], (rect[1] + rect[3]) / 2)
            tip = face_tip
            path = inline
            if path is not None:
                tip = path[-1]
            elif tip is None and is_width:
                # a WIDTH: in line with its own dimension line (#103)
                d_mid = ((anc["dim"][0][0] + anc["dim"][1][0]) / 2.0,
                         (anc["dim"][0][1] + anc["dim"][1][1]) / 2.0)
                land = _frame_edge_towards(rect, d_mid)
                path = width_leader(ctx, layout, anc["dim"], land)
                tip = path[-1] if path else None
                if tip is None:
                    layout.unresolved.append(
                        f"fcf-stack-{tgt}: no clear route for a leader from "
                        "the frame to its width dimension — it cannot hang "
                        "on the dimension and nothing joins it to it; give "
                        "the dimension more room (its side, the other "
                        "view) or a bigger sheet")
                    layout.unclaim(rect, f"fcf-stack-{tgt}")
                    continue
            if path is not None:
                pass
            elif tip is not None:
                # placed beside its face, with the route already found: the
                # leader leaves the stack by the edge FACING the face, and
                # is NOT re-routed — the frame's own claim is in the way now
                land = _frame_edge_towards(rect, tip)
            else:
                matches = [p for p in job["visible"] if p["t"] == "circle"
                           and rad is not None and abs(p["r"] - rad) < 0.1]
                if matches:
                    c = max(matches, key=lambda p: p["c"][1])
                    cx, cy = c["c"][0] + ox, c["c"][1] + oy
                    ang = math.atan2(land[1] - cy, land[0] - cx)
                    tip = (cx + c["r"] * math.cos(ang),
                           cy + c["r"] * math.sin(ang))
                elif flines:
                    for lines_try in ((flines, keep_out), (flines, ())):
                        opts = [leader_point_on_line(ctx, layout, fl, land,
                                                     avoid=lines_try[1],
                                                     on=stretches)
                                for fl in lines_try[0]]
                        opts = [p for p in opts if p is not None]
                        if opts:
                            tip = min(opts, key=lambda p: math.dist(p, land))
                            break
                elif anchor is not None:
                    # a feature of size the view shows EDGE-ON: its size
                    # callout is what carries it, so the frame points at
                    # that callout rather than at a circle it has not got
                    # (#6). The tip sits ON the callout's own ink, so the
                    # route is checked from just clear of it.
                    tip = _frame_edge_towards(anchor, land)
                    if not _leader_path_clear(
                            ctx, layout, _step_towards(ctx, tip, land), land,
                            max_frac=0.7):
                        tip = None
            if tip is None:
                # A frame with no leader points at nothing: the reader
                # cannot tell which feature it controls. Say what is
                # missing instead of drawing a frame that means nothing.
                why = ("the feature is not drawn there as a circle or an "
                       "edge-on face; give it a %%c callout, or add a view "
                       "that shows it")
                if fline is not None or anchor is not None:
                    why = ("no clear route for its leader — every path from "
                           "it crosses other annotation")
                layout.unresolved.append(
                    f"fcf-stack-{tgt}: nothing in view {view!r} to leader it "
                    f"to — {why}")
                layout.unclaim(rect, f"fcf-stack-{tgt}")
                continue
            emit_stack(frames, rect)
            if path is not None:
                for p0, p1 in zip(path, path[1:]):
                    recs.append(mw.line(p0, p1, mw.P_ANNO))
                    _claim_leader_ink(ctx, layout, p1, p0, f"fcf-{tgt}")
                recs.append(arrowhead(path[-1], (path[-1][0] - path[-2][0],
                                                 path[-1][1] - path[-2][1]),
                                      ctx.mm(2.5), props=mw.P_ANNO))
                continue
            recs.append(mw.line(tip, land, mw.P_ANNO))
            if fline is not None:
                # on a SURFACE the leader ends in an arrowhead on the face
                # (ISO 1101 5.2); on a feature of size it meets the size
                # dimension instead, which carries its own arrows
                recs.append(arrowhead(tip, (tip[0] - land[0],
                                            tip[1] - land[1]), ctx.mm(2.5),
                                      props=mw.P_ANNO))
            _claim_leader_ink(ctx, layout, tip, land, f"fcf-{tgt}")
    return recs


def _wrap(textstr, limit=46):
    """Word-wrap one note into numbered + continuation lines."""
    words = textstr.split()
    lines, cur = [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > limit:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines



LOCDIM_STANDOFFS = (10.0, 13.0, 16.0, 19.0, 22.0, 26.0, 30.0, 34.0,
                    38.0, 42.0, 46.0)


def _locdim_metrics(ctx, sp, view_jobs, offs, lfac=1.0):
    """(label ink span, extension-line coords) of one location dim, both on
    the axis the dim measures along — the axis its value reads along too.
    `lfac` is the view's DIMLFAC: the span is geometry, the label is what
    the reader sees, and in a detail view the two differ by k."""
    ox, oy = offs[sp["view"]]
    a = (sp["a"][0] + ox, sp["a"][1] + oy)
    b = (sp["b"][0] + ox, sp["b"][1] + oy)
    j = 1 if sp["orient"] == "v" else 0
    val = abs(b[j] - a[j])
    shown = val * lfac
    prec = sp.get("precision")
    if prec is None and abs(shown - round(shown)) > 0.005:
        prec = 2
    label = f"{shown:.{prec}f}" if prec else fmt_val(shown)
    h, _ = cramped_dim_style(ctx, label, val, ctx.mm(3.0))
    w = mw.glyph_w(label, h)
    mid = (a[j] + b[j]) / 2.0
    lo = mid - w / 2.0
    return (lo, lo + dim_label_ink(label, h)), (a[j], b[j])


def order_location_dims(ctx, specs, view_jobs, offs, lfacs=None):
    """Order the dims of each (view, side) so that a dim whose EXTENSION
    line would run through another dim's value is drawn INSIDE it — its
    extension line then stops at its own dim line, short of that value.

    Extension lines are fixed to the def points, so a value straddling one
    cannot be nudged away from it: the only cure is the drawing order, and
    without it a pitch dim's extension line ran straight through the slot
    width value on sheet 03 (round-8 QA)."""
    n = len(specs)
    info = []
    for sp in specs:
        info.append(_locdim_metrics(ctx, sp, view_jobs, offs,
                                    (lfacs or {}).get(sp.get("view"), 1.0))
                    if sp.get("view") in view_jobs else None)
    clr = ctx.mm(0.5)
    before: dict[int, set] = {i: set() for i in range(n)}
    for i in range(n):
        for k in range(n):
            if i == k or info[i] is None or info[k] is None:
                continue
            if (specs[i]["view"], specs[i]["side"]) != \
                    (specs[k]["view"], specs[k]["side"]):
                continue
            def hits(x, y):          # y's extension lines cross x's value
                return any(x[0][0] - clr <= e <= x[0][1] + clr for e in y[1])
            if hits(info[i], info[k]) and not hits(info[k], info[i]):
                before[i].add(k)
    order, done = [], set()
    while len(order) < n:
        for i in range(n):
            if i not in done and before[i] <= done:
                order.append(i)
                done.add(i)
                break
        else:                        # mutual crossing: keep manifest order
            nxt = next(i for i in range(n) if i not in done)
            order.append(nxt)
            done.add(nxt)
    return [specs[i] for i in order]


def dim_precision(val, forced=None):
    """Fewest decimals that still state the value exactly (17.5, not 17.50 —
    MusaCAD renders %.*f of the measured length)."""
    if forced is not None:
        return forced
    for p in (0, 1, 2, 3):
        if abs(val - round(val, p)) < 5e-4:
            return p
    return 3


def place_location_dims(ctx, layout, specs, view_jobs, offs, geom=(),
                        soft=(), lfacs=None):
    """Manifest-driven feature-location dims (pitch, edge references,
    depths): explicit def points in view coords + measuring orientation +
    placement side. Optional per-spec flags:
      "typ"   — TYP tag beside the value (magenta, claimed);
      "basic" — ASME Y14.5 BASIC dimension: the value is boxed, because a
                position tolerance (the feature's FCF) controls it. The box
                is part of the claimed rect, so nothing can crowd it;
      "ref"   — ISO 129-1 auxiliary (REFERENCE) dimension: a size other
                dimensions already define, given for information. Its
                value prints in brackets, "(42)", and carries no
                tolerance (issue #37). The brackets come from the
                STYLE's DIMPOST, so what stands between them is the
                measurement itself and nothing else.

    The def points are PROJECTED onto the view boundary the dim is placed
    against before anything is drawn. Only the measuring axis carries the
    value, so this is exact — and it is what a draughtsman does: a feature's
    position is projected to the side of the view and dimensioned there,
    instead of dragging extension lines across the view from an interior
    point (round-8 QA: 60-120 mm of extension line along outlines, through
    hatch and through other features).

    `lfacs` maps a view name to its DIMLFAC (a detail view drawn at k
    times size has 1/k): the def points and everything geometric stay in
    the view's own units, while the VALUE — the label laid out here and the
    one MusaCAD writes — is the measurement times that factor.

    Returns (records, floors, width anchors): floors maps (view, side) ->
    the outermost stand-off (printed mm) used, so the overall extent dims
    stay outboard; the anchors are what a WIDTH feature-of-size target
    attaches to (issue #38) — one per dim actually placed, carrying its
    label's ink and its dimension line."""
    h0 = ctx.mm(3.0)
    # basic-box padding around the value ink: the frame is ink too, so it
    # keeps a full INK_CLEAR white gap off the digits (plus its own pen)
    box_pad = ctx.mm(0.55)
    recs, floors, anchors = [], {}, []
    for sp in order_location_dims(ctx, specs, view_jobs, offs, lfacs):
        view = sp["view"]
        if view not in view_jobs:
            layout.unresolved.append(f"locdim-noview-{view}")
            continue
        lfac = (lfacs or {}).get(view, 1.0)
        ox, oy = offs[view]
        a = (sp["a"][0] + ox, sp["a"][1] + oy)
        b = (sp["b"][0] + ox, sp["b"][1] + oy)
        vmn, vmx = view_jobs[view]["bounds"]
        vx0, vy0 = vmn[0] + ox, vmn[1] + oy
        vx1, vy1 = vmx[0] + ox, vmx[1] + oy
        orient = sp["orient"]
        # where the feature itself is, before the def points are projected
        # onto the view's edge: what a width target's @x/@y selector names
        at0 = ((sp["a"][0] + sp["b"][0]) / 2.0,
               (sp["a"][1] + sp["b"][1]) / 2.0)
        val = abs(b[1] - a[1]) if orient == "v" else abs(b[0] - a[0])
        # `val` is geometry (it sizes the layout); `shown` is what the
        # reader sees, which in a detail view is val/k
        shown = val * lfac
        prec = dim_precision(shown, sp.get("precision"))
        label = f"{shown:.{prec}f}" if prec else fmt_val(shown)
        ref = bool(sp.get("ref"))
        tol = "" if ref else dim_tol_text(sp)
        # the label is what the reader sees, so everything the DIMPOST
        # composes round the measurement is part of it here: the brackets
        # of a reference value (issue #37), the deviation of a toleranced
        # one (issue #41) — the vendor holds the value and the deviation
        # together, so they are dimensioned together — and a stated
        # prefix or suffix such as "%%c<>" or "<> PCD" (issue #64). It is
        # what sizes the gap the dimension line leaves and what names the
        # dim in every report it appears in, so it is rendered as the
        # sheet renders it.
        post = dim_post(sp.get("post"), ref, tol)
        label = mw.substitute_text(dim_shown(label, post))
        basic = bool(sp.get("basic"))
        # a value that will not fit between its own extension lines drops to
        # the next text size and oblique arrows (ISO 129-1)
        h, dim_kw = cramped_dim_style(ctx, label, val, h0)
        # --- side sanity + extension-line origin projection ----------------
        # k is the axis the extension lines run along (the one the value does
        # NOT measure); the dim is placed against one of the view's two
        # edges on that axis.
        k = 0 if orient == "v" else 1
        lo_edge = vx0 if k == 0 else vy0
        hi_edge = vx1 if k == 0 else vy1
        side = sp["side"]
        want_hi = side in ("right", "top")
        pos = (a[k] + b[k]) / 2.0
        # a requested side that would put the dim at the FAR end of the view
        # while the other edge is right next to the feature is not a
        # placement, it is a 100 mm extension line: use the near edge
        flipped = None
        if abs((hi_edge if want_hi else lo_edge) - pos) > \
                abs((lo_edge if want_hi else hi_edge) - pos) + ctx.mm(20.0):
            want_hi = not want_hi
            side = ("right" if want_hi else "left") if k == 0 \
                else ("top" if want_hi else "bottom")
            flipped = f"{sp['side']}->{side}"
            layout.flips.append(f"locdim-{label}: {flipped}")
        edge = hi_edge if want_hi else lo_edge
        a = (edge, a[1]) if k == 0 else (a[0], edge)
        b = (edge, b[1]) if k == 0 else (b[0], edge)
        sign = 1 if want_hi else -1
        base = edge
        # extension lines that would still run ALONG drawn geometry (a def
        # point sitting on the cutting-plane line) start beyond it instead
        probe = (base + sign * ctx.mm(LOCDIM_STANDOFFS[0]),
                 (a[1] + b[1]) / 2) if orient == "v" \
            else ((a[0] + b[0]) / 2, base + sign * ctx.mm(LOCDIM_STANDOFFS[0]))
        ext_off = max(EXT_OFFSET,
                      ext_clear_offset(ctx, geom, a, b, probe, orient))
        ext_ext = EXT_EXTENSION_CRAMPED if dim_kw else EXT_EXTENSION
        dim_kw["style"] = dim_style_index(ctx, ext_off, ext_ext, lfac, post)
        cands = []
        for d in LOCDIM_STANDOFFS:          # nearest legal placement wins
            off = base + sign * ctx.mm(d)
            lp = (off, (a[1] + b[1]) / 2) if orient == "v" \
                else ((a[0] + b[0]) / 2, off)
            exts, dline = dim_segments(a, b, lp, orient, ctx.mm(ext_off),
                                       ctx.mm(ext_ext))
            worst, cross = dim_ink_conflict(ctx, geom, exts + [dline], soft)
            if worst > COLLINEAR_OK or cross:
                continue                    # would draw along/through a view
            cands.append((lp, dim_label_rect(a, b, lp, orient, label, h),
                          dim_line_band(ctx, a, b, lp, orient)))
        if not cands:
            layout.unresolved.append(f"locdim-{label}-noclearplace")
            continue
        lp, _, placed = _place_dim(ctx, layout,
                                   _clear_labels_first(ctx, geom, cands,
                                                       layout,
                                                       f"locdim-{label}"),
                                   f"locdim-{label}",
                                     grow=box_pad if basic else 0.0)
        if lp is None:
            continue   # _place_dim already recorded the unresolved label
        recs.append(mw.dim(0, a, snap_def_points(a, b, orient, prec, lfac),
                           lp, precision=prec, **dim_kw))
        _claim_dim_ink(ctx, layout, a, b, lp, orient, label)
        if not ref:
            # a REFERENCE value is held by nothing, so no datum and no
            # frame may hang on it (issue #37 + #38)
            anchors.append(width_anchor(view, shown, placed,
                                        (a, b, lp, orient),
                                        cid=sp.get("id"), at=at0))
        used = abs((lp[0] if orient == "v" else lp[1]) - base) / ctx.mm(1.0)
        key = (view, side)
        floors[key] = max(floors.get(key, 0.0), used)
        if basic:
            # rectangular frame around the value = theoretically exact
            recs.append(mw.polyline([(placed[0], placed[1]),
                                     (placed[2], placed[1]),
                                     (placed[2], placed[3]),
                                     (placed[0], placed[3])],
                                    closed=True, props=mw.P_ANNO))
        if sp.get("typ"):
            # candidates are INK rects (what the reader sees), not anchors:
            # an attach=6 block renders 0.667 h above its anchor. A tag has
            # to clear the dim's OWN extension lines too — they run between
            # the value and the feature, so "just past the value" can land
            # straight on one (round-5 QA D1).
            ttw = mw.glyph_ink_w("TYP", h)
            # clear the extension-line corridor (half-width band/4) and the
            # registry's own clearance pad, else the tag lands a hair inside
            gap = ctx.mm(1.6)
            endw = ctx.mm(0.5)               # dim_line_band end margin
            if orient == "v":
                # OUTBOARD of the dim line first, level with its own value:
                # the corridor past the top of a vertical dim is the natural
                # leader route into the annotation band, and a tag parked
                # there sends every callout on a long detour. Then above,
                # below, and finally inboard of the value.
                cx_t = (placed[0] + placed[2]) / 2 - ttw / 2
                band = ctx.mm(1.6)
                out = (lp[0] + band + gap) if sign > 0 \
                    else (lp[0] - band - gap - ttw)
                hi = max(placed[3], max(a[1], b[1]) + endw) + gap
                lo = min(placed[1], min(a[1], b[1]) - endw) - h - gap
                cands = [(out, placed[1]), (cx_t, hi), (cx_t, lo),
                         (placed[0] - ttw - gap, placed[1])]
            else:
                right = max(placed[2], max(a[0], b[0]) + endw) + gap
                left = min(placed[0], min(a[0], b[0]) - endw) - ttw - gap
                cands = [(right, placed[1]), (left, placed[1]),
                         (placed[0], placed[3] + gap),
                         (placed[0], lp[1] - ctx.mm(1.6) - gap - h)]
            r = layout.place(cands, ttw, h, "typ-tag")
            if r is None:
                layout.unresolved.pop()
                # last resort: ride beside the value at the value's own
                # stand-off, i.e. inside its dim's line corridor
                r = layout.place(cands, ttw, h, "typ-tag", ignore=("line",))
            if r is not None:
                recs.append(mw.mtext(mw.mtext_anchor_for_ink(r, h, attach=6),
                                     "TYP", h, attach=6, props=mw.P_ANNO))
    return recs, floors, anchors


# Column widths (characters) a note block may wrap to, and the ISO 3098
# character heights it may drop to. The house width comes first, then WIDER
# (the reference sheet runs its notes as a broad, few-line band across the
# bottom — widening shortens the block, and height is what usually
# collides), then narrower columns for a side band. 2.5 mm is a standard
# note height on the reference drawing and the floor here: below it a note
# stops being reliably legible on A4 and the answer is a drawing decision.
NOTES_LIMITS = (46, 54, 66, 80, 34, 26, 20, 16)
NOTES_HEIGHTS = (3.0, 2.5)


def dim_arrowhead(tip, along, size):
    """A filled dimension arrowhead with MUSACAD's own proportions
    (core/dimension.cpp append_arrowhead, ArrowType::Filled: base one
    `size` back along the line, 0.18*size each side).

    A lettered dimension draws its own arrowheads, so they have to match
    the DIM entities beside it exactly — a drawing with two kinds of arrow
    on one sheet reads as two drawings."""
    ux, uy = along
    ln = math.hypot(ux, uy) or 1.0
    ux, uy = ux / ln, uy / ln
    px, py = -uy, ux
    base = (tip[0] + ux * size, tip[1] + uy * size)
    return mw.hatch([[tip,
                      (base[0] + px * size * 0.18, base[1] + py * size * 0.18),
                      (base[0] - px * size * 0.18, base[1] - py * size * 0.18)]],
                    "SOLID", props=mw.P_ANNO)


def place_letter_dim(ctx, layout, part, view_jobs, offs, geom=(), soft=()):
    """The LETTER dimension of a tabulated drawing (issue #11).

    A family that differs in one size is drawn once, with that size shown
    as a letter and its values listed in the variants table. A DIM entity
    always prints the distance between its own def points — MusaCAD
    composes prefix + measurement + suffix, with nothing that replaces the
    middle — so the modelled variant's own thickness would print as a
    number and read as the size of every variant. This draws the
    dimension itself instead: the same extension lines, dimension line and
    filled arrowheads MusaCAD would draw for that style, with the letter
    where the value goes. It is placed and collision-checked exactly like
    any other dimension, through the same candidate ladder.
    """
    spec = (part.get("variants") or {}).get("dim")
    if not spec:
        return []
    letter = str((part.get("variants") or {}).get("letter", "T"))
    view = spec.get("view", "front")
    if view not in view_jobs:
        layout.unresolved.append(f"letter-dim-{letter}-noview-{view}")
        return []
    ox, oy = offs[view if view in offs else "section"]
    a = (spec["a"][0] + ox, spec["a"][1] + oy)
    b = (spec["b"][0] + ox, spec["b"][1] + oy)
    orient = spec.get("orient", "h")
    h = ctx.mm(3.0)
    vmn, vmx = view_jobs[view]["bounds"]
    k = 0 if orient == "v" else 1
    lo_edge = (vmn[0] + ox) if k == 0 else (vmn[1] + oy)
    hi_edge = (vmx[0] + ox) if k == 0 else (vmx[1] + oy)
    side = spec.get("side", "right" if k == 0 else "top")
    want_hi = side in ("right", "top")
    edge = hi_edge if want_hi else lo_edge
    # the def points are projected onto the view edge the dim is placed
    # against, as every location dim is
    a = (edge, a[1]) if k == 0 else (a[0], edge)
    b = (edge, b[1]) if k == 0 else (b[0], edge)
    sign = 1 if want_hi else -1
    cands = []
    for d in LOCDIM_STANDOFFS:
        off = edge + sign * ctx.mm(d)
        lp = (off, (a[1] + b[1]) / 2) if orient == "v" \
            else ((a[0] + b[0]) / 2, off)
        exts, dline = dim_segments(a, b, lp, orient, ctx.mm(EXT_OFFSET),
                                   ctx.mm(EXT_EXTENSION))
        worst, cross = dim_ink_conflict(ctx, geom, exts + [dline], soft)
        if worst > COLLINEAR_OK or cross:
            continue
        cands.append((lp, dim_label_rect(a, b, lp, orient, letter, h),
                      dim_line_band(ctx, a, b, lp, orient)))
    if not cands:
        layout.unresolved.append(f"letter-dim-{letter}-noclearplace")
        return []
    lp, _, placed = _place_dim(ctx, layout, cands, f"letter-dim-{letter}")
    if lp is None:
        return []
    exts, (fa, fb) = dim_segments(a, b, lp, orient, ctx.mm(EXT_OFFSET),
                                  ctx.mm(EXT_EXTENSION))
    recs = [mw.line(e0, e1, mw.P_ANNO) for e0, e1 in exts]
    recs.append(mw.line(fa, fb, mw.P_ANNO))
    arrow = ctx.mm(2.5)                      # the house dimstyle's arrow
    recs.append(dim_arrowhead(fa, (fb[0] - fa[0], fb[1] - fa[1]), arrow))
    recs.append(dim_arrowhead(fb, (fa[0] - fb[0], fa[1] - fb[1]), arrow))
    recs.append(mw.cell_text(((placed[0] + placed[2]) / 2.0,
                              (placed[1] + placed[3]) / 2.0), letter, h,
                             props=mw.P_ANNO))
    _claim_dim_ink(ctx, layout, a, b, lp, orient, letter)
    return recs


def place_notes(ctx, layout, notes, rows_h):
    """Numbered NOTES block (word-wrapped). Nothing here may ever be dropped
    — the block is placed by searching the drawing area for a free rectangle
    that holds it: lowest first, then left to right, over every wrap width
    and (only if no width fits at full size) the smaller ISO note height.
    A fixed candidate ladder used to fail on a tall part whose bottom band is
    eaten by the section caption and whose side bands are eaten by the
    dimension columns (round-8 QA, sheet 01)."""
    if not notes:
        return []
    # manifest notes may arrive pre-numbered ("1. BREAK ...") — strip any
    # leading ordinal so this block's own numbering is the single source
    notes = [re.sub(r"^\d+\.\s*", "", t) for t in notes]
    step = ctx.mm(4.0)

    def search(area):
        """The best spot in ONE area, or None: every wrap width at every
        height, lowest band first."""
        ax0, ay0, ax1, ay1 = area
        y_floor = (ay0 + rows_h + ctx.mm(2.0) if area == ctx.draw_area
                   else ay0 + ctx.mm(3.0))
        best = None
        for hi, hmm in enumerate(NOTES_HEIGHTS):
            h = ctx.mm(hmm)
            lh = 1.55 * h
            for li, limit in enumerate(NOTES_LIMITS):
                lines = []
                for i, t in enumerate(notes, start=1):
                    wrapped = _wrap(t, limit)
                    lines.append(f"{i}. {wrapped[0]}")
                    lines += [f"   {c}" for c in wrapped[1:]]
                # bottom-up, as emitted
                rows = list(reversed(lines)) + ["NOTES:"]
                height = (len(rows) - 1) * lh + h
                width = max(mw.glyph_ink_w(t, h) for t in rows)
                if width > ax1 - ax0 - ctx.mm(6.0) or height > ay1 - y_floor:
                    continue
                ny = int((ay1 - ctx.mm(3.0) - height - y_floor) / step)
                nx = int((ax1 - ctx.mm(3.0) - width - ax0
                          - ctx.mm(3.0)) / step)
                spot = None
                for j in range(max(0, ny) + 1):        # lowest band first
                    yy = y_floor + j * step
                    # frame-anchored spots first (house style), then a sweep
                    xs = [ax0 + ctx.mm(3.0), ax1 - width - ctx.mm(3.0)]
                    xs += [ax0 + ctx.mm(3.0) + k * step
                           for k in range(1, max(0, nx) + 1)]
                    for xx in xs:
                        r = (xx, yy, xx + width, yy + height)
                        if layout.inside(r) and not layout.collides(r):
                            spot = r
                            break
                    if spot:
                        break
                if spot is None:
                    continue
                # the block belongs in the LOWEST free band of the sheet; only
                # inside one band does a bigger character height, then the house
                # column width, decide. Choosing the first fit instead sent a
                # sheet's notes up a side band as a narrow tall column while the
                # bottom band sat empty (round-8 QA, sheet 03).
                key = (round((spot[1] - y_floor) / ctx.mm(8.0)), hi, li)
                if best is None or key < best[0]:
                    best = (key, spot, rows, h, lh)
        return best

    best = None
    # the band between the furniture first, then the whole sheet: a
    # widened title block leaves room beside itself, and the notes may
    # have it when the band cannot hold them (issue #28)
    for area in ctx.areas:
        best = search(area)
        if best is not None:
            break
    if best is None:
        layout.unresolved.append("notes-block")
        return []
    _, spot, rows, h, lh = best
    layout.claim(spot, "notes-block")
    # the block is one attach=6 MTEXT per row at pitch lh: its INK runs from
    # the bottom row's baseline to the top row's cap, and a bottom-attached
    # row puts its baseline ON its anchor (mtext.cpp, MusaCAD bdf02a5). The
    # old 0.667 h lift modelled the layout before that, and once the
    # harness followed it the block printed two thirds of a letter lower
    # than its claim — on a widened sheet, onto the parts list's top rule
    # (issue #87). The anchor is worked out from the ink model, so the
    # block and its claim cannot drift apart again.
    base = mw.mtext_anchor_for_ink(spot, h, attach=6)
    return [mw.mtext((base[0], base[1] + k * lh), t, h, attach=6)
            for k, t in enumerate(rows)]


# NO DIR COLUMN (issue #36). A bend table conventionally carries one, and
# this one printed SheetMetal's `invert` flag — an INPUT whose sense depends
# on which edge the wall grows from, so it read UP for a bend that goes away
# from the face the sheet shows on seven of a project's nine formed parts.
# Measuring it instead covers only the FIRST bend of each chain: a sibling
# has already grown the bounding box, so 16 of that project's 25 bends could
# not be established and fell back to the very flag being replaced. A column
# that is right two thirds of the time, with nothing on the sheet to say
# which rows those are, is worse than no column: a formed part bent the
# wrong way is scrap. The fold directions are in the folded views the sheet
# already draws and in the STEP that ships with it, and `toward` is still
# recorded per bend for whatever can establish the rest.
BEND_HEADERS = ("NO.", "ANGLE", "IN. R", "FLANGE")
# a bend table may drop a step smaller than the notes before it gives up:
# it is a handful of numbers, and losing it loses the bend spec entirely
BEND_TABLE_HEIGHTS = (3.0, 2.5, 2.0, 1.8)


def bend_rows(part):
    """One row per modelled bend, in the order the part is formed.

    There is no DIR column: see BEND_HEADERS for why the pipeline will
    not print a fold direction it cannot establish for every row."""
    fp = part.get("flat_pattern") or {}
    rows = []
    for i, b in enumerate(fp.get("bends", []), start=1):
        rows.append((str(i),
                     f"{b['angle_deg']:g}%%d",
                     f"R{b['radius_mm']:g}",
                     f"{b['length_mm']:g}"))
    return rows


def place_table(ctx, layout, title, headers, rows, rows_h, label,
                heights=BEND_TABLE_HEIGHTS):
    """A ruled table in the sheet's leftover space.

    Placed by the same lowest-free-band search the notes block uses,
    because the two blocks compete for the same leftover sheet, and shrunk
    through `heights` until it fits — never below the smallest, which is
    the legibility floor, so a table that cannot fit FAILS the sheet
    instead of printing text nobody can read.
    """
    if not rows:
        return []
    ax0, ay0, ax1, ay1 = ctx.draw_area
    y_floor = ay0 + rows_h + ctx.mm(2.0)
    ncol = len(headers)
    for hmm in heights:
        h = ctx.mm(hmm)
        pad = 0.5 * h
        body = [headers] + rows
        cols = [max(mw.glyph_ink_w(r[c], h) for r in body) + 2 * pad
                for c in range(ncol)]
        width = max(sum(cols), mw.glyph_ink_w(title, h) + 2 * pad)
        rh = h + 2 * pad
        cols[-1] += width - sum(cols)
        height = rh * (len(rows) + 1) + 1.7 * h      # grid + title line
        if width > ax1 - ax0 - ctx.mm(6.0) or height > ay1 - y_floor:
            continue
        spot = _lowest_free(ctx, layout, width, height, y_floor)
        if spot is None:
            continue
        layout.claim(spot, label)
        x0, y0 = spot[0], spot[1]
        top = y0 + rh * (len(rows) + 1)
        # the title's baseline 0.6 h over the grid's top rule, its caps
        # inside the claim: a bottom-attached line sits ON its anchor
        # (MusaCAD bdf02a5), so the anchor IS that baseline (issue #87)
        out = [mw.mtext(mw.mtext_anchor_for_ink((x0, top + 0.6 * h), h,
                                                attach=6),
                        title, h, attach=6)]
        for k in range(len(rows) + 2):               # horizontal rules
            yy = top - k * rh
            out.append(mw.line((x0, yy), (x0 + width, yy)))
        xx = x0
        for c, w in enumerate(cols):                 # vertical rules
            out.append(mw.line((xx, y0), (xx, top)))
            xx += w
        out.append(mw.line((xx, y0), (xx, top)))
        for r, row in enumerate(body):
            cy = top - (r + 0.5) * rh
            xx = x0
            for c, w in enumerate(cols):
                out.append(mw.cell_text((xx + w / 2, cy), row[c], h))
                xx += w
        return out
    layout.unresolved.append(label)
    return []


def place_bend_table(ctx, layout, part, rows_h):
    """BEND TABLE for a sheet-metal sheet, as a real ruled grid.

    The numbers are the model's own bend inputs, not measurements off the
    folded solid, so the table states what was designed.
    """
    # the blank size is dimensioned on the view and the thickness is in the
    # title block, so the caption stays short and the table stays narrow
    return place_table(ctx, layout, "BEND TABLE", BEND_HEADERS,
                       bend_rows(part), rows_h, "bend-table")


def variant_rows(part) -> tuple:
    """(title, headers, rows) of a tabulated drawing's variants table."""
    spec = part.get("variants") or {}
    cols = [str(c) for c in spec.get("columns") or []]
    rows = [[str(v) for v in row] for row in spec.get("rows") or []]
    return (str(spec.get("title", "VARIANTS")), tuple(cols), rows)


def place_variants_table(ctx, layout, part, rows_h):
    """The table of a TABULATED drawing (issue #11): one row per variant,
    giving the letter dimension's value for each, with its own mark and
    quantity. One sheet then covers a family that differs in one size."""
    title, headers, rows = variant_rows(part)
    if not rows:
        return []
    return place_table(ctx, layout, title, headers, rows, rows_h,
                       "variants-table")


def _lowest_free(ctx, layout, width, height, y_floor):
    """Lowest, then leftmost, free rectangle of this size in the drawing
    area — the same search rule the notes block uses.

    The band between the furniture first, then the whole sheet (issue
    #28): `y_floor` keeps the block above the parts rows, which only the
    band has, and in the sheet's own area the rows are a claim like
    everything else."""
    step = ctx.mm(4.0)
    for area in ctx.areas:
        ax0, ay0, ax1, ay1 = area
        floor = y_floor if area == ctx.draw_area else ay0 + ctx.mm(3.0)
        ny = int((ay1 - ctx.mm(3.0) - height - floor) / step)
        nx = int((ax1 - ctx.mm(3.0) - width - ax0 - ctx.mm(3.0)) / step)
        for j in range(max(0, ny) + 1):
            yy = floor + j * step
            xs = [ax0 + ctx.mm(3.0), ax1 - width - ctx.mm(3.0)]
            xs += [ax0 + ctx.mm(3.0) + k * step
                   for k in range(1, max(0, nx) + 1)]
            for xx in xs:
                r = (xx, yy, xx + width, yy + height)
                if layout.inside(r) and not layout.collides(r):
                    return r
    return None


def _poly_seg_clear(poly, a, b, clr):
    """True if segment a-b stays at least `clr` away from convex polygon."""
    def inside(p):
        sgn = 0
        for i in range(len(poly)):
            q0, q1 = poly[i], poly[(i + 1) % len(poly)]
            c = (q1[0] - q0[0]) * (p[1] - q0[1]) - (q1[1] - q0[1]) * (p[0] - q0[0])
            s = 1 if c > 0 else -1 if c < 0 else 0
            if s and sgn and s != sgn:
                return False
            sgn = sgn or s
        return True
    if inside(a) or inside(b):
        return False
    edges = list(zip(poly, poly[1:] + poly[:1]))
    for q0, q1 in edges:
        if min(_seg_pt_dist(a, b, q0), _seg_pt_dist(q0, q1, a),
               _seg_pt_dist(q0, q1, b)) < clr:
            return False
        # proper crossing
        d1 = (b[0] - a[0]) * (q0[1] - a[1]) - (b[1] - a[1]) * (q0[0] - a[0])
        d2 = (b[0] - a[0]) * (q1[1] - a[1]) - (b[1] - a[1]) * (q1[0] - a[0])
        d3 = (q1[0] - q0[0]) * (a[1] - q0[1]) - (q1[1] - q0[1]) * (a[0] - q0[0])
        d4 = (q1[0] - q0[0]) * (b[1] - q0[1]) - (q1[1] - q0[1]) * (b[0] - q0[0])
        if d1 * d2 < 0 and d3 * d4 < 0:
            return False
    return True


def place_angle_refs(ctx, layout, spec, view_jobs, offs, geom):
    """Angular reference for a less technical vendor (manifest "angle_refs"):
      "rays":  [{"angle": deg, "r0": .., "r1": .., "text": "30%%d"}] -- a
               centre line from r0 to r1 through each feature, labelled at
               its outer end ALONG the ray; the label walks outward until it
               clears the drawn geometry and every claimed annotation;
      "zero":  {"at": [x, y], "text": "0%%d REF"} -- the datum direction;
      "ccw":   {"r": .., "a0": deg, "a1": deg, "at": [x, y],
                "lines": ["ANGLES CCW", ...]} -- direction arc + arrowhead.
    All coordinates are the view's model coordinates (mm, full size)."""
    if not spec:
        return []
    view = spec.get("view", "front")
    if view not in view_jobs:
        layout.unresolved.append(f"angle-refs-noview-{view}")
        return []
    ox, oy = offs[view]
    h = ctx.mm(2.5)
    clr = ctx.mm(INK_CLEAR + 0.4)
    gap = ctx.mm(1.2)
    recs = []

    def free(poly, ignore=("view",)):
        xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
        bb = (min(xs), min(ys), max(xs), max(ys))
        if not layout.inside(bb) or layout.collides(bb, ignore=ignore):
            return None
        if all(_poly_seg_clear(poly, a, b, clr) for a, b in geom):
            return bb
        return None

    for ray in spec.get("rays", []):
        th = math.radians(ray["angle"])
        u = (math.cos(th), math.sin(th))
        flip = math.cos(th) < -1e-9 or (abs(math.cos(th)) <= 1e-9 and u[1] < 0)
        d = (-u[0], -u[1]) if flip else u          # reading direction
        n = (-d[1], d[0])                           # reading "up"
        s = ray["text"]
        w = mw.text_w(s, h)
        placed = None
        r_t = ray["r1"]
        while r_t <= ray["r1"] + 60.0:
            p_in = (ox + u[0] * r_t, oy + u[1] * r_t)
            p_out = (p_in[0] + u[0] * (gap + w), p_in[1] + u[1] * (gap + w))
            a = (p_in[0] + u[0] * gap, p_in[1] + u[1] * gap)
            start = p_out if flip else a
            base = (start[0] - n[0] * h * 0.5, start[1] - n[1] * h * 0.5)
            poly = [base, (base[0] + d[0] * w, base[1] + d[1] * w),
                    (base[0] + d[0] * w + n[0] * h, base[1] + d[1] * w + n[1] * h),
                    (base[0] + n[0] * h, base[1] + n[1] * h)]
            bb = free(poly)
            if bb is not None:
                placed = (r_t, base)
                layout.claim(bb, f"angle-{s}")
                break
            r_t += 2.0
        if placed is None:
            layout.unresolved.append(f"angle-ray-{s}")
            continue
        r_t, base = placed
        recs.append(mw.line((ox + u[0] * ray["r0"], oy + u[1] * ray["r0"]),
                            (ox + u[0] * r_t, oy + u[1] * r_t), P_CUTLINE))
        recs.append(mw.text(base, s, h,
                            rotation=math.atan2(d[1], d[0]), props=mw.P_ANNO))

    z = spec.get("zero")
    if z:
        s = z["text"]
        w = mw.text_w(s, h)
        base = (ox + z["at"][0], oy + z["at"][1])
        poly = [base, (base[0] + w, base[1]), (base[0] + w, base[1] + h),
                (base[0], base[1] + h)]
        # the datum label rides beside the cutting-plane line on purpose:
        # its coarse claim box is skipped, the exact ink clearance still holds
        bb = free(poly, ignore=("view", "line"))
        if bb is None:
            layout.unresolved.append("angle-zero-ref")
        else:
            layout.claim(bb, "angle-zero-ref")
            recs.append(mw.text(base, s, h, props=mw.P_ANNO))

    c = spec.get("ccw")
    if c:
        a0, a1 = math.radians(c["a0"]), math.radians(c["a1"])
        recs.append(mw.arc((ox, oy), c["r"], a0, a1, mw.P_ANNO))
        tip = (ox + c["r"] * math.cos(a1), oy + c["r"] * math.sin(a1))
        hatch = arrowhead(tip, (-math.sin(a1), math.cos(a1)), ctx.mm(2.5))
        recs.append(hatch.replace(mw.P, mw.P_ANNO) if mw.P in hatch else hatch)
        lines = c.get("lines", [])
        lh = 1.55 * h
        x0, y0 = ox + c["at"][0], oy + c["at"][1]
        ws = max(mw.text_w(t, h) for t in lines) if lines else 0
        poly = [(x0 - ws / 2, y0 - lh * (len(lines) - 1)), (x0 + ws / 2, y0 - lh * (len(lines) - 1)),
                (x0 + ws / 2, y0 + h), (x0 - ws / 2, y0 + h)]
        bb = free(poly)
        if bb is None:
            layout.unresolved.append("angle-ccw-note")
        else:
            layout.claim(bb, "angle-ccw-note")
            for i, t in enumerate(lines):
                recs.append(mw.text((x0, y0 - i * lh), t, h, justify=1,
                                    props=mw.P_ANNO))
    return recs


def arrowhead(tip, direction, size, props=mw.P):
    """Filled triangle as a SOLID hatch (plot arrows for the cutting plane).

    `props` defaults to the drawing's own ink, which is right for the cutting
    plane's sight arrows. An ANNOTATION's arrowhead must carry that
    annotation's props: a feature-control frame's leader was magenta and its
    arrowhead black, because this took no props at all."""
    dx, dy = direction
    ln = math.hypot(dx, dy) or 1.0
    dx, dy = dx / ln, dy / ln
    px, py = -dy, dx
    b = (tip[0] - dx * size, tip[1] - dy * size)
    p1 = (b[0] + px * size * 0.35, b[1] + py * size * 0.35)
    p2 = (b[0] - px * size * 0.35, b[1] - py * size * 0.35)
    return mw.hatch([[tip, p1, p2]], "SOLID", props=props)


class _ClaimProbe:
    """A stand-in for Layout that records what a routine WOULD claim and
    draws nothing (issues #56, #62).

    The cutting plane is drawn AFTER the pictorial box and the detail
    islands are placed, so when they looked for room the plane's
    overshoot, its sight arrows and its letters were not on the sheet
    yet: the box went to the top left of the drawing area, over the "A"
    the plane had yet to draw, and the stamped image — which is opaque —
    printed over the letter. Running cutting_plane against this probe
    asks it where its ink will be, without duplicating a line of its
    geometry."""

    def __init__(self):
        self.rects: list = []
        self.keep_off: list = []
        self.labels: list = []

    def claim(self, r, label, kind="anno"):
        # the MARKS, not the cut line: the line is ink the sheet draws
        # across the view and the island has always been placed clear of
        # the views themselves, while the arrows and the letters stand
        # OUTSIDE the outline, which is exactly where room is looked for
        if str(label).startswith(("cutarrow-", "cutlabel-")):
            self.rects.append((r[0], r[1], r[2], r[3]))


def cut_view_frac(spec, front_view, projection) -> float:
    """Where along the view the cutting plane goes, in the VIEW's own
    axis: the manifest states it in the world axis, and the view flips it
    when the shared axis vector points down a negative world direction."""
    frac = (spec or {}).get("offset_frac", 0.5)
    d, u = VIEW_DIRS[front_view]
    axis_vec = u if projection == "below" else cross(d, u)
    return 1.0 - frac if sum(axis_vec) < 0 else frac


def cutting_plane_zones(ctx, front_job, f_off, label="A",
                        projection="below", frac=0.5, half=None) -> list:
    """The rects cutting_plane will claim — its line band, its sight
    arrows and its letters — before any of it is drawn (issues #56, #62).

    Handed to pictorial_box and place_detail_view as `zones`, so neither
    takes a spot the section's own name is about to stand in."""
    probe = _ClaimProbe()
    cutting_plane(ctx, probe, front_job, f_off, label, projection, frac,
                  half)
    return probe.rects


# what the cutting plane's line is called among the ink to keep off: no
# "arrow" in it, since that is what makes a row one no balloon may have
CUT_LINE_INK = "the cutting plane's line"


def cutting_plane(ctx, layout, front_job, f_off, label, projection="below",
                  frac=0.5, half=None):
    """ISO-style cutting plane: Center-linetype line across the view with
    THICK end strokes along the line (both ends OUTSIDE the view outline),
    a thick arrow at each end pointing in the viewing direction, and the
    letter beside each arrowhead. Sight matches section_job (third-angle:
    away from the placed section view); flip both together for first-angle.

    A HALF SECTION's plane runs HALF WAY across the view (issue #65):
    from the outer edge of the half that is cut to the article's own
    centre line, with one end stroke, one sight arrow and one letter, at
    the outer end (ASME Y14.3 / ISO 128-50). When the symmetry plane is
    parallel to this view's screen it appears here as an area and not as
    a line, so the plane is drawn full length as it always was.

    Every stroke is claimed: the arrow/label zones as "anno", and the cut
    LINE ITSELF as "line" ink — it is the heaviest line on the sheet and a
    leader routed along it disappears underneath it (round-5 QA, sheet 02).
    Returns (records, segments): the segments join the sheet's view geometry
    so no dimension's extension line may be drawn along the cut line."""
    mn, mx = front_job["bounds"]
    ox, oy = f_off
    # line overshoot beyond the view outline
    ext = ctx.mm(layout_check.CUT_OVERSHOOT_MM)
    end = ctx.mm(6.0)        # thick end-stroke length along the line
    shaft = ctx.mm(7.0)      # arrow shaft length
    asz = ctx.mm(4.0)        # solid arrowhead length
    h = ctx.mm(4.0)          # letter height
    band = ctx.mm(1.0)       # half-width claimed around the cut line
    recs = []
    side = half_cut_side(projection, half)
    if projection == "below":                # horizontal line, sight up
        y = mn[1] + (mx[1] - mn[1]) * frac + oy
        x0, x1 = mn[0] + ox - ext, mx[0] + ox + ext
        ends = (x0, x1)
        if side:                             # half section: stop at the axis
            mid = (mn[0] + mx[0]) / 2.0 + ox
            ends = (x1,) if side > 0 else (x0,)
            x0, x1 = (mid, x1) if side > 0 else (x0, mid)
        recs = [mw.line((x0, y), (x1, y), P_CUTLINE)]
        recs += [mw.line((xa, y), (xa + end, y), P_THICK) if xa == x0
                 else mw.line((xa - end, y), (xa, y), P_THICK)
                 for xa in ends]
        layout.claim((x0, y - band, x1, y + band), f"cutline-{label}", "line")
        segs, arrows = [((x0, y), (x1, y))], []
        for xa in ends:
            tpos = (xa + mw.MC_DX * h, y + shaft + asz + ctx.mm(1.5))
            recs += [mw.line((xa, y), (xa, y + shaft), P_THICK),
                     arrowhead((xa, y + shaft + asz), (0, 1), asz),
                     mw.mtext(tpos, label, h, attach=7)]
            arrows.append(((xa, y), (xa, y + shaft + asz)))
            layout.keep_off.append(((xa, y), (xa, y + shaft + asz),
                                    "the cutting plane's sight arrow"))
            # ... and the line it stands on, as far as the outline: past
            # the view that is nobody's ink but the plane's, and a leader
            # ran across the end stroke beside the arrow (issue #34)
            layout.keep_off.append(
                ((xa, y), (xa + ext if xa < mn[0] + ox else xa - ext, y),
                 CUT_LINE_INK))
            layout.claim((xa - band, y, xa + band, y + shaft + asz),
                         f"cutarrow-{label}", "line")
            ink = mw.mtext_ink(tpos, [label], h, attach=7)
            layout.claim((min(ink[0], xa - asz / 2), y - ctx.mm(1.0),
                          max(ink[2], xa + asz / 2), ink[3]),
                         f"cutlabel-{label}")
            layout.labels.append((ink, label))
    else:                                    # vertical line, sight sideways
        adx = -1 if projection == "right" else 1
        x = mn[0] + (mx[0] - mn[0]) * frac + ox
        y0, y1 = mn[1] + oy - ext, mx[1] + oy + ext
        ends = ((y0, -1), (y1, 1))
        if side:                             # half section: stop at the axis
            mid = (mn[1] + mx[1]) / 2.0 + oy
            ends = ((y1, 1),) if side > 0 else ((y0, -1),)
            y0, y1 = (mid, y1) if side > 0 else (y0, mid)
        recs = [mw.line((x, y0), (x, y1), P_CUTLINE)]
        recs += [mw.line((x, ya), (x, ya + end), P_THICK) if ya == y0
                 else mw.line((x, ya - end), (x, ya), P_THICK)
                 for ya, _s in ends]
        layout.claim((x - band, y0, x + band, y1), f"cutline-{label}", "line")
        segs, arrows = [((x, y0), (x, y1))], []
        for ya, side in ends:
            tpos = (x + adx * shaft, ya + side * ctx.mm(2.5))
            attach = 1 if side < 0 else 7
            recs += [mw.line((x, ya), (x + adx * shaft, ya), P_THICK),
                     arrowhead((x + adx * (shaft + asz), ya), (adx, 0), asz),
                     mw.mtext(tpos, label, h, attach=attach)]
            arrows.append(((x, ya), (x + adx * (shaft + asz), ya)))
            layout.keep_off.append(((x, ya),
                                    (x + adx * (shaft + asz), ya),
                                    "the cutting plane's sight arrow"))
            layout.keep_off.append(((x, ya), (x, ya - side * ext),
                                    CUT_LINE_INK))          # (issue #34)
            xr = sorted((x, x + adx * (shaft + asz)))
            layout.claim((xr[0], ya - band, xr[1], ya + band),
                         f"cutarrow-{label}", "line")
            ink = mw.mtext_ink(tpos, [label], h, attach=attach)
            layout.claim((min(xr[0], ink[0]), min(ink[1], ya - asz / 2),
                          max(xr[1], ink[2]), max(ink[3], ya + asz / 2)),
                         f"cutlabel-{label}")
            layout.labels.append((ink, label))
    return recs, segs, arrows


# A line within this of the split, in the view's own millimetres, IS the
# split: the cut piece's planar face lands there exactly.
SPLIT_EPS = 1e-4


def split_axis(sec_job):
    """(axis, coordinate) of a half section's split in view coordinates,
    or None for a full section."""
    hs = sec_job.get("half_split") if sec_job else None
    if not hs:
        return None
    nx, ny = hs["normal"]
    ax = 0 if abs(nx) >= abs(ny) else 1
    return ax, hs["point"][ax]


def _strip_split_prims(prims, ax, at):
    """`prims` with every line lying ON the split taken out. A polyline is
    cut into the runs that survive."""
    def on(q):
        return abs(q[ax] - at) <= SPLIT_EPS

    out = []
    for pr in prims:
        if pr["t"] == "seg":
            if not (on(pr["a"]) and on(pr["b"])):
                out.append(pr)
            continue
        if pr["t"] != "poly":
            out.append(pr)                     # a circle lies on no line
            continue
        run = []
        for a, b in zip(pr["pts"], pr["pts"][1:]):
            if on(a) and on(b):
                if len(run) >= 2:
                    out.append({"t": "poly", "pts": run})
                run = []
            else:
                run = (run or [list(a)]) + [list(b)]
        if len(run) >= 2:
            out.append({"t": "poly", "pts": run})
    return out


def strip_split_ink(sec_job):
    """Take the view's own OUTLINE off the split of a half section.

    The cut piece has a real planar face where the plane of symmetry is,
    so the projection draws a continuous outline down the middle of the
    view — and ISO 128-50 divides the cut half from the outside half
    with a thin CHAIN line, not with an outline: a solid line there reads
    as an edge the part does not have, and the chain line drawn over it
    would be invisible under the heavier stroke.

    It comes out of the view's ink AND of each instance's own edges, so
    no balloon lands on ink the sheet no longer draws (issue #45's rule).
    A full section is returned untouched, byte for byte."""
    sa = split_axis(sec_job)
    if sa is None:
        return sec_job
    ax, at = sa
    for key in ("visible", "hidden"):
        if sec_job.get(key):
            sec_job[key] = _strip_split_prims(sec_job[key], ax, at)
    for inst in sec_job.get("instances") or []:
        if inst.get("edges"):
            inst["edges"] = _strip_split_prims(inst["edges"], ax, at)
    return sec_job


def half_split_line(ctx, layout, sec_job, s_off, label="A"):
    """(records, segments) — the split of a HALF SECTION (issue #65).

    The cut half and the outside half are one view of one part, so ISO
    128-50 draws no outline between them: what divides them is the
    article's own CENTRE line, a thin chain line along the symmetry
    plane, which is also what tells the reader the two halves are
    halves. fc_project reports where that plane fell in the view's own
    coordinates (`half_split`), so the line and the material it divides
    can never disagree.

    Returns ([], []) for a full section, byte for byte as before."""
    hs = sec_job.get("half_split")
    if not hs:
        return [], []
    mn, mx = sec_job["bounds"]
    ox, oy = s_off
    nx, ny = hs["normal"]
    px, py = hs["point"]
    ext = ctx.mm(2.0)                  # the usual centre-line overshoot
    band = ctx.mm(1.0)
    if abs(nx) >= abs(ny):                       # the split stands upright
        x = px + ox
        a, b = (x, mn[1] + oy - ext), (x, mx[1] + oy + ext)
        rect = (x - band, a[1], x + band, b[1])
    else:                                        # ...or lies across
        y = py + oy
        a, b = (mn[0] + ox - ext, y), (mx[0] + ox + ext, y)
        rect = (a[0], y - band, b[0], y + band)
    layout.claim(rect, f"halfsplit-{label}", "line")
    return [mw.line(a, b, P_CUTLINE)], [(a, b)]


# ------------------------------------------------------------ hatch pitch
# ANSI31 is one family of 45%%d lines whose perpendicular spacing is 0.125
# pattern units, so a HATCH written at scale ctx.mm(25.4) prints its lines
# 3.175 mm apart whatever the sheet scale.
ANSI31_PITCH_MM = 3.175
# ...and no closer than this, however small the region: below it the lines
# read as a smear rather than as hatch.
HATCH_PITCH_FLOOR_MM = 1.2


def hatch_fit(ctx, loop, spacing: float = 1.0, angle: float = 0.0):
    """(spacing, solid) — the ANSI31 spacing a cut region can hold.

    A region smaller than its own hatch pitch prints as an EMPTY OUTLINE
    (issue #55): a section plane crossing a radial M4 screw cuts a 4 mm
    disc, which at 1:2 is 2 mm on paper against a 3.2 mm pitch, and the
    plotted section showed a plain ring that reads as a bore — with the
    balloon's own dot (ISO 6433) sitting inside what looks like a hole.
    So the pitch is HALVED until the region holds a couple of lines,
    down to a floor where hatch stops reading as hatch; halving keeps
    the six styles apart (1.0 and 1.6 become 0.5 and 0.8), which is what
    tells two parts that meet in the cut from each other. A region that
    cannot hold even one line at the floor — a sliver lying along the
    lines — is filled SOLID instead, as a thin cut is.

    A region that already holds two lines is untouched, so every section
    drawn before this one draws exactly as it did."""
    floor = ctx.mm(HATCH_PITCH_FLOOR_MM)
    pitch = ctx.mm(ANSI31_PITCH_MM) * spacing
    while mw.hatch_lines_in(loop, pitch, angle) < 2 and pitch / 2.0 >= floor:
        spacing /= 2.0
        pitch /= 2.0
    return spacing, mw.hatch_lines_in(loop, pitch, angle) < 1


def section_hatches(ctx, sec_job, s_off):
    """One HATCH per material region: outer loop + hole islands, ANSI31.
    Nesting is resolved in fc_project (Shape.slice + containment depth)."""
    ox, oy = s_off
    recs = []
    for g in sec_job.get("hatch_groups", []):
        shifted = [[(x + ox, y + oy) for x, y in g["outer"]]]
        shifted += [[(x + ox, y + oy) for x, y in hole]
                    for hole in g["holes"]]
        # ANSI31 spacing is 0.125 units (inch-based pattern): x25.4 gives
        # 3.175 mm printed spacing at any sheet scale — closer on a
        # region too small to hold a line at that pitch (issue #55)
        spacing, solid = hatch_fit(ctx, shifted[0])
        recs.append(mw.hatch(shifted, "SOLID") if solid else
                    mw.hatch(shifted, "ANSI31",
                             scale=ctx.mm(25.4) * spacing))
    return recs


def prim_segments(prims, off=(0.0, 0.0)):
    """Projected primitives -> flat list of world-space segments."""
    ox, oy = off
    segs = []
    for pr in prims:
        t = pr["t"]
        if t == "seg":
            segs.append(((pr["a"][0] + ox, pr["a"][1] + oy),
                         (pr["b"][0] + ox, pr["b"][1] + oy)))
        elif t in ("poly", "fill"):
            pts = [(x + ox, y + oy) for x, y in pr["pts"]]
            if t == "fill" and pts and pts[0] != pts[-1]:
                pts = pts + [pts[0]]
            segs += list(zip(pts, pts[1:]))
        elif t in ("circle", "arc"):
            a0, a1 = (0.0, 2 * math.pi) if t == "circle" \
                else (pr["a0"], pr["a1"])
            n = max(8, int(abs(a1 - a0) * pr["r"] / 2.0))
            pts = [(pr["c"][0] + ox + pr["r"] * math.cos(a0 + (a1 - a0) * i / n),
                    pr["c"][1] + oy + pr["r"] * math.sin(a0 + (a1 - a0) * i / n))
                   for i in range(n + 1)]
            segs += list(zip(pts, pts[1:]))
    return segs


def _cells_of(segs, cell):
    """Grid cells any of these segments passes through (walked, not bboxed)."""
    out = set()
    for a, b in segs:
        n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / (cell * 0.5)))
        for i in range(n + 1):
            f = i / n
            out.add((int((a[0] + (b[0] - a[0]) * f) // cell),
                     int((a[1] + (b[1] - a[1]) * f) // cell)))
    return out


BALLOON_DOT_INSET_MM = 0.9      # how far inside its own cut area a dot
                                # terminator sits, printed


FAN_SETTLE_ROUNDS = 5           # how many arrangements of one fan are
                                # drawn before the best is kept
OWN_INK_CELL_MM = 0.4           # printed: how near a view's ink must run
                                # to an instance's own edge to BE it


def draws_own_ink(ctx, job, k, cell_mm=OWN_INK_CELL_MM) -> bool:
    """Does this view draw any ink that lies on instance `k`'s own edges?

    `own_ink_spot` asks the harder question a balloon's arrow needs — ink
    that is this part's and NO OTHER's — and a part drawn only along an
    edge it shares with its neighbour fails that while still being drawn.
    This asks only whether the part is ON THE SHEET at all, which is what
    its table row claims (issue #49)."""
    insts = job.get("instances", []) if job else []
    if k is None or k >= len(insts):
        return False
    own = prim_segments(insts[k].get("edges", []))
    if not own:
        return False               # the cut removed it, or it has no edges
    cell = ctx.mm(cell_mm)
    own_cells = _cells_of(own, cell)
    for a, b in prim_segments(job.get("visible") or []):
        n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / (cell * 0.5)))
        for i in range(n + 1):
            f = i / n
            c = (int((a[0] + (b[0] - a[0]) * f) // cell),
                 int((a[1] + (b[1] - a[1]) * f) // cell))
            if c in own_cells:
                return True
    return False


def parts_with_no_ink(ctx, views, id_by_path, wanted) -> list:
    """The part numbers in `wanted` that NO view on this sheet draws any
    ink of (issue #49).

    A section that fails to cut the material in front of a part draws it
    not at all — no outline, no cut face — and the table then lists a part
    the drawing does not show anywhere. Asked per P.NO. and over every
    view, because a balloon and a table row are per P.NO. and a part shown
    in any one view is shown: four identical pins round an axis share one
    number, three of them are removed by the cut or hidden behind the
    shell, and the one the cut passes through is the drawing of all four.
    A part with no instance in any view is not asked about — nothing was
    projected for it, which balloon_plan reports on its own."""
    out = []
    for pid in wanted:
        seen = drawn = False
        for job in views.values():
            for k, inst in enumerate((job or {}).get("instances") or []):
                if id_by_path.get(inst["name"]) != str(pid):
                    continue
                seen = True
                if draws_own_ink(ctx, job, k):
                    drawn = True
                    break
            if drawn:
                break
        if seen and not drawn:
            out.append(str(pid))
    return out


def cut_area_spots(ctx, job, off, name):
    """Points well inside this instance's OWN cut area, as (x, y) in sheet
    coordinates (issue #32).

    A part closed in on every side — a thin tube against the bore around
    it and the shaft inside it — draws no edge of its own, and a balloon
    has nowhere to put its arrow. In a SECTION it still has an area of its
    own: the hatch groups carry the instance they were cut from. ISO 6433
    ends such a leader with a DOT inside the outline, which is what the
    sheet draws.

    The candidates are a grid over each group, inside the outer loop and
    outside every island, kept by how far they stand from the boundary:
    the dot's own clearance where the area is wide enough for it, and
    otherwise the DEEPEST points the area has. A cut 0.3 mm thick holds
    no point a millimetre clear of its walls, and that thin tube is
    exactly the part this fallback exists for — the dot is centred in
    its own hatching and says which part it means, which is what the
    reader needs. Measured once per view and kept on the job: the fan
    asks for a landing many times over."""
    cache = job.setdefault("_cut_spots", {})
    key = (name, round(off[0], 6), round(off[1], 6))
    if key in cache:
        return cache[key]
    inset = ctx.mm(BALLOON_DOT_INSET_MM)
    out: list = []
    deepest: list = []           # (clearance, point), when none is clear
    wall_areas: list = []        # (outer, holes, edges) per area (#98)
    for g in job.get("hatch_groups", []):
        if g.get("instance") != name:
            continue
        outer = [(x + off[0], y + off[1]) for x, y in g["outer"]]
        holes = [[(x + off[0], y + off[1]) for x, y in h]
                 for h in g.get("holes", [])]
        edges = [(outer[i], outer[(i + 1) % len(outer)])
                 for i in range(len(outer))]
        for h in holes:
            edges += [(h[i], h[(i + 1) % len(h)]) for i in range(len(h))]
        wall_areas.append((outer, holes, edges))
        x0, y0, x1, y1 = _loop_rect(outer)
        # a grid fine enough to find the middle of a thin wall and coarse
        # enough to stay cheap: at least four rows across the narrow way,
        # never more than two dozen either way
        nx = min(24, max(4, int((x1 - x0) / inset)))
        ny = min(24, max(4, int((y1 - y0) / inset)))
        for i in range(nx + 1):
            for j in range(ny + 1):
                p = (x0 + (x1 - x0) * i / nx, y0 + (y1 - y0) * j / ny)
                if not _point_in_poly(outer, p):
                    continue
                if any(_point_in_poly(h, p) for h in holes):
                    continue
                clear = min(_seg_pt_dist(a, b, p) for a, b in edges)
                if clear >= inset:
                    out.append(p)
                elif clear > 0.0:
                    deepest.append((clear, p))
    if not out and wall_areas:
        # THE GRID CAN STEP OVER A WALL (issue #98): its pitch is taken
        # across the BOX, so a ring 0.27 mm wide in a 2.2 mm box has no
        # grid point in it but on its own outline — a dot there sits on
        # the boundary, or no dot at all. The middle of the wall is
        # found from the wall itself (wall_middle_spots) wherever the
        # grid did not get at least half as deep; a grid answer that did
        # is kept as it was.
        middle = wall_middle_spots(wall_areas)
        if middle:
            mid_best = max(c for c, _p in middle)
            if not deepest or (max(c for c, _p in deepest)
                               < mid_best * WALL_GRID_DEPTH_FRAC):
                deepest = middle
    if not out and deepest:
        best = max(c for c, _p in deepest)
        out = [p for c, p in deepest if c >= best * 0.8]
    cache[key] = out
    return out


WALL_GRID_DEPTH_FRAC = 0.5      # a grid point this deep, as a fraction of
                                # the wall's own middle, is kept (#98)
WALL_RAYS = 256                 # most edges a wall's middle is sought from


def wall_middle_spots(areas) -> list:
    """Points on the MIDDLE LINE of each cut area's walls, as (clearance,
    point) — the fallback cut_area_spots takes when its grid steps over a
    wall thinner than its pitch (issue #98).

    `areas` is [(outer, holes, edges)] in sheet coordinates. From the
    middle of every boundary edge a ray is cast square to it, into the
    area, to the first boundary it meets on the far side: halfway along
    is the middle of the wall there, however the wall runs — a ring, a
    slanting web, a wall along no grid row or column. Both ways are
    cast, since a loop's winding is not something the projection
    promises, and the way out of the area finds nothing inside it. Each
    point is kept only when it lies inside its area and off every
    island, and is measured as the grid's are, by its distance to the
    nearest edge."""
    out: list = []
    for outer, holes, edges in areas:
        # a ray from every edge is ample on a ring of a few hundred; a
        # loop of thousands is sampled evenly, so the cost stays bounded
        step = max(1, -(-len(edges) // WALL_RAYS))
        for a, b in edges[::step]:
            vx, vy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(vx, vy)
            if L <= 0.0:
                continue
            m = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
            eps = L * 1e-6
            for nx, ny in ((-vy / L, vx / L), (vy / L, -vx / L)):
                far = None
                for c, d in edges:
                    # its own edge, and anything behind it, is at t <= eps
                    t = _ray_hits_seg(m, (nx, ny), c, d)
                    if t is not None and t > eps and (far is None
                                                      or t < far):
                        far = t
                if far is None:
                    continue
                p = (m[0] + nx * far / 2.0, m[1] + ny * far / 2.0)
                if not _point_in_poly(outer, p):
                    continue
                if any(_point_in_poly(h, p) for h in holes):
                    continue
                clear = min(_seg_pt_dist(c, d, p) for c, d in edges)
                if clear > 0.0:
                    out.append((clear, p))
    return out


def _ray_hits_seg(o, d, a, b):
    """How far along the line o + t*d (d a unit vector) it meets segment
    a-b — negative behind o — or None where it does not."""
    sx, sy = b[0] - a[0], b[1] - a[1]
    den = d[0] * sy - d[1] * sx
    if abs(den) < 1e-15:
        return None                     # parallel
    qx, qy = a[0] - o[0], a[1] - o[1]
    u = (qx * d[1] - qy * d[0]) / den
    if u < 0.0 or u > 1.0:
        return None
    return (qx * sy - qy * sx) / den


def uncut_local_lever(job, k) -> str:
    """The lever for a balloon a LOCAL SECTION was meant to give a cut of
    its own, where that section's plane does not pass through the part
    inside the region (issue #98). The plain fault told the reader to cut
    the part with a local section, which it already had: what has to
    change is the depth. "" for any other view, or a part the section
    does cut."""
    spec = job.get("local_spec")
    if spec is None:
        return ""
    name = job.get("instances", [])[k].get("name")
    if any(g.get("instance") == name for g in job.get("hatch_groups", [])):
        return ""
    label = spec.get("label", "S")
    return (f" — the local section {label} does not cut it: its plane, at "
            f"depth_frac {float(spec.get('depth_frac', 0.5)):g}, passes in "
            "front of or behind the part inside the region, so the part is "
            "drawn as the edges it shares with its neighbours. Set that "
            "section's `depth_frac` so the plane passes through the part, "
            "draw the region as a detail view, or list the part in the "
            'table with no balloon ("not_shown") and say in a fab note '
            "where it goes")


def balloon_landing(ctx, asm_job, off, k, knee):
    """Where balloon k's arrow lands — the point alone, for the orderings
    that only need to know where the fan points (balloons_land says what
    kind of terminator it is)."""
    return balloons_land(ctx, asm_job, off, k, knee)[0]


BALLOON_INK_CELL_MM = 0.8       # ink within a cell of another part's is
BALLOON_FINE_CELL_MM = 0.25     # not this part's alone; the second pass
                                # asks the same question a quarter of a
                                # millimetre at a time


# how far a balloon's arrow lands from an arrow already on the sheet
BALLOON_OFF_ARROW_MM = 4.0


def own_ink_spot(ctx, asm_job, off, k, knee, cell_mm):
    """own_ink_near, keeping off the arrows already down (issue #89): the
    part's nearest corner is often the very spot a callout names, and two
    arrows in one place say nothing about which is which. `_busy` on the
    view is where those land; a part with no ink anywhere else keeps the
    spot it had.

    `_land_side` says which side of the cutting plane's line this part
    is to be named on, where its knee is (issue #34): a shell's other
    edge is the same shell."""
    busy = asm_job.get("_busy") or ()
    side = (asm_job.get("_land_side") or {}).get(k)
    if side:
        spot = own_ink_near(ctx, asm_job, off, k, knee, cell_mm, busy, side)
        if spot is not None:
            return spot
    if busy:
        spot = own_ink_near(ctx, asm_job, off, k, knee, cell_mm, busy)
        if spot is not None:
            return spot
    return own_ink_near(ctx, asm_job, off, k, knee, cell_mm)


def own_ink_points(ctx, asm_job, off, k, cell_mm) -> list:
    """The points of ASSEMBLY-VISIBLE ink that lie on instance k's own
    projected edges and NOT within a cell of any other instance's — the
    ink that is this part and nothing else, to the tolerance `cell_mm`
    states. Worked out once per view and kept on the job, as
    cut_area_spots is: it does not depend on the knee, and a fan asks for
    a landing thousands of times over (issue #89)."""
    cache = asm_job.setdefault("_own_ink", {})
    key = (k, round(off[0], 6), round(off[1], 6), cell_mm, ctx.mm(1.0))
    if key in cache:
        return cache[key]
    insts = asm_job.get("instances", [])
    out: list = []
    own = prim_segments(insts[k].get("edges", []), off)
    if own:
        cell = ctx.mm(cell_mm)
        own_cells = _cells_of(own, cell)
        other_cells = set()
        for j, inst in enumerate(insts):
            if j != k:
                other_cells |= _cells_of(prim_segments(
                    inst.get("edges", []), off), cell)
        for a, b in prim_segments(asm_job["visible"], off):
            n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / cell))
            for i in range(n + 1):
                f = i / n
                p = (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
                c = (int(p[0] // cell), int(p[1] // cell))
                if c not in own_cells:
                    continue
                if any((c[0] + dx, c[1] + dy) in other_cells
                       for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
                    continue                # shared/coincident edge
                out.append(p)
    cache[key] = out
    return out


def own_ink_near(ctx, asm_job, off, k, knee, cell_mm, busy=(), side=None):
    """The one of own_ink_points nearest `knee`, snapped onto the edge it
    is of, and clear of the arrows in `busy`; `side` is a line and the
    side of it to look on. None when the part draws no such ink."""
    best, bestd = None, None
    for p in own_ink_points(ctx, asm_job, off, k, cell_mm):
        d = math.hypot(p[0] - knee[0], p[1] - knee[1])
        if bestd is not None and d >= bestd:
            continue
        if any(math.dist(p, q) < ctx.mm(BALLOON_OFF_ARROW_MM)
               for q in busy):
            continue                        # another arrow lands here
        if side and side_of(side[0], p) != side[1]:
            continue                        # the cut line is in the way
        best, bestd = p, d
    if best is None:
        return None
    own = prim_segments(asm_job["instances"][k].get("edges", []), off)
    # snap exactly onto the owning edge
    snap, sd = best, None
    for a, b in own:
        vx, vy = b[0] - a[0], b[1] - a[1]
        L2 = vx * vx + vy * vy
        t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((best[0] - a[0]) * vx
                                                   + (best[1] - a[1]) * vy) / L2))
        q = (a[0] + t * vx, a[1] + t * vy)
        d = math.hypot(q[0] - best[0], q[1] - best[1])
        if sd is None or d < sd:
            snap, sd = q, d
    return snap


def balloons_land(ctx, asm_job, off, k, knee):
    """Where balloon k's terminator goes, and what KIND it is.

    First choice: ink that is instance k's own and no other's, a cell's
    width clear of every neighbour, nearest the knee so the leader is
    short ("edge").

    A part closed in on every side has no such ink. In a section it still
    has an AREA of its own, so the leader ends in a DOT inside it
    ("area", ISO 6433: a leader that ends within the outline of the thing
    it names ends in a dot). That is the one place on the sheet which is
    this part and nothing else.

    Failing that, the same ink test again at a quarter of a millimetre:
    a part whose own edge runs a hair from its neighbour's is still drawn
    there, and an arrow on it is a great deal better than the next
    fallback.

    And if the view draws nothing of this part at all, the landing is its
    own (shared) edge, or last of all the instance centre — which for a
    tube is its AXIS, a point inside the part through it. Both are
    reported by the caller as a fault naming the balloon (issue #32); the
    sheet used to take that centre in silence."""
    insts = asm_job.get("instances", [])
    own = prim_segments(insts[k].get("edges", []), off)
    if not own:
        c = insts[k]["center"]
        return (c[0] + off[0], c[1] + off[1]), "centre"
    spot = own_ink_spot(ctx, asm_job, off, k, knee, BALLOON_INK_CELL_MM)
    spots = cut_area_spots(ctx, asm_job, off, insts[k].get("name"))
    # A PART THE VIEW CUTS IS NAMED ON ITS CUT (issue #89): its own ink
    # beyond the plane — the corner of a step seen inside a bore — is
    # nobody else's, and a balloon that ended there named whatever the
    # reader took that corner for, with the part's own hatch beside it
    if spot is not None and (not spots or on_own_cut(
            asm_job, off, insts[k].get("name"), spot,
            ctx.mm(BALLOON_ON_CUT_MM))):
        return spot, "edge"
    if spots:
        return min(spots, key=lambda p: math.hypot(p[0] - knee[0],
                                                   p[1] - knee[1])), "area"
    spot = own_ink_spot(ctx, asm_job, off, k, knee, BALLOON_FINE_CELL_MM)
    if spot is not None:
        return spot, "edge"
    # its own edges, shared as they are, still lie ON the part — the axis
    # does not. Reported either way.
    here, hd = None, None
    for a, b in own:
        for p in (a, b, ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)):
            d = math.hypot(p[0] - knee[0], p[1] - knee[1])
            if hd is None or d < hd:
                here, hd = p, d
    if here is not None:
        return here, "shared"
    c = insts[k]["center"]
    return (c[0] + off[0], c[1] + off[1]), "centre"


BALLOON_TEXT_MM = 3.5            # P.NO. height; the circle is 1.4 x it


def balloon_pitch(ctx, dense=False):
    """Centre-to-centre of two balloons in one column. A SPLIT fan packs
    them closer — 2.5 mm apart instead of 4 — which is ordinary practice
    on a crowded assembly and is what lets two columns hold a set that one
    cannot."""
    brad = 1.4 * ctx.mm(BALLOON_TEXT_MM)
    return 2 * brad + ctx.mm(2.5 if dense else 4.0)


def balloon_capacity(ctx, top, floor, dense=False):
    """How many balloons one column can hold between `top` and `floor`.

    The first sits AT `top` and each one after it a pitch lower, so the
    last one's circle has to clear the floor by its own radius."""
    brad = 1.4 * ctx.mm(BALLOON_TEXT_MM)
    room = top - floor - brad
    if room < 0:
        return 0
    return int(room / balloon_pitch(ctx, dense)) + 1


def _rebalance(sides, order, capacity):
    """Move the balloons nearest the view's CENTRE to the other column
    when their own side is full. A part out at the edge keeps the side it
    is on — its leader would otherwise cross the view — while one near the
    middle reads as well either way, so that is what gives."""
    per = {"left": [], "right": []}
    for key in sides:
        per[sides[key]].append(key)
    for full, other in (("left", "right"), ("right", "left")):
        while len(per[full]) > capacity and len(per[other]) < capacity:
            # the one whose part sits closest to the centre line
            key = min(per[full], key=lambda k: abs(order[k]))
            per[full].remove(key)
            per[other].append(key)
            sides[key] = other
    return sides


def balloon_sides(ctx, views, offs, by_view, capacity, columns,
                  always=False):
    """{(view, instance): "left"|"right"}, or {} for one column.

    26 part numbers need about 360 mm of column and A3 landscape has 290,
    so the fan splits in two, one each side of the view. Each balloon goes
    on the side ITS OWN PART sits on, so its leader never crosses the view
    to reach a column — and since each side is then fanned top-down by
    where its arrow lands, leaders cannot cross inside a column either.

    `always` asks the same question of a fan ONE column could hold
    (issue #44). A long slender article drawn across the sheet is the
    case: with the column on the right, a part at the LEFT end got a
    leader the whole length of the view, over every other part's ink and
    through its neighbours' leaders, while the left of the sheet stood
    empty. Which of the two the sheet keeps is decided by drawing both
    and reading them (build_assembly_sheet, fan_quality) — a fan that is
    already short stays exactly as it was.
    """
    total = sum(len(v) for v in by_view.values())
    if total <= capacity and not always:
        return {}
    sides, offset = {}, {}
    for view, items in by_view.items():
        job, off = views[view], offs[view]
        top = job["bounds"][1][1] + off[1]
        for k, _pid in items:
            # where the arrow would really land from each column — through
            # the same function that will place it — and how far it would
            # then have to reach
            reach = {sd: abs(balloon_landing(ctx, job, off, k,
                                             (kx, top))[0] - kx)
                     for sd, kx in columns.items()}
            sides[(view, k)] = min(reach, key=lambda sd: reach[sd])
            offset[(view, k)] = reach["left"] - reach["right"]
    return _rebalance(sides, offset, capacity)


BALLOON_SIDE_MODES = ("auto", "one", "both")


def balloon_side_mode(asm):
    """(mode, {P.NO.: side}) from the manifest's `balloon_sides`
    (issue #44).

    "auto" (the default) lets the sheet decide: both arrangements are
    drawn and the one that reads better is kept. "one" and "both" say it
    outright, and a mapping — {"left": ["07"], "right": ["12"]} — pins
    those part numbers to a side and leaves the rest to the fan, the way
    `balloon_in` pins a view."""
    want = asm.get("balloon_sides")
    if not want:
        return "auto", {}
    if isinstance(want, str):
        return want, {}
    # keyed by the DISPLAYED number, which is what the fan knows a
    # balloon by (issue #50): the manifest writes a part id as the table
    # writes it, "07", and the balloon itself reads "7", so a pin on any
    # one-digit part number matched nothing and was dropped in silence.
    # Both spellings pin the same part now, here and at the lock.
    pinned = {disp_no(pid): side for side, pids in want.items()
              for pid in (pids or [])}
    return "both", pinned


def stray_pin_faults(pinned, plan, elsewhere=(), sides=None):
    """What to say about a `balloon_sides` pin the drawing could not keep
    (issue #50).

    A pin is a decision, like `balloon_in`, and used to be dropped without
    a word: one naming a part no balloon on THIS sheet carries (a wrong
    number, a `not_shown` part, or one ballooned on the continuation
    sheet, which has a column of its own and is not this fan), and one
    made when the fan came out as a single column, where there is no side
    to pin to. `pinned` is keyed by the DISPLAYED number, as the fan knows
    a balloon; `sides` is the fan's own side map, empty or None when it
    took one column."""
    if not pinned:
        return []
    out = []
    # named in the order the parts list reads, so "7, 12" and not "12, 7"
    order = sorted(pinned, key=lambda s: (0, int(s), "") if s.isdigit()
                   else (1, 0, s))
    served = {disp_no(pid) for pid, (view, _k) in plan.items()
              if view not in elsewhere}
    for shown in order:
        if shown not in served:
            out.append(
                f"balloon_sides: nothing on this sheet balloons part "
                f"{shown}, so pinning it to the {pinned[shown]} column "
                "does nothing — check the number against the parts list, "
                "and that the part is not `not_shown` or ballooned on a "
                "continuation sheet")
    if not sides:
        out.append(
            "balloon_sides: " + ", ".join(order)
            + " are pinned to a column, and this fan came out as ONE "
              "column, so there is no side to pin them to — drop the "
              'pins, or ask for two columns with "balloon_sides": "both"')
    return out


def fan_quality(layout, base):
    """How well a balloon fan reads, best first (issue #44).

    `base` is (leaders, unresolved, faults) counted before the fan ran, so
    what is measured is this fan's own work: the balloons it could not
    place at all, then the placements it had to fault, then the leaders
    that cross each other, and last the total leader LENGTH — which is
    what a second column buys, and the only thing that separates two fans
    the engine is otherwise equally happy with.

    Length comes last on purpose: a shorter fan that crosses is worse
    than a long one that does not."""
    n0, u0, f0 = base
    leads = [(t, k) for t, k, lab in layout.leaders[n0:]]
    cross = sum(1 for i in range(len(leads))
                for j in range(i + 1, len(leads))
                if _proper_crossing(leads[i][0], leads[i][1],
                                    leads[j][0], leads[j][1], 0.0))
    total = sum(math.hypot(k[0] - t[0], k[1] - t[1]) for t, k in leads)
    return (len(layout.unresolved) - u0, len(layout.faults) - f0,
            cross, round(total, 6))


def _balloon_of(label: str) -> str:
    """The P.NO. a balloon's leader or unresolved entry is labelled
    with: `balloon-<P.NO.>-<rank>`, as drawn."""
    bits = str(label).split(":")[0].split("-")
    return bits[1] if len(bits) >= 3 and bits[0] == "balloon" else ""


def fan_trouble(layout, base) -> list:
    """The P.NO.s this fan could not get right (issue #67): the balloons
    whose leaders cross another balloon's, and the ones it could not
    place at all. FARTHEST REACH FIRST.

    A fan is ordered within its own column, so a crossing inside one
    means the rows that column can offer and the order its arrows must
    be seen in DISAGREE — and no exchange settles that. What is left to
    try is the other column, and the balloon to try there first is the
    one whose arrow is FARTHEST from the column it has: its leader is
    the shallowest, so it is the one that has to be reached from high up
    to clear whatever lies between, which is exactly the balloon the fan
    wants at the bottom. One it could not place at all reached no
    distance, and comes first of the lot."""
    bad, reach = set(), {}
    leads = list(layout.leaders[base[0]:])
    for tip, knee, lab in leads:
        pid = _balloon_of(lab)
        if pid:
            # how far ACROSS the sheet it had to reach, which is what a
            # column is near or far from — not the leader's own length,
            # which a steep short-reaching leader can make the longer
            reach[pid] = abs(knee[0] - tip[0])
    for i in range(len(leads)):
        for j in range(i + 1, len(leads)):
            if _proper_crossing(leads[i][0], leads[i][1],
                                leads[j][0], leads[j][1], 0.0):
                bad.add(_balloon_of(leads[i][2]))
                bad.add(_balloon_of(leads[j][2]))
    for u in list(layout.unresolved[base[1]:]):
        pid = _balloon_of(u)
        if pid:
            bad.add(pid)
            reach[pid] = float("inf")
    return sorted((p for p in bad if p),
                  key=lambda p: (-reach.get(p, 0.0), p))


# how many balloons a fan may send to the other column (issue #67):
# each step is a whole fan drawn again, so the walk is a short one, and
# a fan that needs more than this of it has a column problem no side
# can answer
FAN_SIDE_TRIES = 5


# the starts a run of balloons tries in a free column, in quarter rows up
# (+) or down (-) from level with its view, nearest first
BALLOON_STARTS = (0, -1, 1, -2, 2, -3, 3, -4, 4, -5, -6, -7, -8, -10, -12)


def balloons_on_labels(layout, base, spoilt) -> list:
    """What the sheet says about a balloon whose leader is left on one of
    the pipeline's own labels (issue #76), one line each.

    A fan settled against the rows names such a leader as it places it.
    The fan as it always was is drawn without asking about labels, and
    where no arrangement reads better it is the one kept — so a leader
    ran through "DETAIL B (5:1)", /export refused the sheet, and nothing
    under `placement:` said why or what to do."""
    out = []
    for t, k, lab in layout.leaders[base[0]:]:
        why, pid = spoilt(t, k), _balloon_of(lab)
        if not pid or "the label " not in str(why) or any(
                f.startswith(f"balloon-{pid}: its leader is ")
                for f in layout.faults):
            continue
        out.append(
            f"balloon-{pid}: its leader is {why}, and no arrangement of "
            "this fan keeps it clear — put it in the other column "
            "(`balloon_sides`), balloon it in another view "
            "(`balloon_in`), move the detail's `center` a little, or give "
            "the sheet a bigger paper")
    return out


def run_mark(layout, base, spoilt=None) -> tuple:
    """How a run of balloons reads beside everything ALREADY down (issue
    #89): what it could not place, its faults, the leaders that cross
    another, a dimension's lines or a label, near misses, and length."""
    n0, u0, f0 = base
    mine = layout.leaders[n0:]
    hard = near = 0
    for i, (t, k, _w) in enumerate(mine):
        others = layout.leaders[:n0] + mine[i + 1:]
        hard += sum(1 for t2, k2, _l in others
                    if _proper_crossing(t, k, t2, k2, 0.0))
        hard += bool(layout.crossing_ink(t, k)) \
            + bool(layout.crosses_extension(t, k))
        size = layout.ctx.mm(DIM_ARROW_MM)
        hard += sum(1 for t2, k2, _l in layout.leaders
                    if (t2, k2) != (t, k) and (
                        math.dist(t, t2) <= size or _seg_meets_tri(
                            t, k, dim_arrow_tri(t2, k2, size))))
        why = spoilt(t, k) if spoilt else None
        if knee_near_miss(why):
            near += 1
        elif why:
            hard += 1
    return (len(layout.unresolved) - u0, len(layout.faults) - f0 + hard,
            near, round(sum(math.dist(t, k) for t, k, _w in mine), 6))


def fan_improves(trial, best) -> bool:
    """Whether an arrangement is worth taking over the one the sheet
    already has (issue #67).

    A TIE KEEPS WHAT IT HAS, as every other pass of this engine does: a
    fan nothing improves is the fan it always was, byte for byte."""
    return tuple(trial) < tuple(best)


def fan_side_moves(plan, sides, pinned, trouble, shown_of):
    """{P.NO.: the OTHER column} for every balloon this fan could not
    get right (issue #67), as the arrangement it kept had it.

    A side the manifest pinned is never offered: `balloon_sides` is a
    decision, like `balloon_in`, and is kept whatever it costs."""
    out = {}
    for pid, (view, k) in plan.items():
        shown = shown_of(pid)
        if shown in trouble and shown not in pinned:
            out[shown] = ("left" if sides.get((view, k), "right") == "right"
                          else "right")
    return out


def knee_near_miss(why) -> bool:
    """Is this knee_spoilt reason a near MISS rather than ink on ink?

    A leader within LEADER_TEXT_CLEAR_MM of somebody else's label reads
    as touching it (issue #61); one that really touches it is worse. The
    fan must not trade the second for the first, so the two are counted
    apart (issue #76) — a fan with one leader THROUGH a cutting plane's
    letter is not an improvement on one with two leaders a millimetre
    from a caption."""
    return bool(why) and why.startswith("within ")


def fan_mark(layout, base, spoilt=None):
    """fan_quality with the leaders that read BADLY counted between the
    crossings and the length (issue #51).

    One count per leader, for ink or a row it should not be on: a
    dimension line, a sight arrow, the pictorial's opaque stamp
    (Layout.crossing_ink) or — through `spoilt`, which is knee_spoilt —
    one of the pipeline's own captions or letters. It ranks BELOW a
    crossing, because a crossing says something false about the part
    where a leader over somebody else's label is only hard to read, and
    ABOVE the fan's total length, which is what separates two fans the
    engine is otherwise equally happy with. Counted the same way for
    every arrangement, whatever that arrangement was asked to keep
    off.

    A NEAR MISS IS ITS OWN COUNT (issue #76), ranking below the ink and
    above the length: knee_spoilt now turns down a row that comes within
    a millimetre of a label as well as one that enters it, and counted
    as one thing the fan preferred a single leader through a letter to
    two that merely passed close."""
    q = fan_quality(layout, base)
    hard = near = 0
    for t, k, _lab in layout.leaders[base[0]:]:
        why = spoilt(t, k) if spoilt else None
        if knee_near_miss(why) and not layout.crossing_ink(t, k):
            near += 1
        elif why or layout.crossing_ink(t, k):
            hard += 1
    return q[:3] + (hard, near) + q[3:]


def _uncross(order, tip_of, kx, rows, rounds=8):
    """Exchange neighbours in a fan whose leaders would cross.

    The knee of position i is fixed — `rows[i]` — so a crossing
    between two neighbours is removed by swapping which balloon sits
    where, and repeated passes settle the whole column. Ordering by the
    angle from the fan's middle gets almost every pair right; this is
    what settles the ones where a landing's height and its distance from
    the column disagree."""
    n = len(order)
    for _ in range(rounds):
        swapped = False
        # EVERY pair, not only neighbours: two leaders that cross can sit
        # several knees apart with no crossing pair between them, and a
        # neighbour sweep never reaches them (issue #18)
        for i in range(n - 1):
            for j in range(i + 1, n):
                a, b = order[i], order[j]
                ka = (kx, rows[i])
                kb = (kx, rows[j])
                if _proper_crossing(ka, tip_of[a], kb, tip_of[b], 0.0):
                    order[i], order[j] = b, a
                    swapped = True
        if not swapped:
            break
    return order


def view_ink(views):
    """[(name, job, segments)] for the views a leader must not cross —
    their drawn ink in sheet coordinates, measured once."""
    return [(name, job, prim_segments(job["visible"], off))
            for name, job, off in views]


def other_ink(layout):
    """The sheet's OTHER ink, in the shape view_ink returns: the
    dimension lines, the cutting plane's sight arrows and the pictorial
    box. A balloon leader has no more business crossing these than
    crossing another view (issue #25); each gets its own sentinel owner,
    so nothing can mistake it for the view a balloon points into."""
    groups: dict = {}
    for a, b, what in list(layout.dim_lines) + list(layout.keep_off):
        groups.setdefault(what if "dimension" not in what
                          else "a dimension line", []).append((a, b))
    return [(what, object(), segs) for what, segs in groups.items()]


def crosses_other_view(tip, knee, inks, own_job):
    """The name of a view this leader would cross on its way, other than
    the one it points into (issue #20).

    A balloon that reaches its part across the section points at it
    through a view that says nothing about it, and the reader has to
    follow a line over the hatch to see where it lands."""
    lo = (min(tip[0], knee[0]), min(tip[1], knee[1]),
          max(tip[0], knee[0]), max(tip[1], knee[1]))
    for name, job, segs in inks:
        if _same_view(job, own_job):
            continue
        for a, b in segs:
            if max(a[0], b[0]) < lo[0] or min(a[0], b[0]) > lo[2] \
                    or max(a[1], b[1]) < lo[1] or min(a[1], b[1]) > lo[3]:
                continue
            if _segs_cross(tip, knee, a, b, 0.0):
                return name
    return None


def _order_against_ink(order, tip_of, kx, rows, job_of, inks, rounds=6):
    """The fan's order, settled against the sheet's OTHER ink as well as
    against itself (issue #25).

    Each balloon's knee is its place in the fan, so which balloon sits
    where decides both what crosses what and what runs over a dimension
    line. The two cannot be decided one after the other — stepping round
    a dimension moves a balloon out of the fan, and out of the fan it
    crosses its neighbours. So: tabulate, for every balloon and every
    knee, whether the leader would cross ink that is not its own, then
    improve the order by exchanging pairs while that helps. A crossing
    leader counts double: it says something false about the part, where
    a leader over a dimension line is only hard to read.

    A row that is bad for every balloon — hidden under the pictorial, or
    across a sight arrow — is no order's business, which is why fan_rows
    exists; what is left to settle here is which balloon sits on which
    of the rows it chose."""
    n = len(order)
    knees = [(kx, rows[i]) for i in range(n)]
    over = [[bool(crosses_other_view(tip_of[b], knees[s], inks, job_of[b]))
             for s in range(n)] for b in order]
    idx = {b: i for i, b in enumerate(order)}

    def cost(seq):
        c = sum(1 for s, b in enumerate(seq) if over[idx[b]][s])
        for i in range(n - 1):
            for j in range(i + 1, n):
                if _proper_crossing(knees[i], tip_of[seq[i]],
                                    knees[j], tip_of[seq[j]], 0.0):
                    c += 10
        return c

    best, best_c = list(order), cost(order)
    for _ in range(rounds):
        moved = False
        for i in range(n - 1):
            for j in range(i + 1, n):
                trial = list(best)
                trial[i], trial[j] = trial[j], trial[i]
                c = cost(trial)
                if c < best_c:
                    best, best_c, moved = trial, c, True
        if not moved:
            break
    return best


def inside_run(a, b, rect) -> float:
    """How much of a segment lies INSIDE a rect (Liang-Barsky): what an
    opaque stamp over that rect would hide."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, a[0] - rect[0]), (dx, rect[2] - a[0]),
                 (-dy, a[1] - rect[1]), (dy, rect[3] - a[1])):
        if abs(p) < 1e-12:
            if q < 0.0:
                return 0.0
            continue
        r = q / p
        if p < 0.0:
            t0 = max(t0, r)
        else:
            t1 = min(t1, r)
    return (t1 - t0) * math.hypot(dx, dy) if t1 > t0 else 0.0


LABEL_RUN_MM = 0.2              # printed: how far into a label's own ink a
                                # leader has to reach to be running
                                # through it rather than grazing a corner


def arrow_marks(layout) -> list:
    """The points a cutting plane's sight arrows stand at (issue #76).

    A letter and its own sight arrow read as ONE mark — a leader
    threading the gap between them reads as labelled by the letter —
    and layout_check measures the clearance to the two together. The
    engine's own answer has to be measured the same way or the fan
    takes a row the check then refuses."""
    return [(pt, pt) for a, b, w in getattr(layout, "keep_off", ())
            if "arrow" in w for pt in (a, b)]


def knee_spoilt(ctx, tip, knee, step_off=(), hide=(), labels=(), marks=(),
                clear=True):
    """Why this knee row is no good for a balloon, or None (issue #30).

    A leader that runs UNDER the pictorial is not printed there at all —
    the stamped image is opaque — and one across a sight arrow ends up in
    an arrowhead that is not its own. Neither is settled by the fan's
    ORDER, the way a dimension line is: the arrows stand at the ends of
    the cutting plane line, between the view and the column, so every
    leader from a knee at that HEIGHT crosses one whichever balloon sits
    there, and the pictorial covers a band of the column outright. So the
    fan passes those rows over and goes on down the column, which moves
    every balloon below down by the same step and leaves the order
    alone.

    `labels` is the pipeline's own text — the view captions, the cutting
    plane's letters, a detail's own letter on the view it came from
    (issue #51). A leader through one of those reads as naming it, and
    the layout check reports it as `leader-across-text`; the fan never
    asked about it, so a detail at the left of the sheet with its
    balloons in the left column below it ran EVERY leader up through
    "DETAIL B (5:1)".

    A LABEL IS READ THE WAY THE CHECK READS IT (issue #76). The fan
    passed a row over only when the leader ran more than LABEL_RUN_MM
    INSIDE a label's ink, and asked nothing about CLEARANCE — while
    layout_check has reported anything within LEADER_TEXT_CLEAR_MM of a
    label, measured to the letter and its own sight arrow TOGETHER, since
    issue #61: entering the ink is already too late, because at print
    resolution the eye reads the two as one mark. So a leader clipping
    the corner of a cutting plane's "A", or threading the gap between
    that letter and its arrow, was clean to the fan and a fault to the
    check, /export refused the sheet, and NO arrangement the manifest
    could state got out of it — nothing even appeared under
    `placement:`. The two ask the same question now: the row is passed
    over as it is for a sight arrow, and when the column is not long
    enough for that skipping the balloon is named with its levers, which
    is what issue #30's rule promises.

    The clearance test is an ADDITION to the old one, not a replacement:
    the old rule has no exception for the words at the leader's own knee
    and the check does, so a caption whose box holds the knee — a
    balloon circle landing on "DETAIL B (5:1)" — is still refused on the
    run alone (issue #51). `clear` turns the addition off, which is how
    fan_rows relaxes the rows a step at a time rather than losing the
    labels altogether.

    `marks` is arrow_marks(layout) — the sight arrows' own points, which
    a letter beside one is measured together with."""
    for r in hide:
        if inside_run(tip, knee, r) > ctx.mm(0.5):
            return "hidden under the pictorial"
    for a, b, *what in step_off:
        if _segs_cross(tip, knee, a, b, 0.0):
            return "across " + (what[0] if what
                                else "the cutting plane's sight arrow")
    near = ctx.mm(layout_check.LEADER_TEXT_CLEAR_MM)
    for r, name in labels:
        if inside_run(tip, knee, r) > ctx.mm(LABEL_RUN_MM):
            return f"through the label {name!r}"
        if not clear:
            continue              # the rows relaxed a step (fan_rows)
        if layout_check._rect_near(r, knee, ctx.mm(1.0)):
            continue              # the words standing at its own knee
        mark = layout_check._with_arrow(r, marks,
                                        max(ctx.mm(2.0), r[3] - r[1]))
        if layout_check._seg_rect_gap(tip, knee, mark) <= near:
            return (f"within {layout_check.LEADER_TEXT_CLEAR_MM:.1f} mm "
                    f"of the label {name!r}")
    return None


def fan_row_sets(ctx, kx, start, pitch, tips, step_off=(), hide=(),
                 floor=None, labels=(), marks=()) -> list:
    """The knee-height lists a fan may use, best first: the pitch, with
    any row passed over whose leader would be hidden under the pictorial
    or cross a sight arrow (issue #30).

    The rows are settled BEFORE the order is, because the order is
    settled against them: a fan ordered for one set of rows and placed on
    another crosses itself, which is why the sheet's other ink is settled
    in the ORDER rather than stepped round. The pictorial and the sight
    arrows are the exception — no order avoids them. The arrows stand at
    the ends of the cutting plane line, between the view and the column,
    so every leader from a row at that height crosses one whichever
    balloon sits there; and the pictorial's stamp covers a band of the
    corridor outright, hiding whatever crosses it.

    When the column cannot hold all the rows the skipping needs, the
    plain rows are kept and the sheet says what is hidden: a balloon the
    drawing does not carry is worse than one that is hard to read."""
    n = len(tips)
    plain = [start - i * pitch for i in range(n)]
    if not n or not (step_off or hide or labels):
        return [plain]
    floor = ctx.draw_area[1] if floor is None else floor

    def skipping(labs, clear=True):
        rows, y = [], start
        while len(rows) < n and y >= floor:
            if not any(knee_spoilt(ctx, tp, (kx, y), step_off, hide, labs,
                                   marks, clear)
                       for tp in tips):
                rows.append(y)
            y -= pitch
        return rows if len(rows) == n else None

    # KEEPING A MILLIMETRE OFF A LABEL AND KEEPING OUT OF ITS INK ARE
    # TWO ROW LISTS (issue #76). The ring asks for more rows than the
    # ink does, so the rows that clear it are LOWER — and a balloon that
    # steps off one of them (issue #20) can end up crossing a letter the
    # looser rows cleared, which is worse than the near miss the ring was
    # added for. Both are offered and balloons_fan keeps whichever
    # arrangement READS better, as every other choice on the sheet is
    # made; a tie keeps the one that clears the ring.
    #
    # Below them, the old fallback: the arrows and the pictorial alone,
    # then PLAIN rows, which skip nothing at all — asking for one row
    # more than the column has used to give those outright, so a fan that
    # could have kept off the sight arrows lost them to a caption it
    # could not (issue #51). Those are a LAST RESORT and not
    # alternatives: a fan that can keep off a label is not asked whether
    # it would rather cross a sight arrow.
    out: list = []
    for got in ((skipping(labels) if labels else None),
                (skipping(labels, clear=False) if labels else None)):
        if got and got not in out:
            out.append(got)
    return out or [skipping(()) or plain]


def fan_rows(ctx, kx, start, pitch, tips, step_off=(), hide=(),
             floor=None, labels=(), marks=()):
    """The knee heights a fan will use: fan_row_sets' first and best."""
    return fan_row_sets(ctx, kx, start, pitch, tips, step_off, hide,
                        floor, labels, marks)[0]


def balloons_fan(ctx, layout, asm_job, off, items, start_y=None,
                 knee_x=None, side="right", dense=False, inks=(),
                 other=(), in_the_way=None, step_off=(), hide=(),
                 floor=None, settle=None, labels=(), settle_rows=False,
                 marks=()):
    """P.NO. leader callouts fanned into a band through the collision
    layout. Each arrow lands on an edge that belongs to that instance
    alone (balloon_landing).

    `items` is [(instance index, P.NO. as drawn)] for ONE view, or
    [(job, off, instance index, P.NO.)] for several — because every
    view's balloons share one column, and two views ordered one after the
    other hand out their knees in two runs, which is where the leaders
    cross between them (issue #18). Ordered as ONE fan they cannot.
    The caller decides WHICH instance carries each part number, because a
    part number is ballooned once on the whole sheet, in the view where it
    reads best (balloon_plan). `start_y` continues a fan begun elsewhere
    and `knee_x` pins the column. `side` puts that column left of the
    view instead, for the other half of a split fan (balloon_sides) — the
    balloon then sits left of its knee, so the leader still meets it from
    the view.

    `inks` is every view's drawn ink (view_ink): a knee whose leader would
    cross a view the balloon does not point into is passed over for the
    next one down the column, and when none is left the balloon says
    which view is in the way and records it in `in_the_way`, so the
    caller can balloon that part in THAT view instead (issue #20).

    `other` is the sheet's remaining ink — the dimension lines, the
    cutting plane's arrows, the pictorial box. A balloon does not step
    down the column for those: stepping moves it out of the fan, and out
    of the fan it crosses the leaders it was ordered against. They are
    settled in the ORDER instead (issue #25).

    `settle` asks for the order to be settled against itself and against
    that ink — the landings fixed, crossing pairs exchanged — which a
    SPLIT fan has always had and a single column never did (issue #51).
    None means "as `dense` says", which is what every caller meant
    before.

    `settle_rows` settles the fan against the ROWS a leader must not sit
    on as well (issue #51): `labels` — the pipeline's own captions and
    letters — joins the pictorial and the sight arrows, each balloon's
    ladder is walked once refusing those rows, and the order is settled
    again against the rows the fan REALLY GOT. Several arrangements are
    drawn and the best kept. Unasked, the fan is placed once, in the
    order it always was, and draws what it always drew."""
    in_the_way = {} if in_the_way is None else in_the_way
    settle = bool(dense) if settle is None else bool(settle)
    labels = labels if settle_rows else ()
    if asm_job is None:
        ents = [(j, o, k, pid) for j, o, k, pid in items]
    else:
        ents = [(asm_job, off, k, pid) for k, pid in items]
    if not ents:
        return [], start_y
    h = ctx.mm(BALLOON_TEXT_MM)
    brad = 1.4 * h                       # balloon circle radius
    sgn = -1.0 if side == "left" else 1.0
    lo_x = min(j["bounds"][0][0] + o[0] for j, o, _k, _p in ents)
    hi_x = max(j["bounds"][1][0] + o[0] for j, o, _k, _p in ents)
    hi_y = max(j["bounds"][1][1] + o[1] for j, o, _k, _p in ents)
    if knee_x is not None:
        kx = knee_x
    elif sgn > 0:
        kx = hi_x + ctx.mm(16.0)
    else:
        kx = lo_x - ctx.mm(16.0)
    # rank by where each arrow will LAND, not by instance centre: knees are
    # handed out top-down, so any disagreement between the two orders makes
    # the leaders cross. Probe the landings from one common reference knee
    # to break the knee<->landing circularity.
    start = start_y if start_y is not None else hi_y
    # the fan radiates from the MIDDLE of the column it will occupy, not
    # from its top: angles measured at the top make the order of two
    # landings at similar heights turn on a rounding, and the leaders
    # then cross
    probe = (kx, start - (len(ents) - 1)
             * balloon_pitch(ctx, dense) / 2.0)

    def _fan_key(i):
        """Where this arrow lands, as SEEN from the column.

        Knees are handed out top-down, so the order has to be the order
        the landings appear from the column — a radial fan, which cannot
        cross itself. Ranking by the landing's height alone says nothing
        when the parts are spread ALONG the assembly instead of up it,
        which is exactly when the fan has to be split (two columns), so
        that is where the angle is used."""
        job, o, k, _pid = ents[i]
        p = balloon_landing(ctx, job, o, k, probe)
        if not dense:
            return -p[1]
        # the x term points INWARD, away from the column, for both sides:
        # a right-hand column looks left and a left-hand one looks right
        return -math.atan2(p[1] - probe[1], -sgn * (p[0] - kx) or 1e-9)

    ys = sorted(range(len(ents)), key=_fan_key)
    # a split fan FIXES each arrow where the fan was ordered from: the
    # landing is otherwise recomputed for every candidate knee and slides
    # along the part's own edge, so two leaders ordered apart end up
    # crossing after all
    fixed = {i: balloon_landing(ctx, ents[i][0], ents[i][1], ents[i][2],
                                probe) for i in ys} if settle else {}
    pitch = balloon_pitch(ctx, dense)
    row_sets = fan_row_sets(ctx, kx, start, pitch,
                            [fixed.get(i)
                             or balloon_landing(ctx, ents[i][0],
                                                ents[i][1], ents[i][2],
                                                (kx, start))
                             for i in range(len(ents))],
                            step_off, hide, floor, labels, marks)
    rows = row_sets[0]

    def spoilt(tip, knee):
        return knee_spoilt(ctx, tip, knee, step_off, hide, labels, marks)

    def settled(base_order, rws):
        """That order settled against those rows: against itself first
        and then against the sheet's other ink, because a fan ordered
        only against itself sends its balloons over the dimension lines
        and the pictorial, and one that steps round those as it places
        them ends up crossing the leaders it was ordered against — both
        are decided before a knee is taken (issue #25)."""
        out = _uncross(list(base_order), fixed, kx, rws)
        if inks or other:
            out = _order_against_ink(out, fixed, kx, rws,
                                     [ents[i][0] for i in range(len(ents))],
                                     list(inks) + list(other))
        return out

    base = (len(layout.leaders), len(layout.unresolved),
            len(layout.faults))
    snap = layout.snapshot()

    def run(order, keep_off_rows=False):
        """Place the fan in this order and report the rows it really
        used: a knee whose leader would cross another view steps DOWN
        the column (issue #20), so the rows a fan is placed on are not
        always the rows it was ordered for.

        `keep_off_rows` walks each balloon's ladder once refusing the
        rows fan_rows would have passed over (issue #51), and only then
        as it always was."""
        recs, used, blocked_here = [], {}, {}
        next_y = hi_y if start_y is None else start_y
        for rank, i in enumerate(order):
            job, o, k, pid = ents[i]
            placed = None
            blocked = None
            # the row this balloon was ORDERED for, never above where
            # the one before it ended up (issue #30)
            if rank < len(rows):
                next_y = min(rows[rank], next_y)
            # A ROW IT STEPPED ONTO (issue #51): fan_rows passes over a
            # row whose leader would be hidden or cross a sight arrow,
            # but a balloon that steps DOWN the column for a view in its
            # way (issue #20) leaves those rows behind and can land on
            # one of them. So the ladder is walked once refusing them
            # and only then as it always was — where the sheet still
            # says what that row costs.
            ladder = [(False, 4.0 * step) for step in range(0, 25)]
            if keep_off_rows:
                ladder = [(True, dy) for _s, dy in ladder] + ladder
            for strict, dy in ladder:
                if placed is not None:
                    break
                ky = next_y - ctx.mm(dy)
                # the KIND of landing is a property of the part —
                # whether it draws ink of its own at all — so it reads
                # the same from any knee, including the one a split fan
                # fixed it from
                spot, kind = balloons_land(ctx, job, o, k, (kx, ky))
                tip = fixed.get(i) or spot
                if strict and knee_spoilt(ctx, tip, (kx, ky),
                                          step_off, hide, labels, marks):
                    continue
                across = crosses_other_view(tip, (kx, ky), inks, job) \
                    if inks else None
                if across:
                    # this knee would reach the part across another
                    # VIEW: step down the column, and when the column
                    # runs out say which view is in the way, so the
                    # caller can balloon the part there instead
                    # (issue #20). The sheet's other ink is not stepped
                    # round — it is settled in the fan's order
                    blocked = across
                    continue
                if inks and leader_runs_along(
                        ctx, [sg for _n, _j, sgs in inks for sg in sgs],
                        tip, (kx, ky)) > COLLINEAR_OK:
                    # ... or lie along the outline it lands on, where
                    # the arrow cannot be told from the part (issue #18)
                    continue
                r = layout.place([(kx if sgn > 0 else kx - 2 * brad,
                                   ky - brad)], 2 * brad, 2 * brad,
                                 f"balloon-{pid}-{rank}")
                if r is None:
                    layout.unresolved.pop()
                if r is not None:
                    # leader with empty text (arrow + line), then the
                    # circled item number — standard balloon style. A
                    # leader that ends INSIDE the part's own cut area
                    # ends in a dot instead (ISO 6433, issue #32)
                    recs.append(mw.leader(
                        tip, (kx, ky), "", h, props=mw.P_ANNO,
                        style=(dot_style_index(ctx)
                               if kind == "area" else 0)))
                    _claim_leader_ink(ctx, layout, tip, (kx, ky),
                                      f"balloon-{pid}-{rank}")
                    recs.append(mw.circle((kx + sgn * brad, ky), brad,
                                          mw.P_ANNO))
                    recs.append(mw.cell_text((kx + sgn * brad, ky), pid, h,
                                             mw.P_ANNO))
                    next_y = ky - 2 * brad - ctx.mm(2.5 if dense else 4.0)
                    placed = r
                    used[rank] = ky
                    if kind in ("shared", "centre"):
                        # nowhere on this view is this part and nothing
                        # else: the arrow is on ink it shares with its
                        # neighbour, or (worse) on the instance's own
                        # centre, which for a tube is its axis
                        layout.faults.append(
                            f"balloon-{pid}: this view draws no ink that is "
                            "this part's alone"
                            + (" and it is not cut in the section, so the "
                               "arrow has nothing of its own to land on"
                               if kind == "centre" else
                               ", so its arrow lands on an edge it shares "
                               "with its neighbour")
                            + (uncut_local_lever(job, k)
                               or " — cut it where it is with a local "
                                  "section (`local_sections`), draw that "
                                  "region as a detail view and balloon the "
                                  "part there, point the balloon at a view "
                                  "that shows it (`balloon_in`), or list it "
                                  'in the table with no balloon ("not_shown") '
                                  "and say in a fab note where it goes"))
                    why = knee_spoilt(ctx, tip, (kx, ky), step_off,
                                      hide, labels, marks)
                    if why:
                        # fan_rows could not skip this row — the column
                        # is not long enough for the skipping it would
                        # take — so the balloon is drawn where it is and
                        # the sheet says what that costs and what the
                        # levers are (issue #30)
                        layout.faults.append(
                            f"balloon-{pid}: its leader is {why}, and this "
                            "column is not long enough to pass that row over "
                            "— give the sheet a bigger paper, drop the "
                            'pictorial ("pictorial": false) or balloon this '
                            "part in a detail view")
                    break
            if placed is None:
                layout.unresolved.append(
                    f"balloon-{pid}-{rank}" + (
                        ": every knee left on this column would cross "
                        f"the {blocked} view to reach the part "
                        "(issue #20) — balloon it in that view instead "
                        "(`balloon_in`), or give the sheet a column its "
                        "leader can reach"
                        if blocked else ""))
                if blocked:
                    blocked_here[pid] = blocked
        return recs, next_y, used, blocked_here

    # EVERY ORDER THE FAN COULD TAKE, best kept (issue #51). The first is
    # today's, so a fan nothing improves is the fan it always was; then
    # the one settled against the ROWS a leader must not sit on, which
    # fan_rows can only pass over for the whole fan at once; and then,
    # after each placement, the one settled against the rows the fan
    # REALLY GOT — a balloon stepped down the column for a view in its
    # way (issue #20) is no longer on the row its order was settled for,
    # and an order settled for the rows it was going to get crosses
    # itself on the rows it got.
    best = None
    tried: list = []
    # ...on each of the row lists the column can offer (issue #76), since
    # the rows and the order are settled against one another: a fan
    # ordered for the rows that clear every label by a millimetre is not
    # the fan the looser rows would have given, and which of the two
    # reads better is a question about the finished arrangement.
    for ri, rset in enumerate(row_sets):
        rows = rset
        first = settled(ys, rows) if settle else ys
        queue = [(first, False)]
        if settle and settle_rows:
            queue.append((first, True))
        while queue and len(tried) < FAN_SETTLE_ROUNDS:
            cand = queue.pop(0)
            if (ri, cand) in tried:
                continue
            tried.append((ri, cand))
            if best is not None:
                layout.restore(snap)
            got = run(*cand)
            mark = (fan_mark(layout, base, spoilt if settle_rows else None),
                    layout.snapshot())
            if best is None or mark[0] < best[0]:
                best = (mark[0], got, mark[1])
            if not (settle and settle_rows):
                break
            rws = [got[2].get(r, rows[r] if r < len(rows) else rows[-1])
                   for r in range(len(ents))]
            if rws != list(rows[:len(ents)]):
                queue.append((settled(ys, rws), True))
    layout.restore(best[2])
    recs, next_y = best[1][0], best[1][1]
    in_the_way.update(best[1][3])
    return recs, next_y


# ------------------------------------------------- assembly section hatch
# ISO 128-50: in an assembly section every cut part is hatched separately,
# and parts that touch must be told apart — by hatch ANGLE first, then by
# SPACING. Six styles are enough for any part that touches five others; the
# assignment is a graph colouring over the parts that actually meet in the
# cut, so the choice is about the drawing, not about part numbering.
HATCH_STYLES = ((0.0, 1.0), (math.pi / 2, 1.0), (0.0, 1.6),
                (math.pi / 2, 1.6), (0.0, 2.4), (math.pi / 2, 2.4))
# A cut region thinner than this (printed) is filled solid instead of
# hatched: hatch lines in a 0.8 mm band read as a smear (ISO 128-50 3.4).
THIN_SOLID_MM = 1.0


def _loop_rect(loop, off=(0.0, 0.0)):
    xs = [q[0] + off[0] for q in loop]
    ys = [q[1] + off[1] for q in loop]
    return (min(xs), min(ys), max(xs), max(ys))


def hatch_styles_by_instance(groups, clearance):
    """A hatch style index per instance, so no two parts that MEET in the
    section share one. Greedy colouring, most-constrained part first, by
    name on ties — the same model always draws the same way."""
    rects = {}
    for g in groups:
        rects.setdefault(g.get("instance", ""), []).append(
            _loop_rect(g["outer"]))
    names = sorted(rects)
    adj = {n: set() for n in names}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if any(not (ra[2] + clearance < rb[0] or rb[2] + clearance < ra[0]
                        or ra[3] + clearance < rb[1]
                        or rb[3] + clearance < ra[1])
                   for ra in rects[a] for rb in rects[b]):
                adj[a].add(b)
                adj[b].add(a)
    colour = {}
    for n in sorted(names, key=lambda x: (-len(adj[x]), x)):
        used = {colour[o] for o in adj[n] if o in colour}
        colour[n] = next(k for k in range(len(HATCH_STYLES) * 2)
                         if k % len(HATCH_STYLES) not in used
                         or k >= len(HATCH_STYLES)) % len(HATCH_STYLES)
    return colour


def assembly_hatches(ctx, sec_job, s_off, styles=None):
    """Section hatch for an ASSEMBLY: one hatch per cut part, neighbours
    distinguished, very thin cuts filled solid. Returns (records, report).

    `styles` is a colouring already decided elsewhere — the SECTION's own,
    handed to a detail view of it (issue #31), so one part is hatched the
    same way in both and the reader pairs them by eye. It is safe for the
    detail as well: clipping to the circle only shrinks the cut areas, so
    every pair that meets inside it already met in the section."""
    groups = sec_job.get("hatch_groups", [])
    if not groups:
        return [], {}
    ox, oy = s_off
    if styles is None:
        styles = hatch_styles_by_instance(groups, ctx.mm(0.5))
    thin = ctx.mm(THIN_SOLID_MM)
    recs, solid, dense = [], [], []
    for g in groups:
        loops = [[(x + ox, y + oy) for x, y in g["outer"]]]
        loops += [[(x + ox, y + oy) for x, y in hole]
                  for hole in g.get("holes", [])]
        r = _loop_rect(g["outer"])
        if min(r[2] - r[0], r[3] - r[1]) < thin:
            recs.append(mw.hatch(loops, "SOLID"))
            solid.append(g.get("instance", "?"))
            continue
        ang, spacing = HATCH_STYLES[styles.get(g.get("instance", ""), 0)]
        # ANSI31 spacing is 0.125 units (inch pattern): x25.4 prints at
        # 3.175 mm whatever the sheet scale — and CLOSER on a region
        # that cannot hold a line at that pitch, which would otherwise
        # print as a bare outline and read as a hole (issue #55)
        fit, blank = hatch_fit(ctx, loops[0], spacing, ang)
        if blank:
            recs.append(mw.hatch(loops, "SOLID"))
            solid.append(g.get("instance", "?"))
            continue
        if fit != spacing:
            dense.append(g.get("instance", "?"))
        recs.append(mw.hatch(loops, "ANSI31", scale=ctx.mm(25.4) * fit,
                             angle=ang))
    return recs, {"hatch_styles": {k: v for k, v in sorted(styles.items())},
                  "solid_filled": sorted(set(solid)),
                  "close_hatched": sorted(set(dense))}


def detail_hatches(ctx, job, off, styles=None):
    """Hatch a DETAIL view's cut areas (issue #31).

    A detail of an assembly SECTION carries the instances its groups came
    from, so it is hatched the way the section is: one hatch per cut part,
    in the SECTION's own colouring, and the THIN_SOLID test applied again
    — at the detail's own scale, which is the point of drawing it. A
    region filled solid in the section because it printed 0.4 mm thick is
    hatched here, where it prints 2 mm thick.

    A part sheet's section has one part and no instances; its details keep
    the plain ANSI31 hatch, byte for byte. Returns (records, report)."""
    if any(g.get("instance") for g in job.get("hatch_groups", [])):
        return assembly_hatches(ctx, job, off, styles=styles)
    return section_hatches(ctx, job, off), {}


# ------------------------------------------------------ assembly balloons

LANDING_RANK = {"edge": 0, "area": 1, "shared": 2, "centre": 3}


# how near its part's own cut area a balloon's arrow has to land, where
# the view cuts that part
BALLOON_ON_CUT_MM = 1.0


def on_own_cut(job, off, name, pt, tol) -> bool:
    """Is this point in, or within `tol` of, the area `name` is cut to in
    this view?"""
    for g in job.get("hatch_groups", []):
        if g.get("instance") != name:
            continue
        loops = [[(x + off[0], y + off[1]) for x, y in lp]
                 for lp in [g["outer"]] + list(g.get("holes", []))]
        if any(_seg_pt_dist(a, b, pt) <= tol for lp in loops
               for a, b in zip(lp, lp[1:] + lp[:1])):
            return True
        if _point_in_poly(loops[0], pt) and not any(
                _point_in_poly(h, pt) for h in loops[1:]):
            return True
    return False


def landing_kind(ctx, job, off, k):
    """What kind of terminator instance k can have in this view — ink of
    its own ("edge"), its own cut area ("area"), a shared edge, or
    nothing but its centre. The kind does not depend on the knee, so any
    reference point reads the same (issue #32)."""
    if ctx is None or job is None:
        return "edge"
    mxb = job["bounds"][1]
    return balloons_land(ctx, job, off, k,
                         (mxb[0] + off[0], mxb[1] + off[1]))[1]


def balloon_plan(m, views, id_by_path, ctx=None, offs=None, items=None):
    """Which view balloons each part number — one balloon per P.NO. on the
    whole sheet (issue #5).

    A part is ballooned in the view where it reads best: the manifest's
    `balloon_in` if it says, else the detail view that lists it (small
    parts are put in a detail precisely so they can be ballooned there),
    else the view that can actually point at it.

    That last test is the part the sheet used to get wrong (issue #32):
    the front view was taken whenever it HELD the part, whether or not it
    draws any of it, so a logger buried in the hull was ballooned on the
    outside view, where its arrow had nothing of its own to land on and
    fell back to the instance's centre — a point inside the part in front
    of it. The views are ranked by what the arrow can land on there, best
    first, and the manifest's own choice is still kept whatever it costs.
    """
    asm = m.get("assembly_sheet") or {}
    forced = {str(k): v for k, v in (asm.get("balloon_in") or {}).items()}
    hidden = not_shown_ids(m)           # listed in the table, not ballooned
    in_detail = {}
    for d in asm.get("detail_views") or []:
        for pid in d.get("balloons") or []:
            in_detail[str(pid)] = f"detail:{d.get('label', 'B')}"
    for d in asm.get("local_sections") or []:
        # a local section is cut for the parts it lists, the way a detail
        # is drawn for the ones it lists (issue #45)
        for pid in d.get("balloons") or []:
            in_detail[str(pid)] = local_key(d)
    plan = {}
    # on a GENERAL ARRANGEMENT the things ballooned are the SUB-ASSEMBLIES,
    # one balloon each, landing on that sub-assembly's own ink — the view's
    # instances having been collapsed to say so (issue #46)
    things = [{"part_id": it} for it in (items or [])] if items is not None \
        else m["parts"]
    for part in things:
        pid = str(part["part_id"])
        if pid in hidden:
            continue                    # its row carries it instead (#45)
        want = forced.get(pid) or in_detail.get(pid)
        # a local section comes after the views proper: a part the front
        # view or the section can point at keeps its balloon there, and
        # one with only a shared edge takes the cut made for it (#45)
        order = ([want] if want else []) + ["front", "section"] \
            + sorted(v for v in views if str(v).startswith("local:"))
        cands = []
        for rank, view in enumerate(order):
            k = instance_index(views.get(view), part["part_id"], id_by_path)
            if k is None:
                continue
            if want and view == want:
                cands = [(0, rank, view, k)]   # the manifest said so
                break
            cands.append((LANDING_RANK.get(
                landing_kind(ctx, views.get(view), (offs or {}).get(
                    view, (0.0, 0.0)), k), 0), rank, view, k))
        if cands:
            _kind, _rank, view, k = min(cands)
            plan[pid] = (view, k)
    return plan


def nearest_twin(ctx, job, off, k, knee, id_by_path) -> int:
    """Which instance of balloon k's part to point at: the one whose arrow
    has the shortest way to come (issue #89).

    A part used several times has ONE balloon, and it pointed at the first
    instance the model lists. With the column on the left, that sent a
    leader right across the plan to the far bolt of six, past an identical
    one on its own side. Only a twin the view can point at as well is
    taken, and a tie keeps the one it had."""
    if not id_by_path:
        return k
    insts = job.get("instances", [])
    mine = id_by_path.get(insts[k]["name"])
    if mine is None:
        return k

    def cost(j):
        pt, kind = balloons_land(ctx, job, off, j, knee)
        return (LANDING_RANK.get(kind, 0), round(abs(pt[0] - knee[0]), 3))

    best, least = k, cost(k)
    for j, inst in enumerate(insts):
        if j != k and id_by_path.get(inst["name"]) == mine:
            c = cost(j)
            if c < least:
                best, least = j, c
    return best


def instance_index(job, part_id, id_by_path):
    """Which instance of a view is this part number, or None."""
    if job is None:
        return None
    for k, inst in enumerate(job.get("instances", [])):
        if id_by_path.get(inst["name"]) == part_id:
            return k
    return None


# -------------------------------------------------------- parts table
# The table grows upward from the title block in rows of PARTS_ROW_H. It
# shares the drawing area with the views, so a long one has to give way —
# in the order the user asked for: group the small bought-out hardware into
# one row per kind, then continue onto a second sheet. Text is NEVER shrunk
# below the template's own floor (musa_writer.PARTS_TEXT_FLOOR).
TABLE_AREA_FRAC = 0.55      # most of the drawing area a table may occupy


COMMON_GROUP = "COMMON TO SUB-ASSEMBLIES"
TOP_GROUP = "TOP LEVEL"


def _top_labels(analysis) -> dict:
    # an analysis written before v0.5.0 has names, not paths
    return {(n.get("path") or n.get("name", "")):
            n.get("label") or n.get("path") or n.get("name", "")
            for n in fc_tree.flatten(analysis["assembly"].get("instances")
                                     or [])}


# --------------------------------------------- a drawing SET (issue #46)
# A product with several sub-assemblies is drawn as a GENERAL ARRANGEMENT —
# the whole thing, ballooned and listed by SUB-ASSEMBLY, each item one
# sub-assembly with its own drawing number and quantity — plus one assembly
# sheet per sub-assembly, each at its own scale with a cut plane chosen to
# show its own small parts.
#
# v0.19.0 could draw the second kind only by analysing each sub-assembly
# document as if it were the top one, in a working copy of its own: five
# sub-assemblies meant five working copies, and nothing tied the sheets
# into one set. It could not draw the first at all — balloons and rows were
# per PART, and a sub-assembly appeared only as a heading row with no item
# number of its own.
#
# So `sub_assembly_sheets` is a list of further assembly sheets, each
# naming the `document` it draws and the `analysis` of that document (the
# one /analyse wrote for it — a sub-assembly's cut plane is stated in its
# OWN coordinates, which the top assembly's analysis does not carry), and
# `assembly_sheet.items: "sub_assembly"` makes the GA list and balloon
# those documents rather than their parts.
ITEM_MODES = ("part", "sub_assembly")


def item_mode(asm) -> str:
    return str((asm or {}).get("items") or "part")


def sub_sheets(m) -> list:
    return list(m.get("sub_assembly_sheets") or [])


def sub_document(m, spec) -> str:
    """The assembly document one sub-assembly sheet draws, absolute.

    Named relative to the model directory, as /analyse names one (issue
    #45), or absolutely."""
    doc = str(spec.get("document") or "")
    if not doc:
        return ""
    p = Path(doc)
    return str(p if p.is_absolute() else Path(m.get("model_dir") or ".") / p)


def sub_tag(spec, i) -> str:
    """The projection-id prefix for one sub-assembly sheet: its own, so
    two of them cannot collide and neither can collide with the GA's."""
    return f"sub{i}"


def sub_instances(m, analysis) -> list:
    """Each `sub_assembly_sheets` entry with the GA instances it owns.

    Returns [(spec, [instance path, ...])] in manifest order: a
    sub-assembly used twice has two paths and ONE item, as a part used
    twice has one row (issue #9). The entry is matched by the document it
    names, which is what the analysis records as `target_file` — by the
    FILE, not by the spelling: /analyse records the path FreeCAD opened
    the document by, and the manifest's own join need not match it
    character for character (a symlinked model directory, a folder named
    two ways). Only when no file matches is the BASE NAME tried, so two
    sub-assemblies kept as `left/jig.FCStd` and `right/jig.FCStd` are
    still told apart."""
    nodes = [n for n in fc_tree.flatten(analysis["assembly"].get("instances")
                                        or [])
             if n.get("kind") == "assembly" and n.get("target_file")]
    out = []
    for spec in sub_sheets(m):
        doc = sub_document(m, spec)

        def owned(same):
            return [n.get("path") or n.get("name", "") for n in nodes
                    if same(str(n["target_file"]))]

        paths = owned(lambda f: os.path.realpath(f) == os.path.realpath(doc)) \
            or owned(lambda f: Path(f).name == Path(doc).name)
        # only the FIRST level: a sub-assembly inside a sub-assembly is
        # that one's item, and the GA lists what it is itself built from
        out.append((spec, sorted(p for p in paths if "/" not in p)))
    return out


def item_groups(m, analysis) -> dict:
    """{instance path -> the item number that path belongs to}.

    A sub-assembly item's ink is every instance under it, so this maps
    the LEAVES too: "SKIRT/PLATE" is item 01's as much as "SKIRT" is."""
    out = {}
    for spec, paths in sub_instances(m, analysis):
        item = str(spec.get("item") or spec.get("drg_no") or "")
        for path in paths:
            out[path] = item
    return out


def collapse_instances(job, groups):
    """One instance per GROUP, its ink and its box the union of the
    members' (issue #46).

    A balloon on a general arrangement points at a SUB-ASSEMBLY, so the
    ink that is "its own and no other's" is the ink of all its parts
    together — and what it must be told apart from is the OTHER
    sub-assemblies, not its own siblings. Collapsing the view's instances
    says exactly that, and every test downstream (own_ink_spot,
    cut_area_spots, landing_kind) then asks the right question without
    knowing this happened."""
    if job is None or not groups:
        return job
    merged: dict = {}
    for inst in job.get("instances") or []:
        path = inst.get("name", "")
        head = path.split("/")[0]
        key = groups.get(path) or groups.get(head)
        if key is None:
            merged[path] = dict(inst)          # not under any item: its own
            continue
        cur = merged.get(key)
        if cur is None:
            merged[key] = {"name": key, "label": key,
                           "bbox": list(inst["bbox"]),
                           "edges": list(inst.get("edges") or [])}
            continue
        bb, nb = cur["bbox"], inst["bbox"]
        cur["bbox"] = [min(bb[0], nb[0]), min(bb[1], nb[1]),
                       max(bb[2], nb[2]), max(bb[3], nb[3])]
        cur["edges"] = cur["edges"] + list(inst.get("edges") or [])
    for inst in merged.values():
        bb = inst["bbox"]
        inst["center"] = [(bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0]
    out = dict(job)
    out["instances"] = list(merged.values())
    return out


def group_usage(part, analysis) -> dict:
    """{sub-assembly label: how many of this part are used under it}.

    Counted once per INSTANCE PATH, so a part used four times inside one
    sub-assembly counts four there (not once in four groups, which is how
    an O-ring with qty 4 came out as qty 16 — issue #9), and the totals
    add up to part_usage's own qty. "" is the top level."""
    usage = analysis["assembly"].get("part_usage") or {}
    paths = (usage.get(part["file"]) or {}).get("used_in") or []
    if not paths:
        return {}
    labels = _top_labels(analysis)
    out: dict = {}
    for path in paths:
        head = path.split("/")[0]
        g = "" if head == path else labels.get(head, head)
        out[g] = out.get(g, 0) + 1
    return out


def sub_assembly_qty(analysis) -> dict:
    """{label: how many times that top-level sub-assembly is used} — the
    quantity a heading row states. It is the sub-assembly's OWN count, not
    the number of parts or instances under it (issue #9)."""
    out: dict = {}
    for n in fc_tree.flatten(analysis["assembly"]["instances"]):
        path = n.get("path") or n.get("name", "")
        if "/" in path or n.get("kind") != "assembly":
            continue
        label = n.get("label", path)
        out[label] = out.get(label, 0) + 1
    return out


def _group_of(part, analysis, m):
    """The sub-assembly labels a part is used under (one entry per use)."""
    counts = group_usage(part, analysis)
    return [g for g, n in counts.items() if g for _ in range(n)]


def hardware_kind(part):
    """What makes two bought-out items 'the same kind' for one table row."""
    return (part.get("description", ""), part.get("material", ""),
            part.get("drg_no", ""))


def item_rows(m, analysis, total=None):
    """The GENERAL ARRANGEMENT's rows, one per SUB-ASSEMBLY (issue #46).

    Each item is a sub-assembly: its description, how many of it the
    product uses, and the drawing number of its OWN sheet — which is what
    sends the reader there. Its parts get no rows at all; they are listed
    on that sheet. A sub-assembly used twice is one row of two, as a part
    used twice is (issue #9)."""
    rows = []
    for spec, paths in sub_instances(m, analysis):
        rows.append({"kind": "item", "spec": spec, "qty": len(paths) or 1})
    if total or (total is None and rows):
        rows.append({"kind": "total",
                     "qty": sum(r["qty"] for r in rows)})
    return rows


def parts_table_plan(m, analysis, max_rows, group_by="none",
                     group_hardware=None, total=None, items="part"):
    """Rows for the parts table, with the fallbacks the sheet may need.

    Returns (rows, report). Each row is a dict: kind "head" (a sub-assembly
    heading), "part" (one part), "group" (several bought-out items of one
    kind), "item" (one whole sub-assembly, issue #46) or "total". `report`
    names the fallback actually used, so /draw can say so rather than
    quietly dropping something.

    Everything here is OPT-IN: with the defaults the table is exactly what
    it has always been, one row per manifest part in manifest order, so an
    existing sheet redraws byte for byte.
    """
    parts = list(m["parts"])
    report = {"fallbacks": [], "rows": 0, "sheets": 1}
    if items == "sub_assembly":
        rows = item_rows(m, analysis, total)
        report["rows"] = len(rows)
        if len(rows) > max_rows:
            report["fallbacks"].append(
                f"continuation sheet ({len(rows) - max_rows} rows of "
                f"{len(rows)} moved to sheet 2)")
            report["sheets"] = 2
        return rows, report
    head_qty = sub_assembly_qty(analysis) if group_by == "sub_assembly" \
        else {}

    def qty_of(part):
        """How many of this part the ASSEMBLY uses — once, from part_usage,
        whatever grouping the table ends up with (issue #9). The manifest's
        own count stands in when the analysis predates part_usage."""
        counts = group_usage(part, analysis)
        return sum(counts.values()) if counts else part.get("qty", 1)

    def home_of(part):
        """The ONE section this part's row belongs in. A part used under
        several sub-assemblies is listed once, in a common section: a row
        per (part, sub-assembly) would count it twice over."""
        if group_by != "sub_assembly":
            return ""
        named = [g for g in group_usage(part, analysis) if g]
        if not named:
            return TOP_GROUP
        if len(named) == 1 and len(group_usage(part, analysis)) == 1:
            return named[0]
        return COMMON_GROUP

    def build(group_hw):
        rows = []
        groups: dict = {}
        for part in parts:
            groups.setdefault(home_of(part), []).append(part)
        # named sub-assemblies first, then the parts no single one owns;
        # every row sits under a heading that says what it belongs to
        order = sorted(g for g in groups if g not in ("", COMMON_GROUP,
                                                      TOP_GROUP))
        order += [g for g in (COMMON_GROUP, TOP_GROUP, "") if g in groups]
        for name in order:
            members = groups[name]
            if name and (len(order) > 1 or name not in (COMMON_GROUP,
                                                        TOP_GROUP)):
                rows.append({"kind": "head", "text": name,
                             "qty": head_qty.get(name)})
            hw, rest = [], []
            for part in members:
                (hw if group_hw and not part.get("sheet", True)
                 else rest).append(part)
            for part in rest:
                rows.append({"kind": "part", "part": part,
                             "qty": qty_of(part)})
            kinds: dict = {}
            for part in hw:
                kinds.setdefault(hardware_kind(part), []).append(part)
            for kind, members_hw in kinds.items():
                if len(members_hw) == 1:
                    # one P.NO. of a kind is just that part's own row —
                    # "1 ITEMS" against a single number says nothing
                    rows.append({"kind": "part", "part": members_hw[0],
                                 "qty": qty_of(members_hw[0])})
                    continue
                rows.append({"kind": "group", "parts": members_hw,
                             "qty": sum(qty_of(p) for p in members_hw)})
        return rows

    rows = build(bool(group_hardware))
    if len(rows) > max_rows and group_hardware is None:
        # fallback 1: one row per kind of bought-out hardware
        grouped = build(True)
        if len(grouped) < len(rows):
            rows = grouped
            report["fallbacks"].append("grouped bought-out hardware by kind")
    # a TOTAL row belongs to a GROUPED table ("quantities per group and in
    # total"); an ungrouped one is the plain list it has always been
    if total or (total is None and any(r["kind"] == "head" for r in rows)):
        # the sum of the rows, which is the sum of part_usage: counting the
        # manifest again here is how a grouped table and its TOTAL could
        # disagree (issue #9)
        rows.append({"kind": "total",
                     "qty": sum(r.get("qty") or 0 for r in rows
                                if r["kind"] in ("part", "group"))})
    if len(rows) > max_rows:
        # fallback 2: the rest goes on a continuation sheet
        report["fallbacks"].append(
            f"continuation sheet ({len(rows) - max_rows} rows of "
            f"{len(rows)} moved to sheet 2)")
        report["sheets"] = 2
    report["rows"] = len(rows)
    return rows, report


# which ROW a SIZE or REMARKS value is being read for (issue #48)
CELL_ROWS = ("sheet", "assembly")


def stated_cell(part, key, row="sheet"):
    """What the manifest states for this cell on this row, or None.

    cell_value turns "nothing stated" into the dash the cell prints;
    a computed cell has to tell the two apart (issue #43)."""
    v = part.get(key)
    if isinstance(v, dict):
        v = v.get(row)
    v = str(v if v is not None else "").strip()
    return v or None


def cell_value(part, key, row="sheet") -> str:
    """A parts-table cell the manifest may fill (issue #39).

    SIZE and REMARKS always printed "-", and for a part with no sheet of
    its own that row is the ONLY place the vendor learns how it is made:
    a stock item cut to length, a bought-out fastener with a grade and a
    finish. The size then had to be squeezed into DESCRIPTION and the
    rest moved into the general notes, away from the row it belongs to.
    Unstated, the cell is the dash it always was.

    ONE KEY SERVED TWO ROWS (issue #48): a part is listed twice — on its
    own sheet and on the assembly's table — and a remark often belongs
    to only one of them. "STACK BUILT FROM KIT PER TRIM RECORD (NOTE 2)"
    is true on the assembly, where note 2 is the trim note, and says
    something else on the part's own sheet, where note 2 is a different
    note. So the value may be stated per row —
    `{"sheet": "...", "assembly": "..."}` — and a plain string still
    means both, which is every manifest written before this. A row the
    long form does not name is the dash: saying it of the assembly says
    nothing about the part's own sheet."""
    return stated_cell(part, key, row) or "-"


def common_cell(parts, key, row="sheet") -> str:
    """The value every one of `parts` states for `key`, or "-"."""
    vals = {cell_value(p, key, row) for p in parts}
    return vals.pop() if len(vals) == 1 else "-"


NOT_SHOWN_REMARK = "NOT SHOWN, SEE NOTE"


def not_shown_ids(m) -> set:
    """The P.NO.s the manifest says this sheet does not balloon
    (issue #45).

    A vent screw inside an end plug, behind the cut plane, is drawn by no
    view and cut by no section: there is nothing of its own for an arrow
    to land on, and a balloon on the edge it shares with the plug names
    the wrong part. When no section can reach it, the honest sheet lists
    it in the table and says in a note where it goes — which is what
    `not_shown` asks for."""
    asm = m.get("assembly_sheet") or {}
    return {str(pid) for pid in (asm.get("not_shown") or [])}


def parts_row_cells(row, analysis, m):
    """The eight title-block cells for one planned row."""
    if row["kind"] == "head":
        # a heading carries no item number, and its QTY is the
        # SUB-ASSEMBLY's own quantity — blank where it has none, as the
        # common and top-level sections do (issue #9)
        qty = row.get("qty")
        return {"pno": "", "description": row["text"],
                "qty": "" if qty is None else str(qty),
                "drg_no": "", "material": "", "size": "", "weight": "",
                "remarks": "SUB-ASSEMBLY" if qty is not None else ""}
    if row["kind"] == "total":
        return {"pno": "", "description": "TOTAL", "qty": str(row["qty"]),
                "drg_no": "", "material": "", "size": "", "weight": "",
                "remarks": ""}
    if row["kind"] == "item":
        # a GENERAL ARRANGEMENT item: one whole sub-assembly, whose own
        # sheet carries its parts. Its DRG NO. is what sends the reader
        # there, so that cell is the row's whole point (issue #46).
        spec = row["spec"]
        return {"pno": str(spec.get("item") or ""),
                "description": str(spec.get("description") or ""),
                "qty": str(row["qty"]),
                "drg_no": str(spec.get("drg_no") or ""),
                "material": str(spec.get("material") or "-"),
                "size": str(spec.get("size") or "-"),
                "weight": str(spec.get("weight") or "-"),
                "remarks": str(spec.get("remarks") or "SEE DRG")}
    if row["kind"] == "group":
        # one entry per P.NO., however many of each the assembly uses:
        # repeating a number once per instance printed "17, 17, 17, 17"
        # against a quantity counted twice over (issue #9)
        seen, nums = set(), []
        for p in row["parts"]:
            n = disp_no(p["part_id"])
            if n not in seen:
                seen.add(n)
                nums.append(n)
        first = row["parts"][0]
        # one row standing for several parts can only state what they all
        # state (issue #39): a size or a remark true of one of them would
        # read as true of the lot. The item count is the group's own fact
        # and is kept whatever the parts say.
        common = common_cell(row["parts"], "remarks", "assembly")
        return {"pno": ", ".join(nums),
                "description": first["description"], "qty": str(row["qty"]),
                "drg_no": first["drg_no"], "material": first["material"],
                "size": common_cell(row["parts"], "size", "assembly"),
                # a group row's own weight is nobody's: it prints what
                # every member of it states, which is the dash unless
                # they all say the same thing (issues #39, #43)
                "weight": common_cell(row["parts"], "weight", "assembly"),
                "remarks": (f"{common}, {len(nums)} ITEMS" if common != "-"
                            else f"{len(nums)} ITEMS")}
    part = row["part"]
    wkg = part_weight_kg(analysis, part)
    qty = row.get("qty")
    mine = cell_value(part, "remarks", "assembly")
    return {"pno": disp_no(part["part_id"]),
            "description": part["description"],
            "qty": str(part["qty"] if qty is None else qty),
            "drg_no": part["drg_no"], "material": part["material"],
            # this is the ASSEMBLY's table: a value stated per row is read
            # for that row, and the part's own sheet reads its own (#48)
            "size": cell_value(part, "size", "assembly"),
            "weight": weight_cell(part, wkg, "assembly"),
            # ... and a part that states remarks for its own sheet alone
            # states none here, so the NOT SHOWN row still gets its own
            "remarks": (mine
                        if str(part["part_id"]) not in not_shown_ids(m)
                        or mine != "-"
                        # no balloon points at this row, so the row has to
                        # say so and send the reader to the note (#45)
                        else NOT_SHOWN_REMARK)}


# ----------------------------------------------------------- title block

def titleblock_replacements(m, sheet):
    # Each DRG NO. is an independent document: SHEET 1 OF 1 unless a part is
    # split across sheets under one DRG NO. (manifest "sheet_of": [i, n]).
    # NEVER numbered across the print set.
    num, den = parse_scale(sheet["scale"])
    label = sheet.get("scale_label") or f"{num}:{den}"
    si, sn = sheet.get("sheet_of", [1, 1])
    return {
        "SCALE : 1:1": f"SCALE : {label}",
        "SHEET 9": f"SHEET {si} OF {sn}",
        "00": sheet.get("rev", m.get("rev", "00")),
        "DESCRIPTION: \nCONNECTING CHAMBER":
            f"DESCRIPTION: \n{sheet['description']}",
        "DRG. NO.     \nRES-GB-350T-CC-01":
            f"DRG. NO.     \n{sheet['drg_no']}",
    }


# ---------------------------------------------------------------- sheets

def disp_no(pid) -> str:
    """P.NO. display form: no leading zeros (stroke font slashes zeros,
    "02" would read as a diameter callout)."""
    try:
        return str(int(str(pid)))
    except ValueError:
        return str(pid)



# revision-table cell columns (REV, DESCRIPTION, REVISED BY, APPROVED BY,
# DATE) and the three row baselines of the template's "-" placeholders
REV_COLS = (80.72697303959285, 281.445892556294, 557.502500627168,
            646.231785341799, 734.961070056459)
REV_ROW_YS = (1587.9783693373156, 1559.5849982286345, 1531.1916271199552)


def rev_row_positional(m=None, sheet=None, ctx=None):
    """Fill revision-table rows from the sheet's "revisions" (falling back
    to the manifest-level list); default: one INITIAL RELEASE row. The
    revision table hugs the sheet's right edge AND its top, so on a bigger
    paper its columns travel with one (SheetContext.fx) and its rows with
    the other (fy) -- on A3 portrait the rows were written 683.7 units below
    their own table and every cell printed '-'."""
    from common import today
    fx = ctx.fx if ctx is not None else (lambda x: x)
    fy = ctx.fy if ctx is not None else (lambda y: y)
    revs = ((sheet or {}).get("revisions")
            or (m or {}).get("revisions")) or [
        {"rev": "00", "desc": "INITIAL RELEASE", "by": "Er. P. PRANAY",
         "date": None}]
    out = []
    for row_y, rv in zip(REV_ROW_YS, revs[:len(REV_ROW_YS)]):
        vals = (rv.get("rev", "-"), rv.get("desc", "-"),
                rv.get("by", "Er. P. PRANAY"), rv.get("approved", "-"),
                rv.get("date") or today())
        for x, val in zip(REV_COLS, vals):
            out.append({"content": "-", "x": fx(x), "y": fy(row_y),
                        "new": val})
    return out


# Densities in g/cm3, matched WORD-WISE against the manifest MATERIAL string
# (longest key wins, so "MILD STEEL" beats "STEEL" and "STAINLESS" beats "SS").
# A part may override outright with "density_g_cm3".
DENSITY_G_CM3 = {
    "ACRYLIC": 1.19, "PMMA": 1.19, "PERSPEX": 1.19,
    "MILD STEEL": 7.85, "STEEL": 7.85, "MS": 7.85, "EN8": 7.85, "EN24": 7.85,
    "STAINLESS": 7.90, "SS": 7.90, "SS304": 7.90, "SS316": 8.00,
    "CAST IRON": 7.20,
    "ALUMINIUM": 2.70, "ALUMINUM": 2.70, "AL": 2.70,
    "BRASS": 8.50, "BRONZE": 8.80, "COPPER": 8.96,
    "NYLON": 1.14, "PA6": 1.14, "PTFE": 2.20, "TEFLON": 2.20,
    "POLYPROPYLENE": 0.90, "PP": 0.90, "HDPE": 0.95, "UHMWPE": 0.93,
    "POLYCARBONATE": 1.20, "PC": 1.20, "DELRIN": 1.41, "POM": 1.41,
    "PVC": 1.40, "PVDF": 1.78, "EPOXY": 1.20, "RUBBER": 1.20,
}
# Designation FAMILIES. A name table is always incomplete -- this one knew
# ACRYLIC and POLYCARBONATE but not AA5052-H32, AA6063-T6, AISI 304, PPS GF40
# or SILICONE, so six materials fell through to steel and 24 sheets of one pack
# printed a mass up to 4.8x the truth. These patterns catch the standard ways
# an alloy or polymer is actually written on a drawing.
DENSITY_PATTERNS = tuple((re.compile(p), rho) for p, rho in (
    (r"\bEN\s?AC-\d{5}\b", 2.74),           # cast aluminium, EN 1706
    (r"\bAA\s?\d{4}\b", 2.70),               # wrought aluminium, AA5052 etc.
    (r"\bA[AlL]?\s?6\d{3}[-\s]?T\d\b", 2.70),
    (r"\bAISI\s?3\d{2}\b", 7.90),           # austenitic stainless
    (r"\bAISI\s?4\d{2}\b", 7.70),           # ferritic / martensitic
    (r"\b(SGCC|SPCC|GI SHEET|GALVANISED|GALVANIZED)\b", 7.85),
    (r"\bPPS\b.*\bGF\d{2}\b", 1.65),       # glass-filled PPS
    (r"\bPPS\b", 1.35),
    (r"\bPA66\b.*\bGF\d{2}\b", 1.38),
    (r"\bSILICONE\b", 1.25),
    (r"\bFR4\b", 1.85),
    (r"\bTITANIUM\b|\bTI6AL4V\b", 4.43),
))

DEFAULT_DENSITY_G_CM3 = 7.85    # mild steel — the pipeline's original default


def material_density(material: str | None) -> float | None:
    """g/cm3 for a title-block MATERIAL string, or None if it is not
    recognised. None means the caller must NOT print a weight: a silent fall
    back to mild steel is how a 0.60 kg aluminium box came to print 1.76 kg.
    The longest matching name wins, then the designation families."""
    s = (material or "").upper()
    best = None
    for key, rho in DENSITY_G_CM3.items():
        if re.search(r"\b" + re.escape(key) + r"\b", s):
            if best is None or len(key) > len(best[0]):
                best = (key, rho)
    if best:
        return best[1]
    for rx, rho in DENSITY_PATTERNS:
        if rx.search(s):
            return rho
    return None


def part_weight_kg(analysis, part):
    """Solid volume x the density implied by the part's MATERIAL. Steel was
    hardcoded until acrylic showed up and a 0.80 kg lid printed as 5.26 kg."""
    if part.get("density_g_cm3") == 0:
        # explicit "unknown": a bought-out item whose real mass we do not
        # know. Printing a figure derived from a schematic model would be
        # fabricated data — the WEIGHT cell shows "-" instead.
        return None
    for a in analysis["parts"]:
        if a["file"] == part["file"]:
            rho = part.get("density_g_cm3") or \
                material_density(part.get("material"))
            if not rho:
                # unrecognised: print "-" and let the sheet say why, rather
                # than state a mass computed from the wrong material
                return None
            return a["bodies"][0]["volume_mm3"] * rho * 1e-6
    return None


def weight_cell(part, wkg, row="sheet") -> str:
    """The WEIGHT cell: what the manifest states for this row, else the
    modelled solid's own mass (issue #43).

    The computed value is the mass of the solid that was MODELLED, which
    for a sheet drawing one representative of a family is one member of
    it: a tabulated drawing's other variants differ in size, and a kit
    row stands for a set of parts of which the model is one. The cell
    then printed that member's mass and the reader took it for the
    family's. `"weight": "SEE KIT TABLE"` (or per row, as SIZE and
    REMARKS may be) says what it really is."""
    return stated_cell(part, "weight", row) or weight_label(wkg)


def weight_label(wkg) -> str:
    """WEIGHT cell text. Small hardware rounds to 0.00 kg, which reads as
    "not weighed" — drop to grams rather than print a zero."""
    if not wkg:
        return "-"
    if wkg < 0.01:
        return f"{wkg * 1000.0:.2f} g".replace(".00 g", " g")
    return f"{wkg:.2f} kg"


def _claim_view(layout, job, off, name):
    mn, mx = job["bounds"]
    layout.claim((mn[0] + off[0], mn[1] + off[1],
                  mx[0] + off[0], mx[1] + off[1]), name, "view")


def _view_label(ctx, layout, job, off, textstr, standoffs=None,
                shifts=(0.0,)):
    """View caption, centered under the view. Placed AFTER that view's dims
    (reference style: the caption sits below the dimension band), so its
    stand-off ladder has to reach past a couple of dim rows."""
    mn, mx = job["bounds"]
    h = ctx.mm(4.0)
    tw = mw.text_w(textstr, h)
    cx = (mn[0] + mx[0]) / 2 + off[0]
    cands = [(cx - tw / 2 + tw * f, mn[1] + off[1] - ctx.mm(d) - h)
             for d in (standoffs
                       or (8.0, 12.0, 16.0, 20.0, 24.0, 28.0, 32.0))
             for f in shifts]
    # fallback: beside the view (tight sheets where the below-band is full)
    cands += [(mx[0] + off[0] + ctx.mm(d),
               (mn[1] + mx[1]) / 2 + off[1] - h / 2)
              for d in (8.0, 14.0)]
    cands += [(mn[0] + off[0] - tw - ctx.mm(d),
               (mn[1] + mx[1]) / 2 + off[1] - h / 2)
              for d in (8.0, 14.0)]
    r = layout.place(cands, tw, h, f"label-{textstr}")
    if r is None:
        return []
    layout.labels.append((r, textstr))
    return [mw.mtext((r[0] + tw / 2, r[3]), textstr, h, attach=1)]



def shaded_png(stem: str) -> Path:
    """Where /shaded puts a sheet's pictorial (export.py stamps the same
    path). Read for its pixel aspect at draw time."""
    return SCRATCH_DIR / "shaded" / f"{stem}.png"


def stamp_entry(stem: str, rect) -> dict:
    """What sheets.json says about a sheet's shaded pictorial: the PNG and
    the box to stamp it into — and NOTHING AT ALL for a sheet that said it
    has no room for one (`"pictorial": false`), which reserved no box and
    has no rect to stamp into. /export reads the key only when it is
    there, so a sheet without a pictorial plots as it is drawn."""
    if not rect:
        return {}
    return {"stamp": {"png": f"output/work/shaded/{stem}.png",
                      "rect": list(rect)}}


PICTORIAL_SIZES = ((42.0, 36.0), (36.0, 31.0), (30.0, 26.0))


def view_zone(ctx, part, view, job, off):
    """A view's rect grown by the dimension gutter each of its sides needs.
    The gutters are still EMPTY when the pictorial box is placed (dims come
    later), so anything reserving space up front has to respect them or it
    takes a dimension's only spot — that is how a slot-height dim and a
    depth dim went missing under the pictorial (round-8 QA)."""
    mn, mx = job["bounds"]
    return (mn[0] + off[0] - dim_gutter(ctx, part, view, "left"),
            mn[1] + off[1] - dim_gutter(ctx, part, view, "bottom"),
            mx[0] + off[0] + dim_gutter(ctx, part, view, "right"),
            mx[1] + off[1] + dim_gutter(ctx, part, view, "top"))


def pictorial_box(ctx, layout, png=None, zones=(), floor=None):  # noqa: C901
    """Reserved box for the shaded pictorial: top-right of the drawing area
    by preference, sliding left along the top band (then the bottom band)
    and shrinking through PICTORIAL_SIZES until it is clear of every view's
    outline AND dimension gutters (`zones`). The box frame is drawn; the
    interior stays EMPTY in the .musa (no raster records exist) — export.py
    stamps the PNG into it via musa_plot --stamp.

    The stamp rect LETTERBOXES: the largest rect of the image's own aspect
    (read from the PNG's IHDR, never assumed) that fits the box interior,
    centred in it. Stretching the image to the box would be a non-uniform
    scale, which this pipeline does not do — anywhere.
    The band between the furniture is searched first and the whole sheet
    only if no size fits there, so a widened sheet keeps the box in the
    same corner as before and the room beside the title block is a last
    resort before the box is simply parked (issue #28).
    Returns (records, stamp_rect)."""
    pad, step = ctx.mm(2.0), ctx.mm(3.0)
    spot = None
    for area in ctx.areas:
        ax0, ay0, ax1, ay1 = area
        base_y = (ay0 + pad if floor is None or area != ctx.draw_area
                  else floor + pad)
        for w_mm, h_mm in PICTORIAL_SIZES:
            w, hh = ctx.mm(w_mm), ctx.mm(h_mm)
            rows = [ay1 - pad - hh, base_y]      # top band first, then bottom
            n = max(0, int((ax1 - pad - w - ax0 - pad) / step))
            for yy in rows:
                for k in range(n + 1):           # slide right -> left
                    xx = ax1 - pad - w - k * step
                    r = (xx - ctx.mm(1.0), yy - ctx.mm(1.0),
                         xx + w + ctx.mm(1.0), yy + hh + ctx.mm(1.0))
                    if not layout.inside(r) or layout.collides(r) \
                            or any(Layout._overlap(r, z, 0.0)
                                   for z in zones):
                        continue
                    spot = (xx, yy, w, hh)
                    break
                if spot:
                    break
            if spot:
                break
        if spot:
            break
    if spot is None:      # nowhere clear: keep the house corner, smallest box
        w, hh = ctx.mm(PICTORIAL_SIZES[-1][0]), ctx.mm(PICTORIAL_SIZES[-1][1])
        ax1, ay1 = ctx.draw_area[2], ctx.draw_area[3]
        spot = (ax1 - pad - w, ay1 - pad - hh, w, hh)
    x0, y0, w, hh = spot
    x1, y1 = x0 + w, y0 + hh
    layout.claim((x0 - ctx.mm(1.0), y0 - ctx.mm(1.0),
                  x1 + ctx.mm(1.0), y1 + ctx.mm(1.0)),
                 "pictorial-box", "pictorial")
    # the check reads the finished sheet and would otherwise take this
    # frame for a view of its own (issue #20)
    ctx._pictorial_box = (x0, y0, x1, y1)
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for e0, e1 in zip(pts, pts[1:] + pts[:1]):
        layout.keep_off.append((e0, e1, "the pictorial box"))
    recs = [mw.polyline(pts, closed=True)]
    inset = ctx.mm(1.0)
    iw, ih = w - 2 * inset, hh - 2 * inset
    size = png_size(png) if png else None
    aspect = (size[0] / size[1]) if size else 1.0
    # box wider than the image -> height is the limit, and vice versa
    sw, sh = (ih * aspect, ih) if iw / ih > aspect else (iw, iw / aspect)
    return recs, (x0 + inset + (iw - sw) / 2, y0 + inset + (ih - sh) / 2,
                  sw, sh)


def content_balance(layout):
    """(left_clearance, right_clearance) of the DRAWN content inside the
    drawing area. The reserved boxes are excluded — they hug the frame by
    design. The notes block counts only when it sits in the sheet's
    ANNOTATION column (right of centre, where the callouts and FCF stacks
    live): there it is part of that column's mass, and ignoring it reported
    a sheet as centred while its margins were 23 mm and 2 mm (round-8 QA,
    sheet 04). A block banded across the bottom or hugging the opposite
    frame is placed there by design and would only drag the views off
    centre."""
    mid = (layout.area[0] + layout.area[2]) / 2.0
    xs = [(c[0], c[2]) for c in layout.claims
          if c[5] not in ("reserved", "pictorial")
          and (not c[4].startswith("notes-block")
               or (c[0] > mid and c[2] - c[0] > (layout.area[2]
                                                 - layout.area[0]) * 0.35))]
    if not xs:
        return 0.0, 0.0
    ax0, _, ax1, _ = layout.area
    return min(x[0] for x in xs) - ax0, ax1 - max(x[1] for x in xs)


def shift_segs(segs, dx):
    """The same segments with the view group's horizontal shift applied:
    seeded dimension ink belongs to the views, so it moves with them when
    _compose_part_sheet re-centres the group (issue #29)."""
    return [((a[0] + dx, a[1]), (b[0] + dx, b[1])) for a, b in segs]


def crossed_dim_ink(layout):
    """The dimension ink a CALLOUT's leader is left crossing on the
    finished sheet — a dimension LINE or an extension line (issues #29,
    #33).

    Standard practice puts the dimension columns nearest the view and the
    leader notes outboard of them, so the callouts are placed first and
    the overall dimensions after — which means that when a callout chose
    its knee, the extension lines of the length dimensions were not on
    the sheet yet. The engine cannot avoid what is not there, so the
    first pass is what tells it: these segments go back in as ink to
    avoid, and the sheet is composed once more.

    The WHOLE of each dimension goes back, line and extension lines
    alike, not only the segment that was crossed (issue #33): seeded with
    one extension line, a callout stepped one rung and crossed the next
    one along, which is the same dimension saying the same thing.

    A dimension that runs through a callout's WORDS is one of them too
    (issue #42): on a hinge plate's sheet the 25 mm width's extension line
    ran down through both lines of the bore's callout, no leader crossed it,
    and so the pass that would have moved the callout was never drawn."""
    ink = [(a, b, _ink_dim(w))
           for a, b, w in list(layout.ext_lines) + list(layout.dim_lines)]
    names = set()
    for tip, knee, lab in layout.leaders:
        if not str(lab).startswith(("callout-", "dim-")):
            continue
        names |= {w for a, b, w in ink if _segs_cross(tip, knee, a, b, 0.0)}
    for rect, _lab in layout.called_out():
        names |= {w for a, b, w in ink
                  if layout_check.seg_in_rect(a, b, rect, 0.0)}
    return [(a, b) for a, b, w in ink if w in names]


def close_labels(layout) -> int:
    """How many callouts of this sheet stand flush over one another closer
    than the lines of one note do (issue #34, Layout.reads_as_next)."""
    h = layout.ctx.mm(CALLOUT_TEXT_MM)
    lead = layout_check.STACK_LEADING * h
    words = layout.called_out()
    return sum(1 for a, _n in words for b, _m in words
               if a != b and layout_check.reads_as_next_line(a, b, h, lead))


def width_gdt(part) -> set:
    """The views whose GD&T hangs on a WIDTH's own dimension (issue #38):
    the datums and frames that stand at a location dimension, where the
    view's caption also wants to be (issue #42)."""
    g = part.get("gdt") or {}
    return {x.get("view", "front")
            for x in (g.get("datums") or []) + (g.get("frames") or [])
            if _target_width(x.get("target"))[0] is not None}


def _ink_dim(what) -> str:
    """Which DIMENSION a piece of claimed ink belongs to: its line and its
    extension lines are recorded under names of their own, and they are
    one dimension to a leader that has to keep off it."""
    s = str(what)
    for pre in ("an extension line of ", "the dimension "):
        if s.startswith(pre):
            return s[len(pre):]
    return s


def sheet_quality(ctx, layout):
    """How this composition READS, smallest best (issue #33).

    The layout check is the project's own answer to that question, and it
    reads the finished sheet rather than the engine's opinion of it — so
    when two compositions are weighed against each other, it is what they
    are weighed by: how many faults each one would be reported for, and
    then how much of the drawing their leaders cross. Keeping a callout
    off its own view's ink moves its arrow and every annotation placed
    after it settles around the moved one, which on a crowded sheet can
    cost more than it saves."""
    found = layout_check.check_sheet(
        ctx.render(), ctx.sheet_area, ctx.num / ctx.den,
        table_band=getattr(ctx, "_table_band", None),
        boxes=[b for b in (getattr(ctx, "_pictorial_box", None),) if b],
        blocks=getattr(ctx, "blocks", ()),
        furniture=getattr(ctx, "furniture", ()),
        cells=getattr(ctx, "_table_cells", ()),
        details=getattr(ctx, "_detail_circles", ()),
        labels=list(layout.labels))
    return (len(layout_check.faults(found)), leader_quality(layout))


def leader_quality(layout):
    """How well a finished composition's LEADERS read, smallest best
    (issue #33).

    Two leaders that cross say the wrong thing about the part, so they
    come first; then a leader riding an outline, then one across ink that
    belongs to something else — a dimension line, the cutting plane's
    sight arrows, the pictorial box — and last the drawing it crosses on
    its way out. Keeping a callout off its own view's ink moves its
    arrow, every later callout places itself around the moved one, and on
    a crowded sheet that can trade one long leader for a crossing. So the
    two compositions are drawn and the better one is kept, by this."""
    mine = [(t, k) for t, k, lab in layout.leaders
            if str(lab).startswith(("callout-", "dim-"))]
    crossings = sum(1 for i, (t1, k1) in enumerate(mine)
                    for t2, k2 in mine[i + 1:]
                    if _segs_cross(t1, k1, t2, k2, 0.0))
    other = list(layout.dim_lines) + list(layout.keep_off)
    over = 0
    for t, k in mine:
        round_it = layout.zones_round(t)     # it may cross those (#88)
        over += sum(1 for a, b, _w in other if (a, b) not in round_it
                    and _segs_cross(t, k, a, b, 0.0))
    ink = sum(view_ink_crossings(layout.ctx, layout.geom, t, k)
              for t, k in mine)
    along = sum(1 for t, k in mine
                if leader_runs_along(layout.ctx, layout.geom, t, k)
                > COLLINEAR_OK)
    return (crossings, along, over, ink)


def balance_regresses(trial, best, trial_gap, best_gap) -> bool:
    """Is this better-balanced trial worse in a way that matters?

    The balance pass only ever trims what the gutters left over, so a
    sheet that has to carry one more fault, cross one more of a
    dimension's extension lines, or drop an annotation altogether to
    look balanced is not better (issues #18, #29). The extension lines
    matter here because the trial SHIFTS the view group: the ink the
    earlier pass found moves with it, and a trial may meet a line the
    seed never named. The view's OWN ink is the same story (issue #33):
    the shift moves the callout's anchor with the view and its knee can
    land somewhere that reads worse, which a sheet does not become
    better by being centred."""
    return (bool(trial.unresolved) or trial_gap >= best_gap
            or len(trial.faults) > len(best.faults)
            or len(crossed_dim_ink(trial)) > len(crossed_dim_ink(best))
            or close_labels(trial) > close_labels(best)
            or leader_quality(trial) > leader_quality(best))


def build_part_sheet(m, part, proj):
    """Compose the sheet, then re-compose it with the view group shifted so
    the content sits centred: the dimension/callout gutters are NOT
    symmetric (a left-hand height dim column vs a section on the right), so
    centring the view boxes alone leaves the sheet visibly lopsided
    (round-5 QA D3). Iterates on the measured imbalance and keeps the best
    fully-resolved pass."""
    reserve, co_order, ext_ahead, off_ink = None, None, (), False
    late, pitch = False, False

    def score(p):
        u = p[2].unresolved
        # an annotation the sheet does not carry is the worst, and a
        # GD&T frame is the one with its own retry to come; after that,
        # an annotation the sheet carries BADLY (a leader with nowhere
        # clean to go, issue #18)
        return (len(u),
                sum(1 for x in u if x.startswith(("datum-", "fcf-"))),
                len(p[2].faults))

    best = _compose_part_sheet(m, part, proj)
    if any(u.startswith("callout-") for u in best[2].unresolved) \
            or best[2].faults:
        # a callout found no knee whose leader stays clear of the outlines
        # and of the leaders already down. Place them in the order their
        # arrows appear instead — a fan cannot cross itself (issue #18) —
        # one view at a time, since each view's knees are its own column,
        # and then across the sheet, which is the order to take when the
        # views' own leaders are what meet. Either pass is kept only if it
        # does better; a sheet whose callouts all placed keeps the order
        # the manifest gave them.
        for order in ("fan", "fan-across"):
            retry = _compose_part_sheet(m, part, proj, co_order=order)
            if score(retry) < score(best):
                best, co_order = retry, order
    if best[2].unresolved and any(u.startswith(("datum-", "fcf-"))
                                  for u in best[2].unresolved):  # noqa
        # A datum or a frame found no room on its own callout: give it one
        # by reserving the slot under that callout and re-composing, which
        # restacks the column around it (issue #7). Only then — a sheet
        # whose GD&T already placed keeps the layout it had.
        trial_reserve = gdt_reserve(best[0], part)
        retry = _compose_part_sheet(m, part, proj, reserve=trial_reserve,
                                    co_order=co_order)

        if score(retry) < score(best):
            # fewer failures wins; on a tie the pass that placed more of the
            # GD&T does, so the message names what is really in the way
            best, reserve = retry, trial_reserve
    def unhung(p):
        return len(getattr(p[2], "unhung", ()))

    if width_gdt(part) and (any(u.startswith(("datum-", "fcf-"))
                                for u in best[2].unresolved)
                            or unhung(best)):
        # A frame on a WIDTH hangs under that width's own dimension, and at
        # the foot of a view that is where the caption already stands. The
        # GD&T has that one place and the caption has a ladder, so it is
        # drawn with the caption placed last (issue #42).
        # A frame drawn beside its dimension with a leader (issue #103) is
        # drawn, but it is not hung on it, so a drawing that HANGS it wins
        # a tie.
        retry = _compose_part_sheet(m, part, proj, reserve=reserve,
                                    co_order=co_order, late_caption=True)
        if (score(retry), unhung(retry)) < (score(best), unhung(best)):
            best, late = retry, True
    # Two things the first pass could not know: where the overall
    # dimensions' extension lines would be, since the callouts are
    # placed before them (issue #29), and how much of its OWN view each
    # leader crosses on the way out (issue #33). Both are told to the
    # engine by composing again, and they INTERACT — a callout steered
    # off an extension line may dive across the view instead, and the
    # pass that keeps it off the view may then clear the extension line
    # too — so all the combinations are drawn and the one that READS
    # best is kept (sheet_quality: the layout check's own count of
    # faults, then the leaders' own quality). A tie keeps the earlier
    # pass, so a sheet nothing improves is the sheet it always was.
    seeds = crossed_dim_ink(best[2])
    for sd, av in (((), True), (seeds, False), (seeds, True)):
        if (sd and not seeds) or (not sd and not av):
            continue
        trial = _compose_part_sheet(m, part, proj, reserve=reserve,
                                    co_order=co_order, ext_ahead=sd,
                                    avoid_view_ink=av, late_caption=late)
        if (score(trial), sheet_quality(*trial[::2])) \
                < (score(best), sheet_quality(*best[::2])):
            best, ext_ahead, off_ink = trial, sd, av
    # A LABEL THAT READS AS THE NEXT LINE OF THE NOTE ABOVE IT (issue #34):
    # the same combinations again with the column's own pitch kept between
    # two callouts, weighed as before and then by how many still stand
    # that close. Asked only of a sheet that has one.
    def read(p):
        return (score(p), sheet_quality(*p[::2]), close_labels(p[2]))

    if close_labels(best[2]):
        for sd, av in (((), False), ((), True), (seeds, False),
                       (seeds, True)):
            if sd != () and not seeds:
                continue
            trial = _compose_part_sheet(m, part, proj, reserve=reserve,
                                        co_order=co_order, ext_ahead=sd,
                                        avoid_view_ink=av, late_caption=late,
                                        keep_pitch=True)
            if read(trial) < read(best):
                best, ext_ahead, off_ink, pitch = trial, sd, av, True
    # AND IN FAN ORDER, WHERE THE FINISHED SHEET STILL READS BADLY (issue
    # #34): the fan orders above were tried for what the ENGINE could not
    # place, before it was told about its own view's ink, the dimensions
    # to come or the column's pitch. A leader with one clean knee, taken
    # by the callout placed before it, needs the order and the rest
    # together.
    if sheet_quality(*best[::2])[0]:
        for order in ("fan", "fan-across"):
            for sd in ((), seeds) if seeds else ((),):
                trial = _compose_part_sheet(
                    m, part, proj, reserve=reserve, co_order=order,
                    ext_ahead=sd, avoid_view_ink=True, late_caption=late,
                    keep_pitch=True)
                if read(trial) < read(best):
                    best, co_order = trial, order
                    ext_ahead, off_ink, pitch = sd, True, True
    if best[2].unresolved:
        return best[0], best[1], best[2].report()
    ctx = best[0]
    dx, tol = 0.0, ctx.mm(0.5)
    # place_views has already centred the group WITH its gutters and its
    # annotation band; this loop only trims what is left over. Letting it
    # run free lets a frame-anchored notes block drag a view group halfway
    # across the sheet (round-8: the rod on sheet 02 ended against the left
    # frame), so the total correction is capped.
    limit = ctx.mm(8.0)
    for _ in range(3):
        lo, hi = content_balance(best[2])
        shift = (hi - lo) / 2.0
        shift = max(-limit - dx, min(limit - dx, shift))
        if abs(shift) <= tol:
            break
        trial = _compose_part_sheet(
            m, part, proj, dx=dx + shift, reserve=reserve,
            co_order=co_order, ext_ahead=shift_segs(ext_ahead, dx + shift),
            avoid_view_ink=off_ink, late_caption=late, keep_pitch=pitch)
        tlo, thi = content_balance(trial[2])
        if balance_regresses(trial[2], best[2], abs(thi - tlo),
                             abs(hi - lo)):
            break
        dx += shift
        best = trial
    return best[0], best[1], best[2].report()


def _compose_part_sheet(m, part, proj, dx=0.0, reserve=None,
                        co_order=None, ext_ahead=(), avoid_view_ink=False,
                        late_caption=False, keep_pitch=False):
    """One placement pass; `dx` shifts the whole view group (and therefore
    everything anchored to it) horizontally, and `reserve` keeps a slot
    under named size callouts for the GD&T hung on them (gdt_reserve).
    `late_caption` places the caption of a view after the GD&T that hangs
    on a width dimension of it (issue #42), and `keep_pitch` keeps a
    note's own line pitch between two callouts of a column (issue #34).
    Returns (ctx, replaced, layout) — the live Layout, so the caller can
    measure the balance."""
    num, den = parse_scale(part["scale"])
    ctx = sheet_context(m, part, num, den)
    front = proj[f"{part['part_id']}:front"]
    section = proj.get(f"{part['part_id']}:section") \
        if part["section"]["enabled"] else None
    # a HALF section is divided by a CHAIN line, not by the outline the
    # projection draws there (issue #65) — taken out before anything on
    # the sheet asks what this view draws
    section = strip_split_ink(section) if section else None
    aux = proj.get(f"{part['part_id']}:aux") if not section else None
    flat = proj.get(f"{part['part_id']}:flat") if not (section or aux) else None
    # a continuation sheet drawing ONE view: that view becomes the sheet's
    # front view and there is no second, so it gets the whole drawing area
    # and the whole callout column (issue #35)
    lone = part.get("_single_view")
    if lone:
        front = proj[f"{part['part_id']}:{lone}"]
        section = aux = flat = None
    projection = part["section"].get("projection", "below")
    if aux or flat:
        projection = "below"
    gdt = part.get("gdt", {"datums": [], "frames": []})
    callouts = part.get("callouts", [])
    if part.get("detail_view"):
        callouts = detail_callouts(callouts, part["detail_view"],
                                   detail_factor(part, part["detail_view"]))
    right_band = bool(callouts) or bool(gdt.get("frames"))
    rows_h_pre = mw.PARTS_ROW_H * ctx.t
    second = "section" if section else ("aux" if aux else "flat")
    # stacked views share the sheet's left/right gutters, so each side has to
    # hold the wider of the two views' dimension columns
    lg = dim_gutter(ctx, part, "front", "left")
    rg = dim_gutter(ctx, part, "front", "right")
    if projection == "below":
        lg = max(lg, dim_gutter(ctx, part, second, "left"))
        rg = max(rg, dim_gutter(ctx, part, second, "right"))
    else:
        rg = dim_gutter(ctx, part, second, "right")
    # which view sits outermost right? anything leadering out of the other
    # one has to keep its band in the inter-view gap
    outer = second if projection == "right" else "front"
    inner = "front" if projection == "right" else second
    inboard = projection in ("right", "left") and any(
        co.get("view", "front") != outer for co in callouts)
    band_w = annotation_band_width(ctx, callouts, gdt)
    band_gap_w = 0.0
    if projection in ("right", "left") and inboard:
        # BOTH views carry leaders: each gets its own column, the inner
        # view's in the gap and the outer view's outside the group, each
        # sized to its own callouts (issue #13). A detail view's callouts
        # go with the outer column, which is where a detail is placed.
        band_gap_w = annotation_band_width(ctx, callouts, gdt,
                                           views={inner})
        band_w = annotation_band_width(
            ctx, callouts, gdt,
            views={v for v in ("front", "section", "aux", "flat", "detail")
                   if v != inner})
    offs = place_views(ctx, front, section or aux or flat, projection,
                       right_band=right_band,
                       bottom_reserve=rows_h_pre + ctx.mm(16.0),
                       bottom_hard=rows_h_pre,
                       top_reserve=dim_gutter(ctx, part, "front", "top"),
                       band_w=band_w, band_gap_w=band_gap_w,
                       band_inboard=inboard, gutters=(lg, rg))
    if dx:
        offs = {k: (v[0] + dx, v[1]) for k, v in offs.items()}
    second_name = ("section" if section else
                   "aux" if aux else "flat" if flat else None)
    second_label = None
    cut_segs: list = []
    cut_arrows: list = []
    view_jobs = {"front": front}
    if section:
        view_jobs["section"] = section
    if aux:
        view_jobs["aux"] = aux
        offs["aux"] = offs["section"]
    if flat:
        view_jobs["flat"] = flat
        offs["flat"] = offs["section"]

    ctx.dimstyles = sheet_dimstyles(ctx)
    layout = Layout(ctx)
    layout.keep_pitch = keep_pitch
    after_gdt = width_gdt(part) if late_caption else set()
    rows_h = mw.PARTS_ROW_H * ctx.t
    ax0, ay0, ax1, _ = ctx.draw_area
    ctx._table_band = table_band(ctx, rows_h)
    ctx._table_cells = mw.parts_cell_rects(
        ctx, round(rows_h / (mw.PARTS_ROW_H * ctx.t)))
    layout.claim(ctx._table_band, "parts-rows", "reserved")
    zones = [view_zone(ctx, part, v, j,
                       offs[v if v in offs else "section"])
             for v, j in view_jobs.items()]
    # WHAT THE PLANE IS ABOUT TO DRAW (issues #56, #62): the cutting
    # plane's strokes, sight arrows and letters are drawn further down,
    # so the pictorial box and the detail island used to look for room
    # over ink that was not there yet — and the stamp is opaque.
    if section:
        zones = zones + cutting_plane_zones(
            ctx, front, offs["front"], part["section"].get("label", "A"),
            projection, cut_view_frac(part["section"], part["front_view"],
                                      projection),
            part["section"].get("half"))
    ctx._stamp_stem = part["part_id"]
    if part.get("pictorial", True):
        box_recs, stamp_rect = pictorial_box(ctx, layout,
                                             shaded_png(ctx._stamp_stem),
                                             zones=zones,
                                             floor=ay0 + rows_h)
        ctx.entities += box_recs
        ctx._stamp_rect = stamp_rect
    else:
        # a sheet with no room for one says so (issue #30)
        ctx._stamp_rect = None
    _claim_view(layout, front, offs["front"], "front-view")
    if second_name:
        _claim_view(layout, view_jobs[second_name], offs["section"],
                    f"{second_name}-view")

    # an enlarged DETAIL view, when the manifest asks for one: reserved
    # before any dimension is placed (so dims route around it) and kept out
    # of the views' own dimension gutters, exactly as the pictorial box is.
    # Its dimensions read true millimetres through DIMLFAC — lfacs carries
    # the factor to every placer that writes a value.
    lfacs: dict = {}
    dspec = part.get("detail_view") or {}
    det_recs, det_job, det_off = [], None, None
    if dspec and dspec.get("enabled", True):
        of = dspec.get("of", "front")
        if of not in view_jobs:
            layout.unresolved.append(f"detail-of-{of}-missing")
        else:
            # a detail view PREFERS to sit clear of the callout band:
            # parked in it, it takes a note's only landing, and a note
            # has no ladder of alternatives the way a detail does. When
            # the band is the only room there is, it goes there (issue
            # #18 — on a crowded sheet this is what decides whether
            # everything fits).
            det_zones = list(zones)
            if band_w > 0.0:
                bx = max(j["bounds"][1][0]
                         + offs[v if v in offs else "section"][0]
                         for v, j in view_jobs.items()) + ctx.mm(2.0)
                det_zones.append((bx, ctx.draw_area[1], ctx.draw_area[2],
                                  ctx.draw_area[3]))
            mark = len(layout.unresolved)
            det_recs, det_job, det_off = place_detail_view(
                ctx, layout, part, dspec, view_jobs[of],
                offs[of if of in offs else "section"], zones=det_zones)
            if det_job is None:
                del layout.unresolved[mark:]
                det_recs, det_job, det_off = place_detail_view(
                    ctx, layout, part, dspec, view_jobs[of],
                    offs[of if of in offs else "section"], zones=zones)
            if det_job is not None:
                view_jobs["detail"] = det_job
                offs["detail"] = det_off
                lfacs["detail"] = 1.0 / detail_factor(part, dspec)

    replaced = ctx.add_template(titleblock_replacements(m, part),
                                positional=rev_row_positional(m, part,
                                                              ctx))
    wkg = part_weight_kg(read_json(Path(m["_analysis_path"])), part)
    if wkg is None and part.get("density_g_cm3") != 0 \
            and stated_cell(part, "weight", "sheet") is None:
        # the WEIGHT cell will print "-" rather than a mass computed from the
        # wrong material. Say so: a table of dashes is a question, and silence
        # is how six materials once fell through to mild steel.
        layout.faults.append(
            f"weight-unknown: material {part.get('material')!r} is not in "
            f"DENSITY_G_CM3 or its patterns; state density_g_cm3 for this part")
    ctx.entities += mw.parts_row_records(ctx, 0, {
        "pno": disp_no(part["part_id"]), "description": part["description"],
        "qty": str(part["qty"]), "drg_no": part["drg_no"],
        "material": part["material"],
        # the part's OWN sheet row: a value stated per row reads its own
        # words here, not the assembly table's (issue #48)
        "size": cell_value(part, "size", "sheet"),
        "weight": weight_cell(part, wkg, "sheet"),
        "remarks": cell_value(part, "remarks", "sheet")},
        overflow=layout.unresolved)
    ctx.entities += mw.date_records(ctx, today())

    emit_prims(ctx, front["visible"], offs["front"])
    emit_prims(ctx, front["hidden"], offs["front"], P_HIDDEN)
    view_jobs_cc = {"front": front} | ({"section": section} if section else {})
    ctx.entities += emit_center_circles(ctx, part.get("center_circles"),
                                        view_jobs_cc, offs)

    if section:
        label = part["section"].get("label", "A")
        # world-axis frac -> view frac: flip when the shared axis vector
        # points along a negative world direction
        frac = cut_view_frac(part["section"], part["front_view"], projection)
        cut_recs, cut_segs, cut_arrows = cutting_plane(
            ctx, layout, front, offs["front"], label, projection, frac,
            part["section"].get("half"))
        ctx.entities += cut_recs
        emit_prims(ctx, section["visible"], offs["section"])
        ctx.entities += section_hatches(ctx, section, offs["section"])
        # a HALF section is divided by the part's own centre line (#65)
        split_recs, split_segs = half_split_line(
            ctx, layout, section, offs["section"], label)
        ctx.entities += split_recs
        cut_segs = cut_segs + split_segs
        second_label = f"SECTION {label}-{label}"
    if aux:
        emit_prims(ctx, aux["visible"], offs["section"])
        emit_prims(ctx, aux["hidden"], offs["section"], P_HIDDEN)
        second_label = "END VIEW"
    if flat:
        # the blank as cut, before bending: outline and holes only. Hidden
        # lines are suppressed because in a flat slab they are the opposite
        # face of every edge, which doubles every line for no information.
        emit_prims(ctx, flat["visible"], offs["section"])
        second_label = "FLAT PATTERN"

    if det_job is not None:
        of = dspec.get("of", "front")
        ctx.entities += det_recs                  # the boundary circle
        emit_prims(ctx, det_job["visible"], det_off)
        emit_prims(ctx, det_job["hidden"], det_off, P_HIDDEN)
        ctx.entities += section_hatches(ctx, det_job, det_off)
        # and the circle + letter marking the region on the parent view
        ctx.entities += detail_marker(ctx, layout, dspec, view_jobs[of],
                                      offs[of if of in offs else "section"])

    ctx.entities += thread_lines(ctx, part.get("threads", []), view_jobs, offs)

    # ZONES (issue #66): what the drawing shows that is not a part. Drawn
    # with the views and before every annotation, so its outline is ink
    # the dimensions, the leaders and the balloons all keep off.
    # every black line the views draw, as segments: dimension ink is tested
    # against THIS, not just against other annotations' bounding boxes
    geom = view_geometry(ctx, view_jobs, offs, cut_segs)
    zone_recs, zone_segs, zone_faults = place_zones(
        ctx, layout, part.get("zones"), offs, geom, view_jobs)
    ctx.entities += zone_recs
    layout.faults += zone_faults
    geom = geom + zone_segs
    # kept on the layout so a finished composition can be WEIGHED against
    # another one: how much of the drawing its leaders cross (issue #33)
    layout.geom = geom
    # annotations through the collision layout: dims and callouts first
    # (they anchor FCF stacks), then datums, frames, notes.
    # Feature-location dims go FIRST of all: standard practice puts the
    # dimensions in the column nearest the view and pushes leader callouts
    # outboard of them, never the other way round.
    loc_specs = part.get("location_dims", [])
    if det_job is not None:
        loc_specs = detail_specs(loc_specs, dspec,
                                 detail_factor(part, dspec))
    loc_recs, loc_floors, width_anchors = place_location_dims(
        ctx, layout, loc_specs, view_jobs, offs, geom,
        cut_arrows, lfacs=lfacs)
    ctx.entities += loc_recs
    if after_gdt:
        # the caption's reservation is given up to the GD&T, and what the
        # GD&T needs is kept clear of the callouts placed before it (#42)
        if "detail" in after_gdt and det_job is not None:
            cap, cap_rect = det_job["caption"]
            layout.unclaim(cap_rect, f"label-{cap}")
        for slot in width_slots(ctx, gdt, width_anchors):
            layout.claim(slot, "slot-width", "slot")
    # a tabulated drawing's letter dimension goes down with the location
    # dims: it is a dimension, and it competes for the same gutters
    ctx.entities += place_letter_dim(ctx, layout, part, view_jobs, offs,
                                     geom, cut_arrows)
    # the zones' own labels, clear of those dimensions' lines (issue #88)
    place_zone_labels(ctx, layout, geom)
    # angular references sit INSIDE the view, so they claim their labels
    # before the leader callouts route around them
    ctx.entities += place_angle_refs(ctx, layout, part.get("angle_refs"),
                                     view_jobs, offs, geom)
    co_limits = {}
    if projection in ("right", "left") and inner in view_jobs:
        # the inner view's column ends where the outer view starts
        omn, omx = view_jobs[outer]["bounds"]
        oox = offs[outer if outer in offs else "section"][0]
        co_limits[inner] = omn[0] + oox - ctx.mm(2.0)
    cos = callouts if co_order is None else fan_order(
        ctx, callouts, view_jobs, offs, by_view=co_order == "fan")
    co_recs, co_rects, suppress, co_lands, co_anchors = place_callouts(
        ctx, layout, cos, view_jobs, offs, reserve=reserve,
        limits=co_limits, geom=geom, ext_ahead=ext_ahead,
        avoid_view_ink=avoid_view_ink)
    ctx.entities += co_recs
    # what is dimensioned ELSEWHERE is not dimensioned again here
    # (issue #36): the manifest may say so per view, in true millimetres,
    # and a detail view says it for itself — the circle on the parent is
    # what sends the reader to the enlargement
    if det_job is not None:
        dof = dspec.get("of", "front")
        suppress.setdefault(dof, []).extend(
            detail_covered_radii(view_jobs[dof], det_job, dspec,
                                 detail_factor(part, dspec),
                                 suppress.get("detail", ())))
    for sview, radii in (part.get("suppress_radii") or {}).items():
        suppress.setdefault(sview, []).extend(radii)
    dim_rects: dict = {}

    ref_spec = part.get("extents_ref")

    def floors_for(view, wside, hside):
        return {"width": loc_floors.get((view, wside), 0.0),
                "height": loc_floors.get((view, hside), 0.0)}

    if part.get("front_extent_dims", True) and not round_outline(front):
        # manifest opt-out: a round part's extents are fully covered by its
        # diameter callouts — the front w/h dims would be redundant
        ext_sides = part.get("extents_sides", {})
        w_side = ext_sides.get("width", "top")
        h_side = ext_sides.get("height", "left")
        ctx.entities += dim_extents(ctx, layout, front, offs["front"],
                                    width_side=w_side, height_side=h_side,
                                    floors=floors_for("front", w_side,
                                                      h_side), geom=geom,
                                    soft=cut_arrows,
                                    ref=extents_ref(ref_spec, "front"),
                                    tol=extents_tols(part, "front"))
    recs, rr = dim_circles(ctx, layout, front, offs["front"],
                           suppress=suppress.get("front", ()), geom=geom)
    ctx.entities += recs
    dim_rects.update({("front", k): v for k, v in rr.items()})
    if section and part.get("section_extent_dims", True) \
            and not round_outline(section):
        # shared-axis views don't repeat the shared extent dim: below shares
        # width with the front view, right/left share height
        # (opt-out: a circular section fully covered by its dia leader)
        sec_h_side = "left" if projection != "right" else "right"
        ctx.entities += dim_extents(ctx, layout, section, offs["section"],
                                    width_side="bottom",
                                    height_side=sec_h_side,
                                    which=("h",) if projection == "below"
                                    else ("w",),
                                    floors=floors_for("section", "bottom",
                                                      sec_h_side), geom=geom,
                                    soft=cut_arrows,
                                    ref=extents_ref(ref_spec, "section"),
                                    tol=extents_tols(part, "section"))
        recs, rr = dim_circles(ctx, layout, section, offs["section"],
                               suppress=suppress.get("section", ()), geom=geom)
        ctx.entities += recs
        dim_rects.update({("section", k): v for k, v in rr.items()})
    if aux:
        recs, rr = dim_circles(ctx, layout, aux, offs["section"],
                               suppress=suppress.get("aux", ()), geom=geom)
        ctx.entities += recs
        dim_rects.update({("aux", k): v for k, v in rr.items()})
    if flat:
        # the blank's own width and height are the shop's cutting size, and
        # the folded part above shares neither of them, so both are drawn
        ctx.entities += dim_extents(ctx, layout, flat, offs["section"],
                                    width_side="bottom", height_side="left",
                                    floors=floors_for("flat", "bottom",
                                                      "left"), geom=geom,
                                    ref=extents_ref(ref_spec, "flat"))
        recs, rr = dim_circles(ctx, layout, flat, offs["section"],
                               suppress=suppress.get("flat", ()), geom=geom)
        ctx.entities += recs
        dim_rects.update({("flat", k): v for k, v in rr.items()})
    if det_job is not None:
        recs, rr = dim_circles(ctx, layout, det_job, det_off,
                               suppress=suppress.get("detail", ()),
                               lfac=lfacs["detail"], geom=geom)
        ctx.entities += recs
        dim_rects.update({("detail", k): v for k, v in rr.items()})
    def caption(view):
        """The caption of one view, where the ladder puts it."""
        if view == "detail":
            return [] if det_job is None else detail_caption_records(
                ctx, layout, det_job, det_off, late=view in after_gdt)
        return _view_label(
            ctx, layout, view_jobs[view], offs["section"], second_label,
            standoffs=LATE_STANDOFFS if view in after_gdt else None)

    if second_label and second_name not in after_gdt:
        # caption last of the view's own annotations: it belongs BELOW the
        # dimension band, not between the view and its dims
        ctx.entities += caption(second_name)
    elif lone and lone != "front" and not second_label:
        # a continuation sheet's only view still has to say which view it
        # is: it is the blank, not the part (issue #35). The sheet that
        # keeps the FRONT view needs no caption, as it never had one.
        ctx.entities += _view_label(ctx, layout, view_jobs["front"],
                                    offs["front"],
                                    {"flat": "FLAT PATTERN"}[lone])
    # every dimension is down now: a zone's label one of them crosses is
    # set down again, clear of it (issue #88)
    place_zone_labels(ctx, layout, geom, last=True)
    # datums/FCFs before the notes: every one of them is ANCHORED to a view
    # edge or a callout and has a handful of legal spots, while the notes
    # block searches the whole sheet for a free rectangle. Placing the block
    # first buried the section's datum-A zone under it (round-8 QA sheet 01).
    # FCF stacks that belong UNDER a callout go before the datum boxes: the
    # stack is a wide, rigidly-anchored block, a datum box is a small square
    # with a dozen candidate spots along its edge
    if "detail" not in after_gdt:
        ctx.entities += caption("detail")
    frames = gdt.get("frames", [])
    anchored = [f for f in frames if f["target"] != "datum_A_face"]
    on_datum = [f for f in frames if f["target"] == "datum_A_face"]
    # every callout is its own anchor (issue #7), with the diameter dims
    # behind them as the fallback they have always been
    anchors = co_anchors + width_anchors \
        + legacy_anchors(dim_rects=dim_rects)
    ctx.entities += place_fcfs(ctx, layout, {"frames": anchored}, view_jobs,
                               offs, co_rects, {}, dim_rects, lfacs,
                               anchors=anchors)
    dat_recs, datum_pos = place_datums(ctx, layout, gdt, view_jobs, offs,
                                       co_rects, dim_rects, lfacs, co_lands,
                                       anchors=anchors)
    ctx.entities += dat_recs
    ctx.entities += place_fcfs(ctx, layout, {"frames": on_datum}, view_jobs,
                               offs, co_rects, datum_pos, dim_rects, lfacs,
                               anchors=anchors)
    layout.release("slot")       # the GD&T is placed; free what it left
    for view in (second_name, "detail"):
        if view in after_gdt:
            ctx.entities += caption(view)
    if flat or part.get("_single_view") == "flat":
        ctx.entities += place_bend_table(ctx, layout, part, rows_h)
    ctx.entities += place_variants_table(ctx, layout, part, rows_h)
    notes = part.get("fab_notes", []) + part.get("extra_notes", [])
    # the pipeline's OWN labels, as INK: the view captions, the cutting
    # plane's letters, a detail's letter on the view it came from. The
    # finished sheet does not say which text names a view (issue #62).
    ctx._own_labels = list(layout.labels)
    ctx.entities += place_notes(ctx, layout, notes, rows_h)
    return ctx, replaced, layout


def scale_job(job, f):
    """Uniformly scale a projected view's geometry (NTS pictorials only —
    never a dimensioned orthographic view)."""
    import copy
    j = copy.deepcopy(job)

    def sp(pr):
        if pr["t"] == "seg":
            pr["a"] = [v * f for v in pr["a"]]
            pr["b"] = [v * f for v in pr["b"]]
        elif pr["t"] in ("circle", "arc"):
            pr["c"] = [v * f for v in pr["c"]]
            pr["r"] *= f
        elif pr["t"] == "poly":
            pr["pts"] = [[x * f, y * f] for x, y in pr["pts"]]
    for bucket in ("visible", "hidden"):
        for pr in j.get(bucket, []):
            sp(pr)
    j["bounds"] = [[v * f for v in j["bounds"][0]],
                   [v * f for v in j["bounds"][1]]]
    for inst in j.get("instances", []):
        inst["center"] = [v * f for v in inst["center"]]
        inst["bbox"] = [v * f for v in inst["bbox"]]
        # per-instance ownership edges live in the same space as visible/
        # hidden ink and must scale with it, else balloon_landing compares
        # scaled ink against a 1/f phantom and lands on the wrong part
        for pr in inst.get("edges", []):
            sp(pr)
    return j


def detail_instances(parent_job, spec, k):
    """The parent view's per-instance anchors, moved into a detail view.

    A balloon in a detail needs the same per-instance edges the main view
    has, clipped to the detail circle and enlarged with it — otherwise it
    lands on ink that is not drawn there."""
    cen = [float(spec["center"][0]), float(spec["center"][1])]
    r = float(spec["radius"])
    out = []
    for inst in parent_job.get("instances", []):
        edges = clip_prims(inst.get("edges", []), cen, r)
        if not edges:
            continue                    # this part is not in the region
        moved = []
        for pr in edges:
            q = dict(pr)
            if pr["t"] == "seg":
                q["a"] = [(pr["a"][0] - cen[0]) * k, (pr["a"][1] - cen[1]) * k]
                q["b"] = [(pr["b"][0] - cen[0]) * k, (pr["b"][1] - cen[1]) * k]
            else:
                q["c"] = [(pr["c"][0] - cen[0]) * k, (pr["c"][1] - cen[1]) * k]
                q["r"] = pr["r"] * k
            moved.append(q)
        mn, mx = bounds_of_prims(moved)
        out.append({"name": inst["name"], "label": inst.get("label", ""),
                    "center": [(mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2],
                    "bbox": [mn[0], mn[1], mx[0], mx[1]], "edges": moved})
    return out


def bounds_of_prims(prims):
    mn = [1e300, 1e300]
    mx = [-1e300, -1e300]
    for pr in prims:
        if pr["t"] == "seg":
            pts = [pr["a"], pr["b"]]
        elif pr["t"] in ("circle", "arc"):
            c, r = pr["c"], pr["r"]
            pts = [[c[0] - r, c[1] - r], [c[0] + r, c[1] + r]]
        else:
            pts = pr["pts"]
        for x, y in pts:
            mn = [min(mn[0], x), min(mn[1], y)]
            mx = [max(mx[0], x), max(mx[1], y)]
    return mn, mx


def continuation_sheet(m, asm, rows, analysis, sheet_of, details=(),
                       balloons=None, hatch_styles=None):
    """The second sheet of an assembly drawing.

    Same DRG NO., "SHEET 2 OF 2" (CLAUDE.md: i OF n only within one DRG
    NO.), title block and table. It carries the rest of a parts table that
    does not fit — and, when the manifest asks for it, the DETAIL views
    with their own balloons (issue #19): sheet 1 then has the views and
    the section, sheet 2 the enlargements and the remaining rows. The
    regions are marked on sheet 1, where the views are, and each letter
    there says which sheet to turn to."""
    num, den = parse_scale(asm["scale"])
    ctx = sheet_context(m, asm, num, den)
    ctx.dimstyles = sheet_dimstyles(ctx)
    layout = Layout(ctx)
    sheet = dict(asm, sheet_of=sheet_of)
    replaced = ctx.add_template(titleblock_replacements(m, sheet),
                                positional=rev_row_positional(m, asm, ctx))
    overflow = []
    for idx, row in enumerate(rows):
        ctx.entities += mw.parts_row_records(
            ctx, idx, parts_row_cells(row, analysis, m), overflow=overflow)
    ctx.entities += mw.date_records(ctx, today())
    rows_h = mw.PARTS_ROW_H * ctx.t * len(rows)
    ctx._table_band = table_band(ctx, rows_h)
    ctx._table_cells = mw.parts_cell_rects(
        ctx, round(rows_h / (mw.PARTS_ROW_H * ctx.t)))
    layout.claim(ctx._table_band, "parts-rows", "reserved")

    ball = balloons or {}
    # the fan's column, and the strip it needs: left of the parts table,
    # which on a widened sheet travels with the title block, so the
    # details keep to the left of BOTH
    brad = 1.4 * ctx.mm(BALLOON_TEXT_MM)
    fan_w = 2 * brad + ctx.mm(16.0)
    # on a WIDENED paper the parts table travels with the title block and
    # takes the right-hand column, so the fan goes left of it; on A4 the
    # table runs the full width along the bottom and the column is the
    # sheet's own right edge
    band = ctx._table_band
    right = band[0] if band[0] > (ctx.draw_area[0] + ctx.draw_area[2]) / 2 \
        else ctx.draw_area[2]
    knee_x = right - fan_w
    fan_zone = [(knee_x - ctx.mm(2.0), ctx.draw_area[1],
                 ctx.draw_area[2], ctx.draw_area[3])]

    placed_details = []
    for spec, _of, parent, job in details:
        label = str(spec.get("label", "B"))
        # the balloon column of this sheet belongs to the fan, as on
        # sheet 1: the detail islands keep to the left of it
        recs, djob, off = place_detail_view(
            ctx, layout, asm, spec, parent, (0.0, 0.0),
            zones=fan_zone, pad_mm=DETAIL_ASSEMBLY_PAD_MM)
        if djob is None:
            continue
        djob["instances"] = job.get("instances", [])
        # the next detail goes ABOVE or BELOW this one, not beside it:
        # two details side by side share one balloon column, and every
        # balloon of the far one would reach it across the near one
        # (issue #20)
        rk = (djob["bounds"][1][1] - djob["bounds"][0][1]) / 2.0
        pad = ctx.mm(DETAIL_ASSEMBLY_PAD_MM)
        fan_zone.append((ctx.draw_area[0], off[1] - rk - pad,
                         ctx.draw_area[2], off[1] + rk + pad))
        ctx.entities += recs
        emit_prims(ctx, djob["visible"], off)
        emit_prims(ctx, djob["hidden"], off, P_HIDDEN)
        ctx.entities += detail_hatches(ctx, djob, off,
                                       styles=hatch_styles)[0]
        ctx.entities += detail_caption_records(ctx, layout, djob, off)
        placed_details.append((label, djob, off))

    items = [(djob, off, k, pid) for label, djob, off in placed_details
             for (k, pid) in (ball.get(f"detail:{label}") or [])]
    if items:
        cbox = getattr(ctx, "_pictorial_box", None)
        recs, _ = balloons_fan(ctx, layout, None, None, items,
                               start_y=ctx.draw_area[3] - brad,
                               knee_x=knee_x, dense=True,
                               inks=view_ink([(f"detail {label}", dj, off)
                                              for label, dj, off
                                              in placed_details]),
                               other=other_ink(layout),
                               step_off=[(a, b) for a, b, w
                                         in layout.keep_off
                                         if "arrow" in w],
                               marks=arrow_marks(layout),
                               hide=[cbox] if cbox else [])
        ctx.entities += recs
    if rows:
        ctx.entities += place_notes(
            ctx, layout,
            [f"PARTS TABLE CONTINUED FROM SHEET {sheet_of[0] - 1}."], rows_h)
    layout.unresolved.extend(overflow)
    ctx._stamp_rect = None                # a continuation sheet has none
    ctx._stamp_stem = ""
    ctx._own_labels = list(layout.labels)
    ctx._layout = layout
    return ctx, replaced, layout.report()


# WHERE THE WORDS AND THE BALLOONS MAY STAND (issue #89). Everything on an
# assembly sheet used to share the one column right of the views: every
# callout, whichever edge of its view it named, and every balloon, a
# detail's included. Each entry is another way to use the room round the
# views, tried where the sheet reads badly:
#   near     callouts on the side of their view nearest their target:
#            "edge" for those at its left edge, True for all of them
#   beside   a detail's balloons in a column beside the detail
#   dims     the overall dimensions before the callouts, nearest the view
#   lone     the side a fan of ONE column stands on; a pair is the front
#            view's balloons on the first and the section's on the second
#   outboard that column past the callouts' own words
#   cut      a part both views show is ballooned on the SECTION, where its
#            own cut area says which part it is
_ROOMS = tuple(dict(r, beside=True) for r in (
    {"outboard": True},
    {"outboard": True, "lone": "left"},
    {"outboard": True, "cut": True, "lone": ("left", "right")},
    {"outboard": True, "cut": True, "lone": ("right", "left")},
    {"outboard": True, "cut": True},
    {"outboard": True, "cut": True, "lone": "left"}))
ASSEMBLY_PLANS = tuple(
    dict(words, **room)
    for words, rooms in (
        ({"near": "edge"}, ({}, {"beside": True},
                            {"beside": True, "lone": "left"}) + _ROOMS),
        ({"near": True}, _ROOMS
         + tuple(dict(r, dims=True) for r in _ROOMS if "lone" not in r)),
        # a sheet with no callouts: the balloons alone
        ({}, ({"beside": True}, {"beside": True, "lone": "left"}) + _ROOMS))
    for room in rooms)


def assembly_plans(asm: dict, one_column: bool, clean: bool) -> list:
    """The arrangements that can change THIS sheet, each once (issue #89).

    Half of ASSEMBLY_PLANS draw the same sheet again where it has nothing
    for them to move: no callout to send to the other side, no balloons on
    a detail, no section to cut a part in, or a fan that needs both
    columns whatever side it would rather stand on. Those are dropped by
    what the sheet states, never by how long it takes, so one manifest is
    always the same drawing. A sheet with nothing wrong but a callout's
    long way round tries only the few that move the words."""
    words = bool(asm.get("callouts"))
    balloons = bool(asm.get("balloons", True))
    details = balloons and (
        any(d.get("balloons") for d in asm.get("detail_views") or [])
        or any(str(v).startswith("detail:")
               for v in (asm.get("balloon_in") or {}).values()))
    cut = balloons and bool((asm.get("section") or {}).get("enabled"))
    dims = words and extent_dims_spec(asm) is not None
    out = []
    for p in ASSEMBLY_PLANS:
        if words and not p.get("near"):
            continue              # "edge" leaves every other where it was
        q = dict(p)
        for key, live in (("near", words), ("outboard", words),
                          ("dims", dims), ("beside", details), ("cut", cut),
                          ("lone", balloons and one_column)):
            if not live:
                q.pop(key, None)
        if isinstance(q.get("lone"), tuple) and not cut:
            q["lone"] = q["lone"][0]
        if q.get("lone") == "right":
            del q["lone"]
        if clean and not (q.get("near") and "lone" not in q
                          and "cut" not in q and "dims" not in q):
            continue
        if q and q not in out:
            out.append(q)
    return out


def assembly_mark(sheets) -> tuple:
    """How an assembly sheet reads, smallest best (issue #89): what it
    could not place, then everything wrong with it — by the engine's own
    account and by the finished sheet's check — then how its callouts'
    leaders run, then how far its leaders reach."""
    lost = wrong = 0
    quality, reach = (), 0.0
    for ctx, _rep, lay, _meta in sheets:
        layout = ctx._layout
        lost += len(lay["unresolved"])
        wrong += len(lay.get("faults") or []) + len(layout_check.faults(
            layout_check_found(ctx, ctx.render())))
        quality += leader_quality(layout)
        reach += sum(math.dist(t, k) for t, k, _w in layout.leaders)
    return (lost, wrong, quality, round(reach, 6))


def build_assembly_sheet(m, proj, asm=None, tag="assembly"):
    """The assembly sheet(s) (compose_assembly_sheet), in the arrangement
    that reads best.

    The sheet is drawn as it always was. Where that one reads badly, or a
    callout's leader crosses the drawing to reach its words, the other
    arrangements (ASSEMBLY_PLANS) are drawn too and the best is kept, as a
    part sheet's compositions and a balloon fan's are (issue #89). A tie
    keeps the sheet as it always was, so one nothing improves is that
    sheet, byte for byte."""
    words = bool((asm if asm is not None
                  else m["assembly_sheet"]).get("callouts"))
    best = compose_assembly_sheet(m, proj, asm, tag)
    mark = assembly_mark(best)
    if not any(mark[:2]) and not any(mark[2]):
        return best

    def better(got):
        # how far the leaders reach is told apart only between sheets with
        # something wrong: a clean sheet is not redrawn for a shorter fan
        return got[:3] < mark[:3] or (any(mark[:2]) and got < mark)

    def done(plan):
        # a clean sheet whose callouts stand by their targets; with none to
        # move, a clean sheet
        return not any(mark[:2]) and bool(plan.get("near") or not words)

    # THE INK THAT WAS NOT THERE YET (issue #29's pass, for an assembly):
    # the callouts go down before the overall dimensions, so every other
    # arrangement is told where those came out on this one
    layout = best[0][0]._layout
    if words and any(u.startswith(("dim-w-", "dim-h-"))
                     for u in layout.unresolved):
        # ... and where this one had no room left for them, where they go
        # when they are placed first
        layout = compose_assembly_sheet(m, proj, asm, tag,
                                        {"dims": True})[0][0]._layout
    ahead = [(a, b) for a, b, _w in
             list(layout.dim_lines) + list(layout.ext_lines)]
    spec = asm if asm is not None else m["assembly_sheet"]

    def near_side(how):
        """A BALLOON ACROSS THE CUTTING PLANE'S LINE (issue #34): the edge
        of its part it took is on the far side of that line, and the part
        may well draw another on the side its own knee is. So the sheet is
        drawn again with those landings on that side, and kept if it
        reads better."""
        nonlocal best, mark
        over = {}
        for ctx, *_rest in best:
            over.update(balloons_over_cut_line(ctx._layout))
        if over:
            trial = compose_assembly_sheet(m, proj, asm, tag,
                                           dict(how, land_side=over))
            got = assembly_mark(trial)
            if better(got):
                best, mark = trial, got

    # first of all, since it moves one arrow and nothing else
    near_side({})
    if not words and not any(mark[:2]):
        return best
    kept = {}
    for plan in assembly_plans(
            spec, best[0][3].get("balloons", {}).get("one_holds", True),
            not any(mark[:2])):
        if words and not plan.get("dims"):
            plan = dict(plan, ahead=ahead)
        trial = compose_assembly_sheet(m, proj, asm, tag, plan)
        got = assembly_mark(trial)
        if better(got):
            best, mark, kept = trial, got, plan
            if done(plan):
                break
    if kept:
        near_side(kept)
    return best


def whole_cut_line(layout):
    """The cutting plane's line from end to end, as one segment: the two
    ends beside the view and what lies between them. None without one."""
    pts = [p for a, b, w in layout.keep_off if w == CUT_LINE_INK
           for p in (a, b)]
    return max(((p, q) for p in pts for q in pts),
               key=lambda s: math.dist(*s)) if pts else None


def side_of(line, p) -> int:
    """Which side of `line` the point stands on: 1, -1, or 0 for on it."""
    (ax, ay), (bx, by) = line
    across = (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)
    return (across > 0.0) - (across < 0.0)


def balloons_over_cut_line(layout) -> dict:
    """The balloons whose leaders cross the cutting plane's line beside
    the view it cuts, each with the side of it its knee stands on
    (issue #34)."""
    ends = [(a, b) for a, b, w in layout.keep_off if w == CUT_LINE_INK]
    return {str(lab)[len("balloon-"):].rsplit("-", 1)[0]:
            side_of(whole_cut_line(layout), k)
            for t, k, lab in layout.leaders
            if str(lab).startswith("balloon-")
            and any(_segs_cross(t, k, a, b, 0.0) for a, b in ends)}


def compose_assembly_sheet(m, proj, asm=None, tag="assembly", plan=None):
    """The assembly sheet(s): front view, an optional section, any number of
    detail views, one balloon per part number across them all, and the
    parts table grouped by sub-assembly.

    Returns [(ctx, replaced, layout report, meta)] — more than one sheet
    only when the table needs a continuation.

    `asm` and `tag` are the sheet's own spec and its projection prefix, so
    the same builder draws the GENERAL ARRANGEMENT and every
    `sub_assembly_sheets` entry (issue #46). A sub-assembly sheet is drawn
    against its own document's analysis and lists only the parts that
    document uses; the GA may list and balloon its sub-assemblies as whole
    ITEMS instead of their parts (`items: "sub_assembly"`)."""
    asm = asm if asm is not None else m["assembly_sheet"]
    how = dict(plan or {})                 # one of ASSEMBLY_PLANS
    num, den = parse_scale(asm["scale"])
    ctx = sheet_context(m, asm, num, den)
    analysis = sheet_analysis(m, asm)
    # a sub-assembly sheet lists the parts ITS document uses, not the
    # product's: the rest belong to the other sheets of the set
    m = sheet_manifest(m, asm, analysis)
    front = proj[f"{tag}:front"]
    sec_spec = asm.get("section") or {}
    section = proj.get(f"{tag}:section") if sec_spec.get("enabled") else None
    section = strip_split_ink(section) if section else None   # issue #65
    iso = asm.get("view") == "iso"
    # LOCAL SECTIONS (issue #45): each is cut where its part is, on the
    # front view, and the material in front of its plane comes away — so
    # the view's own ink in that region goes first, before anything else
    # reads the view
    local_specs = list(asm.get("local_sections") or [])
    local_src, local_lost = {}, []
    for spec in local_specs:
        src = proj.get(f"{tag}:{local_key(spec)}")
        if src is None:
            local_lost.append(
                f"{local_key(spec)}: this local section was not projected "
                "— it needs a /draw of its own, not a redraw of an older "
                "projection")
        else:
            local_src[local_key(spec)] = src
    local_regions = [local_region(sp) for sp in local_specs
                     if local_key(sp) in local_src]
    front = punch_regions(front, local_regions)
    # ONE BALLOON PER SUB-ASSEMBLY (issue #46): collapsing each view's
    # instances by item is what makes every test below ask about the
    # sub-assembly's own ink rather than one part's
    items = None
    if item_mode(asm) == "sub_assembly":
        groups = item_groups(m, analysis)
        items = [str(sp.get("item") or sp.get("drg_no") or "")
                 for sp, _paths in sub_instances(m, analysis)]
        front = collapse_instances(front, groups)
        section = collapse_instances(section, groups)
        local_src = {k: collapse_instances(v, groups)
                     for k, v in local_src.items()}
    if iso and section is None:
        # NTS pictorial: shrink to leave room for balloons + notes
        vw = front["bounds"][1][0] - front["bounds"][0][0]
        vh = front["bounds"][1][1] - front["bounds"][0][1]
        f = min(1.0, ctx.mm(100.0) / vw, ctx.mm(95.0) / vh)
        if f < 1.0:
            front = scale_job(front, f)

    # the parts table is planned BEFORE the views are placed: how many rows
    # it needs is how much of the sheet the views do not get
    table = asm.get("parts_table") or {}
    row_h = mw.PARTS_ROW_H * ctx.t
    area_h = ctx.draw_area[3] - ctx.draw_area[1]
    max_rows = max(1, int(area_h * TABLE_AREA_FRAC / row_h))
    if asm.get("balloons", True) and m.get("parts"):
        # The balloons need column height, and on this sheet they come
        # first: a part number with no balloon fails the sheet, while a
        # table row has somewhere else to go. Two columns hold half the
        # numbers each, so the table keeps what is left over and the rows
        # it cannot keep move to the continuation sheet — the fallback
        # that is already reported.
        # what one column of a split fan needs: half the numbers at the
        # dense pitch, plus the half-balloon the top one hangs above its
        # own centre. balloon_capacity measures the same span back.
        # one spare slot per column: a balloon that has to step past the
        # view's own dimension text eats into the fan's budget, and a
        # column with no slack loses the last number
        n_balloons = len(items) if items is not None else len(m["parts"])
        need = ((math.ceil(n_balloons / 2.0) + 1)
                * balloon_pitch(ctx, True)
                + 1.4 * ctx.mm(BALLOON_TEXT_MM))
        max_rows = max(1, min(max_rows,
                              int((area_h - need) / row_h)))
    rows, table_report = parts_table_plan(
        m, analysis, max_rows, group_by=table.get("group_by", "none"),
        group_hardware=table.get("group_hardware"),
        total=table.get("total"), items=item_mode(asm))
    here_rows = rows[:max_rows] if table_report["sheets"] > 1 else rows
    rest_rows = rows[max_rows:] if table_report["sheets"] > 1 else []
    rows_h = row_h * len(here_rows)

    projection = sec_spec.get("projection", "below")
    # will the balloon fan need BOTH sides? Decided before the views are
    # placed, because a left-hand column has to be reserved like the
    # right-hand one — the views give it the room.
    brad = 1.4 * ctx.mm(BALLOON_TEXT_MM)
    # the column sits OUTBOARD of the view's own left-hand dimension
    # gutter: the assembly sheet dimensions its overall width and height
    # there, and a balloon parked on a dimension is not a balloon
    left_dim = dim_gutter(ctx, asm, "front", "left")
    left_band = 2 * brad + ctx.mm(18.0) + left_dim
    split_fan = bool(asm.get("balloons", True)) and len(
        m.get("parts") or []) > balloon_capacity(
            ctx, ctx.draw_area[3] - brad, ctx.draw_area[1] + rows_h)
    offs = place_views(ctx, front, section, projection,
                       right_band=asm.get("balloons", True),
                       gutters=(left_band if split_fan else 0.0, 0.0),
                       bottom_reserve=rows_h + ctx.mm(36.0),
                       bottom_hard=rows_h)
    ctx.dimstyles = sheet_dimstyles(ctx)
    layout = Layout(ctx)
    views = {"front": front}
    if section is not None:
        views["section"] = section
    zones = [(j["bounds"][0][0] + offs[v][0], j["bounds"][0][1] + offs[v][1],
              j["bounds"][1][0] + offs[v][0], j["bounds"][1][1] + offs[v][1])
             for v, j in views.items()]
    # the balloon column: every view's balloons share it (one fan, no
    # crossing leaders), so nothing else may be parked there
    band_x = max(z[2] for z in zones) + ctx.mm(16.0)
    if asm.get("balloons", True):
        # a SPLIT fan runs the whole column, from the top of the drawing
        # area down to the table, so its band is reserved over that whole
        # height — the pictorial box would otherwise take the top of it
        band_lo = (ctx.draw_area[1] + rows_h) if split_fan \
            else min(z[1] for z in zones)
        band_hi = ctx.draw_area[3] if split_fan \
            else max(z[3] for z in zones)
        zones.append((band_x - ctx.mm(2.0), band_lo,
                      ctx.draw_area[2], band_hi))
        # the fan may need the other side too; its column is reserved
        # here as well, or the pictorial box would take it first
        if split_fan:
            # only the column itself, not every millimetre left of the
            # views: the rest of that slack is where a detail view goes
            lx = min(z[0] for z in zones) - ctx.mm(16.0) - left_dim
            zones.append((lx - 2 * brad - ctx.mm(2.0), band_lo,
                          lx + ctx.mm(2.0), band_hi))
    # the parts table is claimed BEFORE the pictorial box is placed, and
    # the box is given its floor: otherwise the box slid down the bottom
    # band and its frame was drawn straight across the table's upper rows
    # (issue #9), since nothing had claimed them yet
    ax0, ay0, ax1, _ = ctx.draw_area
    ctx._table_band = table_band(ctx, rows_h)
    ctx._table_cells = mw.parts_cell_rects(
        ctx, round(rows_h / (mw.PARTS_ROW_H * ctx.t)))
    layout.claim(ctx._table_band, "parts-rows", "reserved")
    # WHAT THE PLANE IS ABOUT TO DRAW (issues #56, #62): the pictorial box
    # and the detail islands are placed here and the cutting plane is drawn
    # further down, so both used to look for room over the plane's own
    # overshoot, sight arrows and letters. The stamp is opaque and the
    # island carries its own boundary, so either one swallows the letter
    # that names the section on the view it is cut from.
    if section is not None:
        zones = zones + cutting_plane_zones(
            ctx, front, offs["front"], sec_spec.get("label", "A"),
            projection, cut_view_frac(sec_spec, asm["front_view"],
                                      projection),
            sec_spec.get("half"))
    # EVERY SHEET OF A SET SHOWS ITS OWN ARTICLE (issue #52): the sheet
    # records the stem it was drawn for, and sheets.json names THAT file,
    # so what /export stamps is what the layout reserved room for.
    ctx._stamp_stem = tag
    if asm.get("pictorial", True):
        # pictorial is keyed by the sheet's own TAG, so a sub-assembly
        # sheet is stamped with a render of the document IT draws and not
        # with the whole product's. The general arrangement's tag is
        # "assembly", so it is stamped with the file it always was.
        box_recs, stamp_rect = pictorial_box(
            ctx, layout, shaded_png(ctx._stamp_stem), zones=zones,
            floor=ay0 + rows_h)
        ctx.entities += box_recs
        ctx._stamp_rect = stamp_rect
    else:
        # a crowded assembly sheet has no room for one: 26 balloons in two
        # columns use the whole drawing area, and a leader under the
        # stamped image is not printed at all (issue #30)
        ctx._stamp_rect = None
    _claim_view(layout, front, offs["front"], "assembly-view")
    if section is not None:
        _claim_view(layout, section, offs["section"], "assembly-section")

    # detail views: as many as the manifest asks for, each the parent's own
    # ink enlarged (the part sheets' machinery, issue #2)
    detail_specs_list = asm.get("detail_views") or []
    detail_recs, detail_jobs, detail_offs = [], {}, {}
    later: list = []            # details the manifest puts on sheet 2
    for spec in detail_specs_list:
        label = str(spec.get("label", "B"))
        of = spec.get("of", "front")
        if of not in views:
            layout.unresolved.append(f"detail-of-{of}-missing")
            continue
        key = f"detail:{label}"
        k = detail_factor(asm, spec)
        if detail_sheet(spec) > 1:
            # a detail may be drawn on the CONTINUATION sheet, with its own
            # balloons: sheet 1 carries the views and the section, sheet 2
            # the details and the rest of the table. Its job is built here
            # all the same, because the balloon plan has to know what it
            # shows before either sheet is drawn.
            job = detail_job(views[of], spec, k)
            job["instances"] = detail_instances(views[of], spec, k)
            detail_jobs[key] = job
            later.append((spec, of, views[of], job))
            continue
        recs, job, off = place_detail_view(ctx, layout, asm, spec, views[of],
                                           offs[of], zones=zones,
                                           pad_mm=DETAIL_ASSEMBLY_PAD_MM)
        if job is None:
            continue
        job["instances"] = detail_instances(views[of], spec, k)
        detail_jobs[key] = job
        detail_offs[key] = off
        detail_recs.append((recs, job, off, spec, of))

    replaced = ctx.add_template(titleblock_replacements(
        m, dict(asm, sheet_of=asm.get("sheet_of",
                                      [1, table_report["sheets"]]))),
        positional=rev_row_positional(m, asm, ctx))
    overflow = []
    for idx, row in enumerate(here_rows):
        ctx.entities += mw.parts_row_records(
            ctx, idx, parts_row_cells(row, analysis, m), overflow=overflow)
    ctx.entities += mw.date_records(ctx, today())

    emit_prims(ctx, front["visible"], offs["front"])
    emit_prims(ctx, front["hidden"], offs["front"], P_HIDDEN)
    cut_segs: list = []
    cut_arrows: list = []
    hatch_report = {}
    if section is not None:
        label = sec_spec.get("label", "A")
        frac = cut_view_frac(sec_spec, asm["front_view"], projection)
        cut_recs, cut_segs, cut_arrows = cutting_plane(
            ctx, layout, front, offs["front"], label, projection, frac,
            sec_spec.get("half"))
        ctx.entities += cut_recs
        emit_prims(ctx, section["visible"], offs["section"])
        hrecs, hatch_report = assembly_hatches(ctx, section, offs["section"])
        ctx.entities += hrecs
        # a HALF section is divided by the article's own centre line (#65)
        split_recs, split_segs = half_split_line(
            ctx, layout, section, offs["section"], label)
        ctx.entities += split_recs
        cut_segs = cut_segs + split_segs
    sec_styles = hatch_report.get("hatch_styles")
    for recs, job, off, spec, of in detail_recs:
        ctx.entities += recs
        emit_prims(ctx, job["visible"], off)
        emit_prims(ctx, job["hidden"], off, P_HIDDEN)
        hrecs, drep = detail_hatches(ctx, job, off, styles=sec_styles)
        ctx.entities += hrecs
        if drep:
            hatch_report.setdefault("details", {})[
                str(spec.get("label", "B"))] = drep
        ctx.entities += detail_marker(ctx, layout, spec, views[of], offs[of])
    local_jobs, local_offs = {}, {}
    for spec in local_specs:
        key = local_key(spec)
        if key not in local_src:
            continue
        job = local_section_job(local_src[key], spec)
        job["instances"] = detail_instances(local_src[key], spec, 1.0)
        # its ink is the front view's own ink, for every balloon that has
        # to reach past it (issue #45)
        job["of_view"] = front
        (cen, r) = local_region(spec)
        # drawn IN PLACE, inside the front view: a region of that view,
        # not a view beside it (issue #81)
        job["nested_in"] = "front"
        job["region_r"] = r
        job["local_spec"] = spec        # for the faults that name it (#98)
        off = (offs["front"][0] + cen[0], offs["front"][1] + cen[1])
        emit_prims(ctx, job["visible"], off)
        hrecs, lrep = detail_hatches(ctx, job, off, styles=sec_styles)
        ctx.entities += hrecs
        if lrep:
            hatch_report.setdefault("local", {})[
                str(spec.get("label", "S"))] = lrep
        # the boundary last, over the ink it bounds
        ctx.entities += break_line(off, r)
        local_jobs[key] = job
        local_offs[key] = off
    layout.unresolved.extend(local_lost)
    for spec, of, _parent, _job in later:
        # the region is marked where it IS, on this sheet's view; the
        # letter says which sheet to turn to
        ctx.entities += detail_marker(ctx, layout, spec, views[of], offs[of],
                                      sheet=detail_sheet(spec))

    # CALLOUTS AND FEATURE DIMENSIONS ON AN ASSEMBLY SHEET (issue #64).
    # A balloon names a PART: a number in a circle, read against the
    # parts table. Sometimes what has to be named is a FEATURE — "TERMINAL
    # 1", "KEEP CLEAR", "CONTACT ZONE" — or sized: a pitch circle, a pin
    # diameter, a height above a face. Neither could be said on an
    # assembly sheet at all; `callouts` existed only on part sheets and
    # `extent_dims` gave the overall width and height and nothing else.
    #
    # They are the part sheets' own machinery, so every rule issues #18,
    # #25, #29, #33 and #61 put into a leader applies here unchanged: a
    # rung that runs along the outline it points at, crosses another
    # leader, crosses the dimension ink or passes within a millimetre of
    # somebody else's label is passed over. The dims go FIRST, as they do
    # on a part sheet — standard practice puts the dimension columns
    # nearest the view and the leader notes outboard of them — and both
    # go down BEFORE the balloons, so the fan is ordered against their
    # ink and a balloon can never be mistaken for a callout.
    #
    # A view is named as the balloons name it: "front", "section",
    # "detail:<label>", "local:<label>". A detail is dimensioned in the
    # parent's true millimetres and reads true through its own DIMLFAC.
    asm_views = dict(views)
    asm_offs = dict(offs)
    for key, job in list(detail_jobs.items()) + list(local_jobs.items()):
        off = detail_offs.get(key, local_offs.get(key))
        if off is not None:              # a detail on sheet 2 is not here
            asm_views[key], asm_offs[key] = job, off
    # ZONES (issue #66): what the drawing shows that is not a part — a
    # keep-out envelope, a contact zone, the space an adjacent item
    # takes. Drawn before every annotation and handed on as ink, so the
    # dims, the callouts and the balloon fan all keep off it. It takes
    # no balloon and no parts row: nobody makes it.
    zone_recs, zone_segs, zone_faults = place_zones(
        ctx, layout, asm.get("zones"), asm_offs,
        view_geometry(ctx, asm_views, asm_offs, cut_segs), asm_views)
    ctx.entities += zone_recs
    layout.faults += zone_faults
    asm_lfacs = {f"detail:{str(sp.get('label', 'B'))}":
                 1.0 / detail_factor(asm, sp) for sp in detail_specs_list}
    asm_cos = list(asm.get("callouts") or [])
    asm_locs = list(asm.get("location_dims") or [])
    # a dim on a DETAIL is authored in the parent view's own true
    # millimetres, as a part sheet's is, and moved onto the enlarged
    # geometry here; its value stays true through the DIMLFAC above
    for sp in detail_specs_list:
        key = f"detail:{str(sp.get('label', 'B'))}"
        if key in asm_views:
            asm_locs = detail_specs(asm_locs, sp, detail_factor(asm, sp),
                                    key)
            asm_cos = detail_callouts(asm_cos, sp, detail_factor(asm, sp),
                                      key)
    def overall_dims():
        """The sheet's overall dimensions, where the manifest puts them —
        after the callouts, or nearest the view before them (issue #89)."""
        if iso or not extent_dims_spec(asm):
            return
        spec = extent_dims_spec(asm)
        # the sides the manifest itself decided (issue #89)
        said = asm.get("extent_dims")
        said = said if isinstance(said, dict) else {}
        job = section if spec["view"] == "section" else front
        if job is None:
            layout.unresolved.append(
                "extent_dims names the section view, which this sheet "
                "does not draw — put them on the front view or enable "
                "the section")
        else:
            width_down = False
            for ax in ("w", "h"):
                if ax not in spec["which"]:
                    continue
                key = "width_side" if ax == "w" else "height_side"
                tried = [spec[key]]
                if not said.get(key):
                    # the engine chose this side, not the manifest, so one
                    # with no room on it is not the end of it (issue #89)
                    tried.append({"top": "bottom", "bottom": "top",
                                  "left": "right",
                                  "right": "left"}[tried[0]])
                before = list(layout.unresolved)
                for sd in tried:
                    got = dim_extents(
                        ctx, layout, job, offs[spec["view"]], which=(ax,),
                        ref=spec["ref"], tol=spec.get("tol"), **{key: sd})
                    if got:
                        layout.unresolved[:] = before
                        ctx.entities += got
                        width_down = width_down or ax == "w"
                        break
                else:
                    if ax == "h" and width_down and round_view(job) \
                            and not said.get(key):
                        # a ROUND view's height is its width over again:
                        # the sheet has that diameter, and one the engine
                        # added by itself and cannot place is not a
                        # dimension anybody is missing (issue #89)
                        layout.unresolved[:] = before

    if asm_cos or asm_locs:
        # they go down BEFORE the balloons and claim what they take, so
        # the fan is ordered against their ink and steps round it — and
        # a balloon the fan cannot then place is the fault it has always
        # been, named with its own number. Nothing is reserved for the
        # fan ahead of them: a note the sheet does not carry tells the
        # vendor nothing, and the balloon column is a column the fan can
        # re-plan, split or pack closer.
        asm_geom = view_geometry(ctx, asm_views, asm_offs,
                                 cut_segs + zone_segs)
        layout.geom = asm_geom
        loc_recs, _floors, _anchors = place_location_dims(
            ctx, layout, asm_locs, asm_views, asm_offs, asm_geom,
            cut_arrows, lfacs=asm_lfacs)
        ctx.entities += loc_recs
        place_zone_labels(ctx, layout, asm_geom)        # issue #88
        if how.get("dims"):
            overall_dims()
        before = layout.snapshot()

        def callouts(cos):
            return place_callouts(
                ctx, layout, cos, asm_views, asm_offs, geom=asm_geom,
                ext_ahead=how.get("ahead") or (),
                near=how.get("near") or False)[0]

        def said():
            return (sum(1 for u in layout.unresolved
                        if u.startswith("callout-")),
                    sum(1 for f in layout.faults
                        if f.startswith("callout-")))

        co_recs = callouts(asm_cos)
        if how and any(said()):
            # in the order their arrows are seen in, as a part sheet's are
            # when the stated order leaves two of them crossing (#18, #89)
            got, kept = said(), asm_cos
            known = [c for c in asm_cos if c.get("view") in asm_views]
            rest = [c for c in asm_cos if c.get("view") not in asm_views]
            for by_view in (True, False):
                order = fan_order(ctx, known, asm_views, asm_offs,
                                  by_view=by_view) + rest
                layout.restore(before)
                callouts(order)
                if said() < got:
                    got, kept = said(), order
            layout.restore(before)
            co_recs = callouts(kept)
        ctx.entities += co_recs
        ctx._targets = callout_targets(layout, asm_cos, asm_offs)
    ctx.entities += thread_lines(ctx, asm.get("threads", []), views, offs)
    if iso and section is None:
        ctx.entities += _view_label(ctx, layout, front, offs["front"],
                                    "ISOMETRIC VIEW")
    elif not (how.get("dims") and (asm_cos or asm_locs)):
        overall_dims()
    if section is not None:
        ctx.entities += _view_label(
            ctx, layout, section, offs["section"],
            f"SECTION {sec_spec.get('label', 'A')}-{sec_spec.get('label', 'A')}")
    for _recs, job, off, spec, _of in detail_recs:
        ctx.entities += detail_caption_records(ctx, layout, job, off)
    # every dimension is down now: a zone's label that has none yet, or
    # that one of them crosses, goes where it is clear (issue #88)
    place_zone_labels(ctx, layout, view_geometry(
        ctx, asm_views, asm_offs, cut_segs + zone_segs), last=True)

    balloon_report = {}
    later_balloons: dict = {}
    if asm.get("balloons", True):
        id_by_file = {p["file"]: p["part_id"] for p in m["parts"]}
        # an analysis written before v0.5.0 has no paths, only names
        id_by_path = {(n.get("path") or n["name"]):
                      id_by_file.get(n.get("target_file"))
                      for n in fc_tree.flatten(
                          analysis["assembly"]["instances"])}
        all_views = dict(views, **detail_jobs, **local_jobs)
        all_offs = dict(offs, **detail_offs, **local_offs)
        for job in all_views.values():
            # where the callouts' arrows land, for the balloons' to keep
            # off (issue #89)
            job["_busy"] = [t for t, _k, _w in layout.leaders]
            job["_land_side"] = {}
        # on a general arrangement the paths ARE the item numbers: the
        # view's instances were collapsed to them (issue #46)
        plan = balloon_plan(m, all_views, id_by_path if items is None
                            else {i: i for i in items},
                            ctx, all_offs, items=items)
        if how.get("cut") and "section" in all_views:
            # the engine's own choice only: a part the manifest put in a
            # view, or that a detail or a local section lists, stays there
            stated = {str(k) for k in (asm.get("balloon_in") or {})}
            ids = id_by_path if items is None else {i: i for i in items}
            for pid, (view, _k) in list(plan.items()):
                k2 = instance_index(all_views["section"], pid, ids)
                if view == "front" and pid not in stated \
                        and k2 is not None and landing_kind(
                            ctx, all_views["section"], all_offs["section"],
                            k2) in ("edge", "area"):
                    plan[pid] = ("section", k2)
        for pid, (view, k) in plan.items():
            # in the arrangement drawn for it, a balloon whose leader
            # crossed the cutting plane's line lands on the side of that
            # line its knee is on (issue #34)
            side = (how.get("land_side") or {}).get(disp_no(pid))
            line = whole_cut_line(layout)
            if side and line:
                all_views[view]["_land_side"][k] = (line, side)
        # a balloon on a detail that is drawn on sheet 2 is drawn THERE
        elsewhere = {f"detail:{str(sp.get('label', 'B'))}"
                     for sp, _of, _p, _j in later}
        # ONE column while it holds them all; otherwise one each side of
        # the view, every balloon on the side its own part sits on. 26
        # numbers need about 360 mm of column and A3 landscape has 290.
        # a fan beside the views may use the whole drawing area's height,
        # not only the part of it the views happen to occupy
        top = ctx.draw_area[3] - 1.4 * ctx.mm(BALLOON_TEXT_MM)
        floor = ctx.draw_area[1] + rows_h
        cap = balloon_capacity(ctx, top, floor, dense=True)
        # the knee of the left column: the balloon itself sits further
        # left again, so the view has to have left room for both
        left_x = min(j["bounds"][0][0] + offs[v][0]
                     for v, j in views.items()) - ctx.mm(16.0) - left_dim
        columns = {"right": band_x, "left": left_x}
        lone = how.get("lone") or "right"
        if side_pinned_one(asm):
            lone = "right"

        def lone_of(view):
            """The side this view's balloons take where the fan is not
            split balloon by balloon."""
            if isinstance(lone, str):
                return lone
            return lone[1 if view == "section" else 0]
        if how.get("outboard"):
            # past the callouts' own words, so a leader passes between
            # them and no balloon stands in their column (issue #89)
            words = [c for c in layout.claims
                     if str(c[4]).startswith("callout-") and c[5] == "anno"]
            columns = {
                "right": max([band_x] + [c[2] + ctx.mm(6.0)
                                         for c in words if c[0] > left_x]),
                "left": min([left_x] + [c[0] - ctx.mm(6.0)
                                        for c in words if c[2] < band_x])}
        # a DETAIL's balloons beside the detail (issue #89): it is an
        # island in the sheet's free room, and from the views' own column
        # its leaders came up through its caption
        beside: dict = {}
        if how.get("beside"):
            mid = (min(z[0] for z in view_rects(views, offs))
                   + max(z[2] for z in view_rects(views, offs))) / 2.0
            for key, off in detail_offs.items():
                (dx0, _y0), (dx1, dy1) = detail_jobs[key]["bounds"]
                sd = "left" if off[0] < mid else "right"
                beside[key] = (sd, off[0] + (dx0 - ctx.mm(10.0)
                                             if sd == "left"
                                             else dx1 + ctx.mm(10.0)),
                               off[1] + dy1)
        inks = view_ink([(v, j, offs[v]) for v, j in views.items()]
                        + [(v, j, local_offs[v])
                           for v, j in local_jobs.items()])
        other = other_ink(layout)
        # the ink a knee ROW has to keep clear of, rather than be ordered
        # against: the opaque pictorial stamp and the sight arrows
        # (issue #30)
        box = getattr(ctx, "_pictorial_box", None)
        stamped = [box] if box else []
        sight_arrows = [(a, b) for a, b, w in layout.keep_off
                        if "arrow" in w]
        # the arrows' own POINTS, kept apart from the list above: a
        # letter and the sight arrow beside it read as one mark
        # (issue #76), and the list above grows to take in the sheet's
        # other leaders, which are not marks and whose far end is a
        # whole column away
        marks = arrow_marks(layout)
        # AND OFF THE SHEET'S OTHER LEADERS (issue #64): a callout names
        # a FEATURE, and its leader stands between the view and the
        # balloon column at a height of its own — exactly as a sight
        # arrow does, so every balloon at that row would cross it
        # whichever one sat there, and stepping one balloon out of its
        # slot only makes the fan cross itself. The ROW is passed over
        # instead. Only a sheet that HAS callouts asks: one without them
        # has no other leader down yet, and is drawn byte for byte as
        # before.
        if asm_cos:
            sight_arrows = sight_arrows + [(t, k)
                                           for t, k, _w in layout.leaders]
        # and the pipeline's own LABELS (issue #51): the view captions,
        # the cutting plane's letters and a detail's own letter on the
        # view it was taken from. A leader through one of those reads as
        # naming it — the layout check calls it `leader-across-text` —
        # and the fan never asked, so a detail at the left of the sheet
        # with its balloons in the column below it ran every leader up
        # through its own caption.
        labels = list(layout.labels)

        def spoilt_leader(tip, knee):
            """Is this leader on a row it should not be on? (issue #51)
            The measure every arrangement of the fan is judged by."""
            return knee_spoilt(ctx, tip, knee, sight_arrows, stamped,
                               labels, marks)

        # in the free column there is room to pass a DIMENSION LINE over as
        # a sight arrow is passed over: it stands between the view and the
        # column too, at a height no reordering moves (issue #89)
        row_off = sight_arrows + (
            [(a, b, w) for a, b, w in layout.dim_lines]
            if how.get("outboard") else [])
        # on a general arrangement an instance IS an item, so it has no twin
        item_ids = items

        started: dict = {}

        def best_start(key, fan, level, above=None):
            """A run of balloons started where it reads best: level with
            its view, or a few steps up or down the free column from there
            (issue #89). The rows of a fan hang from its first one, so a
            run whose top balloon looks through a callout's words is a
            half row out, and no reordering mends that. `above` is the row
            a run over this one left free."""
            if key in started:
                return fan(started[key])       # the same run, asked again
            snap, best = layout.snapshot(), None
            step = balloon_pitch(ctx) / 4.0
            for n in BALLOON_STARTS:
                start = level + n * step
                if above is not None and start > above + 1e-9:
                    continue
                layout.restore(snap)
                base = (len(layout.leaders), len(layout.unresolved),
                        len(layout.faults))
                fan(start)
                got = run_mark(layout, base, spoilt_leader)
                if best is None or got < best[0]:
                    best = (got, start)
                if not any(got[:3]):
                    break
            layout.restore(snap)
            started[key] = best[1]
            return fan(best[1])

        side_mode, pinned_sides = balloon_side_mode(asm)

        # the columns the ENGINE itself chose, for the balloons their
        # own column could not carry (issue #67). It is closure state and
        # not an argument, so every fan drawn after the walk — the
        # section re-plan below included — keeps what the walk settled,
        # as the manifest's own pins are kept.
        chosen_sides: dict = {}

        def run_fans(plan, two_sided=False, settle=False, rows=False):
            """Place every balloon of this plan and say which of them had
            to be left out because a view was in the way (issue #20).

            `two_sided` asks for a column each side even when one would
            hold them all — the arrangement a long view needs (issue #44),
            tried against the single column and kept when it reads
            better. `settle` asks a SINGLE column to be settled the way a
            split fan always has been (issue #51); a split fan settles
            whatever it is asked."""
            by_view: dict = {}
            for pid, (view, k) in plan.items():
                if view in elsewhere or view in beside:
                    continue
                by_view.setdefault(view, []).append((k, disp_no(pid)))
            sides = balloon_sides(ctx, all_views, all_offs, by_view,
                                  balloon_capacity(ctx, top, floor),
                                  columns, always=two_sided)
            if sides:                   # a split fan packs closer
                sides = balloon_sides(ctx, all_views, all_offs, by_view,
                                      cap, columns, always=two_sided)
            for pid, (view, k) in plan.items():
                # the manifest's own choice of side, kept whatever it
                # costs, as `balloon_in`'s choice of view is
                if sides and disp_no(pid) in pinned_sides:
                    sides[(view, k)] = pinned_sides[disp_no(pid)]
                # ... and the engine's own second thought (issue #67):
                # the column this balloon tried could not carry it
                elif sides and disp_no(pid) in chosen_sides:
                    sides[(view, k)] = chosen_sides[disp_no(pid)]
            full = None
            if sides:
                per = {"left": 0, "right": 0}
                for sd in sides.values():
                    per[sd] += 1
                if max(per.values()) > cap:
                    full = (max(per, key=lambda kk: per[kk]), per)
            # a single column keeps starting level with the view (every
            # sheet drawn so far); a split one starts at the top of the
            # area, where the room it needs is
            next_y = {"left": top, "right": top} if sides \
                else {"left": None, "right": None}
            recs, blocked = [], {}
            for sd in ("right", "left"):
                # every view's balloons on this side are ONE fan: ordered
                # in two runs, one view after the other, their leaders
                # cross between the views (issue #18)
                order_v = sorted(by_view, key=lambda v: (v != "front", v))
                runs = [order_v]
                if how.get("outboard") and projection == "below" \
                        and "section" in by_view:
                    # past the callouts' words the column is long and
                    # free, so the section's balloons start LEVEL with the
                    # section under the front view's, and their leaders
                    # run straight in instead of back down across every
                    # word between (issue #89). The views stand one over
                    # the other, so the two runs cannot cross.
                    runs = [[v for v in order_v if v != "section"],
                            ["section"]]
                for views_ in runs:
                    items = [(all_views[view], all_offs[view], k, pid)
                             for view in views_
                             for (k, pid) in by_view[view]
                             if sides.get((view, k),
                                          lone_of(view)) == sd]
                    if not items:
                        continue
                    if how:
                        items = [(j, o, nearest_twin(
                            ctx, j, o, k, (columns[sd], o[1]),
                            id_by_path if item_ids is None else None), pid)
                            for j, o, k, pid in items]

                    def fan(start, items=items, sd=sd):
                        return balloons_fan(
                            ctx, layout, None, None, items, start_y=start,
                            knee_x=columns[sd], side=sd, dense=bool(sides),
                            inks=inks, other=other, in_the_way=blocked,
                            step_off=row_off, hide=stamped,
                            floor=floor, settle=bool(sides) or settle,
                            labels=labels, settle_rows=rows, marks=marks)

                    start = next_y[sd]
                    if len(runs) > 1 and not sides:
                        view = "section" if views_ == ["section"] \
                            else "front"
                        level = (all_views[view]["bounds"][1][1]
                                 + all_offs[view][1])
                        key = (sd, view, bool(sides) or settle, rows, start,
                               tuple((i[2], i[3]) for i in items))
                        got, next_y[sd] = best_start(
                            key, fan, level if start is None
                            else min(start, level), start)
                    else:
                        got, next_y[sd] = fan(start)
                    recs += got
            for view, (sd, kx, y) in sorted(beside.items()):
                items = [(all_views[view], all_offs[view], k, disp_no(pid))
                         for pid, (v, k) in plan.items() if v == view]
                if items:
                    got, _y = balloons_fan(
                        ctx, layout, None, None, items, start_y=y,
                        knee_x=kx, side=sd, inks=inks, other=other,
                        in_the_way=blocked, step_off=sight_arrows,
                        hide=stamped, floor=floor, settle=True,
                        labels=labels, settle_rows=rows, marks=marks)
                    recs += got
            return recs, blocked, sides, full

        snap = layout.snapshot()
        base = (len(layout.leaders), len(layout.unresolved),
                len(layout.faults))

        def attempt(plan, two_sided, settle=False, rows=False):
            """One whole fan, from the layout as it stood before any
            balloon was placed, with its own quality in front."""
            layout.restore(snap)
            got = run_fans(plan, two_sided, settle, rows)
            return (fan_mark(layout, base, spoilt_leader),) + got

        def best_rows(plan, two_sided, settle):
            """This plan's best arrangement, and whether it is the new
            one: today's fan, and — when that one faults, crosses itself
            or leaves a leader on ink or a row it should not be on — the
            same fan settled against those rows as well (issue #51). A
            tie keeps today's, so a fan nothing improves is the fan it
            always was, and the winner is drawn LAST, because every
            attempt puts the layout back to how it stood before any
            balloon was placed."""
            got = attempt(plan, two_sided, settle, False)
            if not (got[0][1] or got[0][2] or got[0][3]):
                return got, False
            alt = attempt(plan, two_sided, settle, True)
            if fan_improves(alt[0], got[0]):
                return alt, True
            return attempt(plan, two_sided, settle, False), False

        two_sided = side_mode == "both"
        settle = rows_too = False
        quality, recs, blocked, sides, full = attempt(plan, two_sided)
        if side_mode == "auto" and not sides:
            # ONE column holds them all — but on a long view the far end's
            # leaders then run its whole length, over the other parts' ink
            # and through their leaders (issue #44). Draw the fan the
            # other way too and keep the one that reads better; a tie
            # keeps the single column, so a sheet nothing improves is the
            # sheet it always was.
            trial = attempt(plan, True)
            if trial[0] < quality:
                quality, recs, blocked, sides, full = trial
                two_sided = True
            else:
                quality, recs, blocked, sides, full = attempt(plan, False)
        if not sides:
            # ONE COLUMN IS ONE FAN (issue #51). A split fan fixes each
            # landing where the fan was ordered from and exchanges the
            # pairs that would still cross; a single column did neither,
            # so its order was the landings' HEIGHTS and its arrows slid
            # along their own edges as each knee was tried. Where one
            # column carries a DETAIL's balloons as well as the section's
            # — the detail drawn under the section, its arrows landing
            # below every other view's — the heights said one order and
            # the column another, and each of the detail's leaders
            # crossed each of the section's. Settled the same way the
            # split fan is, and kept only when it READS better, so a fan
            # nothing improves is the fan it always was.
            trial = attempt(plan, two_sided, True)
            if trial[0] < quality:
                quality, recs, blocked, sides, full = trial
                settle = True
            else:
                quality, recs, blocked, sides, full = attempt(
                    plan, two_sided, False)
        # THE ROWS A LEADER MUST NOT SIT ON (issue #51): the pictorial
        # and the sight arrows, which fan_rows can only pass over for the
        # whole fan at once, and the pipeline's own captions and letters,
        # which nothing asked about at all. Kept when the sheet reads
        # better for it, over BOTH columns, since a fan that reads better
        # on its own can read worse beside the other one.
        got, rows_too = best_rows(plan, two_sided, settle)
        quality, recs, blocked, sides, full = got
        # A COLUMN THE LEADER CAN REACH (issue #67). A fan is ordered
        # within its OWN column, so when its leaders still cross after
        # settling, the rows that column can offer and the order its
        # arrows must be seen in disagree, and no exchange will settle
        # it: on the sheet this was found on — the section drawn under
        # the front view, the detail island beside the left column —
        # every leader from a LOW knee to a part at the far end of the
        # front view crossed the section, so the parts that had to be
        # reached from high knees were exactly the ones the fan wanted
        # at the bottom. What is left to try is the other column, which
        # the side was never asked about again: it is chosen once, by
        # how far each arrow is from each column, and a part at the
        # edge of the view cannot change sides later without its leader
        # crossing the view. So the balloons the fan could not get
        # right — the ones that cross, and the ones it could not place
        # at all — are sent to the other column TOGETHER and the whole
        # fan drawn again, kept only when it reads better. A fan with
        # nothing wrong with it is never asked, so it is the fan it
        # always was, byte for byte.
        if sides and quality[2]:
            trouble = fan_trouble(layout, base)
            moves = fan_side_moves(plan, sides, pinned_sides, trouble,
                                   disp_no)
            kept: dict = {}
            for shown in [s for s in trouble
                          if s in moves][:FAN_SIDE_TRIES]:
                if not (quality[0] or quality[1] or quality[2]):
                    break       # nothing left for a column to answer
                # TOGETHER, not one at a time: moving ONE of them leaves
                # the column it came from free to take the crossing-free
                # order, which on the sheet this was found on stranded
                # two balloons it had been able to place — worse, by a
                # fan's own measure, than the crossings it cured. Each
                # balloon is added to the ones already sent over and the
                # whole fan drawn again, so a step is only kept when the
                # WHOLE arrangement reads better than the best so far.
                chosen_sides[shown] = moves[shown]
                trial, trial_rows = best_rows(plan, two_sided, settle)
                if fan_improves(trial[0], quality):
                    quality, recs, blocked, sides, full = trial
                    rows_too, kept = trial_rows, dict(chosen_sides)
            chosen_sides.clear()
            chosen_sides.update(kept)
            # the winner is drawn LAST, as best_rows does it
            quality, recs, blocked, sides, full = attempt(
                plan, two_sided, settle, rows_too)
        # A balloon the section was in the way of belongs in the section,
        # when the section shows that part at all: moving it is better
        # than a leader over the hatch, and better than no balloon
        # (issue #20). The whole fan is placed again, because every knee
        # below it moves up.
        pid_of = {disp_no(pid): pid for pid in plan}
        forced = {str(k) for k in (asm.get("balloon_in") or {})}
        moved = {}
        for shown, view in blocked.items():
            pid = pid_of.get(shown)
            if pid in forced:
                continue        # the manifest said where this one goes
            who = pid if items is not None else next(
                (p["part_id"] for p in m["parts"]
                 if str(p["part_id"]) == pid), None)
            if who is None or view not in all_views:
                continue
            k = instance_index(all_views[view], who,
                               {i: i for i in items} if items is not None
                               else id_by_path)
            if k is not None:
                moved[pid] = (view, k)
        if moved:
            # each plan with its own best arrangement, because one that
            # read better before a balloon moved into the section can
            # read worse after it: every knee below that balloon moves
            trial, trial_rows = best_rows(trial_plan := dict(plan, **moved),
                                          two_sided, settle)
            if len(trial[2]) < len(blocked):
                plan, rows_too = trial_plan, trial_rows
                quality, recs, blocked, sides, full = trial
            else:
                quality, recs, blocked, sides, full = attempt(
                    plan, two_sided, settle, rows_too)
        ctx.entities += recs
        layout.faults += balloons_on_labels(layout, base, spoilt_leader)
        # A PIN THE DRAWING IGNORED (issue #50): one naming a part no
        # balloon on this sheet carries, or one made when the fan came out
        # as a single column, used to be dropped without a word — so did
        # every pin on a one-digit part number, which is what the issue
        # was filed for. A pin is a decision; if it cannot be kept the
        # sheet says which one and why.
        layout.faults += stray_pin_faults(pinned_sides, plan, elsewhere,
                                          sides)
        ctx._targets = list(getattr(ctx, "_targets", [])) \
            + balloon_targets(plan, all_views, all_offs, elsewhere,
                              id_by_path if items is None else None)
        if full:
            side_name, per = full
            layout.unresolved.append(
                f"balloons: the {side_name} column has {per[side_name]} "
                f"numbers and room for {cap} — even with both sides in "
                f"use {sum(per.values())} balloons need more column than "
                "this sheet has; use a bigger sheet or balloon fewer "
                "part numbers per view")
        later_balloons.update({v: [] for v in elsewhere})
        for pid, (view, k) in plan.items():
            if view in elsewhere:
                later_balloons[view].append((k, disp_no(pid)))
        wanted = items if items is not None else [p["part_id"]
                                                  for p in m["parts"]]
        missing = [pid for pid in wanted if str(pid) not in plan]
        listed = not_shown_ids(m)
        balloon_report = {"ballooned": {k: v[0] for k, v in plan.items()},
                          "columns": 2 if sides else 1,
                          "one_holds": len(plan) <= balloon_capacity(
                              ctx, top, floor),
                          "capacity_per_column": cap,
                          "not_shown": missing,
                          "listed_only": sorted(listed)}
        for pid in missing:
            # a part number with nowhere to point is a parts table that does
            # not match the drawing: say so rather than ship it — by NAME,
            # with what can be done about it (issue #45). The manifest may
            # answer that no view can show it: that part keeps its row and
            # its note, and is not reported here.
            if str(pid) in listed:
                continue
            if items is not None:
                spec = next((sp for sp, _p in sub_instances(m, analysis)
                             if str(sp.get("item")
                                    or sp.get("drg_no")) == str(pid)), {})
                layout.unresolved.append(
                    f"item-{pid}: no view on this general arrangement "
                    f"shows {spec.get('description') or 'this sub-assembly'}"
                    " — check it is a first-level sub-assembly of this "
                    "assembly and that its `document` is the file the "
                    "analysis records for it")
                continue
            part = next((p for p in m["parts"]
                         if str(p["part_id"]) == str(pid)), None)
            what = (part or {}).get("description") or ""
            layout.unresolved.append(
                f"balloon-{pid}: no view on this sheet shows "
                f"{what or 'this part'} — it is inside another part, or "
                "off the cutting plane, so the drawing has nothing of its "
                "own to point at. Cut it where it is with a local section "
                "(`local_sections`), enlarge a view that does show it as a "
                "detail, point the balloon at a view that shows it "
                '(`balloon_in`), or list it in the table with no balloon '
                '("not_shown") and say in a fab note where it goes')
        # A PART THE DRAWING SHOWS NOTHING OF (issue #49): its table row
        # claims it, a balloon may even point into the view, and no view
        # draws a line of it. That happened when a section failed to cut
        # the material in front of a part — the part was then behind solid
        # ink with the hatch painted over it — and nothing reported it,
        # because the sheet does not say which ink is which part and the
        # value check reads words, not lines.
        blank = parts_with_no_ink(ctx, all_views, id_by_path if items is None
                                  else {i: i for i in items},
                                  [pid for pid in wanted
                                   if str(pid) not in listed
                                   and str(pid) in plan])
        for pid in blank:
            part = next((p for p in m["parts"]
                         if str(p["part_id"]) == str(pid)), None)
            what = (part or {}).get("description") or "this part"
            layout.faults.append(
                f"part-{pid}: no view on this sheet draws any ink of "
                f"{what} — its row claims a part the drawing does not "
                "show. Check the section really cuts the material in "
                "front of it, cut it where it is with a local section "
                "(`local_sections`), or list it with no balloon "
                '("not_shown") and say in a fab note where it goes')
    ctx.entities += place_notes(ctx, layout, asm.get("fab_notes", []), rows_h)
    layout.unresolved.extend(overflow)
    # what the table was planned to print, cell by cell: the value check
    # reads the printed table against THIS, since grouping and the
    # continuation sheet decide which rows a part's own values reach
    table_report["cells"] = [parts_row_cells(r, analysis, m) for r in rows]
    meta = {"parts_table": table_report, "hatch": hatch_report,
            "balloons": balloon_report,
            "local_sections": [str(sp.get("label", "S"))
                               for sp in local_specs
                               if local_key(sp) in local_src],
            "details": [str(s.get("label", "B")) for s in detail_specs_list],
            "section": section is not None}
    ctx._own_labels = list(layout.labels)
    ctx._layout = layout
    sheets = [(ctx, replaced, layout.report(), meta)]
    if rest_rows or later:
        n_sheets = max(2, table_report["sheets"])
        sheets.append(continuation_sheet(
            m, asm, rest_rows, analysis, [2, n_sheets],
            details=later, balloons=later_balloons,
            hatch_styles=hatch_report.get("hatch_styles"))
            + ({"parts_table": {"continuation_of": asm["drg_no"]},
                "details": [str(sp.get("label", "B"))
                            for sp, _o, _p, _j in later]},))
    return sheets


# ------------------------------------------- the diagram sheet (issue #63)
# A sheet that explains a SYSTEM and has no model behind it: labelled
# boxes, arrows between them, numbered steps and a few words. Everything
# else about it is an ordinary sheet — the project's own title block, the
# paper it asks for, the same Layout engine and zero-overlap rule, both
# checks — and the one thing it has not got is a scale, so SCALE reads
# NTS. The geometry lives in src/diagram.py; what follows turns a plan
# into ink and places the labels that need free space through the same
# collision ladder as any other annotation.

# where a connector's own label may sit: perpendicular offsets from its
# line, nearest first, then a step along the line in either direction
DIAGRAM_LABEL_OFFSETS_MM = (2.5, 4.5, 7.0, 11.0)
DIAGRAM_LABEL_SLIDES = (0.0, 0.22, -0.22, 0.38, -0.38)


def diagram_shape_ink(shape, rect):
    """The OUTLINE of one flow-chart symbol (issue #74, ISO 5807).

    ISO 5807 fixes the shapes; the proportions here — a terminator with
    semicircular ends, a parallelogram leaning by diagram.IO_SLANT_FRAC
    of its height — are the usual drawing-office figures and come from
    secondary sources, not from the standard's own text (interp.). The
    process rectangle is the box every block has always been, to the
    byte."""
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    if shape == "decision":          # a rhombus: a question
        return [mw.polyline([(x0, cy), (cx, y0), (x1, cy), (cx, y1)],
                            closed=True, props=mw.P)]
    if shape == "terminator":        # where the chart starts or stops
        r = (y1 - y0) / 2.0
        return [mw.line((x0 + r, y0), (x1 - r, y0), props=mw.P),
                mw.line((x0 + r, y1), (x1 - r, y1), props=mw.P),
                mw.arc((x0 + r, cy), r, math.pi / 2.0, 3.0 * math.pi / 2.0,
                       props=mw.P),
                mw.arc((x1 - r, cy), r, -math.pi / 2.0, math.pi / 2.0,
                       props=mw.P)]
    if shape == "io":                # a parallelogram: data in or out
        sl = diagram.IO_SLANT_FRAC * (y1 - y0)
        return [mw.polyline([(x0, y0), (x1 - sl, y0), (x1, y1),
                             (x0 + sl, y1)], closed=True, props=mw.P)]
    return [mw.polyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
                        closed=True, props=mw.P)]


# where a step NUMBER is tried, as (dx, dy) of the symbol's own corners
DIAGRAM_STEP_SPOTS = (("left", "top"), ("right", "top"),
                      ("left", "bottom"), ("right", "bottom"))


def diagram_step_number(ctx, layout, block, rect):
    """A block's optional STEP NUMBER (issue #74), beside its own symbol.

    It stands OUTSIDE the outline, because the inside is the label's and
    a rhombus has no corner to spare; its own ink is claimed like every
    other annotation's, and a number with nowhere clear to stand is a
    FAULT naming the block — a step number nobody can read is a step the
    procedure's text refers to and the drawing does not carry."""
    text = str(block.get("step") or "").strip()
    if not text:
        return [], None
    h = ctx.mm(diagram.STEP_TEXT_MM)
    gap = ctx.mm(diagram.STEP_GAP_MM)
    w = mw.text_w(text, h)
    for side, end in DIAGRAM_STEP_SPOTS:
        x = (rect[0] - gap - w) if side == "left" else (rect[2] + gap)
        y = (rect[3]) if end == "top" else (rect[1] + h)
        r = (x, y - h, x + w, y)
        if layout.inside(r) and not layout.collides(r):
            layout.claim(r, f"step-{block['id']}", "anno")
            layout.labels.append(
                (mw.mtext_ink((x, y), [text], h, attach=0),
                 f"step {text}"))
            return [mw.mtext((x, y), text, h, attach=0,
                             props=mw.P_ANNO)], None
    return [], (f"the step number {text!r} on {block['id']!r} has nowhere "
                "clear to stand beside its own symbol — a bigger paper, "
                "fewer blocks a row, or no step numbers on this sheet")


def diagram_box(ctx, layout, block, rect):
    """One labelled box: its outline in the drawing's own ink, its label
    centred in it, and the whole box claimed so nothing else lands on it.

    The outline is the block's own SHAPE (issue #74) — a process
    rectangle unless it says otherwise — and the label is centred in
    what that shape leaves of the box."""
    h = ctx.mm(diagram.BOX_TEXT_MM)
    lines = diagram.box_lines(block)
    # centred in what the unit's own connectors and its own shape leave
    # of it (issues #70, #74)
    inner = diagram.label_rect(block, rect, ctx.mm)
    cx, cy = (inner[0] + inner[2]) / 2.0, (inner[1] + inner[3]) / 2.0
    recs = diagram_shape_ink(diagram.shape_of(block), rect)
    recs.append(mw.mtext((cx, cy), "\n".join(lines), h, attach=4,
                         props=mw.P_ANNO))
    layout.claim(rect, f"block-{block['id']}", "anno")
    layout.labels.append((mw.mtext_ink((cx, cy), lines, h, attach=4),
                          f"block {block['id']}"))
    return recs


def diagram_ports(ctx, layout, block, rect):
    """A unit's CONNECTORS (issue #70, IEC 61082-1): each one's box drawn
    on the unit's own outline, its designation beside it, and every way's
    terminal name printed inside the unit at its own connection point.

    Returns (records, {"<port>.<terminal>": (point, outward direction)}):
    the names a wire's end can reach. The names go INSIDE the unit, where
    there is room for them and where nothing else is drawn — outside they
    would stand in the very lane the wires leave by."""
    recs, points = [], {}
    rh = ctx.mm(diagram.PORT_REF_MM)
    th = ctx.mm(diagram.PORT_TEXT_MM)
    for g in diagram.port_geom(block, rect, ctx.mm):
        box, port = g["box"], g["port"]
        recs.append(mw.polyline([(box[0], box[1]), (box[2], box[1]),
                                 (box[2], box[3]), (box[0], box[3])],
                                closed=True, props=mw.P))
        layout.claim(box, f"port-{block['id']}-{port['ref']}", "anno")
        if port["ref"]:
            (rx, ry), att = g["ref_at"]
            recs.append(mw.mtext((rx, ry), port["ref"], rh, attach=att,
                                 props=mw.P_ANNO))
            layout.labels.append(
                (mw.mtext_ink((rx, ry), [port["ref"]], rh, attach=att),
                 f"connector {port['ref']}"))
        for name, pt, (at, att, rot) in zip(port["terminals"], g["points"],
                                            g["names"]):
            if not name:
                continue
            recs.append(mw.mtext(at, name, th, attach=att, rotation=rot,
                                 props=mw.P_ANNO))
            # a name on a top or bottom connector reads UP the sheet, and
            # its ink is turned with it
            ink = mw.mtext_ink(at, [name], th, attach=att, rotation=rot)
            layout.claim(ink, f"term-{block['id']}-{port['ref']}-{name}",
                         "anno")
            layout.labels.append((ink, f"terminal {port['ref']}.{name}"))
            points[f"{port['ref']}.{name}"] = (pt, g["dir"])
    return recs, points


def diagram_wire_ink(ctx, layout, wire, pts, spec=None):
    """One pin-to-pin wire: its line, its arrowheads if it states any, and
    every leg claimed as ink, so a label put down later stands clear of
    it."""
    recs = [mw.polyline(pts, props=diagram_signal_props(ctx, spec or {},
                                                        wire))]
    recs += diagram_arrows(ctx, pts, wire.get("arrow", "none"))
    hair = ctx.mm(0.4)
    for p, q in zip(pts, pts[1:]):
        layout.claim((min(p[0], q[0]) - hair, min(p[1], q[1]) - hair,
                      max(p[0], q[0]) + hair, max(p[1], q[1]) + hair),
                     f"wire-{wire.get('from')}-{wire.get('to')}", "anno")
    return recs


def diagram_junctions(ctx, routes):
    """A filled dot where wires JOIN (IEC 617 / IS 12032 03-02-01, the
    connection of conductors). Wires that merely cross carry none — which
    is what makes a crossing readable as a crossing."""
    r = ctx.mm(diagram.JUNCTION_R_MM)
    out = []
    for x, y in diagram.junctions(routes):
        ring = [(x + r * math.cos(a * math.pi / 6.0),
                 y + r * math.sin(a * math.pi / 6.0)) for a in range(12)]
        out.append(mw.hatch([ring + [ring[0]]], "SOLID", props=mw.P))
    return out


def diagram_arrows(ctx, pts, arrow):
    """The arrowheads a connector carries: at the `to` end for "one", at
    both for "two", none for "none"."""
    if arrow == "none":
        return []
    size = ctx.mm(diagram.ARROW_MM)
    out = []
    a, b = pts[-2], pts[-1]
    out += [arrowhead(b, (b[0] - a[0], b[1] - a[1]), size)]
    if arrow == "two":
        a, b = pts[1], pts[0]
        out += [arrowhead(b, (b[0] - a[0], b[1] - a[1]), size)]
    return out


def diagram_crossed(item, pts, rects) -> list[str]:
    """The ids of the blocks this line runs ACROSS, its own two ends
    left out (issue #70, and #71 for the connectors too).

    A line drawn over a box reads as a connection to it, and names a
    signal that box has not got. An end that names the BOX ITSELF runs
    into it, so that box is left out. An end on one of its TERMINALS is
    not (issue #82): such a wire leaves the outline outward and has no
    business inside the unit, and the wire that ran in at one side of a
    unit and across it to a terminal on the other was reported by
    nothing, because the end named the unit."""
    mine = [str(item.get("from") or ""), str(item.get("to") or "")]
    return diagram.wire_crosses(
        pts, {k: r for k, r in rects.items() if k not in mine})


def diagram_signal_props(ctx, spec, item) -> str:
    """The props tail a connector or a wire of this signal type is drawn
    with (issue #71): its own LINETYPE and its own printed WEIGHT.

    MusaCAD's Linetype enum holds four patterns and the rest are LOADED
    linetypes, defined by an LTYPEDEF and authored in printed
    millimetres over LTSCALE_BASE — LTSCALE already carries den/num — so
    a style reads the same at every sheet scale. An item that names no
    signal type gets the tail it always had, to the byte."""
    sig = diagram.signal_of(spec, item)
    if sig is None:
        return mw.P
    style = sig["style"]
    if style in diagram.LOADED_STYLES:
        name, desc, pattern = diagram.LOADED_STYLES[style]
        lt = ctx.use_linetype(name, desc,
                              [v / mw.LTSCALE_BASE for v in pattern])
    else:
        lt = diagram.BUILTIN_STYLES.get(style, 0)
    lw = round(sig["weight"] * 100.0)
    if lt == 0 and lw == round(diagram.DEFAULT_WEIGHT_MM * 100.0):
        return mw.P          # a plain line at the sheet's own weight
    return mw.line_props(linetype=lt, lineweight=lw)


def _conn_shapes(conn, shapes):
    """The shape at each end of a connector — `process` for anything
    that is not a block, which is what a symbol and a connection point
    have always been drawn and routed as."""
    sh = shapes or {}
    return (sh.get(conn["from"], "process"), sh.get(conn["to"], "process"))


def diagram_connector_ink(ctx, layout, conn, rects, spec=None, shapes=None):
    """A connector's line and arrowheads, with every leg claimed as ink: a
    label put down later has to stand CLEAR of the lines, not on them."""
    # an end may name a block, a symbol, or one of a symbol's own
    # connection points, "<ref>.<port>" (issue #73) — a port is a point,
    # which routes as a rect of no size
    a, b = rects[conn["from"]], rects[conn["to"]]
    # and it meets each end's own SHAPE (issue #74): a parallelogram
    # leans, so a line stopping at the box's edge stops short of it
    pts = diagram.route(a, b, conn.get("route", "auto"),
                        shapes=_conn_shapes(conn, shapes))
    recs = [mw.polyline(pts, props=diagram_signal_props(ctx, spec or {},
                                                        conn))]
    recs += diagram_arrows(ctx, pts, conn.get("arrow", "one"))
    hair = ctx.mm(0.4)
    for p, q in zip(pts, pts[1:]):
        layout.claim((min(p[0], q[0]) - hair, min(p[1], q[1]) - hair,
                      max(p[0], q[0]) + hair, max(p[1], q[1]) + hair),
                     f"conn-{conn['from']}-{conn['to']}", "anno")
    return recs, pts


def diagram_connector_label(ctx, layout, conn, pts):
    """A connector's short label, beside its longest leg.

    Tried nearest the line first and then further out, both sides, and
    then stepped along the leg: a label ON the line reads as part of it,
    and one over a box reads as that box's."""
    text = str(conn.get("label") or "")
    if not text:
        return [], None
    h = ctx.mm(diagram.CONN_LABEL_MM)
    w = mw.text_w(text, h)
    (p, q) = diagram.longest_leg(pts)
    vx, vy = q[0] - p[0], q[1] - p[1]
    ln = math.hypot(vx, vy) or 1.0
    ux, uy = vx / ln, vy / ln
    px, py = -uy, ux
    for slide in DIAGRAM_LABEL_SLIDES:
        base = (p[0] + vx * (0.5 + slide), p[1] + vy * (0.5 + slide))
        for off_mm in DIAGRAM_LABEL_OFFSETS_MM:
            for sign in (1.0, -1.0):
                d = ctx.mm(off_mm) * sign
                cx = base[0] + px * d + ux * 0.0
                cy = base[1] + py * d
                r = (cx - w / 2.0, cy - h * 0.7, cx + w / 2.0, cy + h * 0.7)
                if layout.inside(r) and not layout.collides(r):
                    layout.claim(r, f"conn-label-{text}", "anno")
                    layout.labels.append(
                        (mw.mtext_ink((cx, cy), [text], h, attach=4), text))
                    return [mw.mtext((cx, cy), text, h, attach=4,
                                     props=mw.P_ANNO)], None
    return [], (f"the connector label {text!r} has nowhere clear to sit "
                f"between {conn['from']} and {conn['to']} — shorten it, or "
                "give the diagram a bigger paper")


# how far along the branch an outcome label is tried, as a fraction of
# the first leg: near where the line LEAVES the question, which is where
# it says which way the reader goes
DIAGRAM_OUTCOME_ALONG = (0.25, 0.42, 0.60, 0.80)


def diagram_outcome_label(ctx, layout, conn, pts):
    """The OUTCOME on a branch out of a decision (issue #74): PASS,
    HOLD, YES, NO.

    It goes at the BRANCH — beside the first leg, near where the line
    leaves the question — because that is where it tells the reader
    which way to go. Out in the middle of a long run it reads as the
    name of the line, which is what a connector's own `label` is."""
    text = str(conn.get("outcome") or "").strip()
    if not text:
        return [], None
    h = ctx.mm(diagram.CONN_LABEL_MM)
    w = mw.text_w(text, h)
    p0, p1 = pts[0], pts[1]
    vx, vy = p1[0] - p0[0], p1[1] - p0[1]
    ln = math.hypot(vx, vy) or 1.0
    ux, uy = vx / ln, vy / ln
    px, py = -uy, ux
    for along in DIAGRAM_OUTCOME_ALONG:
        base = (p0[0] + vx * along, p0[1] + vy * along)
        for off_mm in DIAGRAM_LABEL_OFFSETS_MM:
            for sign in (1.0, -1.0):
                d = ctx.mm(off_mm) * sign
                cx, cy = base[0] + px * d, base[1] + py * d
                r = (cx - w / 2.0, cy - h * 0.7, cx + w / 2.0, cy + h * 0.7)
                if layout.inside(r) and not layout.collides(r):
                    layout.claim(r, f"outcome-{text}", "anno")
                    layout.labels.append(
                        (mw.mtext_ink((cx, cy), [text], h, attach=4), text))
                    return [mw.mtext((cx, cy), text, h, attach=4,
                                     props=mw.P_ANNO)], None
    return [], (f"the outcome {text!r} has nowhere clear to stand at the "
                f"branch from {conn['from']} to {conn['to']} — a shorter "
                "word, another order for the boxes, or a bigger paper")


# how a placed symbol's own designation and value are drawn (issue #73)
SYMBOL_TEXT_MM = 2.5
# rings, in printed mm, the designation and the value are tried in
SYMBOL_LABEL_RINGS_MM = (1.2, 2.4, 4.0, 6.5, 10.0)
SYMBOL_LABEL_NAMES = {"ref": "designation", "value": "value",
                      "note": "note"}


def symbol_cells(specs):
    """The grid cells the symbols stand in, so the grid reaches them: a
    symbol is not a block, but it takes a cell (issue #73) — and a big
    one (a matrix) takes the several its `span` states."""
    out = []
    for sp in specs or []:
        if sp.get("at") is None:
            continue
        r, c = (int(v) for v in sp["at"])
        dr, dc = symbol_span(sp)
        out += [(r, c), (r + dr - 1, c + dc - 1)]
    return out


def symbol_span(spec):
    """How many cells a symbol takes, [rows, cols]. One by default; a
    matrix of eleven rows needs more than a box's worth of sheet."""
    span = spec.get("span") or [1, 1]
    return max(1, int(span[0])), max(1, int(span[1]))


def symbol_origin(ctx, spec, geom, rects):
    """Where a symbol's own origin goes: the centre of the grid cell it
    states, or beside the block it names."""
    if spec.get("at") is not None:
        row, col = (int(v) for v in spec["at"])
        dr, dc = symbol_span(spec)
        a = diagram.cell_rect(geom, row, col)
        b = diagram.cell_rect(geom, row + dr - 1, col + dc - 1)
        r = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]),
             max(a[3], b[3]))
        return ((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0), None
    of = str(spec.get("of"))
    if of not in rects:
        return None, (f"the symbol {spec.get('ref') or spec.get('type')!r} "
                      f"stands beside {of!r}, which is not a block on this "
                      "sheet")
    r = rects[of]
    gap = ctx.mm(float(spec.get("gap", 10.0)))
    cx, cy = (r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0
    side = str(spec.get("side", "right"))
    return {"right": (r[2] + gap, cy), "left": (r[0] - gap, cy),
            "top": (cx, r[3] + gap), "bottom": (cx, r[1] - gap)}.get(
                side, (r[2] + gap, cy)), None


def symbol_label_spot(ctx, layout, box, lines, h, above=True, segs=(),
                      over_wires=False):
    """A spot for one of a symbol's own labels.

    Standard practice puts the DESIGNATION above the symbol and the
    value under it, so that is what is tried first; the other side, and
    then each side of it, are the fallbacks — a label that cannot stand
    where it belongs still belongs to its symbol."""
    w = max(mw.text_w(ln, h) for ln in lines)
    th = h * mw.MTEXT_LINE_SPACING * len(lines)
    cx = (box[0] + box[2]) / 2.0
    cy = (box[1] + box[3]) / 2.0
    for ring in SYMBOL_LABEL_RINGS_MM:
        g = ctx.mm(ring)
        up = (cx - w / 2.0, box[3] + g)
        down = (cx - w / 2.0, box[1] - g - th)
        spots = ([up, down] if above else [down, up]) + [
            (box[2] + g, cy - th / 2.0), (box[0] - g - w, cy - th / 2.0)]
        # and the CORNERS (issue #82): with the wires down before it, a
        # label whose sides are all lanes still has the corners between
        # them, beside the symbol it belongs to
        hi_ = (box[3] + g) if above else (box[1] - g - th)
        lo_ = (box[1] - g - th) if above else (box[3] + g)
        spots += [(box[2] + g, hi_), (box[0] - g - w, hi_),
                  (box[2] + g, lo_), (box[0] - g - w, lo_)]
        for x0, y0 in spots:
            r = (x0, y0, x0 + w, y0 + th)
            if not layout.inside(r) or layout.on_block(r):
                continue
            if over_wires:
                pad = ctx.mm(0.8)
                hit = any(Layout._overlap(r, c[:4], pad)
                          for c in layout.claims
                          if not str(c[4]).startswith("wire-"))
            else:
                hit = layout.collides(r) or diagram.segs_hit_rect(
                    segs, r, ctx.mm(diagram.WIRE_TEXT_CLEAR_MM))
            if not hit:
                return r
    return None


def diagram_symbol(ctx, layout, spec, geom, rects, labels=True):
    """One graphical symbol, drawn to its own figure in the standard
    (src/symbols.py) and placed where the manifest puts it.

    Returns (records, rect, ports, texts_placed, problem). The symbol's
    ink is the drawing's own — claimed, so nothing else lands on it —
    and its designation (IEC 81346-2) and value stand beside it."""
    kind = str(spec.get("type", ""))
    ref = str(spec.get("ref") or "")
    who = ref or kind
    at, problem = symbol_origin(ctx, spec, geom, rects)
    if problem:
        return [], None, {}, [], problem
    built = sym.build(spec, ctx.mm(sym.M_MM))
    ox, oy = at
    box = built["box"]
    rect = (box[0] + ox, box[1] + oy, box[2] + ox, box[3] + oy)
    # the names the figure carries stand outside its lines (a matrix's
    # rows are beside their terminals), so they are part of what it takes
    for x, y, text, h, attach, rot in built["texts"]:
        ink = mw.mtext_ink((x + ox, y + oy), [text], h, attach=attach,
                           rotation=rot)
        rect = (min(rect[0], ink[0]), min(rect[1], ink[1]),
                max(rect[2], ink[2]), max(rect[3], ink[3]))
    if not layout.inside(rect) or layout.on_block(rect):
        return [], None, {}, [], (
            f"the symbol {who!r} ({built['number']}) lands off the drawing "
            "area — give its cell room, a bigger paper, or stand it beside "
            "another block")
    if layout.collides(rect):
        on = [c[4] for c in layout.claims
              if Layout._overlap(rect, c[:4], 0.0)]
        return [], None, {}, [], (
            f"the symbol {who!r} ({built['number']}) lands on "
            f"{on[0] if on else 'something already placed'} — give it a "
            "cell of its own, a `span` of more of them, or a bigger paper")
    recs = prim_records(built["prims"], (ox, oy))
    layout.claim(rect, f"symbol-{who}", "anno")
    segs = prim_segments(built["prims"], (ox, oy))
    for a, b in segs:
        layout.keep_off.append((a, b, f"the symbol {who!r}"))
    # the characters the figure itself carries: a multipole connector's
    # pole count, a matrix's row and column names
    placed = []
    for x, y, text, h, attach, rot in built["texts"]:
        recs.append(mw.mtext((x + ox, y + oy), text, h, attach=attach,
                             rotation=rot, props=mw.P_ANNO))
        layout.labels.append((mw.mtext_ink((x + ox, y + oy), [text], h,
                                           attach=attach, rotation=rot),
                              text))
        placed.append(text)
    ports = {k: (v[0] + ox, v[1] + oy) for k, v in built["ports"].items()}
    if not labels:
        return recs, rect, ports, placed, None
    more, rect, done, problem = diagram_symbol_labels(ctx, layout, spec,
                                                      rect)
    recs += more
    placed += done
    if problem:
        return recs, rect, {}, placed, problem
    return recs, rect, ports, placed, None


def diagram_symbol_labels(ctx, layout, spec, rect, segs=()):
    """A symbol's designation, value and note, beside it (issue #73).

    Placed AFTER the wires (issue #82): put down first, a designation
    stood where the wires were then drawn through it, and a matrix's note
    stood in the lane its column wires came up by. `segs` is the ink
    already drawn that a label must keep off — the wires and connectors.
    Returns (records, the symbol's rect grown by its labels, the texts
    placed, problem)."""
    who = str(spec.get("ref") or "") or str(spec.get("type", ""))
    h = ctx.mm(SYMBOL_TEXT_MM)
    recs, placed = [], []
    for what in ("ref", "value", "note"):
        text = str(spec.get(what) or "")
        if not text:
            continue
        lines = text.split("\n")
        r = symbol_label_spot(ctx, layout, rect, lines, h,
                              above=(what == "ref"), segs=segs)
        if r is None and segs:
            # nowhere clear of the wires: the spot it would have had,
            # and the sheet says so — a label the reader never sees is
            # worse than one a wire runs through
            r = symbol_label_spot(ctx, layout, rect, lines, h,
                                  above=(what == "ref"), over_wires=True)
            if r is not None:
                layout.faults.append(
                    f"the {SYMBOL_LABEL_NAMES[what]} {text!r} of the "
                    f"symbol {who!r} has nowhere beside it clear of the "
                    "wires, and a wire runs through it — give the symbol "
                    "more room round it, or move it")
        if r is None:
            return recs, rect, placed, (
                f"the symbol {who!r} has nowhere clear beside it for its "
                f"{SYMBOL_LABEL_NAMES[what]} "
                f"{text!r} — give it a cell with more room, or a bigger "
                "paper")
        layout.claim(r, f"symbol-{what}-{text}", "anno")
        layout.labels.append((mw.mtext_ink((r[0], r[3]), lines, h,
                                           attach=0), text))
        recs.append(mw.mtext((r[0], r[3]), text, h, attach=0,
                             props=mw.P_ANNO))
        placed.append(text)
        rect = (min(rect[0], r[0]), min(rect[1], r[1]),
                max(rect[2], r[2]), max(rect[3], r[3]))
    return recs, rect, placed, None


def diagram_group(ctx, layout, group, rects, lines=(), units=()):
    """A group frame round several boxes, with its caption: (records, the
    frame's own outline as points, problem).

    The frame is drawn in a linetype of its own (diagram.GROUP_LINETYPE,
    issue #92) and each edge keeps clear of the lines beside it, so it
    cannot be read as one more wire. Only its EDGES are claimed, so the
    boxes it frames and the arrows between them keep the room they have.
    The caption goes above the frame, or below it, or inside its top
    band — and a group whose caption has nowhere to go says so.

    `lines` are the sheet's wires, connectors and earlier frames as point
    lists, `units` the rects of every block and symbol that is NOT this
    group's."""
    mine = [rects[b] for b in group["blocks"] if b in rects]
    if not mine:
        return [], [], None
    (x0, y0, x1, y1), problem = diagram.group_frame(
        mine, ctx.mm, lines, [ink for ink, _t in layout.labels], units,
        layout.inside)
    who = str(group.get("caption") or ", ".join(group["blocks"]))
    if not layout.inside((x0, y0, x1, y1)):
        return [], [], (
            f"the group frame round "
            f"{', '.join(group['blocks'])} reaches off the drawing "
            "area — use a bigger paper or fewer blocks in the group")
    if problem:
        layout.faults.append(
            f"the group frame {who!r}: {problem} — put the units in "
            "another order, frame fewer of them, or use a bigger paper")
    name, desc, pattern = diagram.GROUP_LINETYPE
    lt = ctx.use_linetype(name, desc, [v / mw.LTSCALE_BASE for v in pattern])
    outline = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    recs = [mw.polyline(outline, closed=True,
                        props=mw.line_props(linetype=lt, lineweight=25))]
    outline = outline + outline[:1]
    hair = ctx.mm(0.4)
    for edge in ((x0 - hair, y0 - hair, x1 + hair, y0 + hair),
                 (x0 - hair, y1 - hair, x1 + hair, y1 + hair),
                 (x0 - hair, y0 - hair, x0 + hair, y1 + hair),
                 (x1 - hair, y0 - hair, x1 + hair, y1 + hair)):
        layout.claim(edge, "group-frame", "anno")
    cap = str(group.get("caption") or "")
    if not cap:
        return recs, outline, None
    h = ctx.mm(diagram.CONN_LABEL_MM)
    w = mw.text_w(cap, h)
    gap = ctx.mm(1.6)
    for cy in (y1 + gap + h * 0.7, y0 - gap - h * 0.7, y1 - gap - h * 0.7):
        r = (x0, cy - h * 0.7, x0 + w, cy + h * 0.7)
        if layout.inside(r) and not layout.collides(r):
            layout.claim(r, f"group-caption-{cap}", "anno")
            layout.labels.append((mw.mtext_ink((x0, cy), [cap], h, attach=3),
                                  cap))
            return recs + [mw.mtext((x0, cy), cap, h, attach=3,
                                    props=mw.P_ANNO)], outline, None
    return recs, outline, (f"the group caption {cap!r} has nowhere clear to sit by "
                  "its own frame — shorten it or use a bigger paper")


def diagram_panel(ctx, layout, panel, band):
    """A text panel — a heading and a numbered or bulleted list — in the
    band its region gives it.

    The words wrap to the band and the text steps down to the legibility
    floor before the panel gives up; a panel that still does not fit fails
    the sheet naming itself, because a step nobody can read is a step
    nobody follows."""
    pad = ctx.mm(diagram.PANEL_PAD_MM)
    width = (band[2] - band[0]) - 2 * pad
    lines, height, h = diagram.panel_block(panel, width, ctx.mm)
    who = str(panel.get("heading") or (panel.get("items") or ["panel"])[0])
    if lines is None:
        return [], (f"the text panel {who!r} does not fit the "
                    f"{panel.get('at', 'right')} band "
                    f"({width / ctx.mm(1.0):.0f} mm wide) even at the "
                    f"{diagram.TEXT_FLOOR_MM} mm text floor — shorten the "
                    "items or use a bigger paper")
    if height > (band[3] - band[1]) - 2 * pad:
        return [], (f"the text panel {who!r} is "
                    f"{height / ctx.mm(1.0):.0f} mm tall and its "
                    f"{panel.get('at', 'right')} band holds "
                    f"{((band[3] - band[1]) - 2 * pad) / ctx.mm(1.0):.0f} mm "
                    "— fewer items, another region, or a bigger paper")
    x = band[0] + pad
    y = band[3] - pad
    rect = (x, y - height, x + max(mw.text_w(ln, h) for ln in lines), y)
    if not layout.inside(rect) or layout.collides(rect):
        return [], (f"the text panel {who!r} cannot be placed in the "
                    f"{panel.get('at', 'right')} band without overlapping "
                    "what is already on the sheet")
    layout.claim(rect, f"panel-{who}", "anno")
    layout.labels.append((rect, who))
    return [mw.mtext((x, y), "\n".join(lines), h, attach=0,
                     props=mw.P_ANNO)], None


def diagram_legend(ctx, layout, spec, legend, band):
    """THE LEGEND (issue #71): what each line style on this sheet means.

    A row is a short SAMPLE of the line, drawn in its own style and its
    own weight — which is the only thing on the sheet that shows the
    reader what a style looks like — beside the name it stands for. It
    takes a band like any other panel, steps its text down to the
    legibility floor before it gives up, and fails the sheet rather than
    printing over what is already there."""
    sigs = diagram.signal_types(spec)
    pad = ctx.mm(diagram.PANEL_PAD_MM)
    width = (band[2] - band[0]) - 2 * pad
    heading = legend["heading"]
    names, height, h = diagram.legend_block(
        [s["name"] for s in sigs], heading, width, ctx.mm)
    if names is None:
        return [], (f"the legend does not fit the {legend['at']} band "
                    f"({width / ctx.mm(1.0):.0f} mm wide) even at the "
                    f"{diagram.TEXT_FLOOR_MM} mm text floor — shorter "
                    "signal names, another region, or a bigger paper")
    if height > (band[3] - band[1]) - 2 * pad:
        return [], (f"the legend is {height / ctx.mm(1.0):.0f} mm tall "
                    f"and its {legend['at']} band holds "
                    f"{((band[3] - band[1]) - 2 * pad) / ctx.mm(1.0):.0f} "
                    "mm — fewer signal types, another region, or a "
                    "bigger paper")
    sample = ctx.mm(diagram.LEGEND_SAMPLE_MM)
    gap = ctx.mm(diagram.LEGEND_GAP_MM)
    pitch = h * mw.MTEXT_LINE_SPACING
    x = band[0] + pad
    y = band[3] - pad
    widest = max([mw.text_w(nm, h) for nm in names]
                 + [mw.text_w(heading, h) if heading else 0.0])
    rect = (x, y - height, x + max(sample + gap + widest, widest), y)
    if not layout.inside(rect) or layout.collides(rect):
        return [], (f"the legend cannot be placed in the {legend['at']} "
                    "band without overlapping what is already on the "
                    "sheet")
    layout.claim(rect, "legend", "anno")
    layout.labels.append((rect, "the legend"))
    recs = []
    row = y
    if heading:
        recs.append(mw.mtext((x, row), heading, h, attach=0,
                             props=mw.P_ANNO))
        row -= pitch
    for sig, name in zip(sigs, names):
        mid = row - h / 2.0
        recs.append(mw.line((x, mid), (x + sample, mid),
                            props=diagram_signal_props(
                                ctx, spec, {"signal": sig["id"]})))
        recs.append(mw.mtext((x + sample + gap, row), name, h, attach=0,
                             props=mw.P_ANNO))
        row -= pitch
    return recs, None


def diagram_table(ctx, layout, table, band):
    """A TABLE on a diagram sheet (issue #72): a connector pin-out, a
    state table, a schedule of terminal assignments.

    Each column is as wide as its own content needs, up to the maximum
    it states, past which its cells wrap; the text steps down to the
    legibility floor before the table gives up. A table that still will
    not fit DIES naming itself and the room it needed, in millimetres —
    a table printed over the words beside it is worse than no table.

    Returns (records, cells, problem), the cells being every cell's own
    text box, which the layout check reads the printed text back
    against exactly as it reads the parts table's (issue #48)."""
    pad = ctx.mm(diagram.PANEL_PAD_MM)
    room = ((band[2] - band[0]) - 2 * pad, (band[3] - band[1]) - 2 * pad)
    grid, cols, heights, need, h = diagram.table_block(
        table, room[0], ctx.mm, height=room[1])
    mm = ctx.mm(1.0)
    if grid is None:
        over = (f"{(need[0] - room[0]) / mm:.0f} mm too wide"
                if need[0] > room[0] else
                f"{(need[1] - room[1]) / mm:.0f} mm too tall")
        return [], [], (
            f"the table {table['name']!r} needs {need[0] / mm:.0f} x "
            f"{need[1] / mm:.0f} mm and its {table['at']} band holds "
            f"{room[0] / mm:.0f} x {room[1] / mm:.0f} mm, even at the "
            f"{diagram.TEXT_FLOOR_MM} mm text floor — {over}. Fewer "
            'rows or columns, a "max" on the widest of them, another '
            "region, or a bigger paper")
    pitch = h * mw.MTEXT_LINE_SPACING
    cell_pad = ctx.mm(diagram.TABLE_PAD_MM)
    x0 = band[0] + pad
    top = band[3] - pad
    rect = (x0, top - need[1], x0 + max(sum(cols), mw.text_w(
        table["heading"], h)), top)
    if not layout.inside(rect) or layout.collides(rect):
        return [], [], (f"the table {table['name']!r} cannot be placed in "
                        f"the {table['at']} band without overlapping what "
                        "is already on the sheet")
    layout.claim(rect, f"table-{table['name']}", "anno")
    layout.labels.append((rect, f"the table {table['name']!r}"))
    recs = []
    y = top
    if table["heading"]:
        recs.append(mw.mtext((x0, y), table["heading"], h, attach=0,
                             props=mw.P_ANNO))
        y -= pitch + ctx.mm(diagram.TABLE_HEAD_GAP_MM)
    # the grid: every rule border to border, as a table is ruled
    grid_top, grid_bot = y, y - sum(heights)
    xs = [x0]
    for w in cols:
        xs.append(xs[-1] + w)
    recs += [mw.line((x, grid_top), (x, grid_bot), props=mw.P) for x in xs]
    rules = [grid_top]
    for ht in heights:
        rules.append(rules[-1] - ht)
    recs += [mw.line((xs[0], yy), (xs[-1], yy), props=mw.P) for yy in rules]
    cells = []
    for i, row in enumerate(grid):
        for j, lines in enumerate(row):
            text = "\n".join(lines)
            # centred in its own row: the ink, not the line boxes, since
            # MTEXT's leading hangs below the last line
            ink = (len(lines) - 1) * pitch + h
            at = (xs[j] + cell_pad, rules[i] - (heights[i] - ink) / 2.0)
            if text.strip():
                recs.append(mw.mtext(at, text, h, attach=0,
                                     props=mw.P_ANNO))
            cells.append((table["columns"][j]["name"] or f"column {j + 1}",
                          (xs[j] + cell_pad, rules[i + 1],
                           xs[j + 1] - cell_pad, rules[i]),
                          "table-cell-overflows-column"))
    return recs, cells, None


def build_diagram_sheet(m: dict, spec: dict):
    """One diagram sheet (issue #63): (ctx, replaced fields, layout
    report, meta).

    Order matters and is standard practice: the text panels claim their
    named bands first, the boxes are laid out in what is left, the arrows
    are drawn and claimed as ink, and only then are the labels that need
    free space placed — a connector's own label and a group's caption —
    so each is tested against every line already on the sheet."""
    sheet = dict(spec, scale="1:1", scale_label="NTS")
    ctx = sheet_context(m, sheet, 1, 1)
    ctx.dimstyles = sheet_dimstyles(ctx)
    layout = Layout(ctx)
    replaced = ctx.add_template(titleblock_replacements(m, sheet),
                                positional=rev_row_positional(m, spec, ctx))
    ctx.entities += mw.date_records(ctx, today())
    who = str(spec.get("drg_no") or "diagram")
    meta = {"blocks": 0, "connectors": 0, "panels": 0, "groups": 0,
            "labels": 0, "symbols": 0, "ports": 0, "terminals": 0,
            "wires": 0, "signals": len(diagram.signals_drawn(spec)),
            "legend": False, "tables": 0, "steps": 0, "outcomes": 0}

    panels = list(spec.get("panels") or [])
    # the LEGEND takes a band of its own and stacks with the panels that
    # share its region (issue #71)
    legend = diagram.legend_spec(spec)
    if legend:
        panels.append(legend)
    # a TABLE claims a band of its own too (issue #72), and stacks with
    # whatever shares its region
    panels += diagram.tables(spec)
    bands, free = diagram.panel_regions(panels, ctx.draw_area, ctx.mm)
    table_cells: list = []
    for panel, band in bands:
        if panel.get("_legend"):
            recs, problem = diagram_legend(ctx, layout, spec, panel, band)
            meta["legend"] = True
        elif panel.get("_table"):
            recs, cells, problem = diagram_table(ctx, layout, panel, band)
            table_cells += cells
            meta["tables"] += 1
        else:
            recs, problem = diagram_panel(ctx, layout, panel, band)
            meta["panels"] += 1
        if problem:
            die(f"{who}: {problem}")
        ctx.entities += recs
    # what the layout check reads the printed cell text back against,
    # exactly as it reads the parts table's own (issue #48)
    ctx._table_cells = table_cells

    blocks = list(spec.get("blocks") or [])
    syms = list(spec.get("symbols") or [])
    # the grid keeps room for what is drawn OUTSIDE the outermost boxes
    # (issue #68): the margin every box keeps from the border, and the
    # frame and caption of a group that frames an edge block. A symbol
    # standing in a cell of its own takes one, so the grid reaches it
    # (issue #73).
    # the sheet's own FLOW (issue #74): left to right, as every diagram
    # before it, or top to bottom, which is how a procedure is read
    flow = str(spec.get("flow") or "right")
    geom, problem = diagram.grid_geom(
        blocks, free, ctx.mm,
        reserve=diagram.group_reserve(blocks, spec.get("groups"), ctx.mm,
                                      flow=flow),
        cells=symbol_cells(syms), flow=flow)
    if problem:
        die(f"{who}: {problem}")
    plain = diagram.plain_size(blocks, ctx.mm)
    rects = {b["id"]: diagram.block_rect(
        b, diagram.cell_rect(geom, *geom["places"][b["id"]]), ctx.mm,
        plain=plain)
        for b in blocks}
    terminals = {}
    for b in blocks:
        r = rects[b["id"]]
        if not layout.inside(r):
            die(f"{who}: the box {b['id']!r} lands off the drawing area — "
                "use a bigger paper or fewer blocks")
        ctx.entities += diagram_box(ctx, layout, b, r)
        # its STEP NUMBER, beside its own symbol (issue #74)
        recs, problem = diagram_step_number(ctx, layout, b, r)
        if problem:
            layout.faults.append(problem)
        ctx.entities += recs
        if str(b.get("step") or "").strip():
            meta["steps"] += 1
        # the unit's own connectors, drawn with it: a wire reaches a
        # TERMINAL, which is a point on this outline (issue #70)
        recs, pts = diagram_ports(ctx, layout, b, r)
        ctx.entities += recs
        for name, where in pts.items():
            terminals[f"{b['id']}.{name}"] = where
        meta["blocks"] += 1
        meta["ports"] += len(diagram.ports(b))
        meta["terminals"] += len(pts)

    # GRAPHICAL SYMBOLS (issue #73): drawn with the boxes and before the
    # wires, because a wire may end on a symbol's own connection point.
    targets = dict(rects)
    # which way a wire leaves each of a symbol's connection points
    # (issue #82): a wire that ends on one is lane-planned like a wire
    # between two terminals, instead of turning onto the symbol's own
    # terminal line with every other wire that ends there
    sym_dirs, sym_rects, sym_ink = {}, {}, {}
    for sp in syms:
        recs, rect, ports, _texts, problem = diagram_symbol(
            ctx, layout, sp, geom, rects, labels=False)
        if problem:
            die(f"{who}: {problem}")
        ctx.entities += recs
        ref = str(sp.get("ref") or sp.get("type"))
        targets[ref] = rect
        sym_rects[ref] = rect
        built = sym.build(sp, ctx.mm(sym.M_MM))
        (ox, oy), _p = symbol_origin(ctx, sp, geom, rects)
        box = built["box"]
        sym_ink[ref] = (box[0] + ox, box[1] + oy, box[2] + ox, box[3] + oy)
        for name, pt in ports.items():
            targets[f"{ref}.{name}"] = (pt[0], pt[1], pt[0], pt[1])
            sym_dirs[f"{ref}.{name}"] = tuple(
                built.get("dirs", {}).get(name, (0.0, 0.0)))
        meta["symbols"] = meta.get("symbols", 0) + 1

    conns = list(spec.get("connectors") or [])
    # what shape stands at each end, so a flow line meets the symbol and
    # not the box round it (issue #74)
    shapes = {b["id"]: diagram.shape_of(b) for b in blocks}
    routes = []
    for c in conns:
        recs, pts = diagram_connector_ink(ctx, layout, c, targets, spec,
                                          shapes=shapes)
        ctx.entities += recs
        routes.append((c, pts))
        meta["connectors"] += 1
        # the same rule as a wire's (issue #71): an arrow drawn over a
        # box reads as a connection to that box, whatever it says
        for bid in diagram_crossed(c, pts, rects):
            layout.faults.append(
                f"the connector {c.get('from')} -> {c.get('to')} runs "
                f"across the box {bid!r}, where it reads as a connection "
                'to it — put the boxes in another order, state "route": '
                '"hv" or "vh", or use a bigger paper')

    # PIN TO PIN (issue #70): a wire runs from a named terminal to a
    # named terminal, leaving each one square to its own unit. An end may
    # also name anything a connector may — a block, a symbol, one of a
    # symbol's connection points — so an earth or a screen is reached the
    # same way.
    wire_pts = []
    stub = ctx.mm(diagram.WIRE_STUB_MM)
    runs, nodes, own = [], [], {}
    for i, w in enumerate(spec.get("wires") or []):
        ends = []
        for key in ("from", "to"):
            ref = str(w.get(key) or "")
            if ref in terminals:
                ends.append(terminals[ref])
            else:
                r = targets.get(ref)
                if r is None:
                    die(f"{who}: a wire's {key!r} is {ref!r}, which is no "
                        "terminal, block or symbol of this sheet")
                ends.append((diagram._centre(r),
                             sym_dirs.get(ref, (0.0, 0.0))))
                # the symbol it ends on is not in its way, nor the block
                # it is drawn INTO (an end naming a whole block runs to
                # that block's centre)
                base = ref.split(".")[0]
                if base in sym_rects:
                    own.setdefault(i, []).append(base)
                elif ref in rects:
                    own.setdefault(i, []).append(ref)
        (a, adir), (b, bdir) = ends
        runs.append((a, adir, b, bdir))
        nodes.append({str(w.get("from") or ""), str(w.get("to") or "")})
    # EACH JOGGING WIRE ITS OWN LANE (issue #70): one lane for a whole
    # bundle draws their legs on top of each other, and two wires drawn
    # over each other cannot be followed at all
    lanes = diagram.lane_plan(runs, stub, gap=ctx.mm(diagram.WIRE_GAP_MM),
                              min_stub=ctx.mm(diagram.WIRE_MIN_STUB_MM))
    # and NOTHING IN ITS WAY (issue #82): a planned route across a unit,
    # through a word or along another wire takes another lane
    obstacles = list(rects.values()) + list(sym_ink.values())
    order = list(rects) + list(sym_ink)
    own_idx = {i: [order.index(k) for k in ks] for i, ks in own.items()}
    words = [ink for ink, _t in layout.labels]
    fixed = [(pts, {str(c.get("from") or ""), str(c.get("to") or "")})
             for c, pts in routes]
    area = ctx.draw_area
    routed, stuck = diagram.route_wires(
        runs, stub, lanes, nodes, obstacles, words, fixed, ctx.mm,
        origin=(area[0], area[1]), own=own_idx)
    for i, w in enumerate(spec.get("wires") or []):
        if i in stuck:
            layout.faults.append(
                f"wire {w.get('from')} -> {w.get('to')} has no route clear "
                "of the units, the words and the other wires — it is drawn "
                "the least bad way; put the units or the symbol in another "
                "order, or use a bigger paper")
    for i, w in enumerate(spec.get("wires") or []):
        pts = routed[i]
        ctx.entities += diagram_wire_ink(ctx, layout, w, pts, spec)
        wire_pts.append(pts)
        routes.append((w, pts))
        meta["wires"] += 1
        # a wire ACROSS a unit reads as a connection to it, and names a
        # signal that unit has not got
        for bid in diagram_crossed(w, pts, rects):
            layout.faults.append(
                f"wire {w.get('from')} -> {w.get('to')} runs across the "
                f"unit {bid!r}, where it reads as a connection to it — "
                "put the units in another order, or on a bigger paper")
    if wire_pts:
        ctx.entities += diagram_junctions(ctx, wire_pts)
    # a symbol's designation, value and note go down NOW, clear of every
    # line on the sheet (issue #82)
    drawn_segs = [seg for _c, pts in routes for seg in zip(pts, pts[1:])]
    for sp in syms:
        ref = str(sp.get("ref") or sp.get("type"))
        recs, _rect, _done, problem = diagram_symbol_labels(
            ctx, layout, sp, sym_rects[ref], drawn_segs)
        if problem:
            die(f"{who}: {problem}")
        ctx.entities += recs
    # what the layout check reads every line and every unit against
    # (issue #82): a .musa does not say which line is a wire or which
    # rect is a unit, and the engine knows
    ctx._wires = [(f"{c.get('from')} -> {c.get('to')}", list(pts),
                   (str(c.get("from") or ""), str(c.get("to") or "")))
                  for c, pts in routes]
    ctx._units = ([(bid, r, "block") for bid, r in rects.items()]
                  + [(ref, r, "symbol") for ref, r in sym_ink.items()])
    frames = []
    for group in spec.get("groups") or []:
        inside = set(group.get("blocks") or [])
        recs, outline, problem = diagram_group(
            ctx, layout, group, rects,
            lines=[pts for _c, pts in routes] + frames,
            units=[r for bid, r in rects.items() if bid not in inside]
            + list(sym_ink.values()))
        if problem:
            die(f"{who}: {problem}")
        ctx.entities += recs
        meta["groups"] += 1
        if outline:
            frames.append(outline)
            # a frame is a LINE of this sheet (issue #92): one edge along
            # a wire reads as another wire, and the check has to see it.
            # It ends on nothing, so nothing excuses it.
            ctx._wires.append((
                "the group frame "
                f"{str(group.get('caption') or ', '.join(sorted(inside)))!r}",
                outline, ()))
    for c, pts in routes:
        recs, problem = diagram_connector_label(ctx, layout, c, pts)
        if problem:
            die(f"{who}: {problem}")
        ctx.entities += recs
        meta["labels"] += len(recs)
        # the OUTCOME at the branch (issue #74) goes down after the
        # connector's own label, so the two cannot be placed on top of
        # each other
        recs, problem = diagram_outcome_label(ctx, layout, c, pts)
        if problem:
            die(f"{who}: {problem}")
        ctx.entities += recs
        meta["outcomes"] += len(recs)

    notes = spec.get("fab_notes") or []
    if notes:
        ctx.entities += place_notes(ctx, layout, notes, 0.0)
    ctx._own_labels = list(layout.labels)
    ctx.furniture = list(getattr(ctx, "furniture", []))
    # what the layout check measures this sheet's own ink against: a
    # diagram's boxes are laid out in the drawing area, so ink at its
    # edge merges with the sheet's own border (issue #68). A .musa does
    # not say where that edge is; the engine does.
    ctx._ink_area = ctx.draw_area
    return ctx, replaced, layout.report(), meta


# --------------------------------------------------- render sheets (#83)

RENDER_DIR = SCRATCH_DIR / "render"


def render_notes_h(ctx, spec) -> float:
    """The room the notes ask for at the bottom of a render sheet: its
    lines at the notes' own height and wrap, so the pictures leave it."""
    notes = spec.get("fab_notes") or []
    if not notes:
        return 0.0
    h = ctx.mm(NOTES_HEIGHTS[0])
    limit = max(16, int((ctx.draw_area[2] - ctx.draw_area[0])
                        / (0.62 * h)) - 6)
    lines = 1 + sum(len(_wrap(re.sub(r"^\d+\.\s*", "", str(t)), limit))
                    for t in notes)
    return lines * 1.55 * h + ctx.mm(6.0)


def render_layout(ctx, spec: dict, place: str):
    """(geometry, problem) of a render sheet with its pictures in `place`
    (render.BOXES, issue #90): the BAND above the title block, with the
    notes' room kept free under them, or the COLUMN beside the title
    block, from the bottom border to the top one — where a widened title
    block leaves one — with the notes going beside it, over the title
    block."""
    if place != "column":
        return render.layout(spec, ctx.draw_area, ctx.mm,
                             render_notes_h(ctx, spec))
    if not ctx.blocks:
        return None, ("this paper's title block runs border to border, so "
                      "there is no column beside it — leave \"box\" out, or "
                      "use a wider paper")
    x0, y0, _x1, y1 = ctx.sheet_area
    right = min(b[0] for _n, b in ctx.blocks) - ctx.mm(render.BAND_PAD_MM)
    for key, mm in (("title", render.TITLE_MM),
                    ("marking", render.MARKING_MM)):
        words = str(spec.get(key) or "").strip()
        if words and mw.text_w(words, ctx.mm(mm)) + ctx.mm(
                2 * render.BAND_PAD_MM) > right - x0:
            return None, (f"the {key} {words!r} is wider than the column "
                          "beside the title block — shorten it, or leave "
                          "\"box\" out")
    return render.layout(spec, (x0, y0, right, y1), ctx.mm)


def render_geometry(m: dict, spec: dict, place: str = None) -> dict:
    """Where a render sheet's pictures go (issue #83): the boxes, the
    title's anchor and the sheet units' millimetre — so src/shaded.py
    renders each picture at exactly the shape the sheet will stamp it in,
    and /draw lays the sheet out round the same boxes. `place` is one of
    render.BOXES; left out, the sheet's own `box`, or the band."""
    sheet = dict(spec, scale="1:1", scale_label="NTS")
    ctx = sheet_context(m, sheet, 1, 1)
    geom, problem = render_layout(ctx, spec,
                                  place or spec.get("box") or "band")
    if problem:
        die(f"{spec.get('drg_no')}: {problem}")
    geom["mm"] = ctx.mm
    return geom


def render_places(m: dict, spec: dict) -> dict:
    """{place: geometry} of every place this sheet has room for its
    pictures in (issue #90) — what src/shaded.py chooses between. A sheet
    that states its `box` has that one."""
    if spec.get("box"):
        return {spec["box"]: render_geometry(m, spec)}
    ctx = sheet_context(m, dict(spec, scale="1:1", scale_label="NTS"), 1, 1)
    out, why = {}, None
    for place in render.BOXES:
        geom, problem = render_layout(ctx, spec, place)
        if problem:
            why = why or problem
            continue
        geom["mm"] = ctx.mm
        out[place] = geom
    if not out:
        die(f"{spec.get('drg_no')}: {why}")
    return out


def render_place(spec: dict, render_dir: Path) -> str:
    """Where the pictures of this sheet were rendered FOR: what the sheet
    states, else what src/shaded.py chose and wrote beside the first
    picture, else the band every render sheet used before issue #90."""
    if spec.get("box"):
        return spec["box"]
    cam = Path(render_dir) / f"{render.stem(spec, 0)}.camera.json"
    if cam.exists():
        return read_json(cam).get("box") or "band"
    return "band"


def build_render_sheet(m: dict, spec: dict, render_dir: Path = None):
    """One RENDER sheet (issue #83): (ctx, replaced fields, layout report,
    meta).

    Its pictures are made BEFORE the sheet (src/shaded.py), at exactly
    the shape of their boxes, and stamped into them by /export; the sheet
    itself carries the title block (SCALE: NTS), an optional title, a
    thin frame round each picture with its caption under it, and the
    notes — all of it placed and checked like any other sheet's text."""
    render_dir = Path(render_dir or RENDER_DIR)
    sheet = dict(spec, scale="1:1", scale_label="NTS")
    ctx = sheet_context(m, sheet, 1, 1)
    ctx.dimstyles = sheet_dimstyles(ctx)
    layout = Layout(ctx)
    replaced = ctx.add_template(titleblock_replacements(m, sheet),
                                positional=rev_row_positional(m, spec, ctx))
    ctx.entities += mw.date_records(ctx, today())
    who = str(spec.get("drg_no") or "render")
    place = render_place(spec, render_dir)
    geom, problem = render_layout(ctx, spec, place)
    if problem:
        die(f"{who}: {problem}")
    meta = {"scenes": 0, "captions": 0, "title": False, "box": place}
    title = str(spec.get("title") or "").strip()
    if title:
        h = ctx.mm(render.TITLE_MM)
        at = geom["title_at"]
        ctx.entities.append(mw.mtext(at, title, h, attach=1,
                                     props=mw.P_ANNO))
        ink = mw.mtext_ink(at, [title], h, attach=1)
        layout.claim(ink, "render-title", "anno")
        layout.labels.append((ink, title))
        meta["title"] = True
    marking = str(spec.get("marking") or "").strip()
    if marking:
        # A SHEET-WIDE MARKING (issue #86), boxed at the very top, where
        # nobody reads the sheet without reading it first
        h = ctx.mm(render.MARKING_MM)
        at = geom["marking_at"]
        ctx.entities.append(mw.mtext(at, marking, h, attach=1,
                                     props=mw.P_ANNO))
        ink = mw.mtext_ink(at, [marking], h, attach=1)
        g = ctx.mm(1.5)
        frame = (ink[0] - g, ink[1] - g, ink[2] + g, ink[3] + g)
        ctx.entities.append(mw.polyline(
            [(frame[0], frame[1]), (frame[2], frame[1]),
             (frame[2], frame[3]), (frame[0], frame[3])], closed=True,
            props=mw.P_ANNO))
        layout.claim(frame, "render-marking", "anno")
        layout.labels.append((ink, marking))
        meta["marking"] = True
    stamps, boxes = [], []
    extra_faults, arrow_lines = [], []
    for k, (sc, (box, cap_at)) in enumerate(zip(spec["scenes"],
                                                geom["boxes"])):
        key = render.stem(spec, k)
        png = render_dir / f"{key}.png"
        size = png_size(png) if png.exists() else None
        if size is None:
            die(f"{who}: the picture of scene {k + 1} is not rendered — "
                f"run python3 src/shaded.py first ({png})")
        want = render.pixels(box, ctx.mm)
        if tuple(size) != tuple(want):
            die(f"{who}: the picture of scene {k + 1} was rendered "
                f"{size[0]} x {size[1]} px for a box that now asks for "
                f"{want[0]} x {want[1]} — the sheet changed since; run "
                "python3 src/shaded.py again")
        frame = mw.polyline(
            [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]),
             (box[0], box[3])], closed=True, props=mw.P)
        ctx.entities.append(frame)
        # the frame is the sheet's own furniture, not a view's outline
        ctx.furniture = list(getattr(ctx, "furniture", [])) + [frame]
        # the picture is an UNDERLAY (issue #86): painted under the ink,
        # so the labels, leaders and arrows drawn over it stay in sight
        stamps.append({"png": str(png),
                       "rect": [box[0], box[1], box[2] - box[0],
                                box[3] - box[1]]})
        boxes.append(box)
        meta["scenes"] += 1
        if sc.get("labels") or sc.get("arrows"):
            cam = render_dir / f"{key}.camera.json"
            if not cam.exists() or ("arrows" not in read_json(cam)
                                    and sc.get("arrows")):
                die(f"{who}: scene {k + 1} has labels or arrows and no "
                    "camera for them — run python3 src/shaded.py again")
            camj = read_json(cam)
            # the MOTION ARROWS first (issue #84): a label then keeps off
            # them as it keeps off another label's leader
            recs, faults, lines = render_arrows(ctx, layout, sc, camj, box,
                                                k)
            ctx.entities += recs
            extra_faults += faults
            arrow_lines += lines
            meta["arrows"] = meta.get("arrows", 0) + len(lines)
            if sc.get("labels"):
                recs, faults = render_labels(ctx, layout, sc, camj, box)
                ctx.entities += recs
                extra_faults += faults
                meta["labels"] = meta.get("labels", 0) + len(sc["labels"])
        # what is not a label's may not stand on the picture: the frame
        # is claimed only once the labels are down
        layout.claim(box, f"render-scene-{k + 1}", "reserved")
        cap = str(sc.get("caption") or "").strip()
        if cap:
            h = ctx.mm(render.CAPTION_MM)
            ctx.entities.append(mw.mtext(cap_at, cap, h, attach=1,
                                         props=mw.P_ANNO))
            ink = mw.mtext_ink(cap_at, [cap], h, attach=1)
            layout.claim(ink, f"render-caption-{k + 1}", "anno")
            layout.labels.append((ink, cap))
            meta["captions"] += 1
    notes = spec.get("fab_notes") or []
    if notes:
        ctx.entities += place_notes(ctx, layout, notes, 0.0)
    ctx._stamps = stamps
    ctx._boxes = []          # an underlay hides nothing drawn over it
    ctx._render_boxes = boxes
    ctx._extra_faults = extra_faults
    # the arrows are read back by the layout check as LINES, as a
    # diagram's wires are: one along another, or through a word, is a
    # fault (issue #84)
    if arrow_lines:
        ctx._wires = arrow_lines
        ctx._units = []
    ctx._stamp_rect = None
    ctx._own_labels = list(layout.labels)
    return ctx, replaced, layout.report(), meta


LABEL_RINGS_MM = (10.0, 16.0, 24.0, 34.0, 48.0)
LABEL_ANGLES = (45, 135, -45, -135, 20, 160, -20, -160, 70, 110, -70,
                -110, 0, 180, 90, -90)
# further spots, tried only where none of those will do (issue #91)
LABEL_MORE_RINGS_MM = LABEL_RINGS_MM + (64.0, 82.0)
LABEL_MORE_ANGLES = tuple(range(-175, 181, 10))
LABEL_PASSES = 4


def render_labels(ctx, layout, sc, cam, box):
    """A scene's LABELS (issue #86): each a leader from the part or point
    it names — projected through the picture's own camera — to its words,
    which stand on the picture's empty background close by.

    The words may not cover any part (the render's own map of where the
    background is), nor another label, and the leader may not cross
    another label's leader or words, nor its own words. A label with no
    such spot is drawn where it covers least and NAMED; a label whose
    anchor the reader cannot see — a point behind another part, a part
    another part hides — is a fault on the finished sheet, since a leader
    to an invisible thing points at whatever is in front of it.

    A SPOT THE FINISHED SHEET WOULD BE REFUSED FOR IS NOT A SPOT (issue
    #91). The ladder had tests of its own, which were not the check's: it
    stood two labels 3.18 mm apart on one line where the check asks for
    3.72, stacked two 0.88 mm apart where it asks for 1.20, and put a
    label's words across a leader drawn before it. So what passes the
    ladder is now put to layout_check itself, with everything already on
    the picture, and a spot it finds anything wrong with is passed over.
    The labels are placed one after another, so one left with no spot
    goes FIRST on the next pass and the pass that leaves the fewest
    without one is kept. A label no pass can place is reported unplaced,
    and not drawn somewhere the check then fails.

    Returns (records, layout faults for the finished sheet)."""
    W, H = box[2] - box[0], box[3] - box[1]
    h = ctx.mm(render.LABEL_MM)
    arrow = ctx.mm(2.5)
    grid = cam.get("grid") or {}
    cell = float(grid.get("cell", 8))
    rows = grid.get("rows") or []
    pw, ph = cam["size"]
    recs, faults = [], []
    before = getattr(layout, "_render_leaders", [])
    layout._render_leaders = before
    arrows = getattr(layout, "_render_arrows", [])

    def on_parts(r):
        """Whether a sheet rect covers any part of the picture."""
        c0 = int(((r[0] - box[0]) / W) * pw // cell)
        c1 = int(((r[2] - box[0]) / W) * pw // cell)
        r0 = int(((box[3] - r[3]) / H) * ph // cell)
        r1 = int(((box[3] - r[1]) / H) * ph // cell)
        for rr in range(max(r0, 0), min(r1, len(rows) - 1) + 1):
            row = rows[rr]
            if "1" in row[max(c0, 0):min(c1, len(row) - 1) + 1]:
                return True
        return False

    pad = ctx.mm(1.0)
    inner = (box[0] + pad, box[1] + pad, box[2] - pad, box[3] - pad)
    # what is on the sheet already and is not the title block's: the
    # title, the marking, the other scenes' labels
    own = set(getattr(ctx, "furniture", ()))
    down = [e for e in ctx.entities if e not in own]
    head = ["MUSACAD 14", "UNITS mm", "CURRENT 0", "LTSCALE 1",
            "LAYER 255 255 255 0 25 1 0 0 0"] \
        + list(ctx.dimstyles or [mw.dimstyle(ctx.mm(3.0), ctx.mm(2.5))])
    lines = [(f"arrow {i}", [p, q], (f"{i}-a", f"{i}-b"))
             for i, (p, q) in enumerate(arrows)]

    def refused(drawn) -> int:
        """How many faults layout_check finds with these records down."""
        text = "\n".join(head + down + drawn + ["END"]) + "\n"
        return len(layout_check.faults(layout_check.check_sheet(
            text, ctx.sheet_area, ctx.num / ctx.den, wires=lines,
            units=[])))

    items = []
    for lb, a in zip(sc["labels"], cam.get("labels") or []):
        text = lb["text"]
        items.append((text, (box[0] + a["u"] * W, box[1] + a["v"] * H)))
        if not a.get("visible"):
            faults.append({
                "kind": "label-anchor-hidden", "severity": "fail",
                "what": f"the label {text!r} points at something the "
                        f"reader cannot see — {a.get('why') or 'hidden'}; "
                        "anchor it on what is in sight, or turn the "
                        "camera"})

    def spot(text, tip, placed, drawn, base):
        """(knee, ink, covers a part) of the first spot for this label
        that the ladder and the check both take, or None."""
        tried = set()
        for relax in (False, True):
            for rings, angles in ((LABEL_RINGS_MM, LABEL_ANGLES),
                                  (LABEL_MORE_RINGS_MM, LABEL_MORE_ANGLES)):
                for ring in rings:
                    for ang in angles:
                        t = math.radians(ang)
                        knee = (tip[0] + ctx.mm(ring) * math.cos(t),
                                tip[1] + ctx.mm(ring) * math.sin(t))
                        ink = mw.leader_text_ink(knee, text, h, arrow)
                        if not (inner[0] <= ink[0] and ink[2] <= inner[2]
                                and inner[1] <= ink[1]
                                and ink[3] <= inner[3]):
                            continue
                        if (ring, ang) in tried or layout.collides(ink):
                            continue
                        if not relax and on_parts(ink):
                            continue
                        seg = [(tip, knee)]
                        core = (ink[0] + ctx.mm(0.3), ink[1] + ctx.mm(0.3),
                                ink[2] - ctx.mm(0.3), ink[3] - ctx.mm(0.3))
                        if diagram.segs_hit_rect(seg, core):
                            continue       # through its own words
                        if any(segs_cross(tip, knee, p, q)
                               for p, q, _r in placed):
                            continue
                        # and the motion arrows (issue #84): a leader
                        # across one, or words on one, read as belonging
                        # to it
                        if any(segs_cross(tip, knee, p, q)
                               for p, q in arrows):
                            continue
                        if diagram.segs_hit_rect(arrows, ink, ctx.mm(1.0)):
                            continue
                        if any(diagram.segs_hit_rect(seg, r, ctx.mm(1.2))
                               for _p, _q, r in placed):
                            continue
                        # its words on a leader already down (issue #91)
                        if diagram.segs_hit_rect(
                                [(p, q) for p, q, _r in placed], ink,
                                ctx.mm(1.2)):
                            continue
                        rec = mw.leader(tip, knee, text, h,
                                        props=mw.P_ANNO)
                        if refused(drawn + [rec]) > base:
                            tried.add((ring, ang))
                            continue
                        return knee, ink, relax
        return None

    order, best = list(range(len(items))), None
    for _k in range(LABEL_PASSES):
        placed, drawn, got, lost = list(before), [], {}, []
        base = refused(drawn)
        for i in order:
            text, tip = items[i]
            found = spot(text, tip, placed, drawn, base)
            if found is None:
                lost.append(i)
                continue
            got[i] = found
            placed.append((tip, found[0], found[1]))
            drawn.append(mw.leader(tip, found[0], text, h,
                                   props=mw.P_ANNO))
        poor = [i for i in got if got[i][2]]
        key = (len(lost), len(poor))
        if best is None or key < best[0]:
            best = (key, got, lost)
        if key == (0, 0):
            break
        again = lost + poor
        order = again + [i for i in order if i not in again]
    _key, got, lost = best

    for i, (text, tip) in enumerate(items):
        if i in lost:
            faults.append({
                "kind": "label-unplaced", "severity": "fail",
                "what": f"the label {text!r} has nowhere on its picture to "
                        "stand that reads clear of the other labels — a "
                        "shorter label, fewer labels, a bigger paper or a "
                        "camera that leaves more background"})
            continue
        knee, ink, relaxed = got[i]
        if relaxed:
            layout.faults.append(
                f"the label {text!r} has no clear background beside what "
                "it names and covers part of the picture — a shorter "
                "label, or a camera that leaves more room round it")
        recs.append(mw.leader(tip, knee, text, h, props=mw.P_ANNO))
        layout.claim(ink, f"render-label-{text}", "anno")
        layout.labels.append((ink, text))
        layout.keep_off.append((tip, knee, f"the leader of {text!r}"))
        before.append((tip, knee, ink))
    return recs, faults


ARROW_HEAD_MM = 3.5           # a motion arrow's head on a render (#84)
ARROW_WEIGHT_MM = 0.5


def render_arrows(ctx, layout, sc, cam, box, k=0):
    """A scene's MOTION ARROWS (issue #84), drawn over the picture with
    the picture's own camera: each from where its part stands in the
    exploded view, the way and as far as it moves to go home, a filled
    head at the home end. Claimed as ink, so a label keeps off them.

    Returns (records, faults for the finished sheet, the arrows as lines
    for the layout check)."""
    W, H = box[2] - box[0], box[3] - box[1]
    recs, faults, lines = [], [], []
    size = ctx.mm(ARROW_HEAD_MM)
    props = mw.line_props(lineweight=ARROW_WEIGHT_MM * 100.0)
    arrows = getattr(layout, "_render_arrows", [])
    layout._render_arrows = arrows
    for j, a in enumerate(cam.get("arrows") or []):
        p0 = (box[0] + a["u0"] * W, box[1] + a["v0"] * H)
        p1 = (box[0] + a["u1"] * W, box[1] + a["v1"] * H)
        name = f"arrow {j + 1} of scene {k + 1}"
        if not a.get("visible", True):
            faults.append({
                "kind": "arrow-anchor-hidden", "severity": "fail",
                "what": f"the {name} starts on a part the reader cannot "
                        f"see — {a.get('why') or 'hidden'}"})
        if math.dist(p0, p1) < size * 1.5:
            faults.append({
                "kind": "arrow-too-short", "severity": "fail",
                "what": f"the {name} is {math.dist(p0, p1):.1f} mm long on "
                        "the sheet, too short to read as a motion — explode "
                        "the part further or turn the camera"})
            continue
        recs.append(mw.line(p0, p1, props))
        recs.append(arrowhead(p1, (p1[0] - p0[0], p1[1] - p0[1]), size))
        layout.keep_off.append((p0, p1, f"the {name}"))
        arrows.append((p0, p1))
        lines.append((name, [p0, p1], (f"{name}-a", f"{name}-b")))
    return recs, faults, lines


def segs_cross(a, b, c, d) -> bool:
    """Whether two segments of any slope cross (touching ends do not)."""
    def orient(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)
    o1, o2 = orient(a, b, c), orient(a, b, d)
    o3, o4 = orient(c, d, a), orient(c, d, b)
    return o1 * o2 < 0 and o3 * o4 < 0


def layout_check_found(ctx, text: str) -> list:
    """Everything layout_check finds on a sheet, with all the engine can
    tell it about that sheet."""
    box = getattr(ctx, "_pictorial_box", None)
    found = layout_check.check_sheet(
        text, ctx.sheet_area, ctx.num / ctx.den,
        table_band=getattr(ctx, "_table_band", None),
        boxes=list(getattr(ctx, "_boxes", None) or ([box] if box else ())),
        blocks=getattr(ctx, "blocks", ()),
        furniture=getattr(ctx, "furniture", ()),
        cells=getattr(ctx, "_table_cells", ()),
        details=getattr(ctx, "_detail_circles", ()),
        labels=getattr(ctx, "_own_labels", ()),
        ink_area=getattr(ctx, "_ink_area", None),
        fields=getattr(ctx, "field_cells", ()),
        wires=getattr(ctx, "_wires", None),
        units=getattr(ctx, "_units", ()),
        targets=getattr(ctx, "_targets", ()),
        frames=getattr(ctx, "_hung_frames", ()))
    # what the ENGINE knows about the sheet and the file cannot say: a
    # render label whose anchor the reader cannot see (issue #86)
    found = list(found) + list(getattr(ctx, "_extra_faults", []) or [])
    return found


def sheet_layout_check(ctx, path: Path, waivers=None):
    """Read a finished sheet back and report what it LOOKS like (issue
    #22). Returns (live faults, waived, warnings)."""
    found = layout_check_found(ctx, path.read_text())
    live, waived_ = verify.waived(layout_check.faults(found), waivers)
    return live, waived_, layout_check.warnings(found)


def main() -> None:
    global PROJECTION_TIMEOUT_S, PROJECTION_CACHE
    man_path = MANIFESTS_DIR / "manifest.json"
    if "--manifest" in sys.argv:
        man_path = Path(sys.argv[sys.argv.index("--manifest") + 1])
    if "--projection-timeout" in sys.argv:
        # the limit on one view's projection, in seconds (issue #104)
        try:
            PROJECTION_TIMEOUT_S = float(
                sys.argv[sys.argv.index("--projection-timeout") + 1])
        except (IndexError, ValueError):
            die("--projection-timeout takes a number of seconds")
        if PROJECTION_TIMEOUT_S <= 0:
            die("--projection-timeout takes a number of seconds above 0")
    if "--fresh" in sys.argv:
        # project every view again, whatever the last run left
        PROJECTION_CACHE = False
    if not man_path.exists():
        die(f"no {man_path} — run /finalise first")
    m = read_json(man_path)
    if not m.get("locked"):
        die("manifest is not locked — /finalise must lock it")
    if m.get("template"):
        # per-project title block: same sheet geometry, different company
        mw.use_template(mw.resolve_template(m["template"]))
        print(f"template: {m['template']}")
    # A SHEET WITH NO MODEL BEHIND IT (issue #63): a diagram sheet explains
    # a system rather than a part, so a manifest that states nothing but
    # diagrams has no analysis to read and nothing to project. One that
    # states parts or an assembly is read exactly as before.
    m.setdefault("parts", [])
    diagrams = diagram.sheets(m)
    renders = render.sheets(m)
    # an assembly sheet switched off draws nothing, so it asks for no
    # model either: a manifest of diagrams that carries one is still a
    # manifest of diagrams
    asm_on = (m.get("assembly_sheet") or {}).get("enabled", True) \
        if m.get("assembly_sheet") else False
    has_model = bool(m["parts"] or asm_on or m.get("sub_assembly_sheets"))
    if not (has_model or diagrams or renders):
        die("the manifest draws nothing: no parts, no assembly sheet, no "
            "diagram sheets and no render sheets")
    analysis = {"assembly": {}, "parts": []}
    if has_model:
        # the analysis this manifest was made from: a drawing set has one
        # per assembly, and reports/analysis.json is only the latest (#45)
        analysis_path = analysis_for(m)
        if not analysis_path.exists():
            die(f"no {analysis_path} — the manifest names an analysis this "
                "project does not have; /analyse that assembly again")
        m["_analysis_path"] = str(analysis_path)
        analysis = read_json(analysis_path)

    # WHAT A LOCATION DIM MUST STATE (issue #58): the lock asks for it, but
    # /draw may be pointed at any manifest file, and a dim without a `side`
    # used to reach order_location_dims and die there with KeyError after
    # every projection had been computed. Refuse before any work is done,
    # with the words the lock would have used.
    import manifest as _manifest
    bad = [pr for part in m["parts"]
           for pr in _manifest.location_dim_problems(
               part, str(part.get("file")))]
    if bad:
        die("cannot draw:\n  - " + "\n  - ".join(bad))

    proj = run_projections(m, analysis) if has_model else {}
    OUTPUT_MUSA_DIR.mkdir(parents=True, exist_ok=True)

    # how many assembly DRAWINGS this manifest carries: the general
    # arrangement and one per sub-assembly sheet (issue #46)
    n_asm = sum(1 for asm, _t, _f in assembly_sheets(m)
                if asm and asm.get("enabled", True))
    drawn = sheet_parts(m)
    total = len(drawn) + n_asm
    sheets = []
    problems = []
    stamp_rects = {}
    for part in m["parts"]:
        if not part.get("sheet", True):
            print(f"bought-out: {part['description']} "
                  f"({part['drg_no']}) — parts-table row only, no sheet")
    bboxes = {p["file"]: p["bodies"][0]["bbox_size"]
              for p in analysis.get("parts", []) if p.get("bodies")}
    tpl_texts = [r.content.replace("\\n", "\n")
                 for r in mw.parse_template() if r.kind == "MTEXT"]
    value_findings = []
    layout_findings: list = []
    layout_warnings: list = []
    # what the ENGINE knows it placed badly and the finished sheet cannot
    # say for itself: a balloon whose part this view draws no ink of, a
    # leader with no clean knee left (issues #30, #32)
    engine_faults: list = []
    expanded = [(pv, sfx) for part in drawn for pv, sfx in part_sheets(part)]
    total = len(expanded) + n_asm + len(diagrams)
    for idx, (part, sfx) in enumerate(expanded, start=1):
        ctx, replaced, lay = build_part_sheet(m, part, proj)
        stamp_rects[part["drg_no"] + sfx] = ctx._stamp_rect
        out = OUTPUT_MUSA_DIR / f"{part['drg_no']}{sfx}.musa"
        out.write_text(ctx.render())
        # the value check (issue #14): what the manifest states must be
        # what the sheet prints. /export refuses to run on a difference
        # that is not waived.
        # Without the harness there are no DIM labels to read, and the value
        # check then passes on the text alone while reporting nothing about a
        # single dimension -- a hollow pass that reads exactly like a real one.
        # It is reported instead, and /export refuses it; /export needs the
        # harness to plot anyway, so requiring it here costs nothing.
        values = verify.check_sheet(
            m, part, out.read_text(),
            dump_dims(out) if MUSA_PLOT.exists() else [],
            bboxes.get(part["file"]), tpl_texts)
        if not MUSA_PLOT.exists():
            values = list(values) + [{
                "kind": "unchecked",
                "what": f"no dimension was checked: the plot harness is "
                        f"missing at {MUSA_PLOT}, so this sheet's DIM labels "
                        f"were never read (build it: tools/build.sh)",
                "found": "", "waivable": False}]
        # a split drawing's two sheets share a DRAWING NUMBER, so a finding
        # reported by that alone does not say which sheet it is on, and two
        # sheets' worth of faults read as one sheet's
        shown = part["drg_no"] + (f" SH{part['sheet_of'][0]}"
                                  if part.get("sheet_of") else "")
        live, done = verify.waived(values, part.get("value_waivers"))
        value_findings += [f"{shown}: {ln}" for ln in verify.report(live)]
        # the layout check (issue #22): what the sheet LOOKS like, read
        # back off the finished sheet the way the value check reads what
        # it says
        lay_live, lay_waived, lay_warn = sheet_layout_check(
            ctx, out, part.get("layout_waivers") or m.get("layout_waivers"))
        layout_findings += [f"{shown}: {ln}"
                            for ln in layout_check.report(lay_live)]
        layout_warnings += [f"{shown}: {ln}"
                            for ln in layout_check.report(lay_warn)]
        sheets.append({"values": live, "values_waived": done,
                       "layout_faults": lay_live,
                       "layout_waived": lay_waived,
                       "layout_warnings": lay_warn,
                       "template_problems": list(
                           getattr(ctx, "field_overflow", [])),
                       "file": str(out), "drg_no": part["drg_no"],
                       "description": part["description"],
                       "scale": part["scale"], "window": ctx.window,
                       "paper": ctx.paper, "orientation": ctx.orientation,
                       "kind": "part", "section": part["section"]["enabled"],
                       **({"sheet_of": part["sheet_of"]}
                          if part.get("sheet_of") else {}),
                       "projection": part["section"].get("projection",
                                                         "below"),
                       "replaced_fields": replaced, "layout": lay,
                       **stamp_entry(ctx._stamp_stem,
                                     stamp_rects[part["drg_no"] + sfx]),
                       "logo": ctx.logo_stamp()})
        if lay["unresolved"]:
            problems.append(f"{shown}: {lay['unresolved']}")
        engine_faults += [f"{shown}: {f}"
                          for f in lay.get("faults") or []]
        print(f"sheet {idx}/{total}: {out.name}  scale {part['scale']}  "
              + (f"{ctx.paper} {ctx.orientation}  "
                 if (ctx.paper, ctx.orientation) != mw.DEFAULT_PAPER else "")
              + f"(nudges={lay['nudges']}, unresolved="
                f"{len(lay['unresolved'])})")
    # every assembly sheet of the SET: the general arrangement, then one
    # per sub_assembly_sheets entry (issue #46). Each is a drawing of its
    # own — its own number, scale, paper, table, balloons and checks.
    for asm, tag, _file in assembly_sheets(m):
        if not (asm and asm.get("enabled", True)):
            continue
        built = build_assembly_sheet(m, proj, asm, tag)
        for k, (ctx, replaced, lay, meta) in enumerate(built, start=1):
            suffix = "" if k == 1 else f"_{k}"
            drg = asm["drg_no"]
            stamp_rects[drg + suffix] = ctx._stamp_rect
            asm_out = OUTPUT_MUSA_DIR / f"{drg}{suffix}.musa"
            asm_out.write_text(ctx.render())
            lay_live, lay_waived, lay_warn = sheet_layout_check(
                ctx, asm_out,
                asm.get("layout_waivers") or m.get("layout_waivers"))
            layout_findings += [f"{drg}{suffix}: {ln}"
                                for ln in layout_check.report(lay_live)]
            layout_warnings += [f"{drg}{suffix}: {ln}"
                                for ln in layout_check.report(lay_warn)]
            entry = {"file": str(asm_out), "drg_no": drg,
                     "layout_faults": lay_live,
                     "layout_waived": lay_waived,
                     "layout_warnings": lay_warn,
                     "template_problems": list(
                         getattr(ctx, "field_overflow", [])),
                     "description": asm["description"],
                     "scale": asm["scale"], "window": ctx.window,
                     "paper": ctx.paper, "orientation": ctx.orientation,
                     "kind": "assembly",
                     "section": bool(meta.get("section")),
                     "replaced_fields": replaced, "layout": lay,
                     "assembly_report": meta,
                     "logo": ctx.logo_stamp()}
            entry.update(stamp_entry(ctx._stamp_stem, ctx._stamp_rect))
            entry["tag"] = tag
            if len(built) > 1:
                entry["sheet_of"] = [k, len(built)]
            sheets.append(entry)
            if lay["unresolved"]:
                problems.append(f"{drg}{suffix}: {lay['unresolved']}")
            engine_faults += [f"{drg}{suffix}: {f}"
                              for f in lay.get("faults") or []]
            print(f"sheet {total}/{total}: {asm_out.name}  scale "
                  f"{asm['scale']}"
                  + (f"  (nudges={lay['nudges']})" if k == 1 else ""))
        report = built[0][3]
        if tag != "assembly":
            print(f"  sub-assembly sheet: "
                  f"{Path(str(asm.get('document'))).name}")
        if report.get("section"):
            h = report.get("hatch") or {}
            print(f"  section: {len(h.get('hatch_styles') or {})} parts "
                  f"hatched"
                  + (f", {len(h['solid_filled'])} filled solid (thin)"
                     if h.get("solid_filled") else "")
                  + (f", {len(h['close_hatched'])} hatched close (too "
                     "small for the pattern's own pitch)"
                     if h.get("close_hatched") else ""))
        if report.get("details"):
            print(f"  details: {', '.join(report['details'])}")
        tbl = report.get("parts_table") or {}
        if tbl.get("fallbacks"):
            # the table did not fit as asked: say which fallback was used
            print(f"  parts table ({tbl['rows']} rows): "
                  + "; ".join(tbl["fallbacks"]))
    # the DIAGRAM sheets (issue #63): boxes, arrows and words with no model
    # behind them. Plotted, value-checked and layout-checked like any other
    # sheet; the one thing they have not got is a scale, so SCALE reads NTS
    # while the sheet itself is plotted 1:1.
    for spec in diagrams:
        ctx, replaced, lay, meta = build_diagram_sheet(m, spec)
        drg = spec["drg_no"]
        # ONE DRAWING OVER SEVERAL SHEETS (issue #79): each sheet of it is
        # a file of its own — the first keeps the drawing number, as a
        # split part's does — and every finding names the sheet it is on,
        # since the drawing number alone no longer says which
        si, sn = diagram.sheet_of_pair(spec.get("sheet_of")) or (1, 1)
        stem = drg if si == 1 else f"{drg}_{si}"
        shown = drg if sn == 1 else f"{drg} SH{si}"
        out = OUTPUT_MUSA_DIR / f"{stem}.musa"
        out.write_text(ctx.render())
        lay_live, lay_waived, lay_warn = sheet_layout_check(
            ctx, out, spec.get("layout_waivers") or m.get("layout_waivers"))
        layout_findings += [f"{shown}: {ln}"
                            for ln in layout_check.report(lay_live)]
        layout_warnings += [f"{shown}: {ln}"
                            for ln in layout_check.report(lay_warn)]
        values = verify.check_diagram(spec, out.read_text(), tpl_texts)
        live, done = verify.waived(
            values, spec.get("value_waivers") or m.get("value_waivers"))
        value_findings += [f"{shown}: {ln}" for ln in verify.report(live)]
        sheets.append({
            **({"sheet_of": [si, sn]} if sn > 1 else {}),
            "file": str(out), "drg_no": drg, "kind": "diagram",
            "description": spec["description"],
            "scale": "1:1", "scale_label": "NTS",
            "window": ctx.window, "paper": ctx.paper,
            "orientation": ctx.orientation,
            "layout_faults": lay_live, "layout_waived": lay_waived,
            "layout_warnings": lay_warn,
            "template_problems": list(getattr(ctx, "field_overflow", [])),
            "replaced_fields": replaced, "layout": lay,
            "values": live, "values_waived": done,
            "diagram_report": meta, "logo": ctx.logo_stamp()})
        if lay["unresolved"]:
            problems.append(f"{shown}: {lay['unresolved']}")
        engine_faults += [f"{shown}: {f}" for f in lay.get("faults") or []]
        print(f"diagram: {out.name}  {ctx.paper} {ctx.orientation}  "
              + (f"SHEET {si} OF {sn}  " if sn > 1 else "")
              + f"({meta['blocks']} blocks, {meta['connectors']} "
                f"connectors, {meta['panels']} panels, "
                f"{meta['groups']} groups)")
    # the RENDER sheets (issue #83): a 3D picture as a sheet of its own.
    # Its pictures are made before /draw (src/shaded.py), at exactly the
    # shape of their boxes, and stamped by /export.
    for spec in renders:
        ctx, replaced, lay, meta = build_render_sheet(m, spec)
        drg = spec["drg_no"]
        si, sn = diagram.sheet_of_pair(spec.get("sheet_of")) or (1, 1)
        stem = drg if si == 1 else f"{drg}_{si}"
        shown = drg if sn == 1 else f"{drg} SH{si}"
        out = OUTPUT_MUSA_DIR / f"{stem}.musa"
        out.write_text(ctx.render())
        lay_live, lay_waived, lay_warn = sheet_layout_check(
            ctx, out, spec.get("layout_waivers") or m.get("layout_waivers"))
        layout_findings += [f"{shown}: {ln}"
                            for ln in layout_check.report(lay_live)]
        layout_warnings += [f"{shown}: {ln}"
                            for ln in layout_check.report(lay_warn)]
        values = verify.check_render(spec, out.read_text(), tpl_texts)
        live, done = verify.waived(
            values, spec.get("value_waivers") or m.get("value_waivers"))
        value_findings += [f"{shown}: {ln}" for ln in verify.report(live)]
        sheets.append({
            **({"sheet_of": [si, sn]} if sn > 1 else {}),
            "file": str(out), "drg_no": drg, "kind": "render",
            "description": spec["description"],
            "scale": "1:1", "scale_label": "NTS",
            "window": ctx.window, "paper": ctx.paper,
            "orientation": ctx.orientation,
            "layout_faults": lay_live, "layout_waived": lay_waived,
            "layout_warnings": lay_warn,
            "template_problems": list(getattr(ctx, "field_overflow", [])),
            "replaced_fields": replaced, "layout": lay,
            "values": live, "values_waived": done,
            "underlays": ctx._stamps, "render_report": meta,
            "logo": ctx.logo_stamp()})
        if lay["unresolved"]:
            problems.append(f"{shown}: {lay['unresolved']}")
        engine_faults += [f"{shown}: {f}" for f in lay.get("faults") or []]
        print(f"render: {out.name}  {ctx.paper} {ctx.orientation}  "
              + (f"SHEET {si} OF {sn}  " if sn > 1 else "")
              + f"({meta['scenes']} scene(s))")
    # the value check, per assembly DRAWING: each sheet of the set states
    # its own values and is read against them (issue #46), its own
    # continuation sheets read together with it
    for asm, tag, _file in assembly_sheets(m):
        if not (asm and asm.get("enabled", True)):
            continue
        mine = [s for s in sheets
                if s["kind"] == "assembly" and s.get("tag") == tag]
        if not mine:
            continue
        sub_ana = sheet_analysis(m, asm)
        text = "\n".join(Path(s["file"]).read_text() for s in mine)
        dims = []
        if MUSA_PLOT.exists():
            for s in mine:
                dims += dump_dims(Path(s["file"]))
        bb = sub_ana["assembly"].get("bbox_max")
        lo = sub_ana["assembly"].get("bbox_min")
        size = [hi - l for hi, l in zip(bb, lo)] if bb and lo else None
        cells = ((mine[0].get("assembly_report") or {})
                 .get("parts_table") or {}).get("cells")
        values = verify.check_assembly(
            sheet_manifest(m, asm, sub_ana), asm, text, dims, size,
            tpl_texts, rows=cells)
        live, done = verify.waived(values, asm.get("value_waivers"))
        mine[0]["values"] = live
        mine[0]["values_waived"] = done
        value_findings += [f"{asm['drg_no']}: {ln}"
                           for ln in verify.report(live)]
    if value_findings:
        print(f"values: {len(value_findings)} difference(s) between the "
              "manifest and the sheets:")
        for line in value_findings:
            print(f"  {line}")
        print("  (/export will refuse these; waive one in the manifest's "
              '"value_waivers" if it is deliberate)')
    else:
        print("values: every value the manifest states is on its sheet")
    if layout_findings:
        print(f"layout: {len(layout_findings)} fault(s) on the finished "
              "sheets:")
        for line in layout_findings:
            print(f"  {line}")
        print("  (/export will refuse these; waive one in the manifest's "
              '"layout_waivers" if it is deliberate)')
    else:
        print("layout: no crossing leaders, no ink on text, nothing off "
              "the sheet")
    for line in layout_warnings:
        print(f"  warning: {line}")
    if engine_faults:
        # not findings ON the sheet: things the engine could not place as
        # it wanted to, which the finished sheet cannot report for itself
        # — the arrow of a balloon on a part no view draws alone, say,
        # since the sheet does not say which ink is which part (#32)
        print(f"placement: {len(engine_faults)} annotation(s) the engine "
              "could not place as it wanted:")
        for line in engine_faults:
            print(f"  {line}")
    said = projection_record(has_model)
    warned = said.get("projection_warnings", [])
    if warned:
        print(f"projection: {len(warned)} warning(s) — faces the B-spline "
              "conversion refused, drawn another way (nothing left out):")
        for line in warned:
            print(f"  {line}")
    write_json(OUTPUT_MUSA_DIR / "sheets.json",
               {"manifest": str(man_path), "sheets": sheets,
                "values_ok": not value_findings,
                "layout_ok": not layout_findings,
                "deliver_to": m.get("deliver_to"), **said})
    print(f"wrote {len(sheets)} sheets + output/musa/sheets.json")
    if problems:
        die("layout unresolved (never ship an overlapping sheet):\n  "
            + "\n  ".join(problems))


if __name__ == "__main__":
    main()
