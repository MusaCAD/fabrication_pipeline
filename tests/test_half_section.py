# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A HALF SECTION: one view, half of it cut (issue #65).

Run with:  python3 -m unittest discover -s tests -v

A symmetric article is drawn with half its section view cut and the other
half left as the outside elevation — the inside and the outside in one
view, in the room one view takes. The pipeline could only cut the whole
of a view, so a vendor asking for both got two sheets or none.

The cut is the SAME cut: fc_project removes the material in front of the
plane on one side of the symmetry plane only, so the two halves come from
one solid and can never disagree about where the part ends. What the
sheet then has to get right is the marks:

  * the cutting plane on the parent view runs HALF WAY across it, to the
    article's own centre line, with one end stroke, one sight arrow and
    one letter (ASME Y14.3 / ISO 128-50);
  * the halves are divided by a thin CHAIN line — and the projection
    draws a continuous outline there, because the cut piece really does
    have a planar face at the symmetry plane, so that outline has to come
    off the sheet or the chain line is invisible underneath it;
  * the hatch stops at the split, and on an assembly each part's own cut
    area is clipped to the cut half.
"""

import copy
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / "samples"))

import common  # noqa: E402
import draw  # noqa: E402
import manifest as man  # noqa: E402
import musa_writer as mw  # noqa: E402
import sample_sheet  # noqa: E402

HAVE_FC = common.FREECAD_APPIMAGE.exists()


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def segments(prims):
    """Every straight run a primitive list draws, as 2-point tuples. A
    projected edge comes back as a seg or as a discretized polyline
    depending on how the solid was built, and this test does not care
    which."""
    out = []
    for pr in prims:
        if pr["t"] == "seg":
            out.append((tuple(pr["a"]), tuple(pr["b"])))
        elif pr["t"] == "poly":
            pts = [tuple(q) for q in pr["pts"]]
            out += list(zip(pts, pts[1:]))
    return out


# --------------------------------------------------------- which half

class WhichHalfIsCutTest(unittest.TestCase):
    """The half is named in the SECTION VIEW's own frame."""

    def test_the_four_halves_are_the_only_ones(self):
        self.assertEqual(draw.HALVES, ("left", "right", "top", "bottom"))

    def test_a_section_below_is_halved_left_and_right(self):
        self.assertEqual(draw.half_cut_side("below", "right"), 1)
        self.assertEqual(draw.half_cut_side("below", "left"), -1)

    def test_a_section_beside_is_halved_top_and_bottom(self):
        for proj in ("right", "left"):
            self.assertEqual(draw.half_cut_side(proj, "top"), 1)
            self.assertEqual(draw.half_cut_side(proj, "bottom"), -1)

    def test_the_plane_the_front_view_cannot_show_draws_full_length(self):
        """A left/right half of a section projected BELOW has its
        symmetry plane parallel to the front view's own screen, so it
        appears there as an area and not as a line: there is no half way
        across the view to stop at."""
        self.assertEqual(draw.half_cut_side("below", "top"), 0)
        self.assertEqual(draw.half_cut_side("right", "left"), 0)

    def test_a_full_section_has_no_side(self):
        self.assertEqual(draw.half_cut_side("below", None), 0)
        self.assertEqual(draw.half_cut_side("below"), 0)


class HalfPlaneTest(unittest.TestCase):
    """The symmetry plane in world coordinates."""

    def setUp(self):
        part = {"part_id": "01", "file": "/x.FCStd", "front_view": "+Z",
                "section": {"enabled": True, "projection": "below"}}
        self.job = draw.section_job(part)
        self.lo, self.hi = [-35.0, -35.0, 0.0], [35.0, 35.0, 30.0]

    def plane(self, half):
        return draw.half_plane(self.job, half, self.lo, self.hi)

    def test_it_passes_through_the_middle_of_the_article(self):
        self.assertEqual(self.plane("right")["point"], [0.0, 0.0, 15.0])

    def test_right_and_left_are_the_section_views_own_right(self):
        r = draw.cross(self.job["view_dir"], self.job["up"])
        self.assertEqual(self.plane("right")["normal"], r)
        self.assertEqual(self.plane("left")["normal"], [-x for x in r])

    def test_top_and_bottom_are_its_own_up(self):
        u = self.job["up"]
        self.assertEqual(self.plane("top")["normal"], list(u))
        self.assertEqual(self.plane("bottom")["normal"], [-x for x in u])

    def test_the_normal_points_at_the_half_that_is_CUT(self):
        """fc_project removes the material in front of the plane on the
        +normal side, so the normal names the half the reader sees the
        inside of."""
        r = draw.cross(self.job["view_dir"], self.job["up"])
        self.assertEqual(self.plane("right")["normal"], r)


