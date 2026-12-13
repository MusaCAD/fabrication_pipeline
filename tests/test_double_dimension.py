# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A parent view does not dimension what its detail dimensions (issue #36).

Run with:  python3 -m unittest discover -s tests -v

The real failure: a part sheet with a section and a DETAIL of that
section, enlarging a small bore inside a boss. The bore's size callout is
on the detail, with `suppress_dia_dim` — that is where the feature is
legible — and the section still got the engine's own diameter dim for the
same circle. The feature was dimensioned twice, to two different
precisions ("%%c1.6 THRU" on the detail, "%%c1.60" on the section), and on
a small parent view the automatic label's leader had nowhere to go but
past the detail's own circle and letter: it ran straight through the
letter B. Neither check reported it — the value check found both values
stated, and no check ever tested a leader against text.

The fixture is that shape, down to the two precisions.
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

BOSS, BORE, K = 2.0, 0.8, 5.0
DETAIL = {"enabled": True, "label": "B", "scale": "5:1", "of": "section",
          "center": [0.0, 5.0], "radius": 3.0}


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def front_view():
    return {"visible": [{"t": "circle", "c": [0.0, 0.0], "r": 20.0}],
            "hidden": [], "bounds": [[-20.0, -20.0], [20.0, 20.0]]}


def section_view(twin=False):
    """The cut plate, with the boss and its bore drawn as circles. With
    `twin`, a second bore of the same size OUTSIDE the detail region."""
    loop = [(-20.0, 0.0), (20.0, 0.0), (20.0, 10.0), (-20.0, 10.0)]
    prims = [seg(a, b) for a, b in zip(loop, loop[1:] + loop[:1])]
    prims += [{"t": "circle", "c": [0.0, 5.0], "r": BOSS},
              {"t": "circle", "c": [0.0, 5.0], "r": BORE}]
    if twin:
        prims.append({"t": "circle", "c": [14.0, 5.0], "r": BORE})
    return {"visible": prims, "hidden": [],
            "hatch_groups": [{"outer": [list(p) for p in loop], "holes": []}],
            "bounds": [[-20.0, 0.0], [20.0, 10.0]]}


def manifest(apath, **part_kw):
    part = {"part_id": "01", "file": "/m/plate.FCStd", "description": "PLATE",
            "drg_no": "FX-01", "material": "SS 304", "qty": 1,
            "front_view": "+Z", "scale": "1:1",
            "section": {"enabled": True, "projection": "below",
                        "offset_frac": 0.5, "label": "A"},
            "detail_view": dict(DETAIL),
            "callouts": [{"view": "detail", "circle_r": BORE * K,
                          "text": "%%c1.6 THRU", "suppress_dia_dim": True}],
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
                                   "faces": 6, "volume_mm3": 8000.0,
                                   "area_mm2": 0.0,
                                   "bbox_min": [-20, -20, 0],
                                   "bbox_max": [20, 20, 10],
                                   "bbox_size": [40, 40, 10],
                                   "material": None}]}]}


def build(**part_kw):
    out = Path(tempfile.mkdtemp())
    apath = out / "a.json"
    common.write_json(apath, analysis())
    m = manifest(apath, **part_kw)
    proj = {"01:front": front_view(), "01:section": section_view()}
    ctx, _replaced, lay = draw.build_part_sheet(m, m["parts"][0], proj)
    return ctx, lay


def sizes(ctx):
    """Every diameter value the sheet annotates, however it draws it."""
    out = []
    for e in ctx.entities:
        head, _, rest = e.partition("\n")
        if head.startswith("LEADER") and "%%c" in rest:
            out.append(rest.split("\n")[0])
    return out


class CoveredRadiiTest(unittest.TestCase):
    """Which radii the detail dimensions, in the parent's true mm."""

    def covered(self, twin=False, suppressed=(BORE * K,)):
        parent = section_view(twin)
        job = draw.detail_job(parent, DETAIL, K)
        return draw.detail_covered_radii(parent, job, DETAIL, K, suppressed)

    def test_a_radius_a_detail_callout_names_is_covered(self):
        self.assertIn(BORE, self.covered())

    def test_a_radius_the_detail_dimensions_itself_is_covered(self):
        # the boss carries no callout: the detail's own %%c dim takes it
        self.assertIn(BOSS, self.covered())

    def test_true_millimetres_not_the_enlarged_ones(self):
        self.assertNotIn(BORE * K, self.covered())

    def test_another_of_that_size_outside_the_region_keeps_the_dim(self):
        # four holes of one size with one enlarged are still three holes
        # the parent has to dimension
        self.assertNotIn(BORE, self.covered(twin=True))
        self.assertIn(BOSS, self.covered(twin=True))

    def test_past_the_details_own_dim_budget_nothing_is_covered(self):
        self.assertEqual(
            draw.detail_covered_radii(section_view(),
                                      draw.detail_job(section_view(),
                                                      DETAIL, K),
                                      DETAIL, K, (), limit=0),
            [])


