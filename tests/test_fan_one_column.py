# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""One column is ONE fan, and it keeps off the sheet's own labels
(issue #51).

Run with:  python3 -m unittest discover -s tests -v

The real failure: an assembly at 1:2 on A3 landscape — front view on top,
section A-A below it, a detail of one end under the section — where the
right-hand column carried balloons for the section AND for the detail.
Two things were wrong and each is a fixture here:

* a single column (not `dense`) was ordered by its landings' HEIGHTS
  alone, its arrows slid along their own edges as each knee was tried,
  and `_uncross` never ran, so the detail's balloons took the top rows
  and each of their leaders crossed each of the section's;
* every balloon that stepped DOWN the column for a view in its way
  (issue #20) left the rows fan_rows had passed over behind, and nothing
  looked again: on the project's own sheet one landed across the cutting
  plane's sight arrow and another ran through the section's own letter.

And the fan never asked about the pipeline's own TEXT at all, so a
detail at the left with its balloons in the column below it ran every
leader up through "DETAIL B (5:1)".
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "tools"))

import common  # noqa: E402
import draw  # noqa: E402
import layout_check as lc  # noqa: E402
import musa_writer as mw  # noqa: E402
import widen_template  # noqa: E402

from test_balloon_views import WholeSheetTest  # noqa: E402


class KneeSpoiltLabelTest(unittest.TestCase):
    """The rule itself: a row whose leader runs through one of the
    sheet's own labels is no good for a balloon."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 5)
        # a caption sitting just below the knee, as "SECTION A-A" does
        self.cap = (90.0, 48.0, 140.0, 52.0)

    def spoilt(self, tip, knee, labels=None):
        return draw.knee_spoilt(self.ctx, tip, knee, (), (),
                                [(self.cap, "SECTION A-A")]
                                if labels is None else labels)

    def test_a_leader_through_a_caption_is_named(self):
        why = self.spoilt((20.0, 70.0), (120.0, 40.0))
        self.assertIsNotNone(why)
        self.assertIn("SECTION A-A", why)
        self.assertIn("label", why)

    def test_a_leader_clear_of_it_is_not(self):
        self.assertIsNone(self.spoilt((20.0, 70.0), (120.0, 60.0)))

    def test_a_graze_at_the_corner_is_not_running_through_it(self):
        # along the caption's top edge, a whisker above it
        self.assertIsNone(self.spoilt((20.0, 52.05), (139.0, 52.05)))

    def test_no_labels_nothing_to_say(self):
        self.assertIsNone(self.spoilt((20.0, 70.0), (120.0, 40.0), []))

    def test_the_pictorial_still_comes_first(self):
        why = draw.knee_spoilt(self.ctx, (20.0, 70.0), (120.0, 40.0),
                               (), [(0.0, 0.0, 200.0, 200.0)],
                               [(self.cap, "SECTION A-A")])
        self.assertIn("pictorial", why)


class FanRowsFallbackTest(unittest.TestCase):
    """fan_rows passes a row over for the whole fan at once, so asking
    for one row more than the column has used to give PLAIN rows, which
    skip nothing at all."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 5)
        self.kx = 200.0
        self.start = 300.0
        self.pitch = 20.0
        self.tips = [(20.0, 300.0), (20.0, 200.0)]
        # a sight arrow standing between the view and the column, which
        # a leader at the start row would cross
        self.arrow = [((150.0, 294.0), (150.0, 306.0))]

    def rows(self, labels=(), floor=0.0, tips=None):
        return draw.fan_rows(self.ctx, self.kx, self.start, self.pitch,
                             self.tips if tips is None else tips,
                             self.arrow, (), floor, labels)

    def test_with_nothing_in_the_way_the_rows_are_the_pitch(self):
        got = draw.fan_rows(self.ctx, self.kx, self.start, self.pitch,
                            self.tips)
        self.assertEqual(got, [self.start, self.start - self.pitch])

    def test_the_arrow_s_row_is_passed_over(self):
        got = self.rows()
        self.assertEqual(len(got), 2)
        self.assertLess(got[0], self.start)

    def test_a_label_the_column_cannot_skip_keeps_the_arrow_s_rows(self):
        """The bug: a caption across the WHOLE column leaves no row at
        all, and the fan used to take plain rows — losing the arrow it
        could have kept off."""
        wall = [((0.0, 0.0, 400.0, 400.0), "DETAIL B (5:1)")]
        got = self.rows(labels=wall)
        self.assertEqual(len(got), 2)
        self.assertEqual(got, self.rows(),
                         "the rows should fall back to the arrows alone")
        self.assertNotEqual(got, [self.start, self.start - self.pitch])

    def test_a_label_alone_is_read_as_the_arrows_are(self):
        """Nothing else in the way: a row whose leader runs through a
        caption is passed over on the caption's account alone."""
        cap = [((150.0, 294.0, 250.0, 306.0), "SECTION A-A")]
        got = draw.fan_rows(self.ctx, self.kx, self.start, self.pitch,
                            self.tips, (), (), 0.0, cap)
        self.assertEqual(len(got), 2)
        self.assertLess(got[0], self.start,
                        "the caption's own row should have been skipped")

    def test_when_neither_fits_the_plain_rows_are_kept(self):
        plain = [self.start, self.start - self.pitch]
        self.assertEqual(self.rows(floor=self.start - 1.0), plain)


