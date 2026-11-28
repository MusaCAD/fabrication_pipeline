# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A part whose blank earns a sheet of its own (issue #35).

Run with:  python3 -m unittest discover -s tests -v

The fixture is the real failure. A folded box carries its hole families in
the developed blank, not in the folded views, and the two views are stacked
on one sheet sharing ONE callout column. At eleven families no arrangement
reads: every spare rung belongs to somebody else, and pushing families into
the notes to make room took the sheet the other way, until its own view
caption had nowhere to go. `"split": "flat"` gives the blank its own sheet
under the same drawing number.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import common  # noqa: E402
import draw  # noqa: E402

W, H, T = 80.0, 55.0, 2.0
BLANK_W, BLANK_H = 100.0, 72.0


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def box(w, h, holes=()):
    loop = [(0, 0), (w, 0), (w, h), (0, h), (0, 0)]
    return {"visible": [seg(a, b) for a, b in zip(loop, loop[1:])]
                       + [{"t": "circle", "c": list(c), "r": r}
                          for c, r in holes],
            "hidden": [], "bounds": [[0, 0], [w, h]]}


def manifest(tmp: Path, **kw):
    analysis = {
        "model_dir": str(tmp), "freecad_version": "1.1.1",
        "assembly": {"file": "", "document": "", "workbench": "none",
                     "instances": [], "joints": [], "issues": [],
                     "part_usage": {}, "bbox_min": None, "bbox_max": None},
        "parts": [{"file": str(tmp / "box.FCStd"), "document": "box",
                   "sketches": [], "issues": [],
                   "bodies": [{"label": "Body", "object": "Body",
                               "type": "PartDesign::Body", "solids": 1,
                               "faces": 6, "volume_mm3": 14000.0,
                               "area_mm2": 0.0, "bbox_min": [0, 0, 0],
                               "bbox_max": [W, H, 20.0],
                               "bbox_size": [W, H, 20.0],
                               "material": "AA5052"}]}]}
    apath = tmp / "analysis.json"
    common.write_json(apath, analysis)
    part = {
        "part_id": "01", "file": str(tmp / "box.FCStd"),
        "description": "FOLDED BOX", "drg_no": "FX-01",
        "material": "AA5052", "qty": 1, "front_view": "+Z", "scale": "1:1",
        "section": {"enabled": False},
        "flat_pattern": {"enabled": True, "object": "box_Flat",
                         "view": "+Z", "thickness_mm": T,
                         "blank_mm": [BLANK_W, BLANK_H],
                         "bends": [{"angle_deg": 90, "radius_mm": 2.0,
                                    "length_mm": 20.0, "invert": False}]},
        "callouts": [
            {"view": "front", "at": [40.0, 27.5],
             "lines": [{"text": "FOLDED, SEE THE FLAT PATTERN"}]},
            {"view": "flat", "at": [20.0, 20.0], "circle_r": 3.0,
             "suppress_dia_dim": True,
             "lines": [{"text": "4 x %%c6.00 THRU"}]},
        ],
        "location_dims": [
            {"view": "flat", "a": [0.0, 20.0], "b": [20.0, 20.0],
             "orient": "h", "side": "bottom"},
        ],
        "fab_notes": ["DEBURR ALL CUT EDGES."],
    }
    part.update(kw)
    m = {"locked": True, "project": "FIXTURE", "drg_no_prefix": "FX",
         "drawn_by": "Er. P. PRANAY", "rev": "00", "model_dir": str(tmp),
         "assembly_file": "", "parts": [part],
         "assembly_sheet": {"enabled": False}, "_analysis_path": str(apath)}
    return m, part


def _overall_spans(text):
    """What the linear dimensions on this sheet measure, so a test can ask
    WHICH part is drawn rather than trusting a caption."""
    out = []
    for l in text.splitlines():
        if l.startswith("DIM 0 "):
            p = l.split()
            out.append(round(max(abs(float(p[2]) - float(p[4])),
                                 abs(float(p[3]) - float(p[5]))), 1))
    return out


