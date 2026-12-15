# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A tolerance on the dimension line (issue #41).

Run with:  python3 -m unittest discover -s tests -v

A location dimension printed its measured value and nothing else, so a
toleranced length — a groove width 3.6 +0.2/0, a step height 0.28 +0.03/0,
a position 16.25 ±0.05 — had to be written in a leader note instead, away
from the extension lines that show what is measured. On a small step that
is exactly the wrong place for it: the reader sees a dimension 0.28 with
no tolerance and a note somewhere else carrying the deviation.

The tolerance is the dimension STYLE's DIMPOST, as the reference
brackets are (issue #37), so what stands in front of it is the measured
def-point distance and nothing else. The test that matters asks the
renderer, through `musa_plot --dump-dims`, which composes the label
exactly as the plot does.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
import draw  # noqa: E402
import layout_check as lc  # noqa: E402
import manifest as mf  # noqa: E402
import musa_writer as mw  # noqa: E402
import verify  # noqa: E402

from test_reference_dims import SPAN, build  # noqa: E402

TOL = "+0.2/0"
SPAN_DIM = {"view": "front", "orient": "h", "side": "bottom",
            "a": [-21.0, -10.0], "b": [21.0, -10.0]}


class TolTextTest(unittest.TestCase):
    """What the manifest may write, and what it prints."""

    def test_deviations_are_printed_as_they_stand(self):
        self.assertEqual(draw.tol_text("+0.2/0"), "+0.2/0")
        self.assertEqual(draw.tol_text(" +0.03/0 "), "+0.03/0")

    def test_a_symmetrical_tolerance_gets_its_sign(self):
        self.assertEqual(draw.tol_text(0.05, True), "%%p0.05")
        self.assertEqual(draw.tol_text("0.05", True), "%%p0.05")

    def test_one_already_written_out_is_left_alone(self):
        self.assertEqual(draw.tol_text("%%p0.05", True), "%%p0.05")

    def test_nothing_stated_is_nothing_printed(self):
        for v in (None, "", "  "):
            self.assertEqual(draw.tol_text(v), "")
        self.assertEqual(draw.dim_tol_text({}), "")
        self.assertEqual(draw.dim_tol_post(""), "")

    def test_a_dim_reads_either_key(self):
        self.assertEqual(draw.dim_tol_text({"tol": TOL}), TOL)
        self.assertEqual(draw.dim_tol_text({"tol_sym": 0.05}), "%%p0.05")

    def test_the_post_puts_it_after_the_measurement(self):
        self.assertEqual(draw.dim_tol_post(TOL), f"<> {TOL}")


class ExtentsTolTest(unittest.TestCase):
    """The same, per axis, for a view's automatic overall dimensions."""

    def test_a_map_of_axes_means_the_front_view(self):
        src = {"extents_tol": {"w": TOL}}
        self.assertEqual(draw.extents_tols(src, "front"), {"w": TOL})
        self.assertEqual(draw.extents_tols(src, "section"), {})

    def test_a_map_of_views_names_them(self):
        src = {"extents_tol": {"section": {"h": TOL}}}
        self.assertEqual(draw.extents_tols(src, "section"), {"h": TOL})
        self.assertEqual(draw.extents_tols(src, "front"), {})

    def test_the_symmetrical_key_renders_its_sign(self):
        self.assertEqual(
            draw.extents_tols({"extents_tol_sym": {"h": 0.05}}, "front"),
            {"h": "%%p0.05"})

    def test_nothing_stated_is_nothing(self):
        self.assertEqual(draw.extents_tols({}, "front"), {})
        self.assertEqual(draw.extents_tols({"extents_tol": {}}, "front"), {})

    def test_an_assembly_states_it_inside_extent_dims(self):
        spec = draw.extent_dims_spec(
            {"extent_dims": {"view": "section", "tol": {"w": TOL},
                             "tol_sym": {"h": 0.05}}})
        self.assertEqual(spec["tol"], {"w": TOL, "h": "%%p0.05"})

    def test_and_an_ordinary_assembly_sheet_states_none(self):
        self.assertEqual(draw.extent_dims_spec({})["tol"], {})


class StyleTest(unittest.TestCase):
    """The style that carries it."""

    @staticmethod
    def _ctx():
        class C:
            t = 1.0

            def mm(self, v):
                return v
        c = C()
        c.dimstyles = draw.sheet_dimstyles(c)
        return c

    def test_dimunits_carries_the_tolerance_as_the_suffix(self):
        rec = mw.dimunits(2, 1.0, draw.dim_tol_post(TOL))
        # a space is carried as \x1f, which the reader turns back into one
        # (so DIMPOST is ONE token to the parser, and the record stays 15)
        self.assertEqual(rec.split(" ")[13], f"<>\x1f{TOL}")
        self.assertEqual(len(rec.split(" ")), 15)
        self.assertNotIn(" ", rec.split(" ")[13])

    def test_a_toleranced_style_is_its_own_and_is_reused(self):
        c = self._ctx()
        plain = draw.dim_style_index(c)
        tol = draw.dim_style_index(c, post=draw.dim_tol_post(TOL))
        self.assertNotEqual(plain, tol)
        self.assertEqual(draw.dim_style_index(
            c, post=draw.dim_tol_post(TOL)), tol)
        self.assertNotEqual(draw.dim_style_index(c, post=draw.REF_POST), tol)


def tol_styles(text, tol=TOL):
    """The style indices whose DIMPOST prints this tolerance."""
    return {i for i, post in lc.dim_posts(text).items() if tol in post}


class SheetTest(unittest.TestCase):

    def used_styles(self, text):
        return {int(line.split()[8]) for line in text.splitlines()
                if line.startswith("DIM 0 ")}

    def test_the_dim_carries_the_toleranced_style(self):
        _m, _ctx, lay, musa = build(
            location_dims=[dict(SPAN_DIM, tol=TOL)])
        self.assertEqual(lay["unresolved"], [])
        text = musa.read_text()
        styles = tol_styles(text)
        self.assertTrue(styles)
        self.assertTrue(self.used_styles(text) & styles)

    def test_a_plain_dim_is_the_dim_it_always_was(self):
        _m, _ctx, _lay, musa = build(location_dims=[dict(SPAN_DIM)])
        self.assertEqual(tol_styles(musa.read_text()), set())

    def test_the_symmetrical_form_reaches_the_sheet(self):
        _m, _ctx, _lay, musa = build(
            location_dims=[dict(SPAN_DIM, tol_sym=0.05)])
        self.assertTrue(tol_styles(musa.read_text(), "\u00b10.05"))

    def test_an_extent_dim_can_carry_one_axis_at_a_time(self):
        _m, _ctx, _lay, musa = build(location_dims=[],
                                     extents_tol={"h": TOL})
        self.assertTrue(tol_styles(musa.read_text()))

    def claimed(self, prefix, **part_kw):
        """The names of the claims the engine made for those dims — the
        label is in each of them, and the label is the ink it reserves."""
        names = []
        orig = draw.Layout.claim

        def spy(self, r, label, kind="anno"):
            names.append(str(label))
            return orig(self, r, label, kind)
        draw.Layout.claim = spy
        try:
            build(**part_kw)
        finally:
            draw.Layout.claim = orig
        return [n for n in names if n.startswith(prefix)]

    def test_the_engine_reserves_room_for_the_whole_label(self):
        """The label is what the reader sees, so it is what the layout
        has to keep clear: a tolerance left out of it is a dimension
        claiming less ink than it prints."""
        mine = self.claimed("locdim-",
                            location_dims=[dict(SPAN_DIM, tol=TOL)])
        self.assertTrue(mine)
        self.assertTrue(any(TOL in n for n in mine), mine)

    def test_and_room_for_an_extent_dim_s_as_well(self):
        for axis in ("w", "h"):
            with self.subTest(axis=axis):
                mine = self.claimed(f"dim-{axis}-", location_dims=[],
                                    extents_tol={axis: TOL})
                self.assertTrue(mine)
                self.assertTrue(any(TOL in n for n in mine), mine)

    def test_a_reference_dim_s_label_carries_none(self):
        """Belt and braces again: the lock refuses the pair, and a
        bracketed value prints nothing after it — not in the style, and
        not in the ink the engine keeps for it."""
        mine = self.claimed(
            "locdim-", location_dims=[dict(SPAN_DIM, ref=True, tol=TOL)])
        self.assertTrue(mine)
        self.assertFalse([n for n in mine if TOL in n], mine)

    def test_nor_does_a_reference_extent_s(self):
        mine = self.claimed("dim-h-", location_dims=[],
                            extents_ref=["h"], extents_tol={"h": TOL})
        self.assertTrue(mine)
        self.assertFalse([n for n in mine if TOL in n], mine)

    def test_a_reference_dim_prints_no_tolerance_even_if_one_reaches_it(
            self):
        """Belt and braces, as the extents are: the lock refuses the
        pair, and the dimension itself drops the tolerance."""
        _m, _ctx, _lay, musa = build(
            location_dims=[dict(SPAN_DIM, ref=True, tol=TOL)])
        text = musa.read_text()
        self.assertEqual(tol_styles(text), set())
        self.assertTrue({i for i, post in lc.dim_posts(text).items()
                         if post == draw.REF_POST})

    def test_a_reference_extent_carries_no_tolerance(self):
        """Belt and braces: the lock refuses the pair, and dim_extents
        drops the tolerance if one ever reaches it."""
        _m, _ctx, _lay, musa = build(location_dims=[],
                                     extents_ref=["h"],
                                     extents_tol={"h": TOL})
        self.assertEqual(tol_styles(musa.read_text()), set())


class AssemblyExtentTest(unittest.TestCase):
    """An assembly sheet states it inside `extent_dims` (issue #30's key),
    and the overall dimension it draws carries it."""

    def build(self, extent_dims):
        from test_extent_dims import ExtentDimsOnTheSheetTest as E
        ctx, _lay = E.build(extent_dims)
        return ctx.render()

    def used_styles(self, text):
        return {int(line.split()[8]) for line in text.splitlines()
                if line.startswith("DIM 0 ")}

    def test_the_overall_dim_carries_the_toleranced_style(self):
        text = self.build({"view": "front", "which": ["w"],
                           "tol": {"w": TOL}})
        styles = tol_styles(text)
        self.assertTrue(styles)
        self.assertTrue(self.used_styles(text) & styles)

    def test_and_an_axis_it_does_not_name_carries_none(self):
        text = self.build({"view": "front", "which": ["w"],
                           "tol": {"h": TOL}})
        self.assertEqual(tol_styles(text) & self.used_styles(text), set())

    def test_a_sheet_that_states_none_is_the_sheet_it_always_was(self):
        text = self.build({"view": "front", "which": ["w"]})
        self.assertEqual(tol_styles(text), set())


class RendererTest(unittest.TestCase):
    """What MusaCAD itself composes — the only answer that counts."""

    def setUp(self):
        if not common.MUSA_PLOT.exists():
            self.skipTest("plot harness not built (tools/build.sh)")

    def labels(self, **kw):
        _m, _ctx, _lay, musa = build(**kw)
        return [d["label"] for d in common.dump_dims(musa)], musa

    def test_the_label_is_the_measurement_then_the_tolerance(self):
        labels, _musa = self.labels(
            location_dims=[dict(SPAN_DIM, tol=TOL)])
        self.assertIn(f"{SPAN:g} {TOL}", labels)

    def test_and_the_symmetrical_one(self):
        """The manifest and the pipeline spell it "%%p"; what the sheet
        composes is the SIGN, because a style's DIMPOST is not run
        through MusaCAD's code substitution (issue #54)."""
        labels, _musa = self.labels(
            location_dims=[dict(SPAN_DIM, tol_sym=0.05)])
        self.assertIn(f"{SPAN:g} \u00b10.05", labels)
        self.assertNotIn(f"{SPAN:g} %%p0.05", labels)

    def test_the_value_check_reads_it_back_clean(self):
        _m, _ctx, _lay, musa = build(
            location_dims=[dict(SPAN_DIM, tol=TOL)])
        m, part = _m, _m["parts"][0]
        found = verify.check_sheet(m, part, musa.read_text(),
                                   dims=common.dump_dims(musa))
        self.assertEqual([f for f in found if "42" in f["what"]], [], found)


class ValueCheckTest(unittest.TestCase):
    """A toleranced dimension is read as a WHOLE."""

    def claims(self, sp):
        return verify.stated_values({}, {"location_dims": [sp]})

    def test_it_is_claimed_as_one(self):
        c = self.claims(dict(SPAN_DIM, tol=TOL))
        self.assertEqual([x["kind"] for x in c], ["toleranced dim"])
        self.assertEqual(c[0]["tol"], TOL)
        self.assertIn(TOL, c[0]["text"])

    def test_a_reference_dim_carries_none(self):
        c = self.claims(dict(SPAN_DIM, ref=True, tol=TOL))
        self.assertEqual([x["kind"] for x in c], ["reference dim"])

    def check(self, label, tol=TOL):
        part = {"location_dims": [dict(SPAN_DIM, tol=tol)]}
        return verify.check_sheet({}, part, "MUSACAD 14\nEND\n",
                                  dims=[{"label": label}])

    def test_the_value_with_its_tolerance_passes(self):
        self.assertEqual(self.check(f"{SPAN:g} {TOL}"), [])

    def test_the_value_without_it_is_a_changed_finding(self):
        found = self.check(f"{SPAN:g}")
        self.assertEqual([f["kind"] for f in found], ["changed"])
        self.assertIn(TOL, found[0]["what"])
        self.assertIn("nobody has to hold", found[0]["what"])

    def test_the_wrong_value_is_a_changed_one_too(self):
        found = self.check(f"41 {TOL}")
        self.assertEqual([f["kind"] for f in found], ["changed"])

    def test_no_such_dimension_is_missing(self):
        found = self.check("A")
        self.assertEqual([f["kind"] for f in found], ["missing"])

    def test_the_measurement_is_the_label_s_first_word(self):
        """A label is prefix + measurement + suffix, and the suffix
        carries numbers of its own, so the whole string cannot be read
        for the value: "A +42/0" measures nothing."""
        self.assertEqual(verify._lead_value(f"{SPAN:g} {TOL}"), SPAN)
        self.assertEqual(verify._lead_value("%%c42 +0.2/0"), 42.0)
        self.assertEqual(verify._lead_value("(42)"), 42.0)
        self.assertIsNone(verify._lead_value("A +42/0"))
        self.assertIsNone(verify._lead_value("%%c +42/0"))
        self.assertIsNone(verify._lead_value(""))

    def test_a_tolerance_that_happens_to_measure_the_value(self):
        """The value is read off the label's FIRST word, so the numbers
        in the tolerance cannot stand in for it."""
        part = {"location_dims": [dict(SPAN_DIM, tol=f"+{SPAN:g}/0")]}
        found = verify.check_sheet({}, part, "MUSACAD 14\nEND\n",
                                   dims=[{"label": f"3 +{SPAN:g}/0"}])
        self.assertTrue(found)


class LockTest(unittest.TestCase):
    """What /finalise refuses to lock."""

    def problems(self, **part_kw):
        return mf.reference_problems(part_kw, "P01")

    def test_a_plain_tolerance_is_fine(self):
        self.assertEqual(self.problems(
            location_dims=[dict(SPAN_DIM, tol=TOL)]), [])
        self.assertEqual(self.problems(
            location_dims=[dict(SPAN_DIM, tol_sym=0.05)]), [])

    def test_not_two_tolerances_on_one_dimension(self):
        bad = self.problems(
            location_dims=[dict(SPAN_DIM, tol=TOL, tol_sym=0.05)])
        self.assertTrue(any("one tolerance" in p for p in bad), bad)

    def test_not_on_a_reference_value(self):
        bad = self.problems(
            location_dims=[dict(SPAN_DIM, ref=True, tol=TOL)])
        self.assertTrue(any("REFERENCE" in p for p in bad), bad)

    def test_not_on_a_basic_value(self):
        bad = self.problems(
            location_dims=[dict(SPAN_DIM, basic=True, tol=TOL)])
        self.assertTrue(any("BASIC" in p for p in bad), bad)

    def test_it_has_to_be_text_to_print(self):
        bad = self.problems(location_dims=[dict(SPAN_DIM, tol=[0.2])])
        self.assertTrue(any("must be a tolerance" in p for p in bad), bad)

    def test_the_extents_keys_are_checked_too(self):
        self.assertEqual(self.problems(extents_tol={"w": TOL}), [])
        self.assertEqual(self.problems(
            extents_tol={"section": {"h": TOL}}), [])
        self.assertTrue(self.problems(extents_tol=[TOL]))
        self.assertTrue(self.problems(extents_tol={"w": None}))
        self.assertTrue(self.problems(extents_tol={"nose": {"w": TOL}}))
        self.assertTrue(self.problems(extents_tol={"front": {"d": TOL}}))

    def test_an_extent_is_reference_or_toleranced(self):
        bad = self.problems(extents_ref=["h"], extents_tol={"h": TOL})
        self.assertTrue(any("REFERENCE" in p for p in bad), bad)


if __name__ == "__main__":
    unittest.main()
