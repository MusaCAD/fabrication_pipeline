# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Stage 3 — /finalise: propose and lock the drawing manifest.

    python3 src/manifest.py propose            # defaults from analysis
    python3 src/manifest.py lock <draft.json>  # validate + lock

The manifest records the per-part decisions taken IN SESSION with the user
(front view, section placement, DRG NO., material, scale). `propose` only
suggests defaults; nothing is hardcoded — /finalise edits the draft with the
user before `lock` freezes it to manifests/manifest.json.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diagram
import render
import judge
from common import (MANIFESTS_DIR, REPORTS_DIR, STANDARD_SCALES,
                    analysis_for, die, read_json, write_json)
import musa_writer as mw
import stroke_font

VIEW_DIRS = {   # named front-view choices: (view_dir, up) in world coords
    "+X": ([1, 0, 0], [0, 0, 1]), "-X": ([-1, 0, 0], [0, 0, 1]),
    "+Y": ([0, 1, 0], [0, 0, 1]), "-Y": ([0, -1, 0], [0, 0, 1]),
    "+Z": ([0, 0, -1], [0, 1, 0]), "-Z": ([0, 0, 1], [0, 1, 0]),
}
# "+Z" means: viewer above, looking down (plan view), sheet up = world +Y.


def default_front(bbox_size) -> str:
    """Propose viewing along the SMALLEST extent: shows the two largest
    dimensions, i.e. the most information-rich face."""
    axes = ["X", "Y", "Z"]
    smallest = axes[bbox_size.index(min(bbox_size))]
    return "+" + smallest


def _analysis_src(m):
    """The analysis a lock check reads: the one the manifest names, else
    this module's own reports directory (which the tests point at a
    temporary one)."""
    return analysis_for(m) if (m or {}).get("analysis") \
        else REPORTS_DIR / "analysis.json"


def propose() -> None:
    src = REPORTS_DIR / "analysis.json"
    if not src.exists():
        die("no reports/analysis.json — run /analyse first")
    judgement = REPORTS_DIR / "judgement.json"
    if not judgement.exists():
        die("no reports/judgement.json — run /judge first")
    a = read_json(src)
    j = read_json(judgement)
    # which analysis this manifest is of: the run's own immutable copy, so
    # a project that analyses a second assembly (a sub-assembly sheet of
    # the same set) can still redraw this one (issue #45)
    of_analysis = a.get("analysis_file") or ""
    if j["overall"] == "FAIL":
        die("judgement is FAIL — fix models and rerun /analyse + /judge")

    verdicts = {p["file"]: p for p in j["parts"]}
    # how many of each real part the assembly uses, counted through every
    # sub-assembly (fc_analyse's part_usage); older analyses, written before
    # sub-assemblies were followed, only have top-level instances
    usage = a["assembly"].get("part_usage")
    if usage:
        qty: dict[str, int] = {f: u["qty"] for f, u in usage.items()}
    else:
        qty = {}
        for i in a["assembly"]["instances"]:
            if i.get("target_file"):
                qty[i["target_file"]] = qty.get(i["target_file"], 0) + 1

    parts = []
    for idx, part in enumerate(a["parts"], start=1):
        b = part["bodies"][0]
        stem = Path(part["file"]).stem
        v = verdicts.get(part["file"], {})
        entry = {
            "part_id": f"{idx:02d}",
            "file": part["file"],
            "description": stem.replace("_", " ").upper(),
            "drg_no": f"TBD-{idx:02d}",          # decided with user
            "material": b["material"] if b["material"] not in
                        (None, "Default", "None") else "TBD",
            "qty": qty.get(part["file"], 1),
            "sheet": True,           # false = bought-out: parts table only
            "front_view": default_front(b["bbox_size"]),
            "section": {"enabled": True, "projection": "below",
                        "offset_frac": 0.5, "label": "A"},
            "scale": v.get("suggested_scale") or "1:1",
            "extra_notes": [],
            "waivers": [f["message"] for f in v.get("findings", [])
                        if f["severity"] == "WARN"],
        }
        flat = part.get("flat")
        if flat:
            # sheet metal: the shop cuts a blank and bends it, so the second
            # view is the developed blank. A section through 2 mm plate shows
            # nothing, so it is off by default.
            entry["section"] = {"enabled": False}
            entry["flat_pattern"] = {
                "enabled": True,
                "object": flat["object"],
                "view": default_front(flat["bbox_size"]),
                "thickness_mm": flat["thickness_mm"],
                "blank_mm": flat["blank_mm"],
                "bends": part.get("bends", []),
            }
        parts.append(entry)

    manifest = {
        "locked": False,
        "created": datetime.now().isoformat(timespec="seconds"),
        "model_dir": a["model_dir"],
        "assembly_file": a["assembly"]["file"],
        "analysis": of_analysis,                 # the run it was made from
        "project": "TBD",                        # title block DESCRIPTION line
        "drg_no_prefix": "TBD",                  # numbering scheme from user
        "drawn_by": "Er. P. PRANAY",
        "rev": "00",
        "parts": parts,
        "assembly_sheet": {
            "description": "ASSEMBLY - " + Path(a["model_dir"]).name
            .replace("_", " ").upper(),
            "drg_no": "TBD-00",
            "front_view": "+Y",
            "section": {"enabled": False},
            "scale": "1:1",
            "balloons": True,
        },
    }
    out = MANIFESTS_DIR / "manifest_draft.json"
    write_json(out, manifest)
    print(f"draft written: {out}")
    print("Review each part with the user (/finalise), then: "
          "python3 src/manifest.py lock manifests/manifest_draft.json")


REQUIRED_PART_KEYS = {"part_id", "file", "description", "drg_no", "material",
                      "qty", "front_view", "section", "scale"}

DATUM_EDGE_TARGETS = ("bottom_face", "short_edge", "long_edge")


def parse_scale(spec) -> tuple[int, int] | None:
    parts = str(spec).split(":")
    if len(parts) != 2 or not all(x.strip().isdigit() for x in parts):
        return None
    num, den = (int(x) for x in parts)
    return (num, den) if num and den else None


def selector_problem(target) -> str | None:
    """A feature-of-size target may name WHICH feature of that size it
    means (issue #7): `@<callout id>`, `@x<coord>` or `@y<coord>`. Only the
    form is checked here; whether it names anything is gdt_problems' job."""
    t = str(target or "")
    if "@" not in t:
        return None
    sel = t.partition("@")[2].strip()
    if not sel:
        return (f"empty selector in {t!r} (want @<callout id>, @x<coord> or "
                "@y<coord>)")
    if sel[:1].lower() in ("x", "y") and len(sel) > 1:
        try:
            float(sel[1:])
        except ValueError:
            return (f"bad coordinate selector @{sel} in {t!r} — @x/@y take a "
                    "number in the view's own axes")
    return None


def datum_target_problem(target) -> str | None:
    """Datum targets: a view edge, or `<kind>_r<radius>` for a feature of
    size (a bore or a spigot, whose datum is its axis), optionally with a
    selector naming which feature of that size (`bore_r35.75@tail`)."""
    t = str(target or "")
    bad = selector_problem(t)
    if bad:
        return f"bad datum target: {bad}"
    base = t.partition("@")[0]
    if base in DATUM_EDGE_TARGETS:
        return None
    if "_r" in base:
        try:
            if float(base.rsplit("_r", 1)[1]) > 0:
                return None
        except ValueError:
            pass
        return f"bad datum target {t!r} (want <kind>_r<radius>, e.g. bore_r12.5)"
    if "_w" in base:
        # a WIDTH feature of size: two parallel faces, whose datum is
        # their median plane (issue #38)
        try:
            if float(base.rsplit("_w", 1)[1]) > 0:
                return None
        except ValueError:
            pass
        return (f"bad datum target {t!r} (want <kind>_w<width>, e.g. "
                "width_w6.35)")
    return (f"bad datum target {t!r} (want one of "
            f"{', '.join(DATUM_EDGE_TARGETS)}, <kind>_r<radius> or "
            f"<kind>_w<width>)")