# ------------------------------------------------ the cutting plane mark

class HalfCuttingPlaneTest(unittest.TestCase):
    """The mark on the parent view."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)
        self.job = {"bounds": [[-35.0, -35.0], [35.0, 35.0]]}

    def plane(self, half=None, projection="below"):
        lay = draw.Layout(self.ctx)
        recs, segs, arrows = draw.cutting_plane(
            self.ctx, lay, self.job, (0.0, 0.0), "A", projection, 0.5, half)
        return recs, segs, arrows, lay

    def test_a_full_section_still_runs_right_across_with_two_arrows(self):
        recs, segs, arrows, _ = self.plane()
        self.assertEqual(len(arrows), 2)
        (x0, _y0), (x1, _y1) = segs[0]
        self.assertLess(x0, -35.0)
        self.assertGreater(x1, 35.0)

    def test_a_half_section_stops_at_the_centre_line(self):
        recs, segs, arrows, _ = self.plane("right")
        (x0, _y0), (x1, _y1) = segs[0]
        self.assertAlmostEqual(x0, 0.0)       # the article's own axis
        self.assertGreater(x1, 35.0)          # ...and out past the outline

    def test_the_other_half_stops_there_too_from_the_other_side(self):
        _recs, segs, _arrows, _ = self.plane("left")
        (x0, _y0), (x1, _y1) = segs[0]
        self.assertLess(x0, -35.0)
        self.assertAlmostEqual(x1, 0.0)

    def test_it_carries_ONE_sight_arrow_and_one_letter(self):
        _recs, _segs, arrows, lay = self.plane("right")
        self.assertEqual(len(arrows), 1)
        self.assertEqual(sum(1 for c in lay.claims
                             if c[4] == "cutlabel-A"), 1)
        self.assertEqual(len([l for l in lay.labels if l[1] == "A"]), 1)

    def test_the_arrow_stands_at_the_OUTER_end_not_at_the_axis(self):
        _recs, _segs, arrows, _ = self.plane("right")
        (tail, _tip) = arrows[0]
        self.assertGreater(tail[0], 35.0)

    def test_a_vertical_plane_is_halved_top_and_bottom(self):
        _recs, segs, arrows, _ = self.plane("top", "right")
        (_x0, y0), (_x1, y1) = segs[0]
        self.assertAlmostEqual(y0, 0.0)
        self.assertGreater(y1, 35.0)
        self.assertEqual(len(arrows), 1)

    def test_a_half_the_front_view_cannot_show_draws_the_whole_plane(self):
        _recs, segs, arrows, _ = self.plane("top", "below")
        (x0, _y0), (x1, _y1) = segs[0]
        self.assertLess(x0, -35.0)
        self.assertGreater(x1, 35.0)
        self.assertEqual(len(arrows), 2)

    def test_the_zones_are_what_the_plane_really_claims(self):
        """cutting_plane_zones runs the real plane against a probe, so a
        half section's reserved room is the half section's (issue #56)."""
        full = draw.cutting_plane_zones(self.ctx, self.job, (0.0, 0.0), "A",
                                        "below", 0.5)
        half = draw.cutting_plane_zones(self.ctx, self.job, (0.0, 0.0), "A",
                                        "below", 0.5, "right")
        self.assertLess(len(half), len(full))


# ------------------------------------------------------- the split line

class SplitAxisTest(unittest.TestCase):
    def test_a_full_section_has_none(self):
        self.assertIsNone(draw.split_axis({"bounds": [[0, 0], [1, 1]]}))
        self.assertIsNone(draw.split_axis(None))

    def test_a_normal_across_the_view_splits_it_upright(self):
        self.assertEqual(
            draw.split_axis({"half_split": {"point": [3.0, 7.0],
                                            "normal": [1.0, 0.0]}}),
            (0, 3.0))

    def test_a_normal_up_the_view_splits_it_across(self):
        self.assertEqual(
            draw.split_axis({"half_split": {"point": [3.0, 7.0],
                                            "normal": [0.0, -1.0]}}),
            (1, 7.0))


class StripSplitInkTest(unittest.TestCase):
    """The projection's own outline comes off the split."""

    def job(self, prims, hidden=(), instances=()):
        return {"bounds": [[-10.0, 0.0], [10.0, 20.0]],
                "visible": list(prims), "hidden": list(hidden),
                "instances": [{"name": n, "label": n, "edges": list(e)}
                              for n, e in instances],
                "half_split": {"point": [0.0, 10.0], "normal": [1.0, 0.0]}}

    def test_a_line_lying_on_the_split_goes(self):
        j = draw.strip_split_ink(self.job([seg((0.0, 0.0), (0.0, 20.0))]))
        self.assertEqual(j["visible"], [])

    def test_a_line_that_merely_crosses_it_stays(self):
        j = draw.strip_split_ink(self.job([seg((-5.0, 5.0), (5.0, 5.0))]))
        self.assertEqual(len(j["visible"]), 1)

    def test_a_line_that_only_STARTS_on_it_stays(self):
        """Half the outline of the cut half ends at the split — the top
        face, the flange, every step — and only the line lying ALONG it
        is the face the cut made."""
        j = draw.strip_split_ink(self.job([seg((0.0, 5.0), (5.0, 5.0))]))
        self.assertEqual(len(j["visible"]), 1)

    def test_a_line_beside_it_stays(self):
        j = draw.strip_split_ink(self.job([seg((0.5, 0.0), (0.5, 20.0))]))
        self.assertEqual(len(j["visible"]), 1)

    def test_a_polyline_is_cut_into_the_runs_that_survive(self):
        poly = {"t": "poly", "pts": [[-5.0, 0.0], [0.0, 0.0], [0.0, 10.0],
                                     [5.0, 10.0]]}
        j = draw.strip_split_ink(self.job([poly]))
        kept = [p["pts"] for p in j["visible"]]
        self.assertEqual(kept, [[[-5.0, 0.0], [0.0, 0.0]],
                                [[0.0, 10.0], [5.0, 10.0]]])

    def test_a_circle_lies_on_no_line(self):
        c = {"t": "circle", "c": [0.0, 10.0], "r": 4.0}
        self.assertEqual(draw.strip_split_ink(self.job([c]))["visible"], [c])

    def test_the_hidden_list_goes_the_same_way(self):
        j = draw.strip_split_ink(
            self.job([], hidden=[seg((0.0, 0.0), (0.0, 20.0))]))
        self.assertEqual(j["hidden"], [])

    def test_an_instance_loses_it_too(self):
        """A balloon must not land on ink the sheet no longer draws."""
        j = draw.strip_split_ink(self.job(
            [], instances=[("A", [seg((0.0, 0.0), (0.0, 20.0)),
                                  seg((-5.0, 5.0), (5.0, 5.0))])]))
        self.assertEqual(len(j["instances"][0]["edges"]), 1)

    def test_a_full_section_is_untouched(self):
        j = {"bounds": [[0, 0], [1, 1]],
             "visible": [seg((0.0, 0.0), (0.0, 20.0))]}
        before = copy.deepcopy(j)
        self.assertEqual(draw.strip_split_ink(j), before)


class SplitLineTest(unittest.TestCase):
    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)
        self.lay = draw.Layout(self.ctx)

    def line(self, job):
        return draw.half_split_line(self.ctx, self.lay, job, (100.0, 200.0))

    def test_a_full_section_draws_none(self):
        recs, segs = self.line({"bounds": [[-10.0, 0.0], [10.0, 20.0]]})
        self.assertEqual((recs, segs), ([], []))

    def test_the_chain_line_stands_on_the_split_and_overshoots(self):
        recs, segs = self.line(
            {"bounds": [[-10.0, 0.0], [10.0, 20.0]],
             "half_split": {"point": [0.0, 10.0], "normal": [1.0, 0.0]}})
        (ax, ay), (bx, by) = segs[0]
        self.assertAlmostEqual(ax, 100.0)
        self.assertAlmostEqual(bx, 100.0)
        self.assertLess(ay, 200.0)
        self.assertGreater(by, 220.0)
        self.assertIn(draw.P_CUTLINE, recs[0].render()
                      if hasattr(recs[0], "render") else str(recs[0]))

    def test_a_split_across_the_view_lies_across_it(self):
        _recs, segs = self.line(
            {"bounds": [[-10.0, 0.0], [10.0, 20.0]],
             "half_split": {"point": [0.0, 10.0], "normal": [0.0, 1.0]}})
        (ax, ay), (bx, by) = segs[0]
        self.assertAlmostEqual(ay, 210.0)
        self.assertAlmostEqual(by, 210.0)
        self.assertLess(ax, 90.0)

    def test_it_is_claimed_as_ink(self):
        self.line({"bounds": [[-10.0, 0.0], [10.0, 20.0]],
                   "half_split": {"point": [0.0, 10.0], "normal": [1.0, 0.0]}})
        kinds = [(c[4], c[5]) for c in self.lay.claims
                 if c[4].startswith("halfsplit")]
        self.assertEqual(kinds, [("halfsplit-A", "line")])


