# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""GRAPHICAL SYMBOLS on a diagram sheet (issue #73).

Run with:  python3 -m unittest discover -s tests -v

An electrical or interconnection diagram is drawn with the standard
graphical symbols, so that any reader reads it the same way. A diagram
sheet could draw rectangular boxes and arrows and nothing else, so a
contact, a link or an earth had to be written out as words.

Each symbol here is drawn to the figure of IS 12032 — the Indian
adoption of IEC 617, where the symbol number is the same in both — and
carries that number in the code, with its connection points named so a
wire ends ON a terminal rather than near it.

The MATRIX is not a standard symbol: there is no crosspoint or
switching-matrix symbol in the standard, and what is drawn is the
CROSSBAR SELECTOR of 09-04-11 / 09-04-12, with the N x M arrangement as
the designer's own. These tests hold that distinction too, because a
shape presented as standard when it is not is worse than no shape.
"""

from __future__ import annotations

import contextlib
import io
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))

import common  # noqa: E402
import diagram  # noqa: E402
import draw  # noqa: E402
import layout_check  # noqa: E402
import musa_writer as mw  # noqa: E402
import symbols as sy  # noqa: E402
import verify  # noqa: E402

M = sy.M_MM


def seg_dist(p, a, b):
    """How far a point stands off a segment — a contact is open or
    closed by whether its blade TOUCHES the terminal above it."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln2 = dx * dx + dy * dy
    if ln2 <= 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    u = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ln2))
    return math.hypot(p[0] - a[0] - u * dx, p[1] - a[1] - u * dy)


def mtexts(sheet_text):
    """Every MTEXT a sheet draws, as (x, y, height, attach, content)."""
    out, lines = [], sheet_text.splitlines()
    for i, ln in enumerate(lines):
        if ln.startswith("MTEXT "):
            f = ln.split(" ")
            out.append((float(f[1]), float(f[2]), float(f[4]),
                        int(f[8]), lines[i + 1]))
    return out


def segs(prims):
    """Every straight run a symbol draws, as 2-point tuples."""
    return draw.prim_segments(prims)


def xs(prims):
    return [p[0] for sg in segs(prims) for p in sg]


def ys(prims):
    return [p[1] for sg in segs(prims) for p in sg]


class TheLibraryTest(unittest.TestCase):
    """What every symbol in it must have."""

    def test_each_one_draws_something(self):
        for kind in sy.KINDS:
            with self.subTest(kind):
                self.assertTrue(sy.build({"type": kind}, M)["prims"], kind)

    def test_each_one_records_its_symbol_number(self):
        """IS 12032 part / symbol number, which is the IEC 617-n number:
        a shape with no number cannot be held against the standard."""
        for kind in sy.KINDS:
            number = sy.build({"type": kind}, M)["number"]
            self.assertRegex(number, r"^\d\d-\d\d-\d\d$", kind)

    def test_and_its_own_name(self):
        for kind in sy.KINDS:
            self.assertTrue(sy.build({"type": kind}, M)["name"].strip())

    def test_no_two_symbols_share_a_number(self):
        numbers = [sy.SYMBOLS[k][0] for k in sy.KINDS]
        self.assertEqual(len(numbers), len(set(numbers)))

    def test_the_list_the_issue_asked_for_is_all_there(self):
        for kind in ("terminal", "junction", "plug", "socket",
                     "plug_socket", "multipole", "link", "resistor",
                     "make_contact", "break_contact", "changeover",
                     "position_switch", "relay_coil", "earth",
                     "earth_protective", "earth_functional", "screen",
                     "battery"):
            self.assertIn(kind, sy.SYMBOLS)

    def test_a_symbol_with_leads_names_its_connection_points(self):
        for kind in ("terminal", "resistor", "relay_coil", "make_contact",
                     "cell", "battery", "link", "earth"):
            self.assertTrue(sy.build({"type": kind}, M)["ports"], kind)

    def test_every_port_lies_on_the_symbol_it_belongs_to(self):
        for kind in sy.KINDS:
            d = sy.build({"type": kind}, M)
            x0, y0, x1, y1 = d["box"]
            for name, (px, py) in d["ports"].items():
                self.assertTrue(
                    x0 - 1e-6 <= px <= x1 + 1e-6
                    and y0 - 1e-6 <= py <= y1 + 1e-6,
                    f"{kind}.{name} is outside its own symbol")

    def test_everything_is_built_on_the_standards_own_module(self):
        """IEC 617-1 clause 1.8: M = 2.5 mm. A symbol drawn in
        millimetres of its own would not sit on the same grid as the
        next one."""
        self.assertEqual(sy.M_MM, 2.5)
        small = sy.build({"type": "resistor"}, 1.0)["box"]
        big = sy.build({"type": "resistor"}, 2.0)["box"]
        self.assertAlmostEqual(big[2], small[2] * 2.0)

    def test_and_its_circles_with_it(self):
        for m in (1.0, 2.0):
            d = sy.build({"type": "terminal"}, m)
            self.assertAlmostEqual(d["prims"][0]["r"], 0.5 * m)