def frame_symbol_problem(symbol) -> str | None:
    """A frame's symbol has to be one the sheet can draw: the writer
    composes the glyph from _FCF_SYMBOLS and an unknown name would fail
    the sheet in the middle of drawing it."""
    if str(symbol or "") in mw._FCF_SYMBOLS:
        return None
    return (f"bad frame symbol {symbol!r} (want one of "
            f"{', '.join(sorted(mw._FCF_SYMBOLS))})")


def frame_target_problem(target) -> str | None:
    """Frame targets: a feature of size (`<kind>_r<radius>`, with an
    optional selector), datum A's own face, or a plane face seen EDGE-ON in
    the view (issue #6)."""
    # draw.py is imported here, not at the top: it imports this module for
    # VIEW_DIRS, and by the time any lock runs, this one is fully loaded
    import draw
    t = str(target or "")
    bad = selector_problem(t)
    if bad:
        return f"bad frame target: {bad}"
    base = t.partition("@")[0]
    if base == "datum_A_face" or draw.face_target(base) is not None:
        return None
    for mark in ("_r", "_w"):
        if mark in base:
            try:
                if float(base.rsplit(mark, 1)[1]) > 0:
                    return None
            except ValueError:
                pass
    return (f"bad frame target {t!r} (want <kind>_r<radius>, "
            f"<kind>_w<width>, datum_A_face, "
            f"face_x<coord> / face_y<coord>, or "
            f"{', '.join(sorted(draw.FACE_EDGES))})")


def size_annotations(part: dict, view: str, rad: float) -> list[dict]:
    """The callouts in `view` that carry the size of a feature of radius
    `rad` (true millimetres) — what a feature-of-size target attaches to.
    A detail view draws its geometry k times size, so its circle_r is k
    times the true radius; the comparison follows it."""
    import draw
    k = 1.0
    if view == "detail":
        spec = part.get("detail_view") or {}
        if spec:
            k = draw.detail_factor(part, spec)
    return [co for co in part.get("callouts") or []
            if co.get("view", "front") == view and "circle_r" in co
            and abs(float(co["circle_r"]) - rad * k) < 0.0015]


def width_annotations(part: dict, view: str, width: float) -> list[dict]:
    """The location dims in `view` that measure `width` (issue #38) —
    what a WIDTH feature-of-size target attaches to. A detail view's dims
    are authored in the parent's own millimetres, so the comparison is
    in true millimetres everywhere."""
    out = []
    for sp in part.get("location_dims") or []:
        if sp.get("view", "front") != view or sp.get("ref"):
            continue
        try:
            a, b = sp["a"], sp["b"]
            val = abs(b[1] - a[1]) if sp.get("orient") == "v" \
                else abs(b[0] - a[0])
        except (KeyError, IndexError, TypeError):
            continue
        if abs(val - width) < 0.0015:
            out.append(sp)
    return out


def width_ambiguity_problem(part: dict, item: dict, kind: str) -> str | None:
    """Does this width target name exactly ONE width dimension?

    None at all is a failure of its own: a datum triangle or a symmetry
    frame on a width the drawing does not dimension points at a feature
    the sheet does not state."""
    import draw
    wid, sel = draw._target_width(item.get("target"))
    if wid is None:
        return None
    view = item.get("view", "front")
    dims = width_annotations(part, view, wid)
    tgt = item.get("target")
    if sel is not None:
        dims = [sp for sp in dims
                if draw._anchor_matches(
                    draw.width_anchor(view, wid, (0, 0, 0, 0), None,
                                      cid=sp.get("id"),
                                      at=((sp["a"][0] + sp["b"][0]) / 2.0,
                                          (sp["a"][1] + sp["b"][1]) / 2.0)),
                    sel)]
        if not dims:
            return (f"{kind} target {tgt!r}: no location dim in view "
                    f"{view!r} matches @{sel} — give the one you mean an "
                    f"\"id\", or use @x<coord>/@y<coord>")
    if not dims:
        return (f"{kind} target {tgt!r}: view {view!r} has no location dim "
                f"measuring that width — dimension the feature there (a "
                f"width is a feature of size only once the sheet states "
                f"it), or name the view that does")
    if len(dims) > 1:
        return (f"{kind} target {tgt!r}: view {view!r} carries {len(dims)} "
                f"dimensions of that width — say which with @<dim id> or "
                f"@x<coord>/@y<coord>")
    return None


def ambiguity_problem(part: dict, item: dict, kind: str) -> str | None:
    """Does this datum/frame target name exactly ONE size annotation?

    Two features of the same size in one view (a tube's two end bores) are
    told apart by the target's selector; without one the drawing would
    attach to whichever callout came last, which is a sheet that says
    something the designer did not (issue #7)."""
    import draw
    rad, sel = draw._target_parts(item.get("target"))
    if rad is None:
        return None
    view = item.get("view", "front")
    cos = size_annotations(part, view, rad)
    tgt = item.get("target")
    if sel is None:
        if len(cos) > 1:
            named = [co.get("id") or f"at {co.get('at')}" for co in cos]
            return (f"{kind} target {tgt!r} fits {len(cos)} callouts in view "
                    f"{view!r} ({', '.join(map(str, named))}) — say which "
                    f"with @<callout id> or @x<coord>/@y<coord>")
        return None
    hit = [co for co in cos
           if draw._anchor_matches(
               draw.feature_anchor(view, co["circle_r"], (0, 0, 0, 0),
                                   cid=co.get("id"),
                                   at=co.get("at")), sel)]
    if not hit:
        if not cos:
            return (f"{kind} target {tgt!r}: view {view!r} has no callout of "
                    f"that size for @{sel} to name")
        return (f"{kind} target {tgt!r}: no callout in view {view!r} matches "
                f"@{sel} — give the one you mean an \"id\", or use "
                f"@x<coord>/@y<coord>")
    if len(hit) > 1:
        return (f"{kind} target {tgt!r}: @{sel} matches {len(hit)} callouts "
                f"in view {view!r} — ids must be unique per view")
    return None


# the views a sheet may carry, as every manifest key names them
VIEW_NAMES = ("front", "section", "aux", "flat", "detail")


def suppress_problems(part: dict, who: str) -> list[str]:
    """The part-level `suppress_radii` (issue #36): a view -> list of true
    millimetre radii the sheet dimensions somewhere else. A callout's own
    `suppress_radii` is a plain list and silences radii in ITS view; this
    one names the view, because the view that must stay quiet may have no
    callout of its own to carry the list."""
    sup = part.get("suppress_radii")
    if sup is None:
        return []
    if not isinstance(sup, dict):
        return [f"{who}: suppress_radii must be a map of view -> radii, "
                f"e.g. {{\"section\": [0.8]}} (a callout's own "
                f"suppress_radii is the plain list)"]
    out = []
    for view, radii in sup.items():
        if view not in VIEW_NAMES:
            out.append(f"{who}: suppress_radii names view {view!r} "
                       f"(want one of {', '.join(sorted(VIEW_NAMES))})")
        if isinstance(radii, (str, bytes)) or not hasattr(radii, "__iter__"):
            out.append(f"{who}: suppress_radii[{view!r}] must be a list of "
                       "radii in true millimetres")
            continue
        for r in radii:
            try:
                if float(r) <= 0:
                    raise ValueError
            except (TypeError, ValueError):
                out.append(f"{who}: suppress_radii[{view!r}] has {r!r}, "
                           "which is not a radius in millimetres")
    return out


def cell_problems(part: dict, who: str) -> list[str]:
    """SIZE, REMARKS and WEIGHT stated per ROW (issues #48, #43).

    A part is listed twice — on its own sheet and on the assembly's parts
    table — and one key served both, so a remark that belongs to one of
    them was printed on the other too: "STACK BUILT FROM KIT PER TRIM
    RECORD (NOTE 2)" is true on the assembly, where note 2 is the trim
    note, and names a different note on the part's own sheet. The long
    form is {"sheet": "...", "assembly": "..."}; a plain string still
    means both. A row the long form does not name prints the dash, so an
    empty map says nothing anywhere and is a mistake, not a choice."""
    import draw
    out = []
    for key in ("size", "remarks", "weight"):
        v = part.get(key)
        if v is None or isinstance(v, str):
            continue
        if not isinstance(v, dict):
            out.append(f"{who}: {key} must be text, or a map of row -> text "
                       f'({{"sheet": "...", "assembly": "..."}}); got '
                       f"{type(v).__name__}")
            continue
        bad = [k for k in v if k not in draw.CELL_ROWS]
        if bad:
            out.append(f"{who}: {key} names row(s) "
                       f"{', '.join(repr(b) for b in sorted(bad))} "
                       f"(want {' or '.join(draw.CELL_ROWS)})")
        if not any(str(v.get(k) or "").strip() for k in draw.CELL_ROWS):
            out.append(f"{who}: {key} states nothing for either row — drop "
                       f"the key, or say which row the words are for")
    return out


