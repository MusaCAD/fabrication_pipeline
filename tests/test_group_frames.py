# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Issue #92: a group frame that read as a control wire, a thin wire that
turned in a heavy wire's corner, and a matrix's row names on their
wires — three faults a sheet carried past every check."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))

import diagram                     # noqa: E402
import layout_check as lc          # noqa: E402
import musa_writer as mw           # noqa: E402
import symbols as sym              # noqa: E402


def U(mm):
    return float(mm)


def sheet(recs=()) -> str:
    return "\n".join(["MUSACAD 14", "UNITS mm", "CURRENT 0", "LTSCALE 1",
                      "LAYER 255 255 255 0 25 1 0 0 0",
                      mw.dimstyle(3.0, 2.5)] + list(recs) + ["END"]) + "\n"


def check(wires, recs=(), units=()):
    return [f for f in lc.check_sheet(
        sheet(recs), (0.0, 0.0, 400.0, 280.0), 1.0,
        wires=list(wires), units=list(units))
        if f["kind"].startswith("wire-")]


class TheFrameHasItsOwnLine(unittest.TestCase):

    def test_no_signal_can_take_its_linetype(self):
        name, _desc, pattern = diagram.GROUP_LINETYPE
        loaded = {v[0] for v in diagram.LOADED_STYLES.values()}
        self.assertNotIn(name, loaded)
        self.assertNotIn(pattern,
                         [v[2] for v in diagram.LOADED_STYLES.values()])
        self.assertNotIn(name.lower(), diagram.LINE_STYLES)
        problems = diagram.signal_problems(
            {"signal_types": [{"id": "x", "name": "X",
                               "style": name.lower()}]}, "sheet")
        self.assertTrue(problems)


class TheFrameKeepsClear(unittest.TestCase):
    UNIT = (100.0, 100.0, 140.0, 140.0)

    def test_with_nothing_beside_it_it_is_where_it_always_was(self):
        rect, problem = diagram.group_frame([self.UNIT], U)
        self.assertIsNone(problem)
        self.assertEqual(rect, (95.0, 95.0, 145.0, 145.0))

    def test_an_edge_on_a_wires_lane_steps_off_it(self):
        lane = [(60.0, 120.0), (95.0, 120.0), (95.0, 130.0), (100.0, 130.0)]
        rect, problem = diagram.group_frame([self.UNIT], U, lines=[lane])
        self.assertIsNone(problem)
        self.assertGreaterEqual(abs(rect[0] - 95.0),
                                diagram.GROUP_CLEAR_MM - 1e-6)
        self.assertEqual(rect[1:], (95.0, 145.0, 145.0))

    def test_a_wire_that_only_crosses_it_moves_nothing(self):
        wire = [(60.0, 120.0), (100.0, 120.0)]
        rect, problem = diagram.group_frame([self.UNIT], U, lines=[wire])
        self.assertIsNone(problem)
        self.assertEqual(rect, (95.0, 95.0, 145.0, 145.0))

    def test_it_keeps_off_a_word_and_another_unit(self):
        word = (93.0, 110.0, 97.0, 114.0)
        other = (143.0, 90.0, 180.0, 150.0)
        rect, problem = diagram.group_frame([self.UNIT], U, words=[word],
                                            units=[other])
        self.assertIsNone(problem)
        self.assertFalse(word[0] < rect[0] < word[2])
        self.assertLessEqual(rect[2], other[0])

    def test_an_edge_with_nowhere_to_go_is_named(self):
        lanes = [[(x, 90.0), (x, 150.0)] for x in
                 [75.0 + 1.5 * k for k in range(17)]]
        _rect, problem = diagram.group_frame([self.UNIT], U, lines=lanes)
        self.assertIn("left edge", problem)
        self.assertIn("wire", problem)

    def test_the_check_reads_a_frame_along_a_wire(self):
        frame = ("the group frame 'CUBICLE'",
                 [(95.0, 95.0), (145.0, 95.0), (145.0, 145.0),
                  (95.0, 145.0), (95.0, 95.0)], ())
        wire = ("a.X1 -> b.X1", [(60.0, 110.0), (95.7, 110.0),
                                 (95.7, 130.0), (100.0, 130.0)],
                ("a.X1", "b.X1"))
        found = check([wire, frame])
        self.assertEqual([f["kind"] for f in found], ["wire-on-wire"])
        self.assertIn("CUBICLE", found[0]["what"])