class TheShapesTest(unittest.TestCase):
    """Each against the figure of its own standard."""

    def prims(self, kind, **kw):
        return sy.build(dict(kw, type=kind), 1.0)["prims"]

    def circles(self, prims):
        return [p for p in prims if p["t"] == "circle"]

    def fills(self, prims):
        return [p for p in prims if p["t"] == "fill"]

    def test_a_terminal_is_a_small_open_circle(self):
        """03-02-02: an open circle, smaller than the 2 M circles of
        Part 2; conductors attach to it."""
        prims = self.prims("terminal")
        self.assertEqual(len(prims), 1)
        self.assertEqual(len(self.circles(prims)), 1)
        self.assertLessEqual(self.circles(prims)[0]["r"], 1.0)

    def test_a_junction_is_a_T_with_a_dot(self):
        """03-02-05 form 2; form 1 (03-02-04) is the same T without
        it."""
        self.assertEqual(len(self.fills(self.prims("junction"))), 1)
        self.assertEqual(len(self.fills(self.prims("junction_open"))), 0)
        for kind in ("junction", "junction_open"):
            d = sy.build({"type": kind}, 1.0)
            self.assertEqual(len(d["ports"]), 3)

    def test_a_socket_is_an_open_arc_and_a_plug_a_heavy_bar(self):
        """03-03-01 and 03-03-03: the one shape the standard draws
        filled is the plug's bar."""
        self.assertTrue([p for p in self.prims("socket") if p["t"] == "arc"])
        self.assertEqual(len(self.fills(self.prims("socket"))), 0)
        self.assertEqual(len(self.fills(self.prims("plug"))), 1)

    def test_a_plug_and_socket_carries_both_and_a_lead_each_side(self):
        """03-03-05."""
        prims = self.prims("plug_socket")
        self.assertTrue([p for p in prims if p["t"] == "arc"])
        self.assertEqual(len(self.fills(prims)), 1)
        self.assertEqual(sorted(sy.build({"type": "plug_socket"},
                                         1.0)["ports"]), ["a", "b"])

    def test_a_multipole_connector_prints_its_pole_count(self):
        """03-03-08, the single-line form: the plug-and-socket symbol,
        an oblique stroke across the lead, and the number of poles."""
        d = sy.build({"type": "multipole", "ways": 14}, 1.0)
        self.assertEqual([t[2] for t in d["texts"]], ["14"])

    def test_a_resistor_is_a_plain_rectangle_with_a_lead_each_end(self):
        """04-01-01, preferred form: 3 M x 1 M (interp.)."""
        prims = self.prims("resistor")
        box = [p for p in prims if p["t"] == "poly"]
        self.assertEqual(len(box), 1)
        pts = box[0]["pts"]
        w = max(p[0] for p in pts) - min(p[0] for p in pts)
        h = max(p[1] for p in pts) - min(p[1] for p in pts)
        self.assertAlmostEqual(w / h, 3.0, places=6)

    def test_a_make_contact_is_OPEN_and_a_break_contact_CLOSED(self):
        """07-02-01's blade ends beside the upper terminal without
        touching it; 07-02-03's rests on the stub. Drawn the other way
        round, each symbol says the opposite of what it means."""
        for kind, closed in (("make_contact", False),
                             ("break_contact", True)):
            d = sy.build({"type": kind}, 1.0)
            blade = d["prims"][-1]
            tip = blade["b"]
            off = min(seg_dist(tip, a, b)
                      for a, b in segs(d["prims"][:-1]))
            self.assertEqual(off < 1e-6, closed,
                             f"{kind}: blade tip {off:.3f} off the rest")
            # either way it is drawn away from the terminal line, so the
            # two terminals and the blade read as three lines
            self.assertLess(tip[0], -0.1)
            self.assertGreater(tip[1], 0.0)
        # and the open one's blade rises PAST the upper terminal's foot:
        # level with it, the gap closes up and the contact reads shut
        make = sy.build({"type": "make_contact"}, 1.0)
        foot = min(make["prims"][0]["a"][1], make["prims"][0]["b"][1])
        self.assertGreater(make["prims"][-1]["b"][1], foot + 0.2)

    def test_a_changeover_has_two_upper_terminals_and_one_lower(self):
        """07-02-04, break before make."""
        d = sy.build({"type": "changeover"}, 1.0)
        self.assertEqual(sorted(d["ports"]), ["a", "break", "make"])

    def test_a_position_switch_is_a_contact_with_the_qualifier_on_it(self):
        """07-08-01 is 07-02-01 with 07-01-06 on the blade."""
        plain = self.prims("make_contact")
        qualified = self.prims("position_switch")
        self.assertEqual(len(qualified), len(plain) + 1)
        self.assertEqual(sy.SYMBOLS["position_switch"][0], "07-08-01")

    def test_a_relay_coil_is_a_rectangle_with_a_lead_top_and_bottom(self):
        """07-15-01, form 1: 2 M x 1 M (interp.)."""
        d = sy.build({"type": "relay_coil"}, 1.0)
        self.assertEqual(sorted(d["ports"]), ["a", "b"])
        self.assertAlmostEqual(d["ports"]["a"][0], 0.0)
        self.assertGreater(d["ports"]["a"][1], 0.0)
        self.assertLess(d["ports"]["b"][1], 0.0)

    def test_and_a_slow_releasing_one_fills_its_left_quarter(self):
        """07-15-07."""
        self.assertEqual(len(self.fills(self.prims("relay_coil_slow"))), 1)
        self.assertEqual(len(self.fills(self.prims("relay_coil"))), 0)

    def test_an_earth_is_three_bars_each_shorter_than_the_one_above(self):
        """02-15-01: drawn the other way up it is not the symbol."""
        bars = [p for p in self.prims("earth")
                if p["t"] == "seg" and abs(p["a"][1] - p["b"][1]) < 1e-9]
        self.assertEqual(len(bars), 3)
        widths = [abs(b["b"][0] - b["a"][0]) for b in
                  sorted(bars, key=lambda b: -b["a"][1])]
        self.assertEqual(widths, sorted(widths, reverse=True))

    def test_protective_earth_is_that_symbol_inside_a_circle(self):
        """02-15-03."""
        self.assertEqual(len(self.circles(self.prims("earth_protective"))), 1)
        self.assertEqual(len(self.circles(self.prims("earth"))), 0)

    def test_and_functional_earth_carries_the_inverted_V(self):
        """02-15-02, the noiseless earth."""
        extra = len(self.prims("earth_functional")) - len(self.prims("earth"))
        self.assertEqual(extra, 1)

    def test_a_screen_is_dashed_along_the_top_and_solid_down_the_ends(self):
        """02-01-07: more than one segment along the top is what makes
        it dashed."""
        prims = self.prims("screen")
        top = [p for p in prims
               if p["t"] == "seg" and abs(p["a"][1] - p["b"][1]) < 1e-9]
        self.assertGreater(len(top), 2)

    def test_a_cell_is_a_long_line_and_a_short_one(self):
        """06-15-01: the longer line is the positive pole."""
        bars = sorted([p for p in self.prims("cell")
                       if p["t"] == "seg"
                       and abs(p["a"][0] - p["b"][0]) < 1e-9],
                      key=lambda p: p["a"][0])
        self.assertEqual(len(bars), 2)
        long_ = abs(bars[0]["b"][1] - bars[0]["a"][1])
        short = abs(bars[1]["b"][1] - bars[1]["a"][1])
        self.assertGreater(long_, short)

    def test_a_filled_shape_is_ink_all_the_way_round(self):
        """The engine reads a symbol's geometry as segments, to keep
        annotations off it — a fill's own outline closes."""
        self.assertEqual(len(segs([sy.bar((0.0, 0.0), 2.0, 1.0)])), 4)

    def test_and_a_battery_repeats_the_pair(self):
        """06-15-02, form 1: two cells in series."""
        bars = [p for p in self.prims("battery")
                if p["t"] == "seg" and abs(p["a"][0] - p["b"][0]) < 1e-9]
        self.assertEqual(len(bars), 4)


