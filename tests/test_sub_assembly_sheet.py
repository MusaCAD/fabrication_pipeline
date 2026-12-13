# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""An assembly sheet drawn from a SUB-ASSEMBLY file on its own (issue #45).

Run with:  python3 -m unittest discover -s tests -v

A drawing set is a general arrangement plus a sheet per sub-assembly, and
each of those sheets is the sub-assembly's own drawing: its own parts
table, its own balloons, its own DRG NO. The question was whether the
pipeline can draw one at all.

It can: `/analyse <dir> <sub_assembly.FCStd>` reads that file as the top
assembly — the real FreeCAD test below runs it on a two-part sub-assembly
fixture and gets its instances, its own joints (they live in that file)
and its parts, exactly as for a top assembly. What was missing was the
plumbing around it:

  * only the assembly's FILE NAME reached FreeCAD, so a sub-assembly in a
    folder of the model directory could not be named at all;
  * every /analyse overwrote reports/analysis.json and /draw read nothing
    else, so analysing the second assembly of a set left the first
    manifest redrawing against the wrong model. A manifest now records
    the immutable copy of the run it was proposed from, and /draw reads
    that (common.analysis_for). A manifest that names none — every
    manifest written before this — reads the canonical file as before.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import analyse  # noqa: E402
import common  # noqa: E402
import fc_tree  # noqa: E402
import manifest as mf  # noqa: E402

SRC = ROOT / "src"


def minimal_analysis(file="/m/asm_sub.FCStd"):
    return {"model_dir": "/m", "freecad_version": "1.1.1",
            "parts": [{"file": "/m/plate.FCStd", "issues": [], "sketches": [],
                       "bodies": [{"label": "Plate", "solids": 1,
                                   "volume_mm3": 1000.0, "material": "MS",
                                   "bbox_size": [60.0, 40.0, 10.0],
                                   "bbox_min": [0, 0, 0],
                                   "bbox_max": [60, 40, 10]}]}],
            "assembly": {"file": file, "document": "asm_sub",
                         "workbench": "builtin-assembly", "issues": [],
                         "instances": [{"name": "PLATE", "path": "PLATE",
                                        "label": "PLATE", "kind": "part",
                                        "target_file": "/m/plate.FCStd",
                                        "children": []}],
                         "joints": [], "sub_assembly_files": [],
                         "part_usage": {"/m/plate.FCStd":
                                        {"qty": 1, "used_in": ["PLATE"]}},
                         "bbox_min": [0, 0, 0], "bbox_max": [60, 40, 10]}}


class AnalysisBindingTest(unittest.TestCase):
    """Which analysis a manifest is of."""

    def test_a_manifest_that_names_none_reads_the_canonical_one(self):
        self.assertEqual(common.analysis_for({}),
                         common.REPORTS_DIR / "analysis.json")
        self.assertEqual(common.analysis_for({"analysis": ""}),
                         common.REPORTS_DIR / "analysis.json")

    def test_it_may_be_named_absolutely_or_from_the_project_root(self):
        self.assertEqual(common.analysis_for({"analysis": "/tmp/a.json"}),
                         Path("/tmp/a.json"))
        self.assertEqual(
            common.analysis_for({"analysis": "reports/analysis_ga.json"}),
            common.PROJECT_ROOT / "reports" / "analysis_ga.json")


