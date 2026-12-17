# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""MusaCAD native-format (v14) writer + template composition.

Record grammar reverse-engineered from musa_cad/src/core/io/native_format.cpp
(Phase 0). The parser is strict: exact token counts, mandatory font lines after
TEXT/MTEXT content, file must start `MUSACAD 14` and end `END`.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from common import (BLOCK_TOL, DEFAULT_PAPER, DRAWING_AREA, FRAME_INNER,
                    PAPER_PAINTABLE, S0, SHEET_GEOM_A4P, TEMPLATE,
                    TEMPLATE_EXT_MAX, TEMPLATE_EXT_MIN, furniture_bands,
                    paper_key, sheet_geom)

P = "0 7 255 255 255 0 25"  # default 7-int property tail: layer 0, ByLayer
# annotation tail: explicit MAGENTA (flags 6 = linetype+lineweight ByLayer,
# colour explicit) — dims/leaders/GD&T per the round-2 color scheme
P_ANNO = "0 6 255 0 255 0 25"

# A LOADED linetype's Linetype value starts here (properties.hpp's
# kFirstLoadedLinetype): 0-3 are Continuous, Dashed, Center and Hidden.
FIRST_LOADED_LINETYPE = 4

# LTSCALE is written as LTSCALE_BASE * den/num, so a dash pattern prints
# at a constant paper size on every sheet scale. A pattern authored for a
# PRINTED length therefore states that length divided by this.
LTSCALE_BASE = 0.8


def loaded_props(idx: int, lineweight: int = 25) -> str:
    """A props tail drawn in loaded linetype `idx`: flags 5 = colour and
    lineweight ByLayer, the LINETYPE explicit (as P_CUTLINE states
    Center)."""
    return f"0 5 255 255 255 {int(idx)} {int(lineweight)}"


def line_props(linetype=None, lineweight=None) -> str:
    """A props tail stating the LINETYPE and/or the LINEWEIGHT of its own
    and leaving everything else ByLayer (issue #71).

    The flags are properties.hpp's: bit 0 colour, bit 1 linetype, bit 2
    lineweight, set where that property is the layer's. `lineweight` is
    in hundredths of a millimetre, which is what the record carries and
    what musa_plot strokes with (its --min-lw floor only catches a line
    with no weight of its own, so a weight stated here is the weight
    that prints)."""
    flags = 7
    if linetype is not None:
        flags &= ~2
    if lineweight is not None:
        flags &= ~4
    lw = 25 if lineweight is None else int(round(lineweight))
    return f"0 {flags} 255 255 255 {int(linetype or 0)} {lw}"


def n(v: float) -> str:
    """Format a double the way std::from_chars accepts (locale-free)."""
    s = repr(float(v))
    return s


def esc(s: str) -> str:
    """MTEXT/MLEADER/HATCH/INSERT content escaping: only backslash + newline."""
    return s.replace("\\", "\\\\").replace("\n", "\\n")


# The AutoCAD %%-codes and the \U+XXXX escape, as MusaCAD expands them
# (core/text/text_codes.cpp substitute_text_codes). The reader runs a
# TEXT, an MTEXT, a LEADER and a dimension's own prefix and suffix
# through it; it does NOT run a STYLE's DIMPOST through it (MusaCAD issue
# #164), so a tolerance written "%%p0.10" there printed its control code
# as three literal characters on the sheet (issue #54).
TEXT_CODES = {"d": "\u00b0", "p": "\u00b1", "c": "\u2300",
              "b": "\u2334", "h": "\u21a7", "v": "\u2335"}


def substitute_text(s: str) -> str:
    """A string as the sheet PRINTS it: the control codes expanded.

    The pipeline's own spelling of a symbol is its code — "%%c40", "0%%d
    REF", "%%p0.05" — because that is what the manifest, the reference
    drawing and every record written here use. What the vendor reads is
    the glyph, so anything that has to be compared with the printed sheet
    (verify.py) or written where the reader will not expand it (DIMPOST)
    goes through this first. Mirrors substitute_text_codes exactly,
    including the overline/underline toggles, which carry no glyph, and
    an unknown %%x, which keeps one literal "%"."""
    out = []
    i = 0
    while i < len(s):
        if s[i] == "%" and i + 2 < len(s):
            c = s[i + 2]
            lc = c.lower()
            if lc in TEXT_CODES and s[i + 1] == "%":
                out.append(TEXT_CODES[lc])
                i += 3
                continue
            if s[i + 1] == "%" and c == "%":
                out.append("%")
                i += 3
                continue
            if s[i + 1] == "%" and lc in ("o", "u"):
                i += 3                   # a decoration toggle: no glyph
                continue
            if s[i + 1] == "%" and c.isdigit():
                j, val, k = i + 2, 0, 0
                while j < len(s) and k < 3 and s[j].isdigit():
                    val = val * 10 + int(s[j])
                    j += 1
                    k += 1
                out.append(chr(val) if 0 < val <= 0xFF else s[i:j])
                i = j
                continue
        if s[i] == "\\" and s[i + 1:i + 3].lower().startswith("u") \
                and s[i + 2:i + 3] == "+":
            hexs = s[i + 3:i + 7]
            if len(hexs) == 4 and all(ch in "0123456789abcdefABCDEF"
                                      for ch in hexs):
                out.append(chr(int(hexs, 16)))
                i += 7
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


# ---------------------------------------------------------------- entities

def ltypedef(name: str, description: str, pattern) -> str:
    """LTYPEDEF name description n e1..en (v40): a linetype loaded into
    the drawing, in the table's order. Spaces go as \x1f, as every other
    worded field in the native format does, and "-" is an empty text."""
    def word(t):
        return (str(t) or "-").replace(" ", "\x1f").replace("\t", "\x1f")

    els = " ".join(n(v) for v in pattern)
    return (f"LTYPEDEF {word(name)} {word(description)} "
            f"{len(list(pattern))}" + (f" {els}" if els else ""))


def line(a, b, props: str = P) -> str:
    return f"LINE {n(a[0])} {n(a[1])} {n(b[0])} {n(b[1])} {props}"


def circle(c, r: float, props: str = P) -> str:
    return f"CIRCLE {n(c[0])} {n(c[1])} {n(r)} {props}"


def arc(c, r: float, a0: float, a1: float, props: str = P) -> str:
    return f"ARC {n(c[0])} {n(c[1])} {n(r)} {n(a0)} {n(a1)} {props}"


def polyline(pts, closed: bool = False, props: str = P) -> str:
    coords = " ".join(f"{n(x)} {n(y)}" for x, y in pts)
    return f"POLYLINE {1 if closed else 0} {len(pts)} {coords} {props}"


def mtext(pos, text: str, height: float, *, width: float = 0.0,
          rotation: float = 0.0, width_factor: float = 1.0,
          line_spacing: float = 1.0, attach: int = 0, font: str = "",
          props: str = P) -> str:
    """attach: 0=TL 1=TC 2=TR 3=ML 4=MC 5=MR 6=BL 7=BC 8=BR."""
    rec = (f"MTEXT {n(pos[0])} {n(pos[1])} {n(width)} {n(height)} "
           f"{n(rotation)} {n(width_factor)} {n(line_spacing)} {attach} {props}")
    return f"{rec}\n{esc(text)}\n{font}"


def text(pos, s: str, height: float, *, rotation: float = 0.0,
         justify: int = 0, font: str = "", props: str = P) -> str:
    """justify: 0=Left 1=Center 2=Right. Content is RAW (no newlines)."""
    assert "\n" not in s
    return (f"TEXT {n(pos[0])} {n(pos[1])} {n(height)} {n(rotation)} "
            f"{justify} {props}\n{s}\n{font}")


# DimOverrides mask bits (core/properties.hpp)
DIM_OV_TEXT_H, DIM_OV_ARROW_SZ, DIM_OV_ARROW_T, DIM_OV_PREC = 1, 2, 4, 8
ARROW_FILLED, ARROW_TICK, ARROW_OPEN, ARROW_DOT = 0, 1, 2, 3


def dim(dtype: int, a, b, line_pt, style: int = 0, props: str = P,
        precision: int | None = None, text_height: float | None = None,
        arrow_type: int | None = None,
        arrow_size: float | None = None) -> str:
    """dtype: 0=Linear 1=Aligned 2=Radius 3=Diameter 4=Angular.
    Measured value is always computed from the def points (never faked).
    Per-dim overrides (else the DIMSTYLE's values): decimal precision, text
    height, arrow type/size — the last three are how ISO 129-1 handles a
    dimension too narrow for full-size text and filled arrowheads."""
    rec = (f"DIM {dtype} {n(a[0])} {n(a[1])} {n(b[0])} {n(b[1])} "
           f"{n(line_pt[0])} {n(line_pt[1])} {style} {props}")
    mask = ((DIM_OV_PREC if precision is not None else 0)
            | (DIM_OV_TEXT_H if text_height is not None else 0)
            | (DIM_OV_ARROW_T if arrow_type is not None else 0)
            | (DIM_OV_ARROW_SZ if arrow_size is not None else 0))
    if mask:
        # 15-field override block: mask, arrow_type, precision, text_above,
        # text_height, arrow_size, then dim/ext/text RGB. Fields whose mask
        # bit is clear are present but ignored.
        rec += (f" {mask} {arrow_type or 0} {precision or 0} 1 "
                f"{n(text_height) if text_height is not None else '2.5'} "
                f"{n(arrow_size) if arrow_size is not None else '2.5'} "
                "0 0 0 0 0 0 0 0 0")
    return rec


