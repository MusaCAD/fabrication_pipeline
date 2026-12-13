# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Symmetry, and widths as features of size (issue #38).

Run with:  python3 -m unittest discover -s tests -v

ISO 1101 symmetry — the three-bar symbol — holds the MEDIAN PLANE of a
feature central about a datum: a plate central on a boss, a tongue
central in a groove, a key central on a shaft. The pipeline could not
draw it, and could not name the feature either: a feature of size was a
RADIUS, so two parallel faces — a thickness, a slot's width — could not
be a frame target or a datum. The only workaround was a note, "PLATE
SYMMETRICAL ABOUT KNUCKLE MID-PLANE WITHIN 0.1", which a vendor can
measure but which is not a feature control frame.

The annotation that carries a width is its own location dimension, so
that is what the frame attaches under and what the datum triangle stands
in line with.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import common  # noqa: E402
import draw  # noqa: E402
import manifest as mf  # noqa: E402
import musa_writer as mw  # noqa: E402
import verify  # noqa: E402

PLATE_W, PLATE_H, SLOT = 60.0, 40.0, 10.0


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def front_view():
    """A plate with a slot up the middle: the slot's two walls are the
    width feature of size, the plate's two sides are the other."""
    loop = [(-PLATE_W / 2, -PLATE_H / 2), (PLATE_W / 2, -PLATE_H / 2),
            (PLATE_W / 2, PLATE_H / 2), (-PLATE_W / 2, PLATE_H / 2)]
    prims = [seg(a, b) for a, b in zip(loop, loop[1:] + loop[:1])]
    prims += [seg((-SLOT / 2, 0.0), (-SLOT / 2, PLATE_H / 2)),
              seg((SLOT / 2, 0.0), (SLOT / 2, PLATE_H / 2)),
              seg((-SLOT / 2, 0.0), (SLOT / 2, 0.0))]
    return {"visible": prims, "hidden": [],
            "bounds": [[-PLATE_W / 2, -PLATE_H / 2],
                       [PLATE_W / 2, PLATE_H / 2]]}


LOC_DIMS = [
    # the slot's width, which the symmetry frame is about
    {"view": "front", "orient": "h", "side": "top", "id": "slot",
     "a": [-SLOT / 2, PLATE_H / 2], "b": [SLOT / 2, PLATE_H / 2]},
    # the plate's own width, whose median plane is datum A
    {"view": "front", "orient": "h", "side": "bottom", "id": "plate",
     "a": [-PLATE_W / 2, -PLATE_H / 2], "b": [PLATE_W / 2, -PLATE_H / 2]},
]

GDT = {"datums": [{"label": "A", "view": "front",
                   "target": f"plate_w{PLATE_W:g}"}],
       "frames": [{"symbol": "symmetry", "view": "front",
                   "target": f"slot_w{SLOT:g}", "tol": "0.1",
                   "refs": ["A"]}]}


def manifest(apath, **part_kw):
    part = {"part_id": "01", "file": "/m/plate.FCStd", "description": "PLATE",
            "drg_no": "FX-01", "material": "SS 304", "qty": 1,
            "front_view": "+Z", "scale": "1:1",
            "section": {"enabled": False},
            # the plate's own width IS one of the location dims below,
            # so the automatic overall dimensions would repeat it
            "front_extent_dims": False,
            "location_dims": [dict(sp) for sp in LOC_DIMS],
            "gdt": {"datums": [dict(d) for d in GDT["datums"]],
                    "frames": [dict(f) for f in GDT["frames"]]},
            "fab_notes": ["DEBURR ALL EDGES."]}
    part.update(part_kw)
    return {"locked": True, "project": "FIXTURE", "drg_no_prefix": "FX",
            "drawn_by": "Er. P. PRANAY", "rev": "00", "model_dir": "/m",
            "assembly_file": "", "parts": [part],
            "assembly_sheet": {"enabled": False},
            "_analysis_path": str(apath)}


