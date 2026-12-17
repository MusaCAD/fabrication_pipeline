# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A title-block field kept inside its own cell (issue #80).

Run with:  python3 -m unittest discover -s tests -v

A sheet whose description had three lines drew and passed both checks,
but on the plotted sheet the third line printed over the next row of the
title block, "REF. DRG. NO.": the value check passed because the text is
on the sheet, and the layout check never measured the title block's own
fields against their cells — the title block is furniture, read by
nothing.

What is pinned here:

  * every field the sheet fills is measured against the CELL the
    template's own rules draw round it (musa_writer.field_cell);
  * one that does not fit steps its text down, to no less than
    FIELD_FLOOR_FRAC of the template's own height, and prints inside
    the cell — a three-line description is drawn, all of it, in the
    DESCRIPTION cell;
  * one that does not fit even there fails the sheet, naming the field,
    the cell and how many lines it holds — at /draw (template_problems,
    which /export refuses) and at the lock (titleblock_problems);
  * the layout check reads every filled field's printed ink back
    against its cell (`titleblock-field-overflows-cell`);
  * a field that fitted is the field it always was, byte for byte.
"""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import draw                        # noqa: E402
import layout_check                # noqa: E402
import manifest as manifest_mod    # noqa: E402
import musa_writer as mw           # noqa: E402

DESC_KEY = "DESCRIPTION: \nCONNECTING CHAMBER"


def field(key=DESC_KEY):
    for r in mw.parse_template():
        if r.kind == "MTEXT" and \
                r.content.replace("\\n", "\n") == key:
            return r
    raise AssertionError(key)


def spec(desc):
    return {"kind": "diagram", "drg_no": "RES-TEST-TB", "description": desc,
            "blocks": [{"id": "a", "label": ["UNIT"]}]}


def build(desc):
    m = {"parts": [], "diagram_sheets": [spec(desc)]}
    return draw.build_diagram_sheet(m, spec(desc))


class TheCellTest(unittest.TestCase):
    def test_the_description_s_cell_is_the_one_its_rules_draw(self):
        r = field()
        cell = mw.field_cell(mw.template_rules(mw.parse_template()),
                             r.nums[0], r.nums[1])
        self.assertIsNotNone(cell)
        x0, y0, x1, y1 = cell
        self.assertLess(x0, r.nums[0])
        self.assertLess(y0, r.nums[1])
        self.assertGreater(y1, r.nums[1])
        # the row below is REF. DRG. NO., whose own field lies under it
        ref = field("REF. DRG. NO.")
        self.assertLess(ref.nums[1], y0)

    def test_a_point_in_no_cell_has_none(self):
        rules = mw.template_rules(mw.parse_template())
        self.assertIsNone(mw.field_cell(rules, -100.0, -100.0))


class StepDownThenFailTest(unittest.TestCase):
    def fit(self, n):
        r = field()
        cell = mw.field_cell(mw.template_rules(mw.parse_template()),
                             r.nums[0], r.nums[1])
        text = "DESCRIPTION: \n" + "\n".join(f"LINE {i + 1}"
                                             for i in range(n))
        return r, mw.field_fit(r, text, cell)

    def test_two_lines_print_at_the_template_s_own_height(self):
        r, (h, problem) = self.fit(2)
        self.assertIsNone(problem)
        self.assertEqual(h, r.nums[3])

    def test_three_lines_step_down_and_fit(self):
        r, (h, problem) = self.fit(3)
        self.assertIsNone(problem)
        self.assertLess(h, r.nums[3])
        self.assertGreaterEqual(h, r.nums[3] * mw.FIELD_FLOOR_FRAC - 1e-9)

    def test_too_many_fail_naming_the_field_and_its_capacity(self):
        _r, (_h, problem) = self.fit(6)
        self.assertIn("'DESCRIPTION:'", problem)
        self.assertIn("holds", problem)
        self.assertIn("fewer lines", problem)


class OnTheSheetTest(unittest.TestCase):
    def check(self, ctx):
        with TemporaryDirectory() as td:
            out = Path(td) / "s.musa"
            out.write_text(ctx.render())
            live, _w, _warn = draw.sheet_layout_check(ctx, out)
        return live

    def test_a_three_line_description_prints_inside_its_cell(self):
        ctx, _r, _lay, _m = build("LINE ONE\nLINE TWO\nLINE THREE")
        self.assertEqual(ctx.field_overflow, [])
        live = self.check(ctx)
        self.assertNotIn("titleblock-field-overflows-cell",
                         {f["kind"] for f in live},
                         layout_check.report(live))
        self.assertIn("LINE THREE", ctx.render())

    def test_one_that_cannot_fit_is_a_template_problem(self):
        ctx, _r, _lay, _m = build("\n".join(f"LINE {i}" for i in range(6)))
        self.assertTrue(any("DESCRIPTION" in p for p in ctx.field_overflow))

    def test_and_the_layout_check_reports_it_off_the_sheet(self):
        ctx, _r, _lay, _m = build("\n".join(f"LINE {i}" for i in range(6)))
        live = self.check(ctx)
        self.assertIn("titleblock-field-overflows-cell",
                      {f["kind"] for f in live})

    def test_a_field_that_fitted_is_byte_for_byte_what_it_was(self):
        ctx, _r, _lay, _m = build("ONE LINE")
        r = field()
        line = next(ln for ln in ctx.render().splitlines()
                    if ln.startswith("MTEXT") and
                    abs(float(ln.split()[1]) - ctx.tx(r.nums[0])) < 1e-9
                    and abs(float(ln.split()[2]) - ctx.ty(r.nums[1])) < 1e-9)
        self.assertEqual(float(line.split()[4]), r.nums[3] * ctx.t)


class TheLockTest(unittest.TestCase):
    def test_the_lock_refuses_a_description_its_cell_cannot_hold(self):
        m = {"parts": [], "diagram_sheets": [spec(
            "\n".join(f"LINE {i}" for i in range(6)))]}
        said = " ".join(manifest_mod.titleblock_problems(m))
        self.assertIn("diagram sheet RES-TEST-TB", said)
        self.assertIn("holds", said)

    def test_and_accepts_one_it_can(self):
        m = {"parts": [], "diagram_sheets": [spec(
            "LINE ONE\nLINE TWO\nLINE THREE")]}
        self.assertEqual(manifest_mod.titleblock_problems(m), [])

    def test_the_lock_runs_it(self):
        src = (ROOT / "src" / "manifest.py").read_text()
        self.assertIn("titleblock_problems(m)", src)


if __name__ == "__main__":
    unittest.main()