def leader(tip, knee, content: str, text_height: float, style: int = 0,
           props: str = P, font: str = "") -> str:
    """Arrow at tip, elbow at knee, text after the knee. Content RAW."""
    assert "\n" not in content
    return (f"LEADER {n(tip[0])} {n(tip[1])} {n(knee[0])} {n(knee[1])} "
            f"{n(text_height)} {style} {props}\n{content}\n{font}")


def hatch(loops, pattern: str = "ANSI31", *, scale: float = 1.0,
          angle: float = 0.0, origin=(0.0, 0.0), props: str = P) -> str:
    """loops: list of point lists; loop 0 = outer boundary, rest = islands."""
    parts = [f"HATCH {len(loops)}"]
    for lp in loops:
        parts.append(str(len(lp)))
        parts.extend(f"{n(x)} {n(y)}" for x, y in lp)
    parts.append(f"{n(scale)} {n(angle)} {n(origin[0])} {n(origin[1])} {props}")
    return " ".join(parts) + f"\n{esc(pattern)}"


def hatch_lines_in(loop, pitch: float, angle: float = 0.0) -> int:
    """How many lines of an ANSI31 family at this pitch fall INSIDE the
    region bounded by `loop` (issue #55).

    MusaCAD lays the family out from the pattern ORIGIN, at multiples of
    the perpendicular pitch (hatch_pattern.cpp generate_pattern_segments),
    and a line anywhere within the region's own extent along that
    perpendicular meets it — the projection of a connected set onto an
    axis is an interval. So the count is exact, and a region whose
    extent is under one pitch can print with no line in it at all: a
    plain outline, which a reader takes for a hole."""
    if not loop or pitch <= 0.0:
        return 0
    perp = math.pi / 4 + angle + math.pi / 2
    ux, uy = math.cos(perp), math.sin(perp)
    vs = [q[0] * ux + q[1] * uy for q in loop]
    return int(math.floor(max(vs) / pitch) - math.ceil(min(vs) / pitch)) + 1


def dimstyle(text_height: float, arrow_size: float, *, precision: int = 0,
             name: str = "Standard", color=None,
             ext_offset: float | None = None,
             ext_extension: float | None = None,
             arrow_type: int = 0) -> str:
    """Full 26-token DIMSTYLE (shorter forms silently lose fields).
    color=(r,g,b) sets ALL four color slots explicitly (dim/ext/text/arrow);
    None keeps ByLayer. Both extension-line fields of core/dimension.cpp:189
    (`seg(ext, def + n*ext_offset, foot + n*ext_extension)`) are settable:
    `ext_offset` is the gap from the def point to where the extension line
    STARTS (raise it for an ISO 129-1 interrupted extension line) and
    `ext_extension` its overshoot past the dim line (cut it back when a
    value too wide for its own span would otherwise be printed through).

    `arrow_type` is core/properties.hpp's ArrowType: 0 filled triangle
    (the house style), 1 tick, 2 open, 3 DOT — the terminator ISO 6433
    asks for on a leader that ends inside the outline of the part it
    points at, which is where an assembly balloon has to end when the
    part draws no edge of its own (issue #32)."""
    if color is None:
        cols = "1 255 255 255 " * 4
    else:
        r, g, b = color
        cols = f"0 {r} {g} {b} " * 4
    eo = 0.6 * text_height / 2.5 if ext_offset is None else ext_offset
    ee = 1.25 * text_height / 2.5 if ext_extension is None else ext_extension
    return (f"DIMSTYLE {n(text_height)} {n(arrow_size)} {int(arrow_type)} "
            f"{n(eo)} {n(ee)} "
            f"{precision} 1 25 {cols}{name}")


def dimunits(idx: int, lfac: float = 1.0, post: str = "") -> str:
    """DIMUNITS for style `idx`, overriding DIMLFAC (the linear factor
    every measured length is multiplied by) and DIMPOST (the text the
    measurement is composed into).

    A DIM always displays the distance between its own def points
    (dimension.cpp measures them; nothing can fake the value), so the only
    honest way to dimension geometry drawn at k times size — an enlarged
    DETAIL view — is a style with lfac = 1/k.

    `post` is DIMPOST as core/dimension.cpp reads it: the text either side
    of the "<>" mark, so "(<>)" prints the measurement in brackets — the
    auxiliary (reference) dimension of ISO 129-1 (issue #37). A prefix
    REPLACES the type's own decoration (the diameter sign, R), so it
    belongs on linear dimensions. All 15 fields are written, the rest at
    properties.hpp's own defaults; "-" is an empty text and a space is
    carried as \x1f, which the reader turns back into one.

    The control codes are expanded HERE (issue #54): MusaCAD runs a
    dimension's own prefix and suffix through substitute_text and a
    STYLE's DIMPOST through nothing (MusaCAD issue #164), so "%%p0.10"
    written into this field printed as its own three characters beside
    the measurement — a symmetric tolerance that read as a code, not as
    a tolerance. What goes into the file is the glyph the reader draws,
    which is what %%p means; the measurement mark "<>" carries no code
    and comes through untouched."""
    if lfac <= 0.0:
        raise ValueError(f"lfac must be > 0, got {lfac}")
    pt = substitute_text(str(post)).replace(" ", "\x1f") or "-"
    return (f"DIMUNITS {int(idx)} 2 0 0 {n(lfac)} 0 0 0 2 2 25.4 0 {pt} -")


# ------------------------------------------------------- template handling

_NUM = r"[-+0-9.eE]+"


@dataclass
class TemplateRecord:
    kind: str          # LINE | CIRCLE | POLYLINE | MTEXT | ARC
    nums: list[float]  # coordinate/param fields (see transform())
    props: str
    content: str | None = None   # MTEXT only (unescaped)
    font: str = ""
    extra: dict = field(default_factory=dict)


ACTIVE_TEMPLATE = TEMPLATE      # swapped per project by use_template()


def use_template(path: Path) -> None:
    """Choose the title-block sheet for this run. Every template must share
    the geometry and extents of templates/template.musa — the scale model
    depends on those constants — so a variant may differ only in its text,
    in the company mark drawn inside the logo box, and in an optional logo
    image (template_logo)."""
    global ACTIVE_TEMPLATE
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"template not found: {path}")
    ACTIVE_TEMPLATE = path


def resolve_template(spec: str | Path) -> Path:
    """The title block a manifest's "template" names. Company title blocks
    belong to the PROJECT, not the pipeline: give an absolute path to the
    project's own .musa (its logo sidecar sits next to it). A bare name is
    looked up in the pipeline's templates/, which ships only the default."""
    p = Path(spec).expanduser()
    return p if p.is_absolute() else TEMPLATE.parent / p


def template_elements_off_sheet(path: Path, tol: float = 0.01) -> list[str]:
    """Every element of a title block has to be ON the sheet it draws
    (issue #15): the text, the logo box and the stamp it makes all lie
    inside the template's own extents. One outside prints nowhere and
    nothing downstream reads it, so the sheet would go out with a piece
    simply missing. The frame and the rules ARE those extents
    (template_bbox measures them), so what this catches is a field or a
    logo placed off the sheet they draw."""
    lo, hi = template_bbox(path)
    out = []
    for r in parse_template(path):
        if r.kind == "MTEXT":
            pts = [(r.nums[0], r.nums[1])]
        elif r.kind == "LINE":
            pts = [(r.nums[0], r.nums[1]), (r.nums[2], r.nums[3])]
        elif r.kind in ("CIRCLE", "ARC"):
            cx, cy, rad = r.nums[0], r.nums[1], r.nums[2]
            pts = [(cx - rad, cy - rad), (cx + rad, cy + rad)]
        else:
            pts = [(r.nums[i], r.nums[i + 1])
                   for i in range(0, len(r.nums), 2)]
        for x, y in pts:
            if not (lo[0] - tol <= x <= hi[0] + tol
                    and lo[1] - tol <= y <= hi[1] + tol):
                out.append(f"{r.kind} at ({x:.1f}, {y:.1f}) is outside the "
                           f"sheet ({lo[0]:.1f}, {lo[1]:.1f})-"
                           f"({hi[0]:.1f}, {hi[1]:.1f})")
                break
    lg = template_logo(path)
    if lg is not None:
        x0, y0, x1, y1 = lg["box"]
        if not (lo[0] - tol <= x0 and x1 <= hi[0] + tol
                and lo[1] - tol <= y0 and y1 <= hi[1] + tol):
            out.append(f"the logo box ({x0:.1f}, {y0:.1f})-({x1:.1f}, "
                       f"{y1:.1f}) is outside the sheet — it would print "
                       "nowhere (is it entered in the A4 template's units?)")
        else:
            # the logo belongs IN the title block, which is the block the
            # sheet reserves for it: a box in the drawing area would
            # print under the views, and on a widened sheet the pipeline
            # moves it with the right edge, so it is measured against the
            # title block's own rect (issue #28)
            geom = template_geom(path)
            tb = template_furniture(path, geom["widen"])[0]
            bx1 = x1 + geom["widen"][0]
            if not (tb[0] - tol <= x0 + geom["widen"][0] and bx1 <= tb[2] + tol
                    and tb[1] - tol <= y0 and y1 <= tb[3] + tol):
                out.append(
                    f"the logo box ({x0:.1f}, {y0:.1f})-({x1:.1f}, "
                    f"{y1:.1f}) is outside the title block "
                    f"({tb[0]:.1f}, {tb[1]:.1f})-({tb[2]:.1f}, "
                    f"{tb[3]:.1f}) — it would print over the drawing")
            # and where it really STAMPS: on a widened sheet the box
            # travels with the right edge, so a box already moved by the
            # widening is moved twice and lands off the paper (issue #15)
            ctx = SheetContext(1, 1, geom=geom, template=path)
            st = ctx.logo_stamp()
            if st:
                sx, sy, sw, sh = st["rect"]
                if not (-tol <= sx and sx + sw <= ctx.window[2] + tol
                        and -tol <= sy and sy + sh <= ctx.window[3] + tol):
                    out.append(
                        f"the logo stamps at ({sx:.1f}, {sy:.1f}) "
                        f"{sw:.1f}x{sh:.1f} on a {ctx.window[2]:.1f}x"
                        f"{ctx.window[3]:.1f} sheet — off the paper. Give "
                        "the box in the A4 template's own units: the "
                        "pipeline moves it with the right edge itself")
    return out


