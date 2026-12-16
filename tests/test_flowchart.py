# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Flow-chart shapes on a diagram sheet (issue #74, ISO 5807).

Run with:  python3 -m unittest discover -s tests -v

A procedure drawn as a flow chart says what KIND of step each box is by
its SHAPE, and a reader of flow charts reads the shape before the
words. A diagram sheet had uniform rectangles and arrows on a grid: a
decision could not be drawn as a decision, its branches could not be
labelled as outcomes, and start and stop could not be shown at all.

What is tested here:
  * a block's `shape` is `process` (the default, the box every block has
    always been, to the byte), `terminator`, `decision` or `io`;
  * the symbol is sized from its own LABEL — a rhombus inscribed in a
    box has half its width and half its height, so a decision asking
    the same question needs twice the box — and the grid is still one
    cell for every block;
  * a flow line meets the SYMBOL and not the box round it: a rhombus's
    four side mid-points are its own vertices, and a parallelogram's
    sloping sides are met half a lean in while its top and bottom are
    met on the column's own centre line, square;
  * a connector out of a decision carries an `outcome` placed at the
    BRANCH, where it says which way the reader goes — out in the middle
    of a run it reads as the name of the line, which is what a
    connector's `label` is;
  * a block's `step` number stands beside its own symbol and is claimed
    like every other annotation; one with nowhere clear to stand is a
    fault naming the block;
  * the sheet's `flow` is `right` (every diagram drawn before this) or
    `down`, which is how a procedure is read;
  * the value check claims every step number and outcome — the manifest
    IS the drawing;
  * the lock refuses an unknown shape, a flow-chart symbol with
    connectors on it, an unknown flow, and an outcome on a line that
    does not leave a decision.

