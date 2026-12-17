# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""PHANTOM-OUTLINE ZONES: a region that is not a part (issue #66).

Run with:  python3 -m unittest discover -s tests -v

A drawing sometimes has to show a region nobody makes — a keep-out
envelope, a clamping or contact zone on a face, the space an adjacent
item takes. ISO 128-2 draws such a region in a long-dashed double-dashed
(phantom) outline, and it takes NO balloon, NO parts-table row and NO
hatch: there is nothing to number, nothing to order and nothing to cut.

The pipeline had no way to draw one, so a project that needed it got the
region as a note, or as a part that does not exist.

MusaCAD's own Linetype enum holds Continuous, Dashed, Center and Hidden
and nothing else, so PHANTOM is a LOADED linetype: an LTYPEDEF record
(v40) referenced as kFirstLoadedLinetype plus its place in the table. A
sheet that loads none is the v14 file it has always been, byte for byte.
"""

import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / "samples"))

import common  # noqa: E402
import draw  # noqa: E402
import layout_check  # noqa: E402
import manifest as man  # noqa: E402
import musa_writer as mw  # noqa: E402
import verify  # noqa: E402


def ctx():
    return mw.SheetContext(1, 1)


def layout(c=None):
    return draw.Layout(c or ctx())


class ZoneShapesTest(unittest.TestCase):
    """What each stated shape draws, in the view's own coordinates."""

    def test_a_circle_is_one_ring(self):
        prims = draw.zone_prims({"shape": "circle", "center": [1.0, 2.0],
                                 "r": 5.0})
        self.assertEqual(len(prims), 1)
        self.assertEqual(prims[0]["t"], "circle")
        self.assertEqual(prims[0]["c"], [1.0, 2.0])
        self.assertEqual(prims[0]["r"], 5.0)

    def test_an_annulus_is_two(self):
        prims = draw.zone_prims({"shape": "annulus", "center": [0.0, 0.0],
                                 "r": 10.0, "r2": 4.0})
        self.assertEqual([p["r"] for p in prims], [10.0, 4.0])

    def test_a_rect_is_a_CLOSED_box(self):
        prims = draw.zone_prims({"shape": "rect", "a": [0.0, 0.0],
                                 "b": [10.0, 4.0]})
        pts = prims[0]["pts"]
        self.assertEqual(pts[0], pts[-1])
        self.assertEqual(len(pts), 5)

    def test_a_rect_states_its_corners_either_way_round(self):
        one = draw.zone_prims({"shape": "rect", "a": [0.0, 0.0],
                               "b": [10.0, 4.0]})
        other = draw.zone_prims({"shape": "rect", "a": [10.0, 4.0],
                                 "b": [0.0, 0.0]})
        self.assertEqual(one, other)

    def test_a_cylinder_down_the_SIGHT_is_a_circle(self):
        """What a cylinder's silhouette IS from that direction — a ring
        is drawn where a ring is seen."""
        prims = draw.zone_prims({"shape": "cylinder", "center": [0.0, 0.0],
                                 "r": 7.0, "axis": "sight"})
        self.assertEqual(prims[0]["t"], "circle")

    def test_a_cylinder_lying_in_the_view_is_its_SILHOUETTE(self):
        prims = draw.zone_prims({"shape": "cylinder", "center": [0.0, 3.0],
                                 "r": 2.0, "axis": "h",
                                 "from": -5.0, "to": 5.0})
        xs = [p[0] for p in prims[0]["pts"]]
        ys = [p[1] for p in prims[0]["pts"]]
        self.assertEqual((min(xs), max(xs)), (-5.0, 5.0))
        self.assertEqual((min(ys), max(ys)), (1.0, 5.0))

    def test_an_upright_one_runs_the_other_way(self):
        prims = draw.zone_prims({"shape": "cylinder", "center": [3.0, 0.0],
                                 "r": 2.0, "axis": "v",
                                 "from": 1.0, "to": 9.0})
        xs = [p[0] for p in prims[0]["pts"]]
        ys = [p[1] for p in prims[0]["pts"]]
        self.assertEqual((min(xs), max(xs)), (1.0, 5.0))
        self.assertEqual((min(ys), max(ys)), (1.0, 9.0))

    def test_the_default_axis_is_the_sight(self):
        self.assertEqual(
            draw.zone_prims({"shape": "cylinder", "center": [0.0, 0.0],
                             "r": 7.0})[0]["t"], "circle")


