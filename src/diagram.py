# SPDX-License-Identifier: LGPL-3.0-or-later
"""A DIAGRAM SHEET: boxes, arrows and words with no model behind them
(issue #63).

A drawing set sometimes has to explain a SYSTEM rather than a part — a
block diagram for review, a flow overview at the front of a set, a wiring
scheme. Every other sheet of this pipeline is built from an analysed
FreeCAD model, so such a sheet could not be made through it at all, and
the only way to produce one was to draw it somewhere else and lose the
title block, the paper handling and both checks with it.

A diagram sheet is a sheet like any other: the project's own title block,
`"paper": "A3L"` or whatever it asks for, the same Layout engine and the
same zero-overlap rule, the value check reading every stated label off
the plotted file and the layout check reading how it came out. The one
thing it does not have is a scale, because there is no model: SCALE reads
NTS.

This module is the diagram's own ALGEBRA — where the boxes go, where each
arrow runs, how the words wrap — and it knows nothing about MusaCAD
records or the Layout engine. draw.build_diagram_sheet turns a plan into
ink and places the labels that need free space (a connector's label, a
group's caption) through the same collision ladder as any other
annotation. Keeping the two apart is what makes the geometry testable
without a sheet.

Everything here is in SHEET UNITS; `u` is the caller's printed-millimetre
converter (SheetContext.mm), so a diagram prints the same size on every
paper.
"""

from __future__ import annotations

import musa_writer as mw
import symbols as sym
from symbols import WAYS as WAYS_SYMBOLS

# ------------------------------------------------------------ constants

REGIONS = ("right", "left", "top", "bottom")
ARROWS = ("one", "two", "none")
ROUTES = ("auto", "hv", "vh")

BOX_TEXT_MM = 3.0          # a block's own label
BOX_PAD_MM = 3.0           # white space inside the box, round the words
MIN_BOX_W_MM = 24.0        # a box narrower than this reads as a connector
MIN_GAP_MM = 12.0          # the room an arrow and its label need between
MAX_GAP_MM = 45.0          # beyond this the arrows read as stray lines
BOX_MARGIN_MM = 4.0        # clear room between the outermost boxes and the
                           # drawing area's edge: a box ON the sheet's own
                           # border line has no side of its own (issue #68)
PANEL_TEXT_MM = 2.5        # a text panel's own words
PANEL_HEAD_MM = 3.0
PANEL_FRAC = 0.30          # of the drawing area, per panel band
PANEL_PAD_MM = 4.0
CONN_LABEL_MM = 2.5
GROUP_PAD_MM = 5.0
TEXT_FLOOR_MM = 2.0        # below this nothing on a fabrication sheet reads
ARROW_MM = 3.0             # arrowhead length


def sheets(m: dict) -> list[dict]:
    """The manifest's diagram sheets, in order. An entry may be switched
    off with `"enabled": false`, as an assembly sheet may."""
    return [d for d in (m.get("diagram_sheets") or [])
            if d.get("enabled", True)]


# ------------------------------------------------------------ the grid

def grid_places(blocks: list[dict]) -> dict:
    """Each block's (row, col) on the diagram's own grid.

    A block states `"at": [row, col]` outright, or `"flow": n` for a place
    in a left-to-right flow (1-based), or neither — and then it takes the
    next free cell of the flow, wrapping at FLOW_COLS, so the shortest
    diagram anybody can state is a list of labels."""
    out, taken = {}, set()
    for b in blocks:
        at = b.get("at")
        if at is not None:
            out[b["id"]] = (int(at[0]), int(at[1]))
            taken.add(out[b["id"]])
    nxt = 0
    for b in blocks:
        if b["id"] in out:
            continue
        flow = b.get("flow")
        if flow is not None:
            cell = (0, int(flow) - 1)
        else:
            while (0, nxt) in taken:
                nxt += 1
            cell = (0, nxt)
            nxt += 1
        out[b["id"]] = cell
        taken.add(cell)
    return out


def box_lines(block: dict) -> list[str]:
    """A block's label as the lines it prints on."""
    lab = block.get("label", block.get("id", ""))
    if isinstance(lab, str):
        return [ln for ln in lab.split("\n")]
    return [str(ln) for ln in lab]