class TheMatrixTest(unittest.TestCase):
    """It is the crossbar selector, and the docs say so."""

    def build(self, rows=11, cols=3, **kw):
        return sy.build(dict(kw, type="matrix",
                             rows=[f"CH{i + 1}" for i in range(rows)],
                             cols=["HI", "LO", "GND"][:cols]), 1.0)

    def test_it_is_cited_as_the_crossbar_selector(self):
        """09-04-12, one connecting unit of one — there is no crosspoint
        or switching-matrix symbol in the standard, and inventing a
        number for one would be a lie on the drawing."""
        self.assertEqual(self.build()["number"], "09-04-12")
        self.assertIn("rossbar", self.build()["name"])

    def test_the_library_claims_no_crosspoint_symbol(self):
        self.assertNotIn("crosspoint", sy.SYMBOLS)
        self.assertNotIn("matrix", sy.SYMBOLS)

    def test_a_row_and_a_column_each_end_in_a_terminal_circle(self):
        d = self.build()
        self.assertEqual(len([p for p in d["prims"]
                              if p["t"] == "circle"]), 11 + 3)

    def test_every_row_and_column_is_named_on_the_drawing(self):
        d = self.build()
        printed = [t[2] for t in d["texts"]]
        self.assertEqual(len(printed), 14)
        self.assertIn("CH11", printed)
        self.assertIn("GND", printed)

    def test_no_name_it_prints_lies_on_the_ink_it_names(self):
        """A row name hangs beside its terminal and a column name under
        it: anchored the other way, the name prints over the circle."""
        d = self.build()
        for x, y, name, h, attach, rot in d["texts"]:
            ink = mw.mtext_ink((x, y), [name], h, attach=attach,
                               rotation=rot)
            for a, b in segs(d["prims"]):
                for i in range(21):
                    px = a[0] + (b[0] - a[0]) * i / 20.0
                    py = a[1] + (b[1] - a[1]) * i / 20.0
                    self.assertFalse(
                        ink[0] <= px <= ink[2] and ink[1] <= py <= ink[3],
                        f"{name} is printed over the matrix's own ink")

    def test_each_one_is_a_connection_point_a_wire_can_reach(self):
        d = self.build()
        self.assertIn("row:CH1", d["ports"])
        self.assertIn("col:GND", d["ports"])

    def test_a_crossing_carries_NO_dot(self):
        """A dot is 03-02-01, a connection of conductors — which a
        matrix does not have until it is operated."""
        self.assertEqual([p for p in self.build()["prims"]
                          if p["t"] == "fill"], [])

    def test_it_grows_with_its_rows(self):
        small = self.build(rows=3)["box"]
        big = self.build(rows=11)["box"]
        self.assertGreater(big[3] - big[1], small[3] - small[1])

    def test_the_lines_stand_at_least_two_modules_apart(self):
        """Clause 1.8: at least 2 M between connecting lines."""
        d = sy.build({"type": "matrix", "rows": ["A", "B"],
                      "cols": ["X", "Y"]}, 1.0)
        rows = sorted({round(p["a"][1], 6) for p in d["prims"]
                       if p["t"] == "seg" and p["a"][1] == p["b"][1]})
        self.assertGreaterEqual(rows[1] - rows[0], 2.0)