def _tol_problems(sp, who: str, what: str) -> list[str]:
    """A tolerance on a dimension (issue #41): `"tol": "+0.03/0"` or
    `"tol_sym": 0.05`, printed after the measurement.

    It is a REQUIREMENT, so it cannot be put on a value nobody has to
    hold (a reference dimension, in brackets) nor on one a position
    tolerance already controls (a basic dimension, in a box); and a
    dimension carries one tolerance, not two."""
    out = []
    for key in ("tol", "tol_sym"):
        val = sp.get(key)
        if val is None:
            continue
        if not isinstance(val, (str, int, float)) or isinstance(val, bool) \
                or str(val).strip() == "":
            out.append(f"{who}: {what} {key} must be a tolerance to print "
                       f"after the value, not {val!r}")
    if sp.get("tol") is not None and sp.get("tol_sym") is not None:
        out.append(f"{who}: {what} states both tol and tol_sym — one "
                   "dimension carries one tolerance")
    if (sp.get("tol") is not None or sp.get("tol_sym") is not None):
        if sp.get("ref"):
            out.append(f"{who}: {what} is a REFERENCE dimension and "
                       "carries a tolerance — a bracketed value is held "
                       "by nothing (ISO 129-1)")
        if sp.get("basic"):
            out.append(f"{who}: {what} is a BASIC dimension and carries a "
                       "tolerance — a boxed value is controlled by its "
                       "position tolerance, not by a deviation")
    return out


def _extent_tol_problems(src: dict, who: str) -> list[str]:
    """`extents_tol` / `extents_tol_sym` on a part, by axis or by view
    (issue #41) — the same shapes `extents_ref` takes."""
    # draw.py is imported here, not at the top: it imports this module
    from draw import extents_ref
    out = []
    for key in ("extents_tol", "extents_tol_sym"):
        spec = src.get(key)
        if spec is None:
            continue
        if not isinstance(spec, dict):
            out.append(f"{who}: {key} must map \"w\" / \"h\" (or a view) "
                       "to a tolerance")
            continue
        per_axis = set(spec) <= {"w", "h"}
        pairs = [("front", spec)] if per_axis else list(spec.items())
        for view, axes in pairs:
            if view not in VIEW_NAMES:
                out.append(f"{who}: {key} names view {view!r} (want one "
                           f"of {', '.join(sorted(VIEW_NAMES))})")
                continue
            if not isinstance(axes, dict):
                out.append(f"{who}: {key}[{view!r}] must map \"w\" / "
                           "\"h\" to a tolerance")
                continue
            for ax, val in axes.items():
                if ax not in ("w", "h"):
                    out.append(f"{who}: {key}[{view!r}] has {ax!r} (want "
                               "\"w\" or \"h\")")
                    continue
                if not isinstance(val, (str, int, float)) \
                        or isinstance(val, bool) or str(val).strip() == "":
                    out.append(f"{who}: {key}[{view!r}][{ax!r}] must be a "
                               "tolerance to print after the value, not "
                               f"{val!r}")
                if ax in extents_ref(src.get("extents_ref"), view):
                    out.append(f"{who}: the {view} view's {ax} extent is a "
                               "REFERENCE dimension and carries a "
                               "tolerance — a bracketed value is held by "
                               "nothing (ISO 129-1)")
    return out


LOCDIM_SIDES = {"v": ("left", "right"), "h": ("top", "bottom")}


def callout_side_problems(co: dict, at: str) -> list[str]:
    """A callout's `side` is a decision (issue #89), so one the engine does
    not know is refused and not quietly drawn somewhere else."""
    import draw
    if co.get("side") in (None,) + draw.CALLOUT_SIDES:
        return []
    return [f"{at} has side = {co['side']!r} — which side of its view the "
            f"words stand on: {', '.join(draw.CALLOUT_SIDES)}, or leave it "
            "out and they go where they read best"]


def location_dim_problems(part: dict, who: str, views=None) -> list[str]:
    """What a location dim must STATE for the sheet to draw it (issue #58).

    `side` says which edge of the view the dimension stands against, and
    the engine reads it outright (draw.order_location_dims groups the
    dims by (view, side) and place_location_dims measures from that
    edge). A dim without it locked happily and then killed /draw with
    `KeyError: 'side'` — a traceback, after the FreeCAD projections, for
    a manifest the lock had passed. There is no safe default to invent
    here: which side a dimension goes is a drawing decision, and the two
    sides of a view are read by the vendor as two different statements
    about where the feature is measured from. So the lock asks for it,
    and names the values it takes."""
    # an ASSEMBLY sheet names its views as its balloons do — "front",
    # "section", "detail:<label>", "local:<label>" — so the caller says
    # which namespace this dim lives in (issue #64)
    names = tuple(views) if views else VIEW_NAMES
    out = []
    for i, sp in enumerate(part.get("location_dims") or []):
        at = f"{who}: location dim {i + 1}"
        if not isinstance(sp, dict):
            out.append(f"{at} must be an object")
            continue
        view = sp.get("view", "front")
        if view not in names:
            out.append(f"{at} names view {view!r} (want one of "
                       f"{', '.join(sorted(names))})")
        post = sp.get("post")
        if post is not None:
            # what the measurement is composed INTO (issue #64): the
            # value itself always comes from the def points, so the "<>"
            # mark has to be there for it to go anywhere
            if not isinstance(post, str) or "<>" not in post:
                out.append(f'{at} has post {post!r} — a DIMPOST states '
                           'where the MEASUREMENT goes with "<>", e.g. '
                           '"%%c<>" for a diameter or "<> PCD" for a '
                           "pitch circle")
        orient = sp.get("orient")
        if orient not in LOCDIM_SIDES:
            out.append(f"{at} has orient {orient!r} (want \"h\" or \"v\")")
        for key in ("a", "b"):
            pt = sp.get(key)
            if (not isinstance(pt, (list, tuple)) or len(pt) != 2
                    or not all(isinstance(v, (int, float)) for v in pt)):
                out.append(f"{at} has {key} = {pt!r} (want [x, y] in the "
                           "view's own coordinates)")
        want = LOCDIM_SIDES.get(orient)
        if want is None:
            continue
        art = "an" if orient == "h" else "a"      # aitch, vee
        if "side" not in sp:
            out.append(f"{at} states no side — {art} {orient!r} dim stands "
                       f"against the view's {want[0]} or {want[1]} edge, "
                       f"so say which: \"side\": \"{want[1]}\"")
        elif sp["side"] not in want:
            out.append(f"{at} has side {sp['side']!r} ({art} {orient!r} dim "
                       f"takes {want[0]!r} or {want[1]!r})")
    return out


def reference_problems(part: dict, who: str) -> list[str]:
    """Reference (auxiliary) dimensions (issue #37): `"ref": true` on a
    location dim, and `extents_ref` naming which overall dimensions of a
    view are given for information. A reference value prints in
    brackets and carries no tolerance, so the sheet has to mean it.

    And the other way round (issue #41): a tolerance is a requirement,
    so it cannot sit on a reference value or on a basic one."""
    out = []
    for sp in part.get("location_dims") or []:
        if "ref" in sp and not isinstance(sp["ref"], bool):
            out.append(f"{who}: location dim ref must be true or false, "
                       f"not {sp['ref']!r}")
        if sp.get("ref") and sp.get("basic"):
            out.append(f"{who}: a location dim is BASIC or REFERENCE, not "
                       "both — a boxed value is controlled by a position "
                       "tolerance, a bracketed one is held by nothing")
        out += _tol_problems(sp, who, "location dim")
    out += _extent_tol_problems(part, who)
    spec = part.get("extents_ref")
    if spec is None:
        return out
    pairs = spec.items() if isinstance(spec, dict) else [("front", spec)]
    for view, which in pairs:
        if view not in VIEW_NAMES:
            out.append(f"{who}: extents_ref names view {view!r} (want one "
                       f"of {', '.join(sorted(VIEW_NAMES))})")
        if isinstance(which, (str, bytes)) or not hasattr(which, "__iter__"):
            out.append(f"{who}: extents_ref[{view!r}] must be a list of "
                       "\"w\" / \"h\"")
            continue
        for ax in which:
            if ax not in ("w", "h"):
                out.append(f"{who}: extents_ref[{view!r}] has {ax!r} (want "
                           "\"w\" or \"h\")")
    return out