# ------------------------------------------------------------- the lock

class LockTest(unittest.TestCase):
    def test_a_stated_half_is_one_of_the_four(self):
        self.assertEqual(
            man.half_problems({"enabled": True, "half": "left"}, "p"), [])

    def test_anything_else_is_refused_by_name(self):
        out = man.half_problems({"enabled": True, "half": "middle"}, "p")
        self.assertEqual(len(out), 1)
        self.assertIn("middle", out[0])
        self.assertIn("left, right, top, bottom", out[0])

    def test_a_half_with_no_section_to_halve_is_refused(self):
        out = man.half_problems({"enabled": False, "half": "left"}, "p")
        self.assertEqual(len(out), 1)
        self.assertIn("no section", out[0])

    def test_a_full_section_states_nothing_and_is_asked_nothing(self):
        self.assertEqual(man.half_problems({"enabled": True}, "p"), [])
        self.assertEqual(man.half_problems({}, "p"), [])

    def draft(self, half):
        return {"project": "FX", "drg_no_prefix": "FX",
                "parts": [{"part_id": "01", "file": "/m/p.FCStd",
                           "description": "BUSH", "drg_no": "FX-01",
                           "material": "IS 2062 E250", "qty": 1,
                           "front_view": "+Z", "scale": "1:1",
                           "section": {"enabled": True, "projection":
                                       "below", "half": half}}]}

    def lock(self, half):
        from io import StringIO
        from unittest import mock
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "manifest_draft.json"
        path.write_text(json.dumps(self.draft(half)))
        out = StringIO()
        with mock.patch.object(man, "MANIFESTS_DIR", Path(tmp.name)), \
                mock.patch.object(man, "REPORTS_DIR",
                                  Path(tmp.name) / "none"), \
                mock.patch.object(sys, "stdout", out), \
                mock.patch.object(sys, "stderr", out):
            try:
                man.lock(path)
                locked = True
            except SystemExit:
                locked = False
        tmp.cleanup()
        return locked, out.getvalue()

    def test_a_part_sheet_is_asked_through_lock_itself(self):
        locked, said = self.lock("sideways")
        self.assertFalse(locked, "it locked a half /draw cannot cut")
        self.assertIn("bad section.half", said)

    def test_and_a_good_half_locks(self):
        locked, said = self.lock("right")
        self.assertTrue(locked, said)
        self.assertIn("LOCKED", said)

    def test_an_assembly_sheet_is_asked_the_same_question(self):
        asm = {"front_view": "+Z", "enabled": True,
               "section": {"enabled": True, "half": "sideways"}}
        out = man.assembly_sheet_problems({"parts": []}, asm,
                                          "assembly_sheet")
        self.assertTrue(any("sideways" in p for p in out), out)


