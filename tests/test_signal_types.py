# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Signal types on a diagram sheet, and the legend that explains them
(issue #71).

Run with:  python3 -m unittest discover -s tests -v

On a system or an interconnection diagram the reader has to tell a
high-voltage measurement line from a low-level one, a control line from
a data link, at a glance — which is a LINE TYPE and a line WEIGHT
(IEC 61082-1). Every connector was drawn in one style and one weight,
and there was no legend.

What is tested here:
  * a signal type is normalised once and the rest of the engine reads it
    there — an unstated style is a continuous line at the sheet's own
    weight, which is what every connector already was;
  * a style is MusaCAD's own Linetype where it has one and a LOADED
    LTYPEDEF where it has not, authored in PRINTED millimetres so it
    reads the same at every sheet scale (the machinery a zone's phantom
    outline uses);
  * a connector or a wire that names no signal is drawn with the props
    tail it always had, to the byte, so a sheet that states none is the
    sheet it always was;
  * the legend takes a band like any other panel, shows a SAMPLE of each
    line in its own style and weight, and fails the sheet rather than
    printing over what is there;
  * a sheet that draws two or more signal types and states no legend is
    refused at the lock — a line style nobody can decode says nothing —
    unless it says `"legend": false` outright;
  * the value check claims the heading and every signal name: the
    manifest IS the drawing, so a dropped legend row could be found
    nowhere else.

The sheet used end to end is samples/sample_signals.py's: seven boxes,
eight connectors, five signal types and a legend on A3 landscape, which
is issue #71's own "done when".
"""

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

import diagram                     # noqa: E402
import draw                        # noqa: E402
import layout_check                # noqa: E402
import musa_writer as mw           # noqa: E402
import verify                      # noqa: E402

UNIT = lambda v: v          # noqa: E731  — one sheet unit is one mm here

FIVE = [{"id": "hv", "name": "HV MEASUREMENT", "style": "continuous",
         "weight": 0.6},
        {"id": "ll", "name": "LOW-LEVEL MEASUREMENT"},
        {"id": "ctrl", "name": "CONTROL", "style": "dashed"},
        {"id": "data", "name": "DATA LINK", "style": "dash_dot"},
        {"id": "pe", "name": "PROTECTIVE EARTH", "style": "dotted",
         "weight": 0.5}]


def spec(**over):
    s = {"kind": "diagram", "drg_no": "RES-TEST-SIG",
         "description": "TEST SIGNALS",
         "signal_types": [dict(x) for x in FIVE],
         "legend": {"at": "right"},
         "blocks": [{"id": "a", "at": [0, 0], "label": ["ONE"]},
                    {"id": "b", "at": [0, 1], "label": ["TWO"]}],
         "connectors": [{"from": "a", "to": "b", "signal": "hv"}]}
    s.update(over)
    return s


# ------------------------------------------------- what a signal states

class WhatASignalTypeStatesTest(unittest.TestCase):
    def test_a_sheet_with_none_has_none(self):
        self.assertEqual(diagram.signal_types({"blocks": []}), [])

    def test_the_id_the_name_and_the_style_come_back(self):
        hv = diagram.signal_types(spec())[0]
        self.assertEqual((hv["id"], hv["name"], hv["style"], hv["weight"]),
                         ("hv", "HV MEASUREMENT", "continuous", 0.6))

    def test_an_unstated_style_is_the_line_it_always_was(self):
        """Continuous, at the sheet's own weight — which is what every
        connector was before any of this."""
        ll = diagram.signal_map(spec())["ll"]
        self.assertEqual(ll["style"], "continuous")
        self.assertEqual(ll["weight"], diagram.DEFAULT_WEIGHT_MM)

    def test_a_connector_names_its_type_by_id(self):
        s = spec()
        self.assertEqual(
            diagram.signal_of(s, {"signal": "ctrl"})["name"], "CONTROL")

    def test_one_that_names_none_has_none(self):
        self.assertIsNone(diagram.signal_of(spec(), {"from": "a"}))

    def test_an_unknown_id_resolves_to_none_rather_than_guessing(self):
        self.assertIsNone(diagram.signal_of(spec(), {"signal": "ghost"}))

    def test_the_types_drawn_are_the_ones_something_uses(self):
        s = spec(connectors=[{"from": "a", "to": "b", "signal": "ctrl"}],
                 wires=[{"from": "a", "to": "b", "signal": "pe"}])
        self.assertEqual(diagram.signals_drawn(s), ["ctrl", "pe"])

    def test_and_they_read_in_the_order_the_sheet_states_them(self):
        s = spec(connectors=[{"from": "a", "to": "b", "signal": "pe"},
                             {"from": "a", "to": "b", "signal": "hv"}])
        self.assertEqual(diagram.signals_drawn(s), ["hv", "pe"])


class ASetStatesThemOnceTest(unittest.TestCase):
    """A drawing set's signal types are the set's, not one sheet's. They
    are resolved ONCE, so the lock, the builder and the claims the value
    check reads cannot disagree about what a style means."""

    def test_a_sheet_inherits_the_manifests_own(self):
        m = {"signal_types": FIVE, "diagram_sheets": [
            {"drg_no": "A", "description": "A", "blocks": []}]}
        self.assertEqual(len(diagram.signal_types(diagram.sheets(m)[0])), 5)

    def test_a_sheet_that_states_its_own_keeps_them(self):
        mine = [{"id": "x", "name": "ONLY MINE"}]
        m = {"signal_types": FIVE, "diagram_sheets": [
            {"drg_no": "A", "description": "A", "blocks": [],
             "signal_types": mine}]}
        got = diagram.signal_types(diagram.sheets(m)[0])
        self.assertEqual([s["id"] for s in got], ["x"])

    def test_a_sheet_that_states_an_empty_list_draws_none(self):
        m = {"signal_types": FIVE, "diagram_sheets": [
            {"drg_no": "A", "description": "A", "blocks": [],
             "signal_types": []}]}
        self.assertEqual(diagram.signal_types(diagram.sheets(m)[0]), [])

    def test_a_manifest_that_states_none_leaves_the_sheet_alone(self):
        s = {"drg_no": "A", "description": "A", "blocks": []}
        self.assertIs(diagram.resolve({}, s), s)

    def test_the_lock_reads_the_sheet_as_it_is_drawn(self):
        m = {"signal_types": FIVE, "diagram_sheets": [
            {"drg_no": "A", "description": "A",
             "blocks": [{"id": "a", "label": ["X"]},
                        {"id": "b", "label": ["Y"]}],
             "legend": {"at": "right"},
             "connectors": [{"from": "a", "to": "b", "signal": "hv"}]}]}
        self.assertEqual(diagram.problems(m), [])

    def test_and_catches_an_unknown_id_against_the_inherited_list(self):
        m = {"signal_types": FIVE, "diagram_sheets": [
            {"drg_no": "A", "description": "A",
             "blocks": [{"id": "a", "label": ["X"]},
                        {"id": "b", "label": ["Y"]}],
             "connectors": [{"from": "a", "to": "b", "signal": "ghost"}]}]}
        self.assertIn("no signal type", " ".join(diagram.problems(m)))


# ------------------------------------------------------- how it is drawn

class HowTheLineIsDrawnTest(unittest.TestCase):
    class Ctx:
        """Just enough SheetContext for the props: the linetype table."""

        def __init__(self):
            self.linetypes = []

        use_linetype = mw.SheetContext.use_linetype

    def props(self, sid, sheet=None):
        return draw.diagram_signal_props(self.Ctx(), sheet or spec(),
                                         {"signal": sid})

    def tail(self, props):
        bits = props.split()
        return int(bits[1]), int(bits[5]), int(bits[6])   # flags, lt, lw

    def test_a_line_with_no_signal_is_the_line_it_always_was(self):
        """To the byte: a sheet that names no style must render exactly
        as it did before any of this."""
        self.assertEqual(
            draw.diagram_signal_props(self.Ctx(), spec(), {"from": "a"}),
            mw.P)

    def test_and_so_is_one_whose_type_states_nothing(self):
        self.assertEqual(self.props("ll"), mw.P)

    def test_a_builtin_style_uses_musacads_own_linetype(self):
        self.assertEqual(self.tail(self.props("ctrl"))[1],
                         diagram.BUILTIN_STYLES["dashed"])
        self.assertEqual(self.tail(self.props("data"))[1],
                         diagram.BUILTIN_STYLES["dash_dot"])

    def test_a_style_musacad_has_not_got_is_loaded_into_the_sheet(self):
        """Its enum holds Continuous, Dashed, Center and Hidden and
        nothing else, so a dotted line is an LTYPEDEF."""
        ctx = self.Ctx()
        props = draw.diagram_signal_props(ctx, spec(), {"signal": "pe"})
        self.assertEqual(len(ctx.linetypes), 1)
        self.assertEqual(ctx.linetypes[0][0], "DOTTED")
        self.assertGreaterEqual(self.tail(props)[1],
                                mw.FIRST_LOADED_LINETYPE)

    def test_the_loaded_pattern_is_in_printed_millimetres(self):
        """LTSCALE already carries den/num, so a pattern authored over
        its base prints the same at every sheet scale."""
        ctx = self.Ctx()
        draw.diagram_signal_props(ctx, spec(), {"signal": "pe"})
        want = [v / mw.LTSCALE_BASE
                for v in diagram.LOADED_STYLES["dotted"][2]]
        self.assertEqual(ctx.linetypes[0][2], want)

    def test_one_style_is_loaded_once_however_many_lines_use_it(self):
        ctx = self.Ctx()
        for _ in range(4):
            draw.diagram_signal_props(ctx, spec(), {"signal": "pe"})
        self.assertEqual(len(ctx.linetypes), 1)

    def test_the_weight_is_the_printed_width_in_hundredths(self):
        self.assertEqual(self.tail(self.props("hv"))[2], 60)

    def test_a_stated_weight_is_the_weight_that_prints(self):
        """musa_plot's --min-lw floor only catches a line with no weight
        of its own."""
        flags, _lt, _lw = self.tail(self.props("hv"))
        self.assertEqual(flags & 4, 0, "lineweight must not be ByLayer")

    def test_the_props_tail_states_only_what_it_has_to(self):
        self.assertEqual(mw.line_props(), mw.P)
        self.assertEqual(mw.line_props(linetype=4), mw.loaded_props(4))


# ------------------------------------------------------------ the legend

class TheLegendTest(unittest.TestCase):
    def test_a_sheet_with_no_signal_types_has_none(self):
        self.assertIsNone(diagram.legend_spec(
            {"blocks": [], "legend": {"at": "right"}}))

    def test_one_that_asks_for_none_has_none(self):
        self.assertIsNone(diagram.legend_spec(spec(legend=None)))

    def test_false_says_outright_that_it_is_explained_elsewhere(self):
        self.assertIsNone(diagram.legend_spec(spec(legend=False)))

    def test_it_is_a_panel_in_a_region_like_the_others(self):
        leg = diagram.legend_spec(spec())
        self.assertEqual(leg["at"], "right")
        self.assertEqual(leg["heading"], diagram.LEGEND_HEADING)
        self.assertTrue(leg["_legend"])

    def test_its_rows_are_the_signal_names(self):
        self.assertEqual(diagram.legend_spec(spec())["items"],
                         [s["name"] for s in diagram.signal_types(spec())])

    def test_it_may_state_its_own_region_and_heading(self):
        leg = diagram.legend_spec(
            spec(legend={"at": "bottom", "heading": "KEY"}))
        self.assertEqual((leg["at"], leg["heading"]), ("bottom", "KEY"))

    def test_true_is_the_default_legend(self):
        self.assertEqual(diagram.legend_spec(spec(legend=True))["at"],
                         "right")

    def test_a_row_keeps_room_for_the_sample_of_its_own_line(self):
        """The sample is the only thing on the sheet that shows the
        reader what a style looks like."""
        names = ["AAAAAAAAAA"]
        wide, _h, _t = diagram.legend_block(names, "KEY", 80.0, UNIT)
        self.assertIsNotNone(wide)
        room = mw.text_w(names[0], UNIT(diagram.PANEL_TEXT_MM))
        self.assertIsNone(diagram.legend_block(
            names, "KEY", room + diagram.LEGEND_GAP_MM, UNIT)[0])

    def test_the_text_steps_down_before_it_gives_up(self):
        names = ["A FAIRLY LONG SIGNAL NAME"]
        _r, _h, small = diagram.legend_block(names, "KEY", 48.0, UNIT)
        _r2, _h2, big = diagram.legend_block(names, "KEY", 120.0, UNIT)
        self.assertLess(small, big)

    def test_it_never_goes_below_the_legibility_floor(self):
        rows, _h, _t = diagram.legend_block(
            ["A VERY MUCH LONGER SIGNAL NAME THAN WILL EVER FIT"],
            "KEY", 20.0, UNIT)
        self.assertIsNone(rows)

    def test_the_height_counts_the_heading_with_the_rows(self):
        _r, with_head, h = diagram.legend_block(["A", "B"], "KEY", 80.0,
                                                UNIT)
        _r2, without, _h2 = diagram.legend_block(["A", "B"], "", 80.0, UNIT)
        self.assertAlmostEqual(with_head - without,
                               h * mw.MTEXT_LINE_SPACING, places=6)


# ------------------------------------------------- what the sheet prints

class WhatTheSheetMustPrintTest(unittest.TestCase):
    def test_the_heading_and_every_signal_name_are_claimed(self):
        said = diagram.claims(spec())
        self.assertIn(diagram.LEGEND_HEADING, said)
        for s in FIVE:
            self.assertIn(s["name"], said)

    def test_a_sheet_with_no_legend_claims_no_legend(self):
        said = diagram.claims(spec(legend=False))
        self.assertNotIn(diagram.LEGEND_HEADING, said)
        self.assertNotIn("CONTROL", said)

    def test_a_dropped_legend_row_is_reported_missing(self):
        s = spec()
        text = "\n".join(mw.mtext((0.0, 0.0), c, 2.5)
                         for c in diagram.claims(s) if c != "CONTROL")
        found = verify.check_diagram(s, text, [])
        self.assertTrue(any("CONTROL" in f["what"] for f in found),
                        verify.report(found))


# ------------------------------------------------- what the lock refuses

class WhatTheLockRefusesTest(unittest.TestCase):
    def probs(self, **over):
        return diagram.problems({"diagram_sheets": [spec(**over)]})

    def test_a_good_sheet_has_no_problems(self):
        self.assertEqual(self.probs(), [])

    def test_a_signal_type_with_no_id_is_refused(self):
        said = " ".join(self.probs(signal_types=[{"name": "X"}],
                                   connectors=[]))
        self.assertIn('states no "id"', said)

    def test_a_signal_type_with_no_name_is_refused(self):
        said = " ".join(self.probs(signal_types=[{"id": "x"}],
                                   connectors=[]))
        self.assertIn('states no "name"', said)
        self.assertIn("nobody can read", said)

    def test_two_of_one_id_are_refused(self):
        said = " ".join(self.probs(
            signal_types=[{"id": "x", "name": "A"}, {"id": "x", "name": "B"}],
            connectors=[]))
        self.assertIn("stated twice", said)

    def test_an_unknown_style_is_refused_with_the_ones_it_knows(self):
        said = " ".join(self.probs(
            signal_types=[{"id": "x", "name": "A", "style": "squiggly"}],
            connectors=[]))
        self.assertIn('"style": "squiggly"', said)
        self.assertIn("dash_dot", said)

    def test_a_weight_that_is_not_a_number_is_refused(self):
        said = " ".join(self.probs(
            signal_types=[{"id": "x", "name": "A", "weight": "thick"}],
            connectors=[]))
        self.assertIn("printed width", said)

    def test_a_weight_the_record_cannot_carry_is_refused(self):
        said = " ".join(self.probs(
            signal_types=[{"id": "x", "name": "A", "weight": 9.0}],
            connectors=[]))
        self.assertIn("2.55", said)

    def test_a_connector_naming_an_unknown_signal_is_refused(self):
        said = " ".join(self.probs(
            connectors=[{"from": "a", "to": "b", "signal": "ghost"}]))
        self.assertIn('"signal": "ghost"', said)

    def test_so_is_a_wire(self):
        said = " ".join(self.probs(
            wires=[{"from": "a", "to": "b", "signal": "ghost"}]))
        self.assertIn('a wire states "signal": "ghost"', said)

    def test_several_styles_and_no_legend_is_refused(self):
        """A line style nobody can decode says nothing."""
        said = " ".join(self.probs(legend=None, connectors=[
            {"from": "a", "to": "b", "signal": "hv"},
            {"from": "b", "to": "a", "signal": "ctrl"}]))
        self.assertIn("states no legend", said)
        self.assertIn('"legend": false', said)

    def test_but_one_style_needs_none(self):
        self.assertEqual(self.probs(legend=None), [])

    def test_and_false_says_so_outright(self):
        self.assertEqual(self.probs(legend=False, connectors=[
            {"from": "a", "to": "b", "signal": "hv"},
            {"from": "b", "to": "a", "signal": "ctrl"}]), [])

    def test_a_legend_region_it_does_not_know_is_refused(self):
        said = " ".join(self.probs(legend={"at": "middle"}))
        self.assertIn('"at": "middle"', said)

    def test_a_legend_of_nothing_is_refused(self):
        said = " ".join(self.probs(signal_types=[], connectors=[],
                                   legend={"at": "right"}))
        self.assertIn("nothing in it", said)

    def test_a_legend_that_is_neither_an_object_nor_false_is_refused(self):
        said = " ".join(self.probs(legend="yes please"))
        self.assertIn("an object", said)


class TheLegendOnTheSheetTest(unittest.TestCase):
    """Built through the real builder: the legend's SAMPLES are the only
    thing on the sheet that shows the reader what a style looks like."""

    def sheet(self, **over):
        spec_ = spec(connectors=[], **over)
        m = {"locked": True, "project": "TEST", "drg_no_prefix": "RES",
             "rev": "00", "model_dir": "/test", "assembly_file": "",
             "parts": [], "assembly_sheet": {"enabled": False},
             "diagram_sheets": [spec_]}
        ctx, _r, lay, meta = draw.build_diagram_sheet(m, spec_)
        return ctx.render(), lay, meta, spec_

    def samples(self, text):
        """The legend's own line samples: every LINE record with a
        length, by (linetype, lineweight)."""
        out = {}
        for ln in text.splitlines():
            bits = ln.split()
            if bits and bits[0] == "LINE":
                x0, y0, x1, y1 = (float(v) for v in bits[1:5])
                out.setdefault((int(bits[-2]), int(bits[-1])), 0.0)
                out[(int(bits[-2]), int(bits[-1]))] = max(
                    out[(int(bits[-2]), int(bits[-1]))],
                    abs(x1 - x0) + abs(y1 - y0))
        return out

    def test_it_draws_a_sample_of_every_style_it_lists(self):
        """Nothing else on this sheet is drawn in a signal's style: the
        connectors are gone, so each sample is the legend's own."""
        text, _lay, meta, _s = self.sheet()
        self.assertTrue(meta["legend"])
        got = self.samples(text)
        for sig in diagram.signal_types(spec()):
            lt = diagram.BUILTIN_STYLES.get(sig["style"])
            lw = round(sig["weight"] * 100)
            key = next((k for k in got
                        if k[1] == lw and (lt is None or k[0] == lt)), None)
            self.assertIsNotNone(key, sig["name"])
            self.assertGreater(got[key], 0.0, sig["name"])

    def test_a_sample_of_no_length_is_no_sample(self):
        text, _lay, _meta, _s = self.sheet()
        self.assertTrue(all(v > 0.0 for v in self.samples(text).values()))

    def too_tall(self):
        """What the sheet says when the legend will not fit its band."""
        many = [{"id": f"s{i}", "name": f"SIGNAL {i}"} for i in range(60)]
        err = StringIO()
        with mock.patch.object(sys, "stderr", err):
            try:
                self.sheet(signal_types=many, legend={"at": "right"})
            except SystemExit:
                return err.getvalue()
        return ""

    def test_a_legend_too_tall_for_its_band_fails_the_sheet(self):
        """Louder than printing over what is already there."""
        said = self.too_tall()
        self.assertIn("legend", said)
        self.assertIn("mm", said)

    def test_and_says_what_would_make_it_fit(self):
        said = self.too_tall()
        self.assertIn("fewer signal types", said)
        self.assertIn("bigger paper", said)


# --------------------------------------------- a connector across a box

class AConnectorAcrossABoxTest(unittest.TestCase):
    """The same rule a wire has (issue #70): a line drawn over a box
    reads as a connection to it, whatever it says."""

    SPEC = {"kind": "diagram", "drg_no": "RES-TEST-XBOX",
            "description": "TEST",
            "blocks": [{"id": "a", "at": [0, 0], "label": ["LEFT"]},
                       {"id": "mid", "at": [0, 1], "label": ["MIDDLE"]},
                       {"id": "c", "at": [0, 2], "label": ["RIGHT"]}],
            "connectors": [{"from": "a", "to": "c"}]}

    def build(self, spec_):
        m = {"locked": True, "project": "TEST", "drg_no_prefix": "RES",
             "rev": "00", "model_dir": "/test", "assembly_file": "",
             "parts": [], "assembly_sheet": {"enabled": False},
             "diagram_sheets": [spec_]}
        _c, _r, lay, _meta = draw.build_diagram_sheet(m, spec_)
        return lay

    def test_the_fault_names_the_connector_the_box_and_the_levers(self):
        said = " ".join(self.build(self.SPEC).get("faults") or [])
        self.assertIn("a -> c", said)
        self.assertIn("'mid'", said)
        self.assertIn('"route"', said)

    def test_a_connector_between_neighbours_is_no_fault(self):
        spec_ = dict(self.SPEC,
                     connectors=[{"from": "a", "to": "mid"}])
        self.assertEqual(self.build(spec_).get("faults") or [], [])

    def test_a_line_is_never_reported_against_its_own_ends(self):
        """A wire that names a whole BLOCK ends at that block's centre,
        so its last leg really does run inside it — which is the block
        it was drawn to, not one it crosses."""
        spec_ = dict(self.SPEC, connectors=[], blocks=[
            dict(self.SPEC["blocks"][0], ports=[
                {"ref": "-X1", "side": "right", "terminals": ["1"]}]),
            self.SPEC["blocks"][1]],
            wires=[{"from": "a.-X1.1", "to": "mid"}])
        self.assertEqual(self.build(spec_).get("faults") or [], [])


# ------------------------------------------------------ the finished sheet

class TheFinishedSheetTest(unittest.TestCase):
    """The sample, built through the real builder and read back: issue
    #71's own "done when" — five signal types and a legend."""

    @classmethod
    def setUpClass(cls):
        import sample_signals
        cls.sample = sample_signals
        cls.tmp = TemporaryDirectory()
        cls.info = sample_signals.build(Path(cls.tmp.name))
        cls.text = cls.info["musa"].read_text()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def tails(self):
        """(linetype, lineweight) of every line and polyline on it."""
        out = set()
        for ln in self.text.splitlines():
            bits = ln.split()
            if bits and bits[0] in ("LINE", "POLYLINE") and len(bits) > 7:
                out.add((int(bits[-2]), int(bits[-1])))
        return out

    def test_it_carries_what_the_manifest_stated(self):
        rep = self.info["report"]
        self.assertEqual(rep["blocks"], 7)
        self.assertEqual(rep["connectors"], 8)
        self.assertEqual(rep["signals"], 5)
        self.assertTrue(rep["legend"])

    def test_nothing_was_left_unplaced(self):
        self.assertEqual(self.info["layout"]["unresolved"], [])

    def test_no_line_runs_across_a_box(self):
        self.assertEqual(self.info["layout"].get("faults") or [], [])

    def test_every_signal_name_prints(self):
        values, _faults = self.sample.check(self.info)
        self.assertEqual(values, [], verify.report(values))

    def test_the_layout_check_finds_nothing(self):
        _values, faults = self.sample.check(self.info)
        self.assertEqual(faults, [], layout_check.report(faults))

    def test_the_sheet_says_it_loads_a_linetype(self):
        """An LTYPEDEF is a v40 record; a sheet that loads none is the
        v14 file it has always been."""
        self.assertTrue(self.text.startswith("MUSACAD 40"))
        self.assertIn("LTYPEDEF DOTTED", self.text)

    def test_each_style_is_really_on_the_paper(self):
        lts = {lt for lt, _lw in self.tails()}
        for style in ("continuous", "dashed", "dash_dot"):
            self.assertIn(diagram.BUILTIN_STYLES[style], lts, style)
        self.assertTrue(any(lt >= mw.FIRST_LOADED_LINETYPE for lt in lts))

    def test_and_so_is_each_weight(self):
        weights = {lw for _lt, lw in self.tails()}
        for mm in (0.6, 0.35, 0.5):
            self.assertIn(round(mm * 100), weights, mm)

    def test_the_legend_prints_its_heading_and_its_rows(self):
        printed = verify.printed_texts(self.text)
        self.assertIn("SIGNAL TYPES", printed)
        for sig in self.sample.SIGNALS:
            self.assertIn(sig["name"], printed)


if __name__ == "__main__":
    unittest.main()
