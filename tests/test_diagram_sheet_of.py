# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""One drawing number over several diagram sheets, SHEET i OF n
(issue #79).

Run with:  python3 -m unittest discover -s tests -v

A set of diagram sheets that belong together — a system interconnection
diagram on two sheets, a switching concept and its arrangement — is ONE
document: one drawing number, SHEET 1 OF 4 to SHEET 4 OF 4. Part and
assembly sheets could run one number over several sheets since issue
#24; a diagram sheet could not, because the lock refused two diagram
sheets sharing a number, so such a drawing could only be drawn as
separate one-sheet drawings, each SHEET 1 OF 1.

What is pinned here:

  * the lock accepts a shared number when every sheet of it states
    "sheet_of" with one n and each i from 1 to n once — and names what
    is wrong otherwise, a sheet standing alone as SHEET 1 OF 2 included;
  * a diagram sheet still cannot share a number with a part's or an
    assembly's sheet;
  * the title block prints SHEET i OF n, and the value check reads it;
  * /draw writes a file per sheet and records which sheet each is;
  * /export merges a drawing's sheets in SHEET order;
  * the whole of it — lock, draw, export — on samples/sample_multisheet.py.
"""

import json
import shutil
import subprocess
import sys
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "samples"))
sys.path.insert(0, str(ROOT / "tests"))

import common                      # noqa: E402
import diagram                     # noqa: E402
import draw                        # noqa: E402
import verify                      # noqa: E402
import musa_writer as mw           # noqa: E402

import test_export_sheets          # noqa: E402


def sheet(drg="RES-TEST-SYS", of=None, **over):
    s = {"kind": "diagram", "drg_no": drg, "description": "TEST SYSTEM",
         "blocks": [{"id": "a", "label": ["UNIT A"]},
                    {"id": "b", "label": ["UNIT B"]}],
         "connectors": [{"from": "a", "to": "b"}]}
    if of is not None:
        s["sheet_of"] = of
    s.update(over)
    return s


def problems(*sheets, **m):
    return diagram.problems(dict(m, diagram_sheets=list(sheets)))


# ------------------------------------------------------------- the lock

class WhatTheLockAcceptsTest(unittest.TestCase):
    def test_four_sheets_of_one_drawing(self):
        self.assertEqual(problems(*[sheet(of=[i, 4]) for i in (1, 2, 3, 4)]),
                         [])

    def test_in_any_order(self):
        self.assertEqual(problems(*[sheet(of=[i, 3]) for i in (3, 1, 2)]),
                         [])

    def test_a_sheet_standing_alone_as_sheet_1_of_1(self):
        self.assertEqual(problems(sheet(of=[1, 1])), [])

    def test_and_one_that_says_nothing_as_it_always_did(self):
        self.assertEqual(problems(sheet(), sheet("RES-TEST-OTHER")), [])


class WhatTheLockRefusesTest(unittest.TestCase):
    def said(self, *sheets, **m):
        out = problems(*sheets, **m)
        self.assertTrue(out, "the lock accepted it")
        return " ".join(out)

    def test_two_drawings_sharing_a_number(self):
        said = self.said(sheet(), sheet())
        self.assertIn("cannot share a number", said)
        self.assertIn("sheet_of", said)

    def test_a_sheet_of_the_drawing_that_does_not_say_which(self):
        said = self.said(sheet(of=[1, 2]), sheet())
        self.assertIn("diagram sheet 2", said)
        self.assertIn('no valid "sheet_of"', said)

    def test_sheets_that_disagree_how_many_there_are(self):
        said = self.said(sheet(of=[1, 2]), sheet(of=[2, 3]))
        self.assertIn("disagree", said)
        self.assertIn("2, 3", said)

    def test_one_sheet_stated_twice(self):
        said = self.said(sheet(of=[1, 2]), sheet(of=[1, 2]))
        self.assertIn("SHEET 1 is stated twice", said)
        self.assertIn("SHEET 2 is drawn nowhere", said)

    def test_a_sheet_drawn_nowhere(self):
        said = self.said(sheet(of=[1, 3]), sheet(of=[3, 3]))
        self.assertIn("SHEET 2 is drawn nowhere", said)

    def test_a_lone_sheet_claiming_others(self):
        said = self.said(sheet(of=[1, 2]))
        self.assertIn("SHEET 1 OF 2", said)
        self.assertIn("only sheet", said)

    def test_a_sheet_switched_off_is_not_one_of_them(self):
        said = self.said(sheet(of=[1, 2]),
                         sheet(of=[2, 2], enabled=False))
        self.assertIn("only sheet", said)

    def test_a_sheet_of_that_is_not_i_of_n(self):
        for bad in ([3, 2], [0, 2], [1], "1 OF 2", [1.5, 2], [True, 2]):
            said = self.said(sheet(of=bad))
            self.assertIn('"sheet_of"', said, bad)
            self.assertIn("1 <= i <= n", said, bad)

    def test_a_diagram_on_a_model_sheet_s_number(self):
        said = self.said(sheet("RES-01"),
                         parts=[{"drg_no": "RES-01", "file": "a.FCStd"}])
        self.assertIn("model sheet", said)

    def test_but_not_on_a_bought_out_part_s_standard(self):
        self.assertEqual(problems(
            sheet("IS 1364-3"),
            parts=[{"drg_no": "IS 1364-3", "sheet": False}]), [])


# ------------------------------------------------- the sheet it prints

class TheTitleBlockTest(unittest.TestCase):
    M = {"parts": [], "diagram_sheets": []}

    def build(self, spec):
        return draw.build_diagram_sheet(self.M, diagram.resolve(self.M, spec))

    def test_it_prints_sheet_i_of_n(self):
        ctx, replaced, _lay, _meta = self.build(sheet(of=[3, 4]))
        printed = verify.printed_texts(ctx.render())
        self.assertIn("SHEET 3 OF 4", printed)
        self.assertNotIn("SHEET 1 OF 1", printed)

    def test_a_sheet_that_says_nothing_is_sheet_1_of_1(self):
        ctx, *_rest = self.build(sheet())
        self.assertIn("SHEET 1 OF 1", verify.printed_texts(ctx.render()))

    def test_the_value_check_claims_it(self):
        claims = verify.stated_diagram_values(sheet(of=[2, 4]))
        self.assertIn("SHEET 2 OF 4", [c["text"] for c in claims])

    def test_and_finds_a_sheet_printing_the_wrong_number(self):
        ctx, *_rest = self.build(sheet(of=[1, 4]))
        tpl = [r.content.replace("\\n", "\n")
               for r in mw.parse_template() if r.kind == "MTEXT"]
        found = verify.check_diagram(sheet(of=[2, 4]), ctx.render(), tpl)
        self.assertTrue(any("SHEET 2 OF 4" in f["what"] for f in found),
                        verify.report(found))
        self.assertEqual(verify.check_diagram(sheet(of=[1, 4]),
                                              ctx.render(), tpl), [])


# ------------------------------------------------------- /draw end to end

class DrawWritesASheetEachTest(unittest.TestCase):
    def run_draw(self, m):
        with TemporaryDirectory() as td:
            d = Path(td)
            man = d / "manifest.json"
            man.write_text(json.dumps(dict(m, locked=True)))
            out = StringIO()
            with mock.patch.object(draw, "OUTPUT_MUSA_DIR", d / "musa"), \
                    mock.patch.object(sys, "argv", ["draw.py", "--manifest",
                                                    str(man)]), \
                    mock.patch.object(sys, "stdout", out):
                draw.main()
            files = sorted(p.name for p in (d / "musa").glob("*.musa"))
            meta = json.loads((d / "musa" / "sheets.json").read_text())
            return files, meta["sheets"], out.getvalue()

    def test_each_sheet_is_a_file_of_its_own(self):
        files, entries, said = self.run_draw(
            {"diagram_sheets": [sheet(of=[i, 3]) for i in (1, 2, 3)]})
        self.assertEqual(files, ["RES-TEST-SYS.musa", "RES-TEST-SYS_2.musa",
                                 "RES-TEST-SYS_3.musa"])
        self.assertEqual([e["sheet_of"] for e in entries],
                         [[1, 3], [2, 3], [3, 3]])
        self.assertEqual({e["drg_no"] for e in entries}, {"RES-TEST-SYS"})
        self.assertIn("SHEET 2 OF 3", said)

    def test_a_one_sheet_drawing_is_what_it_always_was(self):
        files, entries, _said = self.run_draw(
            {"diagram_sheets": [sheet(), sheet("RES-TEST-OTHER")]})
        self.assertEqual(files, ["RES-TEST-OTHER.musa", "RES-TEST-SYS.musa"])
        self.assertTrue(all("sheet_of" not in e for e in entries))

    def test_an_assembly_sheet_switched_off_asks_for_no_model(self):
        """A manifest of diagrams that carries a disabled assembly sheet
        is still a manifest of diagrams: it used to go looking for an
        analysis it has no use for."""
        files, _entries, _said = self.run_draw(
            {"parts": [], "assembly_sheet": {"enabled": False},
             "analysis": "/nonexistent/analysis.json",
             "diagram_sheets": [sheet()]})
        self.assertEqual(files, ["RES-TEST-SYS.musa"])


# ----------------------------------------------------------- /export

class ExportInSheetOrderTest(unittest.TestCase):
    """The drawing's own PDF holds its sheets in SHEET order, whatever
    order the manifest listed them in. The whole of /export, with the
    plot and pdfunite stood in for as issue #24's own tests do."""
    run_export = test_export_sheets.ExportTwoSheetsTest.run_export
    sheet = staticmethod(test_export_sheets.ExportTwoSheetsTest.sheet)

    def test_sheet_2_stated_first_is_still_page_2(self):
        self.run_export([
            self.sheet("SYS", "SYS_2", sheet_of=[2, 3], kind="diagram"),
            self.sheet("SYS", "SYS", sheet_of=[1, 3], kind="diagram"),
            self.sheet("SYS", "SYS_3", sheet_of=[3, 3], kind="diagram")])
        whole = next(m for m in self.merges if m[-1] == "SYS.pdf")
        self.assertEqual(whole, ["SYS_SH1.pdf", "SYS_SH2.pdf",
                                 "SYS_SH3.pdf", "SYS.pdf"])

    def test_the_print_set_keeps_the_order_they_were_drawn(self):
        self.run_export([
            self.sheet("SYS", "SYS_2", sheet_of=[2, 2], kind="diagram"),
            self.sheet("SYS", "SYS", sheet_of=[1, 2], kind="diagram")])
        pages = next(m for m in self.merges if m[-1] == "print_set.pdf")
        self.assertEqual(pages, ["SYS_SH2.pdf", "SYS_SH1.pdf",
                                 "print_set.pdf"])


# ------------------------------------------------- the whole of it

@unittest.skipUnless(shutil.which("pdfunite") and shutil.which("pdfinfo")
                     and common.MUSA_PLOT.exists(),
                     "needs musa_plot, pdfunite and pdfinfo")
class FourSheetsEndToEndTest(unittest.TestCase):
    """Issue #79's own "done when": four diagram sheets under one DRG NO.
    lock, draw, print SHEET 1 OF 4 to SHEET 4 OF 4, and export as four
    sheet PDFs plus the merged drawing."""

    @classmethod
    def setUpClass(cls):
        import sample_multisheet
        cls.sample = sample_multisheet
        cls.tmp = TemporaryDirectory()
        out = StringIO()
        with mock.patch.object(sys, "stdout", out):
            cls.got = sample_multisheet.run(Path(cls.tmp.name))
        cls.said = out.getvalue()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_it_locked(self):
        self.assertIn("LOCKED", self.said)
        self.assertIn("4 diagram sheets", self.said)

    def test_both_checks_are_clean(self):
        self.assertTrue(self.got["sheets"]["values_ok"], self.said)
        self.assertTrue(self.got["sheets"]["layout_ok"], self.said)

    def test_each_sheet_prints_its_own_number(self):
        for k, s in enumerate(self.got["sheets"]["sheets"], start=1):
            printed = verify.printed_texts(Path(s["file"]).read_text())
            self.assertIn(f"SHEET {k} OF 4", printed)

    def test_four_sheet_pdfs_and_the_drawing(self):
        names = sorted(p.name for p in self.got["pdf"].glob("*.pdf"))
        self.assertEqual(names, [
            "RES-SAMPLE-SYS.pdf", "RES-SAMPLE-SYS_SH1.pdf",
            "RES-SAMPLE-SYS_SH2.pdf", "RES-SAMPLE-SYS_SH3.pdf",
            "RES-SAMPLE-SYS_SH4.pdf", "print_set.pdf"])

    def test_the_drawing_is_four_pages(self):
        info = subprocess.run(
            ["pdfinfo", str(self.got["pdf"] / "RES-SAMPLE-SYS.pdf")],
            capture_output=True, text=True).stdout
        self.assertIn("Pages:           4", info)

    def test_nothing_was_delivered_anywhere(self):
        self.assertFalse(self.got["sheets"].get("deliver_to"))


if __name__ == "__main__":
    unittest.main()