class TurningASymbolTest(unittest.TestCase):

    def test_a_right_angle_turns_the_whole_thing(self):
        up = sy.build({"type": "resistor"}, 1.0)
        side = sy.build({"type": "resistor", "orientation": 90}, 1.0)
        self.assertAlmostEqual(side["box"][3] - side["box"][1],
                               up["box"][2] - up["box"][0])

    def test_and_its_ports_with_it(self):
        side = sy.build({"type": "resistor", "orientation": 90}, 1.0)
        self.assertAlmostEqual(side["ports"]["a"][0], 0.0, places=6)

    def test_the_four_right_angles_are_the_only_ones(self):
        """A mirrored standard symbol is a different symbol — a socket
        mirrored is not a plug — so the engine never makes one."""
        self.assertEqual(sy.ORIENTATIONS, (0, 90, 180, 270))
        self.assertTrue(sy.problems({"type": "resistor", "at": [0, 0],
                                     "orientation": 45}, "s"))

    def test_turning_it_twice_is_turning_it_once_the_other_way(self):
        a = sy.build({"type": "make_contact", "orientation": 180}, 1.0)
        b = sy.rotate(sy.rotate(sy.build(
            {"type": "make_contact"}, 1.0)["prims"], 90), 90)
        self.assertEqual([round(v, 6) for v in sy.bbox(a["prims"])],
                         [round(v, 6) for v in sy.bbox(b)])


