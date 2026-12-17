# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Issue #87: the pipeline's model of MTEXT layout is held to MusaCAD's.

Every word on a sheet is placed and claimed by musa_writer.mtext_ink, a
model of core/text/mtext.cpp layout_mtext. MusaCAD bdf02a5 (2026-12-16)
changed how a block's height is measured — the cap top of the first line
to the baseline of the last, as AutoCAD measures it — so a bottom
attachment now puts the last BASELINE on its anchor and a middle one the
middle of that height. The model still added a whole line gap under the
last line, so once the harness was rebuilt every bottom-attached label
printed two thirds of a letter LOWER than it had been placed: a notes
block's last line on the parts list's top rule, a matrix's row names on
the very wires they name — and the layout check, reading the same
model, passed them.

These tests ask the harness itself (musa_plot --dump-mtext) where the ink
of each MTEXT really is, for every attachment, one to three lines,
turned and not, with and without descenders, and hold the model to it:
the model must CONTAIN the real ink (a claim smaller than the words lets
something land on them) and must not be bigger than it by more than a
fraction of a letter (a claim that drifts off the words is how this
went unseen).
"""

from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))

import common                      # noqa: E402
import layout_check                # noqa: E402
import musa_writer as mw           # noqa: E402

TEXTS = (["ABC"], ["NOTES:"], ["QTY, 1 OF 4"], ["jpgy"],
         ["TWO", "LINES"], ["THREE", "LINES OF", "TEXT,"])


def _sheet(recs) -> str:
    return "\n".join(["MUSACAD 14", "UNITS mm", "CURRENT 0", "LTSCALE 1",
                      "LAYER 255 255 255 0 25 1 0 0 0",
                      mw.dimstyle(3.0, 2.5)] + recs + ["END"]) + "\n"


def _harness_dumps_mtext() -> bool:
    if not common.MUSA_PLOT.exists():
        return False
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "probe.musa"
        f.write_text(_sheet([mw.mtext((0, 0), "A", 3.0)]))
        try:
            return bool(common.dump_mtext(f))
        except RuntimeError:
            return False


HARNESS = _harness_dumps_mtext()


@unittest.skipUnless(HARNESS, "the harness is not built with --dump-mtext "
                              "(tools/build.sh)")
class InkModelMatchesTheEngine(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _cases(self):
        cases = []
        for attach in range(9):
            for lines in TEXTS:
                for rot in (0.0, math.pi / 2.0):
                    cases.append((attach, lines, rot))
        return cases

    def test_every_attachment_lines_and_rotation(self):
        h = 3.0
        cases = self._cases()
        recs, where = [], []
        for i, (attach, lines, rot) in enumerate(cases):
            pos = (40.0 * (i % 12), 40.0 * (i // 12))
            recs.append(mw.mtext(pos, "\n".join(lines), h, attach=attach,
                                 rotation=rot))
            where.append(pos)
        f = Path(self.tmp.name) / "mtext.musa"
        f.write_text(_sheet(recs))
        real = common.dump_mtext(f)
        self.assertEqual(len(real), len(cases))
        for (attach, lines, rot), pos, r in zip(cases, where, real):
            model = mw.mtext_ink(pos, lines, h, attach=attach, rotation=rot)
            ink = r["ink"]
            what = f"attach={attach} lines={lines} rot={rot:.2f}"
            tol = 0.02 * h
            # the claim holds every stroke the engine draws ...
            self.assertLessEqual(model[0], ink[0] + tol, what)
            self.assertLessEqual(model[1], ink[1] + tol, what)
            self.assertGreaterEqual(model[2], ink[2] - tol, what)
            self.assertGreaterEqual(model[3], ink[3] - tol, what)
            # ... and does not drift off them: across the lines the model
            # is exact to the cap height; along them it allows the glyph
            # cell's side bearing and a short glyph's lower top
            slack = 0.6 * h
            for a, b in zip(model, ink):
                self.assertLess(abs(a - b), slack, what)

    def test_a_bottom_attached_line_sits_on_its_anchor(self):
        """The rule the notes block, a table's title and a matrix's row
        names are placed by: attach 6 puts the BASELINE on the anchor."""
        f = Path(self.tmp.name) / "base.musa"
        f.write_text(_sheet([mw.mtext((10.0, 20.0), "NOTES:", 3.0,
                                      attach=6)]))
        ink = common.dump_mtext(f)[0]["ink"]
        self.assertAlmostEqual(ink[1], 20.0, places=3)
        self.assertAlmostEqual(mw.mtext_ink((10.0, 20.0), ["NOTES:"], 3.0,
                                            attach=6)[1], 20.0, places=6)

    def test_a_middle_attached_line_is_centred_on_its_point(self):
        """cell_text (balloon numbers, frame cells, datum letters) centres
        a letter on its point with no vertical fudge any more."""
        f = Path(self.tmp.name) / "mid.musa"
        f.write_text(_sheet([mw.cell_text((10.0, 20.0), "8", 3.0)]))
        ink = common.dump_mtext(f)[0]["ink"]
        self.assertAlmostEqual((ink[1] + ink[3]) / 2.0, 20.0, places=2)


class DescentModel(unittest.TestCase):
    """The stroke font's characters that drop below the baseline, and how
    far (core/text/stroke_font.cpp: gy 0 is 2/6 h under it, gy 1 is 1/6)."""

    def test_deep_and_shallow_descenders(self):
        self.assertAlmostEqual(mw.glyph_descent("jpg", 6.0), 2.0)
        for c in "Q,$_|":
            self.assertAlmostEqual(mw.glyph_descent(f"A{c}B", 6.0), 1.0, msg=c)
        self.assertEqual(mw.glyph_descent("ABC 123", 6.0), 0.0)

    def test_the_table_matches_the_font(self):
        src = Path("/home/pranay/projects/musa_cad/src/core/text/"
                   "stroke_font.cpp")
        if not src.exists():
            self.skipTest("MusaCAD source not present")
        import re
        low = {}
        for m in re.finditer(r"\{\s*'((?:\\.|[^'])+)'\s*,\s*\"([^\"]*)\"\s*\}",
                             src.read_text()):
            pts = re.findall(r"(-?\d+),(-?\d+)", m.group(2))
            if pts:
                gy = min(int(y) for _x, y in pts)
                if gy < 2:
                    low[m.group(1)] = (2 - gy) / 6.0
        for ch, depth in low.items():
            self.assertAlmostEqual(mw.glyph_descent(ch, 1.0), depth, msg=ch)


class AWordOnTheFurniture(unittest.TestCase):
    """The layout check reads a word the DRAWING prints against the title
    block, the parts table and the revision table: a notes block's last
    line on the parts list's top rule passed every check."""

    BLOCK = ("title block", (200.0, 7.0, 400.0, 72.0))

    def _check(self, recs, furniture=()):
        return layout_check.faults(layout_check.check_sheet(
            _sheet(list(recs)), (5.0, 5.0, 410.0, 290.0), 1.0,
            blocks=[self.BLOCK], furniture=list(furniture)))

    def test_a_note_on_the_rule_fails(self):
        note = mw.mtext((300.0, 72.0), "4. RECORD RESULTS.", 3.0, attach=6)
        found = self._check([note])
        kinds = [f["kind"] for f in found]
        self.assertIn("text-on-furniture", kinds)
        self.assertIn("RECORD RESULTS", found[kinds.index(
            "text-on-furniture")]["what"])

    def test_a_note_clear_of_it_passes(self):
        note = mw.mtext((300.0, 73.0), "4. RECORD RESULTS.", 3.0, attach=6)
        self.assertEqual(
            [f for f in self._check([note])
             if f["kind"] == "text-on-furniture"], [])

    def test_the_furnitures_own_words_are_not_read(self):
        field = mw.mtext((210.0, 60.0), "DESCRIPTION:", 3.0)
        self.assertEqual(
            [f for f in self._check([field], furniture=[field])
             if f["kind"] == "text-on-furniture"], [])


