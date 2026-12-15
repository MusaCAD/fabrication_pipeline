# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A symmetric tolerance printed its control code, and nothing saw it
(issue #54, MusaCAD issue #164).

Run with:  python3 -m unittest discover -s tests -v

The real sheet: WQ-SSLXBT-TF07A-08, the probe spacer, with

    {"view": "front", "orient": "h", "a": [535, 15], "b": [584, 15],
     "tol_sym": 0.1}

The pipeline wrote DIMPOST `<> %%p0.10` and MusaCAD composed the label
`49 %%p0.10` — its own three characters, not the plus-minus sign. A
dimension's own prefix and suffix go through MusaCAD's code substitution
and a STYLE's DIMPOST goes through nothing, so the code reached the
paper. The value check passed it, because the manifest spells the symbol
`%%p` too and both sides were read raw.

Two things had to change. The file now carries the GLYPH in DIMPOST,
which the stroke font draws; and the value check reads both sides AS THE
SHEET PRINTS THEM, so a code that was not expanded can no longer match
the code the manifest states. A code left in a composed dimension label
is a finding of its own, and no waiver covers it.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402
import musa_writer as mw  # noqa: E402
import verify  # noqa: E402


# ------------------------------------------- the codes, as MusaCAD reads

class SubstituteTextTest(unittest.TestCase):
    """musacad::core::text::substitute_text_codes, mirrored."""

    def test_the_three_the_drawings_use(self):
        self.assertEqual(mw.substitute_text("%%p0.05"), "±0.05")
        self.assertEqual(mw.substitute_text("%%c40 H7"), "⌀40 H7")
        self.assertEqual(mw.substitute_text("0%%d REF"), "0° REF")

    def test_the_hole_callout_aliases(self):
        self.assertEqual(mw.substitute_text("%%b%%h%%v"),
                         "⌴↧⌵")

    def test_the_case_does_not_matter(self):
        self.assertEqual(mw.substitute_text("%%P1 %%C2 %%D3"),
                         "±1 ⌀2 °3")

    def test_a_literal_percent(self):
        self.assertEqual(mw.substitute_text("50%%% CU"), "50% CU")

    def test_a_decoration_toggle_carries_no_glyph(self):
        self.assertEqual(mw.substitute_text("%%oREF%%o"), "REF")

    def test_the_numeric_form_is_latin_1(self):
        self.assertEqual(mw.substitute_text("%%176C"), "°C")

    def test_out_of_range_stays_as_it_stands(self):
        self.assertEqual(mw.substitute_text("%%300"), "%%300")

    def test_an_unknown_code_keeps_its_own_characters(self):
        self.assertEqual(mw.substitute_text("%%x"), "%%x")
        self.assertEqual(mw.substitute_text("100%%"), "100%%")

    def test_the_unicode_escape(self):
        self.assertEqual(mw.substitute_text("\\U+2316"), "⌖")
        self.assertEqual(mw.substitute_text("\\U+zzzz"), "\\U+zzzz")

    def test_plain_text_is_untouched(self):
        for s in ("M6 x 1 - 6H", "(<>)", "<> +0.2/0", "SECTION A-A"):
            self.assertEqual(mw.substitute_text(s), s)


# -------------------------------------------------- what goes in DIMPOST

class DimpostCarriesTheGlyphTest(unittest.TestCase):

    def test_a_symmetric_tolerance_is_written_as_the_sign(self):
        rec = mw.dimunits(2, post=draw.dim_tol_post(draw.tol_text(0.1, True)))
        self.assertIn("±0.10", rec)
        self.assertNotIn("%%p", rec)

    def test_the_record_is_still_fifteen_tokens(self):
        rec = mw.dimunits(2, post=draw.dim_tol_post(draw.tol_text(0.1, True)))
        self.assertEqual(len(rec.split(" ")), 15)
        # the space inside DIMPOST is still carried as \x1f, so the field
        # is one token and the measurement mark is untouched
        self.assertEqual(rec.split(" ")[13], "<>\x1f±0.10")

    def test_a_deviation_tolerance_is_byte_for_byte_what_it_was(self):
        self.assertEqual(mw.dimunits(2, post=draw.dim_tol_post("+0.2/0")),
                         "DIMUNITS 2 2 0 0 1.0 0 0 0 2 2 25.4 0 "
                         "<>\x1f+0.2/0 -")

    def test_a_reference_dimension_is_too(self):
        self.assertEqual(mw.dimunits(3, post=draw.REF_POST),
                         "DIMUNITS 3 2 0 0 1.0 0 0 0 2 2 25.4 0 (<>) -")

    def test_the_pipeline_still_spells_it_with_the_code(self):
        """The manifest, this module and CLAUDE.md all say "%%p": the
        expansion belongs at the file's edge, not in the vocabulary."""
        self.assertEqual(draw.tol_text(0.05, True), "%%p0.05")


# -------------------------------------------- the check reads what prints

def sheet_with(label_dims, printed=()):
    """A one-dimension manifest and the sheet that draws it."""
    m = {"drawn_by": ""}
    part = {"part_id": "01", "description": "SPACER", "drg_no": "X-01",
            "material": "SS", "scale": "1:1",
            "location_dims": [{"view": "front", "orient": "h",
                               "a": [535.0, 15.0], "b": [584.0, 15.0],
                               "tol_sym": 0.1}]}
    text = "MUSACAD 14\n"
    for p in printed:
        text += f"MTEXT 0.0 0.0 0.0 4.0 0.0 1.0 1.0 0 0 6 255 0 255 0 25\n" \
                f"{p}\n\n"
    text += "END\n"
    dims = [{"label": lab} for lab in label_dims]
    return m, part, text, dims


class TheValueCheckReadsRenderedTextTest(unittest.TestCase):

    def claims(self, part):
        return verify.stated_values({"drawn_by": ""}, part)

    def test_a_stated_code_is_claimed_as_its_glyph(self):
        part = {"part_id": "01", "callouts": [{"text": "%%c6.5 THRU"}]}
        texts = [c["text"] for c in self.claims(part)]
        self.assertIn("⌀6.5 THRU", texts)
        self.assertNotIn("%%c6.5 THRU", texts)

    def test_the_sheet_printing_the_glyph_satisfies_it(self):
        m, part, text, dims = sheet_with(["49 ±0.10"])
        found = [f for f in verify.check_sheet(m, part, text, dims)
                 if "title block" not in f["what"]]
        self.assertEqual(found, [])

    def test_the_sheet_printing_the_code_does_not(self):
        """The whole bug: both sides raw, so the code matched the code."""
        m, part, text, dims = sheet_with(["49 %%p0.10"])
        found = verify.check_sheet(m, part, text, dims)
        kinds = {f["kind"] for f in found}
        self.assertIn("changed", kinds)
        self.assertIn("unrendered", kinds)

    def test_the_unrendered_finding_names_the_code_and_what_is_meant(self):
        m, part, text, dims = sheet_with(["49 %%p0.10"])
        bad = [f for f in verify.check_sheet(m, part, text, dims)
               if f["kind"] == "unrendered"][0]
        self.assertIn("'%%p'", bad["what"])
        self.assertIn("49 ±0.10", bad["what"])

    def test_no_waiver_covers_it(self):
        m, part, text, dims = sheet_with(["49 %%p0.10"])
        found = [f for f in verify.check_sheet(m, part, text, dims)
                 if f["kind"] == "unrendered"]
        live, waived = verify.waived(found, ["unrendered", "%%p", "49"])
        self.assertEqual(waived, [])
        self.assertEqual(len(live), 1)

    def test_a_clean_label_raises_nothing(self):
        m, part, text, dims = sheet_with(["49 ±0.10", "(42)", "12.50"])
        self.assertEqual([f for f in verify.check_sheet(m, part, text, dims)
                          if f["kind"] == "unrendered"], [])

    def test_a_printed_glyph_is_not_an_extra_value(self):
        """The sheet's own furniture is matched rendered too, or a bare
        diameter dim would read as a value nobody asked for."""
        m, part, text, dims = sheet_with(
            ["49 ±0.10"], printed=["⌀12.50", "45°"])
        self.assertEqual([f for f in verify.check_sheet(m, part, text, dims)
                          if f["kind"] == "extra"], [])


if __name__ == "__main__":
    unittest.main()
