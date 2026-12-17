# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A RENDER SHEET: a 3D picture as a sheet of its own (issue #83).

A concept or review package often leads with pictures of how an assembly
works, on the same title block and in the same print set as its
drawings. A render sheet is one: the project's title block and paper,
SCALE reading NTS (a picture has no scale), one or more SCENES side by
side, each a rendered view of one or more model documents with every
part told apart by its own colour — and the value and layout checks over
whatever text the sheet carries.

THE SCENE FORMAT (all of it stated in the manifest; nothing is code):

    "render_sheets": [{
      "drg_no": "RES-XX-REN-01", "description": "...", "paper": "A3L",
      "sheet_of": [1, 2],                       # optional, as #79
      "title": "HOW THE PLUG GOES TOGETHER",    # optional heading
      "fab_notes": ["..."],                     # optional notes
      "box": "band" | "column",                 # optional: where the
                                   # pictures go; left out, where they
                                   # print biggest
      "scenes": [{
        "caption": "ASSEMBLED",                 # optional, under the picture
        "models": [                             # one or more documents
          {"id": "A", "document": "plug.FCStd", "offset": [0, 0, 0]},
          {"id": "B", "document": "guard.FCStd", "offset": [150, 0, 0]}],
        "camera": {"view": "iso"} | {"azimuth": -30, "elevation": 20},
                                   # + optional "zoom" (1 = fit)
        "default": {"colour": "#9aa4b0", "opacity": 1.0},
        "colours": [                            # first match wins
          {"part": "lid", "colour": "#d04a2a"},           # part file stem
          {"instance": "GUARD*", "colour": "steel",       # path or label,
           "opacity": 0.25},                              # glob allowed
          {"model": "B", "colour": "#3a7bd5"}]
      }]
    }]

A part is matched by its FILE (`part`: the file name with or without
`.FCStd`), by its INSTANCE (`instance`: the instance path "SUB1/PIN" or
its label, `*` and `?` allowed), or by the MODEL it belongs to (`model`:
the id the scene gave that model). The first entry that matches a part
gives it its colour and its opacity; a part nothing matches takes the
scene's `default`. Opacity is 0..1: 0.25 is a see-through guard.

The CAMERA looks at the scene's centre. A named `view` is one of iso,
front, back, left, right, top and bottom, in FreeCAD's own sense (Z up;
"front" looks along +Y, from -Y); `azimuth` is measured in the XY plane
from +X towards +Y and `elevation` up from it, both in degrees, giving
the direction the camera stands in from the centre. The projection is
parallel, so a picture has no perspective a reader could mistake for a
dimension, and the scene is framed to FIT its box; `zoom` above 1 goes
in closer, below 1 stands back.