class ThePhantomLinetypeTest(unittest.TestCase):
    """MusaCAD has no PHANTOM in its enum, so the sheet LOADS one."""

    def test_the_builtin_four_are_skipped(self):
        """MusaCAD's Linetype enum is Continuous, Dashed, Center, Hidden
        (0-3); a LOADED one is referenced from kFirstLoadedLinetype on
        (properties.hpp). Loading one at 0 would draw it continuous."""
        self.assertEqual(mw.FIRST_LOADED_LINETYPE, 4)

    def test_it_is_a_loaded_linetype_past_the_builtin_four(self):
        c = ctx()
        props = draw.phantom_props(c)
        self.assertEqual(props.split()[5],
                         str(mw.FIRST_LOADED_LINETYPE))

    def test_it_is_defined_once_however_many_zones_use_it(self):
        c = ctx()
        draw.phantom_props(c)
        draw.phantom_props(c)
        self.assertEqual(len(c.linetypes), 1)

    def test_the_pattern_is_authored_in_PRINTED_millimetres(self):
        """LTSCALE already carries den/num, so a pattern stating the
        printed length divided by the base prints the same at any
        scale."""
        c = ctx()
        draw.phantom_props(c)
        _name, _desc, pattern = c.linetypes[0]
        self.assertEqual(
            [round(v, 6) for v in pattern],
            [round(v / mw.LTSCALE_BASE, 6) for v in draw.PHANTOM_MM])

    def test_it_reads_long_dash_short_short(self):
        dashes = [v for v in draw.PHANTOM_MM if v > 0]
        self.assertEqual(len(dashes), 3)
        self.assertGreater(dashes[0], dashes[1])
        self.assertEqual(dashes[1], dashes[2])

    def test_the_record_carries_its_own_element_count(self):
        rec = mw.ltypedef("PHANTOM", "a b", [1.0, -2.0]).split(" ")
        self.assertEqual(rec[0], "LTYPEDEF")
        self.assertEqual(rec[3], "2")
        self.assertEqual(len(rec), 6)

    def test_a_worded_field_carries_its_spaces_as_x1f(self):
        """One record, one token per field: the native format's own
        convention for a worded field."""
        rec = mw.ltypedef("PHANTOM", "Phantom __ _ _", [1.0])
        self.assertIn("Phantom\x1f__\x1f_\x1f_", rec)
        self.assertEqual(len(rec.split(" ")), 5)

    def test_an_empty_description_is_a_dash(self):
        self.assertEqual(mw.ltypedef("P", "", [1.0]).split(" ")[2], "-")

    def test_a_sheet_that_loads_one_says_v40(self):
        c = ctx()
        draw.phantom_props(c)
        text = c.render()
        self.assertTrue(text.startswith("MUSACAD 40"))
        self.assertIn("LTYPEDEF PHANTOM", text)

    def test_a_sheet_that_loads_NONE_is_the_v14_file_it_always_was(self):
        self.assertTrue(ctx().render().startswith("MUSACAD 14"))
        self.assertNotIn("LTYPEDEF", ctx().render())


def placed(c, lay, specs, offs, ink=(), **kw):
    """The zones of a sheet with their labels, as a builder draws them:
    the outlines with the views, the labels once the dimensions are down
    (issue #88) — (records, segments, faults) of the two together."""
    recs, segs, faults = draw.place_zones(c, lay, specs, offs, ink, **kw)
    n, m = len(c.entities), len(lay.faults)
    draw.place_zone_labels(c, lay, ink, last=True)
    return recs + c.entities[n:], segs, faults + lay.faults[m:]


