# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A location dim with no `side` locked, and then crashed /draw (issue
#58).

Run with:  python3 -m unittest discover -s tests -v

The real manifest: WQ-SSLXBT-TF07A-20, a location dim written

    {"view": "front", "orient": "v", "a": [...], "b": [...]}

with the `side` left out. Nothing checked it. The lock passed, and
/draw died in place_location_dims with a KeyError deep inside the
candidate ladder — a traceback naming an internal, on a manifest the
pipeline itself had declared locked.

A dim's side is a DECISION: a 'v' dim stands against the view's left or
its right edge, and the engine has no default for it, because which side
a length is dimensioned on is what keeps it clear of the next view. So
the lock asks for it by name, and /draw asks again before it draws
anything — it may be pointed at any manifest file with --manifest, and a
manifest written by hand never went through the lock at all."""

import json
import sys
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import manifest  # noqa: E402


def part(*dims):
    return {"file": "p.FCStd", "location_dims": list(dims)}


OK = {"view": "front", "orient": "v", "a": [0.0, 0.0], "b": [0.0, 10.0],
      "side": "right"}


class LocationDimLock(unittest.TestCase):
    def test_a_good_dim_passes(self):
        self.assertEqual(manifest.location_dim_problems(part(OK), "p"), [])

    def test_no_side_is_refused_and_says_which_sides(self):
        d = dict(OK)
        del d["side"]
        probs = manifest.location_dim_problems(part(d), "p")
        self.assertEqual(len(probs), 1)
        self.assertIn("states no side", probs[0])
        self.assertIn("left", probs[0])
        self.assertIn("right", probs[0])
        self.assertIn('"side": "right"', probs[0])

    def test_the_sides_offered_are_the_ORIENT_s_own(self):
        d = dict(OK, orient="h")
        del d["side"]
        probs = manifest.location_dim_problems(part(d), "p")
        self.assertIn("top", probs[0])
        self.assertIn("bottom", probs[0])
        self.assertNotIn("left", probs[0])

    def test_a_side_from_the_other_axis_is_refused(self):
        probs = manifest.location_dim_problems(
            part(dict(OK, side="top")), "p")
        self.assertEqual(len(probs), 1)
        self.assertIn("'top'", probs[0])
        self.assertIn("'left' or 'right'", probs[0])

    def test_the_view_and_the_orient_are_checked_too(self):
        self.assertTrue(manifest.location_dim_problems(
            part(dict(OK, view="side")), "p"))
        self.assertTrue(manifest.location_dim_problems(
            part(dict(OK, orient="x")), "p"))

    def test_the_points_must_be_points(self):
        self.assertTrue(manifest.location_dim_problems(
            part(dict(OK, a=[0.0])), "p"))
        self.assertTrue(manifest.location_dim_problems(
            part(dict(OK, b="0,10")), "p"))

    def test_every_dim_of_the_part_is_named_by_its_number(self):
        d = dict(OK)
        del d["side"]
        probs = manifest.location_dim_problems(part(OK, d), "p")
        self.assertEqual(len(probs), 1)
        self.assertIn("location dim 2", probs[0])

class TheLockRefusesIt(unittest.TestCase):
    """Through `lock()` itself: the message the user gets."""

    def draft(self, dim):
        return {"project": "FX", "drg_no_prefix": "FX",
                "parts": [{"part_id": "01", "file": "/m/p.FCStd",
                           "description": "PLATE", "drg_no": "FX-01",
                           "material": "IS 2062 E250", "qty": 1,
                           "front_view": "+Z", "scale": "1:1",
                           "section": {"enabled": False},
                           "location_dims": [dim]}]}

    def lock(self, dim):
        tmp = TemporaryDirectory()
        path = Path(tmp.name) / "manifest_draft.json"
        path.write_text(json.dumps(self.draft(dim)))
        out = StringIO()
        with mock.patch.object(manifest, "MANIFESTS_DIR", Path(tmp.name)), \
                mock.patch.object(manifest, "REPORTS_DIR",
                                  Path(tmp.name) / "none"), \
                mock.patch.object(sys, "stdout", out), \
                mock.patch.object(sys, "stderr", out):
            try:
                manifest.lock(path)
                locked = True
            except SystemExit:
                locked = False
        tmp.cleanup()
        return locked, out.getvalue()

    def test_a_dim_with_no_side_does_not_lock(self):
        locked, said = self.lock({"view": "front", "orient": "v",
                                  "a": [0.0, 0.0], "b": [0.0, 10.0]})
        self.assertFalse(locked, "it locked a dimension /draw cannot draw")
        self.assertIn("states no side", said)

    def test_a_dim_with_its_side_locks(self):
        locked, said = self.lock(OK)
        self.assertTrue(locked, said)
        self.assertIn("LOCKED", said)


class DrawRefusesItToo(unittest.TestCase):
    def test_draw_refuses_before_it_draws_anything(self):
        # /draw may be pointed at any manifest file with --manifest, so
        # it asks again — and it asks BEFORE the first projection, not
        # in the middle of a view (issue #58)
        src = (ROOT / "src" / "draw.py").read_text()
        self.assertIn("location_dim_problems(", src)
        i = src.index("location_dim_problems(")
        self.assertLess(i, src.index("run_projections(m, analysis)"))

    def test_it_really_dies_before_the_first_projection(self):
        # a manifest written by hand, or one locked before this check
        # existed, never went through the lock at all
        import draw
        tmp = TemporaryDirectory()
        d = Path(tmp.name)
        (d / "analysis.json").write_text(json.dumps(
            {"model_dir": str(d), "parts": [], "visibility": [],
             "assembly": {"file": "", "instances": [], "joints": [],
                          "part_usage": {}, "sub_assembly_files": []}}))
        man = d / "manifest.json"
        man.write_text(json.dumps(
            {"locked": True, "analysis": str(d / "analysis.json"),
             "parts": [{"part_id": "01", "file": "/m/p.FCStd",
                        "location_dims": [{"view": "front", "orient": "v",
                                           "a": [0.0, 0.0],
                                           "b": [0.0, 10.0]}]}]}))
        out = StringIO()
        called = []
        with mock.patch.object(draw, "run_projections",
                               lambda *a: called.append(a)), \
                mock.patch.object(sys, "argv",
                                  ["draw.py", "--manifest", str(man)]), \
                mock.patch.object(sys, "stdout", out), \
                mock.patch.object(sys, "stderr", out):
            with self.assertRaises(SystemExit):
                draw.main()
        tmp.cleanup()
        self.assertEqual(called, [], "it projected before it refused")
        self.assertIn("states no side", out.getvalue())

    def test_it_dies_with_the_words_the_lock_would_have_used(self):
        bad = {"parts": [{"file": "/m/p.FCStd",
                          "location_dims": [{"view": "front", "orient": "v",
                                             "a": [0.0, 0.0],
                                             "b": [0.0, 10.0]}]}]}
        probs = [pr for part in bad["parts"]
                 for pr in manifest.location_dim_problems(
                     part, str(part.get("file")))]
        self.assertTrue(probs)
        self.assertIn("states no side", probs[0])


if __name__ == "__main__":
    unittest.main()