Scenes stand SIDE BY SIDE, one box each, the same height, each with its
caption under it, in one of two places (issue #90): the full-width BAND
above the title block, or the COLUMN beside it, the sheet's whole height
— on a paper whose title block leaves one. src/shaded.py picks the place
the scenes print biggest in, from their own bounds and cameras, unless
the sheet states `box`, and records it with the pictures, so the sheet is
laid out round the same boxes. Each picture is rendered at exactly the
shape of its box and is never stretched or letterboxed.

This module is the format and its geometry: it knows neither FreeCAD nor
the plotter, which is what keeps it testable without either.
"""

from __future__ import annotations

import fnmatch
import math
import re
from pathlib import Path

import musa_writer as mw

# ---------------------------------------------------------- constants

VIEWS = {                      # (azimuth, elevation) in degrees, FreeCAD's
    "iso": (-45.0, math.degrees(math.atan(1.0 / math.sqrt(2.0)))),
    "front": (-90.0, 0.0), "back": (90.0, 0.0),
    "right": (0.0, 0.0), "left": (180.0, 0.0),
    "top": (-90.0, 90.0), "bottom": (-90.0, -90.0),
}
COLOURS = {                    # the few names a manifest may use
    "grey": "#9aa4b0", "gray": "#9aa4b0", "steel": "#8f98a3",
    "aluminium": "#c8ccd0", "aluminum": "#c8ccd0", "black": "#2b2b2b",
    "white": "#f2f2f2", "red": "#c8352a", "orange": "#e07b24",
    "yellow": "#e6c229", "green": "#3f9a4a", "blue": "#3a6fc4",
    "copper": "#b8733a", "brass": "#c9a43b", "rubber": "#3a3a3a",
}
DEFAULT_COLOUR = "#9aa4b0"
CUT_COLOUR = "#f1b0a8"          # a cutaway's cut faces (issue #85): the
                                # pale red a sectioned face is shaded
MATCH_KEYS = ("part", "instance", "model")

TITLE_MM = 5.0             # the sheet's own heading
MARKING_MM = 5.0           # a sheet-wide marking, boxed (issue #86)
LABEL_MM = 3.0             # a label on a picture (issue #86)
CAPTION_MM = 3.5           # a scene's caption, under its picture
GAP_MM = 8.0               # between two pictures side by side
BAND_PAD_MM = 3.0          # between a picture and its caption
NOTE_MM = 2.5              # the notes' own text height
PX_PER_MM = 8.0            # the render's pixels per printed millimetre
FILL = 0.86                # the scene's longest side / its box


# ------------------------------------------------------------- the format

def sheets(m: dict) -> list[dict]:
    """The manifest's render sheets, each normalised, in manifest order.
    An entry may be switched off with `"enabled": false`."""
    out = []
    for raw in m.get("render_sheets") or []:
        if not isinstance(raw, dict) or not raw.get("enabled", True):
            continue
        s = dict(raw)
        s["kind"] = "render"
        s["scenes"] = [scene(sc) for sc in raw.get("scenes") or []
                       if isinstance(sc, dict)]
        out.append(s)
    return out


def scene(raw: dict) -> dict:
    """One scene, normalised: every key a scene may state, with its
    default. What a later issue adds to a scene (labels, explode, cut)
    is carried through untouched."""
    s = dict(raw)
    s["caption"] = str(raw.get("caption") or "")
    models = []
    for i, md in enumerate(raw.get("models") or []):
        if not isinstance(md, dict):
            continue
        models.append({"id": str(md.get("id") or chr(ord("A") + i)),
                       "document": str(md.get("document") or ""),
                       "offset": [float(v) for v in
                                  (md.get("offset") or [0, 0, 0])][:3]})
    s["models"] = models
    s["camera"] = camera(raw.get("camera") or {})
    d = raw.get("default") or {}
    s["default"] = {"colour": colour_hex(d.get("colour", DEFAULT_COLOUR))
                    or DEFAULT_COLOUR,
                    "opacity": float(d.get("opacity", 1.0))}
    s["colours"] = [dict(c) for c in raw.get("colours") or []
                    if isinstance(c, dict)]
    s["labels"] = [label(lb) for lb in raw.get("labels") or []
                   if isinstance(lb, dict)]
    # AN EXPLODED VIEW (issue #84): parts moved apart along the way they
    # go together, and arrows showing that way
    s["explode"] = [dict(e) for e in raw.get("explode") or []
                    if isinstance(e, dict)]
    s["arrows"] = [dict(a) for a in raw.get("arrows") or []
                   if isinstance(a, dict)]
    # A CUTAWAY (issue #85): one plane takes half away, two a quarter
    c = raw.get("cut")
    if isinstance(c, dict) and c.get("planes"):
        s["cut"] = {"planes": [{"point": [float(v) for v in p["point"]],
                                "normal": [float(v) for v in p["normal"]]}
                               for p in c["planes"]],
                    "not_cut": [dict(e) for e in c.get("not_cut") or []
                                if isinstance(e, dict)],
                    "colour": colour_hex(c.get("colour", CUT_COLOUR))
                    or CUT_COLOUR}
    else:
        s.pop("cut", None)
    return s


def kept_whole(sc: dict, inst: dict) -> bool:
    """Whether a cutaway leaves this part instance WHOLE (issue #85): a
    pin, a screw, a shaft — what a drawn section does not cut along its
    length either (`not_cut`)."""
    c = sc.get("cut") or {}
    return any(matches(e, inst) for e in c.get("not_cut") or [])


def explode_shift(sc: dict, inst: dict) -> tuple:
    """How far this part instance is moved in the exploded view: the
    offset of the first `explode` entry that names it, else none."""
    for e in sc.get("explode") or []:
        if matches(e, inst):
            off = [float(v) for v in (e.get("offset") or [0, 0, 0])][:3]
            return tuple(off + [0.0] * (3 - len(off)))
    return (0.0, 0.0, 0.0)


def label(raw: dict) -> dict:
    """A label on a picture (issue #86): its words and what it points at
    — a 3D point (`at`, model millimetres) or a part, named as a colours
    entry names one (`instance`, `part`, `model`), at that part's
    VISIBLE centroid."""
    out = {"text": str(raw.get("text") or "")}
    if raw.get("at") is not None:
        out["at"] = [float(v) for v in raw["at"]][:3]
    for k in MATCH_KEYS:
        if k in raw:
            out[k] = raw[k]
    return out


def camera(raw: dict) -> dict:
    """(azimuth, elevation, zoom) from a named view or stated angles."""
    view = str(raw.get("view") or "")
    if view in VIEWS:
        az, el = VIEWS[view]
    else:
        az, el = VIEWS["iso"]
    if raw.get("azimuth") is not None:
        az = float(raw["azimuth"])
    if raw.get("elevation") is not None:
        el = float(raw["elevation"])
    return {"view": view or ("iso" if raw.get("azimuth") is None
                             and raw.get("elevation") is None else ""),
            "azimuth": az, "elevation": el,
            "zoom": float(raw.get("zoom", 1.0))}


def camera_vectors(cam: dict):
    """(direction from the centre to the camera, view-up), both unit
    vectors, Z up — and Y up where the camera looks straight down or up,
    as FreeCAD's own top and bottom views have it."""
    az, el = math.radians(cam["azimuth"]), math.radians(cam["elevation"])
    d = (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az),
         math.sin(el))
    if abs(cam["elevation"]) > 89.9:
        # straight down or up: the view-up is the direction the camera
        # would have faced at the horizon
        # (from the front: the top view has +Y up and the bottom view
        # -Y, X to the right in both)
        sgn = -1.0 if cam["elevation"] > 0 else 1.0
        up = (round(sgn * math.cos(az), 12), round(sgn * math.sin(az), 12),
              0.0)
    else:
        up = (0.0, 0.0, 1.0)
    return d, up


def colour_hex(value):
    """'#rrggbb' for a hex colour or a name this module knows, else
    None."""
    v = str(value or "").strip().lower()
    if v in COLOURS:
        return COLOURS[v]
    if re.fullmatch(r"#[0-9a-f]{6}", v):
        return v
    if re.fullmatch(r"#[0-9a-f]{3}", v):
        return "#" + "".join(ch * 2 for ch in v[1:])
    return None


def matches(entry: dict, inst: dict) -> bool:
    """Whether a colours entry names this part instance.

    `inst` is {"path", "label", "file", "model"} as the export lists it."""
    if "part" in entry:
        stem = Path(str(inst.get("file") or "")).stem
        want = Path(str(entry["part"])).stem
        if stem.lower() != want.lower():
            return False
    if "instance" in entry:
        pat = str(entry["instance"])
        if not (fnmatch.fnmatchcase(str(inst.get("path", "")), pat)
                or fnmatch.fnmatchcase(str(inst.get("label", "")), pat)):
            return False
    if "model" in entry:
        if str(entry["model"]) != str(inst.get("model", "")):
            return False
    return any(k in entry for k in MATCH_KEYS)


def look(sc: dict, inst: dict) -> dict:
    """The colour and opacity this part instance is drawn in: the first
    colours entry that names it, else the scene's default. A CUT FACE of
    a cutaway (issue #85) is the cut's own colour, solid, whatever the
    part's: it is the one thing on the picture that shows where the
    material was taken away."""
    if inst.get("cut_face"):
        return {"colour": (sc.get("cut") or {}).get("colour", CUT_COLOUR),
                "opacity": 1.0}
    for e in sc.get("colours") or []:
        if matches(e, inst):
            col = colour_hex(e.get("colour")) or sc["default"]["colour"]
            op = float(e.get("opacity", sc["default"]["opacity"]))
            return {"colour": col, "opacity": op}
    return dict(sc["default"])


def document_path(m: dict, doc: str) -> Path:
    """A model document as the manifest names it: absolute, or relative
    to the manifest's model_dir."""
    p = Path(doc)
    if not p.is_absolute():
        p = Path(str(m.get("model_dir") or ".")) / p
    return p


def stem(spec: dict, k: int) -> str:
    """The file stem a scene's render is written under — the sheet's own
    number, its sheet if it is one of several, and the scene."""
    of = spec.get("sheet_of")
    sh = f"_SH{int(of[0])}" if isinstance(of, (list, tuple)) and \
        len(of) == 2 and int(of[1]) > 1 else ""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(spec.get("drg_no") or "R"))
    return f"{safe}{sh}_scene{k + 1}"


# ---------------------------------------------------------- the layout

# WHERE THE PICTURES GO (issue #90): the full-width band above the title
# block, or the column beside it, from the sheet's bottom border to its
# top one. A scene about as wide as it is tall, or taller, prints up to
# twice the size in the column, and a wide one in the band.
BOXES = ("band", "column")
BOX_GAIN = 1.05            # how much bigger a picture has to print in the
                           # column before the sheet leaves the band


def printed_scale(sc: dict, bounds, box) -> float:
    """How large a scene prints in this box: sheet units to the model
    millimetre, through the scene's own camera."""
    w, h = box[2] - box[0], box[3] - box[1]
    return h / (2.0 * frame(sc["camera"], bounds, w / h)["scale"])


def best_box(spec: dict, bounds: list, geoms: dict) -> str:
    """Which of the places this sheet offers prints its scenes biggest
    (issue #90). `geoms` maps each name in BOXES the sheet has room for to
    its layout, `bounds` are the scenes' own, in order. Over several
    scenes it is the gain of them together that counts, and a gain under
    BOX_GAIN keeps the band, so a wide scene stays where it always was."""
    if "column" not in geoms:
        return "band"
    if "band" not in geoms:
        return "column"
    gain = 1.0
    for k, (sc, b) in enumerate(zip(spec["scenes"], bounds)):
        gain *= (printed_scale(sc, b, geoms["column"]["boxes"][k][0])
                 / printed_scale(sc, b, geoms["band"]["boxes"][k][0]))
    return "column" if gain ** (1.0 / max(len(bounds), 1)) > BOX_GAIN \
        else "band"


def layout(spec: dict, area, u, notes_h=0.0):
    """Where each scene's picture goes: [(box, caption anchor)], plus the
    title's anchor, or (None, problem).

    The title stands at the top of the drawing area; the pictures share
    one row under it, the same height, the width shared out evenly; each
    caption stands centred under its own picture; `notes_h` is kept free
    at the bottom for the notes."""
    ax0, ay0, ax1, ay1 = area
    pad = u(BAND_PAD_MM)
    top = ay1 - pad
    title_at = marking_at = None
    if str(spec.get("marking") or "").strip():
        # boxed, at the very top, where nobody can miss it (issue #86)
        mh = u(MARKING_MM)
        marking_at = ((ax0 + ax1) / 2.0, top - pad)
        top -= mh * mw.MTEXT_LINE_SPACING + 3 * pad
    if str(spec.get("title") or "").strip():
        th = u(TITLE_MM)
        title_at = ((ax0 + ax1) / 2.0, top)
        top -= th * mw.MTEXT_LINE_SPACING + pad
    scenes = spec.get("scenes") or []
    n = max(len(scenes), 1)
    cap = u(CAPTION_MM) * mw.MTEXT_LINE_SPACING \
        if any(sc.get("caption") for sc in scenes) else 0.0
    bottom = ay0 + pad + notes_h + (cap + pad if cap else 0.0)
    gap = u(GAP_MM)
    w = ((ax1 - ax0) - 2 * pad - (n - 1) * gap) / n
    h = top - bottom
    if w <= u(20.0) or h <= u(20.0):
        return None, (f"the {n} picture(s) have {w / u(1.0):.0f} x "
                      f"{h / u(1.0):.0f} mm each, which is too small to "
                      "show anything — fewer scenes, fewer notes or a "
                      "bigger paper")
    out = []
    for k in range(n):
        x0 = ax0 + pad + k * (w + gap)
        box = (x0, bottom, x0 + w, top)
        out.append((box, ((x0 + x0 + w) / 2.0, bottom - pad)))
    return {"boxes": out, "title_at": title_at,
            "marking_at": marking_at}, None


def pixels(box, u) -> tuple[int, int]:
    """The render's size in pixels for a box: PX_PER_MM printed, the
    box's own shape exactly (to the pixel)."""
    mm = u(1.0)
    return (max(64, int(round((box[2] - box[0]) / mm * PX_PER_MM))),
            max(64, int(round((box[3] - box[1]) / mm * PX_PER_MM))))


# ------------------------------------------------------------ the lock

def problems(m: dict) -> list[str]:
    """What is wrong with the manifest's render sheets, in the words the
    lock prints."""
    import diagram
    out = []
    raws = [r for r in m.get("render_sheets") or []]
    # ONE NUMBER, ONE DRAWING (issue #79's rule): render sheets share a
    # number only as the sheets of one drawing, and never a model
    # sheet's or a diagram sheet's
    taken = diagram._model_drgs(m) | {
        str(d.get("drg_no")) for d in m.get("diagram_sheets") or []
        if isinstance(d, dict) and d.get("drg_no")}
    seen: dict = {}
    for i, raw in enumerate(raws):
        if isinstance(raw, dict) and raw.get("drg_no") and \
                raw.get("enabled", True):
            who = f'render sheet {i + 1} ({raw["drg_no"]})'
            of = raw.get("sheet_of")
            if of is not None and diagram.sheet_of_pair(of) is None:
                out.append(f'{who}: states "sheet_of": {of!r} — [i, n], '
                           "1 <= i <= n")
            seen.setdefault(str(raw["drg_no"]), []).append(
                (who, diagram.sheet_of_pair(of) if of is not None else None))
            if str(raw["drg_no"]) in taken:
                out.append(f"{who}: DRG NO. {raw['drg_no']} is already a "
                           "model sheet's or a diagram sheet's — a render "
                           "sheet is a drawing of its own")
    out += diagram._shared_number_problems(seen)
    for i, raw in enumerate(raws):
        who = (f'render sheet {i + 1} ({raw.get("drg_no", "no drg_no")})'
               if isinstance(raw, dict) else f"render sheet {i + 1}")
        if not isinstance(raw, dict):
            out.append(f"{who}: must be an object")
            continue
        for key in ("drg_no", "description"):
            if not str(raw.get(key) or "").strip():
                out.append(f'{who}: states no "{key}" — every sheet '
                           "carries its own number and description in the "
                           "title block")
        if raw.get("box") is not None and raw["box"] not in BOXES:
            out.append(f'{who}: "box" is {raw["box"]!r} — one of '
                       f'{", ".join(BOXES)}, or leave it out and the '
                       "pictures go where they print biggest")
        scs = raw.get("scenes")
        if not isinstance(scs, list) or not scs:
            out.append(f'{who}: states no "scenes" — a render sheet is '
                       "one or more pictures")
            continue
        for k, sc in enumerate(scs):
            at = f"{who}, scene {k + 1}"
            if not isinstance(sc, dict):
                out.append(f"{at}: must be an object")
                continue
            out += scene_problems(m, sc, at)
    return out


def scene_problems(m: dict, sc: dict, at: str) -> list[str]:
    out = []
    models = sc.get("models")
    if not isinstance(models, list) or not models:
        out.append(f'{at}: states no "models" — a scene shows one or more '
                   "model documents")
        models = []
    ids = set()
    for j, md in enumerate(models):
        if not isinstance(md, dict) or not str(md.get("document") or ""):
            out.append(f'{at}: model {j + 1} states no "document"')
            continue
        mid = str(md.get("id") or chr(ord("A") + j))
        if mid in ids:
            out.append(f'{at}: two models are both "{mid}" — an id names '
                       "one model")
        ids.add(mid)
        path = document_path(m, md["document"])
        if not path.exists():
            out.append(f"{at}: model {mid!r} is {path}, which does not "
                       "exist")
        off = md.get("offset", [0, 0, 0])
        if not (isinstance(off, (list, tuple)) and len(off) == 3
                and all(isinstance(v, (int, float)) for v in off)):
            out.append(f'{at}: model {mid!r} states "offset": {off!r} — '
                       "[x, y, z] in millimetres")
    cam = sc.get("camera") or {}
    if not isinstance(cam, dict):
        out.append(f'{at}: "camera" must be an object')
        cam = {}
    view = cam.get("view")
    if view is not None and view not in VIEWS:
        out.append(f'{at}: camera "view": "{view}" — one of '
                   f'{", ".join(VIEWS)}')
    for key, lo, hi in (("azimuth", -360.0, 360.0),
                        ("elevation", -90.0, 90.0)):
        v = cam.get(key)
        if v is not None and (not isinstance(v, (int, float))
                              or not lo <= float(v) <= hi):
            out.append(f'{at}: camera "{key}": {v!r} — degrees, '
                       f"{lo:.0f} to {hi:.0f}")
    z = cam.get("zoom")
    if z is not None and (not isinstance(z, (int, float)) or z <= 0):
        out.append(f'{at}: camera "zoom": {z!r} — above 0, 1 to fit')
    for e in [sc.get("default") or {}] + list(sc.get("colours") or []):
        if not isinstance(e, dict):
            out.append(f"{at}: a colours entry must be an object")
            continue
        if "colour" in e and colour_hex(e["colour"]) is None:
            out.append(f'{at}: colour {e["colour"]!r} — "#rrggbb" or one '
                       f'of {", ".join(sorted(set(COLOURS)))}')
        if "opacity" in e:
            o = e["opacity"]
            if not isinstance(o, (int, float)) or not 0.0 <= float(o) <= 1.0:
                out.append(f'{at}: opacity {o!r} — 0 (invisible) to 1 '
                           "(solid)")
    for j, lb in enumerate(sc.get("labels") or []):
        if not isinstance(lb, dict):
            out.append(f"{at}: label {j + 1} must be an object")
            continue
        if not str(lb.get("text") or "").strip():
            out.append(f'{at}: label {j + 1} states no "text"')
        kinds = (["at"] if lb.get("at") is not None else []) + \
            [k for k in MATCH_KEYS if k in lb]
        if not kinds:
            out.append(f'{at}: the label {lb.get("text")!r} points at '
                       'nothing — state "at": [x, y, z] or the part it '
                       'names ("instance", "part" or "model")')
        if "at" in kinds and len(kinds) > 1:
            out.append(f'{at}: the label {lb.get("text")!r} states a point '
                       "AND a part — one anchor")
        a = lb.get("at")
        if a is not None and not (isinstance(a, (list, tuple)) and len(a) == 3
                                  and all(isinstance(v, (int, float))
                                          for v in a)):
            out.append(f'{at}: the label {lb.get("text")!r} states "at": '
                       f"{a!r} — [x, y, z] in millimetres")
        if "model" in lb and str(lb["model"]) not in ids:
            out.append(f'{at}: the label {lb.get("text")!r} names model '
                       f'"{lb["model"]}", which this scene has not got')
    def vec3(v):
        return (isinstance(v, (list, tuple)) and len(v) == 3
                and all(isinstance(x, (int, float)) for x in v))

    moved = []
    for j, e in enumerate(sc.get("explode") or []):
        if not isinstance(e, dict):
            out.append(f"{at}: explode entry {j + 1} must be an object")
            continue
        if not any(k in e for k in MATCH_KEYS):
            out.append(f"{at}: explode entry {j + 1} names no part — "
                       'state "part", "instance" or "model"')
        if not vec3(e.get("offset")):
            out.append(f'{at}: explode entry {j + 1} states "offset": '
                       f'{e.get("offset")!r} — [dx, dy, dz] in millimetres')
        moved.append(e)
    for j, a in enumerate(sc.get("arrows") or []):
        if not isinstance(a, dict):
            out.append(f"{at}: arrow {j + 1} must be an object")
            continue
        named = [k for k in MATCH_KEYS if k in a]
        if "from" in a or "to" in a:
            if named:
                out.append(f"{at}: arrow {j + 1} states points AND a part "
                           "— one or the other")
            for k in ("from", "to"):
                if not vec3(a.get(k)):
                    out.append(f'{at}: arrow {j + 1} states "{k}": '
                               f"{a.get(k)!r} — [x, y, z] in millimetres")
        elif not named:
            out.append(f'{at}: arrow {j + 1} states neither "from"/"to" '
                       "nor the part it moves")
        elif not any(all(e.get(k) == a.get(k) for k in named)
                     for e in moved):
            out.append(f"{at}: arrow {j + 1} is for a part no explode "
                       "entry moves — an arrow from where it is to where "
                       "it is shows nothing")
    cut = sc.get("cut")
    if cut is not None:
        if not isinstance(cut, dict):
            out.append(f'{at}: "cut" must be an object')
        else:
            planes = cut.get("planes")
            if not isinstance(planes, list) or len(planes) not in (1, 2):
                out.append(f'{at}: a cut states one plane (half taken '
                           'away) or two (a quarter) — "planes": '
                           "[{point, normal}]")
                planes = planes if isinstance(planes, list) else []
            for j, pl in enumerate(planes):
                if not isinstance(pl, dict) or not vec3(pl.get("point")) \
                        or not vec3(pl.get("normal")) or not any(
                            abs(float(v)) > 1e-9
                            for v in pl.get("normal")):
                    out.append(f"{at}: cut plane {j + 1} states a point "
                               "and a normal, [x, y, z] each, the normal "
                               "pointing at the side taken away")
            for e in cut.get("not_cut") or []:
                if not isinstance(e, dict) or not any(k in e
                                                      for k in MATCH_KEYS):
                    out.append(f"{at}: a not_cut entry names no part — "
                               'state "part", "instance" or "model"')
            if "colour" in cut and colour_hex(cut["colour"]) is None:
                out.append(f'{at}: cut colour {cut["colour"]!r} — '
                           '"#rrggbb" or a colour name')
    for e in sc.get("colours") or []:
        if isinstance(e, dict) and not any(k in e for k in MATCH_KEYS):
            out.append(f"{at}: a colours entry names no part — state "
                       f'"part", "instance" or "model"')
        if isinstance(e, dict) and "model" in e and \
                str(e["model"]) not in ids:
            out.append(f'{at}: a colours entry names model '
                       f'"{e["model"]}", which this scene has not got')
    return out


def claims(spec: dict) -> list[str]:
    """Every word a render sheet states, which the value check reads back
    off the plotted file: the title, each caption, each note."""
    out = []
    if str(spec.get("marking") or "").strip():
        out.append(str(spec["marking"]))
    if str(spec.get("title") or "").strip():
        out.append(str(spec["title"]))
    for sc in spec.get("scenes") or []:
        if str(sc.get("caption") or "").strip():
            out.append(str(sc["caption"]))
        for lb in sc.get("labels") or []:
            if str(lb.get("text") or "").strip():
                out.append(str(lb["text"]))
    return out


# ------------------------------------------------------------ the camera

def frame(cam: dict, bounds, aspect: float):
    """The parallel camera that FITS a scene's bounds into a picture of
    `aspect` (width / height): {centre, right, up, dir, scale}, where
    `scale` is the half-height the picture shows, in model millimetres.

    Computed from the bounds, not measured off a render, so the render
    and the sheet project a 3D point to the SAME place in the picture
    (image_point) — which is what lets a later label or arrow land on
    the part it names."""
    d, up = camera_vectors(cam)
    right = _cross(up, d)
    rn = math.sqrt(sum(v * v for v in right)) or 1.0
    right = tuple(v / rn for v in right)
    up = _cross(d, right)
    x0, y0, z0, x1, y1, z1 = bounds
    corners = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    us = [_dot(c, right) for c in corners]
    vs = [_dot(c, up) for c in corners]
    ws = [_dot(c, d) for c in corners]
    cu, cv, cw = ((min(us) + max(us)) / 2.0, (min(vs) + max(vs)) / 2.0,
                  (min(ws) + max(ws)) / 2.0)
    centre = tuple(cu * r + cv * q + cw * e
                   for r, q, e in zip(right, up, d))
    half_h = max((max(vs) - min(vs)) / 2.0,
                 (max(us) - min(us)) / 2.0 / max(aspect, 1e-9))
    scale = max(half_h, 1e-6) / FILL / max(cam.get("zoom", 1.0), 1e-9)
    return {"centre": centre, "right": right, "up": up, "dir": d,
            "scale": scale, "aspect": aspect,
            "depth": (max(ws) - min(ws))}


def image_point(fr: dict, p) -> tuple[float, float]:
    """Where a 3D point falls in the picture, as (u, v) in 0..1 from its
    bottom-left corner."""
    rel = tuple(a - b for a, b in zip(p, fr["centre"]))
    u = _dot(rel, fr["right"]) / (2.0 * fr["scale"] * fr["aspect"]) + 0.5
    v = _dot(rel, fr["up"]) / (2.0 * fr["scale"]) + 0.5
    return u, v


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])
