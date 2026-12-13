# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A WEIGHT cell the manifest may state (issue #43).

Run with:  python3 -m unittest discover -s tests -v

The WEIGHT cell was always computed: the modelled solid's volume times
the density its material implies. That is right for a part drawn as
itself and wrong for a sheet that draws one REPRESENTATIVE of several —
a tabulated drawing whose variants differ in size, a kit row whose model
is one disc of eight. The cell then printed that one member's mass and
the reader took it for the family's, with nothing on the sheet to say
otherwise.

`"weight": "SEE KIT TABLE"` (or "174 g (KIT)", or per row as SIZE and
REMARKS may be, issue #48) replaces the computed value with the words
that are true. The computed value is then not compared at all, and the
stated text is a value the sheet carries and the manifest states, so the
value check claims it: it may well carry a number of its own.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import draw  # noqa: E402
import manifest as mf  # noqa: E402
import verify  # noqa: E402

KIT = "SEE KIT TABLE"
GRAMS = "174 g (KIT)"


def part(**kw):
    p = {"part_id": "13", "file": "/m/kit.FCStd", "qty": 1,
         "description": "TRIM DISC KIT", "material": "SS 316",
         "drg_no": "WQ-13"}
    p.update(kw)
    return p


class StatedCellTest(unittest.TestCase):
    """"Nothing stated" and "the dash" are no longer the same answer."""

    def test_nothing_stated_is_none(self):
        for v in (None, "", "   ", {}, {"sheet": ""}):
            self.assertIsNone(draw.stated_cell(part(weight=v), "weight"))

    def test_a_plain_string_is_stated_for_either_row(self):
        p = part(weight=KIT)
        for row in draw.CELL_ROWS:
            self.assertEqual(draw.stated_cell(p, "weight", row), KIT)

    def test_a_map_states_the_row_it_names_and_no_other(self):
        p = part(weight={"assembly": KIT})
        self.assertEqual(draw.stated_cell(p, "weight", "assembly"), KIT)
        self.assertIsNone(draw.stated_cell(p, "weight", "sheet"))

    def test_it_is_the_dash_the_cell_printed_before(self):
        self.assertEqual(draw.cell_value(part(), "weight"), "-")
        self.assertEqual(draw.cell_value(part(weight=KIT), "weight"), KIT)

    def test_the_words_are_kept_as_they_stand(self):
        self.assertEqual(draw.stated_cell(part(weight="  174 g  "),
                                          "weight"), "174 g")


class WeightCellTest(unittest.TestCase):
    """What replaces the computed mass, and what does not."""

    def test_unstated_it_is_the_mass_it_always_was(self):
        self.assertEqual(draw.weight_cell(part(), 1.234),
                         draw.weight_label(1.234))
        self.assertEqual(draw.weight_cell(part(), 1.234), "1.23 kg")

    def test_unstated_and_unknown_is_the_dash_it_always_was(self):
        self.assertEqual(draw.weight_cell(part(), None), "-")

    def test_stated_it_replaces_the_mass(self):
        self.assertEqual(draw.weight_cell(part(weight=KIT), 1.234), KIT)
        self.assertEqual(draw.weight_cell(part(weight=GRAMS), 1.234), GRAMS)

    def test_and_the_mass_is_not_compared_at_all(self):
        """The point of the key: the modelled solid is one member of a
        family, so its mass is not the cell's business any more."""
        p = part(weight=KIT)
        for wkg in (None, 0.0, 0.00012, 999.0):
            self.assertEqual(draw.weight_cell(p, wkg), KIT)

    def test_each_row_takes_its_own(self):
        p = part(weight={"assembly": KIT})
        self.assertEqual(draw.weight_cell(p, 1.234, "assembly"), KIT)
        self.assertEqual(draw.weight_cell(p, 1.234, "sheet"), "1.23 kg")

    def test_small_hardware_still_drops_to_grams(self):
        self.assertEqual(draw.weight_cell(part(), 0.0042), "4.20 g")


class PartsTableTest(unittest.TestCase):
    """The assembly's own table row."""

    def rows(self, p, m=None):
        return draw.parts_row_cells({"kind": "part", "part": p},
                                    {"parts": []}, m or {"parts": [p]})

    def test_the_assembly_row_prints_the_stated_words(self):
        self.assertEqual(self.rows(part(weight=KIT))["weight"], KIT)

    def test_a_row_the_manifest_does_not_name_is_computed(self):
        """Stated for the part's own sheet alone, the assembly's row is
        the cell it always was — the dash here, since this fixture's
        part is in no analysis."""
        self.assertEqual(self.rows(part(weight={"sheet": KIT}))["weight"],
                         "-")

    def test_a_hardware_group_prints_only_what_they_all_state(self):
        a = part(part_id="03", weight={"assembly": "2 g EACH"})
        b = part(part_id="04", weight={"assembly": "2 g EACH"})
        c = part(part_id="05", weight={"assembly": "5 g EACH"})
        row = {"kind": "group", "parts": [a, b], "qty": 8}
        cells = draw.parts_row_cells(row, {"parts": []}, {"parts": [a, b]})
        self.assertEqual(cells["weight"], "2 g EACH")
        self.assertEqual(draw.common_cell([a, c], "weight", "assembly"), "-")

    def test_a_group_whose_members_disagree_prints_neither(self):
        """A mass true of one of them would read as true of the lot."""
        a = part(part_id="03", weight={"assembly": "2 g EACH"})
        c = part(part_id="05", weight={"assembly": "5 g EACH"})
        row = {"kind": "group", "parts": [a, c], "qty": 8}
        cells = draw.parts_row_cells(row, {"parts": []}, {"parts": [a, c]})
        self.assertEqual(cells["weight"], "-")

    def test_a_group_that_states_nothing_is_the_dash_it_always_was(self):
        a, b = part(part_id="03"), part(part_id="04")
        row = {"kind": "group", "parts": [a, b], "qty": 8}
        cells = draw.parts_row_cells(row, {"parts": []}, {"parts": [a, b]})
        self.assertEqual(cells["weight"], "-")


class OnTheFinishedSheetTest(unittest.TestCase):
    """The part's own sheet, drawn."""

    def build(self, **kw):
        from test_leader_rules import nose_manifest
        from test_long_leaders import tube_front, tube_section
        with tempfile.TemporaryDirectory() as tmp:
            m, p = nose_manifest(Path(tmp), [])
            p.update(kw)
            proj = {"05:front": tube_front(), "05:section": tube_section()}
            ctx, _r, lay = draw.build_part_sheet(m, p, proj)
        return ctx.render(), lay, m, p

    def test_the_stated_words_reach_the_sheet(self):
        text, _lay, _m, _p = self.build(weight=KIT)
        self.assertIn(KIT, text.replace("\\n", " "))

    def test_the_assembly_s_words_do_not(self):
        text, _lay, _m, _p = self.build(weight={"assembly": KIT})
        self.assertNotIn(KIT, text.replace("\\n", " "))

    def test_a_stated_weight_answers_the_unknown_material_fault(self):
        """weight-unknown says the cell will print a dash because the
        material is not in the density table. A sheet that states its
        weight prints no dash, so there is nothing to report."""
        _t, lay, _m, _p = self.build(material="UNOBTAINIUM", weight=KIT)
        self.assertEqual([f for f in lay["faults"]
                          if "weight-unknown" in f], [])

    def test_and_without_one_it_is_reported_as_it_always_was(self):
        _t, lay, _m, _p = self.build(material="UNOBTAINIUM")
        self.assertTrue([f for f in lay["faults"] if "weight-unknown" in f])

    def test_a_weight_stated_for_the_other_row_does_not_answer_it(self):
        _t, lay, _m, _p = self.build(material="UNOBTAINIUM",
                                     weight={"assembly": KIT})
        self.assertTrue([f for f in lay["faults"] if "weight-unknown" in f])


class ValueCheckTest(unittest.TestCase):
    """A stated weight carries numbers, so it has to be claimed."""

    def claims(self, p):
        return verify.stated_values({"parts": [p]}, p)

    def test_the_stated_words_are_claimed(self):
        texts = [c["text"] for c in self.claims(part(weight=GRAMS))]
        self.assertIn(GRAMS, texts)

    def test_and_claimed_for_the_row_the_sheet_prints(self):
        p = part(weight={"sheet": "ON ITS OWN SHEET 1 g",
                         "assembly": "ON THE GENERAL ARRANGEMENT 2 g"})
        texts = [c["text"] for c in self.claims(p)]
        self.assertIn("ON ITS OWN SHEET 1 g", texts)
        self.assertNotIn("ON THE GENERAL ARRANGEMENT 2 g", texts)

    def test_the_computed_mass_is_claimed_by_nobody(self):
        """It never was: the sheet's own furniture carries it."""
        texts = [c["text"] for c in self.claims(part())]
        self.assertNotIn("-", texts)

    def test_the_sheet_that_states_it_reads_back_clean(self):
        from test_leader_rules import nose_manifest
        from test_long_leaders import tube_front, tube_section
        with tempfile.TemporaryDirectory() as tmp:
            m, p = nose_manifest(Path(tmp), [])
            p["weight"] = GRAMS
            proj = {"05:front": tube_front(), "05:section": tube_section()}
            ctx, _r, _lay = draw.build_part_sheet(m, p, proj)
        found = verify.check_sheet(m, p, ctx.render())
        self.assertEqual([f for f in found if "174" in f["what"]], [], found)


class TheLockTest(unittest.TestCase):
    """What /finalise refuses."""

    def problems(self, v):
        return mf.cell_problems(part(weight=v), "part 13")

    def test_a_plain_string_and_a_good_map_pass(self):
        self.assertEqual(self.problems(KIT), [])
        self.assertEqual(self.problems({"assembly": KIT}), [])
        self.assertEqual(self.problems(None), [])

    def test_a_row_nobody_recognises_is_refused(self):
        out = self.problems({"ga": KIT})
        self.assertEqual(len(out), 2, out)
        self.assertTrue(any("'ga'" in o for o in out))

    def test_a_map_that_states_nothing_is_refused(self):
        out = self.problems({"sheet": "  "})
        self.assertEqual(len(out), 1)
        self.assertIn("states nothing", out[0])

    def test_a_value_that_is_not_text_at_all_is_refused(self):
        out = self.problems(174.0)
        self.assertEqual(len(out), 1)
        self.assertIn("must be text", out[0])

    def test_the_lock_calls_it(self):
        self.assertIn("weight", " ".join(
            mf.cell_problems(part(weight={"ga": KIT}), "part 13")))


if __name__ == "__main__":
    unittest.main()