class TheLockTest(unittest.TestCase):
    """A symbol the engine cannot draw, or a wire that ends nowhere."""

    def sheet(self, **kw):
        spec = {"drg_no": "D1", "description": "A SHEET",
                "blocks": [{"id": "unit", "label": ["UNIT"]}]}
        spec.update(kw)
        return diagram.problems({"diagram_sheets": [spec]})

    def test_a_good_sheet_passes(self):
        self.assertEqual(self.sheet(symbols=[
            {"type": "resistor", "ref": "-R1", "at": [0, 1]}]), [])

    def test_a_symbol_the_library_does_not_draw_is_refused_with_the_list(self):
        out = self.sheet(symbols=[{"type": "thyristor", "ref": "-V1",
                                   "at": [0, 1]}])
        self.assertTrue(out)
        self.assertIn("resistor", out[0])

    def test_a_symbol_with_no_designation_is_refused(self):
        out = self.sheet(symbols=[{"type": "resistor", "at": [0, 1]}])
        self.assertTrue([o for o in out if "ref" in o])

    def test_two_symbols_cannot_share_a_designation(self):
        out = self.sheet(symbols=[
            {"type": "resistor", "ref": "-R1", "at": [0, 1]},
            {"type": "terminal", "ref": "-R1", "at": [0, 2]}])
        self.assertTrue([o for o in out if "already" in o])

    def test_nor_a_designation_with_a_block(self):
        out = self.sheet(symbols=[{"type": "resistor", "ref": "unit",
                                   "at": [0, 1]}])
        self.assertTrue([o for o in out if "already" in o])

    def test_a_symbol_that_states_no_place_is_refused(self):
        out = self.sheet(symbols=[{"type": "resistor", "ref": "-R1"}])
        self.assertTrue([o for o in out if "neither" in o])

    def test_a_symbol_beside_a_block_this_sheet_has_not_got(self):
        out = self.sheet(symbols=[{"type": "resistor", "ref": "-R1",
                                   "of": "pump"}])
        self.assertTrue([o for o in out if "pump" in o])

    def test_a_matrix_with_no_rows_is_refused(self):
        out = self.sheet(symbols=[{"type": "matrix", "ref": "-K1",
                                   "at": [0, 1], "cols": ["A"]}])
        self.assertTrue([o for o in out if "rows" in o])

    def test_and_rows_on_a_symbol_that_is_not_one(self):
        out = self.sheet(symbols=[{"type": "resistor", "ref": "-R1",
                                   "at": [0, 1], "rows": ["A"]}])
        self.assertTrue(out)

    def test_ways_on_a_symbol_that_draws_no_pole_count(self):
        out = self.sheet(symbols=[{"type": "resistor", "ref": "-R1",
                                   "at": [0, 1], "ways": 4}])
        self.assertTrue([o for o in out if "ways" in o])

    def test_a_span_that_is_not_a_count_of_cells(self):
        out = self.sheet(symbols=[{"type": "resistor", "ref": "-R1",
                                   "at": [0, 1], "span": [0, 2]}])
        self.assertTrue([o for o in out if "span" in o])

    def test_a_pole_count_that_is_not_a_number_is_refused_not_crashed(self):
        """The lock reports what is wrong with a symbol; it never asks
        the library to draw one it has already refused."""
        out = self.sheet(symbols=[{"type": "multipole", "ref": "-X1",
                                   "at": [0, 1], "ways": "many"}])
        self.assertTrue([o for o in out if "ways" in o])

    def test_a_wire_may_end_on_a_symbol(self):
        self.assertEqual(self.sheet(
            symbols=[{"type": "resistor", "ref": "-R1", "at": [0, 1]}],
            connectors=[{"from": "unit", "to": "-R1"}]), [])

    def test_or_on_one_of_its_named_connection_points(self):
        self.assertEqual(self.sheet(
            symbols=[{"type": "resistor", "ref": "-R1", "at": [0, 1]}],
            connectors=[{"from": "unit", "to": "-R1.b"}]), [])

    def test_but_not_on_a_point_that_symbol_has_not_got(self):
        out = self.sheet(
            symbols=[{"type": "resistor", "ref": "-R1", "at": [0, 1]}],
            connectors=[{"from": "unit", "to": "-R1.z"}])
        self.assertTrue([o for o in out if "-R1.z" in o])

    def test_a_sheet_of_symbols_alone_needs_no_blocks(self):
        out = diagram.problems({"diagram_sheets": [
            {"drg_no": "D1", "description": "S", "blocks": [],
             "symbols": [{"type": "earth", "ref": "-W1", "at": [0, 0]}]}]})
        self.assertEqual(out, [])

    def test_a_sheet_with_neither_still_draws_nothing(self):
        out = diagram.problems({"diagram_sheets": [
            {"drg_no": "D1", "description": "S", "blocks": []}]})
        self.assertTrue([o for o in out if "no blocks" in o])


