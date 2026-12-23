# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""An assembly with REAL threads in it is drawn, and drawn right (issue
#104).

A fastener from a library or a supplier carries its helix: on an M3 screw
that is some 150 faces where the plain screw has 19, and the hidden-line
pass took about a hundred times as long — four such screws were 47 s, and
an assembly with a few of them and some detailed supplier models never
finished inside the 600 s limit, which then threw away the views it had
finished. Three things answer it:

  * each thread is drawn as its BLANK (src/fc_threads.py): found by its
    geometry, made once per part file, checked, and refused — the part
    drawn as modelled, and said — where a blank would change the part;
  * the limit is on ONE VIEW, its clock starting again with each, and the
    views are shared among several FreeCAD processes;
  * every view that finishes is kept, and the next /draw reuses it while
    nothing it was made from has changed.
"""

from __future__ import annotations

import io
import json
import math
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import common  # noqa: E402
import draw  # noqa: E402
import layout_check as lc  # noqa: E402

HAVE_FC = common.FREECAD_APPIMAGE.exists()


def build_models(d: Path) -> dict:
    common.run_freecad(ROOT / "samples" / "make_thread_model.py", str(d),
                       timeout=900)
    return json.loads((d / "thread_models.json").read_text())


@unittest.skipUnless(HAVE_FC, f"FreeCAD not at {common.FREECAD_APPIMAGE}")
class ThreadsAreFoundByTheirGeometry(unittest.TestCase):
    """What fc_threads makes of each part: the blank of a threaded part
    is the part made WITHOUT its thread, to the cubic micrometre."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-threads-")
        d = Path(cls.tmp.name)
        build_models(d)
        out = d / "probe.json"
        common.run_freecad(ROOT / "tests" / "fc_thread_probe.py",
                           str(d / "thread_models.json"), str(out),
                           timeout=900)
        cls.p = json.loads(out.read_text())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def assertIsBlankOf(self, name, plain):
        got, want = self.p[name], self.p[plain]
        self.assertIsNone(got["problem"])
        self.assertFalse(got["same"])
        self.assertTrue(got["blank_valid"])
        self.assertAlmostEqual(got["blank_volume"], want["volume"],
                               delta=1e-6 * want["volume"])
        self.assertEqual(got["blank_faces"], want["faces"])
        self.assertEqual(got["blank_types"], want["blank_types"])
        self.assertNotIn("Part::GeomBSplineSurface", got["blank_types"])

    def test_a_screw_thread_is_external_at_its_major_diameter(self):
        (t,) = self.p["screw"]["threads"]
        self.assertEqual(t["kind"], "external")
        self.assertAlmostEqual(2 * t["r_hi"], 3.0, places=6)
        self.assertAlmostEqual(t["r_lo"], 1.5 - 0.6134 * 0.5, places=3)
        self.assertIsBlankOf("screw", "plain_screw")
        self.assertEqual(self.p["screw"]["notes"],
                         ["external thread %%c3.00 x 9.18 (37 faces)"])

    def test_a_nut_thread_is_internal_at_its_minor_diameter(self):
        (t,) = self.p["nut"]["threads"]
        self.assertEqual(t["kind"], "internal")
        self.assertAlmostEqual(2 * t["r_lo"], 3.0 - 1.0825 * 0.5, places=3)
        # the countersinks the thread runs out into are kept
        self.assertIsBlankOf("nut", "plain_nut")

    def test_two_threads_either_side_of_a_collar_are_two(self):
        self.assertEqual(len(self.p["stud"]["threads"]), 2)
        self.assertIsBlankOf("stud", "plain_stud")

    # issue #106: a blank keeps what else of the part lies in the band
    def test_a_cross_hole_through_the_thread_is_kept(self):
        self.assertEqual(len(self.p["drilled_screw"]["threads"]), 1)
        self.assertIsBlankOf("drilled_screw", "plain_drilled_screw")

    def test_a_flat_a_relief_groove_and_a_sealing_groove_are_kept(self):
        # a double-D: one flat under the root, one inside the band; the
        # relief groove's tube reaches under the root, the sealing
        # groove's round floor lies inside the band
        (t,) = self.p["dcut"]["threads"]
        self.assertEqual(t["kind"], "external")
        self.assertAlmostEqual(2 * t["r_hi"], 10.0, places=6)
        self.assertIsBlankOf("dcut", "plain_dcut")

    def test_a_slot_through_a_nut_thread_is_kept(self):
        (t,) = self.p["slotted_nut"]["threads"]
        self.assertEqual(t["kind"], "internal")
        self.assertIsBlankOf("slotted_nut", "plain_slotted_nut")

    def test_a_blank_that_leaves_the_helix_is_refused(self):
        said = self.p["_guards"]["helix_left"]
        self.assertIn("the helix is still there", said)
        # ...by both blanks, each named, and the thread handed back as
        # drawn as modelled
        self.assertIn("nor keeping the rest of the band", said)
        self.assertEqual(self.p["_guards"]["helix_left_kept"], 1)

    def test_a_blank_that_adds_outside_the_band_is_refused(self):
        self.assertIn("adds material outside the thread's band",
                      self.p["_guards"]["added"] or "")

    def test_a_band_over_a_collar_is_refused_for_what_it_would_take(self):
        self.assertIn("cutting the band out would take",
                      self.p["_guards"]["lost"])

    def test_a_coil_spring_is_not_a_thread(self):
        self.assertEqual(self.p["spring"]["threads"], [])
        self.assertTrue(self.p["spring"]["same"])
        self.assertIsNone(self.p["spring"]["problem"])

    def test_a_part_with_no_thread_comes_back_untouched(self):
        for name in ("plate", "plain_screw", "plain_nut", "plain_stud"):
            self.assertEqual(self.p[name]["threads"], [], name)
            self.assertTrue(self.p[name]["same"], name)


