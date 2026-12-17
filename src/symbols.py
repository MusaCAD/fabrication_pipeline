# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Graphical symbols for diagram sheets (issue #73).

Electrical and interconnection diagrams are drawn with the standard
graphical symbols, so that any reader reads them the same way. This
module holds them as GEOMETRY — primitives in the symbol's own
coordinates, on the module of IEC 617-1 clause 1.8 — with the symbol
number recorded against each one and its connection points named, so a
wire can end on a terminal rather than near it.

WHICH STANDARD, AND WHAT THE NUMBER MEANS
-----------------------------------------
Each symbol is cited by its number in IS 12032, the Indian adoption of
IEC 617 (IS 12032 Part n is "identical with IEC Pub 617-n (1983)", Part
1 with IEC 617-1 (1985)), and the symbol number is the same in both:
IS 12032 Part 3 symbol 03-02-02 is IEC 617-3 symbol 03-02-02. IEC 60617
has since been reissued as a database with its own S000xx identifiers,
which these editions do not print; the shapes here are the ones those
editions draw.

Clause 1.8 of Part 1 fixes what little the standard fixes about size:
the module M = 2.5 mm (not mandatory), connecting lines coincide with
the grid and end at its intersections, rectangle sides and circle
diameters are multiples of 2 M, smaller symbols use 1.5 M, 1 M or
0.5 M, and connecting lines are at least 2 M apart. Everything here is
built on M for that reason. Where a ratio or an angle is not fixed by
the standard it is marked (interp.) in the symbol's own comment: it was
measured from the standard's own figure and is a drawing choice, not a
requirement.

THE MATRIX IS NOT A STANDARD SYMBOL
-----------------------------------
There is no "crosspoint" or "switching matrix" symbol in IEC 617 / IS
12032. What the standard has is the CROSSBAR SELECTOR: 09-04-11, the
general symbol (a horizontal line with a terminal circle at its left
end crossing a vertical line that ends in a terminal circle below), and
09-04-12, one connecting unit of one — ten numbered horizontal lines,
each with its own terminal circle, crossing a single vertical. `matrix`
draws that arrangement for N rows and M columns. The N x M grid of
crossings is the designer's own, not something the standard states, and
Part 9 is withdrawn per the BIS portal (it remains the nearest standard
symbol for a switching matrix, which is why it is the one used).