def analysis():
    return {"model_dir": "/m", "freecad_version": "1.1.1",
            "assembly": {"file": "", "document": "", "workbench": "none",
                         "instances": [], "joints": [], "issues": [],
                         "bbox_min": None, "bbox_max": None},
            "parts": [{"file": "/m/plate.FCStd", "document": "plate",
                       "sketches": [], "issues": [],
                       "bodies": [{"label": "Body", "object": "Body",
                                   "type": "PartDesign::Body", "solids": 1,
                                   "faces": 6, "volume_mm3": 12000.0,
                                   "area_mm2": 0.0,
                                   "bbox_min": [-30, -20, 0],
                                   "bbox_max": [30, 20, 5],
                                   "bbox_size": [60, 40, 5],
                                   "material": None}]}]}


def build(**part_kw):
    out = Path(tempfile.mkdtemp())
    apath = out / "a.json"
    common.write_json(apath, analysis())
    m = manifest(apath, **part_kw)
    proj = {"01:front": front_view()}
    ctx, _replaced, lay = draw.build_part_sheet(m, m["parts"][0], proj)
    return m, ctx, lay


class SymbolTest(unittest.TestCase):

    def test_the_three_bar_symbol_exists(self):
        self.assertIn("symmetry", mw._FCF_SYMBOLS)

    def test_the_middle_bar_is_the_long_one(self):
        recs = mw._FCF_SYMBOLS["symmetry"](0.0, 0.0, 10.0, mw.P)
        lens = []
        for r in recs:
            n = [float(v) for v in r.split()[1:5]]
            lens.append((abs(n[2] - n[0]), (n[1] + n[3]) / 2))
        lens.sort(key=lambda t: -t[0])
        self.assertAlmostEqual(lens[0][1], 5.0)      # the longest is level
        self.assertEqual(len(recs), 3)

    def test_the_lock_refuses_a_symbol_the_sheet_cannot_draw(self):
        self.assertIsNone(mf.frame_symbol_problem("symmetry"))
        self.assertIn("bad frame symbol",
                      mf.frame_symbol_problem("straightness") or "")


class TargetFormTest(unittest.TestCase):

    def test_a_width_target_reads_like_a_radius_one(self):
        self.assertEqual(draw._target_width("slot_w10"), (10.0, None))
        self.assertEqual(draw._target_width("slot_w6.35@slot"),
                         (6.35, "slot"))
        self.assertEqual(draw._target_width("bore_r4"), (None, None))

    def test_the_lock_takes_it_for_a_datum_and_for_a_frame(self):
        self.assertIsNone(mf.datum_target_problem("plate_w60"))
        self.assertIsNone(mf.frame_target_problem("slot_w10"))

    def test_and_still_refuses_nonsense(self):
        self.assertTrue(mf.datum_target_problem("plate_wide"))
        self.assertTrue(mf.frame_target_problem("slot_w0"))


class ResolveTest(unittest.TestCase):

    def anchors(self):
        return [draw.width_anchor("front", SLOT, (0, 0, 1, 1), None,
                                  cid="slot", at=(0.0, 20.0)),
                draw.width_anchor("front", PLATE_W, (2, 2, 3, 3), None,
                                  cid="plate", at=(0.0, -20.0)),
                draw.feature_anchor("front", 4.0, (5, 5, 6, 6))]

    def test_a_width_target_finds_its_own_dimension(self):
        anc, bad = draw.resolve_width_anchor(self.anchors(), "front",
                                             "slot_w10")
        self.assertIsNone(bad)
        self.assertEqual(anc["id"], "slot")

    def test_a_radius_target_still_finds_its_callout(self):
        anc, bad = draw.resolve_feature_anchor(self.anchors(), "front",
                                               "bore_r4")
        self.assertIsNone(bad)
        self.assertEqual(anc["r"], 4.0)

    def test_a_width_nothing_dimensions_fails_with_the_reason(self):
        anc, bad = draw.resolve_width_anchor(self.anchors(), "front",
                                             "slot_w12")
        self.assertIsNone(anc)
        self.assertIn("no dimension of that width", bad)

    def test_two_of_one_width_need_a_selector(self):
        twins = self.anchors() + [
            draw.width_anchor("front", SLOT, (9, 9, 10, 10), None,
                              cid="other", at=(20.0, 20.0))]
        anc, bad = draw.resolve_width_anchor(twins, "front", "slot_w10")
        self.assertIsNone(anc)
        self.assertIn("say which", bad)
        anc, bad = draw.resolve_width_anchor(twins, "front",
                                             "slot_w10@other")
        self.assertIsNone(bad)
        self.assertEqual(anc["id"], "other")


