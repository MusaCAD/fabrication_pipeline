# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A balloon_sides pin on a one-digit part number did nothing (issue #50).

Run with:  python3 -m unittest discover -s tests -v

`assembly_sheet.balloon_sides` pins a part number to a column:
{"left": ["07"], "right": ["12"]}. The two ends spelled the number
differently and neither said so:

  * the LOCK wants the id as the parts list writes it, "07", and refused
    "7" as naming no such part;
  * the FAN looks a pin up by `disp_no(pid)`, which drops the leading zero
    because the stroke font slashes a zero and "02" would read as a
    diameter — so the key was "7" and the pin "07" never matched.

Every part number from 02 to 09 was therefore unpinnable, in silence, and
"12" worked. Both spellings name the part now, at both ends, and a pin the
drawing cannot honour is reported rather than dropped.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import draw  # noqa: E402
import manifest as mf  # noqa: E402

from test_balloon_long_view import FEW, balloon_numbers, build  # noqa: E402


class PinKeyTest(unittest.TestCase):
    """balloon_side_mode, which is where the two spellings meet."""

    def mode(self, sides):
        return draw.balloon_side_mode({"balloon_sides": sides})

    def test_a_leading_zero_pin_is_keyed_as_the_fan_knows_it(self):
        self.assertEqual(self.mode({"left": ["07"]}), ("both", {"7": "left"}))

    def test_and_so_is_the_bare_number(self):
        self.assertEqual(self.mode({"left": ["7"]}), ("both", {"7": "left"}))

    def test_a_two_digit_number_is_what_it_always_was(self):
        self.assertEqual(self.mode({"right": ["12"]}),
                         ("both", {"12": "right"}))

    def test_an_integer_is_taken_too(self):
        self.assertEqual(self.mode({"left": [7]}), ("both", {"7": "left"}))

    def test_a_number_that_is_not_one_is_left_alone(self):
        """A P.NO. need not be numeric; `disp_no` passes it through."""
        self.assertEqual(self.mode({"left": ["A1"]}),
                         ("both", {"A1": "left"}))

    def test_a_mapping_still_asks_for_two_columns(self):
        self.assertEqual(self.mode({"left": ["07"]})[0], "both")

    def test_the_plain_modes_are_untouched(self):
        self.assertEqual(self.mode("both"), ("both", {}))
        self.assertEqual(self.mode("one"), ("one", {}))
        self.assertEqual(draw.balloon_side_mode({}), ("auto", {}))


class PinnedOnTheSheetTest(unittest.TestCase):
    """The long assembly of issue #44, whose part numbers are 01..10 —
    which is why this went unseen: the one test there pinned "10"."""

    def columns(self, sides):
        _ctx, lay, meta, text, tmp = build(n=FEW, sides=sides)
        try:
            nums = balloon_numbers(text)
            xs = sorted({round(x, 3) for x in nums.values()})
            return nums, xs, lay, meta
        finally:
            tmp.cleanup()

    def test_a_one_digit_part_can_be_pinned(self):
        """Part 07 sits toward the right end, so the fan puts it on the
        right. Pinned left, it goes left — which it could not do before."""
        free, _xs, _l, _m = self.columns("both")
        pinned, xs, _l, _m = self.columns({"left": ["07"]})
        self.assertEqual(len(xs), 2, xs)
        self.assertEqual(pinned["7"], min(xs), pinned)
        self.assertNotEqual(free["7"], min(xs),
                            "the fan already put 07 on the left: the "
                            "fixture no longer shows the failure")

    def test_the_bare_number_pins_the_same_part(self):
        a, _x, _l, _m = self.columns({"left": ["07"]})
        b, _x, _l, _m = self.columns({"left": ["7"]})
        self.assertEqual(a, b)

    def test_a_two_digit_pin_still_works(self):
        nums, xs, _l, _m = self.columns({"left": ["10"]})
        self.assertEqual(nums["10"], min(xs), nums)

    def test_pinning_does_not_disturb_the_rest(self):
        """The other balloons are still all there, one each."""
        nums, _xs, lay, meta = self.columns({"left": ["07"]})
        self.assertEqual(sorted(int(k) for k in nums),
                         list(range(1, FEW + 1)))
        self.assertEqual(lay["unresolved"], [])
        self.assertEqual(meta["balloons"]["not_shown"], [])