Primitives are the same dicts the projector returns — seg, poly, circle,
arc — plus `fill` (a solid-filled polygon: a connection dot, the heavy
bar of a plug), so they go through draw.py's own emit, segment reader
and collision tests unchanged.
"""

from __future__ import annotations

import math

# IEC 617-1 (1985) clause 1.8: the modulus of the symbol grid. Not
# mandatory, but every proportion here is stated in it.
M_MM = 2.5

# the short lead a symbol is drawn with, in modules: clause 1.8 ends a
# connecting line on a grid intersection, so a lead is a whole module
LEAD = 1.0


# ------------------------------------------------------------ primitives

def seg(a, b):
    return {"t": "seg", "a": [float(a[0]), float(a[1])],
            "b": [float(b[0]), float(b[1])]}


def poly(pts, closed=False):
    pts = [[float(x), float(y)] for x, y in pts]
    if closed and pts[0] != pts[-1]:
        pts = pts + [list(pts[0])]
    return {"t": "poly", "pts": pts}


def circle(c, r):
    return {"t": "circle", "c": [float(c[0]), float(c[1])], "r": float(r)}


def arc(c, r, a0, a1):
    return {"t": "arc", "c": [float(c[0]), float(c[1])], "r": float(r),
            "a0": float(a0), "a1": float(a1)}


def fill(pts):
    """A solid-filled polygon — the only thing the standard draws filled
    is small (a connection dot, a plug's heavy bar), so it is a shape in
    its own right rather than a line weight."""
    return {"t": "fill", "pts": [[float(x), float(y)] for x, y in pts]}


def disc(c, r, n=12):
    """A filled dot, as a polygon: 03-02-01's "small filled dot"."""
    return fill([(c[0] + r * math.cos(2 * math.pi * i / n),
                  c[1] + r * math.sin(2 * math.pi * i / n))
                 for i in range(n)])


def bar(c, w, h):
    """A solid rectangle centred on c — the heavy bar of a plug."""
    return fill([(c[0] - w / 2.0, c[1] - h / 2.0),
                 (c[0] + w / 2.0, c[1] - h / 2.0),
                 (c[0] + w / 2.0, c[1] + h / 2.0),
                 (c[0] - w / 2.0, c[1] + h / 2.0)])


def dashes(a, b, dash, gap):
    """A dashed run drawn as what it is — short segments. A symbol is
    geometry, and a dash the standard draws is part of the shape."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy)
    if ln <= 0:
        return []
    ux, uy = dx / ln, dy / ln
    out, at = [], 0.0
    while at < ln - 1e-9:
        end = min(at + dash, ln)
        out.append(seg((a[0] + ux * at, a[1] + uy * at),
                       (a[0] + ux * end, a[1] + uy * end)))
        at = end + gap
    return out


# ------------------------------------------------------------- the shapes
# Every builder works in MODULES, centred on the symbol's own origin, and
# returns (prims, ports, texts). A port is a point a wire may end on; a
# text is (x, y, string, height_in_modules, attach) for the few symbols
# whose own figure carries a character. build() and matrix() hand them
# on with a sixth field, the text's own rotation in radians (issue #82).

def _terminal():
    """03-02-02 Terminal: a small open circle; conductors attach to it.
    Radius 0.5 M (clause 1.8's smallest circle)."""
    r = 0.5
    return ([circle((0.0, 0.0), r)],
            {"a": (-r, 0.0), "b": (r, 0.0)}, [])


def _junction(dot=True):
    """03-02-04 / 03-02-05 Junction of conductors: a T, form 2 with the
    filled dot at the meeting point, form 1 without it."""
    prims = [seg((-LEAD, 0.0), (LEAD, 0.0)), seg((0.0, 0.0), (0.0, -LEAD))]
    if dot:
        prims.append(disc((0.0, 0.0), 0.2))
    return (prims, {"a": (-LEAD, 0.0), "b": (LEAD, 0.0),
                    "c": (0.0, -LEAD)}, [])


def _socket():
    """03-03-01 Socket (female), preferred form: a lead ending in an open
    arc, the opening facing the plug side (here, to the right)."""
    r = 0.5
    return ([seg((-LEAD - r, 0.0), (-r, 0.0)),
             arc((0.0, 0.0), r, math.pi / 2.0, 3 * math.pi / 2.0)],
            {"a": (-LEAD - r, 0.0)}, [])


def _plug():
    """03-03-03 Plug (male), preferred form: a short heavy filled bar on
    the end of a thin lead. The bar is 1 M tall (interp.)."""
    return ([seg((LEAD, 0.0), (0.18, 0.0)), bar((0.0, 0.0), 0.36, 1.0)],
            {"a": (LEAD, 0.0)}, [])


def _plug_socket():
    """03-03-05 Plug and socket, preferred form: the socket's arc with
    the plug's heavy bar inside it, a thin lead leaving each side."""
    r = 0.5
    return ([seg((-LEAD - r, 0.0), (-r, 0.0)),
             arc((0.0, 0.0), r, math.pi / 2.0, 3 * math.pi / 2.0),
             bar((-0.12, 0.0), 0.3, 1.0),
             seg((0.18, 0.0), (LEAD + r, 0.0))],
            {"a": (-LEAD - r, 0.0), "b": (LEAD + r, 0.0)}, [])


# how far over its own line a matrix ROW's name stands, in modules: the
# baseline 1.25 mm over the conductor's centre, which clears half the
# heaviest common signal line (0.6 mm) and the clearance any word keeps
# from a wire (diagram.WIRE_TEXT_CLEAR_MM)
ROW_NAME_LIFT = 0.5


def _multipole(ways=6):
    """03-03-08 Multipole plug and socket, single-line representation:
    the plug-and-socket symbol on one line, with an oblique stroke across
    the lead and the number of poles above it."""
    prims, ports, _t = _plug_socket()
    prims += [seg((-LEAD - 0.6, -0.5), (-LEAD + 0.1, 0.5))]
    # the count stands above the oblique stroke, clear of the arc: its
    # BASELINE is the anchor of a bottom attachment (MusaCAD bdf02a5), so
    # it is set 0.4 of a module over the stroke's top (issue #87)
    return (prims, ports, [(-LEAD - 0.25, 0.9, str(int(ways)), 0.9, 7)])


def _link(form=2):
    """03-03-17 / 03-03-18 Connecting link, closed. Form 1: a small open
    rectangle on the line with a circle at each end. Form 2: two short
    vertical strokes close together."""
    if form == 1:
        r = 0.22
        return ([seg((-2 * LEAD, 0.0), (-LEAD - r, 0.0)),
                 circle((-LEAD, 0.0), r), circle((LEAD, 0.0), r),
                 poly([(-LEAD + r, -0.4), (LEAD - r, -0.4),
                       (LEAD - r, 0.4), (-LEAD + r, 0.4)], closed=True),
                 seg((LEAD + r, 0.0), (2 * LEAD, 0.0))],
                {"a": (-2 * LEAD, 0.0), "b": (2 * LEAD, 0.0)}, [])
    return ([seg((-LEAD, 0.0), (LEAD, 0.0)),
             seg((-0.3, -0.5), (-0.3, 0.5)), seg((0.3, -0.5), (0.3, 0.5))],
            {"a": (-LEAD, 0.0), "b": (LEAD, 0.0)}, [])


def _link_open():
    """03-03-19 Connecting link, open: the line with a gap, a short
    oblique blade swung up from the left lead, ending near a small circle
    on the right lead."""
    r = 0.22
    return ([seg((-2 * LEAD, 0.0), (-LEAD, 0.0)),
             seg((-LEAD, 0.0), (0.6, 1.0)),
             circle((LEAD, 0.0), r),
             seg((LEAD + r, 0.0), (2 * LEAD, 0.0))],
            {"a": (-2 * LEAD, 0.0), "b": (2 * LEAD, 0.0)}, [])


def _resistor():
    """04-01-01 Resistor, general symbol, preferred form: a plain
    rectangle with a lead centred on each short side. The rectangle is
    3 M x 1 M (interp.: clause 1.8 fixes only multiples of M)."""
    return ([seg((-1.5 - LEAD, 0.0), (-1.5, 0.0)),
             poly([(-1.5, -0.5), (1.5, -0.5), (1.5, 0.5), (-1.5, 0.5)],
                  closed=True),
             seg((1.5, 0.0), (1.5 + LEAD, 0.0))],
            {"a": (-1.5 - LEAD, 0.0), "b": (1.5 + LEAD, 0.0)}, [])


# the switchgear contacts share one frame: a terminal line above, a
# terminal line below, and a blade hinged on the lower one. The blade
# leans about 24 degrees off vertical (interp., measured on the figure).
_C_TOP, _C_GAP, _C_BLADE = 2.0, 0.6, 0.7


def _make_contact(qualifier=False):
    """07-02-01 Make contact — also the general symbol for a switch. The
    blade rises to the left of the upper terminal and ends beside it
    without touching: the contact is open."""
    prims = [seg((0.0, _C_GAP), (0.0, _C_TOP)),
             seg((0.0, -_C_TOP), (0.0, -_C_GAP)),
             seg((0.0, -_C_GAP), (-_C_BLADE, _C_TOP * 0.5))]
    if qualifier:
        # on the blade, at its middle: the qualifier names the contact
        prims += _position_qualifier((-_C_BLADE * 0.5,
                                      (_C_TOP * 0.5 - _C_GAP) / 2.0 - 0.35))
    return (prims, {"a": (0.0, _C_TOP), "b": (0.0, -_C_TOP)}, [])


def _break_contact(qualifier=False):
    """07-02-03 Break contact: the upper terminal ends in a short stub to
    the left and the blade rests against it — the contact is closed."""
    prims = [seg((0.0, _C_GAP), (0.0, _C_TOP)),
             seg((0.0, _C_GAP), (-_C_BLADE - 0.3, _C_GAP)),
             seg((0.0, -_C_TOP), (0.0, -_C_GAP)),
             seg((0.0, -_C_GAP), (-_C_BLADE, _C_GAP))]
    if qualifier:
        prims += _position_qualifier((-_C_BLADE * 0.5, -0.35))
    return (prims, {"a": (0.0, _C_TOP), "b": (0.0, -_C_TOP)}, [])


def _changeover():
    """07-02-04 Change-over contact, break before make: two upper
    terminals, the break one carrying the stub, and one lower terminal
    whose blade rests on it."""
    return ([seg((-1.0, _C_GAP), (-1.0, _C_TOP)),
             seg((-1.0, _C_GAP), (-1.9, _C_GAP)),
             seg((1.0, _C_GAP), (1.0, _C_TOP)),
             seg((0.0, -_C_TOP), (0.0, -_C_GAP)),
             seg((0.0, -_C_GAP), (-1.45, _C_GAP))],
            {"a": (0.0, -_C_TOP), "break": (-1.0, _C_TOP),
             "make": (1.0, _C_TOP)}, [])


def _position_qualifier(at):
    """07-01-06 Position switch (limit switch) function: a small open
    chevron, drawn on the contact it qualifies. Size 0.7 M (interp.)."""
    x, y = at
    return [poly([(x - 0.35, y + 0.4), (x, y), (x + 0.35, y + 0.4)])]


def _relay_coil(slow=False):
    """07-15-01 Operating device (relay coil), general symbol, form 1: a
    rectangle with one lead centred on top and one on the bottom. The
    rectangle is 2 M x 1 M (interp.). 07-15-07, the slow-releasing
    relay, fills its left quarter."""
    prims = [seg((0.0, 0.5 + LEAD), (0.0, 0.5)),
             poly([(-1.0, -0.5), (1.0, -0.5), (1.0, 0.5), (-1.0, 0.5)],
                  closed=True),
             seg((0.0, -0.5), (0.0, -0.5 - LEAD))]
    if slow:
        prims.append(fill([(-1.0, -0.5), (-0.5, -0.5), (-0.5, 0.5),
                           (-1.0, 0.5)]))
    return (prims, {"a": (0.0, 0.5 + LEAD), "b": (0.0, -0.5 - LEAD)}, [])


def _earth(form="general"):
    """02-15-01 Earth, general symbol: a stem ending on three horizontal
    bars, each shorter than the one above. 02-15-03, protective earth, is
    that symbol inside a circle; 02-15-02, noiseless (functional) earth,
    carries an inverted V over the bars."""
    bars = [(0.0, 0.9), (-0.35, 0.55), (-0.7, 0.25)]
    prims = [seg((0.0, LEAD + 0.4), (0.0, 0.0))]
    prims += [seg((-w, y), (w, y)) for y, w in bars]
    ports = {"a": (0.0, LEAD + 0.4)}
    if form == "protective":
        r = 1.25
        prims = ([seg((0.0, LEAD + 0.4), (0.0, 0.0)),
                  circle((0.0, -0.35), r)]
                 + [seg((-w, y), (w, y)) for y, w in bars])
    elif form == "noiseless":
        prims += [poly([(-1.0, -0.95), (0.0, 0.2), (1.0, -0.95)])]
    return (prims, ports, [])


def _frame_earth():
    """02-15-04 Frame / chassis: a stem on a horizontal bar with three
    short slanting hatch strokes under it, slanting down to the left."""
    prims = [seg((0.0, LEAD + 0.4), (0.0, 0.0)), seg((-0.9, 0.0), (0.9, 0.0))]
    for x in (-0.6, 0.0, 0.6):
        prims.append(seg((x, 0.0), (x - 0.35, -0.5)))
    return (prims, {"a": (0.0, LEAD + 0.4)}, [])


def _screen():
    """02-01-07 Screen (shield): a dashed edge with a right-angle corner
    at each end turning down into a solid stroke. "The screen may be
    drawn in any convenient shape" — this is the corner fragment the
    figure draws, 3 M wide (interp.)."""
    prims = dashes((-1.5, 0.8), (1.5, 0.8), 0.45, 0.3)
    prims += [seg((-1.5, 0.8), (-1.5, -0.4)), seg((1.5, 0.8), (1.5, -0.4))]
    return (prims, {}, [])


def _cell(cells=1):
    """06-15-01 Primary cell or accumulator: a long line (the positive
    pole) and a short line (the negative) on one lead. 06-15-02, a
    battery, repeats the pair — form 1 draws two cells in series."""
    prims, x = [], 0.0
    half = (cells * 2 - 1) * 0.5 * 0.6
    x = -half
    prims.append(seg((x - LEAD, 0.0), (x, 0.0)))
    for i in range(cells):
        prims.append(seg((x, -1.0), (x, 1.0)))         # long: positive
        x += 0.6
        prims.append(seg((x, -0.5), (x, 0.5)))         # short: negative
        if i < cells - 1:
            prims.append(seg((x, 0.0), (x + 0.6, 0.0)))
            x += 0.6
    prims.append(seg((x, 0.0), (x + LEAD, 0.0)))
    return (prims, {"a": (-half - LEAD, 0.0), "b": (x + LEAD, 0.0)}, [])


def _crossbar():
    """09-04-11 Crossbar selector, general symbol: a horizontal line with
    a terminal circle at its left end crossing a vertical line, longer
    below, with a terminal circle at its lower end."""
    r = 0.3
    return ([circle((-1.5, 0.0), r), seg((-1.5 + r, 0.0), (1.2, 0.0)),
             seg((0.0, 1.2), (0.0, -1.5 + r)), circle((0.0, -1.5), r)],
            {"row": (-1.5 - r, 0.0), "col": (0.0, -1.5 - r)}, [])


# the registry: kind -> (symbol number, name, builder). The number is the
# IS 12032 part / symbol number, which is the IEC 617-n number as well.
SYMBOLS = {
    "terminal": ("03-02-02", "Terminal", _terminal),
    "junction": ("03-02-05", "Junction of conductors, form 2",
                 lambda: _junction(True)),
    "junction_open": ("03-02-04", "Junction of conductors, form 1",
                      lambda: _junction(False)),
    "socket": ("03-03-01", "Socket (female), preferred form", _socket),
    "plug": ("03-03-03", "Plug (male), preferred form", _plug),
    "plug_socket": ("03-03-05", "Plug and socket, preferred form",
                    _plug_socket),
    "multipole": ("03-03-08", "Multipole plug and socket, single-line",
                  _multipole),
    "link": ("03-03-18", "Connecting link, closed, form 2",
             lambda: _link(2)),
    "link_box": ("03-03-17", "Connecting link, closed, form 1",
                 lambda: _link(1)),
    "link_open": ("03-03-19", "Connecting link, open", _link_open),
    "resistor": ("04-01-01", "Resistor, general symbol", _resistor),
    "make_contact": ("07-02-01", "Make contact", _make_contact),
    "break_contact": ("07-02-03", "Break contact", _break_contact),
    "changeover": ("07-02-04", "Change-over contact, break before make",
                   _changeover),
    "position_switch": ("07-08-01", "Position switch, make contact",
                        lambda: _make_contact(True)),
    "position_switch_break": ("07-08-02", "Position switch, break contact",
                              lambda: _break_contact(True)),
    "relay_coil": ("07-15-01", "Operating device (relay coil), form 1",
                   _relay_coil),
    "relay_coil_slow": ("07-15-07", "Relay coil, slow-releasing",
                        lambda: _relay_coil(True)),
    "earth": ("02-15-01", "Earth, general symbol", _earth),
    "earth_protective": ("02-15-03", "Protective earth",
                         lambda: _earth("protective")),
    "earth_functional": ("02-15-02", "Noiseless (functional) earth",
                         lambda: _earth("noiseless")),
    "frame_earth": ("02-15-04", "Frame or chassis", _frame_earth),
    "screen": ("02-01-07", "Screen (shield)", _screen),
    "cell": ("06-15-01", "Primary cell or accumulator", _cell),
    "battery": ("06-15-02", "Battery, form 1", lambda: _cell(2)),
    "crossbar": ("09-04-11", "Crossbar selector, general symbol",
                 _crossbar),
}

# a symbol that takes a number of ways on its own figure
WAYS = ("multipole",)
KINDS = tuple(sorted(SYMBOLS))
ORIENTATIONS = (0, 90, 180, 270)


# --------------------------------------------------------------- placing

def rotate(prims, deg):
    """Turn a symbol's own geometry by a right angle. Rotation only: a
    mirrored standard symbol is a different symbol (a socket mirrored is
    not a plug), so the engine never makes one."""
    deg = int(deg) % 360
    if deg == 0:
        return [dict(p) for p in prims]
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))

    def rp(p):
        return [p[0] * c - p[1] * s, p[0] * s + p[1] * c]

    out = []
    for pr in prims:
        q = dict(pr)
        if pr["t"] == "seg":
            q["a"], q["b"] = rp(pr["a"]), rp(pr["b"])
        elif pr["t"] in ("poly", "fill"):
            q["pts"] = [rp(p) for p in pr["pts"]]
        elif pr["t"] == "circle":
            q["c"] = rp(pr["c"])
        elif pr["t"] == "arc":
            q["c"] = rp(pr["c"])
            q["a0"] = pr["a0"] + math.radians(deg)
            q["a1"] = pr["a1"] + math.radians(deg)
        out.append(q)
    return out