# ------------------------------------------- what the projector is asked

class TheProjectionRequestTest(unittest.TestCase):
    """run_projections is where a manifest's `half` becomes a plane. The
    FreeCAD run itself is stubbed: what is under test is the request."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-halfreq-")
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.scratch, draw.SCRATCH_DIR = draw.SCRATCH_DIR, self.dir
        self.run, draw.run_freecad = draw.run_freecad, self.fake
        self.sent = []

    def tearDown(self):
        draw.SCRATCH_DIR = self.scratch
        draw.run_freecad = self.run

    def fake(self, _script, req, out, timeout=0, **_kw):
        jobs = json.loads(Path(req).read_text())["jobs"]
        self.sent += jobs
        Path(out).write_text(json.dumps({"jobs": [
            {"id": j["id"], "visible": [], "hidden": [],
             "bounds": [[0.0, 0.0], [1.0, 1.0]]} for j in jobs]}))

    def manifest(self, half=None):
        apath = self.dir / "a.json"
        common.write_json(apath, sample_sheet.analysis())
        m = sample_sheet.manifest(apath)
        if half:
            m["parts"][0]["section"]["half"] = half
        return m

    def section_job(self, half=None):
        m = self.manifest(half)
        draw.run_projections(m, common.read_json(Path(m["_analysis_path"])))
        return [j for j in self.sent if j["id"].endswith(":section")][0]

    def test_a_full_section_asks_for_no_half(self):
        self.assertNotIn("half", self.section_job()["section"])

    def test_a_half_section_carries_its_plane(self):
        sec = self.section_job("right")["section"]
        self.assertIn("half", sec)
        self.assertEqual(sec["half"]["point"], [0.0, 0.0, 15.0])

    def test_and_the_plane_is_the_one_the_manifest_named(self):
        job = self.section_job("left")
        right = draw.cross(job["view_dir"], job["up"])
        self.assertEqual(job["section"]["half"]["normal"],
                         [-x for x in right])

    def assembly_job(self, half=None):
        import sample_assembly
        apath = self.dir / "asm.json"
        common.write_json(apath, sample_assembly.analysis())
        tpl = self.dir / "template_a2l.musa"
        if not tpl.exists():
            sys.path.insert(0, str(ROOT / "tools"))
            import widen_template
            widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                                 "A2", "landscape")
        m = sample_assembly.manifest(apath, tpl)
        m["assembly_sheet"]["section"] = {
            "enabled": True, "projection": "below", "label": "A"}
        if half:
            m["assembly_sheet"]["section"]["half"] = half
        draw.run_projections(m, common.read_json(apath))
        return [j for j in self.sent
                if j["id"] == "assembly:section"][0]

    def test_an_assembly_sheet_asks_the_same_way(self):
        sec = self.assembly_job("top")["section"]
        job = self.assembly_job("top")
        self.assertEqual(sec["half"]["normal"], list(job["up"]))

    def test_and_a_full_assembly_section_asks_for_no_half(self):
        self.assertNotIn("half", self.assembly_job()["section"])


# -------------------------------------------------------- a whole sheet

def half_section_view():
    """The sample bushing's section, cut on its right half only: the
    outside on the left, the bore on the right, and the planar face the
    cut leaves at the axis — which is the outline that has to come off."""
    sec = sample_sheet.section_view()
    od, bore, ln = sample_sheet.OD, sample_sheet.BORE, sample_sheet.LEN
    keep = []
    for pr in sec["visible"]:
        pts = pr["pts"] if pr["t"] == "poly" else [pr["a"], pr["b"]]
        if all(q[0] <= 1e-9 for q in pts) and pr["t"] == "seg" \
                and abs(pts[0][0] - pts[1][0]) < 1e-9 \
                and abs(pts[0][0] + bore / 2.0) < 1e-9:
            continue                      # the bore wall on the kept half
        keep.append(pr)
    keep.append(seg((0.0, 0.0), (0.0, ln)))      # the face at the axis
    sec["visible"] = keep
    sec["hatch_groups"] = [g for g in sec["hatch_groups"]
                           if min(p[0] for p in g["outer"]) >= 0.0]
    sec["half_split"] = {"point": [0.0, ln / 2.0], "normal": [1.0, 0.0]}
    return sec


class AWholeSheetTest(unittest.TestCase):
    """The sample bushing, drawn with a half section."""

    @classmethod
    def setUpClass(cls):
        out = Path(tempfile.mkdtemp(prefix="fabpipe-half-"))
        apath = out / "a.json"
        common.write_json(apath, sample_sheet.analysis())
        m = sample_sheet.manifest(apath)
        part = m["parts"][0]
        part["section"]["half"] = "right"
        part.pop("detail_view", None)         # one feature at a time
        part["location_dims"] = [d for d in part["location_dims"]
                                 if d["view"] != "detail"]
        proj = {"01:front": sample_sheet.front_view(),
                "01:section": half_section_view()}
        cls.ctx, _rep, cls.lay = draw.build_part_sheet(m, part, proj)
        cls.text = cls.ctx.render()

    def test_the_sheet_composes(self):
        self.assertEqual(self.lay["unresolved"], [])

    def test_the_split_is_drawn_in_the_centre_linetype(self):
        lines = [l for l in self.text.splitlines()
                 if l.startswith("LINE ") and draw.P_CUTLINE in l]
        self.assertTrue(lines)

    def test_and_no_continuous_outline_is_left_under_it(self):
        """The cut piece's planar face at the axis: drawn, the chain line
        would be invisible beneath it and the view would read as two
        parts butted together."""
        ox, oy = self.ctx._view_offsets["section"] \
            if hasattr(self.ctx, "_view_offsets") else (None, None)
        solid = [l for l in self.text.splitlines()
                 if l.startswith("LINE ") and mw.P in l]
        for ln in solid:
            f = ln.split()
            x0, y0, x1, y1 = (float(v) for v in f[1:5])
            if abs(x0 - x1) > 1e-6:
                continue
            self.assertFalse(
                abs(x0 - self.split_x()) < 1e-3 and abs(y1 - y0) > 1.0,
                f"a solid line stands on the split: {ln}")

    def split_x(self):
        """Where the split fell on the sheet: the only Center-linetype
        vertical line the sheet draws."""
        for ln in self.text.splitlines():
            f = ln.split()
            if f and f[0] == "LINE" and draw.P_CUTLINE in ln:
                x0, y0, x1, y1 = (float(v) for v in f[1:5])
                if abs(x0 - x1) < 1e-6 and abs(y1 - y0) > 1.0:
                    return x0
        self.fail("no split line on the sheet")

    def test_the_cutting_plane_carries_one_letter_A(self):
        """One sight arrow, one letter — the mark of a half section."""
        letters = [l for l in self.ctx._own_labels if l[1] == "A"]
        self.assertEqual(len(letters), 1)


class AnAssemblySheetTest(unittest.TestCase):
    """The sample flanged cover, drawn with a half section: the same
    rules on an assembly sheet, where the hatch is per part."""

    @classmethod
    def setUpClass(cls):
        import sample_assembly
        sys.path.insert(0, str(ROOT / "tools"))
        import widen_template
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-halfasmsheet-")
        d = Path(cls.tmp.name)
        apath = d / "a.json"
        common.write_json(apath, sample_assembly.analysis())
        tpl = d / "t.musa"
        widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                             "A2", "landscape")
        m = sample_assembly.manifest(apath, tpl)
        m["assembly_sheet"]["section"]["half"] = "right"
        sec = sample_assembly.section_view()
        # what the half cut leaves: the right-hand areas, the face at the
        # axis, and the split the projector reports
        clipped = []
        for g in sec["hatch_groups"]:              # as fc_project clips them
            xs = [q[0] for q in g["outer"]]
            ys = [q[1] for q in g["outer"]]
            x0 = max(min(xs), 0.0)
            if max(xs) - x0 < 1e-6:
                continue                           # none of it is cut
            clipped.append(dict(g, outer=[[x0, min(ys)], [max(xs), min(ys)],
                                          [max(xs), max(ys)],
                                          [x0, max(ys)]]))
        sec["hatch_groups"] = clipped
        sec["visible"] = sec["visible"] + [seg((0.0, -20.0), (0.0, 4.0))]
        sec["half_split"] = {"point": [0.0, -10.0], "normal": [1.0, 0.0]}
        cls.sec = sec
        proj = {"assembly:front": sample_assembly.plan_view(),
                "assembly:section": sec}
        cls.ctx, _rep, cls.lay, _meta = draw.build_assembly_sheet(m, proj)[0]
        cls.text = cls.ctx.render()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def lines(self, props):
        out = []
        for ln in self.text.splitlines():
            f = ln.split()
            if f and f[0] == "LINE" and props in ln:
                out.append(tuple(float(v) for v in f[1:5]))
        return out

    def split_x(self):
        for x0, y0, x1, y1 in self.lines(draw.P_CUTLINE):
            if abs(x0 - x1) < 1e-6 and abs(y1 - y0) > 1.0:
                return x0
        self.fail("no split line on the sheet")

    def test_it_composes(self):
        self.assertEqual(self.lay["unresolved"], [])

    def test_the_split_is_a_chain_line(self):
        self.assertIsNotNone(self.split_x())

    def test_and_the_outline_under_it_is_gone(self):
        x = self.split_x()
        for x0, y0, x1, y1 in self.lines(mw.P):
            if abs(x0 - x1) < 1e-6 and abs(x0 - x) < 1e-3:
                self.assertLess(abs(y1 - y0), 1.0,
                                "a solid line stands on the split")

    def test_the_cutting_plane_carries_one_letter(self):
        self.assertEqual(len([l for l in self.ctx._own_labels
                              if l[1] == "A"]), 1)

    def test_every_part_still_has_its_own_hatch(self):
        """The half is clipped, not merged: the flange and the cover are
        still told apart in the cut (ISO 128-50)."""
        self.assertGreaterEqual(
            len({g["instance"] for g in self.sec["hatch_groups"]}), 2)
        self.assertIn("HATCH", self.text)


# ------------------------------------------------- the real FreeCAD cut

@unittest.skipUnless(HAVE_FC, "FreeCAD AppImage not present")
class RealHalfCutTest(unittest.TestCase):
    """tests/make_fixtures.py's plug.FCStd — a turned part with a bore
    down its axis — cut full and cut half, side by side."""

    SIGHT, UP = [0, -1, 0], [0, 0, 1]
    NRM, PT = [0, 1, 0], [0.0, 0.0, 0.0]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-halfcut-")
        cls.dir = Path(cls.tmp.name)
        common.run_freecad(ROOT / "tests" / "make_fixtures.py",
                           str(cls.dir), timeout=900)
        req, out = cls.dir / "req.json", cls.dir / "out.json"
        base = {"file": str(cls.dir / "plug.FCStd"),
                "view_dir": cls.SIGHT, "up": cls.UP}
        # the view's own screen right, in world — which is what a manifest
        # saying "half": "right" means, and what draw.half_plane builds
        right = draw.cross(cls.SIGHT, cls.UP)
        half = {"point": [0.0, 0.0, 0.0], "normal": right}
        req.write_text(json.dumps({"jobs": [
            dict(base, id="full", section={"plane_point": cls.PT,
                                           "plane_normal": cls.NRM}),
            dict(base, id="half", section={"plane_point": cls.PT,
                                           "plane_normal": cls.NRM,
                                           "half": half}),
            dict(base, id="plain", section=None)]}))
        common.run_freecad(SRC / "fc_project.py", str(req), str(out),
                           timeout=900)
        cls.jobs = {j["id"]: j for j in json.loads(out.read_text())["jobs"]}
        for j in cls.jobs.values():
            assert "error" not in j, j

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def xs(self, job):
        out = []
        for g in job.get("hatch_groups", []):
            out.append((min(p[0] for p in g["outer"]),
                        max(p[0] for p in g["outer"])))
        return sorted(out)

    def test_the_full_section_is_cut_on_both_sides_of_the_axis(self):
        spans = self.xs(self.jobs["full"])
        self.assertTrue(any(hi <= 0.0 for _lo, hi in spans), spans)
        self.assertTrue(any(lo >= 0.0 for lo, _hi in spans), spans)

    def test_the_half_section_is_cut_on_ONE_side_only(self):
        spans = self.xs(self.jobs["half"])
        self.assertTrue(spans, "the half section has no cut area at all")
        self.assertTrue(all(lo >= -1e-6 for lo, _hi in spans), spans)

    def test_and_it_is_the_same_cut_where_it_is_cut(self):
        """Not a different section of its own: the kept half's cut area
        is the full section's, to the millimetre."""
        full = [s for s in self.xs(self.jobs["full"]) if s[0] >= 0.0]
        self.assertEqual([(round(a, 6), round(b, 6)) for a, b in full],
                         [(round(a, 6), round(b, 6))
                          for a, b in self.xs(self.jobs["half"])])

    def bore_wall(self, jid, at):
        """The bore's own wall, drawn edge-on: an upright line of some
        length standing at `at` across the view."""
        out = []
        for a, b in segments(self.jobs[jid]["visible"]):
            if abs(a[0] - b[0]) > 1e-6 or abs(b[1] - a[1]) < 1.0:
                continue
            if abs(a[0] - at) < 0.2:
                out.append((a, b))
        return out

    def test_the_uncut_half_shows_the_OUTSIDE(self):
        """No bore wall on the uncut side: the material in front of the
        plane is still there, so what the reader sees is the silhouette.
        The full section draws that wall, which is what it is for."""
        self.assertTrue(self.bore_wall("full", -2.1),
                        "the fixture has no bore to miss")
        self.assertEqual(self.bore_wall("half", -2.1), [])
        # ...and the cut half still has its own
        self.assertTrue(self.bore_wall("half", 2.1))

    def test_the_view_reports_where_the_split_fell(self):
        hs = self.jobs["half"]["half_split"]
        self.assertAlmostEqual(hs["point"][0], 0.0)
        self.assertAlmostEqual(abs(hs["normal"][0]), 1.0)

    def test_a_full_section_reports_none(self):
        self.assertNotIn("half_split", self.jobs["full"])

    def test_the_outline_at_the_split_is_there_to_be_stripped(self):
        """The cut piece has a real planar face at the symmetry plane, so
        the projection DRAWS it — which is why the sheet takes it off."""
        def on_split(job):
            return [(a, b) for a, b in segments(job["visible"])
                    if abs(a[0]) < 1e-6 and abs(b[0]) < 1e-6
                    and abs(b[1] - a[1]) > 1e-6]

        self.assertTrue(on_split(self.jobs["half"]))
        stripped = draw.strip_split_ink(copy.deepcopy(self.jobs["half"]))
        self.assertEqual(on_split(stripped), [])

    def test_and_nothing_else_is_stripped_with_it(self):
        before = segments(self.jobs["half"]["visible"])
        after = segments(
            draw.strip_split_ink(copy.deepcopy(self.jobs["half"]))["visible"])
        gone = [s for s in before if s not in after]
        self.assertTrue(gone)
        for a, b in gone:
            self.assertLess(abs(a[0]) + abs(b[0]), 1e-6)


