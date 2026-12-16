# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A character the font cannot draw prints as a gap (issue #69).

Run with:  python3 -m unittest discover -s tests -v

The real failure: a label containing an EN DASH — "CONCEPT – NOT FOR
MANUFACTURE" — was written to the sheet and plotted, and the stroke font
drew nothing for that character. The pen advanced a full cell and moved
on, so the paper read "CONCEPT   NOT FOR MANUFACTURE". Both checks
passed: the value check compared the text STORED in the .musa with the
manifest, and the stored text was right; the layout check does not look
at glyphs at all. It happened in a diagram sheet's notes and in the
title block's DESCRIPTION.

So the drawing said something the manifest did not, with everything
green. The check has to be made at the GLYPH, which is what this is: the
font's own table (verified here against the font's source), the lock
reading every stated string before a sheet is drawn, and the value check
reading both sides of the finished one.
"""

import json
import subprocess
import sys
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import manifest  # noqa: E402
import musa_writer as mw  # noqa: E402
import stroke_font as sf  # noqa: E402
import verify  # noqa: E402

from test_value_check import part_with, sheet_of  # noqa: E402

EN_DASH = "–"
FONT_SRC = Path("/home/pranay/projects/musa_cad/src/core/text/"
                "stroke_font.cpp")


# ------------------------------------------------ the font's own table

@unittest.skipUnless(FONT_SRC.exists(),
                     "the MusaCAD source tree is not here")
class TheFontsOwnTableTest(unittest.TestCase):
    """This module is a transcription, so it is read back against the
    font it was transcribed from: musa_cad's stroke_font.cpp, whose
    `has_glyph` is the engine's own answer to the same question. A glyph
    added or removed upstream shows up here rather than on paper."""

    @classmethod
    def setUpClass(cls):
        import re
        src = FONT_SRC.read_text()
        cls.ascii = {"0"}       # the digit zero is its own glyph function
        for m in re.finditer(r"\{'((?:\\.|[^']))',\s*\"", src):
            c = m.group(1)
            cls.ascii.add({"\\\\": "\\", "\\'": "'"}.get(c, c))
        cls.cps = {int(x, 16) for x in
                   re.findall(r"t\.emplace\(0x([0-9A-Fa-f]+)", src)}
        cls.cps |= {int(x, 16) for x in
                    re.findall(r"\{0x([0-9A-Fa-f]+),\s*[\"']", src)}

    def test_every_printable_ascii_character_is_drawn(self):
        self.assertEqual(self.ascii, set(sf.ASCII))

    def test_the_symbols_are_the_font_s_own_set(self):
        self.assertEqual(self.cps, set(sf.SYMBOLS))

    def test_and_nothing_here_is_made_up(self):
        for cp in sf.SYMBOLS:
            self.assertIn(cp, self.cps, f"U+{cp:04X}")


# ------------------------------------------------------- the table used

class WhatItCanDrawTest(unittest.TestCase):

    def test_the_letters_the_digits_and_the_punctuation(self):
        for ch in "ABZabz0123456789.,-+/()%$&@[]{}^_`|~!?#*'\"<>=:;\\":
            self.assertTrue(sf.drawable(ch), ch)

    def test_the_drafting_symbols_the_pipeline_writes(self):
        for ch in "°±⌀×Ω⌯⟂":
            self.assertTrue(sf.drawable(ch), ch)

    def test_the_codes_the_pipeline_spells_become_drawable_glyphs(self):
        # every control code musa_writer expands must land on a glyph —
        # the sheet carries the glyph, not the code (issue #54)
        for code in ("%%c", "%%p", "%%d", "%%b", "%%h", "%%v"):
            self.assertEqual(sf.undrawable(mw.substitute_text(code)), [],
                             code)

    def test_the_en_dash_is_not_drawn_though_the_em_dash_is(self):
        self.assertFalse(sf.drawable(EN_DASH))
        self.assertTrue(sf.drawable("—"))

    def test_the_typography_a_word_processor_inserts(self):
        for ch in "‘’“”… −":
            self.assertFalse(sf.drawable(ch), ch)

    def test_a_space_is_not_a_missing_character(self):
        for ch in " \t\n\r":
            self.assertTrue(sf.drawable(ch), repr(ch))


class UndrawableTest(unittest.TestCase):

    def test_a_clean_string_names_nothing(self):
        self.assertEqual(sf.undrawable("CONCEPT - NOT FOR MANUFACTURE"), [])

    def test_it_names_the_character(self):
        self.assertEqual(sf.undrawable(f"A {EN_DASH} B"), [EN_DASH])

    def test_each_once_in_the_order_they_appear(self):
        self.assertEqual(sf.undrawable(f"… {EN_DASH} …"),
                         ["…", EN_DASH])

    def test_it_reads_whatever_it_is_given(self):
        self.assertEqual(sf.undrawable(None), [])
        self.assertEqual(sf.undrawable(42), [])


class AsPrintedTest(unittest.TestCase):
    """What the READER sees: the glyph is missing, but the pen still
    advances a whole cell, so its place is a blank one letter wide."""

    def test_the_character_becomes_a_blank(self):
        self.assertEqual(sf.as_printed(f"CONCEPT {EN_DASH} NOT"),
                         "CONCEPT   NOT")

    def test_a_drawable_string_is_itself(self):
        self.assertEqual(sf.as_printed("⌀40 ±0.05"), "⌀40 ±0.05")


class WhatToWriteInsteadTest(unittest.TestCase):

    def test_every_one_of_them_is_a_character_the_font_cannot_draw(self):
        # a replacement offered for a character that prints perfectly
        # well would be a change nobody needs to make
        for ch in sf.INSTEAD:
            self.assertFalse(sf.drawable(ch), ch)

    def test_and_every_replacement_prints(self):
        for ch, fix in sf.INSTEAD.items():
            self.assertEqual(sf.undrawable(fix), [], f"{ch} -> {fix}")

    def test_the_en_dash_is_a_hyphen(self):
        self.assertEqual(sf.INSTEAD[EN_DASH], "-")


class DescribeTest(unittest.TestCase):

    def test_it_names_the_code_point_and_the_character(self):
        said = sf.describe(EN_DASH)
        self.assertIn("U+2013", said)
        self.assertIn("EN DASH", said)

    def test_a_symbol_is_named_as_a_drawing_knows_it(self):
        self.assertIn("DIAMETER", sf.describe("⌀"))


class ProblemTest(unittest.TestCase):

    def test_clean_text_is_no_problem(self):
        self.assertIsNone(sf.problem("PLATE - TOP", "who"))

    def test_it_names_who_the_character_the_fix_and_the_paper(self):
        said = sf.problem(f"CONCEPT {EN_DASH} NOT", "note 1")
        self.assertIn("note 1", said)
        self.assertIn("U+2013", said)
        self.assertIn("'-'", said)
        self.assertIn("'CONCEPT   NOT'", said)

    def test_what_has_to_have_a_glyph_is_what_is_DRAWN(self):
        # the manifest spells the symbol with its code and MusaCAD draws
        # the glyph, so the code is read through substitute_text first
        self.assertIsNone(sf.problem("%%c40", "c",
                                     mw.substitute_text("%%c40")))
        written = "A \\U+2013 B"      # the escape, as the manifest has it
        said = sf.problem(written, "c", mw.substitute_text(written))
        self.assertIn("U+2013", said)
        self.assertIn("EN DASH", said)
        self.assertIn("'A   B'", said)  # what the sheet would print


class TheCommandLineTest(unittest.TestCase):
    """`python3 src/stroke_font.py` — the documented list, and a check a
    manifest can be put through before it is drawn."""

    def run_it(self, *args):
        return subprocess.run(
            [sys.executable, str(ROOT / "src" / "stroke_font.py"), *args],
            capture_output=True, text=True)

    def test_with_nothing_it_prints_the_list(self):
        got = self.run_it()
        self.assertEqual(got.returncode, 0)
        self.assertIn("U+2300", got.stdout)
        self.assertIn("DEGREE SIGN", got.stdout)

    def test_a_clean_text_passes(self):
        got = self.run_it("PLATE - TOP")
        self.assertEqual(got.returncode, 0, got.stdout)
        self.assertEqual(got.stdout.strip(), "")

    def test_a_file_of_words_is_checked_line_by_line(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "notes.txt"
            p.write_text(f"ONE\nTWO {EN_DASH} THREE\n")
            got = self.run_it(str(p))
        self.assertEqual(got.returncode, 1)
        self.assertIn("U+2013", got.stdout)
        self.assertIn("notes.txt:2", got.stdout)


class TheManifestCommandTest(unittest.TestCase):
    """`manifest.py glyphs <manifest.json>` — the same check the lock
    runs, for a manifest in the making or one written by hand."""

    def run_it(self, path):
        return subprocess.run(
            [sys.executable, str(ROOT / "src" / "manifest.py"),
             "glyphs", str(path)], capture_output=True, text=True)

    def write(self, tmp, descr):
        p = Path(tmp) / "m.json"
        p.write_text(json.dumps({"parts": [{"description": descr}]},
                                ensure_ascii=False))
        return p

    def test_it_names_the_text_before_anything_is_drawn(self):
        with TemporaryDirectory() as tmp:
            got = self.run_it(self.write(tmp, f"PLATE {EN_DASH} TOP"))
        self.assertEqual(got.returncode, 1)
        self.assertIn("U+2013", got.stdout + got.stderr)
        self.assertIn("parts[0].description", got.stdout + got.stderr)

    def test_a_clean_manifest_says_so(self):
        with TemporaryDirectory() as tmp:
            got = self.run_it(self.write(tmp, "PLATE - TOP"))
        self.assertEqual(got.returncode, 0, got.stdout + got.stderr)
        self.assertIn("every stated character", got.stdout)


# ------------------------------------------------------------- the lock

class TheLockTest(unittest.TestCase):
    """Before a sheet is drawn, where the words were typed."""

    def test_a_stated_description_is_read(self):
        probs = manifest.glyph_problems(
            {"parts": [{"description": f"PLATE {EN_DASH} TOP"}]})
        self.assertEqual(len(probs), 1)
        self.assertIn("parts[0].description", probs[0])
        self.assertIn("U+2013", probs[0])

    def test_the_same_words_with_a_hyphen_pass(self):
        self.assertEqual(manifest.glyph_problems(
            {"parts": [{"description": "PLATE - TOP"}]}), [])

    def test_a_path_is_nobody_s_business_but_the_filesystem_s(self):
        for key in ("file", "template", "analysis", "model_dir",
                    "deliver_to", "document"):
            self.assertEqual(manifest.glyph_problems(
                {key: f"/m/a{EN_DASH}b.FCStd"}), [], key)

    def test_everything_the_sheet_prints_is_read_wherever_it_is(self):
        m = {"assembly_sheet": {"detail_views": [
            {"label": "B", "note": f"SEE {EN_DASH} NOTE 2"}]}}
        probs = manifest.glyph_problems(m)
        self.assertEqual(len(probs), 1)
        self.assertIn("assembly_sheet.detail_views[0].note", probs[0])

    def test_a_control_code_is_read_as_the_glyph_it_draws(self):
        self.assertEqual(manifest.glyph_problems(
            {"parts": [{"description": "%%c40 %%p0.05 BORE"}]}), [])

    def test_an_escape_that_expands_to_one_is_caught(self):
        probs = manifest.glyph_problems(
            {"parts": [{"description": "A \\U+2013 B"}]})
        self.assertEqual(len(probs), 1)
        self.assertIn("U+2013", probs[0])

    def test_it_says_what_the_sheet_would_print(self):
        probs = manifest.glyph_problems(
            {"fab_notes": [f"DEBURR {EN_DASH} ALL EDGES"]})
        self.assertIn("'DEBURR   ALL EDGES'", probs[0])


class TheLockRefusesItTest(unittest.TestCase):
    """Through `lock()` itself: the message the user gets."""

    def draft(self, descr):
        return {"project": "FX", "drg_no_prefix": "FX",
                "parts": [{"part_id": "01", "file": "/m/p.FCStd",
                           "description": descr, "drg_no": "FX-01",
                           "material": "IS 2062 E250", "qty": 1,
                           "front_view": "+Z", "scale": "1:1",
                           "section": {"enabled": False}}]}

    def lock(self, descr):
        tmp = TemporaryDirectory()
        path = Path(tmp.name) / "manifest_draft.json"
        path.write_text(json.dumps(self.draft(descr)))
        out = StringIO()
        with mock.patch.object(manifest, "MANIFESTS_DIR", Path(tmp.name)), \
                mock.patch.object(manifest, "REPORTS_DIR",
                                  Path(tmp.name) / "none"), \
                mock.patch.object(sys, "stdout", out), \
                mock.patch.object(sys, "stderr", out):
            try:
                manifest.lock(path)
                locked = True
            except SystemExit:
                locked = False
        tmp.cleanup()
        return locked, out.getvalue()

    def test_a_description_the_font_cannot_draw_does_not_lock(self):
        locked, said = self.lock(f"PLATE {EN_DASH} TOP")
        self.assertFalse(locked, "it locked a sheet with a gap in it")
        self.assertIn("U+2013", said)

    def test_the_same_manifest_with_a_hyphen_locks(self):
        locked, said = self.lock("PLATE - TOP")
        self.assertTrue(locked, said)


# ------------------------------------------------------ the value check

class TheValueCheckTest(unittest.TestCase):
    """And on the finished sheet, both sides of it."""

    def kinds(self, found, kind):
        return [f for f in found if f["kind"] == kind]

    def test_a_stated_note_the_font_cannot_draw_fails_the_sheet(self):
        part = part_with(fab_notes=[f"CONCEPT {EN_DASH} NOT FOR MANUFACTURE"])
        found = verify.check_sheet(
            {}, part, sheet_of([f"CONCEPT {EN_DASH} NOT FOR MANUFACTURE"]))
        bad = self.kinds(found, "unprintable")
        self.assertTrue(bad)
        self.assertIn("U+2013", bad[0]["what"])
        self.assertIn("CONCEPT   NOT FOR MANUFACTURE", bad[0]["found"])

    def test_the_same_note_with_a_hyphen_passes(self):
        part = part_with(fab_notes=["CONCEPT - NOT FOR MANUFACTURE"])
        found = verify.check_sheet(
            {}, part, sheet_of(["CONCEPT - NOT FOR MANUFACTURE"]))
        self.assertEqual(self.kinds(found, "unprintable"), [])

    def test_no_waiver_covers_it(self):
        part = part_with(fab_notes=[f"CONCEPT {EN_DASH} NOT"])
        found = verify.check_sheet({}, part,
                                   sheet_of([f"CONCEPT {EN_DASH} NOT"]))
        live, done = verify.waived(found, ["CONCEPT", "unprintable",
                                           "U+2013", EN_DASH])
        self.assertTrue(self.kinds(live, "unprintable"))
        self.assertEqual(self.kinds(done, "unprintable"), [])

    def test_the_sheet_s_own_words_are_read_too(self):
        # the template's text, and anything the engine composed: the
        # manifest states nothing here and the paper still has a gap
        found = verify.check_sheet({}, part_with(),
                                   sheet_of([f"RES {EN_DASH} LTD"]))
        bad = self.kinds(found, "unprintable")
        self.assertTrue(bad)
        self.assertIn("the sheet's", bad[0]["what"])

    def test_a_dimension_label_is_read(self):
        found = verify.check_sheet(
            {}, part_with(), sheet_of([]),
            dims=[{"label": f"49 {EN_DASH} 50"}])
        self.assertTrue(self.kinds(found, "unprintable"))

    def test_one_character_of_one_text_is_said_once(self):
        # the same words are stated and printed; the fix is one fix
        text = f"A {EN_DASH} B {EN_DASH} C"
        found = verify.check_sheet({}, part_with(fab_notes=[text]),
                                   sheet_of([text]))
        bad = self.kinds(found, "unprintable")
        self.assertEqual(len(bad), 1)
        self.assertIn("the manifest's", bad[0]["what"])

    def test_but_two_different_characters_are_two(self):
        text = f"A {EN_DASH} B \u2026 C"
        found = verify.check_sheet({}, part_with(fab_notes=[text]),
                                   sheet_of([text]))
        self.assertEqual(len(self.kinds(found, "unprintable")), 2)

    def test_a_diagram_sheet_is_read_the_same_way(self):
        spec = {"kind": "diagram", "drg_no": "D-01",
                "description": "SCHEME",
                "fab_notes": [f"POWER {EN_DASH} 24 V"]}
        found = verify.check_diagram(
            spec, sheet_of([f"POWER {EN_DASH} 24 V"]))
        self.assertTrue(self.kinds(found, "unprintable"))


if __name__ == "__main__":
    unittest.main()
