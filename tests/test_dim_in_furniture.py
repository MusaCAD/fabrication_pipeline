# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A dimension line drawn through the revision table, reported by
nothing (issue #57).

Run with:  python3 -m unittest discover -s tests -v

The sheet: WQ-SSLXBT-TF07A-20 and the general arrangement, both A3
landscape, where an overall dimension on the TOP side of the view came
within 9.6 mm of the revision table — and on -22, with a TOTAL row in
the parts table, within 7.8 mm, its dimension line already spanning
under the table in x. One row more and the line and its extension lines
are drawn across the vendor's revision history.

Two things were missing, and they are the two halves of every rule in
this pipeline:

* the ENGINE — `_place_dim` tests the dimension's TEXT against
  `Layout.inside`, which has refused the template's blocks since issue
  #28, but tests the dim LINE's band with the "reserved" claims ignored
  (the parts-table band is reserved too, and a dimension line may run
  past that). So nothing stopped the line itself. `Layout.on_block`
  asks the question the band test never asked;
* the CHECK — check 0 reads the drawing's own ink inside the furniture
  (issue #47), and read only LINE, POLYLINE, ARC and CIRCLE records. A
  dimension's line and extension lines are not records at all: MusaCAD
  composes them from the DIM's def points at plot time, which is why
  `dim_ink` exists. They were invisible to it.

The real A3-landscape geometry is used here, measured off the project's
own widened template in printed millimetres: the sheet inside the
border, the drawing area, and the two blocks that travel with the right
edge and the top (issue #28).
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402
import layout_check as lc  # noqa: E402
import musa_writer as mw  # noqa: E402

# WQ-SSLXBT-TF07A-20's own geometry, in printed millimetres
SHEET = (7.0, 7.0, 406.0, 283.0)
AREA = (7.0, 72.0, 406.0, 262.0)
TITLE = ("title block", (228.0, 7.0, 406.0, 72.0))
REVS = ("revision table", (228.0, 262.0, 406.0, 283.0))
BLOCKS = [TITLE, REVS]
A = mw.P_ANNO


def sheet(*records) -> str:
    return "MUSACAD 14\n" + "\n".join(records) + "\nEND\n"


def kinds(found):
    return sorted(f["kind"] for f in found)


class TheCheckReadsTheDimensionsToo(unittest.TestCase):
    def dim_sheet(self, y):
        """A 240 mm overall dimension with its line at height y."""
        return sheet(mw.dim(0, (250.0, y - 30.0), (390.0, y - 30.0),
                            (320.0, y)))

    def test_a_dimension_line_in_the_revision_table_is_reported(self):
        found = lc.check_sheet(self.dim_sheet(270.0), SHEET, blocks=BLOCKS)
        self.assertEqual(kinds(found), ["ink-in-furniture"])
        self.assertIn("revision table", found[0]["what"])

    def test_it_names_the_dimension(self):
        found = lc.check_sheet(self.dim_sheet(270.0), SHEET, blocks=BLOCKS)
        self.assertIn("the 140 mm dimension", found[0]["what"])

    def test_it_says_how_far_in_the_ink_reaches(self):
        found = lc.check_sheet(self.dim_sheet(270.0), SHEET, blocks=BLOCKS)
        self.assertIn("reaches", found[0]["what"])

    def test_a_dimension_clear_of_the_table_is_not_reported(self):
        self.assertEqual(
            lc.check_sheet(self.dim_sheet(240.0), SHEET, blocks=BLOCKS), [])

    def test_an_extension_line_alone_is_enough(self):
        # the line sits below the table and the extension lines run UP
        # past their feet — into it
        text = sheet(mw.dim(0, (250.0, 272.0), (390.0, 272.0),
                            (320.0, 258.0)))
        found = lc.check_sheet(text, SHEET, blocks=BLOCKS)
        self.assertEqual(kinds(found), ["ink-in-furniture"])

    def test_the_title_block_is_read_the_same_way(self):
        text = sheet(mw.dim(0, (250.0, 40.0), (390.0, 40.0), (320.0, 20.0)))
        found = lc.check_sheet(text, SHEET, blocks=BLOCKS)
        self.assertIn("title block", found[0]["what"])

    def test_the_template_s_own_rules_are_not_the_drawing_s_ink(self):
        # the block's own lines are furniture, and furniture is handed in
        # verbatim (issue #47)
        rule = mw.line((228.0, 270.0), (406.0, 270.0))
        self.assertEqual(
            lc.check_sheet(sheet(rule), SHEET, blocks=BLOCKS,
                           furniture=[rule]), [])
        self.assertEqual(
            kinds(lc.check_sheet(sheet(rule), SHEET, blocks=BLOCKS)),
            ["ink-in-furniture"])


class Ctx:
    """Just enough sheet for a Layout: the real A3-landscape rects."""
    num, den = 1, 1
    sheet_area = SHEET
    draw_area = AREA
    blocks = BLOCKS

    def mm(self, v):
        return v


class TheEngineRefusesTheBand(unittest.TestCase):
    def test_on_block_knows_the_furniture(self):
        layout = draw.Layout(Ctx())
        self.assertTrue(layout.on_block((300.0, 265.0, 340.0, 268.0)))
        self.assertTrue(layout.on_block((300.0, 20.0, 340.0, 30.0)))
        self.assertFalse(layout.on_block((300.0, 200.0, 340.0, 210.0)))
        # it is the BAND that is asked, so a line just touching the
        # block's edge is on it
        self.assertTrue(layout.on_block((300.0, 258.0, 340.0, 263.0)))

    def test_a_dimension_is_moved_off_the_table(self):
        ctx = Ctx()
        layout = draw.Layout(ctx)
        # The first candidate's TEXT stands clear of the revision table
        # — `inside` has refused a label on a block since issue #28, so
        # a candidate it catches proves nothing — and its dimension LINE
        # runs through the table all the same. That is the band test's
        # own question, and the band test ignores the "reserved" claims
        # the blocks are made as.
        bad = (320.0, 255.0)
        good = (320.0, 240.0)

        def cand(line_pt):
            # the label sits BELOW the line, in the drawing area; the
            # band straddles the line itself
            return (line_pt,
                    (310.0, line_pt[1] - 10.0, 330.0, line_pt[1] - 6.0),
                    (250.0, line_pt[1] - 2.0, 390.0, line_pt[1] + 10.0))

        self.assertTrue(layout.inside(cand(bad)[1]),
                        "the fixture must put the LABEL in the clear")
        lp, _ink, _claim = draw._place_dim(
            ctx, layout, [cand(bad), cand(good)], "240")
        self.assertEqual(lp, good)

    def test_a_dimension_with_nowhere_clear_is_unresolved(self):
        ctx = Ctx()
        layout = draw.Layout(ctx)
        lp, ink, claim = draw._place_dim(
            ctx, layout,
            [((320.0, 270.0), (310.0, 270.0, 330.0, 274.0),
              (250.0, 268.0, 390.0, 272.0))], "240")
        self.assertIsNone(lp)
        self.assertIn("240", layout.unresolved)


if __name__ == "__main__":
    unittest.main()
