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

import math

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
# the other distances an edge of the frame may stand off its units when
# a wire runs along the first one, or a word or another unit is under it
# (issue #92), nearest the usual one first; and how far it keeps from a
# line drawn beside it
GROUP_PADS_MM = (5.0, 4.5, 5.5, 4.0, 6.0, 3.5, 6.5, 3.0, 7.0, 2.5, 7.5,
                 8.0, 8.5, 9.0, 9.5, 10.0, 11.0, 12.0, 14.0, 16.0, 18.0,
                 20.0)
GROUP_CLEAR_MM = 2.0
TEXT_FLOOR_MM = 2.0        # below this nothing on a fabrication sheet reads
ARROW_MM = 3.0             # arrowhead length

# SIGNAL TYPES AND THE LEGEND THAT EXPLAINS THEM (issue #71,
# IEC 61082-1). The reader has to tell a high-voltage measurement line
# from a low-level one, a control line from a data link, at a glance —
# which is a LINE TYPE and a line WEIGHT, and is worth nothing without a
# legend saying what each one means.
# MusaCAD's own Linetype enum holds four patterns; everything else is a
# loaded LTYPEDEF, the machinery a zone's phantom outline already uses
# (issue #66), authored in PRINTED millimetres so a style reads the same
# at every sheet scale.
BUILTIN_STYLES = {"continuous": 0, "dashed": 1, "dash_dot": 2,
                  "short_dashed": 3}
LOADED_STYLES = {
    "dotted": ("DOTTED", "Dotted . . . . . . . .", (0.0, -1.2)),
    "dash_dot_dot": ("PHANTOM", "Phantom ____ __ __ ____ __ __",
                     (8.0, -1.5, 1.5, -1.5, 1.5, -1.5)),
}
LINE_STYLES = tuple(BUILTIN_STYLES) + tuple(LOADED_STYLES)
# A GROUP FRAME'S OWN LINETYPE (issue #92), which no signal type can
# take: it is not in LINE_STYLES, so the lock refuses it as a style. The
# frame used to be drawn in the Center pattern, which IS the `dash_dot`
# signal style and reads as `dashed` beside a bundle of control wires,
# and a reader could not tell the frame's edge from the wires in the lane
# it ran down. A boundary is a long-dash/short-dash line in IEC 61082-1;
# three short dashes tell it from every style a signal can state.
GROUP_LINETYPE = ("BOUNDARY", "Boundary _____ _ _ _ _____ _ _ _",
                  (14.0, -1.5, 1.5, -1.5, 1.5, -1.5, 1.5, -1.5))
DEFAULT_WEIGHT_MM = 0.25   # MusaCAD's own default, and the sheet's
MIN_WEIGHT_MM = 0.05
MAX_WEIGHT_MM = 2.55       # the record carries hundredths in one byte
# A TABLE ON A DIAGRAM SHEET (issue #72): a connector pin-out, a state
# table, a schedule of terminal assignments. A table is clearer than a
# list for anything with the same few fields over and over, and a panel
# (#63) could only carry a list.
TABLE_PAD_MM = 1.2         # inside a cell, each side of its text
TABLE_ROW_PAD_FRAC = 0.25  # of the text height, over and under a row's ink
TABLE_HEAD_GAP_MM = 1.0    # between the table's own heading and its grid

LEGEND_SAMPLE_MM = 14.0    # the piece of line a legend row shows
LEGEND_GAP_MM = 3.0        # between that sample and the name it explains
LEGEND_HEADING = "SIGNAL TYPES"

# A UNIT'S CONNECTORS, AND THE WIRES BETWEEN THEIR TERMINALS (issue #70,
# IEC 61082-1). An interconnection diagram shows each unit with its
# connectors — a reference designation, a number of ways, the name of
# every terminal used — and runs each wire from a named terminal to a
# named terminal, so the reader follows one signal pin to pin.
# FLOW-CHART SHAPES (issue #74, ISO 5807). A procedure drawn as a flow
# chart says what KIND of step each box is by its SHAPE, and a reader of
# flow charts reads the shape before the words: a rhombus is a question,
# a rounded end is where the chart starts or stops. A diagram sheet had
# uniform rectangles and nothing else, so a decision could not be drawn
# as a decision and its branches could not be labelled as outcomes.
# Every plain box stays ONE size — boxes of different sizes read as a
# hierarchy nobody stated — and each shape is drawn to fill its own
# cell, so the flow lines still meet the symbols square.
SHAPES = ("process", "terminator", "decision", "io")
FLOWS = ("right", "down")
STEP_TEXT_MM = 2.5         # an optional step number, beside its own symbol
STEP_GAP_MM = 1.2          # between that number and the symbol it numbers
# ISO 5807 fixes the SHAPES, not their proportions. The terminator is
# drawn here with semicircular ends (radius = half the symbol's height),
# and the input/output parallelogram leans right by this fraction of its
# height — both are the usual drawing-office figures and come from
# secondary sources, not from the standard's own text (interp.).
IO_SLANT_FRAC = 0.30

PORT_SIDES = ("left", "right", "top", "bottom")
PORT_DEPTH_MM = 3.0        # the connector box drawn inside the unit's outline
PORT_TEXT_MM = 2.2         # a terminal name
PORT_REF_MM = 2.5          # the connector's own designation
PORT_PITCH_MM = 4.0        # from one way to the next
PORT_END_MM = 2.0          # from the connector's end to its first way
PORT_GAP_MM = 4.0          # between two connectors on one side
PORT_NAME_GAP_MM = 1.0     # between the connector box and its names
WIRE_STUB_MM = 5.0         # how far a wire leaves its terminal before it turns
# THE ROOM BETWEEN WIRES (issue #82). Two wires drawn closer than
# WIRE_GAP_MM print as one heavy line, which reads as one conductor; a
# wire nearer a word than WIRE_TEXT_CLEAR_MM strikes it through. A wire
# whose planned route breaks either takes another lane, the lanes being
# WIRE_LANE_MM apart on one grid for the whole sheet, so two wires that
# both had to move still land on different lanes.
WIRE_GAP_MM = 1.5
WIRE_TEXT_CLEAR_MM = 0.6
WIRE_LANE_MM = 2.5
WIRE_WINDOW_MM = 20.0      # how far round its ends a re-routed wire looks
WIRE_TRIES = 6000          # routes tried for one wire before the best is kept
WIRE_MIN_STUB_MM = 2.0     # the shortest lead a re-routed wire may turn at
JUNCTION_R_MM = 0.7        # the dot where wires join (IEC 617 03-02-01)


def sheets(m: dict) -> list[dict]:
    """The manifest's diagram sheets, in order, each RESOLVED against the
    manifest it came from. An entry may be switched off with
    `"enabled": false`, as an assembly sheet may."""
    return [resolve(m, d) for d in (m.get("diagram_sheets") or [])
            if d.get("enabled", True)]


def resolve(m: dict, spec: dict) -> dict:
    """A sheet with what the MANIFEST states for it filled in: the
    `signal_types` a set shares (issue #71), which a sheet may restate
    for itself where one sheet differs.

    They are resolved here, once, so that everything downstream — the
    lock, the builder, the claims the value check reads — sees one
    self-contained sheet and no two of them can disagree about what a
    signal means. A sheet that states its own, and a manifest that
    states none, are untouched."""
    if spec.get("signal_types") is not None or not m.get("signal_types"):
        return spec
    return dict(spec, signal_types=m["signal_types"])


# ------------------------------------------------------------ the grid

def grid_places(blocks: list[dict], flow: str = "right") -> dict:
    """Each block's (row, col) on the diagram's own grid.

    A block states `"at": [row, col]` outright, or `"flow": n` for a
    place in the sheet's own flow (1-based), or neither — and then it
    takes the next free cell of that flow, so the shortest diagram
    anybody can state is a list of labels.

    The flow runs LEFT TO RIGHT by default, which is every diagram drawn
    before issue #74, and TOP TO BOTTOM when the sheet says `"flow":
    "down"` — which is how a procedure is read."""
    down = str(flow) == "down"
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
        step = b.get("flow")
        if step is not None:
            cell = (int(step) - 1, 0) if down else (0, int(step) - 1)
        else:
            while ((nxt, 0) if down else (0, nxt)) in taken:
                nxt += 1
            cell = (nxt, 0) if down else (0, nxt)
            nxt += 1
        out[b["id"]] = cell
        taken.add(cell)
    return out


# -------------------------------------------------- the flow-chart shapes

def shape_of(block: dict) -> str:
    """What KIND of step this block is (issue #74, ISO 5807). Unstated,
    it is the process rectangle every block has always been."""
    return str(block.get("shape") or "process")


def shape_outer(shape: str, w: float, h: float) -> tuple:
    """The symbol that holds a label of `w` x `h`.

    A rhombus inscribed in a box has half its width and half its
    height, so a decision asking the same question needs twice the box
    — which is why the symbol is sized from the label and not the other
    way round. Every plain box is still one size."""
    if shape == "decision":
        return (2.0 * w, 2.0 * h)
    if shape == "terminator":     # a semicircular end each side
        return (w + h, h)
    if shape == "io":
        return (w + 2.0 * IO_SLANT_FRAC * h, h)
    return (w, h)


def shape_inner(shape: str, rect) -> tuple:
    """The room a symbol of this shape leaves for its own label — the
    biggest upright rectangle inside it."""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    if shape == "decision":
        return (cx - w / 4.0, cy - h / 4.0, cx + w / 4.0, cy + h / 4.0)
    if shape == "terminator":
        return (x0 + h / 2.0, y0, x1 - h / 2.0, y1)
    if shape == "io":
        s = IO_SLANT_FRAC * h
        return (x0 + s, y0, x1 - s, y1)
    return rect


def shape_edge(shape: str, rect, side: str) -> tuple:
    """Where a flow line meets this symbol on the given side.

    For every shape but one these are the sides' own mid-points: a
    rhombus's are its four VERTICES, and a terminator's are the extreme
    of each end arc and the middle of each straight.

    A parallelogram leans, so its SLOPING sides are met half a lean in
    from the box — a line stopping at the box's edge would stop short of
    the symbol. Its top and bottom are straight and the box's own centre
    line crosses both, so a flow line running down the column meets them
    where it always did, square."""
    if shape != "io":
        return _edge_point(rect, side)
    x0, y0, x1, y1 = rect
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    s = IO_SLANT_FRAC * (y1 - y0) / 2.0
    return {"left": (x0 + s, cy), "right": (x1 - s, cy),
            "top": (cx, y1), "bottom": (cx, y0)}[side]


def box_lines(block: dict) -> list[str]:
    """A block's label as the lines it prints on."""
    lab = block.get("label", block.get("id", ""))
    if isinstance(lab, str):
        return [ln for ln in lab.split("\n")]
    return [str(ln) for ln in lab]


