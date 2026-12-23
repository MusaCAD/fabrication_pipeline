# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A frame that cannot hang on its width dimension (issue #103).

Run with:  python3 -m unittest discover -s tests -v

A symmetry frame on a width feature of size (#38) belongs to that
width's dimension. Where it could not hang directly on the dimension —
another annotation or a caption in the way — it was put a rung or two
further off and drawn with no leader, so it stood alone: on the sheet it
was found on it sat on the section's caption, and beside two widths it
reads as the other one's. Nothing reported it. It now stands in line
with its own dimension line with a leader to it (ISO 1101), and a frame
the engine hangs without a leader further off than it touches is a
finding on the finished sheet.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "samples"))

import common  # noqa: E402
import draw  # noqa: E402
import layout_check  # noqa: E402
import musa_writer as mw  # noqa: E402
import test_symmetry_width as sw  # noqa: E402

PW, PH, SLOT = sw.PLATE_W, sw.PLATE_H, 6.0


def slotted():
    """The plate with a narrow slot up from its LOWER edge."""
    loop = [(-PW / 2, -PH / 2), (PW / 2, -PH / 2), (PW / 2, PH / 2),
            (-PW / 2, PH / 2)]
    prims = [sw.seg(a, b) for a, b in zip(loop, loop[1:] + loop[:1])]
    prims += [sw.seg((-SLOT / 2, -PH / 2), (-SLOT / 2, 0.0)),
              sw.seg((SLOT / 2, -PH / 2), (SLOT / 2, 0.0)),
              sw.seg((-SLOT / 2, 0.0), (SLOT / 2, 0.0))]
    return {"visible": prims, "hidden": [],
            "bounds": [[-PW / 2, -PH / 2], [PW / 2, PH / 2]]}


SLOT_DIM = {"orient": "h", "side": "bottom", "id": "slot",
            "a": [-SLOT / 2, -PH / 2], "b": [SLOT / 2, -PH / 2]}
FRAME = {"symbol": "symmetry", "tol": "0.1", "target": f"slot_w{SLOT:g}"}


def build(view, locs, gdt, **kw):
    out = Path(tempfile.mkdtemp())
    apath = out / "a.json"
    common.write_json(apath, sw.analysis())
    m = sw.manifest(apath, location_dims=locs, gdt=gdt, **kw)
    proj = {"01:front": slotted() if view == "front" else sw.front_view()}
    if view == "section":
        proj["01:section"] = slotted()
    ctx, _r, lay = draw.build_part_sheet(m, m["parts"][0], proj)
    return ctx, lay


def over_the_caption():
    """The issue's sheet: the slot dimensioned at the foot of the section,
    the section's caption just under it."""
    return build("section", [dict(SLOT_DIM, view="section")],
                 {"datums": [], "frames": [dict(FRAME, view="section",
                                                refs=[])]},
                 section={"enabled": True, "projection": "below",
                          "offset_frac": 0.5, "label": "A"})


def under_another_width():
    """The slot and the plate dimensioned on one side, the plate's
    dimension just under the slot's."""
    return build("front", [dict(SLOT_DIM, view="front"),
                           {"view": "front", "orient": "h",
                            "side": "bottom", "id": "plate",
                            "a": [-PW / 2, -PH / 2], "b": [PW / 2, -PH / 2]}],
                 {"datums": [{"label": "A", "view": "front",
                              "target": f"plate_w{PW:g}"}],
                  "frames": [dict(FRAME, view="front", refs=["A"])]})


def records(ctx):
    return layout_check.parse(ctx.render())


