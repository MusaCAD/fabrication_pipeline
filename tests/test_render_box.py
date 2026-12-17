# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Issue #90: a render sheet's pictures stand where they print biggest —
the full-width band above the title block, or the column beside it."""

from __future__ import annotations

import sys
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
for d in ("src", "tools", "samples", "tests"):
    sys.path.insert(0, str(ROOT / d))

import common                      # noqa: E402
import draw                        # noqa: E402
import musa_writer as mw           # noqa: E402
import render                      # noqa: E402
import shaded                      # noqa: E402
import widen_template              # noqa: E402
from test_render_sheet import write_png, _can_render  # noqa: E402

TALL = (0.0, 0.0, 0.0, 60.0, 60.0, 300.0)
WIDE = (0.0, 0.0, 0.0, 600.0, 60.0, 60.0)


def sheet(scenes=1, **over):
    s = {"drg_no": "RES-TEST-RBOX", "description": "TEST", "paper": "A3L",
         "title": "HOW IT GOES TOGETHER",
         "fab_notes": ["NOT TO SCALE.", "SEAT THE PIN FIRST."],
         "scenes": [{"caption": f"SCENE {k + 1}",
                     "models": [{"id": "A", "document": "a.FCStd"}],
                     "camera": {"view": "iso"}} for k in range(scenes)]}
    s.update(over)
    return s


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.tpl = cls.dir / "a3l.musa"
        widen_template.widen(ROOT / "templates" / "template.musa", cls.tpl,
                             "A3", "landscape")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def manifest(self, **over):
        return {"parts": [], "model_dir": str(self.dir),
                "templates": {"A3L": str(self.tpl)},
                "render_sheets": [sheet(**over)]}

    def spec(self, m):
        return render.sheets(m)[0]

    def places(self, **over):
        m = self.manifest(**over)
        return self.spec(m), draw.render_places(m, self.spec(m))


class WhereItPrintsBiggestTest(Fixture):
    def test_a_tall_scene_takes_the_column(self):
        spec, places = self.places()
        self.assertEqual(set(places), {"band", "column"})
        self.assertEqual(render.best_box(spec, [TALL], places), "column")
        band, col = (render.printed_scale(spec["scenes"][0], TALL,
                                          places[p]["boxes"][0][0])
                     for p in ("band", "column"))
        self.assertGreater(col / band, 1.5)

    def test_a_wide_scene_keeps_the_band(self):
        spec, places = self.places()
        spec["scenes"][0]["camera"] = render.camera({"view": "front"})
        self.assertEqual(render.best_box(spec, [WIDE], places), "band")

    def test_several_scenes_are_weighed_together(self):
        spec, places = self.places(scenes=3)
        for sc in spec["scenes"]:
            sc["camera"] = render.camera({"view": "front"})
        self.assertEqual(render.best_box(spec, [WIDE] * 3, places), "band")
        thin = (0.0, 0.0, 0.0, 20.0, 20.0, 300.0)
        self.assertEqual(render.best_box(spec, [thin] * 3, places),
                         "column")

    def test_the_column_stands_clear_of_the_title_block(self):
        m = self.manifest()
        ctx = draw.sheet_context(m, dict(self.spec(m), scale="1:1"), 1, 1)
        _spec, places = self.places()
        box = places["column"]["boxes"][0][0]
        for _n, b in ctx.blocks:
            self.assertLess(box[2], b[0])
        self.assertGreater(box[3] - box[1],
                           1.4 * (places["band"]["boxes"][0][0][3]
                                  - places["band"]["boxes"][0][0][1]))

    def test_an_a4_portrait_sheet_has_only_the_band(self):
        m = {"parts": [], "model_dir": str(self.dir),
             "render_sheets": [sheet(paper=None)]}
        self.assertEqual(set(draw.render_places(m, self.spec(m))), {"band"})

    def test_a_title_too_wide_for_the_column_keeps_the_band(self):
        _spec, places = self.places(title="A TITLE " * 12)
        self.assertEqual(set(places), {"band"})


class TheSheetFollowsThePictureTest(Fixture):
    """/draw does not choose: it lays the sheet out round the boxes the
    pictures were rendered for."""

    def build(self, m, place, said=True):
        spec = self.spec(m)
        geom = draw.render_geometry(m, spec, place)
        key = render.stem(spec, 0)
        w, h = render.pixels(geom["boxes"][0][0], geom["mm"])
        write_png(self.dir / f"{key}.png", w, h)
        cam = {"size": [w, h]}
        if said:
            cam["box"] = place
        common.write_json(self.dir / f"{key}.camera.json", cam)
        return draw.build_render_sheet(m, spec, self.dir), geom

    def test_the_column_with_the_notes_over_the_title_block(self):
        (ctx, _r, lay, meta), geom = self.build(self.manifest(), "column")
        self.assertEqual(meta["box"], "column")
        self.assertEqual(lay["unresolved"], [])
        box = geom["boxes"][0][0]
        notes = [r for r in ctx.entities if "SEAT THE PIN" in r]
        self.assertEqual(len(notes), 1)
        self.assertGreater(float(notes[0].split()[1]), box[2])
        out = self.dir / "s.musa"
        out.write_text(ctx.render())
        live, _w, _warn = draw.sheet_layout_check(ctx, out)
        self.assertEqual(live, [])

    def test_a_picture_made_before_this_is_the_bands(self):
        (_c, _r, _l, meta), _g = self.build(self.manifest(), "band",
                                            said=False)
        self.assertEqual(meta["box"], "band")

    def test_the_manifest_has_the_last_word(self):
        m = self.manifest(box="column")
        self.assertEqual(set(draw.render_places(m, self.spec(m))),
                         {"column"})
        (_c, _r, _l, meta), _g = self.build(m, "column", said=False)
        self.assertEqual(meta["box"], "column")

    def test_a_column_the_paper_has_not_got_is_refused(self):
        m = {"parts": [], "model_dir": str(self.dir),
             "render_sheets": [sheet(paper=None, box="column")]}
        err = StringIO()
        with mock.patch.object(sys, "stderr", err), \
                self.assertRaises(SystemExit):
            draw.render_geometry(m, self.spec(m))
        self.assertIn("border to border", err.getvalue())

    def test_the_lock_refuses_an_unknown_box(self):
        (self.dir / "a.FCStd").write_text("x")
        said = " ".join(render.problems(self.manifest(box="side")))
        self.assertIn("'side'", said)
        self.assertEqual(render.problems(self.manifest(box="band")), [])


class TheRenderStepChoosesTest(Fixture):
    """From the bounds of the meshes as the picture SHOWS them: a part
    moved by an exploded view counts where it stands."""

    def test_an_exploded_stack_is_tall_only_once_exploded(self):
        flat = {"label": "CAP", "path": "CAP", "file": "cap.FCStd",
                "model": "A", "bbox": [0, 0, 0, 300, 60, 30]}
        base = dict(flat, label="BASE", path="BASE", file="base.FCStd")
        for explode, want in (([], "band"),
                              ([{"instance": "CAP",
                                 "offset": [0, 0, 900]}], "column")):
            with self.subTest(explode=bool(explode)):
                m = self.manifest()
                m["render_sheets"][0]["scenes"][0].update(
                    explode=explode, camera={"view": "front"})
                jobs = shaded.scene_jobs(m, self.dir)
                common.write_json(self.dir / f"{jobs[0]['key']}.json",
                                  {"instances": [base, flat]})
                places = shaded.choose_places(m, jobs, self.dir)
                self.assertEqual(places, {0: want})
                job, = shaded.scene_jobs(m, self.dir, places)
                self.assertEqual(job["box"], want)


@unittest.skipUnless(_can_render(), "needs FreeCAD, pyvista and musa_plot")
class EndToEndTest(unittest.TestCase):
    def test_the_sample_goes_to_the_column_and_prints_larger(self):
        import sample_render_column as src_
        with TemporaryDirectory() as td, \
                mock.patch.object(sys, "stdout", StringIO()):
            got = src_.run(Path(td), do_export=False)
            size = src_.printed(Path(td), got)
            self.assertTrue(got["sheets"]["layout_ok"],
                            got["sheets"]["sheets"][0]["layout_faults"])
            self.assertTrue(got["sheets"]["values_ok"])
        self.assertGreater(size["column"], 1.5 * size["band"])


if __name__ == "__main__":
    unittest.main()
