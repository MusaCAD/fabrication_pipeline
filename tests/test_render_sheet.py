# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A 3D picture as a sheet of its own (issue #83).

Run with:  python3 -m unittest discover -s tests -v

A concept or review package leads with pictures of how an assembly
works, on the same title block and in the same print set as its
drawings. The only render this pipeline made was one grey, fixed-iso
pictorial per document, stamped small in a sheet's corner — no sheet
whose content is a picture, no colour per part, no see-through guard, no
camera to choose and no way to show two assemblies side by side.

What is pinned here:

  * the SCENE FORMAT: models with offsets, a named or stated camera,
    colours and opacity matched by part file, instance or model, first
    match winning, and what the lock refuses;
  * the camera: FreeCAD's own named views, and a parallel frame that
    fits the scene and projects a 3D point to the same place the render
    puts it;
  * the layout: scenes side by side, one height, each render exactly
    the shape of its box;
  * the sheet: title block (SCALE: NTS), title, a frame and a caption
    per picture, the notes — and /draw refusing a picture that is
    missing or stale;
  * /export stamping every picture; and, with FreeCAD and pyvista, the
    whole of it on samples/sample_render.py.
"""

import shutil
import struct
import sys
import unittest
import zlib
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "samples"))

import common                      # noqa: E402
import draw                        # noqa: E402
import layout_check                # noqa: E402
import render                      # noqa: E402
import verify                      # noqa: E402

UNIT = lambda v: v          # noqa: E731


def write_png(path: Path, w: int, h: int) -> None:
    """A white PNG of w x h, stdlib only."""
    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    raw = b"".join(b"\x00" + b"\xff" * (w * 3) for _ in range(h))
    path.write_bytes(b"\x89PNG\r\n\x1a\n"
                     + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2,
                                                  0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw))
                     + chunk(b"IEND", b""))


def spec(**over):
    s = {"drg_no": "RES-TEST-REN", "description": "TEST RENDER",
         "title": "HOW IT GOES TOGETHER",
         "scenes": [{"caption": "ASSEMBLED",
                     "models": [{"id": "A", "document": "a.FCStd"}]},
                    {"caption": "FROM THE FRONT",
                     "models": [{"id": "A", "document": "a.FCStd"}],
                     "camera": {"view": "front"}}],
         "fab_notes": ["PICTURES ARE NOT TO SCALE."]}
    s.update(over)
    return s


# ------------------------------------------------------------ the format

class TheSceneFormatTest(unittest.TestCase):
    def test_a_scene_is_normalised_with_its_defaults(self):
        sc = render.scene({"models": [{"document": "a.FCStd"}]})
        self.assertEqual(sc["models"][0]["id"], "A")
        self.assertEqual(sc["models"][0]["offset"], [0.0, 0.0, 0.0])
        self.assertEqual(sc["camera"]["view"], "iso")
        self.assertEqual(sc["default"]["opacity"], 1.0)

    def test_colours_take_hex_short_hex_and_names(self):
        self.assertEqual(render.colour_hex("#D04A2A"), "#d04a2a")
        self.assertEqual(render.colour_hex("#f80"), "#ff8800")
        self.assertEqual(render.colour_hex("steel"), render.COLOURS["steel"])
        self.assertIsNone(render.colour_hex("purple-ish"))

    def test_a_part_is_matched_by_file_instance_or_model(self):
        inst = {"path": "SUB1/GUARD001", "label": "GUARD",
                "file": "/m/guard.FCStd", "model": "B"}
        self.assertTrue(render.matches({"part": "guard"}, inst))
        self.assertTrue(render.matches({"part": "guard.FCStd"}, inst))
        self.assertTrue(render.matches({"instance": "GUARD"}, inst))
        self.assertTrue(render.matches({"instance": "SUB1/*"}, inst))
        self.assertTrue(render.matches({"model": "B"}, inst))
        self.assertFalse(render.matches({"model": "A"}, inst))
        self.assertTrue(render.matches({"model": "B", "part": "guard"},
                                       inst))
        self.assertFalse(render.matches({"colour": "red"}, inst))

    def test_the_first_match_wins_and_the_default_takes_the_rest(self):
        sc = render.scene({
            "models": [{"document": "a.FCStd"}],
            "default": {"colour": "grey"},
            "colours": [{"part": "guard", "colour": "steel",
                         "opacity": 0.25},
                        {"model": "A", "colour": "red"}]})
        guard = {"path": "G", "label": "G", "file": "guard.FCStd",
                 "model": "A"}
        post = {"path": "P", "label": "P", "file": "post.FCStd",
                "model": "A"}
        other = {"path": "X", "label": "X", "file": "x.FCStd", "model": "B"}
        self.assertEqual(render.look(sc, guard),
                         {"colour": render.COLOURS["steel"],
                          "opacity": 0.25})
        self.assertEqual(render.look(sc, post)["colour"],
                         render.COLOURS["red"])
        self.assertEqual(render.look(sc, other)["colour"],
                         render.COLOURS["grey"])

    def test_a_document_is_read_against_model_dir(self):
        self.assertEqual(render.document_path({"model_dir": "/m"}, "a.FCStd"),
                         Path("/m/a.FCStd"))
        self.assertEqual(render.document_path({"model_dir": "/m"}, "/x.FCStd"),
                         Path("/x.FCStd"))

    def test_a_scene_s_file_stem_names_its_sheet_and_scene(self):
        self.assertEqual(render.stem({"drg_no": "RES-1"}, 0),
                         "RES-1_scene1")
        self.assertEqual(render.stem({"drg_no": "RES-1",
                                      "sheet_of": [2, 3]}, 1),
                         "RES-1_SH2_scene2")


class WhatTheLockRefusesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        (Path(self.tmp.name) / "a.FCStd").write_text("x")
        self.m = {"model_dir": self.tmp.name}

    def tearDown(self):
        self.tmp.cleanup()

    def said(self, *sheets, **m):
        return " ".join(render.problems(dict(self.m, render_sheets=list(
            sheets), **m)))

    def test_a_good_sheet_locks(self):
        self.assertEqual(self.said(spec()), "")

    def test_a_sheet_with_no_scenes(self):
        self.assertIn('no "scenes"', self.said(spec(scenes=[])))

    def test_a_model_that_does_not_exist(self):
        sc = {"models": [{"document": "missing.FCStd"}]}
        self.assertIn("does not exist", self.said(spec(scenes=[sc])))

    def test_an_unknown_view_and_angles_out_of_range(self):
        sc = {"models": [{"document": "a.FCStd"}],
              "camera": {"view": "sideways", "elevation": 120}}
        said = self.said(spec(scenes=[sc]))
        self.assertIn('"view": "sideways"', said)
        self.assertIn('"elevation"', said)

    def test_a_colour_and_an_opacity_it_cannot_draw(self):
        sc = {"models": [{"document": "a.FCStd"}],
              "colours": [{"part": "a", "colour": "purple-ish",
                           "opacity": 1.5}]}
        said = self.said(spec(scenes=[sc]))
        self.assertIn("purple-ish", said)
        self.assertIn("opacity 1.5", said)

    def test_a_colours_entry_that_names_no_part(self):
        sc = {"models": [{"document": "a.FCStd"}],
              "colours": [{"colour": "red"}]}
        self.assertIn("names no part", self.said(spec(scenes=[sc])))

    def test_a_colours_entry_naming_a_model_the_scene_has_not_got(self):
        sc = {"models": [{"document": "a.FCStd"}],
              "colours": [{"model": "Z", "colour": "red"}]}
        self.assertIn('model "Z"', self.said(spec(scenes=[sc])))

    def test_two_drawings_sharing_a_number(self):
        self.assertIn("cannot share a number", self.said(spec(), spec()))

    def test_but_sheets_of_one_drawing_may(self):
        self.assertEqual(self.said(spec(sheet_of=[1, 2]),
                                   spec(sheet_of=[2, 2])), "")

    def test_nor_a_diagram_s_number(self):
        said = self.said(spec(), diagram_sheets=[{"drg_no": "RES-TEST-REN"}])
        self.assertIn("drawing of its own", said)

    def test_the_lock_runs_it(self):
        src = (ROOT / "src" / "manifest.py").read_text()
        self.assertIn("render.problems(m)", src)


# ------------------------------------------------------------ the camera

class TheCameraTest(unittest.TestCase):
    def test_the_named_views_are_freecad_s(self):
        for view, right, up in (("front", (1, 0, 0), (0, 0, 1)),
                                ("right", (0, 1, 0), (0, 0, 1)),
                                ("top", (1, 0, 0), (0, 1, 0)),
                                ("bottom", (1, 0, 0), (0, -1, 0))):
            fr = render.frame(render.camera({"view": view}),
                              (0, 0, 0, 1, 1, 1), 1.0)
            for a, b in zip(fr["right"], right):
                self.assertAlmostEqual(a, b, places=9, msg=view)
            for a, b in zip(fr["up"], up):
                self.assertAlmostEqual(a, b, places=9, msg=view)

    def test_stated_angles_override_the_view(self):
        cam = render.camera({"view": "front", "azimuth": 0})
        self.assertEqual(cam["azimuth"], 0.0)
        self.assertEqual(cam["elevation"], 0.0)

    def test_the_scene_fits_its_picture_with_a_margin(self):
        bounds = (0, 0, 0, 200, 40, 30)
        fr = render.frame(render.camera({"view": "iso"}), bounds, 1.5)
        pts = [render.image_point(fr, (x, y, z)) for x in (0, 200)
               for y in (0, 40) for z in (0, 30)]
        for u, v in pts:
            self.assertTrue(0.0 < u < 1.0 and 0.0 < v < 1.0, (u, v))
        us = [u for u, _v in pts]
        vs = [v for _u, v in pts]
        self.assertAlmostEqual(max(max(us) - min(us), max(vs) - min(vs)),
                               render.FILL, places=6)

    def test_the_centre_falls_in_the_middle(self):
        fr = render.frame(render.camera({"view": "front"}),
                          (0, 0, 0, 100, 10, 50), 2.0)
        u, v = render.image_point(fr, (50, 5, 25))
        self.assertAlmostEqual(u, 0.5)
        self.assertAlmostEqual(v, 0.5)

    def test_zoom_goes_in_closer(self):
        b = (0, 0, 0, 10, 10, 10)
        near = render.frame(render.camera({"zoom": 2.0}), b, 1.0)
        far = render.frame(render.camera({}), b, 1.0)
        self.assertAlmostEqual(near["scale"] * 2.0, far["scale"])


# ------------------------------------------------------------ the layout

class TheLayoutTest(unittest.TestCase):
    AREA = (0.0, 0.0, 400.0, 250.0)

    def test_scenes_stand_side_by_side_at_one_height(self):
        geom, problem = render.layout(spec(), self.AREA, UNIT)
        self.assertIsNone(problem)
        (a, _ca), (b, _cb) = geom["boxes"]
        self.assertAlmostEqual(a[1], b[1])
        self.assertAlmostEqual(a[3], b[3])
        self.assertLess(a[2], b[0])
        self.assertAlmostEqual(a[2] - a[0], b[2] - b[0])

    def test_the_title_and_captions_have_room(self):
        geom, _p = render.layout(spec(), self.AREA, UNIT)
        box, cap = geom["boxes"][0]
        self.assertGreater(geom["title_at"][1], box[3])
        self.assertLess(cap[1], box[1])

    def test_a_render_is_exactly_the_shape_of_its_box(self):
        geom, _p = render.layout(spec(), self.AREA, UNIT)
        box = geom["boxes"][0][0]
        w, h = render.pixels(box, UNIT)
        self.assertAlmostEqual(w / h, (box[2] - box[0]) / (box[3] - box[1]),
                               places=2)

    def test_too_many_scenes_for_the_paper_says_so(self):
        many = spec(scenes=spec()["scenes"] * 12)
        _g, problem = render.layout(many, (0.0, 0.0, 200.0, 120.0), UNIT)
        self.assertIn("bigger paper", problem)


# ------------------------------------------------------------ the sheet

def manifest(tmp):
    return {"parts": [], "model_dir": str(tmp),
            "render_sheets": [spec()]}


class TheSheetTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.m = manifest(self.dir)
        self.spec = render.sheets(self.m)[0]

    def tearDown(self):
        self.tmp.cleanup()

    def pictures(self, size=None):
        geom = draw.render_geometry(self.m, self.spec)
        for k, (box, _c) in enumerate(geom["boxes"]):
            w, h = size or render.pixels(box, geom["mm"])
            write_png(self.dir / f"{render.stem(self.spec, k)}.png", w, h)
        return geom

    def build(self):
        return draw.build_render_sheet(self.m, self.spec, self.dir)

    def dies(self):
        err = StringIO()
        with mock.patch.object(sys, "stderr", err), \
                self.assertRaises(SystemExit):
            self.build()
        return err.getvalue()

    def test_a_picture_not_rendered_is_refused(self):
        self.assertIn("python3 src/shaded.py", self.dies())

    def test_a_stale_picture_is_refused(self):
        self.pictures(size=(100, 100))
        self.assertIn("rendered 100 x 100", self.dies())

    def test_each_picture_is_stamped_in_its_own_box(self):
        geom = self.pictures()
        ctx, _r, lay, meta = self.build()
        self.assertEqual(meta["scenes"], 2)
        for st, (box, _c) in zip(ctx._stamps, geom["boxes"]):
            self.assertEqual(st["rect"], [box[0], box[1], box[2] - box[0],
                                          box[3] - box[1]])
        self.assertEqual(lay["unresolved"], [])

    def test_the_sheet_reads_nts_and_carries_its_words(self):
        self.pictures()
        ctx, _r, _lay, _meta = self.build()
        text = ctx.render()
        printed = verify.printed_texts(text)
        for want in ("HOW IT GOES TOGETHER", "ASSEMBLED", "FROM THE FRONT",
                     "SCALE : NTS", "SHEET 1 OF 1"):
            self.assertTrue(any(want in p for p in printed), want)
        tpl = [r.content.replace("\\n", "\n")
               for r in draw.mw.parse_template() if r.kind == "MTEXT"]
        self.assertEqual(verify.check_render(self.spec, text, tpl), [])

    def test_the_value_check_misses_a_dropped_caption(self):
        self.pictures()
        ctx, _r, _lay, _meta = self.build()
        text = ctx.render().replace("FROM THE FRONT", "FROM THE BACK")
        tpl = [r.content.replace("\\n", "\n")
               for r in draw.mw.parse_template() if r.kind == "MTEXT"]
        found = verify.check_render(self.spec, text, tpl)
        self.assertTrue(any("FROM THE FRONT" in f["what"] for f in found))

    def test_the_layout_check_reads_the_pictures_as_furniture(self):
        self.pictures()
        ctx, _r, _lay, _meta = self.build()
        out = self.dir / "s.musa"
        out.write_text(ctx.render())
        live, _w, _warn = draw.sheet_layout_check(ctx, out)
        self.assertEqual(live, [], layout_check.report(live))


class ExportStampsEveryPictureTest(unittest.TestCase):
    def test_each_stamp_goes_to_the_plot(self):
        import export
        seen = []

        def fake_plot(musa, pdf, *, scale, window, stamp=None, stamps=None,
                      paper="A4", orientation="portrait"):
            seen.extend(stamps or [])
            Path(pdf).write_text("%PDF-1.4\n%%EOF\n")
            return {"mm_per_unit": "1.0", "paper": paper,
                    "raw": f"[musa_plot] ok paper={paper} {orientation}"}

        with TemporaryDirectory() as td:
            d = Path(td)
            (d / "musa").mkdir()
            png = d / "p.png"
            write_png(png, 8, 8)
            f = d / "musa" / "R.musa"
            f.write_text("MUSACAD 14\nEND\n")
            common.write_json(d / "musa" / "sheets.json", {"sheets": [{
                "drg_no": "R", "file": str(f), "description": "R",
                "scale": "1:1", "window": [0, 0, 100, 100],
                "kind": "render",
                "stamps": [{"png": str(png), "rect": [1, 2, 30, 20]},
                           {"png": str(png), "rect": [40, 2, 30, 20]}]}]})
            with mock.patch.object(export, "OUTPUT_MUSA_DIR", d / "musa"), \
                    mock.patch.object(export, "OUTPUT_PDF_DIR", d / "pdf"), \
                    mock.patch.object(export, "run_musa_plot", fake_plot), \
                    mock.patch.object(sys, "stdout", StringIO()):
                export.main()
        self.assertEqual([s[1:] for s in seen], [(1, 2, 30, 20),
                                                 (40, 2, 30, 20)])


# ------------------------------------------------- the whole of it

def _can_render():
    if not (common.FREECAD_APPIMAGE.exists() and common.MUSA_PLOT.exists()
            and shutil.which("pdfinfo")):
        return False
    try:
        import pyvista  # noqa: F401
    except ImportError:
        return False
    return True


@unittest.skipUnless(_can_render(), "needs FreeCAD, pyvista and musa_plot")
class TheSampleEndToEndTest(unittest.TestCase):
    """Issue #83's own "done when": a render sheet of an assembly in its
    colours, from a stated camera, exported to a PDF page with its title
    and carried by the print set."""

    @classmethod
    def setUpClass(cls):
        import sample_render
        cls.tmp = TemporaryDirectory()
        with mock.patch.object(sys, "stdout", StringIO()):
            cls.got = sample_render.run(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_both_checks_are_clean(self):
        self.assertTrue(self.got["sheets"]["values_ok"])
        self.assertTrue(self.got["sheets"]["layout_ok"])

    def test_the_print_set_carries_the_sheet(self):
        names = sorted(p.name for p in self.got["pdf"].glob("*.pdf"))
        self.assertEqual(names, ["RES-SAMPLE-REN.pdf", "print_set.pdf"])

    def test_every_part_is_in_its_own_colour(self):
        import numpy as np
        import pyvista as pv
        img = pv.read(str(self.got["render"] / "RES-SAMPLE-REN_scene1.png"))
        rgb = np.asarray(img.point_data[img.point_data.keys()[0]])[:, :3]
        # the post's red and the base's blue are both on the picture —
        # the base seen THROUGH the guard, which is 25 % opaque
        red = ((rgb[:, 0] > 150) & (rgb[:, 1] < 110) & (rgb[:, 2] < 110))
        blue = ((rgb[:, 2] > 150) & (rgb[:, 0] < 110))
        self.assertGreater(int(red.sum()), 500)
        self.assertGreater(int(blue.sum()), 500)

    def test_the_camera_is_recorded_with_the_picture(self):
        meta = common.read_json(self.got["render"]
                                / "RES-SAMPLE-REN_scene2.camera.json")
        self.assertEqual(len({i["model"] for i in meta["instances"]}), 2)
        self.assertIn("frame", meta)


if __name__ == "__main__":
    unittest.main()
