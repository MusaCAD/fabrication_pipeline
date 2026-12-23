# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A datum or a frame on a face that is not continuous (issue #102).

Run with:  python3 -m unittest discover -s tests -v

A named edge (bottom_face, long_edge) is the view's bounding line, and a
plane is not always continuous along it: three pads under a plate, two
feet, a land each side of a slot all lie on it with nothing between them.
The datum's triangle was put wherever along that line suited the layout,
and a flatness frame's arrow likewise, so on a plate on three pads both
stood in a gap — in line with the faces, on no material — and no check
said so. They now meet the face only where the view draws it, and the
layout check reports a mark that touches no material.
"""

import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "samples"))
sys.path.insert(0, str(ROOT / "tests"))

import common  # noqa: E402
import draw  # noqa: E402
import layout_check  # noqa: E402
import musa_writer as mw  # noqa: E402

D, T, PAD_D, PAD_H, PCD = 80.0, 6.0, 10.0, 2.0, 60.0
PAD_X = [PCD / 2 * math.cos(math.radians(a)) for a in (90, 210, 330)]


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def padded(pads=True, turn=False):
    """A plate from the side, standing on three pads (or on its whole
    face). `turn` stands it on its side, so the face is the right edge."""
    r = D / 2
    vis = [seg((-r, 0), (r, 0)), seg((r, 0), (r, T)), seg((r, T), (-r, T)),
           seg((-r, T), (-r, 0))]
    lo = 0.0
    if pads:
        lo = -PAD_H
        for x in PAD_X:
            a, b = x - PAD_D / 2, x + PAD_D / 2
            vis += [seg((a, 0), (a, lo)), seg((a, lo), (b, lo)),
                    seg((b, lo), (b, 0))]
    bounds = [[-r, lo], [r, T]]
    if turn:
        # (x, y) -> (-y, x) puts the bottom on the right... as long_edge
        # wants the right edge, mirror instead: (x, y) -> (-y, x) then flip
        def tr(p):
            return [-p[1] + T, p[0]]
        vis = [seg(tr(p["a"]), tr(p["b"])) for p in vis]
        xs = [c for p in vis for c in (p["a"][0], p["b"][0])]
        ys = [c for p in vis for c in (p["a"][1], p["b"][1])]
        bounds = [[min(xs), min(ys)], [max(xs), max(ys)]]
    return {"visible": vis, "hidden": [], "bounds": bounds}


def pad_spans(off=(0.0, 0.0)):
    return [(x - PAD_D / 2 + off[0], x + PAD_D / 2 + off[0])
            for x in sorted(PAD_X)]


def solid_tris(recs):
    out = []
    for r in layout_check.parse("MUSACAD 14\n" + "\n".join(recs) + "\nEND"):
        if r.kind == "HATCH" and len(r.nums[0]) == 3:
            out.append(r.nums[0])
    return out


class StretchTest(unittest.TestCase):

    def test_three_pads_are_three_stretches(self):
        st = draw.face_stretches(padded(), (0.0, 0.0), "bottom_face")
        self.assertEqual(len(st), 3)
        got = sorted((min(a[0], b[0]), max(a[0], b[0])) for a, b in st)
        for (g0, g1), (w0, w1) in zip(got, pad_spans()):
            self.assertAlmostEqual(g0, w0)
            self.assertAlmostEqual(g1, w1)
        self.assertTrue(all(abs(a[1] + PAD_H) < 1e-9 for a, _b in st))

    def test_a_whole_face_is_one_stretch_the_width_of_the_view(self):
        st = draw.face_stretches(padded(pads=False), (5.0, 7.0),
                                 "bottom_face")
        self.assertEqual(len(st), 1)
        (a, b), = st
        self.assertAlmostEqual(min(a[0], b[0]), -D / 2 + 5.0)
        self.assertAlmostEqual(max(a[0], b[0]), D / 2 + 5.0)
        self.assertAlmostEqual(a[1], 7.0)

    def test_segments_end_to_end_are_merged(self):
        job = {"visible": [seg((0, 0), (5, 0)), seg((5, 0), (9, 0)),
                           seg((12, 0), (20, 0)), seg((0, 0), (0, 4))],
               "bounds": [[0, 0], [20, 4]]}
        st = draw.face_stretches(job, (0, 0), "bottom_face")
        self.assertEqual([(a[0], b[0]) for a, b in st],
                         [(0.0, 9.0), (12.0, 20.0)])

    def test_a_coordinate_target_and_a_vertical_edge(self):
        st = draw.face_stretches(padded(turn=True), (0.0, 0.0), "long_edge")
        self.assertEqual(len(st), 3)
        self.assertTrue(all(abs(a[0] - b[0]) < 1e-9 for a, b in st))

    def test_not_a_face_target(self):
        self.assertEqual(draw.face_stretches(padded(), (0, 0), "bore_r5"),
                         [])


class PlacedOnAPadTest(unittest.TestCase):
    """place_datums and place_fcfs on the plate, on their own."""

    def setUp(self):
        self.ctx = mw.SheetContext(1, 1)
        self.ctx.dimstyles = draw.sheet_dimstyles(self.ctx)
        self.layout = draw.Layout(self.ctx)
        self.off = (90.0, 160.0)

    def datum(self, job, target="bottom_face"):
        gdt = {"datums": [{"label": "A", "view": "front",
                           "target": target}], "frames": []}
        recs, pos = draw.place_datums(self.ctx, self.layout, gdt,
                                      {"front": job}, {"front": self.off})
        self.assertEqual(self.layout.unresolved, [])
        return recs, pos

    def test_the_triangle_stands_on_a_pad(self):
        recs, pos = self.datum(padded())
        tip = max(solid_tris(recs)[0],
                  key=lambda p: layout_check._dist(pos["A"], p))
        self.assertAlmostEqual(tip[1], self.off[1] - PAD_H)
        self.assertTrue(any(a <= tip[0] <= b for a, b in
                            pad_spans(self.off)), tip)

    def test_and_its_stem_is_square_to_the_face(self):
        recs, pos = self.datum(padded())
        box = pos["A"]
        tip = max(solid_tris(recs)[0],
                  key=lambda p: layout_check._dist(box, p))
        self.assertAlmostEqual(tip[0], (box[0] + box[2]) / 2.0)

    def test_on_a_vertical_face_too(self):
        job = padded(turn=True)
        recs, pos = self.datum(job, "long_edge")
        st = draw.face_stretches(job, self.off, "long_edge")
        tip = max(solid_tris(recs)[0],
                  key=lambda p: layout_check._dist(pos["A"], p))
        self.assertTrue(draw.on_stretch(tip, st, 1e-6), tip)

    def test_a_whole_face_keeps_the_spot_it_always_had(self):
        # the first spot of the ladder: outside the view's lower corner,
        # the triangle on the end of the face
        _recs, pos = self.datum(padded(pads=False))
        s = 1.7 * self.ctx.mm(3.2)
        x0 = -D / 2 + self.off[0]
        self.assertAlmostEqual(pos["A"][0], x0 - s - self.ctx.mm(2.0))

    def frame(self, job):
        gdt = {"frames": [{"symbol": "flatness", "view": "front",
                           "target": "bottom_face", "tol": "0.05"}]}
        recs = draw.place_fcfs(self.ctx, self.layout, gdt, {"front": job},
                               {"front": self.off}, {}, {})
        self.assertEqual(self.layout.unresolved, [])
        return recs

    def test_a_frame_arrow_ends_on_a_pad(self):
        recs = self.frame(padded())
        tri = solid_tris(recs)[0]
        line = [r for r in recs if r.startswith("LINE ")][-1].split()
        tip = (float(line[1]), float(line[2]))
        self.assertIn(tip, [tuple(p) for p in tri])
        st = draw.face_stretches(padded(), self.off, "bottom_face")
        self.assertTrue(draw.on_stretch(tip, st, 1e-6), tip)

    def test_in_line_with_the_face_it_meets_the_pad_at_its_end(self):
        recs = self.frame(padded())
        line = [r for r in recs if r.startswith("LINE ")][-1].split()
        tip = (float(line[1]), float(line[2]))
        ends = [self.off[0] + e for sp in pad_spans() for e in sp]
        self.assertTrue(any(abs(tip[0] - e) < 1e-6 for e in ends), tip)

    def test_on_a_whole_face_the_arrow_is_where_it_always_was(self):
        recs = self.frame(padded(pads=False))
        line = [r for r in recs if r.startswith("LINE ")][-1].split()
        tip = (float(line[1]), float(line[2]))
        # a tenth of the way in from the end nearest the frame
        self.assertAlmostEqual(tip[0], self.off[0] + D / 2 - 0.1 * D)


def two_feet(turn=False):
    """A plate on two narrow feet that no spot of the datum's ladder
    stands over: every box has to slide onto one."""
    r = D / 2
    vis = [seg((-r, 0), (r, 0)), seg((r, 0), (r, T)), seg((r, T), (-r, T)),
           seg((-r, T), (-r, 0))]
    for x in (-18.0, 18.0):
        a, b = x - 1.5, x + 1.5
        vis += [seg((a, 0), (a, -PAD_H)), seg((a, -PAD_H), (b, -PAD_H)),
                seg((b, -PAD_H), (b, 0))]
    if turn:
        # stood on its side, (x, y) -> (-y, x): the feet on its right
        vis = [seg((-p["a"][1], p["a"][0]), (-p["b"][1], p["b"][0]))
               for p in vis]
    xs = [c for p in vis for c in (p["a"][0], p["b"][0])]
    ys = [c for p in vis for c in (p["a"][1], p["b"][1])]
    return {"visible": vis, "hidden": [],
            "bounds": [[min(xs), min(ys)], [max(xs), max(ys)]]}


class SlideOntoAFootTest(PlacedOnAPadTest):
    """No spot of the ladder is over a foot, so the box slides."""

    def check(self, job, target):
        recs, pos = self.datum(job, target)
        box = pos["A"]
        tip = max(solid_tris(recs)[0],
                  key=lambda p: layout_check._dist(box, p))
        st = draw.face_stretches(job, self.off, target)
        self.assertTrue(draw.on_stretch(tip, st, 1e-6), tip)
        return box, tip

    def test_under_the_plate(self):
        box, tip = self.check(two_feet(), "bottom_face")
        self.assertAlmostEqual(tip[0], (box[0] + box[2]) / 2.0)

    def test_beside_it(self):
        job = two_feet(turn=True)
        self.assertEqual(len(draw.face_stretches(job, (0, 0), "long_edge")),
                         2)
        box, tip = self.check(job, "long_edge")
        self.assertAlmostEqual(tip[1], (box[1] + box[3]) / 2.0)


class LeaderPointTest(unittest.TestCase):

    def test_a_point_in_a_gap_is_never_taken(self):
        ctx = mw.SheetContext(1, 1)
        layout = draw.Layout(ctx)
        line = ((0.0, 0.0), (100.0, 0.0))
        on = [((60.0, 0.0), (70.0, 0.0))]
        pt = draw.leader_point_on_line(ctx, layout, line, (130.0, 25.0),
                                       on=on)
        self.assertTrue(60.0 <= pt[0] <= 70.0, pt)
        # and with no stretches named, the old walk is unchanged
        pt = draw.leader_point_on_line(ctx, layout, line, (130.0, 25.0))
        self.assertAlmostEqual(pt[0], 90.0)


class ThroughTheHatchTest(unittest.TestCase):
    """The near spot for a frame may reach the face only through the
    section's hatch: a spot further out with a clear route wins."""

    def test_a_clear_route_beats_the_nearest_one(self):
        ctx = mw.SheetContext(1, 1)
        layout = draw.Layout(ctx)
        face = ((100.0, 100.0), (110.0, 100.0))
        # a cut area between the face and the first spot, to its right
        hatch = [[(115.0, 99.0), (140.0, 99.0), (140.0, 101.0),
                  (115.0, 101.0)]]
        vrect = (60.0, 100.0, 140.0, 120.0)
        rect, tip = draw.place_frame_near_face(
            ctx, layout, [face], vrect, ctx.mm(20), ctx.mm(5.4), "fcf",
            avoid=hatch)
        self.assertIsNotNone(rect)
        land = draw._frame_edge_towards(rect, tip)
        self.assertFalse(draw.crosses_polys(ctx, hatch, tip, land))


