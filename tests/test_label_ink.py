# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""The fan kept off a box the detail's letter is not in (issue #53).

Run with:  python3 -m unittest discover -s tests -v

The real sheet: WQ-SSLXBT-TF07A-23, the hull trim stack on A3 landscape
at 1:2 — a long thin article drawn across the sheet, SECTION A-A below
it, a 5:1 detail of the section at the top left, and four balloons in the
right-hand column. The cutting plane's right-hand sight arrow and its "A"
stand between the end of the view and that column, and whichever balloon
landed level with the "A" had its leader through it:

    LEADER-ACROSS-TEXT: the leader of 'balloon 14' runs through the text
    'A', which names something else

The column had room for more than a dozen rows and the fan was supposed
to pass that one over (issue #51's `fan_rows` / `knee_spoilt`). It never
could. `Layout.labels` is what those read, and `detail_marker` recorded
the CLAIM it reserved for its letter — a box whose y is the mtext anchor
— rather than the ink the letter draws, which sits two thirds of a
millimetre lower. Balloon 27, placed right beside the detail's own
circle on the section, then looked SPOILT at every row of the column:
no row cleared the whole fan, the skipping was abandoned, and balloon 14
kept the row with the "A" on it.

The letter's ink is what is recorded now, so what the fan keeps off is
where the letter is.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402
import musa_writer as mw  # noqa: E402


def mtext_of(recs):
    """(pos, height, attach, content) of the MTEXT a marker wrote."""
    for r in recs:
        if not r.startswith("MTEXT"):
            continue
        head, content = r.split("\n")[0], r.split("\n")[1]
        t = head.split()
        return (float(t[1]), float(t[2])), float(t[4]), int(t[8]), content
    return None


class DetailLetterIsRecordedWhereItDrawsTest(unittest.TestCase):

    def setUp(self):
        self.ctx = mw.SheetContext(1, 5)
        self.layout = draw.Layout(self.ctx)
        self.parent = {"visible": [], "hidden": [],
                       "bounds": [[300.0, 700.0], [700.0, 900.0]]}

    def marker(self, label="B", center=(500.0, 800.0), radius=6.0,
               **kw):
        return draw.detail_marker(self.ctx, self.layout,
                                  {"label": label, "center": list(center),
                                   "radius": radius},
                                  self.parent, (0.0, 0.0), **kw)

    def test_the_label_rect_is_the_letter_s_own_ink(self):
        recs = self.marker()
        pos, h, attach, content = mtext_of(recs)
        rect, text = self.layout.labels[-1]
        self.assertEqual(text, "B")
        self.assertEqual(tuple(round(v, 9) for v in rect),
                         tuple(round(v, 9) for v in
                               mw.mtext_ink(pos, [content], h,
                                            attach=attach)))

    def test_it_is_not_the_claim_the_ladder_reserved(self):
        """The claim is the box the letter was placed in — the same
        width and height, at the ANCHOR's y. A leader grazing the
        letter's top looked clear and one under its feet looked
        spoilt."""
        recs = self.marker()
        pos, _h, _a, _c = mtext_of(recs)
        rect, _text = self.layout.labels[-1]
        self.assertNotAlmostEqual(rect[1], pos[1], places=6)

    def test_a_continuation_detail_records_its_whole_label(self):
        recs = self.marker(sheet=2)
        pos, h, attach, content = mtext_of(recs)
        rect, text = self.layout.labels[-1]
        self.assertEqual(text, "B (SH 2)")
        self.assertEqual(content, "B (SH 2)")
        self.assertAlmostEqual(rect[2] - rect[0],
                               mw.mtext_ink(pos, [content], h,
                                            attach=attach)[2] - pos[0],
                               places=9)

    def test_a_letter_that_could_not_be_placed_records_nothing(self):
        before = len(self.layout.labels)
        self.layout.claim(self.ctx.sheet_area, "everything", "reserved")
        self.marker(label="C", center=(500.0, 800.0), radius=2.0)
        self.assertEqual(len(self.layout.labels), before)


class TheFanReadsThatRectTest(unittest.TestCase):
    """knee_spoilt is the one reader of Layout.labels: a leader through
    the recorded rect spoils the row it is on."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 5)
        self.layout = draw.Layout(self.ctx)
        parent = {"visible": [], "hidden": [],
                  "bounds": [[300.0, 700.0], [700.0, 900.0]]}
        self.recs = draw.detail_marker(self.ctx, self.layout,
                                       {"label": "B",
                                        "center": [500.0, 800.0],
                                        "radius": 6.0},
                                       parent, (0.0, 0.0))
        self.rect, _t = self.layout.labels[-1]

    def through(self, y):
        """A leader from left of the letter to a knee at height y, far
        to the right — the shape of a balloon's own."""
        mid_y = (self.rect[1] + self.rect[3]) / 2
        return draw.knee_spoilt(self.ctx, (self.rect[0] - 40.0, mid_y),
                                (self.rect[2] + 400.0, y),
                                labels=self.layout.labels)

    def test_a_leader_through_the_ink_spoils_its_row(self):
        mid_y = (self.rect[1] + self.rect[3]) / 2
        self.assertEqual(self.through(mid_y), "through the label 'B'")

    def test_one_well_clear_of_it_does_not(self):
        self.assertIsNone(self.through(self.rect[1] - 200.0))

    def test_nothing_is_spoilt_when_no_labels_are_given(self):
        mid_y = (self.rect[1] + self.rect[3]) / 2
        self.assertIsNone(
            draw.knee_spoilt(self.ctx, (self.rect[0] - 40.0, mid_y),
                             (self.rect[2] + 400.0, mid_y)))


if __name__ == "__main__":
    unittest.main()
