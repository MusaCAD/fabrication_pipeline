# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""ONE DRAWING OVER FOUR SHEETS — issue #79.

    python3 samples/sample_multisheet.py [outdir]   # default: samples/out

Draws RES-SAMPLE-SYS, the system diagram of a test rig, as one drawing
on four A3-landscape sheets: an overview, the power distribution, the
measurement chain and the test sequence. Each sheet states
`"sheet_of": [i, 4]` under the one drawing number, so the title block
reads SHEET 1 OF 4 to SHEET 4 OF 4, and the boxes that carry a line on
to another sheet say which.

It runs the whole pipeline the way a project does, on a manifest that
names no model: the real lock (manifest.lock), the real /draw
(draw.main) with its value and layout checks, and the real /export
(export.main), which plots each sheet to `RES-SAMPLE-SYS_SH<i>.pdf` and
merges the four into `RES-SAMPLE-SYS.pdf`. Every path it writes is under
`outdir`; the manifest names no delivery folder.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import common                      # noqa: E402
import draw                        # noqa: E402
import export                      # noqa: E402
import manifest as manifest_mod    # noqa: E402
import widen_template              # noqa: E402

DRG_NO = "RES-SAMPLE-SYS"
N = 4


def sheet(i: int, title: str, **body) -> dict:
    s = {"kind": "diagram", "drg_no": DRG_NO, "sheet_of": [i, N],
         "description": f"TEST RIG SYSTEM DIAGRAM\n{title}",
         "paper": "A3L"}
    s.update(body)
    return s


SHEETS = [
    sheet(1, "OVERVIEW", blocks=[
        {"id": "mains", "at": [0, 0], "label": ["MAINS IN", "230 V AC"]},
        {"id": "psu", "at": [0, 1], "label": ["POWER", "DISTRIBUTION",
                                              "SEE SHEET 2"]},
        {"id": "rig", "at": [0, 2], "label": ["TEST CELL", "-G1"]},
        {"id": "meas", "at": [1, 2], "label": ["MEASUREMENT", "CHAIN",
                                               "SEE SHEET 3"]},
        {"id": "seq", "at": [1, 1], "label": ["TEST SEQUENCE",
                                              "SEE SHEET 4"]},
    ], connectors=[
        {"from": "mains", "to": "psu"},
        {"from": "psu", "to": "rig", "label": "24 V"},
        {"from": "rig", "to": "meas"},
        {"from": "meas", "to": "seq", "label": "READINGS"},
    ], panels=[{"at": "right", "heading": "SHEETS OF THIS DRAWING",
                "items": ["SHEET 1: OVERVIEW.",
                          "SHEET 2: POWER DISTRIBUTION.",
                          "SHEET 3: MEASUREMENT CHAIN.",
                          "SHEET 4: TEST SEQUENCE."]}]),
    sheet(2, "POWER DISTRIBUTION", blocks=[
        {"id": "mains", "at": [0, 0], "label": ["MAINS IN", "FROM SHEET 1"]},
        {"id": "mcb", "at": [0, 1], "label": ["MCB", "-F1"]},
        {"id": "psu", "at": [0, 2], "label": ["SUPPLY 24 V", "-G2"]},
        {"id": "out", "at": [0, 3], "label": ["TO TEST CELL", "SHEET 1"]},
        {"id": "stop", "at": [1, 1], "label": ["EMERGENCY", "STOP -S1"]},
    ], connectors=[
        {"from": "mains", "to": "mcb"},
        {"from": "mcb", "to": "psu"},
        {"from": "psu", "to": "out", "label": "24 V"},
        {"from": "stop", "to": "mcb", "label": "TRIP"},
    ]),
    sheet(3, "MEASUREMENT CHAIN", blocks=[
        {"id": "cell", "at": [0, 0], "label": ["TEST CELL", "FROM SHEET 1"]},
        {"id": "div", "at": [0, 1], "label": ["DIVIDER", "-T1"]},
        {"id": "daq", "at": [0, 2], "label": ["DATA LOGGER", "-A1"]},
        {"id": "pc", "at": [0, 3], "label": ["TEST PC", "TO SHEET 4"]},
    ], connectors=[
        {"from": "cell", "to": "div", "label": "1 kV"},
        {"from": "div", "to": "daq", "label": "0-10 V"},
        {"from": "daq", "to": "pc", "label": "RS-485"},
    ]),
    sheet(4, "TEST SEQUENCE", flow="down", blocks=[
        {"id": "start", "shape": "terminator", "label": ["START"]},
        {"id": "load", "step": "1", "label": ["LOAD THE CELL"]},
        {"id": "run", "step": "2", "label": ["RUN THE TEST", "SHEET 3"]},
        {"id": "ok", "shape": "decision", "label": ["PASS?"]},
        {"id": "end", "shape": "terminator", "label": ["END"]},
    ], connectors=[
        {"from": "start", "to": "load"},
        {"from": "load", "to": "run"},
        {"from": "run", "to": "ok"},
        {"from": "ok", "to": "end", "outcome": "YES"},
    ]),
]


