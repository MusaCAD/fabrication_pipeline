# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A diagram sheet: boxes, arrows and words with no model behind them
(issue #63).

Run with:  python3 -m unittest discover -s tests -v

A drawing set sometimes has to explain a SYSTEM rather than a part. Every
sheet this pipeline drew was built from an analysed FreeCAD model, so
such a sheet could not be produced through it at all — and a block
diagram drawn anywhere else loses the project's title block, the paper
handling and both checks with it.

What is tested here is that a diagram sheet is a SHEET: it takes the
paper it asks for on that paper's own title block, it is laid out through
the same Layout engine with the same zero-overlap rule, the value check
reads every stated label back off the plotted file, the layout check
reads how it came out — and a diagram that does not fit DIES naming what
did not fit, rather than drawing over the title block.

The sheet used end to end is samples/sample_diagram.py's: five boxes on
a two-row grid, five arrows (one of them an elbow), a group frame, a
ten-step numbered panel and two notes, on A3 landscape.
"""

import json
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
import manifest as manifest_mod    # noqa: E402
import musa_writer as mw           # noqa: E402
import verify                      # noqa: E402


FIVE = [{"id": "a", "at": [0, 0], "label": ["RAW WATER", "SUPPLY"]},
        {"id": "b", "at": [0, 1], "label": ["BAG FILTER"]},
        {"id": "c", "at": [0, 2], "label": ["FEED PUMP"]},
        {"id": "d", "at": [1, 2], "label": ["CONTROL", "PANEL"]}]


def spec(**over):
    s = {"kind": "diagram", "drg_no": "RES-TEST-DIAG",
         "description": "TEST SCHEMATIC",
         "blocks": [dict(b) for b in FIVE],
         "connectors": [{"from": "a", "to": "b", "label": "DN50"},
                        {"from": "b", "to": "c"},
                        {"from": "d", "to": "c", "arrow": "two"}]}
    s.update(over)
    return s


# ------------------------------------------------------------- the grid

class WhereTheBoxesGoTest(unittest.TestCase):
    def test_a_stated_grid_place_is_kept(self):
        places = diagram.grid_places(FIVE)
        self.assertEqual(places["a"], (0, 0))
        self.assertEqual(places["d"], (1, 2))

    def test_a_flow_is_a_left_to_right_row(self):
        places = diagram.grid_places(
            [{"id": "x", "flow": 1}, {"id": "y", "flow": 2},
             {"id": "z", "flow": 3}])
        self.assertEqual([places[k] for k in "xyz"],
                         [(0, 0), (0, 1), (0, 2)])

    def test_a_block_that_states_neither_takes_the_next_free_cell(self):
        # the shortest diagram anybody can state is a list of labels
        places = diagram.grid_places(
            [{"id": "x"}, {"id": "y"}, {"id": "z"}])
        self.assertEqual(sorted(places.values()), [(0, 0), (0, 1), (0, 2)])

    def test_a_stated_place_is_not_taken_by_a_flowing_block(self):
        places = diagram.grid_places(
            [{"id": "pinned", "at": [0, 1]}, {"id": "x"}, {"id": "y"}])
        self.assertEqual(places["pinned"], (0, 1))
        self.assertEqual(len(set(places.values())), 3)

    def test_every_box_is_one_size(self):
        # boxes of different sizes read as a hierarchy nobody stated
        rects, problem = diagram.lay_grid(
            FIVE, (0.0, 0.0, 400.0, 200.0), lambda v: v)
        self.assertIsNone(problem)
        sizes = {(round(r[2] - r[0], 6), round(r[3] - r[1], 6))
                 for r in rects.values()}
        self.assertEqual(len(sizes), 1)

    def test_the_grid_is_centred_in_its_area(self):
        area = (0.0, 0.0, 400.0, 200.0)
        rects, _p = diagram.lay_grid(FIVE, area, lambda v: v)
        left = min(r[0] for r in rects.values())
        right = max(r[2] for r in rects.values())
        self.assertAlmostEqual(left - area[0], area[2] - right, places=6)

    def test_a_grid_that_cannot_fit_names_what_did_not_fit(self):
        # loud, and in millimetres the reader can act on — never drawn
        # over the title block
        blocks = [{"id": str(i), "at": [0, i], "label": ["A VERY LONG "
                                                         "BLOCK LABEL"]}
                  for i in range(8)]
        rects, problem = diagram.lay_grid(
            blocks, (0.0, 0.0, 120.0, 90.0), lambda v: v)
        self.assertIsNone(rects)
        self.assertIn("does not fit", problem)
        self.assertIn("8 x 1 boxes", problem)
        self.assertIn("bigger paper", problem)


# ------------------------------------------ the room outside the boxes

class TheGridKeepsOffTheEdgeTest(unittest.TestCase):
    """A grid that fills its area to the last millimetre puts its
    outermost boxes ON the sheet's own border, where a box has no side
    of its own and a group frame round it has nowhere to go (issue #68).
    The room is taken off the area BEFORE the grid is laid out, and the
    gaps pay for it."""

    AREA = (0.0, 0.0, 275.0, 160.0)
    # four boxes wide enough that the gap comes out under MAX_GAP_MM,
    # which is what used to stretch the grid to the area's own edges
    ROW = [{"id": c, "at": [0, i], "label": ["BAG FILTER F-201",
                                             "50 MICRON"]}
           for i, c in enumerate("abcd")]

    def grid(self, reserve=None, blocks=None, area=None):
        return diagram.lay_grid(blocks or self.ROW, area or self.AREA,
                                lambda v: v, reserve=reserve)

    def test_the_margin_is_room_a_reader_can_see(self):
        """Pinned: a margin of nothing is no margin, and the box is back
        on the border it was taken off."""
        self.assertGreaterEqual(diagram.BOX_MARGIN_MM, 2.0)

    def test_the_gap_really_would_have_filled_the_area(self):
        """Otherwise this test proves nothing: with a gap at the cap the
        grid is narrower than its area whatever the margin does."""
        bw, _bh = diagram.box_size(self.ROW, lambda v: v)
        free = (self.AREA[2] - self.AREA[0] - 4 * bw) / 3.0
        self.assertLess(free, diagram.MAX_GAP_MM)

    def test_no_box_stands_on_the_areas_edge(self):
        rects, problem = self.grid()
        self.assertIsNone(problem)
        self.assertGreaterEqual(min(r[0] for r in rects.values())
                                - self.AREA[0], 2.0)
        self.assertGreaterEqual(self.AREA[2]
                                - max(r[2] for r in rects.values()), 2.0)

    def test_nor_on_the_top_or_the_bottom(self):
        # an area short enough that the vertical gap is under the cap,
        # which is what used to stretch the grid to the area's own edges
        area = (0.0, 0.0, 275.0, 60.0)
        blocks = [{"id": "a", "at": [0, 0]}, {"id": "b", "at": [1, 0]}]
        bw, bh = diagram.box_size(blocks, lambda v: v)
        self.assertLess(area[3] - area[1] - 2 * bh, diagram.MAX_GAP_MM)
        rects, problem = self.grid(blocks=blocks, area=area)
        self.assertIsNone(problem)
        self.assertGreaterEqual(min(r[1] for r in rects.values())
                                - area[1], 2.0)
        self.assertGreaterEqual(area[3]
                                - max(r[3] for r in rects.values()), 2.0)

    def test_the_grid_is_still_centred_in_what_is_left(self):
        rects, _p = self.grid()
        left = min(r[0] for r in rects.values()) - self.AREA[0]
        right = self.AREA[2] - max(r[2] for r in rects.values())
        self.assertAlmostEqual(left, right, places=6)

    def test_a_group_on_an_edge_block_is_given_its_frame_room(self):
        res = diagram.group_reserve(
            self.ROW, [{"blocks": ["a", "b"]}], lambda v: v)
        rects, _p = self.grid(res)
        self.assertGreaterEqual(
            min(r[0] for r in rects.values()) - self.AREA[0],
            diagram.BOX_MARGIN_MM + diagram.GROUP_PAD_MM)

    def test_and_the_frame_then_fits_inside_the_area(self):
        res = diagram.group_reserve(
            self.ROW, [{"blocks": ["a", "b"]}], lambda v: v)
        rects, _p = self.grid(res)
        mine = [rects[i] for i in ("a", "b")]
        self.assertGreaterEqual(min(r[0] for r in mine)
                                - diagram.GROUP_PAD_MM, self.AREA[0])

    def test_a_group_in_the_middle_asks_for_no_SIDE_room(self):
        """Its own row is the only row, so it is the top one and the
        bottom one; left and right are somebody else's columns."""
        res = diagram.group_reserve(
            self.ROW, [{"blocks": ["b", "c"]}], lambda v: v)
        self.assertEqual((res["left"], res["right"]), (0.0, 0.0))

    def test_and_one_walled_in_on_every_side_asks_for_no_room_at_all(self):
        blocks = [{"id": f"{r}{c}", "at": [r, c]}
                  for r in range(3) for c in range(3)]
        res = diagram.group_reserve(blocks, [{"blocks": ["11"]}],
                                    lambda v: v)
        self.assertEqual(set(res.values()), {0.0})

    def test_a_captioned_group_on_the_top_row_asks_for_its_caption_too(self):
        plain = diagram.group_reserve(
            self.ROW, [{"blocks": ["a"]}], lambda v: v)
        capped = diagram.group_reserve(
            self.ROW, [{"blocks": ["a"], "caption": "INLET SKID"}],
            lambda v: v)
        self.assertGreater(capped["top"], plain["top"])
        self.assertEqual(capped["left"], plain["left"])

    def test_the_last_column_and_the_last_row_are_edges_too(self):
        res = diagram.group_reserve(
            self.ROW, [{"blocks": ["d"]}], lambda v: v)
        self.assertEqual(res["right"], diagram.GROUP_PAD_MM)
        self.assertEqual(res["left"], 0.0)
        # one row: its only row is both the top and the bottom one
        self.assertGreater(res["top"], 0.0)
        self.assertGreater(res["bottom"], 0.0)

    def test_a_group_naming_no_block_of_this_sheet_asks_for_nothing(self):
        res = diagram.group_reserve(self.ROW, [{"blocks": ["zz"]}],
                                    lambda v: v)
        self.assertEqual(set(res.values()), {0.0})

    def test_a_diagram_that_truly_does_not_fit_says_what_it_kept(self):
        res = diagram.group_reserve(
            self.ROW, [{"blocks": ["a"], "caption": "X"}], lambda v: v)
        rects, problem = diagram.lay_grid(
            self.ROW, (0.0, 0.0, 150.0, 40.0), lambda v: v, reserve=res)
        self.assertIsNone(rects)
        self.assertIn("does not fit", problem)
        self.assertIn("margin", problem)
        self.assertIn("group frames", problem)

    def test_an_area_the_margins_swallow_says_so_rather_than_drawing(self):
        rects, problem = diagram.lay_grid(
            self.ROW, (0.0, 0.0, 6.0, 6.0), lambda v: v)
        self.assertIsNone(rects)
        self.assertIn("does not fit", problem)


class TheBorderIsNotADrawingLineTest(unittest.TestCase):
    """And the finished sheet is read back for it: a box drawn flush
    with the border merges with the frame, and the check that exists for
    how a sheet LOOKS said nothing (issue #68)."""

    AREA = (0.0, 0.0, 100.0, 100.0)

    def sheet(self, x0):
        box = mw.polyline([(x0, 10.0), (40.0, 10.0), (40.0, 30.0),
                           (x0, 30.0)], closed=True, props=mw.P)
        return f"MUSACAD 14\n{box}\nEND\n"

    def faults(self, x0, **kw):
        return [f["kind"] for f in layout_check.check_sheet(
            self.sheet(x0), self.AREA, 1.0, **kw)]

    def test_a_box_on_the_border_is_reported(self):
        self.assertIn("ink-on-border", self.faults(0.0, ink_area=self.AREA))

    def test_so_is_ink_past_it(self):
        found = layout_check.check_sheet(
            self.sheet(-5.0), self.AREA, 1.0, ink_area=self.AREA)
        said = " ".join(f["what"] for f in found)
        self.assertIn("ink-on-border", [f["kind"] for f in found])
        self.assertIn("past", said)

    def test_a_box_that_keeps_its_distance_is_not(self):
        self.assertNotIn("ink-on-border",
                         self.faults(10.0, ink_area=self.AREA))

    def test_a_sheet_that_states_no_ink_area_is_asked_nothing(self):
        """A part sheet's ink is placed view by view, not laid out to an
        area: this is the diagram sheet's own rule."""
        self.assertNotIn("ink-on-border", self.faults(0.0))

    def test_the_finding_says_where_and_how_near(self):
        found = layout_check.check_sheet(
            self.sheet(0.5), self.AREA, 1.0, ink_area=self.AREA)
        said = [f["what"] for f in found if f["kind"] == "ink-on-border"][0]
        self.assertIn("0.5 printed mm", said)
        self.assertIn("border", said)

    def test_the_pipelines_OWN_furniture_is_not_the_drawings_ink(self):
        """The template's border runs along that edge itself."""
        rec = [l for l in self.sheet(0.0).splitlines()
               if l.startswith("POLYLINE")][0]
        self.assertNotIn("ink-on-border",
                         self.faults(0.0, ink_area=self.AREA,
                                     furniture=[rec]))


# -------------------------------------------------------- the connectors

class WhereTheArrowsRunTest(unittest.TestCase):
    A = (0.0, 0.0, 20.0, 10.0)

    def test_boxes_in_one_row_are_joined_straight(self):
        b = (40.0, 0.0, 60.0, 10.0)
        self.assertEqual(diagram.route(self.A, b),
                         [(20.0, 5.0), (40.0, 5.0)])

    def test_boxes_in_one_column_are_joined_straight(self):
        b = (0.0, 30.0, 20.0, 40.0)
        self.assertEqual(diagram.route(self.A, b),
                         [(10.0, 10.0), (10.0, 30.0)])

    def test_anything_else_takes_one_elbow(self):
        # every leg horizontal or vertical, so two arrows crossing is
        # visible as a crossing
        b = (40.0, 30.0, 60.0, 40.0)
        pts = diagram.route(self.A, b)
        self.assertEqual(len(pts), 3)
        for p, q in zip(pts, pts[1:]):
            self.assertTrue(abs(p[0] - q[0]) < 1e-9 or abs(p[1] - q[1]) < 1e-9)
        self.assertEqual(pts[-1], (50.0, 30.0))      # into b's BOTTOM edge

    def test_the_route_may_be_stated_the_other_way_round(self):
        b = (40.0, 30.0, 60.0, 40.0)
        pts = diagram.route(self.A, b, "vh")
        self.assertEqual(pts[0], (10.0, 10.0))       # out of a's TOP edge
        self.assertEqual(pts[-1], (40.0, 35.0))      # into b's LEFT edge

    def test_the_label_goes_on_the_longest_leg(self):
        # a short leg cannot hold a label clear of the boxes at its ends
        pts = [(0.0, 0.0), (2.0, 0.0), (2.0, 50.0)]
        self.assertEqual(diagram.longest_leg(pts), ((2.0, 0.0), (2.0, 50.0)))


# ------------------------------------------------------------ the panels

class TheWordsTest(unittest.TestCase):
    def test_a_numbered_panel_numbers_its_items(self):
        lines = diagram.panel_lines(
            {"heading": "STEPS", "items": ["ONE", "TWO"]}, 40)
        self.assertEqual(lines, ["STEPS", "1. ONE", "2. TWO"])

    def test_an_unordered_panel_is_bulleted(self):
        lines = diagram.panel_lines(
            {"items": ["ONE"], "ordered": False}, 40)
        self.assertEqual(lines, ["- ONE"])

    def test_a_wrapped_item_is_indented_under_its_own_number(self):
        lines = diagram.panel_lines(
            {"items": ["ALPHA BRAVO CHARLIE DELTA"]}, 14)
        self.assertEqual(lines[0], "1. ALPHA BRAVO")
        self.assertTrue(lines[1].startswith("   "))

    def test_the_text_steps_down_before_it_gives_up(self):
        panel = {"heading": "STEPS", "items": ["A LONG ITEM OF TEXT"] * 3}
        lines, height, h = diagram.panel_block(panel, 40.0, lambda v: v)
        self.assertIsNotNone(lines)
        self.assertLessEqual(h, diagram.PANEL_TEXT_MM)
        self.assertGreaterEqual(h, diagram.TEXT_FLOOR_MM)
        self.assertGreater(height, 0.0)

    def test_it_never_goes_below_the_legibility_floor(self):
        # a step nobody can read is a step nobody follows. 42 mm is the
        # width this item fits at 1.75 mm text and not at 2.0: the panel
        # must give up rather than take the smaller one
        panel = {"items": ["SUPERCALIFRAGILISTICEXPIALIDOCIOUS"]}
        lines, _h, _t = diagram.panel_block(panel, 42.0, lambda v: v)
        self.assertIsNone(lines)

    def test_a_panel_too_tall_for_its_band_fails_naming_itself(self):
        ctx, layout = _sheet()
        band = (ctx.draw_area[0], ctx.draw_area[1],
                ctx.draw_area[0] + ctx.mm(60.0),
                ctx.draw_area[1] + ctx.mm(20.0))
        recs, problem = draw.diagram_panel(
            ctx, layout, {"heading": "STEPS", "at": "left",
                          "items": [f"STEP NUMBER {i}" for i in range(30)]},
            band)
        self.assertEqual(recs, [])
        self.assertIn("STEPS", problem)
        self.assertIn("tall", problem)

    def test_a_named_region_takes_a_band_and_the_boxes_get_the_rest(self):
        area = (0.0, 0.0, 400.0, 200.0)
        bands, rest = diagram.panel_regions(
            [{"at": "right", "items": ["X"]}], area, lambda v: v)
        self.assertEqual(len(bands), 1)
        band = bands[0][1]
        self.assertAlmostEqual(band[2], 400.0)
        self.assertLess(rest[2], band[0] + 1e-6)
        # a real share of the sheet: a band the words cannot use is not
        # a region, it is a margin
        self.assertAlmostEqual(band[2] - band[0],
                               (area[2] - area[0]) * diagram.PANEL_FRAC,
                               places=6)

    def test_two_panels_in_one_region_stack(self):
        bands, _rest = diagram.panel_regions(
            [{"at": "right", "items": ["X"]}, {"at": "right",
                                               "items": ["Y"]}],
            (0.0, 0.0, 400.0, 200.0), lambda v: v)
        self.assertEqual(len(bands), 2)
        self.assertGreater(bands[0][1][1], bands[1][1][1])



def _sheet():
    """A real A4 SheetContext and Layout, as a sheet builder makes them."""
    m = {"parts": [], "assembly_sheet": {"enabled": False}}
    ctx = draw.sheet_context(m, {"drg_no": "RES-TEST-DIAG"}, 1, 1)
    ctx.dimstyles = draw.sheet_dimstyles(ctx)
    return ctx, draw.Layout(ctx)


class WhatTheEngineWillNotDoTest(unittest.TestCase):
    def test_a_box_is_claimed_so_nothing_else_lands_on_it(self):
        ctx, layout = _sheet()
        r = (ctx.draw_area[0] + ctx.mm(20.0), ctx.draw_area[1] + ctx.mm(20.0),
             ctx.draw_area[0] + ctx.mm(60.0), ctx.draw_area[1] + ctx.mm(40.0))
        self.assertFalse(layout.collides(r))
        draw.diagram_box(ctx, layout, {"id": "a", "label": ["X"]}, r)
        self.assertTrue(layout.collides(r),
                        "a box nothing is claimed for is a box a label "
                        "may be printed on top of")

    def test_a_connector_label_with_nowhere_clear_fails_naming_it(self):
        # it is never printed on the line it belongs to, nor over a box
        ctx, layout = _sheet()
        layout.claim(ctx.sheet_area, "everything", "anno")
        pts = [(ctx.draw_area[0] + ctx.mm(20.0),
                ctx.draw_area[1] + ctx.mm(20.0)),
               (ctx.draw_area[0] + ctx.mm(90.0),
                ctx.draw_area[1] + ctx.mm(20.0))]
        recs, problem = draw.diagram_connector_label(
            ctx, layout, {"from": "a", "to": "b", "label": "DN50"}, pts)
        self.assertEqual(recs, [])
        self.assertIn("DN50", problem)
        self.assertIn("nowhere clear", problem)

    def test_a_connector_with_no_label_asks_for_no_room(self):
        ctx, layout = _sheet()
        recs, problem = draw.diagram_connector_label(
            ctx, layout, {"from": "a", "to": "b"}, [(0.0, 0.0), (1.0, 0.0)])
        self.assertEqual((recs, problem), ([], None))


# ------------------------------------------------------------- the lock

class WhatTheLockRefusesTest(unittest.TestCase):
    def problems(self, **over):
        return diagram.problems({"diagram_sheets": [spec(**over)]})

    def test_a_good_sheet_has_no_problems(self):
        self.assertEqual(self.problems(), [])

    def test_a_sheet_with_no_number_is_refused(self):
        said = " ".join(self.problems(drg_no=""))
        self.assertIn('states no "drg_no"', said)

    def test_a_sheet_with_no_description_is_refused(self):
        said = " ".join(self.problems(description=""))
        self.assertIn('states no "description"', said)

    def test_two_sheets_cannot_share_a_number(self):
        said = " ".join(diagram.problems(
            {"diagram_sheets": [spec(), spec(description="OTHER")]}))
        self.assertIn("cannot share a number", said)

    def test_a_sheet_with_no_blocks_is_refused(self):
        said = " ".join(self.problems(blocks=[]))
        self.assertIn("states no blocks", said)

    def test_two_blocks_cannot_share_an_id(self):
        said = " ".join(self.problems(
            blocks=[{"id": "a", "label": "X"}, {"id": "a", "label": "Y"}]))
        self.assertIn('both "a"', said)

    def test_a_block_with_no_label_is_refused(self):
        said = " ".join(self.problems(
            blocks=[{"id": "a", "label": "  "}]))
        self.assertIn("states no label", said)

    def test_a_connector_naming_no_block_is_refused(self):
        # the one thing a diagram has instead of a model to check it
        said = " ".join(self.problems(
            connectors=[{"from": "a", "to": "nowhere"}]))
        self.assertIn('"to" is "nowhere"', said)
        # a wire may end on a block, on a symbol, or on one of a
        # symbol's own connection points (issue #73) — and on nothing
        # else
        self.assertIn("no block, symbol or connection point", said)

    def test_an_unknown_arrow_kind_is_refused(self):
        said = " ".join(self.problems(
            connectors=[{"from": "a", "to": "b", "arrow": "fancy"}]))
        self.assertIn('"arrow": "fancy"', said)

    def test_an_unknown_panel_region_is_refused(self):
        said = " ".join(self.problems(
            panels=[{"at": "middle", "items": ["X"]}]))
        self.assertIn('"at": "middle"', said)

    def test_a_group_framing_an_unknown_block_is_refused(self):
        said = " ".join(self.problems(
            groups=[{"blocks": ["a", "ghost"], "caption": "C"}]))
        self.assertIn('frames "ghost"', said)

    def test_the_lock_itself_calls_it(self):
        src = (ROOT / "src" / "manifest.py").read_text()
        self.assertIn("diagram.problems(m)", src)

    def test_the_lock_checks_a_diagram_sheets_paper_too(self):
        # a diagram is a sheet of the set and prints on the set's own
        # title block, so it asks for its paper the same way (issue #10)
        out = manifest_mod.paper_problems(
            {"diagram_sheets": [spec(paper="A3L")]})
        self.assertTrue(any("no template for A3L" in p for p in out), out)


# ------------------------------------------------------------ the claims

class WhatTheSheetMustPrintTest(unittest.TestCase):
    def test_every_label_is_a_claim(self):
        got = diagram.claims(spec(
            panels=[{"heading": "STEPS", "items": ["ONE"]}],
            groups=[{"blocks": ["a"], "caption": "FRAME"}]))
        for want in ("RAW WATER", "SUPPLY", "BAG FILTER", "DN50", "STEPS",
                     "ONE", "FRAME"):
            self.assertIn(want, got)

    def test_the_value_check_reads_the_title_block_too(self):
        claims = verify.stated_diagram_values(spec())
        kinds = {c["kind"] for c in claims}
        self.assertIn("diagram label", kinds)
        self.assertIn("title block", kinds)
        self.assertIn("SCALE : NTS", [c["text"] for c in claims])

    def test_a_dropped_label_is_reported_missing(self):
        # there is no model behind the sheet, so the manifest IS the
        # drawing: nothing else could find this
        musa = "MUSACAD 14\nMTEXT 0 0 0 3 0 1 1 0 0 1 255 255 255 0 0\n" \
               "RAW WATER\n\nEND\n"
        found = verify.check_diagram(spec(), musa)
        said = " ".join(f["what"] for f in found)
        self.assertIn("BAG FILTER", said)


# -------------------------------------------------------- the whole sheet

SPEC_GROUP_BLOCKS = ["supply", "filter"]


class TheFinishedSheetTest(unittest.TestCase):
    """The sample sheet, built through the real builder and read back."""

    @classmethod
    def setUpClass(cls):
        import sample_diagram
        cls.sample = sample_diagram
        cls.tmp = TemporaryDirectory()
        cls.info = sample_diagram.build(Path(cls.tmp.name))
        cls.text = cls.info["musa"].read_text()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_it_is_drawn_on_the_paper_it_asked_for(self):
        self.assertEqual((self.info["paper"], self.info["orientation"]),
                         ("A3", "landscape"))

    def test_the_title_block_reads_nts(self):
        # there is no model, so there is no scale — and the sheet is
        # plotted 1:1 so the title block prints at its own size
        self.assertIn("SCALE : NTS", verify.printed_texts(self.text))

    def test_nothing_was_left_unplaced(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])

    def test_the_sheet_states_the_room_its_ink_was_given(self):
        """The layout check cannot read it off the file: a .musa does
        not say where the drawing area ends (issue #68)."""
        area = self.info["ink_area"]
        self.assertIsNotNone(area)
        sheet = self.info["sheet_area"]
        self.assertTrue(sheet[0] <= area[0] and area[2] <= sheet[2]
                        and sheet[1] <= area[1] and area[3] <= sheet[3])

    def test_no_box_of_it_stands_on_the_border(self):
        """The group frames the first two blocks of the row — an EDGE
        block, which is what used to kill the sheet (issue #68)."""
        self.assertEqual([g["blocks"] for g in self.sample.SPEC["groups"]],
                         [SPEC_GROUP_BLOCKS])
        faults = layout_check.faults(layout_check.check_sheet(
            self.text, self.info["sheet_area"], 1.0,
            blocks=self.info["blocks"], furniture=self.info["furniture"],
            ink_area=self.info["ink_area"]))
        self.assertEqual(faults, [], layout_check.report(faults))

    def test_and_draw_asks_the_same_question_of_the_finished_file(self):
        """Through sheet_layout_check itself, which is what /draw runs:
        the ctx carries the area, so a sheet with ink on the border is
        reported without anybody passing it in."""
        import re
        ctx = self.sample_ctx()
        path = Path(self.tmp.name) / "onborder.musa"
        edge = mw.polyline(
            [(ctx.draw_area[0], ctx.draw_area[1] + ctx.mm(20.0)),
             (ctx.draw_area[0] + ctx.mm(30.0),
              ctx.draw_area[1] + ctx.mm(20.0))], props=mw.P)
        path.write_text(re.sub(r"\nEND\s*$", f"\n{edge}\nEND\n",
                               ctx.render()))
        live, _waived, _warn = draw.sheet_layout_check(ctx, path)
        self.assertIn("ink-on-border", [f["kind"] for f in live])

    def sample_ctx(self):
        tpl = Path(self.tmp.name) / "tpl_check.musa"
        import widen_template
        widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                             "A3", "landscape")
        m = self.sample.manifest(tpl)
        ctx, _r, _l, _meta = draw.build_diagram_sheet(m, self.sample.SPEC)
        return ctx
        self.assertEqual(self.info["layout"]["faults"], [])

    def test_every_stated_label_prints(self):
        tpl = [r.content.replace("\\n", "\n")
               for r in mw.parse_template() if r.kind == "MTEXT"]
        found = verify.check_diagram(self.sample.SPEC, self.text, tpl)
        self.assertEqual(found, [], verify.report(found))

    def test_the_layout_check_finds_nothing(self):
        found = layout_check.check_sheet(
            self.text, self.info["sheet_area"], 1.0,
            blocks=self.info["blocks"], furniture=self.info["furniture"])
        faults = layout_check.faults(found)
        self.assertEqual(faults, [], layout_check.report(faults))

    def test_it_carries_what_the_manifest_stated(self):
        rep = self.info["report"]
        self.assertEqual(rep["blocks"], 5)
        self.assertEqual(rep["connectors"], 5)
        self.assertEqual(rep["panels"], 1)
        self.assertEqual(rep["groups"], 1)

    def test_the_boxes_and_the_words_are_really_on_it(self):
        printed = verify.printed_texts(self.text)
        self.assertIn("FEED PUMP P-301\n1.5 kW", printed)
        self.assertTrue(any("COMMISSIONING SEQUENCE" in p for p in printed))

    def test_nothing_lands_on_the_title_block(self):
        # the furniture is claimed as "reserved" before anything is
        # placed, so this is the engine's own rule, not luck
        found = layout_check.check_sheet(
            self.text, self.info["sheet_area"], 1.0,
            blocks=self.info["blocks"], furniture=self.info["furniture"])
        said = " ".join(f["what"] for f in layout_check.faults(found))
        self.assertNotIn("ink-in-furniture", said)