@unittest.skipUnless(HAVE_FC, "FreeCAD AppImage not present")
class RealAssemblyHalfCutTest(unittest.TestCase):
    """asm_stack.FCStd — three discs on one axis with a tie rod through
    them, which is as axisymmetric as a fixture gets. Each part's own cut
    area is clipped to the cut half, and the rod the manifest exempts is
    left whole on both sides."""

    SIGHT, UP = [0, -1, 0], [0, 0, 1]

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-halfasm-")
        cls.dir = Path(cls.tmp.name)
        common.run_freecad(ROOT / "tests" / "make_fixtures.py",
                           str(cls.dir), timeout=900)
        req, out = cls.dir / "req.json", cls.dir / "out.json"
        base = {"file": str(cls.dir / "asm_stack.FCStd"), "assembly": True,
                "view_dir": cls.SIGHT, "up": cls.UP, "link_features": {},
                "section_exempt": ["TIE_ROD"]}
        sec = {"plane_point": [0.0, 0.0, 6.0], "plane_normal": [0, 1, 0]}
        req.write_text(json.dumps({"jobs": [
            dict(base, id="full", section=dict(sec)),
            dict(base, id="half", section=dict(
                sec, half={"point": [0.0, 0.0, 6.0],
                           "normal": draw.cross(cls.SIGHT, cls.UP)}))]}))
        common.run_freecad(SRC / "fc_project.py", str(req), str(out),
                           timeout=900)
        cls.jobs = {j["id"]: j for j in json.loads(out.read_text())["jobs"]}
        for j in cls.jobs.values():
            assert "error" not in j, j

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_part_keeps_its_own_cut_area(self):
        """The hatch is per instance on both, so the reader can still tell
        one disc from its neighbour (ISO 128-50)."""
        names = {g["instance"] for g in self.jobs["half"]["hatch_groups"]}
        self.assertEqual(names,
                         {g["instance"] for g in
                          self.jobs["full"]["hatch_groups"]} & names)
        self.assertTrue(names)

    def test_and_every_one_of_them_stops_at_the_split(self):
        for g in self.jobs["half"]["hatch_groups"]:
            self.assertGreaterEqual(min(p[0] for p in g["outer"]), -1e-6,
                                    g["instance"])

    def test_the_full_section_crosses_it(self):
        self.assertTrue(any(min(p[0] for p in g["outer"]) < -1e-6
                            for g in self.jobs["full"]["hatch_groups"]))

    def test_the_exempt_rod_is_not_cut_on_either_half(self):
        for jid in ("full", "half"):
            rods = [g for g in self.jobs[jid]["hatch_groups"]
                    if "TIE_ROD" in g["instance"]]
            self.assertEqual(rods, [], jid)


