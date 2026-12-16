# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Text callouts and feature dimensions on an assembly sheet (issue #64).

Run with:  python3 -m unittest discover -s tests -v

A balloon names a PART: a number in a circle, read against the parts
table. Sometimes what has to be named is a FEATURE — "TERMINAL 1", "KEEP
CLEAR", "GASKET FACE" — or sized: a pitch circle, a pin diameter, a
height above a face. Neither could be said on an assembly sheet at all.
`callouts` existed only on part sheets, and an assembly dimensioned its
overall width and height and nothing else.

They are the part sheets' own machinery, so every rule issues #18, #25,
#29, #33 and #61 put into a leader applies here unchanged. What is new
and tested here:

* the sheet's views are named as the balloons name them — "front",
  "section", "detail:<label>", "local:<label>" — and the lock refuses a
  callout or a dim that names anything else, since the engine would drop
  it in silence;
* a location dim may state its own DIMPOST, so a pitch circle is
  dimensioned AS a pitch circle ("%%c<> PCD") and a diameter as a
  diameter — the measurement still coming from the def points, because
  nothing replaces the middle of prefix + measurement + suffix;
* the value check reads that post WITH the value, as it reads a
  tolerance with one: a pitch circle printed as a bare length is a
  different statement;
* the balloon fan keeps OFF the callouts' leaders, which stand between
  the view and the column at a height of their own exactly as the
  cutting plane's sight arrows do (issue #30's rule).