@unittest.skipUnless(HAVE_FC, f"FreeCAD not at {common.FREECAD_APPIMAGE}")
class TheAssemblyIsProjectedWithItsBlanks(unittest.TestCase):
    """fc_project on the screwed plate: each thread is blanked once per
    part file however many instances use it, the view carries no helix,
    and each finished job is written as it finishes."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-threadproj-")
        d = Path(cls.tmp.name)
        cls.meta = build_models(d)
        job = {"id": "assembly:front", "file": cls.meta["assembly"],
               "assembly": True, "view_dir": [0, 1, 0], "up": [0, 0, 1],
               "section": None, "link_features": {}}
        raw = dict(job, id="raw:front", thread_blanks=False)
        req, out = d / "req.json", d / "out.json"
        req.write_text(json.dumps({"jobs": [job, raw]}))
        cls.stdout = common.run_freecad(ROOT / "src" / "fc_project.py",
                                        str(req), str(out), timeout=900)
        cls.res = {j["id"]: j for j in json.loads(out.read_text())["jobs"]}
        cls.done = [json.loads(line) for line in
                    Path(str(out) + ".done").read_text().splitlines()]
        # the panel connector with every blank refused (issue #106)
        mod = d / "modelled.json"
        common.run_freecad(ROOT / "tests" / "fc_modelled_probe.py",
                           cls.meta["panel_assembly"], str(mod), timeout=900)
        cls.modelled = json.loads(mod.read_text())

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def progress(self):
        return [json.loads(line[len("PROGRESS "):])
                for line in self.stdout.splitlines()
                if line.startswith("PROGRESS ")]

    def test_each_part_file_is_blanked_once(self):
        blanks = [r for r in self.progress() if r.get("step") ==
                  "thread blank" and r.get("state") == "begin"]
        # five instances of three files — two screws, two nuts, one
        # plate: each file is looked at once, by its first instance
        self.assertEqual(sorted(r["instance"] for r in blanks),
                         ["NUT1", "PLATE", "SCREW1"])

    def test_every_instance_is_said(self):
        notes = self.res["assembly:front"]["notes"]
        self.assertEqual(len(notes), 4)
        for inst in ("SCREW1", "SCREW2", "NUT1", "NUT2"):
            self.assertTrue(any(n.startswith(f"assembly:front: {inst}: ")
                                and n.endswith("drawn as its blank")
                                for n in notes), (inst, notes))
        self.assertNotIn("notes", self.res["raw:front"])

    @staticmethod
    def long_polylines(job, inst):
        edges = next(i["edges"] for i in job["instances"]
                     if i["name"] == inst)
        return [e for e in edges if e["t"] == "poly" and len(e["pts"]) > 8]

    def test_the_view_draws_no_helix(self):
        blanked = self.res["assembly:front"]
        raw = self.res["raw:front"]
        # as modelled, the screw's thread is a run of curves along its
        # length; as its blank it is two straight lines
        self.assertTrue(self.long_polylines(raw, "SCREW1"))
        self.assertEqual(self.long_polylines(blanked, "SCREW1"), [])
        self.assertLess(len(blanked["visible"]), len(raw["visible"]))

    @staticmethod
    def patch_area(job):
        segs = []
        for e in job["hidden"]:
            if e["t"] == "poly":
                pts = [tuple(p) for p in e["pts"]]
                segs += list(zip(pts, pts[1:]))
            elif e["t"] == "line":
                segs.append((tuple(e["a"]), tuple(e["b"])))
            elif e["t"] == "circle":
                (cx, cy), r = e["c"], e["r"]
                pts = [(cx + r * math.cos(k * math.pi / 48),
                        cy + r * math.sin(k * math.pi / 48))
                       for k in range(97)]
                segs += list(zip(pts, pts[1:]))
        # the panel connector's sheet is drawn at 2:1
        return sum(a for _x, _y, a in lc.solid_patches(segs, 2.0))

    def test_a_thread_drawn_as_modelled_hides_no_helix(self):
        # issue #106: refused its blank, the connector's thread was drawn
        # as modelled behind the panel, turn upon turn of hidden edge,
        # and printed as one black ring over the flats in front of it
        mod, raw = self.modelled["modelled"], self.modelled["raw"]
        said = [w for w in mod.get("warnings", [])
                if w.endswith("its helix left out of the hidden lines")]
        self.assertEqual(sorted(w.split(": ")[1] for w in said),
                         ["BODY", "NUT"])
        # what is seen is drawn as modelled...
        self.assertEqual(mod["visible"], raw["visible"])
        # ...and what is hidden is not the helix
        turns = [e for e in mod["hidden"]
                 if e["t"] == "poly" and len(e["pts"]) > 8]
        self.assertLess(len(turns), 0.3 * sum(
            1 for e in raw["hidden"]
            if e["t"] == "poly" and len(e["pts"]) > 8))
        self.assertLess(self.patch_area(mod), 0.2 * self.patch_area(raw))

    def test_the_load_step_names_the_heaviest_parts(self):
        loaded = [r for r in self.progress() if r.get("state") == "loaded"
                  and r["job"] == "assembly:front"]
        self.assertEqual(loaded[0]["instances"], 5)
        self.assertEqual(len(loaded[0]["heaviest"]), 3)

    def test_each_finished_job_is_written_with_its_documents(self):
        self.assertEqual([r["result"]["id"] for r in self.done],
                         ["assembly:front", "raw:front"])
        docs = {Path(p).name for p, _s, _m in self.done[0]["documents"]}
        for name in ("screwed_plate.FCStd", "screw.FCStd", "nut.FCStd",
                     "plate.FCStd"):
            self.assertIn(name, docs)


class ProgressTest(unittest.TestCase):
    """The progress lines /draw reads as a projection runs."""

    def line(self, **rec):
        return "PROGRESS " + json.dumps(rec)

    def test_a_new_job_starts_the_clock_again(self):
        p = draw._Progress()
        self.assertTrue(p(self.line(job="a:front", state="job")))
        self.assertFalse(p(self.line(job="a:front", step="view",
                                     state="begin", faces=10)))
        self.assertFalse(p("some other line FreeCAD prints"))

    def test_a_slow_step_is_said_with_its_part(self):
        p = draw._Progress()
        p(self.line(job="asm:front", state="job"))
        p(self.line(job="asm:front", step="instance", state="begin",
                    instance="SUB/SCREW", faces=166))
        with redirect_stdout(io.StringIO()) as log:
            p(self.line(job="asm:front", step="instance", state="done",
                        seconds=12.4))
        self.assertIn("projection: asm:front: projecting one part alone "
                      "(for its balloon) — SUB/SCREW (166 faces) took 12 s",
                      log.getvalue())

    def test_a_quick_step_is_not(self):
        p = draw._Progress()
        p(self.line(job="a:front", step="view", state="begin"))
        with redirect_stdout(io.StringIO()) as log:
            p(self.line(job="a:front", step="view", state="done",
                        seconds=0.2))
        self.assertEqual(log.getvalue(), "")

    def test_the_step_in_progress_names_the_heaviest_parts(self):
        p = draw._Progress()
        with redirect_stdout(io.StringIO()):
            p(self.line(job="asm:section", state="loaded", faces=4321,
                        instances=12, heaviest=["X (812 faces)"]))
        p(self.line(job="asm:section", step="view", state="begin",
                    faces=4321))
        self.assertEqual(p.doing(), "projecting the whole view (4321 "
                         "faces); the most faces are in X (812 faces)")


class RunnerTest(unittest.TestCase):
    """project_jobs with FreeCAD stubbed: the limit per view, what is kept
    when a view runs out of time, and what is reused next time."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-runner-")
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.model = self.dir / "model.FCStd"
        self.model.write_text("model")
        p = unittest.mock.patch.multiple(
            draw, SCRATCH_DIR=self.dir / "work", run_freecad=self.fake,
            PROJECTION_CACHE=True)
        p.start()
        self.addCleanup(p.stop)
        self.calls = []
        self.slow = set()

    def fake(self, _script, req, out, timeout=0, on_line=None):
        jobs = json.loads(Path(req).read_text())["jobs"]
        self.calls.append(([j["id"] for j in jobs], timeout))
        res = []
        for j in jobs:
            on_line("PROGRESS " + json.dumps({"job": j["id"],
                                              "state": "job"}))
            if j["id"] in self.slow:
                on_line("PROGRESS " + json.dumps(
                    {"job": j["id"], "step": "view", "state": "begin",
                     "faces": 999}))
                raise subprocess.TimeoutExpired("fc", timeout)
            r = {"id": j["id"], "visible": [], "hidden": []}
            res.append(r)
            st = os.stat(self.model)
            with open(str(out) + ".done", "a") as f:
                f.write(json.dumps({"result": r, "documents": [
                    [str(self.model), st.st_size, st.st_mtime_ns]]}) + "\n")
        Path(out).write_text(json.dumps({"jobs": res}))
        return ""

    def jobs(self):
        return [{"id": "p1:front", "file": "a"}, {"id": "p2:front",
                                                   "file": "b"}]

    def run_jobs(self, jobs=None):
        with redirect_stdout(io.StringIO()) as log:
            res = draw.project_jobs(jobs or self.jobs(), "front")
        return res, log.getvalue()

    def test_the_limit_is_per_view(self):
        self.run_jobs()
        for _ids, timeout in self.calls:
            self.assertEqual(timeout, draw.PROJECTION_TIMEOUT_S)

    def test_the_results_come_back_in_the_order_asked(self):
        res, _ = self.run_jobs()
        self.assertEqual(list(res), ["p1:front", "p2:front"])

    def test_a_view_that_runs_out_names_itself_and_keeps_the_rest(self):
        self.slow = {"p2:front"}
        with unittest.mock.patch.object(draw, "PROJECTION_WORKERS", 1), \
                redirect_stdout(io.StringIO()), \
                unittest.mock.patch("sys.stderr", io.StringIO()) as err, \
                self.assertRaises(SystemExit):
            draw.project_jobs(self.jobs(), "front")
        said = err.getvalue()
        self.assertIn("projection p2:front did not finish in", said)
        self.assertIn("projecting the whole view (999 faces)", said)
        self.assertIn("The 1 projection(s) finished are kept", said)
        self.assertIn("--projection-timeout", said)
        # the next run projects only what is left
        self.slow = set()
        self.calls = []
        _res, log = self.run_jobs()
        self.assertEqual([ids for ids, _t in self.calls], [["p2:front"]])
        self.assertIn("projection: p1:front: kept from the last run", log)

    def test_a_changed_model_is_projected_again(self):
        self.run_jobs()
        self.calls = []
        self.run_jobs()
        self.assertEqual(self.calls, [])
        time.sleep(0.01)
        self.model.write_text("model, changed")
        self.run_jobs()
        self.assertEqual(sorted(i for ids, _t in self.calls for i in ids),
                         ["p1:front", "p2:front"])

    def test_a_changed_request_is_projected_again(self):
        self.run_jobs()
        self.calls = []
        jobs = self.jobs()
        jobs[0]["view_dir"] = [0, 0, 1]
        self.run_jobs(jobs)
        self.assertEqual([ids for ids, _t in self.calls], [["p1:front"]])

    def test_fresh_projects_everything_again(self):
        self.run_jobs()
        self.calls = []
        with unittest.mock.patch.object(draw, "PROJECTION_CACHE", False):
            self.run_jobs()
        self.assertEqual(sorted(i for ids, _t in self.calls for i in ids),
                         ["p1:front", "p2:front"])

    def test_a_result_that_names_no_document_is_not_kept(self):
        self.assertIsNone(draw.cached_projection(self.jobs()[0]))
        draw.store_projection(self.jobs()[0], {"result": {"id": "p1:front"},
                                               "documents": []})
        self.assertIsNone(draw.cached_projection(self.jobs()[0]))
        d = draw.projection_cache_dir()
        self.assertEqual(list(d.glob("*.json")) if d.exists() else [], [])

    def test_the_views_are_shared_among_the_workers(self):
        with unittest.mock.patch.object(draw, "PROJECTION_WORKERS", 2):
            self.run_jobs([{"id": "p1:front"}, {"id": "p2:front"},
                           {"id": "asm:front", "assembly": True},
                           {"id": "p3:front"}])
        piles = sorted(ids for ids, _t in self.calls)
        # the assembly view, which takes the time, has a worker of its own
        self.assertIn(["asm:front"], piles)
        self.assertEqual(len(piles), 2)

    def test_the_notes_are_printed_and_recorded(self):
        orig = self.fake

        def noting(*a, **kw):
            out = orig(*a, **kw)
            path = Path(a[2])
            res = json.loads(path.read_text())
            for r in res["jobs"]:
                r["notes"] = [f"{r['id']}: SCREW1: external thread x "
                              "drawn as its blank"]
            path.write_text(json.dumps(res))
            return out
        with unittest.mock.patch.object(draw, "run_freecad", noting), \
                unittest.mock.patch.object(draw, "PROJECTION_CACHE", False):
            draw.PROJECTION_NOTES.clear()
            _res, log = self.run_jobs([{"id": "a:front"}])
        self.assertIn("projection: a:front: SCREW1: external thread x "
                      "drawn as its blank", log)
        self.assertEqual(draw.projection_record(True)["projection_notes"],
                         ["a:front: SCREW1: external thread x drawn as its "
                          "blank"])
        draw.PROJECTION_NOTES.clear()
        self.assertEqual(draw.projection_record(True), {})


