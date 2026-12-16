# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""The pictorial box and a detail's island were placed over the cutting
plane's own marks (issues #56, #62).

Run with:  python3 -m unittest discover -s tests -v

The real sheets, from the sslxbt set:

* WQ-SSLXBT-TF07A-22, -24 and -25 — the shaded pictorial was stamped
  over the letter "A" beside the cutting plane's sight arrow, and over
  the arrowhead itself. The stamp is an opaque raster, so the letter
  printed NOWHERE: the section below read "SECTION A-A" and the view it
  is cut from did not say where A was. Both checks passed.
* WQ-SSLXBT-TF07A-23 — detail B's boundary circle was drawn round the
  cutting plane's letter "A" at the other end of the view, so the letter
  read as naming the enlargement.

Both have the same cause: the pictorial and the detail islands are
placed by the layout ladder BEFORE the cutting plane is drawn, so the
plane's own marks were not claims yet and nothing stood in the way.
`cutting_plane_zones` runs the real `cutting_plane` against a probe
layout and hands back the rects it will claim, which both builders pass
to pictorial_box and place_detail_view as `zones` — no geometry is
duplicated, so the reserved spot and the drawn mark can never disagree.

And the finished sheet is read back for both: `annotation-hidden` (never
waivable — a label the vendor cannot see says nothing) and
`label-inside-detail`."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402
import layout_check as lc  # noqa: E402
import musa_writer as mw  # noqa: E402

AREA = (0.0, 0.0, 400.0, 300.0)
A = mw.P_ANNO


def sheet(*records) -> str:
    return "MUSACAD 14\n" + "\n".join(records) + "\nEND\n"


def kinds(found):
    return sorted(f["kind"] for f in found)


class AnnotationUnderThePictorial(unittest.TestCase):
    """Issue #56, read off the finished sheet."""

    BOX = (60.0, 60.0, 120.0, 120.0)

    def test_a_letter_under_the_stamp_is_reported(self):
        text = sheet(mw.mtext((88.0, 88.0), "A", 4.0, props=A))
        found = lc.check_sheet(text, AREA, boxes=[self.BOX])
        self.assertEqual(kinds(found), ["annotation-hidden"])
        self.assertIn("'A'", found[0]["what"])
        self.assertIn("100%", found[0]["what"])

    def test_it_can_never_be_waived(self):
        text = sheet(mw.mtext((88.0, 88.0), "A", 4.0, props=A))
        found = lc.check_sheet(text, AREA, boxes=[self.BOX])
        self.assertFalse(found[0].get("waivable", True))

    def test_a_label_clear_of_the_stamp_is_not(self):
        text = sheet(mw.mtext((200.0, 200.0), "A", 4.0, props=A))
        self.assertEqual(lc.check_sheet(text, AREA, boxes=[self.BOX]), [])

    def test_a_sight_arrow_under_the_stamp_is_reported(self):
        # the thick shaft and its SOLID head, as cutting_plane draws
        # them: a filled triangle in the drawing's own ink
        text = sheet(mw.line((70.0, 90.0), (104.0, 90.0), mw.P),
                     mw.hatch([[(110.0, 90.0), (104.0, 92.0),
                                (104.0, 88.0)]], "SOLID", props=mw.P))
        found = lc.check_sheet(text, AREA, boxes=[self.BOX])
        self.assertIn("annotation-hidden", kinds(found))
        self.assertIn("sight arrow", " ".join(f["what"] for f in found))


class LabelInsideADetail(unittest.TestCase):
    """Issue #62, read off the finished sheet."""

    DETAIL = (200.0, 150.0, 40.0, "B")

    def test_a_foreign_letter_inside_the_circle_is_reported(self):
        found = lc.check_sheet(sheet(mw.line((0, 0), (1, 1))), AREA,
                               details=[self.DETAIL],
                               labels=[((198.0, 148.0, 202.0, 153.0), "A")])
        self.assertEqual(kinds(found), ["label-inside-detail"])
        self.assertIn("detail B", found[0]["what"])

    def test_the_detail_s_own_letter_is_not(self):
        found = lc.check_sheet(sheet(mw.line((0, 0), (1, 1))), AREA,
                               details=[self.DETAIL],
                               labels=[((198.0, 148.0, 202.0, 153.0), "B")])
        self.assertEqual(found, [])

    def test_its_own_caption_is_not_either(self):
        cap = lc.detail_caption_text("B")
        self.assertEqual(cap, "DETAIL B")
        found = lc.check_sheet(sheet(mw.line((0, 0), (1, 1))), AREA,
                               details=[self.DETAIL],
                               labels=[((190.0, 148.0, 215.0, 153.0),
                                        "DETAIL B (5:1)")])
        self.assertEqual(found, [])

    def test_a_letter_outside_the_circle_is_not(self):
        found = lc.check_sheet(sheet(mw.line((0, 0), (1, 1))), AREA,
                               details=[self.DETAIL],
                               labels=[((300.0, 148.0, 304.0, 153.0), "A")])
        self.assertEqual(found, [])