def template_problems(spec: str | Path) -> list[str]:
    """Why a manifest's template cannot be drawn on (empty = fine): it must
    exist, parse with the default template's record kinds, any logo
    sidecar must resolve, and every element must lie on the sheet."""
    path = resolve_template(spec)
    if not path.exists():
        return [f"template not found: {path}"]
    try:
        parse_template(path)
        template_logo(path)
        bad = template_elements_off_sheet(path)
    except Exception as e:   # noqa: BLE001 — report, never crash the lock
        return [f"template {path}: {e}"]
    return [f"template {path.name}: {b}" for b in bad]


def png_size(path: Path) -> tuple[int, int]:
    """(width, height) in pixels from a PNG's IHDR chunk (stdlib only)."""
    head = Path(path).read_bytes()[:24]
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ValueError(f"not a PNG: {path}")
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def template_logo(path: Path | None = None) -> dict | None:
    """Optional company logo of a per-project title block: a sidecar
    `<template stem>.logo.json` next to the template, {"png": file relative
    to the template's folder, "box": [x0, y0, x1, y1] in template units}.
    The harness stamps the PNG into that box (export.py, musa_plot --stamp),
    letterboxed to the image's own aspect. None when the template has none."""
    path = Path(path) if path is not None else ACTIVE_TEMPLATE
    side = path.with_name(path.stem + ".logo.json")
    if not side.exists():
        return None
    import json
    d = json.loads(side.read_text())
    png = (path.parent / d["png"]).resolve()
    if not png.exists():
        raise FileNotFoundError(f"template logo not found: {png}")
    x0, y0, x1, y1 = (float(v) for v in d["box"])
    if not (x1 > x0 and y1 > y0):
        raise ValueError(f"template logo box is empty: {d['box']}")
    return {"png": png, "box": (x0, y0, x1, y1), "px": png_size(png)}


def _geom_points(r) -> list:
    """A geometry record's points (text is left out, as template_bbox
    leaves it out: a glyph's extent depends on the font)."""
    if r.kind == "LINE":
        return [(r.nums[0], r.nums[1]), (r.nums[2], r.nums[3])]
    if r.kind in ("CIRCLE", "ARC"):
        cx, cy, rad = r.nums[0], r.nums[1], r.nums[2]
        return [(cx - rad, cy - rad), (cx + rad, cy + rad)]
    if r.kind == "POLYLINE":
        return [(r.nums[i], r.nums[i + 1])
                for i in range(0, len(r.nums), 2)]
    return []


def template_furniture(path: Path | None = None,
                       widen=(0.0, 0.0)) -> list:
    """Where the title block and the revision table really sit, in
    template units — one rect per band, measured from the file.

    They live in the two bands the drawing area leaves inside the border,
    and on a widened sheet they keep their A4 width and travel with the
    right edge, so each one's LEFT edge is wherever its rules start
    (issue #28). Measured rather than assumed, because a variant widened
    before that existed has its rules STRETCHED to the border: its block
    then spans the sheet and the sheet is the rect it always was.

    A band's own rules are what bound it: the frame and the corner marks
    are not furniture, and they are told apart by lying across both bands
    (the border) or outside the border altogether (the marks).
    """
    dx, dy = widen
    da = (DRAWING_AREA[0], DRAWING_AREA[1],
          DRAWING_AREA[2] + dx, DRAWING_AREA[3] + dy)
    recs = parse_template(path)
    out = []
    for _name, y0, y1 in furniture_bands(da, (dx, dy)):
        xs = []
        for r in recs:
            pts = _geom_points(r)
            if not pts:
                continue
            if not all(y0 - BLOCK_TOL <= y <= y1 + BLOCK_TOL
                       for _x, y in pts):
                continue        # the border runs through both bands
            if not all(da[0] - BLOCK_TOL <= x <= da[2] + BLOCK_TOL
                       for x, _y in pts):
                continue        # a corner mark sits outside the border
            xs += [x for x, _y in pts]
        out.append((min(xs) if xs else da[0], y0, da[2], y1))
    return out


def template_bbox(path: Path | None = None) -> tuple:
    """A template's FURNITURE bounds (lines, arcs, circles, polylines) in
    template units — text is left out, since a glyph's extent depends on
    the font. For the shipped template this is exactly the surveyed
    TEMPLATE_EXT_MIN/MAX, which is what makes it a sound way to measure a
    variant against it."""
    lo = [float("inf"), float("inf")]
    hi = [float("-inf"), float("-inf")]
    for r in parse_template(path):
        if r.kind == "LINE":
            pts = [(r.nums[0], r.nums[1]), (r.nums[2], r.nums[3])]
        elif r.kind in ("CIRCLE", "ARC"):
            cx, cy, rad = r.nums[0], r.nums[1], r.nums[2]
            pts = [(cx - rad, cy - rad), (cx + rad, cy + rad)]
        elif r.kind == "POLYLINE":
            pts = [(r.nums[i], r.nums[i + 1])
                   for i in range(0, len(r.nums), 2)]
        else:
            continue
        for x, y in pts:
            lo[0], lo[1] = min(lo[0], x), min(lo[1], y)
            hi[0], hi[1] = max(hi[0], x), max(hi[1], y)
    return tuple(lo), tuple(hi)


def paper_for(w_mm: float, h_mm: float):
    """The smallest paper and orientation a w x h mm sheet fits on.

    A title block prints at the same size on every sheet of a set — that
    is the scale model's first rule — so a variant for a bigger sheet
    keeps the unit size S0 and simply covers more millimetres. Its paper
    therefore follows from its own size and does not have to be stated.
    """
    best = None
    for (paper, orient), (pw, ph) in PAPER_PAINTABLE.items():
        if w_mm <= pw + 0.01 and h_mm <= ph + 0.01:
            score = (pw * ph, (paper, orient) != DEFAULT_PAPER, paper, orient)
            if best is None or score < best[0]:
                best = (score, (paper, orient))
    return best[1] if best else None


def template_sheet_spec(path: Path) -> dict | None:
    """An explicit paper for a template, from the optional sidecar
    `<stem>.sheet.json`: {"paper": "A3", "orientation": "landscape"}.

    Only needed to ask for a BIGGER sheet than the title block needs (an
    A2 print of an A3 title block); without it the paper follows from the
    template's own size."""
    side = Path(path).with_name(Path(path).stem + ".sheet.json")
    if not side.exists():
        return None
    import json
    d = json.loads(side.read_text())
    paper = str(d.get("paper", "A4")).upper()
    orient = str(d.get("orientation", "portrait"))
    if (paper, orient) not in PAPER_PAINTABLE:
        raise ValueError(
            f"{side.name}: the harness has no measured paintable area for "
            f"{paper} {orient} (have: "
            f"{', '.join(f'{p} {o}' for p, o in sorted(PAPER_PAINTABLE))})")
    return {"paper": paper, "orientation": orient}


_GEOM_CACHE: dict = {}