def gdt_problems(part: dict, who: str) -> list[str]:
    """The sheet's GD&T: every target has a form the drawing can place and
    names exactly one feature, and every frame's datum letters are datums
    this sheet actually carries — a frame referring to a datum that is not
    on the sheet is unmeasurable."""
    g = part.get("gdt") or {}
    out = []
    letters = set()
    for d in g.get("datums", []):
        bad = datum_target_problem(d.get("target"))
        if bad:
            out.append(f"{who}: {bad}")
        else:
            bad = (ambiguity_problem(part, d, "datum")
                   or width_ambiguity_problem(part, d, "datum"))
            if bad:
                out.append(f"{who}: {bad}")
        letters.add(str(d.get("label", "")).upper())
    for f in g.get("frames", []):
        bad = frame_symbol_problem(f.get("symbol"))
        if bad:
            out.append(f"{who}: {bad}")
        bad = frame_target_problem(f.get("target"))
        if bad:
            out.append(f"{who}: {bad}")
        else:
            bad = (ambiguity_problem(part, f, "frame")
                   or width_ambiguity_problem(part, f, "frame"))
            if bad:
                out.append(f"{who}: {bad}")
        for ref in f.get("refs", []) or []:
            if str(ref).upper() not in letters:
                out.append(f"{who}: frame {f.get('symbol', '?')} "
                           f"{f.get('tol', '')} refers to datum {ref}, which "
                           "this sheet does not carry — add the datum or "
                           "drop the reference")
    return out


def one_detail_problems(spec: dict, who: str, sheet_scale, have: set,
                        taken: set) -> list[str]:
    """One detail view: the parent view must be on the sheet, the scale must
    be a standard one that really enlarges, and the label must be a free
    single letter (a sheet with DETAIL B and SECTION B-B says nothing)."""
    out = []
    of = spec.get("of", "front")
    if of not in have:
        out.append(f"{who}: detail_view.of {of!r} is not a view on this "
                   f"sheet (has {', '.join(sorted(have))})")
    det = parse_scale(spec.get("scale"))
    if det is None:
        out.append(f"{who}: bad detail_view.scale {spec.get('scale')!r} "
                   "(want N:D)")
    elif det not in STANDARD_SCALES:
        out.append(f"{who}: detail_view.scale {spec['scale']} is not a "
                   "standard scale")
    elif sheet_scale and det[0] / det[1] <= sheet_scale[0] / sheet_scale[1]:
        out.append(f"{who}: detail_view.scale {spec['scale']} does not "
                   f"enlarge the sheet's {sheet_scale[0]}:{sheet_scale[1]} — "
                   "a detail view exists to show a region BIGGER")
    label = str(spec.get("label", "B"))
    if len(label) != 1 or not label.isalpha():
        out.append(f"{who}: detail_view.label {label!r} must be one letter")
    elif label.upper() in taken:
        out.append(f"{who}: detail_view.label {label!r} is already used on "
                   "this sheet (a section or another detail)")
    else:
        taken.add(label.upper())
    cen = spec.get("center")
    if not (isinstance(cen, (list, tuple)) and len(cen) == 2
            and all(isinstance(v, (int, float)) for v in cen)):
        out.append(f"{who}: detail_view.center must be [x, y] in the "
                   "parent view's coordinates")
    try:
        if float(spec.get("radius", 0)) <= 0:
            raise ValueError
    except (TypeError, ValueError):
        out.append(f"{who}: detail_view.radius must be > 0")
    return out


def detail_problems(part: dict) -> list[str]:
    """An enlarged detail view on a PART sheet."""
    spec = part.get("detail_view") or {}
    if not spec or not spec.get("enabled", True):
        return []
    sec = part.get("section", {})
    have = {"front"}
    if sec.get("enabled"):
        have.add("section")
    if part.get("aux_view"):
        have.add("aux")
    if (part.get("flat_pattern") or {}).get("enabled"):
        have.add("flat")
    taken = {str(sec.get("label", "A")).upper()} if sec.get("enabled") \
        else set()
    return one_detail_problems(spec, part.get("file"),
                               parse_scale(part.get("scale")), have, taken)


def zone_problems(spec: dict, who: str, views=None) -> list[str]:
    """A ZONE is a region the drawing shows that is NOT a part (issue
    #66) — a keep-out envelope, a contact zone, the space an adjacent
    item takes. It is stated per view, in that view's own coordinates,
    as every other annotation is, and it is drawn and nothing more: no
    balloon, no parts-table row, no hatch.

    The lock asks for a view this sheet draws, a shape the engine knows
    and the numbers that shape needs — a zone with no radius, or one
    that is a view away, is ink the sheet cannot put anywhere."""
    import draw                  # as elsewhere: draw imports this module
    names = tuple(views) if views else VIEW_NAMES
    out = []

    def num(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool)

    def pair(v):
        return (isinstance(v, (list, tuple)) and len(v) == 2
                and all(num(q) for q in v))

    for i, z in enumerate(spec.get("zones") or []):
        at = f"{who}: zone {i + 1}"
        if not isinstance(z, dict):
            out.append(f"{at} must be an object")
            continue
        if z.get("label") is not None:
            at = f"{who}: zone {str(z['label'])!r}"
        view = z.get("view", "front")
        if view not in names:
            out.append(f"{at} names view {view!r} (want one of "
                       f"{', '.join(names)})")
        shape = z.get("shape", "rect")
        if shape not in draw.ZONE_SHAPES:
            out.append(f"{at} has shape {shape!r} (want one of "
                       f"{', '.join(draw.ZONE_SHAPES)})")
            continue
        if shape in ("circle", "annulus", "cylinder"):
            if not pair(z.get("center")):
                out.append(f"{at} states no center [x, y]")
            if not (num(z.get("r")) and z["r"] > 0):
                out.append(f"{at} states no radius r > 0")
        if shape == "annulus":
            if not (num(z.get("r2")) and z["r2"] > 0):
                out.append(f"{at} states no second radius r2 > 0")
            elif num(z.get("r")) and abs(z["r2"] - z["r"]) < 1e-9:
                out.append(f"{at} has r2 == r: an annulus of no width is "
                           "one circle, which is the `circle` shape")
        if shape == "rect":
            if not (pair(z.get("a")) and pair(z.get("b"))):
                out.append(f"{at} states no a and b corners [x, y]")
            elif abs(z["a"][0] - z["b"][0]) < 1e-9 \
                    or abs(z["a"][1] - z["b"][1]) < 1e-9:
                out.append(f"{at} has no area: a and b share an edge")
        if shape == "cylinder":
            axis = z.get("axis", "sight")
            if axis not in draw.ZONE_AXES:
                out.append(f"{at} has axis {axis!r} (want one of "
                           f"{', '.join(draw.ZONE_AXES)}: the sight, or "
                           "the direction it lies in the view)")
            elif axis != "sight":
                if not (num(z.get("from")) and num(z.get("to"))):
                    out.append(f"{at} states no from/to along its axis")
                elif abs(z["from"] - z["to"]) < 1e-9:
                    out.append(f"{at} is of no length: from == to")
    return out


def half_problems(sec: dict, who: str) -> list:
    """A HALF SECTION states which half of the section view is cut
    (issue #65): one of left/right/top/bottom, and only where there is a
    section for it to halve — a `half` on a sheet with no section says
    nothing and would be read by nobody."""
    import draw                  # as elsewhere: draw imports this module
    half = (sec or {}).get("half")
    if half is None:
        return []
    out = []
    if not (sec or {}).get("enabled"):
        out.append(f"{who}: section.half {half!r} but no section is enabled")
    if half not in draw.HALVES:
        out.append(f"{who}: bad section.half {half!r} "
                   f"(one of {', '.join(draw.HALVES)})")
    return out