class PlaceZonesTest(unittest.TestCase):
    """One zone on one view, with room all round it."""

    def setUp(self):
        self.ctx = ctx()
        self.lay = layout(self.ctx)
        self.offs = {"front": (120.0, 150.0)}
        self.views = {"front": {"bounds": [[-20.0, -20.0], [20.0, 20.0]]}}

    def place(self, specs, **kw):
        return placed(self.ctx, self.lay, specs, self.offs,
                      views=self.views, **kw)

    def spec(self, **kw):
        base = {"view": "front", "shape": "circle", "center": [0.0, 0.0],
                "r": 10.0, "label": "KEEP CLEAR"}
        base.update(kw)
        return base

    def test_the_outline_is_drawn_in_the_phantom_linetype(self):
        recs, _segs, faults = self.place([self.spec()])
        self.assertEqual(faults, [])
        props = mw.loaded_props(mw.FIRST_LOADED_LINETYPE)
        circles = [r for r in recs if r.startswith("CIRCLE") and props in r]
        self.assertEqual(len(circles), 1)

    def test_it_is_drawn_where_its_own_view_stands(self):
        recs, _segs, _f = self.place([self.spec()])
        f = [r for r in recs if r.startswith("CIRCLE")][0].split()
        self.assertAlmostEqual(float(f[1]), 120.0)
        self.assertAlmostEqual(float(f[2]), 150.0)

    def test_its_outline_is_handed_on_as_the_drawings_own_ink(self):
        """So every leader, dimension and balloon keeps off a region
        that is not theirs."""
        before = len(self.lay.keep_off)
        _recs, segs, _f = self.place([self.spec()])
        self.assertTrue(segs)
        self.assertGreater(len(self.lay.keep_off), before)
        self.assertTrue(any("KEEP CLEAR" in k[2]
                            for k in self.lay.keep_off))

    def test_the_label_is_printed_and_claimed(self):
        recs, _segs, _f = self.place([self.spec()])
        self.assertTrue(any(r.startswith("MTEXT") for r in recs))
        self.assertIn("KEEP CLEAR", "\n".join(recs))
        self.assertEqual(self.lay.report()["claims"], 1)

    def test_the_label_is_recorded_so_no_leader_runs_through_it(self):
        self.place([self.spec()])
        self.assertEqual([n for _r, n in self.lay.labels], ["KEEP CLEAR"])

    def test_the_label_stands_beside_its_own_outline(self):
        self.place([self.spec()])
        r = self.lay.labels[0][0]
        self.assertLess(min(abs(r[0] - 130.0), abs(r[2] - 110.0)),
                        self.ctx.mm(draw.ZONE_LABEL_RINGS[-1]))

    def test_a_zone_with_no_label_prints_no_text(self):
        """It is still ink the annotations keep off — it just names
        nothing."""
        recs, segs, faults = self.place([self.spec(label=None)])
        self.assertEqual(faults, [])
        self.assertTrue(segs)
        self.assertFalse([r for r in recs if r.startswith("MTEXT")])

    def test_a_zone_on_a_view_this_sheet_does_not_draw_is_a_fault(self):
        _recs, segs, faults = self.place([self.spec(view="section")])
        self.assertEqual(segs, [])
        self.assertEqual(len(faults), 1)
        self.assertIn("section", faults[0])

    def test_a_zone_that_reaches_into_ANOTHER_view_is_a_fault(self):
        """It belongs to one view: over the next one it reads as a
        feature of that view."""
        self.offs["section"] = (120.0, 80.0)
        self.views["section"] = {"bounds": [[-20.0, -10.0], [20.0, 10.0]]}
        _recs, _segs, faults = self.place([self.spec(r=70.0)])
        self.assertEqual(len(faults), 1)
        self.assertIn("section", faults[0])
        self.assertIn("KEEP CLEAR", faults[0])

    def test_and_one_that_keeps_to_its_own_view_is_not(self):
        self.offs["section"] = (120.0, 80.0)
        self.views["section"] = {"bounds": [[-20.0, -10.0], [20.0, 10.0]]}
        _recs, _segs, faults = self.place([self.spec(r=12.0)])
        self.assertEqual(faults, [])

    def test_two_zones_are_two_outlines_and_two_labels(self):
        recs, _segs, faults = self.place(
            [self.spec(), self.spec(r=16.0, label="GASKET FACE")])
        self.assertEqual(faults, [])
        self.assertEqual(len([r for r in recs if r.startswith("CIRCLE")]), 2)
        self.assertEqual(len([r for r in recs if r.startswith("MTEXT")]), 2)

    def test_a_label_that_has_to_stand_far_off_is_TIED_to_its_region(self):
        """Far enough out to be read as somebody else's, so a thin line
        ties it back to the outline it names (issue #32's rule)."""
        c = ctx()
        lay = draw.Layout(c)
        offs = {"front": (60.0, 150.0)}
        # the room every near ring would use is taken
        lay.claim((20.0, 110.0, 100.0, 190.0), "crowd")
        recs, _segs, faults = placed(
            c, lay, [self.spec()], offs, views=self.views)
        self.assertEqual(faults, [])
        r = lay.labels[0][0]
        self.assertGreater(r[0] - 70.0, c.mm(draw.ZONE_TIE_MM))
        ties = [l for l in recs if l.startswith("LINE ")]
        self.assertEqual(len(ties), 1)
        f = ties[0].split()
        # it runs from the label back to the outline, and is itself ink
        self.assertLess(float(f[3]), float(f[1]))
        self.assertTrue(any("KEEP CLEAR" in k[2] for k in lay.keep_off))

    def test_a_label_that_stands_CLOSE_needs_no_tie(self):
        recs, _segs, faults = self.place([self.spec()])
        self.assertEqual(faults, [])
        self.assertFalse([l for l in recs if l.startswith("LINE ")])

    def test_nowhere_at_all_for_the_label_is_a_fault_naming_it(self):
        c = ctx()
        lay = draw.Layout(c)
        lay.claim(c.sheet_area, "everything")
        _recs, _segs, faults = placed(
            c, lay, [self.spec()], self.offs, views=self.views)
        self.assertEqual(len(faults), 1)
        self.assertIn("KEEP CLEAR", faults[0])