def sheets(**kw):
    """Every sheet the part produces, as (suffix, rendered text)."""
    with tempfile.TemporaryDirectory() as tmp:
        m, part = manifest(Path(tmp), **kw)
        proj = {"01:front": box(W, H),
                "01:flat": box(BLANK_W, BLANK_H,
                               holes=[((20.0, 20.0), 3.0),
                                      ((80.0, 20.0), 3.0),
                                      ((20.0, 52.0), 3.0),
                                      ((80.0, 52.0), 3.0)])}
        out = []
        for pv, sfx in draw.part_sheets(part):
            ctx, _r, lay = draw.build_part_sheet(m, pv, proj)
            out.append((sfx, ctx.render(), pv, lay))
        return out


class NoSplitTest(unittest.TestCase):
    def test_a_part_that_does_not_ask_draws_one_sheet(self):
        got = sheets()
        self.assertEqual([s for s, _t, _p, _l in got], [""])
        self.assertNotIn("sheet_of", got[0][2])
        self.assertIn("SHEET 1 OF 1", got[0][1])


class SplitTest(unittest.TestCase):
    def setUp(self):
        self.got = sheets(split="flat")

    def test_it_draws_two_sheets_under_one_drawing_number(self):
        self.assertEqual([s for s, _t, _p, _l in self.got], ["", "_SH2"])
        self.assertEqual([p["drg_no"] for _s, _t, p, _l in self.got],
                         ["FX-01", "FX-01"])

    def test_each_says_which_sheet_it_is(self):
        self.assertIn("SHEET 1 OF 2", self.got[0][1])
        self.assertIn("SHEET 2 OF 2", self.got[1][1])
        self.assertEqual([p["sheet_of"] for _s, _t, p, _l in self.got],
                         [[1, 2], [2, 2]])

    def test_sheet_one_keeps_the_folded_views_and_nothing_of_the_blank(self):
        # its own callout is there, the blank's is not, and the blank is
        # not drawn: the overall dims are the PART's, not the blank's
        # (the caption is not asserted here — this sheet's own callout
        # says "SEE THE FLAT PATTERN" and wraps, so the words appear)
        text = self.got[0][1]
        self.assertIn("FOLDED, SEE", text)
        self.assertNotIn("%%c6.00", text)
        spans = _overall_spans(text)
        self.assertIn(W, spans)
        self.assertIn(H, spans)
        self.assertNotIn(BLANK_W, spans)
        self.assertNotIn(BLANK_H, spans)

    def test_sheet_two_is_the_blank_with_its_own_annotations(self):
        text = self.got[1][1]
        self.assertIn("4 x %%c6.00 THRU", text)
        self.assertIn("FLAT PATTERN", text)
        self.assertNotIn("FOLDED, SEE", text)

    def test_the_bend_table_goes_with_the_blank(self):
        self.assertNotIn("BEND TABLE", self.got[0][1])
        self.assertIn("BEND TABLE", self.got[1][1])

    def test_sheet_two_draws_the_blank_and_not_the_part(self):
        # the blank is 100 x 72, the folded part 80 x 55: the sheet that
        # draws the blank must dimension the blank
        spans = _overall_spans(self.got[1][1])
        self.assertIn(BLANK_W, spans)
        self.assertIn(BLANK_H, spans)
        self.assertNotIn(W, spans)
        self.assertNotIn(H, spans)

    def test_neither_sheet_has_anything_it_could_not_place(self):
        for sfx, _t, _p, lay in self.got:
            self.assertEqual(lay["unresolved"], [],
                             f"sheet {sfx or '1'} left something unplaced")


class SplitRefusalTest(unittest.TestCase):
    def test_a_part_with_no_flat_pattern_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            _m, part = manifest(Path(tmp), split="flat")
            part.pop("flat_pattern")
            with self.assertRaises(SystemExit):
                draw.part_sheets(part)

    def test_only_the_blank_may_be_split_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            _m, part = manifest(Path(tmp), split="section")
            with self.assertRaises(SystemExit):
                draw.part_sheets(part)


if __name__ == "__main__":
    unittest.main()