def box_size(blocks: list[dict], u, text_mm=BOX_TEXT_MM):
    """The biggest size any block on the sheet needs.

    This WAS every cell of the grid: boxes of different sizes read as a
    hierarchy the manifest never stated, so the grid was uniform, and a
    unit with CONNECTORS (issue #70) made the one cell grow to hold it —
    every cell, its neighbours' included. Since issue #78 each column
    and row is sized to its own items (item_needs) and this is only the
    biggest of them: what a diagram with no connectors still has
    everywhere, and what the fit message names when every cell is it."""
    w, ht = plain_size(blocks, u, text_mm)
    for b in blocks:
        if ports(b):
            bw, bh = block_size(b, u, text_mm)
            w, ht = max(w, bw), max(ht, bh)
    return w, ht


def plain_size(blocks: list[dict], u, text_mm=BOX_TEXT_MM):
    """The ONE size every box with no connectors is drawn at: the
    biggest any of them needs. Where no block has connectors this is the
    cell itself, so such a diagram is the diagram it always was, byte
    for byte."""
    h = u(text_mm)
    pad = u(BOX_PAD_MM)
    pitch = h * mw.MTEXT_LINE_SPACING
    plain = [b for b in blocks if not ports(b)]
    # each block asks for the SYMBOL its own shape needs round its own
    # words (issue #74) — a rhombus asking the same question is twice
    # the box — and the cell is the biggest of them, so the grid is
    # still one size. Where every block is a process rectangle this is
    # the widest label and the deepest, exactly as it always was.
    want = [shape_outer(shape_of(b),
                        max((mw.text_w(ln, h) for ln in box_lines(b)),
                            default=0.0) + 2 * pad,
                        max(len(box_lines(b)), 1) * pitch + 2 * pad)
            for b in plain]
    w_box = max((w for w, _h in want), default=2 * pad)
    h_box = max((hh for _w, hh in want), default=pitch + 2 * pad)
    return (max(w_box, u(MIN_BOX_W_MM)), max(h_box, 2 * pitch))


# -------------------------------------------------- connectors on a unit

def ports(block: dict) -> list[dict]:
    """A block's connectors, normalised (issue #70).

    Each states a designation (`ref`), the side of the unit it sits on,
    how many ways it has and the name of each terminal in order. A port
    with more names than ways has as many ways as names — the names are
    the terminals actually used, and a drawing shows the ones it names."""
    out = []
    for p in block.get("ports") or []:
        terms = [str(x) for x in (p.get("terminals") or [])]
        ways = max(int(p.get("ways") or 0), len(terms))
        out.append({"ref": str(p.get("ref") or ""), "ways": ways,
                    "side": str(p.get("side") or "right"),
                    "terminals": terms + [""] * (ways - len(terms))})
    return out


def port_len(port: dict, u) -> float:
    """The connector box itself: a way every PORT_PITCH, with an end at
    each end."""
    return 2 * u(PORT_END_MM) + max(port["ways"] - 1, 0) * u(PORT_PITCH_MM)


def port_band(port: dict, u) -> float:
    """The room the connector's own designation asks for, along the side
    it stands on.

    Down a side it prints ABOVE the box, so one line of text is all the
    room it needs. ALONG THE TOP or the bottom it prints beside the box,
    where the room it needs is its own WIDTH — given a line's height
    there, "-X4" overran its band and printed on the unit's corner,
    against the designation of the connector down that side."""
    if not port["ref"]:
        return 0.0
    if port["side"] in ("top", "bottom"):
        return mw.text_w(port["ref"], u(PORT_REF_MM)) + 2 * u(PORT_NAME_GAP_MM)
    return u(PORT_REF_MM) * 1.8


def port_span(port: dict, u) -> float:
    """How much of its side the connector takes, the band its own
    designation prints in included."""
    return port_len(port, u) + port_band(port, u)


def port_depth(port: dict, u) -> float:
    """How far into the unit the connector reaches: its own box, and the
    column its terminal names read into."""
    h = u(PORT_TEXT_MM)
    names = max((mw.text_w(t, h) for t in port["terminals"] if t),
                default=0.0)
    return u(PORT_DEPTH_MM) + (u(PORT_NAME_GAP_MM) + names if names else 0.0)


def _side_needs(ps, u) -> tuple[dict, dict]:
    """(how deep each side's connectors reach, how much of each side they
    take) — two connectors on one side stack along it."""
    deep = {s: 0.0 for s in PORT_SIDES}
    run = {s: 0.0 for s in PORT_SIDES}
    for p in ps:
        s = p["side"] if p["side"] in PORT_SIDES else "right"
        deep[s] = max(deep[s], port_depth(p, u))
        run[s] += port_span(p, u) + (u(PORT_GAP_MM) if run[s] else 0.0)
    return deep, run


def block_size(block: dict, u, text_mm=BOX_TEXT_MM) -> tuple:
    """What THIS block needs: its label, and room for its own connectors
    and their terminal names (issue #70).

    A block with no ports is the uniform box it has always been — boxes
    of different sizes read as a hierarchy the manifest never stated, so
    that rule stands for every block that does not have to break it."""
    h = u(text_mm)
    pad = u(BOX_PAD_MM)
    pitch = h * mw.MTEXT_LINE_SPACING
    lines = box_lines(block)
    w = max((mw.text_w(ln, h) for ln in lines), default=0.0) + 2 * pad
    ht = max(len(lines), 1) * pitch + 2 * pad
    ps = ports(block)
    if not ps:
        return max(w, u(MIN_BOX_W_MM)), max(ht, 2 * pitch)
    deep, run = _side_needs(ps, u)
    # a connector keeps clear of the unit's own corners: its designation
    # prints at the end of its band, and on the outline itself the two
    # would read as one mark
    edge = 2 * u(PORT_NAME_GAP_MM)
    # and of the CORNERS (issue #82): a connector along the top or the
    # bottom keeps out of the room the connectors down the sides take,
    # their names included — in that corner the bottom connector's
    # designation printed over the last name of the one down the left.
    # With connectors on one side only, both depths are nil.
    # The names down a side read ACROSS the unit and the names along the
    # top or bottom read UP it, so only the first can reach into the
    # corner the second stands in; the side connectors keep their place.
    sides = deep["left"] + deep["right"]
    w = max(w + deep["left"] + deep["right"],
            run["top"] + edge + (sides if run["top"] else 0.0),
            run["bottom"] + edge + (sides if run["bottom"] else 0.0),
            u(MIN_BOX_W_MM))
    ht = max(ht + deep["top"] + deep["bottom"], run["left"] + edge,
             run["right"] + edge, 2 * pitch)
    return w, ht


def label_rect(block: dict, rect, u):
    """Where the unit's own label is centred: what its connectors leave
    of the box (issue #70). A unit with a connector down one side has
    less room than its outline suggests, and a label centred on the
    outline runs into the terminal names. With no ports this is the box
    itself, to the byte."""
    deep, _run = _side_needs(ports(block), u)
    # and what its own SHAPE leaves of it (issue #74): a rhombus holds
    # half the box each way, and a label centred on the outline would
    # run out through the slopes
    inner = shape_inner(shape_of(block), rect)
    return (inner[0] + deep["left"], inner[1] + deep["bottom"],
            inner[2] - deep["right"], inner[3] - deep["top"])


def port_geom(block: dict, rect, u) -> list[dict]:
    """Every connector of this block as it is drawn: its own box, where
    its designation goes, and the connection POINT of each way — on the
    unit's outline, where a wire can reach it — with the direction a wire
    leaves in and where that way's name is printed.

    Connectors on one side are stacked along it and the stack is centred,
    so a unit with one connector has it in the middle of its side and one
    with two has them evenly placed."""
    out = []
    x0, y0, x1, y1 = rect
    ps = ports(block)
    deep, run = _side_needs(ps, u)
    at = {}
    for s in PORT_SIDES:
        # centred in what the connectors on the two sides beside it leave
        # of this one (issue #82): nothing, where they have none
        if s in ("left", "right"):
            mid = (y0 + y1) / 2.0
        else:
            mid = ((x0 + deep["left"]) + (x1 - deep["right"])) / 2.0 \
                if deep["left"] or deep["right"] else (x0 + x1) / 2.0
        at[s] = mid + run[s] / 2.0      # the near end of the first one
    depth = u(PORT_DEPTH_MM)
    gap = u(PORT_NAME_GAP_MM)
    pitch = u(PORT_PITCH_MM)
    end = u(PORT_END_MM)
    for p in ps:
        s = p["side"] if p["side"] in PORT_SIDES else "right"
        span = port_span(p, u)
        ref_band = port_band(p, u)
        pts, names = [], []
        if s in ("left", "right"):
            # stacked DOWN the side, the designation above the box
            top = at[s]
            at[s] -= span + u(PORT_GAP_MM)
            bx = (x0, top - span, x0 + depth, top - ref_band) if s == "left" \
                else (x1 - depth, top - span, x1, top - ref_band)
            edge = x0 if s == "left" else x1
            direction = (-1.0, 0.0) if s == "left" else (1.0, 0.0)
            ref_at = ((bx[0], top), 0) if s == "left" else ((bx[2], top), 2)
            for i in range(p["ways"]):
                y = bx[3] - end - i * pitch
                pts.append((edge, y))
                nx = bx[2] + gap if s == "left" else bx[0] - gap
                names.append(((nx, y), 3 if s == "left" else 5, 0.0))
        else:
            # along the top or the bottom, the names reading upwards
            left = at[s] - run[s]
            at[s] = left + span + u(PORT_GAP_MM) + run[s]
            x_ref = left
            bx = (x_ref + ref_band, y1 - depth, x_ref + span, y1) \
                if s == "top" else (x_ref + ref_band, y0,
                                    x_ref + span, y0 + depth)
            edge = y1 if s == "top" else y0
            direction = (0.0, 1.0) if s == "top" else (0.0, -1.0)
            # the designation stands in its own band, beside the box and
            # INSIDE the unit, at the box's own height
            ref_at = (((bx[0] - gap, y1 - depth / 2.0), 5) if s == "top"
                      else ((bx[0] - gap, y0 + depth / 2.0), 5))
            for i in range(p["ways"]):
                x = bx[0] + end + i * pitch
                pts.append((x, edge))
                ny = bx[1] - gap if s == "top" else bx[3] + gap
                names.append(((x, ny), 5 if s == "top" else 3, math.pi / 2))
        out.append({"port": p, "side": s, "box": bx, "ref_at": ref_at,
                    "points": pts, "names": names, "dir": direction})
    return out


def terminal_points(block: dict, rect, u) -> dict:
    """{"<port ref>.<terminal name>": (point, outward direction)} for every
    named terminal of this block — what a wire's end names (issue #70)."""
    out = {}
    for g in port_geom(block, rect, u):
        ref = g["port"]["ref"]
        for name, pt in zip(g["port"]["terminals"], g["points"]):
            if name:
                out[f"{ref}.{name}"] = (pt, g["dir"])
    return out


# ------------------------------------------------------------- the wires