def rotate_point(p, deg):
    c, s = math.cos(math.radians(int(deg) % 360)), \
        math.sin(math.radians(int(deg) % 360))
    return (p[0] * c - p[1] * s, p[0] * s + p[1] * c)


def scale_prims(prims, m):
    """Modules -> sheet units."""
    out = []
    for pr in prims:
        q = dict(pr)
        if pr["t"] == "seg":
            q["a"] = [pr["a"][0] * m, pr["a"][1] * m]
            q["b"] = [pr["b"][0] * m, pr["b"][1] * m]
        elif pr["t"] in ("poly", "fill"):
            q["pts"] = [[x * m, y * m] for x, y in pr["pts"]]
        elif pr["t"] in ("circle", "arc"):
            q["c"] = [pr["c"][0] * m, pr["c"][1] * m]
            q["r"] = pr["r"] * m
        out.append(q)
    return out


def bbox(prims):
    xs, ys = [], []
    for pr in prims:
        if pr["t"] == "seg":
            xs += [pr["a"][0], pr["b"][0]]
            ys += [pr["a"][1], pr["b"][1]]
        elif pr["t"] in ("poly", "fill"):
            xs += [p[0] for p in pr["pts"]]
            ys += [p[1] for p in pr["pts"]]
        elif pr["t"] in ("circle", "arc"):
            xs += [pr["c"][0] - pr["r"], pr["c"][0] + pr["r"]]
            ys += [pr["c"][1] - pr["r"], pr["c"][1] + pr["r"]]
    if not xs:
        return (0.0, 0.0, 0.0, 0.0)
    return (min(xs), min(ys), max(xs), max(ys))


