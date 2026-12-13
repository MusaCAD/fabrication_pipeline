# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Reference (auxiliary) dimensions, in brackets (issue #37).

Run with:  python3 -m unittest discover -s tests -v

A drawing often states a size that other dimensions already define, for
information only: an overall length that is the sum of a chain, a span one
dimension and a radius fix. ISO 129-1 prints it in brackets, "(42)", and
no tolerance applies to it. The pipeline could not say so — a location dim
always printed its plain measured value, and the automatic overall
dimensions could only be switched off all together — so the honest
workaround was to drop the dimension and write "OVERALL SPAN 42 REF." in
the notes.

The brackets come from the dimension STYLE (DIMPOST), so what stands
between them is the measurement itself: a reference value cannot be
faked any more than any other. The test that matters asks the renderer,
through `musa_plot --dump-dims`, which composes the label exactly as the
plot does.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import common  # noqa: E402
import draw  # noqa: E402
import layout_check as lc  # noqa: E402
import manifest as mf  # noqa: E402
import musa_writer as mw  # noqa: E402
import verify  # noqa: E402

SPAN = 42.0


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def front_view():
    loop = [(-21.0, -10.0), (21.0, -10.0), (21.0, 10.0), (-21.0, 10.0)]
    prims = [seg(a, b) for a, b in zip(loop, loop[1:] + loop[:1])]
    return {"visible": prims, "hidden": [],
            "bounds": [[-21.0, -10.0], [21.0, 10.0]]}


def manifest(apath, **part_kw):
    part = {"part_id": "01", "file": "/m/bar.FCStd", "description": "BAR",
            "drg_no": "FX-01", "material": "SS 304", "qty": 1,
            "front_view": "+Z", "scale": "1:1",
            "section": {"enabled": False},
            "location_dims": [
                {"view": "front", "orient": "h", "side": "bottom",
                 "a": [-21.0, -10.0], "b": [21.0, -10.0], "ref": True}],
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
            "parts": [{"file": "/m/bar.FCStd", "document": "bar",
                       "sketches": [], "issues": [],
                       "bodies": [{"label": "Body", "object": "Body",
                                   "type": "PartDesign::Body", "solids": 1,
                                   "faces": 6, "volume_mm3": 8400.0,
                                   "area_mm2": 0.0,
                                   "bbox_min": [-21, -10, 0],
                                   "bbox_max": [21, 10, 10],
                                   "bbox_size": [42, 20, 10],
                                   "material": None}]}]}


def build(**part_kw):
    out = Path(tempfile.mkdtemp())
    apath = out / "a.json"
    common.write_json(apath, analysis())
    m = manifest(apath, **part_kw)
    proj = {"01:front": front_view()}
    ctx, _replaced, lay = draw.build_part_sheet(m, m["parts"][0], proj)
    musa = out / "s.musa"
    musa.write_text(ctx.render())
    return m, ctx, lay, musa


def ref_styles(text):
    """The style indices whose DIMPOST brackets their measurement."""
    return {i for i, post in lc.dim_posts(text).items() if "<>" in post}


class StyleTest(unittest.TestCase):

    def test_dimunits_writes_the_post_field(self):
        rec = mw.dimunits(2, 1.0, draw.REF_POST)
        self.assertEqual(rec.split()[13], "(<>)")
        self.assertEqual(rec.split()[-1], "-")
        self.assertEqual(len(rec.split()), 15)

    def test_no_post_is_the_record_it_always_was(self):
        self.assertEqual(mw.dimunits(2, 0.5).split()[13], "-")

    def test_a_reference_style_is_its_own(self):
        c = _fake_ctx()
        plain = draw.dim_style_index(c)
        ref = draw.dim_style_index(c, post=draw.REF_POST)
        self.assertNotEqual(plain, ref)
        self.assertEqual(draw.dim_style_index(c, post=draw.REF_POST), ref)
        self.assertTrue(any(f"DIMUNITS {ref} " in u and "(<>)" in u
                            for u in c.dimunits))


def _fake_ctx():
    class C:
        t = 1.0

        def mm(self, v):
            return v
    c = C()
    c.dimstyles = draw.sheet_dimstyles(c)
    return c