class FanMarkTest(unittest.TestCase):
    """How two arrangements of one fan are compared."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 5)
        self.lay = draw.Layout(self.ctx)
        self.base = (0, 0, 0)

    def add(self, tip, knee):
        self.lay.leaders.append((tip, knee, "balloon-01-0"))

    def test_a_clean_fan_marks_nothing(self):
        self.add((10.0, 10.0), (100.0, 20.0))
        self.assertEqual(draw.fan_mark(self.lay, self.base)[:4],
                         (0, 0, 0, 0))

    def test_a_leader_on_a_label_counts(self):
        self.add((10.0, 10.0), (100.0, 20.0))
        def spoilt(_t, _k):
            return "through the label 'SECTION A-A'"
        self.assertEqual(draw.fan_mark(self.lay, self.base, spoilt)[3], 1)

    def test_a_leader_on_a_dimension_line_counts_too(self):
        self.add((10.0, 10.0), (100.0, 20.0))
        self.lay.dim_lines.append(((50.0, 0.0), (50.0, 100.0),
                                   "the 42 mm dimension"))
        self.assertEqual(draw.fan_mark(self.lay, self.base)[3], 1)

    def test_one_count_per_leader_however_many_kinds(self):
        self.add((10.0, 10.0), (100.0, 20.0))
        self.lay.dim_lines.append(((50.0, 0.0), (50.0, 100.0), "a dim"))
        def spoilt(_t, _k):
            return "through the label 'A'"
        self.assertEqual(draw.fan_mark(self.lay, self.base, spoilt)[3], 1)

    def test_it_ranks_below_a_crossing_and_above_the_length(self):
        q = draw.fan_quality(self.lay, self.base)
        mark = draw.fan_mark(self.lay, self.base)
        self.assertEqual(mark[:3], q[:3])        # unresolved, faults, cross
        self.assertEqual(mark[4], q[3])          # the length, one place later
        # a fan with a bad leader loses to one without, and a crossing
        # loses to both
        self.assertLess((0, 0, 0, 0, 999.0), (0, 0, 0, 1, 1.0))
        self.assertLess((0, 0, 0, 9, 999.0), (0, 0, 1, 0, 1.0))


class UnaskedTheFanIsWhatItWasTest(unittest.TestCase):
    """`settle_rows` is a lever: unasked, the fan does not even look at
    the labels, so a sheet nothing improves is the sheet it always
    was."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 5)
        self.ctx.dimstyles = draw.sheet_dimstyles(self.ctx)
        area = self.ctx.draw_area
        self.x0 = area[0] + self.ctx.mm(20.0)
        self.y0 = (area[1] + area[3]) / 2.0

    def fan(self, labels=(), settle_rows=False):
        layout = draw.Layout(self.ctx)
        job = {"visible": [], "hidden": [], "hatch_groups": [],
               "bounds": [[0.0, 0.0], [60.0, 40.0]],
               "instances": [
                   {"name": "A", "label": "A",
                    "edges": [{"t": "seg", "a": [0.0, 0.0],
                               "b": [0.0, 40.0]}],
                    "bbox": [0.0, 0.0, 0.0, 40.0], "center": [0.0, 20.0]},
                   {"name": "B", "label": "B",
                    "edges": [{"t": "seg", "a": [60.0, 0.0],
                               "b": [60.0, 40.0]}],
                    "bbox": [60.0, 0.0, 60.0, 40.0],
                    "center": [60.0, 20.0]}]}
        job["visible"] = [e for i in job["instances"] for e in i["edges"]]
        recs, _next = draw.balloons_fan(
            self.ctx, layout, job, (self.x0, self.y0),
            [(0, "01"), (1, "02")], start_y=self.y0 + 60.0,
            knee_x=self.x0 + 300.0, labels=labels, settle_rows=settle_rows)
        return recs, layout

    def test_a_label_across_the_whole_column_changes_nothing(self):
        wall = [((0.0, 0.0, 1e5, 1e5), "DETAIL B (5:1)")]
        plain, _l = self.fan()
        self.assertEqual(self.fan(labels=wall)[0], plain)

    def test_asked_it_reads_them(self):
        wall = [((0.0, 0.0, 1e5, 1e5), "DETAIL B (5:1)")]
        asked, lay = self.fan(labels=wall, settle_rows=True)
        self.assertTrue(asked)
        self.assertTrue(any("DETAIL B (5:1)" in f for f in lay.faults),
                        lay.faults)


