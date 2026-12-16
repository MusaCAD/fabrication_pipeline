# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A column the leader can reach (issue #67).

Run with:  python3 -m unittest discover -s tests -v

A split fan is ordered within its OWN column, so when its leaders still
cross after `_uncross` and `_order_against_ink` have run, the rows that
column can offer and the order its arrows must be seen in DISAGREE, and
no exchange of pairs will settle it. On the sheet this was found on —
the section drawn under the front view, the detail island beside the
left column — every leader from a LOW knee to a part at the far end of
the front view crossed the section, so the parts that had to be reached
from a high knee were exactly the ones the fan wanted at the bottom.

What was never asked again is the SIDE. It is chosen once, by how far
each arrow is from each column, and the balloons the fan could not get
right are sent to the other column together and the whole fan drawn
again. These are the pieces of that: which balloons are in trouble, the
order they are tried in, and the sides that may never be offered.
"""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402


def fan(leaders, unresolved=()):
    """A layout as `fan_trouble` reads one: its leaders and what it could
    not place, with nothing of anybody else's in front of them."""
    return SimpleNamespace(leaders=list(leaders),
                           unresolved=list(unresolved), faults=[])


class TheBalloonALabelNamesTest(unittest.TestCase):
    """`balloon-<P.NO.>-<rank>`, as the fan labels its own leaders."""

    def test_it_reads_the_part_number(self):
        self.assertEqual(draw._balloon_of("balloon-07-2"), "07")

    def test_a_one_digit_number_as_the_sheet_draws_it(self):
        self.assertEqual(draw._balloon_of("balloon-5-0"), "5")

    def test_a_view_qualified_label_is_read_too(self):
        self.assertEqual(draw._balloon_of("balloon-12-1:section"), "12")

    def test_somebody_else_s_leader_is_not_a_balloon(self):
        for lab in ("callout-3", "dim-h", "", "balloon", "balloon-9"):
            self.assertEqual(draw._balloon_of(lab), "", lab)


class WhatTheFanCouldNotGetRightTest(unittest.TestCase):
    """fan_trouble: the balloons that cross another's leader, and the
    ones the fan could not place at all."""

    BASE = (0, 0, 0)

    def test_a_fan_with_nothing_wrong_asks_for_nothing(self):
        lay = fan([((10.0, 10.0), (0.0, 10.0), "balloon-1-0"),
                   ((10.0, 20.0), (0.0, 20.0), "balloon-2-1")])
        self.assertEqual(draw.fan_trouble(lay, self.BASE), [])

    def test_both_balloons_of_a_crossing_pair_are_named(self):
        lay = fan([((10.0, 10.0), (0.0, 20.0), "balloon-1-0"),
                   ((10.0, 20.0), (0.0, 10.0), "balloon-2-1")])
        self.assertEqual(draw.fan_trouble(lay, self.BASE), ["1", "2"])

    def test_the_farthest_reaching_leader_is_tried_first(self):
        # 2 reaches 60 across the sheet, 1 only 20 — and it is the
        # shallow far-reaching leader that has to clear whatever lies
        # between, which is the one the fan wants at the bottom
        lay = fan([((20.0, 10.0), (0.0, 20.0), "balloon-1-0"),
                   ((60.0, 20.0), (0.0, 10.0), "balloon-2-1")])
        self.assertEqual(draw.fan_trouble(lay, self.BASE), ["2", "1"])

    def test_a_balloon_it_could_not_place_comes_first_of_the_lot(self):
        lay = fan([((20.0, 10.0), (0.0, 20.0), "balloon-1-0"),
                   ((60.0, 20.0), (0.0, 10.0), "balloon-2-1")],
                  ["balloon-3-2: no knee"])
        self.assertEqual(draw.fan_trouble(lay, self.BASE), ["3", "2", "1"])

    def test_only_this_fan_s_own_leaders_are_read(self):
        lay = fan([((10.0, 10.0), (0.0, 20.0), "balloon-1-0"),
                   ((10.0, 20.0), (0.0, 10.0), "balloon-2-1")])
        self.assertEqual(draw.fan_trouble(lay, (2, 0, 0)), [])

    def test_a_crossing_with_a_callout_is_not_this_fan_s_business(self):
        # a leader that crosses a stranger's is ranked by fan_mark, not
        # answered by a column: the stranger would not move with it
        lay = fan([((10.0, 10.0), (0.0, 20.0), "balloon-1-0"),
                   ((10.0, 20.0), (0.0, 10.0), "callout-2")])
        self.assertEqual(draw.fan_trouble(lay, self.BASE), ["1"])


class TheOtherColumnTest(unittest.TestCase):
    """fan_side_moves: the side each balloon in trouble has not tried."""

    PLAN = {"01": ("front", 0), "02": ("front", 1), "03": ("section", 0)}
    SIDES = {("front", 0): "left", ("front", 1): "right"}

    def moves(self, trouble, pinned=()):
        return draw.fan_side_moves(self.PLAN, self.SIDES, set(pinned),
                                   trouble, draw.disp_no)

    def test_each_one_is_offered_the_side_it_has_not_got(self):
        self.assertEqual(self.moves(["1", "2"]),
                         {"1": "right", "2": "left"})

    def test_a_balloon_the_fan_got_right_is_not_offered_anything(self):
        self.assertEqual(self.moves(["1"]), {"1": "right"})

    def test_a_side_the_manifest_pinned_is_never_offered(self):
        # `balloon_sides` is a decision, like `balloon_in`, and is kept
        # whatever it costs
        self.assertEqual(self.moves(["1", "2"], pinned=["1"]),
                         {"2": "left"})

    def test_a_balloon_with_no_side_of_its_own_is_read_as_the_right(self):
        self.assertEqual(self.moves(["3"]), {"3": "left"})

    def test_the_numbers_are_the_ones_the_sheet_draws(self):
        # the plan is keyed by the manifest's "01" and the fan by the
        # drawn "1" (issue #50)
        self.assertEqual(sorted(self.moves(["1", "2", "3"])),
                         ["1", "2", "3"])


class WhenAnArrangementIsWorthTakingTest(unittest.TestCase):
    """fan_improves: the rule every pass of this engine keeps — a tie
    keeps what the sheet has, so a fan nothing improves is the fan it
    always was, byte for byte."""

    HAS = (1, 0, 5, 0, 4044.75)

    def test_fewer_crossings_is_worth_taking(self):
        self.assertTrue(draw.fan_improves((1, 0, 0, 0, 4400.0), self.HAS))

    def test_a_balloon_more_on_the_sheet_outranks_every_crossing(self):
        self.assertTrue(draw.fan_improves((0, 0, 2, 0, 4697.0), self.HAS))

    def test_a_balloon_fewer_is_not_worth_any_of_it(self):
        self.assertFalse(draw.fan_improves((3, 0, 0, 0, 2700.0), self.HAS))

    def test_a_tie_keeps_what_the_sheet_has(self):
        self.assertFalse(draw.fan_improves(self.HAS, self.HAS))

    def test_a_shorter_fan_is_taken_only_when_nothing_else_differs(self):
        self.assertTrue(draw.fan_improves((1, 0, 5, 0, 4044.74), self.HAS))
        self.assertFalse(draw.fan_improves((1, 0, 5, 1, 10.0), self.HAS))


class HowFarItLooksTest(unittest.TestCase):

    def test_the_walk_is_bounded(self):
        # each step is a whole fan drawn again, and a fan that needs more
        # than a handful has a column problem no side can answer
        self.assertTrue(2 <= draw.FAN_SIDE_TRIES <= 8)


if __name__ == "__main__":
    unittest.main()