The sheet used end to end is samples/sample_flowchart.py's: an
eleven-symbol incoming-inspection procedure with one decision and both
branches on A3 portrait, which is issue #74's own "done when".
"""

import math
import sys
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "samples"))

import diagram                     # noqa: E402
import draw                        # noqa: E402
import layout_check                # noqa: E402
import musa_writer as mw           # noqa: E402
import verify                      # noqa: E402

UNIT = lambda v: v          # noqa: E731  — one sheet unit is one mm here

BOX = (0.0, 0.0, 40.0, 20.0)


def spec(**over):
    out = {"kind": "diagram", "drg_no": "RES-TEST-FLOW",
           "description": "TEST SHEET",
           "flow": "down",
           "blocks": [
               {"id": "start", "shape": "terminator", "label": ["BEGIN"]},
               {"id": "step", "shape": "process", "step": "1",
                "label": ["DO THE WORK"]},
               {"id": "ask", "shape": "decision", "label": ["GOOD?"]},
               {"id": "out", "shape": "io", "label": ["RECORD IT"]}],
           "connectors": [
               {"from": "start", "to": "step"},
               {"from": "step", "to": "ask"},
               {"from": "ask", "to": "out", "outcome": "YES"}]}
    out.update(over)
    return out


# ---------------------------------------------------- what shape it is

class WhatShapeItIsTest(unittest.TestCase):

    def test_a_block_that_says_nothing_is_a_process(self):
        self.assertEqual(diagram.shape_of({"id": "a"}), "process")

    def test_and_one_that_says_so_is_what_it_says(self):
        for want in diagram.SHAPES:
            self.assertEqual(diagram.shape_of({"shape": want}), want)


# ------------------------------------------------- how big the symbol is

class HowBigTheSymbolIsTest(unittest.TestCase):
    """The symbol is sized from its own label, not the other way round."""

    def test_a_process_is_its_label(self):
        self.assertEqual(diagram.shape_outer("process", 30.0, 10.0),
                         (30.0, 10.0))

    def test_a_rhombus_asking_the_same_question_is_twice_the_box(self):
        self.assertEqual(diagram.shape_outer("decision", 30.0, 10.0),
                         (60.0, 20.0))

    def test_a_terminator_adds_an_end_each_side(self):
        self.assertEqual(diagram.shape_outer("terminator", 30.0, 10.0),
                         (40.0, 10.0))

    def test_and_a_parallelogram_adds_its_lean_twice(self):
        w, h = diagram.shape_outer("io", 30.0, 10.0)
        self.assertAlmostEqual(w, 30.0 + 2 * diagram.IO_SLANT_FRAC * 10.0)
        self.assertEqual(h, 10.0)

    def test_the_inner_rect_is_what_the_shape_leaves(self):
        self.assertEqual(diagram.shape_inner("process", BOX), BOX)
        self.assertEqual(diagram.shape_inner("decision", BOX),
                         (10.0, 5.0, 30.0, 15.0))
        self.assertEqual(diagram.shape_inner("terminator", BOX),
                         (10.0, 0.0, 30.0, 20.0))
        s = diagram.IO_SLANT_FRAC * 20.0
        self.assertEqual(diagram.shape_inner("io", BOX),
                         (s, 0.0, 40.0 - s, 20.0))

    def test_outer_and_inner_are_each_other_round(self):
        """What is sized from a label holds that label."""
        for shape in diagram.SHAPES:
            w, h = diagram.shape_outer(shape, 30.0, 10.0)
            inner = diagram.shape_inner(shape, (0.0, 0.0, w, h))
            self.assertAlmostEqual(inner[2] - inner[0], 30.0, places=6,
                                   msg=shape)
            self.assertGreaterEqual(inner[3] - inner[1], 10.0 - 1e-6, shape)


# ------------------------------------------- the cell every block shares

class TheCellEveryBlockSharesTest(unittest.TestCase):

    def size(self, blocks):
        return diagram.plain_size(blocks, UNIT)

    def test_a_sheet_of_rectangles_is_the_sheet_it_always_was(self):
        """Byte for byte: the widest label and the deepest."""
        blocks = [{"id": "a", "label": ["ONE LINE"]},
                  {"id": "b", "label": ["TWO", "LINES"]}]
        h = UNIT(diagram.BOX_TEXT_MM)
        pad = UNIT(diagram.BOX_PAD_MM)
        pitch = h * mw.MTEXT_LINE_SPACING
        want = (max(mw.text_w("ONE LINE", h) + 2 * pad,
                    UNIT(diagram.MIN_BOX_W_MM)),
                max(2 * pitch + 2 * pad, 2 * pitch))
        got = self.size(blocks)
        self.assertAlmostEqual(got[0], want[0])
        self.assertAlmostEqual(got[1], want[1])

    def test_a_decision_grows_the_cell_for_the_lot(self):
        plain = [{"id": "a", "label": ["GOOD?"]}]
        asked = [{"id": "a", "shape": "decision", "label": ["GOOD?"]}]
        self.assertGreater(self.size(asked)[1], self.size(plain)[1])

    def test_the_cell_is_one_size_whatever_the_shapes(self):
        blocks = [{"id": "a", "shape": s, "label": ["WORD"]}
                  for s in diagram.SHAPES]
        w, h = self.size(blocks)
        for b in blocks:
            bw, bh = self.size([b])
            self.assertLessEqual(bw, w + 1e-9, b["shape"])
            self.assertLessEqual(bh, h + 1e-9, b["shape"])

    def test_the_label_is_centred_in_what_the_shape_leaves(self):
        got = diagram.label_rect({"id": "a", "shape": "decision"}, BOX, UNIT)
        self.assertEqual(got, diagram.shape_inner("decision", BOX))

    def test_and_a_plain_block_keeps_the_whole_box(self):
        self.assertEqual(diagram.label_rect({"id": "a"}, BOX, UNIT), BOX)


# -------------------------------------------- where a flow line meets it

class WhereAFlowLineMeetsItTest(unittest.TestCase):

    def test_a_rhombus_is_met_at_its_own_vertices(self):
        """The side mid-points of the box ARE the rhombus's corners."""
        for side, want in (("left", (0.0, 10.0)), ("right", (40.0, 10.0)),
                           ("top", (20.0, 20.0)), ("bottom", (20.0, 0.0))):
            self.assertEqual(diagram.shape_edge("decision", BOX, side), want)

    def test_a_process_and_a_terminator_are_met_where_they_were(self):
        for shape in ("process", "terminator"):
            for side in ("left", "right", "top", "bottom"):
                self.assertEqual(diagram.shape_edge(shape, BOX, side),
                                 diagram._edge_point(BOX, side), shape)

    def test_a_parallelograms_sloping_sides_lean_with_it(self):
        s = diagram.IO_SLANT_FRAC * 20.0 / 2.0
        self.assertEqual(diagram.shape_edge("io", BOX, "left"), (s, 10.0))
        self.assertEqual(diagram.shape_edge("io", BOX, "right"),
                         (40.0 - s, 10.0))

    def test_but_its_top_and_bottom_are_met_square(self):
        """A flow line running down the column meets the straight edges
        on the box's own centre line — leaning those would draw every
        vertical arrow on the sheet as a slope."""
        self.assertEqual(diagram.shape_edge("io", BOX, "top"), (20.0, 20.0))
        self.assertEqual(diagram.shape_edge("io", BOX, "bottom"),
                         (20.0, 0.0))

    def test_a_route_down_a_column_is_vertical_whatever_the_shapes(self):
        a = (0.0, 40.0, 40.0, 60.0)
        b = (0.0, 0.0, 40.0, 20.0)
        for sa in diagram.SHAPES:
            for sb in diagram.SHAPES:
                pts = diagram.route(a, b, shapes=(sa, sb))
                self.assertEqual(len(pts), 2, (sa, sb))
                self.assertAlmostEqual(pts[0][0], pts[1][0], msg=f"{sa}/{sb}")

    def test_a_route_across_a_row_leaves_a_lean_on_its_slope(self):
        """The sloping side is where the symbol really is."""
        a, b = (0.0, 0.0, 40.0, 20.0), (80.0, 0.0, 120.0, 20.0)
        s = diagram.IO_SLANT_FRAC * 20.0 / 2.0
        pts = diagram.route(a, b, shapes=("io", "process"))
        self.assertAlmostEqual(pts[0][0], 40.0 - s)
        self.assertAlmostEqual(pts[-1][0], 80.0)

    def test_and_so_does_an_elbow(self):
        a, b = (0.0, 40.0, 40.0, 60.0), (80.0, 0.0, 120.0, 20.0)
        s = diagram.IO_SLANT_FRAC * 20.0 / 2.0
        pts = diagram.route(a, b, shapes=("io", "io"))
        self.assertAlmostEqual(pts[0][0], 40.0 - s)
        self.assertAlmostEqual(pts[-1][0], 100.0)   # square into the top

    def test_a_route_that_states_no_shapes_is_the_route_it_always_was(self):
        a, b = (0.0, 40.0, 40.0, 60.0), (80.0, 0.0, 120.0, 20.0)
        self.assertEqual(diagram.route(a, b),
                         diagram.route(a, b, shapes=("process", "process")))


