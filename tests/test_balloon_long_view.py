# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""One column on a long view, where two would be shorter (issue #44).

Run with:  python3 -m unittest discover -s tests -v

The fan split in two only when ONE column could not hold the balloons. On
a long slender article drawn across the sheet — the TF-07 float at 1:2 on
A2 landscape — the column sits on the right, so a part at the LEFT end
got a leader the whole length of the view: through its neighbours'
leaders (balloon 5 crossed 4, 10 and 19 on the real sheet), over the
other parts' ink and across the section's own letters, while the left of
the sheet stood empty.

Both arrangements are drawn now and the sheet keeps the one that reads
better — the balloons it could not place first, then the placement
faults, then the leaders that cross, and only then the total leader
length. A fan that was already short keeps what it had.
"""

import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import draw  # noqa: E402
import musa_writer as mw  # noqa: E402

from test_balloon_columns import (LEN, asm_manifest,  # noqa: E402
                                  balloon_circles, crosses, leaders,
                                  long_assembly)

FEW = 10                    # part numbers one column holds easily


def build(n=FEW, scale="1:10", sides=None):
    """The long assembly as a finished sheet."""
    tmp = tempfile.TemporaryDirectory(prefix="fabpipe-long-view-")
    m = asm_manifest(Path(tmp.name), n=n, scale=scale)
    if sides is not None:
        m["assembly_sheet"]["balloon_sides"] = sides
    built = draw.build_assembly_sheet(m, {"assembly:front": long_assembly(n)})
    ctx, _replaced, lay, meta = built[0]
    return ctx, lay, meta, ctx.render(), tmp


def leader_length(ctx, text):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1])
               for a, b in leaders(text)) / ctx.t


def crossings(text):
    ls = leaders(text)
    return sum(1 for i in range(len(ls)) for j in range(i + 1, len(ls))
               if crosses(ls[i], ls[j]))


class SideAssignmentTest(unittest.TestCase):
    """balloon_sides itself, asked of a fan one column could hold."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 10)
        self.job = long_assembly(FEW)
        self.by_view = {"front": [(k, str(k + 1)) for k in range(FEW)]}
        self.columns = {"left": -100.0, "right": LEN + 100.0}

    def sides(self, always):
        return draw.balloon_sides(self.ctx, {"front": self.job},
                                  {"front": (0.0, 0.0)}, self.by_view,
                                  FEW + 5, self.columns, always=always)

    def test_the_overflow_rule_is_what_it_always_was(self):
        self.assertEqual(self.sides(False), {})

    def test_asked_outright_it_splits_a_fan_that_would_fit(self):
        sides = self.sides(True)
        self.assertEqual(len(sides), FEW)
        self.assertEqual(set(sides.values()), {"left", "right"})

    def test_each_balloon_takes_the_side_its_own_part_is_nearer(self):
        sides = self.sides(True)
        self.assertEqual(sides[("front", 0)], "left")
        self.assertEqual(sides[("front", FEW - 1)], "right")


class FanQualityTest(unittest.TestCase):
    """What "reads better" means, in order."""

    class Lay:
        def __init__(self, leads, unresolved=0, faults=0):
            self.leaders = [(t, k, "balloon") for t, k in leads]
            self.unresolved = ["x"] * unresolved
            self.faults = ["y"] * faults

    def q(self, leads, unresolved=0, faults=0):
        return draw.fan_quality(self.Lay(leads, unresolved, faults),
                                (0, 0, 0))

    def test_a_shorter_fan_wins_when_nothing_else_separates_them(self):
        short = self.q([((0, 0), (10, 0))])
        long = self.q([((0, 0), (90, 0))])
        self.assertLess(short, long)
        self.assertEqual(short[3], 10.0)

    def test_a_balloon_it_could_not_place_beats_any_length(self):
        self.assertLess(self.q([((0, 0), (90, 0))]),
                        self.q([((0, 0), (1, 0))], unresolved=1))

    def test_a_fault_beats_a_crossing_and_a_crossing_beats_length(self):
        self.assertLess(self.q([((0, 0), (90, 0))]),
                        self.q([((0, 0), (1, 0))], faults=1))
        crossing = self.q([((0, 0), (10, 10)), ((0, 10), (10, 0))])
        self.assertEqual(crossing[2], 1)
        self.assertLess(self.q([((0, 0), (90, 0))]), crossing)


