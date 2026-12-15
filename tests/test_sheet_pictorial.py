# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Every sheet of a drawing SET was stamped with the top assembly's
pictorial (issue #52).

Run with:  python3 -m unittest discover -s tests -v

The real set: WQ-SSLXBT-TF07A-00 and five sub-assembly sheets, -22 to
-26. `shaded.py` rendered one assembly job — the manifest's own
`assembly_file` — to shaded/assembly.png, and the sheet builder stamped
that file on every assembly sheet, so the trim stack's sheet showed the
whole float in its corner. The only lever was `"pictorial": false` on
every entry, which is what the locked manifest carries and what the
decision in it says: "none until pipeline issue 52".

Now each assembly sheet is keyed by its own TAG — "assembly" for the
general arrangement, "sub0", "sub1", ... for each `sub_assembly_sheets`
entry — shaded.py renders one job per sheet from the document THAT sheet
draws, and sheets.json names the file the layout reserved room for. A
sheet whose render is missing fails at /export, as a part sheet's does.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import draw  # noqa: E402
import shaded  # noqa: E402

from test_balloon_columns import asm_manifest, long_assembly  # noqa: E402
from test_leader_rules import build as part_sheet  # noqa: E402

CALLOUT = [{"view": "front", "text": "%%c50.8", "circle_r": 25.4,
            "at": [884.0, -25.4]}]


def set_manifest(tmp: Path, n=6):
    """A product with two sub-assembly sheets of its own. Each entry
    names the analysis /analyse wrote for ITS document, as a real set
    does; here they are copies of the general arrangement's."""
    m = asm_manifest(tmp, n=n)
    m["assembly_file"] = str(tmp / "product.FCStd")
    ga = Path(m["_analysis_path"]).read_text()
    entries = []
    for i, (stem, drg, desc) in enumerate(
            (("asm_left", "FX-10", "LEFT GROUP"),
             ("asm_right", "FX-11", "RIGHT GROUP"))):
        ana = tmp / f"a_{stem}.json"
        ana.write_text(ga)
        entries.append({"document": f"{stem}.FCStd", "analysis": str(ana),
                        "drg_no": drg, "description": desc,
                        "scale": "1:10", "front_view": "+Y",
                        "balloons": True, "item": str(i + 1)})
    m["sub_assembly_sheets"] = entries
    return m


# ------------------------------------------------ one render per sheet

class ShadedJobsTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-pictorial-")
        self.m = set_manifest(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_set_has_one_assembly_job_per_sheet(self):
        got = draw.assembly_sheets(self.m)
        self.assertEqual([tag for _s, tag, _d in got],
                         ["assembly", "sub0", "sub1"])

    def test_each_names_the_document_that_sheet_draws(self):
        got = {tag: doc for _s, tag, doc in draw.assembly_sheets(self.m)}
        self.assertTrue(got["sub0"].endswith("asm_left.FCStd"))
        self.assertTrue(got["sub1"].endswith("asm_right.FCStd"))
        self.assertEqual(got["assembly"], self.m["assembly_file"])

    def test_the_stem_is_the_tag_so_no_two_sheets_share_a_render(self):
        stems = [Path(shaded.SHADED_DIR / f"{tag}.png").name
                 for _s, tag, _d in draw.assembly_sheets(self.m)]
        self.assertEqual(len(set(stems)), 3)

    def test_a_manifest_with_no_set_is_the_one_render_it_always_was(self):
        m = asm_manifest(Path(self.tmp.name))
        self.assertEqual([tag for _s, tag, _d in draw.assembly_sheets(m)],
                         ["assembly"])

    def test_a_disabled_sheet_is_not_rendered(self):
        self.m["sub_assembly_sheets"][0]["enabled"] = False
        live = [tag for spec, tag, _d in draw.assembly_sheets(self.m)
                if spec.get("enabled", True)]
        self.assertEqual(live, ["assembly", "sub1"])


class MeshJobsTest(unittest.TestCase):
    """What /shaded is asked to render. One job for the lot is what put
    the whole float on a sub-assembly's sheet."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-pictorial-")
        self.m = set_manifest(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def stems(self, m):
        return [Path(j["out"]).stem for j in shaded.mesh_jobs(m)
                if j["assembly"]]

    def test_a_set_is_one_assembly_job_per_sheet(self):
        self.assertEqual(self.stems(self.m), ["assembly", "sub0", "sub1"])

    def test_each_job_reads_the_document_that_sheet_draws(self):
        got = {Path(j["out"]).stem: Path(j["file"]).name
               for j in shaded.mesh_jobs(self.m) if j["assembly"]}
        self.assertEqual(got["sub0"], "asm_left.FCStd")
        self.assertEqual(got["sub1"], "asm_right.FCStd")
        self.assertEqual(got["assembly"], "product.FCStd")

    def test_a_manifest_with_no_set_renders_only_the_top(self):
        m = asm_manifest(Path(self.tmp.name))
        m["assembly_file"] = self.m["assembly_file"]
        self.assertEqual(self.stems(m), ["assembly"])

    def test_the_parts_are_rendered_exactly_as_before(self):
        got = [Path(j["out"]).stem for j in shaded.mesh_jobs(self.m)
               if not j["assembly"]]
        self.assertEqual(got, [p["part_id"] for p in self.m["parts"]
                               if p.get("sheet", True)])


# ------------------------------------- what the sheet reserves and names

def build(m, tag="assembly", spec=None, n=6):
    key = f"{tag}:front"
    built = draw.build_assembly_sheet(m, {key: long_assembly(n)},
                                      spec, tag)
    return built[0]


class TheSheetStampsItsOwnTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-pictorial-")
        self.m = set_manifest(Path(self.tmp.name))
        draw._ANALYSIS_CACHE.clear()

    def tearDown(self):
        draw._ANALYSIS_CACHE.clear()
        self.tmp.cleanup()

    def test_the_general_arrangement_keeps_the_file_it_always_had(self):
        ctx, _r, _l, _meta = build(self.m)
        self.assertEqual(ctx._stamp_stem, "assembly")
        self.assertEqual(
            draw.stamp_entry(ctx._stamp_stem, ctx._stamp_rect)["stamp"]
            ["png"], "output/work/shaded/assembly.png")

    def test_a_sub_assembly_sheet_names_its_own(self):
        spec = self.m["sub_assembly_sheets"][1]
        ctx, _r, _l, _meta = build(self.m, "sub1", spec)
        self.assertEqual(ctx._stamp_stem, "sub1")
        self.assertEqual(
            draw.stamp_entry(ctx._stamp_stem, ctx._stamp_rect)["stamp"]
            ["png"], "output/work/shaded/sub1.png")

    def test_a_sheet_with_no_pictorial_still_stamps_nothing(self):
        spec = dict(self.m["sub_assembly_sheets"][0], pictorial=False)
        ctx, _r, _l, _meta = build(self.m, "sub0", spec)
        self.assertIsNone(ctx._stamp_rect)
        self.assertEqual(draw.stamp_entry(ctx._stamp_stem,
                                          ctx._stamp_rect), {})


class WhichRenderTheSheetAsksForTest(unittest.TestCase):
    """The stem is not only what sheets.json names. The box is
    letterboxed to the PNG's own aspect, so a sheet that asks for the
    wrong render reserves the wrong room for the picture it carries."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-pictorial-")
        self.m = set_manifest(Path(self.tmp.name))
        draw._ANALYSIS_CACHE.clear()
        self.asked, self._png = [], draw.shaded_png
        draw.shaded_png = lambda stem: (self.asked.append(stem)
                                        or self._png(stem))

    def tearDown(self):
        draw.shaded_png = self._png
        draw._ANALYSIS_CACHE.clear()
        self.tmp.cleanup()

    def test_the_general_arrangement_asks_for_the_top_render(self):
        build(self.m)
        self.assertEqual(set(self.asked), {"assembly"})

    def test_a_sub_assembly_sheet_asks_for_its_own(self):
        build(self.m, "sub1", self.m["sub_assembly_sheets"][1])
        self.assertEqual(set(self.asked), {"sub1"})

    def test_a_part_sheet_asks_for_the_part_it_draws(self):
        part_sheet(CALLOUT)
        self.assertEqual(set(self.asked), {"05"})


if __name__ == "__main__":
    unittest.main()