class SheetTest(unittest.TestCase):

    def test_the_dim_carries_a_bracketing_style(self):
        _m, ctx, lay, musa = build()
        self.assertEqual(lay["unresolved"], [])
        text = musa.read_text()
        styles = ref_styles(text)
        self.assertTrue(styles)
        used = {int(line.split()[8]) for line in text.splitlines()
                if line.startswith("DIM 0 ")}
        self.assertTrue(used & styles)

    def test_a_plain_dim_is_the_dim_it_always_was(self):
        _m, _ctx, _lay, musa = build(
            location_dims=[{"view": "front", "orient": "h",
                            "side": "bottom", "a": [-21.0, -10.0],
                            "b": [21.0, -10.0]}])
        self.assertEqual(ref_styles(musa.read_text()), set())

    def test_the_extent_dims_can_be_reference_one_axis_at_a_time(self):
        _m, _ctx, _lay, musa = build(location_dims=[],
                                     extents_ref=["h"])
        text = musa.read_text()
        self.assertTrue(ref_styles(text))

    def test_extents_ref_can_name_a_view(self):
        self.assertEqual(draw.extents_ref({"section": ["w"]}, "section"),
                         ("w",))
        self.assertEqual(draw.extents_ref({"section": ["w"]}, "front"), ())
        self.assertEqual(draw.extents_ref(["h"], "front"), ("h",))
        self.assertEqual(draw.extents_ref(["h"], "section"), ())
        self.assertEqual(draw.extents_ref(None, "front"), ())


class RendererTest(unittest.TestCase):
    """What MusaCAD itself composes — the only answer that counts."""

    def setUp(self):
        if not common.MUSA_PLOT.exists():
            self.skipTest("plot harness not built (tools/build.sh)")

    def test_the_label_is_the_measurement_in_brackets(self):
        _m, _ctx, _lay, musa = build()
        labels = [d["label"] for d in common.dump_dims(musa)]
        self.assertIn(f"({SPAN:g})", labels)

    def test_and_the_value_check_reads_it_back(self):
        m, _ctx, _lay, musa = build()
        dims = common.dump_dims(musa)
        found = verify.check_sheet(m, m["parts"][0], musa.read_text(),
                                   dims=dims)
        self.assertEqual([f for f in found if "42" in f["what"]], [])


class ValueCheckTest(unittest.TestCase):
    """Brackets are part of the claim, both ways round."""

    def claim_kinds(self, part):
        return {c["kind"] for c in verify.stated_values({}, part)}

    def test_a_reference_dim_is_claimed_as_one(self):
        part = {"location_dims": [{"view": "front", "orient": "h",
                                   "a": [0, 0], "b": [42, 0], "ref": True}]}
        self.assertIn("reference dim", self.claim_kinds(part))

    def check(self, ref, label):
        part = {"location_dims": [{"view": "front", "orient": "h",
                                   "a": [0, 0], "b": [42, 0], "ref": ref}]}
        return verify.check_sheet({}, part, "MUSACAD 14\nEND\n",
                                  dims=[{"label": label}])

    def test_a_bracketed_label_satisfies_a_reference_claim(self):
        self.assertEqual(self.check(True, "(42)"), [])

    def test_a_plain_label_does_not(self):
        found = self.check(True, "42")
        self.assertEqual([f["kind"] for f in found], ["changed"])
        self.assertIn("without its brackets", found[0]["what"])

    def test_a_bracketed_label_does_not_satisfy_a_required_dim(self):
        found = self.check(False, "(42)")
        self.assertEqual([f["kind"] for f in found], ["changed"])
        self.assertIn("reads as a reference value", found[0]["what"])

    def test_a_plain_label_still_satisfies_a_plain_claim(self):
        self.assertEqual(self.check(False, "42"), [])


class LayoutNameTest(unittest.TestCase):

    def test_a_reference_dimension_is_named_as_one(self):
        self.assertEqual(
            lc._dim_name(0, (0.0, 0.0), (42.0, 0.0), 1.0, "(<>)"),
            "the reference dimension (42)")

    def test_an_ordinary_one_is_named_as_it_always_was(self):
        self.assertEqual(lc._dim_name(0, (0.0, 0.0), (42.0, 0.0), 1.0),
                         "the 42 mm dimension")

    def test_the_posts_come_off_the_sheet(self):
        text = ("MUSACAD 14\n" + mw.dimstyle(3.0, 2.5) + "\n"
                + mw.dimunits(0, 1.0, "(<>)") + "\nEND\n")
        self.assertEqual(lc.dim_posts(text), {0: "(<>)"})


class LockTest(unittest.TestCase):

    def test_basic_and_reference_are_exclusive(self):
        bad = mf.reference_problems(
            {"location_dims": [{"a": [0, 0], "b": [42, 0], "ref": True,
                                "basic": True}]}, "p")
        self.assertTrue(any("BASIC or REFERENCE" in b for b in bad))

    def test_ref_must_be_a_flag(self):
        bad = mf.reference_problems(
            {"location_dims": [{"a": [0, 0], "b": [42, 0], "ref": "yes"}]},
            "p")
        self.assertTrue(bad)

    def test_extents_ref_names_an_axis(self):
        self.assertTrue(mf.reference_problems({"extents_ref": ["x"]}, "p"))
        self.assertTrue(mf.reference_problems(
            {"extents_ref": {"middle": ["w"]}}, "p"))
        self.assertEqual(mf.reference_problems({"extents_ref": ["w", "h"]},
                                               "p"), [])
        self.assertEqual(mf.reference_problems({}, "p"), [])


if __name__ == "__main__":
    unittest.main()
