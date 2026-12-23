<p align="center"><b>fabrication_pipeline</b></p>

# Fabrication Pipeline

A repeatable, headless pipeline that takes **FreeCAD** assembly/part models,
analyses and validates them, and produces print-ready, vendor-complete
**Fabrication drawings (PDF)** on the project's own title-block template using the
[MusaCAD](https://github.com/MusaCAD/MusaCAD) native `.musa` format and its
real plot pipeline.

Built for and driven by [Claude Code](https://claude.com/claude-code): the
pipeline stages are exposed as slash commands with an interactive,
decision-by-decision finalisation step.

## Pipeline

```
/analyse <model_dir>   headless FreeCAD extraction -> reports/analysis.json
                       (including what each file SHOWS when it is opened)
         [<assembly.FCStd>] any assembly document, a sub-assembly included
         [--out <name>]    name this run's own copy of the analysis
/judge                 fabrication-readiness verdict (report-only)
        ⏸ user approval
/finalise              conversational elicitation -> locked manifests/manifest.json
/draw                  HLR views + sections + GD&T + dims -> output/musa/*.musa
                       (+ the value check and the layout check)
/export                plot each sheet on its paper + print set -> output/pdf/
/pipeline <model_dir>  all stages, pausing after /judge
```

Subagents: `model-analyst` (FreeCAD interrogation), `draftsman` (.musa
composition), `qa-checker` (18-point output verification, render-and-inspect; an
assembly sheet is checked as the kind it is, isometric or an
orthographic general arrangement).

## What the drawings contain

Sheets are A4 portrait unless one says otherwise: a part entry or the
assembly sheet may state `"paper": "A3L"`, drawn on that paper's title
block (`"templates": {"A3L": "/abs/path.musa"}`, made from the A4 one with
`tools/widen_template.py`). One set may mix them — an A3-landscape
assembly sheet among A4 part sheets — with the title block the same
printed size on every sheet and all the extra paper going to the drawing.
On a widened sheet the revision table and the title block keep their A4
width and travel with the right edge, each closed on its new left-hand
side, and the band they leave — 221 mm over the full height on A3
landscape — is drawing area: the views, the parts rows and the balloon
columns stay in the band between them, and a notes block, a table or a
detail that the band cannot hold goes there instead of failing the sheet.


- Per part: front view + full section (or an agreed alternative view),
  true-value dimensions (geometry authored full-size; the template is scaled
  uniformly — paper size and aspect ratio are never touched), feature
  location dims (pitch / edge references / TYP), reference dimensions
  for a size other dimensions already fix — printed in brackets, as
  ISO 129-1 asks, and held by nothing — depth-annotated fit
  callouts (e.g. `3 X Ø4 H7 (REAM) THRU`), enlarged detail views (a
  circled region of a view redrawn at its own scale, dimensioned in true
  millimetres, drawing the hidden edges its parent draws and no others,
  and taking over the dimensioning of the features it enlarges so
  nothing is sized twice), ISO 6410 thread convention
  (models carry the real helix; views project the thread blank via
  `project_feature` and draw the root line; a tapped hole is drawn from
  its tap drill out to the major diameter, with the thread-end line and a
  three-quarter arc in the end view, its thread-end line where the thread
  really stops; on an assembly sheet a modelled thread — a fastener
  library's screw, a supplier's stud — is found by its geometry and drawn
  as its blank, which is what ISO 6410-3 draws and what keeps the view
  from taking minutes; a flat, a groove, a slot or a cross hole in the
  thread is kept, the blank being built as the part's own cross-section
  to the thread's diameter, and a thread that still has to be drawn as
  modelled leaves its helix out of the hidden lines, which the layout
  check reads back as hidden lines that print solid), tabulated drawings (one sheet for a
  family that differs in one size: a letter dimension and a table of
  variants), GD&T datum flags — on a face,
  or on a feature of size, where the triangle goes on that feature's own
  size callout even when the views show it only edge-on, as a turned part
  does — and feature control frames (flatness, position, perpendicularity,
  coaxiality, circular runout, symmetry), including frames on a plane face, leadered
  to the nearest edge-on line of that face and never across the section
  hatch. On a face with gaps in it (pads, feet, lands either side of a
  slot), the datum triangle and the frame's arrow meet the face where
  the view draws it, never in a gap between two parts of it. A datum triangle is set back along its own leader far enough to
  clear the callout's text, so no glyph is ever covered. Where one view holds two features of the same size, the datum or
  frame says which it means (`bore_r35.75@tail`, naming a callout's `id`,
  or `@x280`, its coordinate in the view); a frame is drawn only when it
  touches its own size callout or carries a leader to it, and the sheet
  fails loudly otherwise. A feature of size may be a WIDTH as well as a
  radius — a plate's thickness, a slot's width (`slot_w6.35`) — whose
  datum is the median plane between its two faces, so the triangle
  stands in line with that width's own dimension line and the frame
  hangs on the same dimension. Where there is no room to hang it, the
  frame stands in line with the dimension line, with a leader to it. A dimension may carry its own
  TOLERANCE on the dimension line — `+0.2/0` or `%%p0.05`, on a stated
  location dim or on a view's automatic overall dimensions — instead of
  in a note away from the extension lines that show what is measured;
  what stands in front of it is still the measured distance and nothing
  else. ANSI31 section hatch, fabrication notes, a shaded
  isometric pictorial, and a fully populated RES title block (scale, rev,
  weight computed from the model — or stated, for a sheet that draws one
  representative of a family — parts row).
- Per assembly: NTS isometric HLR wireframe (or an orthographic view with
  a section, hatched part by part so neighbours can be told apart — a cut
  area too small to hold a line of its own pattern is hatched closer, or
  filled solid below the pitch where hatch stops reading as hatch, so no
  cut ever prints as a bare outline and reads as a hole — and
  leaving shafts, screws and pins uncut — each of them drawn with its own
  outline wherever the plane passes, however far from the plane's own
  point it lies, and with a part the table lists but no view draws any
  ink of its own for reported rather than ballooned on a neighbour's
  edge), enlarged detail views — hatched
  the same way as the section they come from, so a part reads the same in
  both, and with each letter beside its own circle — one
  circled balloon per part number across the whole sheet — in two columns,
  one each side of the view, when one cannot hold them all OR when two
  columns simply read better, which on a long slender article drawn across
  the sheet saves the far end's leaders running its whole length; in the
  view its own leader can reach without crossing another; ordered as ONE
  fan whatever views the column serves, so a detail's balloons and the
  section's below them cannot cross, sent to the other column when their
  own cannot carry them without crossing — a fan is ordered within its
  own column, so leaders that still cross after it has been settled mean
  the rows that column can offer and the order its arrows must be seen in
  disagree, and the side is the only lever left — and kept clear of the
  sheet's own captions and letters as they are kept clear of the sight
  arrows, by the MILLIMETRE the layout check measures and not merely out
  of their ink, with a letter and its own sight arrow read as one mark;
  and on the
  continuation sheet with the detail that shows the part when the
  manifest puts that detail there — overall dimensions on the view the
  manifest names and the side of it it names, so they need not stand in
  the balloon fan's path, a parts table
  that can be grouped by sub-assembly with quantities per group and in
  total — with SIZE and REMARKS stated per part, which for a bought-out
  item is the only place the vendor learns how it is made, and which may
  differ between the part's own sheet and the assembly table, because the
  two rows are read by different people, and with the WEIGHT cell
  stated the same way where the computed mass is one member of a kit —
  and build notes. Sub-assemblies are followed to the real parts at
  any depth, so the table counts each part across every sub-assembly that
  uses it and the balloons find it. Every quantity comes from the model's
  own usage count, once: one row per part number, a heading row stating
  the sub-assembly's own quantity, and a part shared between
  sub-assemblies listed once in a common section rather than counted in
  each. A table too long for the sheet groups
  bought-out hardware by kind, then continues on a second sheet — and says
  which fallback it used. Bought-out items (`"sheet": false` in the manifest)
  take a P.NO. row and a balloon but no sheet of their own.
- Models are checked for what they SHOW, not only for what they contain:
  a part file whose bodies (or the tip features they end on) are hidden,
  or an assembly whose links are, opens with an empty 3D view however
  complete the geometry is. /analyse reports it per file and /judge fails
  a file that shows nothing.
- A collision-driven layout engine places every annotation (dimension text
  modelled to MusaCAD's exact rendering geometry, line bands, extension
  corridors, leaders, frames, notes) with auto-nudge and a hard
  zero-overlap gate: a sheet that cannot be laid out cleanly fails loudly.
  A leader meets its feature at an angle, never lies on the outline it
  points at, never crosses another leader, and never runs through a
  label that names something else; when the manifest's order would
  make two cross, the callouts are re-composed in the order their arrows
  are seen in from the column they share. A size callout whose stated
  arrow point leaves no clean route is tried again on the same feature's
  other points — the far end of the drawn edge, or the silhouette line on
  the other side of the same circle — before any crossing is accepted,
  and because the overall dimensions are placed after the callouts, the
  sheet is composed again with the dimensions the first pass found, and
  again with the callouts kept off the ink of their own view — a
  diameter anchored on the far edge of a cylinder crosses the outline,
  the centre line and every hidden line on its way out, where the near
  end of the same edge crosses nothing. Every combination of the two is
  drawn and the sheet the layout check likes best is the one kept. A balloon
  fan passes over the knee rows whose leaders would meet a sight arrow or
  disappear under the pictorial, and says so when the column is too short
  to; its arrows land on ink that is their own part's and no other's, or
  on a dot inside that part's own cut area (ISO 6433) — on the middle of
  its wall, however thin the wall and however it runs — and a balloon with
  neither is reported rather than pointed at the part's axis; one a local
  section was meant to cut, but whose plane misses it, is reported with
  that section's depth as the lever. A leader
  also keeps a reading gap — a millimetre of printed paper — from any
  label that names something else, a cutting plane's letter counted
  together with the sight arrow beside it; and two labels sharing a line
  need the wider gap two callouts need to read apart, because along a
  line the eye runs from one to the next and a diameter beside a THRU
  prints as one callout naming a bore the part does not have. The
  callout ladder keeps that gap at every rung and so does the diameter
  leader's own fallback, which drops a stranger into somebody else's
  column; a label on another's line is drawn only as a last resort —
  a callout the vendor never sees is worse than one that is hard to
  read — and is then named with its neighbour and what can be done
  about it.
- A part no view shows — a screw inside a plug and behind the cut plane, a
  pin in a boss, a fastener at an angle the section's one plane misses —
  is cut WHERE IT IS: a local (broken-out) section through a region of the
  front view, drawn in place inside a freehand boundary and hatched like
  the section, with the view's own ink in that region taken away because
  the material in front of the plane is. The part is then drawn, and takes
  an ordinary balloon. When no cut can reach it, the sheet names the part
  and what can be done about it, or the manifest answers that nothing
  will: the part keeps its parts-table row, reading "NOT SHOWN, SEE NOTE",
  and the sheet carries the note.
- A SUB-ASSEMBLY can be drawn on its own: `/analyse <dir>
  <sub_assembly.FCStd>` reads any assembly document as the top one. Each
  analysis run keeps an immutable copy of itself and each manifest records
  which one it was made from, so a set's drawings redraw against their own
  models.
- A whole DRAWING SET comes out of ONE manifest: `sub_assembly_sheets`
  lists the further assembly sheets, each naming the document it draws,
  the analysis written for that document (a sub-assembly's cut plane and
  scale are read from its own bbox) and its own drawing number, scale,
  paper, section, details and balloons. The same builder draws them all,
  so each sheet of the set gets every rule a single assembly sheet has,
  and each lists and balloons only the parts its own document uses. The
  GENERAL ARRANGEMENT can then be listed and ballooned by SUB-ASSEMBLY
  (`items: "sub_assembly"`): one row and one balloon per sub-assembly,
  carrying its item number, its quantity and the drawing number of its
  own sheet, with no rows for its parts — they are listed there. The
  view's ink is collapsed per item first, so a balloon's arrow lands on
  ink that is that sub-assembly's and no other's. Each sheet of the set
  carries a shaded pictorial of the document IT draws, rendered from that
  document, so a sub-assembly's sheet shows the sub-assembly and not the
  whole article.
- The pipeline's own furniture keeps off the drawing's own marks: the
  cutting plane's sight arrows and letters are reserved — by running the
  plane's own drawing code against a probe layout — before the shaded
  pictorial and the detail islands are placed, so neither the opaque
  stamp nor an enlargement circle lands on the letter that says where the
  section is cut. The layout check reads both back off the finished
  sheet, and a label under the stamp can never be waived.
- Nothing is drawn over the furniture, and nothing overflows its cell.
  The view group is clamped hard to the parts table's top edge — a sheet
  with no room fails naming the table and the levers rather than drawing
  the section over the rows — the layout check reads any ink but the
  pipeline's own inside the parts table, the title block or the revision
  table — the DIMENSIONS included, which draw no line record of their own
  and so were read by nothing — and it measures every table cell's
  printed ink against its own column. A cell wraps harder before it gives up, then refuses; /export
  will not plot a sheet drawn with something the engine could not place.
- A DIAGRAM sheet explains a system rather than a part, and has no model
  behind it: labelled boxes on a simple grid or a left-to-right flow,
  arrows between them, numbered or bulleted text panels in a named region
  of the sheet, and an optional group frame with a caption. It takes the
  project's own title block and the paper it asks for, goes through the
  same layout engine and the same zero-overlap rule, and is read by both
  checks — the value check confirming every stated label prints, the
  layout check reading how it came out. It has no scale, so SCALE reads
  NTS. A diagram that does not fit fails naming what did not fit, in
  millimetres, rather than drawing over the title block.
- The grid keeps a clear margin from the drawing area's edge, which is
  the sheet's own border: a box drawn flush with it merges with the
  frame and loses the side it is drawn with. Where a group frames a
  block in the first or last column (or the top or bottom row), the room
  for its frame and caption comes off the area before the grid is laid
  out and the gaps pay for it. The layout check reads it back off the
  finished sheet as `ink-on-border`.
- An INTERCONNECTION diagram says which TERMINAL talks to which. A box
  carries its own connectors — a reference designation, a side, its ways
  and the name of every way used — drawn on its outline with the names
  reading inside the unit, and a wire runs from one named terminal to
  another. Each leaves square to its own unit and each that has to jog
  takes a lane of its own, since two wires drawn over each other cannot
  be followed at all; a dot marks where wires JOIN and nowhere else, and
  a wire run across a unit fails the sheet naming it.
- Every line carries the SIGNAL TYPE it is: a line style and a printed
  weight per signal, explained by a legend on the sheet. A style nobody
  can decode says nothing, so a sheet that draws two or more of them and
  states no legend is refused at the lock — unless it says so outright.
  A line drawn across a box, wire or connector, is a fault naming it: it
  reads as a connection to that box.
- A diagram is drawn with the STANDARD GRAPHICAL SYMBOLS, each to the
  figure of IS 12032 — the Indian adoption of IEC 617, where the symbol
  number is the same in both — and each cited by that number in the
  code. A symbol is an item of the sheet like a box: it takes a cell of
  the same grid, carries its reference designation (IEC 81346-2) and its
  value, claims its own ink, and names its connection points, so a wire
  ends on the terminal rather than near it. There is no crosspoint or
  switching-matrix symbol in the standard, so a switching matrix is
  drawn as the crossbar selector (09-04-11 / 09-04-12) and the
  arrangement is documented as the designer's own.

### A half section

A symmetric article is drawn with half its section cut and the other half
left as the outside elevation — the inside and the outside in one view.
A part sheet's `section`, and an assembly sheet's, takes `half`:

```json
"section": {"enabled": true, "projection": "below", "half": "right"}
```

`left`, `right`, `top` or `bottom`, naming the half of the SECTION VIEW
that is cut. It is the same cut the full section makes, kept on one side
of the article's symmetry plane, so the two halves come from one solid
and cannot disagree about where the part ends; the hatch stops at the
split and, on an assembly, each part still keeps its own cut area and an
uncut part (`not_sectioned`) stays whole. The halves are divided by a
thin chain centre line — the outline the projection draws there is taken
off the sheet, since the cut piece really does have a face at the
symmetry plane and a solid line there reads as an edge the part does not
have. The cutting plane on the parent view runs half way across it, to
the centre line, with one sight arrow and one letter (ASME Y14.3 / ISO
128-50). The lock refuses a half that is not one of the four, or a half
asked for where there is no section.
`samples/sample_half_section.py` builds a real model, runs the real
projections and draws a complete one (it needs FreeCAD).

### Faces the projection cannot convert

Every view is drawn from the model with its surfaces converted to
B-splines. OpenCASCADE refuses a few faces: the rounded bend of a swept
hook-up wire can be a torus face whose parameter range comes out one
rounding past a whole turn, and the whole view used to fail with
`Convert_TorusToBSplineSurface`. A shape that converts is drawn exactly
as before. A part that does not is taken apart face by face. Faces that
convert are converted. A refused face that covers its whole parameter
range (a pipe bend, a fillet) is rebuilt over exactly one turn and
converted. Any other refused face is drawn from its exact surface.
Nothing is left out of the view. /draw names each such face as a
`projection: warning:` and records it in `sheets.json`
(`projection_warnings`). These are warnings, not faults: the view is
complete. `samples/sample_swept_wires.py` draws a general arrangement
with such a wire (it needs FreeCAD).

### A region that is not a part

Some of what a drawing has to show is nobody's part: a keep-out envelope,
a clamping or contact zone on a face, the space an adjacent item takes.
ISO 128-2 draws such a region in a long-dashed double-dashed (phantom)
outline, and it carries no balloon, no parts-table row and no hatch —
there is nothing to number, nothing to order and nothing to cut. A part
sheet and an assembly sheet (and every `sub_assembly_sheets` entry) take
`zones`:

```json
"zones": [
  {"view": "front", "shape": "annulus", "center": [0, 0],
   "r": 26, "r2": 40, "label": "GASKET FACE"},
  {"view": "front", "shape": "cylinder", "center": [0, 0], "r": 74,
   "axis": "sight", "label": "KEEP CLEAR"},
  {"view": "section", "shape": "cylinder", "center": [0, 0], "r": 46,
   "axis": "v", "from": 1, "to": 11, "label": "SPANNER CLEARANCE"},
  {"view": "section", "shape": "rect", "a": [-62, -20.5], "b": [62, -15],
   "label": "CLAMP ZONE - DO NOT MACHINE"}
]
```

Each is stated in its view's own coordinates, like every other
annotation, on any view that sheet draws (`front`, `section`,
`detail:<label>`, `local:<label>`). The shapes are `circle`, `annulus`,
`rect` and `cylinder`; a cylinder states the `axis` it runs along —
`sight` (a circle, which is what its silhouette is from that direction),
`h` or `v` with a `from`/`to` span (its silhouette rectangle). A ring is
drawn where a ring is seen: an annulus in a side view would be a
misdrawing, not a feature.

The outline is handed on as the drawing's own ink, so leaders,
dimensions and balloons keep off a region that is not theirs, and the
label stands beside its own outline — over the view, clear of its ink,
when there is nothing free beside it, and tied back by a thin line when
it has to stand far off. A zone whose outline reaches into another view
is a fault naming it: it belongs to one view, and over the next one it
reads as a feature of that one. A local (broken-out) section is drawn in
place inside the front view, so a zone inside its boundary may be stated
on either view; only one whose outline crosses the boundary is refused
(`samples/sample_local_zones.py`). The value check claims every label (a
zone takes no row and no balloon, so the label is the only thing on the
sheet that says what the region is), and the lock asks for a view this
sheet draws, a shape the engine knows and the numbers that shape needs.

MusaCAD's own linetype enum holds Continuous, Dashed, Center and Hidden
and nothing else, so PHANTOM is a linetype the sheet LOADS (an `LTYPEDEF`
record, v40), authored in printed millimetres so it reads the same at
every sheet scale. A sheet with no zones loads none and is the v14 file
it has always been, byte for byte. `samples/sample_zones.py` draws four
of them on a real assembly sheet.

A callout to something INSIDE a zone may cross that zone's outline on its
way out, as squarely as a knee allows; another zone in the way is still
avoided. A zone's label keeps off the dimension and extension lines, and
a line tying a far label back meets the outline at an angle.
`samples/sample_zone_leaders.py` draws five callouts out of three zones.

### Callouts and feature dimensions on an assembly sheet

A balloon names a part. To name or size a FEATURE, an assembly sheet (and
every `sub_assembly_sheets` entry) takes `callouts` and `location_dims`
of its own, keyed to the views its balloons already name — `front`,
`section`, `detail:<label>`, `local:<label>`:

```json
"callouts": [{"view": "section", "at": [-60, -8], "text": "GASKET FACE"}],
"location_dims": [
  {"view": "front", "orient": "h", "a": [-48, 0], "b": [48, 0],
   "side": "top", "post": "%%c<> PCD"},
  {"view": "detail:B", "orient": "v", "a": [48, -4.5], "b": [48, 4.5],
   "side": "right", "post": "%%c<>"}
]
```

They go through the part sheets' own machinery, so every leader rule
applies unchanged, and the balloon fan keeps off their leaders as it
keeps off the cutting plane's sight arrows. A dim on a detail is written
in the parent view's true millimetres and reads true there.

`"post"` is the DIMPOST the measurement is composed into — `"<>"` is
where the value goes — so a pitch circle is dimensioned *as* a pitch
circle while the value is still the distance between the def points and
nothing else. Reference brackets and a tolerance compose into it. The
value check reads the post together with the value: a pitch circle
printed as a bare length is reported. `samples/sample_assembly.py` draws
and plots a complete one.

Callouts and balloons use the room all round the views. Where the plain
arrangement reads badly the sheet is drawn in others — a callout on the
side nearest its target, a detail's balloons beside the detail, the
plan's balloons on one side and the section's on the other — and the one
that reads best is kept. `"side": "left"` (or `right`, `top`, `bottom`)
on a callout settles it. A callout on a detail states its `at` in the
parent view's millimetres, like the detail's centre; one written in the
detail's own enlarged frame, as older manifests do, is still read that
way. `samples/sample_assembly_room.py` draws six callouts, seven balloons
and three zones on an A3 sheet.

### A diagram sheet

A manifest states them in `diagram_sheets`, and a manifest of nothing but
diagrams needs no analysis and no model at all:

```json
"diagram_sheets": [{
  "kind": "diagram",
  "drg_no": "RES-XX-SCH-01",
  "description": "FILTRATION SKID\nSCHEMATIC",
  "paper": "A3L",
  "blocks": [
    {"id": "supply", "at": [0, 0], "label": ["RAW WATER", "SUPPLY"]},
    {"id": "pump",   "flow": 2,    "label": ["FEED PUMP", "1.5 kW"]}
  ],
  "connectors": [
    {"from": "supply", "to": "pump", "label": "DN50", "arrow": "one"}
  ],
  "groups": [{"blocks": ["pump"], "caption": "SKID FRAME"}],
  "panels": [{"at": "right", "heading": "COMMISSIONING SEQUENCE",
              "ordered": true, "items": ["CLOSE ALL DRAIN VALVES."]}],
  "fab_notes": ["ALL PIPEWORK SCH 40 UNLESS NOTED."]
}]
```

A block states `at` ([row, col]) or `flow` (a place in a left-to-right
row) or neither, and then takes the next free cell. Every plain box is
one size, so the grid states no hierarchy nobody asked for; each column
is as wide as its widest item and each row as tall as its tallest, so a
unit with connectors widens its own column and row and nothing else. A connector's
`arrow` is `one`, `two` or `none` and its `route` is `auto`, `hv` or
`vh`; boxes in one row or column are joined straight, anything else takes
one elbow, so every leg is horizontal or vertical and two arrows crossing
is visible as a crossing. A panel's `at` is `right`, `left`, `top` or
`bottom`; its words wrap to the band and step down in size before the
sheet gives up, never below the legibility floor. A table or the legend
beside the diagram gets a band as wide as it needs (up to 60 % of the
drawing area), one above or below as tall as it needs, and panels that
share a band share it by what each needs. `samples/sample_diagram.py`
draws and plots a complete one.

One drawing may run to several diagram sheets — an overview and the
sheets it points to, an interconnection diagram on two — under one
`drg_no`, each stating `"sheet_of": [i, n]`. The title block then reads
SHEET i OF n, /export writes `<DRG>_SH<i>.pdf` for each sheet and merges
them into `<DRG>.pdf` in sheet order, and the lock refuses the shared
number unless every sheet of it states which sheet it is, all agree on
n and each sheet from 1 to n is drawn once. `samples/sample_multisheet.py`
locks, draws and exports a four-sheet one.

### Units, terminals and pin-to-pin wires

```json
"blocks": [
  {"id": "logger", "at": [0, 2], "label": ["DATA LOGGER", "-A1"],
   "ports": [{"ref": "-X1", "side": "left", "ways": 14,
              "terminals": ["1", "2", "3", "4", "5", "6", "7",
                            "8", "9", "10", "11", "12", "13", "14"]}]}
],
"wires": [
  {"from": "box.-X3.1", "to": "logger.-X1.1", "label": "CH1+"},
  {"from": "box.-X4.3", "to": "logger.-X1.14", "label": "SCN"}
]
```

A connector's `side` is `left`, `right`, `top` or `bottom`; one that
states only `terminals` has that many ways, and one with more `ways` than
names still draws them all. A wire's end is
`"<block>.<connector>.<terminal>"`, or anything a connector may name — a
block, a symbol, a symbol's own connection point — so an earth or a
screen is reached the same way.

The connector is drawn on the unit's outline, its designation beside it
and each way's name inside the unit. A terminal is a POINT on that
outline and the wire leaves it square to its own unit, so every leg is
horizontal or vertical and a crossing reads as a crossing. Facing
terminals are joined through a lane between them, and each wire that has
to jog gets a lane of its own — one lane for a bundle draws their legs on
top of each other, which cannot be followed at all. A dot marks where
wires JOIN (IS 12032 / IEC 617 03-02-01); wires that merely cross carry
none, which is what makes a crossing readable. A unit is as big as its
connectors need, while every box without them keeps the uniform size.
`samples/sample_interconnect.py` draws three units, five connectors,
thirty terminals and twelve wires on A3 landscape.

A wire that ends on a symbol's connection point leaves it square to the
symbol and gets a lane of its own like any other; a wire whose planned
route runs across a unit, through a word, along another wire or over
another wire's terminal is taken another way, and one that cannot be is
named. The layout check fails a sheet with a wire drawn along another,
a wire through any word, a wire across a unit it does not end on, or
one word over another. `samples/sample_wire_lanes.py` draws five wires
to an 11 x 3 matrix's rows and passes both checks.

Two conductors never share a corner, where they would read as joined
(`wire-corner-on-wire`), and a word a line merely rests on fails as one
it strikes does. A group's frame is drawn in a line pattern of its own
that no signal type can take, and each of its edges moves in or out to
stay clear of the wires beside it; one with nowhere to go is named.
`samples/sample_group_frames.py` draws two framed units with six control
wires in the lane between them.

### Signal types and the legend

```json
"signal_types": [
  {"id": "hv",   "name": "HV MEASUREMENT, 1 kV", "style": "continuous",
   "weight": 0.6},
  {"id": "ctrl", "name": "CONTROL", "style": "dashed", "weight": 0.35},
  {"id": "pe",   "name": "PROTECTIVE EARTH", "style": "dotted",
   "weight": 0.5}
],
"diagram_sheets": [{
  "legend": {"at": "right", "heading": "SIGNAL TYPES"},
  "connectors": [{"from": "stack", "to": "divider", "signal": "hv"}],
  "wires": [{"from": "box.-X4.3", "to": "logger.-X1.14", "signal": "pe"}]
}]
```

`signal_types` is stated once at the top of the manifest and inherited by
every diagram sheet, or on a sheet that differs. `style` is
`continuous`, `dashed`, `dash_dot`, `short_dashed`, `dotted` or
`dash_dot_dot`; `weight` is the printed width in millimetres (0.25 by
default). The first four are MusaCAD's own line types, the rest are
loaded into the sheet and authored in printed millimetres, so a style
reads the same at any sheet scale. A connector or a wire that names no
signal is drawn exactly as it was before.

The `legend` is a panel like the others, showing a short sample of each
line in its own style and weight beside its name. A sheet that draws two
or more signal types and states no legend is refused at the lock —
`"legend": false` is how a set whose conventions live on another sheet
says so. The value check reads the heading and every signal name back
off the plotted file. `samples/sample_signals.py` draws and plots a
complete one.

### Tables on a diagram sheet

```json
"diagram_sheets": [{
  "tables": [
    {"at": "right", "heading": "-X1 PIN-OUT (14 WAY)",
     "columns": ["WAY", "SIGNAL", {"name": "DESCRIPTION", "max": 44.0}],
     "rows": [["1", "CH1+", "CELL 1 HIGH SIDE, SCREENED PAIR"],
              ["2", "CH1-", "CELL 1 RETURN"]]},
    {"at": "bottom", "heading": "SEQUENCE OF OPERATION",
     "columns": ["STEP", "PHASE", "-K1", "-K2", "INDICATION"],
     "rows": [["1", "IDLE", "0", "0", "WHITE"]]}
  ]
}]
```

A connector pin-out, a sequence of operation or a schedule of terminal
assignments is the same few fields over and over, and reads far better
as a table than as a panel's list. A table claims a band in the region
it names (`right`, `left`, `top`, `bottom`) and stacks with whatever
shares it, like a panel or the legend. Each column is as wide as its own
content needs; a column stated as `{name, max}` is capped at that
printed width and its cells wrap inside it, which keeps a description
column from stretching the whole table. The text steps down to the
legibility floor for the height as well as the width, and a table that
still does not fit fails the sheet naming the room it needed in
millimetres.

The value check claims the heading, every column name and every cell;
the layout check reads each cell's printed ink back against its own
column and reports `table-cell-overflows-column`. The lock asks for a
region it knows, a named column with a sane `max`, rows under the
header, and every row the same length as the columns.
`samples/sample_tables.py` draws a 14-way pin-out and an 8-step state
table on A3 landscape.

### Flow-chart shapes

```json
"diagram_sheets": [{
  "flow": "down",
  "blocks": [
    {"id": "start", "shape": "terminator", "label": ["GOODS RECEIVED"]},
    {"id": "docs",  "shape": "io", "step": "1",
     "label": ["READ DELIVERY NOTE"]},
    {"id": "judge", "shape": "decision", "step": "5",
     "label": ["WITHIN TOLERANCE?"]}
  ],
  "connectors": [
    {"from": "judge", "to": "hold",   "outcome": "NO"},
    {"from": "judge", "to": "accept", "outcome": "YES"}
  ]
}]
```

A reader of flow charts reads the shape before the words. `shape` is
`process` (the default rectangle), `terminator` (rounded ends),
`decision` (a rhombus) or `io` (a parallelogram), drawn to ISO 5807 —
which fixes the shapes but not their proportions: the terminator's
semicircular ends and the parallelogram's lean are the usual
drawing-office figures, from secondary sources, and `src/diagram.py`
says so where they are stated.

Each symbol is sized from its own label, so a rhombus asking the same
question is twice the box; the grid is still one cell for every block,
and every flow line meets the symbol square. A connector out of a
decision carries an `outcome` placed at the branch, where it says which
way the reader goes. A block's `step` is the number the written
procedure refers to it by, standing beside its own symbol. The sheet's
`flow` is `right` (the default) or `down`, which is how a procedure is
read. `samples/sample_flowchart.py` draws an eleven-symbol inspection
procedure with one decision and both branches on A3 portrait.

### Graphical symbols on a diagram sheet

```json
"symbols": [
  {"type": "resistor",  "ref": "-R1", "at": [0, 1], "value": "10 kOHM"},
  {"type": "terminal",  "ref": "-X1", "of": "unit", "side": "right"},
  {"type": "make_contact", "ref": "-S1", "at": [1, 1], "orientation": 90},
  {"type": "matrix",    "ref": "-K4", "at": [0, 3], "span": [4, 1],
   "rows": ["CH1", "CH2", "CH3"], "cols": ["HI", "LO", "GND"]}
],
"connectors": [{"from": "unit", "to": "-R1.a", "arrow": "none"}]
```

`src/symbols.py` holds 26 symbols, each drawn to the figure of its own
standard and cited by its IS 12032 part and symbol number — which is the
IEC 617 number as well — and all built on the module of IEC 617-1 clause
1.8 (M = 2.5 mm). Where a proportion the standard does not fix was
measured off its figure, the symbol's own comment says `(interp.)`.
A symbol takes a cell (`at`, with `span` for a big one) or stands beside
a block (`of` and `side`); `orientation` is a right angle (a mirrored
standard symbol is a different symbol). Its designation prints above it
and its value below, a label with nowhere clear to stand fails the sheet
rather than being dropped, and its connection points are named, so a
connector may end on `-R1.a` — the point itself.

**The matrix is not a standard symbol.** IEC 617 / IS 12032 define no
crosspoint and no switching-matrix symbol, so `matrix` draws the nearest
one the standard has — the crossbar selector, 09-04-11 (general) and
09-04-12 (one connecting unit) — for N rows by M columns, each line
ending in a named terminal with its own port (`row:CH1`, `col:HI`). The
N x M arrangement is the designer's own, not the standard's, and a
crossing carries no dot: a dot is 03-02-01, a connection of conductors,
which a matrix does not have until it is operated.
`samples/sample_symbols.py` draws all 26 and an 11 x 3 matrix.

## Render sheets

A 3D picture as a sheet of its own, on the project's title block and in
the print set, with every part in its own colour:

```json
"render_sheets": [{
  "drg_no": "RES-XX-REN-01", "description": "TEST UNIT\nHOW IT WORKS",
  "paper": "A3L", "title": "THE TEST UNIT",
  "scenes": [{
    "caption": "THE UNIT UNDER ITS GUARD",
    "models": [{"id": "U", "document": "unit.FCStd"},
               {"id": "T", "document": "turned.FCStd", "offset": [150, 0, 0]}],
    "camera": {"view": "iso"},
    "default": {"colour": "grey"},
    "colours": [{"part": "post", "colour": "#c8352a"},
                {"instance": "GUARD*", "colour": "steel", "opacity": 0.25},
                {"model": "T", "colour": "green"}]
  }]
}]
```

A scene shows one or more documents, each moved by its own `offset`; the
`camera` is a named view (iso, front, back, left, right, top, bottom —
FreeCAD's own, Z up) or an `azimuth` and `elevation` in degrees, with a
`zoom`; the first `colours` entry that names a part (by its file, its
instance path or label, or its model) gives its colour and opacity.
Scenes stand side by side, in the full-width band above the title block
or in the column beside it, whichever prints them bigger: a tall exploded
stack takes the column, a wide bench the band. `"box": "band"` or
`"column"` on the sheet settles it outright
(`samples/sample_render_column.py`). The pictures are made BEFORE `/draw` with
`python3 src/shaded.py`, each at exactly the shape of its box on the
sheet, and the camera is saved with them; `/draw` lays the sheet out and
`/export` stamps them. `samples/sample_render.py` runs the whole of it.

A scene may carry `labels` — `{"text": "PIN", "part": "pin"}` or
`{"text": "CONTACT", "at": [x, y, z]}` — each drawn as a leader from the
part's visible centroid (or the point) to its words, which stand on the
picture's empty background; a label whose anchor is hidden behind
another part is a fault. A sheet may carry a `marking`, such as
"CONCEPT - NOT FOR MANUFACTURE", boxed at the top. The pictures are
painted UNDER the sheet's ink (`musa_plot --underlay`), so the labels
over them stay in sight. `samples/sample_render_labels.py` draws five.
A spot the finished sheet's own check would fail is never used: the
placer asks that check of each one, and a label with no spot left is
reported, not drawn badly.

An EXPLODED view moves parts apart: `"explode": [{"part": "cap",
"offset": [0, 0, 80]}]`, and `"arrows": [{"part": "cap"}]` draws an arrow
from the part the way, and as far, as it moves to go home (or `{"from":
[x, y, z], "to": [x, y, z]}` between two stated points). The arrows are
the sheet's own ink: the labels keep off them and the layout check
reads them. `samples/sample_render_explode.py` explodes a stack along Z.
An arrow may name a part drawn see-through; `samples/sample_render_guard.py`
lifts a 25 % guard off a unit.

A CUTAWAY takes a half or a quarter away: `"cut": {"planes": [{"point":
[0, 0, 0], "normal": [1, 0, 0]}, {"point": [0, 0, 0], "normal": [0, -1,
0]}], "not_cut": [{"part": "pin"}]}` — one plane for a half, two for a
quarter, each normal pointing at the side taken away. The parts
`not_cut` names stay whole, as in a drawn section, and the cut faces are
drawn in a colour of their own. `samples/sample_render_cutaway.py`
shows a sleeve with a quarter removed and its pin whole.

## Requirements

| Component | Notes |
|---|---|
| FreeCAD ≥ 1.1 (AppImage) | path configured in `src/common.py`; used headlessly (`TechDraw.projectEx`, `Shape.slice`, mesh export) |
| MusaCAD source + release build | `tools/musa_plot` links against its static libs (see `tools/CMakeLists.txt`); the MusaCAD tree is never modified |
| Qt 6, CMake, C++23 compiler | to build `tools/musa_plot` (`tools/build.sh`) |
| poppler-utils | `pdfinfo` / `pdftoppm` / `pdfunite` |
| Python 3.12 + pyvista/VTK + Pillow | shaded pictorials (offscreen), calibration tooling |

Build the plot harness once: `tools/build.sh` → `tools/bin/musa_plot`.
Rebuild it after every MusaCAD pull: the pipeline places every word by a
model of MusaCAD's own text layout, and `tests/test_mtext_layout.py` asks
the harness (`--dump-mtext`) where the ink really is, so a change in
MusaCAD shows up as a failing test rather than as words printed on a rule.

## Layout

```
src/          pipeline modules (one per stage + FreeCAD-side scripts)
tests/        unittest suite (stdlib only; builds throwaway FreeCAD
              fixtures for the assembly checks)
samples/      sample_sheet.py: a sample part sheet through the real
              composer; sample_diagram.py: a sample diagram sheet (#63);
              sample_assembly.py: a sample assembly sheet with callouts
              and feature dimensions (#64) — these need no model and no
              FreeCAD; sample_zones.py: phantom-outline zones on an
              assembly sheet (#66); sample_half_section.py +
              make_half_model.py: a half section, built and projected
              from a real model (#65); sample_symbols.py: the IS 12032 /
              IEC 617 symbol library and a switching matrix (#73);
              sample_interconnect.py: units with connectors, terminal
              names and pin-to-pin wires (#70); sample_signals.py:
              signal types and the legend that explains them (#71);
              sample_tables.py: a pin-out and a state table on a diagram
              sheet (#72); sample_flowchart.py: ISO 5807 flow-chart
              shapes with a decision and both branches (#74);
              sample_grid.py: one big unit among small boxes, each grid
              column and row sized to its own items, with a pin-out and
              the legend beside the diagram (#78);
              sample_multisheet.py: one diagram drawing over four
              sheets, locked, drawn and exported (#79);
              sample_wire_lanes.py: wires to a matrix's rows, each in
              a lane of its own, read by the layout check (#82);
              sample_local_zones.py: zones inside a broken-out
              region (#81); sample_render.py + make_render_model.py:
              a render sheet built from real assemblies (#83);
              sample_render_labels.py: labels with leaders and a
              marking (#86); sample_render_explode.py: an exploded
              view with motion arrows (#84); sample_render_cutaway.py:
              a quarter cut away, the pin kept whole (#85);
              sample_titleblock.py: a three-line description held in
              its own title-block cell (#80); sample_notes_furniture.py:
              a notes block beside a widened title block, clear of the
              parts list's top rule (#87); sample_group_frames.py:
              framed units with control wires between them, and a
              matrix on heavy wires (#92); sample_render_guard.py:
              a see-through guard lifted off, seven labels (#91);
              sample_render_column.py: a tall stack in the column beside
              the title block (#90); sample_zone_leaders.py: callouts
              to features inside zones (#88); sample_assembly_room.py:
              callouts and balloons using the room round the views (#89);
              sample_swept_wires.py + make_wire_model.py: a general
              arrangement with swept hook-up wires, one bend of which
              OCC cannot convert to a B-spline (#96);
              sample_thin_collar.py + make_collar_model.py: a sleeve
              0.27 mm thick pressed into a bore, ballooned by a dot on
              its own wall in a local section at 1:1 (#98);
              sample_thread_blanks.py + make_thread_model.py: a plate
              clamped by screws and nuts with real threads, each drawn
              as its blank (#104);
              sample_padded_plate.py: a datum and a flatness frame on
              a plate standing on three pads (#102);
              sample_slot_frame.py: a symmetry frame on a slot whose
              width is dimensioned over the section's caption (#103);
              sample_thread_flats.py: a panel connector with flats and
              grooves in its thread and a slotted nut, both drawn as
              their blanks (#106). Each
              writes the PDF it produces
tools/        musa_plot: headless .musa -> PDF harness (paper, scale,
              window, raster stamps over the ink and underlays under it)
              derived from MusaCAD's plot_check;
              widen_template.py: an A3/A2 title block from the A4 one
templates/    default title-block template (.musa v14); company
              title blocks and logos live in each project's folder
.claude/      slash commands + subagents (the operator interface)
reports/ manifests/ output/    generated per-project artifacts (gitignored)
```

`CLAUDE.md` is the full project memory: toolchain invocations, the `.musa`
v14 grammar notes, the scale model, layout-engine rules, and the drawing
style contract.

## Using vs. developing

- **Using** (generating drawings for a project): run the slash commands
  only; per-project state lives in `reports/`, `manifests/`, `output/` and
  is not part of this repository.
- **Developing** (changing the software): everything under `src/`,
  `tools/`, `.claude/`, `templates/` — keep `CLAUDE.md` in sync.

### Tests

Every sheet is checked twice before it can be exported, both times by
reading the finished sheet rather than asking the engine what it did.

The VALUE check compares every value the manifest states — callout and
note text, tolerances, datum letters, the title block, the value each
location dimension must measure — with what the sheet actually prints. A
dropped fit class or a model coordinate printed as a dimension is named,
with the sheet it is on. Both sides are read as the sheet PRINTS them:
the manifest spells a symbol with its control code (`%%c40`, `%%p0.05`)
and the drawing shows the glyph, so a code that never got expanded —
which is what a style's DIMPOST did — can no longer match the code the
manifest states, and a `%%` code left in a composed dimension label is a
finding of its own that no waiver covers.

It also reads the CHARACTERS. A character the sheet's font has no glyph
for is drawn as nothing at all — the pen advances a full cell and moves
on — so an en dash in "CONCEPT – NOT FOR MANUFACTURE" printed as a gap
with both checks green: the text stored in the file was right and only
the paper was wrong. `src/stroke_font.py` is that font's table (every
printable ASCII character and 39 drafting symbols, transcribed from
MusaCAD's own stroke font and checked against its source by the test
suite). The value check reads both sides of the drawn sheet at the
glyph — what the manifest states, what the sheet prints, and every
dimension label — and no waiver covers it, because what the reader sees
is not what the manifest says. The lock asks first, where the words were
typed: every string in the manifest except a path or a model name, read
as the sheet draws it, so `%%c40` needs a glyph for the diameter sign
and a `\U+2013` escape is caught though the file's own bytes are ASCII.
Each finding names the character, its code point, what to write instead
and what the paper would otherwise read:

```
$ python3 src/manifest.py glyphs manifests/manifest.json
manifests/manifest.json parts[0].description: 'PLATE – TOP' uses
  '–' (U+2013, EN DASH) — write '-' instead; the sheet would print 'PLATE   TOP'
```

`python3 src/stroke_font.py` prints the whole list of characters the
sheet can draw.

The LAYOUT check reads how the sheet looks: leaders crossing each other,
a leader running along the outline it points at, reaching its feature
through another view, or crossing a dimension line, an extension line, a
sight arrow, the end of the cutting plane's line or the pictorial box, a
leader through another leader's
arrowhead (or two arrows landing in one place), a leader running UNDER
the pictorial, whose stamped image is opaque, a size leader that crosses
the view it points into where the near end of its own feature would not,
a symbol or balloon lying on text, a dimension's own line through a
label, two annotations too close to read apart — closer than half the
leading between the lines of one note — a callout flush under another's
note and closer than that note's own lines, so it reads as its next line,
a datum box sitting nearer
another callout than the one it belongs to or on that callout's own
line, a callout column so
narrow the note comes out one word a line, a section hatch with no line
of its own inside its boundary, text outside the drawing area
or on the title block, a word the drawing prints within half a millimetre
of the title block, the parts table or the revision table (a notes block
whose last line sat on the parts list's top rule), and — as a warning — two leaders running together
closer than 2 mm. Each finding names the leader, and a balloon by its own
number, so one crossing can be waived without waiving the kind. Each
names the dimension it crosses, by what that dimension measures.

/export refuses to run on anything either of them finds that the manifest
does not waive (`"value_waivers"`, `"layout_waivers"`) — except a leader
hidden under the pictorial, which no waiver covers: it is not printed at
all, so there is nothing for the vendor to read.

```
python3 -m unittest discover -s tests -v
```

Standard library only, no venv. `samples/sample_sheet.py` redraws
`samples/out/RES-SAMPLE-01.pdf`, a bushing carrying a 2:1 detail view, a
datum on its bore and coaxiality/runout frames — run it after touching the
layout engine and look at the sheet.

The assembly-joint tests build throwaway
FreeCAD 1.1 assemblies in a temporary directory with the real Assembly
workbench and run the FreeCAD-side scripts against them; they skip
themselves if the FreeCAD AppImage is not installed. Nothing under
`reports/`, `manifests/` or `output/` is touched, so the suite is safe to
run in the middle of a drawing project.

## License

LGPL-3.0-or-later, matching MusaCAD — see [COPYING](COPYING) and
[COPYING.LESSER](COPYING.LESSER). Source files carry SPDX tags.
`tools/musa_plot.cpp` is derived from MusaCAD's `tools/plot_check.cpp`
(LGPL-3.0-or-later) and links against the MusaCAD libraries.

Copyright (C) 2026 Pranay Kiran
