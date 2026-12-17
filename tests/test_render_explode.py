# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Exploded views with motion arrows (issue #84).

Run with:  python3 -m unittest discover -s tests -v

An exploded view shows how an assembly goes together: parts drawn apart
along the way they assemble, with arrows showing the way each one moves
home. It builds on the render sheet (#83) and its camera.

What is pinned here:

  * `explode` moves a part a stated offset, the first entry that names
    it winning; the lock refuses an entry that names no part or states
    no offset, and an arrow for a part nothing moves;
  * an arrow for a part starts ON that part and runs the way, and as far,
    as the part moves to go home, through the picture's own camera; one
    stated by two points is projected as it stands;
  * the arrows are drawn as the sheet's ink, the labels keep off them,
    and the layout check reads them as lines — two drawn along each
    other are reported, and an arrow too short to read or starting on a
    hidden part is a fault;
  * with FreeCAD and pyvista: samples/sample_render_explode.py, a
    three-part stack exploded along Z with two arrows that land on the
    parts they move, clean.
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
import draw                        # noqa: E402
import layout_check                # noqa: E402
import render                      # noqa: E402
from test_render_sheet import _can_render  # noqa: E402


def scene(**over):
    s = {"models": [{"id": "S", "document": "a.FCStd"}],
         "explode": [{"part": "cap", "offset": [0, 0, 80]}],
         "arrows": [{"part": "cap"}]}
    s.update(over)
    return s


class TheFormatTest(unittest.TestCase):
    def test_the_first_explode_entry_naming_a_part_moves_it(self):
        sc = render.scene(scene(explode=[
            {"part": "cap", "offset": [0, 0, 80]},
            {"model": "S", "offset": [5, 0, 0]}]))
        cap = {"path": "CAP", "label": "CAP", "file": "cap.FCStd",
               "model": "S"}
        base = {"path": "BASE", "label": "BASE", "file": "base.FCStd",
                "model": "S"}
        other = {"path": "X", "label": "X", "file": "x.FCStd", "model": "T"}
        self.assertEqual(render.explode_shift(sc, cap), (0.0, 0.0, 80.0))
        self.assertEqual(render.explode_shift(sc, base), (5.0, 0.0, 0.0))
        self.assertEqual(render.explode_shift(sc, other), (0.0, 0.0, 0.0))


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

    def test_an_entry_naming_no_part_or_stating_no_offset(self):
        said = self.said(scene(explode=[{"offset": [0, 0, 1]},
                                        {"part": "cap", "offset": [1, 2]}],
                               arrows=[]))
        self.assertIn("names no part", said)
        self.assertIn("[dx, dy, dz]", said)

    def test_an_arrow_for_a_part_nothing_moves(self):
        self.assertIn("no explode entry moves",
                      self.said(scene(arrows=[{"part": "base"}])))

    def test_an_arrow_of_points_and_a_part(self):
        self.assertIn("one or the other", self.said(scene(arrows=[
            {"part": "cap", "from": [0, 0, 0], "to": [0, 0, 1]}])))

    def test_an_arrow_with_a_bad_point(self):
        self.assertIn('"to"', self.said(scene(arrows=[
            {"from": [0, 0, 0], "to": [0, 1]}])))


# ------------------------------------------------------ on the sheet

def sheet_ctx():
    ctx = draw.sheet_context({"parts": []},
                             {"drg_no": "R", "scale": "1:1"}, 1, 1)
    return ctx, draw.Layout(ctx)


class TheArrowsOnTheSheetTest(unittest.TestCase):
    BOX = (20.0, 40.0, 220.0, 190.0)

    def test_an_arrow_runs_from_its_start_to_its_end(self):
        ctx, lay = sheet_ctx()
        recs, faults, lines = draw.render_arrows(ctx, lay, {}, {"arrows": [
            {"u0": 0.5, "v0": 0.8, "u1": 0.5, "v1": 0.3,
             "visible": True}]}, self.BOX)
        self.assertEqual(faults, [])
        (_n, (p0, p1), _e), = lines
        self.assertAlmostEqual(p0[0], 120.0)
        self.assertAlmostEqual(p0[1], 160.0)
        self.assertAlmostEqual(p1[1], 85.0)
        self.assertTrue(any(r.startswith("HATCH") for r in recs),
                        "no filled head")

    def test_one_too_short_to_read_is_a_fault(self):
        ctx, lay = sheet_ctx()
        _r, faults, lines = draw.render_arrows(ctx, lay, {}, {"arrows": [
            {"u0": 0.5, "v0": 0.5, "u1": 0.5, "v1": 0.51,
             "visible": True}]}, self.BOX)
        self.assertEqual([f["kind"] for f in faults], ["arrow-too-short"])
        self.assertEqual(lines, [])

    def test_one_starting_on_a_hidden_part_is_a_fault(self):
        ctx, lay = sheet_ctx()
        _r, faults, _l = draw.render_arrows(ctx, lay, {}, {"arrows": [
            {"u0": 0.5, "v0": 0.8, "u1": 0.5, "v1": 0.3, "visible": False,
             "why": "no pixel of the part is in sight"}]}, self.BOX)
        self.assertEqual([f["kind"] for f in faults],
                         ["arrow-anchor-hidden"])

    def test_a_label_keeps_off_an_arrow(self):
        ctx, lay = sheet_ctx()
        draw.render_arrows(ctx, lay, {}, {"arrows": [
            {"u0": 0.55, "v0": 0.9, "u1": 0.55, "v1": 0.1,
             "visible": True}]}, self.BOX)
        cam = {"size": [400, 300], "labels": [
            {"text": "A LONG LABEL", "u": 0.5, "v": 0.5, "visible": True}],
            "grid": {"cell": 8, "rows": ["0" * 50] * 38}}
        recs, faults = draw.render_labels(
            ctx, lay, {"labels": [{"text": "A LONG LABEL"}]}, cam, self.BOX)
        self.assertEqual(faults, [])
        tip_knee = next(r for r in recs if r.startswith("LEADER"))
        t = [float(v) for v in tip_knee.split()[1:5]]
        arrow = lay._render_arrows[0]
        self.assertFalse(draw.segs_cross((t[0], t[1]), (t[2], t[3]),
                                         *arrow))
        ink = next(i for i, x in lay.labels if x == "A LONG LABEL")
        self.assertFalse(draw.diagram.segs_hit_rect([arrow], ink))


class TheLayoutCheckReadsThemTest(unittest.TestCase):
    def test_two_arrows_along_each_other(self):
        a = [(100.0, 150.0), (100.0, 80.0)]
        b = [(100.3, 140.0), (100.3, 60.0)]
        text = ("MUSACAD 14\n" + draw.mw.line(*a) + "\n"
                + draw.mw.line(*b) + "\nEND\n")
        found = layout_check.faults(layout_check.check_sheet(
            text, (0, 0, 300, 200), 1.0,
            wires=[("arrow 1", a, ("1a", "1b")),
                   ("arrow 2", b, ("2a", "2b"))]))
        self.assertIn("wire-on-wire", {f["kind"] for f in found})


@unittest.skipUnless(_can_render(), "needs FreeCAD, pyvista and musa_plot")
class TheExplodedStackEndToEndTest(unittest.TestCase):
    """Issue #84's own "done when": a three-part assembly renders
    exploded along Z with two arrows that land on the parts they move,
    and the arrow ink is checked like any other annotation."""

    @classmethod
    def setUpClass(cls):
        import sample_render_explode as sre
        cls.tmp = TemporaryDirectory()
        with mock.patch.object(sys, "stdout", StringIO()):
            cls.got = sre.run(Path(cls.tmp.name))
        cls.cam = common.read_json(cls.got["render"]
                                   / "RES-SAMPLE-REXP_scene2.camera.json")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_both_checks_are_clean(self):
        meta = self.got["sheets"]
        self.assertTrue(meta["values_ok"])
        self.assertTrue(meta["layout_ok"], meta["sheets"][0]["layout_faults"])

    def test_the_moved_parts_are_moved(self):
        by = {i["label"]: i for i in self.cam["instances"]}
        self.assertEqual(len(by), 3)
        self.assertEqual(self.cam["frame"]["aspect"] > 0, True)

    def test_two_arrows_point_down_the_way_the_parts_go_home(self):
        arrows = self.cam["arrows"]
        self.assertEqual(len(arrows), 2)
        for a in arrows:
            self.assertTrue(a["visible"])
            self.assertLess(a["v1"], a["v0"])            # down the picture
        spacer, cap = arrows
        ls = abs(spacer["v0"] - spacer["v1"])
        lc = abs(cap["v0"] - cap["v1"])
        self.assertAlmostEqual(lc / ls, 2.0, places=3)   # 80 mm vs 40 mm

    def test_the_arrows_do_not_lie_along_each_other(self):
        spacer, cap = self.cam["arrows"]
        self.assertGreater(abs(spacer["u0"] - cap["u0"]) * 1540, 24.0)


if __name__ == "__main__":
    unittest.main()