# --------------------------------------------------- the finished sheet

class SheetFixture(unittest.TestCase):
    """The issue's own layout, drawn through the whole builder: front
    view, section A-A below it, and a detail of the section carrying
    balloons of its own, so one column holds two views' balloons.

    test_balloon_views.WholeSheetTest already builds that assembly and
    its manifest; it is used here for the fixture only (one of its own
    test methods names the instance; none of them runs)."""

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory(prefix="fabpipe-fan51-")
        cls.a3 = Path(cls.tmpdir.name) / "a3l.musa"
        widen_template.widen(common.TEMPLATE, cls.a3, "A3", "landscape")
        cls.maker = WholeSheetTest(
            "test_no_balloon_leader_crosses_the_other_view")
        cls.maker.a3 = cls.a3

    @classmethod
    def tearDownClass(cls):
        cls.tmpdir.cleanup()

    @classmethod
    def sheet(cls, n, center, radius, scale, balloons, **asm_kw):
        cls.maker.N = n
        det = [{"label": "B", "scale": scale, "of": "section",
                "center": [center, 12.0], "radius": radius,
                "balloons": balloons}]
        with tempfile.TemporaryDirectory() as tmp:
            m, proj = cls.maker.manifest(Path(tmp), pictorial=False,
                                         front_extent_dims=False,
                                         detail_views=det, **asm_kw)
            built = draw.build_assembly_sheet(m, proj)
        ctx, _r, lay, meta = built[0]
        found = lc.check_sheet(ctx.render(), ctx.draw_area,
                               ctx.num / ctx.den,
                               table_band=getattr(ctx, "_table_band", None),
                               furniture=getattr(ctx, "furniture", None))
        return lay, meta, found

    @staticmethod
    def kinds(found, kind):
        return [f["what"] for f in found if f["kind"] == kind]


class OneColumnIsOneFanTest(SheetFixture):
    """The detail's balloons and the section's in one column: ordered by
    height alone, each of the detail's leaders crossed each of the
    section's."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lay, cls.meta, cls.found = cls.sheet(
            8, 400.0, 60.0, "1:1", ["05", "06"])

    def test_the_fixture_still_puts_two_views_in_one_column(self):
        plan = self.meta["balloons"]["ballooned"]
        self.assertTrue(any(v == "detail:B" for v in plan.values()), plan)
        self.assertTrue(any(v != "detail:B" for v in plan.values()), plan)

    def test_no_two_leaders_cross(self):
        self.assertEqual(self.kinds(self.found, "leader-crossing"), [])

    def test_no_leader_runs_through_the_sheet_s_own_labels(self):
        self.assertEqual(self.kinds(self.found, "leader-across-text"), [])

    def test_every_balloon_is_still_drawn(self):
        self.assertEqual([u for u in self.lay["unresolved"]
                          if u.startswith("balloon")], [])


class SettlingTheSingleColumnTest(SheetFixture):
    """The detail at the FAR end of the view, its two balloons in the one
    right-hand column with the section's six.

    Ordered by landing height alone — which is what a single column used
    to do, since `_uncross` and `_order_against_ink` ran only for a split
    fan — three pairs of leaders cross here and two arrows land in
    another leader's arrowhead. Settled, none do. (One leader still runs
    across a label on this fixture and the check says so: the fan can
    pass a row over only while the column has the room, and this is what
    the sheet reporting it looks like.)"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lay, cls.meta, cls.found = cls.sheet(
            8, 700.0, 40.0, "1:1", ["07", "08"])

    def test_the_fixture_still_puts_two_views_in_one_column(self):
        plan = self.meta["balloons"]["ballooned"]
        self.assertTrue(any(v == "detail:B" for v in plan.values()), plan)
        self.assertTrue(any(v != "detail:B" for v in plan.values()), plan)

    def test_no_two_leaders_cross(self):
        self.assertEqual(self.kinds(self.found, "leader-crossing"), [])

    def test_no_arrow_lands_in_another_leader_s_arrowhead(self):
        self.assertEqual(self.kinds(self.found, "leader-through-arrowhead"),
                         [])

    def test_every_balloon_is_still_drawn(self):
        self.assertEqual([u for u in self.lay["unresolved"]
                          if u.startswith("balloon")], [])


