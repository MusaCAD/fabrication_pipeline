# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""The engine keeps the clearance its own layout check measures (#34).

Run with:  python3 -m unittest discover -s tests -v

`layout_check`'s annotation-crowded test is written against "the clearance
the ENGINE keeps between its own annotation claims", and since issue #33
that threshold has been `max(CROWD_MM, CROWD_FRAC x the label's height)` —
1.28 mm for an ordinary 3.2 mm callout. `Layout.collides` kept a flat
0.8 mm, so the engine could place a callout 1.20 mm from a view caption,
pass its own placement, and then fail the finished sheet for it. Nothing
in the manifest could move either one: the caption goes where its view
goes, and every rung the callout was offered was equally legal.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402
import layout_check as lc  # noqa: E402
import musa_writer as mw  # noqa: E402


class ClearanceContractTest(unittest.TestCase):
    """The two numbers have to be the same number."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)
        self.lay = draw.Layout(self.ctx)
        x0, y0, _x1, _y1 = self.lay.area
        self.x, self.y = x0 + 60.0, y0 + 60.0
        self.lay.claim((self.x, self.y, self.x + 40.0, self.y + 4.0),
                       "caption", "anno")

    def near(self, mm_gap):
        """A rect that far above the claim, in sheet units."""
        y = self.y + 4.0 + self.ctx.mm(mm_gap)
        return (self.x, y, self.x + 40.0, y + self.ctx.mm(3.2))

    def test_the_readability_clearance_is_what_the_check_demands(self):
        h = self.ctx.mm(3.2)
        want = max(self.ctx.mm(lc.CROWD_MM), lc.CROWD_FRAC * h)
        self.assertAlmostEqual(
            max(self.ctx.mm(0.8), draw.ANNO_READ_FRAC * h), want, 9,
            "the engine's rule and the check's rule have drifted apart")

    def test_a_label_inside_that_clearance_is_a_collision(self):
        # 1.20 mm: clear of the 0.8 mm every claim keeps, inside the
        # 1.28 mm two labels need. This is the real sheet-01 gap.
        r = self.near(1.20)
        self.assertFalse(self.lay.collides(r),
                         "0.8 mm was always enough for plain ink")
        self.assertTrue(
            self.lay.collides(r, pad=max(self.ctx.mm(0.8),
                                         draw.ANNO_READ_FRAC
                                         * self.ctx.mm(3.2))),
            "the engine would still place a label 1.20 mm from a caption")

    def test_beyond_it_is_free(self):
        r = self.near(1.40)
        self.assertFalse(
            self.lay.collides(r, pad=max(self.ctx.mm(0.8),
                                         draw.ANNO_READ_FRAC
                                         * self.ctx.mm(3.2))))

    def test_the_default_pad_is_unchanged(self):
        # every other claim in the engine still asks the old question, so
        # a view or a table placed tight against another keeps its spot
        r = self.near(0.9)
        self.assertFalse(self.lay.collides(r))
        self.assertTrue(self.lay.collides(self.near(0.5)))


if __name__ == "__main__":
    unittest.main()
