# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A detail of a section draws no hidden lines (issue #40).

Run with:  python3 -m unittest discover -s tests -v

A section draws its visible edges and its hatch and leaves its hidden
edges out; its DETAIL used to draw them, because detail_job clipped the
parent's `hidden` list whatever the parent was and the composer emitted
it. The detail then showed ink its own parent does not — on the real
sheet a 0.5 mm ring turned on a domed end, enlarged 5:1, had the far
side of its circular edges drawn dashed across the cut face, and read as
an insert sunk into the part.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))

import draw  # noqa: E402
import sample_sheet  # noqa: E402


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def parent_with_hidden() -> dict:
    """A view with one visible edge and one hidden edge, both through the
    middle of the region a detail will be taken from."""
    return {"visible": [seg((-5.0, 0.0), (5.0, 0.0))],
            "hidden": [seg((-5.0, 1.0), (5.0, 1.0))],
            "hatch_groups": [],
            "bounds": [[-5.0, -5.0], [5.0, 5.0]]}


SPEC = {"label": "B", "scale": "2:1", "center": [0.0, 0.0], "radius": 3.0}


class WhichViewsDrawHidden(unittest.TestCase):
    def test_the_projected_views_do(self):
        self.assertTrue(draw.draws_hidden("front"))
        self.assertTrue(draw.draws_hidden("aux"))

    def test_the_section_and_the_flat_pattern_do_not(self):
        self.assertFalse(draw.draws_hidden("section"))
        self.assertFalse(draw.draws_hidden("flat"))


class DetailJobHidden(unittest.TestCase):
    def test_a_detail_of_a_section_carries_no_hidden_primitive(self):
        job = draw.detail_job(parent_with_hidden(),
                              dict(SPEC, of="section"), 2.0)
        self.assertEqual(job["hidden"], [])
        # ... and the visible ink is still there, enlarged
        self.assertEqual(len(job["visible"]), 1)

    def test_a_detail_of_the_front_view_keeps_them(self):
        job = draw.detail_job(parent_with_hidden(),
                              dict(SPEC, of="front"), 2.0)
        self.assertEqual(len(job["hidden"]), 1)

    def test_the_default_parent_is_the_front_view(self):
        job = draw.detail_job(parent_with_hidden(), dict(SPEC), 2.0)
        self.assertEqual(len(job["hidden"]), 1)

    def test_a_detail_of_a_flat_pattern_carries_none(self):
        job = draw.detail_job(parent_with_hidden(),
                              dict(SPEC, of="flat"), 2.0)
        self.assertEqual(job["hidden"], [])


class OnARealSheet(unittest.TestCase):
    """The sample sheet's detail is of its SECTION: no P_HIDDEN inside it.

    The section is given a hidden edge running through the groove the
    detail enlarges, which is exactly the shape of the failure: the
    parent leaves it out and the enlargement drew it."""

    def sheet(self, hidden_in_section):
        import common
        import tempfile
        out = Path(tempfile.mkdtemp())
        apath = out / "a.json"
        common.write_json(apath, sample_sheet.analysis())
        m = sample_sheet.manifest(apath)
        section = sample_sheet.section_view()
        if hidden_in_section:
            # the far side of a turned feature: a line straight across the
            # region the detail enlarges
            section["hidden"] = [seg((26.0, 20.0), (34.0, 20.0))]
        proj = {"01:front": sample_sheet.front_view(),
                "01:section": section}
        ctx, _replaced, lay = draw.build_part_sheet(m,
                                                    m["parts"][0], proj)
        self.assertEqual(lay["unresolved"], [])
        return ctx.render()

    def test_the_section_detail_prints_no_hidden_ink(self):
        with_hidden = self.sheet(True)
        self.assertNotIn(draw.P_HIDDEN, with_hidden)

    def test_and_the_sheet_is_the_sheet_it_was(self):
        # the parent's own hidden list is the only thing that changed, so
        # the sheet must come out byte for byte as it does without it
        self.assertEqual(self.sheet(True), self.sheet(False))


if __name__ == "__main__":
    unittest.main()
