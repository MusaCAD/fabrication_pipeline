# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A swept wire with rounded bends projects — issue #96.

fc_project moved every shape into the view frame with transformGeometry,
which converts every surface to a B-spline, and OCC refuses to convert a
torus face whose v range comes out one rounding past 2 pi: the rounded
bend of a hook-up wire whose range starts part way round (3.28 .. 9.56).
The whole view died with Convert_TorusToBSplineSurface, and a general
arrangement with routed wires could not be drawn at all.

Three layers:
  * inside FreeCAD, fc_project.to_view and project_shape on the wire the
    issue reproduces with, point for point: the faces that convert are
    converted, the refused bend is rebuilt over one period, nothing is
    dropped, the warning names the face, and no stray ring is drawn;
  * the whole assembly sheet, through samples/sample_swept_wires.py: the
    real model, analysis, projections, composer and both checks;
  * /draw's own reporting, with FreeCAD stubbed.
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / "samples"))

import common                      # noqa: E402
import draw                        # noqa: E402

HAVE_FC = common.FREECAD_APPIMAGE.exists()
WIRE_R = 0.675
# Area is integrated on the converted B-spline faces, which reads the
# five faces that always converted 0.26 % over the model's own; the
# smallest face of the wire — an end cap, pi r^2 = 1.43 mm^2 — is 1.1 %
# of it, so a dropped face cannot hide inside this.
AREA_FRAC = 0.01

