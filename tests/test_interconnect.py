# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Units with connectors, terminal names and pin-to-pin wires (issue #70).

Run with:  python3 -m unittest discover -s tests -v

A block diagram says which unit talks to which. An INTERCONNECTION
diagram (IEC 61082-1) says which TERMINAL talks to which terminal, and
that is what somebody with a crimp tool in their hand actually needs: a
unit carries its reference designation, each of its connectors carries
its own designation and its ways, every terminal used is named beside
its connection point, and each wire runs from one named terminal to
another.

What is tested here:
  * a connector is normalised once and the rest of the engine reads it
    there (ways from the names, a default side, no silent surprises);
  * a unit with connectors is as big as its own connectors and names
    need, and one WITHOUT them is the uniform box it has always been,
    to the byte — boxes of different sizes read as a hierarchy nobody
    stated, so only a block that has to break that rule does;
  * a terminal is a POINT on the unit's outline, and a wire leaves it
    square to the unit, so every leg is horizontal or vertical and a
    crossing is visible as a crossing;
  * a dot goes where wires JOIN and nowhere else (IS 12032 / IEC 617
    03-02-01) — that convention is the whole reason a crossing can be
    read;
  * a wire ACROSS a unit is a fault naming it, since it reads as a
    connection to that unit;
  * the value check claims every designation and terminal name — the
    manifest IS the drawing, so a dropped name could be found nowhere
    else — and the lock refuses a wire whose end names nothing.