# ------------------------------------------------------- /draw end to end

class DrawDrawsItWithNoModelTest(unittest.TestCase):
    def run_draw(self, man: Path, outdir: Path):
        out = StringIO()
        with mock.patch.object(draw, "OUTPUT_MUSA_DIR", outdir), \
                mock.patch.object(sys, "argv",
                                  ["draw.py", "--manifest", str(man)]), \
                mock.patch.object(sys, "stdout", out), \
                mock.patch.object(sys, "stderr", out):
            try:
                draw.main()
                return True, out.getvalue()
            except SystemExit:
                return False, out.getvalue()

    def test_a_manifest_of_nothing_but_diagrams_needs_no_analysis(self):
        # the whole point of issue #63: there is no model behind it, so
        # /draw must not go looking for one
        with TemporaryDirectory() as td:
            d = Path(td)
            man = d / "manifest.json"
            man.write_text(json.dumps(
                {"locked": True, "analysis": str(d / "nothing.json"),
                 "diagram_sheets": [spec()]}))
            ok, said = self.run_draw(man, d / "musa")
            self.assertTrue(ok, said)
            self.assertTrue((d / "musa" / "RES-TEST-DIAG.musa").exists())
            self.assertIn("diagram:", said)
            sheets = json.loads((d / "musa" / "sheets.json").read_text())
            entry, = [s for s in sheets["sheets"]]
            self.assertEqual(entry["kind"], "diagram")
            self.assertEqual(entry["scale_label"], "NTS")
            self.assertEqual(entry["scale"], "1:1")
            self.assertNotIn("stamp", entry)

    def test_a_manifest_that_draws_nothing_says_so(self):
        with TemporaryDirectory() as td:
            d = Path(td)
            man = d / "manifest.json"
            man.write_text(json.dumps({"locked": True}))
            ok, said = self.run_draw(man, d / "musa")
            self.assertFalse(ok)
            self.assertIn("draws nothing", said)

    def test_a_diagram_that_cannot_fit_dies_naming_it(self):
        with TemporaryDirectory() as td:
            d = Path(td)
            man = d / "manifest.json"
            wide = [{"id": str(i), "at": [0, i],
                     "label": ["A VERY LONG BLOCK LABEL INDEED"]}
                    for i in range(9)]
            man.write_text(json.dumps(
                {"locked": True,
                 "diagram_sheets": [spec(blocks=wide, connectors=[])]}))
            ok, said = self.run_draw(man, d / "musa")
            self.assertFalse(ok)
            self.assertIn("does not fit", said)
            self.assertIn("bigger paper", said)


if __name__ == "__main__":
    unittest.main()
