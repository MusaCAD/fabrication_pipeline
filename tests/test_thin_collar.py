# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A thin ring cut in a local section is ballooned by a dot on its own
wall — issue #98.

A tube pressed into a bore with a shaft inside it, cut across its axis
in a local section at 1:1: its wall is 0.265 mm, its outside is the
bore's own edge and its inside runs 0.005 mm off the shaft's, so no view
draws an edge that is its alone and the only place on the sheet that is
this part and nothing else is its own cut area. cut_area_spots laid its
grid over that ring's 2.2 mm box at 0.55 mm and stepped clean over the
wall, so the balloon fell back to an edge the tube shares and /draw
reported it — with the advice to cut the part with a local section,
which it already was.

The whole sheet, through samples/sample_thin_collar.py: the real model
(samples/make_collar_model.py), the real analysis, projections,
composer and both checks. Needs FreeCAD; skipped without it.
"""

from __future__ import annotations

import io
import math
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))

import common                      # noqa: E402
import draw                        # noqa: E402

SLEEVE_BORE_R, SLEEVE_OUT_R = 0.835, 1.1
WALL_MID = (SLEEVE_BORE_R + SLEEVE_OUT_R) / 2.0


def balloon_leaders(text: str) -> dict:
    """{balloon number: (tip, dimstyle index)} read off the .musa — each
    LEADER is followed by its circle and the MTEXT carrying the number."""
    lines = text.splitlines()
    out = {}
    for i, ln in enumerate(lines):
        if not ln.startswith("LEADER "):
            continue
        f = ln.split()
        tip, style = (float(f[1]), float(f[2])), int(f[6])
        for j in range(i + 1, min(i + 8, len(lines))):
            if lines[j].startswith("MTEXT "):
                num = lines[j + 1].strip()
                if re.fullmatch(r"\d+", num):
                    out[num] = (tip, style)
                break
    return out


@unittest.skipUnless(common.FREECAD_APPIMAGE.exists(),
                     "FreeCAD AppImage not found")
class TheSleeveIsBallooned(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        import sample_thin_collar as sample
        cls.sample = sample
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-collar-")
        with redirect_stdout(io.StringIO()):
            cls.info = sample.build(Path(cls.tmp.name))
        cls.values, cls.live = sample.check(cls.info)
        cls.text = cls.info["musa"].read_text()
        cls.leaders = balloon_leaders(cls.text)
        cls.dot = draw.dot_style_index(cls.info["ctx"])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_engine_reports_nothing(self):
        lay = self.info["layout"]
        self.assertEqual(lay["unresolved"], [])
        self.assertEqual(lay.get("faults") or [], [])

    def test_both_checks_pass(self):
        self.assertEqual(self.values, [])
        self.assertEqual(self.live, [])

    def test_the_sleeve_is_ballooned_in_the_local_section(self):
        self.assertEqual(self.info["report"]["balloons"]["ballooned"],
                         {"01": "front", "02": "local:L1",
                          "03": "local:L1"})

    def test_it_ends_in_a_dot_on_the_middle_of_its_wall(self):
        """The shaft's dot is on the axis (the middle of its own disc),
        so the sleeve's is measured from it."""
        (tip2, style2), (tip3, style3) = self.leaders["2"], self.leaders["3"]
        self.assertEqual(style2, self.dot)
        self.assertEqual(style3, self.dot)
        self.assertAlmostEqual(math.dist(tip2, tip3), WALL_MID, delta=0.03)



@unittest.skipUnless(common.FREECAD_APPIMAGE.exists(),
                     "FreeCAD AppImage not found")
class APlaneThatMissesTheSleeve(unittest.TestCase):
    """The same sheet with the local section's plane in front of the
    housing (the shaft is proud of it by 3 mm, the model runs 16 mm
    deep): the sleeve is not cut, so it has no area of its own. The
    fault says which section missed it and that its depth is the lever,
    not "cut it with a local section", which it already has."""

    @classmethod
    def setUpClass(cls):
        import sample_thin_collar as sample
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-collar-")
        with redirect_stdout(io.StringIO()):
            cls.info = sample.build(Path(cls.tmp.name), depth_frac=0.1)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_fault_names_the_section_and_its_depth(self):
        faults = [f for f in self.info["layout"].get("faults") or []
                  if f.startswith("balloon-2:")]
        self.assertEqual(len(faults), 1, self.info["layout"].get("faults"))
        self.assertIn("the local section L1 does not cut it", faults[0])
        self.assertIn("depth_frac 0.1", faults[0])
        self.assertNotIn("cut it where it is with a local section",
                         faults[0])


if __name__ == "__main__":
    unittest.main()