def balloon_ids(m: dict, asm: dict) -> tuple:
    """(what this sheet balloons, the word for one of them) — issue #75.

    A balloon names an ITEM of the sheet, and what an item IS depends
    on what the sheet is a list of (issue #46): on an ordinary assembly
    sheet it is a part, and on a general arrangement listed by
    sub-assembly it is one sub-assembly, carrying its own item number.
    `draw.balloon_plan` has always read it that way; the lock checked
    every balloon key against the part ids alone, so `"balloon_in":
    {"1": "section"}` on a GA was refused although item 1 is on the
    sheet and the engine knows where to put it — and `balloon_in` is
    the lever the layout check's own messages point to."""
    import draw                  # as elsewhere: draw imports this module
    if draw.item_mode(asm) == "sub_assembly":
        return ({str(sp.get("item") or sp.get("drg_no") or "")
                 for sp in draw.sub_sheets(m)}, "item")
    return ({str(p["part_id"]) for p in m.get("parts", [])}, "part")


def assembly_sheet_problems(m: dict, asm=None, who=None) -> list[str]:
    """The assembly sheet's own decisions (issue #5): its section, its
    detail views, where each balloon goes and how the table is grouped —
    checked at the lock exactly as a part sheet's are.

    `asm`/`who` let each sheet of a drawing SET be checked by the same
    rules (issue #46): a sub_assembly_sheets entry is an assembly sheet
    with a document of its own."""
    import draw                  # as elsewhere: draw imports this module
    if asm is None:
        asm = m.get("assembly_sheet") or {}
    if not asm or not asm.get("enabled", True):
        return []
    who = who or "assembly_sheet"
    out = []
    scale = parse_scale(asm.get("scale"))
    if scale is None:
        out.append(f"{who}: bad scale {asm.get('scale')!r} (want N:D)")
    iso = asm.get("view") == "iso"
    if not iso and asm.get("front_view") not in VIEW_DIRS:
        out.append(f"{who}: bad front_view {asm.get('front_view')!r}")
    ids = {str(p["part_id"]) for p in m.get("parts", [])}
    # what this sheet BALLOONS — its parts, or its items when it is a
    # list of sub-assemblies (issue #75). `not_sectioned` is not one of
    # these: a plane cuts PARTS however the sheet is listed.
    shown, noun = balloon_ids(m, asm)
    have = {"front"}
    sec = asm.get("section") or {}
    if sec.get("enabled"):
        if iso:
            out.append(f"{who}: a section needs an orthographic front view, "
                       "not the isometric one")
        if sec.get("projection", "below") not in ("below", "right", "left"):
            out.append(f"{who}: bad section.projection "
                       f"{sec.get('projection')!r}")
        out += half_problems(sec, who)
        unknown = [i for i in sec.get("not_sectioned", [])
                   if str(i) not in ids]
        if unknown:
            out.append(f"{who}: section.not_sectioned names no such part: "
                       f"{', '.join(map(str, unknown))}")
        have.add("section")
    taken = {str(sec.get("label", "A")).upper()} if sec.get("enabled") \
        else set()
    labels = []
    for spec in asm.get("detail_views") or []:
        out += one_detail_problems(spec, who, scale, have, taken)
        label = str(spec.get("label", "B"))
        labels.append(f"detail:{label}")
        unknown = [i for i in spec.get("balloons") or []
                   if str(i) not in shown]
        if unknown:
            out.append(f"{who}: detail {label} balloons name no such "
                       f"{noun}: {', '.join(map(str, unknown))}")
    seen_local = set()
    for spec in asm.get("local_sections") or []:
        label = str(spec.get("label", "S"))
        wh = f"{who}: local section {label}"
        if label in seen_local:
            out.append(f"{wh}: two local sections carry that label")
        seen_local.add(label)
        labels.append(f"local:{label}")
        if iso:
            out.append(f"{wh}: a local section needs an orthographic front "
                       "view, not the isometric one")
        of = spec.get("of", "front")
        if of != "front":
            # the region is cut out of the front view and drawn in place;
            # a second plane through the SECTION would leave that view's
            # own hatch inside the region
            out.append(f"{wh}: of {of!r} — a local section is cut from the "
                       "front view")
        cen = spec.get("center")
        if not (isinstance(cen, (list, tuple)) and len(cen) == 2
                and all(isinstance(v, (int, float)) for v in cen)):
            out.append(f"{wh}: center {cen!r} (want [x, y] in the front "
                       "view's own millimetres)")
        try:
            r = float(spec.get("radius"))
        except (TypeError, ValueError):
            r = 0.0
        if r <= 0:
            out.append(f"{wh}: radius {spec.get('radius')!r} (want a "
                       "radius in millimetres)")
        try:
            frac = float(spec.get("depth_frac", 0.5))
        except (TypeError, ValueError):
            frac = -1.0
        if not 0.0 < frac < 1.0:
            out.append(f"{wh}: depth_frac {spec.get('depth_frac')!r} — the "
                       "cutting plane goes through the article, so its "
                       "depth is a fraction between 0 and 1")
        unknown = [str(i) for i in spec.get("balloons") or []
                   if str(i) not in shown]
        if unknown:
            out.append(f"{wh}: balloons name no such {noun}: "
                       f"{', '.join(unknown)}")
        unknown = [str(i) for i in spec.get("not_sectioned") or []
                   if str(i) not in ids]
        if unknown:
            out.append(f"{wh}: not_sectioned names no such part: "
                       f"{', '.join(unknown)}")
    for pid, view in (asm.get("balloon_in") or {}).items():
        if str(pid) not in shown:
            out.append(f"{who}: balloon_in names no such {noun}: {pid}")
        if view not in set(have) | set(labels):
            out.append(f"{who}: balloon_in[{pid}] = {view!r} is not a view "
                       f"on this sheet ({', '.join(sorted(set(have) | set(labels)))})")
    # CALLOUTS AND FEATURE DIMENSIONS (issue #64): an assembly sheet may
    # name a FEATURE as well as a part — "TERMINAL 1", a pitch circle, a
    # pin diameter — and each one has to say which of THIS sheet's views
    # it belongs to. A callout on a view the sheet does not draw points
    # at nothing, and the engine would drop it in silence.
    sheet_views = set(have) | set(labels)
    for i, co in enumerate(asm.get("callouts") or []):
        at = f"{who}: callout {i + 1}"
        if not isinstance(co, dict):
            out.append(f"{at} must be an object")
            continue
        view = co.get("view", "front")
        if view not in sheet_views:
            out.append(f"{at} names view {view!r} is not a view on this "
                       f"sheet ({', '.join(sorted(sheet_views))})")
        if not (co.get("text") or co.get("lines")):
            out.append(f"{at} states no text")
        pt = co.get("at")
        if (not isinstance(pt, (list, tuple)) or len(pt) != 2
                or not all(isinstance(v, (int, float)) for v in pt)):
            out.append(f"{at} has at = {pt!r} (want [x, y] in the view's "
                       "own coordinates: a callout's arrow means the spot "
                       "it was put on)")
        out += callout_side_problems(co, at)
    out += location_dim_problems(asm, who, views=sheet_views)
    out += zone_problems(asm, who, views=sheet_views)
    out += reference_problems(asm, who)
    listed = [str(pid) for pid in (asm.get("not_shown") or [])]
    if listed:
        unknown = [i for i in listed if i not in shown]
        if unknown:
            out.append(f"{who}: not_shown names no such {noun}: "
                       f"{', '.join(unknown)}")
        clash = [i for i in listed if i in {str(k) for k
                                            in (asm.get("balloon_in") or {})}]
        if clash:
            out.append(f"{who}: not_shown and balloon_in both name part "
                       f"{', '.join(clash)} — a part is either ballooned "
                       "or listed without a balloon")
        in_detail = {str(pid) for spec in asm.get("detail_views") or []
                     for pid in spec.get("balloons") or []}
        both = [i for i in listed if i in in_detail]
        if both:
            out.append(f"{who}: part {', '.join(both)} is ballooned in a "
                       "detail view and also listed as not_shown")
        if not (asm.get("fab_notes") or []):
            # the row reads "NOT SHOWN, SEE NOTE": there has to be one
            out.append(f"{who}: not_shown names {len(listed)} part(s), "
                       "whose table row reads \"NOT SHOWN, SEE NOTE\" — "
                       "the sheet carries no fab_notes to read")
    sides = asm.get("balloon_sides")
    if sides is not None:
        if isinstance(sides, str):
            if sides not in draw.BALLOON_SIDE_MODES:
                out.append(f"{who}: balloon_sides {sides!r} (want "
                           + ", ".join(draw.BALLOON_SIDE_MODES) + ")")
        elif isinstance(sides, dict):
            bad = [k for k in sides if k not in ("left", "right")]
            if bad:
                out.append(f"{who}: balloon_sides names no such column: "
                           f"{', '.join(map(str, bad))} (want left, right)")
            # a P.NO. is written here as the parts list writes it, "07",
            # and the balloon on the sheet reads "7": both spellings name
            # that part, on this side and in the fan (issue #50)
            by_shown = {draw.disp_no(i): i for i in shown}
            seen = set()
            for side in ("left", "right"):
                for pid in sides.get(side) or []:
                    drawn = draw.disp_no(pid)
                    if drawn not in by_shown:
                        out.append(f"{who}: balloon_sides.{side} names no "
                                   f"such {noun}: {pid}")
                    elif drawn in seen:
                        out.append(f"{who}: balloon_sides puts {noun} "
                                   f"{by_shown[drawn]} on both columns")
                    seen.add(drawn)
        else:
            out.append(f"{who}: balloon_sides {sides!r} (want "
                       + ", ".join(draw.BALLOON_SIDE_MODES)
                       + ", or an object naming the parts per column)")
    ed = asm.get("extent_dims")
    if ed is not None and not isinstance(ed, (str, dict)):
        out.append(f"{who}: extent_dims {ed!r} (want front, section, none "
                   "or an object)")
    elif ed is not None:
        spec = {"view": ed} if isinstance(ed, str) else dict(ed)
        view = spec.get("view") or "front"
        if view not in ("front", "section", "none"):
            out.append(f"{who}: extent_dims.view {view!r} (want front, "
                       "section or none)")
        elif view == "section" and "section" not in have:
            out.append(f"{who}: extent_dims names the section view, which "
                       "this sheet does not draw")
        bad = [w for w in (spec.get("which") or ()) if w not in ("w", "h")]
        if bad:
            out.append(f"{who}: extent_dims.which {bad} (want w and/or h)")
        if spec.get("width_side") not in (None, "top", "bottom"):
            out.append(f"{who}: extent_dims.width_side "
                       f"{spec['width_side']!r} (want top or bottom)")
        if spec.get("height_side") not in (None, "left", "right"):
            out.append(f"{who}: extent_dims.height_side "
                       f"{spec['height_side']!r} (want left or right)")
    table = asm.get("parts_table") or {}
    if table.get("group_by", "none") not in ("none", "sub_assembly"):
        out.append(f"{who}: parts_table.group_by "
                   f"{table.get('group_by')!r} (want none or sub_assembly)")
    return out


