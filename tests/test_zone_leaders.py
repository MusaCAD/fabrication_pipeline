# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Issue #88: a leader out of a zone may cross its outline, a zone's label
keeps off dimension lines, and its tie meets the outline at an angle."""

from __future__ import annotations

import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for d in ("src", "samples", "tests"):
    sys.path.insert(0, str(ROOT / d))

import draw                        # noqa: E402
import layout_check as lc          # noqa: E402
import musa_writer as mw           # noqa: E402

OFF = (100.0, 150.0)
RING = {"view": "front", "shape": "annulus", "center": [0.0, 0.0],
        "r": 20.0, "r2": 30.0}
CIRCLE = {"view": "front", "shape": "circle", "center": [0.0, 0.0],
          "r": 20.0}
BOX = {"view": "front", "shape": "cylinder", "axis": "v",
       "center": [0.0, 0.0], "r": 10.0, "from": -30.0, "to": 30.0}


def layout():
    ctx = draw.sheet_context({"parts": []}, {
        "drg_no": "T", "paper": None, "scale": "1:1"}, 1, 1)
    return ctx, draw.Layout(ctx)


def at(x, y):
    return (OFF[0] + x, OFF[1] + y)


class RoundTheTargetTest(unittest.TestCase):

    def test_what_a_zone_encloses(self):
        for spec, pt, want in (
                (CIRCLE, (5, 5), True), (CIRCLE, (25, 0), False),
                (CIRCLE, (20, 0), False),       # ON it: it names the zone
                (RING, (25, 0), True),          # in the band
                (RING, (0, 0), True),           # in the hole: both rings
                (RING, (31, 0), False),
                (BOX, (0, 29), True), (BOX, (11, 0), False)):
            with self.subTest(shape=spec["shape"], pt=pt):
                self.assertEqual(
                    draw.zone_encloses(spec, at(*pt), OFF), want)

    def cross(self, spec, tip, knee):
        ctx, lay = layout()
        draw.place_zones(ctx, lay, [dict(spec, label="KEEP OUT")],
                         {"front": OFF})
        return lay, lay.crossing_ink(at(*tip), at(*knee))

    def test_a_leader_from_inside_may_cross_it(self):
        for spec in (CIRCLE, RING, BOX):
            _lay, hit = self.cross(spec, (3, 2), (60, 5))
            self.assertIsNone(hit, spec["shape"])

    def test_one_from_outside_may_not(self):
        _lay, hit = self.cross(CIRCLE, (-40, 0), (60, 3))
        self.assertIn("KEEP OUT", hit)

    def test_only_the_zone_round_it(self):
        """A second zone between the target and the words is still ink
        that is not the leader's own."""
        ctx, lay = layout()
        draw.place_zones(ctx, lay, [
            dict(CIRCLE, r=10.0, label="MINE"),
            dict(CIRCLE, r=8.0, center=[35.0, 0.0], label="OTHER")],
            {"front": OFF})
        self.assertIn("OTHER", lay.crossing_ink(at(0, 0), at(60, 1)))
        self.assertIsNone(lay.crossing_ink(at(0, 0), at(20, 60)))

    def test_a_slanting_crossing_ranks_below_a_square_one(self):
        lay, _hit = self.cross(BOX, (0, 0), (60, 0))
        self.assertEqual(lay.zone_slant(at(0, 0), at(60, 0)), 0)
        self.assertEqual(lay.zone_slant(at(0, -28), at(14, 20)), 1)


class TheLabelAndTheDimensionsTest(unittest.TestCase):

    def placed(self, first=(), then=()):
        ctx, lay = layout()
        draw.place_zones(ctx, lay, [dict(CIRCLE, label="KEEP-OUT")],
                         {"front": OFF})
        lay.ext_lines += [(a, b, "an extension line") for a, b in first]
        draw.place_zone_labels(ctx, lay)
        was = lay.zone_labels[0]["rect"]
        lay.ext_lines += [(a, b, "an extension line") for a, b in then]
        draw.place_zone_labels(ctx, lay, last=True)
        return ctx, lay, was, lay.zone_labels[0]["rect"]

    def test_it_is_set_down_clear_of_a_line_already_there(self):
        _c, _l, _was, free = self.placed()
        mid = (free[0] + free[2]) / 2.0
        line = ((mid, free[1] - 30.0), (mid, free[3] + 30.0))
        _c, lay, _was, r = self.placed(first=[line])
        self.assertNotEqual(r, free)
        self.assertIsNone(draw.zone_label_crossed(lay.ctx, lay, r))

    def test_it_moves_for_one_drawn_after_it(self):
        _c, _l, _was, free = self.placed()
        mid = (free[0] + free[2]) / 2.0
        line = ((mid, free[1] - 30.0), (mid, free[3] + 30.0))
        ctx, lay, was, r = self.placed(then=[line])
        self.assertEqual(was, free)
        self.assertNotEqual(r, was)
        # moved, not drawn twice: one label, one claim, one record
        self.assertEqual(len([e for e in ctx.entities if "KEEP-OUT" in e]),
                         1)
        self.assertEqual(len(lay.labels), 1)
        self.assertEqual(len([c for c in lay.claims
                              if c[4] == "zone-KEEP-OUT"]), 1)

    def test_one_nothing_crosses_stays_where_it_was(self):
        _c, lay, was, r = self.placed()
        self.assertEqual(r, was)
        self.assertEqual(lay.nudges, 0)


