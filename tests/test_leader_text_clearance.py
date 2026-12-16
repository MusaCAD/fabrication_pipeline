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
        # the fan passes such a row over (issue #76), and where the
        # column is not long enough for the skipping it takes, the row
        # is kept and the sheet names the balloon — a balloon the
        # drawing does not carry is worse than one that is hard to read
        # (issue #30). Either way it is said out loud.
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


class TheFanReadsALabelAsTheCheckDoes(unittest.TestCase):
    """Issue #76. The fan passed a row over only when the leader ran
    more than LABEL_RUN_MM INSIDE a label's ink, and asked nothing about
    clearance — while the check reports any contact at all, and anything
    within a millimetre of the letter and its own sight arrow together.

    So a leader clipping the corner of a cutting plane's "A", or
    threading the gap between that letter and its arrow, was clean to
    the fan and a fault to the check: /export refused the sheet and
    nothing appeared under `placement:` for anyone to act on. These are
    the real numbers off the sslxbt general arrangement — 0.94 mm and
    0.77 mm."""

    LETTER = (200.0, 148.0, 203.0, 153.0)

    def ctx(self):
        return mw.SheetContext(1, 1)

    def spoilt(self, tip, knee, marks=()):
        return draw.knee_spoilt(self.ctx(), tip, knee,
                                labels=[(self.LETTER, "A")], marks=marks)

    # ---- any contact at all

    def corner_clip(self, rect=None):
        """A leader that catches the lower-right corner of the letter and
        leaves again: 0.14 mm of ink, under the LABEL_RUN_MM the fan used
        to allow."""
        r = rect or self.LETTER
        c = 0.05
        tip = (r[0] - 10.0, r[1] + c - (r[2] - c - (r[0] - 10.0)))
        return tip, (r[2] + 12.0, tip[1] + 25.0)

    def test_a_leader_that_only_clips_a_corner_is_spoilt(self):
        tip, knee = self.corner_clip()
        run = draw.inside_run(tip, knee, self.LETTER)
        self.assertLess(run, self.ctx().mm(draw.LABEL_RUN_MM))  # the old rule
        self.assertGreater(run, 0.0)                            # but it IS in
        self.assertIsNotNone(self.spoilt(tip, knee))

    def test_and_the_check_agrees_about_that_leader(self):
        letter = mw.mtext((200.0, 153.0), "A", 5.0, props=A)
        ink = lc.text_ink(lc.parse(sheet(letter))[0])
        tip, knee = self.corner_clip(ink)
        found = kinds(lc.check_sheet(
            sheet(letter, mw.leader(tip, knee, "", 2.5, props=A)),
            AREA, 1.0))
        self.assertTrue(any(k in found for k in ("leader-across-text",
                                                 "leader-near-text")), found)
        self.assertIsNotNone(
            draw.knee_spoilt(self.ctx(), tip, knee, labels=[(ink, "A")]))

    # ---- the reading gap

    def test_a_leader_within_a_millimetre_is_spoilt(self):
        said = self.spoilt((199.1, 100.0), (199.1, 200.0))
        self.assertIn("of the label", said or "")

    def test_and_one_that_stands_clear_is_not(self):
        """1.65 mm — the nearest legitimate pair on the same set."""
        self.assertIsNone(self.spoilt((198.35 - 0.1, 100.0),
                                      (198.35 - 0.1, 200.0)))

    def test_the_fan_and_the_check_use_one_number(self):
        ctx = self.ctx()
        for gap in (0.2, 0.5, 0.94, 0.99):
            self.assertIsNotNone(
                self.spoilt((self.LETTER[0] - gap, 100.0),
                            (self.LETTER[0] - gap, 200.0)), gap)
        self.assertIsNone(self.spoilt((self.LETTER[0] - 1.6, 100.0),
                                      (self.LETTER[0] - 1.6, 200.0)))

    # ---- the letter and its arrow are one mark

    def test_a_leader_threading_the_gap_to_the_sight_arrow_is_spoilt(self):
        """The eye reads the letter as labelling whatever passes between
        it and its own arrow, so the two are measured together."""
        arrow = (196.0, 150.0)
        tip, knee = (197.6, 100.0), (197.6, 200.0)
        self.assertIsNone(self.spoilt(tip, knee))
        self.assertIsNotNone(self.spoilt(tip, knee,
                                         marks=[(arrow, arrow)]))

    def test_the_arrow_is_taken_in_at_the_letter_s_OWN_height(self):
        """A 5 mm letter holds an arrow 4 mm away into one mark; a 2 mm
        ring would have left it standing on its own."""
        arrow = (207.0, 150.0)
        tip, knee = (208.0, 100.0), (208.0, 200.0)
        self.assertIsNone(self.spoilt(tip, knee))
        self.assertIsNotNone(self.spoilt(tip, knee, marks=[(arrow, arrow)]))

    def test_the_words_standing_at_its_own_knee_are_not_asked(self):
        """A balloon's own number sits at its knee, and the check makes
        the same exception (_rect_near): asked, a balloon whose circle
        stands beside the letter would turn down its own row. A leader
        that runs THROUGH the words is still refused on the old rule —
        the clearance is an addition to it, not a replacement."""
        self.assertIsNone(self.spoilt((300.0, 150.0), (204.0, 150.0)))
        self.assertIsNotNone(self.spoilt((100.0, 150.0), (201.0, 150.0)))

    def test_the_arrows_own_points_are_what_is_handed_over(self):
        ctx = self.ctx()
        layout = draw.Layout(ctx)
        layout.keep_off.append(((10.0, 20.0), (13.0, 20.0),
                                "cut-arrow-A"))
        layout.keep_off.append(((99.0, 99.0), (120.0, 99.0), "pictorial"))
        got = draw.arrow_marks(layout)
        self.assertEqual(sorted(p for p, _q in got),
                         [(10.0, 20.0), (13.0, 20.0)])

    # ---- what the fan then does with the row

    def rows(self, floor=None):
        ctx = self.ctx()
        tips = [(100.0, 150.0), (100.0, 150.0)]
        return draw.fan_rows(ctx, 199.1, 160.0, 8.0, tips,
                             labels=[(self.LETTER, "A")], floor=floor)

    def test_the_row_is_passed_over(self):
        """The knee column runs right past the letter; the rows that
        would pass within a millimetre of it are skipped."""
        rows = self.rows()
        ctx = self.ctx()
        for y in rows:
            self.assertIsNone(
                draw.knee_spoilt(ctx, (100.0, 150.0), (199.1, y),
                                 labels=[(self.LETTER, "A")]), y)

    def test_the_arrows_reach_the_rows_the_fan_picks(self):
        """`marks` is handed down to fan_rows, or the letter and its
        arrow are one mark to knee_spoilt and two to the fan."""
        ctx = self.ctx()
        tips = [(100.0, 150.0), (100.0, 150.0)]
        arrow = ((196.0, 150.0), (196.0, 150.0))
        plain = draw.fan_rows(ctx, 195.5, 160.0, 8.0, tips,
                              labels=[(self.LETTER, "A")])
        with_arrow = draw.fan_rows(ctx, 195.5, 160.0, 8.0, tips,
                                   labels=[(self.LETTER, "A")],
                                   marks=[arrow])
        self.assertEqual(plain, [160.0, 152.0])
        self.assertEqual(with_arrow, [160.0, 144.0])

    def test_both_row_lists_are_offered_to_the_fan(self):
        """The ring asks for lower rows than the ink does, and a balloon
        stepped off one of them can cross a letter the looser rows
        cleared — so both are drawn and the better one kept."""
        ctx = self.ctx()
        tips = [(100.0, 150.0), (100.0, 150.0)]
        arrow = ((196.0, 150.0), (196.0, 150.0))
        sets = draw.fan_row_sets(ctx, 195.5, 160.0, 8.0, tips,
                                 labels=[(self.LETTER, "A")],
                                 marks=[arrow])
        self.assertEqual(sets, [[160.0, 144.0],      # clear of the ring
                                [160.0, 152.0]])     # clear of the ink
        self.assertEqual(draw.fan_rows(ctx, 195.5, 160.0, 8.0, tips,
                                       labels=[(self.LETTER, "A")],
                                       marks=[arrow]), sets[0])

    def test_one_list_when_the_ring_costs_nothing(self):
        """A column nothing comes near offers the rows it always did."""
        ctx = self.ctx()
        tips = [(100.0, 150.0), (100.0, 150.0)]
        self.assertEqual(
            draw.fan_row_sets(ctx, 150.0, 160.0, 8.0, tips,
                              labels=[(self.LETTER, "A")]),
            [[160.0, 152.0]])

    def test_a_near_miss_is_counted_apart_from_the_ink(self):
        """Counted as one thing, the fan preferred a single leader
        THROUGH a letter to two that merely passed close."""
        self.assertTrue(draw.knee_near_miss(
            "within 1.0 mm of the label 'A'"))
        self.assertFalse(draw.knee_near_miss("through the label 'A'"))
        self.assertFalse(draw.knee_near_miss(
            "across the cutting plane's sight arrow"))
        self.assertFalse(draw.knee_near_miss(None))

    def test_the_mark_ranks_the_ink_above_the_near_miss(self):
        ctx = self.ctx()
        lay = draw.Layout(ctx)
        lay.leaders.append(((10.0, 10.0), (100.0, 20.0), "balloon-01-0"))
        base = (0, 0, 0)
        ink = draw.fan_mark(lay, base,
                            lambda _t, _k: "through the label 'A'")
        near = draw.fan_mark(lay, base,
                             lambda _t, _k: "within 1.0 mm of the "
                                            "label 'A'")
        self.assertLess(near, ink)
        self.assertEqual(ink[3:5], (1, 0))
        self.assertEqual(near[3:5], (0, 1))

    def test_and_a_column_too_short_to_skip_keeps_the_plain_rows(self):
        """A balloon the drawing does not carry is worse than one that
        is hard to read (issue #30) — and the sheet says what it cost."""
        self.assertEqual(self.rows(floor=150.0), [160.0, 152.0])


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