class TheLabelOverTheViewTest(unittest.TestCase):
    """A zone deep INSIDE a view can have nothing free beside it at all.
    Rather than drop the label, the same rings are tried again OVER the
    view, where it may sit as a section letter does (issue #32's rule) —
    provided it lands clear of the view's own ink. It is the LAST resort:
    a spot clear of everything is taken at any ring first."""

    def setUp(self):
        self.ctx = ctx()
        self.lay = layout(self.ctx)
        self.offs = {"front": (150.0, 200.0)}
        # nothing on this sheet is free of the view: it claims all of it
        self.lay.claim(self.ctx.sheet_area, "front", kind="view")

    def place(self, ink=()):
        return placed(
            self.ctx, self.lay,
            [{"view": "front", "shape": "circle", "center": [0.0, 0.0],
              "r": 5.0, "label": "GASKET FACE"}], self.offs, ink)

    def test_it_is_placed_over_the_view_when_nothing_else_is_free(self):
        _recs, _segs, faults = self.place()
        self.assertEqual(faults, [])
        self.assertEqual(len(self.lay.labels), 1)

    def test_and_it_stands_beside_the_region_it_names(self):
        self.place()
        r = self.lay.labels[0][0]
        near = min(abs(r[0] - 155.0), abs(r[2] - 145.0),
                   abs(r[1] - 205.0), abs(r[3] - 195.0))
        self.assertLessEqual(near, self.ctx.mm(draw.ZONE_LABEL_RINGS[-1]))

    def test_but_never_on_the_views_own_INK(self):
        """Over a view is where a letter may sit; over its lines is
        not."""
        ink = [((0.0, y), (400.0, y))
               for y in [0.5 * i for i in range(1200)]]
        _recs, _segs, faults = self.place(ink)
        self.assertEqual(len(faults), 1)
        self.assertIn("GASKET FACE", faults[0])
        self.assertEqual(self.lay.labels, [])


