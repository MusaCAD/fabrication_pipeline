# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Labels with leaders on a render, and a sheet marking (issue #86).

Run with:  python3 -m unittest discover -s tests -v

A picture for a reader who is not a specialist needs words on it: short
labels with leaders pointing at parts ("BATTERY", "ADAPTER HEAD"), and a
sheet-wide marking such as "CONCEPT - NOT FOR MANUFACTURE".

What is pinned here:

  * a label states its words and what it points at — a 3D point, or a
    part named as a colours entry names one — and the lock refuses one
    that points at nothing, at two things, or at a model the scene has
    not got;
  * the label's words stand on the picture's EMPTY background, clear of
    every part, every other label and every other leader, and its leader
    does not cut through its own words;
  * a label whose anchor the reader cannot see is a FAULT on the
    finished sheet, which /export refuses;
  * the marking is boxed at the top and the value check reads it with
    every label;
  * the picture is an UNDERLAY: painted under the ink, so the labels
    drawn over it are in sight (musa_plot --underlay);
  * with FreeCAD and pyvista: samples/sample_render_labels.py, five
    labels each landing on its own part, clean, and a label at a point
    inside a solid reported.
"""

import shutil
import sys
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "samples"))
sys.path.insert(0, str(ROOT / "tests"))

import common                      # noqa: E402
import draw                        # noqa: E402
import layout_check                # noqa: E402
import render                      # noqa: E402
import verify                      # noqa: E402
from test_render_sheet import write_png, _can_render  # noqa: E402


def scene(**over):
    s = {"caption": "ASSEMBLED",
         "models": [{"id": "A", "document": "a.FCStd"}],
         "labels": [{"text": "POST", "part": "post"},
                    {"text": "CORNER", "at": [0, 0, 0]}]}
    s.update(over)
    return s


def spec(**over):
    s = {"drg_no": "RES-TEST-RLBL", "description": "TEST LABELS",
         "marking": "CONCEPT - NOT FOR MANUFACTURE",
         "scenes": [scene()]}
    s.update(over)
    return s


class TheFormatTest(unittest.TestCase):
    def test_a_label_keeps_its_words_and_its_anchor(self):
        sc = render.scene(scene())
        self.assertEqual(sc["labels"][0], {"text": "POST", "part": "post"})
        self.assertEqual(sc["labels"][1]["at"], [0.0, 0.0, 0.0])

    def test_the_value_check_claims_the_marking_and_every_label(self):
        said = render.claims(render.sheets({"render_sheets": [spec()]})[0])
        for want in ("CONCEPT - NOT FOR MANUFACTURE", "POST", "CORNER"):
            self.assertIn(want, said)


class WhatTheLockRefusesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        (Path(self.tmp.name) / "a.FCStd").write_text("x")
        self.m = {"model_dir": self.tmp.name}

    def tearDown(self):
        self.tmp.cleanup()

    def said(self, sc):
        return " ".join(render.problems(dict(
            self.m, render_sheets=[spec(scenes=[sc])])))

    def test_a_good_one_locks(self):
        self.assertEqual(self.said(scene()), "")

    def test_a_label_pointing_at_nothing(self):
        self.assertIn("points at nothing",
                      self.said(scene(labels=[{"text": "X"}])))

    def test_one_pointing_at_two_things(self):
        self.assertIn("one anchor", self.said(scene(labels=[
            {"text": "X", "at": [0, 0, 0], "part": "post"}])))

    def test_one_with_no_words(self):
        self.assertIn('states no "text"',
                      self.said(scene(labels=[{"part": "post"}])))

    def test_one_naming_a_model_the_scene_has_not_got(self):
        self.assertIn('model "Z"', self.said(scene(labels=[
            {"text": "X", "model": "Z"}])))


# ------------------------------------------------------- the placement

def cam(labels, occupied=(), size=(400, 300), cell=8):
    """A camera record as src/shaded.py writes it, with a picture map
    whose `occupied` cells (row, col) hold a part."""
    rows = []
    for r in range(0, size[1], cell):
        rows.append("".join("1" if (r // cell, c // cell) in occupied
                            else "0" for c in range(0, size[0], cell)))
    return {"size": list(size), "labels": labels,
            "grid": {"cell": cell, "rows": rows}}


class WhereTheWordsStandTest(unittest.TestCase):
    BOX = (20.0, 40.0, 220.0, 190.0)        # 200 x 150 mm

    def setUp(self):
        m = {"parts": []}
        self.ctx = draw.sheet_context(
            m, {"drg_no": "RES-TEST", "paper": None, "scale": "1:1"}, 1, 1)
        self.lay = draw.Layout(self.ctx)

    def place(self, labels, occupied=(), sc_labels=None):
        sc = {"labels": sc_labels or [{"text": lb["text"]} for lb in labels]}
        return draw.render_labels(self.ctx, self.lay, sc,
                                  cam(labels, occupied), self.BOX)

    def test_a_label_lands_its_arrow_on_its_anchor(self):
        recs, faults = self.place([{"text": "POST", "u": 0.5, "v": 0.5,
                                    "visible": True}])
        self.assertEqual(faults, [])
        rec = next(r for r in recs if r.startswith("LEADER"))
        tip = [float(v) for v in rec.split()[1:3]]
        self.assertAlmostEqual(tip[0], 120.0)
        self.assertAlmostEqual(tip[1], 115.0)

    def test_its_words_keep_off_the_parts(self):
        # a part filling the middle third of the picture
        occ = {(r, c) for r in range(13, 25) for c in range(16, 34)}
        recs, faults = self.place([{"text": "POST", "u": 0.5, "v": 0.5,
                                    "visible": True}], occ)
        self.assertEqual(faults, [])
        self.assertEqual(self.lay.faults, [])
        ink = next(i for i, t in self.lay.labels if t == "POST")
        u0 = (ink[0] - self.BOX[0]) / 200.0
        u1 = (ink[2] - self.BOX[0]) / 200.0
        v0 = (ink[1] - self.BOX[1]) / 150.0
        v1 = (ink[3] - self.BOX[1]) / 150.0
        mid = (16 * 8 / 400.0, 34 * 8 / 400.0, 1 - 25 * 8 / 300.0,
               1 - 13 * 8 / 300.0)
        self.assertFalse(u0 < mid[1] and u1 > mid[0]
                         and v0 < mid[3] and v1 > mid[2])

    def test_two_labels_do_not_cross_or_cover_each_other(self):
        recs, faults = self.place([
            {"text": "LEFT PART", "u": 0.4, "v": 0.5, "visible": True},
            {"text": "RIGHT PART", "u": 0.6, "v": 0.5, "visible": True}])
        self.assertEqual(faults, [])
        legs = [tuple(float(v) for v in r.split()[1:5])
                for r in recs if r.startswith("LEADER")]
        (a, b), = [(legs[0], legs[1])]
        self.assertFalse(draw.segs_cross(a[:2], a[2:], b[:2], b[2:]))
        inks = [i for i, t in self.lay.labels
                if t in ("LEFT PART", "RIGHT PART")]
        x = min(inks[0][2], inks[1][2]) - max(inks[0][0], inks[1][0])
        y = min(inks[0][3], inks[1][3]) - max(inks[0][1], inks[1][1])
        self.assertFalse(x > 0 and y > 0)

    def test_a_hidden_anchor_is_a_fault_naming_why(self):
        _recs, faults = self.place([{"text": "INNER", "u": 0.5, "v": 0.5,
                                     "visible": False,
                                     "why": "the point is behind SLEEVE"}])
        self.assertEqual([f["kind"] for f in faults], ["label-anchor-hidden"])
        self.assertIn("SLEEVE", faults[0]["what"])
        self.assertIn("INNER", faults[0]["what"])

    def test_a_picture_with_no_background_left_is_named(self):
        occ = {(r, c) for r in range(0, 38) for c in range(0, 50)}
        _recs, faults = self.place([{"text": "POST", "u": 0.5, "v": 0.5,
                                     "visible": True}], occ)
        self.assertEqual(faults, [])
        self.assertTrue(any("no clear background" in f
                            for f in self.lay.faults))


class APlacedLabelPassesTheCheckTest(unittest.TestCase):
    """Issue #91: the placer had tests of its own which were not the
    finished sheet's, so it stood labels where layout_check then failed
    them. Whatever it places now, the check passes."""

    BOX = (20.0, 80.0, 400.0, 250.0)
    WORDS = ["BATTERY", "ADAPTER HEAD", "CONTACTS MEET PINS AXIALLY",
             "GUARD", "BASE PLATE", "SEAT", "PIN", "CABLE TO TEST SET",
             "CLAMP", "HEATER"]

    def place(self, labels, occupied=()):
        ctx = draw.sheet_context(
            {"parts": []}, {"drg_no": "RES-TEST", "paper": None,
                            "scale": "1:1"}, 1, 1)
        ctx.sheet_area = (0.0, 0.0, 420.0, 297.0)
        lay = draw.Layout(ctx)
        lay.inside = lambda r: True
        recs, faults = draw.render_labels(
            ctx, lay, {"labels": [{"text": lb["text"]} for lb in labels]},
            cam(labels, occupied, size=(760, 340)), self.BOX)
        text = "\n".join(
            ["MUSACAD 14", "UNITS mm", "CURRENT 0", "LTSCALE 1",
             "LAYER 255 255 255 0 25 1 0 0 0", draw.mw.dimstyle(3.0, 2.5)]
            + recs + ["END"]) + "\n"
        found = layout_check.faults(layout_check.check_sheet(
            text, (0.0, 0.0, 420.0, 297.0), 1.0, wires=[], units=[]))
        return recs, faults, found, lay

    def test_two_anchors_close_together_at_the_top(self):
        for du, dv in ((0.02, 0.0), (0.05, 0.0), (0.1, 0.0), (0.0, 0.05),
                       (0.03, 0.03), (0.12, 0.01)):
            with self.subTest(du=du, dv=dv):
                recs, faults, found, _l = self.place([
                    {"text": "ADAPTER HEAD", "u": 0.45, "v": 0.8,
                     "visible": True},
                    {"text": "CLAMP", "u": 0.45 + du, "v": 0.8 + dv,
                     "visible": True}])
                self.assertEqual(faults, [])
                self.assertEqual(found, [])
                self.assertEqual(len(recs), 2)

    def test_crowded_pictures(self):
        """Six to ten labels round a block of parts, forty pictures: none
        fails the check, none is left out, none covers a part."""
        import random
        occ = {(r, c) for r in range(8, 30) for c in range(22, 66)}
        for seed in range(40):
            rnd = random.Random(seed)
            labels = [{"text": self.WORDS[i], "u": rnd.uniform(0.28, 0.7),
                       "v": rnd.uniform(0.3, 0.78), "visible": True}
                      for i in range(rnd.randint(6, 10))]
            with self.subTest(seed=seed):
                recs, faults, found, lay = self.place(labels, occ)
                self.assertEqual([f["what"] for f in found], [])
                self.assertEqual(faults, [])
                self.assertEqual(lay.faults, [])
                self.assertEqual(len(recs), len(labels))

    def test_one_with_no_spot_is_reported_and_not_drawn(self):
        """Words wider than the picture have nowhere to stand: the label
        is reported, and not drawn where the check would fail it."""
        recs, faults, found, _l = self.place([
            {"text": "PIN", "u": 0.5, "v": 0.5, "visible": True},
            {"text": "CONTACT " * 30, "u": 0.3, "v": 0.5,
             "visible": True}])
        self.assertEqual(len(recs), 1)
        self.assertEqual([f["kind"] for f in faults], ["label-unplaced"])
        self.assertEqual(found, [])


class TheSheetTest(unittest.TestCase):
    def test_the_marking_is_boxed_and_its_fault_reaches_the_check(self):
        with TemporaryDirectory() as td:
            d = Path(td)
            m = {"parts": [], "model_dir": td,
                 "render_sheets": [spec(scenes=[scene(labels=[
                     {"text": "INNER", "at": [0, 0, 0]}])])]}
            sp = render.sheets(m)[0]
            geom = draw.render_geometry(m, sp)
            box = geom["boxes"][0][0]
            key = render.stem(sp, 0)
            w, h = render.pixels(box, geom["mm"])
            write_png(d / f"{key}.png", w, h)
            common.write_json(d / f"{key}.camera.json", cam(
                [{"text": "INNER", "u": 0.5, "v": 0.5, "visible": False,
                  "why": "the point is inside SLEEVE"}], size=(w, h)))
            ctx, _r, _lay, meta = draw.build_render_sheet(m, sp, d)
            text = ctx.render()
            self.assertIn("CONCEPT - NOT FOR MANUFACTURE", text)
            self.assertTrue(meta.get("marking"))
            out = d / "s.musa"
            out.write_text(text)
            live, _w, _warn = draw.sheet_layout_check(ctx, out)
            self.assertIn("label-anchor-hidden", {f["kind"] for f in live})
            tpl = [r.content.replace("\\n", "\n")
                   for r in draw.mw.parse_template() if r.kind == "MTEXT"]
            self.assertEqual(verify.check_render(sp, text, tpl), [])

    def test_the_picture_is_an_underlay(self):
        cmd = common.musa_plot_cmd(Path("a.musa"), Path("a.pdf"),
                                   scale=(1, 1), window=(0, 0, 1, 1),
                                   underlays=[("p.png", 1, 2, 3, 4)])
        self.assertIn("--underlay", cmd)
        self.assertNotIn("--stamp", cmd)


@unittest.skipUnless(_can_render(), "needs FreeCAD, pyvista and musa_plot")
class FiveLabelsEndToEndTest(unittest.TestCase):
    """Issue #86's own "done when": five labels, each leader ending on its
    part, both checks clean; and a label whose anchor is hidden behind
    another part reported."""

    @classmethod
    def setUpClass(cls):
        import sample_render_labels as srl
        cls.srl = srl
        cls.tmp = TemporaryDirectory()
        with mock.patch.object(sys, "stdout", StringIO()):
            cls.got = srl.run(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_both_checks_are_clean(self):
        meta = self.got["sheets"]
        self.assertTrue(meta["values_ok"], meta)
        self.assertTrue(meta["layout_ok"], meta["sheets"][0]["layout_faults"])

    def test_every_label_landed_on_a_visible_part(self):
        camj = common.read_json(self.got["render"]
                                / "RES-SAMPLE-RLBL_scene1.camera.json")
        self.assertEqual(len(camj["labels"]), 5)
        self.assertTrue(all(lb["visible"] for lb in camj["labels"]),
                        camj["labels"])

    def test_a_point_inside_the_sleeve_is_reported(self):
        """A point in the middle of the sleeve's wall: in front of it is
        the sleeve itself, so the reader cannot see what it names."""
        with TemporaryDirectory() as td, \
                mock.patch.object(sys, "stdout", StringIO()):
            got = self.srl.run(Path(td), labels=[
                {"text": "BORE WALL", "at": [150 + 17.5, 30, 30]}],
                do_export=False)
        faults = got["sheets"]["sheets"][0]["layout_faults"]
        self.assertIn("label-anchor-hidden", {f["kind"] for f in faults})
        self.assertFalse(got["sheets"]["layout_ok"])


@unittest.skipUnless(_can_render(), "needs FreeCAD, pyvista and musa_plot")
class AnArrowOnASeeThroughPartTest(unittest.TestCase):
    """Issue #91: a guard drawn at 25 % is in plain view, and the arrow
    that shows it going back on was refused as starting on a part "no
    pixel of which is in sight"."""

    def test_it_starts_on_the_guard_and_the_sheet_is_clean(self):
        import sample_render_guard as srg
        with TemporaryDirectory() as td, \
                mock.patch.object(sys, "stdout", StringIO()):
            got = srg.run(Path(td), do_export=False)
            camj = common.read_json(got["render"]
                                    / f"{srg.DRG_NO}_scene1.camera.json")
        sheet = got["sheets"]
        self.assertTrue(sheet["layout_ok"],
                        sheet["sheets"][0]["layout_faults"])
        arrow, = camj["arrows"]
        self.assertTrue(arrow["visible"], arrow)
        # it starts on a pixel of the picture a part stands on, and runs
        # down the sheet, the way the guard goes home
        cell, rows = camj["grid"]["cell"], camj["grid"]["rows"]
        w, h = camj["size"]
        self.assertEqual(rows[int((1 - arrow["v0"]) * h) // cell]
                         [int(arrow["u0"] * w) // cell], "1")
        self.assertLess(arrow["v1"], arrow["v0"])


if __name__ == "__main__":
    unittest.main()