# ---------------------------------------------------- the sheet's flow

class TheSheetsFlowTest(unittest.TestCase):

    BLOCKS = [{"id": "a"}, {"id": "b"}, {"id": "c", "flow": 4},
              {"id": "d", "at": [2, 2]}]

    def test_left_to_right_is_what_it_always_was(self):
        got = diagram.grid_places(self.BLOCKS)
        self.assertEqual(got["a"], (0, 0))
        self.assertEqual(got["b"], (0, 1))
        self.assertEqual(got["c"], (0, 3))
        self.assertEqual(got["d"], (2, 2))

    def test_and_stays_so_when_nothing_is_said(self):
        self.assertEqual(diagram.grid_places(self.BLOCKS),
                         diagram.grid_places(self.BLOCKS, "right"))

    def test_down_runs_the_flow_top_to_bottom(self):
        got = diagram.grid_places(self.BLOCKS, "down")
        self.assertEqual(got["a"], (0, 0))
        self.assertEqual(got["b"], (1, 0))
        self.assertEqual(got["c"], (3, 0))
        self.assertEqual(got["d"], (2, 2))

    def test_an_at_is_an_at_whichever_way_the_flow_runs(self):
        self.assertEqual(diagram.grid_places(self.BLOCKS, "down")["d"],
                         diagram.grid_places(self.BLOCKS, "right")["d"])


