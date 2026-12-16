# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Tables on a diagram sheet (issue #72).

Run with:  python3 -m unittest discover -s tests -v

A diagram sheet could carry a PANEL — a heading and a numbered or
bulleted list — and nothing else in words. The same few fields over and
over (a way number, a signal, what it does; a step, a phase, what each
contactor is doing) read as a list far worse than they read as a table,
and a connector pin-out or a sequence of operation is exactly that.

What is tested here:
  * a table is normalised once and the rest of the engine reads it
    there: the region it stands in, its heading, its header row and its
    rows, with a column stated as a plain name or as {name, max};
  * a column is as wide as its own content needs, up to the maximum it
    states — past which its CELLS wrap, which is what keeps a
    description column from stretching the whole table;
  * the text steps DOWN to the legibility floor for the height as well
    as the width (a pin-out is long before it is wide), and a table
    that still does not fit fails the sheet naming the room it needed,
    in millimetres, rather than printing over what is there;
  * a row's ink is CENTRED in its own row, clear of the rules over and
    under it — text drawn hard against a rule reads as crossed out and
    the rule cuts the tops off its capitals;
  * the layout check reads every cell's printed ink back against its own
    column, under a kind of its own: a diagram sheet carries no parts
    table, so it must not be told one of its cells overflows;
  * the value check claims the heading, every column name and every
    cell — the manifest IS the drawing, so a dropped pin could be found
    nowhere else;
  * the lock refuses an unknown region, a table with no columns or no
    rows, a column with no name or a nonsense "max", and a row that does
    not line up with its header.

