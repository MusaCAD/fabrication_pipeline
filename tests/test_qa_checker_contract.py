# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""The qa-checker's rules for an assembly sheet — issue #99.

The qa-checker is an agent, and its checks are the words in
.claude/agents/qa-checker.md. Check 15 required every assembly sheet to
be an isometric wireframe captioned "ISOMETRIC VIEW" with SCALE NTS, and
failed any orthographic elevation outright, so a general arrangement
drawn from `front_view` with a section and local sections — which /draw,
the value check and the layout check all pass — was failed for its form
alone. These tests hold the contract: each kind of assembly sheet is
checked against its own rules, and what the pipeline really prints is
what the checker asks for.
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402

AGENT = ROOT / ".claude" / "agents" / "qa-checker.md"


def checks() -> dict:
    """{number: text} for each numbered check of the agent."""
    text = AGENT.read_text()
    body = text.split("## Checks", 1)[1].split("## Verdict", 1)[0]
    parts = re.split(r"(?m)^(\d+)\. ", body)
    return {int(n): t for n, t in zip(parts[1::2], parts[2::2])}


class AssemblySheetCheckTest(unittest.TestCase):

    def setUp(self):
        self.c15 = " ".join(checks()[15].split())

    def test_both_kinds_are_named(self):
        self.assertIn('"view": "iso"', self.c15)
        self.assertIn("`front_view`", self.c15)

    def test_an_orthographic_ga_is_not_failed_for_its_form(self):
        """'An orthographic elevation = FAIL' may stand only as the iso
        kind's rule, never as the sheet's."""
        iso, rest = self.c15.split("b. ", 1)
        self.assertIn("orthographic elevation on such a sheet = FAIL", iso)
        self.assertNotIn("= FAIL;", rest.split("FAIL a sheet")[0]
                         .split("anything else")[0])
        self.assertIn("never a fault on its own", rest)
        self.assertIn("never for being the other kind", rest)

    def test_the_ga_is_checked_against_what_the_manifest_states(self):
        for key in ("section.enabled", "section.projection", "detail_views",
                    "local_sections", "extent_dims", "location_dims",
                    "balloon_in", "not_shown", '"items": "sub_assembly"'):
            self.assertIn(key, self.c15, key)

    def test_a_not_shown_row_reads_as_the_pipeline_prints_it(self):
        self.assertIn(draw.NOT_SHOWN_REMARK, self.c15)

    def test_no_sheet_kind_is_told_its_scale_is_nts(self):
        """An assembly sheet's SCALE field is its manifest scale — the
        iso one included (draw prints `scale_label` only on diagram and
        render sheets) — so check 15 must not ask for NTS."""
        self.assertNotIn("NTS", self.c15)


class CoverageCheckTest(unittest.TestCase):

    def test_a_bought_out_part_is_not_a_missing_sheet(self):
        c3 = " ".join(checks()[3].split())
        self.assertIn('"sheet": false', c3)
        self.assertIn("sheets.json", c3)

    def test_a_diagram_or_render_sheet_may_read_nts(self):
        c4 = " ".join(checks()[4].split())
        self.assertIn('"scale_label": "NTS"', c4)

    def test_the_verdict_lists_every_check(self):
        text = AGENT.read_text()
        verdict = text.split("## Verdict", 1)[1]
        self.assertNotIn("items 1-8", verdict)
        self.assertEqual(sorted(checks()), list(range(1, 19)))


if __name__ == "__main__":
    unittest.main()
