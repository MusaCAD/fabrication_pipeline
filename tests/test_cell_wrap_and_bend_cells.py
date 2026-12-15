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
            self.assertTrue(any(r.match(verify.shown(cell))
                            for r in verify.FURNITURE),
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


class _Ctx:
    """Just enough context: label_on_geom only needs mm()."""
    def mm(self, v):
        return v


class _Layout:
    def __init__(self):
        self.faults = []


class LabelOnGeometry(unittest.TestCase):
    """A dimension's value must not print across the part. _place_dim tests a
    label against other ANNOTATIONS and never against the drawing's own ink,
    so a diameter printed straight through a keyhole and the layout check
    passed the sheet -- it cannot see DIM labels at all, because MusaCAD
    composes them at plot time."""

    RECT = (10.0, 10.0, 20.0, 14.0)          # a label box

    def test_segment_through_the_label_is_seen(self):
        geom = [((5.0, 12.0), (25.0, 12.0))]          # straight through
        self.assertEqual(draw.label_on_geom(_Ctx(), geom, self.RECT), 1)

    def test_segment_ending_inside_is_seen(self):
        geom = [((15.0, 12.0), (15.0, 40.0))]         # an end in the text
        self.assertEqual(draw.label_on_geom(_Ctx(), geom, self.RECT), 1)

    def test_clear_paper_is_clear(self):
        geom = [((0.0, 0.0), (5.0, 0.0)), ((30.0, 30.0), (40.0, 30.0))]
        self.assertEqual(draw.label_on_geom(_Ctx(), geom, self.RECT), 0)

    def test_clear_candidates_come_first_and_order_is_stable(self):
        dirty = (1, (10.0, 10.0, 20.0, 14.0), None)
        clean_a = (2, (100.0, 100.0, 110.0, 104.0), None)
        clean_b = (3, (200.0, 100.0, 210.0, 104.0), None)
        geom = [((5.0, 12.0), (25.0, 12.0))]
        out = draw._clear_labels_first(_Ctx(), geom, [dirty, clean_a, clean_b])
        self.assertEqual([c[0] for c in out], [2, 3, 1],
                         "clear first, and clean_a stays before clean_b")

    def test_a_dimension_with_nowhere_clean_says_so(self):
        """It still goes down -- a value read badly beats no dimension -- but
        the sheet reports it, because nothing downstream can."""
        lay = _Layout()
        dirty = (1, (10.0, 10.0, 20.0, 14.0), None)
        geom = [((5.0, 12.0), (25.0, 12.0))]
        draw._clear_labels_first(_Ctx(), geom, [dirty], lay, "dim-w-50")
        self.assertEqual(len(lay.faults), 1)
        self.assertIn("dim-label-on-ink", lay.faults[0])
        self.assertIn("dim-w-50", lay.faults[0])

    def test_no_geometry_means_no_reordering_and_no_fault(self):
        lay = _Layout()
        cands = [(1, self.RECT, None), (2, self.RECT, None)]
        self.assertEqual(draw._clear_labels_first(_Ctx(), (), cands, lay, "x"),
                         cands)
        self.assertEqual(lay.faults, [])


class _WideCtx:
    """A context on a bigger paper: widened right AND up."""
    def __init__(self, dx, dy):
        self.geom = {"widen": (dx, dy)}

    def fx(self, x):
        return x + self.geom["widen"][0]

    def fy(self, y):
        return y + self.geom["widen"][1]


class RevisionRowsOnBiggerPaper(unittest.TestCase):
    """The revision table hugs the sheet's right edge AND its top. fx alone
    was enough while the only wider papers were LANDSCAPE, where the height
    does not change; on A3 portrait the rows were written 683.7 units below
    their own table and every cell of it printed '-'."""

    DX, DY = 544.265, 683.736          # the real A3-portrait widening

    def test_rows_travel_with_the_top_and_the_right_edge(self):
        rows = draw.rev_row_positional({}, {}, _WideCtx(self.DX, self.DY))
        self.assertTrue(rows)
        ys = {r["y"] for r in rows}
        self.assertEqual(ys, {y + self.DY for y in draw.REV_ROW_YS[:1]},
                         "one default INITIAL RELEASE row, moved up")
        xs = sorted({r["x"] for r in rows})
        self.assertEqual(xs, sorted(x + self.DX for x in draw.REV_COLS))

    def test_a4_is_unchanged(self):
        """widen is (0, 0) on A4, so every sheet drawn before keeps its row."""
        rows = draw.rev_row_positional({}, {}, _WideCtx(0.0, 0.0))
        self.assertEqual({r["y"] for r in rows}, set(draw.REV_ROW_YS[:1]))

    def test_the_row_still_carries_its_values(self):
        rows = draw.rev_row_positional({}, {}, _WideCtx(self.DX, self.DY))
        vals = [r["new"] for r in rows]
        self.assertIn("INITIAL RELEASE", vals)
        self.assertIn("00", vals)
        self.assertIn("Er. P. PRANAY", vals)


class CellInkFitsItsRow(unittest.TestCase):
    """The test that was missing. fit_cell_text was checked against my own
    model of the line pitch, and the model was wrong: MTEXT's `line_spacing`
    is a MULTIPLIER on its 5/3 base pitch, not the pitch, so a value of 1.2
    gave 2.0 h of leading rather than 1.2 h. Two lines then stood 37.5 units
    tall in a 30-unit row and the row's top rule printed through the middle of
    the first line on 15 sheets of a real pack.

    So this asserts the ink height MusaCAD will actually lay down, computed
    the way mtext_ink computes it, and not the way fit_cell_text assumes it.
    """

    MATERIALS = (
        "SILICONE 1.5 THK", "AA5052-H32, 2.0 THK", "AISI 304, 2.0 THK",
        "GI SHEET SGCC 1.0", "PC UV-STAB V-0 2.5", "AISI 301 SP TEMPER 0.5",
        "AA6063-T6 BLACK ANODISED", "EN AC-44300", "PPS GF40", "-",
    )

    def _col(self, key="material"):
        return next(xr - xl for k, xl, xr in mw.PARTS_COLS if k == key)

    def test_ink_fits_the_row_with_margin(self):
        col_w = self._col()
        for v in self.MATERIALS:
            lines, h = mw.fit_cell_text(v, col_w, mw.PARTS_ROW_H)
            ink = (len(lines) * h
                   * mw.MTEXT_LINE_SPACING * mw.PARTS_CELL_SPACING)
            self.assertLessEqual(
                ink, mw.PARTS_ROW_H,
                f"{v!r} lays down {ink:.2f} units in a {mw.PARTS_ROW_H:.2f} "
                f"row: the rule would print through it")
            self.assertGreaterEqual(
                (mw.PARTS_ROW_H - ink) / 2 * 0.180175, 0.3,
                f"{v!r} has under 0.3 mm of margin")

    def test_ink_fits_every_column(self):
        """A long value in a NARROW column wraps to more lines, which is where
        the height runs out first."""
        for key, xl, xr in mw.PARTS_COLS:
            lines, h = mw.fit_cell_text("AA5052-H32, 2.0 THK", xr - xl,
                                        mw.PARTS_ROW_H)
            ink = (len(lines) * h
                   * mw.MTEXT_LINE_SPACING * mw.PARTS_CELL_SPACING)
            self.assertLessEqual(ink, mw.PARTS_ROW_H, f"column {key!r}")


class PictorialIsNotReserved(unittest.TestCase):
    """A dimension may not end inside the pictorial frame. The stamp is
    opaque, so a dimension line or extension line that reaches into it is
    simply not printed -- which is how a 196 dimension came to stop on the
    frame's edge. The box used to claim kind "reserved" alongside the
    parts-table band, and the dim-band test ignores "reserved" by design."""

    def test_claim_kind_is_distinct(self):
        src = (ROOT / "src" / "draw.py").read_text()
        self.assertIn('"pictorial-box", "pictorial")', src)
        self.assertNotIn('"pictorial-box", "reserved")', src)

    def test_dim_band_does_not_ignore_it(self):
        src = (ROOT / "src" / "draw.py").read_text()
        i = src.index("layout.collides(band, ignore=")
        line = src[i:src.index("\n", i)]
        self.assertNotIn("pictorial", line,
                         "the dim band must NOT ignore the pictorial")
        self.assertIn("reserved", line, "the table band is still ignored")

    def test_centring_still_excludes_it(self):
        """It is placed in the corner by design, so it must stay out of the
        centring sum or it drags the views off centre."""
        src = (ROOT / "src" / "draw.py").read_text()
        self.assertIn('c[5] not in ("reserved", "pictorial")', src)


class AnnotationArrowheadsCarryTheirProps(unittest.TestCase):
    """A feature-control frame's leader was magenta and its arrowhead black:
    arrowhead() took no props, so every caller got the drawing's own ink. The
    cutting plane's sight arrows DO want that, which is why it is the default,
    but an annotation's arrowhead must match its annotation."""

    # a HATCH record carries its props on the FIRST line and the pattern
    # name on the second, so the props are not at the end of the record
    def _props_line(self, rec):
        self.assertTrue(rec.startswith("HATCH"))
        return rec.splitlines()[0]

    def test_default_is_the_drawing_ink(self):
        rec = draw.arrowhead((0.0, 0.0), (1.0, 0.0), 2.5)
        self.assertTrue(self._props_line(rec).endswith(mw.P))

    def test_annotation_props_are_honoured(self):
        rec = draw.arrowhead((0.0, 0.0), (1.0, 0.0), 2.5, props=mw.P_ANNO)
        self.assertTrue(self._props_line(rec).endswith(mw.P_ANNO))
        self.assertNotEqual(mw.P_ANNO, mw.P)
        self.assertNotEqual(rec, draw.arrowhead((0.0, 0.0), (1.0, 0.0), 2.5))

    def test_the_fcf_leader_passes_them(self):
        src = (ROOT / "src" / "draw.py").read_text()
        i = src.index("on a SURFACE the leader ends in an arrowhead")
        self.assertIn("props=mw.P_ANNO", src[i:i + 500])