class TheNotesKeepOffTheTable(unittest.TestCase):
    """The sheet the issue was found on: a diagram whose boxes fill the
    bottom left, so the notes take the room beside the widened title
    block — directly above the parts list."""

    def test_notes_above_the_parts_list(self):
        import sample_signals as s
        spec = dict(s.SPEC)
        spec["blocks"] = list(s.SPEC["blocks"]) + [
            {"id": "x1", "at": [3, 0], "label": ["SPARE", "-X1"]},
            {"id": "x2", "at": [3, 2], "label": ["SPARE", "-X2"]}]
        spec["fab_notes"] = [
            "EVERY HV LINE IS RATED 2 kV AND RUN APART FROM THE REST OF "
            "THE CABLING.",
            "THIS SHEET IS A SCHEMATIC: NO DIMENSION IS TO BE SCALED FROM "
            "IT, EVER.",
            "ALL CONNECTORS ARE TO BE LABELLED WITH THEIR DESIGNATION AT "
            "BOTH ENDS."]
        old = s.SPEC
        s.SPEC = spec
        try:
            with tempfile.TemporaryDirectory() as d:
                info = s.build(Path(d))
                values, faults = s.check(info)
                text = info["musa"].read_text()
        finally:
            s.SPEC = old
        self.assertEqual(faults, [])
        self.assertEqual(values, [])
        # the notes really are beside the title block, above its top edge
        tb = dict(info["blocks"])["title block"]
        notes = [r for r in layout_check.parse(text)
                 if r.kind == "MTEXT" and r.content.startswith(("1. ",
                                                                "NOTES:"))]
        self.assertTrue(notes)
        low = min(layout_check.text_ink(r)[1] for r in layout_check.parse(
            text) if r.kind == "MTEXT" and r.nums[0] == notes[0].nums[0])
        self.assertGreaterEqual(low - tb[3], 0.8 - 1e-6)


if __name__ == "__main__":
    unittest.main()