def _tidy(pts, tol=1e-9):
    """A polyline with its repeated and collinear points dropped, so a
    straight wire is one segment and a corner is one corner."""
    out = []
    for p in pts:
        if out and abs(p[0] - out[-1][0]) < tol and abs(p[1] - out[-1][1]) < tol:
            continue
        out.append(p)
    i = 1
    while i < len(out) - 1:
        a, b, c = out[i - 1], out[i], out[i + 1]
        if (abs(a[0] - b[0]) < tol and abs(b[0] - c[0]) < tol) or \
                (abs(a[1] - b[1]) < tol and abs(b[1] - c[1]) < tol):
            del out[i]
        else:
            i += 1
    return out


def wire_route(a, a_dir, b, b_dir, stub, lane=None):
    """The orthogonal polyline from one terminal to another (issue #70).

    A wire leaves its connection point along the connector's OWN outward
    direction — square to the unit, as a wire on an interconnection
    diagram is drawn — goes as far as the stub, and then turns: through
    the lane half way between the two, when both leave the same axis, and
    through one corner when they leave different ones. Every leg is
    horizontal or vertical, so two wires crossing is visible as a
    crossing.

    THE STUB IS NOT NEGOTIABLE: the single corner is taken only where it
    lies AHEAD of the first stub. Behind it the wire turned before it had
    cleared the unit at all — and where the far terminal stood behind the
    near one, a right-hand connector's wire left GOING LEFT, which reads
    as a wire leaving the wrong way. There the route takes the far end's
    own stub lane instead: one corner more, and square at both ends."""
    p1 = (a[0] + a_dir[0] * stub, a[1] + a_dir[1] * stub)
    p2 = (b[0] + b_dir[0] * stub, b[1] + b_dir[1] * stub)
    horiz_a = abs(a_dir[0]) > abs(a_dir[1])
    horiz_b = abs(b_dir[0]) > abs(b_dir[1])
    if horiz_a and horiz_b:
        x = (p1[0] + p2[0]) / 2.0 if lane is None else lane
        mid = [(x, p1[1]), (x, p2[1])]
    elif not horiz_a and not horiz_b:
        y = (p1[1] + p2[1]) / 2.0 if lane is None else lane
        mid = [(p1[0], y), (p2[0], y)]
    elif horiz_a:
        mid = ([(p2[0], p1[1])] if (p2[0] - p1[0]) * a_dir[0] >= 0.0
               else [(p1[0], p2[1])])
    else:
        mid = ([(p1[0], p2[1])] if (p2[1] - p1[1]) * a_dir[1] >= 0.0
               else [(p2[0], p1[1])])
    return _tidy([a, p1] + mid + [p2, b])


def _axis(d) -> str:
    """Which way a wire leaves its terminal: along x ("h") or along y."""
    return "h" if abs(d[0]) > abs(d[1]) else "v"


def _legs_cross(p, q, r, t, tol=1e-9) -> bool:
    """Whether two axis-aligned legs meet anywhere but at a shared end —
    a crossing, or a run one of them lies along."""
    ph, rh = abs(p[1] - q[1]) < tol, abs(r[1] - t[1]) < tol
    if ph != rh:
        h, v = ((p, q), (r, t)) if ph else ((r, t), (p, q))
        x0, x1 = sorted((h[0][0], h[1][0]))
        y0, y1 = sorted((v[0][1], v[1][1]))
        return (x0 + tol < v[0][0] < x1 - tol
                and y0 + tol < h[0][1] < y1 - tol)
    if ph:                                   # both horizontal
        if abs(p[1] - r[1]) > tol:
            return False
        a0, a1 = sorted((p[0], q[0]))
        b0, b1 = sorted((r[0], t[0]))
    else:                                    # both vertical
        if abs(p[0] - r[0]) > tol:
            return False
        a0, a1 = sorted((p[1], q[1]))
        b0, b1 = sorted((r[1], t[1]))
    return min(a1, b1) - max(a0, b0) > tol


def crossings(routes) -> int:
    """How many times these wires cross or lie along one another."""
    n = 0
    for i, one in enumerate(routes):
        for other in routes[i + 1:]:
            for p, q in zip(one, one[1:]):
                for r, t in zip(other, other[1:]):
                    if _legs_cross(p, q, r, t):
                        n += 1
    return n


def lane_plan(ends, stub, tol=1e-6, gap=None, min_stub=None) -> dict:
    """A LANE OF ITS OWN for every wire that has to jog (issue #70).

    Two terminals facing each other are joined through a lane between
    them, and one lane for all of them puts their legs ON TOP of each
    other. Two wires drawn over each other cannot be followed at all,
    which is worse than a crossing — a crossing at least reads as one —
    so each is given its own lane, spread evenly across the room between
    the two stubs.

    WHICH ORDER is the question the fan asks everywhere else in this
    pipeline, and it is answered the same way: both orders are routed
    and the one that crosses less often is kept (a tie keeps the plain
    one). A bundle running pin to pin then comes out as a clean fan,
    whichever way it climbs.

    `ends` is [(a, a_dir, b, b_dir)] in the order the wires are drawn;
    the answer is {index: lane coordinate} and names only the wires that
    ask for one. A wire that runs straight, or that turns a corner of
    its own, is not in it and is routed exactly as before."""
    groups: dict = {}
    for i, (a, a_dir, b, b_dir) in enumerate(ends):
        if _axis(a_dir) != _axis(b_dir):
            continue                       # one corner of its own
        horiz = _axis(a_dir) == "h"
        p1 = (a[0] + a_dir[0] * stub, a[1] + a_dir[1] * stub)
        p2 = (b[0] + b_dir[0] * stub, b[1] + b_dir[1] * stub)
        k, c = (0, 1) if horiz else (1, 0)
        if abs(a[c] - b[c]) < tol:
            continue                       # straight: it needs no lane
        span = tuple(sorted((round(p1[k], 6), round(p2[k], 6))))
        groups.setdefault(("h" if horiz else "v",) + span, []).append(i)
    out = {}
    for key, members in groups.items():
        lo, hi = key[1], key[2]
        k, c = (0, 1) if key[0] == "h" else (1, 0)
        # TOO TIGHT TO TELL APART (issue #82): lanes spread evenly
        # between two stubs that leave little room come closer than two
        # wires can be told apart, and print as one bar. Where they
        # would, the leads are shortened to make the room.
        facing = all(ends[i][1][k] * (ends[i][2][k] - ends[i][0][k]) > 0
                     and ends[i][3][k] * (ends[i][0][k] - ends[i][2][k]) > 0
                     for i in members)
        if gap is not None and min_stub is not None and facing and \
                (hi - lo) / (len(members) + 1.0) < gap:
            give = stub - min_stub
            lo, hi = lo - give, hi + give

        def order_key(i, k=k, c=c):
            a, _ad, b, _bd = ends[i]
            low = a if a[k] <= b[k] else b
            return (low[c], i)

        best = None
        for down in (True, False):
            ordered = sorted(members, key=order_key, reverse=down)
            lanes = {i: lo + (j + 1) * (hi - lo) / (len(ordered) + 1.0)
                     for j, i in enumerate(ordered)}
            routes = [wire_route(*ends[i], stub, lane=lanes[i])
                      for i in members]
            n = crossings(routes)
            if best is None or n < best[0]:
                best = (n, lanes)
        out.update(best[1])
    return out


def _seg_hits_rect(p, q, r, tol=1e-9):
    """Whether an axis-aligned segment passes through a rect's inside."""
    x0, y0, x1, y1 = r
    if abs(p[1] - q[1]) < tol:                      # horizontal
        if not (y0 + tol < p[1] < y1 - tol):
            return False
        lo, hi = min(p[0], q[0]), max(p[0], q[0])
        return lo < x1 - tol and hi > x0 + tol
    if abs(p[0] - q[0]) < tol:                      # vertical
        if not (x0 + tol < p[0] < x1 - tol):
            return False
        lo, hi = min(p[1], q[1]), max(p[1], q[1])
        return lo < y1 - tol and hi > y0 + tol
    return False


def wire_crosses(pts, rects) -> list[str]:
    """The ids of the blocks this wire runs THROUGH — a wire over a unit
    reads as a connection to it, and names a signal the unit has not
    got."""
    out = []
    for bid, r in rects.items():
        if any(_seg_hits_rect(p, q, r) for p, q in zip(pts, pts[1:])):
            out.append(bid)
    return out


def segs_hit_rect(segs, r, clear=0.0) -> bool:
    """Whether any of these segments, of any slope, passes through `r`
    grown by `clear` on every side (Liang-Barsky)."""
    x0, y0, x1, y1 = r[0] - clear, r[1] - clear, r[2] + clear, r[3] + clear
    for seg in segs:
        (ax, ay), (bx, by) = seg[0], seg[1]
        dx, dy = bx - ax, by - ay
        t0, t1 = 0.0, 1.0
        ok = True
        for pp, qq in ((-dx, ax - x0), (dx, x1 - ax), (-dy, ay - y0),
                       (dy, y1 - ay)):
            if abs(pp) < 1e-12:
                if qq < 0:
                    ok = False
                    break
                continue
            t = qq / pp
            if pp < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
            if t0 > t1:
                ok = False
                break
        if ok:
            return True
    return False


def _par_clash(p, q, r, t, gap, tol=1e-9) -> bool:
    """Two axis-aligned legs drawn ALONG each other: parallel, less than
    `gap` apart and overlapping in extent — which prints as one line."""
    ph, rh = abs(p[1] - q[1]) < tol, abs(r[1] - t[1]) < tol
    pv, rv = abs(p[0] - q[0]) < tol, abs(r[0] - t[0]) < tol
    if ph and pv or rh and rv:
        return False                        # a point, not a leg
    if ph and rh:
        off = abs(p[1] - r[1])
        a0, a1 = sorted((p[0], q[0]))
        b0, b1 = sorted((r[0], t[0]))
    elif pv and rv:
        off = abs(p[0] - r[0])
        a0, a1 = sorted((p[1], q[1]))
        b0, b1 = sorted((r[1], t[1]))
    else:
        return False
    return off < gap - tol and min(a1, b1) - max(a0, b0) > tol


def bends_on(pts, other, gap, tol=1e-6) -> list[tuple]:
    """The CORNERS of one line that stand closer than `gap` to another
    (issue #92).

    Two wires never share a point but a terminal or a junction dot. A
    thin wire that ran along y = Y and turned where a heavy one turned
    onto the same y = Y met it corner to corner: they lay along each
    other for no length at all and crossed nowhere, so nothing reported
    them, and the sheet read as the thin wire landing on the heavy
    wire's terminal. Two wires that cross in the middle of a leg read as
    a crossing; a corner on another line reads as a connection."""
    out = []
    for b in pts[1:-1]:
        for p, q in zip(other, other[1:]):
            dx, dy = q[0] - p[0], q[1] - p[1]
            ln2 = dx * dx + dy * dy
            t = 0.0 if ln2 < 1e-18 else max(0.0, min(1.0, (
                (b[0] - p[0]) * dx + (b[1] - p[1]) * dy) / ln2))
            if math.hypot(b[0] - p[0] - t * dx,
                          b[1] - p[1] - t * dy) < gap - tol:
                out.append(b)
                break
    return out


