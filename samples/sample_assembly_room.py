# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""An assembly sheet that uses the room round its views — issue #89.

    python3 samples/sample_assembly_room.py [outdir]   # default: samples/out

Draws RES-SAMPLE-ROOM on A3 landscape at 1:1: a plug with four contact
pins. A plan holding a local section, a section below it, a 2:1 detail of
one pin, three zones, six callouts, two feature dimensions and the overall
ones, and seven balloons — on a sheet with half its area free.

On such a sheet a callout to the LEFT edge of the section had its words on
the right, its leader across the whole section; the detail's own words
stood over the plan; and the balloon fan ran through a dimension, a
caption and a callout's leader, because everything shared one column.

The article is synthesised here, so the sheet goes through the real
composer with no model and no FreeCAD.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "samples"))

import common                      # noqa: E402
import draw                        # noqa: E402
import layout_check                # noqa: E402
import musa_writer as mw           # noqa: E402
import verify                      # noqa: E402
import widen_template              # noqa: E402
from sample_assembly import _inst, circle, loop, rect  # noqa: E402

DRG_NO = "RES-SAMPLE-ROOM"

OD, LID_R, BORE_R = 48.7, 21.0, 13.0
PCD, PIN_R = 18.0, 0.8
PINS = [(PCD / 2.0 * math.cos(math.pi / 2.0 * i),
         PCD / 2.0 * math.sin(math.pi / 2.0 * i)) for i in range(4)]
R = OD / 2.0

PARTS = [("01", "body", "BODY", 1), ("02", "lid", "LID", 1),
         ("03", "insulator", "INSULATOR", 1), ("04", "pin", "PIN", 4),
         ("05", "cell", "CELL TOP", 1), ("06", "block", "SPRING BLOCK", 1),
         ("07", "seal", "SEAL RING", 1)]


def _file(name):
    return f"/samples/{name}.FCStd"


def plan(cut=False) -> dict:
    """Looking down the axis; `cut` takes the lid away, for the local
    section: the insulator's face and the four pins."""
    body, lid = [circle(0, 0, R)], [circle(0, 0, LID_R)]
    pins = [circle(x, y, PIN_R, 24) for x, y in PINS]
    ins = [circle(0, 0, BORE_R - 1.0)]
    insts = [_inst("BODY", "BODY", body, (-R, -R, R, R))]
    if not cut:
        insts.append(_inst("LID", "LID", lid, (-LID_R,) * 2 + (LID_R,) * 2))
        return {"bounds": [[-R, -R], [R, R]], "visible": body + lid,
                "hidden": [], "instances": insts}
    insts.append(_inst("INSULATOR", "INSULATOR", ins,
                       (-BORE_R, -BORE_R, BORE_R, BORE_R)))
    for i, ((x, y), e) in enumerate(zip(PINS, pins), start=1):
        insts.append(_inst(f"PIN{i}", "PIN", [e], (x - PIN_R, y - PIN_R,
                                                   x + PIN_R, y + PIN_R)))
    return {"bounds": [[-R, -R], [R, R]], "visible": body + ins + pins,
            "hidden": [], "instances": insts, "hatch_groups": []}