def build(spec: dict, m: float) -> dict:
    """One placed symbol, in sheet units about its own origin.

    Returns {number, name, prims, ports, texts, box} — `prims` ready for
    draw.emit_prims, `ports` the points a wire may end on by name, and
    `texts` the characters the symbol's own figure carries (the pole
    count of a multipole connector, a matrix's row and column names)."""
    kind = str(spec.get("type", ""))
    if kind == "matrix":
        return matrix(spec, m)
    number, name, make = SYMBOLS[kind]
    if kind in WAYS:
        # the pole count is part of the figure (03-03-08 draws it)
        prims, ports, texts = _multipole(spec.get("ways", 6))
    else:
        prims, ports, texts = make()
    deg = int(spec.get("orientation", 0))
    dirs = {k: rotate_point(port_dir(p), deg) for k, p in ports.items()}
    prims = scale_prims(rotate(prims, deg), m)
    ports = {k: tuple(v * m for v in rotate_point(p, deg))
             for k, p in ports.items()}
    texts = [(*(v * m for v in rotate_point((x, y), deg)), t, h * m, at, 0.0)
             for x, y, t, h, at in texts]
    return {"number": number, "name": name, "prims": prims, "ports": ports,
            "dirs": _snap(dirs), "texts": texts, "box": bbox(prims)}


