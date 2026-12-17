# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Issue #89: an assembly sheet uses the room round its views.

Every callout and every balloon shared one column right of the views, so
a callout to the left edge of a section crossed the whole section, a
detail's balloons came up through its caption, and the fan ran through
whatever else stood in the column — with half the sheet empty."""

from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for d in ("src", "tools", "samples", "tests"):
    sys.path.insert(0, str(ROOT / d))

import draw                        # noqa: E402
import layout_check as lc          # noqa: E402
import manifest                    # noqa: E402
import musa_writer as mw           # noqa: E402
import sample_assembly_room as room  # noqa: E402


def leaders(info):
    return {str(w): (t, k) for t, k, w in info["ctx"]._layout.leaders}


class TheIssuesSheetTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.info = room.build(Path(cls.tmp.name))
        cls.values, cls.live = room.check(cls.info)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_nothing_is_wrong_with_it(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])
        self.assertEqual(self.info["layout"]["faults"], [])
        self.assertEqual((self.values, self.live), ([], []))

    def test_the_words_at_a_left_edge_stand_on_the_left(self):
        tip, knee = leaders(self.info)["callout-LID FACE, KEEP CLE"]
        self.assertLess(knee[0], tip[0])

    def test_the_details_balloons_stand_beside_the_detail(self):
        (cx, _cy, r, _l), = self.info["ctx"]._detail_circles
        for n in ("balloon-4-", "balloon-7-"):
            (tip, knee), = [v for k, v in leaders(self.info).items()
                            if k.startswith(n)]
            self.assertLess(abs(tip[0] - cx), r)
            self.assertLess(abs(knee[0] - cx), r + 12.0)

    def test_it_is_the_same_sheet_every_time(self):
        with tempfile.TemporaryDirectory() as d:
            again = room.build(Path(d))
            self.assertEqual(again["ctx"].render(),
                             self.info["ctx"].render())


class WhichSideTest(unittest.TestCase):
    JOB = {"bounds": [[0.0, 0.0], [100.0, 40.0]]}

    def sides(self, x, y, **kw):
        co = {k: v for k, v in kw.items() if k == "side"}
        return draw.callout_sides(co, dict(self.JOB, **kw.get("job", {})),
                                  (x, y, 0.0), (0.0, 0.0),
                                  kw.get("near", False))

    def test_the_right_as_it_always_was(self):
        self.assertEqual(self.sides(1, 20), ("right",))

    def test_the_manifests_own_side_is_the_only_one(self):
        for near in (False, "edge", True):
            self.assertEqual(self.sides(99, 20, side="left", near=near),
                             ("left",))

    def test_the_nearest_first(self):
        self.assertEqual(self.sides(10, 35, near=True),
                         ("left", "right", "top", "bottom"))
        self.assertEqual(self.sides(90, 5, near=True),
                         ("right", "left", "bottom", "top"))

    def test_edge_moves_only_a_target_at_the_edge(self):
        self.assertEqual(self.sides(5, 20, near="edge")[0], "left")
        self.assertEqual(self.sides(40, 20, near="edge"), ("right",))

    def test_a_detail_has_every_side(self):
        self.assertEqual(self.sides(60, 35, near="edge",
                                    job={"detail": True}),
                         ("right", "top", "left", "bottom"))


class EverySideIsDrawnTest(unittest.TestCase):
    """The words beside a view on the side asked for, their leader ending
    at them, and their ink claimed where it prints."""

    def place(self, **kw):
        ctx = draw.sheet_context({"parts": []}, {
            "drg_no": "T", "paper": None, "scale": "1:1"}, 1, 1)
        lay = draw.Layout(ctx)
        job = {"bounds": [[0.0, 0.0], [40.0, 40.0]], "visible": [],
               "hidden": []}
        off = (80.0, 150.0)
        recs, *_ = draw.place_callouts(
            ctx, lay, [dict({"view": "front", "at": [20.0, 20.0]}, **kw)],
            {"front": job}, {"front": off})
        self.assertEqual((lay.unresolved, lay.faults), ([], []))
        inks = [lc.text_ink(r) for r in lc.parse("\n".join(recs))
                if r.kind in ("MTEXT", "LEADER") and r.content.strip()]
        claim, = [c for c in lay.claims if c[5] == "anno"]
        for ink in inks:
            self.assertGreaterEqual(ink[0], claim[0] - 0.4)
            self.assertLessEqual(ink[2], claim[2] + 0.4)
        return lay.leaders[0], inks

    def test_each_side(self):
        view = (80.0, 150.0, 120.0, 190.0)
        for side, clear in (("left", lambda i: i[2] < view[0]),
                            ("right", lambda i: i[0] > view[2]),
                            ("top", lambda i: i[1] > view[3]),
                            ("bottom", lambda i: i[3] < view[1])):
            for words in ({"text": "KEEP CLEAN"},
                          {"lines": [{"text": "%%c6 THRU"},
                                     {"text": "%%c10", "sym": "cbore"}]}):
                with self.subTest(side=side, words=words):
                    (tip, knee, _w), inks = self.place(side=side, **words)
                    self.assertTrue(inks)
                    for ink in inks:
                        self.assertTrue(clear(ink), ink)
                    # the words are AT the knee, not across the sheet
                    gap = min(max(i[0] - knee[0], knee[0] - i[2], 0.0)
                              for i in inks)
                    self.assertLess(gap, 2.0)


class ADetailsCalloutTest(unittest.TestCase):
    SPEC = {"center": [9.0, 8.0], "radius": 9.0}

    def at(self, at, spec=None, k=2.0):
        co, = draw.detail_callouts([{"view": "detail:B", "at": at}],
                                   spec or self.SPEC, k, "detail:B")
        return co["at"]

    def test_the_parents_millimetres_are_moved_onto_the_enlargement(self):
        x, y = self.at([9.8, 10.0])
        self.assertAlmostEqual(x, 1.6)
        self.assertAlmostEqual(y, 4.0)

    def test_one_written_in_the_details_own_frame_stays(self):
        """How such a callout had to be written before this: measured from
        the detail's centre, enlarged. None of these lies in the region
        read as the parent's millimetres."""
        for at, cen, r in (([1.705, 0.0], [37.0, 86.5], 3.0),
                           ([-4.0, 6.7], [848.6, 20.0], 8.0),
                           ([0.0, -1.8], [558.0, 31.9], 12.0),
                           ([4.33, -1.25], [29.6, 18.5], 3.0)):
            self.assertEqual(self.at(at, {"center": cen, "radius": r}, 5.0),
                             at)

    def test_another_views_callout_is_not_touched(self):
        co = {"view": "section", "at": [9.8, 10.0]}
        self.assertEqual(draw.detail_callouts([co], self.SPEC, 2.0,
                                              "detail:B"), [co])


