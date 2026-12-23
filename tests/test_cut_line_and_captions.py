# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""The cutting plane's line, a label read as the next line of a note, and
a caption in the way of a frame (issues #34 and #42).

Run with:  python3 -m unittest discover -s tests -v

Three real sheets, rebuilt here from their own sizes:

* a long sleeve with a lip, at 1:2 on A3 landscape. The lip's diameter
  ran across the end of the cutting plane's line, which nothing on the
  sheet counted as ink; and the outside diameter stood flush under a
  two-line hole note, nearer to it than the note's own lines stand to
  each other, so it read as the note's third line. Both passed /export.
* a hinge plate at 2:1 whose thickness is dimensioned at the foot of a
  5:1 detail, with a symmetry frame to hang under that dimension — where
  the detail's caption already stood.
* a hull with a vent screw on its axis: the screw's balloon took the top
  edge of the screw from a knee under the axis, across the same line.
"""

import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
import draw  # noqa: E402
import layout_check as lc  # noqa: E402
import musa_writer as mw  # noqa: E402
import widen_template  # noqa: E402

TMP = None
A3 = None


def setUpModule():
    global TMP, A3
    TMP = tempfile.TemporaryDirectory(prefix="fabpipe-cutline-")
    A3 = Path(TMP.name) / "a3l.musa"
    widen_template.widen(common.TEMPLATE, A3, "A3", "landscape")


def tearDownModule():
    TMP.cleanup()


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def loop(pts):
    return [seg(a, b) for a, b in zip(pts, pts[1:] + pts[:1])]


def mirrored(pts):
    """A turned profile's upper half and the same below the axis."""
    up = [seg(a, b) for a, b in zip(pts, pts[1:])]
    return up + [seg((a[0], -a[1]), (b[0], -b[1]))
                 for a, b in zip(pts, pts[1:])]


def of_kind(found, *kinds):
    return [f["what"] for f in found if f["kind"] in kinds]


def check(ctx):
    """The finished sheet, read as /draw reads it."""
    return draw.layout_check_found(ctx, ctx.render())


def faults(ctx):
    """What /export would refuse it for."""
    return [f["what"] for f in lc.faults(check(ctx))]


def part_sheet(part, proj, bbox, build=None):
    """One part through the real composer, on A3 landscape."""
    with tempfile.TemporaryDirectory() as tmp:
        f = str(Path(tmp) / "part.FCStd")
        (x0, y0, z0), (x1, y1, z1) = bbox
        apath = Path(tmp) / "analysis.json"
        common.write_json(apath, {
            "model_dir": tmp, "freecad_version": "1.1.1",
            "assembly": {"file": "", "document": "", "workbench": "none",
                         "instances": [], "joints": [], "issues": [],
                         "part_usage": {}, "bbox_min": None,
                         "bbox_max": None},
            "parts": [{"file": f, "document": "part", "sketches": [],
                       "issues": [], "bodies": [
                           {"label": "Body", "object": "Body",
                            "type": "PartDesign::Body", "solids": 1,
                            "faces": 8, "volume_mm3": 9000.0,
                            "area_mm2": 0.0, "bbox_min": [x0, y0, z0],
                            "bbox_max": [x1, y1, z1],
                            "bbox_size": [x1 - x0, y1 - y0, z1 - z0],
                            "material": "AL 6061"}]}]})
        p = {"part_id": "05", "file": f, "description": "FIXTURE PART",
             "drg_no": "FX-05", "material": "AL 6061", "qty": 1,
             "paper": "A3L"}
        p.update(part)
        m = {"locked": True, "project": "FIXTURE", "drg_no_prefix": "FX",
             "drawn_by": "Er. P. PRANAY", "rev": "00", "model_dir": tmp,
             "assembly_file": "", "parts": [p], "templates": {"A3L": str(A3)},
             "assembly_sheet": {"enabled": False},
             "_analysis_path": str(apath)}
        ctx, _replaced, lay = (build or draw.build_part_sheet)(
            m, p, {f"05:{k}": v for k, v in proj.items()})
        return ctx, lay


# ------------------------------------------------------------ the sleeve

SX0, SX1 = 520.0, 888.6         # its ends
BODY, LIP, BORE = 37.75, 29.0, 26.0


def sleeve_front():
    vis = mirrored([(SX0, 0.0), (SX0, BODY), (825.6, BODY), (857.3, 31.0),
                    (857.3, LIP), (885.6, LIP), (SX1, BORE), (SX1, 0.0)])
    vis += [{"t": "circle", "c": [527.5, 0.0], "r": 2.25},
            {"t": "circle", "c": [527.5, 0.0], "r": 4.48}]
    vis += [seg((x, -BODY), (x, BODY)) for x in range(535, 830, 24)]
    return {"visible": vis,
            "hidden": [seg((SX0, s * BORE), (SX1, s * BORE))
                       for s in (1, -1)],
            "bounds": [[SX0, -BODY], [SX1, BODY]]}


def sleeve_section():
    wall = [(SX0, BORE), (SX1, BORE), (885.6, LIP), (857.3, LIP),
            (857.3, 31.0), (825.6, BODY), (SX0, BODY)]
    both = [wall, [(x, -y) for x, y in wall]]
    return {"visible": [s for w in both for s in loop(w)]
            + [{"t": "circle", "c": [527.5, 0.0], "r": 2.5}],
            "hidden": [],
            "hatch_groups": [{"outer": [list(p) for p in w], "holes": []}
                             for w in both],
            "bounds": [[SX0, -BODY], [SX1, BODY]]}


SCREWS = {"view": "front", "circle_r": 2.25, "suppress_dia_dim": True,
          "lines": [{"text": "4 x %%c4.5 THRU, 180%%d APART"},
                    {"text": "CSK 90%%d x %%c8.96, M4, FLUSH"}]}


def sleeve(body_at, build=None, lip=LIP, **kw):
    """The sleeve with its outside diameter called out at `body_at`, and
    the lip's at height `lip`."""
    part = {"front_view": "+Y", "scale": "1:2",
            "suppress_radii": {"front": [4.48]},
            "section": {"enabled": True, "projection": "below",
                        "offset_frac": 0.5, "label": "A"},
            "callouts": [
                {"view": "front", "text": "%%c75.5", "circle_r": BODY,
                 "at": list(body_at)},
                {"view": "front", "text": "%%c58 (LIP)", "circle_r": LIP,
                 "at": [885.0, lip]},
                SCREWS,
                {"view": "section", "text": "2 x %%c5 FLOOD",
                 "circle_r": 2.5, "suppress_dia_dim": True},
                {"view": "section", "text": "%%c52 (BORE)",
                 "circle_r": BORE, "at": [888.0, BORE]}],
            "location_dims": [
                {"view": "front", "orient": "h", "side": "top",
                 "a": [SX0, BODY], "b": [527.5, BODY]},
                {"view": "front", "orient": "h", "side": "top",
                 "a": [SX0, BODY], "b": [872.0, 30.98]},
                {"view": "front", "orient": "h", "side": "bottom",
                 "a": [SX0, -BODY], "b": [825.6, -BODY]}]}
    part.update(kw)
    return part_sheet(part, {"front": sleeve_front(),
                             "section": sleeve_section()},
                      ((SX0, -BODY, -BODY), (SX1, BODY, BODY)), build)


def leaders(ctx):
    """Every leader on the finished sheet: (arrow, knee, its words)."""
    return [(tuple(r.nums[:2]), tuple(r.nums[2:4]), r.content)
            for r in lc.parse(ctx.render()) if r.kind == "LEADER"]


def crosses_cut_line(ctx):
    ends = lc.cut_line_ends(lc.parse(ctx.render()),
                            ctx.mm(lc.CUT_OVERSHOOT_MM))
    return [w for t, k, w in leaders(ctx) for a, b in ends
            if draw._segs_cross(t, k, a, b, 0.0)]


class SleeveSheetTest(unittest.TestCase):
    """The two faults issue #34 was filed for, on the sheet they were
    found on."""

    def test_no_leader_crosses_the_cutting_plane_s_line(self):
        """The outside diameter on the top edge takes the one clean knee
        over the lip, and the lip's leader went down across the line.
        Stated a hair off the lip's own edge, as that sheet had it, the
        lip has no other edge to leave by: only the fan order, with every
        leader kept off its own view, is clean."""
        for x, lip in ((700.0, LIP), (820.0, LIP), (700.0, LIP + 0.09)):
            with self.subTest(at=x, lip=lip):
                ctx, lay = sleeve((x, BODY), lip=lip)
                self.assertEqual(lay["unresolved"], [])
                self.assertEqual(crosses_cut_line(ctx), [])
                self.assertEqual(faults(ctx), [])

    def test_no_diameter_reads_as_the_note_s_next_line(self):
        ctx, lay = sleeve((700.0, -BODY))
        self.assertEqual(lay["unresolved"], [])
        recs = lc.parse(ctx.render())
        texts = [(r, lc.text_ink(r)) for r in recs
                 if r.kind in ("TEXT", "MTEXT") and r.anno]
        stacks = {n: (h, ls) for n, h, ls
                  in lc.callout_stacks(recs, texts, ctx.mm(1.0))}
        note = next(v for k, v in stacks.items() if k.startswith("4 x"))
        dia = next(v for k, v in stacks.items() if "75.5" in k)
        h, lines = note
        self.assertEqual(len(lines), 2)
        gap = lines[-1][0] - dia[1][0][1][3]
        flush = abs(lines[-1][1][0] - dia[1][0][1][0]) < h
        self.assertFalse(flush and 0.0 < gap < lc.STACK_LEADING * h - 1e-6,
                         (flush, gap / h))
        self.assertEqual(faults(ctx), [])

    def test_a_sheet_with_neither_is_composed_as_it_always_was(self):
        """No label that close, nothing wrong on the finished sheet: the
        extra rounds are not even drawn."""
        asked = []
        real = draw._compose_part_sheet

        def spy(*a, **kw):
            asked.append(kw)
            return real(*a, **kw)

        with mock.patch.object(draw, "_compose_part_sheet", spy):
            ctx, _lay = sleeve((700.0, BODY), callouts=[
                SCREWS, {"view": "section", "text": "%%c52 (BORE)",
                         "circle_r": BORE, "at": [888.0, BORE]}])
        self.assertEqual(check(ctx), [])
        self.assertTrue(asked)
        self.assertFalse([k for k in asked if k.get("keep_pitch")
                          or k.get("late_caption")], asked)


class OneColumnKeepsItsPitchTest(unittest.TestCase):
    """Two one-line callouts of a disc, flush and nearer than a note's
    own lines: no note there has a leading for the check to measure by,
    but the engine keeps the column's pitch all the same."""

    @classmethod
    def setUpClass(cls):
        def circle(radius):
            return {"t": "circle", "c": [0.0, 0.0], "r": radius}
        front = {"visible": [circle(35.0), circle(3.2)]
                 + box(-13.45, 8.0, 13.45, 18.4)
                 + box(-15.5, 5.9, 15.5, 20.5), "hidden": [],
                 "bounds": [[-35.0, -35.0], [35.0, 35.0]]}
        section = {"visible": box(-35.0, 0.0, 35.0, 6.0), "hidden": [],
                   "hatch_groups": [{"outer": [[-35, 0], [35, 0], [35, 6],
                                               [-35, 6]], "holes": []}],
                   "bounds": [[-35.0, 0.0], [35.0, 6.0]]}
        cls.drawn = []
        real = draw._compose_part_sheet

        def spy(*a, **kw):
            got = real(*a, **kw)
            cls.drawn.append((kw, got[2]))
            return got

        with mock.patch.object(draw, "_compose_part_sheet", spy):
            cls.ctx, cls.lay = part_sheet(
                {"front_view": "+Z", "scale": "1:1",
                 "section": {"enabled": True, "projection": "below",
                             "offset_frac": 0.5, "label": "A"},
                 "callouts": [
                     {"view": "front", "text": "2 SLOTS 1.2 x 3.0 THRU",
                      "at": [15.5, 5.0]},
                     {"view": "front", "text": "%%c6.4 THRU",
                      "circle_r": 3.2, "suppress_dia_dim": True}]},
                {"front": front, "section": section},
                ((-35.0, -35.0, 0.0), (35.0, 35.0, 6.0)))

    def test_the_first_drawing_had_them_close(self):
        self.assertEqual(draw.close_labels(self.drawn[0][1]), 1)

    def test_they_end_up_a_pitch_apart_or_out_of_line(self):
        self.assertEqual(self.lay["unresolved"], [])
        self.assertEqual(faults(self.ctx), [])
        (_t, _k, top), (_t2, _k2, under) = sorted(
            (ld for ld in leaders(self.ctx) if "THRU" in ld[2]),
            key=lambda ld: -ld[1][1])
        a, b = (word(self.ctx, lc.unescape(w)) for w in (top, under))
        h = self.ctx.mm(draw.CALLOUT_TEXT_MM)
        self.assertFalse(lc.reads_as_next_line(a, b, h,
                                               lc.STACK_LEADING * h))

    def test_centring_the_sheet_keeps_it(self):
        """Every drawing after the one that was kept asks it too."""
        moved = [kw for kw, _l in self.drawn if kw.get("dx")]
        self.assertTrue(moved, "the fixture is no longer re-centred")
        self.assertTrue(all(kw.get("keep_pitch") for kw in moved), moved)

    def test_a_better_balance_is_not_worth_it(self):
        close, clear = self.drawn[0][1], self.drawn[-1][1]
        self.assertEqual(draw.close_labels(clear), 0)
        with mock.patch.object(draw, "leader_quality", lambda _l: 0):
            self.assertTrue(draw.balance_regresses(close, clear, 0.0, 9.0))
            self.assertFalse(draw.balance_regresses(clear, close, 0.0, 9.0))

    def test_a_diameter_leader_is_asked_it_too(self):
        """A disc's own diameter, dropped into the column under a callout
        that stands where a third line of it would."""
        def rung(keep, name="callout-2 SLOTS"):
            ctx = mw.SheetContext(1, 1)
            lay = draw.Layout(ctx)
            lay.keep_pitch = keep
            da = ctx.draw_area
            off = ((da[0] + da[2]) / 2 - 40.0, (da[1] + da[3]) / 2)
            h = ctx.mm(3.0)
            first = mw.leader_text_ink(
                (off[0] + 25.0 + ctx.mm(8.0), off[1] + ctx.mm(8.0)),
                "%%c50", h, ctx.mm(2.5))
            low = first[3] + ctx.mm(1.4)
            lay.claim((first[0], low, first[2] + 20.0, low + h), name)
            lay.leaders.append(((off[0], low), (first[0], low), name))
            draw.dim_circles(ctx, lay, {
                "visible": [{"t": "circle", "c": [0.0, 0.0], "r": 25.0}],
                "hidden": [], "bounds": [[-25.0, -25.0], [25.0, 25.0]]},
                off, geom=[])
            got = next(c for c in lay.claims if c[5] == "anno"
                       and c[4].startswith("dim-%%c"))
            return [round(v, 6) for v in got[:4]], \
                [round(v, 6) for v in first]
        got, first = rung(False)
        self.assertEqual(got, first)
        got, first = rung(True)
        self.assertNotEqual(got, first)


# ----------------------------------------------- what the check reads back

A = mw.P_ANNO
AREA = (0.0, 0.0, 400.0, 400.0)


def text_sheet(*recs):
    return "MUSACAD 14\n" + "\n".join(recs) + "\nEND\n"


def plane(x0=50.0, x1=250.0, y=100.0):
    """A cutting plane as the engine draws it: the chain line with a thick
    shaft standing on each end."""
    return [mw.line((x0, y), (x1, y), lc.P_CUTLINE),
            mw.line((x0, y), (x0, y + 7.0), lc.P_THICK),
            mw.line((x1, y), (x1, y + 7.0), lc.P_THICK)]


class CutLineCheckTest(unittest.TestCase):
    def found(self, *recs):
        return of_kind(lc.check_sheet(text_sheet(*recs), AREA),
                       "leader-across-dimension")

    def test_a_leader_across_its_end_is_reported(self):
        got = self.found(*plane(), mw.leader((242.0, 130.0), (248.0, 60.0),
                                             "%%c58", 3.2, props=A))
        self.assertEqual(len(got), 1, got)
        self.assertIn("the cutting plane's line", got[0])

    def test_one_across_the_part_is_not(self):
        """Over the view the line is a chain line like any centre line."""
        self.assertEqual(
            self.found(*plane(), mw.leader((150.0, 130.0), (170.0, 60.0),
                                           "%%c58", 3.2, props=A)), [])

    def test_a_centre_line_has_no_such_ends(self):
        self.assertEqual(
            self.found(plane()[0], mw.leader((242.0, 130.0), (248.0, 60.0),
                                             "%%c58", 3.2, props=A)), [])

    def test_both_ends_and_both_ways_round(self):
        ends = lc.cut_line_ends(lc.parse(text_sheet(*plane())), 9.0)
        self.assertEqual(sorted(sorted((round(a[0]), round(b[0])))
                                for a, b in ends), [[50, 59], [241, 250]])
        up = [mw.line((100.0, 50.0), (100.0, 250.0), lc.P_CUTLINE),
              mw.line((100.0, 50.0), (93.0, 50.0), lc.P_THICK)]
        self.assertEqual(lc.cut_line_ends(lc.parse(text_sheet(*up)), 9.0),
                         [((100.0, 50.0), (100.0, 59.0))])

    def test_the_engine_s_own_line_is_the_one_read_back(self):
        """What the engine keeps off and what the check reads are one
        line: drawn, and read off the finished sheet."""
        for proj in ("below", "right"):
            with self.subTest(projection=proj):
                ctx = mw.SheetContext(1, 1)
                lay = draw.Layout(ctx)
                job = {"bounds": [[0.0, 0.0], [60.0, 40.0]]}
                recs = [r for part in draw.cutting_plane(
                    ctx, lay, job, (80.0, 150.0), "A", proj)
                    for r in part if isinstance(r, str)]
                kept = sorted(sorted([a, b]) for a, b, w in lay.keep_off
                              if w == draw.CUT_LINE_INK)
                read = sorted(sorted([a, b]) for a, b in lc.cut_line_ends(
                    lc.parse(text_sheet(*recs)),
                    ctx.mm(lc.CUT_OVERSHOOT_MM)))
                self.assertEqual(len(kept), 2)
                for k, r in zip(kept, read):
                    for p, q in zip(k, r):
                        self.assertAlmostEqual(math.dist(p, q), 0.0,
                                               places=5)


class NextLineCheckTest(unittest.TestCase):
    """A two-line note with another callout's label under it."""

    H = 3.2

    def note(self, under, dx=0.0, second=True):
        """`under` is the white between the note's last line and the
        stranger, in millimetres."""
        h = self.H
        recs = [mw.leader((60.0, 220.0), (100.0, 200.0), "4 x %%c4.5 THRU",
                          h, props=A)]
        base = 200.0
        if second:
            base -= lc.STACK_PITCH * h
            recs.append(mw.mtext((101.5, base + h / 2), "CSK 90%%d, FLUSH",
                                 h, attach=3, props=A))
        ky = base - under - h
        recs.append(mw.leader((60.0, 150.0), (100.0 + dx, ky), "%%c75.5", h,
                              props=A))
        return of_kind(lc.check_sheet(text_sheet(*recs), AREA),
                       "label-reads-as-next-line")

    def test_the_reported_sheet(self):
        got = self.note(1.38)
        self.assertEqual(len(got), 1, got)
        self.assertIn("1.38 mm", got[0])
        self.assertIn("2.56 mm", got[0])

    def test_at_the_note_s_own_leading_it_is_clear(self):
        self.assertEqual(self.note(lc.STACK_LEADING * self.H), [])
        self.assertEqual(len(self.note(lc.STACK_LEADING * self.H - 0.05)), 1)

    def test_a_label_stepped_out_is_in_a_column_of_its_own(self):
        self.assertEqual(self.note(1.38, dx=7.0), [])

    def test_a_one_line_note_has_no_leading_to_measure_by(self):
        self.assertEqual(self.note(1.38, second=False), [])

    def test_the_rule_is_the_engine_s_too(self):
        """Layout.reads_as_next asks the same question of a spot."""
        ctx = mw.SheetContext(1, 1)
        lay = draw.Layout(ctx)
        h = ctx.mm(draw.CALLOUT_TEXT_MM)
        note = (100.0, 200.0, 140.0, 200.0 + 2.8 * h)
        lay.claim(note, "callout-4 x", "anno")
        lay.leaders.append(((60.0, 220.0), (98.0, 205.0), "callout-4 x"))

        def under(gap, dx=0.0):
            return (100.0 + dx, 200.0 - gap - h, 115.0 + dx, 200.0 - gap)

        self.assertEqual(lay.reads_as_next(under(0.4 * h)), "callout-4 x")
        self.assertIsNone(lay.reads_as_next(under(lc.STACK_LEADING * h)))
        self.assertIsNone(lay.reads_as_next(under(0.4 * h, dx=2 * h)))
        # ... over it as well as under it
        self.assertEqual(lay.reads_as_next(
            (100.0, note[3] + 0.4 * h, 115.0, note[3] + 1.4 * h)),
            "callout-4 x")
        # a note in free space is nobody's callout: it has no leader
        lay.leaders.clear()
        self.assertIsNone(lay.reads_as_next(under(0.4 * h)))


# ------------------------------------------------------- the hinge plate

KY, PLATE, SPAN = 19.0, 1.2, -21.0


def arc(c, r, a0, a1, n=24):
    return [(c[0] + r * math.cos(a0 + (a1 - a0) * i / n),
             c[1] + r * math.sin(a0 + (a1 - a0) * i / n))
            for i in range(n + 1)]


def hinge_front():
    vis = loop([(0.0, SPAN), (25.0, SPAN), (25.0, 21.0), (0.0, 21.0)])
    vis += [seg((0.0, 17.09), (25.0, 17.09))]
    return {"visible": vis,
            "hidden": [seg((0.0, y), (25.0, y)) for y in (18.2, 19.0, 19.8)],
            "bounds": [[0.0, SPAN], [25.0, 21.0]]}


def hinge_section():
    """Seen end on: a knuckle with its bore, on a 1.2 mm plate."""
    half = PLATE / 2
    a = math.asin(half / 2.0)
    out = arc((0.0, KY), 2.0, -math.pi / 2 + a, 1.5 * math.pi - a)
    out += [(-half, SPAN), (half, SPAN)]
    bore = arc((0.0, KY), 0.8, 0.0, 2 * math.pi)[:-1]
    return {"visible": loop(out) + [{"t": "circle", "c": [0.0, KY],
                                     "r": 0.8}],
            "hidden": [],
            "hatch_groups": [{"outer": [list(p) for p in out],
                              "holes": [[list(p) for p in bore]]}],
            "bounds": [[-2.0, SPAN], [2.0, 21.0]]}


SYMMETRY = {"symbol": "symmetry", "tol": "0.1", "refs": ["A"]}


def hinge(on="detail", build=None, frame=True, **kw):
    """The plate, its thickness dimensioned at the foot of the detail (or
    of the section) with a symmetry frame to hang under it."""
    at = [[-PLATE / 2, 16.0], [PLATE / 2, 16.0]] if on == "detail" else \
        [[-PLATE / 2, SPAN], [PLATE / 2, SPAN]]
    part = {"front_view": "+Y", "scale": "2:1", "pictorial": False,
            "section": {"enabled": True, "projection": "right",
                        "offset_frac": 0.5, "label": "A"},
            "detail_view": {"label": "B", "scale": "5:1", "of": "section",
                            "center": [0.0, 18.5], "radius": 3.0},
            "callouts": [
                {"view": "detail", "text": "%%c4 KNUCKLE", "circle_r": 5.0,
                 "at": [4.33, -1.25], "suppress_dia_dim": True},
                {"view": "detail", "circle_r": 2.0, "at": [2.0, 1.25],
                 "suppress_dia_dim": True,
                 "lines": [{"text": "%%c1.6 +0.1/0 THRU"},
                           {"text": "DRILL FROM BOTH ENDS"}]}],
            "gdt": {"datums": [{"label": "A", "view": "detail",
                                "target": "knuckle_r2"}],
                    "frames": [dict(SYMMETRY, view=on,
                                    target=f"plate_w{PLATE:g}")]
                    if frame else []},
            "location_dims": [
                {"view": "section", "orient": "v", "side": "right",
                 "a": [0.0, KY], "b": [0.0, SPAN]},
                {"view": on, "orient": "h", "side": "bottom",
                 "a": at[0], "b": at[1]}],
            "front_extent_dims": True, "section_extent_dims": False}
    part.update(kw)
    return part_sheet(part, {"front": hinge_front(),
                             "section": hinge_section()},
                      ((0.0, -2.0, SPAN), (25.0, 2.0, 21.0)), build)


def word(ctx, text):
    """Where those words stand on the finished sheet."""
    return next(lc.text_ink(r) for r in lc.parse(ctx.render())
                if r.kind in ("TEXT", "MTEXT", "LEADER")
                and lc.unescape(r.content).strip().startswith(text))


def frame_boxes(ctx):
    """The frame's tolerance cell: the words "0.1" in annotation ink."""
    return [lc.text_ink(r) for r in lc.parse(ctx.render())
            if r.kind in ("TEXT", "MTEXT") and r.anno
            and lc.unescape(r.content).strip() == "0.1"]


class FrameUnderAWidthTest(unittest.TestCase):
    """The frame hangs under its own dimension and the caption gives way
    (issue #42)."""

    def drawn(self, on, caption):
        ctx, lay = hinge(on)
        self.assertEqual(lay["unresolved"], [])
        boxes = frame_boxes(ctx)
        self.assertEqual(len(boxes), 1)
        cap = word(ctx, caption)
        self.assertLess(cap[3], boxes[0][1],
                        "the caption stands under the frame")
        self.assertLess(boxes[0][1] - cap[3], ctx.mm(20.0),
                        "... and still by its own view")
        self.assertEqual(faults(ctx), [])
        return ctx

    def test_on_a_detail(self):
        self.drawn("detail", "DETAIL B (5:1)")

    def test_on_a_section(self):
        self.drawn("section", "SECTION A-A")

    def test_every_caption_is_drawn_once(self):
        for on in ("detail", "section"):
            ctx, _lay = hinge(on)
            body = [lc.unescape(r.content).strip()
                    for r in lc.parse(ctx.render())
                    if r.kind in ("TEXT", "MTEXT")]
            self.assertEqual(body.count("DETAIL B (5:1)"), 1)
            self.assertEqual(body.count("SECTION A-A"), 1)

    def test_every_drawing_after_the_one_that_was_kept_is_late_too(self):
        asked = []
        real = draw._compose_part_sheet

        def spy(*a, **kw):
            asked.append(bool(kw.get("late_caption")))
            return real(*a, **kw)

        with mock.patch.object(draw, "_compose_part_sheet", spy):
            hinge()
        first = asked.index(True)
        # every drawing after that one follows what was kept: all late, or
        # (since issue #103, where the late drawing hangs the frame no
        # better — 8 mm under its dimension, on the caption — and the
        # first one, with the frame in line with the dimension line, is
        # kept) none
        rest = asked[first + 1:]
        self.assertTrue(rest, asked)
        self.assertTrue(all(rest) or not any(rest), asked)

    def test_the_frame_s_room_is_kept_from_the_callouts(self):
        """The caption's own band is given up, and the room under the
        dimension is claimed, before any callout is placed."""
        seen = []
        real = draw.place_callouts

        def spy(ctx, layout, *a, **kw):
            seen.append([(c[4], c[5]) for c in layout.claims])
            return real(ctx, layout, *a, **kw)

        with mock.patch.object(draw, "place_callouts", spy):
            hinge(build=lambda m, p, proj: draw._compose_part_sheet(
                m, p, proj, late_caption=True))
            late = seen[-1]
            seen.clear()
            hinge(build=draw._compose_part_sheet)
        self.assertIn(("slot-width", "slot"), late)
        self.assertNotIn("label-DETAIL B (5:1)", [n for n, _k in late])
        self.assertNotIn(("slot-width", "slot"), seen[-1])
        self.assertIn("label-DETAIL B (5:1)", [n for n, _k in seen[-1]])

    def test_a_sheet_without_the_frame_is_never_asked(self):
        asked = []
        real = draw._compose_part_sheet

        def spy(*a, **kw):
            asked.append(bool(kw.get("late_caption")))
            return real(*a, **kw)

        with mock.patch.object(draw, "_compose_part_sheet", spy):
            hinge(frame=False)
        self.assertTrue(asked)
        self.assertFalse(any(asked))

    def test_the_first_drawing_is_the_fault_it_was(self):
        """The fixture still has the fault: composed once, with the
        caption placed where it always was, the frame finds no room under
        its dimension. Since issue #103 it is drawn beside it instead,
        in line with the dimension line, but it does not hang on it."""
        _ctx, lay = hinge(build=lambda m, p, proj: (
            lambda r: (r[0], r[1], r[2]))(
                draw._compose_part_sheet(m, p, proj)))
        self.assertTrue([u for u in lay.unresolved if u.startswith("fcf-")]
                        or getattr(lay, "unhung", ()), lay.unresolved)


class FrameOfACalloutADimensionRunsThroughTest(unittest.TestCase):
    """The same plate with a coaxiality frame on its bore and a note on
    its edge. The width of the plate beside the detail is dimensioned
    after the callouts, its extension line came down through the bore's
    own words, and the frame found no room under them. No leader crossed
    that line, so the pass that tells the callouts about it was never
    drawn."""

    def sheet(self, build=None):
        return hinge(build=build, gdt={
            "datums": [{"label": "A", "view": "detail",
                        "target": "knuckle_r2"}],
            "frames": [{"symbol": "coaxiality", "view": "detail",
                        "target": "bore_r0.8", "tol": "%%c0.1",
                        "refs": ["A"]}]},
            callouts=[
                {"view": "detail", "text": "%%c4 KNUCKLE", "circle_r": 5.0,
                 "at": [4.33, -1.25], "suppress_dia_dim": True},
                {"view": "detail", "circle_r": 2.0, "at": [2.0, 1.25],
                 "suppress_dia_dim": True,
                 "lines": [{"text": "%%c1.6 +0.1/0 THRU"},
                           {"text": "DRILL FROM BOTH ENDS"}]},
                {"view": "front", "at": [25.0, -5.0],
                 "lines": [{"text": "R0.6 FULL ROUND"},
                           {"text": "ALL PLATE EDGES"}]}])

    def test_it_draws(self):
        ctx, lay = self.sheet()
        self.assertEqual(lay["unresolved"], [])
        self.assertEqual(faults(ctx), [])

    def test_the_dimension_through_the_words_is_told_to_the_next_pass(self):
        """The fixture's first drawing has a dimension through a callout's
        words and no leader across one."""
        _ctx, layout = self.sheet(build=draw._compose_part_sheet)
        ink = list(layout.ext_lines) + list(layout.dim_lines)
        self.assertEqual([lab for t, k, lab in layout.leaders
                          for a, b, _w in ink
                          if draw._segs_cross(t, k, a, b, 0.0)], [])
        self.assertTrue(draw.crossed_dim_ink(layout))


# ------------------------------------------------------------ the hull


def box(x0, y0, x1, y1):
    return loop([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def instance(name, edges, bbox):
    return {"name": name, "label": name, "edges": edges, "bbox": list(bbox),
            "center": [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2]}


R = 37.75
# name -> its box in the front view, and in the section where it differs:
# the vent screw and its seal sit off the axis there
HULL = {"HEAD": ((70.0, -R, 96.4, R),),
        "HULL": ((96.4, -R, 514.0, R),),
        "PLUG": ((514.0, -25.0, 535.0, 25.0),),
        "RING": ((99.2, -37.2, 103.1, 37.2), (99.2, 33.0, 103.1, 37.2)),
        "VENT": ((535.0, -4.8, 539.5, 4.8), (535.0, 15.7, 539.5, 24.3)),
        "SEAL": ((534.5, -4.8, 536.0, 4.8), (534.5, 14.2, 535.0, 25.8))}


def hull_sheet(**asm_kw):
    """Front view with section A-A under it, the vent screw on the axis
    the plane runs along."""
    def view(at):
        insts = [instance(n, box(*b[at % len(b)]), b[at % len(b)])
                 for n, b in HULL.items()]
        return {"visible": [e for i in insts for e in i["edges"]],
                "hidden": [], "instances": insts, "hatch_groups": [],
                "bounds": [[70.0, -R], [539.5, R]]}
    with tempfile.TemporaryDirectory() as tmp:
        parts, insts, usage = [], [], {}
        for i, n in enumerate(HULL, 1):
            f = str(Path(tmp) / f"{n}.FCStd")
            parts.append({"part_id": f"{i:02d}", "file": f,
                          "description": n, "drg_no": f"FX-{i:02d}",
                          "material": "AL 6061", "qty": 1,
                          "front_view": "+Y", "scale": "1:2",
                          "section": {"enabled": False}})
            insts.append({"name": n, "label": n, "path": n, "kind": "part",
                          "target_file": f, "broken": False, "children": []})
            usage[f] = {"qty": 1, "used_in": [n]}
        apath = Path(tmp) / "analysis.json"
        common.write_json(apath, {
            "model_dir": tmp, "freecad_version": "1.1.1",
            "assembly": {"file": str(Path(tmp) / "asm.FCStd"),
                         "document": "asm", "workbench": "builtin-assembly",
                         "instances": insts, "joints": [], "issues": [],
                         "part_usage": usage, "sub_assembly_files": [],
                         "bbox_min": [70, -R, -R],
                         "bbox_max": [539.5, R, R]},
            "parts": [{"file": p["file"], "document": "p", "sketches": [],
                       "issues": [], "bodies": [
                           {"label": "Body", "object": "Body",
                            "type": "PartDesign::Body", "solids": 1,
                            "faces": 6, "volume_mm3": 1000.0,
                            "area_mm2": 0.0, "bbox_min": [0, 0, 0],
                            "bbox_max": [30, 30, 10],
                            "bbox_size": [30.0, 30.0, 10.0],
                            "material": "AL 6061"}]} for p in parts]})
        asm = {"enabled": True, "description": "FIXTURE", "drg_no": "FX-00",
               "front_view": "+Y", "scale": "1:2", "paper": "A3L",
               "balloons": True,
               "extent_dims": {"view": "front", "which": ["w"],
                               "width_side": "top"},
               "section": {"enabled": True, "projection": "below",
                           "offset_frac": 0.5, "label": "A"},
               "balloon_in": {"01": "section", "02": "section",
                              "03": "section", "04": "section",
                              "05": "front", "06": "section"},
               "balloon_sides": {"left": ["01", "04"]},
               "parts_table": {"group_by": "none"}}
        asm.update(asm_kw)
        m = {"locked": True, "project": "FIXTURE", "drg_no_prefix": "FX",
             "rev": "00", "model_dir": tmp,
             "assembly_file": str(Path(tmp) / "asm.FCStd"),
             "_analysis_path": str(apath), "parts": parts,
             "templates": {"A3L": str(A3)}, "assembly_sheet": asm}
        proj = {"assembly:front": view(0),
                "assembly:section": view(1)}
        marks = []
        real = draw.compose_assembly_sheet

        def spy(*a, **kw):
            got = real(*a, **kw)
            plan = (a[4] if len(a) > 4 else kw.get("plan")) or {}
            marks.append((dict(plan), got))
            return got

        with mock.patch.object(draw, "compose_assembly_sheet", spy):
            built = draw.build_assembly_sheet(m, proj)
        return built[0], marks


class BalloonAcrossTheLineTest(unittest.TestCase):
    """A balloon keeps its place and its arrow moves to the edge of the
    part on its own side of the line."""

    @classmethod
    def setUpClass(cls):
        (cls.ctx, _r, cls.lay, _m), cls.drawn = hull_sheet()

    def test_the_first_drawing_had_it(self):
        over = draw.balloons_over_cut_line(self.drawn[0][1][0][0]._layout)
        self.assertEqual(list(over), ["5"], "the fixture no longer "
                                            "reproduces it")

    def test_the_finished_sheet_has_not(self):
        self.assertEqual(self.lay["unresolved"], [])
        self.assertEqual(draw.balloons_over_cut_line(self.ctx._layout), {})
        self.assertEqual(faults(self.ctx), [])

    def test_it_is_tried_before_any_column_moves(self):
        """Every other balloon stays in the column it was in: the whole
        fan went to the far side of the hull for one arrow."""
        self.assertEqual([sorted(p) for p, _g in self.drawn],
                         [[], ["land_side"]])

        def side(ctx):
            return {lab.rsplit("-", 1)[0]: k[0] > t[0]
                    for t, k, lab in ctx._layout.leaders}
        self.assertEqual(side(self.ctx), side(self.drawn[0][1][0][0]))


class TheArrangementThatIsKeptTest(unittest.TestCase):
    """Another arrangement may be the better one and have the same fault:
    it is looked at again too, drawn as it was and not as the first."""

    def test_the_landing_is_moved_in_that_arrangement(self):
        asked = []

        def compose(_m, _proj, _asm, _tag, plan=None):
            plan = plan or {}
            asked.append(plan)
            ctx = mock.Mock()
            ctx._layout = draw.Layout(mw.SheetContext(1, 1))
            ctx._layout.plan = plan
            return [(ctx, None, {"unresolved": [], "faults": []}, {})]

        def mark(sheets):
            plan = sheets[0][0]._layout.plan
            wrong = 3 - (2 if plan.get("lone") == "left" else 0) \
                - (1 if plan.get("land_side") and plan.get("lone") else 0)
            return (0, wrong, (0, 0, 0, 0), 1.0)

        def over(layout):
            return {} if layout.plan.get("land_side") else {"5": -1}

        with mock.patch.multiple(draw, compose_assembly_sheet=compose,
                                 assembly_mark=mark,
                                 balloons_over_cut_line=over):
            best = draw.build_assembly_sheet(
                {"assembly_sheet": {}}, {},
                {"section": {"enabled": True}, "balloons": True})
        self.assertEqual(asked[1], {"land_side": {"5": -1}})
        self.assertEqual(best[0][0]._layout.plan,
                         {"lone": "left", "land_side": {"5": -1}})


class BalloonLeftOnALabelTest(unittest.TestCase):
    """A balloon the fan could not keep off a caption is named, with what
    to do about it, whichever arrangement was kept (issue #76)."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)
        self.lay = draw.Layout(self.ctx)
        self.lay.leaders.append(((0.0, 0.0), (9.0, 9.0), "balloon-14-2"))

    def said(self, why, start=0):
        return draw.balloons_on_labels(self.lay, (start, 0, 0),
                                       lambda _t, _k: why)

    def test_it_is_named_with_its_levers(self):
        got = self.said("through the label 'DETAIL B (5:1)'")
        self.assertEqual(len(got), 1)
        for word_ in ("balloon-14:", "DETAIL B (5:1)", "balloon_sides",
                      "balloon_in"):
            self.assertIn(word_, got[0])

    def test_a_clear_one_is_not(self):
        self.assertEqual(self.said(None), [])

    def test_nor_one_on_other_ink(self):
        """A sight arrow's row is said where the row was taken."""
        self.assertEqual(
            self.said("across the cutting plane's sight arrow"), [])

    def test_nor_twice(self):
        why = "through the label 'DETAIL B (5:1)'"
        self.lay.faults.append(f"balloon-14: its leader is {why}")
        self.assertEqual(self.said(why), [])

    def test_nor_a_leader_that_was_there_before_the_fan(self):
        self.assertEqual(self.said("through the label 'A'", start=1), [])
        self.lay.leaders[:] = [((0.0, 0.0), (9.0, 9.0), "callout-M4")]
        self.assertEqual(self.said("through the label 'A'"), [])


class LandSideTest(unittest.TestCase):
    """Which side of a line a landing is looked for on."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)
        self.job = {"visible": box(0.0, -10.0, 40.0, 10.0), "hidden": [],
                    "bounds": [[0.0, -10.0], [40.0, 10.0]],
                    "instances": [instance("A", box(0.0, -10.0, 40.0, 10.0),
                                           (0.0, -10.0, 40.0, 10.0))]}
        self.line = ((-20.0, 0.0), (60.0, 0.0))

    def spot(self, side=None):
        self.job["_land_side"] = {0: (self.line, side)} if side else {}
        return draw.own_ink_spot(self.ctx, self.job, (0.0, 0.0), 0,
                                 (80.0, 12.0), 0.8)

    def test_unasked_it_is_the_nearest(self):
        self.assertGreater(self.spot()[1], 0.0)

    def test_asked_it_is_on_that_side(self):
        self.assertGreater(self.spot(1)[1], 0.0)
        self.assertLess(self.spot(-1)[1], 0.0)

    def test_a_part_with_no_ink_there_keeps_its_spot(self):
        self.line = ((-20.0, -50.0), (60.0, -50.0))
        self.assertEqual(self.spot(-1), self.spot())

    def test_the_two_sides(self):
        self.assertEqual([draw.side_of(self.line, (5.0, y))
                          for y in (3.0, -3.0, 0.0)], [1, -1, 0])


if __name__ == "__main__":
    unittest.main()