class NotAPartTest(unittest.TestCase):
    """A zone is drawn and nothing more: no balloon, no parts-table row,
    no hatch. Nobody makes a keep-out."""

    @classmethod
    def setUpClass(cls):
        import sample_assembly as sa
        import sample_zones as sz
        out = Path(tempfile.mkdtemp(prefix="fabpipe-zone-"))
        apath = out / "a.json"
        common.write_json(apath, sa.analysis())
        tpl = out / "t.musa"
        import widen_template
        widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                             "A2", "landscape")
        proj = {"assembly:front": sa.plan_view(),
                "assembly:section": sa.section_view()}
        plain = sz.manifest(apath, tpl)
        plain["assembly_sheet"].pop("zones", None)
        cls.plain = draw.build_assembly_sheet(plain, copy.deepcopy(proj))[0]
        cls.zoned = draw.build_assembly_sheet(
            sz.manifest(apath, tpl), copy.deepcopy(proj))[0]
        cls.zones = sz.ZONES

    def rows(self, built):
        return ((built[3].get("parts_table") or {}).get("cells")) or []

    def test_the_sheet_composes(self):
        self.assertEqual(self.zoned[2]["unresolved"], [])

    def test_the_parts_table_gains_no_row(self):
        self.assertEqual(self.rows(self.zoned), self.rows(self.plain))

    def test_no_zone_takes_a_balloon(self):
        text = self.zoned[0].render()
        plain = self.plain[0].render()
        self.assertEqual(text.count("BALLOON"), plain.count("BALLOON"))
        for z in self.zones:
            self.assertNotIn(f"\n{z['label']}\n", plain)

    def test_and_nothing_is_hatched_for_it(self):
        text = self.zoned[0].render()
        plain = self.plain[0].render()
        self.assertEqual(text.count("HATCH"), plain.count("HATCH"))

    def test_every_zone_label_is_on_the_sheet(self):
        text = self.zoned[0].render()
        for z in self.zones:
            self.assertIn(z["label"], text)

    def test_each_outline_is_drawn_in_the_phantom_linetype(self):
        text = self.zoned[0].render()
        props = mw.loaded_props(mw.FIRST_LOADED_LINETYPE)
        self.assertGreaterEqual(
            len([l for l in text.splitlines() if props in l]),
            len(self.zones))

    def test_a_sheet_with_no_zones_is_the_v14_sheet_it_always_was(self):
        self.assertTrue(self.plain[0].render().startswith("MUSACAD 14"))
        self.assertTrue(self.zoned[0].render().startswith("MUSACAD 40"))

    def test_the_layout_check_is_clean(self):
        c, _rep, _lay, _meta = self.zoned
        found = layout_check.check_sheet(
            c.render(), c.sheet_area, 1.0,
            table_band=getattr(c, "_table_band", None),
            blocks=list(c.blocks), furniture=list(c.furniture),
            cells=list(getattr(c, "_table_cells", [])),
            labels=list(getattr(c, "_own_labels", [])))
        self.assertEqual(layout_check.faults(found), [])


class APartSheetTest(unittest.TestCase):
    """The same machinery on a part sheet: a zone is stated per view and
    drawn there, whatever kind of sheet the view is on."""

    @classmethod
    def setUpClass(cls):
        import sample_sheet
        out = Path(tempfile.mkdtemp(prefix="fabpipe-zonepart-"))
        apath = out / "a.json"
        common.write_json(apath, sample_sheet.analysis())
        m = sample_sheet.manifest(apath)
        part = copy.deepcopy(m["parts"][0])
        part["zones"] = [
            {"view": "front", "shape": "cylinder", "center": [0.0, 0.0],
             "r": 30.0, "axis": "sight", "label": "KEEP CLEAR"}]
        proj = {"01:front": sample_sheet.front_view(),
                "01:section": sample_sheet.section_view()}
        cls.ctx, _rep, cls.lay = draw.build_part_sheet(m, part, proj)
        cls.text = cls.ctx.render()

    def test_the_sheet_composes(self):
        self.assertEqual(self.lay["unresolved"], [])

    def test_the_outline_is_drawn_in_the_phantom_linetype(self):
        props = mw.loaded_props(mw.FIRST_LOADED_LINETYPE)
        self.assertTrue([l for l in self.text.splitlines() if props in l])

    def test_and_the_label_with_it(self):
        self.assertIn("KEEP CLEAR", self.text)

    def test_the_value_check_claims_it(self):
        got = [c for c in verify.stated_values({}, {"zones": [
            {"label": "KEEP CLEAR"}]}) if c["kind"] == "zone"]
        self.assertEqual(len(got), 1)