def port_dir(p) -> tuple:
    """The way a wire LEAVES a symbol's connection point (issue #82): out
    from the symbol's own origin, along whichever axis the point lies
    further along. A wire that ends on a symbol had no direction at all,
    so it turned onto the symbol's own terminal line and ran along it —
    and five wires to five matrix rows drew one bar joining all five. A
    point at the origin itself has no outward side and keeps none."""
    x, y = p
    if abs(x) < 1e-9 and abs(y) < 1e-9:
        return (0.0, 0.0)
    if abs(x) >= abs(y):
        return (1.0 if x > 0 else -1.0, 0.0)
    return (0.0, 1.0 if y > 0 else -1.0)


def _snap(dirs: dict) -> dict:
    """Unit directions rounded back onto the axes after a turn."""
    return {k: (float(round(d[0])), float(round(d[1])))
            for k, d in dirs.items()}


def _matrix_names(ports: dict, dirs: dict, pitch: float, th: float) -> list:
    """Where a matrix's row and column names stand, in modules: each one
    placed from its own connection point and the way its wire arrives
    there, so a TURNED matrix keeps its names off its wires too (issue
    #92) — turning the figure turned the places and not the words, and a
    name set beside an upright wire landed across a level one.

    A wire that arrives LEVEL has its name ABOVE it, just short of the
    terminal (issue #82): beside the terminal, on the line, every wire
    ran straight through its own name. A bottom attachment (6 = left,
    8 = right) puts the BASELINE on its anchor (MusaCAD bdf02a5), so the
    anchor stands ROW_NAME_LIFT over the line — at 0.1, as it was written
    for the layout before that, the name sat on the very wire it names.

    A wire that arrives UPRIGHT has its name BESIDE it, level where that
    fits before the next one (0 = top-left, 6 = bottom-left) — the last
    has nothing to its right — and turned a quarter, reading up the
    sheet, where it does not (5 and 3, the middle right and left): a name
    across the next wire is the same fault one column over. A middle
    attachment is centred on its point, so a turned name's point stands
    half a letter right of the 0.4-module clearance."""
    out = []
    uprights = [p[0] for k, p in ports.items() if dirs[k][1]]
    last = max(uprights) if uprights else 0.0
    for key, (x, y) in ports.items():
        name, (dx, dy) = key.split(":", 1)[1], dirs[key]
        if dx:
            out.append((x + 0.2 * dx, y + ROW_NAME_LIFT, name, th,
                        8 if dx < 0 else 6, 0.0))
        elif x >= last - 1e-9 or len(name) * 0.62 * th + 0.8 <= pitch:
            out.append((x + 0.4, y + 0.3 * dy, name, th,
                        0 if dy < 0 else 6, 0.0))
        else:
            out.append((x + 0.4 + th * 0.5, y + 0.4 * dy, name, th,
                        5 if dy < 0 else 3, math.pi / 2.0))
    return out


