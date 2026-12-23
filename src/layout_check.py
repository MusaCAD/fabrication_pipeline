# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Stage 4c — the layout check (issue #22).

The value check (#14) reads what the sheet SAYS. This one reads how it
LOOKS. The layout engine guarantees that the boxes it placed do not
overlap, which is not the same thing: a leader is a line, not a box, and
the engine's own claims are the only thing it ever tests against. So a
leader could run along the outline it points at, two leaders could cross,
a datum triangle could sit on the diameter sign of its own callout — and
every check the pipeline had would pass. In a real project all of those
reached the vendor and were found by eye.

This check reads the FINISHED .musa, the same way the value check does:
the engine's opinion of the sheet does not come into it. What it reports:

  leader-crossing   two leaders cross each other, so each appears to point
                    at the other's feature;
  leader-on-outline a leader runs ALONG drawn geometry (within 0.5 mm for
                    more than a few mm), where the arrow can no longer be
                    told from the part (ISO 128-22);
  ink-on-text       a symbol, datum triangle, frame or balloon lies on
                    text — the covered glyph is usually the one that
                    carries the meaning;
  leader-across-view a leader reaches its feature THROUGH another view,
                    so it points at the part across ink that says nothing
                    about it;
  leader-across-own-view
                    a SIZE leader that crosses the view it points into,
                    where the near end of the very edge its arrow sits on
                    — the same feature — would have crossed nothing
                    (issue #33);
  leader-across-dimension
                    a leader crosses a dimension LINE, or the arrows of
                    the cutting plane, or its line where that runs on
                    past the view (issue #34), or the pictorial box —
                    ink that belongs to something else entirely;
  leader-across-extension-line
                    a leader crosses an extension line, named by the
                    dimension that draws it — a FAULT (issue #29), not
                    the warning it used to be: the engine now tries the
                    feature's other edge before it accepts one;
  leader-through-arrowhead
                    a leader runs through ANOTHER leader's arrowhead,
                    where the two arrows meet and neither reads as an
                    arrow any more (issue #29). The crossing is AT the
                    other leader's end point, which is exactly where
                    leader-crossing does not look;
  leader-hidden     a leader runs UNDER the pictorial, whose stamped
                    image is opaque, so that part of it is not printed
                    at all (issue #30). Never waivable: a leader the
                    vendor cannot see points at nothing;
  leader-across-text
                    a leader runs through a label that names something
                    else (issue #36) — the engine never tested a rung
                    against the text already on the sheet;
  leader-near-text  ...or passes within LEADER_TEXT_CLEAR_MM of one
                    (issue #61): entering the ink is already too late,
                    since at print resolution a leader a tenth of a
                    millimetre outside the box reads as touching the
                    letter. A cutting plane's letter and its own sight
                    arrow are measured as one mark, because a leader
                    threading the gap between them reads as labelled by
                    the letter;
  labels-read-as-one
                    two labels stand so close on ONE LINE that they read
                    as a single callout (issue #59) — an outside diameter
                    and the THRU of the bore beside it printed one space
                    apart and read as "%%c40 THRU", a bore the part does
                    not have. Crowding is measured in every direction;
                    this is the wider READING gap two callouts need along
                    a shared line;
  callout-column-narrow
                    a callout column too narrow for its own words, so
                    the note comes out one word a line;
  annotation-crowded
                    two annotations closer than the clearance the engine
                    itself keeps between them, so they read as one block
                    — a diameter dim's label dropped into a callout
                    column, say (issue #29);
  label-reads-as-next-line
                    a callout's label flush under the last line of
                    another callout's note, nearer to it than that
                    note's own lines stand to each other (issue #34):
                    an outside diameter under "... FLUSH" read as the
                    note's third line;
  datum-beside-wrong-callout
                    a datum box nearer another callout's text than its
                    own, or on that other callout's own LINE, so the
                    sheet names the wrong feature as the datum;
  hidden-lines-solid
                    a view's HIDDEN lines lying so close together that
                    they print as a solid black patch (issue #106): the
                    turns of a modelled thread drawn behind a panel
                    covered the parts in front of them and the balloon
                    leaders that ended there;
  hatch-empty       a section hatch with no line inside its own
                    boundary (issue #55) — a cut area smaller than the
                    pattern's pitch prints as a bare outline, which a
                    reader takes for a hole;
  annotation-hidden a LABEL or a sight arrow under the pictorial, whose
                    stamped image is opaque (issue #56): leader-hidden
                    asked about leaders only, so the cutting plane's
                    letter printed nowhere and nothing said so. Never
                    waivable, as leader-hidden is not;
  label-inside-detail
                    a label standing inside the boundary circle of a
                    detail view that is not its own (issue #62) — the
                    cutting plane's letter inside an enlargement at the
                    far end of the sheet reads as naming what the detail
                    shows;
  text-off-sheet    text outside the drawing area altogether;
  leaders-parallel  two leaders closer than 2 mm and running together (a
                    WARNING: it reads badly but says nothing false).

Everything but the warning fails /export, as an unwaived value difference
does, and `layout_waivers` in the manifest waives one by name — except
leader-hidden, which no waiver covers.

A balloon is named by its own NUMBER (issue #30). A balloon's LEADER
carries no text of its own, so every finding on a sheet of them read "the
leader of 'balloon'": a reviewer could not tell which crossing they were
looking at, and one waiver string covered the lot, now and on every later
redraw.

What it does NOT see: a DIM's label, which MusaCAD composes at plot time
(the value check reads those through --dump-dims, where the position is
not reported), and a leader crossing another VIEW, which is a question
about where a balloon was planned rather than about the ink.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import musa_writer as mw

P_ANNO = mw.P_ANNO
# the cutting plane's own pens, which draw.py draws it with: what tells its
# line and its sight arrows' shafts from the part's ink (issue #34)
P_CUTLINE = "0 5 255 255 255 2 35"   # explicit Center linetype
P_THICK = "0 3 255 255 255 0 50"     # explicit 0.5 mm lineweight

# printed millimetres
VIEW_GAP = 6.0          # ink further apart than this is another view
VIEW_MIN = 5.0          # ... and a view is bigger than this each way
ALONG_GAP = 0.5         # closer than this, two near-parallel lines merge
ALONG_MM = 3.0          # ... and running together this far is "along"
PARALLEL_GAP = 2.0      # leaders closer than this read as one bundle
PARALLEL_MM = 4.0
CROSS_EPS = 0.5         # how far from its own ends a crossing has to be
INK_TOL = 0.15          # ink may touch text by this much (pen width)
# How near a leader may pass a label that names something else, in printed
# millimetres (issue #61). leader-across-text asks whether the shaft
# ENTERS the label's ink, which at print resolution and with the pen's own
# width is already too late: a leader 0.1 mm outside the box reads as
# touching the letter. Measured over an 18-sheet set that every check
# passed, five leaders came within a millimetre of somebody else's label
# and the nearest was 0.07 mm — a balloon's dot against the top corner of
# a detail's letter B.
LEADER_TEXT_CLEAR_MM = 1.0
# Hidden lines that print as ONE BLACK PATCH (issue #106): a disc this
# wide, in printed millimetres, wholly under the ink of the hidden lines
# drawn at PEN_MM. Two lines of the floor pen touching are 0.6 mm and a
# thread drawn by ISO 6410 at a small size is one heavier band, which
# reads; a millimetre of nothing but ink is a patch, which hides what is
# drawn in front of it.
SOLID_INK_MM = 1.0
# ...over a patch at least this wide, disc included: three hidden lines
# meeting tangent to one another (a flat touching two circles) make one
# such disc where they touch and nothing either side, while a helix's
# patch runs on for millimetres
SOLID_PATCH_MM = 2.0
PEN_MM = 0.30           # musa_plot's --min-lw floor, which hidden lines take
PROBE_MM = 0.1          # ... and the disc is asked at every point this apart
# ANSI31's own perpendicular line spacing, in pattern units: the printed
# pitch is this times the HATCH record's scale (issue #55)
ANSI31_DELTA = 0.125
ANGLE_SIN = 0.026       # sin(1.5 deg): "running along", not crossing
ARROW_MM = 2.5          # a leader's arrowhead, when the sheet states no
ARROW_HALF = 0.18       # dimstyle; half-width as a fraction of its length
# the slack a parts-table cell's measurement gets: the rect given here is
# already the box the writer sized the text to, and both sides estimate
# the same stroke font, so only a real overflow is a finding
CELL_SLOP_MM = 0.15
# how near the drawing's own ink may come to the edge of the room it was
# given (issue #68): a line ON the sheet's border merges with it, so the
# box it belongs to loses the side it is drawn with
BORDER_CLEAR_MM = 1.0
# how near the title block, the parts table or the revision table a word
# the drawing prints may come (issue #87): a notes block placed in the
# room a widened title block leaves had its last line ON the parts list's
# top rule, and its column divider ran up into the words — read through
# as a strike-out, or as one more line of the table
FURNITURE_TEXT_CLEAR_MM = 0.5
CROWD_MM = 0.8          # two annotations closer than this read as one
# ... and so do two closer than this FRACTION of their height, whatever
# the sheet's text size: the lines of one callout's own stack stand 0.8
# of a height apart, so a stranger nearer than half of that is read as
# one of them (issue #33, draw.ANNO_READ_FRAC)
CROWD_FRAC = 0.4
# How far a cutting plane's line runs on past the view it cuts, to the foot
# of its sight arrow (draw.cutting_plane draws it, this reads it back). That
# much of the line is the sheet's own ink and not the part's, so a leader
# across it is across something that is not its own (issue #34)
CUT_OVERSHOOT_MM = 9.0
# The leading of a callout's own stack, as a fraction of its text height:
# the white between one line and the next (draw.place_callouts' 1.8 h
# pitch). Another callout's label starting closer than this under the last
# line, flush with it, is read as the note's next line (issue #34)
STACK_PITCH = 1.8
STACK_LEADING = STACK_PITCH - 1.0
# How wide a gap two labels need ALONG ONE LINE to read as two callouts
# and not as one sentence, as a fraction of the text height (issue #59).
# The stroke font gives every glyph, the space included, 0.62 of the
# height, so this is two spaces: inside it the eye runs the two together
# — on the real sheet an outside diameter and the word THRU of the bore
# beside it printed one space apart and read as "%%c40 THRU", a bore 40
# across that the part does not have.
READ_GAP_FRAC = 1.24
HIDDEN_MM = 0.5         # this much of a leader under the pictorial is gone
# A size leader that could have landed on the near end of the very edge
# it points at, and crosses this much more of the drawing by not doing so
# (issue #33)
LONG_WAY_CROSS = 3      # ink crossings away from its own arrow, at least
LONG_WAY_SAVE = 2       # ... of which the near end would save this many
LONG_WAY_MOVE = 2.0     # and the arrow has to move this far to get there


# How many fields each record carries BEFORE its seven-int property tail
# (musa_writer's own grammar). A POLYLINE's count depends on its points,
# and a DIM may carry a 15-field override block AFTER the tail.
_FIELDS = {
    "LINE": 4, "CIRCLE": 3, "ARC": 5,
    "POLYLINE": lambda rest: 2 + 2 * int(rest[1]),
    "MTEXT": 8, "TEXT": 5, "LEADER": 6, "DIM": 8,
}


class Rec:
    __slots__ = ("kind", "nums", "props", "content", "font", "hatch")

    def __init__(self, kind, nums, props, content="", font=""):
        self.kind, self.nums, self.props = kind, nums, props
        self.content, self.font = content, font
        self.hatch = None                # HATCH: (pattern scale, angle)

    @property
    def anno(self) -> bool:
        return self.props == P_ANNO


TEXT_KINDS = ("MTEXT", "TEXT", "LEADER")


def parse(musa_text: str) -> list[Rec]:
    """Every record of a sheet, as numbers + property tail (+ content).

    The grammar is musa_writer's own, read back: a record is one line, and
    TEXT/MTEXT/LEADER carry a content line and a font line after it."""
    out: list[Rec] = []
    lines = musa_text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        parts = line.split()
        if not parts or parts[0] in ("MUSACAD", "END"):
            continue
        kind = parts[0]
        nums, props = [], ""
        rest = parts[1:]
        if kind == "HATCH":
            # HATCH n (len pts...)* scale angle ox oy props, then pattern
            try:
                nloops = int(rest[0])
            except (ValueError, IndexError):
                continue
            j, loops = 1, []
            for _ in range(nloops):
                np_ = int(rest[j])
                j += 1
                loops.append([(float(rest[j + 2 * k]),
                               float(rest[j + 2 * k + 1]))
                              for k in range(np_)])
                j += 2 * np_
            props = " ".join(rest[j + 4:])
            r = Rec(kind, [c for lp in loops for c in lp], props,
                    content=lines[i] if i < len(lines) else "")
            r.nums = loops                   # HATCH keeps its loops
            # ...and its pattern scale and angle, which is what says how
            # far apart the lines inside it fall (issue #55)
            try:
                r.hatch = (float(rest[j]), float(rest[j + 1]))
            except (ValueError, IndexError):
                r.hatch = None
            i += 1                           # the pattern name
            out.append(r)
            continue
        # the property tail is SEVEN ints, and they are numbers like any
        # other: a record's fields have to be counted, not sniffed (its
        # first property, the layer, is "0" — read as a coordinate it
        # swallowed the whole tail and every record came out as geometry)
        n_fields = _FIELDS.get(kind)
        if n_fields is None:
            continue
        if callable(n_fields):
            n_fields = n_fields(rest)
        try:
            nums = [float(t) for t in rest[:n_fields]]
        except ValueError:
            continue
        props = " ".join(rest[n_fields:n_fields + 7])
        content = font = ""
        if kind in TEXT_KINDS:
            content = lines[i] if i < len(lines) else ""
            font = lines[i + 1] if i + 1 < len(lines) else ""
            i += 2
        out.append(Rec(kind, nums, props, content, font))
    return out


def unescape(s: str) -> str:
    return s.replace("\\n", "\n").replace("\\\\", "\\")


# ------------------------------------------------------------------ ink

# how far from where it was meant an arrow may land: from a stated point,
# and from its part's own cut area
TARGET_MM = 0.5
TARGET_AREA_MM = 1.5


def _in_loop(loop, p) -> bool:
    """Is this point inside a closed loop of points?"""
    inside = False
    for (x0, y0), (x1, y1) in zip(loop, loop[1:] + loop[:1]):
        if (y0 > p[1]) != (y1 > p[1]) and \
                p[0] < x0 + (p[1] - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def loaded_linetype(r: Rec) -> bool:
    """Is this record drawn in a linetype the sheet LOADED (an LTYPEDEF,
    numbered from 4 up) rather than one of MusaCAD's own four?"""
    f = str(r.props).split()
    try:
        return len(f) > 5 and int(f[5]) >= 4
    except ValueError:
        return False


def text_ink(r: Rec):
    """The AABB of the glyphs a text record really draws."""
    body = unescape(r.content)
    if not body.strip():
        return None
    if r.kind == "MTEXT":
        x, y, width, h, rot, wf, ls, attach = r.nums[:8]
        # TURNED as it is drawn (issue #82): a terminal name reading up
        # the sheet was measured lying across it, so a wire through it
        # was measured beside it
        return mw.mtext_ink((x, y), body.split("\n"), h, attach=int(attach),
                            line_spacing=ls, width_factor=wf, width=width,
                            rotation=rot)
    if r.kind == "TEXT":
        x, y, h, _rot, just = r.nums[:5]
        w = mw.glyph_ink_w(body, h)
        x0 = x - (w / 2 if int(just) == 1 else (w if int(just) == 2 else 0))
        return (x0, y - mw.glyph_descent(body, h), x0 + w, y + h)
    if r.kind == "LEADER":
        _tx, _ty, kx, ky, h = r.nums[:5]
        return mw.leader_text_ink((kx, ky), body, h, 2.5)
    return None


def segments(r: Rec):
    """A record's drawn strokes as line segments (arcs and circles are
    walked at 24 steps, which is finer than anything this measures)."""
    k = r.kind
    if k == "LINE":
        return [((r.nums[0], r.nums[1]), (r.nums[2], r.nums[3]))]
    if k == "POLYLINE":
        closed, n = int(r.nums[0]), int(r.nums[1])
        pts = [(r.nums[2 + 2 * i], r.nums[3 + 2 * i]) for i in range(n)]
        segs = list(zip(pts, pts[1:]))
        if closed and len(pts) > 2:
            segs.append((pts[-1], pts[0]))
        return segs
    if k in ("CIRCLE", "ARC"):
        cx, cy, rad = r.nums[0], r.nums[1], r.nums[2]
        a0, a1 = (r.nums[3], r.nums[4]) if k == "ARC" else (0.0, 2 * math.pi)
        if a1 <= a0:
            a1 += 2 * math.pi
        n = 24
        pts = [(cx + rad * math.cos(a0 + (a1 - a0) * i / n),
                cy + rad * math.sin(a0 + (a1 - a0) * i / n))
               for i in range(n + 1)]
        return list(zip(pts, pts[1:]))
    if k == "HATCH":
        segs = []
        for loop in r.nums:
            segs += list(zip(loop, loop[1:])) + [(loop[-1], loop[0])]
        return segs
    return []


def _hidden(r: Rec) -> bool:
    """Is this record drawn in MusaCAD's own Hidden linetype (3)?"""
    f = str(r.props).split()
    try:
        return len(f) > 5 and int(f[5]) == 3 and not (int(f[1]) & 2)
    except ValueError:
        return False


def _pt_seg(p, a, b) -> float:
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    ll = dx * dx + dy * dy
    t = 0.0 if ll == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx
                                               + (p[1] - ay) * dy) / ll))
    return math.hypot(p[0] - ax - t * dx, p[1] - ay - t * dy)


def solid_patches(segs, unit_mm=1.0, disc=SOLID_INK_MM, pen=PEN_MM,
                  patch=SOLID_PATCH_MM):
    """Where these strokes, drawn at `pen`, print as solid ink: each patch
    as (x, y, printed mm2), x and y in sheet units. A spot is solid where
    a disc `disc` across, every point of it tested, lies under the ink,
    and a patch is reported where such spots run at least `patch` across.
    Only cells crowded with strokes are asked at all, so a sheet of
    ordinary hidden lines costs next to nothing."""
    if not segs or not unit_mm:
        return []
    half = pen / 2.0
    rad = disc / 2.0
    cell = 0.5                                   # printed mm
    grid = {}
    for a, b in segs:
        a = (a[0] * unit_mm, a[1] * unit_mm)
        b = (b[0] * unit_mm, b[1] * unit_mm)
        i0 = int(math.floor((min(a[0], b[0]) - half) / cell))
        i1 = int(math.floor((max(a[0], b[0]) + half) / cell))
        j0 = int(math.floor((min(a[1], b[1]) - half) / cell))
        j1 = int(math.floor((max(a[1], b[1]) + half) / cell))
        if (i1 - i0 + 1) * (j1 - j0 + 1) > 4000:
            continue                             # a long stroke: no patch
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                grid.setdefault((i, j), []).append((a, b))
    # a disc the size of `disc` under ink needs strokes all across it
    need = max(2, int(disc / pen))
    # every point of the disc on a PROBE_MM grid: white narrower than
    # that prints as black anyway, and a coarser probe misses the white
    # between three lines a third of a millimetre apart
    n = int(math.ceil(rad / PROBE_MM))
    probes = sorted(((i * PROBE_MM, j * PROBE_MM)
                     for i in range(-n, n + 1) for j in range(-n, n + 1)
                     if math.hypot(i, j) * PROBE_MM <= rad + 1e-9),
                    key=lambda q: -math.hypot(*q))

    def inked(p):
        key = (int(math.floor(p[0] / cell)), int(math.floor(p[1] / cell)))
        return any(_pt_seg(p, a, b) <= half for a, b in grid.get(key, ()))

    step = cell / 2.0
    solid = []
    for (i, j), here in grid.items():
        if len(here) < need:
            continue
        for di in (0.25, 0.75):
            for dj in (0.25, 0.75):
                c = ((i + di) * cell, (j + dj) * cell)
                if all(inked((c[0] + px, c[1] + py)) for px, py in probes):
                    solid.append(c)
    # one patch per touching group of solid spots
    at = {(math.floor(c[0] / step), math.floor(c[1] / step)): c
          for c in solid}
    patches, seen = [], set()
    for key in sorted(at):
        if key in seen:
            continue
        group, todo = [], [key]
        seen.add(key)
        while todo:
            m = todo.pop()
            group.append(at[m])
            for di in (-1, 0, 1):
                for dj in (-1, 0, 1):
                    n = (m[0] + di, m[1] + dj)
                    if n in at and n not in seen:
                        seen.add(n)
                        todo.append(n)
        xs = [g[0] for g in group]
        ys = [g[1] for g in group]
        if max(max(xs) - min(xs), max(ys) - min(ys)) + disc < patch:
            continue
        area = len(group) * step * step + math.pi * rad * rad
        patches.append((sum(xs) / len(xs) / unit_mm,
                        sum(ys) / len(ys) / unit_mm, area))
    return patches


def _seg_key(a, b):
    """One drawn segment, by its own endpoints — the key the pipeline's own
    records are recognised by (issue #47). Both sides come from the same
    record strings, so the floats are identical; rounding only guards the
    round trip through text."""
    p = (round(a[0], 6), round(a[1], 6))
    q = (round(b[0], 6), round(b[1], 6))
    return (p, q) if p <= q else (q, p)


def rect_of(segs):
    xs = [p[0] for s in segs for p in s]
    ys = [p[1] for s in segs for p in s]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def overlaps(a, b, pad=0.0) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0]
                or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def collinear_run(p0, p1, q0, q1, gap) -> float:
    """Length of q that runs ALONG p (near-parallel, within `gap`)."""
    ux, uy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(ux, uy)
    vx, vy = q1[0] - q0[0], q1[1] - q0[1]
    M = math.hypot(vx, vy)
    if L < 1e-9 or M < 1e-9:
        return 0.0
    ux, uy, vx, vy = ux / L, uy / L, vx / M, vy / M
    if abs(ux * vy - uy * vx) > ANGLE_SIN:
        return 0.0
    for q in (q0, q1):
        if abs((q[0] - p0[0]) * -uy + (q[1] - p0[1]) * ux) > gap:
            return 0.0
    t0, t1 = sorted(((q0[0] - p0[0]) * ux + (q0[1] - p0[1]) * uy,
                     (q1[0] - p1[0]) * ux + (q1[1] - p1[1]) * uy + L))
    return max(0.0, min(L, t1) - max(0.0, t0))


def segs_cross(a0, a1, b0, b1, eps) -> bool:
    rx, ry = a1[0] - a0[0], a1[1] - a0[1]
    sx, sy = b1[0] - b0[0], b1[1] - b0[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return False
    qpx, qpy = b0[0] - a0[0], b0[1] - a0[1]
    t = (qpx * sy - qpy * sx) / den
    u = (qpx * ry - qpy * rx) / den
    la = math.hypot(rx, ry) or 1.0
    lb = math.hypot(sx, sy) or 1.0
    return (eps / la < t < 1.0 - eps / la
            and eps / lb < u < 1.0 - eps / lb)


def _rect_near(rect, pt, tol) -> bool:
    """Is `pt` inside `rect` or within `tol` of it?"""
    return (rect[0] - tol <= pt[0] <= rect[2] + tol
            and rect[1] - tol <= pt[1] <= rect[3] + tol)


def seg_in_rect(a, b, rect, tol) -> bool:
    """Does the segment enter the rect (shrunk by `tol`)? Endpoints inside
    count; so does a crossing of any of its four edges."""
    r = (rect[0] + tol, rect[1] + tol, rect[2] - tol, rect[3] - tol)
    if r[0] >= r[2] or r[1] >= r[3]:
        return False
    for p in (a, b):
        if r[0] <= p[0] <= r[2] and r[1] <= p[1] <= r[3]:
            return True
    corners = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
    for i in range(4):
        if segs_cross(a, b, corners[i], corners[(i + 1) % 4], 0.0):
            return True
    return False


def dim_styles(musa_text: str):
    """(arrow size per DIMSTYLE index, DIMLFAC per index, arrow TYPE per
    index), read off the sheet's own style records.

    parse() skips both — they draw nothing themselves — but a LEADER's
    arrowhead is drawn at its style's arrow size and in its shape (a
    balloon that ends inside a part's own cut area ends in a DOT, issue
    #32), and what a DIM measures is multiplied by its style's DIMLFAC
    before it is printed, which is how a detail view's dimensions read
    true (musa_writer.dimunits)."""
    arrows, lfacs, types = [], {}, []
    for line in musa_text.splitlines():
        tok = line.split()
        if not tok:
            continue
        try:
            if tok[0] == "DIMSTYLE" and len(tok) > 3:
                arrows.append(float(tok[2]))
                types.append(int(tok[3]))
            elif tok[0] == "DIMUNITS" and len(tok) > 5:
                lfacs[int(tok[1])] = float(tok[5])
        except ValueError:
            continue
    return arrows, lfacs, types


def dim_posts(musa_text: str) -> dict:
    """DIMPOST per DIMSTYLE index, as the sheet states it: the text a
    measurement is composed into, "(<>)" for an auxiliary (REFERENCE)
    dimension (issue #37). Read separately from dim_styles so a finding
    can call a dimension what the reader sees it as.

    Split on the SPACE and not on whitespace: a post carries its own
    spaces as \x1f (a tolerance is "<>\x1f+0.2/0", issue #41), which the
    strict parser reads as one token and str.split() does not."""
    out = {}
    for line in musa_text.splitlines():
        tok = line.split(" ")
        if len(tok) == 15 and tok[0] == "DIMUNITS":
            try:
                idx = int(tok[1])
            except ValueError:
                continue
            post = "" if tok[13] == "-" else tok[13].replace("\x1f", " ")
            if post:
                out[idx] = post
    return out


def arrowhead(tip, knee, size, kind=0):
    """The terminator MusaCAD draws at a leader's tip.

    `kind` is the style's ArrowType (core/properties.hpp). 0, the house
    style, is a filled triangle: apex ON the tip, base `size` along the
    leader towards the knee, half-width 0.18*size (scene_snapshot.cpp
    hands the leader's own dimstyle arrow size to append_arrowhead;
    core/dimension.cpp's proportions, the ones draw.dim_arrowhead models
    for a lettered dim). 3 is the DOT a balloon ends in when it lands
    inside its part's own cut area (issue #32) — a filled diamond of
    radius 0.35*size about the tip, dimension.cpp's own."""
    ux, uy = knee[0] - tip[0], knee[1] - tip[1]
    ln = math.hypot(ux, uy)
    if ln < 1e-9 or size <= 0.0:
        return []
    ux, uy = ux / ln, uy / ln
    px, py = -uy, ux
    if kind == 3:
        r = size * 0.35
        return [(tip[0] + px * r, tip[1] + py * r),
                (tip[0] + ux * r, tip[1] + uy * r),
                (tip[0] - px * r, tip[1] - py * r),
                (tip[0] - ux * r, tip[1] - uy * r)]
    bx, by = tip[0] + ux * size, tip[1] + uy * size
    return [(tip[0], tip[1]),
            (bx + px * size * ARROW_HALF, by + py * size * ARROW_HALF),
            (bx - px * size * ARROW_HALF, by - py * size * ARROW_HALF)]


def seg_meets_poly(a, b, poly) -> bool:
    """Does the segment touch a filled polygon — crossing an edge, or
    lying inside it?"""
    if not poly:
        return False
    edges = list(zip(poly, poly[1:] + poly[:1]))
    if any(segs_cross(a, b, p, q, 0.0) for p, q in edges):
        return True
    return any(_point_in_poly(poly, p) for p in (a, b))


def inside_run(a, b, rect) -> float:
    """How much of the segment lies INSIDE the rect (Liang-Barsky): what
    an opaque stamp over that rect would hide."""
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
    if t1 <= t0:
        return 0.0
    return (t1 - t0) * math.hypot(dx, dy)


def balloon_numbers(recs, texts):
    """[(centre, radius, number)] for every balloon on the sheet.

    draw.balloons_fan draws the circle beside the knee and the number in
    it, so the number is a short text whose middle lies inside an
    annotation circle (issue #30)."""
    out = []
    for r in recs:
        if not r.anno or r.kind != "CIRCLE":
            continue
        c, rad = (r.nums[0], r.nums[1]), r.nums[2]
        for tr, ink in texts:
            body = unescape(tr.content).strip()
            if not body or len(body) > 4:
                continue
            mid = ((ink[0] + ink[2]) / 2.0, (ink[1] + ink[3]) / 2.0)
            if math.dist(mid, c) <= rad:
                out.append((c, rad, body))
                break
    return out


def leader_name(content: str, knee, balloons, texts=(), near=0.0) -> str:
    """What to call this leader in a finding: its own label, else the
    NUMBER of the balloon its knee carries (issue #30), else the words
    that END at its knee — a callout left of its view is drawn with its
    words running back, and those are a text of their own (issue #89)."""
    lab = mw.esc(unescape(content))[:18]
    if lab:
        return lab
    for c, rad, num in balloons:
        if math.dist(knee, c) <= rad * 1.2:
            return f"balloon {num}"
    for r, ink in texts:
        if r.kind == "MTEXT" and 0.0 <= knee[0] - ink[2] <= near \
                and ink[1] - near <= knee[1] <= ink[3]:
            return mw.esc(unescape(r.content))[:18]
    return ""


# -------------------------------------------------------------- the check

SYMBOL_KINDS = ("POLYLINE", "CIRCLE", "ARC", "HATCH")


def check_sheet(musa_text: str, draw_area, unit_mm=1.0, table_band=None,
                where="", boxes=(), blocks=(), furniture=(),
                cells=(), details=(), labels=(),
                ink_area=None, wires=None, units=(),
                fields=(), targets=(), frames=()) -> list[dict]:
    """Every layout fault this sheet carries.

    `draw_area` is the sheet's own drawing area and `unit_mm` how many
    printed millimetres one sheet unit is (num/den), so every tolerance
    here is in PRINTED millimetres whatever the scale. `table_band` is the
    parts table's rows and `boxes` the pictorial box: both are the
    pipeline's own furniture rather than the drawing's ink, and a frame
    the pipeline drew is not a view of the part.

    `blocks` is the TEMPLATE's furniture inside the drawing area, as
    (name, rect): on a widened sheet the title block and the revision
    table keep their A4 width and the area is the whole sheet inside the
    border, so their own rules and text are inside it and are not the
    drawing's ink — while an annotation that lands on them is a fault
    the old area test used to catch for free (issue #28).

    `furniture` is the pipeline's OWN records, verbatim (SheetContext
    .furniture): the title block the template drew and the parts table's
    grid and cells. Everything else inside the table band or on a block
    is the drawing's, and a view there is a fault (issue #47) — before
    this the band was furniture whole, so a section drawn down through
    the vendor's parts list read as the list's own rules.

    `details` is each detail view's boundary circle as
    (cx, cy, r, label) and `labels` the pipeline's OWN labels as
    (ink, text) — the view captions, the cutting plane's letters, a
    detail's letter on the view it came from. Neither is on the sheet:
    a circle is a circle, and nothing in the file says which one bounds
    an enlargement or which text names a view. The engine knows, as it
    knows its own furniture (issue #47), so it says so — and a letter
    standing inside somebody else's detail circle is then a fault
    (issue #62).

    `cells` is the parts table's own cells as (column, rect)
    (musa_writer.parts_cell_rects): a cell whose text is wider than its
    column is read back here (issue #48). The writer already knew — it
    reports the overflow and prints the text at the floor anyway — but
    only /draw's own exit message carried that, so a REMARKS value 2.6
    times its column wide went out over the WEIGHT cell and past the
    table's right-hand border with a clean layout report.

    `ink_area` is the room this sheet's own ink was given, on a sheet
    whose ink is laid out to an area rather than placed view by view — a
    diagram sheet (issue #68). Ink at that edge merges with the sheet's
    own border line, and a box that merges with the frame has lost the
    side it is drawn with; a .musa does not say where the edge is, so
    the engine states it.

    `targets` is where the engine MEANT each arrow to land (issue #89), as
    (name, point, areas): a callout's stated point, or the cut areas of
    the part a balloon names. A sheet does not say which ink is which
    part, so an arrow that ended in the part beside the one its words
    name read as right to every other test here.

    `wires` is every LINE of a diagram sheet — its wires and connectors
    — as (name, points, (from, to)), and `units` its units and symbols
    as (name, rect, "block" | "symbol") (issue #82). A .musa says
    neither which polyline is a wire nor which rect is a unit, and two
    interconnection sheets went out with wires drawn over each other,
    through terminal names and across units while every check passed.
    Given them, the check reports a wire drawn along another
    (`wire-on-wire`), a corner of one standing on another
    (`wire-corner-on-wire`, issue #92), a wire through any word on the sheet
    (`wire-through-text`), a wire across a unit or a symbol it does not
    end on (`wire-across-unit`), and — on such a sheet — one label
    printed over another (`text-on-text`)."""
    recs = parse(musa_text)
    u = lambda mm: mm / unit_mm if unit_mm else mm        # noqa: E731

    def in_area(rect):
        return rect is not None and overlaps(rect, draw_area)

    def on_block(rect):
        """The template furniture this rect lies on, if any."""
        for name, b in blocks:
            if rect is not None and overlaps(rect, b):
                return name
        return None

    def is_furniture(rect, with_boxes=True):
        if rect is None:
            return False
        if table_band is not None and overlaps(rect, table_band):
            return True
        if on_block(rect):
            return True
        if not with_boxes:
            # the pictorial's own frame and the image inside it are the
            # pipeline's, but a LABEL that fell in there is not: it is
            # the drawing's, and it does not print (issue #56)
            return False
        pad = u(1.5)
        return any(b[0] - pad <= rect[0] and rect[2] <= b[2] + pad
                   and b[1] - pad <= rect[1] and rect[3] <= b[3] + pad
                   for b in boxes)

    texts = []
    for r in recs:
        if r.kind not in TEXT_KINDS:
            continue
        ink = text_ink(r)
        if ink is None or not in_area(ink) or is_furniture(ink):
            continue
        texts.append((r, ink))

    balloons = balloon_numbers(recs, texts)
    arrow_mm, lfacs, arrow_type = dim_styles(musa_text)
    boxed = [rect_of(segments(r)) for r in recs
             if r.anno and r.kind == "POLYLINE" and int(r.nums[1]) == 4]

    leaders = []
    for r in recs:
        if r.kind != "LEADER":
            continue
        tip, knee = tuple(r.nums[:2]), tuple(r.nums[2:4])
        style = int(r.nums[5]) if len(r.nums) > 5 else 0
        size = arrow_mm[style] if 0 <= style < len(arrow_mm) else u(ARROW_MM)
        kind = arrow_type[style] if 0 <= style < len(arrow_type) else 0
        leaders.append((tip, knee, leader_name(r.content, knee, balloons,
                                             texts, u(2.0)),
                        arrowhead(tip, knee, size, kind)))
    dims, exts = dim_ink(recs, u(0.72), u(1.5), lfacs,
                         dim_posts(musa_text))

    geom = []
    for r in recs:
        if r.anno or r.kind not in ("LINE", "POLYLINE", "ARC", "CIRCLE"):
            continue
        for a, b in segments(r):
            rect = (min(a[0], b[0]), min(a[1], b[1]),
                    max(a[0], b[0]), max(a[1], b[1]))
            if in_area(rect) and not is_furniture(rect):
                geom.append((a, b))

    out = []

    def add(kind, what, severity="fail", waivable=True):
        f = {"kind": kind, "what": (where + ": " if where else "") + what,
             "severity": severity}
        if not waivable:
            f["waivable"] = False
        out.append(f)

    # 0. the drawing's own ink where the FURNITURE lives (issue #47).
    # Everything above reads the band and the blocks as furniture whole,
    # so that a table rule is not somebody's outline — which is also why
    # a section drawn 10 mm down into the parts table's top row was
    # reported by nothing at all. The pipeline's own records are known
    # here (`furniture`), so whatever else is in there is the drawing's.
    own = {_seg_key(a, b)
           for r in (parse("\n".join(furniture)) if furniture else ())
           for a, b in segments(r)}
    drawn = [(a, b, "")
             for r in recs
             if not r.anno
             and r.kind in ("LINE", "POLYLINE", "ARC", "CIRCLE")
             for a, b in segments(r)
             if _seg_key(a, b) not in own]
    for name, rect in ((("the parts table", table_band),)
                      + tuple(("the " + n, r) for n, r in blocks)):
        if rect is None:
            continue
        worst, deepest, whose = None, 0.0, ""
        # A DIMENSION'S OWN LINES ARE DRAWN INK TOO (issue #57): this loop
        # read the sheet's LINE, POLYLINE, ARC and CIRCLE records, and a
        # DIM draws neither of those — MusaCAD draws its dimension line
        # and its extension lines from the record itself. So an overall
        # width dim placed at the height of the revision table ran its
        # dimension line through the table's bottom row for 80 printed
        # mm, reading as one of the table's own rules, and the check that
        # exists for exactly this passed the sheet.
        for a, b, dname in drawn + list(dims) + list(exts):
            seg = (min(a[0], b[0]), min(a[1], b[1]),
                   max(a[0], b[0]), max(a[1], b[1]))
            if not overlaps(seg, rect):
                continue
            # how far INTO the furniture it reaches, in printed mm
            over = max(min(seg[3], rect[3]) - max(seg[1], rect[1]),
                       min(seg[2], rect[2]) - max(seg[0], rect[0]))
            if over >= deepest:
                worst, deepest = (a, b), over
                whose = f" ({dname})" if dname else ""
        if worst is not None:
            add("ink-in-furniture",
                f"the drawing is drawn into {name}: ink{whose} at "
                f"{worst[0][0] * unit_mm:.0f}, {worst[0][1] * unit_mm:.0f} mm "
                f"reaches {deepest * unit_mm:.1f} printed mm into it")

    # 0b. THE DRAWING'S OWN WORDS ON THE FURNITURE (issue #87). Every
    # text check below drops a word lying on a block as the furniture's
    # own, which is right for the title block's fields and the table's
    # cells and wrong for a note the engine put there: a notes block's
    # last line printed on the parts list's top rule and the sheet passed.
    # The pipeline's own records are known (`furniture`), so any OTHER
    # word that reaches within FURNITURE_TEXT_CLEAR_MM of a block is the
    # drawing's, standing on the furniture.
    own_text = {(r.kind, tuple(r.nums), r.content)
                for r in (parse("\n".join(furniture)) if furniture else ())
                if r.kind in TEXT_KINDS}
    clear_t = u(FURNITURE_TEXT_CLEAR_MM)
    for r in recs:
        if r.kind not in TEXT_KINDS \
                or (r.kind, tuple(r.nums), r.content) in own_text:
            continue
        ink = text_ink(r)
        if ink is None:
            continue
        for name, rect in ((("the parts table", table_band),)
                           + tuple(("the " + n, b) for n, b in blocks)):
            if rect is None or not overlaps(ink, rect, clear_t):
                continue
            words = unescape(r.content).replace("\n", " ").strip()
            gap = max(rect[1] - ink[3], ink[1] - rect[3],
                      rect[0] - ink[2], ink[0] - rect[2])
            how = (f"{gap * unit_mm:.2f} mm from it" if gap * unit_mm >= 0.01
                   else "touching it" if gap * unit_mm > -0.01
                   else f"{-gap * unit_mm:.2f} printed mm into it")
            add("text-on-furniture",
                f"the text {words[:40]!r} stands on {name}: its ink is "
                f"{how}, under the {FURNITURE_TEXT_CLEAR_MM} mm a word "
                "keeps from the title block's own lines")
            break

    # 0a. THE DRAWING'S OWN INK ON THE BORDER (issue #68). A diagram's
    # boxes are spread over the room the sheet gives them, and that room
    # ends at the sheet's own frame: a box laid out flush with it has no
    # side of its own there, and a group frame round that box has nowhere
    # to go at all. Only a sheet that states the area its ink was laid
    # out in is asked.
    if ink_area is not None:
        clear = u(BORDER_CLEAR_MM)
        worst, least = None, None
        for a, b, _n in drawn:
            for pt in (a, b):
                d = min(pt[0] - ink_area[0], ink_area[2] - pt[0],
                        pt[1] - ink_area[1], ink_area[3] - pt[1])
                if d < clear and (least is None or d < least):
                    worst, least = pt, d
        if worst is not None:
            how = (f"reaches {-least * unit_mm:.1f} printed mm past"
                   if least < 0 else
                   f"stands {least * unit_mm:.1f} printed mm from")
            add("ink-on-border",
                f"the drawing's own ink at {worst[0] * unit_mm:.0f}, "
                f"{worst[1] * unit_mm:.0f} mm {how} the edge of the room "
                "it was given — it merges with the sheet's own border and "
                "loses the line it is drawn with (keep "
                f"{BORDER_CLEAR_MM:.1f} mm clear)")

    # 0w. A DIAGRAM'S LINES (issue #82): what the engine routed, read
    # against everything else on the finished sheet
    if wires is not None:
        _check_wires(wires, units, texts, u, unit_mm, add)

    # 0t. A TITLE-BLOCK FIELD OVER ITS OWN CELL (issue #80): the text
    # the sheet wrote into a field, read back against the cell the
    # template's rules draw round it. The title block is furniture, so
    # nothing above reads it — and a three-line description printed over
    # the REF. DRG. NO. row with both checks green.
    slop = u(CELL_SLOP_MM)
    for name, cell in fields:
        for r in recs:
            if r.kind != "MTEXT":
                continue
            x, y = r.nums[0], r.nums[1]
            if not (cell[0] - 1e-6 <= x <= cell[2] + 1e-6
                    and cell[1] - 1e-6 <= y <= cell[3] + 1e-6):
                continue
            ink = text_ink(r)
            if ink is None:
                continue
            over = max(cell[0] - ink[0], ink[2] - cell[2],
                       cell[1] - ink[1], ink[3] - cell[3])
            if over > slop:
                add("titleblock-field-overflows-cell",
                    f"the title block's {name!r} field prints "
                    f"{over * unit_mm:.1f} printed mm past its own cell, "
                    "over the field beside it: "
                    f"{unescape(r.content).strip()[:60]!r}")

    # 0b. a parts-table cell printed wider than its own column (#48)
    for r in recs:
        if r.kind != "MTEXT":
            continue
        ink = text_ink(r)
        if ink is None:
            continue
        mid = ((ink[0] + ink[2]) / 2.0, (ink[1] + ink[3]) / 2.0)
        for entry in cells:
            # a DIAGRAM's table reports under a kind of its own
            # (issue #72): the fault is the same one, but a sheet that
            # carries no parts table must not be told it has one
            key, cell = entry[0], entry[1]
            kind = (entry[2] if len(entry) > 2
                    else "parts-cell-overflows-column")
            if not (cell[0] <= mid[0] <= cell[2]
                    and cell[1] <= mid[1] <= cell[3]):
                continue
            room = cell[2] - cell[0]
            over = (ink[2] - ink[0]) - room
            if over > u(CELL_SLOP_MM):
                add(kind,
                    f"the {key.upper()} cell prints "
                    f"{(ink[2] - ink[0]) * unit_mm:.1f} mm of text in a "
                    f"{room * unit_mm:.1f} mm column — "
                    f"{over * unit_mm:.1f} mm of it is over the cells "
                    f"beside it: {unescape(r.content).strip()[:60]!r}")
            break

    def who(lab, tip) -> str:
        """This leader, by name. A balloon carries its own number
        (issue #30); a leader with no label at all is named by where its
        arrow lands, which is all there is left to tell it by."""
        return repr(lab) if lab else (
            f"the leader landing at {tip[0] * unit_mm:.0f}, "
            f"{tip[1] * unit_mm:.0f} mm")

    # 1. leaders crossing each other
    # by the PAIR, not by their labels: every balloon's leader carries
    # the same empty label, and keying on that reported one crossing for
    # a whole fan of them (issue #25)
    for i, (t1, k1, l1, _h1) in enumerate(leaders):
        for t2, k2, l2, _h2 in leaders[i + 1:]:
            if segs_cross(t1, k1, t2, k2, u(CROSS_EPS)):
                add("leader-crossing",
                    f"the leaders of {who(l1, t1)} and {who(l2, t2)} "
                    "cross each other")

    # 2. a leader running along drawn geometry
    for t, k, lab, _h in leaders:
        worst, which = 0.0, None
        lr = (min(t[0], k[0]) - u(ALONG_GAP), min(t[1], k[1]) - u(ALONG_GAP),
              max(t[0], k[0]) + u(ALONG_GAP), max(t[1], k[1]) + u(ALONG_GAP))
        for a, b in geom:
            if not overlaps(lr, (min(a[0], b[0]), min(a[1], b[1]),
                                 max(a[0], b[0]), max(a[1], b[1]))):
                continue
            run = collinear_run(t, k, a, b, u(ALONG_GAP))
            if run > worst:
                worst, which = run, (a, b)
        if worst > u(ALONG_MM):
            add("leader-on-outline",
                f"the leader of {who(lab, t)} runs along the outline for "
                f"{worst * unit_mm:.1f} mm — the arrow cannot be told from "
                "the part it points at")

    # 3. ink on text: a symbol, triangle, frame or balloon over a label
    for r in recs:
        if not r.anno or r.kind not in SYMBOL_KINDS:
            continue
        segs = segments(r)
        srect = rect_of(segs)
        if srect is None or not in_area(srect):
            continue
        filled = r.kind == "HATCH" and "SOLID" in r.content.upper()
        for tr, ink in texts:
            if not overlaps(srect, ink):
                continue
            if filled and _poly_rect_overlap(r.nums[0], ink, u(INK_TOL)):
                hit = True
            else:
                hit = any(seg_in_rect(a, b, ink, u(INK_TOL))
                          for a, b in segs)
            if hit:
                add("ink-on-text",
                    f"{_name(r, filled)} lies on the text "
                    f"{unescape(tr.content).strip()[:28]!r}")
                break

    # 3b. a DIMENSION's own ink over a label (issue #29): the shared
    #     extension line of two location dims running through a callout's
    #     words. A DIM's label is composed at plot time and is not on the
    #     sheet, so the only ink here is the lines dimension.cpp draws
    #     from the record — which is exactly what the reader sees.
    seen: set = set()
    for what, segs in (("a dimension line", dims),
                       ("an extension line", exts)):
        for a, b, dname in segs:
            for tr, ink in texts:
                # into the BODY of the label, not across the corner of
                # its box: a line a quarter of a letter's height from the
                # top of an "A" grazes the box and covers no glyph
                if not seg_in_rect(a, b, ink,
                                   max(u(INK_TOL), 0.25 * _text_h(tr))):
                    continue
                body = unescape(tr.content).strip()[:28]
                if (what, dname, body) in seen:
                    continue
                seen.add((what, dname, body))
                add("ink-on-text",
                    f"{what} ({dname}) runs through the text {body!r}")

    # 4. a leader that reaches its feature through ANOTHER view
    views = view_clusters(geom, u(VIEW_GAP), u(VIEW_MIN))
    for t, k, lab, _h in leaders:
        own = _own_view(views, t, u(2.0))
        for i, (bb, segs) in enumerate(views):
            if i == own:
                continue
            if any(segs_cross(t, k, a, b, 0.0) for a, b in segs):
                add("leader-across-view",
                    f"the leader of {who(lab, t)} reaches its feature "
                    f"through the view at ({bb[0] * unit_mm:.0f}, "
                    f"{bb[1] * unit_mm:.0f}) mm, which says nothing about "
                    "the part it points at — balloon or call it out in "
                    "the view that does")
                break

    # 5. a leader across ink that belongs to something else: a dimension
    #    line, an extension line, the cutting plane's arrows, the
    #    pictorial box. EVERY kind it crosses is reported, not the first
    #    one found: a balloon that crossed a dimension line on its way
    #    into the pictorial was reported for the dimension alone, and the
    #    pictorial — which hides it altogether — went unsaid (issue #30).
    arrows = cut_arrows(recs)
    cut_line = [(a, b, "")
                for a, b in cut_line_ends(recs, u(CUT_OVERSHOOT_MM))]
    box_edges = []
    for b in boxes:
        pts = [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]
        box_edges += [(p, q, "") for p, q in zip(pts, pts[1:] + pts[:1])]
    for t, k, lab, _h in leaders:
        # the pictorial's image is OPAQUE, so a leader that runs under it
        # is not printed there at all: no waiver makes that readable
        hidden = max((inside_run(t, k, b) for b in boxes), default=0.0)
        if hidden > u(HIDDEN_MM):
            add("leader-hidden",
                f"the leader of {who(lab, t)} runs {hidden * unit_mm:.1f} "
                "mm under the pictorial, which is stamped over it: that "
                "much of the leader is not printed at all", waivable=False)
        for kind, what, segs in (
                ("leader-across-dimension", "a dimension line", dims),
                ("leader-across-dimension", "the cutting plane's arrow",
                 [(a, b, "") for a, b in arrows]),
                ("leader-across-dimension", "the cutting plane's line",
                 cut_line),
                ("leader-across-dimension", "the pictorial box",
                 [] if hidden > u(HIDDEN_MM) else box_edges),
                ("leader-across-extension-line", "an extension line",
                 exts)):
            for a, b, dname in segs:
                if segs_cross(t, k, a, b, u(0.2)):
                    add(kind, f"the leader of {who(lab, t)} crosses {what}"
                        + (f" ({dname})" if dname else ""))
                    break

    # 5b. a size leader taking the long way round its own feature
    #     (issue #33): a diameter anchored on the FAR edge of the
    #     cylinder it names, so its shaft crosses the outline, the centre
    #     line and every hidden line between — where the near end of the
    #     same drawn edge is the same feature and crosses nothing. Only a
    #     leader that names a SIZE is asked: a note's arrow means the
    #     spot it was put on.
    stated = [q for _n, q, _a in targets if q is not None]
    for t, k, lab, _h in leaders:
        if "%%c" not in (lab or ""):
            continue
        if any(math.dist(t, q) <= u(TARGET_MM) for q in stated):
            # the manifest put this arrow HERE and names no feature of
            # size, so its words are a note that happens to quote a
            # diameter: no other point says the same thing (issue #89)
            continue
        home = None
        for r in recs:
            if r.anno or r.kind not in ("LINE", "POLYLINE", "ARC", "CIRCLE"):
                continue
            segs = segments(r)
            if not segs or min(_seg_dist(a, b, t) for a, b in segs) > u(0.5):
                continue
            if home is None or len(segs) > len(home):
                home = segs
        if home is None:
            continue
        alt = min((_near_pt(a, b, k) for a, b in home),
                  key=lambda p: math.dist(p, k))
        if math.dist(alt, t) < u(LONG_WAY_MOVE):
            continue                      # it IS the near end

        def crossed(p, knee=k):
            return sum(1 for a, b in geom
                       if _seg_dist(a, b, p) > u(LONG_WAY_MOVE)
                       and segs_cross(p, knee, a, b, 0.0))

        now, then = crossed(t), crossed(alt)
        if now < LONG_WAY_CROSS or now - then < LONG_WAY_SAVE:
            continue
        add("leader-across-own-view",
            f"the leader of {who(lab, t)} crosses its own view {now} "
            f"times on the way out, where the end of the same edge "
            f"{math.dist(alt, t) * unit_mm:.0f} mm away crosses it "
            f"{then} — point it at the nearer end of the feature (`at`)")

    # 5c. a leader through somebody else's LABEL (issue #36). The engine
    #     tests a rung against other leaders, dimension ink and the
    #     views' own ink, and never against the text already on the
    #     sheet: a diameter dim the parent view should not have carried
    #     at all ran its leader straight through the letter B naming the
    #     detail beside it, and nothing said so. A label is excluded
    #     when it is this leader's own — the one it carries after its
    #     knee, or any line of the stack hung there.
    for t, k, lab, _h in leaders:
        for tr, ink in texts:
            body = unescape(tr.content).strip()
            if not body or body == (lab or ""):
                continue
            if _rect_near(ink, k, u(1.0)):
                continue              # the stack standing at its own knee
            if seg_in_rect(t, k, ink, u(INK_TOL)):
                add("leader-across-text",
                    f"the leader of {who(lab, t)} runs through the text "
                    f"{body[:28]!r}, which names something else")
                break
            # 5d. ...and one that passes just CLEAR of it (issue #61).
            #     A letter and its own sight arrow are one mark — the eye
            #     reads the letter as labelling whatever threads the gap
            #     between them — so the clearance is measured to the two
            #     together.
            near = _with_arrow(ink, arrows,
                               max(u(2.0), ink[3] - ink[1]))
            # the DISTANCE, not an inflated box: a rect grown by the
            # clearance in x and in y reaches 1.41 times it at the
            # corners, so a leader passing a corner was reported as
            # "1.34 mm, closer than the 1.0 mm two marks need" — a
            # finding that contradicted itself. What the message says
            # is what is measured.
            gap = _seg_rect_gap(t, k, near) * unit_mm
            if gap <= LEADER_TEXT_CLEAR_MM:
                add("leader-near-text",
                    f"the leader of {who(lab, t)} passes "
                    f"{gap:.2f} mm from the text {body[:28]!r}, which "
                    f"names something else — closer than the "
                    f"{LEADER_TEXT_CLEAR_MM:.1f} mm two marks need to "
                    "read apart, so it reads as touching it")
                break

    # 6. a callout column too narrow for its own words
    for first, lines in narrow_columns(recs, texts, u(1.0)):
        add("callout-column-narrow",
            f"the callout {first[:20]!r} is coming out one word a line ("
            + " / ".join(lines[:4])
            + ") — the column beside the views is narrower than its own "
              "words, and its leader has to cross the view to reach it; "
              "this sheet wants a bigger paper")

    # 7. a datum box that reads as another callout's
    for box, letter, own in datum_boxes(recs, texts):
        if own is None:
            continue                      # not hung on a callout's leader
        # text READS ALONG A LINE, so the first question is which label
        # this box sits after: a box on the line below, just past that
        # line's words, reads as that line's however near its own callout
        # may be in plain distance (issue #29).
        h = box[3] - box[1]
        mates = [(box[0] - ink[2], unescape(r.content).strip(), ink)
                 for r, ink in texts
                 if len(unescape(r.content).strip()) > 1
                 and _line_share(box, ink) > h * 0.25
                 and ink[2] <= box[0] + u(0.05)
                 and box[0] - ink[2] <= 4.0 * h]
        if mates:
            gap, body, ink = min(mates)
            if not _same_rect(ink, own):
                add("datum-beside-wrong-callout",
                    f"datum {letter} sits on the same LINE as "
                    f"{body[:28]!r}, {gap * unit_mm:.1f} mm after its "
                    f"words, so the sheet reads \"{body[:28]} "
                    f"{letter}\" — its own callout is on another line")
            continue
        # sharing no label's line, it reads as whichever is nearest
        # (issue #27)
        mine = rect_gap(box, own)
        for r, ink in texts:
            body = unescape(r.content).strip()
            if len(body) <= 1 or _same_rect(ink, own):
                continue
            if rect_gap(box, ink) < mine - u(0.05):
                add("datum-beside-wrong-callout",
                    f"datum {letter} sits nearer {body[:28]!r} than the "
                    "callout it belongs to, so the sheet names that "
                    "feature as the datum")
                break

    # 7b. a datum triangle or a frame's arrow on no material (issue
    #     #102): a plane in pads, feet or lands has gaps along the view's
    #     edge, and a mark put in one stands in line with the faces but
    #     touches none of them. It is ON its feature when its point lies on
    #     the view's own ink, on a leader it is hung on (or in line with
    #     that leader's landing, ISO 1101 5.3) or on a dimension line (a
    #     width's median plane, issue #38).
    for kind, letter, apex in gdt_marks(recs):
        near = [_seg_dist(a, b, apex) for a, b in geom]
        near += [_seg_dist(a, b, apex) for a, b, _n in dims]
        for tip, knee, _lab, _arrow in leaders:
            near.append(_seg_dist(tip, knee, apex))
            if abs(apex[1] - knee[1]) <= u(GDT_ON_INK_MM) \
                    and apex[0] >= knee[0] - u(GDT_ON_INK_MM):
                near.append(0.0)
        d = min(near, default=None)
        if d is not None and d <= u(GDT_ON_INK_MM):
            continue
        how = (f"{d * unit_mm:.1f} mm from the nearest drawn edge"
               if d is not None else "where the sheet draws nothing")
        if kind == "datum":
            add("gdt-mark-off-feature",
                f"the triangle of datum {letter} ends {how}: it stands on "
                "no material, so it names no feature — ISO 5459 puts it on "
                "the feature's own outline or on an extension of it")
        else:
            add("gdt-mark-off-feature",
                f"the arrow of a feature control frame's leader ends {how}"
                ": it points at no material, so the frame controls no face")

    # 7c. a feature control frame standing off its own annotation with no
    #     leader to it (issue #103). The engine says which annotation each
    #     frame it hung belongs to (`frames`: frame, annotation, target);
    #     the sheet says whether a leader leaves the frame. A frame further
    #     off than it TOUCHES, with no leader, stands alone, and beside two
    #     widths it reads as the other one's.
    lines = [((r.nums[0], r.nums[1]), (r.nums[2], r.nums[3]))
             for r in recs if r.anno and r.kind == "LINE"]
    for rect, anchor, tgt in frames:
        gap = rect_gap(rect, anchor)
        if gap <= u(FRAME_TOUCH_MM):
            continue
        # a leader: a line from the frame's edge to somewhere outside it
        # (the frame's own cell rules lie inside it)
        eps = u(0.05)
        if any((_on_rect_edge(rect, p, eps) and _outside(rect, q, eps))
               for a, b in lines for p, q in ((a, b), (b, a))):
            continue
        add("frame-unattached",
            f"the feature control frame on {tgt} stands "
            f"{gap * unit_mm:.1f} mm from the annotation it belongs to, "
            "with no leader to it: it hangs on nothing, and the reader has "
            "to guess which feature it controls")

    # 8. text outside the drawing area — or on the template's own
    #    furniture inside it, which is not drawing area either (#28)
    for r, ink in ((r, text_ink(r)) for r in recs if r.kind in TEXT_KINDS):
        if ink is None or not r.anno:
            continue
        if not (ink[0] >= draw_area[0] - 1e-6 and ink[1] >= draw_area[1] - 1e-6
                and ink[2] <= draw_area[2] + 1e-6
                and ink[3] <= draw_area[3] + 1e-6):
            add("text-off-sheet",
                f"{unescape(r.content).strip()[:28]!r} is outside the "
                "drawing area")
        elif on_block(ink):
            add("text-off-sheet",
                f"{unescape(r.content).strip()[:28]!r} is over the "
                f"{on_block(ink)}")

    # 9. leaders running parallel and close (a warning: nothing is wrong,
    #    it only reads as one line with two arrows)
    for i, (t1, k1, l1, _h1) in enumerate(leaders):
        for t2, k2, l2, _h2 in leaders[i + 1:]:
            run = collinear_run(t1, k1, t2, k2, u(PARALLEL_GAP))
            if run > u(PARALLEL_MM):
                add("leaders-parallel",
                    f"the leaders of {who(l1, t1)} and {who(l2, t2)} run "
                    f"together for {run * unit_mm:.1f} mm closer than "
                    f"{PARALLEL_GAP} mm", severity="warn")

    # 9b. a TIE that lies along the outline it points at (issue #88). A
    #     zone's label far from its region is tied back to it by a plain
    #     line, which is no LEADER record and so was asked nothing: one
    #     ran up a keep-out's own left edge for most of its height. A
    #     zone's outline is the one thing on a sheet drawn in a LOADED
    #     linetype that is not an annotation's own ink, so both are told
    #     from the file.
    outlines = [seg for r in recs
                if not r.anno and r.kind in ("LINE", "POLYLINE", "CIRCLE")
                and loaded_linetype(r) for seg in segments(r)]
    for r in recs:
        if not outlines or not r.anno or r.kind != "LINE":
            continue
        for a, b in segments(r):
            run = max(collinear_run(a, b, c, d, u(ALONG_GAP))
                      for c, d in outlines)
            if run > u(ALONG_MM):
                add("tie-on-outline",
                    f"the line at {a[0] * unit_mm:.0f}, "
                    f"{a[1] * unit_mm:.0f} mm that ties a label to its "
                    f"zone lies along the zone's own outline for "
                    f"{run * unit_mm:.1f} mm, where it cannot be told "
                    "from it")

    # 10. a leader through ANOTHER leader's ARROWHEAD (issue #29). The
    #     meeting point is the other leader's own end, which is where
    #     check 1 deliberately does not look: a leader legitimately
    #     touches the outline it points at and the knees of its
    #     neighbours. Two arrowheads in one place say nothing at all.
    for i, (t1, k1, l1, h1) in enumerate(leaders):
        for j, (t2, _k2, l2, head) in enumerate(leaders):
            if i == j or not head or not seg_meets_poly(t1, k1, head):
                continue
            near = math.dist(t1, t2) * unit_mm
            if near <= ARROW_MM:
                # the two arrows LAND in the same place. Each points at a
                # feature of its own and the sheet cannot say which is
                # which, so it is reported once for the pair.
                if i < j:
                    add("leader-through-arrowhead",
                        f"the arrows of {who(l1, t1)} and {who(l2, t2)} "
                        f"land {near:.2f} mm apart, so the two read as one "
                        "arrow and the sheet does not say which feature "
                        "each one names — draw that region as a detail, or "
                        "point one of them somewhere clear")
                continue
            add("leader-through-arrowhead",
                f"the leader of {who(l1, t1)} runs through the arrowhead "
                f"of {who(l2, t2)}, where the two arrows meet and neither "
                "reads as an arrow any more")

    # 10b. an arrow that is not where its words say (issue #89)
    for name, point, areas in targets:
        if point is not None:
            if not any(math.dist(t, point) <= u(TARGET_MM)
                       for t, _k, _l, _h in leaders):
                add("arrow-off-target",
                    f"no arrow lands at {point[0] * unit_mm:.0f}, "
                    f"{point[1] * unit_mm:.0f} mm, where the manifest puts "
                    f"the one of {name!r}, so those words name something "
                    "else")
            continue
        for t, _k, lab, _h in leaders:
            if lab != name or not areas:
                continue
            if not any(_in_loop(lp, t) or min(
                    _seg_dist(a, b, t) for a, b in zip(lp, lp[1:] + lp[:1]))
                    <= u(TARGET_AREA_MM) for lp in areas):
                add("arrow-off-target",
                    f"the arrow of {name!r} lands at {t[0] * unit_mm:.0f}, "
                    f"{t[1] * unit_mm:.0f} mm, outside the area that part "
                    "is cut to in this view, so it reads as naming the "
                    "part it does touch")

    # 11. two annotations too close to read apart (issue #29): a
    #     diameter dim's label that fell into a callout column lands
    #     between two callouts and touches both. The threshold is the
    #     clearance the ENGINE keeps between its own annotation claims,
    #     so anything closer means some ink was understated — which is
    #     the whole bug. A text inside an annotation BOX belongs to that
    #     box (a frame's cells, a datum letter), and the frame's own ink
    #     over a label is check 3's business.
    crowded: set = set()
    for r in recs:
        if r.kind != "LEADER":
            continue
        label = unescape(r.content).strip()
        ink = text_ink(r)
        if not label or ink is None or not in_area(ink) \
                or is_furniture(ink):
            continue
        for tr, other in texts:
            if tr is r or _same_rect(other, ink):
                continue
            body = unescape(tr.content).strip()
            if not body or _in_a_box(other, boxed, u(INK_TOL)):
                continue
            # the engine's own clearance, or — bigger on any ordinary
            # sheet — the fraction of a text height at which a stranger
            # starts reading as a line of the column it fell into
            # (issue #33): the %%c75.50 of a diameter dim dropped between
            # two callouts sat at exactly the 0.8 mm the engine keeps,
            # and printed as the middle line of their note
            gap = rect_gap(ink, other)
            if gap >= max(u(CROWD_MM), CROWD_FRAC * _text_h(r)):
                continue
            # a line of this callout's OWN stack is never this close: the
            # stack's leading is 0.8 of the text height, 2.5 printed mm
            # (place_callouts' 1.8h pitch), so the gap tells them apart.
            # Two labels that are both LEADERS' meet twice here, and it
            # is one pair crowding one spot either way round
            pair = tuple(sorted((label[:24], body[:24])))
            if pair in crowded:
                continue
            crowded.add(pair)
            add("annotation-crowded",
                f"the label {label[:24]!r} and {body[:24]!r} are "
                f"{gap * unit_mm:.2f} mm apart — closer than the "
                f"{max(CROWD_MM, CROWD_FRAC * _text_h(r) * unit_mm):.2f} mm "
                "two annotations need to read apart, so they read as one "
                "block")

    # 11a. a label that reads as the LAST LINE of the note above it
    #     (issue #34): the outside diameter, flush under a two-line note
    #     and nearer to it than its own two lines are to each other, so
    #     the column says "... FLUSH / %%c75.5". Only a note of two lines
    #     or more has a leading for the reader to measure by.
    stacks = callout_stacks(recs, texts, u(1.0))
    for i, (name, h, lines) in enumerate(stacks):
        if len(lines) < 2:
            continue
        base_y, last = lines[-1]
        lead = STACK_LEADING * h
        for j, (other, _h2, theirs) in enumerate(stacks):
            if i == j or tuple(sorted((name[:24], other[:24]))) in crowded:
                continue
            # from the BASELINE, as a leading is: a comma's tail does not
            # bring the next line nearer
            if not reads_as_next_line((last[0], base_y, last[2], last[3]),
                                      theirs[0][1], h, lead):
                continue
            add("label-reads-as-next-line",
                f"the label {other[:24]!r} starts "
                f"{(base_y - theirs[0][1][3]) * unit_mm:.2f} mm under the "
                f"last line of the note {name[:24]!r}, whose own lines stand "
                f"{lead * unit_mm:.2f} mm apart, so it reads as one more "
                "line of that note")

    # 11b. two labels that READ AS ONE (issue #59). Crowding is measured
    #     in every direction at once above, which is right for a stranger
    #     that fell into a callout column — but along ONE LINE the eye
    #     does something else: it runs the two together into a sentence.
    #     A %%c40 naming the outside of a disc and the THRU of the bore
    #     beside it, one space apart on the same line, print as
    #     "%%c40 THRU": a bore 40 across, which is not a feature of the
    #     part. The gap that tells them apart is wider than the clearance
    #     two blocks of text need, because nothing is overlapping — it is
    #     a reading gap, and it scales with the letters.
    read_as_one: set = set()
    for r in recs:
        if r.kind != "LEADER":
            continue
        label = unescape(r.content).strip()
        ink = text_ink(r)
        if not label or ink is None or not in_area(ink) \
                or is_furniture(ink):
            continue
        h = _text_h(r)
        need = READ_GAP_FRAC * h
        for tr, other in texts:
            if tr is r or _same_rect(other, ink):
                continue
            body = unescape(tr.content).strip()
            if not body or _in_a_box(other, boxed, u(INK_TOL)):
                continue
            # the same LINE of print: the two inks overlap in height by a
            # quarter of a letter or more, which is what makes the eye
            # read along from one to the other
            if _line_share(ink, other) < 0.25 * max(h, _text_h(tr)):
                continue
            gap = (other[0] - ink[2]) if other[0] >= ink[2] \
                else (ink[0] - other[2])
            if gap < 0 or gap >= need:
                continue
            pair = tuple(sorted((label[:24], body[:24])))
            if pair in read_as_one:
                continue
            read_as_one.add(pair)
            first, second = (label, body) if other[0] >= ink[2] \
                else (body, label)
            add("labels-read-as-one",
                f"the labels {first[:24]!r} and {second[:24]!r} stand "
                f"{gap * unit_mm:.2f} mm apart on one line — under the "
                f"{need * unit_mm:.2f} mm two callouts need to read "
                f"apart, so the sheet prints "
                f"{first[:24] + ' ' + second[:24]!r} and the vendor "
                "reads one callout")

    # 11b. HIDDEN lines that print as a solid black patch (issue #106):
    #     a helix drawn as modelled behind other parts is turn upon turn
    #     of hidden edge, and printed as one black area over everything
    #     drawn in front of it — which both checks passed.
    hid = [seg for r in recs if r.kind in ("LINE", "POLYLINE", "ARC",
                                           "CIRCLE") and _hidden(r)
           for seg in segments(r)]
    for cx, cy, area in solid_patches(hid, unit_mm):
        add("hidden-lines-solid",
            f"the hidden lines round ({cx:.0f}, {cy:.0f}) print as a solid "
            f"black patch of about {area:.1f} mm2 — under a "
            f"{SOLID_INK_MM:.1f} mm disc there is nothing but ink, so it "
            "covers whatever is drawn in front of it; a modelled thread "
            "the projection could not draw as its blank is the usual "
            "cause")

    # 12. a section hatch that puts no line inside its own boundary
    #     (issue #55). The engine fits the pitch to the region as it
    #     draws it; this reads the finished sheet, which is the only
    #     place the answer is certain — a cut area with nothing in it
    #     prints as a bare outline and the vendor reads a hole, and on
    #     an assembly section the balloon's own dot then sits inside
    #     what looks like one.
    for r in recs:
        if r.kind != "HATCH" or r.hatch is None or not r.nums:
            continue
        if r.content.strip().upper() != "ANSI31":
            continue                      # SOLID fills every region it has
        pitch = ANSI31_DELTA * r.hatch[0]
        if mw.hatch_lines_in(r.nums[0], pitch, r.hatch[1]) >= 1:
            continue
        rect = rect_of([(q, q) for q in r.nums[0]])
        add("hatch-empty",
            f"the cut area at ({rect[0]:.0f}, {rect[1]:.0f}), "
            f"{(rect[2] - rect[0]) * unit_mm:.1f} x "
            f"{(rect[3] - rect[1]) * unit_mm:.1f} mm printed, carries no "
            f"hatch line — its own pattern falls "
            f"{pitch * unit_mm:.1f} mm apart, so it prints as a bare "
            "outline and reads as a hole")

    # 13. an ANNOTATION under the pictorial (issue #56). The stamped
    #     image is opaque, and `leader-hidden` asks about leaders only —
    #     so a cutting plane's letter and most of its arrowhead printed
    #     nowhere at all, and the section's own name was missing from
    #     the view it is cut from, with every check clean. The box is
    #     placed before the plane is drawn, which is the engine's half
    #     of this; here it is read off the finished sheet.
    for tr in recs:
        if tr.kind not in TEXT_KINDS:
            continue
        ink = text_ink(tr)
        body = unescape(tr.content).strip()
        # NOT `texts`: a label that fell inside the pictorial box is read
        # as the pipeline's own furniture there (it is inside a box the
        # pipeline drew), which is exactly the text this asks about
        if ink is None or not body or not in_area(ink) \
                or is_furniture(ink, with_boxes=False):
            continue
        for b in boxes:
            lost = (min(ink[2], b[2]) - max(ink[0], b[0]),
                    min(ink[3], b[3]) - max(ink[1], b[1]))
            if min(lost) <= 0.0:
                continue
            frac = (lost[0] * lost[1]) / max(1e-9, (ink[2] - ink[0])
                                             * (ink[3] - ink[1]))
            add("annotation-hidden",
                f"the label {body[:24]!r} is under the pictorial, which "
                f"is stamped over it: {frac * 100:.0f}% of it is not "
                "printed at all", waivable=False)
            break
    for a, b in arrows:
        for bx in boxes:
            if inside_run(a, b, bx) > u(HIDDEN_MM):
                add("annotation-hidden",
                    "the cutting plane's sight arrow at "
                    f"{a[0] * unit_mm:.0f}, {a[1] * unit_mm:.0f} mm runs "
                    "under the pictorial, which is stamped over it",
                    waivable=False)
                break

    # 14. a label standing inside somebody else's DETAIL circle (issue
    #     #62). The island is placed before the cutting plane is drawn
    #     too, so the plane's letter ended up inside the boundary circle
    #     of an enlargement at the other end of the sheet, where it
    #     reads as naming what the detail shows.
    for cx, cy, rad, dlabel in details:
        cap = detail_caption_text(dlabel)
        for ink, body in labels:
            body = str(body).strip()
            if not body or body == dlabel or body.startswith(cap):
                continue                  # the detail's own letter/caption
            mid = ((ink[0] + ink[2]) / 2.0, (ink[1] + ink[3]) / 2.0)
            if math.dist(mid, (cx, cy)) > rad:
                continue
            add("label-inside-detail",
                f"the label {body[:24]!r} stands inside the boundary of "
                f"detail {dlabel}, so it reads as part of the "
                "enlargement — and the detail draws nothing it names")
    return out


# a diagram's lines (issue #82), in PRINTED millimetres
WIRE_GAP_MM = 1.0          # closer than this, two lines print as one
WIRE_RUN_MM = 0.5          # ...for longer than this
WIRE_TEXT_MM = 0.3         # a line this close to a word's ink is ON it: half
                           # the width of a heavy line, so the word it is
                           # nearer than that really does stand in its ink
TEXT_OVER_MM = 0.15        # two words overlapping by more than this


def _check_wires(wires, units, texts, u, unit_mm, add):
    """The faults of a diagram sheet's lines (issue #82)."""
    import diagram                       # the engine's own geometry
    gap, run = u(WIRE_GAP_MM), u(WIRE_RUN_MM)

    def at(pt):
        return f"{pt[0] * unit_mm:.0f}, {pt[1] * unit_mm:.0f} mm"

    # one line drawn along another, where they are not one conductor
    for i, (n1, p1, e1) in enumerate(wires):
        for n2, p2, e2 in wires[i + 1:]:
            if set(e1) & set(e2):
                continue
            hit = None
            for a, b in zip(p1, p1[1:]):
                for c, d in zip(p2, p2[1:]):
                    if _along(a, b, c, d, gap, run):
                        hit = a if _near_leg(a, c, d) else b
                        break
                if hit:
                    break
            if hit:
                add("wire-on-wire",
                    f"the lines {n1} and {n2} are drawn along each other "
                    f"near {at(hit)}, so they print as one line — one "
                    "conductor, which joins what they carry, or one "
                    "motion where there are two")
    # a CORNER of one wire on another (issue #92): they share no length
    # and cross nowhere, and the sheet reads as one wire landing on the
    # other's terminal. Asked of lines that END on something — a group's
    # frame and a motion arrow name no ends and connect nothing.
    for i, (n1, p1, e1) in enumerate(wires):
        for n2, p2, e2 in wires[i + 1:]:
            if not e1 or not e2 or set(e1) & set(e2):
                continue
            hit = diagram.bends_on(p1, p2, gap) or diagram.bends_on(p2, p1,
                                                                    gap)
            if hit:
                add("wire-corner-on-wire",
                    f"the lines {n1} and {n2} meet at a corner near "
                    f"{at(hit[0])} and share no terminal there, so they "
                    "read as joined")
    # a line through a word, or close enough to stand in its ink: a
    # matrix's row names sat with their baselines on heavy wires and
    # nothing said so (issue #92)
    shrink = -u(WIRE_TEXT_MM)
    for name, pts, _e in wires:
        for r, ink in texts:
            core = (ink[0] + shrink, ink[1] + shrink, ink[2] - shrink,
                    ink[3] - shrink)
            if core[0] >= core[2] or core[1] >= core[3]:
                continue
            if diagram.segs_hit_rect(list(zip(pts, pts[1:])), core):
                add("wire-through-text",
                    f"the line {name} runs through the text "
                    f"{unescape(r.content).strip()[:24]!r}, or along the "
                    "edge of it, which strikes it out")
    # a line across a unit it does not end on
    for name, pts, ends in wires:
        for uid, rect, kind in units:
            if uid in ends:
                continue                 # it ends on the unit itself
            if kind == "symbol" and any(str(e).startswith(uid + ".")
                                        for e in ends):
                continue                 # ...or on one of its points
            if any(diagram._seg_hits_rect(a, b, rect)
                   for a, b in zip(pts, pts[1:])):
                add("wire-across-unit",
                    f"the line {name} runs across {uid!r}, where it reads "
                    "as a connection to it")
    # one label over another
    over = u(TEXT_OVER_MM)
    for i, (r1, a) in enumerate(texts):
        for r2, b in texts[i + 1:]:
            w = min(a[2], b[2]) - max(a[0], b[0])
            h = min(a[3], b[3]) - max(a[1], b[1])
            if w > over and h > over:
                add("text-on-text",
                    f"the text {unescape(r1.content).strip()[:24]!r} is "
                    f"printed over {unescape(r2.content).strip()[:24]!r}")


def _along(a, b, c, d, gap, run, tol=1e-9) -> bool:
    """Two legs, both level or both upright, less than `gap` apart and
    side by side for more than `run`."""
    if abs(a[1] - b[1]) < tol and abs(c[1] - d[1]) < tol:
        off = abs(a[1] - c[1])
        lo, hi = max(min(a[0], b[0]), min(c[0], d[0])), \
            min(max(a[0], b[0]), max(c[0], d[0]))
    elif abs(a[0] - b[0]) < tol and abs(c[0] - d[0]) < tol:
        off = abs(a[0] - c[0])
        lo, hi = max(min(a[1], b[1]), min(c[1], d[1])), \
            min(max(a[1], b[1]), max(c[1], d[1]))
    else:
        return False
    return off < gap and hi - lo > run


def _near_leg(p, c, d) -> bool:
    return min(c[0], d[0]) - 1e-6 <= p[0] <= max(c[0], d[0]) + 1e-6 \
        or min(c[1], d[1]) - 1e-6 <= p[1] <= max(c[1], d[1]) + 1e-6


def detail_caption_text(label: str) -> str:
    """What a detail's own caption starts with, so it is not read as a
    stranger inside its own circle."""
    return f"DETAIL {label}"


def _text_h(r: Rec) -> float:
    """A text record's own glyph height (MTEXT, TEXT and LEADER each
    carry it in a field of their own)."""
    idx = {"MTEXT": 3, "TEXT": 2, "LEADER": 4}.get(r.kind)
    return r.nums[idx] if idx is not None and len(r.nums) > idx else 0.0


def _in_a_box(ink, boxed, tol) -> bool:
    """Does this text sit inside an annotation BOX — a frame's cell, a
    datum letter? Such a text belongs to the box, which is drawn with it;
    a box over somebody else's label is check 3's business."""
    return any(bx is not None and bx[0] - tol <= ink[0]
               and ink[2] <= bx[2] + tol and bx[1] - tol <= ink[1]
               and ink[3] <= bx[3] + tol for bx in boxed)


def _same_rect(a, b) -> bool:
    return a is b or (a is not None and b is not None
                      and all(abs(a[i] - b[i]) < 1e-9 for i in range(4)))


def _seg_rect_gap(a, b, rect) -> float:
    """How far the segment ab stays clear of the rect (0 when it enters
    it)."""
    if seg_in_rect(a, b, rect, 0.0):
        return 0.0
    corners = [(rect[0], rect[1]), (rect[2], rect[1]),
               (rect[2], rect[3]), (rect[0], rect[3])]
    d = min(_seg_dist(a, b, c) for c in corners)
    for i in range(4):
        c0, c1 = corners[i], corners[(i + 1) % 4]
        d = min(d, _seg_dist(c0, c1, a), _seg_dist(c0, c1, b))
    return d


def _with_arrow(ink, arrows, near):
    """A cutting plane's letter and its own sight arrow read as ONE mark,
    so they are measured as one: the letter's ink grown to take in the
    arrowhead standing beside it (issue #61). Any other label is itself.

    `near` is how far the two may stand apart and still read as one
    mark — the letter's own height, which is about what cutting_plane
    leaves between the arrowhead and the letter beside it."""
    for tip, _far in arrows:
        if (ink[0] - near <= tip[0] <= ink[2] + near
                and ink[1] - near <= tip[1] <= ink[3] + near):
            return (min(ink[0], tip[0]), min(ink[1], tip[1]),
                    max(ink[2], tip[0]), max(ink[3], tip[1]))
    return ink


def _line_share(a, b) -> float:
    """How much of two rects' HEIGHT overlaps: how much they share a line
    of text."""
    return max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def dim_ink(recs, ext_offset=0.72, ext_extension=1.5, lfacs=None,
            posts=None):
    """The dimension lines and extension lines a sheet's DIM records will
    draw, as MusaCAD draws them (core/dimension.cpp): the feet are the
    def points projected onto the dim line, and the extension lines run
    from just off each def point to just past its foot.

    Returns (dimension lines, extension lines), each segment as
    (a, b, name) — the name being the dimension it belongs to, so a
    finding can say WHICH one a leader crosses and a waiver can name that
    one crossing (issue #29). A linear dim is named by what it measures:
    the distance between its def points times its style's DIMLFAC, which
    is the number the reader sees (`lfacs` maps style index -> DIMLFAC,
    from dim_styles)."""
    dims, exts = [], []
    for r in recs:
        if r.kind != "DIM" or len(r.nums) < 7:
            continue
        dtype = int(r.nums[0])
        a = (r.nums[1], r.nums[2])
        b = (r.nums[3], r.nums[4])
        lp = (r.nums[5], r.nums[6])
        style = int(r.nums[7]) if len(r.nums) > 7 else 0
        lfac = (lfacs or {}).get(style, 1.0)
        name = _dim_name(dtype, a, b, lfac, (posts or {}).get(style, ""))
        if dtype in (2, 3):
            # radius / diameter: the dim line is the leader MusaCAD draws
            # from the centre, and it has no extension lines
            dims.append((a, b, name))
            continue
        if dtype != 0:
            dims.append((a, b, name))
            continue
        d = (1.0, 0.0) if abs(a[1] - b[1]) <= abs(a[0] - b[0]) else (0.0, 1.0)

        def foot(p):
            t = (p[0] - lp[0]) * d[0] + (p[1] - lp[1]) * d[1]
            return (lp[0] + d[0] * t, lp[1] + d[1] * t)

        fa, fb = foot(a), foot(b)
        dims.append((fa, fb, name))
        for p, f in ((a, fa), (b, fb)):
            vx, vy = f[0] - p[0], f[1] - p[1]
            ln = math.hypot(vx, vy)
            if ln < 1e-9:
                continue
            nx, ny = vx / ln, vy / ln
            exts.append(((p[0] + nx * ext_offset, p[1] + ny * ext_offset),
                         (f[0] + nx * ext_extension,
                          f[1] + ny * ext_extension), name))
    return dims, exts


def _dim_name(dtype: int, a, b, lfac: float, post: str = "") -> str:
    """What to call a dimension in a finding. A linear one is named by
    what it measures — the distance between its own def points, which is
    the one thing a DIM cannot misstate — and an angular or round one by
    its kind, since its value is not a length. `post` is its style's
    DIMPOST, so a REFERENCE dimension is named as the reader sees it,
    in brackets (issue #37)."""
    if dtype == 3:
        return "a diameter dimension"
    if dtype == 2:
        return "a radius dimension"
    if dtype == 4:
        return "an angular dimension"
    if dtype == 0 and abs(a[1] - b[1]) <= abs(a[0] - b[0]):
        val = abs(b[0] - a[0]) * lfac
    elif dtype == 0:
        val = abs(b[1] - a[1]) * lfac
    else:
        val = math.dist(a, b) * lfac
    shown = str(round(val)) if abs(val - round(val)) < 0.005 else f"{val:.2f}"
    if "<>" in post:
        pre, _, suf = post.partition("<>")
        text = f"{pre}{shown}{suf}"
        # BRACKETS mean a reference value and nothing else does: a post
        # may equally carry a tolerance (issue #41) or say what the
        # dimension measures (issue #64, "%%c<> PCD"), and calling either
        # of those a reference dimension says the vendor need not hold it
        if pre.endswith("(") and suf.startswith(")"):
            return f"the reference dimension {text}"
        return f"the {text} dimension"
    return f"the {shown} mm dimension"


def cut_arrows(recs):
    """The cutting plane's sight arrows: a filled triangle in the
    DRAWING's own ink (the datum triangles and the dimension arrowheads
    are annotation ink), with the thick shaft that carries it."""
    heads, out = [], []
    for r in recs:
        if r.anno or r.kind != "HATCH" or len(r.nums) != 1 \
                or len(r.nums[0]) != 3 or "SOLID" not in r.content.upper():
            continue
        tri = r.nums[0]
        tip = tri[0]
        base = ((tri[1][0] + tri[2][0]) / 2.0, (tri[1][1] + tri[2][1]) / 2.0)
        # AN ARROW IS SYMMETRIC ABOUT ITS SHAFT (issue #89). A thin
        # cut area is filled solid too, and one a detail's circle clips to
        # three corners was read as a sight arrow: the balloon pointing at
        # it was reported for crossing the cutting plane's
        ln = math.dist(tip, base)
        if ln <= 0.0 or abs(math.dist(tip, tri[1])
                            - math.dist(tip, tri[2])) > 0.05 * ln:
            continue
        heads.append((tip, base))
    shafts = [seg for r in recs if r.kind == "LINE" and not r.anno
              for seg in segments(r)]
    for tip, base in heads:
        far = base
        for a, b in shafts:
            for p, q in ((a, b), (b, a)):
                if math.dist(p, base) < math.dist(tip, base) * 1.2 \
                        and math.dist(q, base) > math.dist(far, base):
                    far = q
        out.append((tip, far))
    return out


def cut_line_ends(recs, overshoot):
    """The parts of a cutting plane's line that lie OUTSIDE the view it
    cuts: from the foot of each sight arrow back to the outline (issue
    #34). Inside the view the line is a chain line across the part, which
    a leader may cross as it may a centre line.

    The line is the chain line with a THICK shaft standing square on its
    end; a centre line, a hole's cross and a half section's split have
    none. `overshoot` is how far past the view it runs, in sheet units."""
    chain, thick = [], []
    for r in recs:
        if r.kind != "LINE":
            continue
        if r.props == P_CUTLINE:
            chain += segments(r)
        elif r.props == P_THICK:
            thick += segments(r)
    out = []
    for a, b in chain:
        ln = math.dist(a, b)
        if ln <= 0.0:
            continue
        ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
        for end, sx, sy in ((a, ux, uy), (b, -ux, -uy)):
            if not any(min(math.dist(p, end), math.dist(q, end)) < 1e-6
                       and abs((q[0] - p[0]) * ux + (q[1] - p[1]) * uy)
                       < 1e-6 for p, q in thick):
                continue
            run = min(overshoot, ln)
            out.append((end, (end[0] + sx * run, end[1] + sy * run)))
    return out


def callout_stacks(recs, texts, tol):
    """Every callout on the sheet as the LINES the reader sees: [(name,
    text height, [ink, ...])], top line first (issue #34).

    A callout is a LEADER whose first line has its baseline on the knee —
    the leader's own label, or a text beside the knee where the engine
    draws the line itself — with the rest of the stack a fixed pitch
    apart below it. Only a line ON that pitch is the callout's: a
    stranger's label that fell in under it is not."""
    heads = []
    for r in recs:
        if r.kind == "LEADER":
            heads.append((r, tuple(r.nums[2:4]), unescape(r.content).strip(),
                          text_ink(r)))

    def beside(ink, knee, h):
        """Do these words start (or, left of a view, end) at this knee?
        A line may open with a symbol cell, 1.65 h of it."""
        reach = 4.0 * tol + 1.7 * h
        return 0.0 < ink[0] - knee[0] < reach or 0.0 < knee[0] - ink[2] < reach

    def base(t, ink):
        return ink[1] + mw.glyph_descent(unescape(t.content), _text_h(t))

    words = [(t, ink) for t, ink in texts if t.kind == "MTEXT" and t.anno]
    firsts = {}                     # the lines that OPEN somebody's stack
    for i, (_r, knee, body, _ink) in enumerate(heads):
        if body:
            continue
        for k, (t, ink) in enumerate(words):
            h = _text_h(t)
            if abs(base(t, ink) - knee[1]) < 0.15 * h \
                    and beside(ink, knee, h):
                firsts[k] = i
                break
    out = []
    for i, (r, knee, body, ink) in enumerate(heads):
        if body and ink is not None:
            h, lines, name = _text_h(r), [(knee[1], ink)], body
        else:
            own = [k for k, j in firsts.items() if j == i]
            if not own:
                continue            # a balloon: a leader with no words
            t, ink = words[own[0]]
            h, lines = _text_h(t), [(knee[1], ink)]
            name = unescape(t.content).strip()
        while True:
            want = knee[1] - len(lines) * STACK_PITCH * h
            nxt = next((q for k, (t, q) in enumerate(words)
                        if k not in firsts and abs(_text_h(t) - h) < 1e-6
                        and abs(base(t, q) - want) < 0.15 * h
                        and beside(q, knee, h)), None)
            if nxt is None:
                break
            lines.append((want, nxt))
        out.append((name, h, lines))
    return out


def reads_as_next_line(upper, lower, h, lead) -> bool:
    """Does the label `lower` read as one more line of the note whose last
    line is `upper` (issue #34)? It does when it starts flush with it —
    or ends flush with it, left of a view — and the white between the two
    is less than `lead`. A label stepped a knee further out is not in
    that note's column, however close it stands."""
    gap = upper[1] - lower[3]
    if not -0.5 * h < gap < lead - 1e-6:
        return False
    return abs(upper[0] - lower[0]) < h or abs(upper[2] - lower[2]) < 0.1 * h


def narrow_columns(recs, texts, tol):
    """Callout stacks that came out one word a line (issue #25).

    A column narrower than the note's own longest word wraps it to a word
    a line, and the leaders then reach across the view to get to it. The
    sheet shows it plainly: a leader's own note, stacked under its knee,
    three or more lines of one word each.

    A column of MTEXTs is only read as a callout when it hangs off a
    LEADER's knee — a table's cells line up the same way and are nobody's
    note."""
    out = []
    for r in recs:
        if r.kind != "LEADER":
            continue
        knee = (r.nums[2], r.nums[3])
        first = unescape(r.content).strip()
        lines = [(knee[1], first)] if first else []
        for t, ink in texts:
            if t.kind != "MTEXT":
                continue
            body = unescape(t.content).strip()
            if not body or not (0.0 < ink[0] - knee[0] < 4.0 * tol):
                continue
            if knee[1] - 12.0 * tol < ink[1] <= knee[1] + tol:
                lines.append((ink[1], body))
        if len(lines) < 3:
            continue
        lines.sort(reverse=True)
        run = 0
        for _y, body in lines:
            run = run + 1 if len(body.split()) == 1 else 0
            if run >= 3:
                out.append((first, [b for _y2, b in lines]))
                break
    return out


def _sample(a, b, step):
    """Points along a segment, no further apart than `step`."""
    n = max(1, int(math.dist(a, b) / step) + 1)
    return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n)
            for i in range(n + 1)]


def view_clusters(geom, gap, min_side):
    """The sheet's drawn geometry grouped into VIEWS.

    A sheet does not say which ink belongs to which view, and it does not
    have to: the views are drawn apart (MIN_VIEW_GAP is 16 mm), so ink
    that is connected within `gap` is one view. Clusters too small or too
    thin to be a view — the frame's own rules, a stray centre mark — are
    left out. Returns [(bbox, segments)], biggest first."""
    cells: dict = {}
    for i, (a, b) in enumerate(geom):
        for p in _sample(a, b, gap / 2.0):
            cells.setdefault((int(p[0] // gap), int(p[1] // gap)),
                             []).append(i)
    parent = list(range(len(geom)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        a, b = find(i), find(j)
        if a != b:
            parent[a] = b

    for (cx, cy), members in cells.items():
        for i in members[1:]:
            union(members[0], i)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                near = cells.get((cx + dx, cy + dy))
                if near:
                    union(members[0], near[0])
    groups: dict = {}
    for i in range(len(geom)):
        groups.setdefault(find(i), []).append(i)
    out = []
    for idx in groups.values():
        xs = [c for i in idx for c in (geom[i][0][0], geom[i][1][0])]
        ys = [c for i in idx for c in (geom[i][0][1], geom[i][1][1])]
        bb = (min(xs), min(ys), max(xs), max(ys))
        if len(idx) < 4 or bb[2] - bb[0] < min_side \
                or bb[3] - bb[1] < min_side:
            continue
        out.append((bb, [geom[i] for i in idx]))
    return sorted(out, key=lambda v: -len(v[1]))


def _own_view(views, tip, pad):
    """Which view a leader points into: the one whose box holds its arrow
    (the smallest, where a detail sits inside another), else the nearest
    — an arrow may land just off the ink it names."""
    inside = [i for i, (bb, _s) in enumerate(views)
              if bb[0] - pad <= tip[0] <= bb[2] + pad
              and bb[1] - pad <= tip[1] <= bb[3] + pad]
    if inside:
        return min(inside, key=lambda i: ((views[i][0][2] - views[i][0][0])
                                          * (views[i][0][3]
                                             - views[i][0][1])))
    if not views:
        return None
    return min(range(len(views)),
               key=lambda i: min(_seg_dist(a, b, tip)
                                 for a, b in views[i][1]))


def _near_pt(a, b, p):
    """The point of segment a-b nearest p."""
    vx, vy = b[0] - a[0], b[1] - a[1]
    L2 = vx * vx + vy * vy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * vx
                                               + (p[1] - a[1]) * vy) / L2))
    return (a[0] + t * vx, a[1] + t * vy)


def _seg_dist(a, b, p):
    vx, vy = b[0] - a[0], b[1] - a[1]
    L2 = vx * vx + vy * vy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * vx
                                               + (p[1] - a[1]) * vy) / L2))
    return math.dist(p, (a[0] + t * vx, a[1] + t * vy))


def datum_boxes(recs, texts):
    """Every datum box on the sheet, with the triangle it hangs off and
    the leader that triangle sits on (issue #27).

    A datum box is a square drawn in annotation ink with one letter in
    it; the triangle at the end of its stem is what says WHICH feature
    is the datum, and the leader that triangle sits on is that feature's
    own callout. Returns [(box rect, letter, own label ink or None)]."""
    out = []
    squares = []
    for r in recs:
        if not r.anno or r.kind != "POLYLINE" or int(r.nums[1]) != 4:
            continue
        pts = [(r.nums[2 + 2 * i], r.nums[3 + 2 * i]) for i in range(4)]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        if w < 1e-9 or abs(w - h) > 1e-6:
            continue
        squares.append((min(xs), min(ys), max(xs), max(ys)))
    if not squares:
        return out
    tris = [r.nums[0] for r in recs
            if r.kind == "HATCH" and r.anno and len(r.nums) == 1
            and len(r.nums[0]) == 3 and "SOLID" in r.content.upper()]
    leaders = [(tuple(r.nums[:2]), tuple(r.nums[2:4]),
                unescape(r.content).strip(), text_ink(r))
               for r in recs if r.kind == "LEADER"]
    for box in squares:
        letter = None
        for r, ink in texts:
            body = unescape(r.content).strip()
            if len(body) == 1 and body.isalpha() \
                    and box[0] <= (ink[0] + ink[2]) / 2 <= box[2] \
                    and box[1] <= (ink[1] + ink[3]) / 2 <= box[3]:
                letter = body
        if letter is None:
            continue                      # a frame cell, not a datum box
        tri = min((t for t in tris),
                  key=lambda t: min(_dist(box, q) for q in t),
                  default=None)
        own = None
        if tri is not None:
            # the triangle POINTS at the feature, so its tip is the
            # vertex farthest from the box its stem comes from
            tip = max(tri, key=lambda q: _dist(box, q))
            for a, b, body, ink in leaders:
                if not body or ink is None:
                    continue
                # on the leader itself (set back along it, issue #17), or
                # in line with its landing past the text (ISO 1101 5.3)
                in_line = abs(tip[1] - b[1]) < 1e-6 and tip[0] >= b[0] - 1e-6
                if in_line or _seg_dist(a, b, tip) < 0.5:
                    own = ink
                    break
        out.append((box, letter, own))
    return out


GDT_ON_INK_MM = 0.3   # a GD&T mark's point this near ink is ON it
FRAME_TOUCH_MM = 3.0  # a frame this near its annotation hangs on it (#103)


def _outside(rect, p, tol) -> bool:
    return (p[0] < rect[0] - tol or p[0] > rect[2] + tol
            or p[1] < rect[1] - tol or p[1] > rect[3] + tol)


def gdt_marks(recs):
    """The point of every datum triangle and every feature control frame's
    arrow (issue #102): [(kind, letter, point)], kind "datum" or "frame".

    Both are a filled triangle in annotation ink at the end of a LINE
    whose other end is on an annotation box — the datum's square, the
    frame's cell — and the triangle's vertex on that line's end is the
    point that touches the feature."""
    boxes = []
    for r in recs:
        if not r.anno or r.kind != "POLYLINE" or int(r.nums[1]) != 4:
            continue
        pts = [(r.nums[2 + 2 * i], r.nums[3 + 2 * i]) for i in range(4)]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
    if not boxes:
        return []
    texts = [(r, ink) for r in recs if r.kind in TEXT_KINDS
             for ink in [text_ink(r)] if ink is not None]
    letters = {b: l for b, l, _o in datum_boxes(recs, texts)}
    tris = [r.nums[0] for r in recs
            if r.kind == "HATCH" and r.anno and len(r.nums) == 1
            and len(r.nums[0]) == 3 and "SOLID" in r.content.upper()]
    lines = [((r.nums[0], r.nums[1]), (r.nums[2], r.nums[3]))
             for r in recs if r.anno and r.kind == "LINE"]
    out = []
    for tri in tris:
        size = max(math.dist(p, q) for p in tri for q in tri)
        eps = 0.02 * size
        for a, b in lines:
            for end, other in ((a, b), (b, a)):
                v = next((q for q in tri if math.dist(q, end) <= eps), None)
                if v is None:
                    continue
                box = next((bx for bx in boxes
                            if _on_rect_edge(bx, other, eps)), None)
                if box is None:
                    continue
                out.append(("datum" if box in letters else "frame",
                            letters.get(box), tuple(v)))
                break
            else:
                continue
            break
    return out


def _on_rect_edge(rect, p, tol) -> bool:
    inside = (rect[0] - tol <= p[0] <= rect[2] + tol
              and rect[1] - tol <= p[1] <= rect[3] + tol)
    return inside and min(abs(p[0] - rect[0]), abs(p[0] - rect[2]),
                          abs(p[1] - rect[1]), abs(p[1] - rect[3])) <= tol


def _dist(rect, p):
    dx = max(rect[0] - p[0], 0.0, p[0] - rect[2])
    dy = max(rect[1] - p[1], 0.0, p[1] - rect[3])
    return math.hypot(dx, dy)


def rect_gap(a, b) -> float:
    dx = max(b[0] - a[2], 0.0, a[0] - b[2])
    dy = max(b[1] - a[3], 0.0, a[1] - b[3])
    return math.hypot(dx, dy)


def _name(r: Rec, filled: bool) -> str:
    if filled:
        return "a filled symbol (an arrowhead or a datum triangle)"
    if r.kind == "CIRCLE":
        return "a circle (a balloon or a detail boundary)"
    if r.kind == "POLYLINE":
        return "a boxed symbol (a frame or a datum box)"
    return "an arc"


def _poly_rect_overlap(poly, rect, tol) -> bool:
    """Does a filled polygon cover part of a text's ink?"""
    r = (rect[0] + tol, rect[1] + tol, rect[2] - tol, rect[3] - tol)
    if r[0] >= r[2] or r[1] >= r[3]:
        return False
    for p in poly:                       # a corner of the fill inside
        if r[0] <= p[0] <= r[2] and r[1] <= p[1] <= r[3]:
            return True
    corners = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
    for c in corners:                    # ... or the text inside the fill
        if _point_in_poly(poly, c):
            return True
    edges = list(zip(poly, poly[1:])) + [(poly[-1], poly[0])]
    return any(segs_cross(a, b, corners[i], corners[(i + 1) % 4], 0.0)
               for a, b in edges for i in range(4))


def _point_in_poly(poly, p) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        if (y0 > p[1]) != (y1 > p[1]):
            xx = x0 + (p[1] - y0) * (x1 - x0) / ((y1 - y0) or 1e-12)
            if p[0] < xx:
                inside = not inside
    return inside


def faults(findings) -> list[dict]:
    return [f for f in findings if f.get("severity") != "warn"]


def unwaivable(findings) -> list[dict]:
    """The findings no manifest entry may waive (issue #30): a leader
    hidden under the pictorial is not printed, and a waiver cannot make
    the vendor see it."""
    return [f for f in findings if f.get("waivable") is False]


def warnings(findings) -> list[dict]:
    return [f for f in findings if f.get("severity") == "warn"]


def report(findings) -> list[str]:
    return [f"{f['kind'].upper()}: {f['what']}" for f in findings]