class TheValueCheckTest(unittest.TestCase):
    """A zone takes no balloon and no row, so its LABEL is the only thing
    on the sheet that says what the region is — a dropped one could be
    found nowhere else."""

    def claims(self, spec):
        return [c for c in verify.stated_assembly_values(
            {}, spec) if c["kind"] == "zone"]

    def test_every_stated_label_is_claimed(self):
        got = self.claims({"zones": [{"label": "KEEP CLEAR"},
                                     {"label": "GASKET FACE",
                                      "view": "section"}]})
        self.assertEqual([c["text"] for c in got],
                         ["KEEP CLEAR", "GASKET FACE"])
        self.assertEqual(got[1]["where"], "section")

    def test_a_zone_with_no_label_claims_nothing(self):
        self.assertEqual(self.claims({"zones": [{"shape": "rect"}]}), [])

    def test_a_part_sheets_zones_are_claimed_too(self):
        got = [c for c in verify.stated_values(
            {}, {"zones": [{"label": "CLAMP ZONE"}]})
            if c["kind"] == "zone"]
        self.assertEqual([c["text"] for c in got], ["CLAMP ZONE"])

    def test_the_claim_is_read_as_the_sheet_PRINTS_it(self):
        """%%c is a code the manifest spells and MusaCAD draws as a
        glyph (issue #54): both sides are compared rendered."""
        got = self.claims({"zones": [{"label": "KEEP CLEAR %%c80"}]})
        self.assertNotIn("%%c", got[0]["text"])
        self.assertIn("⌀", got[0]["text"])

    def test_a_label_the_sheet_never_printed_is_a_finding(self):
        found = verify.check_assembly(
            {}, {"zones": [{"label": "KEEP CLEAR"}]}, "MUSACAD 14\nEND\n",
            [], None, [])
        self.assertTrue([f for f in found if "KEEP CLEAR" in str(f)])