def frame_and_leader(ctx):
    """The frame's outer rect and the leader that leaves it, if any."""
    recs = records(ctx)
    texts = [(r, layout_check.text_ink(r)) for r in recs
             if r.kind in layout_check.TEXT_KINDS]
    letters = {b for b, _l, _o in layout_check.datum_boxes(
        recs, [(r, i) for r, i in texts if i is not None])}
    frames = []
    for r in recs:
        if r.anno and r.kind == "POLYLINE" and int(r.nums[1]) == 4:
            xs = [r.nums[2 + 2 * i] for i in range(4)]
            ys = [r.nums[3 + 2 * i] for i in range(4)]
            box = (min(xs), min(ys), max(xs), max(ys))
            if box not in letters:
                frames.append(box)
    assert len(frames) == 1, frames
    rect = frames[0]
    eps = 0.05
    for r in recs:
        if r.anno and r.kind == "LINE":
            a, b = (r.nums[0], r.nums[1]), (r.nums[2], r.nums[3])
            for p, q in ((a, b), (b, a)):
                if layout_check._on_rect_edge(rect, p, eps) \
                        and layout_check._outside(rect, q, eps):
                    return rect, (p, q)
    return rect, None


def slot_line_y(ctx, lay_dim_id="slot"):
    """The dimension line of the slot's width, as the sheet draws it."""
    recs = records(ctx)
    dims, _exts = layout_check.dim_ink(recs)
    six = [d for d in dims if abs(abs(d[1][0] - d[0][0]) - SLOT) < 1e-6]
    assert len(six) == 1, six
    return six[0]


class FrameGapTest(unittest.TestCase):

    def test_edge_to_edge(self):
        self.assertAlmostEqual(draw.frame_gap((0, 0, 10, 5), (0, 8, 4, 10)),
                               3.0)
        self.assertEqual(draw.frame_gap((0, 0, 10, 5), (2, 3, 4, 10)), 0.0)


class OverTheCaptionTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.ctx, cls.lay = over_the_caption()

    def test_it_is_drawn(self):
        self.assertEqual(self.lay["unresolved"], [])

    def test_it_has_a_leader_to_its_dimension(self):
        rect, leader = frame_and_leader(self.ctx)
        self.assertIsNotNone(leader, "the frame stands alone")
        (a, b, _name) = slot_line_y(self.ctx)
        tip = leader[1]
        self.assertAlmostEqual(tip[1], a[1], places=6)
        self.assertTrue(any(abs(tip[0] - f[0]) < 1e-6 for f in (a, b)),
                        (tip, a, b))

    def test_it_stands_in_line_with_the_dimension_line(self):
        rect, _leader = frame_and_leader(self.ctx)
        (a, _b, _n) = slot_line_y(self.ctx)
        self.assertAlmostEqual((rect[1] + rect[3]) / 2.0, a[1], places=6)

    def test_with_an_arrow_on_the_extension_line(self):
        _rect, leader = frame_and_leader(self.ctx)
        tris = [r.nums[0] for r in records(self.ctx)
                if r.anno and r.kind == "HATCH" and len(r.nums[0]) == 3]
        self.assertTrue(any(any(abs(p[0] - leader[1][0]) < 1e-6
                                and abs(p[1] - leader[1][1]) < 1e-6
                                for p in t) for t in tris))

    def test_the_finished_sheet_reads_clean(self):
        found = [f for f in draw.layout_check_found(self.ctx,
                                                    self.ctx.render())
                 if f["kind"] in ("frame-unattached",
                                  "gdt-mark-off-feature")]
        self.assertEqual(found, [])


class UnderAnotherWidthTest(unittest.TestCase):

    def test_it_is_drawn_in_line_with_its_own(self):
        ctx, lay = under_another_width()
        self.assertEqual(lay["unresolved"], [])
        rect, leader = frame_and_leader(ctx)
        self.assertIsNotNone(leader)
        (a, _b, _n) = slot_line_y(ctx)
        self.assertAlmostEqual((rect[1] + rect[3]) / 2.0, a[1], places=6)


class StillHangsWhereItTouchesTest(unittest.TestCase):

    def test_the_old_sheet_is_the_sheet_it_was(self):
        _m, ctx, lay = sw.build()
        self.assertEqual(lay["unresolved"], [])
        _rect, leader = frame_and_leader(ctx)
        self.assertIsNone(leader)
        hung = getattr(ctx, "_hung_frames", ())
        self.assertEqual(len(hung), 1)
        self.assertLessEqual(draw.frame_gap(hung[0][0], hung[0][1]),
                             ctx.mm(draw.FRAME_TOUCH_MM))