def matrix(spec: dict, m: float) -> dict:
    """An N x M switching matrix, drawn as the crossbar selector of
    09-04-12: one horizontal line per ROW, each with a terminal circle
    (03-02-02) at its left end and its own name, crossing one vertical
    line per COLUMN, each ending in a terminal circle below with its own
    name. The crossings are plain crossings — the standard draws no
    crosspoint symbol, and a dot there would mean a connection of
    conductors (03-02-01), which is exactly what a matrix does not have
    until it is operated."""
    rows = [str(r) for r in (spec.get("rows") or [])]
    cols = [str(c) for c in (spec.get("cols") or [])]
    # clause 1.8 asks at least 2 M between connecting lines; 3 M is what
    # a row or column NAME needs beside it (interp.)
    pitch = float(spec.get("pitch", 3.0))          # modules between lines
    r = 0.3
    prims, ports, dirs = [], {}, {}
    w = (len(cols) - 1) * pitch
    h = (len(rows) - 1) * pitch
    th = 0.9
    for i, name in enumerate(rows):
        y = h / 2.0 - i * pitch
        prims += [circle((-w / 2.0 - pitch, y), r),
                  seg((-w / 2.0 - pitch + r, y), (w / 2.0 + pitch * 0.5, y))]
        ports[f"row:{name}"] = (-w / 2.0 - pitch - r, y)
        dirs[f"row:{name}"] = (-1.0, 0.0)
    for j, name in enumerate(cols):
        x = -w / 2.0 + j * pitch
        prims += [seg((x, h / 2.0 + pitch * 0.5), (x, -h / 2.0 - pitch + r)),
                  circle((x, -h / 2.0 - pitch), r)]
        ports[f"col:{name}"] = (x, -h / 2.0 - pitch - r)
        dirs[f"col:{name}"] = (0.0, -1.0)
    deg = int(spec.get("orientation", 0))
    dirs = _snap({k: rotate_point(d, deg) for k, d in dirs.items()})
    prims = scale_prims(rotate(prims, deg), m)
    ports = {k: rotate_point(p, deg) for k, p in ports.items()}
    texts = [(x * m, y * m, t, hh * m, at, rt)
             for x, y, t, hh, at, rt in _matrix_names(ports, dirs, pitch, th)]
    ports = {k: tuple(v * m for v in p) for k, p in ports.items()}
    return {"number": "09-04-12",
            "name": "Crossbar selector, one connecting unit",
            "prims": prims, "ports": ports, "dirs": dirs,
            "texts": texts, "box": bbox(prims)}