class StreamingTest(unittest.TestCase):
    """common.run_freecad's streaming runner, on a plain child process:
    each line is read as it comes, a line the reader marks starts the
    clock again, and past the limit the child is stopped."""

    def child(self, ticks, gap):
        return [sys.executable, "-c",
                "import sys, time\n"
                f"for i in range({ticks}):\n"
                "    print('tick', i, flush=True)\n"
                f"    time.sleep({gap})\n"]

    def test_marked_lines_keep_a_long_run_alive(self):
        seen = []
        out = common._run_streaming(self.child(6, 0.3), dict(os.environ),
                                    1.0, lambda l: seen.append(l) or True,
                                    "child")
        self.assertEqual(len(seen), 6)
        self.assertIn("tick 5", out)

    def test_past_the_limit_the_child_is_stopped(self):
        t0 = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired) as cm:
            common._run_streaming(self.child(50, 0.3), dict(os.environ),
                                  1.0, lambda l: False, "child")
        self.assertLess(time.monotonic() - t0, 5.0)
        self.assertIn("tick 0", cm.exception.output)

    def test_and_so_is_everything_it_started(self):
        # FreeCAD's AppImage is a launcher: the process that does the work
        # is its child, and killing the launcher alone leaves it running
        mark = Path(tempfile.mkdtemp()) / "alive"
        cmd = [sys.executable, "-c",
               "import subprocess, sys, time\n"
               "subprocess.Popen([sys.executable, '-c', 'import time, sys; "
               "time.sleep(1.5); open(sys.argv[1], \"w\").write(\"x\")', "
               f"{str(mark)!r}])\n"
               "print('started', flush=True)\n"
               "time.sleep(30)\n"]
        with self.assertRaises(subprocess.TimeoutExpired):
            common._run_streaming(cmd, dict(os.environ), 0.5,
                                  lambda l: False, "child")
        time.sleep(2.0)
        self.assertFalse(mark.exists())

    def test_a_failure_is_raised_with_its_output(self):
        cmd = [sys.executable, "-c", "print('x'); raise SystemExit(3)"]
        with self.assertRaises(RuntimeError) as cm:
            common._run_streaming(cmd, dict(os.environ), 5, lambda l: False,
                                  "child")
        self.assertIn("FreeCAD failed (3)", str(cm.exception))