class PinNobodyCanHonourTest(unittest.TestCase):
    """A pin is a decision: if the drawing cannot keep it, it says so."""

    def faults(self, sides, n=FEW):
        _ctx, lay, _meta, _text, tmp = build(n=n, sides=sides)
        try:
            return [f for f in lay["faults"]
                    if f.startswith("balloon_sides:")]
        finally:
            tmp.cleanup()

    def test_a_pin_naming_a_part_no_balloon_carries_is_reported(self):
        got = self.faults({"left": ["07"]}, n=4)
        self.assertEqual(len(got), 1, got)
        self.assertIn("part 7", got[0])
        self.assertIn("does nothing", got[0])
        self.assertIn("not_shown", got[0])

    def test_a_pin_the_fan_keeps_is_not(self):
        self.assertEqual(self.faults({"left": ["07"]}), [])

    def test_every_stray_pin_is_named(self):
        got = self.faults({"left": ["07"], "right": ["08"]}, n=4)
        self.assertEqual(len(got), 2, got)
        self.assertTrue(any("part 7" in f for f in got))
        self.assertTrue(any("part 8" in f for f in got))

    def test_no_pins_no_report(self):
        self.assertEqual(self.faults("both"), [])
        self.assertEqual(self.faults(None), [])

    def test_the_fault_names_the_column_it_could_not_use(self):
        got = self.faults({"right": ["07"]}, n=4)
        self.assertIn("right column", got[0])


class StrayPinFaultsTest(unittest.TestCase):
    """The rule itself, over plans a whole sheet cannot easily be built
    for: a part ballooned on the CONTINUATION sheet, and a fan that came
    out as one column with pins on it."""

    def test_a_part_this_sheet_balloons_is_served(self):
        self.assertEqual(
            draw.stray_pin_faults({"7": "left"}, {"07": ("front", 0)},
                                  (), {("front", 0): "left"}),
            [])

    def test_a_part_ballooned_on_the_continuation_sheet_is_not(self):
        """Sheet 2's details have a column of their own, so a pin against
        THIS fan names a balloon that is not in it."""
        got = draw.stray_pin_faults({"7": "left"},
                                    {"07": ("detail:B", 0)},
                                    ("detail:B",),
                                    {("detail:B", 0): "left"})
        self.assertEqual(len(got), 1, got)
        self.assertIn("part 7", got[0])
        self.assertIn("continuation sheet", got[0])

    def test_the_same_part_on_a_view_of_this_sheet_is_served(self):
        self.assertEqual(
            draw.stray_pin_faults({"7": "left"}, {"07": ("section", 1)},
                                  ("detail:B",), {("section", 1): "left"}),
            [])

    def test_a_pin_on_a_one_column_fan_has_no_side_to_keep(self):
        got = draw.stray_pin_faults({"7": "left", "12": "right"},
                                    {"07": ("front", 0),
                                     "12": ("front", 1)}, (), {})
        self.assertEqual(len(got), 1, got)
        self.assertIn("ONE column", got[0])
        self.assertIn("7, 12", got[0])
        self.assertIn('"both"', got[0])

    def test_no_side_map_at_all_reads_as_one_column(self):
        got = draw.stray_pin_faults({"7": "left"}, {"07": ("front", 0)},
                                    (), None)
        self.assertEqual(len(got), 1, got)
        self.assertIn("ONE column", got[0])

    def test_both_faults_are_reported_together(self):
        got = draw.stray_pin_faults({"7": "left"}, {}, (), {})
        self.assertEqual(len(got), 2, got)
        self.assertIn("does nothing", got[0])
        self.assertIn("ONE column", got[1])

    def test_no_pins_says_nothing_whatever_the_fan_did(self):
        self.assertEqual(draw.stray_pin_faults({}, {}, (), {}), [])
        self.assertEqual(draw.stray_pin_faults({}, {}, (), None), [])


class TheLockTakesBothSpellingsTest(unittest.TestCase):

    def problems(self, sides):
        m = {"parts": [{"part_id": "01"}, {"part_id": "07"},
                       {"part_id": "12"}],
             "assembly_sheet": {"enabled": True, "scale": "1:2",
                                "front_view": "+Y",
                                "balloon_sides": sides}}
        return [p for p in mf.assembly_sheet_problems(m)
                if "balloon_sides" in p]

    def test_the_id_as_the_parts_list_writes_it(self):
        self.assertEqual(self.problems({"left": ["07"]}), [])

    def test_and_the_bare_number_it_balloons_as(self):
        """Refused before as naming no such part, while the fan wanted
        exactly this spelling: between them, part 07 could not be pinned
        at all."""
        self.assertEqual(self.problems({"left": ["7"]}), [])

    def test_a_part_that_really_is_not_there_is_still_refused(self):
        bad = self.problems({"left": ["99"]})
        self.assertTrue(any("no such part" in p for p in bad), bad)

    def test_and_so_is_one_on_both_columns_however_it_is_spelled(self):
        bad = self.problems({"left": ["07"], "right": ["7"]})
        self.assertTrue(any("both columns" in p for p in bad), bad)
        self.assertTrue(any("part 07" in p for p in bad), bad)

    def test_two_different_parts_on_two_columns_are_fine(self):
        self.assertEqual(self.problems({"left": ["7"], "right": ["12"]}), [])

    def test_the_plain_modes_are_still_checked(self):
        self.assertTrue(self.problems("sideways"))
        self.assertEqual(self.problems("both"), [])


if __name__ == "__main__":
    unittest.main()