The sheet used end to end is samples/sample_assembly.py's: a flanged
cover, a plan view and a section, three part numbers, four callouts and
four feature dimensions, one of them a pitch circle.
"""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "samples"))

import draw                        # noqa: E402
import layout_check                # noqa: E402
import manifest as manifest_mod    # noqa: E402
import verify                      # noqa: E402


# ------------------------------------------------------------- the post

class WhatTheDimensionSaysItMeasuresTest(unittest.TestCase):
    def test_no_post_is_no_post(self):
        # a plain dimension prints its measurement and nothing else, as
        # it always has
        self.assertEqual(draw.dim_post(), "")
        self.assertEqual(draw.dim_shown("42", ""), "42")

    def test_a_reference_value_is_bracketed(self):
        self.assertEqual(draw.dim_post(None, ref=True), draw.REF_POST)
        self.assertEqual(draw.dim_shown("42", draw.dim_post(ref=True)),
                         "(42)")

    def test_a_tolerance_follows_the_measurement(self):
        post = draw.dim_post(None, tol="+0.2/0")
        self.assertEqual(post, draw.dim_tol_post("+0.2/0"))
        self.assertEqual(draw.dim_shown("3.6", post), "3.6 +0.2/0")

    def test_a_stated_post_carries_the_measurement(self):
        post = draw.dim_post("%%c<> PCD")
        self.assertEqual(draw.dim_shown("96", post), "%%c96 PCD")

    def test_a_tolerance_composes_into_a_stated_post(self):
        # the value and its deviation are held together, whatever the
        # dimension says it measures
        post = draw.dim_post("%%c<>", tol="%%p0.05")
        self.assertEqual(draw.dim_shown("96", post), "%%c96 %%p0.05")

    def test_reference_brackets_compose_into_it_too(self):
        post = draw.dim_post("%%c<> PCD", ref=True)
        self.assertEqual(draw.dim_shown("96", post), "%%c(96) PCD")

    def test_the_lock_wants_the_measurement_mark(self):
        # the value always comes from the def points, so there has to be
        # somewhere for it to go
        said = " ".join(manifest_mod.location_dim_problems(
            {"location_dims": [{"view": "front", "orient": "h",
                                "a": [0.0, 0.0], "b": [10.0, 0.0],
                                "side": "top", "post": "PCD"}]}, "p"))
        self.assertIn("post 'PCD'", said)
        self.assertIn("<>", said)

    def test_the_engine_lays_out_what_prints(self):
        # the label is what has to fit between the extension lines and
        # what names the dim in every report, so the engine works with
        # the composed text, not with the bare measurement
        ctx = draw.sheet_context({"parts": []}, {"drg_no": "D"}, 1, 1)
        ctx.dimstyles = draw.sheet_dimstyles(ctx)
        layout = draw.Layout(ctx)
        job = {"bounds": [[-60.0, -60.0], [60.0, 60.0]], "visible": [],
               "hidden": []}
        off = ((ctx.draw_area[0] + ctx.draw_area[2]) / 2,
               (ctx.draw_area[1] + ctx.draw_area[3]) / 2)
        draw.place_location_dims(
            ctx, layout, [{"view": "front", "orient": "h",
                           "a": [-48.0, 0.0], "b": [48.0, 0.0],
                           "side": "top", "post": "%%c<> PCD"}],
            {"front": job}, {"front": off})
        self.assertEqual(layout.unresolved, [])
        self.assertIn("locdim-⌀96 PCD", [c[4] for c in layout.claims])

    def test_a_good_post_locks(self):
        self.assertEqual(manifest_mod.location_dim_problems(
            {"location_dims": [{"view": "front", "orient": "h",
                                "a": [0.0, 0.0], "b": [10.0, 0.0],
                                "side": "top", "post": "%%c<> PCD"}]},
            "p"), [])


# ------------------------------------------------ what the check reads

class TheValueCheckReadsThePostTest(unittest.TestCase):
    SPEC = {"location_dims": [
        {"view": "front", "orient": "h", "a": [-48.0, 0.0],
         "b": [48.0, 0.0], "side": "top", "post": "%%c<> PCD"}]}

    def claim(self):
        got, = verify._locdim_claims(self.SPEC)
        return got

    def test_it_is_read_as_one_claim(self):
        c = self.claim()
        self.assertEqual(c["kind"], "posted dim")
        self.assertEqual(c["value"], "96")
        self.assertEqual(c["post"], ["⌀", "PCD"])

    def check(self, label):
        return verify.check_sheet({}, {}, "", [{"label": label}],
                                  claims=[self.claim()])

    def test_the_whole_thing_printed_passes(self):
        self.assertEqual(self.check("⌀96 PCD"), [])

    def test_a_pitch_circle_printed_as_a_length_is_reported(self):
        # it reads as the distance between two points, which is not what
        # the manifest said and not what the vendor sets up to
        found = self.check("96")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["kind"], "changed")
        self.assertIn("'⌀'", found[0]["what"])
        self.assertIn("'PCD'", found[0]["what"])

    def test_half_of_it_printed_is_reported(self):
        found = self.check("⌀96")
        self.assertIn("'PCD'", found[0]["what"])
        self.assertNotIn("'⌀'", found[0]["what"])

    def test_the_wrong_measurement_is_reported(self):
        found = self.check("⌀48 PCD")
        self.assertEqual(len(found), 1)
        self.assertIn("⌀96 PCD", found[0]["what"])

    def test_an_assembly_sheet_claims_its_callouts_and_its_dims(self):
        asm = dict(self.SPEC,
                   callouts=[{"view": "section", "text": "GASKET FACE"}])
        got = verify.stated_assembly_values({"parts": []}, asm, rows=[])
        self.assertIn(("callout", "GASKET FACE", "section"),
                      [(c["kind"], c["text"], c["where"]) for c in got])
        self.assertIn("posted dim", [c["kind"] for c in got])


class WhatTheLayoutCheckCallsItTest(unittest.TestCase):
    def name(self, post):
        return layout_check._dim_name(0, (0.0, 0.0), (96.0, 0.0), 1.0, post)

    def test_brackets_mean_a_reference_value_and_nothing_else_does(self):
        self.assertEqual(self.name("(<>)"),
                         "the reference dimension (96)")

    def test_a_toleranced_dimension_is_not_a_reference_one(self):
        # it was called one, which says the vendor need not hold it
        self.assertEqual(self.name("<> +0.2/0"),
                         "the 96 +0.2/0 dimension")

    def test_a_feature_dimension_is_named_by_what_it_measures(self):
        self.assertEqual(self.name("⌀<> PCD"), "the ⌀96 PCD dimension")

    def test_a_plain_dimension_is_named_by_its_value(self):
        self.assertEqual(self.name(""), "the 96 mm dimension")


class TheNearTextGapIsTheGapTest(unittest.TestCase):
    """A rect grown by the clearance in x and in y reaches 1.41 times it
    at the corners, so a leader passing a corner was reported as "1.34 mm
    — closer than the 1.0 mm two marks need", a finding that
    contradicted itself. What the message says is what is measured."""

    def sheet(self, knee_y):
        # one LEADER and one foreign label, in printed millimetres
        return (f"MUSACAD 14\n"
                f"LEADER 2 60.0 {knee_y} 80.0 {knee_y} 1 0 255 255 255 0 0\n"
                "NOTE\n\n"
                "MTEXT 10.0 10.0 0 3 0 1 1 0 1 0 255 255 255 0 0\n"
                "SOMETHING ELSE\n\nEND\n")

    def faults(self, knee_y):
        found = layout_check.check_sheet(self.sheet(knee_y),
                                         (0.0, 0.0, 200.0, 200.0), 1.0)
        return [f for f in layout_check.faults(found)
                if f["kind"] == "leader-near-text"]

    def test_a_reported_gap_is_always_under_the_clearance(self):
        for y in [x / 4.0 for x in range(20, 80)]:
            for f in self.faults(y):
                num = float(f["what"].split(" passes ")[1].split(" mm")[0])
                self.assertLessEqual(
                    num, layout_check.LEADER_TEXT_CLEAR_MM + 1e-9,
                    f"reported {num} mm as closer than "
                    f"{layout_check.LEADER_TEXT_CLEAR_MM} mm")


# -------------------------------------------------------- the whole sheet

class TheFinishedAssemblySheetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sample_assembly
        cls.sample = sample_assembly
        cls.tmp = TemporaryDirectory()
        cls.info = sample_assembly.build(Path(cls.tmp.name))
        cls.text = cls.info["musa"].read_text()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_nothing_was_left_unplaced(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])
        self.assertEqual(self.info["layout"]["faults"], [])

    def test_it_is_one_sheet(self):
        self.assertEqual(self.info["sheets"], 1)

    def test_every_callout_prints(self):
        printed = verify.printed_texts(self.text)
        for co in self.sample.CALLOUTS:
            self.assertIn(co["text"], printed)

    def test_the_balloons_are_still_there(self):
        # a callout names a feature and a balloon names a part: adding
        # the one must not cost the other
        printed = verify.printed_texts(self.text)
        for pno in ("1", "2", "3"):
            self.assertIn(pno, printed)

    def test_the_pitch_circle_reads_as_a_pitch_circle(self):
        import common
        if not common.MUSA_PLOT.exists():
            self.skipTest("plot harness not built")
        labels = [d["label"] for d in common.dump_dims(self.info["musa"])]
        self.assertIn("⌀96 PCD", labels)
        self.assertIn("⌀9", labels)
        self.assertIn("20", labels)
        self.assertIn("12", labels)

    def test_both_checks_find_nothing(self):
        values, faults = self.sample.check(self.info)
        self.assertEqual(values, [], verify.report(values))
        self.assertEqual(faults, [], layout_check.report(faults))

    def test_no_balloon_leader_crosses_a_callout_leader(self):
        # the fan passes a ROW over, as it does for a sight arrow: a
        # callout's leader stands between the view and the column at a
        # height of its own, so every balloon at that row would cross it
        found = layout_check.check_sheet(
            self.text, self.info["sheet_area"], 1.0,
            table_band=self.info["table_band"],
            blocks=self.info["blocks"], furniture=self.info["furniture"])
        crossings = [f for f in layout_check.faults(found)
                     if f["kind"] == "leader-crossing"]
        self.assertEqual(crossings, [], layout_check.report(crossings))


# ------------------------------------------------------------- the lock

class WhatTheLockRefusesTest(unittest.TestCase):
    BASE = {"scale": "1:1", "front_view": "+Z", "drg_no": "D",
            "description": "X", "enabled": True,
            "section": {"enabled": True, "label": "A"},
            "detail_views": [{"label": "B", "scale": "2:1", "of": "front",
                              "center": [0.0, 0.0], "radius": 10.0}]}

    def problems(self, **over):
        m = {"parts": [{"part_id": "01", "file": "/a.FCStd"}]}
        return manifest_mod.assembly_sheet_problems(
            m, dict(self.BASE, **over), "assembly_sheet")

    def test_a_callout_on_a_view_the_sheet_draws_is_fine(self):
        for view in ("front", "section", "detail:B"):
            self.assertEqual(
                self.problems(callouts=[{"view": view, "at": [0.0, 0.0],
                                         "text": "KEEP CLEAR"}]), [],
                f"refused a callout on {view}")

    def test_a_callout_on_a_view_the_sheet_has_not_got(self):
        # the engine would drop it in silence
        said = " ".join(self.problems(
            callouts=[{"view": "local:S", "at": [0.0, 0.0], "text": "X"}]))
        self.assertIn("local:S", said)
        self.assertIn("not a view on this sheet", said)

    def test_a_callout_with_no_text(self):
        said = " ".join(self.problems(
            callouts=[{"view": "front", "at": [0.0, 0.0]}]))
        self.assertIn("states no text", said)

    def test_a_callout_with_no_spot_to_point_at(self):
        said = " ".join(self.problems(
            callouts=[{"view": "front", "text": "X"}]))
        self.assertIn("at = None", said)

    def test_a_feature_dim_on_a_detail_view_is_fine(self):
        self.assertEqual(self.problems(location_dims=[
            {"view": "detail:B", "orient": "h", "a": [0.0, 0.0],
             "b": [4.0, 0.0], "side": "top"}]), [])

    def test_a_feature_dim_on_a_view_the_sheet_has_not_got(self):
        said = " ".join(self.problems(location_dims=[
            {"view": "flat", "orient": "h", "a": [0.0, 0.0],
             "b": [4.0, 0.0], "side": "top"}]))
        self.assertIn("names view 'flat'", said)

    def test_a_feature_dim_still_states_its_side(self):
        # issue #58's rule, on an assembly sheet too
        said = " ".join(self.problems(location_dims=[
            {"view": "front", "orient": "h", "a": [0.0, 0.0],
             "b": [4.0, 0.0]}]))
        self.assertIn("states no side", said)

    def test_a_reference_dim_cannot_carry_a_tolerance_here_either(self):
        said = " ".join(self.problems(location_dims=[
            {"view": "front", "orient": "h", "a": [0.0, 0.0],
             "b": [4.0, 0.0], "side": "top", "ref": True,
             "tol": "+0.2/0"}]))
        self.assertTrue(said, "a reference dim with a tolerance locked")


if __name__ == "__main__":
    unittest.main()
