# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A drawing SET from one manifest: a general arrangement ballooned by
sub-assembly, and one assembly sheet per sub-assembly (issue #46).

Run with:  python3 -m unittest discover -s tests -v

A product with several sub-assemblies is drawn as

  1. a GENERAL ARRANGEMENT — the whole thing, ballooned and listed by
     SUB-ASSEMBLY, each item one sub-assembly with its own drawing number
     and quantity, and no rows for its parts;
  2. one ASSEMBLY SHEET per sub-assembly — that sub-assembly's own parts,
     balloons and table, at its own scale, with a cut plane chosen to
     show its own small parts.

v0.19.0 could draw (2) only by analysing each sub-assembly document as if
it were the top one in a working copy of its own: reports/, manifests/ and
output/ are one per working copy, so five sub-assemblies meant five runs
one after another and nothing tied the sheets into a set. It could not
draw (1) at all — balloons and rows were per PART, and a sub-assembly
appeared only as a heading row with no item number.

The real FreeCAD fixture is tests/make_fixtures.py's `asm_sheet.FCStd`:
two first-level sub-assemblies (asm_left, asm_right) that share a part,
their blocks touching in the cut, plus a rod spanning both and a small
screw. Each sub-assembly document is a real assembly file, so each can be
analysed and drawn on its own, which is exactly what a set does.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
import draw  # noqa: E402
import manifest as mf  # noqa: E402

HAVE_FC = common.FREECAD_APPIMAGE.exists()


# --------------------------------------------------------- synthetic tree

def node(name, kind, target, children=()):
    return {"name": name, "path": name, "label": name, "kind": kind,
            "target_file": target, "children": list(children)}


def kid(parent, name, target):
    return {"name": f"{parent}/{name}", "path": f"{parent}/{name}",
            "label": name, "kind": "part", "target_file": target,
            "children": []}


def analysis(doc_a="/m/asm_left.FCStd", doc_b="/m/asm_right.FCStd"):
    """The GA's analysis: two sub-assemblies, one used twice, plus a
    loose part at the top level."""
    tree = [
        node("SUB_A", "assembly", doc_a,
             [kid("SUB_A", "LPLATE", "/m/plate.FCStd"),
              kid("SUB_A", "LBLOCK", "/m/block.FCStd")]),
        node("SUB_B", "assembly", doc_b,
             [kid("SUB_B", "RBLOCK", "/m/block.FCStd"),
              kid("SUB_B", "RSHIM", "/m/shim.FCStd")]),
        node("SUB_B2", "assembly", doc_b,
             [kid("SUB_B2", "RBLOCK", "/m/block.FCStd"),
              kid("SUB_B2", "RSHIM", "/m/shim.FCStd")]),
        node("ROD", "part", "/m/rod.FCStd"),
    ]
    usage = {
        "/m/plate.FCStd": {"qty": 1, "used_in": ["SUB_A/LPLATE"]},
        "/m/block.FCStd": {"qty": 3, "used_in": ["SUB_A/LBLOCK",
                                                 "SUB_B/RBLOCK",
                                                 "SUB_B2/RBLOCK"]},
        "/m/shim.FCStd": {"qty": 2, "used_in": ["SUB_B/RSHIM",
                                                "SUB_B2/RSHIM"]},
        "/m/rod.FCStd": {"qty": 1, "used_in": ["ROD"]},
    }
    return {"model_dir": "/m", "parts": [],
            "assembly": {"file": "/m/asm_sheet.FCStd", "document": "asm",
                         "workbench": "builtin-assembly", "issues": [],
                         "instances": tree, "joints": [],
                         "sub_assembly_files": [doc_a, doc_b],
                         "part_usage": usage,
                         "bbox_min": [0, 0, 0], "bbox_max": [80, 40, 40]}}


def part(pid, stem, desc):
    return {"part_id": pid, "file": f"/m/{stem}.FCStd", "qty": 1,
            "description": desc, "material": "MS", "drg_no": f"FX-{pid}",
            "front_view": "+Z", "scale": "1:1",
            "section": {"enabled": False}}


def manifest(**over):
    m = {"locked": True, "project": "SET", "rev": "00", "model_dir": "/m",
         "assembly_file": "/m/asm_sheet.FCStd",
         "parts": [part("01", "plate", "LEFT PLATE"),
                   part("02", "block", "BLOCK"),
                   part("03", "shim", "SHIM"),
                   part("04", "rod", "GUIDE ROD")],
         "assembly_sheet": {
             "enabled": True, "description": "GENERAL ARRANGEMENT",
             "drg_no": "FX-00", "front_view": "+Y", "scale": "1:2",
             "balloons": True, "items": "sub_assembly",
             "section": {"enabled": False}},
         "sub_assembly_sheets": [
             {"document": "asm_left.FCStd", "analysis": "a_left.json",
              "item": "01", "drg_no": "FX-10",
              "description": "LEFT SUB-ASSEMBLY",
              "front_view": "+Y", "scale": "1:1", "balloons": True,
              "section": {"enabled": False}},
             {"document": "asm_right.FCStd", "analysis": "a_right.json",
              "item": "02", "drg_no": "FX-20",
              "description": "RIGHT SUB-ASSEMBLY",
              "front_view": "+Y", "scale": "1:1", "balloons": True,
              "section": {"enabled": False}}]}
    m.update(over)
    return m


class ItemsAreSubAssembliesTest(unittest.TestCase):
    """Which GA instances each entry owns, and how many of it there are."""

    def test_each_entry_is_matched_to_its_own_instances(self):
        got = draw.sub_instances(manifest(), analysis())
        self.assertEqual([paths for _spec, paths in got],
                         [["SUB_A"], ["SUB_B", "SUB_B2"]])

    def test_a_sub_assembly_used_twice_is_one_item_of_two(self):
        rows = draw.item_rows(manifest(), analysis())
        items = [r for r in rows if r["kind"] == "item"]
        self.assertEqual([r["qty"] for r in items], [1, 2])

    def test_only_the_first_level_is_an_item(self):
        """A sub-assembly inside a sub-assembly is that one's item: the GA
        lists what the product is itself built from."""
        ana = analysis()
        deep = node("SUB_A/INNER", "assembly", "/m/asm_right.FCStd")
        deep["path"] = "SUB_A/INNER"
        ana["assembly"]["instances"][0]["children"].append(deep)
        got = dict((s.get("item"), p)
                   for s, p in draw.sub_instances(manifest(), ana))
        self.assertEqual(got["02"], ["SUB_B", "SUB_B2"])

    def test_the_document_is_matched_by_the_file_not_the_spelling(self):
        """/analyse records the path FreeCAD opened the document by, and
        the manifest's own model_dir join need not match it character for
        character."""
        ana = analysis(doc_a="/m/sub/../asm_left.FCStd")
        got = draw.sub_instances(manifest(), ana)
        self.assertEqual(got[0][1], ["SUB_A"])

    def test_a_document_the_analysis_recorded_elsewhere_still_matches(self):
        """A project copied or moved since /analyse ran records its
        sub-assemblies under the old root. When no FILE matches, the one
        assembly of that name is the one meant."""
        got = draw.sub_instances(
            manifest(), analysis(doc_a="/old/root/asm_left.FCStd",
                                 doc_b="/old/root/asm_right.FCStd"))
        self.assertEqual([paths for _spec, paths in got],
                         [["SUB_A"], ["SUB_B", "SUB_B2"]])

    def test_two_documents_of_one_name_are_still_told_apart(self):
        """A set may keep each sub-assembly in a folder of its own, so the
        BASE NAME is not the file: matching on it alone gave both entries
        both sub-assemblies, and every balloon and row with them."""
        m = manifest()
        m["sub_assembly_sheets"][0]["document"] = "left/jig.FCStd"
        m["sub_assembly_sheets"][1]["document"] = "right/jig.FCStd"
        got = draw.sub_instances(
            m, analysis(doc_a="/m/left/jig.FCStd",
                        doc_b="/m/right/jig.FCStd"))
        self.assertEqual([paths for _spec, paths in got],
                         [["SUB_A"], ["SUB_B", "SUB_B2"]])

    def test_an_entry_no_instance_matches_owns_nothing(self):
        m = manifest()
        m["sub_assembly_sheets"][0]["document"] = "asm_nowhere.FCStd"
        got = draw.sub_instances(m, analysis())
        self.assertEqual(got[0][1], [])

    def test_the_document_may_be_named_relative_to_the_model_dir(self):
        m = manifest()
        self.assertEqual(draw.sub_document(m, m["sub_assembly_sheets"][0]),
                         "/m/asm_left.FCStd")
        m["sub_assembly_sheets"][0]["document"] = "subs/asm_left.FCStd"
        self.assertEqual(draw.sub_document(m, m["sub_assembly_sheets"][0]),
                         "/m/subs/asm_left.FCStd")

    def test_or_absolutely(self):
        m = manifest()
        m["sub_assembly_sheets"][0]["document"] = "/other/asm_left.FCStd"
        self.assertEqual(draw.sub_document(m, m["sub_assembly_sheets"][0]),
                         "/other/asm_left.FCStd")

    def test_every_instance_under_an_item_belongs_to_it(self):
        groups = draw.item_groups(manifest(), analysis())
        self.assertEqual(groups, {"SUB_A": "01", "SUB_B": "02",
                                  "SUB_B2": "02"})


class TheGeneralArrangementTableTest(unittest.TestCase):
    """One row per sub-assembly, carrying the drawing number of its own
    sheet — which is what sends the reader there."""

    def rows(self, **over):
        m = manifest(**over)
        rows, report = draw.parts_table_plan(
            m, analysis(), 50, items=draw.item_mode(m["assembly_sheet"]))
        return m, rows, report

    def test_one_row_per_sub_assembly_and_no_rows_for_their_parts(self):
        m, rows, _r = self.rows()
        cells = [draw.parts_row_cells(r, analysis(), m) for r in rows]
        items = [c for c in cells if c["pno"]]
        self.assertEqual([c["pno"] for c in items], ["01", "02"])
        self.assertEqual([c["drg_no"] for c in items], ["FX-10", "FX-20"])
        self.assertEqual([c["description"] for c in items],
                         ["LEFT SUB-ASSEMBLY", "RIGHT SUB-ASSEMBLY"])
        # none of the four PARTS is a row of its own
        self.assertNotIn("LEFT PLATE", [c["description"] for c in cells])
        self.assertNotIn("GUIDE ROD", [c["description"] for c in cells])

    def test_the_quantity_is_the_sub_assembly_s_own(self):
        m, rows, _r = self.rows()
        cells = [draw.parts_row_cells(r, analysis(), m) for r in rows]
        self.assertEqual([c["qty"] for c in cells if c["pno"]], ["1", "2"])

    def test_the_total_adds_the_items_up(self):
        m, rows, _r = self.rows()
        cells = [draw.parts_row_cells(r, analysis(), m) for r in rows]
        total = next(c for c in cells if c["description"] == "TOTAL")
        self.assertEqual(total["qty"], "3")

    def test_the_remark_sends_the_reader_to_that_drawing(self):
        m, rows, _r = self.rows()
        cells = [draw.parts_row_cells(r, analysis(), m) for r in rows]
        self.assertEqual(cells[0]["remarks"], "SEE DRG")

    def test_an_entry_may_state_its_own_cells(self):
        m = manifest()
        m["sub_assembly_sheets"][0].update(
            material="ASSEMBLY", weight="1.20 kg", remarks="BUILD FIRST")
        rows, _r = draw.parts_table_plan(m, analysis(), 50,
                                         items="sub_assembly")
        c = draw.parts_row_cells(rows[0], analysis(), m)
        self.assertEqual((c["material"], c["weight"], c["remarks"]),
                         ("ASSEMBLY", "1.20 kg", "BUILD FIRST"))

    def test_a_long_item_list_still_goes_to_a_continuation_sheet(self):
        m = manifest()
        _rows, report = draw.parts_table_plan(m, analysis(), 1,
                                              items="sub_assembly")
        self.assertEqual(report["sheets"], 2)
        self.assertTrue(report["fallbacks"])

    def test_the_default_table_is_the_one_it_always_was(self):
        """`items` unstated is per PART, byte for byte."""
        m = manifest()
        m["assembly_sheet"].pop("items")
        self.assertEqual(draw.item_mode(m["assembly_sheet"]), "part")
        rows, _r = draw.parts_table_plan(m, analysis(), 50)
        self.assertEqual([r["kind"] for r in rows], ["part"] * 4)


class OneBalloonPerSubAssemblyTest(unittest.TestCase):
    """The view's instances are collapsed by item, so every landing test
    asks about the sub-assembly's own ink."""

    def job(self):
        return {"instances": [
            {"name": "SUB_A/LPLATE", "label": "LPLATE",
             "bbox": [0.0, 0.0, 20.0, 10.0], "edges": ["a"]},
            {"name": "SUB_A/LBLOCK", "label": "LBLOCK",
             "bbox": [0.0, 10.0, 20.0, 20.0], "edges": ["b"]},
            {"name": "SUB_B/RBLOCK", "label": "RBLOCK",
             "bbox": [40.0, 0.0, 60.0, 10.0], "edges": ["c"]},
            {"name": "ROD", "label": "ROD",
             "bbox": [80.0, 0.0, 90.0, 4.0], "edges": ["d"]}]}

    def test_one_instance_per_item_with_all_its_ink(self):
        out = draw.collapse_instances(
            self.job(), draw.item_groups(manifest(), analysis()))
        by = {i["name"]: i for i in out["instances"]}
        self.assertEqual(sorted(by), ["01", "02", "ROD"])
        self.assertEqual(by["01"]["edges"], ["a", "b"])
        self.assertEqual(by["01"]["bbox"], [0.0, 0.0, 20.0, 20.0])
        self.assertEqual(by["01"]["center"], [10.0, 10.0])

    def test_a_part_under_no_item_keeps_its_own_instance(self):
        out = draw.collapse_instances(
            self.job(), draw.item_groups(manifest(), analysis()))
        self.assertIn("ROD", [i["name"] for i in out["instances"]])

    def test_nothing_collapses_without_groups(self):
        job = self.job()
        self.assertIs(draw.collapse_instances(job, {}), job)
        self.assertIsNone(draw.collapse_instances(None, {"a": "1"}))

    def test_the_plan_balloons_the_items(self):
        job = draw.collapse_instances(
            self.job(), draw.item_groups(manifest(), analysis()))
        plan = draw.balloon_plan(manifest(), {"front": job},
                                 {"01": "01", "02": "02"},
                                 items=["01", "02"])
        self.assertEqual(sorted(plan), ["01", "02"])
        self.assertEqual(plan["01"][0], "front")

    def test_an_item_no_view_shows_is_not_ballooned(self):
        job = draw.collapse_instances(
            self.job(), {"SUB_A": "01"})
        plan = draw.balloon_plan(manifest(), {"front": job},
                                 {"01": "01", "02": "02"},
                                 items=["01", "02"])
        self.assertEqual(sorted(plan), ["01"])

    def test_and_the_parts_are_not_ballooned_on_the_general_arrangement(self):
        job = draw.collapse_instances(
            self.job(), draw.item_groups(manifest(), analysis()))
        plan = draw.balloon_plan(manifest(), {"front": job},
                                 {"01": "01", "02": "02"},
                                 items=["01", "02"])
        self.assertNotIn("03", plan)
        self.assertNotIn("04", plan)


class WhatTheSheetBalloonsTest(unittest.TestCase):
    """A balloon names an ITEM of the sheet, and what an item is depends
    on what the sheet is a list of (issue #75).

    `draw.balloon_plan` has always read a general arrangement's
    `balloon_in` against its ITEM numbers; the lock checked every
    balloon key against the part ids alone, so a GA could not be told
    where to put an item's balloon — and `balloon_in` is the lever the
    layout check's own messages point to."""

    def ga(self, **over):
        m = manifest()
        m["assembly_sheet"].update(over)
        return m

    def problems(self, **over):
        return mf.assembly_sheet_problems(self.ga(**over))

    def parts_sheet(self, **over):
        m = manifest()
        m["assembly_sheet"].pop("items", None)
        m["sub_assembly_sheets"] = []
        m["assembly_sheet"].update(over)
        return mf.assembly_sheet_problems(m)

    # ---- what the sheet is a list of

    def test_a_general_arrangement_balloons_its_items(self):
        ids, noun = mf.balloon_ids(manifest(), manifest()["assembly_sheet"])
        self.assertEqual(ids, {"01", "02"})
        self.assertEqual(noun, "item")

    def test_and_an_ordinary_sheet_balloons_its_parts(self):
        m = manifest()
        m["assembly_sheet"].pop("items", None)
        ids, noun = mf.balloon_ids(m, m["assembly_sheet"])
        self.assertEqual(ids, {"01", "02", "03", "04"})
        self.assertEqual(noun, "part")

    def test_an_entry_with_no_item_is_known_by_its_drawing_number(self):
        """Which is what draw.item_groups keys it by."""
        m = manifest()
        m["sub_assembly_sheets"][0].pop("item")
        ids, _noun = mf.balloon_ids(m, m["assembly_sheet"])
        self.assertIn("FX-10", ids)

    # ---- balloon_in

    def test_balloon_in_may_name_an_item(self):
        self.assertEqual(self.problems(balloon_in={"01": "front"}), [])

    def test_a_part_id_on_a_general_arrangement_is_refused(self):
        """Part 03 is on a sub-assembly's sheet, not on this one."""
        said = self.problems(balloon_in={"03": "front"})
        self.assertTrue(any("no such item: 03" in p for p in said), said)

    def test_and_the_message_says_item_not_part(self):
        said = self.problems(balloon_in={"99": "front"})
        self.assertTrue(any("no such item" in p for p in said), said)
        self.assertFalse(any("no such part" in p for p in said), said)

    def test_an_ordinary_sheet_still_names_its_parts(self):
        self.assertEqual(self.parts_sheet(balloon_in={"03": "front"}), [])
        said = self.parts_sheet(balloon_in={"99": "front"})
        self.assertTrue(any("no such part: 99" in p for p in said), said)

    # ---- the other things a sheet balloons

    def test_a_detail_balloons_the_items_too(self):
        detail = {"label": "B", "scale": "2:1", "of": "front",
                  "center": [0.0, 0.0], "radius": 10.0}
        self.assertEqual(
            self.problems(detail_views=[dict(detail, balloons=["01"])]), [])
        said = self.problems(detail_views=[dict(detail, balloons=["03"])])
        self.assertTrue(any("no such item" in p for p in said), said)

    def test_and_so_does_a_local_section(self):
        local = {"label": "S", "center": [0.0, 0.0], "radius": 10.0,
                 "depth_frac": 0.5}
        self.assertEqual(
            self.problems(local_sections=[dict(local, balloons=["02"])]), [])
        said = self.problems(local_sections=[dict(local, balloons=["04"])])
        self.assertTrue(any("no such item" in p for p in said), said)

    def test_not_shown_names_an_item(self):
        m = self.ga(not_shown=["01"])
        m["assembly_sheet"]["fab_notes"] = ["ITEM 01 IS SUPPLIED LOOSE."]
        self.assertEqual([p for p in mf.assembly_sheet_problems(m)
                          if "no such" in p], [])
        said = self.problems(not_shown=["03"])
        self.assertTrue(any("no such item" in p for p in said), said)

    def test_and_a_pinned_column_names_one_as_the_sheet_draws_it(self):
        """Keyed by the number the drawing prints (issue #50)."""
        self.assertEqual(
            self.problems(balloon_sides={"left": ["1"], "right": ["02"]}),
            [])
        said = self.problems(balloon_sides={"left": ["03"]})
        self.assertTrue(any("no such item: 03" in p for p in said), said)

    # ---- and the engine does what the lock now allows

    def test_the_engine_honours_an_item_pinned_to_a_view(self):
        job = {"instances": [
            {"name": "SUB_A/LPLATE", "label": "LPLATE",
             "bbox": [0.0, 0.0, 20.0, 10.0], "edges": ["a"]},
            {"name": "SUB_B/RBLOCK", "label": "RBLOCK",
             "bbox": [40.0, 0.0, 60.0, 10.0], "edges": ["c"]}]}
        groups = draw.item_groups(manifest(), analysis())
        views = {"front": draw.collapse_instances(job, groups),
                 "section": draw.collapse_instances(job, groups)}
        m = self.ga(balloon_in={"01": "section"})
        plan = draw.balloon_plan(m, views, {"01": "01", "02": "02"},
                                 items=["01", "02"])
        self.assertEqual(plan["01"][0], "section")


class EachSheetDrawsItsOwnTest(unittest.TestCase):
    """What the builder is handed for each sheet of the set."""

    def test_the_general_arrangement_gets_the_manifest_itself(self):
        m = manifest()
        self.assertIs(
            draw.sheet_manifest(m, m["assembly_sheet"], analysis()), m)

    def test_a_sub_assembly_sheet_lists_only_its_own_parts(self):
        m = manifest()
        spec = m["sub_assembly_sheets"][0]
        sub = {"assembly": {"part_usage": {
            "/m/plate.FCStd": {"qty": 1, "used_in": ["LPLATE"]},
            "/m/block.FCStd": {"qty": 1, "used_in": ["LBLOCK"]}}}}
        mine = draw.sheet_manifest(m, spec, sub)
        self.assertEqual([p["part_id"] for p in mine["parts"]], ["01", "02"])
        self.assertIs(mine["assembly_sheet"], spec)
        self.assertEqual([p["part_id"] for p in m["parts"]],
                         ["01", "02", "03", "04"])     # m is untouched

    def test_an_analysis_with_no_part_usage_keeps_every_part(self):
        m = manifest()
        mine = draw.sheet_manifest(m, m["sub_assembly_sheets"][0],
                                   {"assembly": {}})
        self.assertEqual(len(mine["parts"]), 4)

    def test_the_set_is_the_general_arrangement_then_the_rest(self):
        got = draw.assembly_sheets(manifest())
        self.assertEqual([t for _a, t, _f in got],
                         ["assembly", "sub0", "sub1"])
        self.assertEqual([f for _a, _t, f in got],
                         ["/m/asm_sheet.FCStd", "/m/asm_left.FCStd",
                          "/m/asm_right.FCStd"])

    def test_a_manifest_with_no_set_is_the_one_sheet_it_always_was(self):
        m = manifest()
        m.pop("sub_assembly_sheets")
        self.assertEqual([t for _a, t, _f in draw.assembly_sheets(m)],
                         ["assembly"])

    def test_every_sheet_of_the_set_is_projected(self):
        ids = [j["id"] for j in draw.collect_jobs(manifest())]
        self.assertIn("assembly:front", ids)
        self.assertIn("sub0:front", ids)
        self.assertIn("sub1:front", ids)

    def test_each_against_its_own_document(self):
        jobs = {j["id"]: j for j in draw.collect_jobs(manifest())}
        self.assertEqual(jobs["sub0:front"]["file"], "/m/asm_left.FCStd")
        self.assertEqual(jobs["sub1:front"]["file"], "/m/asm_right.FCStd")

    def test_a_sub_assembly_s_section_is_its_own_job(self):
        m = manifest()
        m["sub_assembly_sheets"][0]["section"] = {
            "enabled": True, "projection": "below", "offset_frac": 0.5}
        ids = [j["id"] for j in draw.collect_jobs(m)]
        self.assertIn("sub0:section", ids)
        self.assertNotIn("assembly:section", ids)

    def test_a_disabled_entry_is_not_drawn(self):
        m = manifest()
        m["sub_assembly_sheets"][0]["enabled"] = False
        ids = [j["id"] for j in draw.collect_jobs(m)]
        self.assertNotIn("sub0:front", ids)


class ItsOwnAnalysisTest(unittest.TestCase):
    """A sub-assembly's cut plane is in ITS document's coordinates."""

    def test_the_general_arrangement_reads_the_manifest_s_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            ana = Path(tmp) / "ga.json"
            ana.write_text(json.dumps(analysis()))
            m = manifest(_analysis_path=str(ana))
            got = draw.sheet_analysis(m, m["assembly_sheet"])
            self.assertEqual(got["assembly"]["file"], "/m/asm_sheet.FCStd")

    def test_an_entry_reads_the_one_it_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "ga.json").write_text(json.dumps(analysis()))
            own = analysis()
            own["assembly"]["file"] = "/m/asm_left.FCStd"
            own["assembly"]["bbox_max"] = [20, 20, 20]
            (tmp / "a_left.json").write_text(json.dumps(own))
            m = manifest(_analysis_path=str(tmp / "ga.json"))
            m["sub_assembly_sheets"][0]["analysis"] = str(tmp / "a_left.json")
            draw._ANALYSIS_CACHE.clear()
            got = draw.sheet_analysis(m, m["sub_assembly_sheets"][0])
            self.assertEqual(got["assembly"]["file"], "/m/asm_left.FCStd")
            self.assertEqual(got["assembly"]["bbox_max"], [20, 20, 20])

    def test_an_analysis_that_is_not_there_fails_loudly(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            ana = Path(tmp) / "ga.json"
            ana.write_text(json.dumps(analysis()))
            m = manifest(_analysis_path=str(ana))
            m["sub_assembly_sheets"][0]["analysis"] = str(
                Path(tmp) / "gone.json")
            draw._ANALYSIS_CACHE.clear()
            err = io.StringIO()
            with self.assertRaises(SystemExit), \
                    contextlib.redirect_stderr(err):
                draw.sheet_analysis(m, m["sub_assembly_sheets"][0])
            self.assertIn("is not there", err.getvalue())
            self.assertIn("--out", err.getvalue())


class TheLockTest(unittest.TestCase):
    """What /finalise refuses in a set."""

    def problems(self, **over):
        return mf.set_problems(manifest(**over))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        for name in ("asm_left.FCStd", "asm_right.FCStd"):
            (d / name).write_bytes(b"x")
        for name in ("a_left.json", "a_right.json"):
            (d / name).write_text("{}")
        self.dir = d

    def tearDown(self):
        self.tmp.cleanup()

    def good(self, **over):
        m = manifest(**over)
        m["model_dir"] = str(self.dir)
        for spec in m["sub_assembly_sheets"]:
            spec["analysis"] = str(self.dir / Path(spec["analysis"]).name)
        return m

    def test_a_good_set_locks(self):
        self.assertEqual(mf.set_problems(self.good()), [])

    def test_a_document_that_is_not_there_is_refused(self):
        m = self.good()
        m["sub_assembly_sheets"][0]["document"] = "asm_nowhere.FCStd"
        self.assertTrue(any("is not there" in p
                            for p in mf.set_problems(m)))

    def test_an_entry_with_no_document_is_refused(self):
        m = self.good()
        m["sub_assembly_sheets"][0].pop("document")
        self.assertTrue(any("no document" in p for p in mf.set_problems(m)))

    def test_an_entry_with_no_analysis_of_its_own_is_refused(self):
        m = self.good()
        m["sub_assembly_sheets"][0].pop("analysis")
        bad = mf.set_problems(m)
        self.assertTrue(any("no analysis" in p for p in bad))
        self.assertTrue(any("ITS OWN bbox" in p for p in bad))

    def test_an_analysis_that_is_not_there_is_refused(self):
        m = self.good()
        m["sub_assembly_sheets"][0]["analysis"] = str(self.dir / "gone.json")
        self.assertTrue(any("analysis" in p and "is not there" in p
                            for p in mf.set_problems(m)))

    def test_an_entry_with_no_drawing_number_is_refused(self):
        for key in ("drg_no", "description"):
            m = self.good()
            m["sub_assembly_sheets"][0].pop(key)
            self.assertTrue(any(f"no {key}" in p
                                for p in mf.set_problems(m)), key)

    def test_two_sheets_of_a_set_may_not_share_a_drawing_number(self):
        m = self.good()
        m["sub_assembly_sheets"][1]["drg_no"] = "FX-10"
        self.assertTrue(any("already another sheet's" in p
                            for p in mf.set_problems(m)))

    def test_nor_may_the_general_arrangement_s_be_reused(self):
        m = self.good()
        m["sub_assembly_sheets"][0]["drg_no"] = "FX-00"
        self.assertTrue(any("already another sheet's" in p
                            for p in mf.set_problems(m)))

    def test_an_item_number_is_needed_when_the_ga_balloons_by_item(self):
        m = self.good()
        m["sub_assembly_sheets"][0].pop("item")
        self.assertTrue(any("no item" in p for p in mf.set_problems(m)))

    def test_two_entries_may_not_share_an_item_number(self):
        m = self.good()
        m["sub_assembly_sheets"][1]["item"] = "01"
        self.assertTrue(any("already another" in p and "item" in p
                            for p in mf.set_problems(m)))

    def test_items_by_part_needs_no_item_numbers(self):
        m = self.good()
        m["assembly_sheet"]["items"] = "part"
        for spec in m["sub_assembly_sheets"]:
            spec.pop("item")
        self.assertEqual(mf.set_problems(m), [])

    def test_an_items_mode_nobody_recognises_is_refused(self):
        m = self.good()
        m["assembly_sheet"]["items"] = "subassembly"
        self.assertTrue(any("items 'subassembly'" in p
                            for p in mf.set_problems(m)))

    def test_balloons_by_item_with_no_entries_is_refused(self):
        m = self.good()
        m["sub_assembly_sheets"] = []
        self.assertTrue(any("the manifest has none" in p
                            for p in mf.set_problems(m)))

    def test_each_entry_is_checked_as_an_assembly_sheet(self):
        """Its section, its details, its balloon_in — the same rules."""
        m = self.good()
        m["sub_assembly_sheets"][0]["scale"] = "sideways"
        bad = mf.set_problems(m)
        self.assertTrue(any("sub_assembly_sheets[0]" in p and "scale" in p
                            for p in bad), bad)

    def test_and_names_itself_in_the_finding(self):
        m = self.good()
        m["sub_assembly_sheets"][1]["front_view"] = "sideways"
        self.assertTrue(any(p.startswith("sub_assembly_sheets[1]:")
                            for p in mf.set_problems(m)))

    def test_a_manifest_with_no_set_at_all_is_quiet(self):
        m = self.good()
        m.pop("sub_assembly_sheets")
        m["assembly_sheet"].pop("items")
        self.assertEqual(mf.set_problems(m), [])

    def test_the_lock_calls_it(self):
        src = (SRC / "manifest.py").read_text()
        self.assertIn("problems += set_problems(m)", src)


@unittest.skipUnless(HAVE_FC, "FreeCAD AppImage not present")
class RealDrawingSetTest(unittest.TestCase):
    """The whole set, from the real two-level fixture: a general
    arrangement over two sub-assembly documents, each analysed and drawn
    on its own."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="fabpipe-set-")
        d = Path(cls.tmp.name)
        cls.dir = d
        common.run_freecad(ROOT / "tests" / "make_fixtures.py", str(d),
                           timeout=900)
        cls.ana = {}
        for tag, name in (("ga", "asm_sheet.FCStd"),
                          ("left", "asm_left.FCStd"),
                          ("right", "asm_right.FCStd")):
            out = d / f"analysis_{tag}.json"
            common.run_freecad(SRC / "fc_analyse.py", str(d), name,
                               str(out), timeout=900)
            cls.ana[tag] = json.loads(out.read_text())
        cls.m = cls.manifest(d)
        draw.SCRATCH_DIR = d / "work"
        draw._ANALYSIS_CACHE.clear()
        cls.proj = draw.run_projections(cls.m, cls.ana["ga"])
        cls.built = {}
        for asm, tag, _f in draw.assembly_sheets(cls.m):
            cls.built[tag] = draw.build_assembly_sheet(cls.m, cls.proj,
                                                       asm, tag)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @staticmethod
    def manifest(d):
        def p(pid, stem, desc, **kw):
            out = {"part_id": pid, "file": str(d / f"{stem}.FCStd"),
                   "description": desc, "drg_no": f"FX-{pid}",
                   "material": "IS 2062 E250", "qty": 1, "front_view": "+Z",
                   "scale": "1:1", "section": {"enabled": False}}
            out.update(kw)
            return out
        return {"locked": True, "project": "SET", "drg_no_prefix": "FX",
                "rev": "00", "model_dir": str(d),
                "assembly_file": str(d / "asm_sheet.FCStd"),
                "_analysis_path": str(d / "analysis_ga.json"),
                "parts": [p("01", "plate", "BASE PLATE"),
                          p("02", "block", "BLOCK", qty=2),
                          p("03", "shim", "SHIM"),
                          p("04", "rod", "GUIDE ROD"),
                          p("05", "screw", "M4 SCREW", sheet=False,
                            drg_no="IS 1364-3")],
                "assembly_sheet": {
                    "enabled": True, "description": "GENERAL ARRANGEMENT",
                    "drg_no": "FX-00", "front_view": "+Y", "scale": "1:2",
                    "balloons": True, "items": "sub_assembly",
                    "section": {"enabled": False},
                    "parts_table": {"group_by": "none"}},
                "sub_assembly_sheets": [
                    {"document": "asm_left.FCStd",
                     "analysis": str(d / "analysis_left.json"),
                     "item": "01", "drg_no": "FX-10",
                     "description": "LEFT SUB-ASSEMBLY",
                     "front_view": "+Y", "scale": "1:1", "balloons": True,
                     "section": {"enabled": True, "projection": "below",
                                 "offset_frac": 0.5, "label": "A"}},
                    {"document": "asm_right.FCStd",
                     "analysis": str(d / "analysis_right.json"),
                     "item": "02", "drg_no": "FX-20",
                     "description": "RIGHT SUB-ASSEMBLY",
                     "front_view": "+Y", "scale": "1:1", "balloons": True,
                     "section": {"enabled": False}}]}

    # --- the model really is readable three ways ----------------------

    def test_each_document_analyses_as_an_assembly_of_its_own(self):
        self.assertEqual(len(self.ana["ga"]["assembly"]["part_usage"]), 5)
        left = self.ana["left"]["assembly"]
        self.assertEqual(sorted(i["name"] for i in left["instances"]),
                         ["LBLOCK", "LPLATE"])
        self.assertEqual(len(left["part_usage"]), 2)
        self.assertEqual(left["issues"], [])
        # and its own bbox, which is what its cut plane is placed in
        self.assertNotEqual(left["bbox_max"],
                            self.ana["ga"]["assembly"]["bbox_max"])

    # --- the general arrangement --------------------------------------

    def test_the_general_arrangement_places_everything(self):
        _ctx, _r, lay, _meta = self.built["assembly"][0]
        self.assertEqual(lay["unresolved"], [])

    def test_it_balloons_the_two_sub_assemblies_and_nothing_else(self):
        _c, _r, _l, meta = self.built["assembly"][0]
        self.assertEqual(sorted(meta["balloons"]["ballooned"]),
                         ["01", "02"])
        self.assertEqual(meta["balloons"]["not_shown"], [])

    def test_its_table_is_the_two_sub_assemblies_and_a_total(self):
        _c, _r, _l, meta = self.built["assembly"][0]
        cells = meta["parts_table"]["cells"]
        self.assertEqual([c["pno"] for c in cells], ["01", "02", ""])
        self.assertEqual([c["drg_no"] for c in cells],
                         ["FX-10", "FX-20", ""])
        self.assertEqual(cells[-1]["description"], "TOTAL")

    def test_and_no_part_of_a_sub_assembly_is_listed_on_it(self):
        _c, _r, _l, meta = self.built["assembly"][0]
        said = " ".join(c["description"] for c in
                        meta["parts_table"]["cells"])
        for desc in ("BASE PLATE", "BLOCK", "SHIM", "M4 SCREW"):
            self.assertNotIn(desc, said)

    # --- the sub-assembly sheets ---------------------------------------

    def test_each_sub_assembly_sheet_is_drawn(self):
        for tag in ("sub0", "sub1"):
            self.assertTrue(self.built[tag], tag)
            _c, _r, lay, _m = self.built[tag][0]
            self.assertEqual(lay["unresolved"], [], tag)

    def test_it_lists_and_balloons_only_its_own_parts(self):
        _c, _r, _l, meta = self.built["sub0"][0]
        cells = meta["parts_table"]["cells"]
        got = {c["description"] for c in cells if c["pno"]}
        self.assertEqual(got, {"BASE PLATE", "BLOCK"})
        self.assertEqual(sorted(meta["balloons"]["ballooned"]),
                         ["01", "02"])

    def test_the_other_sheet_lists_the_other_parts(self):
        _c, _r, _l, meta = self.built["sub1"][0]
        got = {c["description"] for c in meta["parts_table"]["cells"]
               if c["pno"]}
        self.assertEqual(got, {"BLOCK", "SHIM"})

    def test_each_carries_its_own_drawing_number_and_scale(self):
        for tag, drg, scale in (("sub0", "FX-10", "1:1"),
                                ("sub1", "FX-20", "1:1"),
                                ("assembly", "FX-00", "1:2")):
            ctx = self.built[tag][0][0]
            said = ctx.render()
            self.assertIn(f"DRG. NO.     \\n{drg}", said, tag)
            self.assertIn(f"SCALE : {scale}", said, tag)

    def test_a_sub_assembly_sheet_may_carry_its_own_section(self):
        _c, _r, _l, meta = self.built["sub0"][0]
        self.assertTrue(meta["section"])
        _c, _r, _l, meta1 = self.built["sub1"][0]
        self.assertFalse(meta1["section"])

    def test_its_section_is_cut_in_its_own_coordinates(self):
        """The plane is placed in the SUB-assembly's bbox, not the
        product's: half way through the left sub-assembly is not half way
        through the whole thing."""
        job = draw.assembly_section_job(
            self.m, self.m["sub_assembly_sheets"][0], "sub0",
            str(self.dir / "asm_left.FCStd"), self.ana["left"])
        self.assertEqual(job["id"], "sub0:section")
        self.assertEqual(job["file"], str(self.dir / "asm_left.FCStd"))
        got = self.proj["sub0:section"]
        lo = self.ana["left"]["assembly"]["bbox_min"]
        hi = self.ana["left"]["assembly"]["bbox_max"]
        self.assertTrue(got.get("hatch_groups"))
        # the cut is no bigger than the sub-assembly it is cut from
        w = got["bounds"][1][0] - got["bounds"][0][0]
        self.assertLessEqual(w, max(h - l for h, l in zip(hi, lo)) + 1.0)

    def test_the_sheets_of_the_set_are_three_separate_drawings(self):
        self.assertEqual(sorted(self.built), ["assembly", "sub0", "sub1"])
        for tag in self.built:
            ctx = self.built[tag][0][0]
            self.assertTrue(ctx.render().startswith("MUSACAD 14"), tag)


if __name__ == "__main__":
    unittest.main()