def manifest(template: Path) -> dict:
    """A model-free manifest carrying the four sheets of one drawing,
    ready for the lock. It names no delivery folder."""
    return {
        "project": "PIPELINE SAMPLE",
        "drg_no_prefix": "RES-SAMPLE",
        "drawn_by": "Er. P. PRANAY",
        "rev": "00",
        "model_dir": "/samples",
        "assembly_file": "",
        "parts": [],
        "assembly_sheet": {"enabled": False},
        "templates": {"A3L": str(template)},
        "diagram_sheets": SHEETS,
    }


def run(outdir: Path) -> dict:
    """Lock, draw and export into `outdir`. Returns sheets.json and
    export.json as read back."""
    outdir.mkdir(parents=True, exist_ok=True)
    tpl = outdir / "template_a3l.musa"
    widen_template.widen(ROOT / "templates" / "template.musa", tpl,
                         "A3", "landscape")
    draft = outdir / "manifest_draft.json"
    draft.write_text(json.dumps(manifest(tpl), indent=1))
    musa, pdf = outdir / "musa", outdir / "pdf"
    with mock.patch.object(manifest_mod, "MANIFESTS_DIR", outdir):
        manifest_mod.lock(draft)
    with mock.patch.object(draw, "OUTPUT_MUSA_DIR", musa), \
            mock.patch.object(sys, "argv", ["draw.py", "--manifest",
                                            str(outdir / "manifest.json")]):
        draw.main()
    meta = common.read_json(musa / "sheets.json")
    if meta.get("deliver_to"):
        common.die("the sample must not deliver anywhere")
    if common.MUSA_PLOT.exists():
        with mock.patch.object(export, "OUTPUT_MUSA_DIR", musa), \
                mock.patch.object(export, "OUTPUT_PDF_DIR", pdf):
            export.main()
    return {"sheets": meta,
            "export": (common.read_json(pdf / "export.json")
                       if (pdf / "export.json").exists() else None),
            "musa": musa, "pdf": pdf}


def main() -> None:
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "samples" / "out"
    got = run(outdir / "multisheet")
    meta = got["sheets"]
    if not (meta["values_ok"] and meta["layout_ok"]):
        common.die("the sample does not pass its own checks")
    print("values and layout: clean on all four sheets")
    if got["export"] is None:
        print("harness not built (tools/build.sh) — .musa only")
        return
    for s in got["export"]["sheets"]:
        print(f"  {Path(s['pdf']).name}  SHEET {s['sheet_of'][0]} OF "
              f"{s['sheet_of'][1]}")
    print(f"drawing: {got['pdf'] / (DRG_NO + '.pdf')}")


if __name__ == "__main__":
    main()