class TheRowsItSteppedOntoTest(SheetFixture):
    """A balloon that steps down the column for a view in its way left
    the rows fan_rows had passed over behind.

    This fixture's own fan CROSSED ITSELF from v0.23.0 to v0.28.0, and
    the sheet said so. Clearing the cutting plane's letter out of the
    detail's boundary circle (issue #62) moved this island 40 sheet
    units to the left, the fan split into two columns on the new
    geometry, and two of the left column's six leaders were out of the
    order their arrows are seen in — which `_uncross` settles for a
    split fan, and could not settle here, because a fan is ordered
    within its OWN column and the rows that column could offer
    disagreed with that order. That is issue #67, and it is answered by
    sending the balloons it could not get right to the other column
    (`fan_trouble` / `fan_side_moves`): the fan now comes out with
    nothing crossing and nothing unplaced.

    The rows themselves are still pinned by the two tests below, and the
    single column's ordering by SettlingTheSingleColumnTest."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lay, cls.meta, cls.found = cls.sheet(
            10, 700.0, 40.0, "1:1", ["09", "10"])

    def test_no_two_leaders_cross(self):
        self.assertEqual(self.kinds(self.found, "leader-crossing"), [])

    def test_and_every_balloon_is_on_the_sheet(self):
        self.assertEqual([u for u in self.lay.get("unresolved", [])
                          if "balloon" in u], [])
        self.assertEqual([f for f in self.lay.get("faults", [])
                          if "balloon" in f], [])

    def test_nothing_is_left_across_a_sight_arrow(self):
        self.assertEqual(self.kinds(self.found, "leader-across-dimension"),
                         [])

    def test_and_nothing_through_a_label(self):
        self.assertEqual(self.kinds(self.found, "leader-across-text"), [])


class ThePinnedSideIsKeptTest(SheetFixture):
    """The same fixture with `balloon_sides` pinning the one balloon the
    side search wants to move (issue #67).

    A pin is a decision, like `balloon_in`, and `fan_side_moves` never
    offers a pinned balloon the other column — so the pin is kept, and
    nothing is reported against it. `stray_pin_faults` is what would say
    otherwise: it reads the sides the fan FINISHED with, so a search
    that overrode a pin would be named here."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lay, cls.meta, cls.found = cls.sheet(
            10, 700.0, 40.0, "1:1", ["09", "10"],
            balloon_sides={"left": ["05"]})

    def test_the_pin_is_not_reported_as_one_the_drawing_ignored(self):
        self.assertEqual([f for f in self.lay.get("faults", [])
                          if "balloon_sides" in f or "pin" in f], [])


