# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""`/analyse --out <name>` printed a file name nothing had written
(issue #60).

Run with:  python3 -m unittest discover -s tests -v

The real run: the sslxbt set, six assemblies analysed one after the
other with `--out tf07a_ga`, `--out tf07a_hull` and so on. Each run
reported

    written: reports/analysis.json and reports/analysis_20261215-171204.json

— a stamped name, while the file on disk was `analysis_tf07a_ga.json`.
The stamp was composed a SECOND time for the message, from
datetime.now(), so the two never agreed and the printed path did not
exist.

That path is not decoration: a drawing set copies it into each
manifest's `analysis`, which is what /draw and the lock read back
(issue #45). A path that names no file sends the next stage to the
wrong analysis, or to none.

The message names `copy` itself now — the variable the file was
written from — so the two cannot drift."""

import sys
import unittest
from datetime import datetime
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import analyse  # noqa: E402


STUB = {"model_dir": "", "parts": [], "visibility": [],
        "assembly": {"file": "", "instances": [], "joints": [],
                     "part_usage": {}, "sub_assembly_files": []}}


def run(args):
    """analyse.main() with FreeCAD and the report writer stubbed, in a
    reports directory of its own. Returns (stdout, the reports dir)."""
    tmp = TemporaryDirectory()
    reports = Path(tmp.name) / "reports"
    model = Path(tmp.name) / "model"
    model.mkdir(parents=True)
    (model / "assembly_x.FCStd").write_bytes(b"")

    def fake_run_freecad(script, *a, timeout=0):
        analyse.write_json(Path(a[2]), STUB)

    out = StringIO()
    with mock.patch.object(analyse, "REPORTS_DIR", reports), \
            mock.patch.object(analyse, "run_freecad", fake_run_freecad), \
            mock.patch.object(analyse, "to_markdown", lambda d: "(md)"), \
            mock.patch.object(sys, "argv",
                              ["analyse.py", str(model)] + args), \
            mock.patch.object(sys, "stdout", out):
        analyse.main()
    return out.getvalue(), reports, tmp


class AnalyseOutName(unittest.TestCase):
    def written(self, text):
        line = [ln for ln in text.splitlines()
                if ln.startswith("written: ")][0]
        return [Path(p) for p in line[len("written: "):].split(" and ")]

    def test_out_names_the_file_it_wrote(self):
        text, reports, tmp = run(["--out", "tf07a_ga"])
        with tmp:
            paths = self.written(text)
            self.assertEqual(paths[1].name, "analysis_tf07a_ga.json")
            for p in paths:
                self.assertTrue(p.exists(), f"{p} was printed, not written")

    def test_the_stamped_name_is_named_right_too(self):
        # no --out: the copy is stamped with the time, and the message
        # must still name THAT file and not a stamp of its own
        text, reports, tmp = run([])
        with tmp:
            paths = self.written(text)
            self.assertTrue(paths[1].name.startswith("analysis_"))
            self.assertTrue(paths[1].exists())
            stamp = paths[1].stem[len("analysis_"):]
            datetime.strptime(stamp, "%Y%m%d-%H%M%S")   # a real stamp

    def test_the_copy_is_the_one_the_manifest_will_name(self):
        # the analysis records its own path, and that is the file the
        # message names: /draw and the lock read the manifest's
        # `analysis` back (issue #45)
        text, reports, tmp = run(["--out", "probe_v22"])
        with tmp:
            paths = self.written(text)
            data = analyse.read_json(paths[1])
            self.assertEqual(Path(data["analysis_file"]), paths[1])


if __name__ == "__main__":
    unittest.main()
