# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A REMARKS cell that overflows, unreported — and one key for two rows
(issue #48).

Run with:  python3 -m unittest discover -s tests -v

The real values, from the sslxbt kit parts:

    "1 KIT: 8 DISCS, 18 mm, ABOUT 174 g. STACK BUILT FROM KIT PER TRIM
     RECORD (NOTE 2)"

81 characters. It printed past its cell on the part's own sheet (A4
portrait) and on the assembly's parts table: wrapped to two lines, the
second of them 58 characters with no comma left to break it at, over the
WEIGHT cell to its left and out past the table's right-hand border.

Three things were wrong.

  * `_wrap_cell` breaks a comma-delimited value on its COMMAS only — right
    for "AA5052-H32, 2.0 THK", useless for a remark whose last comma is
    23 characters in. The comma parts are split on their spaces too now,
    as a SECOND attempt: a cell that fit before is wrapped exactly as it
    was.
  * the overflow reached nobody. fit_cell_text does report it and prints
    the text at the floor anyway — but only into `layout.unresolved`,
    which /draw prints and exits on AFTER writing the sheets and
    sheets.json, so an /export run afterwards plotted and delivered them.
    The layout check reads the cell off the finished sheet now, and
    /export refuses an unresolved sheet outright.
  * one `remarks` key served two rows that need different words. The
    remark above is true on the assembly, where note 2 is the trim note,
    and names a different note on the part's own sheet. Both keys take
    {"sheet": ..., "assembly": ...}; a plain string still means both.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import draw  # noqa: E402
import layout_check as lc  # noqa: E402
import manifest as mf  # noqa: E402
import musa_writer as mw  # noqa: E402
import verify  # noqa: E402

# the real cells
KIT8 = ("1 KIT: 8 DISCS, 18 mm, ABOUT 174 g. "
        "STACK BUILT FROM KIT PER TRIM RECORD (NOTE 2)")
KIT7 = ("1 KIT: 7 DISCS, 8 mm, ABOUT 122 g. "
        "STACK BUILT FROM KIT PER TRIM RECORD (NOTE 2)")
ROD = "CUT FROM GROUND ROD %%c1.5 h9 X 29.2"
MAT = "AA5052-H32, 2.0 THK"

REMARKS_W = mw.PARTS_COLS[-1][2] - mw.PARTS_COLS[-1][1]
FLOOR = mw.TB_TEXT_H * mw.PARTS_TEXT_FLOOR


def fits(v, col_w=REMARKS_W):
    lines, h = mw.fit_cell_text(v, col_w, mw.PARTS_ROW_H)
    return h >= FLOOR, lines, h


class WrapHarderTest(unittest.TestCase):
    """A comma-delimited value may be broken on its spaces as well."""

    def test_the_words_a_value_may_be_broken_at(self):
        self.assertEqual(mw._cell_words(MAT),
                         ["AA5052-H32,", "2.0", "THK"])

    def test_a_break_never_changes_what_the_cell_says(self):
        for v in (KIT8, KIT7, MAT, ROD, "A4-70, PASSIVATED"):
            for nl in (1, 2, 3):
                for fine in (False, True):
                    lines = mw._wrap_cell(v, nl, fine)
                    self.assertEqual(" ".join(lines).replace(",  ", ", "),
                                     v, (v, nl, fine))

    def test_the_real_remark_had_no_comma_left_to_break_at(self):
        plain = mw._wrap_cell(KIT8, 2)
        self.assertEqual(len(max(plain, key=len)), 58)
        fine = mw._wrap_cell(KIT8, 2, fine=True)
        self.assertLess(len(max(fine, key=len)), len(max(plain, key=len)))

    def test_a_value_the_plain_wrap_fits_is_wrapped_as_it_always_was(self):
        """The fine wrap is a second attempt: byte-identity for every
        cell that already fit."""
        for v in (MAT, ROD, "A4-70, PASSIVATED",
                  "PART OF KIT 14 (NOMINAL STACK)",
                  "1 KIT (8 DISCS, 18 mm, ABOUT 174 g)"):
            ok, lines, _h = fits(v)
            self.assertTrue(ok, v)
            # exactly the lines the plain wrap gives for that line count
            self.assertEqual(lines, mw._wrap_cell(v, len(lines)), v)

    def test_a_value_only_the_fine_wrap_can_fit_is_fitted(self):
        """Commas early and a long tail: the plain wrap cannot narrow it,
        the fine one can, and the cell is printed at full height."""
        v = "KIT, BUILT PER TRIM RECORD"
        plain = mw._fit_wrap(v, REMARKS_W - 2 * mw.PARTS_CELL_PAD,
                             mw.PARTS_ROW_H, False)
        self.assertLess(plain[1], FLOOR)
        ok, lines, h = fits(v)
        self.assertTrue(ok)
        self.assertEqual(plain[0], ["KIT,", "BUILT PER TRIM RECORD"])
        self.assertEqual(lines, ["KIT, BUILT PER", "TRIM RECORD"])
        self.assertEqual(h, mw.TB_TEXT_H)

    def test_a_value_neither_wrap_can_fit_is_still_refused(self):
        """81 characters in a 16.8 mm column is three lines at best, and
        three lines cannot reach the text floor in this row. Refuse."""
        for v in (KIT8, KIT7, "X" * 120):
            ok, _lines, h = fits(v)
            self.assertFalse(ok, v)
            self.assertLess(h, FLOOR)

    def test_and_the_refusal_is_reported_as_it_always_was(self):
        ctx = mw.SheetContext(1, 1)
        over = []
        mw.parts_row_records(ctx, 0, {"remarks": KIT8}, overflow=over)
        self.assertEqual(len(over), 1)
        self.assertIn("parts-table-remarks-overflows-column", over[0])


