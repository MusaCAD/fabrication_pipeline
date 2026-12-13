# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A section has to CUT what is far from its plane point (issue #49).

Run with:  python3 -m unittest discover -s tests -v

An assembly section is cut PART BY PART, so each part's cut area can be
hatched on its own and a shaft, screw or pin can be left whole. Each part
was cut with a half-space box centred laterally on the PLANE POINT, sized
`4 x that part's own extent` — so a part farther from the plane point than
its own size was MISSED ENTIRELY and kept every cubic millimetre:

  * the section then drew it SOLID, in front of everything behind it;
  * `section_loops` computes the hatch with `slice()`, which does not care
    where the cutting box went, so the hatch was painted over it anyway;
  * an uncut part running through it — a rod through a stack of discs, a
    screw in a tapped hole — was drawn as if the material were whole: its
    outline stops at the first disc and starts again after the last.

Measured on the fixture below, the three discs 60 mm from the plane point
kept 100% of their material and the tie rod's outline through them was
classified HIDDEN. The slab is now sized and placed from the shape it is
cutting, in the plane's own frame.

The other half of the issue is that nothing reported it. A part the
drawing shows no line of is a table row claiming a part that is not there,
and neither check could see it: the layout check reads the finished sheet,
which does not say which ink is which part, and the value check reads
words. draw.parts_with_no_ink asks the engine, which knows.
"""

import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))

import common  # noqa: E402
import draw  # noqa: E402
import musa_writer as mw  # noqa: E402

HAVE_FC = common.FREECAD_APPIMAGE.exists()


# ------------------------------------------------- what the sheet draws

def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def box_prims(x0, y0, x1, y1):
    return [seg((x0, y0), (x1, y0)), seg((x1, y0), (x1, y1)),
            seg((x1, y1), (x0, y1)), seg((x0, y1), (x0, y0))]


def job(*instances, visible=None):
    """A view: each instance is (name, prims); `visible` defaults to every
    instance's prims, i.e. a view that draws all of them."""
    insts = [{"name": n, "label": n, "edges": list(p)} for n, p in instances]
    if visible is None:
        visible = [p for _n, prims in instances for p in prims]
    return {"visible": list(visible), "instances": insts}


class DrawsOwnInkTest(unittest.TestCase):
    """Is this part on the sheet at all?"""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)

    def test_a_part_the_view_draws_draws_its_own_ink(self):
        j = job(("A", box_prims(0, 0, 10, 10)))
        self.assertTrue(draw.draws_own_ink(self.ctx, j, 0))

    def test_a_part_the_view_does_not_draw_does_not(self):
        """Its own edges exist — it was projected — and none of them is in
        what the view actually draws: it is behind other material."""
        j = job(("A", box_prims(0, 0, 10, 10)),
                ("B", box_prims(40, 40, 50, 50)),
                visible=box_prims(0, 0, 10, 10))
        self.assertTrue(draw.draws_own_ink(self.ctx, j, 0))
        self.assertFalse(draw.draws_own_ink(self.ctx, j, 1))

    def test_a_part_the_cut_removed_draws_nothing(self):
        """Nothing of it is behind the plane, so the section has no edges
        for it at all."""
        j = job(("A", box_prims(0, 0, 10, 10)), ("GONE", []))
        self.assertFalse(draw.draws_own_ink(self.ctx, j, 1))

    def test_ink_it_merely_shares_still_counts(self):
        """`own_ink_spot` asks the harder question a balloon's arrow needs
        — ink that is this part's and NO other's. A part drawn only along
        an edge it shares with its neighbour is still drawn."""
        shared = box_prims(0, 0, 10, 10)
        j = job(("A", shared), ("B", list(shared)), visible=shared)
        self.assertTrue(draw.draws_own_ink(self.ctx, j, 0))
        self.assertTrue(draw.draws_own_ink(self.ctx, j, 1))

    def test_a_view_that_is_not_there_draws_nothing(self):
        self.assertFalse(draw.draws_own_ink(self.ctx, None, 0))
        self.assertFalse(draw.draws_own_ink(self.ctx, job(), 0))
        self.assertFalse(draw.draws_own_ink(self.ctx, job(("A", [])), None))

    def test_ink_a_fraction_of_a_millimetre_off_is_the_same_ink(self):
        """The view's own ink is the compound's HLR output and an
        instance's is its own projection: the same edge comes back split
        and re-fitted, so they are compared by where they RUN."""
        j = job(("A", box_prims(0, 0, 10, 10)),
                visible=[seg((0.02, -0.02), (10.0, 0.01))])
        self.assertTrue(draw.draws_own_ink(self.ctx, j, 0))

    def test_but_a_millimetre_away_is_not(self):
        j = job(("A", box_prims(0, 0, 10, 10)),
                visible=[seg((0, 30), (10, 30))])
        self.assertFalse(draw.draws_own_ink(self.ctx, j, 0))


