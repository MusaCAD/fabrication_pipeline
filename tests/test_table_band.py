# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A section view drawn into the parts table, and nothing reporting it
(issue #47).

Run with:  python3 -m unittest discover -s tests -v

The real sheet: an A3-landscape assembly sheet at 1:2, five parts, a
section whose cut plane sits off the middle, the table growing up from
the title block. The lower end of a part that stands out from the view —
a fin, about 40 mm at 1:2 — ran 10 mm down across the table's top row
and through its text. The sheet's findings were two leader faults and a
balloon landing; the view in the table was reported by nothing.

Two holes, one each side of the sheet:

  * place_views took `bottom_reserve` as HEADROOM. On a crowded sheet
    `max(need_top, free - bottom_reserve)` keeps the top dimension band
    and gives the bottom one away, so the last view came down into the
    table's own rows. The table is furniture: it is `bottom_hard` now,
    the top band gives way first, and a sheet that still cannot fit
    fails naming the table.
  * the layout check read the whole table BAND as furniture, so that a
    column rule would not be read as somebody's outline — which also
    excused every stray bit of drawing in there. The pipeline's own
    records are named to it now (SheetContext.furniture), and whatever
    else is in the band, or on the title block, is the drawing's.
"""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import draw  # noqa: E402
import layout_check as lc  # noqa: E402
import musa_writer as mw  # noqa: E402

A = mw.P_ANNO
AREA = (0.0, 0.0, 400.0, 300.0)


def sheet(*recs):
    return "MUSACAD 14\n" + "\n".join(recs) + "\nEND\n"


def kinds(found):
    return [f["kind"] for f in found]


def box_job(w, h):
    """A view that is just a box of that size — all this test needs is
    how much room the group demands."""
    return {"visible": [{"t": "seg", "a": [0.0, 0.0], "b": [w, 0.0]}],
            "hidden": [], "bounds": [[0.0, 0.0], [w, h]]}


def placed(ctx, fh, rows, hard, top_mm=60.0):
    """Place a front view and a section of that height, with the table's
    rows reserved (or not), and say where the lower view's bottom lands."""
    rows_h = mw.PARTS_ROW_H * ctx.t * rows
    offs = draw.place_views(
        ctx, box_job(200.0, fh), box_job(200.0, fh), "below",
        bottom_reserve=rows_h + ctx.mm(36.0),
        top_reserve=ctx.mm(top_mm),
        bottom_hard=rows_h if hard else 0.0)
    return offs["section"][1], ctx.draw_area[1] + rows_h


class TheTableIsNotHeadroomTest(unittest.TestCase):
    """place_views gives the TOP band away before the table's rows."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 2)        # the real sheet's scale

    def test_the_old_engine_put_the_view_in_the_table(self):
        # 6 rows at 1:2 is 64.8 sheet units of table; the group was placed
        # with its top headroom intact and came down onto the title block
        bottom, table_top = placed(self.ctx, 120.0, 6, hard=False)
        self.assertLess(bottom, table_top)
        self.assertAlmostEqual(table_top - bottom, 64.80, places=2)

    def test_the_table_s_rows_hold_now(self):
        bottom, table_top = placed(self.ctx, 120.0, 6, hard=True)
        self.assertAlmostEqual(bottom, table_top, places=6)

    def test_a_view_that_already_cleared_it_does_not_move(self):
        """The clamp only bites when the group would enter the table: a
        sheet with room to spare is placed exactly as it always was."""
        for fh in (40.0, 60.0, 80.0):
            loose = placed(self.ctx, fh, 1, hard=False)
            held = placed(self.ctx, fh, 1, hard=True)
            self.assertEqual(loose, held)
            self.assertGreaterEqual(held[0], held[1])

    def test_more_rows_push_the_group_further_up(self):
        got = [placed(self.ctx, 100.0, n, hard=True)[0] for n in (2, 4, 6)]
        self.assertEqual(got, sorted(got))
        self.assertLess(got[0], got[-1])

    def test_when_even_that_is_not_enough_the_sheet_fails(self):
        err = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(err):
            placed(self.ctx, 143.0, 6, hard=True)
        self.assertIn("parts table", err.getvalue())
        # and it names the levers, not the scale alone
        self.assertIn("continuation sheet", err.getvalue())

    def test_a_part_sheet_reserves_its_own_row_too(self):
        """Both builders pass it: a part sheet's single row is furniture
        as much as an assembly's twenty."""
        src = (ROOT / "src" / "draw.py").read_text()
        self.assertEqual(src.count("bottom_hard=rows_h"), 2)


class TheCheckReadsTheTableTest(unittest.TestCase):
    """What is in the band that the pipeline did not put there."""

    BAND = (0.0, 0.0, 200.0, 20.0)
    BLOCK = ("title block", (250.0, 0.0, 400.0, 60.0))

    def test_the_table_s_own_rules_are_still_furniture(self):
        own = [mw.line((0.0, 10.0), (200.0, 10.0)),
               mw.line((0.0, 0.0), (0.0, 20.0)),
               mw.mtext((100.0, 10.0), "HULL TUBE", 3.0)]
        self.assertEqual(lc.check_sheet(sheet(*own), AREA,
                                        table_band=self.BAND,
                                        furniture=own), [])

    def test_a_view_drawn_into_it_is_reported(self):
        own = [mw.line((0.0, 10.0), (200.0, 10.0))]
        fin = mw.line((100.0, 40.0), (100.0, 5.0))     # down into the band
        found = lc.check_sheet(sheet(*own, fin), AREA,
                               table_band=self.BAND, furniture=own)
        hit = [f for f in found if f["kind"] == "ink-in-furniture"]
        self.assertTrue(hit)
        self.assertIn("the parts table", hit[0]["what"])

    def test_it_says_how_far_in_in_printed_millimetres(self):
        own = [mw.line((0.0, 10.0), (200.0, 10.0))]
        fin = mw.line((100.0, 40.0), (100.0, 10.0))    # 10 units in
        for num, den, want in ((1, 1, "10.0"), (1, 2, "5.0"), (2, 1, "20.0")):
            found = lc.check_sheet(sheet(*own, fin), AREA, num / den,
                                   table_band=self.BAND, furniture=own)
            hit = [f for f in found if f["kind"] == "ink-in-furniture"]
            self.assertTrue(hit, (num, den))
            self.assertIn(f"{want} printed mm", hit[0]["what"])

    def test_the_deepest_intrusion_is_the_one_named(self):
        own = [mw.line((0.0, 10.0), (200.0, 10.0))]
        shallow = mw.line((40.0, 40.0), (40.0, 18.0))
        deep = mw.line((120.0, 40.0), (120.0, 2.0))
        found = lc.check_sheet(sheet(*own, shallow, deep), AREA,
                               table_band=self.BAND, furniture=own)
        hit = [f for f in found if f["kind"] == "ink-in-furniture"]
        self.assertEqual(len(hit), 1)             # one finding per piece
        self.assertIn("120", hit[0]["what"])

    def test_ink_on_the_title_block_is_reported_by_its_own_name(self):
        own = [mw.line((250.0, 20.0), (400.0, 20.0))]
        stray = mw.line((300.0, 90.0), (300.0, 30.0))
        found = lc.check_sheet(sheet(*own, stray), AREA,
                               blocks=[self.BLOCK], furniture=own)
        hit = [f for f in found if f["kind"] == "ink-in-furniture"]
        self.assertTrue(hit)
        self.assertIn("title block", hit[0]["what"])

    def test_an_annotation_is_not_what_this_one_reads(self):
        """A leader or a dimension landing on the furniture has its own
        findings (text-off-sheet, #28); this one is the DRAWING's ink."""
        own = [mw.line((0.0, 10.0), (200.0, 10.0))]
        anno = mw.line((100.0, 40.0), (100.0, 5.0), A)
        found = lc.check_sheet(sheet(*own, anno), AREA,
                               table_band=self.BAND, furniture=own)
        self.assertNotIn("ink-in-furniture", kinds(found))

    def test_nothing_named_means_nothing_excused(self):
        """A caller that names no furniture gets the whole band read as
        the drawing's: /draw always names it, and a check that quietly
        passed on an unnamed band is how this went unreported."""
        rule = mw.line((0.0, 10.0), (200.0, 10.0))
        found = lc.check_sheet(sheet(rule), AREA, table_band=self.BAND)
        self.assertIn("ink-in-furniture", kinds(found))


class OnTheFinishedSheetTest(unittest.TestCase):
    """Through the real composer, the way /draw reads it back."""

    @staticmethod
    def compose():
        from test_leader_rules import nose_manifest, nose_section
        from test_long_leaders import nose_front
        with tempfile.TemporaryDirectory() as tmp:
            m, part = nose_manifest(Path(tmp), [])
            proj = {"05:front": nose_front(), "05:section": nose_section()}
            return draw._compose_part_sheet(m, part, proj)

    def test_a_clean_sheet_reports_nothing_about_its_table(self):
        ctx, _r, _lay = self.compose()
        found = draw.layout_check.check_sheet(
            ctx.render(), ctx.sheet_area, ctx.num / ctx.den,
            table_band=ctx._table_band, blocks=ctx.blocks,
            furniture=ctx.furniture)
        self.assertNotIn("ink-in-furniture", kinds(found))

    def test_and_a_line_across_the_table_is_caught_whatever_drew_it(self):
        ctx, _r, _lay = self.compose()
        band = ctx._table_band
        ctx.entities.append(mw.line(((band[0] + band[2]) / 2, band[3] + 20.0),
                                    ((band[0] + band[2]) / 2, band[1] + 1.0)))
        found = draw.layout_check.check_sheet(
            ctx.render(), ctx.sheet_area, ctx.num / ctx.den,
            table_band=band, blocks=ctx.blocks, furniture=ctx.furniture)
        hit = [f for f in found if f["kind"] == "ink-in-furniture"]
        self.assertTrue(hit)
        self.assertIn("the parts table", hit[0]["what"])

    def test_the_title_block_and_the_table_name_themselves(self):
        ctx, _r, _lay = self.compose()
        self.assertTrue(ctx.furniture)
        # the template's own records are in there, and the parts row's
        self.assertTrue(any("MTEXT" in r for r in ctx.furniture))
        self.assertTrue(any(r.startswith("LINE") for r in ctx.furniture))


class ExportRefusesItTest(unittest.TestCase):
    """It is an ordinary layout fault, so /export already refuses it."""

    def test_it_is_a_fault_and_it_is_waivable(self):
        own = [mw.line((0.0, 10.0), (200.0, 10.0))]
        fin = mw.line((100.0, 40.0), (100.0, 5.0))
        found = lc.check_sheet(sheet(*own, fin), AREA,
                               table_band=(0.0, 0.0, 200.0, 20.0),
                               furniture=own)
        hit = [f for f in found if f["kind"] == "ink-in-furniture"]
        self.assertEqual(hit[0]["severity"], "fail")
        self.assertEqual(lc.faults(found), hit)
        self.assertNotIn(hit[0], lc.unwaivable(found))

    def test_the_sheet_it_is_on_is_named(self):
        own = [mw.line((0.0, 10.0), (200.0, 10.0))]
        fin = mw.line((100.0, 40.0), (100.0, 5.0))
        found = lc.check_sheet(sheet(*own, fin), AREA,
                               table_band=(0.0, 0.0, 200.0, 20.0),
                               where="SECTION A-A", furniture=own)
        self.assertTrue(found[0]["what"].startswith("SECTION A-A: "))


if __name__ == "__main__":
    unittest.main()