class CliTest(unittest.TestCase):
    """/draw --projection-timeout and --fresh."""

    def test_a_timeout_must_be_a_number_above_nought(self):
        for bad in ("x", "0", "-5"):
            argv = ["draw.py", "--projection-timeout", bad]
            with unittest.mock.patch.object(sys, "argv", argv), \
                    unittest.mock.patch("sys.stderr", io.StringIO()) as err, \
                    self.assertRaises(SystemExit):
                draw.main()
            self.assertIn("--projection-timeout takes a number of seconds",
                          err.getvalue())

    def test_the_flags_set_the_limit_and_the_cache(self):
        argv = ["draw.py", "--manifest", "/nonexistent.json",
                "--projection-timeout", "1800", "--fresh"]
        keep = (draw.PROJECTION_TIMEOUT_S, draw.PROJECTION_CACHE)
        try:
            with unittest.mock.patch.object(sys, "argv", argv), \
                    unittest.mock.patch("sys.stderr", io.StringIO()), \
                    self.assertRaises(SystemExit):
                draw.main()
            self.assertEqual(draw.PROJECTION_TIMEOUT_S, 1800)
            self.assertFalse(draw.PROJECTION_CACHE)
        finally:
            draw.PROJECTION_TIMEOUT_S, draw.PROJECTION_CACHE = keep


if __name__ == "__main__":
    unittest.main()
