# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""The engine's half of the reading gap (issue #77).

Run with:  python3 -m unittest discover -s tests -v

Issue #59 taught the layout check that two labels sharing a LINE closer
than READ_GAP_FRAC of their own height read as one — `%%c50` and the
`THRU` of the bore beside it print as `%%c50 THRU`, a bore the part does
not have — and taught `place_callouts` to refuse such a rung. The
DIAMETER LEADER `dim_circles` falls back to was never taught it: its
strict pass asked `anno_clearance`, which is a DISTANCE and says nothing
about direction, so a label 1.87 mm to the right of another on the same
line stood a comfortable 1.87 mm from every claim and was accepted.

The fixture is that failure, to the hundredth of a millimetre: a disc
whose outside diameter falls into the callout column beside a two-line
bore callout.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402
import layout_check as lc  # noqa: E402
import musa_writer as mw  # noqa: E402

R = 25.0                                  # the disc: %%c50
GAP_MM = 1.87                             # the gap the sheet came out with


def disc(off):
    return {"visible": [{"t": "circle", "c": [0.0, 0.0], "r": R}],
            "hidden": [], "bounds": [[-R, -R], [R, R]]}


def setup(gap_mm=GAP_MM, neighbour="THRU"):
    """A layout with the disc's view placed in the drawing area and one
    label already standing where the diameter leader's FIRST rung would
    put its own — `gap_mm` to the right of it, on the same line."""
    ctx = mw.SheetContext(1, 1)
    layout = draw.Layout(ctx)
    da = ctx.draw_area
    off = ((da[0] + da[2]) / 2.0 - 40.0, (da[1] + da[3]) / 2.0)
    h = ctx.mm(3.0)
    kx = off[0] + R + ctx.mm(8.0)         # the ladder's first knee
    ky = off[1] + ctx.mm(8.0)
    ink = mw.leader_text_ink((kx, ky), "%%c50", h, ctx.mm(2.5))
    other = (ink[2] + ctx.mm(gap_mm), ink[1],
             ink[2] + ctx.mm(gap_mm) + mw.text_w(neighbour, h), ink[3])
    layout.claim(other, neighbour)
    return ctx, layout, off, h, ink, other


def placed(layout):
    return [c for c in layout.claims if c[4].startswith("dim-%%c")
            and c[5] == "anno"]


def share(a, b):
    return max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def side_gap(a, b):
    return max(b[0] - a[2], a[0] - b[2])