# ------------------------------------------------- the ink of the symbol

class TheInkOfTheSymbolTest(unittest.TestCase):

    def kinds(self, shape):
        out = {}
        for rec in draw.diagram_shape_ink(shape, BOX):
            out[rec.split()[0]] = out.get(rec.split()[0], 0) + 1
        return out

    def test_a_process_is_the_box_it_always_was(self):
        recs = draw.diagram_shape_ink("process", BOX)
        self.assertEqual(recs, [mw.polyline(
            [(0.0, 0.0), (40.0, 0.0), (40.0, 20.0), (0.0, 20.0)],
            closed=True, props=mw.P)])

    def test_a_decision_is_a_closed_rhombus(self):
        recs = draw.diagram_shape_ink("decision", BOX)
        self.assertEqual(recs, [mw.polyline(
            [(0.0, 10.0), (20.0, 0.0), (40.0, 10.0), (20.0, 20.0)],
            closed=True, props=mw.P)])

    def test_a_terminator_has_two_straights_and_two_ends(self):
        self.assertEqual(self.kinds("terminator"), {"LINE": 2, "ARC": 2})

    def test_and_its_ends_are_half_its_own_height(self):
        for rec in draw.diagram_shape_ink("terminator", BOX):
            if rec.startswith("ARC"):
                self.assertAlmostEqual(float(rec.split()[3]), 10.0)

    def test_a_parallelogram_leans_one_way(self):
        recs = draw.diagram_shape_ink("io", BOX)
        self.assertEqual(len(recs), 1)
        bits = recs[0].split()
        xs = [float(bits[3 + 2 * i]) for i in range(4)]
        ys = [float(bits[4 + 2 * i]) for i in range(4)]
        low = [x for x, y in zip(xs, ys) if y < 10.0]
        high = [x for x, y in zip(xs, ys) if y > 10.0]
        self.assertLess(min(low), min(high))     # the top is further right
        self.assertLess(max(low), max(high))


# ---------------------------------------------------- on the sheet itself