class TheTieTest(unittest.TestCase):

    BOXSEGS = [((0, 0), (20, 0)), ((20, 0), (20, 60)),
               ((20, 60), (0, 60)), ((0, 60), (0, 0))]

    def angle(self, tie, segs):
        (st, q) = tie[:2]
        best = min(segs, key=lambda sg: draw._seg_pt_dist(sg[0], sg[1], q))
        (a, b) = best
        d, ln = math.dist(st, q), math.dist(a, b)
        sine = abs((q[0] - st[0]) * (b[1] - a[1])
                   - (q[1] - st[1]) * (b[0] - a[0])) / (d * ln)
        return math.degrees(math.asin(min(1.0, sine)))

    def test_it_meets_the_outline_at_an_angle_wherever_the_label_is(self):
        for label in ((-40, -30, -2, -26), (-30, -30, 0, -26),
                      (30, 10, 60, 14), (-5, -40, 25, -36),
                      (0, 80, 30, 84), (-60, 20, -15, 24)):
            with self.subTest(label=label):
                tie = draw._tie_segment(label, self.BOXSEGS)
                self.assertIsNotNone(tie)
                self.assertGreaterEqual(self.angle(tie, self.BOXSEGS),
                                        draw.ZONE_TIE_MIN_DEG - 1e-6)
                # it ends away from every corner
                for c in ((0, 0), (20, 0), (20, 60), (0, 60)):
                    self.assertGreater(math.dist(tie[1], c), 1.0)

    def test_it_goes_round_a_leader_already_down(self):
        """Issue #89: the tie is drawn after the callouts, so it is the
        tie that keeps off their leaders and their words."""
        ctx, lay = layout()
        draw.place_zones(ctx, lay, [dict(CIRCLE, r=6.0, label="KEEP-OUT")],
                         {"front": OFF})
        # a ring of claims leaves nothing near, so the label needs a tie
        lay.claim((OFF[0] - 20, OFF[1] - 20, OFF[0] + 20, OFF[1] + 20),
                  "crowd")
        draw.place_zone_labels(ctx, lay)
        self.assertEqual([e for e in ctx.entities if e.startswith("LINE ")
                          and e.endswith(mw.P_ANNO)], [])
        r = lay.zone_labels[0]["rect"]
        mid = ((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0)
        half = ((mid[0] + OFF[0]) / 2.0, (mid[1] + OFF[1]) / 2.0)
        dx, dy = mid[0] - OFF[0], mid[1] - OFF[1]
        ln = math.hypot(dx, dy)
        nx, ny = -dy / ln, dx / ln
        wall = ((half[0] - 9 * nx, half[1] - 9 * ny),
                (half[0] + 9 * nx, half[1] + 9 * ny))
        lay.leaders.append((*wall, "callout-X"))
        draw.place_zone_labels(ctx, lay, last=True)
        tie, = [e.split() for e in ctx.entities if e.startswith("LINE ")
                and e.endswith(mw.P_ANNO)]
        a, b = (float(tie[1]), float(tie[2])), (float(tie[3]), float(tie[4]))
        self.assertFalse(draw._segs_cross(a, b, *wall, 0.0))

    def test_the_check_reads_one_that_lies_along_it(self):
        def found(a, b):
            text = "\n".join([
                "MUSACAD 40", "UNITS mm", "CURRENT 0", "LTSCALE 1",
                "LAYER 255 255 255 0 25 1 0 0 0",
                mw.ltypedef("PHANTOM", "Phantom", (8.0, -1.5, 1.5, -1.5)),
                mw.dimstyle(3.0, 2.5),
                mw.polyline([(50, 50), (70, 50), (70, 110), (50, 110)],
                            closed=True, props=mw.loaded_props(4)),
                mw.line(a, b, mw.P_ANNO), "END"]) + "\n"
            return [f["kind"] for f in lc.check_sheet(
                text, (0.0, 0.0, 200.0, 200.0), 1.0)]
        self.assertIn("tie-on-outline", found((50.2, 30.0), (50.0, 90.0)))
        self.assertNotIn("tie-on-outline", found((40.0, 30.0), (60.0, 50.0)))


class ASegmentThroughARectTest(unittest.TestCase):
    def test_it_meets_it(self):
        self.assertEqual(
            draw._seg_rect_dist((5, -50), (5, 50), (0, 0, 10, 4)), 0.0)
        self.assertAlmostEqual(
            draw._seg_rect_dist((12, -50), (12, 50), (0, 0, 10, 4)), 2.0)


class TheSheetTest(unittest.TestCase):
    """The issue's own sheet: callouts out of a ring and out of a keep-out,
    in a plan and in a section, under and over two dimensions."""

    @classmethod
    def setUpClass(cls):
        import sample_zone_leaders as s
        import sample_zones as sz
        with tempfile.TemporaryDirectory() as d:
            cls.info = s.build(Path(d))
            cls.values, cls.faults = sz.check(cls.info)
            cls.text = cls.info["musa"].read_text()

    def test_every_callout_is_placed_with_no_fault(self):
        self.assertEqual(self.info["layout"]["faults"], [])
        self.assertEqual(self.info["layout"]["unresolved"], [])

    def test_both_checks_pass(self):
        self.assertEqual((self.values, self.faults), ([], []))


if __name__ == "__main__":
    unittest.main()