class TheRuleItself(unittest.TestCase):
    """Layout.reads_as_one: which label this one would be read as part
    of, or None."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)
        self.layout = draw.Layout(self.ctx)
        self.h = self.ctx.mm(3.2)
        self.r = (100.0, 100.0, 110.0, 103.2)

    def claim(self, dx, kind="anno", name="THRU"):
        self.layout.claim((self.r[2] + dx, self.r[1],
                           self.r[2] + dx + 8.0, self.r[3]), name, kind)

    def test_a_label_inside_the_gap_is_named(self):
        self.claim(self.ctx.mm(1.87))
        self.assertEqual(self.layout.reads_as_one(self.r, self.h), "THRU")

    def test_one_outside_it_is_not(self):
        self.claim(lc.READ_GAP_FRAC * self.h + 0.01)
        self.assertIsNone(self.layout.reads_as_one(self.r, self.h))

    def test_the_threshold_is_the_check_s_own(self):
        self.claim(lc.READ_GAP_FRAC * self.h - 0.01)
        self.assertEqual(self.layout.reads_as_one(self.r, self.h), "THRU")

    def test_a_label_on_another_line_is_not(self):
        self.layout.claim((self.r[0], self.r[1] - 10.0,
                           self.r[2], self.r[3] - 10.0), "THRU")
        self.assertIsNone(self.layout.reads_as_one(self.r, self.h))

    def test_ink_that_is_not_a_label_is_not_asked_about(self):
        for kind in draw.Layout.READ_IGNORE:
            with self.subTest(kind=kind):
                lay = draw.Layout(self.ctx)
                lay.claim((self.r[2] + self.ctx.mm(1.0), self.r[1],
                           self.r[2] + 8.0, self.r[3]), "x", kind)
                self.assertIsNone(lay.reads_as_one(self.r, self.h))

    def test_a_picture_is_not_a_word(self):
        """The pipeline's own pictorial box is a PICTURE: a label beside
        it is not read on INTO it, because there are nothing but lines
        there. A label UNDER it is hidden, which the layout check
        reports as annotation-hidden, and that is a different fault."""
        self.claim(self.ctx.mm(1.87), kind="pictorial",
                   name="pictorial-box")
        self.assertIsNone(self.layout.reads_as_one(self.r, self.h))
        self.assertIn("pictorial", draw.Layout.READ_IGNORE)

    def test_a_caller_may_name_a_kind_it_stands_on(self):
        self.claim(self.ctx.mm(1.87), kind="caption", name="SECTION A-A")
        self.assertEqual(self.layout.reads_as_one(self.r, self.h),
                         "SECTION A-A")
        self.assertIsNone(self.layout.reads_as_one(self.r, self.h,
                                                   ignore=("caption",)))

    def test_small_text_is_covered_by_the_plain_clearance(self):
        """Below the height where the reading gap outgrows the 0.8 mm
        every claim keeps, there is nothing left to ask."""
        tiny = self.ctx.mm(0.5)
        self.claim(self.ctx.mm(1.87))
        self.assertIsNone(self.layout.reads_as_one(self.r, tiny))


class TheDiameterLeaderAsksIt(unittest.TestCase):
    """The failure: the outside diameter falls into the callout column
    beside the bore's two-line callout and prints as one with it."""

    def test_the_fixture_puts_the_first_rung_on_that_line(self):
        ctx, layout, _off, h, ink, other = setup()
        self.assertGreater(share(ink, other), 0.25 * h)
        self.assertAlmostEqual(side_gap(ink, other) / ctx.mm(1.0),
                               GAP_MM, places=2)

    def test_and_the_check_would_report_that_pair(self):
        ctx, _lay, _off, h, ink, other = setup()
        self.assertLess(side_gap(ink, other), lc.READ_GAP_FRAC * h)

    def test_so_the_label_does_not_go_there(self):
        ctx, layout, off, _h, ink, other = setup()
        draw.dim_circles(ctx, layout, disc(off), off, geom=[])
        got = placed(layout)
        self.assertEqual(len(got), 1, [c[4] for c in layout.claims])
        self.assertEqual(share(got[0][:4], other), 0.0,
                         "the diameter still prints on the bore's line")

    def test_and_it_is_still_drawn(self):
        ctx, layout, off, _h, _ink, _other = setup()
        recs, rects = draw.dim_circles(ctx, layout, disc(off), off, geom=[])
        self.assertTrue(recs)
        self.assertTrue(rects)
        self.assertEqual([u for u in layout.unresolved if "%%c50" in u], [])

    def test_a_neighbour_far_enough_off_leaves_the_rung_alone(self):
        """A sheet that already read is the sheet it always was."""
        ctx, layout, off, h, ink, _other = setup(
            gap_mm=lc.READ_GAP_FRAC * 3.0 + 0.5)
        draw.dim_circles(ctx, layout, disc(off), off, geom=[])
        got = placed(layout)
        self.assertEqual([round(v, 6) for v in got[0][:4]],
                         [round(v, 6) for v in ink])