# Run INSIDE FreeCAD: every question the tests ask, answered as JSON.
PROBE = r'''
import json, math, os, sys
sys.path.insert(0, os.environ["FABPIPE_SRC"])
import FreeCAD, Part, TechDraw
# fc_project runs its main() when FABPIPE_ARGS is set: take it first
OUT = json.loads(os.environ.pop("FABPIPE_ARGS"))[0]
import fc_project
V = FreeCAD.Vector

def corner(p0, p1, p2, r):
    d1 = p1 - p0; d1.normalize(); d2 = p2 - p1; d2.normalize()
    s, e = p1 - d1 * r, p1 + d2 * r
    mid = d1 - d2; mid.normalize()
    return s, Part.Arc(s, s + d2 * r + mid * r, e).toShape(), e

def pipe(pts, r=0.675, bend=1.998):
    edges, start = [], pts[0]
    for i in range(1, len(pts) - 1):
        s, arc, e = corner(pts[i - 1], pts[i], pts[i + 1], bend)
        edges += [Part.LineSegment(start, s).toShape(), arc]
        start = e
    edges.append(Part.LineSegment(start, pts[-1]).toShape())
    ring = Part.Wire([Part.makeCircle(r, pts[0], V(0, 0, 1))])
    return Part.Wire(edges).makePipeShell([ring], True, False)

# the issue's own reproduction, point for point
WIRE = pipe([V(19.0, 0.0, 44.0), V(19.0, 0.0, 46.3),
             V(-3.1113, -3.1113, 46.3), V(-3.1113, -3.1113, 52.4)])
BOX = Part.makeBox(30, 20, 8, V(-15, -10, 36))
VIEWS = [((0, 0, 1), (0, 1, 0)), ((0, 0, -1), (0, 1, 0)),
         ((0, 1, 0), (0, 0, 1)), ((0, -1, 0), (0, 0, 1)),
         ((1, 0, 0), (0, 0, 1)), ((-1, 0, 0), (0, 0, 1))]
M = fc_project.to_view_matrix((0, 1, 0), (0, 0, 1))
res = {}

def refuses(s):
    try:
        s.transformGeometry(FreeCAD.Matrix())
        return False
    except Exception:
        return True

def full_circles(prims):
    return [p["r"] for p in prims if p["t"] == "circle"]

def views_of(shape, name):
    out = []
    for vd, up in VIEWS:
        w = []
        vis, hid = fc_project.project_shape(shape, vd, up, w, name)
        out.append({"vis": len(vis), "hid": len(hid),
                    "bounds": fc_project.bounds_of(vis),
                    "circles": full_circles(vis + hid), "warn": w})
    return out

res["refuses"] = refuses(WIRE)
res["face_count"] = len(WIRE.Faces)
res["area"] = WIRE.Area

# (a box is no measure of either: a converted face's is its B-spline
# poles', an exact torus's is OCC's conservative one — the projected
# outline is what the tests measure)
w = []
moved = fc_project.to_view(WIRE, M, "WIRE", w)
res["pipe"] = {"warn": w, "faces": len(moved.Faces), "area": moved.Area,
               "type": moved.ShapeType, "shells": len(moved.Shells)}
res["pipe_views"] = views_of(WIRE, "WIRE")
res["no_warn_list"] = len(fc_project.to_view(WIRE, M).Faces)

# a shape that converts takes the path it always took, to the face
w = []
got = fc_project.to_view(BOX, M, "BOX", w)
old = BOX.transformGeometry(M)
res["box"] = {"warn": w,
              "same": [f.Surface.TypeId for f in got.Faces]
                      == [f.Surface.TypeId for f in old.Faces]
                      and abs(got.Volume - old.Volume) < 1e-9}
vis, hid = fc_project.project_shape(BOX, (0, 1, 0), (0, 0, 1))
g = TechDraw.projectEx(old, V(0, 0, 1))
ov, oh = [], []
for gi, grp in enumerate(g):
    for e in grp.Edges:
        p = fc_project.classify_edge(e)
        if p is not None:
            (ov if gi < len(g) / 2 else oh).append(p)
res["box_same_prims"] = (vis == ov and hid == oh)

# a compound: only the child that refuses is taken apart, by its own name
w = []
comp = fc_project.to_view(Part.makeCompound([BOX, WIRE]), M, "asm", w,
                          ["BLOCK", "SUB/WIRE"])
res["compound"] = {"warn": w, "faces": len(comp.Faces)}
w = []
fc_project.to_view(Part.makeCompound([BOX, WIRE]), M, "asm", w)
res["compound_unnamed"] = w
w = []
fc_project.to_view(Part.makeCompound([BOX, WIRE]), M, "", w)
res["compound_nameless"] = w

# _one_period: the same face over one period, or nothing
res["refused_faces"] = [i + 1 for i, f in enumerate(WIRE.Faces)
                        if refuses(f)]
f4 = [WIRE.Faces[i - 1] for i in res["refused_faces"]]
r = fc_project._one_period(f4[0])
res["one_period_torus"] = None if r is None else [r.Area, f4[0].Area]
cyl = Part.makeCylinder(5, 20)
side = [f for f in cyl.Faces if "Cylinder" in f.Surface.TypeId][0]
r = fc_project._one_period(side)
res["one_period_cylinder"] = None if r is None else [r.Area, side.Area]
holed = cyl.cut(Part.makeCylinder(1, 20, V(0, -10, 10), V(0, 1, 0)))
hside = [f for f in holed.Faces if "Cylinder" in f.Surface.TypeId
         and abs(f.Surface.Radius - 5) < 1e-9][0]
res["one_period_holed"] = fc_project._one_period(hside) is not None
res["one_period_plane"] = fc_project._one_period(BOX.Faces[0]) is not None
half = Part.makeCylinder(5, 20, V(0, 0, 0), V(0, 0, 1), 180)
hface = [f for f in half.Faces if "Cylinder" in f.Surface.TypeId][0]
res["one_period_half"] = fc_project._one_period(hface) is not None

# the exact surface: where the face cannot be rebuilt as itself
keep = fc_project._one_period
fc_project._one_period = lambda f: None
w = []
moved = fc_project.to_view(WIRE, M, "WIRE", w)
res["exact"] = {"warn": w, "faces": len(moved.Faces), "area": moved.Area}
fc_project._one_period = keep

# a rebuilt face the conversion still refuses goes to its exact surface
conv = fc_project._convert
def refuse_all(s, m):
    raise RuntimeError("refused")
fc_project._convert = refuse_all
w = []
moved = fc_project.to_view(Part.makeCylinder(5, 20), M, "CYL", w)
res["refuse_all"] = {"warn": w, "faces": len(moved.Faces)}
# and a shape with no faces: its curves, moved exactly
w = []
moved = fc_project.to_view(Part.makeCircle(3, V(1, 2, 3)), M, "RING", w)
ex = Part.makeCircle(3, V(1, 2, 3)); ex.transformShape(M, True)
res["curves"] = {"warn": w, "edges": len(moved.Edges),
                 "same": abs(moved.Length - ex.Length) < 1e-9
                         and (moved.BoundBox.Center
                              - ex.BoundBox.Center).Length < 1e-9}
fc_project._convert = conv

# a section through the refused bend: cut, hatched and projected
w = []
cut = fc_project.section_cut(WIRE, [5, -1.5, 46.3], [0, -1, 0])
vis, hid = fc_project.project_shape(cut, (0, -1, 0), (0, 0, 1), w, "WIRE")
loops = fc_project.section_loops(WIRE, [5, -1.5, 46.3], [0, -1, 0],
                                 (0, -1, 0), (0, 0, 1), None, w, "WIRE")
res["section"] = {"vis": len(vis), "loops": len(loops), "warn": w}

with open(OUT, "w") as f:
    json.dump(res, f)
print("PROBE_DONE", flush=True)
sys.stdout.flush()
os._exit(0)
'''