class OnTheSheetItselfTest(unittest.TestCase):

    def sheet(self, **over):
        spec_ = spec(**over)
        m = {"locked": True, "project": "TEST", "drg_no_prefix": "RES",
             "rev": "00", "model_dir": "/test", "assembly_file": "",
             "parts": [], "assembly_sheet": {"enabled": False},
             "diagram_sheets": [spec_]}
        ctx, _r, lay, meta = draw.build_diagram_sheet(m, spec_)
        return ctx, ctx.render(), lay, meta

    def test_the_sheet_reports_what_it_drew(self):
        _ctx, _t, _lay, meta = self.sheet()
        self.assertEqual(meta["blocks"], 4)
        self.assertEqual(meta["steps"], 1)
        self.assertEqual(meta["outcomes"], 1)

    def test_a_sheet_with_no_steps_or_outcomes_reports_none(self):
        _ctx, _t, _lay, meta = self.sheet(
            blocks=[{"id": "a", "label": ["ONE"]},
                    {"id": "b", "label": ["TWO"]}],
            connectors=[{"from": "a", "to": "b"}])
        self.assertEqual(meta["steps"], 0)
        self.assertEqual(meta["outcomes"], 0)

    def test_every_shape_is_really_drawn(self):
        _ctx, text, _lay, _meta = self.sheet()
        self.assertEqual(sum(1 for ln in text.splitlines()
                             if ln.startswith("ARC")), 2)   # one terminator

    def test_the_step_number_and_the_outcome_print(self):
        _ctx, text, _lay, _meta = self.sheet()
        printed = verify.printed_texts(text)
        self.assertIn("1", printed)
        self.assertIn("YES", printed)

    def at(self, text, recs):
        """Where a label of this text was put."""
        rec = next(r for r in recs
                   if r.startswith("MTEXT") and r.split("\n")[1] == text)
        return (float(rec.split()[1]), float(rec.split()[2]))

    def test_the_outcome_stands_at_the_branch(self):
        """Beside the line where it LEAVES the question — out in the
        middle of the run it reads as the name of the line, which is
        what a connector's own label is."""
        ctx, _t, _lay, _meta = self.sheet()
        yes = self.at("YES", ctx.entities)
        ask = self.at("GOOD?", ctx.entities)
        out = self.at("RECORD IT", ctx.entities)
        near = math.hypot(yes[0] - ask[0], yes[1] - ask[1])
        far = math.hypot(yes[0] - out[0], yes[1] - out[1])
        self.assertLess(near, far)

    def bare(self):
        """A context and an empty layout, as the builder makes them."""
        spec_ = spec()
        m = {"locked": True, "project": "TEST", "drg_no_prefix": "RES",
             "rev": "00", "model_dir": "/test", "assembly_file": "",
             "parts": [], "assembly_sheet": {"enabled": False},
             "diagram_sheets": [spec_]}
        sheet = dict(spec_, scale="1:1", scale_label="NTS")
        ctx = draw.sheet_context(m, sheet, 1, 1)
        return ctx, draw.Layout(ctx)

    def test_a_step_number_claims_its_own_ink(self):
        """Nothing else may land on it."""
        ctx, layout = self.bare()
        a = ctx.draw_area
        rect = (a[0] + 60.0, a[1] + 60.0, a[0] + 100.0, a[1] + 80.0)
        one, _p = draw.diagram_step_number(
            ctx, layout, {"id": "a", "step": "7"}, rect)
        two, _p = draw.diagram_step_number(
            ctx, layout, {"id": "b", "step": "8"}, rect)
        self.assertTrue(one and two)
        self.assertNotEqual(one[0].split()[1:3], two[0].split()[1:3])

    def test_an_outcome_claims_its_own_ink_too(self):
        ctx, layout = self.bare()
        a = ctx.draw_area
        pts = [(a[0] + 60.0, a[1] + 120.0), (a[0] + 60.0, a[1] + 60.0)]
        one, _p = draw.diagram_outcome_label(
            ctx, layout, {"from": "x", "to": "y", "outcome": "YES"}, pts)
        two, _p = draw.diagram_outcome_label(
            ctx, layout, {"from": "x", "to": "z", "outcome": "YES"}, pts)
        self.assertTrue(one and two)
        self.assertNotEqual(one[0].split()[1:3], two[0].split()[1:3])

    def test_the_outcome_is_placed_off_the_FIRST_leg(self):
        """Which is the branch; the last leg is where the line arrives."""
        ctx, layout = self.bare()
        a = ctx.draw_area
        pts = [(a[0] + 40.0, a[1] + 140.0), (a[0] + 40.0, a[1] + 40.0),
               (a[0] + 140.0, a[1] + 40.0)]
        recs, _p = draw.diagram_outcome_label(
            ctx, layout, {"from": "x", "to": "y", "outcome": "NO"}, pts)
        y = float(recs[0].split()[2])
        self.assertGreater(y, a[1] + 60.0)      # up on the first leg

    def test_a_flow_down_stacks_the_blocks_in_one_column(self):
        ctx, _t, _lay, _meta = self.sheet()
        at = [self.at(t, ctx.entities)
              for t in ("BEGIN", "DO THE WORK", "GOOD?", "RECORD IT")]
        self.assertEqual(len({round(x, 6) for x, _y in at}), 1)
        self.assertEqual([y for _x, y in at],
                         sorted((y for _x, y in at), reverse=True))

    def test_and_the_flow_it_always_had_runs_them_across(self):
        ctx, _t, _lay, _meta = self.sheet(flow="right")
        at = [self.at(t, ctx.entities)
              for t in ("BEGIN", "DO THE WORK", "GOOD?", "RECORD IT")]
        self.assertEqual(len({round(y, 6) for _x, y in at}), 1)
        self.assertEqual([x for x, _y in at], sorted(x for x, _y in at))

    def quad(self, recs):
        """Every closed four-point outline on the sheet, as points."""
        out = []
        for r in recs:
            bits = r.split()
            if not r.startswith("POLYLINE") or int(bits[2]) != 4:
                continue
            out.append([(float(bits[3 + 2 * i]), float(bits[4 + 2 * i]))
                        for i in range(4)])
        return out

    def test_a_line_into_a_leaning_symbol_lands_on_the_slope(self):
        """The builder has to tell the router what stands at each end:
        a line stopping at the BOX stops short of the parallelogram."""
        ctx, _t, _lay, _meta = self.sheet(
            flow="right",
            blocks=[{"id": "a", "label": ["ONE"]},
                    {"id": "b", "shape": "io", "label": ["TWO"]}],
            connectors=[{"from": "a", "to": "b"}])
        lean = next(q for q in self.quad(ctx.entities)
                    if len({round(x, 6) for x, _y in q}) == 4)
        xs = [x for x, _y in lean]
        ys = [y for _x, y in lean]
        s = diagram.IO_SLANT_FRAC * (max(ys) - min(ys)) / 2.0
        arrow = next(r for r in ctx.entities
                     if r.startswith("POLYLINE")
                     and int(r.split()[2]) == 2
                     and abs(float(r.split()[6])
                             - float(r.split()[4])) < 1e-6
                     and float(r.split()[5]) > float(r.split()[3])
                     and min(ys) < float(r.split()[4]) < max(ys))
        self.assertAlmostEqual(float(arrow.split()[5]), min(xs) + s)

    def nowhere(self, **over):
        err = StringIO()
        with mock.patch.object(sys, "stderr", err):
            try:
                self.sheet(**over)
            except SystemExit:
                return err.getvalue()
        return ""

    def test_an_outcome_with_nowhere_to_stand_fails_the_sheet(self):
        said = self.nowhere(connectors=[
            {"from": "start", "to": "step"},
            {"from": "step", "to": "ask"},
            {"from": "ask", "to": "out",
             "outcome": "A VERY LONG OUTCOME INDEED, FAR TOO LONG"}])
        self.assertIn("outcome", said)
        self.assertIn("bigger paper", said)

    def test_a_step_number_with_nowhere_to_stand_is_a_fault(self):
        """Reported, not drawn over something else."""
        _ctx, _t, lay, _meta = self.sheet(
            blocks=[{"id": "a", "label": ["ONE"],
                     "step": "A STEP NUMBER THIS LONG IS NOT A NUMBER " * 4}],
            connectors=[])
        self.assertTrue(any("step number" in f for f in lay["faults"]),
                        lay["faults"])