class WhenNoRungIsClean(unittest.TestCase):
    """A label the vendor cannot read is worse than one that is hard to
    read, so the least bad rung is drawn and the sheet says what it
    costs — with the levers."""

    def fill(self):
        """A label in every gap the three knee columns leave, on every
        row of the ladder: near enough to read as one with the rungs
        each side, far enough that neither OVERLAPS it."""
        ctx = mw.SheetContext(1, 1)
        layout = draw.Layout(ctx)
        da = ctx.draw_area
        off = ((da[0] + da[2]) / 2.0 - 40.0, (da[1] + da[3]) / 2.0)
        h = ctx.mm(3.0)
        for dy in (8.0, -8.0, 14.0, -14.0, 20.0, -20.0, 26.0, -26.0, 0.0):
            ky = off[1] + ctx.mm(dy)
            inks = [mw.leader_text_ink((off[0] + R + ctx.mm(kdx), ky),
                                       "%%c50", h, ctx.mm(2.5))
                    for kdx in (8.0, 16.0, 24.0)]
            for a, b in zip(inks, inks[1:]):
                mid = (a[2] + b[0]) / 2.0
                layout.claim((mid - ctx.mm(0.45), a[1],
                              mid + ctx.mm(0.45), a[3]), "THRU")
            last = inks[-1]
            layout.claim((last[2] + ctx.mm(GAP_MM), last[1],
                          last[2] + ctx.mm(GAP_MM) + mw.text_w("THRU", h),
                          last[3]), "THRU")
        return ctx, layout, off

    def test_the_sheet_names_it(self):
        ctx, layout, off = self.fill()
        draw.dim_circles(ctx, layout, disc(off), off, geom=[])
        said = [f for f in layout.faults if "reads-as-one" in f]
        self.assertEqual(len(said), 1, layout.faults)
        self.assertIn("%%c50", said[0])
        self.assertIn("THRU", said[0])

    def test_and_names_the_levers(self):
        ctx, layout, off = self.fill()
        draw.dim_circles(ctx, layout, disc(off), off, geom=[])
        said = next(f for f in layout.faults if "reads-as-one" in f)
        for lever in ("callouts", "suppress_radii", "paper"):
            self.assertIn(lever, said)

    def test_but_the_dimension_is_still_on_the_sheet(self):
        ctx, layout, off = self.fill()
        recs, _rects = draw.dim_circles(ctx, layout, disc(off), off,
                                        geom=[])
        self.assertTrue(recs)
        self.assertEqual(len(placed(layout)), 1)

    def test_a_clean_column_says_nothing(self):
        ctx, layout, off, _h, _ink, _other = setup(gap_mm=20.0)
        draw.dim_circles(ctx, layout, disc(off), off, geom=[])
        self.assertEqual([f for f in layout.faults if "reads-as-one" in f],
                         [])


class TheCalloutLadderAsksItToo(unittest.TestCase):
    """place_callouts has refused a rung that reads as one since issue
    #59; it asks through Layout.reads_as_one now, so the two ladders
    cannot drift apart. This is that behaviour, pinned."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)
        self.ctx.dimstyles = draw.sheet_dimstyles(self.ctx)
        self.job = {"visible": [{"t": "seg", "a": list(a), "b": list(b)}
                                for a, b in ((( 40.0, 150.0), (90.0, 150.0)),
                                             (( 90.0, 150.0), (90.0, 210.0)),
                                             (( 90.0, 210.0), (40.0, 210.0)),
                                             (( 40.0, 210.0), (40.0, 150.0)))],
                    "hidden": [], "bounds": [[40.0, 150.0], [90.0, 210.0]]}
        self.co = [{"view": "front", "at": [90.0, 180.0],
                    "text": "%%c20 H7"}]

    def place(self, layout):
        draw.place_callouts(self.ctx, layout, self.co, {"front": self.job},
                            {"front": (0.0, 0.0)})
        return [c for c in layout.claims
                if c[4] == "callout-%%c20 H7"]

    def test_the_rung_it_takes_with_nothing_there(self):
        self.assertEqual(len(self.place(draw.Layout(self.ctx))), 1)

    def test_and_the_one_it_takes_with_a_label_on_that_line(self):
        free = self.place(draw.Layout(self.ctx))[0][:4]
        layout = draw.Layout(self.ctx)
        h = self.ctx.mm(3.2)
        other = (free[2] + self.ctx.mm(GAP_MM), free[1],
                 free[2] + self.ctx.mm(GAP_MM) + mw.text_w("THRU", h),
                 free[3])
        layout.claim(other, "THRU")
        got = self.place(layout)
        self.assertEqual(len(got), 1, [c[4] for c in layout.claims])
        self.assertEqual(share(got[0][:4], other), 0.0,
                         "the callout still prints on that label's line")


class TheCalloutsLastResort(unittest.TestCase):
    """Every rung this column offers has a label on its line. A callout
    the vendor never sees is worse than one that is hard to read, so it
    is drawn where it reads least badly and the sheet says so."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)
        self.ctx.dimstyles = draw.sheet_dimstyles(self.ctx)
        self.job = {"visible": [{"t": "seg", "a": list(a), "b": list(b)}
                                for a, b in (((40.0, 150.0), (90.0, 150.0)),
                                             ((90.0, 150.0), (90.0, 210.0)),
                                             ((90.0, 210.0), (40.0, 210.0)),
                                             ((40.0, 210.0),
                                              (40.0, 150.0)))],
                    "hidden": [], "bounds": [[40.0, 150.0], [90.0, 210.0]]}
        self.co = [{"view": "front", "at": [90.0, 180.0], "text": "X"}]

    def place(self, layout):
        draw.place_callouts(self.ctx, layout, self.co, {"front": self.job},
                            {"front": (0.0, 0.0)})
        return [c for c in layout.claims if c[4] == "callout-X"]

    def crowded(self):
        """A label down every knee column, each one the reading gap away
        from it — near enough to read as one, far enough to leave the
        clearance a claim keeps."""
        ink = self.place(draw.Layout(self.ctx))[0][:4]
        layout = draw.Layout(self.ctx)
        da = self.ctx.draw_area
        for k in range(4):
            x = ink[2] + self.ctx.mm(GAP_MM) + self.ctx.mm(8.0) * k
            layout.claim((x, da[1], x + self.ctx.mm(0.9), da[3]), "THRU")
        return layout

    def test_the_callout_is_still_drawn(self):
        layout = self.crowded()
        self.assertEqual(len(self.place(layout)), 1)
        self.assertEqual([u for u in layout.unresolved if "callout-X" in u],
                         [])

    def test_and_the_sheet_names_it(self):
        layout = self.crowded()
        self.place(layout)
        said = [f for f in layout.faults if "read as one callout" in f]
        self.assertEqual(len(said), 1, layout.faults)
        self.assertIn("THRU", said[0])
        self.assertIn("callout-X", said[0])

    def test_a_column_with_room_says_nothing(self):
        layout = draw.Layout(self.ctx)
        self.place(layout)
        self.assertEqual([f for f in layout.faults
                          if "read as one callout" in f], [])