def route_faults(pts, obstacles, texts, others, gap, clear, dirs=None,
                 own=(), lead=0.0):
    """(what is WRONG with this route, how often it crosses another wire)
    — the first counts the units it runs across, the words it runs
    through and the wires it is drawn along (issue #82); a crossing is
    only a crossing, which a reader can follow.

    `dirs` are the two ends' outward directions: a route that leaves its
    terminal the wrong way — back over the symbol it ends on, to come
    round to the far side of it — is wrong too. `own` are the symbols it
    ends on, which only its first and last legs may enter."""
    hard = crossed = 0
    legs = list(zip(pts, pts[1:]))
    if dirs and len(pts) > 1:
        (da, db) = dirs
        for (p, q), d in (((pts[0], pts[1]), da), ((pts[-1], pts[-2]), db)):
            if d != (0.0, 0.0) and \
                    (q[0] - p[0]) * d[0] + (q[1] - p[1]) * d[1] <= 0.0:
                hard += 1
    for k, (p, q) in enumerate(legs):
        middle = 0 < k < len(legs) - 1
        # a leg between the two leads keeps `gap` off every outline: one
        # drawn along a unit's side reads as that side (issue #82)
        g = gap if middle else 0.0
        hard += sum(1 for r in obstacles if _seg_hits_rect(
            p, q, (r[0] - g, r[1] - g, r[2] + g, r[3] + g)))
        if middle:
            hard += sum(1 for r in own if _seg_hits_rect(p, q, r))
        hard += sum(1 for r in texts if _seg_hits_rect(
            p, q, (r[0] - clear, r[1] - clear, r[2] + clear, r[3] + clear)))
    for opts in others:
        # a CORNER of one on the other (issue #92): they share no length,
        # so neither test below sees it, and it prints as one wire
        hard += len(bends_on(pts, opts, gap)) + len(bends_on(opts, pts, gap))
        for p, q in legs:
            for r, t in zip(opts, opts[1:]):
                if _par_clash(p, q, r, t, gap):
                    hard += 1
                elif _legs_cross(p, q, r, t):
                    # a crossing AT another wire's terminal reads as a
                    # connection to that terminal (issue #82): within a
                    # stub of where that wire ends, it is not a crossing
                    pt = _cross_point(p, q, r, t)
                    if pt is not None and lead and min(
                            abs(pt[0] - e[0]) + abs(pt[1] - e[1])
                            for e in (opts[0], opts[-1])) < lead:
                        hard += 1
                    else:
                        crossed += 1
    return hard, crossed


def _cross_point(p, q, r, t, tol=1e-9):
    """Where a level leg and an upright one meet, or None."""
    if abs(p[1] - q[1]) < tol and abs(r[0] - t[0]) < tol:
        return (r[0], p[1])
    if abs(p[0] - q[0]) < tol and abs(r[1] - t[1]) < tol:
        return (p[0], r[1])
    return None


def _bends(pts) -> int:
    return max(len(pts) - 2, 0)


def _length(pts) -> float:
    return sum(abs(q[0] - p[0]) + abs(q[1] - p[1])
               for p, q in zip(pts, pts[1:]))


def wire_candidates(a, a_dir, b, b_dir, stub, xs, ys):
    """Every orthogonal route from `a` to `b` this sheet's lanes allow,
    each leaving its terminal square to its own unit and running at least
    a stub before it turns (issue #82).

    Two terminals leaving on one axis are joined through one lane across
    (a Z) or, where no lane lies ahead of both, round through a lane the
    other way (a U); terminals leaving on different axes turn once in
    between (an L), or twice where the corner would stand behind either
    stub."""
    out = []
    ha, hb = _axis(a_dir) == "h", _axis(b_dir) == "h"
    ka, kb = (0 if ha else 1), (0 if hb else 1)
    lanes_a = xs if ha else ys
    lanes_b = xs if hb else ys

    def ahead(v, p, d, k):
        return (v - p[k]) * d[k] >= stub - 1e-9

    fa = [v for v in lanes_a if ahead(v, a, a_dir, ka)]
    fb = [v for v in lanes_b if ahead(v, b, b_dir, kb)]
    fa.sort(key=lambda v: abs(v - a[ka]))
    fb.sort(key=lambda v: abs(v - b[kb]))
    if ha == hb:
        other = ys if ha else xs
        for v in fa:
            if v in fb or (ahead(v, b, b_dir, kb)):
                if ha:
                    out.append([a, (v, a[1]), (v, b[1]), b])
                else:
                    out.append([a, (a[0], v), (b[0], v), b])
        for v1 in fa[:6]:
            for v2 in fb[:6]:
                for w in other:
                    if ha:
                        out.append([a, (v1, a[1]), (v1, w), (v2, w),
                                    (v2, b[1]), b])
                    else:
                        out.append([a, (a[0], v1), (w, v1), (w, v2),
                                    (b[0], v2), b])
    else:
        for v1 in fa:
            for v2 in fb:
                if ha:
                    out.append([a, (v1, a[1]), (v1, v2), (b[0], v2), b])
                else:
                    out.append([a, (a[0], v1), (v2, v1), (v2, b[1]), b])
    return [_tidy(c) for c in out]


def lane_values(lo, hi, origin, step):
    """The lanes of the sheet's one grid between `lo` and `hi`."""
    k0 = math.ceil((lo - origin) / step)
    k1 = math.floor((hi - origin) / step)
    return [origin + k * step for k in range(k0, k1 + 1)]


def route_wires(runs, stub, lanes, nodes, obstacles, texts, fixed, u,
                origin=(0.0, 0.0), own=None, passes=4):
    """The route each wire is drawn along (issue #82).

    Each wire is routed as it always was — straight, through a lane of
    its own in its bundle (lane_plan), or round one corner — and that
    route is KEPT wherever it is clean: across no unit, through no word,
    along no other wire, over no other wire's terminal. A sheet whose
    wires were all clean is the sheet it always was, byte for byte. A
    wire whose route breaks one of those tries the sheet's lanes, fewest
    corners and shortest first, and keeps the first clean one; where
    none is clean it keeps the least bad and is named. A wire with an
    end that has no direction (it ends on a block, not a terminal) is
    routed as before.

    The wires are routed one after another, so the ones routed first
    take the lanes; a wire left with none is routed FIRST on the next
    pass, and the pass that leaves the fewest wires stuck is kept.

    `nodes[i]` names the ends of wire i: wires sharing an end are one
    conductor there and may meet. `fixed` are lines already drawn (the
    connectors) as (points, nodes). `own[i]` lists obstacles wire i may
    enter — the symbol it ends on, by its first and last legs only.
    Returns (routes, the indices of the wires left with no clean
    route)."""
    order = list(range(len(runs)))
    best = None
    for _k in range(max(passes, 1)):
        routes, bad = _route_pass(runs, stub, lanes, nodes, obstacles,
                                  texts, fixed, u, origin, own, order)
        if best is None or len(bad) < len(best[1]):
            best = (routes, bad)
        if not bad:
            break
        order = list(bad) + [i for i in order if i not in bad]
    return best[0], sorted(best[1])


def _route_pass(runs, stub, lanes, nodes, obstacles, all_texts, fixed, u,
                origin, own, order):
    """One routing pass, the wires taken in `order`."""
    gap = u(WIRE_GAP_MM)
    clear = u(WIRE_TEXT_CLEAR_MM)
    step = u(WIRE_LANE_MM)
    reach = u(WIRE_WINDOW_MM)
    accepted = [(list(p), set(n)) for p, n in fixed]
    out, bad = {}, []
    for i in order:
        run = runs[i]
        a, a_dir, b, b_dir = run
        planned = wire_route(a, a_dir, b, b_dir, stub, lane=lanes.get(i))
        mine = set(nodes[i])
        others = [p for p, n in accepted if not (n & mine)]
        skip = set((own or {}).get(i, ()))
        obs = [r for k, r in enumerate(obstacles) if k not in skip]
        mine_obs = [r for k, r in enumerate(obstacles) if k in skip]
        # the words INSIDE what it ends on are that thing's own: a wire
        # drawn into a block runs to its label
        texts = [t for t in all_texts
                 if not any(o[0] <= t[0] and t[2] <= o[2] and o[1] <= t[1]
                            and t[3] <= o[3] for o in mine_obs)]
        dirs = (tuple(a_dir), tuple(b_dir))
        hard, _c = route_faults(planned, obs, texts, others, gap, clear,
                                dirs, mine_obs, stub)
        if hard == 0 or a_dir == (0.0, 0.0) or b_dir == (0.0, 0.0):
            out[i] = planned
            accepted.append((planned, mine))
            if hard:
                bad.append(i)
            continue
        box = (min(a[0], b[0]) - stub - reach, min(a[1], b[1]) - stub - reach,
               max(a[0], b[0]) + stub + reach, max(a[1], b[1]) + stub + reach)
        xs = lane_values(box[0], box[2], origin[0], step) + [a[0], b[0]]
        ys = lane_values(box[1], box[3], origin[1], step) + [a[1], b[1]]
        near = [r for r in obs if r[2] >= box[0] and r[0] <= box[2]
                and r[3] >= box[1] and r[1] <= box[3]]
        words = [r for r in texts if r[2] >= box[0] - clear
                 and r[0] <= box[2] + clear and r[3] >= box[1] - clear
                 and r[1] <= box[3] + clear]
        # the other wires that come into the window, whole: where each
        # one ENDS matters (a crossing at its terminal)
        lines = [o for o in others
                 if max(x for x, _y in o) >= box[0] - gap
                 and min(x for x, _y in o) <= box[2] + gap
                 and max(y for _x, y in o) >= box[1] - gap
                 and min(y for _x, y in o) <= box[3] + gap]
        short = u(WIRE_MIN_STUB_MM)
        cands = wire_candidates(a, a_dir, b, b_dir, short, sorted(set(xs)),
                                sorted(set(ys)))

        def lead(c):
            """How many of its two leads are shorter than the stub."""
            return sum(1 for p, q in ((c[0], c[1]), (c[-1], c[-2]))
                       if abs(q[0] - p[0]) + abs(q[1] - p[1]) < stub - 1e-6
                       and len(c) > 2)

        cands.sort(key=lambda c: (_bends(c), lead(c), _length(c)))
        best = (hard, _c, _bends(planned), _length(planned), planned)
        for c in cands[:WIRE_TRIES]:
            h, x = route_faults(c, near, words, lines, gap, clear, dirs,
                                mine_obs, stub)
            key = (h, x, _bends(c), _length(c), c)
            if key[:4] < best[:4]:
                best = key
            if h == 0 and x == 0:
                break
        # what was tested against the window is tested again against the
        # whole sheet: a long detour can leave the window it was found in
        final = best[4]
        h, _x = route_faults(final, obs, texts, others, gap, clear, dirs,
                             mine_obs, stub)
        if h:
            bad.append(i)
        out[i] = final
        accepted.append((final, mine))
    return [out[i] for i in range(len(runs))], bad


