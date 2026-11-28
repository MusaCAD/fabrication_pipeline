# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""The bend table claims no direction it cannot establish (issue #36).

Run with:  python3 -m unittest discover -s tests -v

It used to print SheetMetal's `invert` flag as a DIR column of UP/DOWN.
`invert` is an INPUT, and its sense depends on which edge the wall grows
from: on a project's folded box invert=False folds toward +Z, and on seven
of its other formed parts the same flag folds the other way. So the column
told the vendor to fold toward the reader where the metal goes away, with
nothing on the sheet to tell the rows apart, and a formed part bent the
wrong way is scrap.

Measuring the direction covers only the FIRST bend of a chain — a sibling
has already grown the bounding box — so 16 of that project's 25 bends
could not be established and fell back to the flag being replaced. The
column is gone. `toward` is still recorded per bend, measured, for
whatever can later establish the rest; the fold directions the vendor
needs are in the folded views the sheet draws and in the STEP that ships.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402


def bend(**kw):
    b = {"angle_deg": 90.0, "radius_mm": 2.0, "length_mm": 20.0,
         "invert": False}
    b.update(kw)
    return b


def part(bends, view="+Z"):
    return {"flat_pattern": {"enabled": True, "view": view, "bends": bends}}


class NoDirectionColumnTest(unittest.TestCase):
    def test_the_header_does_not_offer_one(self):
        self.assertNotIn("DIR", draw.BEND_HEADERS)
        self.assertEqual(draw.BEND_HEADERS,
                         ("NO.", "ANGLE", "IN. R", "FLANGE"))

    def test_a_row_is_the_numbers_and_nothing_inferred(self):
        rows = draw.bend_rows(part([bend(length_mm=71.0)]))
        self.assertEqual(rows, [("1", "90%%d", "R2", "71")])

    def test_the_row_width_matches_the_header(self):
        rows = draw.bend_rows(part([bend(), bend(invert=True)]))
        for r in rows:
            self.assertEqual(len(r), len(draw.BEND_HEADERS))

    def test_the_invert_flag_changes_nothing_on_the_sheet(self):
        # the whole point: two bends differing only in that flag print the
        # same, rather than one of them printing a direction that is wrong
        a = draw.bend_rows(part([bend(invert=False)]))
        b = draw.bend_rows(part([bend(invert=True)]))
        self.assertEqual(a, b)

    def test_a_measured_direction_changes_nothing_either(self):
        # it is recorded, not printed, until every row can carry one
        a = draw.bend_rows(part([bend(toward="+Z")]))
        b = draw.bend_rows(part([bend(toward="-Z")]))
        self.assertEqual(a, b)

    def test_bends_are_numbered_in_the_order_the_part_is_formed(self):
        rows = draw.bend_rows(part([bend(length_mm=71.0),
                                    bend(length_mm=8.0)]))
        self.assertEqual([r[0] for r in rows], ["1", "2"])
        self.assertEqual([r[3] for r in rows], ["71", "8"])

    def test_no_bends_is_no_table(self):
        self.assertEqual(draw.bend_rows(part([])), [])
        self.assertEqual(draw.bend_rows({}), [])


if __name__ == "__main__":
    unittest.main()
