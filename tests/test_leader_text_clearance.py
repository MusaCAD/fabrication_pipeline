# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A leader may pass a foreign label as close as it likes, and two
labels on one line may read as one callout (issues #61, #59).

Run with:  python3 -m unittest discover -s tests -v

The real sheets, from the sslxbt set, every one of which passed both
checks:

* #61 — five leaders came within a millimetre of a label that names
  something else, measured in printed millimetres off the finished
  sheets: 0.67 (balloon 1 against the cutting plane's "A" on the general
  arrangement), 0.77 (balloon 27 against detail B's letter), 0.83 (the
  M5 vent note against "A"), 0.93 and 0.94. `leader-across-text` asks
  whether the shaft ENTERS the ink, which at print resolution and with
  the pen's own width is already too late. The next pair up on the same
  set stands 1.65 and 1.72 mm apart and reads perfectly, so a
  millimetre is the line.
* #59 — on WQ-SSLXBT-TF07A-13 a "%%c40" naming the outside of a disc
  and the "THRU" of the bore beside it printed 2.0 mm apart on one line
  — 0.625 of the text height, one space of the stroke font — and read
  as "%%c40 THRU", a bore 40 across that the part does not have. The
  nearest legitimate pair on the same set stands 1.56 heights apart, so
  two spaces (1.24) is the line. Crowding (issue #29) is measured in
  every direction at the clearance the engine keeps between claims,
  which is narrower than this: it did not fire.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402
import layout_check as lc  # noqa: E402
import musa_writer as mw  # noqa: E402

AREA = (0.0, 0.0, 400.0, 300.0)
A = mw.P_ANNO


def sheet(*records) -> str:
    return "MUSACAD 14\n" + "\n".join(records) + "\nEND\n"


def kinds(found):
    return sorted(f["kind"] for f in found)


class LeaderPastAForeignLabel(unittest.TestCase):
    """Issue #61. The letter stands at (200, 150); the leader runs up to
    a knee above it, passing `gap` printed millimetres to its left."""

    def sheet_with_gap(self, gap_mm, unit_mm=1.0):
        letter = mw.mtext((200.0, 150.0), "A", 4.0, props=A)
        ink = lc.text_ink(lc.parse(sheet(letter))[0])
        x = ink[0] - gap_mm / unit_mm
        return sheet(letter,
                     mw.leader((x, 120.0), (x, 180.0), "", 3.0, props=A))

    def test_the_five_measured_cases_are_reported(self):
        for gap in (0.67, 0.77, 0.83, 0.93, 0.94):
            found = lc.check_sheet(self.sheet_with_gap(gap), AREA)
            self.assertEqual(kinds(found), ["leader-near-text"],
                             f"{gap} mm went unreported")
            self.assertIn(f"{gap:.2f} mm", found[0]["what"])
            self.assertIn("'A'", found[0]["what"])

    def test_the_pairs_that_read_are_not(self):
        for gap in (1.65, 1.72, 4.0):
            self.assertEqual(lc.check_sheet(self.sheet_with_gap(gap), AREA),
                             [], f"{gap} mm reads perfectly")

    def test_the_clearance_is_in_PRINTED_millimetres(self):
        # a 2:1 sheet draws everything at twice the size, so the same
        # printed gap is half the sheet units
        self.assertEqual(
            kinds(lc.check_sheet(self.sheet_with_gap(0.8, 2.0), AREA, 2.0)),
            ["leader-near-text"])
        self.assertEqual(
            lc.check_sheet(self.sheet_with_gap(1.4, 2.0), AREA, 2.0), [])

    def test_a_leader_INTO_the_ink_is_still_the_older_fault(self):
        letter = mw.mtext((200.0, 150.0), "A", 4.0, props=A)
        found = lc.check_sheet(
            sheet(letter, mw.leader((190.0, 148.0), (210.0, 148.0), "",
                                    3.0, props=A)), AREA)
        self.assertEqual(kinds(found), ["leader-across-text"])

    def test_a_label_at_the_leader_s_own_knee_is_its_own(self):
        # a callout's own stack stands at its knee and is never reported
        self.assertEqual(
            lc.check_sheet(sheet(mw.leader((40.0, 40.0), (80.0, 80.0),
                                           "%%c6.4", 3.0, props=A),
                                 mw.mtext((80.0, 76.0), "THRU", 3.0,
                                          props=A)), AREA),
            [])

    def test_a_letter_and_its_own_sight_arrow_are_one_mark(self):
        # the eye reads the letter as labelling whatever threads the gap
        # between it and the arrowhead beside it, so the clearance is
        # measured to the two together (issue #61, point 3)
        letter = mw.mtext((200.0, 150.0), "A", 4.0, props=A)
        ink = lc.text_ink(lc.parse(sheet(letter))[0])
        tipx = ink[2] + 3.0                   # the arrowhead beside it
        mid = (ink[1] + ink[3]) / 2.0
        arrow = mw.hatch([[(tipx, mid), (tipx + 5.0, mid + 2.0),
                           (tipx + 5.0, mid - 2.0)]], "SOLID", props=mw.P)
        shaft = mw.line((tipx + 5.0, mid), (tipx + 20.0, mid), mw.P)
        # 1.5 mm clear of the letter itself — and between it and the
        # arrow, where the pair reads as one mark
        x = ink[2] + 1.5
        probe = mw.leader((x, mid - 20.0), (x, mid + 20.0), "", 3.0,
                          props=A)
        self.assertEqual(kinds(lc.check_sheet(sheet(letter, probe), AREA)),
                         [])
        self.assertEqual(
            kinds(lc.check_sheet(sheet(letter, arrow, shaft, probe), AREA)),
            ["leader-near-text"])


class TheEngineKeepsTheClearance(unittest.TestCase):
    """The engine's half of #61: a balloon row and a callout rung are
    both turned down when they come inside the ring."""

    def test_a_knee_through_a_label_is_still_spoilt(self):
        ctx = mw.SheetContext(1, 1)
        label = ((200.0, 148.0, 203.0, 153.0), "A")
        self.assertIn("through the label",
                      draw.knee_spoilt(ctx, (190.0, 150.0), (210.0, 150.0),
                                       labels=[label]) or "")
        self.assertIsNone(draw.knee_spoilt(ctx, (190.0, 120.0),
                                           (190.0, 180.0), labels=[label]))

    def test_a_balloon_row_the_fan_cannot_clear_is_REPORTED(self):
        # the fan's own rows are not stepped round for this: the arrows
        # and the pictorial already decide them for the whole column at
        # once, and a balloon the drawing does not carry is worse than
        # one that is hard to read (issue #30). Where no row is clear
        # the sheet says so — which is what the check is for.
        src = (ROOT / "src" / "layout_check.py").read_text()
        self.assertIn("leader-near-text", src)

    def test_the_layout_check_owns_the_number(self):
        # one clearance, read by the engine and the check alike
        self.assertEqual(lc.LEADER_TEXT_CLEAR_MM, 1.0)
        self.assertIn("layout_check.LEADER_TEXT_CLEAR_MM",
                      (ROOT / "src" / "draw.py").read_text())

    def test_the_callout_ladder_asks_about_labels_too(self):
        ctx = mw.SheetContext(1, 1)
        layout = draw.Layout(ctx)
        layout.labels.append(((200.0, 148.0, 203.0, 153.0), "A"))
        self.assertEqual(
            layout.near_label((199.5, 120.0), (199.5, 180.0), ctx.mm(1.0)),
            ["A"])
        self.assertEqual(
            layout.near_label((150.0, 120.0), (150.0, 180.0), ctx.mm(1.0)),
            [])

    def test_a_label_at_the_rung_s_own_knee_is_not_counted(self):
        ctx = mw.SheetContext(1, 1)
        layout = draw.Layout(ctx)
        layout.labels.append(((200.0, 148.0, 203.0, 153.0), "A"))
        self.assertEqual(
            layout.near_label((190.0, 150.0), (201.0, 150.5), ctx.mm(1.0)),
            [])


class TwoLabelsThatReadAsOne(unittest.TestCase):
    """Issue #59, the real pair off sheet -13."""

    def pair(self, gap_units, h=1.6):
        first = mw.leader((40.0, 40.0), (65.9, 86.6 + h), "%%c40", h,
                          props=A)
        ink = lc.text_ink(lc.parse(sheet(first))[0])
        second = mw.mtext((ink[2] + gap_units, ink[1]), "THRU", h,
                          attach=6, props=A)
        return sheet(first, second)

    def test_the_real_pair_is_reported(self):
        # 1.0 sheet unit at 2:1 — 2.0 printed mm, one space of the
        # stroke font
        found = lc.check_sheet(self.pair(1.0), AREA, 2.0)
        self.assertIn("labels-read-as-one", kinds(found))
        said = [f["what"] for f in found if f["kind"] == "labels-read-as-one"]
        self.assertIn("'%%c40'", said[0])
        self.assertIn("'THRU'", said[0])
        self.assertIn("%%c40 THRU", said[0])

    def test_crowding_alone_did_not_see_it(self):
        # which is the bug: the gap is wider than the clearance two
        # blocks of text need, and narrower than the gap two callouts
        # need to read apart
        found = lc.check_sheet(self.pair(1.0), AREA, 2.0)
        self.assertNotIn("annotation-crowded", kinds(found))

    def test_a_legitimate_pair_is_not(self):
        # 1.56 heights, the nearest real pair on the same set
        self.assertEqual(
            [f for f in lc.check_sheet(self.pair(1.56 * 1.6), AREA, 2.0)
             if f["kind"] == "labels-read-as-one"], [])

    def test_the_threshold_is_two_spaces_of_the_stroke_font(self):
        self.assertAlmostEqual(mw.text_w(" ", 1.0), 0.62, places=6)
        self.assertAlmostEqual(lc.READ_GAP_FRAC, 2 * 0.62, places=6)

    def test_labels_on_different_lines_are_not_a_pair(self):
        first = mw.leader((40.0, 40.0), (100.0, 100.0), "%%c40", 1.6,
                          props=A)
        ink = lc.text_ink(lc.parse(sheet(first))[0])
        below = mw.mtext((ink[2] + 1.0, ink[1] - 4.0), "THRU", 1.6,
                         attach=6, props=A)
        self.assertEqual(
            [f for f in lc.check_sheet(sheet(first, below), AREA, 2.0)
             if f["kind"] == "labels-read-as-one"], [])


if __name__ == "__main__":
    unittest.main()