def junctions(routes, tol=1e-6) -> list[tuple]:
    """Where wires JOIN, which is where a dot belongs (IEC 617 03-02-01):
    a point two or more wires end on, or one wire's end standing on
    another's run. Wires that merely CROSS carry no dot — that is the
    whole point of the convention."""
    ends = {}
    for pts in routes:
        for p in (pts[0], pts[-1]):
            ends.setdefault((round(p[0], 6), round(p[1], 6)), 0)
            ends[(round(p[0], 6), round(p[1], 6))] += 1
    out = {k for k, v in ends.items() if v > 1}
    for key in list(ends):
        pt = (key[0], key[1])
        for pts in routes:
            if any(abs(pt[0] - q[0]) < tol and abs(pt[1] - q[1]) < tol
                   for q in (pts[0], pts[-1])):
                continue
            for p, q in zip(pts, pts[1:]):
                if _on_segment(pt, p, q, tol):
                    out.add(key)
                    break
    return sorted(out)


def _on_segment(pt, p, q, tol=1e-6) -> bool:
    if abs(p[0] - q[0]) < tol:
        return (abs(pt[0] - p[0]) < tol
                and min(p[1], q[1]) - tol < pt[1] < max(p[1], q[1]) + tol)
    if abs(p[1] - q[1]) < tol:
        return (abs(pt[1] - p[1]) < tol
                and min(p[0], q[0]) - tol < pt[0] < max(p[0], q[0]) + tol)
    return False


def group_frame(mine, u, lines=(), words=(), units=(), inside=None):
    """Where a group's frame is drawn (issue #92): (rect, problem).

    `mine` are the rects it frames. Each edge stands GROUP_PAD_MM off
    them, as it always has, unless that puts it along a line — a wire, a
    connector, another frame — closer than GROUP_CLEAR_MM, through a word
    or across a unit that is not the group's; that edge then takes the
    nearest other distance that is clear. A frame with nothing beside it
    is the frame it always was. Where an edge has no clear distance it
    keeps the usual one and the problem says which edge and why.

    `lines` are point lists, `words` and `units` rects, `inside(rect)`
    whether a frame that big is still on the drawing area."""
    core = (min(r[0] for r in mine), min(r[1] for r in mine),
            max(r[2] for r in mine), max(r[3] for r in mine))
    pads = {k: u(GROUP_PAD_MM) for k in ("left", "bottom", "right", "top")}
    clear, near = u(GROUP_CLEAR_MM), u(WIRE_TEXT_CLEAR_MM)

    def rect(p):
        return (core[0] - p["left"], core[1] - p["bottom"],
                core[2] + p["right"], core[3] + p["top"])

    def edge(name, r):
        return {"left": ((r[0], r[1]), (r[0], r[3])),
                "right": ((r[2], r[1]), (r[2], r[3])),
                "bottom": ((r[0], r[1]), (r[2], r[1])),
                "top": ((r[0], r[3]), (r[2], r[3]))}[name]

    def wrong(name, p):
        a, b = edge(name, rect(p))
        if any(_par_clash(a, b, q, t, clear)
               for ln in lines for q, t in zip(ln, ln[1:])):
            return "a wire runs along it"
        if any(_seg_hits_rect(a, b, (w[0] - near, w[1] - near,
                                     w[2] + near, w[3] + near))
               for w in words):
            return "it runs through a word"
        if any(_seg_hits_rect(a, b, r) for r in units):
            return "it runs across another unit"
        return None

    problem = None
    # twice round: an edge's own length depends on the two beside it
    for _k in range(2):
        problem = None
        for name in pads:
            why = wrong(name, pads)
            if why is None:
                continue
            for mm in GROUP_PADS_MM:
                trial = dict(pads, **{name: u(mm)})
                if inside is not None and not inside(rect(trial)):
                    continue
                if wrong(name, trial) is None:
                    pads = trial
                    break
            else:
                problem = f"its {name} edge has nowhere clear: {why}"
    return rect(pads), problem


def group_reserve(blocks, groups, u, caption_mm=CONN_LABEL_MM,
                  flow="right"):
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
    places = grid_places(blocks, flow)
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


def item_needs(blocks, u, text_mm=BOX_TEXT_MM, flow="right"):
    """What each grid COLUMN and each grid ROW has to hold (issue #78):
    {col: width} and {row: height}, from the blocks standing in them.

    A unit with CONNECTORS asks for its own size (block_size), and every
    block without them for the one uniform `plain` size — boxes of
    different sizes read as a hierarchy nobody stated, so that rule
    still holds among the plain boxes. What changed is that the unit's
    size is asked of ITS OWN column and ITS OWN row, and nowhere else."""
    places = grid_places(blocks, flow)
    pw, ph = plain_size(blocks, u, text_mm)
    cols, rows = {}, {}
    for b in blocks:
        r, c = places[b["id"]]
        w, h = block_size(b, u, text_mm) if ports(b) else (pw, ph)
        cols[c] = max(cols.get(c, 0.0), w)
        rows[r] = max(rows.get(r, 0.0), h)
    return cols, rows


def _grid(blocks, area, u, text_mm=BOX_TEXT_MM, reserve=None, cells=(),
          flow="right"):
    """The geometry of the diagram's grid, or (None, problem).

    `cells` are further [row, col] places the grid must span — a symbol
    standing in a cell of its own (issue #73) is not a block, but it
    takes a cell, so the grid has to reach it.

    EACH COLUMN AS WIDE AS ITS WIDEST ITEM, EACH ROW AS TALL AS ITS
    TALLEST (issue #78). The grid used to be one cell size for the whole
    sheet — the biggest unit's — so one unit with a 16-way connector made
    every cell 67 x 70 mm, the cell holding a two-line box or a single
    terminal symbol included, and a seven-column diagram asked for 542
    mm of width its contents did not need. A column or row with no unit
    in it is the plain box's size, which is every column and row of a
    diagram that states no connectors: such a diagram is the diagram it
    always was, byte for byte. Each item stays centred in its own cell,
    so two items in one row share a centre line and the arrows between
    them still meet the edges square."""
    places = grid_places(blocks, flow)
    rows = max([r for r, _c in places.values()]
               + [int(r) for r, _c in cells] + [0]) + 1
    cols = max([c for _r, c in places.values()]
               + [int(c) for _r, c in cells] + [0]) + 1
    pw, ph = plain_size(blocks, u, text_mm)
    need_c, need_r = item_needs(blocks, u, text_mm, flow)
    cw = [max(pw, need_c.get(c, 0.0)) for c in range(cols)]
    rh = [max(ph, need_r.get(r, 0.0)) for r in range(rows)]
    bw, bh = max(cw), max(rh)
    ax0, ay0, ax1, ay1 = area
    res = dict(reserve or {})
    m = u(BOX_MARGIN_MM)
    ax0 += m + res.get("left", 0.0)
    ax1 -= m + res.get("right", 0.0)
    ay0 += m + res.get("bottom", 0.0)
    ay1 -= m + res.get("top", 0.0)
    aw, ah = ax1 - ax0, ay1 - ay0

    def total(sizes):
        # one size everywhere is summed as it always was, so a uniform
        # grid lands on the same digits
        if all(abs(v - sizes[0]) < 1e-12 for v in sizes):
            return len(sizes) * sizes[0]
        return sum(sizes)

    def gap(span, sizes):
        n = len(sizes)
        if n < 2:
            return u(MIN_GAP_MM)
        free = (span - total(sizes)) / (n - 1)
        return max(u(MIN_GAP_MM), min(u(MAX_GAP_MM), free))

    gx = gap(aw, cw)
    gy = gap(ah, rh)
    w = total(cw) + (cols - 1) * gx
    h = total(rh) + (rows - 1) * gy
    if w > aw + 1e-6 or h > ah + 1e-6:
        kept = ("the margin the boxes keep from the border"
                + (" and the group frames round them"
                   if any(res.values()) else ""))
        mm = u(1.0)
        if total(cw) == cols * bw and total(rh) == rows * bh:
            what = (f"{cols} x {rows} boxes of {bw / mm:.0f} x "
                    f"{bh / mm:.0f} mm")
        else:
            what = (f"{cols} columns of "
                    f"{', '.join(f'{v / mm:.0f}' for v in cw)} mm and "
                    f"{rows} rows of "
                    f"{', '.join(f'{v / mm:.0f}' for v in rh)} mm")
        return None, (
            f"the diagram does not fit: {what} with the arrows "
            f"between them need {w / mm:.0f} x {h / mm:.0f} mm and "
            f"the room left for them is {max(aw, 0.0) / mm:.0f} x "
            f"{max(ah, 0.0) / mm:.0f} mm, after {kept} "
            "— use a bigger paper, shorter labels, or fewer blocks a row")
    return ({"places": places, "rows": rows, "cols": cols, "bw": bw,
             "bh": bh, "gx": gx, "gy": gy, "cw": cw, "rh": rh,
             "x0": ax0 + (aw - w) / 2.0, "y1": ay1 - (ah - h) / 2.0},
            None)


def cell_rect(geom, row, col):
    """The rect of one cell of the grid, whether a block stands in it or
    not: a symbol takes a cell as a block does. Each column has its own
    width and each row its own height (issue #78); a cell past the ones
    the grid was sized for is a plain one."""
    row, col = int(row), int(col)
    cw = list(geom.get("cw") or [geom["bw"]])
    rh = list(geom.get("rh") or [geom["bh"]])
    cw += [min(cw)] * (col + 1 - len(cw))
    rh += [min(rh)] * (row + 1 - len(rh))
    # one size everywhere is placed by the old arithmetic, so a uniform
    # grid lands on the same digits it always did
    if all(abs(v - geom["bw"]) < 1e-12 for v in cw):
        bx = geom["x0"] + col * (geom["bw"] + geom["gx"])
    else:
        bx = geom["x0"] + sum(cw[:col]) + col * geom["gx"]
    if all(abs(v - geom["bh"]) < 1e-12 for v in rh):
        by = geom["y1"] - row * (geom["bh"] + geom["gy"])
    else:
        by = geom["y1"] - sum(rh[:row]) - row * geom["gy"]
    return (bx, by - rh[row], bx + cw[col], by)


def block_rect(block, cell, u, text_mm=BOX_TEXT_MM, plain=None):
    """The rect this block is DRAWN in, centred in the cell the grid
    gives it (issue #70).

    A unit with CONNECTORS is drawn at its own size — a 14-way connector
    cannot be fitted into the box a two-line label needs — and every
    block WITHOUT them at the one `plain` size, which is what keeps
    boxes of different sizes from reading as a hierarchy nobody stated.
    Where no block on the sheet has connectors that size is the cell
    itself, so the diagram is the one it always was, byte for byte."""
    bw, bh = block_size(block, u, text_mm) if ports(block) else (
        plain if plain is not None else (cell[2] - cell[0],
                                         cell[3] - cell[1]))
    bw = min(bw, cell[2] - cell[0])
    bh = min(bh, cell[3] - cell[1])
    if (abs(bw - (cell[2] - cell[0])) < 1e-9
            and abs(bh - (cell[3] - cell[1])) < 1e-9):
        return cell                 # the cell itself, to the last digit
    cx, cy = (cell[0] + cell[2]) / 2.0, (cell[1] + cell[3]) / 2.0
    return (cx - bw / 2.0, cy - bh / 2.0, cx + bw / 2.0, cy + bh / 2.0)