class AnalyseWritesItsOwnCopyTest(unittest.TestCase):
    """/analyse names the assembly by PATH and records the copy of this
    run that nothing overwrites."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-analyse-")
        self.dir = Path(self.tmp.name)
        (self.dir / "model" / "sub").mkdir(parents=True)
        (self.dir / "model" / "sub" / "asm_sub.FCStd").write_text("x")
        (self.dir / "reports").mkdir()
        self.calls = []
        self.saved = (analyse.REPORTS_DIR, analyse.run_freecad)
        analyse.REPORTS_DIR = self.dir / "reports"

        def fake(script, *args, timeout=0):
            self.calls.append([str(a) for a in args])
            Path(args[2]).write_text(json.dumps(minimal_analysis()))
        analyse.run_freecad = fake

    def tearDown(self):
        analyse.REPORTS_DIR, analyse.run_freecad = self.saved
        self.tmp.cleanup()

    def run_analyse(self, *argv):
        saved = sys.argv
        sys.argv = ["analyse.py"] + list(argv)
        try:
            analyse.main()
        finally:
            sys.argv = saved

    def test_a_sub_assembly_in_a_folder_can_be_named(self):
        self.run_analyse(str(self.dir / "model"), "sub/asm_sub.FCStd")
        self.assertEqual(self.calls[0][1],
                         str(self.dir / "model" / "sub" / "asm_sub.FCStd"),
                         "the whole path reaches FreeCAD, not just the name")

    def test_the_run_is_named_and_names_itself(self):
        self.run_analyse(str(self.dir / "model"), "sub/asm_sub.FCStd",
                         "--out", "sub1")
        copy = self.dir / "reports" / "analysis_sub1.json"
        self.assertTrue(copy.exists())
        for p in (copy, self.dir / "reports" / "analysis.json"):
            self.assertEqual(json.loads(p.read_text())["analysis_file"],
                             str(copy))

    def test_unnamed_it_is_stamped_with_the_time(self):
        self.run_analyse(str(self.dir / "model"), "sub/asm_sub.FCStd")
        copies = sorted(p.name for p in (self.dir / "reports").glob(
            "analysis_*.json"))
        self.assertEqual(len(copies), 1, copies)
        self.assertRegex(copies[0], r"analysis_\d{8}-\d{6}\.json")


class ProposeRecordsItTest(unittest.TestCase):
    """The manifest /finalise proposes says which analysis it is of."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-propose-")
        d = Path(self.tmp.name)
        (d / "reports").mkdir()
        (d / "manifests").mkdir()
        a = minimal_analysis()
        a["analysis_file"] = str(d / "reports" / "analysis_sub1.json")
        (d / "reports" / "analysis.json").write_text(json.dumps(a))
        (d / "reports" / "judgement.json").write_text(json.dumps(
            {"overall": "PASS", "parts": [{"file": "/m/plate.FCStd",
                                           "findings": [],
                                           "suggested_scale": "1:1"}]}))
        self.saved = (mf.REPORTS_DIR, mf.MANIFESTS_DIR)
        mf.REPORTS_DIR = d / "reports"
        mf.MANIFESTS_DIR = d / "manifests"
        self.dir = d

    def tearDown(self):
        mf.REPORTS_DIR, mf.MANIFESTS_DIR = self.saved
        self.tmp.cleanup()

    def test_the_draft_names_the_run_it_came_from(self):
        mf.propose()
        draft = json.loads((self.dir / "manifests"
                            / "manifest_draft.json").read_text())
        self.assertEqual(draft["analysis"],
                         str(self.dir / "reports" / "analysis_sub1.json"))
        self.assertEqual(draft["assembly_file"], "/m/asm_sub.FCStd")

    def test_an_older_analysis_leaves_it_empty(self):
        """Nothing changes for a project with one assembly: the key is
        there and empty, and every reader falls back to analysis.json."""
        a = minimal_analysis()
        (self.dir / "reports" / "analysis.json").write_text(json.dumps(a))
        mf.propose()
        draft = json.loads((self.dir / "manifests"
                            / "manifest_draft.json").read_text())
        self.assertEqual(draft["analysis"], "")
        self.assertEqual(common.analysis_for(draft),
                         common.REPORTS_DIR / "analysis.json")

    def test_the_lock_checks_read_the_named_analysis(self):
        """A quantity is checked against the manifest's OWN analysis, not
        whichever assembly the project looked at last."""
        other = self.dir / "reports" / "analysis_other.json"
        a = minimal_analysis()
        a["assembly"]["part_usage"]["/m/plate.FCStd"]["qty"] = 4
        other.write_text(json.dumps(a))
        m = {"analysis": str(other),
             "parts": [{"part_id": "01", "file": "/m/plate.FCStd", "qty": 1}]}
        self.assertTrue(any("uses it 4 times" in p
                            for p in mf.quantity_problems(m)))
        m["parts"][0]["qty"] = 4
        self.assertEqual(mf.quantity_problems(m), [])


@unittest.skipUnless(common.FREECAD_APPIMAGE.exists(),
                     f"FreeCAD not at {common.FREECAD_APPIMAGE}")
class RealSubAssemblyTest(unittest.TestCase):
    """The real question: is a sub-assembly file a top assembly?"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-subsheet-")
        d = cls.tmp.name
        common.run_freecad(Path(__file__).resolve().parent
                           / "make_fixtures.py", d, timeout=900)
        out = os.path.join(d, "sub.json")
        common.run_freecad(SRC / "fc_analyse.py", d, "asm_sub.FCStd", out,
                           timeout=900)
        with open(out) as f:
            cls.report = json.load(f)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_it_is_read_as_the_top_assembly_of_its_own_drawing(self):
        asm = self.report["assembly"]
        self.assertEqual(Path(asm["file"]).name, "asm_sub.FCStd")
        self.assertEqual([n["path"] for n in
                          fc_tree.flatten(asm["instances"])],
                         ["PLATE", "BLOCK"])
        self.assertEqual(asm["issues"], [])

    def test_its_own_joints_are_read_from_its_own_file(self):
        kinds = {j["type"] for j in self.report["assembly"]["joints"]}
        self.assertIn("Grounded", kinds)
        self.assertIn("Fixed", kinds)

    def test_its_parts_are_analysed_and_counted(self):
        files = sorted(Path(p["file"]).name for p in self.report["parts"])
        self.assertEqual(files, ["block.FCStd", "plate.FCStd"])
        usage = self.report["assembly"]["part_usage"]
        self.assertEqual({Path(f).name: u["qty"] for f, u in usage.items()},
                         {"block.FCStd": 1, "plate.FCStd": 1})

    def test_the_sheet_knows_how_big_the_sub_assembly_is(self):
        """The section plane and the scale are chosen from this bbox, so
        it has to be the SUB-assembly's own and not the top one's."""
        asm = self.report["assembly"]
        self.assertEqual(asm["bbox_min"], [0.0, 0.0, 0.0])
        self.assertEqual(asm["bbox_max"], [60.0, 40.0, 30.0])


if __name__ == "__main__":
    unittest.main()