class LongViewSheetTest(unittest.TestCase):
    """The whole sheet: ten part numbers along an 800 mm article, which
    one column holds and yet reads badly."""

    @classmethod
    def setUpClass(cls):
        cls.ctx, cls.lay, cls.meta, cls.text, cls.tmp = build()
        (cls.one_ctx, cls.one_lay, cls.one_meta, cls.one_text,
         cls.one_tmp) = build(sides="one")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        cls.one_tmp.cleanup()

    def test_it_takes_a_column_each_side(self):
        self.assertEqual(self.meta["balloons"]["columns"], 2)
        xs = sorted({round(c[0], 3) for c in balloon_circles(self.text)})
        self.assertEqual(len(xs), 2, xs)

    def test_every_part_number_is_ballooned_and_none_cross(self):
        self.assertEqual([u for u in self.lay["unresolved"]
                          if "balloon" in u], [])
        self.assertEqual(len(balloon_circles(self.text)), FEW)
        self.assertEqual(crossings(self.text), 0)

    def test_the_single_column_is_the_failure_this_fixes(self):
        """What the sheet did before: the far end's balloons cross, and
        the ones the column cannot reach cleanly are dropped."""
        self.assertEqual(self.one_meta["balloons"]["columns"], 1)
        self.assertLess(len(balloon_circles(self.one_text)), FEW)
        self.assertTrue([u for u in self.one_lay["unresolved"]
                         if "balloon" in u])

    def test_the_leaders_are_shorter_than_one_column_would_draw(self):
        self.assertLess(leader_length(self.ctx, self.text)
                        / max(1, len(leaders(self.text))),
                        leader_length(self.one_ctx, self.one_text)
                        / max(1, len(leaders(self.one_text))) * 2.0)


class ManifestLeverTest(unittest.TestCase):
    """`balloon_sides` says it outright when the sheet's own choice is
    not the one the designer wants."""

    def test_both_asks_for_two_columns(self):
        _ctx, _lay, meta, text, tmp = build(n=4, sides="both")
        self.assertEqual(meta["balloons"]["columns"], 2)
        self.assertEqual(len({round(c[0], 3) for c in
                              balloon_circles(text)}), 2)
        tmp.cleanup()

    def test_a_part_may_be_pinned_to_a_column(self):
        """Part 10 sits at the right end, so the fan puts it on the right;
        pinned left, it goes left and stays there."""
        _ctx, _lay, _meta, text, tmp = build(sides={"left": ["10"]})
        xs = sorted({round(c[0], 3) for c in balloon_circles(text)})
        left = min(xs)
        nums = balloon_numbers(text)
        self.assertEqual(nums.get("10"), left, nums)
        tmp.cleanup()

    def test_the_lock_refuses_a_side_it_cannot_draw(self):
        import manifest
        m = {"parts": [{"part_id": "01"}, {"part_id": "02"}],
             "assembly_sheet": {"enabled": True, "scale": "1:2",
                                "front_view": "+Y",
                                "balloon_sides": "sideways"}}
        self.assertTrue(any("balloon_sides" in p for p in
                            manifest.assembly_sheet_problems(m)))
        m["assembly_sheet"]["balloon_sides"] = {"left": ["09"]}
        self.assertTrue(any("no such part" in p for p in
                            manifest.assembly_sheet_problems(m)))
        m["assembly_sheet"]["balloon_sides"] = {"left": ["01"],
                                                "right": ["01"]}
        self.assertTrue(any("both columns" in p for p in
                            manifest.assembly_sheet_problems(m)))
        m["assembly_sheet"]["balloon_sides"] = {"left": ["01"]}
        self.assertEqual([p for p in manifest.assembly_sheet_problems(m)
                          if "balloon_sides" in p], [])


def balloon_numbers(text):
    """{P.NO. as drawn: the x of the balloon circle it is written in}.

    The number is an MTEXT a little off the circle's centre (cell_text
    nudges it so the glyphs sit square in the ring), so each is paired
    with the circle it is nearest."""
    out, lines = {}, text.splitlines()
    circles = balloon_circles(text)
    for i, line in enumerate(lines):
        t = line.split()
        if t and t[0] == "MTEXT" and line.endswith(mw.P_ANNO) \
                and i + 1 < len(lines) and lines[i + 1].strip().isdigit():
            x, y = float(t[1]), float(t[2])
            cx, cy, r = min(circles, key=lambda c: math.hypot(c[0] - x,
                                                             c[1] - y))
            if math.hypot(cx - x, cy - y) <= r:
                out[lines[i + 1].strip()] = round(cx, 3)
    return out


if __name__ == "__main__":
    unittest.main()