@unittest.skipUnless(HAVE_FC, "FreeCAD AppImage not present")
class TheSampleSheetTest(unittest.TestCase):
    """samples/sample_half_section.py end to end: a real model, the real
    projections, the real composer, and both checks clean."""

    _plan = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-halfsample-")
        import sample_half_section
        cls.mod = sample_half_section
        cls.info = sample_half_section.build(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_it_composes_with_nothing_unresolved(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])
        self.assertEqual(self.info["layout"]["faults"], [])

    def test_the_section_is_cut_on_the_right_half_only(self):
        sec = self.info["proj"]["01:section"]
        for g in sec["hatch_groups"]:
            self.assertGreaterEqual(min(p[0] for p in g["outer"]), -1e-6)

    def test_the_sheet_draws_the_split_as_a_chain_line(self):
        text = self.info["musa"].read_text()
        self.assertTrue([l for l in text.splitlines()
                         if l.startswith("LINE ") and draw.P_CUTLINE in l])

    # --- a cut face with HOLES in it, which the axial section has none of

    @classmethod
    def plan_cuts(cls):
        """The same bush cut ACROSS its axis, through the flange: the cut
        face is an annulus with the bore and the four bolt holes in it —
        and a half section clips two of those holes away ENTIRELY."""
        if getattr(cls, "_plan", None) is None:
            d = Path(cls.tmp.name)
            base = {"file": str(d / "half_bush.FCStd"),
                    "view_dir": [0, 0, -1], "up": [0, 1, 0]}
            sec = {"plane_point": [0.0, 0.0, 5.0], "plane_normal": [0, 0, 1]}
            req, out = d / "plan_req.json", d / "plan_out.json"
            req.write_text(json.dumps({"jobs": [
                dict(base, id="full", section=dict(sec)),
                dict(base, id="half", section=dict(
                    sec, half={"point": [0.0, 0.0, 0.0],
                               "normal": draw.cross(base["view_dir"],
                                                    base["up"])}))]}))
            common.run_freecad(SRC / "fc_project.py", str(req), str(out),
                               timeout=900)
            cls._plan = {j["id"]: j
                         for j in json.loads(out.read_text())["jobs"]}
            for j in cls._plan.values():
                assert "error" not in j, j
        return cls._plan

    def test_the_whole_cut_face_has_the_bore_and_four_holes_in_it(self):
        groups = self.plan_cuts()["full"]["hatch_groups"]
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]["holes"]), 5)

    def test_the_half_keeps_only_the_holes_that_are_IN_it(self):
        """The two bolt holes on the uncut side are gone, not kept as
        empty loops: a loop clipped away to nothing is no hole at all,
        and a degenerate one would be drawn as hatch boundary."""
        groups = self.plan_cuts()["half"]["hatch_groups"]
        self.assertEqual(len(groups), 1)
        holes = groups[0]["holes"]
        self.assertEqual(len(holes), 3)      # the bore, halved, and two
        for h in holes:
            self.assertGreaterEqual(len(h), 3)
            self.assertGreaterEqual(max(q[0] for q in h), -1e-6)


if __name__ == "__main__":
    unittest.main()