class SheetTest(unittest.TestCase):
    """The sheet the issue was found on."""

    def test_the_bore_is_annotated_once(self):
        ctx, lay = build()
        self.assertEqual(lay["unresolved"], [])
        # the callout's own note wraps, so the leader carries its first
        # line: what matters is that the size is annotated ONCE
        bore = [s for s in sizes(ctx) if s.startswith("%%c1.6")]
        self.assertEqual(bore, ["%%c1.6"])

    def test_the_section_does_not_repeat_the_boss_either(self):
        ctx, _lay = build()
        self.assertEqual([s for s in sizes(ctx) if s == "%%c4"].__len__(), 1)

    def test_the_front_views_own_diameter_is_untouched(self):
        ctx, _lay = build()
        self.assertIn("%%c40", sizes(ctx))


class ManifestSuppressTest(unittest.TestCase):
    """`suppress_radii` per view, for what no detail covers."""

    def test_a_stated_radius_is_not_dimensioned_in_that_view(self):
        ctx, lay = build(detail_view={}, callouts=[],
                         suppress_radii={"section": [BOSS, BORE]})
        self.assertEqual(lay["unresolved"], [])
        self.assertEqual([s for s in sizes(ctx) if s in ("%%c4", "%%c1.60")],
                         [])

    def test_without_it_the_engine_dimensions_them(self):
        ctx, _lay = build(detail_view={}, callouts=[])
        self.assertIn("%%c4", sizes(ctx))
        self.assertIn("%%c1.60", sizes(ctx))


class LockTest(unittest.TestCase):
    """The lock reads the key before the sheet does."""

    def test_a_plain_list_is_the_callouts_form_not_the_parts(self):
        bad = mf.suppress_problems({"suppress_radii": [0.8]}, "p")
        self.assertTrue(bad)
        self.assertIn("map of view", bad[0])

    def test_an_unknown_view_is_named(self):
        bad = mf.suppress_problems({"suppress_radii": {"middle": [0.8]}}, "p")
        self.assertTrue(any("middle" in b for b in bad))

    def test_a_radius_that_is_not_a_number(self):
        bad = mf.suppress_problems({"suppress_radii": {"front": ["big"]}},
                                   "p")
        self.assertTrue(any("millimetres" in b for b in bad))

    def test_the_good_form_passes(self):
        self.assertEqual(
            mf.suppress_problems({"suppress_radii": {"section": [0.8, 2]}},
                                 "p"), [])
        self.assertEqual(mf.suppress_problems({}, "p"), [])


class LeaderThroughTextTest(unittest.TestCase):
    """A leader through a label that names something else."""

    def sheet(self, tip):
        """The detail's letter B at (50, 50), and a diameter leader to a
        knee out at the right — past it, or clear of it."""
        recs = [mw.mtext((50.0, 50.0), "B", 4.0, attach=3, props=mw.P_ANNO),
                mw.leader(tip, (80.0, 55.0), "%%c1.60", 3.0,
                          props=mw.P_ANNO)]
        return "MUSACAD 14\n" + "\n".join(recs) + "\nEND\n"

    def found(self, tip):
        return [f["kind"] for f in
                lc.check_sheet(self.sheet(tip), (0.0, 0.0, 100.0, 100.0))]

    def test_a_leader_through_the_detail_letter_is_reported(self):
        self.assertIn("leader-across-text", self.found((20.0, 45.0)))

    def test_a_leader_that_clears_it_is_not(self):
        self.assertNotIn("leader-across-text", self.found((20.0, 70.0)))

    def test_the_finding_names_the_text(self):
        found = lc.check_sheet(self.sheet((20.0, 45.0)),
                               (0.0, 0.0, 100.0, 100.0))
        what = [f["what"] for f in found
                if f["kind"] == "leader-across-text"][0]
        self.assertIn("'B'", what)
        self.assertIn("%%c1.60", what)

    def test_a_leader_does_not_report_its_own_label(self):
        # the label stands at the knee; it is this leader's own
        recs = [mw.leader((20.0, 20.0), (60.0, 60.0), "%%c1.60", 3.0,
                          props=mw.P_ANNO),
                mw.mtext((61.0, 60.0), "%%c1.60", 3.0, attach=3,
                         props=mw.P_ANNO)]
        text = "MUSACAD 14\n" + "\n".join(recs) + "\nEND\n"
        kinds = [f["kind"] for f in
                 lc.check_sheet(text, (0.0, 0.0, 100.0, 100.0))]
        self.assertNotIn("leader-across-text", kinds)


if __name__ == "__main__":
    unittest.main()
