# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A wrapped title-block cell still says what it said, and a bend table's own
cells are furniture, not unexplained values.

Run with:  python3 -m unittest discover -s tests -v

Both faults came off a real pack. A material stated as "AA5052-H32, 2.0 THK"
printed as "AA5052-H32 2.0 THK" because the wrap split on the comma and threw
it away, and the value check read that as the sheet contradicting the
manifest. The bend table then printed "90%%d" and "R2" in its ANGLE and IN. R
columns, which the same check reported as values the manifest never stated --
38 of them across one pack, enough to block /export.
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

import musa_writer as mw  # noqa: E402
import verify  # noqa: E402


class CellWrap(unittest.TestCase):
    CASES = (
        "AA5052-H32, 2.0 THK",
        "AISI 304, 2.0 THK",
        "SILICONE 1.5 THK, 40 SHA",
        "SGCC PRE-GALVANISED STEEL, 1.0 THK",
        "EN AC-44300 (A413) DIE CAST",
        "PPS GF40",
        "-",
    )

    def test_wrap_preserves_the_text(self):
        """However many lines it takes, the cell reads the same."""
        for v in self.CASES:
            for nl in (1, 2, 3):
                lines = mw._wrap_cell(v, nl)
                self.assertEqual(" ".join(lines), v,
                                 f"{v!r} wrapped to {nl} lines became {lines!r}")

    def test_fit_returns_usable_height(self):
        """A material spec fits the MATERIAL column without going under the
        legibility floor, which is what forces the wrap in the first place."""
        col_w = next(xr - xl for key, xl, xr in mw.PARTS_COLS
                     if key == "material")
        for v in ("AA5052-H32, 2.0 THK", "AISI 304, 2.0 THK"):
            lines, h = mw.fit_cell_text(v, col_w, mw.PARTS_ROW_H)
            self.assertEqual(" ".join(lines), v)
            self.assertGreaterEqual(h, mw.TB_TEXT_H * mw.PARTS_TEXT_FLOOR,
                                    f"{v!r} fell below the text floor")


class BendTableCells(unittest.TestCase):
    def test_cells_are_furniture(self):
        """The ANGLE, IN. R and DIR columns are the pipeline's own text."""
        for cell in ("90%%d", "45%%d", "22.5%%d", "R2", "R1.5", "UP", "DOWN"):
            self.assertTrue(any(r.match(cell) for r in verify.FURNITURE),
                            f"{cell!r} is not recognised as furniture")

    def test_real_values_are_not_swallowed(self):
        """The patterns must not excuse something a drawing really states."""
        for cell in ("90 UP", "R2 TYP", "%%c12.5 DOWN", "UPPER"):
            self.assertFalse(any(r.match(cell) for r in verify.FURNITURE),
                             f"{cell!r} was wrongly treated as furniture")


if __name__ == "__main__":
    unittest.main()