class ABalloonOnItsOwnCutTest(unittest.TestCase):
    """A part the view cuts is named on its cut, not on a corner of it
    seen beyond the plane."""

    def job(self):
        def box(x0, y0, x1, y1):
            return {"t": "poly", "pts": [[x0, y0], [x1, y0], [x1, y1],
                                         [x0, y1], [x0, y0]]}
        cut, step = box(0, 0, 60, 10), box(50, 30, 56, 36)
        return {"bounds": [[0, 0], [60, 40]], "visible": [cut, step],
                "hidden": [],
                "hatch_groups": [{"outer": [[0, 0], [60, 0], [60, 10],
                                            [0, 10]], "holes": [],
                                  "instance": "CELL"}],
                "instances": [{"name": "CELL", "edges": [cut, step],
                               "center": [30, 5], "bbox": [0, 0, 60, 36]}]}

    def ctx(self):
        return draw.sheet_context({"parts": []}, {
            "drg_no": "T", "paper": None, "scale": "1:1"}, 1, 1)

    def test_the_arrow_goes_to_the_cut_area(self):
        pt, kind = draw.balloons_land(self.ctx(), self.job(), (0.0, 0.0), 0,
                                      (90.0, 34.0))
        self.assertEqual(kind, "area")
        self.assertLessEqual(pt[1], 10.0)

    def test_the_cuts_own_edge_is_still_an_edge(self):
        pt, kind = draw.balloons_land(self.ctx(), self.job(), (0.0, 0.0), 0,
                                      (90.0, 5.0))
        self.assertEqual(kind, "edge")
        self.assertAlmostEqual(pt[0], 60.0)

    def test_it_keeps_off_an_arrow_already_there(self):
        job = dict(self.job(), _busy=[(60.0, 5.0)])
        pt, _kind = draw.balloons_land(self.ctx(), job, (0.0, 0.0), 0,
                                       (90.0, 5.0))
        self.assertGreaterEqual(((pt[0] - 60) ** 2 + (pt[1] - 5) ** 2) ** .5,
                                draw.BALLOON_OFF_ARROW_MM - 1e-6)


class TheNearestOfSeveralTest(unittest.TestCase):
    def test_a_part_used_twice_is_ballooned_on_its_columns_side(self):
        ctx = draw.sheet_context({"parts": []}, {
            "drg_no": "T", "paper": None, "scale": "1:1"}, 1, 1)
        job = room.plan(cut=True)
        ids = {i["name"]: i["name"].rstrip("1234") for i in job["instances"]}
        first = next(k for k, i in enumerate(job["instances"])
                     if i["name"] == "PIN1")          # at +x
        for kx, want in ((-80.0, "PIN3"), (80.0, "PIN1")):
            k = draw.nearest_twin(ctx, job, (0.0, 0.0), first, (kx, 0.0),
                                  ids)
            self.assertEqual(job["instances"][k]["name"], want)
        # a part with no twin, and a view with no part ids, keep theirs
        self.assertEqual(draw.nearest_twin(ctx, job, (0.0, 0.0), 0,
                                           (-80.0, 0.0), ids), 0)
        self.assertEqual(draw.nearest_twin(ctx, job, (0.0, 0.0), first,
                                           (-80.0, 0.0), None), first)