class TheZonesTheEngineReserves(unittest.TestCase):
    """The engine's half: the marks are claimed before anything is
    placed, and they are the REAL cutting_plane's own rects."""

    def job(self):
        return {"bounds": ((0.0, 0.0), (120.0, 80.0))}

    def test_the_zones_cover_the_letters_and_the_arrows(self):
        ctx = mw.SheetContext(1, 2)
        zones = draw.cutting_plane_zones(ctx, self.job(), (0.0, 0.0), "A",
                                         "below", 0.5)
        self.assertTrue(zones, "the plane reserved nothing")
        # the letter stands beside each arrowhead, outside the view: a
        # zone must reach past both ends of the view in x
        self.assertLess(min(z[0] for z in zones), 0.0)
        self.assertGreater(max(z[2] for z in zones), 120.0)

    def test_they_are_what_cutting_plane_really_claims(self):
        # no second copy of the geometry: the probe runs the drawing code
        ctx = mw.SheetContext(1, 2)
        layout = draw.Layout(ctx)
        draw.cutting_plane(ctx, layout, self.job(), (0.0, 0.0), "A",
                           "below", 0.5)
        claimed = sorted(tuple(round(v, 6) for v in c[:4])
                         for c in layout.claims)
        zones = sorted(tuple(round(v, 6) for v in z)
                       for z in draw.cutting_plane_zones(
                           ctx, self.job(), (0.0, 0.0), "A", "below", 0.5))
        for z in zones:
            self.assertIn(z, claimed)

    def test_the_section_s_frac_is_read_in_the_view_s_own_axes(self):
        # the manifest states the cut in the MODEL's frame and the view
        # may flip it: the zones have to stand where the plane will be
        spec = {"offset_frac": 0.25}
        # the shared axis runs the other way for a view looking down a
        # negative world direction, and the plane has to be drawn where
        # the section is really cut
        self.assertAlmostEqual(draw.cut_view_frac(spec, "+Y", "below"),
                               0.25, places=6)
        self.assertAlmostEqual(draw.cut_view_frac(spec, "+Y", "right")
                               + draw.cut_view_frac(spec, "-Y", "right"),
                               1.0, places=6)

    def test_both_builders_hand_the_zones_on(self):
        src = (ROOT / "src" / "draw.py").read_text()
        self.assertEqual(src.count("cutting_plane_zones("), 3)

    def test_the_probe_records_the_marks_and_not_the_cut_line(self):
        # the line is ink the sheet draws ACROSS the view, and an island
        # has always been placed clear of the views themselves; the
        # arrows and the letters stand outside the outline, which is
        # where room is looked for
        probe = draw._ClaimProbe()
        probe.claim((0.0, 0.0, 10.0, 10.0), "cutline-A", "line")
        probe.claim((1.0, 1.0, 2.0, 2.0), "cutarrow-A", "line")
        probe.claim((3.0, 3.0, 4.0, 4.0), "cutlabel-A")
        probe.claim((5.0, 5.0, 6.0, 6.0), "view-front", "view")
        self.assertEqual(probe.rects, [(1.0, 1.0, 2.0, 2.0),
                                       (3.0, 3.0, 4.0, 4.0)])


class TheBuilderRecordsItsIslands(unittest.TestCase):
    """The check cannot ask where the enlargements are unless the sheet
    that drew them says so."""

    @staticmethod
    def seg(a, b):
        return {"t": "seg", "a": list(a), "b": list(b)}

    def place(self, label="B"):
        ctx = mw.SheetContext(1, 1)
        layout = draw.Layout(ctx)
        job = {"bounds": ((0.0, 0.0), (120.0, 80.0)),
               "visible": [self.seg((10.0, 10.0), (110.0, 10.0)),
                           self.seg((55.0, 35.0), (65.0, 45.0)),
                           self.seg((55.0, 45.0), (65.0, 35.0))],
               "hidden": [], "hatch": []}
        spec = {"label": label, "scale": "2:1", "of": "front",
                "center": [60.0, 40.0], "radius": 10.0}
        recs, j, off = draw.place_detail_view(
            ctx, layout, {"scale": "1:1", "front_view": "+Z"}, spec, job,
            (200.0, 900.0))
        self.assertIsNotNone(j, "the fixture must place the detail")
        return ctx, recs

    def test_place_detail_view_records_the_circle_it_drew(self):
        # the record is made where the circle is drawn, so the circle
        # the check is handed and the circle the sheet drew are one
        ctx, recs = self.place()
        self.assertEqual(len(ctx._detail_circles), 1)
        cx, cy, rad, label = ctx._detail_circles[0]
        self.assertEqual(label, "B")
        self.assertAlmostEqual(rad, 20.0, places=6)   # 10 mm at k = 2
        # and it is where the sheet drew it: the boundary CIRCLE record
        drawn = [r for r in lc.parse(sheet(*recs))
                 if r.kind == "CIRCLE" and abs(r.nums[2] - rad) < 1e-6]
        self.assertTrue(drawn, "no boundary circle of that radius")
        self.assertAlmostEqual(drawn[0].nums[0], cx, places=6)
        self.assertAlmostEqual(drawn[0].nums[1], cy, places=6)

    def test_a_sheet_with_no_detail_records_none(self):
        self.assertEqual(getattr(mw.SheetContext(1, 1),
                                 "_detail_circles", []), [])

    def test_the_sheet_hands_them_to_the_check(self):
        src = (ROOT / "src" / "draw.py").read_text()
        self.assertEqual(src.count('details=getattr(ctx, "_detail_circles"'),
                         2)


if __name__ == "__main__":
    unittest.main()
