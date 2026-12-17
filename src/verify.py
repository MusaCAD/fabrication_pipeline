# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""Stage 4b — the value check (issue #14).

What the manifest STATES must be what the sheet PRINTS. The layout engine
only guarantees that what it places does not overlap; the qa-checker reads
the PDF against the template rules. Neither compares the drawing with the
locked statement of what it is supposed to say, so a dropped tolerance or
a model coordinate printed as a dimension reached the vendor while the
report said "every number kept".

The manifest is machine-readable and so is the sheet, so this is a
comparison, not a reading:

  stated   - callout and note text, GD&T tolerances and datum letters,
             thread designations, the variants table, the title block,
             the VALUE each location dimension must measure and the
             TOLERANCE it carries with it (issue #41);
  printed  - every MTEXT / TEXT / LEADER content in the .musa, plus every
             DIM label as MusaCAD itself composes it (musa_plot
             --dump-dims, so DIMLFAC, precision and zero suppression are
             already applied and a detail view reads as it prints).

Both sides are read AS THE SHEET PRINTS THEM (issue #54): the manifest
and the pipeline spell a symbol with its control code ("%%c40", "%%p0.05")
and MusaCAD draws the glyph, so every string compared here goes through
musa_writer.substitute_text first. A DIM's label does not — it is what
MusaCAD itself composed, and a code still in it is a code the reader will
see on paper, which is a finding of its own.

Findings are of five kinds:
  missing     a stated value is nowhere on the sheet;
  changed     it is there but different (the same callout, another number);
  extra       the sheet prints a value the manifest does not account for;
  impossible  a dimension bigger than the part it dimensions — which is
              what a model coordinate printed as a dimension looks like;
  unrendered  a control code printed as its own characters in a dimension
              label — "49 %%p0.10" where the vendor should read "49
              ±0.10" (issue #54). Never waived: a code is not a value;
  unprintable a character the sheet's own font cannot draw (issue #69).
              It is drawn as NOTHING, the pen advancing a full cell, so
              an en dash in "CONCEPT – NOT FOR MANUFACTURE" printed as a
              gap and both checks passed: the text STORED in the file was
              right, and only the paper was wrong. Never waived either —
              what the reader sees is not what the manifest says.

/draw records them; /export refuses to run on any that is not waived.
"""

from __future__ import annotations

import difflib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import diagram  # noqa: E402  (needs the path above)
import musa_writer as mw  # noqa: E402
import stroke_font  # noqa: E402

TEXT_RECORDS = ("MTEXT", "TEXT", "LEADER")

# a %%-code (or a \U+ escape) still standing in text the reader sees
RAW_CODE = re.compile(r"%%[0-9a-zA-Z%]|\\[Uu]\+[0-9a-fA-F]{4}")


def row_cell(part, key, row):
    """A SIZE or REMARKS value as the given ROW prints it (issue #48).

    The same rule as draw.cell_value, which is what writes the cell: the
    value may be stated per row — {"sheet": ..., "assembly": ...} — and a
    plain string means both. Here it decides which WORDS this sheet is
    claimed to carry: claiming the assembly's remark on the part's own
    sheet reports a sheet that is right as missing it."""
    v = part.get(key)
    if isinstance(v, dict):
        v = v.get(row)
    return v

# What the pipeline itself writes that is not a manifest value: view
# captions, the date, sheet numbering, single letters (datum boxes, section
# and detail letters, variant marks), bare numbers (dimension values,
# balloons, P.NO.), and the table words.
# ...rendered like everything else, so "%%c12" is matched as the sheet
# prints it (issue #54)
FURNITURE = tuple(re.compile(mw.substitute_text(p)) for p in (
    r"^\d{2}-\d{2}-\d{2}$",                 # DD-MM-YY
    r"^SHEET \d+ OF \d+$",
    r"^SECTION [A-Z]-[A-Z]$",
    r"^DETAIL [A-Z] \(\d+:\d+\)$",
    r"^[A-Z]$",
    r"^[A-Z] \(SH \d+\)$",                   # a detail marked on another sheet
    r"^-?[\d.]+$",
    r"^(\d+\s*,\s*)+\d+$",                  # a P.NO. list in one cell
    r"^\d+ ITEMS$",
    r"^(NOTES:|BEND TABLE|TOTAL|SUB-ASSEMBLY|TYP|REF|NTS|ISOMETRIC VIEW)$",
    r"^PARTS TABLE CONTINUED FROM SHEET \d+\.$",
    r"^\d+%%d REF$",
    r"^[\d.]+%%d$",                           # a bend table ANGLE cell
    r"^R[\d.]+$",                             # a bend table IN. R cell
    r"^(UP|DOWN)$",                          # a bend table DIR cell
    r"^%%c[\d.]+$",                         # a bare diameter dim value
    r"^[\d.]+ (kg|g)$",                      # the weight, computed here
))


def _dim_tol_text(sp) -> str:
    """The tolerance a location dim states, as the sheet prints it.

    draw.dim_tol_text is the one that renders it; this module is read by
    draw, so it asks for it when it is needed rather than importing it
    at the top and making the two circular."""
    import draw
    return draw.dim_tol_text(sp)


def unescape(s: str) -> str:
    return s.replace("\\n", "\n").replace("\\\\", "\\")


def norm(s) -> str:
    """One space between words, so a value wrapped across lines still
    matches the single string the manifest states."""
    return " ".join(str(s).split())


def shown(s) -> str:
    """A string as the VENDOR reads it: control codes expanded, one space
    between words (issue #54).

    The manifest and the pipeline both spell a symbol with its code and
    MusaCAD draws the glyph, so comparing the two raw worked only
    because neither side was rendered — and a code that never got
    expanded, as a style's DIMPOST does not, matched the manifest's own
    code and passed. Rendered, the two agree when the sheet is right and
    differ when it is not."""
    return norm(mw.substitute_text(str(s)))


def printed_texts(musa_text: str) -> list[str]:
    """Every string the sheet prints, in document order. MTEXT, TEXT and
    LEADER all carry their content on the line after the record and their
    font on the one after that."""
    out = []
    lines = musa_text.splitlines()
    i = 0
    while i < len(lines):
        if lines[i].split(" ", 1)[0] in TEXT_RECORDS and i + 2 < len(lines):
            out.append(unescape(lines[i + 1]))
            i += 3
        else:
            i += 1
    return out


def fmt_value(v: float) -> str:
    """A dimension value as draw.py prints it."""
    return str(round(v)) if abs(v - round(v)) < 0.005 else f"{v:.2f}"


def _callout_claims(spec: dict) -> list[dict]:
    """Every word a sheet's leader callouts print. Shared by the part
    sheets and the ASSEMBLY sheets, which may carry them too (issue
    #64): a balloon names a part, a callout names a feature."""
    out = []
    for co in spec.get("callouts") or []:
        view = co.get("view", "front")
        for ln in (co.get("lines") or [{"text": co.get("text", "")}]):
            t = shown(ln.get("text", ""))
            if t and t != "None":
                out.append({"kind": "callout", "text": t, "where": view})
    return out


def _zone_claims(spec: dict) -> list[dict]:
    """Every word a sheet's ZONES print (issue #66). A zone takes no
    balloon and no parts row, so its LABEL is the only thing on the sheet
    that says what the region is — and a label that fell off the sheet
    could be found nowhere else."""
    out = []
    for z in spec.get("zones") or []:
        t = shown(str(z.get("label") or "")).strip()
        if t:
            out.append({"kind": "zone", "text": t,
                        "where": z.get("view", "front")})
    return out


def _locdim_claims(spec: dict) -> list[dict]:
    """The VALUE each of a sheet's location dims must measure. Shared by
    the part sheets and the assembly sheets (issue #64) — an assembly's
    feature dimensions are read exactly as a part's are, because they are
    drawn by the same code and measured from the same def points."""
    out = []
    for sp in spec.get("location_dims") or []:
        try:
            a, b = sp["a"], sp["b"]
            val = abs(b[1] - a[1]) if sp.get("orient") == "v" \
                else abs(b[0] - a[0])
        except (KeyError, IndexError, TypeError):
            continue
        # a REFERENCE dimension is stated in brackets and has to PRINT in
        # brackets (issue #37): it must still measure what the manifest
        # says, and it must not read as a requirement
        kind = "reference dim" if sp.get("ref") else "location dim"
        tol = "" if sp.get("ref") else _dim_tol_text(sp)
        post = str(sp.get("post") or "")
        if post and "<>" in post and not sp.get("ref") and not tol:
            # WHAT THE DIMENSION SAYS IT MEASURES (issue #64): a stated
            # DIMPOST — "%%c<>", "<> PCD" — is read with the value, as a
            # tolerance is. A pitch circle printed as a bare length reads
            # as a distance between two points, which is not what the
            # manifest said and not what the vendor sets up to.
            pre, _, suf = post.partition("<>")
            out.append({"kind": "posted dim",
                        "text": shown(f"{pre}{fmt_value(val)}{suf}"),
                        "value": fmt_value(val),
                        "post": [shown(x).strip()
                                 for x in (pre, suf) if x.strip()],
                        "where": sp.get("view", "front")})
            continue
        if tol:
            # a toleranced dimension is read as a WHOLE (issue #41): the
            # value alone, printed without its deviation, is a different
            # requirement — the one the vendor would hold if the
            # tolerance had been dropped on the way to the sheet
            out.append({"kind": "toleranced dim",
                        "text": shown(f"{fmt_value(val)} {tol}"),
                        "value": fmt_value(val), "tol": shown(tol),
                        "where": sp.get("view", "front")})
            continue
        out.append({"kind": kind, "text": shown(fmt_value(val)),
                    "where": sp.get("view", "front")})
    return out


def stated_values(m: dict, part: dict) -> list[dict]:
    """Every value this part's sheet is supposed to carry."""
    out = []

    def add(kind, text, where=""):
        t = shown(text)
        if t and t != "None":
            out.append({"kind": kind, "text": t, "where": where})

    out += _callout_claims(part)
    out += _zone_claims(part)
    for note in list(part.get("fab_notes") or []) + \
            list(part.get("extra_notes") or []):
        add("note", note)
    gdt = part.get("gdt") or {}
    for d in gdt.get("datums") or []:
        add("datum", d.get("label"), d.get("view", "front"))
    for f in gdt.get("frames") or []:
        add("tolerance", f.get("tol"), f.get("view", "front"))
        for ref in f.get("refs") or []:
            add("datum reference", ref, f.get("view", "front"))
    for t in part.get("threads") or []:
        add("thread", t.get("designation", ""))
    var = part.get("variants") or {}
    if var:
        add("letter dimension", var.get("letter"))
        add("variants title", var.get("title", "VARIANTS"))
        for col in var.get("columns") or []:
            add("variants column", col)
        for row in var.get("rows") or []:
            for cell in row:
                add("variants value", cell)
    for key in ("description", "drg_no", "material"):
        add("title block", part.get(key), key)
    # the part's own parts-table row prints these when it states them
    # (issue #39) — a size with a tolerance in it would otherwise read as
    # a value the sheet carries and the manifest does not
    for key in ("size", "remarks", "weight"):
        # WEIGHT may be stated too (issue #43), and a stated one carries
        # numbers — "174 g (KIT)" — so unclaimed it would read as a value
        # the sheet states and the manifest does not
        add("parts table", row_cell(part, key, "sheet"), key)
    add("title block", part.get("qty"), "qty")
    if part.get("scale"):
        add("title block", f"SCALE : {part['scale']}", "scale")
    if m.get("drawn_by"):
        add("title block", m["drawn_by"], "drawn_by")
    out += _locdim_claims(part)
    return out


def stated_assembly_values(m: dict, asm: dict, rows=None) -> list[dict]:
    """Every value the assembly sheet is supposed to carry: its own notes
    and title block, and the row each part number brings to the parts
    table. A dropped row is a part the drawing no longer orders.

    `rows` is the table as it was PLANNED — one cell dict per row, from
    draw.parts_row_cells — which is what the sheet really prints: grouping
    bought-out hardware replaces several parts' rows with one of its own,
    and a continuation sheet carries the rest. Every cell the manifest
    fills is then a stated value, material and size and remarks included,
    so a missing material reads as MISSING instead of the material reading
    as an EXTRA nobody asked for (issue #21). Without them the reading
    falls back to each part's own description and drawing number."""
    out = []

    def add(kind, text, where=""):
        t = shown(text)
        if t and t != "None":
            out.append({"kind": kind, "text": t, "where": where})

    # a balloon names a PART; a callout names a FEATURE and a location
    # dim sizes one (issue #64). Both are read exactly as a part sheet's
    # are, because they are drawn by the same code
    out += _callout_claims(asm)
    out += _zone_claims(asm)
    out += _locdim_claims(asm)
    for note in asm.get("fab_notes") or []:
        add("note", note)
    add("title block", asm.get("description"), "description")
    add("title block", asm.get("drg_no"), "drg_no")
    if asm.get("scale"):
        add("title block", f"SCALE : {asm['scale']}", "scale")
    if m.get("drawn_by"):
        add("title block", m["drawn_by"], "drawn_by")
    if rows is None:
        for part in m.get("parts") or []:
            for key in ("description", "drg_no"):
                add("parts table", part.get(key),
                    f"P.NO. {part.get('part_id')}")
        return out
    for cells in rows:
        where = f"P.NO. {cells.get('pno')}" if cells.get("pno") else \
            norm(cells.get("description"))
        for key in ("description", "drg_no", "material", "size",
                    "remarks", "weight"):
            add("parts table", cells.get(key), where)
        add("parts table qty", cells.get("qty"), where)
    return out


def _value_tokens(s: str) -> list[str]:
    return re.findall(r"-?\d+(?:\.\d+)?", s)


def _lead_value(label: str):
    """The MEASUREMENT a dim label begins with, or None.

    A label is prefix + measurement + suffix, and the suffix of a
    toleranced dimension carries numbers of its own ("3.6 +0.2/0"), so
    the value is read off the first word and not from the whole string
    (issue #41)."""
    words = str(label).split()
    toks = _value_tokens(words[0]) if words else []
    return float(toks[0]) if toks else None


def _closest(text: str, printed: list[str]):
    """The printed string most like a stated one, when it is close enough
    to be the same annotation with a different value."""
    best, score = None, 0.0
    for p in printed:
        r = difflib.SequenceMatcher(None, text, p).ratio()
        if r > score:
            best, score = p, r
    return (best, score) if score >= 0.6 else (None, score)


NUMBERED = re.compile(r"^\d+\.\s+")


def _blobs(printed: list[str]) -> tuple[str, str]:
    """The sheet's text as two running strings: in document order, and
    reversed. A value wrapped across lines is still one string in one of
    them — the notes block draws its lines bottom-up, everything else
    top-down — so a claim that survived wrapping matches exactly, without
    giving up on word ORDER the way a bag of words would."""
    return " ".join(printed), " ".join(reversed(printed))


def stated_diagram_values(spec: dict) -> list[dict]:
    """Every value a DIAGRAM sheet states (issue #63): each box's label,
    each connector's, each text panel's heading and items, each group
    frame's caption, its own notes and its own title block.

    There is no model behind such a sheet, so the manifest IS the drawing:
    a label dropped on the way to the paper could be found nowhere else,
    and the sheet itself cannot tell anybody what it was meant to say."""
    out = []

    def add(kind, text, where=""):
        t = shown(text)
        if t and t != "None":
            out.append({"kind": kind, "text": t, "where": where})

    for text in diagram.claims(spec):
        add("diagram label", text)
    for note in spec.get("fab_notes") or []:
        add("note", note)
    add("title block", spec.get("description"), "description")
    add("title block", spec.get("drg_no"), "drg_no")
    add("title block", "SCALE : NTS", "scale")
    # which sheet of its drawing this is (issue #79): one drawing may run
    # to several sheets, and a sheet printing the wrong number sends the
    # reader to a page that is not there
    of = diagram.sheet_of_pair(spec.get("sheet_of")) or (1, 1)
    add("title block", f"SHEET {of[0]} OF {of[1]}", "sheet")
    return out


def stated_render_values(spec: dict) -> list[dict]:
    """Every value a RENDER sheet states (issue #83): its title, each
    scene's caption, its notes and its title block. A picture has no
    words of its own to read back, so these are all there is."""
    import render
    out = []

    def add(kind, text, where=""):
        t = shown(text)
        if t and t != "None":
            out.append({"kind": kind, "text": t, "where": where})

    for text in render.claims(spec):
        add("render label", text)
    for note in spec.get("fab_notes") or []:
        add("note", note)
    add("title block", spec.get("description"), "description")
    add("title block", spec.get("drg_no"), "drg_no")
    add("title block", "SCALE : NTS", "scale")
    of = diagram.sheet_of_pair(spec.get("sheet_of")) or (1, 1)
    add("title block", f"SHEET {of[0]} OF {of[1]}", "sheet")
    return out


def check_render(spec: dict, musa_text: str,
                 template_texts=()) -> list[dict]:
    """Compare a render sheet with what the manifest states."""
    return check_sheet({}, {}, musa_text, (), None, template_texts,
                       claims=stated_render_values(spec))


def check_diagram(spec: dict, musa_text: str,
                  template_texts=()) -> list[dict]:
    """Compare a diagram sheet with what the manifest states. It carries
    no dimensions and no part, so there is nothing to read but its text."""
    return check_sheet({}, {}, musa_text, (), None, template_texts,
                       claims=stated_diagram_values(spec))


def check_assembly(m: dict, asm: dict, musa_text: str, dims=(), bbox=None,
                   template_texts=(), rows=None) -> list[dict]:
    """Compare the assembly sheet (or its sheets, concatenated, when the
    table runs onto a continuation) with what the manifest states."""
    return check_sheet(m, {}, musa_text, dims, bbox, template_texts,
                       claims=stated_assembly_values(m, asm, rows))


def check_sheet(m: dict, part: dict, musa_text: str, dims=(), bbox=None,
                template_texts=(), claims=None) -> list[dict]:
    """Compare one sheet with what its manifest states. `claims` overrides
    the part-sheet reading (the assembly sheet states different things)."""
    printed = [shown(t) for t in printed_texts(musa_text)]
    fwd, rev = _blobs(printed)
    labels = [norm(d.get("label", "")) for d in dims]
    # a bracketed label is a reference value (ISO 129-1, draw.REF_POST):
    # it satisfies a reference claim and nothing else, so a value given
    # for information cannot stand in for one the vendor must hold
    ref_labels = [lab for lab in labels if "(" in lab]
    plain = [lab for lab in labels if "(" not in lab]
    values = [v for lab in plain for v in _value_tokens(lab)]
    ref_values = [v for lab in ref_labels for v in _value_tokens(lab)]
    claims = stated_values(m, part) if claims is None else claims
    findings = []

    for claim in claims:
        text = claim["text"]
        if claim["kind"] == "posted dim":
            # the measurement is still the def-point distance — nothing
            # replaces the middle — so what is read here is whether what
            # the manifest composed round it got to the paper (issue #64)
            where = f" ({claim['where']} view)" if claim["where"] else ""
            want = float(claim["value"])
            same = [lab for lab in labels
                    if _lead_value(lab) is not None
                    and abs(_lead_value(lab) - want) < 0.005]
            missing = [x for x in claim["post"]
                       if not any(x in norm(lab) for lab in same)]
            if same and not missing:
                continue
            if same:
                findings.append({
                    "kind": "changed",
                    "what": f"dim {text}{where} is printed without "
                            f"{', '.join(repr(x) for x in missing)} — it "
                            "reads as a plain length, not as what the "
                            "manifest says it measures",
                    "found": norm(same[0])})
            else:
                near, _ = _closest(text, labels)
                findings.append({"kind": "changed" if near else "missing",
                                 "what": f"dim {text}{where}",
                                 "found": near or ""})
            continue
        if claim["kind"] == "toleranced dim":
            # MusaCAD composes the label as measurement + suffix, so the
            # value and its deviation are read TOGETHER: a label that
            # measures the value and prints no tolerance is the dimension
            # the manifest did not state — the one the vendor would hold
            # if the tolerance had been dropped on the way to the sheet
            # (issue #41). The value is matched as a number, as every
            # other dim claim is, so nothing here depends on how many
            # decimals the style prints.
            where = f" ({claim['where']} view)" if claim["where"] else ""
            want = float(claim["value"])
            same = [lab for lab in labels
                    if _lead_value(lab) is not None
                    and abs(_lead_value(lab) - want) < 0.005]
            if any(norm(claim["tol"]) in norm(lab) for lab in same):
                continue
            if same:
                findings.append({
                    "kind": "changed",
                    "what": f"toleranced dim {text}{where} is printed "
                            f"without its tolerance {claim['tol']} — it "
                            "reads as a size nobody has to hold to",
                    "found": norm(same[0])})
            else:
                # the WHOLE claim is what the label would look like, so a
                # dimension that carries the right deviation and the
                # wrong measurement is that dimension CHANGED, not one
                # the sheet never drew
                near, _ = _closest(text, labels)
                findings.append({"kind": "changed" if near else "missing",
                                 "what": f"toleranced dim {text}{where}",
                                 "found": near or ""})
            continue
        if claim["kind"] in ("location dim", "reference dim"):
            ref = claim["kind"] == "reference dim"
            have, mine = (ref_values, ref_labels) if ref \
                else (values, plain)
            if any(abs(float(v) - float(text)) < 0.005 for v in have):
                continue
            where = f" ({claim['where']} view)" if claim["where"] else ""
            other = ref_values if not ref else values
            if any(abs(float(v) - float(text)) < 0.005 for v in other):
                # the value is on the sheet, the other way round: a
                # reference value printed as a requirement, or a required
                # one printed in brackets
                findings.append({
                    "kind": "changed",
                    "what": f"{claim['kind']} {text}{where} is printed "
                            + ("without its brackets — it reads as a "
                               "requirement" if ref else
                               "in brackets — it reads as a reference "
                               "value, which nobody has to hold"),
                    "found": ""})
                continue
            near, _ = _closest(text, mine)
            findings.append({
                "kind": "changed" if near else "missing",
                "what": f"{claim['kind']} {text}{where}",
                "found": near or "",
            })
            continue
        if text in fwd or text in rev:
            continue
        words = set(fwd.split()) | set(rev.split())
        tokens = text.split()
        gone = [t for t in tokens if t not in words]
        what = f"{claim['kind']} {text!r}" \
            + (f" [{claim['where']}]" if claim["where"] else "")
        if gone and len(gone) < len(tokens) * 0.6:
            # most of it is there: name the part that is NOT, which is the
            # dropped tolerance or the changed number
            what += f" — the sheet is missing: {' '.join(gone)}"
            findings.append({"kind": "changed", "what": what,
                             "found": _closest(text, printed)[0] or ""})
        elif gone:
            findings.append({"kind": "missing", "what": what, "found": ""})
        else:
            # every word is on the sheet but not as this value reads: the
            # annotation it belongs to says something else
            findings.append({"kind": "changed", "what": what,
                             "found": _closest(text, printed)[0] or ""})

    # UNRENDERED — a control code still standing in a label MusaCAD
    # composed (issue #54). MusaCAD runs a TEXT, an MTEXT, a LEADER and a
    # dimension's own prefix and suffix through its code substitution and
    # a STYLE's DIMPOST through nothing (MusaCAD issue #164), so a
    # tolerance written "%%p0.10" there printed its three characters on
    # the sheet and the check passed, both sides being raw. Rendering
    # both sides catches it as a difference; this catches it by NAME,
    # and nothing waives it: "%%p" is not a value the vendor can read.
    for lab in labels:
        hit = RAW_CODE.search(lab)
        if hit:
            findings.append({
                "kind": "unrendered", "waivable": False,
                "what": f"the dimension {lab!r} prints the control code "
                        f"{hit.group(0)!r} as its own characters — the "
                        f"reader sees {lab!r} where "
                        f"{shown(lab)!r} is meant",
                "found": ""})

    # UNPRINTABLE — a character the sheet's own font has no glyph for
    # (issue #69). It is drawn as nothing at all, so the words reach the
    # file intact and the paper is missing a letter: an en dash, a curly
    # quote, an ellipsis — the typography a word processor inserts on its
    # own, each with an ASCII spelling a drawing has always used.
    # Both sides are read: what the manifest STATES, so the fault is
    # named where it can be fixed, and what the sheet PRINTS, which is
    # the template's own words and everything the engine composed. A DIM
    # label is read too — its DIMPOST is the manifest's own text.
    seen = set()
    for who, texts in (("the manifest's", [c["text"] for c in claims]),
                       ("the sheet's", printed + labels)):
        for text in texts:
            for ch in stroke_font.undrawable(text):
                if (text, ch) in seen:
                    continue
                seen.add((text, ch))
                fix = stroke_font.INSTEAD.get(ch)
                findings.append({
                    "kind": "unprintable", "waivable": False,
                    "what": f"{who} {norm(text)!r} uses "
                            f"{stroke_font.describe(ch)}, which the "
                            "sheet's font draws as nothing"
                            + (f" — write {fix!r} instead" if fix is not None
                               else ""),
                    # NOT normalised: the gap is the whole point, and
                    # one space between words would hide it
                    "found": stroke_font.as_printed(text)})

    # EXTRA — a printed VALUE the manifest does not account for. Text with
    # no digits in it cannot be a wrong value, and the pipeline's own
    # furniture is known, so what is left is a number the drawing states
    # and the manifest does not.
    tpl = {shown(t) for t in template_texts}
    for p in printed:
        bare = NUMBERED.sub("", p)          # the notes' own numbering
        if not bare or not re.search(r"\d", bare):
            continue
        if any(bare in t or t in bare for t in tpl):
            continue
        if any(bare in c["text"] or c["text"] in bare for c in claims):
            continue
        if any(r.match(bare) for r in FURNITURE):
            continue
        findings.append({"kind": "extra", "what": f"printed {bare!r}",
                         "found": ""})

    # IMPOSSIBLE — a dimension longer than the part can be. This is what a
    # model coordinate printed as a dimension looks like: a 906 mm value on
    # a 40 mm disc.
    if bbox:
        longest = max(bbox) * 1.02 + 0.5
        # A FLAT PATTERN is legitimately bigger than the part it folds into:
        # the blank is the cutting size and has to be dimensioned. The wall
        # rail folds to 295 mm from a 339.8 mm blank, and reading that 339.8
        # against the folded bbox called the cutting size impossible.
        blank = (part.get("flat_pattern") or {}).get("blank_mm") or ()
        if blank:
            longest = max(longest, max(blank) * 1.02 + 0.5)
        for d in dims:
            val = max((float(v) for v in _value_tokens(str(d.get("label")))),
                      default=0.0)
            if val > longest:
                findings.append({
                    "kind": "impossible",
                    "what": f"dimension {norm(d.get('label'))} is bigger "
                            f"than the part ({max(bbox):g} mm) — a model "
                            "coordinate printed as a dimension?",
                    "found": "",
                })
    return findings


def waived(findings: list[dict], waivers) -> tuple[list, list]:
    """(live, waived): a waiver is an explicit string in the manifest that
    appears in the finding, named and reasoned like every other waiver
    here.

    A finding that carries `waivable: False` is never waived, whatever
    the manifest names: a leader hidden under the pictorial is not
    printed at all, and no reason makes the vendor see it (issue #30).

    The waiver is read AS THE SHEET PRINTS IT, like everything else here
    (issue #54), so a manifest that names the value in the pipeline's own
    spelling — `%%c30 f7` — still waives the finding now that the finding
    carries the glyph."""
    live, done = [], []
    for f in findings:
        text = f"{f['kind']} {f['what']} {f.get('found', '')}"
        if f.get("waivable") is False:
            live.append(f)
        elif any(str(w) and shown(w) in text for w in (waivers or [])):
            done.append(f)
        else:
            live.append(f)
    return live, done


def report(findings: list[dict]) -> list[str]:
    """One line per finding, for the /draw log and the /export failure."""
    out = []
    for f in findings:
        line = f"{f['kind'].upper()}: {f['what']}"
        if f.get("found"):
            line += f" — the sheet prints {f['found']!r}"
        out.append(line)
    return out