class TheCheckReadsTheArrowTest(unittest.TestCase):
    AREA = (0.0, 0.0, 200.0, 200.0)

    def found(self, recs, targets):
        text = "\n".join(["MUSACAD 14", "UNITS mm", "CURRENT 0",
                          "LTSCALE 1", "LAYER 255 255 255 0 25 1 0 0 0",
                          mw.dimstyle(3.0, 2.5)] + recs + ["END"]) + "\n"
        return [f for f in lc.check_sheet(text, self.AREA, 1.0,
                                          targets=targets)
                if f["kind"] == "arrow-off-target"]

    def test_a_callout_that_lands_elsewhere(self):
        rec = mw.leader((54.0, 53.0), (90.0, 80.0), "GOLD", 3.2,
                        props=mw.P_ANNO)
        self.assertEqual(len(self.found([rec],
                                        [("GOLD", (49.8, 50.0), None)])), 1)
        self.assertEqual(self.found([rec], [("GOLD", (54.0, 53.0), None)]),
                         [])

    def test_a_balloon_outside_its_parts_area(self):
        def recs(tip):
            return [mw.leader(tip, (100.0, 60.0), "", 3.5, props=mw.P_ANNO),
                    mw.circle((105.0, 60.0), 5.0, mw.P_ANNO),
                    mw.cell_text((105.0, 60.0), "5", 3.5, props=mw.P_ANNO)]
        area = [[(10.0, 10.0), (60.0, 10.0), (60.0, 20.0), (10.0, 20.0)]]
        self.assertEqual(len(self.found(recs((55.0, 40.0)),
                                        [("balloon 5", None, area)])), 1)
        self.assertEqual(self.found(recs((55.0, 15.0)),
                                    [("balloon 5", None, area)]), [])

    def test_any_instance_of_the_part_will_do(self):
        job = room.section()
        job["hatch_groups"] = [
            {"outer": [[0, 0], [1, 0], [1, 1]], "holes": [], "instance": n}
            for n in ("PIN1", "PIN3", "LID")]
        k = next(i for i, x in enumerate(job["instances"])
                 if x["name"] == "PIN1")
        ids = {i["name"]: i["name"].rstrip("1234") for i in job["instances"]}
        (name, _pt, loops), = draw.balloon_targets(
            {"04": ("section", k)}, {"section": job},
            {"section": (0.0, 0.0)}, (), ids)
        self.assertEqual((name, len(loops)), ("balloon 4", 2))

    def test_a_clipped_cut_area_is_not_a_sight_arrow(self):
        sliver = [[(50.0, 50.0), (58.0, 50.0), (50.0, 46.0)]]
        arrow = [[(50.0, 50.0), (51.4, 46.0), (48.6, 46.0)]]
        for tri, n in ((sliver, 0), (arrow, 1)):
            recs = lc.parse(mw.hatch(tri, "SOLID"))
            self.assertEqual(len(lc.cut_arrows(recs)), n)


class ARoundViewsHeightTest(unittest.TestCase):
    def test_a_ring_of_chords_is_round_and_a_square_is_not(self):
        self.assertTrue(draw.round_view(room.plan()))
        sq = {"bounds": [[0, 0], [40, 40]], "visible": [
            {"t": "poly", "pts": [[0, 0], [40, 0], [40, 40], [0, 40],
                                  [0, 0]]}]}
        self.assertFalse(draw.round_view(sq))


class OnlyWhatCanChangeItTest(unittest.TestCase):
    """The arrangements are cut to what this sheet has, by what it states
    and never by a clock."""

    def test_a_sheet_with_nothing_to_move_has_none(self):
        self.assertEqual(draw.assembly_plans({}, False, False), [])

    def test_no_plan_is_drawn_twice(self):
        for asm in ({}, {"section": {"enabled": True}}, room.ASSEMBLY):
            for one in (False, True):
                plans = draw.assembly_plans(asm, one, False)
                self.assertEqual(
                    len(plans), len([p for i, p in enumerate(plans)
                                     if p not in plans[:i]]))

    def test_a_clean_sheet_only_moves_the_words(self):
        plans = draw.assembly_plans(room.ASSEMBLY, True, True)
        self.assertTrue(plans)
        self.assertTrue(all(p.get("near") and "cut" not in p
                            for p in plans))


class TheLockTest(unittest.TestCase):
    def test_an_unknown_side_is_refused(self):
        self.assertEqual(manifest.callout_side_problems({"side": "top"},
                                                        "c"), [])
        self.assertEqual(manifest.callout_side_problems({}, "c"), [])
        said, = manifest.callout_side_problems({"side": "above"}, "c 1")
        self.assertIn("'above'", said)
        asm = copy.deepcopy(room.ASSEMBLY)
        asm["callouts"][0]["side"] = "above"
        with tempfile.TemporaryDirectory() as d:
            m = room.manifest(Path(d) / "a.json", Path(d) / "t.musa")
            m["assembly_sheet"] = asm
            said = " ".join(manifest.assembly_sheet_problems(m))
        self.assertIn("above", said)


if __name__ == "__main__":
    unittest.main()