# ------------------------------------------ what the sheet must print

class WhatTheSheetMustPrintTest(unittest.TestCase):

    def test_a_step_number_is_claimed(self):
        self.assertIn("1", diagram.claims(spec()))

    def test_an_outcome_is_claimed(self):
        self.assertIn("YES", diagram.claims(spec()))

    def test_a_blank_one_claims_nothing(self):
        got = diagram.claims(spec(
            blocks=[{"id": "a", "label": ["ONE"], "step": "  "}],
            connectors=[]))
        self.assertNotIn("  ", got)

    def test_a_sheet_with_neither_claims_neither(self):
        got = diagram.claims(spec(
            blocks=[{"id": "a", "label": ["ONE"]}], connectors=[]))
        self.assertEqual(got, ["ONE"])


# ------------------------------------------------ what the lock refuses

class WhatTheLockRefusesTest(unittest.TestCase):

    def problems(self, **over):
        return diagram.problems({"diagram_sheets": [spec(**over)]})

    def test_a_good_sheet_is_refused_nothing(self):
        self.assertEqual(self.problems(), [])

    def test_an_unknown_shape(self):
        said = self.problems(blocks=[{"id": "a", "label": ["X"],
                                      "shape": "cloud"}], connectors=[])
        self.assertTrue(any("cloud" in p for p in said), said)

    def test_a_flow_chart_symbol_with_connectors_on_it(self):
        said = self.problems(blocks=[
            {"id": "a", "label": ["X"], "shape": "decision",
             "ports": [{"ref": "-X1", "terminals": ["1"]}]}],
            connectors=[])
        self.assertTrue(any("connectors" in p for p in said), said)

    def test_an_unknown_flow(self):
        said = self.problems(flow="sideways")
        self.assertTrue(any("sideways" in p for p in said), said)

    def test_an_empty_step(self):
        said = self.problems(blocks=[{"id": "a", "label": ["X"],
                                      "step": "   "}], connectors=[])
        self.assertTrue(any("step" in p for p in said), said)

    def test_an_outcome_that_does_not_leave_a_decision(self):
        said = self.problems(connectors=[
            {"from": "start", "to": "step", "outcome": "YES"}])
        self.assertTrue(any("outcome" in p and "decision" in p
                            for p in said), said)

    def test_an_outcome_out_of_a_decision_is_refused_nothing(self):
        self.assertEqual([p for p in self.problems() if "outcome" in p], [])