def problems(spec: dict, who: str, blocks=()) -> list[str]:
    """What the lock refuses: a symbol the library does not draw, an
    orientation that is not a right angle, a position that names nothing,
    a matrix with no rows or no columns."""
    out = []
    kind = spec.get("type")
    if kind != "matrix" and kind not in SYMBOLS:
        out.append(f"{who} is a {kind!r}, which is not a symbol this "
                   f"library draws (want one of: matrix, "
                   f"{', '.join(KINDS)})")
        return out
    if spec.get("orientation", 0) not in ORIENTATIONS:
        out.append(f"{who} is turned {spec.get('orientation')!r} (want one "
                   f"of {', '.join(str(d) for d in ORIENTATIONS)}: a "
                   "symbol is placed by right angles, and a mirrored one "
                   "is a different symbol)")
    at, of = spec.get("at"), spec.get("of")
    if at is None and of is None:
        out.append(f"{who} states neither `at` (a cell of the diagram's "
                   "own grid) nor `of` (the block it stands beside)")
    if at is not None and not (isinstance(at, (list, tuple)) and len(at) == 2
                               and all(isinstance(v, int) and v >= 0
                                       for v in at)):
        out.append(f"{who} has at = {at!r} (want [row, col], counting "
                   "from 0, as a block's own place is written)")
    if of is not None and blocks and str(of) not in set(blocks):
        out.append(f"{who} stands beside {of!r}, which is not a block on "
                   "this sheet")
    span = spec.get("span")
    if span is not None and not (isinstance(span, (list, tuple))
                                 and len(span) == 2
                                 and all(isinstance(v, int) and v >= 1
                                         for v in span)):
        out.append(f"{who} has span = {span!r} (want [rows, cols], at "
                   "least 1 of each: the cells it takes)")
    ways = spec.get("ways")
    if ways is not None:
        if kind not in WAYS:
            out.append(f"{who} states ways, which only "
                       f"{', '.join(WAYS)} draws")
        elif not (isinstance(ways, int) and ways > 0):
            out.append(f"{who} has ways = {ways!r}: a pole count is a "
                       "whole number of poles")
    if kind == "matrix":
        if not (spec.get("rows") and spec.get("cols")):
            out.append(f"{who} states no rows or no cols: a matrix is "
                       "drawn from the names of its rows and columns")
    elif spec.get("rows") or spec.get("cols"):
        out.append(f"{who} states rows or cols, which only a matrix has")
    return out