class TheLastResortTriesTheGapFirst(unittest.TestCase):
    """The least-bad rung is chosen twice over: the rungs that KEEP the
    reading gap first, and only then the ones that do not.

    Here every rung's leader crosses ink that is not its own, so no rung
    is clean and the last resort runs — and the level knee, the rung that
    reads least badly, is the one with a label on its line. The rung one
    row up crosses the same ink and keeps the gap, so that is the one the
    sheet takes: the gap is worth a step, and the callout is still drawn.
    """

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)
        self.ctx.dimstyles = draw.sheet_dimstyles(self.ctx)
        self.job = {"visible": [{"t": "seg", "a": list(a), "b": list(b)}
                                for a, b in (((40.0, 150.0), (90.0, 150.0)),
                                             ((90.0, 150.0), (90.0, 210.0)),
                                             ((90.0, 210.0), (40.0, 210.0)),
                                             ((40.0, 210.0),
                                              (40.0, 150.0)))],
                    "hidden": [], "bounds": [[40.0, 150.0], [90.0, 210.0]]}
        self.co = [{"view": "front", "at": [90.0, 180.0], "text": "X"}]
        self.clean = self.place(draw.Layout(self.ctx))[0][:4]

    def place(self, layout):
        draw.place_callouts(self.ctx, layout, self.co, {"front": self.job},
                            {"front": (0.0, 0.0)})
        return [c for c in layout.claims if c[4] == "callout-X"]

    def crowded(self):
        """Ink across the whole column, so no rung is clean, and ONE
        label — on the line of the level knee alone."""
        layout = draw.Layout(self.ctx)
        layout.keep_off.append(((95.0, 90.0), (95.0, 240.0),
                                "the pictorial box"))
        x = self.clean[2] + self.ctx.mm(GAP_MM)
        layout.claim((x, self.clean[1] - self.ctx.mm(2.0),
                      x + self.ctx.mm(0.9),
                      self.clean[3] + self.ctx.mm(2.0)), "THRU")
        return layout

    def test_it_steps_off_the_other_label_s_line(self):
        layout = self.crowded()
        got = self.place(layout)
        self.assertEqual(len(got), 1)
        self.assertGreater(got[0][1], self.clean[1],
                           "the level knee reads as one with 'THRU'")
        self.assertIsNone(layout.reads_as_one(got[0][:4], self.ctx.mm(2.5),
                                              ignore=("anno",)))

    def test_and_says_nothing_about_reading_as_one(self):
        layout = self.crowded()
        self.place(layout)
        self.assertEqual([f for f in layout.faults
                          if "read as one callout" in f], [], layout.faults)

    def test_but_the_crossing_it_could_not_avoid_is_named(self):
        layout = self.crowded()
        self.place(layout)
        said = [f for f in layout.faults if "pictorial box" in f]
        self.assertEqual(len(said), 1, layout.faults)