# ------------------------------------------------- the finished sheet

class TheFinishedSheetTest(unittest.TestCase):
    """The sample, built through the real builder and read back: issue
    #74's own "done when" — about ten steps, one decision, both
    branches, passing both checks."""

    @classmethod
    def setUpClass(cls):
        import sample_flowchart
        cls.sample = sample_flowchart
        cls.tmp = TemporaryDirectory()
        cls.info = sample_flowchart.build(Path(cls.tmp.name))
        cls.text = cls.info["musa"].read_text()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_it_carries_what_the_manifest_stated(self):
        rep = self.info["report"]
        self.assertEqual(rep["blocks"], 11)
        self.assertEqual(rep["connectors"], 10)
        self.assertEqual(rep["steps"], 9)
        self.assertEqual(rep["outcomes"], 2)

    def test_nothing_was_left_unplaced(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])
        self.assertEqual(self.info["layout"].get("faults") or [], [])

    def test_every_label_step_and_outcome_prints(self):
        values, _faults = self.sample.check(self.info)
        self.assertEqual(values, [], verify.report(values))

    def test_the_layout_check_finds_nothing(self):
        _values, faults = self.sample.check(self.info)
        self.assertEqual(faults, [], layout_check.report(faults))

    def test_both_branches_are_drawn_out_of_the_one_decision(self):
        outs = [c for c in self.sample.SPEC["connectors"]
                if c.get("from") == "judge"]
        self.assertEqual(len(outs), 2)
        printed = verify.printed_texts(self.text)
        for c in outs:
            self.assertIn(c["outcome"], printed)

    def test_the_two_terminators_are_drawn_with_their_ends(self):
        self.assertEqual(sum(1 for ln in self.text.splitlines()
                             if ln.startswith("ARC")), 4)

    def test_every_flow_line_down_the_column_is_square(self):
        """A sloping arrow between two boxes of one column reads as a
        line that goes somewhere else."""
        for ln in self.text.splitlines():
            if not ln.startswith("POLYLINE"):
                continue
            bits = ln.split()
            n = int(bits[2])
            if n != 2:
                continue
            x0, y0, x1, y1 = (float(v) for v in bits[3:7])
            self.assertTrue(abs(x1 - x0) < 1e-6 or abs(y1 - y0) < 1e-6,
                            ln[:60])


if __name__ == "__main__":
    unittest.main()
