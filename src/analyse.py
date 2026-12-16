# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Stage 1 — /analyse: headless FreeCAD extraction of a model directory.

    python3 src/analyse.py <model_dir> [assembly.FCStd] [--out <name>]

The assembly may be ANY assembly document of the model, the top one or a
SUB-ASSEMBLY file on its own — a drawing set is a general arrangement plus
a sheet per sub-assembly, and each of those is analysed from its own file
(issue #45). It may sit in a folder of the model dir: name it as a path
relative to that directory.

Writes reports/analysis.json (canonical latest) plus an immutable copy —
`--out <name>` names it `analysis_<name>.json`, otherwise it is stamped
with the time — and a human-readable reports/analysis.md. Each copy
records its own path, which /finalise writes into the manifest, so a
manifest redraws against the analysis it was made from however many
assemblies the project has analysed since.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fc_tree
from common import REPORTS_DIR, die, read_json, run_freecad, write_json

FC_SCRIPT = Path(__file__).resolve().parent / "fc_analyse.py"


def find_assembly(model_dir: Path) -> Path:
    cands = [f for f in model_dir.glob("*.FCStd")
             if f.name.lower().startswith(("assembly", "asm"))]
    if len(cands) != 1:
        die(f"cannot auto-pick assembly in {model_dir} "
            f"(candidates: {[c.name for c in cands]}); pass it explicitly "
            "— a sub-assembly file is named the same way, and is analysed "
            "as the top assembly of its own drawing")
    return cands[0]


def to_markdown(a: dict) -> str:
    asm = a["assembly"]
    if not asm.get("file"):
        lines = [f"# Analysis — {len(a['parts'])} standalone parts",
                 f"- model dir: `{a['model_dir']}`",
                 f"- FreeCAD: {a['freecad_version']}  |  no assembly document",
                 ""]
        return "\n".join(lines + part_markdown(a)
                          + visibility_markdown(a)) + "\n"
    lines = [f"# Analysis — {Path(asm['file']).name}",
             f"- model dir: `{a['model_dir']}`",
             f"- FreeCAD: {a['freecad_version']}  |  workbench: {asm['workbench']}",
             f"- instances: {len(fc_tree.flatten(asm['instances']))}"
             f"  |  joints: {len(asm['joints'])}"
             + (f"  |  sub-assemblies: "
                f"{len(asm.get('sub_assembly_files') or [])}"
                if asm.get("sub_assembly_files") else ""),
             "", "## Instances"]
    lines += instance_markdown(asm["instances"])
    usage = asm.get("part_usage") or {}
    if usage:
        lines += ["", "## Parts used",
                  "", "| part | qty | instances |", "|---|---|---|"]
        for f, u in usage.items():
            lines.append(f"| {Path(f).name} | {u['qty']} | "
                         f"{', '.join(u['used_in'])} |")
    lines += ["", "## Joints"]
    for j in asm["joints"]:
        on = ", ".join(j["connects"]) or "no instance resolved"
        where = f" *(in {j['assembly']})*" if j.get("assembly") else ""
        lines.append(f"- {j['label']}: {j['type']} on {on}{where}"
                     + (" *(suppressed)*" if j.get("suppressed") else ""))
    lines += part_markdown(a)
    lines += visibility_markdown(a)
    if asm["issues"]:
        lines += ["", "## Assembly issues"]
        lines += [f"- {i}" for i in asm["issues"]]
    return "\n".join(lines) + "\n"


def instance_markdown(nodes: list, depth: int = 0) -> list:
    """The instance tree, indented — a sub-assembly and the real parts
    under it, each with the file it is an instance of."""
    lines = []
    for i in nodes:
        pad = "  " * depth
        tgt = Path(i["target_file"]).name if i.get("target_file") else "BROKEN"
        kind = " *(sub-assembly)*" if i.get("kind") == "assembly" else ""
        lines.append(f"{pad}- {i['label']} ({i['name']}) -> {tgt}{kind}"
                     + (" **BROKEN LINK**" if i.get("broken") else "")
                     + (" **CYCLIC**" if i.get("cyclic") else ""))
        lines += instance_markdown(i.get("children", []), depth + 1)
    return lines


def visibility_markdown(a: dict) -> list:
    """What each file shows when it is opened (issue #23). Silent when
    every file opens showing its part, which is the ordinary case."""
    vis = a.get("visibility") or []
    bad = [v for v in vis if v.get("nothing_visible") or v.get("hidden")]
    if not bad:
        return ["", f"## Visibility", "",
                f"- all {len(vis)} file(s) open showing their geometry"] \
            if vis else []
    lines = ["", "## Visibility", ""]
    for v in bad:
        where = Path(v.get("file") or "").name or v.get("document") or "?"
        if v.get("nothing_visible"):
            lines.append(f"- **{where}** ({v.get('kind')}): opens with "
                         "NOTHING visible")
        else:
            lines.append(f"- {where} ({v.get('kind')}): "
                         + "; ".join(v.get("hidden") or []))
    return lines


def part_markdown(a: dict) -> list:
    lines = ["", "## Parts"]
    for part in a["parts"]:
        lines.append(f"### {Path(part['file']).name}")
        for b in part["bodies"]:
            s = b["bbox_size"]
            lines.append(
                f"- body **{b['label']}**: {s[0]:g} x {s[1]:g} x {s[2]:g} mm, "
                f"{b['solids']} solid(s), vol {b['volume_mm3']:.0f} mm3, "
                f"material: {b['material'] or 'none'}")
        for sk in part["sketches"]:
            flag = "" if sk["fully_constrained"] else "  (NOT fully constrained)"
            lines.append(f"  - sketch {sk['label']}: {sk['constraints']} "
                         f"constraints, {len(sk['dimensional'])} dimensional"
                         + flag)
        flat = part.get("flat")
        if flat:
            lines.append(f"  - sheet metal: blank {flat['blank_mm'][0]:g} x "
                         f"{flat['blank_mm'][1]:g} x {flat['thickness_mm']:g} "
                         f"mm, {len(part.get('bends', []))} bend(s)")
        for issue in part["issues"]:
            lines.append(f"  - ISSUE: {issue}")
    return lines


def main() -> None:
    argv = list(sys.argv[1:])
    extra = []
    standalone = "--no-assembly" in argv
    if standalone:
        argv.remove("--no-assembly")
    out_name = ""
    if "--out" in argv:
        i = argv.index("--out")
        out_name = argv[i + 1]
        del argv[i:i + 2]
    if "--parts" in argv:
        i = argv.index("--parts")
        extra = [str(Path(f).resolve()) for f in argv[i + 1:]]
        argv = argv[:i]
    if not argv:
        die("usage: analyse.py <model_dir> [assembly.FCStd] "
            "[--out <name>] [--no-assembly] [--parts f.FCStd ...]")
    model_dir = Path(argv[0]).resolve()
    if not model_dir.is_dir():
        die(f"not a directory: {model_dir}")
    if standalone:
        # a parts-only pack: there is no assembly sheet, and opening a large
        # assembly would drag in every part it links, not just the ones asked
        if not extra:
            die("--no-assembly needs --parts <file> ...")
        asm = Path("")
    else:
        asm = (model_dir / argv[1]) if len(argv) > 1 \
            else find_assembly(model_dir)

    REPORTS_DIR.mkdir(exist_ok=True)
    out_json = REPORTS_DIR / "analysis.json"
    # the whole path, not its name: a sub-assembly may sit in a folder of
    # the model directory, and naming only the file looked for it in the
    # wrong place (issue #45)
    run_freecad(FC_SCRIPT, str(model_dir), str(asm), str(out_json), *extra,
                timeout=1800)
    data = read_json(out_json)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    copy = REPORTS_DIR / f"analysis_{out_name or stamp}.json"
    # this run's own copy, which nothing overwrites: the manifest names it
    data["analysis_file"] = str(copy)
    write_json(copy, data)
    write_json(out_json, data)
    md = to_markdown(data)
    (REPORTS_DIR / "analysis.md").write_text(md)
    print(md)
    # THE MESSAGE NAMES THE FILE IT WROTE (issue #60): the stamped name was
    # composed again for the message, so `--out <name>` printed a path that
    # does not exist — and a drawing set copies that path into each
    # manifest's `analysis`, which is what /draw and the lock then read.
    print(f"written: {out_json} and {copy}")


if __name__ == "__main__":
    main()