class NoRoomInLineTest(unittest.TestCase):
    """With the line beside the dimension taken, the rung further off is
    kept and tied to the dimension by a leader that comes in along its
    line. #42's hinge, drawn with its caption placed late, has that rung
    8 mm under the dimension."""

    def test_the_far_rung_gets_a_leader(self):
        import test_cut_line_and_captions as cc
        cc.setUpModule()
        keep = draw.frame_in_line
        draw.frame_in_line = lambda *a, **k: (None, None)
        try:
            ctx, lay = cc.hinge(build=lambda m, p, proj: (
                lambda r: (r[0], r[1], r[2].report()))(
                    draw._compose_part_sheet(m, p, proj,
                                             late_caption=True)))
        finally:
            draw.frame_in_line = keep
            cc.tearDownModule()
        self.assertEqual(lay["unresolved"], [])
        rect, leader = frame_and_leader(ctx)
        self.assertIsNotNone(leader)
        dims, _e = layout_check.dim_ink(records(ctx))
        # the plate's 1.2, drawn in DETAIL B at 5:1 on a 2:1 sheet: 2.5 x
        a, b, _n = next(d for d in dims
                        if abs(abs(d[1][0] - d[0][0]) - 1.2 * 2.5) < 1e-6
                        and abs(d[1][1] - d[0][1]) < 1e-9)
        # it keeps the rung under its own dimension, not the column
        self.assertLess(rect[0], max(a[0], b[0]))
        self.assertGreater(rect[2], min(a[0], b[0]))
        lines = [((r.nums[0], r.nums[1]), (r.nums[2], r.nums[3]))
                 for r in records(ctx) if r.anno and r.kind == "LINE"]
        # its last leg runs along the dimension line onto a foot
        self.assertTrue(any(abs(p[1] - a[1]) < 1e-6 and abs(q[1] - a[1])
                            < 1e-6 and any(abs(q[0] - f[0]) < 1e-6
                                           for f in (a, b))
                            for p, q in lines))


class AnyFrameOffItsAnnotationTest(unittest.TestCase):
    """The same rule for a feature of size that is a RADIUS: a frame
    stepped past a caption under its callout keeps that place, and is
    tied to its feature by a leader."""

    def place(self, block):
        ctx = mw.SheetContext(1, 1)
        ctx.dimstyles = draw.sheet_dimstyles(ctx)
        layout = draw.Layout(ctx)
        job = {"visible": [{"t": "circle", "c": [0.0, 0.0], "r": 10.0}],
               "hidden": [], "bounds": [[-10.0, -10.0], [10.0, 10.0]]}
        anchor = (130.0, 150.0, 150.0, 153.0)       # the callout's words
        if block:
            # a caption just under the words, where the frame would hang
            layout.claim((125.0, 140.0, 160.0, 149.0), "label-CAP",
                         "caption")
        gdt = {"frames": [{"symbol": "position", "view": "front",
                           "target": "bore_r10", "tol": "%%c0.1"}]}
        recs = draw.place_fcfs(ctx, layout, gdt, {"front": job},
                               {"front": (100.0, 150.0)},
                               {("front", 10.0): anchor}, {})
        return ctx, layout, recs

    def leaders(self, recs):
        return [r for r in recs if r.startswith("LINE ")
                and len({round(float(v), 6) for v in r.split()[1:5:2]}) > 1
                and len({round(float(v), 6) for v in r.split()[2:5:2]}) > 1]

    def test_hung_where_it_touches_it_has_none(self):
        ctx, layout, recs = self.place(False)
        self.assertEqual(layout.unresolved, [])
        self.assertEqual(self.leaders(recs), [])
        self.assertEqual(len(getattr(ctx, "_hung_frames", ())), 1)

    def test_stepped_past_a_caption_it_has_one(self):
        ctx, layout, recs = self.place(True)
        self.assertEqual(layout.unresolved, [])
        self.assertEqual(len(self.leaders(recs)), 1)
        self.assertEqual(getattr(ctx, "_hung_frames", ()), ())


