# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Callouts out of zones, and zone labels clear of dimensions — issue #88.

    python3 samples/sample_zone_leaders.py [outdir]   # default: samples/out

The flanged cover of sample_assembly.py as RES-SAMPLE-ZLEAD: six bolts
inside a gasket ring, three of them called out; a keep-out round the bore,
with a callout to a point inside it; the pitch circle dimensioned above
the plan, across both; and below it a section whose keep-out cylinder
stands over the bore, a callout into it, and the diameter underneath.

Every one of those leaders has to cross the zone round its target. They
were refused — a zone's outline was ink that could never be a leader's
own — and the zones' labels were set down between the dimensions'
extension lines, where the sheet's own check then failed them.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "samples"))

import common                      # noqa: E402
import layout_check                # noqa: E402
import sample_assembly as sa       # noqa: E402
import sample_zones as sz          # noqa: E402
import verify                      # noqa: E402

DRG_NO = "RES-SAMPLE-ZLEAD"
OD, BORE, PCD = sa.OD, sa.BORE, sa.PCD
H = sa.FLANGE_T + sa.COVER_T

ZONES = [
    {"view": "front", "shape": "annulus", "center": [0.0, 0.0],
     "r": OD / 2.0 - 3.0, "r2": OD / 2.0 + 8.0, "label": "GASKET RING"},
    {"view": "front", "shape": "cylinder", "center": [0.0, 0.0],
     "r": BORE / 2.0 + 6.0, "axis": "sight", "label": "KEEP-OUT, PROBE"},
    {"view": "section", "shape": "cylinder", "center": [0.0, 0.0],
     "r": BORE / 2.0 - 4.0, "axis": "v", "from": -H - 4.0, "to": 16.0,
     "label": "KEEP-OUT, PROBE TRAVEL"},
]


def _bolt_edge(i):
    x, y = sa.BOLTS[i]
    return [x + sa.HEAD_D / 2.0, y]


CALLOUTS = [
    {"view": "front", "at": _bolt_edge(0), "text": "TERMINAL 1"},
    {"view": "front", "at": _bolt_edge(1), "text": "TERMINAL 2"},
    {"view": "front", "at": _bolt_edge(5), "text": "TERMINAL 3"},
    {"view": "front", "at": [BORE / 2.0, 0.0], "text": "PROBE SEAT"},
    {"view": "section", "at": [BORE / 4.0, -sa.COVER_T],
     "text": "PROBE FACE"},
]

LOCATION_DIMS = [
    {"view": "front", "orient": "h", "a": [-PCD / 2.0, 0.0],
     "b": [PCD / 2.0, 0.0], "side": "top", "post": "%%c<> PCD"},
    {"view": "section", "orient": "h", "a": [-OD / 2.0, -H],
     "b": [OD / 2.0, -H], "side": "bottom", "post": "%%c<>"},
]


def build(outdir: Path, **over) -> dict:
    """The sheet, through the real builder; `over` replaces keys of its
    assembly_sheet."""
    inner = sz.manifest

    def manifest(apath, tpl):
        m = inner(apath, tpl)
        asm = dict(m["assembly_sheet"], zones=ZONES, callouts=CALLOUTS,
                   location_dims=LOCATION_DIMS, **over)
        asm["extent_dims"] = over.get("extent_dims", "none")
        return dict(m, assembly_sheet=asm)

    saved = sz.DRG_NO
    sz.manifest, sz.DRG_NO = manifest, DRG_NO
    try:
        return sz.build(outdir)
    finally:
        sz.manifest, sz.DRG_NO = inner, saved


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    # one feature at a time: the balloons are sample_assembly's
    info = build(outdir, balloons=False)
    lay = info["layout"]
    print(f"{info['musa']}  ({len(ZONES)} zones, {len(CALLOUTS)} callouts "
          f"out of them; unresolved={lay['unresolved']})")
    values, faults = sz.check(info)
    said = (list(lay.get("faults") or []) + verify.report(values)
            + layout_check.report(faults))
    for line in said:
        print(f"  fault: {line}")
    if common.MUSA_PLOT.exists():
        pdf = outdir / f"{DRG_NO}.pdf"
        print(f"{pdf}  {sz.plot(info, pdf)['raw']}")
    else:
        print("harness not built (tools/build.sh) — .musa only")
    if lay["unresolved"] or said:
        common.die("the sample does not pass its own checks")
    print("every leader out of a zone, every label clear of the dimensions")


if __name__ == "__main__":
    main()