class TheCheckReadsTheCellTest(unittest.TestCase):
    """Off the finished sheet, the way /draw reads every other fault."""

    @staticmethod
    def sheet_with(**cells):
        ctx = mw.SheetContext(1, 1)
        recs = mw.parts_row_records(ctx, 0, cells)
        return ("MUSACAD 14\n" + "\n".join(recs) + "\nEND\n",
                mw.parts_cell_rects(ctx, 1), ctx)

    def found(self, **cells):
        text, rects, ctx = self.sheet_with(**cells)
        return [f for f in lc.check_sheet(text, ctx.sheet_area,
                                          ctx.num / ctx.den, cells=rects)
                if f["kind"] == "parts-cell-overflows-column"]

    def test_the_real_cell_is_reported(self):
        hit = self.found(remarks=KIT8)
        self.assertEqual(len(hit), 1)
        self.assertIn("REMARKS cell", hit[0]["what"])
        self.assertIn("over the cells beside it", hit[0]["what"])
        self.assertIn("1 KIT: 8 DISCS", hit[0]["what"])

    def test_it_says_the_text_width_and_the_column_width(self):
        hit = self.found(remarks=KIT8)
        # 103.24 template units less 2 x 5 of padding, at s0 = 0.180175
        self.assertIn("16.8 mm column", hit[0]["what"])

    def test_a_cell_that_fits_is_not_reported(self):
        for v in (MAT, ROD, "-", "A4-70, PASSIVATED"):
            self.assertEqual(self.found(remarks=v), [], v)

    def test_any_column_is_measured_not_only_remarks(self):
        hit = self.found(material="X" * 90)
        self.assertEqual(len(hit), 1)
        self.assertIn("MATERIAL cell", hit[0]["what"])

    def test_a_whole_row_of_dashes_is_quiet(self):
        self.assertEqual(self.found(**{k: "-" for k, _l, _r
                                       in mw.PARTS_COLS}), [])

    def test_no_cells_named_means_nothing_measured(self):
        """A caller that does not hand over the table measures none of
        it — which is what every call did before this."""
        text, _rects, ctx = self.sheet_with(remarks=KIT8)
        self.assertNotIn("parts-cell-overflows-column",
                         [f["kind"] for f in
                          lc.check_sheet(text, ctx.sheet_area)])


class OnTheFinishedPartSheetTest(unittest.TestCase):
    """The real composer, and the two reports /export reads."""

    @staticmethod
    def build(**over):
        from test_leader_rules import nose_manifest
        from test_long_leaders import tube_front, tube_section
        with tempfile.TemporaryDirectory() as tmp:
            m, part = nose_manifest(Path(tmp), [])
            part.update(over)
            proj = {"05:front": tube_front(), "05:section": tube_section()}
            ctx, _r, lay = draw.build_part_sheet(m, part, proj)
        found = lc.check_sheet(ctx.render(), ctx.sheet_area,
                               ctx.num / ctx.den,
                               table_band=ctx._table_band,
                               blocks=ctx.blocks, furniture=ctx.furniture,
                               cells=ctx._table_cells)
        return lay, found

    def test_the_sheet_carries_the_fault_and_the_engine_the_refusal(self):
        lay, found = self.build(remarks=KIT8)
        self.assertTrue(any("remarks-overflows-column" in u
                            for u in lay["unresolved"]))
        self.assertTrue([f for f in found
                         if f["kind"] == "parts-cell-overflows-column"])

    def test_a_sheet_with_a_remark_that_fits_carries_neither(self):
        lay, found = self.build(remarks=MAT)
        self.assertEqual(lay["unresolved"], [])
        self.assertNotIn("parts-cell-overflows-column",
                         [f["kind"] for f in found])

    def test_a_sheet_with_no_remark_at_all_carries_neither(self):
        lay, found = self.build()
        self.assertEqual(lay["unresolved"], [])
        self.assertNotIn("parts-cell-overflows-column",
                         [f["kind"] for f in found])