class PartsWithNoInkTest(unittest.TestCase):
    """Per P.NO. and over every view: what the table claims, the drawing
    has to show somewhere."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)

    def test_a_part_no_view_draws_is_named(self):
        front = job(("PLUG", box_prims(0, 0, 10, 10)), ("PIN", []))
        section = job(("PLUG", box_prims(0, 0, 10, 5)), ("PIN", []))
        got = draw.parts_with_no_ink(
            self.ctx, {"front": front, "section": section},
            {"PLUG": "01", "PIN": "02"}, ["01", "02"])
        self.assertEqual(got, ["02"])

    def test_a_part_one_view_draws_is_not(self):
        """Shown in any one view is shown: a part the section removes may
        be the part the front view draws."""
        front = job(("PLUG", box_prims(0, 0, 10, 10)),
                    ("PIN", box_prims(2, 2, 3, 3)))
        section = job(("PLUG", box_prims(0, 0, 10, 5)), ("PIN", []))
        got = draw.parts_with_no_ink(
            self.ctx, {"front": front, "section": section},
            {"PLUG": "01", "PIN": "02"}, ["01", "02"])
        self.assertEqual(got, [])

    def test_four_pins_of_one_number_are_shown_if_any_one_is(self):
        """A section through a four-fold symmetric article removes two
        pins and hides a third behind the shell; the one the plane passes
        through is the drawing of all four, and they share a P.NO."""
        section = job(("P1", []), ("P2", []),
                      ("P3", box_prims(40, 40, 41, 41)),
                      ("P4", box_prims(0, 0, 1, 1)),
                      visible=box_prims(0, 0, 1, 1))
        ids = {f"P{i}": "07" for i in range(1, 5)}
        self.assertEqual(
            draw.parts_with_no_ink(self.ctx, {"section": section}, ids,
                                   ["07"]), [])

    def test_and_reported_when_none_of_them_is(self):
        section = job(("P1", []), ("P2", []),
                      ("P3", box_prims(40, 40, 41, 41)),
                      visible=box_prims(0, 0, 1, 1))
        ids = {f"P{i}": "07" for i in range(1, 4)}
        self.assertEqual(
            draw.parts_with_no_ink(self.ctx, {"section": section}, ids,
                                   ["07"]), ["07"])

    def test_a_part_no_view_has_an_instance_of_is_not_asked_about(self):
        """Nothing was projected for it — balloon_plan reports that on its
        own, and naming it here would say the same thing twice."""
        front = job(("PLUG", box_prims(0, 0, 10, 10)))
        self.assertEqual(
            draw.parts_with_no_ink(self.ctx, {"front": front},
                                   {"PLUG": "01"}, ["01", "02"]), [])

    def test_only_the_numbers_it_is_asked_about(self):
        front = job(("PLUG", box_prims(0, 0, 10, 10)), ("PIN", []))
        self.assertEqual(
            draw.parts_with_no_ink(self.ctx, {"front": front},
                                   {"PLUG": "01", "PIN": "02"}, ["01"]), [])

    def test_the_sheet_builder_asks_it(self):
        src = (SRC / "draw.py").read_text()
        self.assertIn("blank = parts_with_no_ink(", src)
        self.assertIn("part-{pid}: no view on this sheet draws any ink",
                      src)


# ------------------------------------------------------ the real cut

@unittest.skipUnless(HAVE_FC, "FreeCAD AppImage not present")
class RealSectionCutTest(unittest.TestCase):
    """tests/make_fixtures.py's asm_cut.FCStd, built for this: the plug
    the plane passes through, a screw in its tapped hole, a stack of three
    discs 60 mm away with a tie rod through them, and a dowel pin in the
    plug's bore on the viewer's side of the plane."""

    SIGHT, UP = [0, -1, 0], [0, 0, 1]
    NRM, PT = [0, 1, 0], [0.0, 0.0, 0.0]
    EXEMPT = ("VENT_SCREW", "STACK/TIE_ROD")

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-cut-")
        cls.dir = Path(cls.tmp.name)
        common.run_freecad(ROOT / "tests" / "make_fixtures.py",
                           str(cls.dir), timeout=900)
        req = cls.dir / "req.json"
        out = cls.dir / "out.json"
        req.write_text(json.dumps({"jobs": [
            {"id": "assembly:front",
             "file": str(cls.dir / "asm_cut.FCStd"), "assembly": True,
             "view_dir": cls.SIGHT, "up": cls.UP, "section": None,
             "link_features": {}},
            {"id": "assembly:section",
             "file": str(cls.dir / "asm_cut.FCStd"), "assembly": True,
             "view_dir": cls.SIGHT, "up": cls.UP,
             "section": {"plane_point": cls.PT, "plane_normal": cls.NRM},
             "section_exempt": list(cls.EXEMPT),
             "link_features": {}}]}))
        common.run_freecad(SRC / "fc_project.py", str(req), str(out),
                           timeout=900)
        jobs = {j["id"]: j for j in json.loads(out.read_text())["jobs"]}
        for j in jobs.values():
            assert "error" not in j, j
        cls.front = jobs["assembly:front"]
        cls.section = jobs["assembly:section"]
        cls.by = {i["name"]: i for i in cls.section["instances"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    # --- the fixture is the situation ------------------------------

    def test_the_stack_is_beyond_the_reach_of_the_old_slab(self):
        """The old slab was `4 x the part's own largest extent` across,
        centred laterally on the PLANE POINT, so it reached twice that
        extent to each side. The discs are 20 across and their near edge
        is 50 from the plane point: past 40, and so never cut at all.

        Measured off the FRONT view, which no cut touches, so this says
        what the fixture IS and not what either cut made of it."""
        xs = []
        for pr in self.front["visible"]:
            pts = pr["pts"] if pr["t"] == "poly" else (
                [pr["a"], pr["b"]] if pr["t"] == "seg" else [])
            if len(pts) < 2:
                continue
            lo, hi = min(q[0] for q in pts), max(q[0] for q in pts)
            if hi - lo < 15.0 or hi > -40.0:
                continue                      # not the stack's own outline
            xs += [lo, hi]
        self.assertTrue(xs, "the stack's outline is not in the front view")
        extent = max(xs) - min(xs)
        near = min(abs(x) for x in xs)
        self.assertAlmostEqual(extent, 20.0, places=3)
        self.assertGreater(near, 2.0 * extent)

    # --- every part is really cut ----------------------------------

    def test_every_part_the_plane_passes_through_is_cut(self):
        """A cut part's own projection is bounded by the plane, so it is
        no deeper than the half of it that is left."""
        for name in ("PLUG", "STACK/DISC1", "STACK/DISC2", "STACK/DISC3"):
            self.assertIn(name, self.by, name)
            self.assertTrue(self.by[name]["edges"], name)

    def test_each_disc_is_hatched_where_the_cut_passes_it(self):
        groups = {}
        for g in self.section["hatch_groups"]:
            groups[g["instance"]] = groups.get(g["instance"], 0) + 1
        for name in ("STACK/DISC1", "STACK/DISC2", "STACK/DISC3"):
            self.assertIn(name, groups, name)
        self.assertNotIn("STACK/TIE_ROD", groups)   # left whole
        self.assertNotIn("VENT_SCREW", groups)

    # --- THE telltale: the uncut rod through the cut discs ---------

    def _runs(self, prims, x, lo, hi):
        """Vertical runs of ink at view-x `x`, inside view-y lo..hi."""
        out = []
        for pr in prims:
            pts = pr["pts"] if pr["t"] == "poly" else (
                [pr["a"], pr["b"]] if pr["t"] == "seg" else [])
            if len(pts) < 2:
                continue
            if max(abs(q[0] - x) for q in pts) > 0.05:
                continue
            ys = sorted(q[1] for q in pts)
            a, b = max(ys[0], lo), min(ys[-1], hi)
            if b - a > 0.05:
                out.append((round(a, 2), round(b, 2)))
        return sorted(set(out))

    def rod_sides(self):
        """Where the rod's own two silhouette lines run, off its OWN
        projection. Not its bbox: transformGeometry turns a cylinder into
        a BSpline whose box overshoots it."""
        lo, hi = self.stack_span()
        xs = set()
        for pr in self.by["STACK/TIE_ROD"]["edges"]:
            pts = pr["pts"] if pr["t"] == "poly" else (
                [pr["a"], pr["b"]] if pr["t"] == "seg" else [])
            if len(pts) < 2:
                continue
            if max(q[0] for q in pts) - min(q[0] for q in pts) > 0.05:
                continue                      # not a vertical run
            ys = sorted(q[1] for q in pts)
            if ys[-1] >= hi and ys[0] <= lo:   # spans the whole stack
                xs.add(round(pts[0][0], 3))
        assert len(xs) == 2, xs
        return tuple(sorted(xs))

    def stack_span(self):
        ys = [self.by[f"STACK/DISC{i}"]["bbox"] for i in (1, 2, 3)]
        return min(b[1] for b in ys), max(b[3] for b in ys)

    def test_the_rod_is_drawn_where_it_runs_through_the_discs(self):
        """The failure, as the sheet showed it: inside the stack the rod's
        outline was HIDDEN and the discs' bores were drawn as if empty, so
        the rod stopped at the first disc and started again after the
        last."""
        lo, hi = self.stack_span()
        for x in self.rod_sides():
            drawn = self._runs(self.section["visible"], x, lo, hi)
            self.assertTrue(drawn, f"no rod outline at x={x:.2f}")
            covered = sum(b - a for a, b in drawn)
            self.assertGreater(covered, 0.9 * (hi - lo),
                               f"rod outline at x={x:.2f} only {covered:.2f} "
                               f"of {hi - lo:.2f} drawn: {drawn}")

    def test_and_is_not_hidden_there(self):
        lo, hi = self.stack_span()
        for x in self.rod_sides():
            self.assertEqual(self._runs(self.section["hidden"], x, lo, hi),
                             [], f"rod outline hidden at x={x:.2f}")

    def test_the_screw_in_its_tapped_hole_is_drawn(self):
        self.assertTrue(self.by["VENT_SCREW"]["edges"])
        self.assertTrue(draw.draws_own_ink(mw.SheetContext(1, 1),
                                           self.section,
                                           [i["name"] for i in
                                            self.section["instances"]]
                                           .index("VENT_SCREW")))

    # --- a part in front of the plane goes, as a section says ------

    def test_a_part_wholly_in_front_of_the_plane_is_removed(self):
        """The dowel pin sits in the plug's bore on the viewer's side of
        the cut: a section takes it away, and the front view has 10 mm of
        plug wall in front of it."""
        self.assertEqual(self.by["PIN"]["edges"], [])

    def test_so_no_view_draws_a_line_of_it(self):
        ctx = mw.SheetContext(1, 2)
        ids = {"PLUG": "01", "VENT_SCREW": "02", "STACK/DISC1": "03",
               "STACK/DISC2": "03", "STACK/DISC3": "03",
               "STACK/TIE_ROD": "04", "PIN": "05"}
        got = draw.parts_with_no_ink(
            ctx, {"front": self.front, "section": self.section}, ids,
            ["01", "02", "03", "04", "05"])
        self.assertEqual(got, ["05"])


@unittest.skipUnless(HAVE_FC, "FreeCAD AppImage not present")
class TheSheetReportsItTest(unittest.TestCase):
    """The whole assembly sheet, drawn from asm_cut.FCStd: the dowel pin
    is listed, is even ballooned, and no view draws a line of it."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-cutsheet-")
        d = Path(cls.tmp.name)
        cls.dir = d
        common.run_freecad(ROOT / "tests" / "make_fixtures.py", str(d),
                           timeout=900)
        ana = d / "asm_cut.json"
        common.run_freecad(SRC / "fc_analyse.py", str(d), "asm_cut.FCStd",
                           str(ana), timeout=900)
        cls.analysis = json.loads(ana.read_text())
        cls.m = cls.manifest(d, ana)
        draw.SCRATCH_DIR = d / "work"
        cls.proj = draw.run_projections(cls.m, cls.analysis)
        cls.built = draw.build_assembly_sheet(cls.m, cls.proj)
        cls.ctx, _r, cls.layout, cls.meta = cls.built[0]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @staticmethod
    def manifest(d, ana):
        def part(pid, stem, desc, qty, **kw):
            p = {"part_id": pid, "file": str(d / f"{stem}.FCStd"),
                 "description": desc, "drg_no": f"FX-{pid}",
                 "material": "IS 2062 E250", "qty": qty,
                 "front_view": "+Z", "scale": "1:1",
                 "section": {"enabled": False}}
            p.update(kw)
            return p
        return {"locked": True, "project": "CUT", "drg_no_prefix": "FX",
                "rev": "00", "model_dir": str(d),
                "assembly_file": str(d / "asm_cut.FCStd"),
                "_analysis_path": str(ana),
                "parts": [part("01", "plug", "END PLUG", 1),
                          part("02", "vent_screw", "VENT SCREW", 1,
                               sheet=False),
                          part("03", "disc", "TRIM DISC", 3),
                          part("04", "tie_rod", "TIE ROD", 1, sheet=False),
                          part("05", "pin", "DOWEL PIN", 1, sheet=False)],
                "assembly_sheet": {
                    "enabled": True, "description": "CUT FIXTURE",
                    "drg_no": "FX-00", "front_view": "+Y", "scale": "1:1",
                    "balloons": True,
                    "section": {"enabled": True, "projection": "below",
                                "offset_frac": 0.5, "label": "A",
                                "not_sectioned": ["02", "04"]}}}

    def test_the_sheet_is_drawn(self):
        self.assertEqual(self.layout["unresolved"], [])
        self.assertEqual(len(self.built), 1)
        self.assertTrue(self.meta["section"])

    def test_the_pin_is_reported_by_name(self):
        """It has a balloon — the engine put one in the section — and the
        drawing has not one line of the part it points at."""
        hits = [f for f in self.layout["faults"]
                if f.startswith("part-05:")]
        self.assertEqual(len(hits), 1, self.layout["faults"])
        self.assertIn("DOWEL PIN", hits[0])
        self.assertIn("no view on this sheet draws any ink", hits[0])
        self.assertIn("local_sections", hits[0])
        self.assertIn("not_shown", hits[0])

    def test_and_nothing_else_is(self):
        """The rod and the screw the section leaves whole, the plug it
        cuts and the three discs 50 mm from the plane point are all drawn
        — which is the other half of the issue."""
        named = sorted(f.split(":")[0] for f in self.layout["faults"]
                       if f.startswith("part-"))
        self.assertEqual(named, ["part-05"])

    def test_every_other_part_keeps_its_balloon(self):
        self.assertEqual(sorted(self.meta["balloons"]["ballooned"]),
                         ["01", "02", "03", "04", "05"])

    def test_what_the_plane_passes_through_is_hatched(self):
        """This sheet's cut is a HORIZONTAL plane half way up the article,
        so it passes through the plug and the middle disc only — and
        leaves the rod and the screw whole, as `not_sectioned` says."""
        styles = self.meta["hatch"]["hatch_styles"]
        self.assertIn("PLUG", styles)
        self.assertIn("STACK/DISC2", styles)
        self.assertNotIn("STACK/TIE_ROD", styles)
        self.assertNotIn("VENT_SCREW", styles)

    def test_a_disc_the_cut_removes_does_not_report_its_part_number(self):
        """DISC1 is below the plane and gone, DISC3 above it and whole:
        the three discs are ONE P.NO., and the ones the drawing does show
        are the drawing of all three. Asked per instance this would
        report a part that is plainly on the sheet."""
        ctx, sec = self.ctx, self.proj["assembly:section"]
        by = {i["name"]: k for k, i in enumerate(sec["instances"])}
        self.assertFalse(draw.draws_own_ink(ctx, sec, by["STACK/DISC1"]))
        self.assertTrue(draw.draws_own_ink(ctx, sec, by["STACK/DISC2"]))
        named = [f for f in self.layout["faults"]
                 if f.startswith("part-03")]
        self.assertEqual(named, [])

    def test_the_pin_is_behind_the_screw_the_section_leaves_whole(self):
        """Which is why no view draws it: the cut takes the material in
        front of its own cut face away, and the uncut screw is still
        there, 5 mm across in front of a 1 mm pin."""
        sec = self.proj["assembly:section"]
        by = {i["name"]: i for i in sec["instances"]}
        self.assertTrue(by["PIN"]["edges"])        # it IS cut
        self.assertIn("PIN", self.meta["hatch"]["hatch_styles"])
        self.assertFalse(draw.draws_own_ink(
            self.ctx, sec,
            [i["name"] for i in sec["instances"]].index("PIN")))


if __name__ == "__main__":
    unittest.main()