def box_size(blocks: list[dict], u, text_mm=BOX_TEXT_MM):
    """ONE size for every box: the widest label and the tallest.

    Boxes of different sizes in one diagram read as a hierarchy that the
    manifest never stated, so the grid is uniform — which is also what
    makes the arrows meet the edges square."""
    h = u(text_mm)
    pad = u(BOX_PAD_MM)
    pitch = h * mw.MTEXT_LINE_SPACING
    w_text = max((mw.text_w(ln, h) for b in blocks for ln in box_lines(b)),
                 default=0.0)
    n_lines = max((len(box_lines(b)) for b in blocks), default=1)
    return (max(w_text + 2 * pad, u(MIN_BOX_W_MM)),
            max(n_lines * pitch + 2 * pad, 2 * pitch))


def group_reserve(blocks, groups, u, caption_mm=CONN_LABEL_MM):
    """The room the grid has to leave OUTSIDE the outermost boxes, per
    edge, for the group frames drawn round them (issue #68).

    A frame stands GROUP_PAD_MM clear of the boxes it frames, and its
    caption goes above it or below it, so a group framing a block in the
    first or last column — or the top or bottom row — needs that room on
    that side of the grid. Asked for before the grid is laid out, the
    gaps pay for it; asked for afterwards, as it used to be, the frame
    has nowhere to go and a diagram with plenty of room dies."""
    out = {k: 0.0 for k in ("left", "right", "top", "bottom")}
    if not blocks:
        return out
    places = grid_places(blocks)
    rows = max(r for r, _c in places.values()) + 1
    cols = max(c for _r, c in places.values()) + 1
    pad = u(GROUP_PAD_MM)
    # the caption band above or below a frame: its own gap and its ink
    cap = u(1.6) + u(caption_mm) * 1.4
    for g in groups or []:
        ids = [b for b in (g.get("blocks") or []) if b in places]
        if not ids:
            continue
        rs = [places[i][0] for i in ids]
        cs = [places[i][1] for i in ids]
        capped = pad + (cap if str(g.get("caption") or "") else 0.0)
        if min(cs) == 0:
            out["left"] = max(out["left"], pad)
        if max(cs) == cols - 1:
            out["right"] = max(out["right"], pad)
        if min(rs) == 0:                       # row 0 is the TOP row
            out["top"] = max(out["top"], capped)
        if max(rs) == rows - 1:
            out["bottom"] = max(out["bottom"], capped)
    return out


def _grid(blocks, area, u, text_mm=BOX_TEXT_MM, reserve=None, cells=()):
    """The geometry of the diagram's grid, or (None, problem).

    `cells` are further [row, col] places the grid must span — a symbol
    standing in a cell of its own (issue #73) is not a block, but it
    takes a cell, so the grid has to reach it."""
    places = grid_places(blocks)
    rows = max([r for r, _c in places.values()]
               + [int(r) for r, _c in cells] + [0]) + 1
    cols = max([c for _r, c in places.values()]
               + [int(c) for _r, c in cells] + [0]) + 1
    bw, bh = box_size(blocks, u, text_mm)
    ax0, ay0, ax1, ay1 = area
    res = dict(reserve or {})
    m = u(BOX_MARGIN_MM)
    ax0 += m + res.get("left", 0.0)
    ax1 -= m + res.get("right", 0.0)
    ay0 += m + res.get("bottom", 0.0)
    ay1 -= m + res.get("top", 0.0)
    aw, ah = ax1 - ax0, ay1 - ay0

    def gap(span, n, box):
        if n < 2:
            return u(MIN_GAP_MM)
        free = (span - n * box) / (n - 1)
        return max(u(MIN_GAP_MM), min(u(MAX_GAP_MM), free))

    gx = gap(aw, cols, bw)
    gy = gap(ah, rows, bh)
    w = cols * bw + (cols - 1) * gx
    h = rows * bh + (rows - 1) * gy
    if w > aw + 1e-6 or h > ah + 1e-6:
        kept = ("the margin the boxes keep from the border"
                + (" and the group frames round them"
                   if any(res.values()) else ""))
        return None, (
            f"the diagram does not fit: {cols} x {rows} boxes of "
            f"{bw / u(1.0):.0f} x {bh / u(1.0):.0f} mm with the arrows "
            f"between them need {w / u(1.0):.0f} x {h / u(1.0):.0f} mm and "
            f"the room left for them is {max(aw, 0.0) / u(1.0):.0f} x "
            f"{max(ah, 0.0) / u(1.0):.0f} mm, after {kept} "
            "— use a bigger paper, shorter labels, or fewer blocks a row")
    return ({"places": places, "rows": rows, "cols": cols, "bw": bw,
             "bh": bh, "gx": gx, "gy": gy,
             "x0": ax0 + (aw - w) / 2.0, "y1": ay1 - (ah - h) / 2.0},
            None)


