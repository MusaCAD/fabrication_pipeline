# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""What the sheet's own font can draw (issue #69).

Every string this pipeline writes to a .musa is drawn with MusaCAD's
BUILT-IN STROKE FONT: a TEXT, an MTEXT and a LEADER carry a font line
after their content, and the pipeline writes it EMPTY, which is what
asks for that font (musa_writer). A dimension's label is always drawn
with it, whatever the style says.

That font has a glyph table, and a character outside it is drawn as
NOTHING — the pen advances a full cell and moves on, so the reader sees
a gap the width of one letter. "CONCEPT <en dash> NOT FOR MANUFACTURE"
printed as "CONCEPT   NOT FOR MANUFACTURE", with both checks green: the
value check compared the text STORED in the file with the manifest, and
the stored text was right.

This module is the table, so the manifest can be checked before a sheet
is drawn and the sheet after. It is transcribed from the font's own
source — musa_cad/src/core/text/stroke_font.cpp, whose `has_glyph` is
the engine's answer to the same question — and tests/test_stroke_font.py
reads that file and asserts this table still matches it, so the two
cannot drift apart in silence.

The font draws EVERY printable ASCII character. What it does not draw
is the typography a word processor inserts on its own: the en dash, the
curly quotes, the ellipsis, the non-breaking space, the minus sign —
each of which has an ASCII spelling a drawing has always used, which is
what `INSTEAD` names.
"""

# Space, tab and the line breaks: nothing to draw, and nothing missing.
BLANK = " \t\n\r"

# Every printable ASCII character, 0x21..0x7E. The font's kFont table
# holds all of them (the digits, both cases of every letter, and the
# whole punctuation set); none is missing.
ASCII = "".join(chr(c) for c in range(0x21, 0x7F))

# The symbols the font draws besides ASCII, each with the name it is
# known by on a drawing. Transcribed from stroke_font.cpp's own tables:
# the special CAD symbols, the hole callouts (ASME Y14.5), the GD&T
# characteristics (ISO 1101) and the circled material-condition
# modifiers.
SYMBOLS = {
    0x00B0: "DEGREE SIGN (%%d)",
    0x00B1: "PLUS-MINUS SIGN (%%p)",
    0x00B5: "MICRO SIGN",
    0x00D7: "MULTIPLICATION SIGN",
    0x00D8: "LATIN CAPITAL LETTER O WITH STROKE (the diameter, as typed)",
    0x00F8: "LATIN SMALL LETTER O WITH STROKE",
    0x03A9: "GREEK CAPITAL LETTER OMEGA",
    0x03BC: "GREEK SMALL LETTER MU",
    0x2014: "EM DASH",
    0x2126: "OHM SIGN",
    0x2197: "NORTH EAST ARROW (circular runout)",
    0x21A7: "DOWNWARDS ARROW FROM BAR (depth)",
    0x2205: "EMPTY SET (the diameter, as \\U+2205 inserts it)",
    0x2220: "ANGLE (angularity)",
    0x2225: "PARALLEL TO (parallelism)",
    0x2300: "DIAMETER SIGN (%%c)",
    0x2312: "ARC (profile of a line)",
    0x2313: "SEGMENT (profile of a surface)",
    0x2316: "POSITION INDICATOR (position)",
    0x232D: "CYLINDRICITY",
    0x232F: "SYMMETRY",
    0x2330: "TOTAL RUNOUT",
    0x2332: "CONICAL TAPER",
    0x2333: "SLOPE",
    0x2334: "COUNTERBORE",
    0x2335: "COUNTERSINK",
    0x23E4: "STRAIGHTNESS",
    0x23E5: "FLATNESS",
    0x24BB: "CIRCLED LATIN CAPITAL LETTER F (free state)",
    0x24C1: "CIRCLED LATIN CAPITAL LETTER L (least material condition)",
    0x24C2: "CIRCLED LATIN CAPITAL LETTER M (maximum material condition)",
    0x24C5: "CIRCLED LATIN CAPITAL LETTER P (projected tolerance zone)",
    0x24C8: "CIRCLED LATIN CAPITAL LETTER S (regardless of feature size)",
    0x24C9: "CIRCLED LATIN CAPITAL LETTER T (tangent plane)",
    0x24CA: "CIRCLED LATIN CAPITAL LETTER U (unequally disposed profile)",
    0x25A1: "WHITE SQUARE (a square feature)",
    0x25CB: "WHITE CIRCLE (circularity)",
    0x25CE: "BULLSEYE (concentricity)",
    0x27C2: "PERPENDICULAR (perpendicularity)",
}

DRAWS = frozenset(ASCII) | frozenset(BLANK) | {chr(c) for c in SYMBOLS}

# What to write instead, for the characters a word processor or a web
# page puts in without being asked. Each is the spelling a drawing has
# always used, so none of them is a loss: the stroke font is a drafting
# font, not a typesetting one.
INSTEAD = {
    "–": "-",          # EN DASH
    "−": "-",          # MINUS SIGN
    "‐": "-",          # HYPHEN
    "‑": "-",          # NON-BREAKING HYPHEN
    "‘": "'",          # LEFT SINGLE QUOTATION MARK
    "’": "'",          # RIGHT SINGLE QUOTATION MARK
    "“": '"',          # LEFT DOUBLE QUOTATION MARK
    "”": '"',          # RIGHT DOUBLE QUOTATION MARK
    "…": "...",        # HORIZONTAL ELLIPSIS
    " ": " ",          # NO-BREAK SPACE
    " ": " ",          # NARROW NO-BREAK SPACE
    " ": " ",          # THIN SPACE
    "­": "",           # SOFT HYPHEN
    "≤": "<=",         # LESS-THAN OR EQUAL TO
    "≥": ">=",         # GREATER-THAN OR EQUAL TO
    "½": "1/2",        # VULGAR FRACTION ONE HALF
    "¼": "1/4",        # VULGAR FRACTION ONE QUARTER
    "¾": "3/4",        # VULGAR FRACTION THREE QUARTERS
    "′": "'",          # PRIME
    "″": '"',          # DOUBLE PRIME
    "•": "*",          # BULLET
    "·": ".",          # MIDDLE DOT
    "⁄": "/",          # FRACTION SLASH
}


def drawable(ch: str) -> bool:
    """Whether the stroke font has a glyph for this character."""
    return ch in DRAWS


def undrawable(text) -> list[str]:
    """Every character of `text` the font cannot draw, each once, in the
    order they first appear."""
    out: list[str] = []
    for ch in str(text):
        if ch not in DRAWS and ch not in out:
            out.append(ch)
    return out


def as_printed(text) -> str:
    """`text` as the sheet PRINTS it: a character with no glyph is drawn
    as nothing, and the pen advances past it, so what the reader sees in
    its place is a blank one letter wide."""
    return "".join(ch if ch in DRAWS else " " for ch in str(text))


def describe(ch: str) -> str:
    """A character as a person can look it up: the character itself, its
    code point, and the name the font knows it by when it has one."""
    name = SYMBOLS.get(ord(ch))
    try:
        import unicodedata
        name = name or unicodedata.name(ch)
    except (ImportError, ValueError):
        pass
    return f"{ch!r} (U+{ord(ch):04X}{', ' + name if name else ''})"


def problem(text, who: str, shown=None) -> str | None:
    """The one line to say about `text` when the font cannot draw all of
    it, naming WHO states it, each character, what to write instead, and
    what the reader would otherwise see. None when every character of it
    is drawn.

    `shown` is the string the sheet actually DRAWS, where that is not
    the string as written: the manifest spells a symbol with its control
    code (`%%c40`) and MusaCAD draws the glyph, so what has to have a
    glyph is the expanded text, while what the reader of this line has
    to find and fix is the text as they typed it."""
    drawn = text if shown is None else shown
    bad = undrawable(drawn)
    if not bad:
        return None
    parts = []
    for ch in bad:
        fix = INSTEAD.get(ch)
        parts.append(describe(ch)
                     + (f" — write {fix!r} instead" if fix is not None
                        else " — the font has no glyph for it"))
    return (f"{who}: {str(text)!r} uses "
            + "; ".join(parts)
            + f"; the sheet would print {as_printed(drawn)!r}")


def main() -> None:
    """`python3 src/stroke_font.py [text ...]` checks what it is given —
    a file's whole contents when the argument is a path (a manifest, say,
    before it is drawn), else the words themselves — and prints one line
    per character the sheet's font cannot draw. Exit 1 if any."""
    import sys
    from pathlib import Path
    args = sys.argv[1:]
    if not args:
        print(f"stroke font: {len(DRAWS) - len(BLANK)} characters — "
              "every printable ASCII character and "
              f"{len(SYMBOLS)} symbols")
        for cp, name in sorted(SYMBOLS.items()):
            print(f"  U+{cp:04X}  {chr(cp)}  {name}")
        return
    bad = 0
    for a in args:
        p = Path(a)
        text = p.read_text() if p.is_file() else a
        who = str(p) if p.is_file() else "text"
        for line_no, line in enumerate(text.splitlines() or [""], 1):
            line_who = who if not p.is_file() else f"{who}:{line_no}"
            msg = problem(line, line_who)
            if msg:
                bad += 1
                print(msg)
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