class Issue42SheetTest(unittest.TestCase):
    """#42's hinge: the frame it hung 8 mm under its dimension, on the
    detail's caption, is drawn in line with the dimension line now."""

    @classmethod
    def setUpClass(cls):
        import test_cut_line_and_captions as cc
        cc.setUpModule()
        cls.cc = cc

    @classmethod
    def tearDownClass(cls):
        cls.cc.tearDownModule()

    def test_in_line_with_its_dimension(self):
        ctx, lay = self.cc.hinge()
        self.assertEqual(lay["unresolved"], [])
        rect, leader = frame_and_leader(ctx)
        self.assertIsNotNone(leader)
        dims, _e = layout_check.dim_ink(records(ctx))
        y = (rect[1] + rect[3]) / 2.0
        self.assertTrue(any(abs(d[0][1] - y) < 1e-6 and abs(d[1][1] - y)
                            < 1e-6 for d in dims), y)

    def test_a_drawing_that_hangs_it_wins_the_tie(self):
        from unittest import mock
        asked = []
        real = draw._compose_part_sheet

        def hangs_when_late(*a, **kw):
            asked.append(bool(kw.get("late_caption")))
            res = real(*a, **kw)
            if kw.get("late_caption"):
                res[2].unhung = []
            return res
        with mock.patch.object(draw, "_compose_part_sheet", hangs_when_late):
            self.cc.hinge()
        first = asked.index(True)
        self.assertTrue(asked[first + 1:])
        self.assertTrue(all(asked[first + 1:]), asked)


class CheckTest(unittest.TestCase):

    def sheet(self, leader):
        f, fw, fh = mw.fcf((50.0, 50.0), "symmetry", "0.1", ["A"], 3.0,
                           props=mw.P_ANNO)
        recs = list(f)
        if leader:
            recs.append(mw.line((50.0, 50.0 + fh / 2), (30.0, 70.0),
                                mw.P_ANNO))
        return ("MUSACAD 14\n" + "\n".join(recs) + "\nEND\n",
                (50.0, 50.0, 50.0 + fw, 50.0 + fh))

    def found(self, text, frames):
        return [f for f in layout_check.check_sheet(
            text, (0.0, 0.0, 200.0, 200.0), 1.0, frames=frames)
            if f["kind"] == "frame-unattached"]

    def test_a_frame_off_its_dimension_with_no_leader(self):
        text, rect = self.sheet(False)
        anchor = (50.0, rect[3] + 8.0, 54.0, rect[3] + 11.0)
        got = self.found(text, [(rect, anchor, "slot_w6")])
        self.assertEqual(len(got), 1)
        self.assertIn("slot_w6", got[0]["what"])
        self.assertIn("8.0 mm", got[0]["what"])

    def test_one_with_a_leader_is_not(self):
        text, rect = self.sheet(True)
        anchor = (50.0, rect[3] + 8.0, 54.0, rect[3] + 11.0)
        self.assertEqual(self.found(text, [(rect, anchor, "slot_w6")]), [])

    def test_one_that_touches_is_not(self):
        text, rect = self.sheet(False)
        anchor = (50.0, rect[3] + 2.5, 54.0, rect[3] + 5.0)
        self.assertEqual(self.found(text, [(rect, anchor, "slot_w6")]), [])


class SampleTest(unittest.TestCase):

    def test_the_sample_is_clean_and_tied(self):
        import sample_slot_frame as ss
        info = ss.build(Path(tempfile.mkdtemp()))
        self.assertEqual(info["layout"]["unresolved"], [])
        self.assertEqual([f for f in info["found"]
                          if f["severity"] == "fail"], [])
        _rect, leader = frame_and_leader(info["ctx"])
        self.assertIsNotNone(leader)


if __name__ == "__main__":
    unittest.main()