def template_geom(path: Path | None = None) -> dict:
    """The sheet geometry a template draws on, measured from the file.

    A company template for another paper is the default sheet WIDENED:
    the same title block, the same row pitch, the same text, at the same
    unit size, with the furniture that hugs the right edge and the top
    moved out with them (templates/template.musa is the A4-portrait one).
    So the difference between the two furniture bounds is the widening,
    the paper is the smallest one the result fits on, and a project has
    nothing to restate by hand. A template that is not such a variant
    fails here rather than drawing a sheet whose title block sits in the
    wrong place or runs off the paper.
    """
    path = Path(path) if path is not None else ACTIVE_TEMPLATE
    key = str(path)
    if key in _GEOM_CACHE:
        return _GEOM_CACHE[key]
    lo, hi = template_bbox(path)
    base_lo, base_hi = TEMPLATE_EXT_MIN, TEMPLATE_EXT_MAX
    if max(abs(lo[0] - base_lo[0]), abs(lo[1] - base_lo[1])) > 0.01:
        raise ValueError(
            f"{path.name}: its frame starts at ({lo[0]:.3f}, {lo[1]:.3f}), "
            f"not at ({base_lo[0]:.3f}, {base_lo[1]:.3f}) like "
            "templates/template.musa — a variant for another paper is the "
            "same sheet widened, not moved")
    dx, dy = hi[0] - base_hi[0], hi[1] - base_hi[1]
    if dx < -0.01 or dy < -0.01:
        raise ValueError(
            f"{path.name}: it is SMALLER than templates/template.musa "
            f"({dx:+.1f}, {dy:+.1f} units) — a paper variant only widens")
    w = (base_hi[0] + dx - base_lo[0]) * S0
    h = (base_hi[1] + dy - base_lo[1]) * S0
    spec = template_sheet_spec(path)
    if spec is None:
        fit = paper_for(w, h)
        if fit is None:
            raise ValueError(
                f"{path.name}: {w:.1f} x {h:.1f} mm fits no paper the "
                "harness is measured for (A4/A3/A2)")
        paper, orient = fit
    else:
        paper, orient = spec["paper"], spec["orientation"]
        pw, ph = PAPER_PAINTABLE[(paper, orient)]
        if w > pw + 0.01 or h > ph + 0.01:
            raise ValueError(
                f"{path.name}: {w:.1f} x {h:.1f} mm does not fit "
                f"{paper} {orient} ({pw} x {ph} mm)")
    geom = sheet_geom(paper=paper, orientation=orient, widen=(dx, dy),
                      s0=S0, blocks=template_furniture(path, (dx, dy)))
    _GEOM_CACHE[key] = geom
    return geom


def parse_template(path: Path | None = None) -> list[TemplateRecord]:
    """Minimal .musa reader for the records our template actually contains."""
    path = Path(path) if path is not None else ACTIVE_TEMPLATE
    lines = path.read_text().splitlines()
    recs: list[TemplateRecord] = []
    i = 0
    while i < len(lines):
        raw = lines[i].rstrip("\r")
        tok = raw.split()
        i += 1
        if not tok:
            continue
        key = tok[0]
        if key in ("MUSACAD", "UNITS", "CURRENT", "LTSCALE", "LAYER",
                   "DIMSTYLE", "END"):
            continue
        if key == "LINE":
            recs.append(TemplateRecord("LINE", [float(v) for v in tok[1:5]],
                                       " ".join(tok[5:12])))
        elif key == "CIRCLE":
            recs.append(TemplateRecord("CIRCLE", [float(v) for v in tok[1:4]],
                                       " ".join(tok[4:11])))
        elif key == "ARC":
            recs.append(TemplateRecord("ARC", [float(v) for v in tok[1:6]],
                                       " ".join(tok[6:13])))
        elif key == "POLYLINE":
            closed, cnt = int(tok[1]), int(tok[2])
            coords = [float(v) for v in tok[3:3 + 2 * cnt]]
            recs.append(TemplateRecord(
                "POLYLINE", coords, " ".join(tok[3 + 2 * cnt:3 + 2 * cnt + 7]),
                extra={"closed": closed}))
        elif key == "MTEXT":
            nums = [float(v) for v in tok[1:8]]  # px py width height rot wf ls
            attach = int(tok[8])
            props = " ".join(tok[9:16])
            content = lines[i].rstrip("\r") if i < len(lines) else ""
            font = lines[i + 1].rstrip("\r") if i + 1 < len(lines) else ""
            i += 2
            recs.append(TemplateRecord("MTEXT", nums, props,
                                       content=content, font=font,
                                       extra={"attach": attach}))
        else:
            raise ValueError(f"template contains unhandled record {key!r}")
    return recs


# ---------------------------------------------- title-block cells (#80)

FIELD_FLOOR_FRAC = 0.7     # a title-block field steps its text down no
                           # further than this share of the template's own
FIELD_SLOP = 0.5           # template units a field's ink may touch a rule


def template_rules(recs) -> tuple[list, list]:
    """The title block's own rules, as (horizontal [(x0, x1, y)],
    vertical [(y0, y1, x)]) in template units — LINEs and the sides of
    POLYLINEs alike, since the border is one."""
    hs, vs = [], []

    def add(a, b):
        if abs(a[1] - b[1]) < 1e-6 and abs(a[0] - b[0]) > 1e-6:
            hs.append((min(a[0], b[0]), max(a[0], b[0]), a[1]))
        elif abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) > 1e-6:
            vs.append((min(a[1], b[1]), max(a[1], b[1]), a[0]))

    for r in recs:
        if r.kind == "LINE":
            add((r.nums[0], r.nums[1]), (r.nums[2], r.nums[3]))
        elif r.kind == "POLYLINE":
            pts = list(zip(r.nums[0::2], r.nums[1::2]))
            segs = list(zip(pts, pts[1:]))
            if r.extra.get("closed") and len(pts) > 2:
                segs.append((pts[-1], pts[0]))
            for a, b in segs:
                add(a, b)
    return hs, vs


def field_cell(rules, x, y, tol=1e-6):
    """The cell the template's own rules draw round a point, in template
    units, or None where a side has no rule (the field is not in a
    cell)."""
    hs, vs = rules
    below = [h[2] for h in hs if h[0] - tol <= x <= h[1] + tol
             and h[2] < y - tol]
    above = [h[2] for h in hs if h[0] - tol <= x <= h[1] + tol
             and h[2] > y + tol]
    left = [v[2] for v in vs if v[0] - tol <= y <= v[1] + tol
            and v[2] < x - tol]
    right = [v[2] for v in vs if v[0] - tol <= y <= v[1] + tol
             and v[2] > x + tol]
    if not (below and above and left and right):
        return None
    return (max(left), max(below), min(right), min(above))


def _field_ink(r, plain: str, h: float):
    """A template field's ink, in template units, at text height h."""
    return mtext_ink((r.nums[0], r.nums[1]), plain.split("\n"), h,
                     attach=r.extra["attach"], width=0.0,
                     rotation=r.nums[4], width_factor=r.nums[5],
                     line_spacing=r.nums[6])