The sheet used end to end is samples/sample_tables.py's: a 14-way
pin-out and an 8-step state table on A3 landscape, which is issue #72's
own "done when".
"""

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

PINS = {"at": "right", "heading": "-X1 PIN-OUT",
        "columns": ["WAY", "SIGNAL", {"name": "DESCRIPTION", "max": 22.0}],
        "rows": [["1", "CH1+", "CELL 1 HIGH SIDE, SCREENED PAIR"],
                 ["2", "CH1-", "CELL 1 RETURN"],
                 ["3", "PE", "PROTECTIVE EARTH"]]}


def spec(**over):
    out = {"kind": "diagram", "drg_no": "RES-TEST-TAB",
           "description": "TEST SHEET",
           "blocks": [{"id": "a", "label": ["ONE"]},
                      {"id": "b", "label": ["TWO"]}],
           "tables": [dict(PINS)]}
    out.update(over)
    return out


# ----------------------------------------------- what a table states

class WhatATableStatesTest(unittest.TestCase):

    def one(self, **over):
        return diagram.tables(spec(tables=[dict(PINS, **over)]))[0]

    def test_a_sheet_with_no_tables_has_none(self):
        self.assertEqual(diagram.tables(spec(tables=[])), [])
        self.assertEqual(diagram.tables({"kind": "diagram"}), [])

    def test_it_keeps_the_region_the_heading_and_the_rows(self):
        t = self.one()
        self.assertEqual(t["at"], "right")
        self.assertEqual(t["heading"], "-X1 PIN-OUT")
        self.assertEqual(len(t["rows"]), 3)
        self.assertTrue(t["_table"])

    def test_an_unstated_region_is_the_right_hand_band(self):
        t = diagram.tables({"tables": [{"columns": ["A"],
                                        "rows": [["1"]]}]})[0]
        self.assertEqual(t["at"], "right")

    def test_a_column_may_be_a_plain_name(self):
        self.assertEqual(self.one()["columns"][0],
                         {"name": "WAY", "max": None})

    def test_or_a_name_and_the_widest_it_may_print(self):
        self.assertEqual(self.one()["columns"][2],
                         {"name": "DESCRIPTION", "max": 22.0})

    def test_a_max_that_is_not_a_number_is_no_max(self):
        t = self.one(columns=["A", {"name": "B", "max": "wide"}])
        self.assertIsNone(t["columns"][1]["max"])

    def test_every_cell_is_read_as_the_text_it_prints(self):
        t = self.one(columns=["A", "B"], rows=[[1, 2.5]])
        self.assertEqual(t["rows"][0], ["1", "2.5"])

    def test_a_table_with_no_heading_is_named_by_its_place(self):
        t = self.one(heading="")
        self.assertEqual(t["name"], "table 1")

    def test_and_one_with_a_heading_is_named_by_it(self):
        self.assertEqual(self.one()["name"], "-X1 PIN-OUT")


# ------------------------------------------------- the cells it prints

class TheCellsItPrintsTest(unittest.TestCase):

    def test_the_header_row_comes_first(self):
        grid = diagram.table_cells(diagram.tables(spec())[0], 2.5)
        self.assertEqual(grid[0], [["WAY"], ["SIGNAL"], ["DESCRIPTION"]])
        self.assertEqual(len(grid), 4)

    def test_a_cell_with_no_limit_prints_as_one_line(self):
        grid = diagram.table_cells(diagram.tables(spec())[0], 2.5)
        self.assertEqual(grid[1][2], ["CELL 1 HIGH SIDE, SCREENED PAIR"])

    def test_and_one_with_a_limit_wraps_inside_its_own_column(self):
        grid = diagram.table_cells(diagram.tables(spec())[0], 2.5,
                                   limit=[None, None, 20])
        self.assertEqual(len(grid[1][2]), 2)
        self.assertTrue(all(len(ln) <= 20 for ln in grid[1][2]))

    def test_a_short_row_prints_empty_cells_not_a_shifted_one(self):
        """A row that falls short must not slide its last value under
        the wrong heading."""
        t = diagram.tables({"tables": [{"columns": ["A", "B", "C"],
                                        "rows": [["1", "2"]]}]})[0]
        grid = diagram.table_cells(t, 2.5)
        self.assertEqual(grid[1], [["1"], ["2"], [""]])


# ------------------------------------------------- how big it comes out

class HowBigItComesOutTest(unittest.TestCase):

    def block(self, table=None, width=200.0, height=None):
        t = table or diagram.tables(spec())[0]
        return diagram.table_block(t, width, UNIT, height=height)

    def test_a_column_is_as_wide_as_its_own_content(self):
        _g, cols, _h, _n, h = self.block()
        self.assertLess(cols[0], cols[1])
        self.assertLess(cols[1], cols[2])
        self.assertAlmostEqual(cols[0],
                               mw.text_w("WAY", h) + 2 * diagram.TABLE_PAD_MM)

    def test_the_size_is_the_columns_and_the_rows(self):
        _g, cols, hts, need, _h = self.block()
        self.assertAlmostEqual(need[0], sum(cols))
        self.assertGreater(need[1], sum(hts))   # the heading is over them

    def test_a_table_with_no_heading_needs_no_room_for_one(self):
        bare = diagram.tables({"tables": [dict(PINS, heading="")]})[0]
        _g, _c, hts, need, _h = self.block(bare)
        self.assertAlmostEqual(need[1], sum(hts))

    def test_a_max_keeps_a_column_from_stretching_the_table(self):
        wide = diagram.tables({"tables": [dict(
            PINS, columns=["WAY", "SIGNAL", "DESCRIPTION"])]})[0]
        _g, capped, _h1, _n1, _t1 = self.block()
        _g2, loose, _h2, _n2, _t2 = self.block(wide)
        self.assertLess(capped[2], loose[2])

    def test_a_row_carries_the_clearance_its_own_text_needs(self):
        """Text drawn hard against the rule over it reads as crossed
        out, and the rule cuts the tops off its capitals."""
        _g, _c, hts, _n, h = self.block()
        pitch = h * mw.MTEXT_LINE_SPACING
        self.assertGreater(hts[0], pitch)
        self.assertAlmostEqual(hts[0],
                               pitch + 2 * h * diagram.TABLE_ROW_PAD_FRAC)

    def test_a_two_line_cell_makes_its_row_taller(self):
        _g, _c, hts, _n, _h = self.block()
        self.assertGreater(max(hts), min(hts))

    def test_the_text_steps_down_until_the_width_fits(self):
        """A column with no stated maximum is as wide as its own words,
        so the only lever left is the size of them."""
        wide = diagram.tables({"tables": [dict(
            PINS, columns=["WAY", "SIGNAL", "DESCRIPTION"])]})[0]
        _g, _c, _h, _n, big = self.block(wide, width=200.0)
        _g2, _c2, _h2, _n2, small = self.block(wide, width=60.0)
        self.assertLess(small, big)
        self.assertGreaterEqual(small, diagram.TEXT_FLOOR_MM)

    def test_and_until_the_height_fits_too(self):
        """A pin-out is long before it is wide."""
        _g, _c, _h, _n, loose = self.block(height=200.0)
        _g2, _c2, _h2, _n2, tight = self.block(height=18.0)
        self.assertLess(tight, loose)

    def test_a_step_down_never_goes_past_the_floor(self):
        """A table nobody can read is a table nobody uses: the sheet
        says what it would have needed instead of printing it small."""
        wide = diagram.tables({"tables": [dict(
            PINS, columns=["WAY", "SIGNAL", "DESCRIPTION"])]})[0]
        grid, _c, _h, _n, h = self.block(wide, width=40.0)
        self.assertIsNone(grid)
        for w in (40.0, 55.0, 70.0, 120.0):
            _g, _c2, _h2, _n2, got = self.block(wide, width=w)
            self.assertTrue(got == 0.0 or got >= diagram.TEXT_FLOOR_MM, w)

    def test_nothing_is_shrunk_below_the_legibility_floor(self):
        grid, _c, _h, need, h = self.block(width=12.0)
        self.assertIsNone(grid)
        self.assertEqual(h, 0.0)
        self.assertGreater(need[0], 12.0)   # it says what it would need

    def test_a_table_too_tall_gives_up_the_same_way(self):
        grid, _c, _h, need, _t = self.block(height=4.0)
        self.assertIsNone(grid)
        self.assertGreater(need[1], 4.0)


# -------------------------------------------------- on the sheet itself

class OnTheSheetItselfTest(unittest.TestCase):
    """Built through the real builder."""

    def sheet(self, **over):
        spec_ = spec(**over)
        m = {"locked": True, "project": "TEST", "drg_no_prefix": "RES",
             "rev": "00", "model_dir": "/test", "assembly_file": "",
             "parts": [], "assembly_sheet": {"enabled": False},
             "diagram_sheets": [spec_]}
        ctx, _r, lay, meta = draw.build_diagram_sheet(m, spec_)
        return ctx, ctx.render(), lay, meta

    def test_the_sheet_reports_the_tables_it_drew(self):
        _ctx, _text, _lay, meta = self.sheet()
        self.assertEqual(meta["tables"], 1)

    def test_a_sheet_with_no_tables_reports_none(self):
        _ctx, _text, _lay, meta = self.sheet(tables=[])
        self.assertEqual(meta["tables"], 0)

    def test_every_cell_is_really_printed(self):
        _ctx, text, _lay, _meta = self.sheet()
        printed = verify.printed_texts(text)
        for want in ("-X1 PIN-OUT", "SIGNAL", "CH1+", "PROTECTIVE"):
            self.assertTrue(any(want in p for p in printed), want)

    def rules(self, ctx, text):
        """The rules drawn INSIDE the table's own room, by direction —
        the sheet's own border and the template's lines are not it."""
        cells = ctx._table_cells
        box = (min(c[1][0] for c in cells) - 2.0,
               min(c[1][1] for c in cells) - 2.0,
               max(c[1][2] for c in cells) + 2.0,
               max(c[1][3] for c in cells) + 2.0)
        vert = horiz = 0
        for ln in text.splitlines():
            bits = ln.split()
            if not bits or bits[0] != "LINE":
                continue
            x0, y0, x1, y1 = (float(v) for v in bits[1:5])
            if not all(box[0] <= x <= box[2] for x in (x0, x1)):
                continue
            if not all(box[1] <= y <= box[3] for y in (y0, y1)):
                continue
            if abs(x1 - x0) < 1e-6:
                vert += 1
            elif abs(y1 - y0) < 1e-6:
                horiz += 1
        return vert, horiz

    def test_the_grid_is_ruled_both_ways(self):
        """Four column rules and five row rules for a header and three
        rows — a table without its rules is a list."""
        ctx, text, _lay, _meta = self.sheet()
        self.assertEqual(self.rules(ctx, text), (4, 5))

    def test_every_cell_stands_clear_of_the_rules_round_it(self):
        """Text drawn hard against the rule over it reads as crossed
        out, and the rule cuts the tops off its capitals."""
        ctx, text, _lay, _meta = self.sheet()
        lines = text.splitlines()
        seen = 0
        for i, ln in enumerate(lines):
            bits = ln.split()
            if not bits or bits[0] != "MTEXT" or i + 1 >= len(lines):
                continue
            if lines[i + 1] != "CH1+":
                continue
            x, y, _w, h = (float(v) for v in bits[1:5])
            rect = next(c[1] for c in ctx._table_cells
                        if c[1][0] <= x <= c[1][2]
                        and c[1][1] <= y - h / 2.0 <= c[1][3])
            self.assertGreater(rect[3] - y, 0.2 * h)        # above it
            self.assertGreater((y - h) - rect[1], 0.2 * h)  # and below
            seen += 1
        self.assertEqual(seen, 1)

    def test_it_hands_the_layout_check_one_rect_per_cell(self):
        ctx, _text, _lay, _meta = self.sheet()
        cells = list(getattr(ctx, "_table_cells", []))
        self.assertEqual(len(cells), 4 * 3)     # header + 3 rows, 3 wide
        self.assertTrue(all(len(c) == 3 for c in cells))

    def test_and_names_a_fault_kind_of_its_own(self):
        """A diagram sheet carries no parts table, so it must not be
        told one of its cells overflows one."""
        ctx, _text, _lay, _meta = self.sheet()
        kinds = {c[2] for c in ctx._table_cells}
        self.assertEqual(kinds, {"table-cell-overflows-column"})

    def test_a_cell_rect_is_inside_its_own_column(self):
        ctx, _text, _lay, _meta = self.sheet()
        cells = ctx._table_cells
        for key, rect, _kind in cells:
            self.assertGreater(rect[2], rect[0], key)
            self.assertGreater(rect[3], rect[1], key)

    def test_nothing_else_on_the_sheet_lands_on_it(self):
        _ctx, _text, lay, _meta = self.sheet()
        self.assertEqual(lay["unresolved"], [])
        self.assertEqual(lay.get("faults") or [], [])

    def too_big(self, **over):
        err = StringIO()
        with mock.patch.object(sys, "stderr", err):
            try:
                self.sheet(**over)
            except SystemExit:
                return err.getvalue()
        return ""

    def test_a_table_that_cannot_fit_fails_the_sheet(self):
        rows = [[str(i), f"SIG{i}", "A LONG DESCRIPTION OF THIS WAY"]
                for i in range(200)]
        said = self.too_big(tables=[dict(PINS, rows=rows)])
        self.assertIn("-X1 PIN-OUT", said)
        self.assertIn("mm", said)

    def test_and_says_what_would_make_it_fit(self):
        rows = [[str(i), f"SIG{i}", "A LONG DESCRIPTION OF THIS WAY"]
                for i in range(200)]
        said = self.too_big(tables=[dict(PINS, rows=rows)])
        self.assertIn("text floor", said)
        self.assertIn("bigger paper", said)


# ------------------------------------------- what the layout check says

class WhatTheLayoutCheckSaysTest(unittest.TestCase):
    """A cell whose printed ink is wider than its own column (#48's
    rule), reported under the kind the sheet gives it."""

    def found(self, cells):
        text = ("MUSACAD 14\n"
                + mw.mtext((0.0, 10.0), "A VERY LONG VALUE", 2.5,
                           attach=0, props=mw.P_ANNO)
                + "\nEND\n")
        return layout_check.check_sheet(text, (0.0, 0.0, 300.0, 300.0),
                                        1.0, cells=cells)

    def test_a_plain_cell_is_still_the_parts_tables_own(self):
        got = self.found([("description", (0.0, 5.0, 16.0, 12.0))])
        self.assertTrue(any(f["kind"] == "parts-cell-overflows-column"
                            for f in got), got)

    def test_and_a_table_cell_names_its_own_kind(self):
        got = self.found([("description", (0.0, 5.0, 16.0, 12.0),
                           "table-cell-overflows-column")])
        self.assertTrue(any(f["kind"] == "table-cell-overflows-column"
                            for f in got), got)

    def test_a_cell_that_fits_is_not_reported(self):
        got = self.found([("description", (0.0, 5.0, 200.0, 12.0),
                           "table-cell-overflows-column")])
        self.assertEqual([f for f in got if "overflows" in f["kind"]], [])


# ------------------------------------------ what the sheet must print

class WhatTheSheetMustPrintTest(unittest.TestCase):
    """The manifest IS the drawing: a dropped pin could be found
    nowhere else."""

    def test_the_heading_is_claimed(self):
        self.assertIn("-X1 PIN-OUT", diagram.claims(spec()))

    def test_every_column_name_is_claimed(self):
        got = diagram.claims(spec())
        for name in ("WAY", "SIGNAL", "DESCRIPTION"):
            self.assertIn(name, got)

    def test_every_cell_is_claimed(self):
        got = diagram.claims(spec())
        for cell in ("CH1+", "CELL 1 RETURN", "PROTECTIVE EARTH"):
            self.assertIn(cell, got)

    def test_a_blank_cell_claims_nothing(self):
        got = diagram.claims(spec(tables=[
            {"columns": ["A", "B"], "rows": [["X", "  "]]}]))
        self.assertIn("X", got)
        self.assertNotIn("  ", got)

    def test_a_sheet_with_no_tables_claims_none_of_this(self):
        self.assertNotIn("-X1 PIN-OUT", diagram.claims(spec(tables=[])))


# --------------------------------------------- what the lock refuses

class WhatTheLockRefusesTest(unittest.TestCase):

    def problems(self, **over):
        return diagram.table_problems(spec(**over), "RES-TEST-TAB")

    def bad(self, table):
        return self.problems(tables=[table])

    def test_a_good_table_is_refused_nothing(self):
        self.assertEqual(self.problems(), [])

    def test_an_unknown_region(self):
        said = self.bad(dict(PINS, at="middle"))
        self.assertTrue(any("middle" in p for p in said), said)

    def test_a_table_with_no_columns(self):
        said = self.bad({"heading": "X", "rows": [["1"]]})
        self.assertTrue(any('states no "columns"' in p for p in said), said)

    def test_or_an_empty_list_of_them(self):
        said = self.bad({"heading": "X", "columns": [], "rows": [["1"]]})
        self.assertTrue(any('states no "columns"' in p for p in said), said)

    def test_a_column_with_no_name(self):
        said = self.bad(dict(PINS, columns=["WAY", {"name": " "}]))
        self.assertTrue(any("no name" in p for p in said), said)

    def test_a_max_that_is_not_a_width(self):
        said = self.bad(dict(PINS, columns=["WAY",
                                            {"name": "B", "max": -3}]))
        self.assertTrue(any("max" in p for p in said), said)

    def test_a_table_with_no_rows(self):
        said = self.bad({"heading": "X", "columns": ["A"], "rows": []})
        self.assertTrue(any('states no "rows"' in p for p in said), said)

    def test_a_row_that_is_not_a_list_of_cells(self):
        said = self.bad(dict(PINS, rows=["1, CH1+, PE"]))
        self.assertTrue(any("list of" in p for p in said), said)

    def test_a_row_that_does_not_line_up_with_its_header(self):
        said = self.bad(dict(PINS, rows=[["1", "CH1+"]]))
        self.assertTrue(any("columns" in p and "cells" in p for p in said),
                        said)

    def test_the_table_is_named_by_its_heading(self):
        said = self.bad(dict(PINS, rows=[["1", "CH1+"]]))
        self.assertTrue(any("-X1 PIN-OUT" in p for p in said), said)

    def test_the_lock_itself_asks(self):
        """diagram.problems runs the same check over the whole set."""
        m = {"diagram_sheets": [spec(tables=[dict(PINS, at="middle")])]}
        self.assertTrue(any("middle" in p for p in diagram.problems(m)))


# ------------------------------------------------- the finished sheet

class TheFinishedSheetTest(unittest.TestCase):
    """The sample, built through the real builder and read back: issue
    #72's own "done when" — a 14 x 3 pin-out and an 8 x 6 state table on
    A3 landscape, passing both checks."""

    @classmethod
    def setUpClass(cls):
        import sample_tables
        cls.sample = sample_tables
        cls.tmp = TemporaryDirectory()
        cls.info = sample_tables.build(Path(cls.tmp.name))
        cls.text = cls.info["musa"].read_text()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_it_carries_what_the_manifest_stated(self):
        self.assertEqual(self.info["report"]["tables"], 2)
        self.assertEqual(len(self.info["cells"]), 15 * 3 + 9 * 6)

    def test_nothing_was_left_unplaced(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])
        self.assertEqual(self.info["layout"].get("faults") or [], [])

    def test_every_cell_of_both_tables_prints(self):
        values, _faults = self.sample.check(self.info)
        self.assertEqual(values, [], verify.report(values))

    def test_the_layout_check_finds_nothing(self):
        _values, faults = self.sample.check(self.info)
        self.assertEqual(faults, [], layout_check.report(faults))

    def test_no_cell_prints_wider_than_its_own_column(self):
        _values, faults = self.sample.check(self.info)
        self.assertEqual([f for f in faults if "overflows" in f["kind"]], [])

    def test_a_long_description_wrapped_instead_of_stretching_it(self):
        printed = verify.printed_texts(self.text)
        self.assertTrue(any("SCREENED" in p and "\n" in p
                            for p in printed), "nothing wrapped")

    def test_the_sheet_is_the_v14_file_it_has_always_been(self):
        """A table loads no linetype."""
        self.assertTrue(self.text.startswith("MUSACAD 14"))


if __name__ == "__main__":
    unittest.main()