def section() -> dict:
    """SECTION A-A: the body, the lid over it, the insulator under the lid
    with two pins through it, the cell top below and a spring block."""
    body = [(-R, -30.0, -BORE_R, 0.0), (BORE_R, -30.0, R, 0.0)]
    lid = [(-R, 4.0, R, 10.0)]
    seal = [(-R + 2.0, 0.0, -BORE_R - 2.0, 4.0),
            (BORE_R + 2.0, 0.0, R - 2.0, 4.0)]
    ins = [(-BORE_R, -6.0, BORE_R, 4.0)]
    cell = [(-BORE_R, -30.0, BORE_R, -20.0)]
    block = [(-3.0, -20.0, 3.0, -14.0)]
    pins = [(s * 9.0 - PIN_R, -12.0, s * 9.0 + PIN_R, 14.0)
            for s in (-1, 1)]
    cut = [("BODY", body), ("LID", lid), ("SEAL", seal),
           ("INSULATOR", ins), ("CELL", cell), ("BLOCK", block)]
    insts, visible, groups = [], [], []
    for name, boxes in cut:
        edges = [rect(*b) for b in boxes]
        visible += edges
        insts.append(_inst(name, name, edges, (
            min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))))
        for b in boxes:
            holes = [loop(*p) for p in pins
                     if name in ("LID", "INSULATOR") and b[0] < p[0]
                     and p[2] < b[2]]
            holes = [[[x, max(b[1], min(b[3], y))] for x, y in h]
                     for h in holes]
            groups.append({"outer": loop(*b), "holes": holes,
                           "instance": name, "label": name})
    for i, p in zip((3, 1), pins):
        visible.append(rect(*p))
        insts.append(_inst(f"PIN{i}", "PIN", [rect(*p)], p))
    return {"bounds": [[-R, -30.0], [R, 14.0]], "visible": visible,
            "hidden": [], "hatch_groups": groups, "instances": insts}


CALLOUTS = [
    {"view": "front", "at": [PINS[0][0] + PIN_R, PINS[0][1]],
     "text": "TERMINAL 1"},
    {"view": "front", "at": [PINS[1][0], PINS[1][1] + PIN_R],
     "text": "TERMINAL 2"},
    {"view": "front", "at": [PINS[2][0] - PIN_R, PINS[2][1]],
     "text": "TERMINAL 3"},
    {"view": "front", "at": [PINS[3][0], PINS[3][1] - PIN_R],
     "text": "TERMINAL 4"},
    # on the LEFT edge of the section: its words belong on the left
    {"view": "section", "at": [-R, 10.0], "text": "LID FACE, KEEP CLEAN"},
    # on the detail, in the section's own millimetres, as the detail's
    # centre is: the right-hand edge of the pin
    {"view": "detail:B", "at": [9.0 + PIN_R, 10.0], "text": "GOLD FLASHED"},
]

ASSEMBLY = {
    "enabled": True, "drg_no": DRG_NO,
    "description": "CONTACT PLUG\nASSEMBLY",
    "scale": "1:1", "paper": "A3L", "front_view": "+Z", "pictorial": False,
    "section": {"enabled": True, "projection": "below", "offset_frac": 0.5,
                "label": "A", "not_sectioned": ["04"]},
    "detail_views": [{"label": "B", "scale": "2:1", "of": "section",
                      "center": [9.0, 8.0], "radius": 9.0,
                      "balloons": ["04", "07"]}],
    "local_sections": [{"label": "L1", "center": [0.0, 0.0], "radius": 18.0,
                        "depth_frac": 0.5, "balloons": ["03"]}],
    "zones": [
        {"view": "front", "shape": "annulus", "center": [0.0, 0.0],
         "r": 11.6, "r2": 15.0, "label": "SEAL FACE"},
        {"view": "front", "shape": "cylinder", "center": [0.0, 0.0],
         "r": 4.0, "axis": "sight", "label": "KEEP-OUT"},
        {"view": "section", "shape": "cylinder", "center": [0.0, 0.0],
         "r": 4.0, "axis": "v", "from": -13.0, "to": 13.0,
         "label": "KEEP-OUT, PROBE"},
    ],
    "callouts": CALLOUTS,
    "location_dims": [
        {"view": "front", "orient": "h", "a": [-PCD / 2.0, 0.0],
         "b": [PCD / 2.0, 0.0], "side": "top", "post": "%%c<> PCD"},
        {"view": "section", "orient": "h", "a": [-R, -30.0],
         "b": [R, -30.0], "side": "bottom", "post": "%%c<>"}],
    "fab_notes": ["PINS TO BE FLUSH WITHIN 0.1.",
                  "NO ADHESIVE ON THE SEAL FACE."],
}