class TheWholeSheetTest(unittest.TestCase):
    """The same disc drawn through the real builder: the outside
    diameter and a two-line bore callout, in one callout column.

    place_callouts has refused a rung that reads as one since issue #59
    and the diameter leader does now, so the finished sheet carries
    neither fault — read back off the plot, which is where the vendor
    reads it."""

    @classmethod
    def setUpClass(cls):
        cls.ctx, cls.lay = cls.build()
        cls.found = lc.check_sheet(
            cls.ctx.render(), cls.ctx.draw_area, cls.ctx.num / cls.ctx.den,
            table_band=getattr(cls.ctx, "_table_band", None),
            furniture=getattr(cls.ctx, "furniture", None))

    @staticmethod
    def build():
        import tempfile
        import common
        bore = 3.2
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            apath = d / "analysis.json"
            common.write_json(apath, {
                "model_dir": str(d), "freecad_version": "1.1.1",
                "assembly": {"file": "", "document": "", "workbench": "none",
                             "instances": [], "joints": [], "issues": [],
                             "part_usage": {}, "bbox_min": None,
                             "bbox_max": None},
                "parts": [{"file": str(d / "disc.FCStd"), "document": "disc",
                           "sketches": [], "issues": [],
                           "bodies": [{"label": "Body", "object": "Body",
                                       "type": "PartDesign::Body",
                                       "solids": 1, "faces": 6,
                                       "volume_mm3": 15000.0,
                                       "area_mm2": 0.0,
                                       "bbox_min": [-R, -R, -4.0],
                                       "bbox_max": [R, R, 4.0],
                                       "bbox_size": [2 * R, 2 * R, 8.0],
                                       "material": "AL 6061"}]}]})
            part = {"part_id": "05", "file": str(d / "disc.FCStd"),
                    "description": "DISC", "drg_no": "FX-05",
                    "material": "AL 6061", "qty": 1, "front_view": "+Z",
                    "scale": "1:1",
                    "section": {"enabled": True, "projection": "below",
                                "label": "A", "offset_frac": 0.5},
                    "suppress_radii": {"front": [bore]},
                    "callouts": [{"view": "front", "at": [0.0, bore],
                                  "circle_r": bore,
                                  "lines": [{"text": "%%c6.4"},
                                            {"text": "THRU"}]}]}
            m = {"locked": True, "project": "FIXTURE", "drg_no_prefix": "FX",
                 "drawn_by": "Er. P. PRANAY", "rev": "00",
                 "model_dir": str(d), "assembly_file": "", "parts": [part],
                 "assembly_sheet": {"enabled": False},
                 "_analysis_path": str(apath)}
            loop = [(-R, -4.0), (R, -4.0), (R, 4.0), (-R, 4.0), (-R, -4.0)]
            proj = {"05:front": {
                        "visible": [{"t": "circle", "c": [0.0, 0.0], "r": R},
                                    {"t": "circle", "c": [0.0, 0.0],
                                     "r": bore}],
                        "hidden": [], "bounds": [[-R, -R], [R, R]]},
                    "05:section": {
                        "visible": [{"t": "seg", "a": list(a), "b": list(b)}
                                    for a, b in zip(loop, loop[1:])],
                        "hidden": [],
                        "hatch_groups": [{"outer": [list(q) for q in loop[:-1]],
                                          "holes": []}],
                        "bounds": [[-R, -4.0], [R, 4.0]]}}
            ctx, _replaced, lay = draw.build_part_sheet(m, part, proj)
        return ctx, lay

    def test_the_sheet_carries_both_sizes(self):
        said = [getattr(r, "content", "") for r in lc.parse(self.ctx.render())]
        self.assertTrue([t for t in said if "%%c50" in t], said[:5])
        self.assertTrue([t for t in said if "THRU" in t], said[:5])

    def test_and_nothing_on_it_reads_as_one(self):
        self.assertEqual([f["what"] for f in self.found
                          if f["kind"] == "labels-read-as-one"], [])

    def test_and_the_engine_reports_no_such_fault(self):
        self.assertEqual([f for f in self.lay["faults"]
                          if "reads-as-one" in f], [])


if __name__ == "__main__":
    unittest.main()