class TheLockTest(unittest.TestCase):
    """A zone is ink the sheet has to be able to put somewhere."""

    def probs(self, zone, views=None):
        return man.zone_problems({"zones": [zone]}, "the sheet", views=views)

    def good(self):
        return {"view": "front", "shape": "circle", "center": [0.0, 0.0],
                "r": 10.0, "label": "KEEP CLEAR"}

    def test_a_good_zone_passes(self):
        self.assertEqual(self.probs(self.good()), [])

    def test_a_view_this_sheet_does_not_draw_is_refused(self):
        p = self.probs(self.good() | {"view": "plan"},
                       views=("front", "section"))
        self.assertTrue(p)
        self.assertIn("plan", p[0])

    def test_a_shape_the_engine_does_not_know_is_refused_with_the_list(self):
        p = self.probs(self.good() | {"shape": "blob"})
        self.assertTrue(p)
        for s in draw.ZONE_SHAPES:
            self.assertIn(s, p[0])

    def test_a_round_zone_with_no_centre_or_radius_is_refused(self):
        p = self.probs({"shape": "circle", "label": "X"})
        self.assertEqual(len(p), 2)
        self.assertTrue(any("center" in q for q in p))
        self.assertTrue(any("radius" in q for q in p))

    def test_an_annulus_needs_a_SECOND_radius(self):
        p = self.probs({"shape": "annulus", "center": [0.0, 0.0], "r": 5.0})
        self.assertTrue(any("r2" in q for q in p))

    def test_and_two_radii_that_are_the_same_draw_one_ring_twice(self):
        p = self.probs({"shape": "annulus", "center": [0.0, 0.0],
                        "r": 5.0, "r2": 5.0})
        self.assertTrue(p)

    def test_a_rect_needs_two_corners(self):
        p = self.probs({"shape": "rect", "a": [0.0, 0.0]})
        self.assertTrue(p)

    def test_and_they_must_bound_an_AREA(self):
        p = self.probs({"shape": "rect", "a": [0.0, 0.0], "b": [0.0, 4.0]})
        self.assertTrue(p)

    def test_a_cylinder_in_the_view_needs_its_span(self):
        p = self.probs({"shape": "cylinder", "center": [0.0, 0.0],
                        "r": 3.0, "axis": "v"})
        self.assertTrue(p)

    def test_and_an_axis_the_engine_knows(self):
        p = self.probs({"shape": "cylinder", "center": [0.0, 0.0],
                        "r": 3.0, "axis": "diagonal",
                        "from": 0.0, "to": 5.0})
        self.assertTrue(p)
        for a in draw.ZONE_AXES:
            self.assertIn(a, p[0])

    def test_a_cylinder_down_the_sight_needs_no_span(self):
        self.assertEqual(self.probs({"shape": "cylinder",
                                     "center": [0.0, 0.0], "r": 3.0,
                                     "axis": "sight"}), [])

    def test_the_problem_names_the_zone_by_its_own_label(self):
        p = self.probs({"shape": "circle", "label": "GASKET FACE"})
        self.assertTrue(all("GASKET FACE" in q for q in p))

    def test_and_an_unlabelled_one_by_its_place_in_the_list(self):
        p = self.probs({"shape": "circle"})
        self.assertTrue(all("zone 1" in q for q in p))

    def test_a_zone_that_is_not_an_object_at_all_is_refused(self):
        self.assertTrue(man.zone_problems({"zones": ["KEEP CLEAR"]}, "s"))

    def test_an_assembly_sheet_is_asked_the_same_question(self):
        asm = {"drg_no": "X", "description": "Y", "scale": [1, 1],
               "zones": [{"shape": "circle", "center": [0.0, 0.0],
                          "r": 2.0, "view": "plan"}]}
        p = man.assembly_sheet_problems({"parts": [], "assembly_sheet": asm},
                                        asm, who="the sheet")
        self.assertTrue([q for q in p if "plan" in q])

    def test_a_part_is_asked_it_through_lock_itself(self):
        """/draw may be pointed at any manifest file, so the lock is
        where a zone the engine cannot draw has to be refused."""
        import io
        import json
        draft = {"project": "FX", "drg_no_prefix": "FX",
                 "parts": [{"part_id": "01", "file": "/m/p.FCStd",
                            "description": "BUSH", "drg_no": "FX-01",
                            "material": "IS 2062 E250", "qty": 1,
                            "front_view": "+Z", "scale": "1:1",
                            "zones": [{"shape": "circle",
                                       "center": [0.0, 0.0], "r": -1.0,
                                       "label": "KEEP CLEAR"}]}]}
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "manifest_draft.json"
        path.write_text(json.dumps(draft))
        out = io.StringIO()
        with mock.patch.object(man, "MANIFESTS_DIR", Path(tmp.name)), \
                mock.patch.object(man, "REPORTS_DIR",
                                  Path(tmp.name) / "none"), \
                mock.patch.object(sys, "stdout", out), \
                mock.patch.object(sys, "stderr", out):
            try:
                man.lock(path)
                locked = True
            except SystemExit:
                locked = False
        said = out.getvalue()
        tmp.cleanup()
        self.assertFalse(locked, "it locked a zone /draw cannot draw")
        self.assertIn("KEEP CLEAR", said)

    def test_a_sheet_with_no_zones_is_asked_nothing(self):
        self.assertEqual(man.zone_problems({}, "the sheet"), [])


class TheSampleSheetTest(unittest.TestCase):
    """samples/sample_zones.py: four zones on a real assembly sheet."""

    @classmethod
    def setUpClass(cls):
        import sample_zones as sz
        cls.sz = sz
        cls.out = Path(tempfile.mkdtemp(prefix="fabpipe-zonesample-"))
        cls.info = sz.build(cls.out)

    def test_it_composes_with_nothing_unresolved(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])
        self.assertEqual(self.info["layout"].get("faults") or [], [])

    def test_each_shape_the_engine_knows_is_exercised(self):
        kinds = {z.get("shape") for z in self.sz.ZONES}
        self.assertEqual(kinds, {"annulus", "cylinder", "rect"})

    def test_the_sheet_states_the_phantom_linetype_once(self):
        text = self.info["musa"].read_text()
        self.assertEqual(text.count("LTYPEDEF"), 1)

    @unittest.skipUnless(common.MUSA_PLOT.exists(), "harness not built")
    def test_what_it_states_is_what_it_prints(self):
        values, faults = self.sz.check(self.info)
        self.assertEqual(values, [])
        self.assertEqual(faults, [])

    @unittest.skipUnless(common.MUSA_PLOT.exists(), "harness not built")
    def test_and_MusaCAD_itself_parses_and_plots_it(self):
        pdf = self.out / "s.pdf"
        self.assertIn("ok", self.sz.plot(self.info, pdf)["raw"])
        self.assertTrue(pdf.exists())


if __name__ == "__main__":
    unittest.main()