def cell_rect(geom, row, col):
    """The rect of one cell of the grid, whether a block stands in it or
    not: a symbol takes a cell as a block does."""
    bx = geom["x0"] + int(col) * (geom["bw"] + geom["gx"])
    by = geom["y1"] - int(row) * (geom["bh"] + geom["gy"])
    return (bx, by - geom["bh"], bx + geom["bw"], by)


def grid_geom(blocks, area, u, text_mm=BOX_TEXT_MM, reserve=None, cells=()):
    """The grid itself, for whoever needs a cell rather than a box."""
    return _grid(blocks, area, u, text_mm, reserve, cells)


def lay_grid(blocks, area, u, text_mm=BOX_TEXT_MM, reserve=None, cells=()):
    """Box rects for every block, centred in `area`, or (None, problem).

    The gaps take whatever room the boxes leave, clamped to the range an
    arrow reads in; a grid that still will not fit says so, naming the
    paper it would need.

    THE GRID KEEPS OFF THE EDGE (issue #68). The gaps used to take
    everything the boxes left, so whenever the gap came out under
    MAX_GAP_MM the grid filled the area exactly and the outermost boxes
    sat ON its edge — which is the sheet's own border line, so the box
    merged with the frame and lost the side it is drawn with, and a
    group frame round such a box could not be placed at all. The room
    the sheet needs out there — BOX_MARGIN_MM, plus whatever `reserve`
    states per edge (group_reserve) — comes off the area FIRST, and the
    gaps shrink to pay for it."""
    if not blocks and not cells:
        return {}, None
    geom, problem = _grid(blocks, area, u, text_mm, reserve, cells)
    if problem:
        return None, problem
    return ({b["id"]: cell_rect(geom, *geom["places"][b["id"]])
             for b in blocks}, None)


# ------------------------------------------------------------ connectors