class TheValueCheckTest(unittest.TestCase):
    """What the sheet must print: there is no model behind a diagram, so
    a designation that fell off the way to the paper could be found
    nowhere else."""

    def claims(self, **kw):
        return diagram.claims(kw)

    def test_every_designation_is_claimed(self):
        self.assertIn("-R1", self.claims(symbols=[
            {"type": "resistor", "ref": "-R1"}]))

    def test_and_every_value_and_note(self):
        got = self.claims(symbols=[{"type": "resistor", "ref": "-R1",
                                    "value": "10 kOHM",
                                    "note": "04-01-01"}])
        self.assertIn("10 kOHM", got)
        self.assertIn("04-01-01", got)

    def test_and_a_matrix_row_and_column_name(self):
        got = self.claims(symbols=[{"type": "matrix", "ref": "-K1",
                                    "rows": ["CH1"], "cols": ["HI"]}])
        self.assertIn("CH1", got)
        self.assertIn("HI", got)

    def test_and_a_multipole_connectors_pole_count(self):
        self.assertIn("14", self.claims(symbols=[
            {"type": "multipole", "ref": "-X1", "ways": 14}]))


class TheSampleSheetTest(unittest.TestCase):
    """samples/sample_symbols.py: every symbol once, and an 11 x 3
    matrix, on a real sheet."""

    @classmethod
    def setUpClass(cls):
        import sample_symbols as ss
        cls.ss = ss
        cls.out = Path(tempfile.mkdtemp(prefix="fabpipe-sym-"))
        cls.info = ss.build(cls.out)
        cls.text = cls.info["musa"].read_text()

    def test_it_composes_with_nothing_unresolved(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])

    def test_every_symbol_the_library_draws_is_on_it(self):
        self.assertEqual(self.info["report"]["symbols"],
                         len(sy.KINDS) + 1)

    def test_the_matrix_is_eleven_by_three(self):
        mx = [s for s in self.ss.SPEC["symbols"]
              if s["type"] == "matrix"][0]
        self.assertEqual((len(mx["rows"]), len(mx["cols"])), (11, 3))

    def test_every_symbol_number_is_printed_beside_its_own_symbol(self):
        printed = verify.printed_texts(self.text)
        for kind in sy.KINDS:
            self.assertIn(sy.SYMBOLS[kind][0], printed, kind)

    def test_the_lock_passes_it(self):
        self.assertEqual(
            diagram.problems({"diagram_sheets": [self.ss.SPEC]}), [])

    def test_a_wire_ends_on_a_symbols_own_connection_point(self):
        ends = [c["to"] for c in self.ss.SPEC["connectors"]]
        self.assertTrue([e for e in ends if "." in e])

    @unittest.skipUnless(common.MUSA_PLOT.exists(), "harness not built")
    def test_what_it_states_is_what_it_prints(self):
        values, faults = self.ss.check(self.info)
        self.assertEqual(values, [])
        self.assertEqual(faults, [])

    @unittest.skipUnless(common.MUSA_PLOT.exists(), "harness not built")
    def test_and_MusaCAD_itself_parses_and_plots_it(self):
        pdf = self.out / "s.pdf"
        self.assertIn("ok", self.ss.plot(self.info, pdf)["raw"])