class TheRowItSteppedOntoIsRefusedFirstTest(SheetFixture):
    """Twelve balloons, the detail near the right-hand end: the column is
    long and several balloons step DOWN it for a view in the way, which
    leaves the rows fan_rows passed over behind them.

    With the ladder walked once refusing those rows first, the sheet is
    clean. Without that pass one leader ends up through one of the
    sheet's own labels — on bigger fans of the same shape it is three
    crossings and an arrowhead as well."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.lay, cls.meta, cls.found = cls.sheet(
            12, 550.0, 50.0, "1:1", ["09", "10"])

    def test_nothing_runs_through_the_sheet_s_own_labels(self):
        self.assertEqual(self.kinds(self.found, "leader-across-text"), [])

    def test_no_two_leaders_cross(self):
        self.assertEqual(self.kinds(self.found, "leader-crossing"), [])

    def test_the_sheet_comes_out_clean(self):
        self.assertEqual(self.lay["unresolved"], [])
        self.assertEqual(self.lay["faults"], [])


class TheCaptionIsNotARoadTest(SheetFixture):
    """"DETAIL B (2:1)" is the pipeline's own text; a fan that runs its
    leaders through it says the detail names them."""

    def test_an_enlargement_s_caption_is_kept_clear(self):
        for n, cx, r, bl in ((8, 700.0, 40.0, ["08", "08"]),
                             (8, 100.0, 40.0, ["02", "03"])):
            with self.subTest(n=n, center=cx):
                _lay, _meta, found = self.sheet(n, cx, r, "2:1", bl)
                self.assertEqual(self.kinds(found, "leader-across-text"),
                                 [])

    def test_but_a_balloon_is_worth_more_than_a_clear_label(self):
        """Where no arrangement can keep off a label without losing a
        balloon, the balloon wins — the fan's own order of worth, from
        issue #44 — and the check reports what that costs. (Ten used to
        be enough to force it; with the labels where MusaCAD draws them
        ten draw clean, and it takes eleven — issue #87.)"""
        lay, _meta, found = self.sheet(11, 400.0, 40.0, "2:1",
                                       ["06", "07"])
        self.assertEqual([u for u in lay["unresolved"]
                          if u.startswith("balloon")], [])
        self.assertEqual(len(self.kinds(found, "leader-across-text")), 1)
        # ... and the engine names the balloon and what to do about it,
        # which is what the reader of `placement:` has to go on
        # (issue #76)
        named = [f for f in lay["faults"] if f.startswith("balloon-")
                 and "the label " in f]
        self.assertEqual(len(named), 1, lay["faults"])
        self.assertIn("balloon_in", named[0])


if __name__ == "__main__":
    unittest.main()


class TheArrowsAreHandedToTheFanTest(SheetFixture):
    """A cutting plane's letter and its own sight arrow read as ONE mark
    (issue #61), so the clearance is measured to the two together — and
    the fan can only do that if it is GIVEN the arrows' own points.

    draw.arrow_marks reads them off the layout and every question the
    fan asks about a label carries them (issue #76). A call that forgets
    them asks a different question from the one layout_check answers,
    and the sheet then fails a check the engine thought it had passed.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.seen: list = []
        orig = draw.knee_spoilt

        def spy(ctx, tip, knee, step_off=(), hide=(), labels=(), marks=(),
                clear=True):
            cls.seen.append((tuple(labels), tuple(marks)))
            return orig(ctx, tip, knee, step_off, hide, labels, marks,
                        clear)
        draw.knee_spoilt = spy
        try:
            cls.sheet(8, 400.0, 60.0, "1:1", ["03", "05"])
        finally:
            draw.knee_spoilt = orig

    def test_the_fan_does_ask_about_the_sheet_s_labels(self):
        self.assertTrue([q for q in self.seen if q[0]],
                        "the fixture asked nothing about a label")

    def test_and_the_arrows_come_with_every_one_of_those_questions(self):
        asked = [q for q in self.seen if q[0]]
        self.assertTrue(asked)
        self.assertEqual([q for q in asked if not q[1]], [],
                         "a label was asked about with no sight arrow "
                         "beside it")


class EveryLabelIsRecordedTest(SheetFixture):
    """Each of the pipeline's own labels is RECORDED for the fan to keep
    off: the view captions, the cutting plane's letters, a detail's own
    caption and its letter on the view it came from. A label nothing
    records is a label no fan can avoid — knee_spoilt is only asked
    about the ones in `Layout.labels`."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        seen = []
        orig = draw.Layout.__init__

        def spy(self, *a, **k):
            orig(self, *a, **k)
            seen.append(self)
        draw.Layout.__init__ = spy
        try:
            cls.sheet(8, 400.0, 60.0, "1:1", ["03", "05"])
        finally:
            draw.Layout.__init__ = orig
        cls.labels = [(r, str(name)) for lay in seen for r, name in lay.labels]
        cls.said = [name for _r, name in cls.labels]

    def test_the_section_s_own_caption(self):
        self.assertIn("SECTION A-A", self.said)

    def test_the_cutting_plane_s_letters(self):
        self.assertIn("A", self.said)

    def test_the_detail_s_caption(self):
        self.assertTrue([s for s in self.said if s.startswith("DETAIL B")],
                        self.said)

    def test_the_detail_s_letter_on_the_view_it_came_from(self):
        self.assertTrue([s for s in self.said
                         if s == "B" or s.startswith("B (")], self.said)

    def test_each_one_carries_the_ink_it_stands_on(self):
        self.assertTrue(self.labels)
        for r, name in self.labels:
            self.assertEqual(len(r), 4, name)
            self.assertGreater(r[2] - r[0], 0.0, name)
            self.assertGreater(r[3] - r[1], 0.0, name)