def analysis() -> dict:
    def node(name, f):
        return {"name": name, "label": name, "path": name, "kind": "part",
                "target_file": _file(f), "children": [],
                "position": [0.0] * 3, "bbox_min": [-R, -R, -30.0],
                "bbox_max": [R, R, 14.0]}
    names = {"body": ["BODY"], "lid": ["LID"], "insulator": ["INSULATOR"],
             "pin": [f"PIN{i}" for i in range(1, 5)], "cell": ["CELL"],
             "block": ["BLOCK"], "seal": ["SEAL"]}
    return {"model_dir": "/samples", "parts": [], "visibility": [],
            "assembly": {
                "file": "/samples/plug.FCStd", "document": "plug",
                "workbench": "Assembly", "joints": [], "issues": [],
                "instances": [node(n, f) for f, ns in names.items()
                              for n in ns],
                "bbox_min": [-R, -R, -30.0], "bbox_max": [R, R, 14.0],
                "part_usage": {_file(f): {"qty": len(ns), "used_in": ns}
                               for f, ns in names.items()},
                "sub_assembly_files": []}}


def manifest(apath: Path, template: Path, **over) -> dict:
    return {
        "locked": True, "project": "PIPELINE SAMPLE",
        "drg_no_prefix": "RES-SAMPLE", "drawn_by": "Er. P. PRANAY",
        "rev": "00", "model_dir": "/samples",
        "assembly_file": "/samples/plug.FCStd",
        "parts": [{"part_id": pid, "file": _file(f), "description": d,
                   "drg_no": f"{DRG_NO}-{pid}", "material": "STEEL",
                   "qty": q, "scale": "1:1", "front_view": "+Z",
                   "weight": "-", "sheet": False}
                  for pid, f, d, q in PARTS],
        "assembly_sheet": dict(ASSEMBLY, **over),
        "templates": {"A3L": str(template)}, "_analysis_path": str(apath)}


def build(outdir: Path, **over) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    apath = outdir / "sample_room_analysis.json"
    common.write_json(apath, analysis())
    tpl = outdir / "template_a3l.musa"
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "landscape")
    m = manifest(apath, tpl, **over)
    proj = {"assembly:front": plan(), "assembly:section": section(),
            "assembly:local:L1": plan(cut=True)}
    ctx, _replaced, lay, meta = draw.build_assembly_sheet(m, proj)[0]
    musa = outdir / f"{DRG_NO}.musa"
    musa.write_text(ctx.render())
    return {"musa": musa, "ctx": ctx, "layout": lay, "report": meta,
            "manifest": m}


def check(info: dict) -> tuple[list, list]:
    """Both checks, as /draw runs them."""
    text = info["musa"].read_text()
    tpl_texts = [r.content.replace("\\n", "\n")
                 for r in mw.parse_template() if r.kind == "MTEXT"]
    dims = common.dump_dims(info["musa"]) if common.MUSA_PLOT.exists() else []
    values = verify.check_assembly(
        info["manifest"], info["manifest"]["assembly_sheet"], text, dims,
        None, tpl_texts, rows=info["report"]["parts_table"].get("cells"))
    live, _waived, _warn = draw.sheet_layout_check(info["ctx"], info["musa"])
    return values, live


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    info = build(outdir)
    lay, ctx = info["layout"], info["ctx"]
    values, live = check(info)
    said = (list(lay["unresolved"]) + list(lay.get("faults") or [])
            + verify.report(values) + layout_check.report(live))
    print(f"{info['musa']}  ({len(CALLOUTS)} callouts, {len(PARTS)} "
          f"balloons, {len(said)} faults)")
    for line in said:
        print(f"  fault: {line}")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        res = common.run_musa_plot(info["musa"], pdf, scale=(1, 1),
                                   window=ctx.window, paper=ctx.paper,
                                   orientation=ctx.orientation)
        print(f"{pdf}  {res['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")
    if said:
        common.die("the sample does not pass its own checks")
    print("every callout beside its own feature, every balloon clear")


if __name__ == "__main__":
    main()