def mark_sheet(tip, with_ink=True, on_leader=False):
    """A datum box with its triangle at `tip`, and (with_ink) a drawn line
    through (0, 0)-(100, 0)."""
    recs = []
    if with_ink:
        recs.append(mw.line((0.0, 0.0), (100.0, 0.0), mw.P))
    if on_leader:
        # a leader running from its arrow, through the triangle's point,
        # to its knee
        recs.append(mw.leader((tip[0] - 30, tip[1] - 15), (tip[0] + 10,
                              tip[1] + 5), "BORE", 3.0))
    dl, _s = mw.datum_label((tip[0] - 2.7, tip[1] - 20.0), "A", tip, 3.2,
                            props=mw.P_ANNO)
    return "MUSACAD 14\n" + "\n".join(recs + dl) + "\nEND\n"


class CheckTest(unittest.TestCase):

    def kinds(self, text):
        return [f for f in layout_check.check_sheet(
            text, (-50.0, -50.0, 200.0, 200.0), 1.0)
            if f["kind"] == "gdt-mark-off-feature"]

    def test_a_triangle_on_the_drawn_face_is_clean(self):
        self.assertEqual(self.kinds(mark_sheet((40.0, 0.0))), [])

    def test_a_triangle_in_a_gap_is_a_finding(self):
        found = self.kinds(mark_sheet((130.0, 0.0)))
        self.assertEqual(len(found), 1)
        self.assertIn("datum A", found[0]["what"])
        self.assertIn("30.0 mm from the nearest drawn edge", found[0]["what"])

    def test_a_triangle_on_a_leader_is_on_its_feature(self):
        text = mark_sheet((40.0, 30.0), with_ink=False, on_leader=True)
        self.assertEqual(self.kinds(text), [])

    def test_a_frame_arrow_in_the_air_is_a_finding(self):
        recs = [mw.line((0.0, 0.0), (100.0, 0.0), mw.P)]
        f, fw, fh = mw.fcf((150.0, -3.0), "flatness", "0.05", [], 3.0,
                           props=mw.P_ANNO)
        recs += f
        tip, land = (120.0, 0.0), (150.0, -3.0 + fh / 2)
        recs.append(mw.line(tip, land, mw.P_ANNO))
        recs.append(draw.arrowhead(tip, (tip[0] - land[0], tip[1] - land[1]),
                                   2.5, props=mw.P_ANNO))
        found = self.kinds("MUSACAD 14\n" + "\n".join(recs) + "\nEND\n")
        self.assertEqual(len(found), 1)
        self.assertIn("feature control frame", found[0]["what"])

    def test_a_triangle_in_line_with_its_landing_is_on_its_feature(self):
        # ISO 1101 5.3: past the callout's words, on its landing extended
        text = mark_sheet((40.0, 30.0), with_ink=False)
        text = text.replace("END\n", mw.leader((10.0, 10.0), (25.0, 30.0),
                                               "BORE", 3.0) + "\nEND\n")
        self.assertEqual(self.kinds(text), [])

    def test_the_sample_sheet_is_clean(self):
        import sample_padded_plate as sp
        info = sp.build(Path(tempfile.mkdtemp()))
        self.assertEqual([f for f in info["found"]
                          if f["kind"] == "gdt-mark-off-feature"], [])
        self.assertEqual(info["layout"]["unresolved"], [])


class OnADimensionLineTest(unittest.TestCase):

    def test_a_width_datum_in_line_with_its_dimension_is_on_its_feature(self):
        import test_symmetry_width as sw
        _m, ctx, lay = sw.build()
        self.assertEqual(lay["unresolved"], [])
        found = [f for f in draw.layout_check_found(ctx, ctx.render())
                 if f["kind"] == "gdt-mark-off-feature"]
        self.assertEqual(found, [])


class SampleTest(unittest.TestCase):

    def test_every_mark_on_the_sample_meets_a_pad(self):
        import sample_padded_plate as sp
        info = sp.build(Path(tempfile.mkdtemp()))
        marks = layout_check.gdt_marks(layout_check.parse(
            info["musa"].read_text()))
        self.assertEqual(sorted(k for k, _l, _p in marks),
                         ["datum", "frame"])


if __name__ == "__main__":
    unittest.main()
