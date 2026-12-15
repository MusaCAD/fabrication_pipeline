# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""SIZE and REMARKS, stated per part (issue #39).

Run with:  python3 -m unittest discover -s tests -v

Both cells always printed "-". For a part with no sheet of its own that
row is the only place the vendor learns how it is made — "CUT FROM GROUND
ROD %%c1.5 h9 X 29.2" or "A4-70, PASSIVATED" — so the size had to be
squeezed into DESCRIPTION and the rest moved into the general notes,
away from the row it belongs to.
"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import draw  # noqa: E402
import verify  # noqa: E402

ROD = "CUT FROM GROUND ROD %%c1.5 h9 X 29.2"
PASS = "A4-70, PASSIVATED"
SUB = "KitAssembly"


def part(pid, **kw):
    p = {"part_id": pid, "file": f"/m/{pid}.FCStd", "qty": 1,
         "description": f"PART {pid}", "material": "SS 304",
         "drg_no": f"FX-{pid}"}
    p.update(kw)
    return p


def manifest():
    return {"locked": True, "project": "FIXTURE", "rev": "00",
            "parts": [
                part("01", size=ROD, remarks="ENDS CHAMFERED 0.2 X 45%%d"),
                part("02"),
                part("03", description="M4 X 10 CSK SCREW", sheet=False,
                     drg_no="ISO 10642", material="A4-70", remarks=PASS),
                part("04", description="M4 X 10 CSK SCREW", sheet=False,
                     drg_no="ISO 10642", material="A4-70", remarks=PASS)],
            "assembly_sheet": {"enabled": True, "drg_no": "FX-00",
                               "description": "FIXTURE ASSEMBLY",
                               "scale": "1:2", "front_view": "+Y",
                               "balloons": False}}


def analysis():
    use = {f"/m/{p}.FCStd": {"qty": 1, "used_in": [f"{SUB}/P{p}"]}
           for p in ("01", "02", "03", "04")}
    return {"assembly": {"part_usage": use, "instances": [], "file": "",
                         "document": "", "workbench": "Assembly",
                         "joints": [], "issues": [], "bbox_min": [0, 0, 0],
                         "bbox_max": [100, 60, 40]},
            "parts": []}


def cells_of(**kw):
    kw.setdefault("max_rows", 50)
    rows, _ = draw.parts_table_plan(manifest(), analysis(),
                                    kw.pop("max_rows"), **kw)
    return rows, [draw.parts_row_cells(r, analysis(), manifest())
                  for r in rows]


class PartRowTest(unittest.TestCase):

    def test_a_stated_size_and_remark_reach_the_row(self):
        _rows, cells = cells_of()
        row = next(c for c in cells if c["pno"] == "1")
        self.assertEqual(row["size"], ROD)
        self.assertEqual(row["remarks"], "ENDS CHAMFERED 0.2 X 45%%d")

    def test_an_unstated_cell_is_the_dash_it_always_was(self):
        _rows, cells = cells_of()
        row = next(c for c in cells if c["pno"] == "2")
        self.assertEqual(row["size"], "-")
        self.assertEqual(row["remarks"], "-")

    def test_blank_text_is_a_dash_too(self):
        self.assertEqual(draw.cell_value({"size": "   "}, "size"), "-")
        self.assertEqual(draw.cell_value({}, "remarks"), "-")


class GroupRowTest(unittest.TestCase):
    """One row standing for several parts states only what they all do."""

    def test_a_remark_every_member_states_is_carried_with_the_count(self):
        _rows, cells = cells_of(group_hardware=True)
        grp = next(c for c in cells if c["pno"] == "3, 4")
        self.assertEqual(grp["remarks"], f"{PASS}, 2 ITEMS")

    def test_a_cell_they_disagree_about_stays_a_dash(self):
        parts = [part("03", remarks=PASS), part("04", remarks="PLAIN")]
        self.assertEqual(draw.common_cell(parts, "remarks"), "-")

    def test_an_unstated_cell_stays_a_dash_and_keeps_the_count(self):
        _rows, cells = cells_of(group_hardware=True)
        grp = next(c for c in cells if c["pno"] == "3, 4")
        self.assertEqual(grp["size"], "-")
        self.assertIn("2 ITEMS", grp["remarks"])


class ValueCheckTest(unittest.TestCase):
    """A size with a number in it is a value the manifest states."""

    def test_the_part_sheet_states_its_own_size_and_remarks(self):
        claims = verify.stated_values(manifest(), manifest()["parts"][0])
        texts = [c["text"] for c in claims]
        self.assertIn(verify.shown(ROD), texts)
        self.assertIn(verify.shown("ENDS CHAMFERED 0.2 X 45%%d"),
                      texts)

    def test_a_part_that_states_neither_claims_neither(self):
        claims = verify.stated_values(manifest(), manifest()["parts"][1])
        self.assertEqual([c for c in claims if c["kind"] == "parts table"],
                         [])

    def test_the_assembly_states_the_cells_as_planned(self):
        _rows, cells = cells_of()
        claims = verify.stated_assembly_values(
            manifest(), manifest()["assembly_sheet"], cells)
        texts = [c["text"] for c in claims]
        self.assertIn(verify.shown(ROD), texts)

    def test_a_sheet_printing_another_length_is_reported(self):
        """The cell carries a number, so a wrong one has to be caught."""
        wrong = ROD.replace("29.2", "30")
        sheet = ("MTEXT 0 0 2.5 4 0 0 0 7 255 255 255 0 25\n"
                 f"{wrong}\n\nEND")
        m = manifest()
        found = verify.check_sheet(m, m["parts"][0], sheet)
        size = [f for f in found if "29.2" in f["what"]]
        self.assertEqual([f["kind"] for f in size], ["changed"])
        self.assertIn("29.2", size[0]["what"])

    def test_the_same_sheet_with_the_size_it_states_passes(self):
        sheet = f"MTEXT 0 0 2.5 4 0 0 0 7 255 255 255 0 25\n{ROD}\n\nEND"
        m = manifest()
        found = verify.check_sheet(m, m["parts"][0], sheet)
        self.assertEqual([f for f in found if "29.2" in f["what"]], [])


if __name__ == "__main__":
    unittest.main()