def grid_geom(blocks, area, u, text_mm=BOX_TEXT_MM, reserve=None, cells=(),
              flow="right"):
    """The grid itself, for whoever needs a cell rather than a box."""
    return _grid(blocks, area, u, text_mm, reserve, cells, flow)


def lay_grid(blocks, area, u, text_mm=BOX_TEXT_MM, reserve=None, cells=(),
             flow="right"):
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
    geom, problem = _grid(blocks, area, u, text_mm, reserve, cells, flow)
    if problem:
        return None, problem
    plain = plain_size(blocks, u, text_mm)
    return ({b["id"]: block_rect(b, cell_rect(geom, *geom["places"][b["id"]]),
                                 u, text_mm, plain)
             for b in blocks}, None)


# ------------------------------------------------------------ connectors

def _centre(r):
    return ((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0)


def _edge_point(r, side):
    cx, cy = _centre(r)
    return {"left": (r[0], cy), "right": (r[2], cy),
            "top": (cx, r[3]), "bottom": (cx, r[1])}[side]


def route(a, b, mode="auto", tol=1e-6, shapes=("process", "process")):
    """The polyline an arrow from box `a` to box `b` runs along.

    Boxes in one row or one column are joined straight, edge to edge.
    Anything else takes ONE elbow — out of the side that faces the target,
    along to its centre line, then square into its edge — so every arrow
    on the sheet is horizontal or vertical and two of them crossing is
    visible as a crossing."""
    sa, sb = shapes
    acx, acy = _centre(a)
    bcx, bcy = _centre(b)
    dx, dy = bcx - acx, bcy - acy
    if abs(dy) <= tol and abs(dx) > tol:
        s = "right" if dx > 0 else "left"
        e = "left" if dx > 0 else "right"
        return [shape_edge(sa, a, s), shape_edge(sb, b, e)]
    if abs(dx) <= tol and abs(dy) > tol:
        s = "top" if dy > 0 else "bottom"
        e = "bottom" if dy > 0 else "top"
        return [shape_edge(sa, a, s), shape_edge(sb, b, e)]
    if mode == "vh":
        s = "top" if dy > 0 else "bottom"
        p0 = shape_edge(sa, a, s)
        e = "left" if dx > 0 else "right"
        p2 = shape_edge(sb, b, e)
        return [p0, (p0[0], p2[1]), p2]
    s = "right" if dx > 0 else "left"
    p0 = shape_edge(sa, a, s)
    e = "bottom" if dy > 0 else "top"
    p2 = shape_edge(sb, b, e)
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


SIDE_MAX_FRAC = 0.60       # the most of the drawing area's width a band
                           # beside the diagram may take: the boxes keep
                           # the rest (issue #78)


def band_need(panel, width, u):
    """(width, height) this panel, legend or table asks of its band at
    `width` across, its padding included — or None for the width when its
    words wrap to whatever they are given (issue #78).

    A text panel's items wrap, so it is as wide as its band makes it and
    as tall as its wrapped lines. A TABLE and a LEGEND cannot wrap their
    way out: a table's columns are as wide as their contents and a
    legend's row is a line sample and a name, so each has a natural
    width, and a band narrower than that shrinks its text towards the
    floor or fails the sheet. The height is None when nothing down to
    the legibility floor fits the width at all."""
    pad = u(PANEL_PAD_MM)
    room = width - 2 * pad
    if panel.get("_table"):
        nat = table_block(panel, float("inf"), u)
        grid, _c, _h, need, _t = table_block(panel, room, u)
        return (nat[3][0] + 2 * pad,
                need[1] + 2 * pad if grid is not None else None)
    if panel.get("_legend"):
        entries = list(panel.get("items") or [])
        heading = panel.get("heading")
        h = u(PANEL_TEXT_MM)
        nat = max([u(LEGEND_SAMPLE_MM) + u(LEGEND_GAP_MM)
                   + max((mw.text_w(str(e), h) for e in entries),
                         default=0.0),
                   mw.text_w(str(heading or ""), h)])
        rows, height, _h = legend_block(entries, heading, room, u)
        return (nat + 2 * pad,
                height + 2 * pad if rows is not None else None)
    lines, height, _h = panel_block(panel, room, u)
    return (None, height + 2 * pad if lines is not None else None)


def _stack(mine, band, u, grow=False):
    """The share of `band` each panel in one region takes, top down.

    Equal shares, as they always were, wherever every panel FITS its
    equal share — so a sheet that fitted is the sheet it always was. A
    tall table and a short legend in one region do not both fit half of
    it, though the two together fit the whole: then each takes what it
    needs and the room left over is shared out evenly (issue #78). With
    `grow` — a band above or below the diagram — the band itself grows
    to what its panels need. Returns (shares, the band as it now is)."""
    x0, y0, x1, y1 = band
    n = len(mine)
    step = (y1 - y0) / n
    needs = [band_need(p, x1 - x0, u)[1] for p in mine]

    def equal():
        out, top = [], y1
        for _p in mine:             # the old arithmetic, to the digit
            out.append((x0, top - step, x1, top))
            top -= step
        return out, band

    if any(nd is None for nd in needs) \
            or all(nd <= step + 1e-6 for nd in needs):
        return equal()
    total = sum(needs)
    if total > (y1 - y0) + 1e-6:
        if not grow:
            return equal()
        if grow == "top":
            y0 = y1 - total
        else:
            y1 = y0 + total
    spare = ((y1 - y0) - total) / n
    out, top = [], y1
    for nd in needs:
        out.append((x0, top - nd - spare, x1, top))
        top -= nd + spare
    return out, (x0, y0, x1, y1)


def panel_regions(panels, area, u):
    """The band each panel takes and what is left for the boxes.

    A panel names a REGION of the sheet ("right", "left", "top",
    "bottom"); panels sharing one stack along it. The boxes get what the
    bands leave, which is why a diagram with a tall list on the right is
    drawn narrower rather than over the words.

    BESIDE THE DIAGRAM AS WELL AS ABOVE AND BELOW IT (issue #78). A band
    at the side was PANEL_FRAC of the width whatever stood in it, so a
    table wider than that stepped its text down or failed the sheet, and
    the only place left for it was above or below the boxes. A band at
    the side is now as wide as its widest TABLE or LEGEND needs —
    up to SIDE_MAX_FRAC of the area, so the boxes keep the rest — and a
    band above or below as tall as its panels need. Panels stacked in
    one band share it by what each needs wherever equal shares would
    not hold them. A band whose contents fitted the old one keeps it,
    to the byte."""
    ax0, ay0, ax1, ay1 = area
    pad = u(PANEL_PAD_MM)
    bands, rest = [], [ax0, ay0, ax1, ay1]
    for region in REGIONS:
        mine = [p for p in panels if p.get("at", "right") == region]
        if not mine:
            continue
        if region in ("right", "left"):
            w = max(u(40.0), (ax1 - ax0) * PANEL_FRAC)
            natural = [nw for nw, _h in (band_need(p, w, u) for p in mine)
                       if nw is not None]
            if natural and max(natural) > w + 1e-6:
                w = min(max(natural), (ax1 - ax0) * SIDE_MAX_FRAC)
            if region == "right":
                band = (rest[2] - w, rest[1], rest[2], rest[3])
            else:
                band = (rest[0], rest[1], rest[0] + w, rest[3])
            shares, band = _stack(mine, band, u)
            if region == "right":
                rest[2] -= w + pad
            else:
                rest[0] += w + pad
        else:
            hh = (ay1 - ay0) * PANEL_FRAC
            if region == "top":
                band = (rest[0], rest[3] - hh, rest[2], rest[3])
            else:
                band = (rest[0], rest[1], rest[2], rest[1] + hh)
            shares, grown = _stack(mine, band, u, grow=region)
            hh += (grown[3] - grown[1]) - (band[3] - band[1])
            if region == "top":
                rest[3] -= hh + pad
            else:
                rest[1] += hh + pad
        bands += list(zip(mine, shares))
    return bands, tuple(rest)


# ------------------------------------------- signal types and the legend

def signal_types(spec: dict) -> list[dict]:
    """This sheet's signal types, normalised (issue #71).

    Each states an id, the name the legend prints for it, the line style
    it is drawn in and its weight in PRINTED millimetres. Unstated, a
    type is a continuous line at the sheet's own default weight — which
    is what every connector was before, so a sheet that names no style
    is drawn exactly as it always was."""
    out = []
    for sig in spec.get("signal_types") or []:
        try:
            weight = float(sig.get("weight", DEFAULT_WEIGHT_MM))
        except (TypeError, ValueError):
            weight = DEFAULT_WEIGHT_MM
        out.append({"id": str(sig.get("id") or ""),
                    "name": str(sig.get("name") or ""),
                    "style": str(sig.get("style") or "continuous"),
                    "weight": weight})
    return out


def signal_map(spec: dict) -> dict:
    """{id: the signal type} for this sheet."""
    return {s["id"]: s for s in signal_types(spec) if s["id"]}


def signal_of(spec: dict, item: dict):
    """The signal type a connector or a wire states, or None — in which
    case it is drawn as it always was."""
    return signal_map(spec).get(str(item.get("signal") or ""))


def signals_drawn(spec: dict) -> list[str]:
    """The ids this sheet actually draws something in, in the order the
    types are stated — which is the order the legend reads."""
    used = {str(x.get("signal") or "")
            for x in list(spec.get("connectors") or [])
            + list(spec.get("wires") or [])}
    return [s["id"] for s in signal_types(spec) if s["id"] in used]


def legend_spec(spec: dict):
    """The legend this sheet asks for, as a panel of its own, or None.

    `"legend": false` says outright that the styles are explained
    somewhere else — on a set's own conventions sheet — and is the one
    way a sheet with several signal types may carry none."""
    legend = spec.get("legend")
    if legend is False or not signal_types(spec):
        return None
    if legend is None:
        return None
    opts = legend if isinstance(legend, dict) else {}
    return {"at": str(opts.get("at", "right")),
            "heading": str(opts.get("heading", LEGEND_HEADING)),
            "_legend": True,
            "items": [s["name"] for s in signal_types(spec)]}


def legend_block(entries, heading, width, u, text_mm=PANEL_TEXT_MM):
    """(rows, height, text height) for a legend wrapped to `width`, or
    (None, 0, 0) when nothing down to the legibility floor fits.

    A row is a short SAMPLE of the line beside the name it explains, so
    the room a row needs is the sample, the gap and the name. The
    heading is measured with them, as a panel's is."""
    mm = text_mm
    while mm >= TEXT_FLOOR_MM - 1e-9:
        h = u(mm)
        room = width - u(LEGEND_SAMPLE_MM) - u(LEGEND_GAP_MM)
        widest = max((mw.text_w(str(e), h) for e in entries), default=0.0)
        if room > 0 and widest <= room + 1e-6 \
                and mw.text_w(str(heading or ""), h) <= width + 1e-6:
            pitch = h * mw.MTEXT_LINE_SPACING
            rows = (1 if heading else 0) + len(entries)
            return list(entries), rows * pitch, h
        mm -= 0.25
    return None, 0.0, 0.0


def tables(spec: dict) -> list[dict]:
    """This sheet's tables, normalised (issue #72).

    Each states the region it stands in, its own heading, a header row
    and the data rows. A column may be a plain name, or
    `{name, max}` — the widest it may be in PRINTED millimetres, past
    which its cells WRAP, which is how a description column is kept from
    stretching the whole table."""
    out = []
    for i, t in enumerate(spec.get("tables") or []):
        cols = []
        for c in t.get("columns") or []:
            if isinstance(c, dict):
                try:
                    cap = float(c["max"]) if c.get("max") is not None \
                        else None
                except (TypeError, ValueError):
                    cap = None
                cols.append({"name": str(c.get("name") or ""), "max": cap})
            else:
                cols.append({"name": str(c), "max": None})
        rows = [[str(v) for v in (r or [])] for r in (t.get("rows") or [])]
        out.append({"at": str(t.get("at", "right")),
                    "heading": str(t.get("heading") or ""),
                    "columns": cols, "rows": rows,
                    "name": str(t.get("heading") or f"table {i + 1}"),
                    "_table": True})
    return out


def table_cells(table: dict, h: float, limit=None) -> list[list[list[str]]]:
    """Every row of the table — the header first — as the LINES each of
    its cells prints, wrapped to that column's own limit."""
    head = [c["name"] for c in table["columns"]]
    out = []
    for row in [head] + table["rows"]:
        cells = []
        for j, _c in enumerate(table["columns"]):
            text = row[j] if j < len(row) else ""
            lim = (limit or [None] * len(table["columns"]))[j]
            cells.append(wrap(text, lim) if lim else [text])
        out.append(cells)
    return out


def table_block(table: dict, width: float, u, text_mm=PANEL_TEXT_MM,
                height=None):
    """(rows of cell lines, column widths, row heights, size, text
    height) for a table laid out to `width` x `height`, or (None, ...)
    with the size it would need when nothing down to the legibility
    floor fits.

    A column is as wide as its own content needs, up to the maximum it
    states — past which its cells wrap. The text steps DOWN for the
    height as well as the width, because a pin-out is long before it is
    wide; nothing is shrunk below the legibility floor, so a table that
    still does not fit says what it would have needed instead."""
    pad = u(TABLE_PAD_MM)
    mm = text_mm
    need = (0.0, 0.0)
    while mm >= TEXT_FLOOR_MM - 1e-9:
        h = u(mm)
        pitch = h * mw.MTEXT_LINE_SPACING
        limit = []
        for c in table["columns"]:
            room = (u(c["max"]) - 2 * pad) if c["max"] else None
            limit.append(max(3, int(room / (0.62 * h))) if room and room > 0
                         else None)
        grid = table_cells(table, h, limit)
        cols = []
        for j in range(len(table["columns"])):
            widest = max((mw.text_w(ln, h)
                          for row in grid for ln in row[j]), default=0.0)
            cols.append(widest + 2 * pad)
        # a row is its tallest cell PLUS the clearance that cell's own
        # text needs above and below it, which scales with the letters:
        # text drawn hard against the rule over it reads as crossed out,
        # and the rule cuts the tops off its capitals
        vpad = h * TABLE_ROW_PAD_FRAC
        heights = [max(len(c) for c in row) * pitch + 2 * vpad
                   for row in grid]
        head_h = (pitch + u(TABLE_HEAD_GAP_MM)) if table["heading"] else 0.0
        need = (max(sum(cols), mw.text_w(table["heading"], h)),
                sum(heights) + head_h)
        if need[0] <= width + 1e-6 and (height is None
                                        or need[1] <= height + 1e-6):
            return grid, cols, heights, need, h
        mm -= 0.25
    return None, [], [], need, 0.0


def table_problems(spec: dict, who: str) -> list[str]:
    """What is wrong with a sheet's tables (issue #72), in the words the
    lock prints."""
    out = []
    for i, raw in enumerate(spec.get("tables") or []):
        at = f"{who}: table {i + 1}"
        if not isinstance(raw, dict):
            out.append(f"{at} must be an object")
            continue
        head = str(raw.get("heading") or "")
        if head:
            at = f'{who}: the table "{head}"'
        where = str(raw.get("at", "right"))
        if where not in REGIONS:
            out.append(f'{at} states "at": "{where}" — one of '
                       f'{", ".join(REGIONS)}')
        cols = raw.get("columns")
        if not isinstance(cols, (list, tuple)) or not cols:
            out.append(f'{at} states no "columns" — a table is its header '
                       "row and the rows under it")
            continue
        for j, c in enumerate(cols):
            if isinstance(c, dict):
                if not str(c.get("name") or "").strip():
                    out.append(f"{at}: column {j + 1} states no name")
                if c.get("max") is not None:
                    try:
                        if float(c["max"]) <= 0:
                            raise ValueError
                    except (TypeError, ValueError):
                        out.append(f'{at}: column "{c.get("name")}" states '
                                   f'"max": {c.get("max")!r} — the widest '
                                   "that column may print, in millimetres")
            elif not str(c).strip():
                out.append(f"{at}: column {j + 1} states no name")
        rows = raw.get("rows")
        if not isinstance(rows, (list, tuple)) or not rows:
            out.append(f'{at} states no "rows" — a header row with nothing '
                       "under it says nothing")
            continue
        for k, row in enumerate(rows):
            if not isinstance(row, (list, tuple)):
                out.append(f"{at}: row {k + 1} is {row!r} — a list of "
                           "cells, one for each column")
            elif len(row) != len(cols):
                out.append(f"{at}: row {k + 1} has {len(row)} cells and "
                           f"the table has {len(cols)} columns — a row "
                           "that does not line up with its header reads "
                           "as the wrong values under the wrong names")
    return out


def signal_problems(spec: dict, who: str) -> list[str]:
    """What is wrong with a sheet's signal types and its legend (issue
    #71), in the words the lock prints."""
    out = []
    seen = set()
    for i, raw in enumerate(spec.get("signal_types") or []):
        at = f"{who}: signal type {i + 1}"
        if not isinstance(raw, dict):
            out.append(f"{at} must be an object")
            continue
        sid = str(raw.get("id") or "")
        if not sid:
            out.append(f'{at} states no "id" — a connector names its '
                       "signal type by it")
        else:
            at = f'{who}: signal type "{sid}"'
            if sid in seen:
                out.append(f"{at} is stated twice")
            seen.add(sid)
        if not str(raw.get("name") or "").strip():
            out.append(f'{at} states no "name" — the legend has nothing '
                       "to print, and a line style nobody can read is a "
                       "line style nobody follows")
        style = str(raw.get("style") or "continuous")
        if style not in LINE_STYLES:
            out.append(f'{at} states "style": "{style}" — one of '
                       f'{", ".join(LINE_STYLES)}')
        if "weight" in raw:
            try:
                w = float(raw["weight"])
            except (TypeError, ValueError):
                out.append(f'{at} states "weight": {raw["weight"]!r} — the '
                           "printed width of the line, in millimetres")
            else:
                if not (MIN_WEIGHT_MM <= w <= MAX_WEIGHT_MM):
                    out.append(f'{at} states "weight": {w} mm — between '
                               f"{MIN_WEIGHT_MM} and {MAX_WEIGHT_MM} mm, "
                               "which is what the record carries")
    known = set(signal_map(spec))
    for kind, items in (("connector", spec.get("connectors") or []),
                        ("wire", spec.get("wires") or [])):
        for it in items:
            sig = str(it.get("signal") or "")
            if sig and sig not in known:
                out.append(f'{who}: a {kind} states "signal": "{sig}", '
                           "which is no signal type of this sheet")
    drawn = signals_drawn(spec)
    if len(drawn) > 1 and spec.get("legend") is None:
        out.append(f"{who}: draws {len(drawn)} signal types "
                   f"({', '.join(drawn)}) and states no legend — a line "
                   "style nobody can decode says nothing. State "
                   '"legend": {"at": "right"}, or "legend": false if the '
                   "set explains them on a sheet of its own")
    legend = spec.get("legend")
    if legend is not None and not isinstance(legend, (dict, bool)):
        out.append(f'{who}: states "legend": {legend!r} — an object, or '
                   "false for a sheet whose styles are explained "
                   "elsewhere")
    if isinstance(legend, dict) and str(legend.get("at", "right")) \
            not in REGIONS:
        out.append(f'{who}: the legend states "at": '
                   f'"{legend.get("at")}" — one of {", ".join(REGIONS)}')
    if legend not in (None, False) and not signal_types(spec):
        out.append(f"{who}: asks for a legend and states no signal types "
                   "— there would be nothing in it")
    return out


# ------------------------------------------------------------ the claims

def claims(spec: dict) -> list[str]:
    """Every string this sheet must PRINT — what the value check reads the
    plotted file against. A label the manifest states and the sheet does
    not carry is the one fault a diagram can hide, since there is no model
    to disagree with."""
    out = []
    for b in spec.get("blocks") or []:
        out += [ln for ln in box_lines(b) if ln.strip()]
        # a step NUMBER is what the procedure's own text refers to
        # (issue #74), so a dropped one leaves the reader nothing to
        # follow and nothing else on the sheet carries it
        if str(b.get("step") or "").strip():
            out.append(str(b["step"]).strip())
    for c in spec.get("connectors") or []:
        if c.get("label"):
            out.append(str(c["label"]))
        # the OUTCOME at a branch: which way the reader goes out of a
        # question, which the line itself cannot say
        if str(c.get("outcome") or "").strip():
            out.append(str(c["outcome"]).strip())
    # a unit's connectors and the terminals a wire reaches (issue #70):
    # the designation and every name printed beside a connection point —
    # on an interconnection diagram they are what the reader follows
    for b in spec.get("blocks") or []:
        for pt in ports(b):
            if pt["ref"]:
                out.append(pt["ref"])
            out += [t for t in pt["terminals"] if t]
    for w in spec.get("wires") or []:
        if w.get("label"):
            out.append(str(w["label"]))
    for p in spec.get("panels") or []:
        if p.get("heading"):
            out.append(str(p["heading"]))
        out += [str(i) for i in (p.get("items") or [])]
    # the LEGEND (issue #71): a line style says nothing without the words
    # beside it, and nothing else on the sheet carries them
    # a TABLE's every cell (issue #72): the manifest IS the drawing, so
    # a dropped pin or a state nobody printed could be found nowhere else
    for t in tables(spec):
        if t["heading"]:
            out.append(t["heading"])
        out += [c["name"] for c in t["columns"] if c["name"]]
        out += [v for row in t["rows"] for v in row if str(v).strip()]
    legend = legend_spec(spec)
    if legend:
        if legend["heading"]:
            out.append(legend["heading"])
        out += [str(i) for i in legend["items"]]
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


def port_problems(block: dict, who: str) -> list[str]:
    """What is wrong with a block's connectors (issue #70), in the words
    the lock prints."""
    out = []
    bid = str(block.get("id") or "")
    seen = set()
    for i, raw in enumerate(block.get("ports") or []):
        at = f'{who}: block "{bid}" connector {i + 1}'
        if not isinstance(raw, dict):
            out.append(f"{at} must be an object")
            continue
        ref = str(raw.get("ref") or "")
        if not ref:
            out.append(f'{at} states no "ref" — a connector is named by '
                       "its reference designation (IEC 81346-2), and the "
                       "wires reach its terminals by that name")
        else:
            at = f'{who}: block "{bid}" connector {ref}'
            if ref in seen:
                out.append(f"{at} is named twice on this unit")
            seen.add(ref)
            if "." in ref:
                out.append(f"{at} has a dot in its name — a wire names a "
                           'terminal "<block>.<connector>.<terminal>", so '
                           "a dot there cannot be read back")
        side = str(raw.get("side") or "right")
        if side not in PORT_SIDES:
            out.append(f'{at} states "side": "{side}" — one of '
                       f'{", ".join(PORT_SIDES)}')
        ways = raw.get("ways")
        terms = raw.get("terminals") or []
        if not isinstance(terms, (list, tuple)):
            out.append(f'{at} states "terminals": {terms!r} — a list of '
                       "names, in the order the ways are drawn")
            terms = []
        if ways is not None:
            try:
                ways = int(ways)
            except (TypeError, ValueError):
                out.append(f'{at} states "ways": {raw.get("ways")!r} — how '
                           "many ways the connector has, a whole number")
                ways = 0
            if ways < 1 and not terms:
                out.append(f"{at} has no ways and names no terminals — a "
                           "connector with nothing on it is not drawn")
        elif not terms:
            out.append(f'{at} states neither "ways" nor any terminals')
        names = [str(x) for x in terms]
        if len(set(names)) != len(names):
            out.append(f"{at} names one terminal twice — a wire reaches a "
                       "terminal by name, so each is its own")
        for nm in names:
            if "." in nm:
                out.append(f'{at} has a terminal "{nm}" with a dot in its '
                           "name, which a wire's end cannot be read back "
                           "from")
    return out


# ------------------------------------------------------------ the lock

def sheet_of_pair(of):
    """A sheet's own "sheet_of" as (i, n), or None when it is not one:
    two whole numbers, 1 <= i <= n."""
    if not isinstance(of, (list, tuple)) or len(of) != 2:
        return None
    try:
        i, n = (int(v) for v in of)
    except (TypeError, ValueError):
        return None
    if any(isinstance(v, bool) or float(v) != int(v) for v in of):
        return None
    return (i, n) if 1 <= i <= n else None


def _model_drgs(m: dict) -> set:
    """The drawing numbers the model sheets of this manifest carry: the
    parts drawn on a sheet of their own and every assembly sheet."""
    out = {str(p.get("drg_no")) for p in m.get("parts") or []
           if p.get("sheet", True) and p.get("drg_no")}
    asm = m.get("assembly_sheet") or {}
    if asm.get("drg_no") and asm.get("enabled", True):
        out.add(str(asm["drg_no"]))
    out |= {str(s.get("drg_no")) for s in m.get("sub_assembly_sheets") or []
            if isinstance(s, dict) and s.get("drg_no")}
    return out


def _shared_number_problems(seen: dict) -> list[str]:
    """What is wrong with the diagram sheets that share a drawing number
    (issue #79).

    One drawing may run to several sheets — a system interconnection
    diagram on two, a switching concept and its arrangement — and then
    it is ONE document: one number, SHEET 1 OF n to SHEET n OF n. So the
    number is shared only when every sheet of it says which sheet it is,
    all of them agree how many there are, and the manifest draws each of
    them once. A sheet that stands alone may say "sheet_of" too, and
    then it has to be [1, 1]: a drawing whose other sheets are drawn
    nowhere prints a number the set does not carry."""
    out = []
    for drg, mates in seen.items():
        pairs = [p for _w, p in mates]
        names = ", ".join(w for w, _p in mates)
        if len(mates) == 1:
            p = pairs[0]
            if p is not None and p != (1, 1):
                out.append(f"{names}: states SHEET {p[0]} OF {p[1]} and is "
                           f"the only sheet of DRG NO. {drg} — state the "
                           f"other sheets under the same number, or "
                           '"sheet_of": [1, 1]')
            continue
        if all(p is None for p in pairs):
            out.append(f"{names}: all are DRG NO. {drg} — two drawings "
                       "cannot share a number, and the sheets of ONE "
                       'drawing each state "sheet_of": [i, n]')
            continue
        if any(p is None for p in pairs):
            bare = ", ".join(w for w, p in mates if p is None)
            out.append(f"DRG NO. {drg} is shared by {names}: {bare} "
                       'states no valid "sheet_of" — sheets of one drawing '
                       "say which sheet each is, [i, n]; different "
                       "drawings take different numbers")
            continue
        ns = sorted({n for _i, n in pairs})
        if len(ns) > 1:
            out.append(f"DRG NO. {drg}: its sheets disagree how many "
                       f"sheets it has ({', '.join(map(str, ns))}) — "
                       f"every sheet of {names} states the same n")
            continue
        n = ns[0]
        got = sorted(i for i, _n in pairs)
        if got != list(range(1, n + 1)):
            dup = sorted({i for i in got if got.count(i) > 1})
            gone = [i for i in range(1, n + 1) if i not in got]
            why = []
            if dup:
                why.append("SHEET " + ", ".join(map(str, dup))
                           + " is stated twice")
            if gone:
                why.append("SHEET " + ", ".join(map(str, gone))
                           + " is drawn nowhere")
            out.append(f"DRG NO. {drg} runs to {n} sheets and "
                       f"{'; '.join(why)} — each of 1 to {n} once")
    return out


def problems(m: dict) -> list[str]:
    """What is wrong with the manifest's diagram sheets, in the words the
    lock prints. A diagram has no model to check it against, so the
    manifest IS the drawing: an unknown block id or a missing drawing
    number cannot be caught anywhere else."""
    out = []
    seen = {}
    model_drgs = _model_drgs(m)
    for i, raw in enumerate(m.get("diagram_sheets") or []):
        who = f'diagram sheet {i + 1} ({raw.get("drg_no", "no drg_no")})' \
            if isinstance(raw, dict) else f"diagram sheet {i + 1}"
        if not isinstance(raw, dict):
            out.append(f"{who}: must be an object")
            continue
        # read as the sheet is DRAWN: the signal types a set states once
        # are this sheet's too (issue #71)
        spec = resolve(m, raw)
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
        # ONE DRAWING OVER SEVERAL SHEETS (issue #79): sheets that share
        # a number are read together once every sheet has been seen
        of = spec.get("sheet_of")
        if of is not None and sheet_of_pair(of) is None:
            out.append(f'{who}: states "sheet_of": {of!r} — [i, n], this '
                       "sheet's number and how many sheets the drawing "
                       "has, 1 <= i <= n")
        if drg and spec.get("enabled", True):
            seen.setdefault(drg, []).append((who, sheet_of_pair(of)
                                             if of is not None else None))
            if drg in model_drgs:
                out.append(f"{who}: DRG NO. {drg} is also a model sheet's "
                           "— a diagram sheet and a drawing of a part or "
                           "an assembly cannot be one drawing")
        flow = str(spec.get("flow") or "right")
        if flow not in FLOWS:
            out.append(f'{who}: states "flow": "{flow}" — one of '
                       f'{", ".join(FLOWS)}')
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
            shape = shape_of(b)
            if shape not in SHAPES:
                out.append(f'{who}: block "{bid}" states "shape": '
                           f'"{shape}" — one of {", ".join(SHAPES)}')
            elif shape != "process" and b.get("ports"):
                out.append(f'{who}: block "{bid}" is a {shape} and has '
                           "connectors — a connector stands on a unit's "
                           "own outline, which a flow-chart symbol has "
                           "not got")
            if b.get("step") is not None and not str(b["step"]).strip():
                out.append(f'{who}: block "{bid}" states an empty "step" '
                           "— a step number is what the procedure's own "
                           "text refers to")
            if "." in bid and b.get("ports"):
                out.append(f'{who}: block "{bid}" has connectors and a dot '
                           "in its id — a wire names a terminal "
                           '"<block>.<connector>.<terminal>", so a dot '
                           "there cannot be read back")
            out += port_problems(b, who)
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
        # PIN TO PIN (issue #70): a wire's end names a terminal of a
        # unit's own connector, or anything a connector may name
        for b in blocks:
            for pt in ports(b):
                for name in pt["terminals"]:
                    if name:
                        ends.add(f'{b.get("id")}.{pt["ref"]}.{name}')
        for w in spec.get("wires") or []:
            for end in ("from", "to"):
                ref = str(w.get(end) or "")
                if ref not in ends:
                    out.append(f'{who}: a wire\'s "{end}" is "{ref}", '
                               "which is no terminal, block, symbol or "
                               "connection point of this sheet")
            if (str(w.get("from") or "") == str(w.get("to") or "")
                    and w.get("from")):
                out.append(f'{who}: a wire runs from "{w.get("from")}" to '
                           "itself")
            arrow = w.get("arrow", "none")
            if arrow not in ARROWS:
                out.append(f'{who}: a wire states "arrow": "{arrow}" — one '
                           f'of {", ".join(ARROWS)}')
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
            # AN OUTCOME IS A WAY OUT OF A QUESTION (issue #74): on any
            # other line it names nothing the reader has to choose
            if str(c.get("outcome") or "").strip():
                src = next((b for b in blocks
                            if str(b.get("id") or "") == str(c.get("from"))),
                           None)
                if src is None or shape_of(src) != "decision":
                    out.append(
                        f'{who}: the connector {c.get("from")} -> '
                        f'{c.get("to")} states "outcome": '
                        f'"{c.get("outcome")}" and does not leave a '
                        "decision — an outcome labels the branch out of a "
                        "question, and anywhere else it reads as a choice "
                        "the reader does not have")
        for p in spec.get("panels") or []:
            at = p.get("at", "right")
            if at not in REGIONS:
                out.append(f'{who}: a panel states "at": "{at}" — one of '
                           f'{", ".join(REGIONS)}')
            if not (p.get("items") or p.get("heading")):
                out.append(f"{who}: a panel states neither a heading nor "
                           "any items")
        out += signal_problems(spec, who)
        out += table_problems(spec, who)
        for g in spec.get("groups") or []:
            members = [str(x) for x in (g.get("blocks") or [])]
            if not members:
                out.append(f"{who}: a group frames no blocks")
            for bid in members:
                if bid not in ids:
                    out.append(f'{who}: a group frames "{bid}", which is no '
                               "block of this sheet")
    out += _shared_number_problems(seen)
    return out