class OnTheSheetTest(unittest.TestCase):
    """Placing one, through the builder's own machinery."""

    def sheet(self, symbols, blocks=None, connectors=None):
        import sample_symbols as ss
        tmp = Path(tempfile.mkdtemp(prefix="fabpipe-sym1-"))
        import widen_template
        tpl = tmp / "t.musa"
        widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                             "A3", "landscape")
        spec = {"kind": "diagram", "drg_no": "D1", "description": "S",
                "paper": "A3L",
                "blocks": blocks if blocks is not None
                else [{"id": "unit", "at": [0, 0], "label": ["UNIT"]}],
                "symbols": symbols, "connectors": connectors or []}
        m = ss.manifest(tpl)
        m["templates"] = {"A3L": str(tpl)}
        m["diagram_sheets"] = [spec]
        return draw.build_diagram_sheet(m, spec)

    def test_the_symbol_is_drawn_and_its_designation_with_it(self):
        ctx, _r, lay, meta = self.sheet(
            [{"type": "resistor", "ref": "-R1", "at": [0, 1],
              "value": "10 kOHM"}])
        text = ctx.render()
        self.assertEqual(meta["symbols"], 1)
        self.assertIn("-R1", text)
        self.assertIn("10 kOHM", text)
        self.assertEqual(lay["unresolved"], [])

    def test_its_ink_is_the_drawings_own_not_an_annotation(self):
        ctx, _r, _l, _m = self.sheet(
            [{"type": "terminal", "ref": "-X1", "at": [0, 1]}])
        circles = [l for l in ctx.render().splitlines()
                   if l.startswith("CIRCLE") and mw.P in l]
        self.assertTrue(circles)

    def test_a_filled_shape_goes_out_as_a_SOLID_fill(self):
        ctx, _r, _l, _m = self.sheet(
            [{"type": "plug", "ref": "-X1", "at": [0, 1]}])
        text = ctx.render()
        self.assertIn("HATCH", text)
        self.assertIn("SOLID", text)

    def test_a_wire_ends_ON_the_port_it_names(self):
        ctx, _r, _l, _m = self.sheet(
            [{"type": "resistor", "ref": "-R1", "at": [0, 1]}],
            connectors=[{"from": "unit", "to": "-R1.a"}])
        self.assertEqual(_l["unresolved"], [])

    def test_the_grid_reaches_the_cell_a_symbol_stands_in(self):
        """A symbol is not a block, but it takes a cell: without that
        the grid is sized for the boxes alone and the symbol lands off
        the sheet."""
        cells = draw.symbol_cells([{"at": [2, 4]},
                                   {"at": [0, 1], "span": [3, 2]}])
        self.assertIn((2, 4), cells)
        self.assertIn((2, 2), cells)

    def test_the_grid_spans_a_cell_that_holds_no_block(self):
        area, u = (0.0, 0.0, 300.0, 200.0), (lambda v: v)
        blocks = [{"id": "a", "at": [0, 0], "label": ["A"]}]
        plain, _p = diagram.grid_geom(blocks, area, u)
        wide, _p = diagram.grid_geom(blocks, area, u, cells=[(0, 5)])
        self.assertEqual(plain["cols"], 1)
        self.assertEqual(wide["cols"], 6)

    def test_and_the_symbol_stands_in_the_cell_that_grid_gives_it(self):
        """End to end: the circle a terminal is drawn as comes out at the
        centre of its own cell of the WHOLE grid — the boxes and the
        symbols laid out together."""
        blocks = [{"id": "unit", "at": [0, 0], "label": ["UNIT"]}]
        ctx, _r, _l, _m = self.sheet(
            [{"type": "terminal", "ref": "-X1", "at": [0, 3]}],
            blocks=blocks)
        geom, problem = diagram.grid_geom(
            blocks, ctx.draw_area, ctx.mm,
            reserve=diagram.group_reserve(blocks, None, ctx.mm),
            cells=[(0, 3)])
        self.assertIsNone(problem)
        r = diagram.cell_rect(geom, 0, 3)
        # the terminal's own circle: 0.5 M, the smallest the standard
        # draws (the template has circles of its own)
        want_r = ctx.mm(0.5 * sy.M_MM)
        circles = [[float(v) for v in ln.split(" ")[1:3]]
                   for ln in ctx.render().splitlines()
                   if ln.startswith("CIRCLE ")
                   and abs(float(ln.split(" ")[3]) - want_r) < 1e-6]
        self.assertEqual(len(circles), 1)
        self.assertAlmostEqual(circles[0][0], (r[0] + r[2]) / 2.0, places=6)
        self.assertAlmostEqual(circles[0][1], (r[1] + r[3]) / 2.0, places=6)

    def test_the_names_the_figure_prints_are_part_of_what_it_takes(self):
        """A matrix names its rows OUTSIDE its own lines, so the room it
        claims has to cover them — else the next annotation lands on
        them."""
        blocks = [{"id": "unit", "at": [0, 0], "label": ["UNIT"]}]
        ctx, _r, _l, _m = self.sheet([], blocks=blocks)
        geom, _p = diagram.grid_geom(
            blocks, ctx.draw_area, ctx.mm,
            reserve=diagram.group_reserve(blocks, None, ctx.mm),
            cells=[(0, 1)])
        spec = {"type": "matrix", "ref": "-K1", "at": [0, 1],
                "rows": ["CH1", "CH2"], "cols": ["HI"]}
        lay = draw.Layout(ctx)
        _recs, rect, _ports, _placed, problem = draw.diagram_symbol(
            ctx, lay, spec, geom, {})
        self.assertIsNone(problem)
        (ox, oy), _p = draw.symbol_origin(ctx, spec, geom, {})
        for x, y, text, h, attach, rot in sy.build(
                spec, ctx.mm(sy.M_MM))["texts"]:
            ink = mw.mtext_ink((x + ox, y + oy), [text], h, attach=attach,
                               rotation=rot)
            self.assertTrue(
                rect[0] <= ink[0] and rect[1] <= ink[1]
                and ink[2] <= rect[2] and ink[3] <= rect[3],
                f"{text} at {ink} is outside the claim {rect}")

    def test_the_designation_stands_above_the_symbol_and_the_value_below(
            self):
        """Standard practice, and the only thing that tells the two
        apart when both are short: a designation printed under the
        symbol reads as its value."""
        blocks = [{"id": "unit", "at": [0, 0], "label": ["UNIT"]}]
        spec = {"type": "resistor", "ref": "-R1", "at": [0, 1],
                "value": "10 kOHM"}
        ctx, _r, _l, _m = self.sheet([spec], blocks=blocks)
        geom, _p = diagram.grid_geom(
            blocks, ctx.draw_area, ctx.mm,
            reserve=diagram.group_reserve(blocks, None, ctx.mm),
            cells=[(0, 1)])
        (_ox, oy), _p = draw.symbol_origin(ctx, spec, geom, {})
        box = sy.build(spec, ctx.mm(sy.M_MM))["box"]
        pos = {c: (x, y) for x, y, _h, _a, c in mtexts(ctx.render())}
        self.assertGreater(pos["-R1"][1], box[3] + oy)
        self.assertLess(pos["10 kOHM"][1], box[1] + oy)

    def test_a_label_with_nowhere_to_stand_is_a_fault_naming_it(self):
        """Never dropped in silence: the vendor reads the designation,
        not the shape."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            self.sheet([{"type": "terminal", "ref": "-X1", "at": [0, 1],
                         "value": " ".join(["VALUE"] * 80)}])
        said = err.getvalue()
        self.assertIn("nowhere clear", said)
        self.assertIn("value", said)

    def test_a_symbol_that_lands_on_another_is_a_fault_naming_it(self):
        """Drawn over a box it reads as part of it, so the sheet dies
        naming the symbol, what it landed on and the levers."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            self.sheet([{"type": "matrix", "ref": "-K1", "at": [0, 0],
                         "rows": [f"R{i}" for i in range(11)],
                         "cols": ["A", "B", "C"]}],
                       blocks=[{"id": "unit", "at": [0, 0],
                                "label": ["UNIT"]}])
        said = err.getvalue()
        self.assertIn("-K1", said)
        self.assertIn("unit", said)
        self.assertIn("span", said)

    def test_a_symbol_that_lands_off_the_area_is_a_fault_too(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            self.sheet([{"type": "earth", "ref": "-W1", "of": "unit",
                         "side": "right", "gap": 400.0}])
        self.assertIn("off the drawing area", err.getvalue())

    def test_two_symbols_in_one_cell_is_a_fault_naming_one(self):
        """A symbol's own ink is claimed, so nothing else may land on
        it — two in a cell print as one unreadable shape."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err), self.assertRaises(SystemExit):
            self.sheet([{"type": "resistor", "ref": "-R1", "at": [0, 1]},
                        {"type": "resistor", "ref": "-R2", "at": [0, 1]}])
        self.assertIn("-R2", err.getvalue())
        self.assertIn("-R1", err.getvalue())

    def test_the_layout_check_reads_the_symbol_sheet_back_clean(self):
        ctx, _r, _l, _m = self.sheet(
            [{"type": "earth", "ref": "-W1", "at": [0, 1]}])
        found = layout_check.check_sheet(
            ctx.render(), ctx.sheet_area, 1.0, blocks=list(ctx.blocks),
            furniture=list(ctx.furniture),
            labels=list(getattr(ctx, "_own_labels", [])),
            ink_area=getattr(ctx, "_ink_area", None))
        self.assertEqual(layout_check.faults(found), [])


if __name__ == "__main__":
    unittest.main()
