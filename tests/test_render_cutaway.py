# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Cutaway renders: a sector taken away, chosen parts kept whole
(issue #85).

Run with:  python3 -m unittest discover -s tests -v

A cutaway shows what is inside an assembly: a half or a quarter of it
taken away, so the internal parts and how they meet are seen, while the
rest stays shaded. Parts listed in `not_cut` — pins, screws, shafts —
stay whole, as in a drawn section, and the cut faces are drawn in a
colour of their own.

What is pinned here:

  * the format: one plane (a half) or two (a quarter), each a point and
    a normal pointing at the side taken away, `not_cut` naming parts as
    a colours entry names them, and what the lock refuses;
  * a cut face is drawn in the cut's own colour, solid, whatever its
    part's;
  * with FreeCAD and pyvista: samples/sample_render_cutaway.py — the
    sleeve cut, its cut faces meshed apart and listed as such, the pin
    whole and untouched, both checks clean, and the cut colour on the
    picture.
"""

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
import render                      # noqa: E402
from test_render_sheet import _can_render  # noqa: E402

QUARTER = {"planes": [{"point": [0, 0, 0], "normal": [1, 0, 0]},
                      {"point": [0, 0, 0], "normal": [0, -1, 0]}],
           "not_cut": [{"part": "pin"}]}


def scene(**over):
    s = {"models": [{"id": "T", "document": "a.FCStd"}], "cut": QUARTER}
    s.update(over)
    return s


class TheFormatTest(unittest.TestCase):
    def test_a_cut_is_normalised(self):
        sc = render.scene(scene())
        self.assertEqual(len(sc["cut"]["planes"]), 2)
        self.assertEqual(sc["cut"]["colour"], render.CUT_COLOUR)

    def test_a_scene_with_no_cut_has_none(self):
        self.assertNotIn("cut", render.scene({"models": []}))

    def test_not_cut_keeps_a_part_whole(self):
        sc = render.scene(scene())
        pin = {"path": "PIN", "label": "PIN", "file": "/m/pin.FCStd",
               "model": "T"}
        sleeve = dict(pin, path="SLEEVE", label="SLEEVE",
                      file="/m/sleeve.FCStd")
        self.assertTrue(render.kept_whole(sc, pin))
        self.assertFalse(render.kept_whole(sc, sleeve))

    def test_a_cut_face_is_the_cut_s_own_colour(self):
        sc = render.scene(scene(colours=[{"part": "sleeve",
                                          "colour": "green"}]))
        face = {"path": "SLEEVE", "label": "SLEEVE",
                "file": "sleeve.FCStd", "model": "T", "cut_face": True}
        self.assertEqual(render.look(sc, face),
                         {"colour": render.CUT_COLOUR, "opacity": 1.0})
        self.assertEqual(render.look(sc, dict(face, cut_face=False)),
                         {"colour": render.COLOURS["green"],
                          "opacity": 1.0})

    def test_the_cut_colour_is_not_a_part_colour(self):
        """The one thing that shows where material was taken away must
        not read as one more part."""
        self.assertNotIn(render.CUT_COLOUR, render.COLOURS.values())


class WhatTheLockRefusesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        (Path(self.tmp.name) / "a.FCStd").write_text("x")
        self.m = {"model_dir": self.tmp.name}

    def tearDown(self):
        self.tmp.cleanup()

    def said(self, sc):
        return " ".join(render.problems(dict(self.m, render_sheets=[{
            "drg_no": "R", "description": "R", "scenes": [sc]}])))

    def test_a_good_one_locks(self):
        self.assertEqual(self.said(scene()), "")

    def test_three_planes(self):
        cut = dict(QUARTER, planes=QUARTER["planes"] * 2)
        self.assertIn("one plane", self.said(scene(cut=cut)))

    def test_a_plane_with_no_normal(self):
        cut = {"planes": [{"point": [0, 0, 0], "normal": [0, 0, 0]}]}
        self.assertIn("a point and a normal", self.said(scene(cut=cut)))

    def test_a_not_cut_entry_naming_no_part(self):
        cut = dict(QUARTER, not_cut=[{"colour": "red"}])
        self.assertIn("not_cut entry names no part",
                      self.said(scene(cut=cut)))

    def test_a_cut_colour_it_cannot_draw(self):
        cut = dict(QUARTER, colour="mauve-ish")
        self.assertIn("mauve-ish", self.said(scene(cut=cut)))


@unittest.skipUnless(_can_render(), "needs FreeCAD, pyvista and musa_plot")
class TheCutawayEndToEndTest(unittest.TestCase):
    """Issue #85's own "done when": a turned assembly with a pin inside
    renders with a quarter removed, the pin left whole, and the cut
    faces visibly different from the outer surfaces."""

    @classmethod
    def setUpClass(cls):
        import sample_render_cutaway as src
        cls.tmp = TemporaryDirectory()
        with mock.patch.object(sys, "stdout", StringIO()):
            cls.got = src.run(Path(cls.tmp.name))
        cls.cam = common.read_json(cls.got["render"]
                                   / "RES-SAMPLE-RCUT_scene2.camera.json")
        cls.whole = common.read_json(cls.got["render"]
                                     / "RES-SAMPLE-RCUT_scene1.camera.json")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def by(self, cam, label, cut_face=False):
        return [i for i in cam["instances"] if i["label"] == label
                and bool(i.get("cut_face")) == cut_face]

    def test_both_checks_are_clean(self):
        meta = self.got["sheets"]
        self.assertTrue(meta["values_ok"])
        self.assertTrue(meta["layout_ok"], meta["sheets"][0]["layout_faults"])

    def test_the_sleeve_is_cut_and_its_cut_faces_are_apart(self):
        self.assertEqual(len(self.by(self.cam, "SLEEVE", cut_face=True)), 1)
        (sleeve,) = self.by(self.cam, "SLEEVE")
        self.assertTrue(sleeve.get("cut"))

    def test_the_pin_is_whole_and_untouched(self):
        self.assertEqual(self.by(self.cam, "PIN", cut_face=True), [])
        (pin,) = self.by(self.cam, "PIN")
        (pin0,) = self.by(self.whole, "PIN")
        self.assertFalse(pin.get("cut"))
        for a, b in zip(pin["bbox"], pin0["bbox"]):
            self.assertAlmostEqual(a, b, places=6)

    def test_the_cut_faces_lie_on_the_two_planes(self):
        (face,) = self.by(self.cam, "SLEEVE", cut_face=True)
        x0, y0, _z0, x1, y1, _z1 = face["bbox"]
        # the quarter x > 0, y < 0 is gone: its faces are on x = 0 (y < 0
        # side) and on y = 0 (x > 0 side)
        self.assertAlmostEqual(min(abs(x0), abs(x1)), 0.0, places=6)
        self.assertAlmostEqual(min(abs(y0), abs(y1)), 0.0, places=6)

    def test_the_cut_colour_is_on_the_picture(self):
        import numpy as np
        import pyvista as pv
        img = pv.read(str(self.got["render"] / "RES-SAMPLE-RCUT_scene2.png"))
        rgb = np.asarray(img.point_data[img.point_data.keys()[0]])[:, :3]
        r, g, b = (int(render.CUT_COLOUR[i:i + 2], 16) for i in (1, 3, 5))
        # lit, so not the exact colour: a pale red, the red well above the
        # blue and the green, and not the pin's orange
        near = ((rgb[:, 0] > 150) & (rgb[:, 0] - rgb[:, 2] > 25)
                & (np.abs(rgb[:, 1].astype(int) - rgb[:, 2]) < 25))
        self.assertGreater(int(near.sum()), 2000, (r, g, b))


if __name__ == "__main__":
    unittest.main()
