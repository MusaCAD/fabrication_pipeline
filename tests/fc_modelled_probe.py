# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""fc_project on a thread that has to be drawn AS MODELLED (issue #106).
Runs INSIDE FreeCAD (tests/test_thread_blank.py):

    FABPIPE_ARGS='["<assembly.FCStd>", "<out.json>"]' AppImage -c ...

Every way of blanking is made to fail, so each thread of the panel
connector is projected as modelled, and the same view is projected again
with the blanks switched off: the two must draw the same visible lines,
and the first must leave the helix out of its hidden ones.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
ASSEMBLY, OUT = json.loads(os.environ.pop("FABPIPE_ARGS"))
import fc_project  # noqa: E402  (imported, so it does not run itself)
import fc_threads  # noqa: E402


def refuse(_cur, _t):
    raise ValueError("refused for the test")


def main():
    fc_threads.blank_thread = fc_threads.blank_kept = refuse
    base = {"file": ASSEMBLY, "assembly": True, "view_dir": [0, 0, 1],
            "up": [0, 1, 0], "section": None, "link_features": {}}
    out = {"modelled": fc_project.run_job(dict(base, id="modelled")),
           "raw": fc_project.run_job(dict(base, id="raw",
                                          thread_blanks=False))}
    with open(OUT, "w") as f:
        json.dump(out, f)
    print("PROBE_WRITTEN", OUT, flush=True)


main()
sys.stdout.flush()
os._exit(0)