class TwoRowsTwoRemarksTest(unittest.TestCase):
    """The part's own sheet row and its row on the assembly table."""

    def part(self, **kw):
        p = {"part_id": "13", "file": "/m/kit.FCStd", "qty": 1,
             "description": "TRIM DISC KIT", "material": "SS 316",
             "drg_no": "WQ-13"}
        p.update(kw)
        return p

    def test_a_plain_string_still_means_both(self):
        p = self.part(remarks=MAT, size=ROD)
        for row in draw.CELL_ROWS:
            self.assertEqual(draw.cell_value(p, "remarks", row), MAT)
            self.assertEqual(draw.cell_value(p, "size", row), ROD)

    def test_each_row_reads_its_own_words(self):
        p = self.part(remarks={"sheet": "8 DISCS, 18 mm",
                               "assembly": "BUILT FROM KIT (NOTE 2)"})
        self.assertEqual(draw.cell_value(p, "remarks", "sheet"),
                         "8 DISCS, 18 mm")
        self.assertEqual(draw.cell_value(p, "remarks", "assembly"),
                         "BUILT FROM KIT (NOTE 2)")

    def test_a_row_the_manifest_does_not_name_is_the_dash(self):
        p = self.part(remarks={"assembly": "BUILT FROM KIT (NOTE 2)"})
        self.assertEqual(draw.cell_value(p, "remarks", "sheet"), "-")
        self.assertEqual(draw.cell_value(p, "remarks", "assembly"),
                         "BUILT FROM KIT (NOTE 2)")

    def test_the_assembly_table_prints_the_assembly_s_words(self):
        p = self.part(remarks={"sheet": "ON ITS OWN", "assembly": "ON THE GA"},
                      size={"assembly": "%%c40 X 18"})
        row = {"kind": "part", "part": p}
        cells = draw.parts_row_cells(row, {"parts": []}, {"parts": [p]})
        self.assertEqual(cells["remarks"], "ON THE GA")
        self.assertEqual(cells["size"], "%%c40 X 18")

    def test_a_hardware_group_states_only_what_they_all_state(self):
        a = self.part(part_id="03", remarks={"assembly": "A4-70"})
        b = self.part(part_id="04", remarks={"assembly": "A4-70"})
        c = self.part(part_id="05", remarks={"assembly": "PLAIN"})
        self.assertEqual(draw.common_cell([a, b], "remarks", "assembly"),
                         "A4-70")
        self.assertEqual(draw.common_cell([a, c], "remarks", "assembly"), "-")
        # and the row they share for the OTHER row says nothing
        self.assertEqual(draw.common_cell([a, b], "remarks", "sheet"), "-")

    def test_the_part_s_own_sheet_prints_its_own_words(self):
        from test_leader_rules import nose_manifest
        from test_long_leaders import tube_front, tube_section
        with tempfile.TemporaryDirectory() as tmp:
            m, part = nose_manifest(Path(tmp), [])
            part["remarks"] = {"sheet": "ON ITS OWN SHEET",
                               "assembly": "ON THE GENERAL ARRANGEMENT"}
            proj = {"05:front": tube_front(), "05:section": tube_section()}
            ctx, _r, _lay = draw.build_part_sheet(m, part, proj)
        text = ctx.render()
        self.assertIn("ON ITS OWN SHEET", text.replace("\\n", " "))
        self.assertNotIn("GENERAL ARRANGEMENT", text)

    def test_a_not_shown_part_that_states_only_the_sheet_row_still_says_so(
            self):
        """`not_shown` makes the assembly row read NOT SHOWN, SEE NOTE
        unless the part states remarks THERE (issue #45)."""
        p = self.part(remarks={"sheet": "INSIDE THE PLUG"})
        m = {"parts": [p], "assembly_sheet": {"not_shown": ["13"]}}
        cells = draw.parts_row_cells({"kind": "part", "part": p},
                                     {"parts": []}, m)
        self.assertEqual(cells["remarks"], draw.NOT_SHOWN_REMARK)

    def test_the_value_check_claims_the_row_s_own_words(self):
        p = self.part(remarks={"sheet": "ON ITS OWN SHEET",
                               "assembly": "ON THE GENERAL ARRANGEMENT"})
        texts = [c["text"] for c in verify.stated_values({"parts": [p]}, p)]
        self.assertIn("ON ITS OWN SHEET", texts)
        self.assertNotIn("ON THE GENERAL ARRANGEMENT", texts)

    def test_and_it_resolves_a_row_the_same_way_the_writer_does(self):
        for v in (MAT, {"sheet": "A"}, {"assembly": "B"},
                  {"sheet": "A", "assembly": "B"}, None):
            p = self.part(remarks=v)
            for row in draw.CELL_ROWS:
                want = draw.cell_value(p, "remarks", row)
                got = verify.row_cell(p, "remarks", row)
                self.assertEqual(str(got or "").strip() or "-", want, (v, row))


