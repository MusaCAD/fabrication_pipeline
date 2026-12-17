# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A part no view shows, cut where it is (issue #45).

Run with:  python3 -m unittest discover -s tests -v

From the TF-07 float: a vent screw and its bonded seal inside an end plug
and BEHIND the cut plane, hinge pins inside the bosses of a tail, small
radial screws at an angle the one section plane never passes through. The
front view draws their hidden edges and nothing of their own; the section
cuts one plane and misses them; a detail can only enlarge what its parent
already draws. So the balloon landed on an edge the part shares with the
plug around it — "balloon-16: this view draws no ink that is this part's
alone", on the real sheet — and the sheet named the wrong part.

A LOCAL SECTION cuts the article where that part is: the whole assembly
projected along the front view's own sight with the material in front of
a stated plane removed, clipped to a region of the view, drawn IN PLACE
inside a freehand break line and hatched as the section is. The part is
then drawn, with a cut area of its own, and takes an ordinary balloon.

And when no cut can reach it, the sheet says so by name — or the manifest
answers that it never will (`not_shown`), and the part keeps its table
row with "NOT SHOWN, SEE NOTE" in the remarks and no balloon at all.
"""

import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import common  # noqa: E402
import draw  # noqa: E402
import musa_writer as mw  # noqa: E402

PLUG = (0.0, 0.0, 60.0, 40.0)           # the end plug, as the view draws it
# the vent screw, sunk in the plug's top face: its own top edge IS the
# plug's, which is the edge the balloon used to land on
SCREW = (18.0, 28.0, 26.0, 40.0)
REGION = ([22.0, 34.0], 10.0)           # where the local section cuts
# the same screw buried in the middle of the plug, where nothing of the
# view's own outline runs: every leader that reaches it crosses the plug
INNER = (26.0, 14.0, 34.0, 26.0)


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def rect_segs(r):
    x0, y0, x1, y1 = r
    return [seg((x0, y0), (x1, y0)), seg((x1, y0), (x1, y1)),
            seg((x1, y1), (x0, y1)), seg((x0, y1), (x0, y0))]


def box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def front_job(with_screw=True, screw=SCREW):
    """The plug as the front view draws it: its own outline, and the
    screw inside it drawn nowhere — its edges exist (the instance is
    projected alone, which is how the sheet tells one part's ink from
    another's) but none of them is in the view's visible ink."""
    insts = [{"name": "PLUG", "center": [30.0, 20.0],
              "edges": rect_segs(PLUG)}]
    if with_screw:
        insts.append({"name": "SCREW",
                      "center": [(screw[0] + screw[2]) / 2,
                                 (screw[1] + screw[3]) / 2],
                      "edges": rect_segs(screw)})
    return {"visible": rect_segs(PLUG), "hidden": rect_segs(screw),
            "instances": insts, "bounds": [[0.0, 0.0], [60.0, 40.0]]}


def local_job(screw=SCREW):
    """The same article with the material in front of the screw's plane
    taken away: the screw is drawn, and both it and the plug have a cut
    area of their own."""
    return {"visible": rect_segs(PLUG) + rect_segs(screw), "hidden": [],
            "bounds": [[0.0, 0.0], [60.0, 40.0]],
            "instances": [{"name": "PLUG", "center": [30.0, 20.0],
                           "edges": rect_segs(PLUG)},
                          {"name": "SCREW",
                           "center": [(screw[0] + screw[2]) / 2,
                                      (screw[1] + screw[3]) / 2],
                           "edges": rect_segs(screw)}],
            "hatch_groups": [
                {"outer": box(*PLUG), "holes": [box(*screw)],
                 "instance": "PLUG"},
                {"outer": box(*screw), "holes": [], "instance": "SCREW"}]}


def manifest(tmp: Path, local=None, not_shown=None, notes=None,
             with_screw=True, zones=None):
    parts = [{"part_id": "01", "file": "/m/plug.FCStd",
              "description": "END PLUG", "drg_no": "FX-01",
              "material": "POM-C", "qty": 1},
             {"part_id": "02", "file": "/m/screw.FCStd",
              "description": "HEX SCREW M5 x 8 (VENT)", "drg_no": "IS 1364",
              "material": "A4-70", "qty": 1, "sheet": False}]
    nodes = [{"name": "PLUG", "path": "PLUG", "label": "PLUG",
              "kind": "part", "target_file": "/m/plug.FCStd",
              "children": []}]
    usage = {"/m/plug.FCStd": {"qty": 1, "used_in": ["PLUG"]}}
    if with_screw:
        nodes.append({"name": "SCREW", "path": "SCREW", "label": "SCREW",
                      "kind": "part", "target_file": "/m/screw.FCStd",
                      "children": []})
        usage["/m/screw.FCStd"] = {"qty": 1, "used_in": ["SCREW"]}
    apath = tmp / "analysis.json"
    common.write_json(apath, {
        "parts": [], "assembly": {
            "instances": nodes, "part_usage": usage, "joints": [],
            "issues": [], "file": "", "document": "",
            "workbench": "Assembly", "bbox_min": [0, 0, 0],
            "bbox_max": [60, 40, 40]}})
    asm = {"enabled": True, "drg_no": "FX-00", "description": "END ASSEMBLY",
           "scale": "1:1", "front_view": "+Y", "balloons": True,
           "front_extent_dims": False, "pictorial": False}
    if local is not None:
        asm["local_sections"] = local
    if zones is not None:
        asm["zones"] = zones
    if not_shown is not None:
        asm["not_shown"] = not_shown
    if notes is not None:
        asm["fab_notes"] = notes
    return {"locked": True, "project": "FIXTURE", "drg_no_prefix": "FX",
            "drawn_by": "Er. P. PRANAY", "rev": "00", "model_dir": str(tmp),
            "assembly_file": "", "parts": parts, "assembly_sheet": asm,
            "_analysis_path": str(apath)}


SPEC = {"label": "S1", "center": REGION[0], "radius": REGION[1],
        "depth_frac": 0.6, "balloons": ["02"]}


def build(local=None, screw=SCREW, **kw):
    tmp = tempfile.TemporaryDirectory(prefix="fabpipe-local-")
    m = manifest(Path(tmp.name), local=local, **kw)
    proj = {"assembly:front": front_job(kw.get("with_screw", True), screw)}
    for spec in local or []:
        proj[f"assembly:local:{spec['label']}"] = local_job(screw)
    built = draw.build_assembly_sheet(m, proj)
    ctx, _replaced, lay, meta = built[0]
    return ctx, lay, meta, ctx.render(), tmp


def polylines(text):
    """(closed, [points]) of every POLYLINE record."""
    out = []
    for line in text.splitlines():
        t = line.split()
        if t and t[0] == "POLYLINE":
            n = int(t[2])
            pts = [(float(t[3 + 2 * i]), float(t[4 + 2 * i]))
                   for i in range(n)]
            out.append((t[1] == "1", pts))
    return out


def lines(text):
    out = []
    for line in text.splitlines():
        t = line.split()
        if t and t[0] == "LINE":
            out.append(((float(t[1]), float(t[2])),
                        (float(t[3]), float(t[4]))))
    return out


def view_offset(text):
    """Where the front view sits on the sheet, read off the plug's own
    bottom edge — the one horizontal line as long as the plug is wide
    (the sheet is drawn 1:1, so a unit is a millimetre)."""
    want = PLUG[2] - PLUG[0]
    cands = [(min(a[0], b[0]), a[1]) for a, b in lines(text)
             if abs(a[1] - b[1]) < 1e-9
             and abs(abs(a[0] - b[0]) - want) < 1e-6]
    assert len(cands) == 1, cands
    return cands[0]


def leaders(text):
    out = []
    for line in text.splitlines():
        t = line.split()
        if t and t[0] == "LEADER":
            out.append(((float(t[1]), float(t[2])),
                        (float(t[3]), float(t[4]))))
    return out


# --------------------------------------------------- the ink it takes away

class PunchTest(unittest.TestCase):
    """The material in front of the plane is gone, so the view's own ink
    in the region goes with it."""

    def test_a_line_through_the_region_keeps_only_its_ends(self):
        got = draw.clip_prims_outside([seg((-10.0, 0.0), (10.0, 0.0))],
                                      (0.0, 0.0), 5.0)
        self.assertEqual(len(got), 2)
        self.assertEqual(sorted(round(p, 6) for g in got
                                for p in (g["a"][0], g["b"][0])),
                         [-10.0, -5.0, 5.0, 10.0])

    def test_a_line_clear_of_it_is_untouched(self):
        got = draw.clip_prims_outside([seg((-10.0, 9.0), (10.0, 9.0))],
                                      (0.0, 0.0), 5.0)
        self.assertEqual(got, [{"t": "seg", "a": [-10.0, 9.0],
                                "b": [10.0, 9.0]}])

    def test_a_circle_inside_the_region_is_gone(self):
        self.assertEqual(draw.clip_prims_outside(
            [{"t": "circle", "c": [0.0, 0.0], "r": 3.0}], (0.0, 0.0), 5.0),
            [])

    def test_a_circle_across_the_boundary_keeps_its_outside_arc(self):
        got = draw.clip_prims_outside(
            [{"t": "circle", "c": [0.0, 0.0], "r": 8.0}], (8.0, 0.0), 4.0)
        self.assertEqual([g["t"] for g in got], ["arc"])
        self.assertLess(got[0]["a1"] - got[0]["a0"], 2.0 * math.pi)

    def test_the_instances_lose_that_ink_too(self):
        """A balloon must not land in the region on ink the sheet no
        longer draws."""
        punched = draw.punch_regions(front_job(), [((30.0, 20.0), 50.0)])
        self.assertEqual(punched["visible"], [])
        self.assertEqual([i["edges"] for i in punched["instances"]],
                         [[], []])
        self.assertEqual(front_job()["visible"], rect_segs(PLUG),
                         "the job it was given is not touched")


class LocalJobTest(unittest.TestCase):

    def test_it_is_the_cut_clipped_to_the_region_in_place(self):
        job = draw.local_section_job(local_job(), SPEC)
        self.assertTrue(job["local"])
        self.assertNotIn("detail", job)
        # the region's centre is the job's own origin, at full size
        self.assertAlmostEqual(job["bounds"][1][0], REGION[1])

    def test_a_cut_draws_no_hidden_edges(self):
        src = local_job()
        src["hidden"] = rect_segs(SCREW)
        self.assertEqual(draw.local_section_job(src, SPEC)["hidden"], [])

    def test_each_cut_part_keeps_its_name_through_the_clip(self):
        job = draw.local_section_job(local_job(), SPEC)
        self.assertEqual(sorted(g["instance"] for g in job["hatch_groups"]),
                         ["PLUG", "SCREW"])


# ------------------------------------------------------- the whole sheet

class WithoutTheCutTest(unittest.TestCase):
    """What the sheet did before: the screw is in the view but nothing of
    it is drawn, so its arrow lands on the plug's own edge."""

    @classmethod
    def setUpClass(cls):
        cls.ctx, cls.lay, cls.meta, cls.text, cls.tmp = build()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_balloon_lands_on_ink_it_does_not_own(self):
        bad = [f for f in self.lay["faults"] if "balloon-2:" in f]
        self.assertTrue(bad, self.lay["faults"])
        self.assertIn("no ink that is this part's alone", bad[0])

    def test_and_the_fault_names_the_cut_as_a_way_out(self):
        bad = [f for f in self.lay["faults"] if "balloon-2:" in f][0]
        self.assertIn("local section", bad)


class WithTheCutTest(unittest.TestCase):
    """The same sheet with the region cut: the screw is drawn, hatched
    and ballooned there."""

    @classmethod
    def setUpClass(cls):
        cls.ctx, cls.lay, cls.meta, cls.text, cls.tmp = build([SPEC])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_sheet_says_it_drew_the_cut(self):
        self.assertEqual(self.meta["local_sections"], ["S1"])

    def test_the_balloon_goes_into_the_cut_and_faults_nothing(self):
        self.assertEqual([f for f in self.lay["faults"]
                          if "balloon-2:" in f], [])
        self.assertEqual(self.meta["balloons"]["ballooned"]["02"],
                         "local:S1")

    def test_its_arrow_lands_inside_the_region(self):
        """The one place on the sheet that is this part and nothing
        else: inside the cut made for it."""
        ox, oy = view_offset(self.text)
        cx, cy = ox + REGION[0][0], oy + REGION[0][1]
        tips = [t for t, _k in leaders(self.text)]
        near = [t for t in tips
                if math.hypot(t[0] - cx, t[1] - cy) <= REGION[1] + 1e-6]
        self.assertEqual(len(near), 1, tips)

    def test_the_region_is_bounded_by_a_freehand_break_line(self):
        loops = [pts for closed, pts in polylines(self.text) if closed]
        waves = [pts for pts in loops
                 if len(pts) == 8 * draw.LOCAL_BREAK_WAVES]
        self.assertEqual(len(waves), 1, "one break line")
        pts = waves[0]
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        rs = [math.hypot(p[0] - cx, p[1] - cy) for p in pts]
        # wavy, not a circle: the radius rises and falls about the region's
        self.assertGreater(max(rs) - min(rs), 1e-6)
        self.assertAlmostEqual((max(rs) + min(rs)) / 2.0, REGION[1],
                               places=3)

    def test_both_cut_parts_are_hatched_and_told_apart(self):
        rep = self.meta["hatch"].get("local", {}).get("S1")
        self.assertTrue(rep, self.meta["hatch"])
        styles = rep.get("hatch_styles") or {}
        self.assertEqual(len(set(styles.values())), 2, styles)

    def test_the_views_own_top_edge_is_broken_over_the_region(self):
        """The plug's top face runs the width of the view and through the
        region; the material in front of the plane came away, so what is
        drawn is its two ends and nothing between them."""
        ox, oy = view_offset(self.text)
        y = oy + PLUG[3]
        along = sorted((round(min(a[0], b[0]) - ox, 6),
                        round(max(a[0], b[0]) - ox, 6))
                       for a, b in lines(self.text)
                       if abs(a[1] - y) < 1e-6 and abs(b[1] - y) < 1e-6)
        cx, r = REGION[0][0], REGION[1]
        half = round(math.sqrt(r * r - (PLUG[3] - REGION[0][1]) ** 2), 6)
        # what the VIEW draws of that edge: its two ends, each stopping
        # where the region begins. What lies between them is the CUT's own
        # ink — the plug's section boundary at that depth, which the local
        # projection draws.
        self.assertIn((0.0, cx - half), along)
        self.assertIn((cx + half, PLUG[2]), along)
        self.assertEqual([sp for sp in along
                          if sp[0] < cx - half < sp[1]
                          or sp[0] < cx + half < sp[1]], [],
                         "nothing the view drew runs into the region")


DEEP = {"label": "S2", "center": [30.0, 20.0], "radius": 8.0,
        "depth_frac": 0.6}         # no `balloons`: the plan finds it


class DeepInsideTheViewTest(unittest.TestCase):
    """A region in the MIDDLE of the view, which is where a buried part
    is: every leader that reaches it crosses the outline around it, and
    the cut's ink is that view's own ink — so no balloon of its is
    blocked for crossing the view it sits on."""

    @classmethod
    def setUpClass(cls):
        cls.ctx, cls.lay, cls.meta, cls.text, cls.tmp = build(
            [DEEP], screw=INNER)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_balloon_is_placed_there_all_the_same(self):
        self.assertEqual([u for u in self.lay["unresolved"]
                          if "balloon" in u], [])
        self.assertEqual(self.meta["balloons"]["ballooned"]["02"],
                         "local:S2")

    def test_the_cut_was_made_for_a_part_it_does_not_list(self):
        """`balloons` is not needed: a part the front view cannot point
        at takes the cut that shows it (balloon_plan ranks the views by
        what the arrow can land on)."""
        self.assertNotIn("balloons", DEEP)


class NoViewAtAllTest(unittest.TestCase):
    """A part no view holds at all: the fault names it, and `not_shown`
    answers it."""

    def test_the_fault_names_the_part_and_the_levers(self):
        _ctx, lay, meta, _text, tmp = build(with_screw=False)
        bad = [u for u in lay["unresolved"] if "balloon-02" in u]
        self.assertEqual(len(bad), 1, lay["unresolved"])
        for want in ("HEX SCREW M5 x 8 (VENT)", "local_sections",
                     "balloon_in", "not_shown"):
            self.assertIn(want, bad[0])
        self.assertEqual(meta["balloons"]["not_shown"], ["02"])
        tmp.cleanup()

    def test_not_shown_keeps_the_row_and_drops_the_balloon(self):
        _ctx, lay, meta, text, tmp = build(
            with_screw=False, not_shown=["02"],
            notes=["THE VENT SCREW AND ITS BONDED SEAL GO IN THE HEAD "
                   "PLUG, HAND-TIGHT."])
        self.assertEqual([u for u in lay["unresolved"]
                          if "balloon" in u], [])
        self.assertEqual(meta["balloons"]["listed_only"], ["02"])
        row = [c for c in meta["parts_table"]["cells"]
               if c["pno"] == "2"][0]
        self.assertEqual(row["remarks"], draw.NOT_SHOWN_REMARK)
        # printed in the cell, wrapped as every cell is
        self.assertIn("NOT SHOWN,", text)
        self.assertIn("SEE NOTE", text)
        tmp.cleanup()

    def test_a_part_a_view_does_show_may_still_be_listed_only(self):
        """The screw IS in the front view here, and `not_shown` says the
        sheet does not balloon it: no balloon, no fault, and the row
        carries it."""
        _ctx, lay, meta, _text, tmp = build(
            not_shown=["02"], notes=["IT GOES IN THE HEAD PLUG."])
        self.assertNotIn("02", meta["balloons"]["ballooned"])
        self.assertEqual([f for f in lay["faults"] if "balloon-2:" in f],
                         [])
        self.assertEqual([u for u in lay["unresolved"] if "balloon" in u],
                         [])
        row = [c for c in meta["parts_table"]["cells"]
               if c["pno"] == "2"][0]
        self.assertEqual(row["remarks"], draw.NOT_SHOWN_REMARK)
        tmp.cleanup()

    def test_a_stated_remark_is_kept_over_the_default(self):
        tmp = tempfile.TemporaryDirectory()
        m = manifest(Path(tmp.name), not_shown=["02"], notes=["SEE NOTE 1."])
        m["parts"][1]["remarks"] = "BONDED SEAL, HAND-TIGHT"
        row = draw.parts_row_cells(
            {"kind": "part", "part": m["parts"][1], "qty": 1},
            {"parts": []}, m)
        self.assertEqual(row["remarks"], "BONDED SEAL, HAND-TIGHT")
        tmp.cleanup()

    def test_the_lock_reads_the_cut_the_manifest_asks_for(self):
        """A region the sheet cannot draw is refused where it can still
        be put right."""
        import manifest as mf
        base = {"parts": [{"part_id": "02"}],
                "assembly_sheet": {"enabled": True, "scale": "1:1",
                                   "front_view": "+Y"}}

        def problems(*specs):
            m = {"parts": base["parts"],
                 "assembly_sheet": dict(base["assembly_sheet"],
                                        local_sections=list(specs))}
            return mf.assembly_sheet_problems(m)

        good = {"label": "S1", "center": [10.0, 0.0], "radius": 8.0,
                "depth_frac": 0.4}
        self.assertEqual(problems(good), [])
        self.assertTrue(any("radius" in p for p in
                            problems(dict(good, radius=0))))
        self.assertTrue(any("depth_frac" in p for p in
                            problems(dict(good, depth_frac=1.5))))
        self.assertTrue(any("center" in p for p in
                            problems(dict(good, center="middle"))))
        self.assertTrue(any("cut from the front view" in p for p in
                            problems(dict(good, of="section"))))
        self.assertTrue(any("that label" in p for p in
                            problems(good, dict(good))))
        self.assertTrue(any("no such part" in p for p in
                            problems(dict(good, balloons=["77"]))))

    def test_the_lock_wants_a_note_for_a_row_that_points_at_one(self):
        import manifest as mf
        m = {"parts": [{"part_id": "02"}],
             "assembly_sheet": {"enabled": True, "scale": "1:1",
                                "front_view": "+Y", "not_shown": ["02"]}}
        self.assertTrue(any("fab_notes" in p for p in
                            mf.assembly_sheet_problems(m)))
        m["assembly_sheet"]["fab_notes"] = ["IT GOES IN THE PLUG."]
        self.assertEqual(mf.assembly_sheet_problems(m), [])


# ------------------------------------------- a zone inside the region

class AZoneInsideTheRegionTest(unittest.TestCase):
    """A zone in the broken-out region (issue #81): the plan of a face
    hidden under another part, drawn with the cover broken away. A local
    section is drawn IN PLACE, inside its own freehand boundary, so it is
    a region of the front view and not a view beside it — a zone inside
    it was refused whichever view it was stated on."""

    CIRCLE = {"shape": "circle", "center": [0.0, 0.0], "r": 3.0,
              "label": "CONTACT"}
    RING = {"shape": "annulus", "center": [0.0, 0.0], "r": 5.5,
            "r2": 7.0, "label": "SEAL FACE"}

    def faults(self, zones):
        ctx, lay, _meta, text, tmp = build(local=[SPEC], zones=zones)
        tmp.cleanup()
        return [f for f in lay.get("faults") or [] if f.startswith("zone-")]

    def test_stated_on_the_local_section_it_is_drawn_there(self):
        zones = [dict(self.CIRCLE, view="local:S1"),
                 dict(self.RING, view="local:S1")]
        self.assertEqual(self.faults(zones), [])

    def test_stated_on_the_front_view_inside_the_region_too(self):
        c = REGION[0]
        zones = [dict(self.CIRCLE, view="front", center=c),
                 dict(self.RING, view="front", center=c)]
        self.assertEqual(self.faults(zones), [])

    def test_it_is_really_drawn_where_the_region_is(self):
        zones = [dict(self.CIRCLE, view="local:S1")]
        ctx, _lay, _meta, text, tmp = build(local=[SPEC], zones=zones)
        tmp.cleanup()
        ox, oy = view_offset(text)
        want = (ox + REGION[0][0], oy + REGION[0][1], 3.0)
        circles = [tuple(float(v) for v in ln.split()[1:4])
                   for ln in text.splitlines() if ln.startswith("CIRCLE ")]
        self.assertTrue(any(abs(c[0] - want[0]) < 1e-6
                            and abs(c[1] - want[1]) < 1e-6
                            and abs(c[2] - want[2]) < 1e-6
                            for c in circles), circles)

    def test_one_crossing_the_boundary_from_the_front_still_fails(self):
        c = [REGION[0][0] + 8.0, REGION[0][1]]
        said = " ".join(self.faults([dict(self.CIRCLE, view="front",
                                          center=c)]))
        self.assertIn("crosses the boundary of local:S1", said)

    def test_and_one_reaching_out_of_the_region(self):
        said = " ".join(self.faults([dict(self.CIRCLE, view="local:S1",
                                          r=REGION[1] + 2.0)]))
        self.assertIn("reaches out of local:S1 into the front view", said)

    def test_a_front_zone_clear_of_the_region_is_the_front_view_s(self):
        zones = [{"view": "front", "shape": "rect", "a": [40.0, 2.0],
                  "b": [56.0, 10.0], "label": "KEEP OUT"}]
        self.assertEqual(self.faults(zones), [])


class ZoneInsideTest(unittest.TestCase):
    def ring(self, c, r, n=48):
        pts = [(c[0] + r * math.cos(2 * math.pi * i / n),
                c[1] + r * math.sin(2 * math.pi * i / n))
               for i in range(n + 1)]
        return list(zip(pts, pts[1:]))

    def test_inside_outside_and_across(self):
        self.assertIs(draw.zone_inside(self.ring((0, 0), 3), (0, 0), 10),
                      True)
        self.assertIs(draw.zone_inside(self.ring((30, 0), 3), (0, 0), 10),
                      False)
        self.assertIsNone(draw.zone_inside(self.ring((9, 0), 3), (0, 0),
                                           10))

    def test_a_rect_crossing_with_every_corner_outside(self):
        segs = [((-20, -2), (20, -2)), ((20, -2), (20, 2)),
                ((20, 2), (-20, 2)), ((-20, 2), (-20, -2))]
        self.assertIsNone(draw.zone_inside(segs, (0, 0), 10))


if __name__ == "__main__":
    unittest.main()
