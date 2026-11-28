# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""DIR is where the metal goes, not the model's invert flag (issue #36).

Run with:  python3 -m unittest discover -s tests -v

`invert` is an input to SheetMetal, and its sense depends on which edge the
wall grows from: on the project's own box invert=False folds toward +Z, and
on seven of its other formed parts the same flag folds toward -Z. Printed
straight into a DIR column it therefore told the vendor to bend toward the
reader on parts where the metal goes away, with nothing on the sheet to
tell the two apart — and a sheet-metal part bent the wrong way is scrap.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402


def part(bends, view="+Z"):
    return {"flat_pattern": {"enabled": True, "view": view, "bends": bends}}


def bend(**kw):
    b = {"angle_deg": 90.0, "radius_mm": 2.0, "length_mm": 20.0,
         "invert": False}
    b.update(kw)
    return b


def dirs(p):
    return [r[3] for r in draw.bend_rows(p)]


class MeasuredDirectionTest(unittest.TestCase):
    def test_toward_the_viewed_face_reads_up(self):
        self.assertEqual(dirs(part([bend(toward="+Z")])), ["UP"])

    def test_away_from_it_reads_down(self):
        self.assertEqual(dirs(part([bend(toward="-Z")])), ["DOWN"])

    def test_the_invert_flag_does_not_decide_it(self):
        # the real case: invert=False on both, folding opposite ways
        self.assertEqual(
            dirs(part([bend(invert=False, toward="+Z"),
                       bend(invert=False, toward="-Z")])),
            ["UP", "DOWN"])
        # and invert=True does not mean DOWN either
        self.assertEqual(dirs(part([bend(invert=True, toward="+Z")])),
                         ["UP"])

    def test_it_is_relative_to_the_face_this_sheet_shows(self):
        # the same bend, drawn from the other side, reads the other way
        self.assertEqual(dirs(part([bend(toward="+Z")], view="-Z")),
                         ["DOWN"])


class OlderAnalysisTest(unittest.TestCase):
    """An analysis written before the measurement existed carries no
    `toward`; the sheet still draws, by the flag it has."""

    def test_it_falls_back_to_the_flag(self):
        self.assertEqual(dirs(part([bend(), bend(invert=True)])),
                         ["UP", "DOWN"])

    def test_the_rest_of_the_row_is_unchanged(self):
        row = draw.bend_rows(part([bend(angle_deg=90, radius_mm=2.0,
                                        length_mm=21.9, toward="-Z")]))[0]
        self.assertEqual(row, ("1", "90%%d", "R2", "DOWN", "21.9"))


if __name__ == "__main__":
    unittest.main()
