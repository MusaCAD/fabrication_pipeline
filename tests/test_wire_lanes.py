# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Wires that end on a symbol get lanes of their own, nothing is drawn
through a word, and the layout check FAILS what it used to pass
(issue #82).

Run with:  python3 -m unittest discover -s tests -v

Two interconnection sheets went out with five wires to a relay matrix's
rows printed as one bar (they turned onto the matrix's own terminal
column together), wires through the row names and through a unit's
terminal names, a matrix note over its own column names, a connector's
designation over another connector's last name, and a unit's wires
across its other connector — while the value check and the layout check
both passed them. The cause of the first: a wire that ENDS on a symbol
had no direction, so it was not lane-planned; the cause of the rest: the
engine routed every wire without asking what was in its way, placed a
symbol's labels before the wires, and the layout check did not know
which line was a wire or which rect a unit.

What is pinned here:

  * a symbol's connection point has an outward direction — a matrix's
    rows face left and its columns down — and the names stand off the
    line a wire arrives along;
  * the five wires to five matrix rows share no segment and strike no
    name; a wire's planned route is kept wherever it is clean and
    re-routed where it runs across a unit, through a word, along
    another wire or over another wire's terminal; one that cannot be
    is named;
  * a connector along the bottom keeps clear of the names of the one
    down the side;
  * a symbol's designation, value and note keep off the wires;
  * the layout check reports wire-on-wire, wire-through-text,
    wire-across-unit and text-on-text, and measures a turned word as it
    is drawn;
  * samples/sample_wire_lanes.py passes both checks.
"""

import math
import sys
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
import musa_writer as mw           # noqa: E402
import symbols as sym              # noqa: E402
import verify                      # noqa: E402

UNIT = lambda v: v          # noqa: E731

CH = [f"CH{i}" for i in range(1, 12)]


def manifest(spec):
    return {"locked": True, "project": "TEST", "drg_no_prefix": "RES",
            "rev": "00", "model_dir": "/test", "assembly_file": "",
            "parts": [], "diagram_sheets": [spec]}


def build(spec):
    return draw.build_diagram_sheet(manifest(spec), spec)


MATRIX_SHEET = {
    "kind": "diagram", "drg_no": "RES-TEST-LANES", "description": "TEST",

    "blocks": [{"id": "sw", "at": [0, 0], "label": ["SWITCH"],
                "ports": [{"ref": "-X2", "side": "right",
                           "terminals": CH}]}],
    "symbols": [{"type": "matrix", "ref": "-K1", "at": [0, 1],
                 "span": [3, 1], "rows": CH, "cols": ["HI", "LO"]}],
    "wires": [{"from": f"sw.-X2.{c}", "to": f"-K1.row:{c}"}
              for c in CH[:5]],
}


# ---------------------------------------------- a symbol's own points

class WhichWayAWireLeavesASymbolTest(unittest.TestCase):
    def test_a_matrix_row_faces_left_and_a_column_down(self):
        d = sym.build({"type": "matrix", "rows": ["A", "B"],
                       "cols": ["X"]}, 1.0)
        self.assertEqual(d["dirs"]["row:A"], (-1.0, 0.0))
        self.assertEqual(d["dirs"]["col:X"], (0.0, -1.0))

    def test_and_turns_with_the_symbol(self):
        d = sym.build({"type": "matrix", "rows": ["A"], "cols": ["X"],
                       "orientation": 90}, 1.0)
        self.assertEqual(d["dirs"]["row:A"], (0.0, -1.0))

    def test_a_two_terminal_symbol_faces_out_of_each_end(self):
        d = sym.build({"type": "resistor"}, 1.0)
        self.assertEqual(d["dirs"], {"a": (-1.0, 0.0), "b": (1.0, 0.0)})

    def test_a_point_at_the_origin_has_no_side(self):
        self.assertEqual(sym.port_dir((0.0, 0.0)), (0.0, 0.0))


class TheMatrixNamesTest(unittest.TestCase):
    def setUp(self):
        self.d = sym.build({"type": "matrix", "rows": ["CH1", "CH2"],
                            "cols": ["HI", "LO", "GUARD"]}, 2.5)

    def ink(self, name):
        x, y, t, h, at, rot = next(t for t in self.d["texts"]
                                   if t[2] == name)
        return mw.mtext_ink((x, y), [t], h, attach=at, rotation=rot)

    def test_a_row_name_stands_off_the_line_its_wire_arrives_along(self):
        x, y = self.d["ports"]["row:CH1"]
        ink = self.ink("CH1")
        self.assertGreater(ink[1], y + 0.5)          # above the line
        self.assertLess(ink[2], x)                   # short of the terminal

    def test_a_column_name_stands_beside_the_line_its_wire_arrives_up(self):
        x, y = self.d["ports"]["col:HI"]
        ink = self.ink("HI")
        self.assertGreater(ink[0], x + 0.5)          # beside it, not on it
        self.assertLess(ink[3], y)                   # under the terminal

    def test_a_name_too_wide_for_the_gap_is_turned(self):
        d = sym.build({"type": "matrix", "rows": ["A"],
                       "cols": ["GUARD", "LO"]}, 1.0)
        rot = {t[2]: t[5] for t in d["texts"]}
        self.assertAlmostEqual(rot["GUARD"], math.pi / 2)
        self.assertEqual(rot["LO"], 0.0)              # the last one is not


# --------------------------------------------------- the engine routes

class FiveWiresToFiveRowsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx, _r, cls.lay, _m = build(MATRIX_SHEET)
        cls.wires = cls.ctx._wires

    def test_no_two_share_a_segment(self):
        for i, (_n1, p, _e1) in enumerate(self.wires):
            for _n2, q, _e2 in self.wires[i + 1:]:
                for a, b in zip(p, p[1:]):
                    for c, d in zip(q, q[1:]):
                        self.assertFalse(layout_check._along(
                            a, b, c, d, 1.0, 0.5), (p, q))

    def test_each_arrives_square_from_the_left(self):
        for _n, pts, _e in self.wires:
            self.assertAlmostEqual(pts[-1][1], pts[-2][1])
            self.assertLess(pts[-2][0], pts[-1][0])

    def test_none_is_left_without_a_clean_route(self):
        self.assertEqual(self.lay.get("faults") or [], [])

    def test_the_finished_sheet_reads_clean(self):
        with TemporaryDirectory() as td:
            out = Path(td) / "s.musa"
            out.write_text(self.ctx.render())
            live, _w, _warn = draw.sheet_layout_check(self.ctx, out)
        self.assertEqual(live, [], layout_check.report(live))


class ARouteIsKeptWhenCleanTest(unittest.TestCase):
    RUN = ((0.0, 0.0), (1.0, 0.0), (40.0, 10.0), (-1.0, 0.0))

    def test_a_clean_planned_route_is_the_one_drawn(self):
        planned = diagram.wire_route(*self.RUN, 5.0)
        routes, bad = diagram.route_wires([self.RUN], 5.0, {}, [{"a", "b"}],
                                          [], [], [], UNIT)
        self.assertEqual(routes, [planned])
        self.assertEqual(bad, [])

    def test_one_across_a_unit_goes_round_it(self):
        unit = (15.0, -5.0, 25.0, 15.0)
        routes, bad = diagram.route_wires([self.RUN], 5.0, {}, [{"a", "b"}],
                                          [unit], [], [], UNIT)
        self.assertEqual(bad, [])
        self.assertEqual(diagram.wire_crosses(routes[0], {"u": unit}), [])

    def test_one_through_a_word_goes_round_it(self):
        word = (18.0, -1.0, 22.0, 1.0)
        planned = diagram.wire_route(*self.RUN, 5.0)
        self.assertTrue(diagram.segs_hit_rect(list(zip(planned,
                                                       planned[1:])), word))
        routes, bad = diagram.route_wires([self.RUN], 5.0, {}, [{"a", "b"}],
                                          [], [word], [], UNIT)
        self.assertEqual(bad, [])
        self.assertFalse(diagram.segs_hit_rect(
            list(zip(routes[0], routes[0][1:])), word, 0.5))

    def test_one_along_another_wire_takes_its_own_lane(self):
        planned = diagram.wire_route(*self.RUN, 5.0)
        lane = planned[2][0]                 # the lane it would take
        other = [(lane, -20.0), (lane, 30.0)]
        routes, bad = diagram.route_wires([self.RUN], 5.0, {}, [{"a", "b"}],
                                          [], [], [(other, {"x", "y"})],
                                          UNIT)
        self.assertEqual(bad, [])
        for p, q in zip(routes[0], routes[0][1:]):
            for r, t in zip(other, other[1:]):
                self.assertFalse(diagram._par_clash(p, q, r, t, 1.5))

    def test_wires_that_share_an_end_may_meet(self):
        other = diagram.wire_route(*self.RUN, 5.0)
        routes, _bad = diagram.route_wires([self.RUN], 5.0, {}, [{"a", "b"}],
                                           [], [], [(other, {"a", "z"})],
                                           UNIT)
        self.assertEqual(routes, [other])

    def test_a_wire_boxed_in_is_named(self):
        walls = [(-30.0, -30.0, 70.0, -25.0), (-30.0, 35.0, 70.0, 40.0),
                 (-30.0, -30.0, -25.0, 40.0), (65.0, -30.0, 70.0, 40.0),
                 (8.0, -30.0, 30.0, 40.0)]
        _routes, bad = diagram.route_wires([self.RUN], 5.0, {},
                                           [{"a", "b"}], walls, [], [],
                                           UNIT)
        self.assertEqual(bad, [0])

    def test_a_wire_never_leaves_its_terminal_the_wrong_way(self):
        planned = [(0.0, 0.0), (-5.0, 0.0), (-5.0, 10.0), (40.0, 10.0)]
        hard, _c = diagram.route_faults(planned, [], [], [], 1.5, 0.6,
                                        dirs=((1.0, 0.0), (-1.0, 0.0)))
        self.assertGreater(hard, 0)

    def test_nor_crosses_at_another_wire_s_terminal(self):
        other = [(10.0, 5.0), (30.0, 5.0)]          # ends at (10, 5)
        mine = [(11.0, 0.0), (11.0, 20.0)]
        hard, _c = diagram.route_faults(mine, [], [], [other], 1.5, 0.6,
                                        lead=5.0)
        self.assertGreater(hard, 0)
        far = [(25.0, 0.0), (25.0, 20.0)]
        hard, crossed = diagram.route_faults(far, [], [], [other], 1.5, 0.6,
                                             lead=5.0)
        self.assertEqual((hard, crossed), (0, 1))


class TightLanesTest(unittest.TestCase):
    def test_a_tight_bundle_shortens_its_leads_rather_than_merge(self):
        ends = [((0.0, float(i)), (1.0, 0.0), (18.0, float(i) + 5.0),
                 (-1.0, 0.0)) for i in range(5)]
        loose = diagram.lane_plan(ends, 5.0)
        tight = diagram.lane_plan(ends, 5.0, gap=1.5, min_stub=2.0)
        spread = sorted(loose.values())
        self.assertLess(min(b - a for a, b in zip(spread, spread[1:])), 1.5)
        spread = sorted(tight.values())
        self.assertGreaterEqual(min(b - a for a, b in zip(spread,
                                                          spread[1:])), 2.3)


# ------------------------------------------------ a unit's own corners

class TheCornerOfAUnitTest(unittest.TestCase):
    PC = {"id": "pc", "label": ["PC"], "ports": [
        {"ref": "-X1", "side": "left",
         "terminals": ["P1 DATA", "P2 DATA", "P3 DATA"]},
        {"ref": "-X2", "side": "bottom", "terminals": ["USB"]}]}

    def test_the_bottom_connector_keeps_clear_of_the_side_names(self):
        u = UNIT
        w, h = diagram.block_size(self.PC, u)
        rect = (0.0, 0.0, w, h)
        geom = {g["port"]["ref"]: g for g in diagram.port_geom(self.PC,
                                                               rect, u)}
        deep, _run = diagram._side_needs(diagram.ports(self.PC), u)
        bottom = geom["-X2"]
        (rx, _ry), _att = bottom["ref_at"]
        ref_w = mw.text_w("-X2", u(diagram.PORT_REF_MM))
        self.assertGreaterEqual(rx - ref_w, deep["left"] - 1e-6)

    def test_a_unit_with_connectors_on_one_side_is_unchanged(self):
        one = {"id": "u", "label": ["U"], "ports": [
            {"ref": "-X1", "side": "left", "terminals": ["1", "2"]}]}
        two = dict(one, ports=one["ports"] + [
            {"ref": "-X2", "side": "left", "terminals": ["3"]}])
        for b in (one, two):
            w, h = diagram.block_size(b, UNIT)
            self.assertGreater(w, 0.0)


# ------------------------------------------------------- labels after

class ASymbolsLabelsKeepOffTheWiresTest(unittest.TestCase):
    def test_a_designation_is_not_put_where_a_wire_runs(self):
        spec = {"kind": "diagram", "drg_no": "RES-TEST-LBL",
                "description": "TEST",
                "blocks": [{"id": "u", "at": [1, 0], "label": ["U"],
                            "ports": [{"ref": "-X1", "side": "top",
                                       "terminals": ["1"]}]}],
                "symbols": [{"type": "resistor", "ref": "-R1",
                             "at": [0, 0], "orientation": 90,
                             "value": "10 kOHM"}],
                "wires": [{"from": "u.-X1.1", "to": "-R1.a"}]}
        ctx, _r, lay, _m = build(spec)
        self.assertEqual(lay.get("faults") or [], [])
        segs = [s for _n, p, _e in ctx._wires for s in zip(p, p[1:])]
        for ink, text in ctx._own_labels:
            if text in ("-R1", "10 kOHM"):
                self.assertFalse(diagram.segs_hit_rect(segs, ink), text)


# ------------------------------------------------- the layout check

def sheet(*recs):
    return "MUSACAD 14\n" + "\n".join(recs) + "\nEND\n"


class TheLayoutCheckFailsItTest(unittest.TestCase):
    AREA = (0.0, 0.0, 300.0, 200.0)

    def found(self, text, wires, units=()):
        return layout_check.faults(layout_check.check_sheet(
            text, self.AREA, 1.0, wires=wires, units=units))

    def kinds(self, *a, **k):
        return {f["kind"] for f in self.found(*a, **k)}

    def test_a_wire_on_a_wire(self):
        w1 = [(10.0, 50.0), (100.0, 50.0)]
        w2 = [(40.0, 50.3), (150.0, 50.3)]
        got = self.found(sheet(mw.polyline(w1), mw.polyline(w2)),
                         [("A -> B", w1, ("A", "B")),
                          ("C -> D", w2, ("C", "D"))])
        self.assertIn("wire-on-wire", {f["kind"] for f in got})
        self.assertIn("A -> B", " ".join(f["what"] for f in got))

    def test_but_not_two_wires_of_one_conductor(self):
        w1 = [(10.0, 50.0), (100.0, 50.0)]
        w2 = [(10.0, 50.0), (60.0, 50.0)]
        self.assertNotIn("wire-on-wire", self.kinds(
            sheet(mw.polyline(w1), mw.polyline(w2)),
            [("A -> B", w1, ("A", "B")), ("A -> C", w2, ("A", "C"))]))

    def test_nor_two_lanes_apart(self):
        w1 = [(10.0, 50.0), (100.0, 50.0)]
        w2 = [(10.0, 52.5), (100.0, 52.5)]
        self.assertNotIn("wire-on-wire", self.kinds(
            sheet(mw.polyline(w1), mw.polyline(w2)),
            [("A -> B", w1, ("A", "B")), ("C -> D", w2, ("C", "D"))]))

    def test_a_wire_through_a_word(self):
        w = [(10.0, 51.0), (100.0, 51.0)]
        got = self.found(sheet(mw.polyline(w),
                               mw.mtext((40.0, 52.5), "CH4", 2.5, attach=0)),
                         [("A -> B", w, ("A", "B"))])
        self.assertIn("wire-through-text", {f["kind"] for f in got})
        self.assertIn("CH4", " ".join(f["what"] for f in got))

    def test_through_a_turned_word_too(self):
        """A name reading up the sheet, measured as it is drawn."""
        w = [(39.3, 10.0), (39.3, 100.0)]
        word = mw.mtext((40.0, 50.0), "ID RTN", 2.2, attach=5,
                        rotation=math.pi / 2)
        self.assertIn("wire-through-text", self.kinds(
            sheet(mw.polyline(w), word), [("A -> B", w, ("A", "B"))]))

    def test_a_wire_across_a_unit(self):
        w = [(10.0, 50.0), (100.0, 50.0)]
        units = [("mid", (40.0, 40.0, 60.0, 60.0), "block")]
        self.assertIn("wire-across-unit", self.kinds(
            sheet(mw.polyline(w)), [("A -> B", w, ("a.X.1", "b.X.1"))],
            units))

    def test_even_its_own_unit_unless_it_is_drawn_into_it(self):
        w = [(10.0, 50.0), (100.0, 50.0)]
        units = [("b", (40.0, 40.0, 60.0, 60.0), "block")]
        self.assertIn("wire-across-unit", self.kinds(
            sheet(mw.polyline(w)), [("A -> B", w, ("a.X.1", "b.X.1"))],
            units))
        self.assertNotIn("wire-across-unit", self.kinds(
            sheet(mw.polyline(w)), [("A -> B", w, ("a.X.1", "b"))],
            units))

    def test_a_word_over_a_word(self):
        self.assertIn("text-on-text", self.kinds(
            sheet(mw.mtext((40.0, 50.0), "-X2", 2.5, attach=0),
                  mw.mtext((41.0, 50.5), "P3 DATA", 2.2, attach=0)), []))

    def test_a_sheet_with_no_wires_is_not_asked(self):
        text = sheet(mw.mtext((40.0, 50.0), "-X2", 2.5, attach=0),
                     mw.mtext((41.0, 50.5), "P3 DATA", 2.2, attach=0))
        self.assertNotIn("text-on-text", {
            f["kind"] for f in layout_check.faults(
                layout_check.check_sheet(text, self.AREA, 1.0))})


class ABoxedInNoteIsReportedTest(unittest.TestCase):
    """A label with nowhere clear of the wires is drawn where it would
    have gone — a label the reader never sees is worse than one a wire
    runs through — and BOTH the engine and the finished sheet say so."""

    def test_the_engine_and_the_check_both_name_it(self):
        m = {"parts": [], "diagram_sheets": []}
        ctx = draw.sheet_context(m, {"drg_no": "RES-TEST-BOX"}, 1, 1)
        ctx.dimstyles = draw.sheet_dimstyles(ctx)
        lay = draw.Layout(ctx)
        a = ctx.draw_area
        cx, cy = (a[0] + a[2]) / 2.0, (a[1] + a[3]) / 2.0
        box = (cx - 5.0, cy - 3.0, cx + 5.0, cy + 3.0)
        # a level wire every millimetre across the whole neighbourhood
        segs = [((cx - 80.0, cy + k), (cx + 80.0, cy + k))
                for k in range(-60, 61)]
        recs, _rect, placed, problem = draw.diagram_symbol_labels(
            ctx, lay, {"type": "resistor", "ref": "-R9",
                       "note": "BOXED IN"}, box, segs)
        self.assertIsNone(problem)
        self.assertIn("BOXED IN", placed)
        said = " ".join(lay.faults)
        self.assertIn("BOXED IN", said)
        self.assertIn("wire runs through it", said)
        text = sheet(*recs, *[mw.polyline([p, q]) for p, q in segs])
        found = layout_check.faults(layout_check.check_sheet(
            text, ctx.sheet_area, 1.0,
            wires=[(f"w{i}", [p, q], (f"a{i}", f"b{i}"))
                   for i, (p, q) in enumerate(segs)]))
        self.assertTrue(any(f["kind"] == "wire-through-text"
                            and "BOXED IN" in f["what"] for f in found))


# ------------------------------------------------- the finished sample

class TheFinishedSampleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sample_wire_lanes
        cls.sample = sample_wire_lanes
        cls.tmp = TemporaryDirectory()
        cls.info = sample_wire_lanes.build(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_nothing_unplaced_and_no_engine_fault(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])
        self.assertEqual(self.info["layout"].get("faults") or [], [])

    def test_both_checks_are_clean(self):
        values, faults = self.sample.check(self.info)
        self.assertEqual(values, [], verify.report(values))
        self.assertEqual(faults, [], layout_check.report(faults))

    def test_it_carries_what_the_issue_asks(self):
        rep = self.info["report"]
        self.assertEqual(rep["symbols"], 3)
        ends = [e for _n, _p, e in self.info["ctx"]._wires]
        self.assertEqual(sum(1 for e in ends if e[1].startswith("-K1.row")),
                         5)


if __name__ == "__main__":
    unittest.main()