@unittest.skipUnless(HAVE_FC, "FreeCAD AppImage not present")
class TheWireProjectsTest(unittest.TestCase):
    """fc_project itself, on the wire the issue reproduces with."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-wire96-")
        d = Path(cls.tmp.name)
        script = d / "probe.py"
        script.write_text(PROBE)
        out = d / "probe.json"
        os.environ["FABPIPE_SRC"] = str(SRC)
        try:
            common.run_freecad(script, str(out), timeout=600)
        finally:
            os.environ.pop("FABPIPE_SRC", None)
        cls.r = json.loads(out.read_text())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_fixture_still_reproduces_the_fault(self):
        """Without this the rest proves nothing: the wire must still be
        one OCC refuses to convert, and on the face the issue names."""
        self.assertTrue(self.r["refuses"])
        self.assertEqual(self.r["refused_faces"], [4])

    def test_the_view_is_drawn_and_nothing_is_dropped(self):
        p = self.r["pipe"]
        self.assertEqual(p["faces"], self.r["face_count"])
        self.assertAlmostEqual(p["area"], self.r["area"],
                               delta=AREA_FRAC * self.r["area"])
        # the faces are sewn back into ONE shell, so the edges they share
        # are drawn once
        self.assertEqual(p["type"], "Shell")
        self.assertEqual(p["shells"], 1)

    def test_the_warning_names_the_face_and_what_was_done(self):
        w = self.r["pipe"]["warn"]
        self.assertEqual(len(w), 1, w)
        self.assertTrue(w[0].startswith("WIRE: Face4 (torus) "), w[0])
        self.assertIn("Convert_TorusToBSplineSurface", w[0])
        self.assertIn("rebuilt on its own surface over one period", w[0])
        self.assertIn("nothing left out", w[0])

    def test_every_view_projects_with_no_ring(self):
        """From every side the wire's outline is drawn, and the only full
        circles are the wire's own ends. A ring the size of the bend is
        what OCC drew from the exact torus — the seam a second time."""
        for v in self.r["pipe_views"]:
            self.assertGreater(v["vis"], 0)
            self.assertEqual(len(v["warn"]), 1)
            for r in v["circles"]:
                self.assertLess(r, WIRE_R + 0.01, v)

    def test_the_outline_is_the_whole_wire(self):
        """Looking down: from the start at x 19 out to the radius, to the
        far end at -3.11 out to the radius — the refused bend included."""
        (x0, y0), (x1, y1) = self.r["pipe_views"][0]["bounds"]
        self.assertAlmostEqual(x0, -19.0 - WIRE_R, delta=0.02)
        self.assertAlmostEqual(x1, 3.1113 + WIRE_R, delta=0.02)
        self.assertAlmostEqual(y1, WIRE_R, delta=0.02)
        self.assertAlmostEqual(y0, -3.1113 - WIRE_R, delta=0.02)

    def test_no_warning_list_is_no_harm(self):
        self.assertEqual(self.r["no_warn_list"], self.r["face_count"])

    def test_a_shape_that_converts_takes_the_old_path_exactly(self):
        self.assertEqual(self.r["box"]["warn"], [])
        self.assertTrue(self.r["box"]["same"])
        self.assertTrue(self.r["box_same_prims"])

    def test_in_a_compound_only_the_refusing_child_is_named(self):
        c = self.r["compound"]
        self.assertEqual(c["faces"], 6 + self.r["face_count"])
        self.assertEqual(len(c["warn"]), 1)
        self.assertTrue(c["warn"][0].startswith("SUB/WIRE: Face4"))
        self.assertNotIn("BLOCK", c["warn"][0])

    def test_an_unnamed_child_is_named_by_its_place(self):
        self.assertTrue(self.r["compound_unnamed"][0].startswith(
            "asm[2]: Face4"), self.r["compound_unnamed"])
        self.assertTrue(self.r["compound_nameless"][0].startswith(
            "shape[2]: Face4"), self.r["compound_nameless"])

    def test_one_period_is_the_same_face_or_nothing(self):
        got, want = self.r["one_period_torus"]
        self.assertAlmostEqual(got, want, places=6)
        got, want = self.r["one_period_cylinder"]
        self.assertAlmostEqual(got, want, places=6)
        # a hole through it: not its rectangle, so not the same face
        self.assertFalse(self.r["one_period_holed"])
        # nothing to trim: a plane, a half cylinder
        self.assertFalse(self.r["one_period_plane"])
        self.assertFalse(self.r["one_period_half"])

    def test_a_face_that_cannot_be_rebuilt_is_drawn_exactly(self):
        e = self.r["exact"]
        self.assertEqual(e["faces"], self.r["face_count"])
        self.assertAlmostEqual(e["area"], self.r["area"],
                               delta=AREA_FRAC * self.r["area"])
        self.assertEqual(len(e["warn"]), 1)
        self.assertIn("Face4 (torus)", e["warn"][0])
        self.assertIn("drawn from its exact surface", e["warn"][0])

    def test_a_rebuilt_face_still_refused_is_drawn_exactly(self):
        a = self.r["refuse_all"]
        self.assertEqual(a["faces"], 3)
        self.assertEqual(len(a["warn"]), 1, a["warn"])
        w = a["warn"][0]
        self.assertTrue(w.startswith("CYL: Face1 (cylinder), Face2 (plane), "
                                     "Face3 (plane) "), w)
        self.assertIn("drawn from its exact surface", w)
        self.assertNotIn("rebuilt", w)

    def test_a_shape_with_no_faces_keeps_its_curves(self):
        c = self.r["curves"]
        self.assertEqual(c["edges"], 1)
        self.assertTrue(c["same"])
        self.assertEqual(len(c["warn"]), 1)
        self.assertIn("RING: its edge", c["warn"][0])
        self.assertIn("exact curves", c["warn"][0])

    def test_a_section_through_the_wire_is_drawn(self):
        s = self.r["section"]
        self.assertGreater(s["vis"], 0)
        self.assertGreaterEqual(s["loops"], 1)


@unittest.skipUnless(HAVE_FC, "FreeCAD AppImage not present")
class TheGeneralArrangementIsDrawnTest(unittest.TestCase):
    """The assembly sheet the issue was blocking, drawn the whole way:
    the real model (samples/make_wire_model.py), the real analysis, the
    real projections, the composer and both checks."""

    @classmethod
    def setUpClass(cls):
        import sample_swept_wires as sample
        cls.sample = sample
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-wireasm-")
        cls.dir = Path(cls.tmp.name)
        cls.scratch = draw.SCRATCH_DIR
        with redirect_stdout(io.StringIO()) as cls.log:
            cls.info = sample.build(cls.dir)
        cls.values, cls.live = sample.check(cls.info)
        # the part's own sheet, straight through fc_project
        meta = cls.info["meta"]
        req, out = cls.dir / "part_req.json", cls.dir / "part_out.json"
        common.write_json(req, {"jobs": [
            {"id": "wire_a:front", "file": meta["parts"]["wire_a"],
             "view_dir": [0, 1, 0], "up": [0, 0, 1], "section": None},
            {"id": "wire_a:section", "file": meta["parts"]["wire_a"],
             "view_dir": [0, 0, -1], "up": [0, 1, 0],
             # above the refused bend, which the cut leaves as it is
             # (a plane through it rebuilds the face, and that converts)
             "section": {"plane_point": [5, 0, 50.0],
                         "plane_normal": [0, 0, 1]}},
            {"id": "wire_b:front", "file": meta["parts"]["wire_b"],
             "view_dir": [0, 1, 0], "up": [0, 0, 1], "section": None}]})
        common.run_freecad(SRC / "fc_project.py", str(req), str(out),
                           timeout=600)
        cls.part = {j["id"]: j for j in common.read_json(out)["jobs"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_model_still_reproduces_the_fault(self):
        self.assertEqual(self.info["meta"]["refuses"],
                         {"wire_a": True, "wire_b": False})

    def test_both_views_are_projected(self):
        for v in ("assembly:front", "assembly:section"):
            self.assertNotIn("error", self.info["proj"][v])
            self.assertTrue(self.info["proj"][v]["visible"])

    def test_the_wire_is_named_in_each_view_and_nothing_else_is(self):
        w = self.info["warnings"]
        self.assertEqual(len(w), 2, w)
        self.assertTrue(w[0].startswith("assembly:front: WIRE_A: Face4 "))
        self.assertTrue(w[1].startswith("assembly:section: WIRE_A: Face4 "))
        self.assertFalse([x for x in w if "WIRE_B" in x])
        self.assertIn("projection: warning: assembly:front: WIRE_A",
                      self.log.getvalue())

    def test_the_wire_has_ink_of_its_own_and_no_ring(self):
        for v in ("assembly:front", "assembly:section"):
            inst = {i["name"]: i for i in
                    self.info["proj"][v]["instances"]}
            edges = inst["WIRE_A"]["edges"]
            self.assertTrue(edges)
            rings = [e["r"] for e in edges if e["t"] == "circle"
                     and e["r"] > WIRE_R + 0.01]
            self.assertEqual(rings, [], v)

    def test_every_part_is_ballooned_and_the_sheet_is_clean(self):
        lay = self.info["layout"]
        self.assertEqual(lay["unresolved"], [])
        self.assertEqual(lay.get("faults") or [], [])
        self.assertEqual(sorted(self.info["report"]["balloons"]
                                ["ballooned"]),
                         ["01", "02", "03", "04", "05"])
        self.assertEqual(self.values, [])
        self.assertEqual(self.live, [])

    def test_the_sample_restored_the_scratch_dir(self):
        self.assertEqual(draw.SCRATCH_DIR, self.scratch)

    def test_a_part_sheet_of_the_wire_projects_too(self):
        # the cut piece numbers its faces afresh: the bend is Face5 there
        for k, face in (("wire_a:front", 4), ("wire_a:section", 5)):
            self.assertNotIn("error", self.part[k])
            self.assertTrue(self.part[k]["visible"])
            self.assertEqual(len(self.part[k]["warnings"]), 1)
            self.assertTrue(self.part[k]["warnings"][0].startswith(
                f"{k}: wire_a.FCStd: Face{face} (torus) "),
                self.part[k]["warnings"])
        self.assertTrue(self.part["wire_a:section"]["hatch_groups"])

    def test_a_part_that_converts_says_nothing(self):
        self.assertNotIn("warnings", self.part["wire_b:front"])


class DrawReportsItTest(unittest.TestCase):
    """/draw prints each warning as the projections come back and
    records them in sheets.json — and says nothing where there are none.
    FreeCAD is stubbed: what is under test is the reporting."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-wirerep-")
        self.addCleanup(self.tmp.cleanup)
        self.scratch, draw.SCRATCH_DIR = draw.SCRATCH_DIR, Path(self.tmp.name)
        self.run, draw.run_freecad = draw.run_freecad, self.fake
        self.reply = []

    def tearDown(self):
        draw.SCRATCH_DIR = self.scratch
        draw.run_freecad = self.run
        draw.PROJECTION_WARNINGS.clear()

    def fake(self, _script, req, out, timeout=0, **_kw):
        Path(out).write_text(json.dumps({"jobs": self.reply}))
        return ""

    def project(self):
        m = {"parts": [], "assembly_sheet": {"enabled": False}}
        # one job asked for: since issue #104 a pass with no jobs starts
        # no FreeCAD at all, and a reply is only read for a job requested
        with redirect_stdout(io.StringIO()) as log, \
                unittest.mock.patch.object(
                    draw, "collect_jobs",
                    return_value=[{"id": "a:front", "file": "a.FCStd"}]):
            draw.run_projections(m, {"parts": [], "assembly": {}})
        return log.getvalue()

    def test_a_warning_is_printed_and_kept(self):
        self.reply = [{"id": "a:front", "visible": [], "hidden": [],
                       "warnings": ["a:front: W: Face4 (torus) x"]}]
        log = self.project()
        self.assertIn("projection: warning: a:front: W: Face4 (torus) x", log)
        self.assertEqual(draw.PROJECTION_WARNINGS,
                         ["a:front: W: Face4 (torus) x"])
        self.assertEqual(draw.projection_record(True),
                         {"projection_warnings":
                          ["a:front: W: Face4 (torus) x"]})

    def test_each_run_starts_clean(self):
        draw.PROJECTION_WARNINGS.append("left over from the last run")
        self.reply = [{"id": "a:front", "visible": [], "hidden": []}]
        log = self.project()
        self.assertEqual(draw.PROJECTION_WARNINGS, [])
        self.assertNotIn("warning", log)

    def test_nothing_is_recorded_when_there_is_nothing(self):
        self.assertEqual(draw.projection_record(True), {})
        draw.PROJECTION_WARNINGS.append("x")
        # a manifest with no model projects nothing, whatever is left
        self.assertEqual(draw.projection_record(False), {})

    def test_an_error_still_stops_the_run(self):
        self.reply = [{"id": "a:front", "error": "OCCError('x')"}]
        with self.assertRaises(SystemExit), \
                redirect_stdout(io.StringIO()), \
                unittest.mock.patch("sys.stderr", io.StringIO()):
            self.project()


if __name__ == "__main__":
    unittest.main()
