# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A small cut area got no hatch line at all and printed as an empty
outline (issue #55).

Run with:  python3 -m unittest discover -s tests -v

The real sheets: WQ-SSLXBT-TF07A-26, the skirt, where the section plane
crosses a radial M4 screw at right angles and cuts a 4 mm disc — 2 mm on
paper at 1:2, against an ANSI31 pitch of 3.175 mm — so the plotted
section showed a plain ring with nothing in it, which a reader takes for
a bore, with the balloon's own dot (ISO 6433) sitting inside what looks
like a hole. And WQ-SSLXBT-TF07A-22, where eight O-ring cuts 1.3 mm
across came out empty at a 5.1 mm pitch, and the general arrangement,
where three more did.

`assembly_hatches` filled a region solid only below THIN_SOLID_MM (1.0 mm
printed) and hatched everything else at the pattern's own pitch, whatever
the region could hold. Eighteen regions on the finished set carried one
line or none; eleven of them carried none.

The pitch is fitted to the region now — halved until it holds a couple of
lines, down to a floor where hatch stops reading as hatch — and a region
that cannot hold one even there is filled solid. The layout check reads
the same thing back off the finished sheet.
"""

import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402
import layout_check  # noqa: E402
import musa_writer as mw  # noqa: E402


def box(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def gap_box(w, h, pitch):
    """A w x h box placed so NO ANSI31 line at `pitch` falls inside it:
    its whole extent along the perpendicular, (w + h) / sqrt(2), lies
    between two lines. This is the shape of the failure — the real one
    is a 4 mm screw disc on a 1:2 sheet, 4 units against a 6.35-unit
    pitch — written as a box so the arithmetic is exact."""
    y0 = w + pitch * math.sqrt(2) / 2 - (w + h) / 2
    return box(0.0, y0, w, y0 + h)


SCREW = 4.0          # the M4 screw's cut, in sheet units at 1:2
PITCH = 6.35         # what a 1:2 sheet writes for ANSI31 at spacing 1.0


def sliver(length, thick, offset):
    """A thin rectangle lying ALONG the lines: its extent across them is
    exactly `thick`, however long its bounding box is."""
    c = s = math.sqrt(0.5)
    ox, oy = -offset * s, offset * c
    return [(ox, oy), (ox + length * c, oy + length * s),
            (ox + length * c - thick * s, oy + length * s + thick * c),
            (ox - thick * s, oy + thick * c)]


def hatch_fields(rec):
    """(pattern, scale, angle) of a HATCH record musa_writer wrote."""
    head, pattern = rec.split("\n")[0], rec.split("\n")[1]
    t = head.split()
    return pattern, round(float(t[-11]), 4), round(float(t[-10]), 4)


# ------------------------------------------- counting the lines a region gets

class HatchLinesInTest(unittest.TestCase):
    """MusaCAD lays ANSI31 out from the pattern origin at multiples of
    the perpendicular pitch, so the count is exact."""

    def test_a_wide_region_gets_many(self):
        self.assertGreater(mw.hatch_lines_in(box(0, 0, 100, 40), 6.35), 10)

    def test_a_region_under_one_pitch_can_get_none(self):
        self.assertEqual(
            mw.hatch_lines_in(gap_box(SCREW, SCREW, PITCH), PITCH), 0)

    def test_and_holds_one_when_the_pitch_is_halved(self):
        self.assertGreaterEqual(
            mw.hatch_lines_in(gap_box(SCREW, SCREW, PITCH), PITCH / 2), 1)

    def test_where_the_region_sits_is_what_decides_it(self):
        """The family is laid out from the pattern ORIGIN, so the same
        region half a pitch away is crossed."""
        moved = [(x, y + PITCH / 2)
                 for x, y in gap_box(SCREW, SCREW, PITCH)]
        self.assertGreaterEqual(mw.hatch_lines_in(moved, PITCH), 1)

    def test_the_count_is_taken_along_the_perpendicular(self):
        """A sliver lying ALONG the lines spans almost nothing across
        them, however long its bounding box is."""
        sl = sliver(200.0, 1.2, 0.24)
        self.assertEqual(mw.hatch_lines_in(sl, PITCH, 0.0), 0)
        # ...and across them it is crossed by line after line
        self.assertGreater(mw.hatch_lines_in(sl, PITCH, math.pi / 2), 10)

    def test_an_empty_loop_counts_nothing(self):
        self.assertEqual(mw.hatch_lines_in([], 6.35), 0)
        self.assertEqual(mw.hatch_lines_in(box(0, 0, 10, 10), 0.0), 0)


# --------------------------------------------------- fitting it to the region

class HatchFitTest(unittest.TestCase):

    def setUp(self):
        self.ctx = mw.SheetContext(1, 2)          # the real sheet's scale

    def test_a_region_that_already_reads_is_untouched(self):
        fit, solid = draw.hatch_fit(self.ctx, box(0, 0, 200, 60))
        self.assertEqual(fit, 1.0)
        self.assertFalse(solid)

    def test_the_screw_cut_gets_a_closer_pitch(self):
        loop = gap_box(SCREW, SCREW, PITCH)
        fit, solid = draw.hatch_fit(self.ctx, loop)
        self.assertFalse(solid)
        self.assertLess(fit, 1.0)
        pitch = self.ctx.mm(draw.ANSI31_PITCH_MM) * fit
        self.assertGreaterEqual(mw.hatch_lines_in(loop, pitch), 1)

    def test_it_never_goes_below_the_floor(self):
        """Closer than this the lines read as a smear, not as hatch."""
        fit, _solid = draw.hatch_fit(self.ctx, gap_box(0.6, 0.6, PITCH))
        self.assertGreaterEqual(self.ctx.mm(draw.ANSI31_PITCH_MM) * fit,
                                self.ctx.mm(draw.HATCH_PITCH_FLOOR_MM)
                                - 1e-9)

    def test_a_region_that_holds_nothing_at_the_floor_is_filled_solid(self):
        _fit, solid = draw.hatch_fit(self.ctx, sliver(200.0, 1.2, 0.24))
        self.assertTrue(solid)

    def test_one_line_is_not_hatch_yet(self):
        """A single line through a region is a line, not a pattern: the
        reader cannot tell it from an edge the part happens to have. The
        pitch is halved until the region holds a couple of them."""
        one = [(x, y + PITCH / 2)
               for x, y in gap_box(SCREW, SCREW, PITCH)]
        self.assertEqual(mw.hatch_lines_in(one, PITCH), 1)
        fit, solid = draw.hatch_fit(self.ctx, one)
        self.assertFalse(solid)
        self.assertLess(fit, 1.0)
        self.assertGreaterEqual(
            mw.hatch_lines_in(one, self.ctx.mm(draw.ANSI31_PITCH_MM) * fit),
            2)

    def test_the_six_styles_stay_apart(self):
        """Each style is halved from its OWN spacing, so two parts that
        meet in the cut are still told apart by their pitch."""
        small = gap_box(SCREW, SCREW, PITCH)
        a, _ = draw.hatch_fit(self.ctx, small, 1.0)
        b, _ = draw.hatch_fit(self.ctx, small, 1.6)
        self.assertNotEqual(a, b)


# ------------------------------------------------ what the section then draws

def groups(*loops):
    return [{"outer": [list(p) for p in lp], "holes": [],
             "instance": f"Asm/Part{i}"} for i, lp in enumerate(loops)]


class AssemblyHatchTest(unittest.TestCase):

    def setUp(self):
        self.ctx = mw.SheetContext(1, 2)

    def hatch(self, *loops):
        job = {"hatch_groups": groups(*loops)}
        return draw.assembly_hatches(self.ctx, job, (0.0, 0.0))

    def test_a_small_cut_is_hatched_close_rather_than_left_empty(self):
        loop = gap_box(SCREW, SCREW, PITCH)
        recs, _rep = self.hatch(loop)
        pattern, scale, angle = hatch_fields(recs[0])
        self.assertEqual(pattern, "ANSI31")
        self.assertLess(scale, self.ctx.mm(25.4))
        self.assertGreaterEqual(
            mw.hatch_lines_in(loop, 0.125 * scale, angle), 1)

    def test_and_the_report_says_which(self):
        _recs, rep = self.hatch(gap_box(SCREW, SCREW, PITCH),
                                box(0.0, 0.0, 200.0, 60.0))
        self.assertEqual(rep["close_hatched"], ["Asm/Part0"])

    def test_an_ordinary_cut_is_drawn_exactly_as_before(self):
        recs, rep = self.hatch(box(0.0, 0.0, 200.0, 60.0))
        _pattern, scale, _angle = hatch_fields(recs[0])
        self.assertAlmostEqual(scale, self.ctx.mm(25.4), places=6)
        self.assertEqual(rep["close_hatched"], [])

    def test_a_thin_cut_is_still_filled_solid(self):
        recs, rep = self.hatch(box(0.0, 0.0, 200.0, 1.0))
        self.assertEqual(hatch_fields(recs[0])[0], "SOLID")
        self.assertEqual(rep["solid_filled"], ["Asm/Part0"])

    def test_a_region_no_pitch_can_fill_is_filled_solid_too(self):
        recs, rep = self.hatch(sliver(200.0, 1.2, 0.24))
        self.assertEqual(hatch_fields(recs[0])[0], "SOLID")
        self.assertIn("Asm/Part0", rep["solid_filled"])


class PartSheetSectionTest(unittest.TestCase):
    """A part sheet's section has one part and the plain ANSI31 hatch —
    and the same rule, because the same region prints the same way."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 2)

    def test_an_ordinary_region_is_byte_for_byte_what_it_was(self):
        job = {"hatch_groups": [{"outer": [list(p) for p in
                                           box(0.0, 0.0, 200.0, 60.0)],
                                 "holes": []}]}
        rec = draw.section_hatches(self.ctx, job, (0.0, 0.0))[0]
        self.assertEqual(
            rec, mw.hatch([[(x, y) for x, y in box(0.0, 0.0, 200.0, 60.0)]],
                          "ANSI31", scale=self.ctx.mm(25.4)))

    def test_a_small_one_is_hatched_close(self):
        loop = gap_box(SCREW, SCREW, PITCH)
        job = {"hatch_groups": [{"outer": [list(p) for p in loop],
                                 "holes": []}]}
        rec = draw.section_hatches(self.ctx, job, (0.0, 0.0))[0]
        pattern, scale, angle = hatch_fields(rec)
        self.assertEqual(pattern, "ANSI31")
        self.assertGreaterEqual(
            mw.hatch_lines_in(loop, 0.125 * scale, angle), 1)


# ------------------------------------- and the finished sheet is read back

def sheet_with(*recs):
    return "MUSACAD 14\n" + "\n".join(recs) + "\nEND\n"


class LayoutCheckReadsItBackTest(unittest.TestCase):

    AREA = (0.0, 0.0, 800.0, 600.0)

    def found(self, text):
        return [f for f in layout_check.check_sheet(text, self.AREA, 0.5)
                if f["kind"] == "hatch-empty"]

    def test_an_empty_hatch_is_reported(self):
        rec = mw.hatch([list(gap_box(SCREW, SCREW, PITCH))], "ANSI31",
                       scale=50.8)
        found = self.found(sheet_with(rec))
        self.assertEqual(len(found), 1)
        self.assertIn("carries no hatch line", found[0]["what"])
        self.assertIn("reads as a hole", found[0]["what"])

    def test_one_that_holds_a_line_is_not(self):
        rec = mw.hatch([list(gap_box(SCREW, SCREW, PITCH))], "ANSI31",
                       scale=25.4)
        self.assertEqual(self.found(sheet_with(rec)), [])

    def test_a_solid_fill_is_not(self):
        rec = mw.hatch([list(gap_box(SCREW, SCREW, PITCH))], "SOLID")
        self.assertEqual(self.found(sheet_with(rec)), [])

    def test_a_solid_fill_is_not_read_for_LINES_AT_ALL(self):
        """However small the region: a solid fill is ink everywhere
        inside its boundary, so there is no pitch for it to fall
        between. Counted as a pattern it would be the emptiest region
        on the sheet — and it is the very answer the engine reached for
        when nothing could be hatched."""
        loop = sliver(200.0, 0.05, 0.03)
        rec = mw.hatch([list(loop)], "SOLID")
        self.assertEqual(mw.hatch_lines_in(loop, 0.125), 0)
        self.assertEqual(self.found(sheet_with(rec)), [])

    def test_the_finding_names_the_size_in_printed_millimetres(self):
        rec = mw.hatch([list(gap_box(SCREW, SCREW, PITCH))], "ANSI31",
                       scale=50.8)
        what = self.found(sheet_with(rec))[0]["what"]
        self.assertIn("2.0 x 2.0 mm printed", what)

    def test_it_fails_the_sheet(self):
        rec = mw.hatch([list(gap_box(SCREW, SCREW, PITCH))], "ANSI31",
                       scale=50.8)
        found = layout_check.check_sheet(sheet_with(rec), self.AREA, 0.5)
        self.assertTrue([f for f in layout_check.faults(found)
                         if f["kind"] == "hatch-empty"])


if __name__ == "__main__":
    unittest.main()