class TwoWiresNeverShareACorner(unittest.TestCase):
    # the issue's own geometry: the thin wire runs along y = 50 and turns
    # at x = 80; the heavy one comes down x = 80 and turns onto y = 50
    THIN = [(40.0, 50.0), (80.0, 50.0), (80.0, 20.0), (120.0, 20.0)]
    HEAVY = [(40.0, 90.0), (80.0, 90.0), (80.0, 50.0), (120.0, 50.0)]

    def test_the_corner_is_found_both_ways_round(self):
        self.assertEqual(diagram.bends_on(self.THIN, self.HEAVY, 1.0),
                         [(80.0, 50.0)])
        self.assertEqual(diagram.bends_on(self.HEAVY, self.THIN, 1.0),
                         [(80.0, 50.0)])

    def test_a_crossing_in_the_middle_of_two_legs_is_not_one(self):
        a = [(0.0, 10.0), (50.0, 10.0)]
        b = [(25.0, -20.0), (25.0, 40.0), (60.0, 40.0)]
        self.assertEqual(diagram.bends_on(a, b, 1.5), [])
        self.assertEqual(diagram.bends_on(b, a, 1.5), [])

    def test_the_router_counts_it_as_wrong(self):
        hard, _crossed = diagram.route_faults(
            self.THIN, [], [], [self.HEAVY], 1.5, 0.6)
        self.assertGreater(hard, 0)

    def test_the_check_reports_it(self):
        found = check([("p.T -> l.T", self.THIN, ("p.T", "l.T")),
                       ("p.O -> l.O", self.HEAVY, ("p.O", "l.O"))])
        self.assertEqual([f["kind"] for f in found], ["wire-corner-on-wire"])
        self.assertIn("p.T -> l.T", found[0]["what"])
        self.assertIn("p.O -> l.O", found[0]["what"])

    def test_wires_that_share_a_terminal_may_meet(self):
        self.assertEqual(
            check([("p.T -> l.T", self.THIN, ("p.T", "l.T")),
                   ("p.O -> l.T", self.HEAVY, ("p.O", "l.T"))]), [])

    def test_a_routed_sheet_has_none(self):
        """The thin wire is routed past the heavy one's corner."""
        runs = [((40.0, 90.0), (1.0, 0.0), (120.0, 50.0), (-1.0, 0.0)),
                ((40.0, 50.0), (1.0, 0.0), (120.0, 20.0), (-1.0, 0.0))]
        lanes = {0: 80.0, 1: 80.0}
        routed, stuck = diagram.route_wires(
            runs, 5.0, lanes, [{"a", "b"}, {"c", "d"}], [], [], [], U)
        self.assertEqual(stuck, [])
        self.assertEqual(diagram.bends_on(routed[0], routed[1], 1.5), [])
        self.assertEqual(diagram.bends_on(routed[1], routed[0], 1.5), [])


class AMatrixNameKeepsOffItsWire(unittest.TestCase):

    def test_every_name_clears_a_heavy_wire(self):
        rows, cols = ["CH1", "CH2", "QTY"], ["HI", "LO", "GUARD 1"]
        for deg in (0, 90, 180, 270):
            built = sym.build({"type": "matrix", "rows": rows, "cols": cols,
                               "orientation": deg}, sym.M_MM)
            inks = {t: mw.mtext_ink((x, y), [t], h, attach=at, rotation=r)
                    for x, y, t, h, at, r in built["texts"]}
            for port, (px, py) in built["ports"].items():
                dx, dy = built["dirs"][port]
                wire = [((px, py), (px + 40.0 * dx, py + 40.0 * dy))]
                for name, ink in inks.items():
                    # half a 0.6 mm line, and the clearance a word keeps
                    self.assertFalse(
                        diagram.segs_hit_rect(
                            wire, ink, 0.3 + lc.WIRE_TEXT_MM),
                        f"{name} on the wire to {port} at {deg}")

    def test_the_check_reads_a_name_resting_on_a_wire(self):
        name = mw.mtext((100.0, 50.1), "CH1", 2.25, attach=8)
        wire = ("a.1 -> k.row:CH1", [(60.0, 50.0), (101.0, 50.0)],
                ("a.1", "k.row:CH1"))
        self.assertEqual([f["kind"] for f in check([wire], [name])],
                         ["wire-through-text"])
        clear = mw.mtext((100.0, 51.25), "CH1", 2.25, attach=8)
        self.assertEqual(check([wire], [clear]), [])


class TheSampleComesOut(unittest.TestCase):

    def test_frames_corners_and_names(self):
        import sample_group_frames as s
        import sample_wire_lanes as base
        with tempfile.TemporaryDirectory() as d:
            info = s.build(Path(d))
            values, faults = base.check(info)
            text = info["musa"].read_text()
        self.assertEqual(info["layout"]["faults"], [])
        self.assertEqual((values, faults), ([], []))
        self.assertIn(diagram.GROUP_LINETYPE[0], text)
        names = [w[0] for w in info["ctx"]._wires]
        self.assertTrue(any("CONTROL CUBICLE" in n for n in names))


if __name__ == "__main__":
    unittest.main()
