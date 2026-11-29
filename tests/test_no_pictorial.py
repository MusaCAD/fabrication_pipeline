# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A sheet that says it has no room for a pictorial.

Run with:  python3 -m unittest discover -s tests -v

`"pictorial": false` was added for a crowded ASSEMBLY sheet (issue #30)
and documented for a part sheet too. A part sheet that used it drew
correctly and then crashed /draw on the last line of its own entry:
sheets.json always carried a `stamp` with `list(rect)`, and a sheet that
reserved no pictorial box has no rect. The first real use of the option —
a demonstration sheet drawn so that the plain .musa plots identically in
Musa CAD itself, which cannot stamp a raster — fell over it.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import draw  # noqa: E402
from test_leader_rules import build  # noqa: E402

CALLOUT = [{"view": "front", "text": "%%c50.8", "circle_r": 25.4,
            "at": [884.0, -25.4]}]


class StampEntryTest(unittest.TestCase):
    """What sheets.json says about a sheet's pictorial."""

    def test_a_reserved_box_is_stamped(self):
        got = draw.stamp_entry("01", (10.0, 20.0, 50.0, 60.0))
        self.assertEqual(got, {"stamp": {
            "png": "output/work/shaded/01.png",
            "rect": [10.0, 20.0, 50.0, 60.0]}})

    def test_no_box_is_no_stamp_at_all(self):
        """Not a stamp with an empty rect: /export reads the key only
        when it is there, and a missing PNG is a hard error."""
        self.assertEqual(draw.stamp_entry("01", None), {})

    def test_the_rect_is_a_plain_list(self):
        got = draw.stamp_entry("assembly", (1, 2, 3, 4))["stamp"]["rect"]
        self.assertIsInstance(got, list)


class PartSheetWithoutPictorialTest(unittest.TestCase):
    """The sheet itself: the box is not reserved, and nothing else about
    the sheet changes."""

    def test_the_part_sheet_reserves_no_box(self):
        ctx, lay = build(CALLOUT, pictorial=False)
        self.assertIsNone(ctx._stamp_rect)
        self.assertEqual(lay["unresolved"], [])

    def test_and_its_entry_carries_no_stamp(self):
        ctx, _lay = build(CALLOUT, pictorial=False)
        self.assertEqual(draw.stamp_entry("01", ctx._stamp_rect), {})

    def test_by_default_it_still_does(self):
        ctx, lay = build(CALLOUT)
        self.assertIsNotNone(ctx._stamp_rect)
        self.assertEqual(lay["unresolved"], [])
        self.assertIn("stamp", draw.stamp_entry("01", ctx._stamp_rect))

    def test_the_freed_room_is_drawing_area(self):
        """The box is a claim like any other: without it the sheet has
        that corner back."""
        with_box, _ = build(CALLOUT)
        without, _ = build(CALLOUT, pictorial=False)
        self.assertLess(len(without.render()), len(with_box.render()))
