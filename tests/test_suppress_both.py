# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A callout silences BOTH the radii it lists and its own (issue #34).

Run with:  python3 -m unittest discover -s tests -v

The fixture is the real failure. A plate carries two hole families, Oc12.5
and Oc6.6. One callout names them both in one note, anchored on the smaller
hole, and lists the LARGER radius in `suppress_radii` so the engine does not
also dimension it. Read as alternatives, that list replaced the callout's own
`suppress_dia_dim`, so the engine kept its Oc6.60 diameter dim: a SECOND
leader onto the very feature the callout already named, reaching it from the
other side of the view and crossing the dimensions in between. The sheet
duly reported the stray's crossing, so the fault named a leader nobody had
asked for and the obvious reading was that the sheet had run out of room.
"""

import math
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import common  # noqa: E402
import draw  # noqa: E402

BIG_R, SMALL_R = 6.25, 3.3
W, H = 120.0, 60.0
BIG_AT, SMALL_AT = (30.0, 30.0), (90.0, 30.0)


def seg(a, b):
    return {"t": "seg", "a": list(a), "b": list(b)}


def plate_front():
    loop = [(0, 0), (W, 0), (W, H), (0, H), (0, 0)]
    return {"visible": [seg(a, b) for a, b in zip(loop, loop[1:])]
                       + [{"t": "circle", "c": list(BIG_AT), "r": BIG_R},
                          {"t": "circle", "c": list(SMALL_AT), "r": SMALL_R}],
            "hidden": [], "bounds": [[0, 0], [W, H]]}


def plate_manifest(tmp: Path, callouts):
    analysis = {
        "model_dir": str(tmp), "freecad_version": "1.1.1",
        "assembly": {"file": "", "document": "", "workbench": "none",
                     "instances": [], "joints": [], "issues": [],
                     "part_usage": {}, "bbox_min": None, "bbox_max": None},
        "parts": [{"file": str(tmp / "plate.FCStd"), "document": "plate",
                   "sketches": [], "issues": [],
                   "bodies": [{"label": "Body", "object": "Body",
                               "type": "PartDesign::Body", "solids": 1,
                               "faces": 6, "volume_mm3": 14400.0,
                               "area_mm2": 0.0,
                               "bbox_min": [0, 0, 0],
                               "bbox_max": [W, H, 2.0],
                               "bbox_size": [W, H, 2.0],
                               "material": "AA5052"}]}]}
    apath = tmp / "analysis.json"
    common.write_json(apath, analysis)
    part = {"part_id": "01", "file": str(tmp / "plate.FCStd"),
            "description": "PLATE", "drg_no": "FX-01",
            "material": "AA5052", "qty": 1, "front_view": "+Z",
            "scale": "1:1", "section": {"enabled": False},
            "callouts": callouts}
    m = {"locked": True, "project": "FIXTURE", "drg_no_prefix": "FX",
         "drawn_by": "Er. P. PRANAY", "rev": "00", "model_dir": str(tmp),
         "assembly_file": "", "parts": [part],
         "assembly_sheet": {"enabled": False}, "_analysis_path": str(apath)}
    return m, part


def build(callouts):
    with tempfile.TemporaryDirectory() as tmp:
        m, part = plate_manifest(Path(tmp), callouts)
        ctx, _replaced, lay = draw.build_part_sheet(
            m, part, {"01:front": plate_front()})
        return ctx, lay


def leaders(ctx):
    """Every LEADER's own label on the sheet."""
    lines = ctx.render().splitlines()
    return [lines[i + 1] for i, l in enumerate(lines)
            if l.startswith("LEADER ")]


def view_offset(ctx):
    """Where the engine put the view, from the two overall dims: their
    def points are the part's own corners, so the least x and the least y
    among them are its (0, 0). Taking one record's first point instead
    reads whichever corner that dim happened to start from."""
    xs, ys = [], []
    for l in ctx.render().splitlines():
        if l.startswith("DIM 0 "):
            p = l.split()
            xs += [float(p[2]), float(p[4])]
            ys += [float(p[3]), float(p[5])]
    if not xs:
        raise AssertionError("no overall dimension on the sheet")
    return min(xs), min(ys)