def variants_problems(part: dict, who: str) -> list[str]:
    """A tabulated drawing the sheet can draw (issue #11): one letter, one
    dimension carrying it, a column for it in the table, and every row
    filled. A letter nobody can look up, or a row missing its value, is a
    sheet the vendor cannot build from."""
    spec = part.get("variants") or {}
    if not spec:
        return []
    out = []
    letter = str(spec.get("letter", ""))
    if len(letter) != 1 or not letter.isalpha():
        out.append(f"{who}: variants.letter {letter!r} must be one letter")
    dim = spec.get("dim")
    if not isinstance(dim, dict):
        out.append(f"{who}: variants needs a dim {{view, orient, a, b}} — "
                   "the dimension the letter stands on")
    else:
        for key in ("a", "b"):
            pt = dim.get(key)
            if not (isinstance(pt, (list, tuple)) and len(pt) == 2
                    and all(isinstance(v, (int, float)) for v in pt)):
                out.append(f"{who}: variants.dim.{key} must be [x, y] in "
                           "the view's own coordinates")
        if dim.get("orient", "h") not in ("h", "v"):
            out.append(f"{who}: variants.dim.orient "
                       f"{dim.get('orient')!r} (want h or v)")
        if dim.get("side") is not None and \
                dim["side"] not in ("top", "bottom", "left", "right"):
            out.append(f"{who}: variants.dim.side {dim['side']!r}")
    cols = [str(c) for c in spec.get("columns") or []]
    rows = spec.get("rows") or []
    if not cols:
        out.append(f"{who}: variants.columns is empty — the table has to "
                   f"say what its values are (e.g. MARK, {letter or 'T'}, "
                   "QTY)")
    elif letter and letter not in cols:
        out.append(f"{who}: the table has no {letter!r} column, so nothing "
                   f"gives {letter!r} a value (columns: {', '.join(cols)})")
    if not rows:
        out.append(f"{who}: variants.rows is empty — a tabulated drawing "
                   "with no variants is a plain sheet")
    for i, row in enumerate(rows, start=1):
        if not isinstance(row, (list, tuple)) or len(row) != len(cols):
            out.append(f"{who}: variants row {i} has {len(row)} values for "
                       f"{len(cols)} columns")
    return out


def thread_problems(part: dict, who: str, bbox=None) -> list[str]:
    """A thread the sheet can draw (issue #12): the crest must be bigger
    than the root — for a tapped hole that means the thread is wider than
    its tap drill — and the threaded length must be a real span inside the
    part, not a stray coordinate.

    The thread-end line is drawn where the usable thread stops: span[0] by
    convention, or `end_at` when the span reads the other way round (issue
    #16). A coordinate outside the threaded span would put that line
    somewhere the thread is not, so it is checked here."""
    out = []
    for t in part.get("threads") or []:
        kind = str(t.get("kind", "external"))
        if kind not in ("external", "internal"):
            out.append(f"{who}: thread kind {kind!r} (want external or "
                       "internal)")
        try:
            major, minor = float(t["major"]), float(t["minor"])
            a, b = sorted(float(v) for v in t["span"])
        except (KeyError, TypeError, ValueError):
            out.append(f"{who}: a thread needs major, minor and "
                       "span [start, end]")
            continue
        if not minor > 0 or not major > minor:
            what = ("tap drill" if kind == "internal" else "root")
            out.append(f"{who}: thread major {major:g} must be bigger than "
                       f"its {what} {minor:g}")
        if b - a <= 0:
            out.append(f"{who}: thread span {t['span']} has no length")
        elif bbox is not None:
            # the span is along the axis in the view's own coordinates, so
            # it can only be as long as the part is
            longest = max(bbox)
            if b - a > longest + 0.001:
                out.append(f"{who}: thread span {t['span']} is longer "
                           f"({b - a:g}) than the part ({longest:g})")
        if t.get("end_at") is not None:
            try:
                e = float(t["end_at"])
            except (TypeError, ValueError):
                out.append(f"{who}: thread end_at {t['end_at']!r} is not a "
                           "coordinate")
            else:
                if not a - 0.001 <= e <= b + 0.001:
                    out.append(f"{who}: thread end_at {e:g} is outside the "
                               f"threaded span {t['span']} — the thread-end "
                               "line would be drawn where the thread is not")
        if kind == "internal":
            for spec in t.get("circles") or []:
                cen = spec.get("center")
                if not (isinstance(cen, (list, tuple)) and len(cen) == 2):
                    out.append(f"{who}: thread circles need a "
                               "center [x, y] in the view's coordinates")
    return out