The sheet used end to end is samples/sample_interconnect.py's: three
units, five connectors, thirty terminals and twelve wires on A3
landscape, which is issue #70's own "done when".
"""

import sys
import math
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "samples"))

import diagram                     # noqa: E402
import draw                        # noqa: E402
import layout_check                # noqa: E402
import manifest as manifest_mod    # noqa: E402
import musa_writer as mw           # noqa: E402
import verify                      # noqa: E402


def one(**over):
    """A unit with one four-way connector on its right."""
    b = {"id": "head", "label": ["SENSOR HEAD", "-B1"],
         "ports": [{"ref": "-X1", "side": "right", "ways": 4,
                    "terminals": ["1", "2", "3", "4"]}]}
    b.update(over)
    return b


def spec(**over):
    s = {"kind": "diagram", "drg_no": "RES-TEST-WIRE",
         "description": "TEST INTERCONNECTION",
         "blocks": [one(at=[0, 0]),
                    {"id": "box", "at": [0, 1], "label": ["JUNCTION BOX"],
                     "ports": [{"ref": "-X2", "side": "left", "ways": 4,
                                "terminals": ["1", "2", "3", "4"]}]}],
         "wires": [{"from": "head.-X1.1", "to": "box.-X2.1",
                    "label": "CH1+"}]}
    s.update(over)
    return s


UNIT = lambda v: v          # noqa: E731  — one sheet unit is one mm here


# ----------------------------------------------- what a connector states

class TheConnectorsOfAUnitTest(unittest.TestCase):
    def test_a_block_with_none_has_none(self):
        self.assertEqual(diagram.ports({"id": "x"}), [])

    def test_the_ways_and_the_names_come_back_in_order(self):
        p, = diagram.ports(one())
        self.assertEqual(p["ref"], "-X1")
        self.assertEqual(p["ways"], 4)
        self.assertEqual(p["terminals"], ["1", "2", "3", "4"])

    def test_a_connector_that_states_only_names_has_that_many_ways(self):
        # the shortest thing anybody can state is the list of terminals
        p, = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1", "terminals": ["L", "N", "PE"]}]})
        self.assertEqual(p["ways"], 3)

    def test_a_connector_with_more_ways_than_names_keeps_the_ways(self):
        """A drawing names the terminals it USES; the others are still
        drawn, because the connector really has them."""
        p, = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1", "ways": 6, "terminals": ["L", "N"]}]})
        self.assertEqual(p["ways"], 6)
        self.assertEqual(p["terminals"], ["L", "N", "", "", "", ""])

    def test_the_default_side_is_the_right(self):
        p, = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1", "ways": 2}]})
        self.assertEqual(p["side"], "right")


# -------------------------------------------- how much room it asks for

class HowMuchRoomItAsksForTest(unittest.TestCase):
    def test_a_way_every_pitch_with_an_end_at_each_end(self):
        p, = diagram.ports(one())
        self.assertAlmostEqual(
            diagram.port_len(p, UNIT),
            2 * diagram.PORT_END_MM + 3 * diagram.PORT_PITCH_MM)

    def test_a_one_way_connector_is_just_its_two_ends(self):
        p, = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1", "ways": 1}]})
        self.assertAlmostEqual(diagram.port_len(p, UNIT),
                               2 * diagram.PORT_END_MM)

    def test_the_span_keeps_a_band_for_the_designation(self):
        p, = diagram.ports(one())
        self.assertGreater(diagram.port_span(p, UNIT),
                           diagram.port_len(p, UNIT))

    def test_the_depth_carries_the_longest_terminal_name(self):
        short, = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1", "terminals": ["1"]}]})
        long, = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1", "terminals": ["SCREEN"]}]})
        self.assertGreater(diagram.port_depth(long, UNIT),
                           diagram.port_depth(short, UNIT))

    def test_a_connector_with_no_names_asks_for_no_name_column(self):
        p, = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1", "ways": 3}]})
        self.assertAlmostEqual(diagram.port_depth(p, UNIT),
                               diagram.PORT_DEPTH_MM)

    def test_a_top_connectors_band_is_as_wide_as_its_designation(self):
        """Down a side the designation prints ABOVE the box and one
        line's height is all it needs. ALONG the top it prints BESIDE
        the box, so what it needs there is its own WIDTH — given a
        line's height, "-X4" overran its band and printed on the unit's
        corner, against the designation of the connector down that
        side."""
        short = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1", "side": "top", "ways": 2}]})[0]
        long = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1234567", "side": "top", "ways": 2}]})[0]
        self.assertGreater(diagram.port_band(long, UNIT),
                           diagram.port_band(short, UNIT))
        self.assertGreaterEqual(
            diagram.port_band(long, UNIT),
            mw.text_w("-X1234567", diagram.PORT_REF_MM))

    def test_down_a_side_it_is_a_line_of_text_however_long_the_name(self):
        a = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1", "side": "left", "ways": 2}]})[0]
        b = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1234567", "side": "left", "ways": 2}]})[0]
        self.assertAlmostEqual(diagram.port_band(a, UNIT),
                               diagram.port_band(b, UNIT))

    def test_a_connector_with_no_designation_asks_for_no_band(self):
        p, = diagram.ports({"id": "x", "ports": [{"ways": 2}]})
        self.assertAlmostEqual(diagram.port_band(p, UNIT), 0.0)

    def test_two_connectors_on_one_side_stack_along_it(self):
        ps = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1", "side": "left", "ways": 4},
            {"ref": "-X2", "side": "left", "ways": 4}]})
        _deep, run = diagram._side_needs(ps, UNIT)
        one_ = diagram.port_span(ps[0], UNIT)
        self.assertAlmostEqual(run["left"],
                               2 * one_ + diagram.PORT_GAP_MM)
        self.assertAlmostEqual(run["right"], 0.0)

    def test_two_on_opposite_sides_do_not(self):
        ps = diagram.ports({"id": "x", "ports": [
            {"ref": "-X1", "side": "left", "ways": 4},
            {"ref": "-X2", "side": "right", "ways": 4}]})
        _deep, run = diagram._side_needs(ps, UNIT)
        self.assertAlmostEqual(run["left"], run["right"])


class HowBigTheUnitIsTest(unittest.TestCase):
    def test_a_block_with_no_ports_is_the_box_it_always_was(self):
        """Boxes of different sizes read as a hierarchy the manifest
        never stated, so only a block that HAS to break that rule does."""
        plain = {"id": "x", "label": ["A LABEL"]}
        w, h = diagram.block_size(plain, UNIT)
        self.assertAlmostEqual(w, diagram.MIN_BOX_W_MM)
        self.assertGreater(h, 0.0)

    def test_a_unit_with_connectors_is_wider_by_what_they_reach(self):
        plain = {"id": "head", "label": ["SENSOR HEAD", "-B1"]}
        pw, _ph = diagram.block_size(plain, UNIT)
        w, _h = diagram.block_size(one(), UNIT)
        self.assertGreater(w, pw)

    def test_a_connector_down_one_side_makes_the_unit_tall_enough(self):
        _w, h = diagram.block_size(one(), UNIT)
        p, = diagram.ports(one())
        self.assertGreaterEqual(h, diagram.port_span(p, UNIT))

    def test_a_fourteen_way_connector_asks_for_more_than_a_four_way(self):
        big = one(ports=[{"ref": "-X1", "side": "left", "ways": 14,
                          "terminals": [str(i) for i in range(1, 15)]}])
        self.assertGreater(diagram.block_size(big, UNIT)[1],
                           diagram.block_size(one(), UNIT)[1])

    def test_the_designation_keeps_clear_of_the_units_own_corner(self):
        """On the outline the connector's own designation and the unit's
        corner read as one mark."""
        b = one(ports=[{"ref": "-X1", "side": "top", "ways": 4,
                        "terminals": ["1", "2", "3", "4"]}])
        p, = diagram.ports(b)
        self.assertGreater(diagram.block_size(b, UNIT)[0],
                           diagram.port_span(p, UNIT))


class TheGridStillReadsAsOneTest(unittest.TestCase):
    """A unit with connectors has to break the one-size rule — a 14-way
    connector cannot be fitted into the box a two-line label needs — but
    nothing else may: boxes of different sizes read as a hierarchy the
    manifest never stated."""

    MIXED = [{"id": "a", "at": [0, 0], "label": ["ONE"]},
             {"id": "b", "at": [0, 1], "label": ["A MUCH LONGER LABEL"]},
             one(at=[0, 2], ports=[{"ref": "-X1", "side": "left",
                                    "ways": 14}])]
    AREA = (0.0, 0.0, 400.0, 200.0)

    def rects(self):
        rects, problem = diagram.lay_grid(self.MIXED, self.AREA, UNIT)
        self.assertIsNone(problem)
        return rects

    def size(self, r):
        return (round(r[2] - r[0], 6), round(r[3] - r[1], 6))

    def test_the_boxes_with_no_connectors_are_still_one_size(self):
        r = self.rects()
        self.assertEqual(self.size(r["a"]), self.size(r["b"]))

    def test_the_unit_with_a_connector_is_as_tall_as_its_connector(self):
        r = self.rects()
        self.assertGreater(self.size(r["head"])[1], self.size(r["a"])[1])

    def test_the_cell_grew_to_hold_it(self):
        w, h = diagram.box_size(self.MIXED, UNIT)
        self.assertGreaterEqual(h, diagram.block_size(self.MIXED[2],
                                                      UNIT)[1])

    def test_a_plain_box_is_not_resized_by_the_units_beside_it(self):
        """Its size is what its OWN label needs: a unit's long label and
        its terminal names are not the measure of every other box on
        the sheet."""
        plain = [b for b in self.MIXED if not diagram.ports(b)]
        alone, _p = diagram.lay_grid(plain, self.AREA, UNIT)
        with_unit = self.rects()
        self.assertEqual(self.size(alone["a"]), self.size(with_unit["a"]))

    def test_a_diagram_with_no_connectors_fills_its_cells_as_before(self):
        plain = [b for b in self.MIXED if not diagram.ports(b)]
        rects, _p = diagram.lay_grid(plain, self.AREA, UNIT)
        geom, _p = diagram.grid_geom(plain, self.AREA, UNIT)
        for bid, r in rects.items():
            cell = diagram.cell_rect(geom, *geom["places"][bid])
            self.assertEqual(self.size(r), self.size(cell))


class WhereTheUnitsOwnLabelGoesTest(unittest.TestCase):
    RECT = (0.0, 0.0, 80.0, 60.0)

    def test_with_no_ports_it_is_the_box_itself(self):
        self.assertEqual(
            diagram.label_rect({"id": "x"}, self.RECT, UNIT), self.RECT)

    def test_a_connector_down_the_right_takes_room_from_the_right(self):
        r = diagram.label_rect(one(), self.RECT, UNIT)
        self.assertEqual(r[0], self.RECT[0])
        self.assertLess(r[2], self.RECT[2])

    def test_and_the_label_is_centred_in_what_is_left(self):
        """Centred on the OUTLINE it runs into the terminal names."""
        r = diagram.label_rect(one(), self.RECT, UNIT)
        self.assertLess((r[0] + r[2]) / 2.0,
                        (self.RECT[0] + self.RECT[2]) / 2.0)


# ------------------------------------------------ where the terminals are

class WhereTheTerminalsAreTest(unittest.TestCase):
    RECT = (0.0, 0.0, 80.0, 60.0)

    def geom(self, block):
        return diagram.port_geom(block, self.RECT, UNIT)

    def test_every_way_is_a_point_on_the_units_outline(self):
        g, = self.geom(one())
        self.assertEqual(len(g["points"]), 4)
        for x, _y in g["points"]:
            self.assertAlmostEqual(x, self.RECT[2])

    def test_the_ways_are_a_pitch_apart_and_in_order(self):
        g, = self.geom(one())
        ys = [y for _x, y in g["points"]]
        self.assertEqual(ys, sorted(ys, reverse=True))
        for a, b in zip(ys, ys[1:]):
            self.assertAlmostEqual(a - b, diagram.PORT_PITCH_MM)

    def test_a_wire_leaves_it_square_to_the_unit(self):
        for side, want in (("right", (1.0, 0.0)), ("left", (-1.0, 0.0)),
                           ("top", (0.0, 1.0)), ("bottom", (0.0, -1.0))):
            g, = self.geom(one(ports=[{"ref": "-X1", "side": side,
                                       "ways": 2}]))
            self.assertEqual(g["dir"], want, side)

    def test_the_connector_box_is_drawn_inside_the_outline(self):
        g, = self.geom(one())
        self.assertGreaterEqual(g["box"][0], self.RECT[0])
        self.assertLessEqual(g["box"][2], self.RECT[2])
        self.assertGreaterEqual(g["box"][1], self.RECT[1])
        self.assertLessEqual(g["box"][3], self.RECT[3])

    def test_the_terminal_names_read_inside_the_unit(self):
        """Outside they would stand in the very lane the wires leave
        by."""
        g, = self.geom(one())
        for (x, _y), _att, _rot in g["names"]:
            self.assertLess(x, self.RECT[2])

    def test_one_connector_sits_in_the_middle_of_its_side(self):
        g, = self.geom(one())
        ys = [y for _x, y in g["points"]]
        mid = (self.RECT[1] + self.RECT[3]) / 2.0
        self.assertAlmostEqual((max(ys) + min(ys)) / 2.0, mid, delta=4.0)

    def test_two_on_one_side_do_not_overlap(self):
        a, b = self.geom(one(ports=[
            {"ref": "-X1", "side": "left", "ways": 3},
            {"ref": "-X2", "side": "left", "ways": 3}]))
        self.assertTrue(a["box"][1] >= b["box"][3]
                        or b["box"][1] >= a["box"][3],
                        (a["box"], b["box"]))

    def test_two_on_opposite_sides_are_on_opposite_sides(self):
        a, b = self.geom(one(ports=[
            {"ref": "-X2", "side": "left", "ways": 4},
            {"ref": "-X3", "side": "right", "ways": 4}]))
        self.assertAlmostEqual(a["points"][0][0], self.RECT[0])
        self.assertAlmostEqual(b["points"][0][0], self.RECT[2])

    def test_a_terminal_is_named_connector_dot_terminal(self):
        pts = diagram.terminal_points(one(), self.RECT, UNIT)
        self.assertEqual(sorted(pts), ["-X1.1", "-X1.2", "-X1.3", "-X1.4"])

    def test_an_unnamed_way_is_no_terminal_a_wire_can_reach(self):
        pts = diagram.terminal_points(
            one(ports=[{"ref": "-X1", "ways": 4, "terminals": ["L", "N"]}]),
            self.RECT, UNIT)
        self.assertEqual(sorted(pts), ["-X1.L", "-X1.N"])


# ------------------------------------------------------- how a wire runs

class HowAWireRunsTest(unittest.TestCase):
    def legs(self, pts):
        return list(zip(pts, pts[1:]))

    def orthogonal(self, pts):
        return all(abs(p[0] - q[0]) < 1e-9 or abs(p[1] - q[1]) < 1e-9
                   for p, q in self.legs(pts))

    def test_every_leg_is_horizontal_or_vertical(self):
        pts = diagram.wire_route((0.0, 0.0), (1.0, 0.0),
                                 (50.0, 30.0), (-1.0, 0.0), 5.0)
        self.assertTrue(self.orthogonal(pts), pts)

    def test_it_starts_and_ends_on_its_own_terminals(self):
        a, b = (0.0, 0.0), (50.0, 30.0)
        pts = diagram.wire_route(a, (1.0, 0.0), b, (-1.0, 0.0), 5.0)
        self.assertEqual((pts[0], pts[-1]), (a, b))

    def test_it_leaves_square_to_the_unit_and_so_does_the_other_end(self):
        """A wire on an interconnection diagram leaves its terminal
        square to the unit, never diagonally off it."""
        pts = diagram.wire_route((0.0, 0.0), (1.0, 0.0),
                                 (50.0, 30.0), (-1.0, 0.0), 5.0)
        self.assertAlmostEqual(pts[1][1], pts[0][1])     # straight out
        self.assertGreaterEqual(pts[1][0] - pts[0][0], 5.0)
        self.assertAlmostEqual(pts[-2][1], pts[-1][1])   # straight in
        self.assertGreaterEqual(pts[-1][0] - pts[-2][0], 5.0)

    def test_it_never_turns_before_it_has_cleared_the_stub(self):
        """With the far terminal standing BEHIND the near one, the one
        corner lands behind the stub: the wire turned at the outline,
        among the neighbouring terminals. It takes the far end's own
        stub lane instead — one corner more, square at both ends."""
        pts = diagram.wire_route((0.0, 0.0), (1.0, 0.0),
                                 (4.0, 30.0), (0.0, 1.0), 5.0)
        self.assertTrue(self.orthogonal(pts), pts)
        self.assertEqual(pts[1], (5.0, 0.0), pts)
        self.assertEqual((pts[0], pts[-1]), ((0.0, 0.0), (4.0, 30.0)))

    def test_nor_does_it_leave_the_wrong_way(self):
        """A right-hand connector's wire going LEFT reads as a wire
        leaving the wrong unit."""
        pts = diagram.wire_route((0.0, 0.0), (1.0, 0.0),
                                 (-20.0, 30.0), (0.0, 1.0), 5.0)
        self.assertGreaterEqual(pts[1][0], pts[0][0])
        self.assertTrue(self.orthogonal(pts), pts)

    def test_two_terminals_facing_each_other_share_one_lane(self):
        """Both leave on the same axis, so the wire turns half way
        between them and every such wire turns in the same lane."""
        pts = diagram.wire_route((0.0, 0.0), (1.0, 0.0),
                                 (50.0, 30.0), (-1.0, 0.0), 5.0)
        lane = {p[0] for p in pts[1:-1]}
        self.assertEqual(len(lane), 1)
        self.assertAlmostEqual(lane.pop(), (5.0 + 45.0) / 2.0)

    def test_a_straight_run_is_one_segment(self):
        pts = diagram.wire_route((0.0, 0.0), (1.0, 0.0),
                                 (50.0, 0.0), (-1.0, 0.0), 5.0)
        self.assertEqual(pts, [(0.0, 0.0), (50.0, 0.0)])

    def test_a_terminal_on_a_side_and_one_on_a_top_take_one_corner(self):
        """Different axes, so there is one corner and no lane — every
        leg still horizontal or vertical."""
        pts = diagram.wire_route((0.0, 0.0), (1.0, 0.0),
                                 (50.0, 30.0), (0.0, 1.0), 5.0)
        self.assertTrue(self.orthogonal(pts), pts)
        self.assertEqual(len(pts), 3, pts)

    def test_two_vertical_terminals_share_a_horizontal_lane(self):
        pts = diagram.wire_route((0.0, 0.0), (0.0, -1.0),
                                 (30.0, 40.0), (0.0, 1.0), 5.0)
        self.assertTrue(self.orthogonal(pts), pts)
        lane = {p[1] for p in pts[1:-1]}
        self.assertEqual(len(lane), 1)


class AWireAcrossAUnitTest(unittest.TestCase):
    """A wire over a unit reads as a connection to it, and names a signal
    that unit has not got."""

    RECTS = {"middle": (20.0, 0.0, 40.0, 20.0)}

    def test_a_wire_straight_through_one_is_named(self):
        pts = [(0.0, 10.0), (60.0, 10.0)]
        self.assertEqual(diagram.wire_crosses(pts, self.RECTS), ["middle"])

    def test_one_that_goes_round_is_not(self):
        pts = [(0.0, 10.0), (0.0, 30.0), (60.0, 30.0), (60.0, 10.0)]
        self.assertEqual(diagram.wire_crosses(pts, self.RECTS), [])

    def test_a_wire_grazing_an_edge_is_not_running_through_it(self):
        pts = [(0.0, 20.0), (60.0, 20.0)]
        self.assertEqual(diagram.wire_crosses(pts, self.RECTS), [])

    def test_a_vertical_one_is_caught_too(self):
        pts = [(30.0, -10.0), (30.0, 40.0)]
        self.assertEqual(diagram.wire_crosses(pts, self.RECTS), ["middle"])


class WhereTheDotsGoTest(unittest.TestCase):
    """IS 12032 / IEC 617 03-02-01: a dot is a CONNECTION of conductors.
    Wires that merely cross carry none, and that is exactly what makes a
    crossing readable as a crossing."""

    def test_two_wires_off_one_terminal_get_a_dot(self):
        a = [(0.0, 0.0), (10.0, 0.0)]
        b = [(0.0, 0.0), (0.0, 10.0)]
        self.assertEqual(diagram.junctions([a, b]), [(0.0, 0.0)])

    def test_two_wires_that_merely_cross_get_none(self):
        a = [(-10.0, 0.0), (10.0, 0.0)]
        b = [(0.0, -10.0), (0.0, 10.0)]
        self.assertEqual(diagram.junctions([a, b]), [])

    def test_one_ending_on_anothers_run_gets_one(self):
        a = [(-10.0, 0.0), (10.0, 0.0)]
        b = [(0.0, 0.0), (0.0, 10.0)]
        self.assertEqual(diagram.junctions([a, b]), [(0.0, 0.0)])

    def test_a_lone_wire_gets_none(self):
        self.assertEqual(diagram.junctions([[(0.0, 0.0), (10.0, 0.0)]]), [])

    def test_a_wires_own_corner_is_not_a_junction(self):
        a = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]
        self.assertEqual(diagram.junctions([a]), [])


# ---------------------------------------------- what the sheet must print

class WhatTheSheetMustPrintTest(unittest.TestCase):
    def test_every_designation_and_terminal_name_is_claimed(self):
        said = diagram.claims(spec())
        self.assertIn("-X1", said)
        self.assertIn("-X2", said)
        self.assertEqual(said.count("1"), 2)      # one on each unit

    def test_a_wires_label_is_claimed(self):
        self.assertIn("CH1+", diagram.claims(spec()))

    def test_an_unnamed_way_claims_nothing(self):
        s = spec(blocks=[one(at=[0, 0], ports=[
            {"ref": "-X1", "ways": 4, "terminals": ["L"]}])], wires=[])
        said = diagram.claims(s)
        self.assertIn("L", said)
        self.assertNotIn("", said)

    def test_a_block_with_no_ports_claims_what_it_always_did(self):
        plain = {"kind": "diagram", "drg_no": "X", "description": "Y",
                 "blocks": [{"id": "a", "label": ["ONE"]}]}
        self.assertEqual(diagram.claims(plain), ["ONE"])


# -------------------------------------------------- what the lock refuses

class WhatTheLockRefusesTest(unittest.TestCase):
    def probs(self, **over):
        return diagram.problems({"diagram_sheets": [spec(**over)]})

    def test_a_good_sheet_has_no_problems(self):
        self.assertEqual(self.probs(), [])

    def test_a_connector_with_no_designation_is_refused(self):
        said = " ".join(self.probs(blocks=[one(at=[0, 0], ports=[
            {"ways": 4, "terminals": ["1"]}])], wires=[]))
        self.assertIn('states no "ref"', said)

    def test_two_connectors_of_one_name_are_refused(self):
        said = " ".join(self.probs(blocks=[one(at=[0, 0], ports=[
            {"ref": "-X1", "ways": 2}, {"ref": "-X1", "ways": 2}])],
            wires=[]))
        self.assertIn("named twice", said)

    def test_an_unknown_side_is_refused(self):
        said = " ".join(self.probs(blocks=[one(at=[0, 0], ports=[
            {"ref": "-X1", "side": "front", "ways": 2}])], wires=[]))
        self.assertIn('"side": "front"', said)

    def test_a_connector_with_nothing_on_it_is_refused(self):
        said = " ".join(self.probs(blocks=[one(at=[0, 0], ports=[
            {"ref": "-X1"}])], wires=[]))
        self.assertIn("neither", said)

    def test_one_terminal_named_twice_is_refused(self):
        said = " ".join(self.probs(blocks=[one(at=[0, 0], ports=[
            {"ref": "-X1", "terminals": ["1", "1"]}])], wires=[]))
        self.assertIn("one terminal twice", said)

    def test_a_dot_in_a_name_is_refused_because_a_wire_reads_it_back(self):
        for ports, where in (
                ([{"ref": "-X.1", "ways": 2}], "connector"),
                ([{"ref": "-X1", "terminals": ["1.1"]}], "terminal")):
            said = " ".join(self.probs(
                blocks=[one(at=[0, 0], ports=ports)], wires=[]))
            self.assertIn("dot", said, where)

    def test_a_dot_in_a_ported_blocks_own_id_is_refused(self):
        said = " ".join(self.probs(
            blocks=[one(at=[0, 0], id="a.b")], wires=[]))
        self.assertIn("dot in its id", said)

    def test_a_wire_naming_no_terminal_is_refused(self):
        said = " ".join(self.probs(wires=[
            {"from": "head.-X1.9", "to": "box.-X2.1"}]))
        self.assertIn('"head.-X1.9"', said)
        self.assertIn("no terminal", said)

    def test_a_wire_may_name_a_whole_block(self):
        self.assertEqual(
            self.probs(wires=[{"from": "head", "to": "box"}]), [])

    def test_a_wire_to_itself_is_refused(self):
        said = " ".join(self.probs(wires=[
            {"from": "head.-X1.1", "to": "head.-X1.1"}]))
        self.assertIn("to itself", said)

    def test_an_unknown_arrow_kind_is_refused(self):
        said = " ".join(self.probs(wires=[
            {"from": "head.-X1.1", "to": "box.-X2.1", "arrow": "fat"}]))
        self.assertIn('"arrow": "fat"', said)

    def test_the_lock_itself_calls_it(self):
        src = (ROOT / "src" / "manifest.py").read_text()
        self.assertIn("diagram.problems(m)", src)


# ----------------------------------------------- a wire across a unit

class TheSheetSaysSoTest(unittest.TestCase):
    """A wire drawn over a unit reads as a connection to it, and names a
    signal that unit has not got. The engine reports it with the wire,
    the unit and the levers — it is a fault, not a silence."""

    SPEC = {"kind": "diagram", "drg_no": "RES-TEST-CROSS",
            "description": "TEST", "blocks": [
                {"id": "a", "at": [0, 0], "label": ["LEFT"], "ports": [
                    {"ref": "-X1", "side": "right", "terminals": ["1"]}]},
                {"id": "mid", "at": [0, 1], "label": ["MIDDLE"]},
                {"id": "c", "at": [0, 2], "label": ["RIGHT"], "ports": [
                    {"ref": "-X1", "side": "left", "terminals": ["1"]}]}],
            "wires": [{"from": "a.-X1.1", "to": "c.-X1.1"}]}

    def manifest(self, spec):
        return {"locked": True, "project": "TEST", "drg_no_prefix": "RES",
                "rev": "00", "model_dir": "/test", "assembly_file": "",
                "parts": [], "assembly_sheet": {"enabled": False},
                "diagram_sheets": [spec]}

    def build(self, spec):
        _ctx, _r, lay, _meta = draw.build_diagram_sheet(
            self.manifest(spec), spec)
        return lay

    # a wire drawn INTO a block runs to its centre and is not re-routed
    # (issue #82), so this one still has to cross the unit in between
    INTO = dict(SPEC, wires=[{"from": "a.-X1.1", "to": "c"}])

    def test_the_fault_names_the_wire_the_unit_and_the_levers(self):
        said = " ".join(self.build(self.INTO).get("faults") or [])
        self.assertIn("a.-X1.1 -> c", said)
        self.assertIn("'mid'", said)
        self.assertIn("reads as a connection", said)
        self.assertIn("another order", said)

    def test_a_wire_between_terminals_is_taken_round_the_unit(self):
        """Issue #82: a planned route across a unit takes another lane —
        round the unit, square at both terminals — rather than being
        drawn across it and reported."""
        ctx, _r, lay, _m = draw.build_diagram_sheet(
            self.manifest(self.SPEC), self.SPEC)
        self.assertEqual(lay.get("faults") or [], [])
        (_n, pts, _e), = ctx._wires
        mid = dict((u, r) for u, r, _k in ctx._units)["mid"]
        self.assertEqual(diagram.wire_crosses(pts, {"mid": mid}), [])

    def test_a_wire_between_neighbours_is_no_fault(self):
        spec = dict(self.SPEC, blocks=self.SPEC["blocks"][:1] + [
            dict(self.SPEC["blocks"][2], at=[0, 1])])
        self.assertEqual(self.build(spec).get("faults") or [], [])

    def test_the_sheet_is_still_drawn_so_the_reader_can_see_why(self):
        self.assertEqual(self.build(self.INTO)["unresolved"], [])


# ------------------------------------------------------ the finished sheet

class TheFinishedSheetTest(unittest.TestCase):
    """The sample, built through the real builder and read back: issue
    #70's own "done when" — three units, one of them with a 14-way
    connector, one with two 4-way ones, and twelve pin-to-pin wires."""

    @classmethod
    def setUpClass(cls):
        import sample_interconnect
        cls.sample = sample_interconnect
        cls.tmp = TemporaryDirectory()
        cls.info = sample_interconnect.build(Path(cls.tmp.name))
        cls.text = cls.info["musa"].read_text()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_it_is_drawn_on_a3_landscape(self):
        self.assertEqual((self.info["paper"], self.info["orientation"]),
                         ("A3", "landscape"))

    def test_it_carries_what_the_manifest_stated(self):
        rep = self.info["report"]
        self.assertEqual(rep["blocks"], 3)
        self.assertEqual(rep["ports"], 5)
        self.assertEqual(rep["terminals"], 30)
        self.assertEqual(rep["wires"], 12)

    def test_nothing_was_left_unplaced(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])

    def test_no_wire_runs_across_a_unit(self):
        self.assertEqual(self.info["layout"].get("faults") or [], [])

    def test_every_designation_and_terminal_name_prints(self):
        values, _faults = self.sample.check(self.info)
        self.assertEqual(values, [], verify.report(values))

    def test_the_layout_check_finds_nothing(self):
        _values, faults = self.sample.check(self.info)
        self.assertEqual(faults, [], layout_check.report(faults))

    def test_the_fourteen_way_connector_is_really_drawn(self):
        printed = verify.printed_texts(self.text)
        for name in ("-X1", "-X2", "-X3", "-X4", "14", "13"):
            self.assertIn(name, printed, name)

    def test_the_wires_are_drawn_as_lines(self):
        self.assertGreaterEqual(self.text.count("\nLINE"), 12)

    def test_a_dot_marks_where_two_wires_share_a_terminal(self):
        """The screen and the protective earth land on ONE earth
        terminal, which is ordinary practice: the sheet carries that one
        connection dot and no other (IS 12032 03-02-01)."""
        self.assertEqual(self.text.count("SOLID"), 1)

# ------------------------------------------------------- a lane of its own

class ALaneOfItsOwnTest(unittest.TestCase):
    """Two terminals facing each other are joined through a lane between
    them, and ONE lane for a whole bundle draws their legs on top of each
    other. Two wires drawn over each other cannot be followed at all —
    worse than a crossing, which at least reads as one."""

    def bundle(self, pairs):
        """Wires from a right-facing connector at x=0 to a left-facing
        one at x=100, each stated as (source y, target y)."""
        return [((0.0, ay), (1.0, 0.0), (100.0, by), (-1.0, 0.0))
                for ay, by in pairs]

    def routes(self, pairs, stub=5.0):
        ends = self.bundle(pairs)
        lanes = diagram.lane_plan(ends, stub)
        return [diagram.wire_route(*e, stub, lane=lanes.get(i))
                for i, e in enumerate(ends)], lanes

    def test_a_straight_wire_asks_for_no_lane(self):
        self.assertEqual(diagram.lane_plan(self.bundle([(10.0, 10.0)]),
                                           5.0), {})

    def test_every_jogging_wire_gets_its_own(self):
        _r, lanes = self.routes([(10.0, 40.0), (20.0, 50.0), (30.0, 60.0)])
        self.assertEqual(len(set(lanes.values())), 3)

    def test_the_lanes_stand_between_the_two_stubs(self):
        _r, lanes = self.routes([(10.0, 40.0), (20.0, 50.0)])
        for x in lanes.values():
            self.assertTrue(5.0 < x < 95.0, x)

    def test_no_two_of_them_are_drawn_over_each_other(self):
        routes, _l = self.routes([(10.0, 40.0), (20.0, 50.0), (30.0, 60.0),
                                  (40.0, 70.0)])
        for i, one in enumerate(routes):
            for other in routes[i + 1:]:
                for p, q in zip(one, one[1:]):
                    for r, t in zip(other, other[1:]):
                        self.assertFalse(
                            self.along(p, q, r, t), (one, other))

    def along(self, p, q, r, t, tol=1e-9):
        """Two legs lying on one another, which is what one lane for a
        whole bundle produced."""
        if abs(p[0] - q[0]) > tol or abs(r[0] - t[0]) > tol:
            return False
        if abs(p[0] - r[0]) > tol:
            return False
        a0, a1 = sorted((p[1], q[1]))
        b0, b1 = sorted((r[1], t[1]))
        return min(a1, b1) - max(a0, b0) > tol

    def test_a_bundle_climbing_together_crosses_nowhere(self):
        """Pin to pin, every wire shifted by the same step: the fan has
        to come out clean."""
        routes, _l = self.routes([(10.0, 40.0), (20.0, 50.0), (30.0, 60.0),
                                  (40.0, 70.0)])
        self.assertEqual(diagram.crossings(routes), 0)

    def test_and_so_does_one_falling_together(self):
        routes, _l = self.routes([(40.0, 10.0), (50.0, 20.0), (60.0, 30.0),
                                  (70.0, 40.0)])
        self.assertEqual(diagram.crossings(routes), 0)

    def test_wires_that_truly_cross_still_do(self):
        """The order of the two ends is reversed, so no arrangement of
        lanes can avoid it — and the sheet shows it as a crossing."""
        routes, _l = self.routes([(10.0, 60.0), (20.0, 40.0)])
        self.assertGreater(diagram.crossings(routes), 0)

    def test_a_wire_with_a_corner_of_its_own_is_left_alone(self):
        ends = [((0.0, 0.0), (1.0, 0.0), (50.0, 30.0), (0.0, 1.0))]
        self.assertEqual(diagram.lane_plan(ends, 5.0), {})

    def test_wires_between_other_units_are_a_bundle_of_their_own(self):
        ends = (self.bundle([(10.0, 40.0)])
                + [((200.0, 10.0), (1.0, 0.0), (300.0, 40.0), (-1.0, 0.0))])
        lanes = diagram.lane_plan(ends, 5.0)
        self.assertEqual(len(lanes), 2)
        self.assertGreater(abs(lanes[0] - lanes[1]), 100.0)

    def test_a_lane_changes_nothing_for_a_wire_that_asked_for_none(self):
        plain = diagram.wire_route((0.0, 0.0), (1.0, 0.0),
                                   (50.0, 30.0), (-1.0, 0.0), 5.0)
        self.assertEqual(
            diagram.wire_route((0.0, 0.0), (1.0, 0.0), (50.0, 30.0),
                               (-1.0, 0.0), 5.0, lane=None), plain)


class CountingWhatCrossesTest(unittest.TestCase):
    def test_a_crossing_counts(self):
        self.assertEqual(diagram.crossings(
            [[(-1.0, 0.0), (1.0, 0.0)], [(0.0, -1.0), (0.0, 1.0)]]), 1)

    def test_meeting_at_an_end_does_not(self):
        self.assertEqual(diagram.crossings(
            [[(0.0, 0.0), (1.0, 0.0)], [(0.0, 0.0), (0.0, 1.0)]]), 0)

    def test_two_parallel_wires_do_not(self):
        self.assertEqual(diagram.crossings(
            [[(0.0, 0.0), (1.0, 0.0)], [(0.0, 5.0), (1.0, 5.0)]]), 0)

    def test_one_drawn_along_another_counts(self):
        self.assertEqual(diagram.crossings(
            [[(0.0, 0.0), (10.0, 0.0)], [(5.0, 0.0), (15.0, 0.0)]]), 1)


# -------------------------------------------- a label turned on its side

class ATurnedLabelTest(unittest.TestCase):
    """A terminal name on a top or bottom connector reads UP the sheet.
    Its ink was claimed as though it lay across the sheet, so nothing
    placed afterwards knew where the words really were."""

    def test_a_turned_labels_ink_is_turned_with_it(self):
        flat = mw.mtext_ink((0.0, 0.0), ["TERMINAL"], 2.5, attach=0)
        up = mw.mtext_ink((0.0, 0.0), ["TERMINAL"], 2.5, attach=0,
                          rotation=math.pi / 2)
        self.assertAlmostEqual(flat[2] - flat[0], up[3] - up[1], places=6)
        self.assertAlmostEqual(flat[3] - flat[1], up[2] - up[0], places=6)

    def test_an_unturned_one_is_what_it_always_was(self):
        self.assertEqual(mw.mtext_ink((3.0, 4.0), ["AB"], 2.0, attach=4),
                         mw.mtext_ink((3.0, 4.0), ["AB"], 2.0, attach=4,
                                      rotation=0.0))

    def test_it_turns_about_the_anchor_mtext_turns_about(self):
        """core/text/mtext.cpp to_world takes the attachment offset
        first and turns the result about `pos` — so the turned ink is
        the flat ink turned about that same point."""
        pos = (10.0, 10.0)
        flat = mw.mtext_ink(pos, ["TERM"], 2.0, attach=3)
        up = mw.mtext_ink(pos, ["TERM"], 2.0, attach=3,
                          rotation=math.pi / 2)
        turned = [(pos[0] - (y - pos[1]), pos[1] + (x - pos[0]))
                  for x in (flat[0], flat[2]) for y in (flat[1], flat[3])]
        for got, want in zip(up, (min(p[0] for p in turned),
                                  min(p[1] for p in turned),
                                  max(p[0] for p in turned),
                                  max(p[1] for p in turned))):
            self.assertAlmostEqual(got, want, places=6)


if __name__ == "__main__":
    unittest.main()