def dia_annotations(ctx, centre, r):
    """How many annotations on the sheet state THIS circle's diameter.

    `centre` is in the VIEW's own coordinates; the view's offset is read
    back off the sheet, since the engine centres the group. Both forms
    count: the engine writes a type-3 Diameter DIM when the label fits
    beside the ring, and reaches out with a LEADER when it does not,
    which is what crowded sheet 01 drew. Read off the records, never off
    a composed label — MusaCAD composes those at plot time, so a sheet
    drawn where the harness is absent would report nothing at all.
    """
    ox, oy = view_offset(ctx)
    centre = (centre[0] + ox, centre[1] + oy)
    out = 0
    for l in ctx.render().splitlines():
        if l.startswith("DIM 3 "):          # 3 = Diameter
            p = l.split()
            a = (float(p[2]), float(p[3]))
            b = (float(p[4]), float(p[5]))
            # its def points are the CENTRE and a point on the ring, so the
            # measured span is the radius; MusaCAD doubles it for the label
            if math.dist(a, centre) < 0.05 and abs(math.dist(a, b) - r) < 0.05:
                out += 1
    want = "%%c" + f"{2.0 * r:g}"
    out += sum(1 for t in leaders(ctx) if t.strip() == want)
    return out


ONE_NOTE = [{"view": "front", "at": list(SMALL_AT), "circle_r": SMALL_R,
             "suppress_dia_dim": True,
             "suppress_radii": [BIG_R],
             "lines": [{"text": "%%c6.60 THRU, AND %%c12.50"},
                       {"text": "60.00 TO ITS LEFT"}]}]


class SuppressBothTest(unittest.TestCase):
    """The callout's own feature must carry exactly ONE annotation: its
    note. Counted where the offsets are, because the engine writes the
    diameter as a DIM when it fits beside the ring and as a LEADER when it
    does not, and the real sheet was crowded enough to take the leader."""

    def test_the_callouts_own_diameter_is_not_also_dimensioned(self):
        ctx, lay = build(ONE_NOTE)
        self.assertEqual(lay["unresolved"], [])
        self.assertEqual(
            dia_annotations(ctx, SMALL_AT, SMALL_R), 0,
            "the engine dimensioned the very circle the callout names")

    def test_the_listed_radius_is_not_dimensioned_either(self):
        ctx, _lay = build(ONE_NOTE)
        self.assertEqual(dia_annotations(ctx, BIG_AT, BIG_R), 0,
                         "suppress_radii was dropped")

    def test_the_note_itself_is_still_drawn(self):
        ctx, _lay = build(ONE_NOTE)
        self.assertTrue(any("%%c6.60 THRU" in g for g in leaders(ctx)),
                        "the callout lost its own leader")

    def test_the_list_alone_still_leaves_its_own_feature_dimensioned(self):
        # without suppress_dia_dim the list is all that was asked for, so
        # the callout's own circle keeps the engine's dim as it always did
        ctx, _lay = build([dict(ONE_NOTE[0], suppress_dia_dim=False)])
        self.assertEqual(dia_annotations(ctx, BIG_AT, BIG_R), 0)
        self.assertEqual(dia_annotations(ctx, SMALL_AT, SMALL_R), 1)

    def test_suppress_dia_dim_alone_still_works(self):
        co = dict(ONE_NOTE[0])
        co.pop("suppress_radii")
        ctx, _lay = build([co])
        self.assertEqual(dia_annotations(ctx, SMALL_AT, SMALL_R), 0)
        self.assertEqual(dia_annotations(ctx, BIG_AT, BIG_R), 1,
                         "a radius nobody suppressed went missing")


if __name__ == "__main__":
    unittest.main()