def set_problems(m: dict) -> list[str]:
    """A drawing SET: the general arrangement's items, and the further
    assembly sheets the manifest draws (issue #46).

    A product with several sub-assemblies is a GA — the whole thing,
    listed and ballooned by sub-assembly, each item one document with its
    own drawing number and quantity — plus one sheet per sub-assembly, at
    its own scale and with a cut plane chosen to show its own small
    parts. Each entry names the document it draws AND the analysis
    /analyse wrote for that document, because a sub-assembly's cut plane
    and scale are read from its own bbox, which the top assembly's
    analysis does not carry."""
    import draw
    out = []
    asm = m.get("assembly_sheet") or {}
    mode = draw.item_mode(asm)
    subs = draw.sub_sheets(m)
    if mode not in draw.ITEM_MODES:
        out.append(f"assembly_sheet: items {asm.get('items')!r} (want "
                   + ", ".join(draw.ITEM_MODES) + ")")
    if mode == "sub_assembly" and not subs:
        out.append("assembly_sheet: items \"sub_assembly\" lists and "
                   "balloons one item per sub_assembly_sheets entry, and "
                   "the manifest has none")
    seen_items, seen_drg = set(), {asm.get("drg_no")} if asm else set()
    for i, spec in enumerate(subs):
        who = f"sub_assembly_sheets[{i}]"
        doc = str(spec.get("document") or "")
        if not doc:
            out.append(f"{who}: no document — name the assembly file this "
                       "sheet draws, as /analyse names one")
        else:
            path = Path(draw.sub_document(m, spec))
            if not path.exists():
                out.append(f"{who}: document {doc!r} is not there ({path})")
        want = spec.get("analysis")
        if not want:
            out.append(f"{who}: no analysis — a sub-assembly's cut plane "
                       "and scale are read from ITS OWN bbox, so run "
                       f"/analyse <dir> {Path(doc).name or '<file>'} --out "
                       "<name> and name the copy it writes")
        elif not analysis_for(spec).exists():
            out.append(f"{who}: analysis {want!r} is not there "
                       f"({analysis_for(spec)})")
        for key in ("drg_no", "description"):
            if not str(spec.get(key) or "").strip():
                out.append(f"{who}: no {key} — this sheet is a drawing of "
                           "its own and needs one")
        drg = spec.get("drg_no")
        if drg in seen_drg:
            out.append(f"{who}: drg_no {drg!r} is already another sheet's "
                       "in this set")
        seen_drg.add(drg)
        item = str(spec.get("item") or "")
        if mode == "sub_assembly":
            if not item:
                out.append(f"{who}: no item — on a general arrangement "
                           "ballooned by sub-assembly this entry is one "
                           "item and needs its own number")
            elif item in seen_items:
                out.append(f"{who}: item {item!r} is already another "
                           "entry's")
            seen_items.add(item)
        out += assembly_sheet_problems(m, spec, who)
    return out


def titleblock_problems(m: dict) -> list[str]:
    """A title-block field the sheet fills that its CELL cannot hold
    (issue #80): a three-line description in a DESCRIPTION cell that
    holds three lines with its heading printed over the row below, and
    both checks passed. Read as the sheet will print it — the field's own
    words, in the cell the template's rules draw round it, stepped down
    to the floor the sheet may step it to — on every sheet of the set,
    in its own paper's title block."""
    import draw
    out = []
    sheets = [(p.get("file") or p.get("part_id"), p)
              for p in m.get("parts", []) if p.get("sheet", True)]
    asm = m.get("assembly_sheet") or {}
    if asm and asm.get("enabled", True):
        sheets.append(("assembly_sheet", asm))
    for i, spec in enumerate(m.get("sub_assembly_sheets") or []):
        if isinstance(spec, dict):
            sheets.append((f"sub_assembly_sheets[{i}]", spec))
    for spec in diagram.sheets(m):
        sheets.append((f"diagram sheet {spec.get('drg_no', '?')}", spec))
    for spec in render.sheets(m):
        sheets.append((f"render sheet {spec.get('drg_no', '?')}", spec))
    for who, spec in sheets:
        if not (spec.get("description") or spec.get("drg_no")):
            continue
        tpl, problem = draw.sheet_template(m, spec)
        if problem:
            continue                           # paper_problems says so
        try:
            path = mw.resolve_template(tpl) if tpl else None
            recs = mw.parse_template(path)
        except Exception:                      # noqa: BLE001 — reported
            continue
        sheet = dict(spec, scale=spec.get("scale") or "1:1",
                     description=str(spec.get("description") or ""),
                     drg_no=str(spec.get("drg_no") or ""))
        reps = draw.titleblock_replacements(m, sheet)
        rules = mw.template_rules(recs)
        for r in recs:
            if r.kind != "MTEXT":
                continue
            plain = (r.content or "").replace("\\n", "\n") \
                .replace("\\\\", "\\")
            new = reps.get(plain)
            if not new or new == plain:
                continue
            cell = mw.field_cell(rules, r.nums[0], r.nums[1])
            _h, prob = mw.field_fit(r, new, cell)
            if prob:
                out.append(f"{who}: {prob}")
    return out


def paper_problems(m: dict) -> list[str]:
    """Per-sheet paper (issue #10): the paper must be one the harness is
    measured for, and the manifest must name a template for it — a sheet
    drawn on another paper's title block is a sheet with the wrong frame.
    """
    import draw
    out = []
    for key, path in (m.get("templates") or {}).items():
        out += [f"templates.{key}: {p}" for p in mw.template_problems(path)]
    sheets = [(p.get("file") or p.get("part_id"), p) for p in m.get("parts", [])
              if p.get("sheet", True)]
    asm = m.get("assembly_sheet") or {}
    if asm and asm.get("enabled", True):
        sheets.append(("assembly_sheet", asm))
    for i, spec in enumerate(m.get("sub_assembly_sheets") or []):
        sheets.append((f"sub_assembly_sheets[{i}] "
                       f"({spec.get('drg_no', '?')})", spec))
    # a DIAGRAM sheet asks for its paper the same way (issue #63) — it is a
    # sheet of the set and prints on the set's own title block
    for spec in diagram.sheets(m):
        sheets.append((f"diagram sheet {spec.get('drg_no', '?')}", spec))
    for spec in render.sheets(m):
        sheets.append((f"render sheet {spec.get('drg_no', '?')}", spec))
    for who, spec in sheets:
        want = draw.sheet_paper(spec)
        if want is None:
            continue
        if want not in mw.PAPER_PAINTABLE:
            out.append(f"{who}: paper {spec.get('paper')!r} is not one the "
                       "harness is measured for (A4/A3/A2, portrait or "
                       "landscape)")
            continue
        _, problem = draw.sheet_template(m, spec)
        if problem:
            out.append(f"{who}: {problem}")
    return out


# Manifest keys whose value is a PATH or a name of something in the
# model, not words the sheet prints: a file, a template, an analysis, the
# document a sub-assembly sheet draws, the object a flat pattern comes
# from. A character the font cannot draw matters only where the font has
# to draw it, and a folder is nobody's business but the filesystem's.
NOT_DRAWN_KEYS = frozenset({
    "file", "files", "template", "templates", "analysis", "model_dir",
    "assembly_file", "deliver_to", "document", "object", "png", "logo",
    "project_feature", "value_waivers", "layout_waivers",
})