def field_fit(r, plain: str, cell):
    """(the text height a field prints at, a problem or None) — the
    template's own height where the text fits its cell, else the largest
    height down to FIELD_FLOOR_FRAC of it that does, else the floor and
    the problem, naming the cell and how many lines it holds (issue
    #80). A field outside a cell fits by definition."""
    h0 = r.nums[3]
    if cell is None:
        return h0, None

    def fits(h):
        ink = _field_ink(r, plain, h)
        return (ink[0] >= cell[0] - FIELD_SLOP and ink[2] <= cell[2]
                + FIELD_SLOP and ink[1] >= cell[1] - FIELD_SLOP
                and ink[3] <= cell[3] + FIELD_SLOP)

    if fits(h0):
        return h0, None
    k = 0.95
    while k >= FIELD_FLOOR_FRAC - 1e-9:
        if fits(h0 * k):
            return h0 * k, None
        k -= 0.05
    lines = plain.split("\n")
    pitch = h0 * FIELD_FLOOR_FRAC * MTEXT_LINE_SPACING
    room = int(max(0.0, (cell[3] - cell[1])) // pitch) if pitch else 0
    first = lines[0].strip() or lines[-1].strip()
    return h0 * FIELD_FLOOR_FRAC, (
        f"the {first[:24]!r} field prints {len(lines)} line(s), the "
        f"widest {max(glyph_ink_w(ln, h0 * FIELD_FLOOR_FRAC) for ln in lines):.0f} "
        f"wide, in a cell {cell[2] - cell[0]:.0f} x {cell[3] - cell[1]:.0f} "
        f"that holds {room} line(s) even at {int(FIELD_FLOOR_FRAC * 100)} % "
        "of its text height — shorten it or put fewer lines in it")


class SheetContext:
    """One drawing sheet: template scaled by t = s0*den/num into mm space,
    part geometry placed full-size (real mm), plotted at --scale num:den.

    `geom` is the sheet geometry — paper, template extents, drawing area
    and the fit factor s0 — which is A4 portrait unless the sheet's own
    template says otherwise (template_geom). `template` is the title block
    this sheet draws, so one print set can mix papers."""

    def __init__(self, scale_num: float, scale_den: float, geom=None,
                 template=None):
        self.num = scale_num
        self.den = scale_den
        self.geom = dict(geom or SHEET_GEOM_A4P)
        self.template = Path(template) if template else None
        self.paper = self.geom["paper"]
        self.orientation = self.geom["orientation"]
        self.t = self.geom["s0"] * scale_den / scale_num
        ox, oy = self.geom["ext_min"]
        self._off = (ox, oy)
        w = self.geom["ext_max"][0] - ox
        h = self.geom["ext_max"][1] - oy
        self.window = (0.0, 0.0, w * self.t, h * self.t)
        da = self.geom["drawing_area"]
        self.draw_area = (self.tx(da[0]), self.ty(da[1]),
                          self.tx(da[2]), self.ty(da[3]))
        # the whole area inside the border, and the furniture reserved in
        # it: on a widened sheet the title block and the revision table
        # keep their A4 width, so the band each leaves at the left is
        # drawing area too (issue #28). They are the same rect on an A4
        # sheet, and `areas` is then one pass, so nothing moves.
        sa = self.geom.get("sheet_area", da)
        self.sheet_area = (self.tx(sa[0]), self.ty(sa[1]),
                           self.tx(sa[2]), self.ty(sa[3]))
        self.blocks = tuple(
            (name, (self.tx(b[0]), self.ty(b[1]),
                    self.tx(b[2]), self.ty(b[3])))
            for name, b in self.geom.get("blocks", ()))
        # where a block of annotation may be looked for, in order: the
        # band between the furniture first, so a sheet that fits as it
        # always did is drawn as it always was, and then the whole sheet
        self.areas = ((self.draw_area,) if self.sheet_area == self.draw_area
                      else (self.draw_area, self.sheet_area))
        self.entities: list[str] = []
        # the records that are the PIPELINE's own furniture rather than the
        # drawing's ink: the title block the template draws and the parts
        # table's own grid and cells. A sheet does not say which ink is
        # which, so the layout check cannot tell a section drawn across the
        # parts list from the list's own rules unless it is told — and it
        # used to be told by excluding the whole band, which is how a view
        # in the table went unreported (issue #47). Kept as the record
        # strings themselves, so the match is exact.
        self.furniture: list[str] = []
        self.dimstyles: list[str] = []
        # DIMUNITS records (one per style that needs a non-default linear
        # factor); they reference a style by INDEX, so they are kept apart
        # from the DIMSTYLE list, whose length IS the next free index
        self.dimunits: list[str] = []
        # loaded linetypes, in the order they go into the file: an
        # entity's Linetype value is FIRST_LOADED_LINETYPE + its place
        self.linetypes: list[tuple] = []

    # template-units -> sheet mm
    def tx(self, x: float) -> float:
        return (x - self._off[0]) * self.t

    def ty(self, y: float) -> float:
        return (y - self._off[1]) * self.t

    def tpt(self, p) -> tuple[float, float]:
        return (self.tx(p[0]), self.ty(p[1]))

    def fx(self, x: float) -> float:
        """A title-block x in TEMPLATE units: the title block, parts table
        and revision table hug the sheet's right edge, so on a wider paper
        they travel with it (common.sheet_geom's `widen`)."""
        return x + self.geom["widen"][0]

    def fy(self, y: float) -> float:
        """A title-block y in TEMPLATE units for TOP-anchored furniture.

        The revision table hugs the sheet's TOP edge, so on a taller paper it
        travels with it. fx alone was enough while the only wider papers were
        LANDSCAPE, where the height does not change and widen[1] is 0; on A3
        portrait the height grows by 683.7 units and the revision rows were
        written that far below their own table, leaving it reading '-'.
        The title block and parts row are BOTTOM-anchored and do not use this.
        """
        return y + self.geom["widen"][1]

    # printed-mm -> sheet units (for annotation sizes that must print at a
    # constant paper size regardless of sheet scale)
    def mm(self, v: float) -> float:
        return v * self.den / self.num

    def add(self, *records: str) -> None:
        self.entities.extend(records)

    def logo_stamp(self) -> dict | None:
        """The active template's logo as a harness stamp: {"png": absolute
        path, "rect": [x, y, w, h]} in sheet units, the largest rect of the
        image's aspect centred in the template's logo box. None if the
        template has no logo."""
        lg = template_logo(self.template)
        if lg is None:
            return None
        x0, y0, x1, y1 = lg["box"]
        x0, x1 = self.fx(x0), self.fx(x1)
        bw, bh = (x1 - x0) * self.t, (y1 - y0) * self.t
        pw, ph = lg["px"]
        k = min(bw / pw, bh / ph)
        w, h = pw * k, ph * k
        cx, cy = self.tx(0.5 * (x0 + x1)), self.ty(0.5 * (y0 + y1))
        return {"png": str(lg["png"]), "rect": [cx - w / 2, cy - h / 2, w, h]}

    def add_template(self, replacements: dict[str, str],
                     additions: list[str] | None = None,
                     positional: list | None = None) -> list[str]:
        """Emit the template scaled into sheet space. `replacements` maps an
        MTEXT's exact original content -> new content ('' keeps a field's
        original text). Returns the list of replaced keys for QA."""
        used: list[str] = []
        # a field whose text is wider than the box the template drew for
        # it prints through its own rule (issue #15)
        self.field_overflow: list[str] = []
        # and every field the sheet fills, by the CELL its rules draw
        # round it (issue #80): the layout check reads the printed ink
        # back against it
        self.field_cells: list = []
        recs = parse_template(self.template)
        rules = template_rules(recs)
        mark = len(self.entities)
        for r in recs:
            pr = r.props
            if r.kind == "LINE":
                a = (self.tx(r.nums[0]), self.ty(r.nums[1]))
                b = (self.tx(r.nums[2]), self.ty(r.nums[3]))
                self.add(line(a, b, pr))
            elif r.kind == "CIRCLE":
                self.add(circle((self.tx(r.nums[0]), self.ty(r.nums[1])),
                                r.nums[2] * self.t, pr))
            elif r.kind == "ARC":
                self.add(arc((self.tx(r.nums[0]), self.ty(r.nums[1])),
                             r.nums[2] * self.t, r.nums[3], r.nums[4], pr))
            elif r.kind == "POLYLINE":
                pts = [(self.tx(r.nums[j]), self.ty(r.nums[j + 1]))
                       for j in range(0, len(r.nums), 2)]
                self.add(polyline(pts, bool(r.extra["closed"]), pr))
            elif r.kind == "MTEXT":
                content = r.content or ""
                # match on the UNESCAPED template text
                plain = content.replace("\\n", "\n").replace("\\\\", "\\")
                new = replacements.get(plain)
                if new is not None:
                    used.append(plain)
                    if new != "":
                        plain = new
                for prep in (positional or []):
                    if plain == prep["content"] and \
                            abs(r.nums[0] - prep["x"]) < 2.0 and \
                            abs(r.nums[1] - prep["y"]) < 2.0:
                        plain = prep["new"]
                        used.append(f"pos:{prep['new'][:16]}")
                        break
                box_w = r.nums[2]
                if box_w > 0:
                    for part in plain.split("\n"):
                        ink = glyph_ink_w(part, r.nums[3])
                        if ink > box_w + 0.01:
                            self.field_overflow.append(
                                f"{part[:28]!r} is {ink:.0f} wide in a "
                                f"{box_w:.0f} box")
                th = r.nums[3]
                if plain != (content.replace("\\n", "\n")
                             .replace("\\\\", "\\")):
                    # A FIELD THE SHEET FILLED (issue #80): measured
                    # against the cell its own rules draw, its text steps
                    # down to fit, and fails the sheet where even the
                    # floor will not hold it — a three-line description
                    # printed over the REF. DRG. NO. row below it, and
                    # both checks passed
                    cell = field_cell(rules, r.nums[0], r.nums[1])
                    th, problem = field_fit(r, plain, cell)
                    if problem:
                        self.field_overflow.append(problem)
                    if cell is not None:
                        self.field_cells.append((
                            plain.split("\n")[0].strip()[:24] or "field",
                            (self.tx(cell[0]), self.ty(cell[1]),
                             self.tx(cell[2]), self.ty(cell[3]))))
                px, py = self.tx(r.nums[0]), self.ty(r.nums[1])
                self.add(mtext((px, py), plain, th * self.t,
                               width=r.nums[2] * self.t, rotation=r.nums[4],
                               width_factor=r.nums[5], line_spacing=r.nums[6],
                               attach=r.extra["attach"], font=r.font, props=pr))
        # everything the TEMPLATE drew is furniture: the border, the title
        # block's rules and fields, the revision table (issue #47)
        self.furniture.extend(self.entities[mark:])
        if additions:
            self.entities.extend(additions)
        return used

    def use_linetype(self, name: str, description: str, pattern) -> int:
        """Load a linetype into this drawing and return the Linetype value
        an entity's props tail refers to it by (issue #66).

        MusaCAD's Linetype enum holds Continuous, Dashed, Center and
        Hidden and nothing else; every other pattern — PHANTOM among them
        — is a LOADED linetype, defined by an LTYPEDEF record and
        referenced as kFirstLoadedLinetype plus its place in the
        drawing's table (properties.hpp). `pattern` is a .lin pattern in
        SHEET units: a dash positive, a gap negative.

        LTYPEDEF is a v40 record, so a sheet that loads one says v40 in
        its header; a sheet that loads none is the v14 file it has always
        been, byte for byte."""
        key = str(name)
        for i, (n, _d, _p) in enumerate(self.linetypes):
            if n == key:
                return FIRST_LOADED_LINETYPE + i
        self.linetypes.append((key, str(description), list(pattern)))
        return FIRST_LOADED_LINETYPE + len(self.linetypes) - 1

    def render(self, units: str = "mm") -> str:
        # LTSCALE scaled so dash patterns print at CONSTANT paper size on
        # every sheet scale (Hidden 2.5-unit dash -> 2 mm printed): without
        # this, short hidden edges (< one dash) render as solid lines
        lts = LTSCALE_BASE * self.den / self.num
        # a loaded linetype is a v40 record (issue #66) — and only a sheet
        # that loads one says so
        head = [f"MUSACAD {40 if self.linetypes else 14}",
                f"UNITS {units}", "CURRENT 0",
                f"LTSCALE {lts}",
                "LAYER 255 255 255 0 25 1 0 0 0"]
        head += [ltypedef(*lt) for lt in self.linetypes]
        styles = self.dimstyles or [dimstyle(self.mm(3.0), self.mm(2.5))]
        # DIMUNITS must follow the DIMSTYLE records: the parser rejects an
        # index that no style has reached yet (native_format.cpp:3305)
        return "\n".join(head + styles + self.dimunits + self.entities
                          + ["END"]) + "\n"


# --------------------------------------------- title-block field geometry
# All in template units (from Phase 0 template survey). The parts-list entry
# row sits directly ABOVE the title block top edge (y=460.083), as in the
# reference drawing; add_parts_rows() draws its grid + cell text.

TB = {
    "scale_text": "SCALE : 1:1",              # replace -> "SCALE : n:d"
    "sheet_text": "SHEET 9",                  # replace -> "SHEET i OF n"
    "rev_text": "00",                         # big REV box value
    "descr_text": "DESCRIPTION: \nCONNECTING CHAMBER",
    "drgno_text": "DRG. NO.     \nRES-GB-350T-CC-01",
}

# parts-table column x-bounds (left, right) in template units, in order.
PARTS_COLS = [
    ("pno", 58.544651860946026, 127.85208203250659),
    ("description", 127.85208203250659, 428.5314744562784),
    ("qty", 428.5314744562784, 507.32418277721445),
    ("drg_no", 507.32418277721445, 671.4463542880985),
    ("material", 671.4463542880985, 761.358696132258),
    ("size", 761.358696132258, 851.271037976403),
    ("weight", 851.271037976403, 941.1833798205771),
    ("remarks", 941.1833798205771, 1044.425593134758),
]
PARTS_ROW_BASE_Y = 460.0832555520592   # title block top edge
PARTS_ROW_H = 29.97078061472913        # matches title-block row pitch
# name/date grid rows (y of the row label baselines) and the date column
TB_ROWS_Y = {"designed": 389.89349406305337, "drawn": 359.89219468638476}
TB_DATE_X = 725.0
TB_TEXT_H = 9.365868942101082


PARTS_CELL_PAD = 5.0        # template units of clear space each side
# MTEXT's own 5/3 line pitch is generous prose leading; a table wants tighter.
# line_spacing is a MULTIPLIER ON that 5/3, not the pitch itself, so the 1.2
# this once held made the leading 2.0 h rather than the 1.2 h intended -- two
# lines then stood 37.5 units tall in a 30-unit row and the row's top rule ran
# through the middle of the first line on 15 sheets. 0.72 x 5/3 is the 1.2 h
# that was always meant. Effective pitch is MTEXT_LINE_SPACING * this.
PARTS_CELL_SPACING = 0.72
PARTS_TEXT_FLOOR = 0.85     # never shrink title-block text below this ratio


def _cell_words(v: str) -> list[str]:
    """Every place a cell value may be broken, finest first (issue #48).

    `_wrap_cell` breaks a comma-delimited value on its COMMAS only, which
    is right for a material spec and wrong for a remark: "1 KIT: 8 DISCS,
    18 mm, ABOUT 174 g. STACK BUILT FROM KIT PER TRIM RECORD (NOTE 2)"
    came out as two lines, the second of them 58 characters, and no
    comma left to break it at — so the cell could not be made to fit
    however many lines it was given. The comma parts are split on their
    SPACES too here, with each part's comma kept on the word it followed:
    a break is a space turned into a line end and nothing else, so the
    cell still says exactly what it said."""
    out = []
    parts = [p.strip() for p in v.split(",")]
    for i, part in enumerate(parts):
        words = [w for w in part.split(" ") if w]
        if not words:
            continue
        if i < len(parts) - 1:
            words[-1] += ","
        out.extend(words)
    return out


def _wrap_cell(v: str, lines: int, fine: bool = False) -> list[str]:
    """Split v into at most `lines` lines, balancing length. Breaks on commas
    first (material specs are comma-delimited), then on spaces.

    `fine` breaks a comma-delimited value on its spaces as well — the
    last resort for a cell no comma can wrap (issue #48). It is tried
    only after the plain wrap has failed to fit, so every cell that fit
    before is wrapped exactly as it was."""
    if lines <= 1:
        return [v]
    if fine and "," in v:
        parts, sep = _cell_words(v), " "
        if len(parts) < 2:
            return [v]
        return _balance(parts, sep, lines, add_comma=False) or [v]
    parts = [p.strip() for p in v.split(",")] if "," in v else v.split(" ")
    if len(parts) < 2:
        return [v]
    sep = ", " if "," in v else " "
    return _balance(parts, sep, lines, add_comma="," in v) or [v]


def _balance(parts, sep, lines, add_comma):
    """The most balanced way to cut `parts` into `lines` runs: the one whose
    longest line is shortest, a block rather than a ragged edge."""
    best, best_cost = None, None
    import itertools
    for cuts in itertools.combinations(range(1, len(parts)), lines - 1):
        bounds = (0,) + cuts + (len(parts),)
        runs = [sep.join(parts[a:b]) for a, b in zip(bounds, bounds[1:])]
        # a wrap must not change what the cell SAYS. Splitting on commas and
        # dropping the one at each break printed "AA5052-H32 2.0 THK" for a
        # material stated as "AA5052-H32, 2.0 THK", which the value check
        # rightly read as the sheet contradicting the manifest.
        if add_comma:
            runs = [r + "," for r in runs[:-1]] + runs[-1:]
        if any(not r for r in runs):
            continue
        cost = max(len(r) for r in runs)
        if best_cost is None or cost < best_cost:
            best, best_cost = runs, cost
    return best


def fit_cell_text(v: str, col_w: float, row_h: float) -> tuple[list[str], float]:
    """Lay a parts-table cell value out inside its own column.

    Title-block columns are narrow -- MATERIAL is ~16 mm on paper -- so a long
    value is wrapped before it is shrunk, and shrunk only to PARTS_TEXT_FLOOR.
    Returns (lines, height). A height below the floor means it does NOT fit and
    the caller must fail the sheet rather than ship text over the column rule.

    WRAP, OR REFUSE (issue #48). A comma-delimited value breaks on its
    commas, which left a 58-character run of one REMARKS value unbreakable
    and the cell 2.6 times its own column wide. So when that wrap will not
    fit, the value is wrapped on its SPACES as well and the finer wrap is
    taken if THAT fits. It is a second attempt, never a first: a cell that
    fit before is wrapped exactly as it was, down to the byte.
    """
    avail = max(col_w - 2.0 * PARTS_CELL_PAD, 1.0)
    floor = TB_TEXT_H * PARTS_TEXT_FLOOR
    best = _fit_wrap(v, avail, row_h, False)
    if best[1] < floor:
        fine = _fit_wrap(v, avail, row_h, True)
        if fine[1] >= floor:
            return fine
    return best


def _fit_wrap(v, avail, row_h, fine) -> tuple[list[str], float]:
    best = ([v], 0.0)
    for nl in (1, 2, 3):
        lines = _wrap_cell(v, nl, fine)
        if len(lines) != nl and nl > 1:
            continue
        # glyph_w is linear in h, so invert it directly
        widest = max(glyph_w(s, 1.0) for s in lines) or 1.0
        h_w = avail / widest
        # the pitch MusaCAD will really use, not the multiplier
        h_v = row_h * 0.90 / (nl * MTEXT_LINE_SPACING * PARTS_CELL_SPACING)
        h = min(TB_TEXT_H, h_w, h_v)
        if h > best[1]:
            best = (lines, h)
        if h >= TB_TEXT_H - 1e-9:
            return lines, TB_TEXT_H
    return best


def parts_cell_rects(ctx: SheetContext, nrows: int) -> list[tuple]:
    """Every parts-table cell's TEXT BOX as (column key, rect) in sheet
    units — the column inset by its own padding, which is the width
    fit_cell_text sized the text to.

    What the layout check measures the printed cell text against
    (issue #48): the overflow the writer knows about is reported only by
    the engine, and nothing downstream read that — so a REMARKS value
    2.6 times its own column wide went out over the WEIGHT cell and past
    the table's right-hand border with a clean layout report. Read off
    the finished sheet instead, it is a fault like any other."""
    out = []
    for i in range(nrows):
        y0 = PARTS_ROW_BASE_Y + i * PARTS_ROW_H
        y1 = y0 + PARTS_ROW_H
        for key, xl, xr in PARTS_COLS:
            out.append((key, (ctx.tx(ctx.fx(xl + PARTS_CELL_PAD)), ctx.ty(y0),
                              ctx.tx(ctx.fx(xr - PARTS_CELL_PAD)),
                              ctx.ty(y1))))
    return out


def parts_row_records(ctx: SheetContext, row_idx: int,
                      values: dict[str, str],
                      overflow: list[str] | None = None) -> list[str]:
    """Grid + text for one parts-list entry row above the title block.

    Cell text is wrapped and shrunk to stay inside its own column. A value
    that still will not fit is appended to `overflow` so the caller can fail
    the sheet -- text running through the column rule into DRG NO. or SIZE is
    a hard layout defect, not a cosmetic one.
    """
    y0 = PARTS_ROW_BASE_Y + row_idx * PARTS_ROW_H
    y1 = y0 + PARTS_ROW_H
    cols = [(k, ctx.fx(xl), ctx.fx(xr)) for k, xl, xr in PARTS_COLS]
    out = [line(ctx.tpt((cols[0][1], y1)), ctx.tpt((cols[-1][2], y1)))]
    xs = [cols[0][1]] + [c[2] for c in cols]
    for x in xs:
        out.append(line(ctx.tpt((x, y0)), ctx.tpt((x, y1))))
    for key, xl, xr in cols:
        v = values.get(key, "-")
        lines, h = fit_cell_text(v, xr - xl, PARTS_ROW_H)
        if h < TB_TEXT_H * PARTS_TEXT_FLOOR:
            if overflow is not None:
                overflow.append(f"parts-table-{key}-overflows-column:{v!r}")
            h = TB_TEXT_H * PARTS_TEXT_FLOOR
        out.append(mtext(ctx.tpt(((xl + xr) / 2, (y0 + y1) / 2)),
                         "\n".join(lines), h * ctx.t, attach=4,
                         line_spacing=PARTS_CELL_SPACING))
    # the row's grid and its cell text are the pipeline's own furniture:
    # without that the layout check cannot tell them from a view drawn
    # across them, and used to read the whole band as furniture (#47)
    ctx.furniture.extend(out)
    return out


def date_records(ctx: SheetContext, date_str: str) -> list[str]:
    out = [mtext(ctx.tpt((ctx.fx(TB_DATE_X), y)), date_str, TB_TEXT_H * ctx.t,
                 attach=0)
           for y in TB_ROWS_Y.values()]
    ctx.furniture.extend(out)        # title-block text, not the drawing's
    return out


# ------------------------------------------------------------- GD&T + text

def text_w(s: str, h: float) -> float:
    """Stroke-font width estimate for layout/collision purposes."""
    return 0.62 * h * len(s)


_CODE_RE = re.compile(r"%%[cdp%]", re.IGNORECASE)


def glyph_w(s: str, h: float) -> float:
    """EXACT rendered advance width of a stroke-font string: %%-codes collapse
    to ONE glyph (text_codes.cpp) and a space advances kSpace=0.45h, not
    kAdvance=0.62h (text/stroke_font.cpp). Use where the ink rect must be
    right (boxed basic dims); text_w's over-estimate stays fine as a
    conservative reservation elsewhere."""
    plain = _CODE_RE.sub("⌀", s)
    spaces = plain.count(" ") + plain.count("\t")
    return h * (0.62 * (len(plain) - spaces) + 0.45 * spaces)


def glyph_ink_w(s: str, h: float) -> float:
    """Width of the drawn INK: the advance minus the last glyph's trailing
    side bearing (kAdvance 0.62 - kGlyphW 0.52 of the height)."""
    return max(0.0, glyph_w(s, h) - 0.1 * h)


# Every glyph in the stroke font (all 77 ASCII entries plus the built-in
# degree/plus-minus/diameter shapes) is drawn inside grid columns gx 1..5 of
# 6, i.e. x in [1/6, 5/6] * kGlyphW = [0.0867, 0.4333] of the height
# (core/text/stroke_font.cpp: cell(gx, gy) = (gx/6*kGlyphW, (gy-2)/6)).
GLYPH_INK_X0, GLYPH_INK_X1 = 0.52 / 6.0, 0.52 * 5.0 / 6.0


# core/text/stroke_font.cpp: cell(gx, gy) = (gx/6*kGlyphW, (gy-2)/6), so the
# baseline is gy 2 and the lowercase descenders (g j p q y, which drop to
# gy 0) reach 2/6 = 0.333 h BELOW it. Every ink box has to allow for that or
# an annotation parked under a callout lands on its descender. A few
# capitals and marks drop ONE grid row, 1/6 h — the tail of Q, the comma,
# the dollar's bar, the underscore and the vertical bar (issue #87: the
# last line of a notes block ends in a comma or names a QTY, and that
# sixth of a letter is what touched the rule under it).
GLYPH_DESCENT = 2.0 / 6.0
_DESCENDERS = {c: GLYPH_DESCENT for c in "gjpqy"}
_DESCENDERS.update({c: 1.0 / 6.0 for c in "Q,$_|"})


def glyph_descent(s: str, h: float) -> float:
    """How far this string's ink drops below the baseline."""
    return max((_DESCENDERS.get(c, 0.0) for c in s), default=0.0) * h


def glyph_ink_span(s: str, h: float):
    """(left, right) offsets of the drawn INK from a left-justified string's
    pen origin — exact, unlike glyph_ink_w's conservative box. Needed where
    the arithmetic decides contact: a value squeezed between its own
    extension lines has no room for a side-bearing fudge."""
    adv = glyph_w(s, h)
    return (GLYPH_INK_X0 * h, adv - 0.62 * h + GLYPH_INK_X1 * h)


# core/text/mtext.cpp kSingleSpacing: MTEXT baselines sit 5/3 of the cap
# height apart. The block's HEIGHT runs from the cap top of its first line
# to the baseline of its last, as AutoCAD measures it (MusaCAD bdf02a5,
# 2026-12-16): a bottom attachment puts the LAST BASELINE on the anchor and
# a middle one the middle of that height. Before that commit the height
# counted a full line gap after the last line, so a bottom-attached block
# rendered 0.667h above its anchor and a middle one 0.333h above — and the
# pipeline modelled that, so once the harness was rebuilt every such label
# printed lower than the engine had placed and claimed it (issue #87: a
# notes block's last line on the parts list's top rule).
MTEXT_LINE_SPACING = 5.0 / 3.0


def mtext_block_h(n_lines: int, h: float, line_spacing: float = 1.0) -> float:
    """Height of an n-line block as layout_mtext measures it: the cap top
    of the first line to the baseline of the last."""
    pitch = h * MTEXT_LINE_SPACING * (line_spacing if line_spacing > 0 else 1.0)
    return (max(n_lines, 1) - 1) * pitch + h


def mtext_ink(pos, lines, h: float, *, attach: int = 0,
              line_spacing: float = 1.0, width_factor: float = 1.0,
              width: float = 0.0, rotation: float = 0.0):
    """AABB of the glyph ink mtext(pos, ..., attach=attach) will render.

    Mirrors core/text/mtext.cpp layout_mtext: line pitch 5/3 h, box height
    (n-1)*pitch + h (mtext_block_h), the attachment point maps to (ax, ay) in a box spanning
    x 0..box_w and y -total_h..0, and line i's BASELINE is at
    -i*pitch - h. Model the ink, never the anchor — a claim built from the
    anchor alone is off by up to 1.67 h.

    A TURNED LABEL IS TURNED ABOUT ITS OWN ANCHOR, which is what
    layout_mtext's to_world does: the local point is taken from the
    attachment offset and rotated about `pos`. A terminal name reading
    up the sheet claimed a box lying across it otherwise, so nothing
    the engine placed afterwards knew where the words really were."""
    lines = list(lines) or [""]
    pitch = h * MTEXT_LINE_SPACING * (line_spacing if line_spacing > 0 else 1.0)
    total_h = mtext_block_h(len(lines), h, line_spacing)
    adv = [glyph_w(s, h) * width_factor for s in lines]
    box_w = width if width > 0 else max(adv)
    col, row = attach % 3, attach // 3
    ax = box_w * 0.5 if col == 1 else (box_w if col == 2 else 0.0)
    ay = -total_h * 0.5 if row == 1 else (-total_h if row == 2 else 0.0)
    cs, sn = math.cos(rotation), math.sin(rotation)

    def world(lx, ly):
        x, y = lx - ax, ly - ay
        return (pos[0] + x * cs - y * sn, pos[1] + x * sn + y * cs)

    x0 = y0 = float("inf")
    x1 = y1 = float("-inf")
    for i, s in enumerate(lines):
        w = adv[i]
        lx = (box_w - w) * 0.5 if col == 1 else (box_w - w if col == 2 else 0.0)
        base = -i * pitch - h
        ink = max(0.0, w - 0.1 * h * width_factor)
        for corner in ((lx, base - glyph_descent(s, h)), (lx + ink, base + h),
                       (lx + ink, base - glyph_descent(s, h)), (lx, base + h)):
            wx, wy = world(*corner)
            x0, x1 = min(x0, wx), max(x1, wx)
            y0, y1 = min(y0, wy), max(y1, wy)
    return (x0, y0, x1, y1)


def mtext_anchor_for_ink(rect, h: float, *, attach: int = 6,
                         line_spacing: float = 1.0):
    """Inverse of mtext_ink for the common left-justified cases: the pos that
    lands a ONE-LINE block's ink bottom-left at rect's bottom-left: a
    bottom attachment puts the baseline on the anchor, a top one the cap
    top, a middle one the middle of the cap height."""
    row = attach // 3
    lift = 0.0 if row == 2 else (-h if row == 0 else -h / 2.0)
    return (rect[0], rect[1] - lift)


def leader_text_ink(knee, s: str, h: float, arrow_size: float):
    """Ink of a LEADER's own label: baseline AT the knee, left-justified,
    0.4*arrow_size clear of it (core/scene_snapshot.cpp emit_text_run)."""
    x = knee[0] + 0.4 * arrow_size
    return (x, knee[1] - glyph_descent(s, h), x + glyph_ink_w(s, h),
            knee[1] + h)


def _sym_flatness(x, y, s, props):
    """Parallelogram, drawn in a s x s cell with lower-left at (x, y)."""
    k = s * 0.22
    return [polyline([(x + k * 1.6, y + k), (x + s - k * 0.6, y + k),
                      (x + s - k * 1.6, y + s - k), (x + k * 0.6, y + s - k)],
                     closed=True, props=props)]


def _sym_position(x, y, s, props):
    c = (x + s / 2, y + s / 2)
    r = s * 0.28
    return [circle(c, r, props),
            line((c[0] - s * 0.42, c[1]), (c[0] + s * 0.42, c[1]), props),
            line((c[0], c[1] - s * 0.42), (c[0], c[1] + s * 0.42), props)]


def _sym_perpendicularity(x, y, s, props):
    k = s * 0.2
    return [line((x + k, y + k), (x + s - k, y + k), props),
            line((x + s / 2, y + k), (x + s / 2, y + s - k), props)]


def _sym_coaxiality(x, y, s, props):
    """Coaxiality / concentricity (ISO 1101): two concentric circles. Its
    tolerance zone is a cylinder, so the tolerance carries the %%c sign."""
    c = (x + s / 2, y + s / 2)
    return [circle(c, s * 0.34, props), circle(c, s * 0.18, props)]


def _sym_runout(x, y, s, props):
    """Circular runout (ISO 1101): one oblique arrow, pointing up and to the
    right at 45 degrees, with a filled-look open head (two strokes)."""
    k = s * 0.2
    a, b = (x + k, y + k), (x + s - k, y + s - k)
    hd = s * 0.25
    return [line(a, b, props),
            line(b, (b[0] - hd, b[1]), props),
            line(b, (b[0], b[1] - hd), props)]


def _sym_symmetry(x, y, s, props):
    """Symmetry (ISO 1101): three horizontal bars, the middle one longer.
    Its zone is two parallel PLANES, so the tolerance carries no %%c."""
    k = s * 0.2
    mid = (y + s / 2)
    return [line((x + k, mid), (x + s - k, mid), props),
            line((x + k * 1.9, mid + s * 0.22),
                 (x + s - k * 1.9, mid + s * 0.22), props),
            line((x + k * 1.9, mid - s * 0.22),
                 (x + s - k * 1.9, mid - s * 0.22), props)]


_FCF_SYMBOLS = {"flatness": _sym_flatness, "position": _sym_position,
                "perpendicularity": _sym_perpendicularity,
                "coaxiality": _sym_coaxiality, "runout": _sym_runout,
                "symmetry": _sym_symmetry}


def _sym_cbore(x, y, s, props):
    """Counterbore (ASME Y14.5 ⌴): open-top U — two verticals joined by a
    bottom bar, drawn in an s x s cell with lower-left at (x, y)."""
    k = s * 0.18
    return [polyline([(x + k, y + s - k), (x + k, y + k),
                      (x + s - k, y + k), (x + s - k, y + s - k)],
                     props=props)]


def _sym_depth(x, y, s, props):
    """Depth (ASME Y14.5 ↧): downward arrow whose tip touches a horizontal
    bar at the cell bottom."""
    k = s * 0.18
    cx = x + s / 2
    a = s * 0.22
    return [line((x + k, y + k), (x + s - k, y + k), props),
            line((cx, y + s - k), (cx, y + k), props),
            line((cx - a, y + k + a), (cx, y + k), props),
            line((cx + a, y + k + a), (cx, y + k), props)]


CALLOUT_SYMBOLS = {"cbore": _sym_cbore, "depth": _sym_depth}


def callout_sym(sym: str, pos, s: float, props: str = P):
    """Line-work prefix glyph for hole callouts (the stroke font has no
    counterbore/depth glyphs), in an s x s cell with lower-left at pos."""
    return CALLOUT_SYMBOLS[sym](pos[0], pos[1], s, props)


def fcf(pos, symbol: str, tol: str, refs, h: float, props: str = P):
    """Feature control frame at pos (lower-left), text height h.
    Returns (records, width, height)."""
    cell_h = 1.8 * h
    sym_w = 1.8 * h
    tol_w = text_w(tol, h) + 0.9 * h
    ref_w = 1.6 * h
    x, y = pos
    recs = list(_FCF_SYMBOLS[symbol](x, y, cell_h, props))
    xs = [x, x + sym_w, x + sym_w + tol_w]
    recs.append(cell_text((x + sym_w + tol_w / 2, y + cell_h / 2), tol, h,
                          props))
    for i, r in enumerate(refs):
        cx = xs[2] + i * ref_w
        recs.append(cell_text((cx + ref_w / 2, y + cell_h / 2), r, h,
                              props))
        xs.append(cx + ref_w)
    w = xs[-1] - x if refs else x + sym_w + tol_w - x
    x1 = x + w
    recs.append(polyline([(x, y), (x1, y), (x1, y + cell_h), (x, y + cell_h)],
                         closed=True, props=props))
    for xv in xs[1:-1] if refs else xs[1:2]:
        recs.append(line((xv, y), (xv, y + cell_h), props))
    if refs:
        recs.append(line((xs[1], y), (xs[1], y + cell_h), props))
    return recs, w, cell_h


def datum_label(box_pos, letter: str, tri_tip, h: float, props: str = P):
    """Boxed datum letter + stem + filled triangle touching the feature.
    box_pos = lower-left of the box. Returns (records, size)."""
    s = 1.7 * h
    x, y = box_pos
    cx = x + s / 2
    recs = [polyline([(x, y), (x + s, y), (x + s, y + s), (x, y + s)],
                     closed=True, props=props),
            cell_text((cx, y + s / 2), letter, h, props)]
    tx, ty = tri_tip
    recs.append(line((cx, y + s if ty > y + s else y), (tx, ty), props))
    b = 0.9 * h
    dx, dy = tx - cx, ty - (y + s if ty > y + s else y)
    ln = math.hypot(dx, dy) or 1.0
    ux, uy = dx / ln, dy / ln
    px, py = -uy, ux
    base = (tx - ux * b, ty - uy * b)
    recs.append(hatch([[(tx, ty),
                        (base[0] + px * b * 0.5, base[1] + py * b * 0.5),
                        (base[0] - px * b * 0.5, base[1] - py * b * 0.5)]],
                      "SOLID", props=props))
    return recs, s


def notes_block(pos, notes, h: float, title: str = "NOTES:"):
    """Numbered fabrication notes, growing upward from pos (lower-left).
    Returns (records, width, height)."""
    lh = 1.55 * h
    x, y = pos
    recs = []
    lines_txt = [f"{i}. {t}" for i, t in enumerate(notes, start=1)]
    for k, t in enumerate(reversed(lines_txt)):
        recs.append(mtext((x, y + k * lh), t, h, attach=6))
    recs.append(mtext((x, y + len(lines_txt) * lh), title, h, attach=6))
    w = max(text_w(t, h) for t in lines_txt + [title])
    return recs, w, (len(lines_txt) + 1) * lh


# MusaCAD's MTEXT middle-center anchor centers the line BOX, whose width
# carries the trailing advance, so glyphs render a little left of the
# geometric anchor: MC_DX puts them back (center_test.musa). Vertically the
# box used to carry a whole line gap under the last line, so a middle
# attachment rendered a third of a letter HIGH and MC_DY was -0.33 h to
# pull it down. MusaCAD bdf02a5 (2026-12-16) measures the box from the cap
# top to the last baseline, so a one-line block is centred on its point
# and the compensation would now print every balloon number, frame cell
# and datum letter a third of a letter LOW (issue #87).
MC_DX = 0.05   # x h
MC_DY = 0.0    # x h


def cell_text(center, s: str, h: float, props: str = P) -> str:
    """Text visually centered (both axes) at `center` — for FCF cells,
    datum letters, balloon numbers, arrow letters."""
    return mtext((center[0] + MC_DX * h, center[1] + MC_DY * h), s, h,
                 attach=4, props=props)
