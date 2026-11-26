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

import draw  # noqa: E402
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


class MaterialDensity(unittest.TestCase):
    """A name table is always incomplete, so the families must catch the
    standard designations and an unknown must NOT become mild steel."""

    KNOWN = {
        "AA5052-H32, 2.0 THK": 2.70,
        "AA6063-T6 BLACK ANODISED": 2.70,
        "AISI 304, 2.0 THK": 7.90,
        "AISI 301 SP TEMPER 0.5": 7.90,
        "GI SHEET SGCC 1.0": 7.85,
        "EN AC-44300": 2.74,
        "PPS GF40": 1.65,
        "SILICONE 1.5 THK": 1.25,
        "FR4, 1.6 THK": 1.85,
        "MILD STEEL": 7.85,
        "POLYCARBONATE, CLEAR": 1.20,
    }

    def test_designations_resolve(self):
        for material, rho in self.KNOWN.items():
            self.assertEqual(draw.material_density(material), rho, material)

    def test_unknown_is_not_silently_steel(self):
        """The whole fault: 24 sheets printed a steel mass for aluminium."""
        for material in ("UNOBTAINIUM", "SOME NEW ALLOY", "", None):
            self.assertIsNone(draw.material_density(material),
                              f"{material!r} must not resolve")

    def test_aluminium_box_weighs_what_the_model_says(self):
        rho = draw.material_density("AA5052-H32, 2.0 THK")
        self.assertAlmostEqual(224280 * rho * 1e-6, 0.605, places=2)


class FlatBlankIsNotImpossible(unittest.TestCase):
    """The blank a part folds FROM is bigger than the part, and that cutting
    size has to be on the drawing. The wall rail folds to 295 mm from a
    339.8 mm blank, and the impossible test read that against the folded
    bounding box and called the cutting size a model coordinate."""

    BBOX = (295.0, 94.0, 44.0)
    FLAT = {"flat_pattern": {"blank_mm": [339.796459, 123.592919]}}

    def _impossible(self, part, label):
        found = verify.check_sheet(
            {}, part, "MUSACAD 14\nEND\n",
            [{"label": label}], self.BBOX, ())
        return [f for f in found if f["kind"] == "impossible"]

    def test_blank_dimension_is_allowed(self):
        for label in ("339.80", "123.59"):
            self.assertEqual(self._impossible(self.FLAT, label), [],
                             f"{label} is the blank, not a stray coordinate")

    def test_a_real_stray_is_still_caught(self):
        """Past the blank it is a coordinate again."""
        self.assertTrue(self._impossible(self.FLAT, "906.00"))

    def test_without_a_flat_pattern_the_old_limit_holds(self):
        self.assertTrue(self._impossible({}, "339.80"))


class UncheckedIsNeverWaived(unittest.TestCase):
    """A missing harness leaves no DIM labels to read, so the value check
    passes on the text alone and says nothing about a single dimension. That
    reads exactly like a real pass, so it is reported and cannot be waived."""

    def test_not_waivable(self):
        finding = [{"kind": "unchecked", "what": "no dimension was checked",
                    "found": "", "waivable": False}]
        live, done = verify.waived(finding, ["no dimension was checked"])
        self.assertEqual(len(live), 1)
        self.assertEqual(done, [])