def glyph_problems(m: dict, who: str = "manifest") -> list[str]:
    """Every stated string the sheet's own font cannot draw (issue #69).

    A character with no glyph is drawn as NOTHING — the pen advances a
    full cell and moves on — so "CONCEPT <en dash> NOT FOR MANUFACTURE"
    printed as "CONCEPT   NOT FOR MANUFACTURE" while every check passed:
    the text in the file was right and only the paper was wrong. The
    value check catches it on the drawn sheet; this catches it at the
    lock, where the words were typed and can still be changed.

    Every string in the manifest is read, whatever states it — a
    callout, a note, a cell, a diagram's label, a title block — because
    a sheet prints what the manifest says and a key-by-key list would
    miss the next one added. What is NOT read is a path or a model
    name (NOT_DRAWN_KEYS): nothing draws those."""
    out = []

    def walk(node, where: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                if str(k) in NOT_DRAWN_KEYS:
                    continue
                walk(v, f"{where}.{k}" if where else str(k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{where}[{i}]")
        elif isinstance(node, str):
            # the text as the SHEET draws it — the manifest spells a
            # symbol with its control code and MusaCAD draws the glyph
            # (issue #54), so "%%c40" needs a glyph for the diameter
            # sign and none for the three characters written
            line = stroke_font.problem(node, f"{who} {where}",
                                       mw.substitute_text(node))
            if line:
                out.append(line)

    walk(m, "")
    return out


def quantity_problems(m: dict) -> list[str]:
    """Every part's QTY is what the model uses it (issue #9).

    The parts table counts from `part_usage`, so a manifest quantity that
    has drifted from the model would state one number in the balloon's row
    and another everywhere else. Reported at the lock, where it can still
    be put right."""
    src = _analysis_src(m)
    if not src.exists():
        return []
    usage = (read_json(src).get("assembly") or {}).get("part_usage") or {}
    if not usage:
        return []
    out = []
    for part in m.get("parts", []):
        used = (usage.get(part.get("file")) or {}).get("qty")
        if used is not None and part.get("qty") != used:
            out.append(f"{part.get('file')}: qty {part.get('qty')} but the "
                       f"assembly uses it {used} time"
                       f"{'s' if used != 1 else ''}")
    return out


def thin_feature_problems(m: dict) -> list[str]:
    """Re-run the thin-feature check at the scale the manifest actually
    draws each part at (issue #4).

    /judge reported it with whatever scale was known then; the lock is the
    moment the choice becomes final, so it is checked again here. A part
    still too thin at its chosen scale does not lock unless the user has
    waived it — and one whose scale was raised enough needs no waiver at
    all, because there is nothing left to warn about.
    """
    src = _analysis_src(m)
    if not src.exists():
        return []
    bodies = {p["file"]: p["bodies"][0] for p in read_json(src).get("parts", [])
              if p.get("bodies")}
    out = []
    # the scale of the sheet each part is DRAWN on — its own, or, for a
    # part with no sheet of its own, that of the sibling sheet whose DRG
    # NO. it carries. /judge resolves it the same way (issue #8).
    scales = judge.sheet_scales(m.get("parts", []))
    for part in m.get("parts", []):
        body = bodies.get(part.get("file"))
        sc = scales.get(part.get("file"))
        if body is None or sc is None:
            continue
        msg = judge.thin_feature_finding(body["bbox_size"], sc, "sheet scale")
        if msg and not any("thinnest extent" in str(w)
                           for w in part.get("waivers", [])):
            out.append(f"{part.get('file')}: {msg}; raise the scale or "
                       "record a waiver")
    return out


def lock(draft_path: Path) -> None:
    m = read_json(draft_path)
    problems = []
    src = _analysis_src(m)
    bboxes = {p["file"]: p["bodies"][0]["bbox_size"]
              for p in (read_json(src).get("parts", []) if src.exists()
                        else []) if p.get("bodies")}
    if m.get("drg_no_prefix") in (None, "", "TBD"):
        problems.append("drg_no_prefix undecided")
    if m.get("project") in (None, "", "TBD"):
        problems.append("project undecided")
    for part in m.get("parts", []):
        missing = REQUIRED_PART_KEYS - set(part)
        if missing:
            problems.append(f"{part.get('file')}: missing {sorted(missing)}")
        for key in ("drg_no", "material"):
            if str(part.get(key, "")).startswith("TBD"):
                problems.append(f"{part.get('file')}: {key} undecided")
        if not part.get("sheet", True):
            # bought-out: a parts-table row and a balloon, never a sheet, so
            # the view/section/scale decisions simply do not apply.
            continue
        if part.get("front_view") not in ("+X", "-X", "+Y", "-Y", "+Z", "-Z"):
            problems.append(f"{part.get('file')}: bad front_view")
        sec = part.get("section", {})
        if sec.get("enabled") and sec.get("projection", "below") not in \
                ("below", "right", "left"):
            problems.append(f"{part.get('file')}: bad section.projection "
                            f"{sec.get('projection')!r}")
        problems += half_problems(sec, part.get("file"))
        if part.get("aux_view") is not None:
            if sec.get("enabled"):
                problems.append(f"{part.get('file')}: aux_view and section "
                                "are mutually exclusive")
            if part["aux_view"] not in ("+X", "-X", "+Y", "-Y", "+Z", "-Z"):
                problems.append(f"{part.get('file')}: bad aux_view")
        fp = part.get("flat_pattern") or {}
        if fp.get("enabled"):
            if sec.get("enabled") or part.get("aux_view"):
                problems.append(f"{part.get('file')}: flat_pattern excludes "
                                "section and aux_view (two views per sheet)")
            if not fp.get("object"):
                problems.append(f"{part.get('file')}: flat_pattern.object "
                                "undecided")
            if fp.get("view") not in ("+X", "-X", "+Y", "-Y", "+Z", "-Z"):
                problems.append(f"{part.get('file')}: bad flat_pattern.view")
            if not fp.get("bends"):
                problems.append(f"{part.get('file')}: flat_pattern has no "
                                "bends — a blank with no bend table is just "
                                "a flat part; use a plain two-view sheet")
        num_den = str(part.get("scale", "")).split(":")
        if len(num_den) != 2 or not all(s.strip().isdigit() for s in num_den):
            problems.append(f"{part.get('file')}: bad scale "
                            f"{part.get('scale')!r} (want N:D)")
        problems += detail_problems(part)
        problems += suppress_problems(part, str(part.get("file")))
        problems += location_dim_problems(part, str(part.get("file")))
        for i, co in enumerate(part.get("callouts") or []):
            problems += callout_side_problems(
                co, f"{part.get('file')}: callout {i + 1}")
        problems += zone_problems(part, str(part.get("file")))
        problems += reference_problems(part, str(part.get("file")))
        problems += cell_problems(part, str(part.get("file")))
        problems += gdt_problems(part, str(part.get("file")))
        problems += thread_problems(part, str(part.get("file")),
                                    bboxes.get(part.get("file")))
        problems += variants_problems(part, str(part.get("file")))
    problems += thin_feature_problems(m)
    problems += quantity_problems(m)
    problems += paper_problems(m)
    problems += titleblock_problems(m)
    problems += glyph_problems(m)
    problems += assembly_sheet_problems(m)
    problems += set_problems(m)
    problems += diagram.problems(m)
    problems += render.problems(m)
    if m.get("template"):
        problems += mw.template_problems(m["template"])
    asm = m.get("assembly_sheet") or {}
    if asm and asm.get("enabled", True) and \
            str(asm.get("drg_no", "TBD")).startswith("TBD"):
        problems.append("assembly_sheet.drg_no undecided")
    if problems:
        die("cannot lock:\n  - " + "\n  - ".join(problems))
    m["locked"] = True
    m["locked_at"] = datetime.now().isoformat(timespec="seconds")
    out = MANIFESTS_DIR / "manifest.json"
    write_json(out, m)
    parts = m.get("parts") or []
    drawn = [p for p in parts if p.get("sheet", True)]
    bought = len(parts) - len(drawn)
    kinds = []
    if drawn:
        kinds.append(f"{len(drawn)} part sheets")
    if asm and asm.get("enabled", True):
        kinds.append("1 assembly sheet")
    if m.get("sub_assembly_sheets"):
        kinds.append(f"{len(m['sub_assembly_sheets'])} sub-assembly sheets")
    if diagram.sheets(m):
        kinds.append(f"{len(diagram.sheets(m))} diagram sheets")
    if render.sheets(m):
        kinds.append(f"{len(render.sheets(m))} render sheets")
    print(f"LOCKED -> {out}  ({' + '.join(kinds) or 'nothing'}"
          + (f"; {bought} bought-out, parts-table only)" if bought else ")"))


def glyphs(path: Path) -> None:
    """`manifest.py glyphs <manifest.json>` — every stated string the
    sheet's own font cannot draw, without drawing anything (issue #69).
    The lock runs the same check; this is for a manifest in the making,
    or one written by hand."""
    problems = glyph_problems(read_json(path), str(path))
    for line in problems:
        print(line)
    if problems:
        die(f"{len(problems)} text(s) the sheet's font cannot draw")
    print(f"{path}: every stated character is one the sheet can draw")


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] not in ("propose", "lock", "glyphs"):
        die("usage: manifest.py propose | lock <draft.json> | "
            "glyphs <manifest.json>")
    if sys.argv[1] == "propose":
        propose()
    elif sys.argv[1] == "glyphs":
        if len(sys.argv) < 3:
            die("usage: manifest.py glyphs <manifest.json>")
        glyphs(Path(sys.argv[2]))
    else:
        if len(sys.argv) < 3:
            die("usage: manifest.py lock <draft.json>")
        lock(Path(sys.argv[2]))


if __name__ == "__main__":
    main()