def _centre(r):
    return ((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0)


def _edge_point(r, side):
    cx, cy = _centre(r)
    return {"left": (r[0], cy), "right": (r[2], cy),
            "top": (cx, r[3]), "bottom": (cx, r[1])}[side]


def route(a, b, mode="auto", tol=1e-6):
    """The polyline an arrow from box `a` to box `b` runs along.

    Boxes in one row or one column are joined straight, edge to edge.
    Anything else takes ONE elbow — out of the side that faces the target,
    along to its centre line, then square into its edge — so every arrow
    on the sheet is horizontal or vertical and two of them crossing is
    visible as a crossing."""
    acx, acy = _centre(a)
    bcx, bcy = _centre(b)
    dx, dy = bcx - acx, bcy - acy
    if abs(dy) <= tol and abs(dx) > tol:
        s = "right" if dx > 0 else "left"
        e = "left" if dx > 0 else "right"
        return [_edge_point(a, s), _edge_point(b, e)]
    if abs(dx) <= tol and abs(dy) > tol:
        s = "top" if dy > 0 else "bottom"
        e = "bottom" if dy > 0 else "top"
        return [_edge_point(a, s), _edge_point(b, e)]
    if mode == "vh":
        s = "top" if dy > 0 else "bottom"
        p0 = _edge_point(a, s)
        e = "left" if dx > 0 else "right"
        p2 = _edge_point(b, e)
        return [p0, (p0[0], p2[1]), p2]
    s = "right" if dx > 0 else "left"
    p0 = _edge_point(a, s)
    e = "bottom" if dy > 0 else "top"
    p2 = _edge_point(b, e)
    return [p0, (p2[0], p0[1]), p2]


def longest_leg(pts):
    """The (start, end) of the polyline's longest straight run — where a
    connector's label goes, because a short leg cannot hold it clear of
    the boxes at either end."""
    best, blen = (pts[0], pts[1]), -1.0
    for p, q in zip(pts, pts[1:]):
        ln = abs(q[0] - p[0]) + abs(q[1] - p[1])
        if ln > blen:
            best, blen = (p, q), ln
    return best


# ------------------------------------------------------------ text panels

def wrap(text: str, limit: int) -> list[str]:
    """Greedy word wrap to `limit` characters (the stroke font is
    monospaced in width terms: every glyph is 0.62 of the text height)."""
    words, lines, cur = str(text).split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if len(trial) <= limit or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def panel_lines(panel: dict, limit: int) -> list[str]:
    """A panel's printed lines: the heading, then the items, numbered when
    the panel is ordered and bulleted when it is not, with every
    continuation line indented under its own item."""
    out = []
    head = panel.get("heading")
    if head:
        out.append(str(head))
    items = list(panel.get("items") or [])
    ordered = panel.get("ordered", True)
    for i, it in enumerate(items, start=1):
        tag = f"{i}. " if ordered else "- "
        body = wrap(str(it), max(8, limit - len(tag)))
        out.append(tag + body[0])
        out += [" " * len(tag) + c for c in body[1:]]
    return out


def panel_block(panel, width, u, text_mm=PANEL_TEXT_MM):
    """(lines, height, text height) for a panel wrapped to `width`, or
    (None, 0, 0) when nothing down to the legibility floor fits.

    The heading prints one size up from the items; the block's height is
    measured as MusaCAD lays MTEXT out, so what is claimed is what prints."""
    mm = text_mm
    while mm >= TEXT_FLOOR_MM - 1e-9:
        h = u(mm)
        limit = max(8, int(width / (0.62 * h)))
        lines = panel_lines(panel, limit)
        if max(mw.text_w(ln, h) for ln in lines) <= width + 1e-6:
            pitch = h * mw.MTEXT_LINE_SPACING
            return lines, len(lines) * pitch, h
        mm -= 0.25
    return None, 0.0, 0.0


def panel_regions(panels, area, u):
    """The band each panel takes and what is left for the boxes.

    A panel names a REGION of the sheet ("right", "left", "top",
    "bottom"); panels sharing one stack along it. The boxes get what the
    bands leave, which is why a diagram with a tall list on the right is
    drawn narrower rather than over the words."""
    ax0, ay0, ax1, ay1 = area
    pad = u(PANEL_PAD_MM)
    bands, rest = [], [ax0, ay0, ax1, ay1]
    for region in REGIONS:
        mine = [p for p in panels if p.get("at", "right") == region]
        if not mine:
            continue
        if region in ("right", "left"):
            w = max(u(40.0), (ax1 - ax0) * PANEL_FRAC)
            if region == "right":
                band = (rest[2] - w, rest[1], rest[2], rest[3])
                rest[2] -= w + pad
            else:
                band = (rest[0], rest[1], rest[0] + w, rest[3])
                rest[0] += w + pad
        else:
            hh = (ay1 - ay0) * PANEL_FRAC
            if region == "top":
                band = (rest[0], rest[3] - hh, rest[2], rest[3])
                rest[3] -= hh + pad
            else:
                band = (rest[0], rest[1], rest[2], rest[1] + hh)
                rest[1] += hh + pad
        n = len(mine)
        y1 = band[3]
        step = (band[3] - band[1]) / n
        for p in mine:
            bands.append((p, (band[0], y1 - step, band[2], y1)))
            y1 -= step
    return bands, tuple(rest)


# ------------------------------------------------------------ the claims

def claims(spec: dict) -> list[str]:
    """Every string this sheet must PRINT — what the value check reads the
    plotted file against. A label the manifest states and the sheet does
    not carry is the one fault a diagram can hide, since there is no model
    to disagree with."""
    out = []
    for b in spec.get("blocks") or []:
        out += [ln for ln in box_lines(b) if ln.strip()]
    for c in spec.get("connectors") or []:
        if c.get("label"):
            out.append(str(c["label"]))
    for p in spec.get("panels") or []:
        if p.get("heading"):
            out.append(str(p["heading"]))
        out += [str(i) for i in (p.get("items") or [])]
    for g in spec.get("groups") or []:
        if g.get("caption"):
            out.append(str(g["caption"]))
    # a symbol's designation and value, and the names its own figure
    # carries — a matrix's rows and columns, a multipole's pole count
    # (issue #73): nothing else on the sheet says which symbol is which
    for sp in spec.get("symbols") or []:
        for key in ("ref", "value", "note"):
            if sp.get(key):
                out.append(str(sp[key]))
        out += [str(r) for r in (sp.get("rows") or [])]
        out += [str(c) for c in (sp.get("cols") or [])]
        if sp.get("type") in WAYS_SYMBOLS and sp.get("ways") is not None:
            out.append(str(int(sp["ways"])))
    return out


# ------------------------------------------------------------ the lock

def problems(m: dict) -> list[str]:
    """What is wrong with the manifest's diagram sheets, in the words the
    lock prints. A diagram has no model to check it against, so the
    manifest IS the drawing: an unknown block id or a missing drawing
    number cannot be caught anywhere else."""
    out = []
    seen = {}
    for i, spec in enumerate(m.get("diagram_sheets") or []):
        who = f'diagram sheet {i + 1} ({spec.get("drg_no", "no drg_no")})'
        if not isinstance(spec, dict):
            out.append(f"{who}: must be an object")
            continue
        kind = spec.get("kind", "diagram")
        if kind != "diagram":
            out.append(f'{who}: "kind" is "{kind}" — a diagram sheet\'s kind '
                       'is "diagram"')
        for key in ("drg_no", "description"):
            if not str(spec.get(key) or "").strip():
                out.append(f'{who}: states no "{key}" — every sheet carries '
                           "its own number and description in the title "
                           "block")
        drg = str(spec.get("drg_no") or "")
        if drg and drg in seen:
            out.append(f"{who}: DRG NO. {drg} is already "
                       f"{seen[drg]}'s — two sheets cannot share a number")
        elif drg:
            seen[drg] = who
        blocks = spec.get("blocks") or []
        if not blocks and not (spec.get("symbols") or []):
            out.append(f"{who}: states no blocks — a diagram sheet with no "
                       "boxes draws nothing")
        ids = set()
        for b in blocks:
            bid = str(b.get("id") or "")
            if not bid:
                out.append(f"{who}: a block states no \"id\" — the "
                           "connectors name their blocks by it")
                continue
            if bid in ids:
                out.append(f'{who}: two blocks are both "{bid}" — an id '
                           "names one box")
            ids.add(bid)
            if not [ln for ln in box_lines(b) if ln.strip()]:
                out.append(f'{who}: block "{bid}" states no label')
            at = b.get("at")
            if at is not None and (not isinstance(at, (list, tuple))
                                   or len(at) != 2):
                out.append(f'{who}: block "{bid}" states "at": {at!r} — a '
                           "grid place is [row, col]")
        # GRAPHICAL SYMBOLS (issue #73): a symbol is an item of the
        # diagram like a block, and a wire may end on one, or on one of
        # its own named connection points
        ends = set(ids)
        for j, sp in enumerate(spec.get("symbols") or []):
            at = f'{who}: symbol {j + 1}'
            if not isinstance(sp, dict):
                out.append(f"{at} must be an object")
                continue
            ref = str(sp.get("ref") or "")
            if ref:
                at = f'{who}: symbol {ref}'
            probs = sym.problems(sp, at, blocks=ids)
            out += probs
            if not ref:
                out.append(f"{at} states no \"ref\" — a symbol is named by "
                           "its reference designation (IEC 81346-2), and "
                           "the wires reach it by that name")
                continue
            if ref in ends:
                out.append(f"{at} is already the name of a block or "
                           "another symbol on this sheet")
            ends.add(ref)
            # the points a wire may end on are the library's own answer,
            # asked only of a symbol it can draw: a spec it has already
            # refused is not one it can be asked to build
            if not probs:
                for port in sym.build(sp, 1.0)["ports"]:
                    ends.add(f"{ref}.{port}")
        for c in spec.get("connectors") or []:
            for end in ("from", "to"):
                ref = str(c.get(end) or "")
                if ref not in ends:
                    out.append(f'{who}: a connector\'s "{end}" is '
                               f'"{ref}", which is no block, symbol or '
                               "connection point of this sheet")
            arrow = c.get("arrow", "one")
            if arrow not in ARROWS:
                out.append(f'{who}: a connector states "arrow": '
                           f'"{arrow}" — one of {", ".join(ARROWS)}')
            rmode = c.get("route", "auto")
            if rmode not in ROUTES:
                out.append(f'{who}: a connector states "route": '
                           f'"{rmode}" — one of {", ".join(ROUTES)}')
        for p in spec.get("panels") or []:
            at = p.get("at", "right")
            if at not in REGIONS:
                out.append(f'{who}: a panel states "at": "{at}" — one of '
                           f'{", ".join(REGIONS)}')
            if not (p.get("items") or p.get("heading")):
                out.append(f"{who}: a panel states neither a heading nor "
                           "any items")
        for g in spec.get("groups") or []:
            members = [str(x) for x in (g.get("blocks") or [])]
            if not members:
                out.append(f"{who}: a group frames no blocks")
            for bid in members:
                if bid not in ids:
                    out.append(f'{who}: a group frames "{bid}", which is no '
                               "block of this sheet")
    return out