class DatumOnDimLineTest(unittest.TestCase):
    """ISO 1101: in line with the width's own dimension line."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)
        self.lay = draw.Layout(self.ctx)
        x0, y0, _x1, _y1 = self.lay.area
        self.x, self.y = x0 + 80.0, y0 + 80.0

    def place(self):
        a = (self.x, self.y)
        b = (self.x + 20.0, self.y)
        lp = (self.x + 10.0, self.y + 10.0)
        rect = (self.x + 6.0, self.y + 9.0, self.x + 14.0, self.y + 13.0)
        return draw.datum_on_dim_line(self.ctx, self.lay, "A",
                                      (a, b, lp, "h"), rect), lp

    def test_the_box_stands_on_the_dimension_line(self):
        (recs, rect), lp = self.place()
        self.assertTrue(recs)
        self.assertAlmostEqual((rect[1] + rect[3]) / 2.0, lp[1], places=6)

    def test_and_beyond_its_ends(self):
        (_recs, rect), _lp = self.place()
        self.assertTrue(rect[0] > self.x + 20.0 or rect[2] < self.x)

    def test_it_is_claimed_like_every_other_annotation(self):
        (_recs, rect), _lp = self.place()
        self.assertTrue(self.lay.collides(rect))


class SheetTest(unittest.TestCase):
    """The whole sheet: the frame on the slot, the datum on the plate."""

    def test_it_draws(self):
        _m, _ctx, lay = build()
        self.assertEqual(lay["unresolved"], [])

    def test_the_frame_and_its_datum_are_on_the_sheet(self):
        m, ctx, _lay = build()
        text = ctx.render()
        printed = verify.printed_texts(text)
        self.assertIn("0.1", printed)        # the tolerance
        self.assertIn("A", printed)          # the datum letter and its ref
        self.assertGreaterEqual(printed.count("A"), 2)

    def test_the_value_check_counts_the_tolerance_as_stated(self):
        m, ctx, _lay = build()
        found = verify.check_sheet(m, m["parts"][0], ctx.render(),
                                   dims=[{"label": "10"}, {"label": "60"}])
        self.assertEqual([f for f in found if f["kind"] != "extra"], [])

    def test_a_width_no_dimension_carries_fails_the_sheet(self):
        _m, _ctx, lay = build(
            gdt={"datums": [{"label": "A", "view": "front",
                             "target": "plate_w60"}],
                 "frames": [{"symbol": "symmetry", "view": "front",
                             "target": "slot_w12", "tol": "0.1",
                             "refs": ["A"]}]})
        self.assertTrue(any("slot_w12" in u for u in lay["unresolved"]))


class LockTest(unittest.TestCase):

    def part(self, **kw):
        p = {"location_dims": [dict(sp) for sp in LOC_DIMS],
             "gdt": {"datums": [dict(d) for d in GDT["datums"]],
                     "frames": [dict(f) for f in GDT["frames"]]}}
        p.update(kw)
        return p

    def test_the_good_sheet_locks(self):
        self.assertEqual(mf.gdt_problems(self.part(), "p"), [])

    def test_a_width_the_sheet_does_not_dimension_is_refused(self):
        p = self.part()
        p["gdt"]["frames"][0]["target"] = "slot_w12"
        bad = mf.gdt_problems(p, "p")
        self.assertTrue(any("no location dim" in b for b in bad))

    def test_a_reference_dimension_cannot_carry_a_datum(self):
        # a bracketed value is held by nothing (issue #37)
        p = self.part()
        p["location_dims"][1]["ref"] = True
        bad = mf.gdt_problems(p, "p")
        self.assertTrue(any("plate_w60" in b for b in bad))

    def test_two_dimensions_of_one_width_need_a_selector(self):
        p = self.part()
        p["location_dims"].append(
            {"view": "front", "orient": "h", "side": "top", "id": "second",
             "a": [-SLOT / 2, 0.0], "b": [SLOT / 2, 0.0]})
        bad = mf.gdt_problems(p, "p")
        self.assertTrue(any("say which" in b for b in bad))
        p["gdt"]["frames"][0]["target"] = f"slot_w{SLOT:g}@second"
        self.assertEqual(mf.gdt_problems(p, "p"), [])


if __name__ == "__main__":
    unittest.main()