class TheLockTest(unittest.TestCase):
    """/finalise refuses a per-row value that says nothing."""

    def test_a_plain_string_and_a_good_map_pass(self):
        for v in (MAT, {"sheet": "A"}, {"assembly": "B"},
                  {"sheet": "A", "assembly": "B"}, None):
            self.assertEqual(mf.cell_problems({"remarks": v}, "P"), [], v)

    def test_a_row_nobody_recognises_is_refused(self):
        bad = mf.cell_problems({"remarks": {"ga": "X"}}, "P")
        self.assertTrue(any("names row(s) 'ga'" in b for b in bad))
        self.assertTrue(any("sheet or assembly" in b for b in bad))

    def test_a_map_that_states_nothing_is_refused(self):
        for v in ({}, {"sheet": ""}, {"sheet": "   ", "assembly": ""}):
            bad = mf.cell_problems({"size": v}, "P")
            self.assertTrue(any("states nothing for either row" in b
                                for b in bad), v)

    def test_a_value_that_is_not_text_at_all_is_refused(self):
        bad = mf.cell_problems({"size": 42}, "P")
        self.assertTrue(any("must be text, or a map" in b for b in bad))

    def test_the_lock_calls_it(self):
        src = (ROOT / "src" / "manifest.py").read_text()
        self.assertIn("problems += cell_problems(part,", src)


class ExportRefusesTest(unittest.TestCase):
    """/draw writes the sheets before it exits, so /export has to look."""

    def run_export(self, sheet):
        import export
        import common
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            musa, pdf = tmp / "musa", tmp / "pdf"
            musa.mkdir()
            (musa / "A.musa").write_text("MUSACAD 14\nEND\n")
            s = {"file": str(musa / "A.musa"), "drg_no": "A",
                 "description": "D", "scale": "1:1", "kind": "part",
                 "window": [0, 0, 10, 10], "paper": "A4",
                 "orientation": "portrait", "values": [],
                 "layout_faults": [], "layout_warnings": []}
            s.update(sheet)
            common.write_json(musa / "sheets.json",
                              {"manifest": "m.json", "sheets": [s]})
            old = (export.OUTPUT_MUSA_DIR, export.OUTPUT_PDF_DIR)
            export.OUTPUT_MUSA_DIR, export.OUTPUT_PDF_DIR = musa, pdf
            try:
                with self.assertRaises(SystemExit):
                    export.main()
            finally:
                export.OUTPUT_MUSA_DIR, export.OUTPUT_PDF_DIR = old

    def test_a_sheet_the_engine_could_not_place_is_refused(self):
        import io
        import contextlib
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.run_export({"layout": {
                "unresolved": ["parts-table-remarks-overflows-column:"
                               f"{KIT8!r}"]}})
        self.assertIn("could not place", err.getvalue())
        self.assertIn("remarks-overflows-column", err.getvalue())
        self.assertIn("no waiver", err.getvalue())

    def test_the_overflow_fault_is_refused_too(self):
        import io
        import contextlib
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.run_export({"layout_faults": [
                {"kind": "parts-cell-overflows-column",
                 "what": "the REMARKS cell prints 48.8 mm of text",
                 "severity": "fail"}]})
        self.assertIn("PARTS-CELL-OVERFLOWS-COLUMN", err.getvalue())


if __name__ == "__main__":
    unittest.main()
