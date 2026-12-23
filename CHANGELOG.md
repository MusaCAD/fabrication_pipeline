# Changelog

All notable changes to this project. Versions follow
[semantic versioning](https://semver.org/) loosely: the minor number moves
when the drawing output or the manifest format gains something, the patch
number for fixes.

## v0.54.3 — 2026-12-23

A thread with a flat, a groove or a slot in it is drawn as its blank.

### Fixed

- **A bought-in part's thread printed as a solid black patch**
  ([#106](https://github.com/MusaCAD/fabrication_pipeline/issues/106)).
  A blank was refused whenever anything else of the part lay in the
  thread's band, which a connector's flats and grooves and a ring nut's
  slots always do, so the helix was drawn as modelled, and behind a
  panel its hidden edges printed as one black ring. Where the plain
  blank is refused, the blank is now built as the part's own
  cross-section kept to the thread's major diameter (the minor one for
  an internal thread): grooves on the axis are kept as they are, and a
  flat, a slot or a cross hole stays open. It is checked against the
  part at sampled points everywhere outside the band.
- Where a thread still has to be drawn as modelled, its helix is left
  out of the hidden lines, and the warning says so.
- The layout check reports `hidden-lines-solid`: hidden lines that
  print as one black patch at the sheet's scale.

### Added

- `samples/sample_thread_flats.py`: a panel connector with two flats, a
  relief groove and an O-ring groove in its thread, through a panel and
  held by a slotted round nut, both drawn as their blanks at 2:1.

## v0.54.2 — 2026-12-23

A frame that cannot hang on its dimension is tied to it.

### Fixed

- **A symmetry frame that could not hang on its width dimension stood
  alone** ([#103](https://github.com/MusaCAD/fabrication_pipeline/issues/103)).
  With a caption or another annotation under the dimension, the frame
  was put a rung or two further off and drawn with no leader, because a
  frame was taken as its dimension's up to 16 mm away. On the sheet in
  the issue it sat on "SECTION A-A". A frame now hangs only where it
  touches its annotation. Otherwise a width's frame stands in line with
  its own dimension line, joined by a leader whose arrow meets the
  extension line (ISO 1101). Where that line has no room, the further
  rung is kept with a leader along the dimension line. Any other frame
  further off than it touches gets a leader to its feature.
- The layout check reports `frame-unattached`: a frame hung further off
  than it touches with no leader to its annotation.

### Added

- `samples/sample_slot_frame.py`: a 6 mm slot dimensioned at the foot of
  its section, with a symmetry frame to the plate's width.

## v0.54.1 — 2026-12-23

GD&T marks meet the face they name.

### Fixed

- **A datum or a frame on an interrupted face pointed at a gap**
  ([#102](https://github.com/MusaCAD/fabrication_pipeline/issues/102)).
  A named edge (`bottom_face`, `long_edge`) is the view's bounding line,
  and on a plate standing on three pads, or a part on two feet, most of
  that line is air. The datum's triangle and a flatness frame's arrow
  could be put anywhere along it. Both now meet the face only where the
  view draws it. A datum box slides along the face onto the nearest
  part of it, with its stem kept square. A frame in line with the face
  meets the nearest part at its end, with its leader drawn as the
  face's extension line. A frame spot that could only reach the face
  through the section's hatch no longer stops the search for a clear
  one. On a continuous face both marks stand where they always did.
- The layout check reports `gdt-mark-off-feature`: a datum triangle or a
  frame's arrow whose point touches none of the view's ink, no leader
  and no dimension line.

### Added

- `samples/sample_padded_plate.py`: a plate on three pads, with datum A
  and a flatness frame on the pad faces in its section.

## v0.54.0 — 2026-12-23

An assembly with detailed bought-out models is drawn.

### Fixed

- **An assembly projection ran out of time on modelled threads**
  ([#104](https://github.com/MusaCAD/fabrication_pipeline/issues/104)).
  A screw from a fastener library carries its real helix: about 150
  faces where the plain screw has 19, and a hundred times the time to
  project. On an assembly sheet every modelled thread is now found by
  its geometry and drawn as its blank — the outline at the major
  diameter of an external thread, at the minor diameter of an internal
  one, chamfers and countersinks kept — which is the simplified
  representation of ISO 6410-3 and no longer a scribble of turns. The
  blank is made once per part file. A thread whose blank would change
  the part (a cross hole through it, a flange in its band) is drawn as
  modelled and reported. Each thread drawn as a blank is printed and
  recorded in sheets.json as `projection_notes`.
- The time limit was 600 s for a whole pass of projections and the run
  was silent until it hit it. It is now 600 s for each view,
  `--projection-timeout` raises it, and the views run in up to four
  FreeCAD processes at once. A slow step is printed with the part it
  was on; a view that runs out names the step in progress and the parts
  with the most faces.
- A run that stopped in its section pass threw away the front views it
  had finished. Every finished view is now kept, and the next /draw
  reuses it while its request, the model files and the projection code
  are unchanged. `--fresh` projects everything again.

### Added

- `samples/sample_thread_blanks.py` and `samples/make_thread_model.py`:
  a plate clamped by two screws and two nuts, each with a real thread,
  drawn at 2:1 with a local section. It took 84 s and drew every helix
  before this change; it takes 15 s now.

## v0.53.2 — 2026-12-22

A balloon finds a thin ring's wall, and the QA checker knows a general
arrangement.

### Fixed

- **A thin ring in a section got no balloon dot**
  ([#98](https://github.com/MusaCAD/fabrication_pipeline/issues/98)).
  The search for a point inside a part's own cut area laid its grid over
  the area's bounding box, so a ring 0.27 mm wide in a 2.2 mm box (a
  receptacle's collar, cut in a local section at 1:1) had no grid point
  in it except on its outline. The balloon fell back to an edge the part
  shares and /draw reported it. Where the grid does not reach at least
  half way into a wall, the middle of the wall is now found from the
  wall itself, whatever its shape or slant. A cut area the grid already
  read is unchanged.
- The fault for a part ballooned in a local section whose plane does
  not pass through it now names that section and its `depth_frac` as
  the thing to change. It used to advise cutting the part with a local
  section, which it already had.
- **The QA checker failed every orthographic assembly sheet**
  ([#99](https://github.com/MusaCAD/fabrication_pipeline/issues/99)).
  Check 15 required an isometric view on every assembly sheet. It now
  checks a `"view": "iso"` sheet as an isometric wireframe, and any other
  as a general arrangement from `front_view`: its section, detail views,
  local sections, dimensions as `extent_dims` states, and every P.NO.
  ballooned once or listed in `not_shown` with its note. Coverage now
  counts the sheets `sheets.json` lists, so a bought-out part with no
  sheet of its own is not a missing PDF. A diagram or render sheet's
  SCALE may read NTS. The verdict lists every check, not the first
  eight.

### Added

- `samples/sample_thin_collar.py` draws the issue's ring: a sleeve
  pressed into a bore with a shaft through it, ballooned in a local
  section at 1:1.

## v0.53.1 — 2026-12-22

A view with a swept wire in it projects.

### Fixed

- **A general arrangement with routed hook-up wires could not be
  drawn** ([#96](https://github.com/MusaCAD/fabrication_pipeline/issues/96)).
  The projection failed with `Convert_TorusToBSplineSurface` when a
  wire's rounded bend was a torus face whose parameter range came out
  one rounding over a whole turn. The faces that convert are now
  converted as before, and such a bend is rebuilt over exactly one turn
  and converted. Any other face that will not convert is drawn from its
  exact surface. Nothing is left out of the view. Shapes that convert
  are drawn exactly as before.

### Added

- /draw names each face it had to draw another way, as
  `projection: warning:` lines and under `projection_warnings` in
  `sheets.json`. These are warnings: the view is complete.
- `samples/sample_swept_wires.py` draws a general arrangement with two
  swept wires, one of them the wire from #96, point for point.

## v0.53.0 — 2026-12-19

Leaders keep off the cutting plane's line, and a caption gives way to a
frame.

### Fixed

- **A leader ran across the end of the cutting plane's line**
  ([#34](https://github.com/MusaCAD/fabrication_pipeline/issues/34)).
  The line beside the view, up to the foot of each sight arrow, is now
  ink that callouts and balloons keep off. A balloon whose arrow was on
  the far side of it takes the edge of its part on the near side.
- **A diameter read as the last line of the note above it** (#34). Two
  callouts in one column keep at least the space a note keeps between
  its own lines, or stand a step apart sideways.
- **A frame on a width could not be placed under its dimension**
  ([#42](https://github.com/MusaCAD/fabrication_pipeline/issues/42)).
  Where the view's caption stands in that spot, the caption is now
  placed after the frame, below it.
- **A frame under a callout found no room, since v0.47.0.** The
  extension line of an overall dimension ran through the callout's
  words; the callout now moves clear of it.
- A balloon left on a label is always named under `placement:`, with
  what to do about it
  ([#76](https://github.com/MusaCAD/fabrication_pipeline/issues/76)).
  The plain arrangement of a fan used to say nothing.

### Added

- The layout check reports a leader across the cutting plane's line
  beside the view (`leader-across-dimension`) and a callout that reads
  as the next line of another's note (`label-reads-as-next-line`).

### Changed

- Sheets with one of these faults come out differently, and so does a
  part sheet with two callouts closer than that space. Every other sheet
  is unchanged. A manifest that drew clean on v0.52.0 can now be refused
  at /export if a leader crosses the cutting plane's line and no
  arrangement avoids it.

## v0.52.0 — 2026-12-17

An assembly sheet uses the room round its views.

### Fixed

- **Callouts and balloons crowded one column with half the sheet empty**
  ([#89](https://github.com/MusaCAD/fabrication_pipeline/issues/89)).
  A callout's words now try the side of the view nearest their target,
  a detail's balloons stand beside the detail, and the fan may go left,
  past the callouts' words, or one side per view. The sheet is drawn in
  the arrangements that can change it and the one that reads best is
  kept; a sheet that already reads well is unchanged.
- **A callout on a detail pointed at the wrong part.** Its `at` is read
  in the parent view's millimetres, like the detail's centre. One
  written in the detail's own enlarged frame, which is how it had to be
  written until now, is recognised and left where it is.
- **A balloon ended on a stray corner of its part.** Where the view cuts
  the part, the arrow lands on that cut area, and it keeps off a
  callout's arrow.
- An overall dimension with no room on the side the engine chose tries
  the other side, and a round view's height gives way to its width
  instead of stopping /export (`dim-h-...`).
- A thin cut area clipped to a triangle by a detail circle was reported
  as the cutting plane's arrow, and a note quoting a diameter was told to
  move its arrow off the spot it was put on.
- A zone's tie line is drawn after the callouts and goes round them,
  instead of lying across their way out.

### Added

- `"side"` on a callout: `left`, `right`, `top` or `bottom`.
- The layout check reports an arrow that does not land where its callout
  states, or outside the cut area of the part its balloon names
  (`arrow-off-target`).
- `samples/sample_assembly_room.py`.

### Upgrading

No manifest change. An assembly sheet with a layout fault, or a callout
whose leader crosses its view, may come out arranged differently, and one
that stays faulty takes up to a minute: every arrangement is tried. On a
small, crowded view `"extent_dims": "none"` gives back the room the
automatic overall dimensions take, where the sheet states those sizes
another way.

## v0.51.0 — 2026-12-17

Callouts out of zones.

### Fixed

- **A leader to a feature inside a zone had no allowed route**
  ([#88](https://github.com/MusaCAD/fabrication_pipeline/issues/88)).
  It may cross the outline of a zone that goes all the way round its
  target, as squarely as a knee allows. Any other zone is still avoided.
- **A zone's label stood on a dimension's extension lines.** Labels go
  down after the dimensions and keep clear of them; one that a later
  dimension crosses is moved, and one with nowhere clear is named.
- **A zone's tie ran along the outline it points at.** It meets the
  outline at 35 degrees or more, away from a corner, and the layout
  check reports one that does not (`tie-on-outline`).
- A label could be set down across a line longer than itself: the
  distance from a segment to a box was wrong where the segment ran clean
  through it.

### Added

- `samples/sample_zone_leaders.py`.

### Upgrading

No manifest change.

## v0.50.0 — 2026-12-17

A render prints as large as its sheet allows.

### Fixed

- **A tall scene printed at a fraction of the size the sheet had room
  for**
  ([#90](https://github.com/MusaCAD/fabrication_pipeline/issues/90)).
  The picture box was always the full-width band above the title block.
  `src/shaded.py` now compares it with the column beside the title
  block, the sheet's whole height, and uses the one the scenes print
  bigger in; the notes then stand over the title block.

### Added

- `"box": "band" | "column"` on a render sheet, to settle it outright.
- `samples/sample_render_column.py`.

### Upgrading

No manifest change. Run `python3 src/shaded.py` again before `/draw`: a
sheet with a tall scene comes out laid out differently. State
`"box": "band"` to keep the old layout.

## v0.49.0 — 2026-12-17

A render label is never placed where the check fails it.

### Fixed

- **The label placer and the layout check disagreed**
  ([#91](https://github.com/MusaCAD/fabrication_pipeline/issues/91)).
  Labels were placed too close on one line, stacked too tight, or with
  their words across a leader drawn before them, and the sheet was then
  refused. The placer now puts each spot to the layout check itself and
  passes over one it finds anything wrong with; a label left with no
  spot is placed first on another pass. One that still has none is
  reported as unplaced and not drawn.
- **An arrow on a see-through part** was refused as starting on a part
  nobody can see. It starts where that part is seen on its own.

### Added

- `samples/sample_render_guard.py`.

### Upgrading

No manifest change. Run `python3 src/shaded.py` again before `/draw` for
a sheet with an arrow on a see-through part.

## v0.48.0 — 2026-12-17

A group frame no longer reads as a wire.

### Fixed

- **Three faults on interconnection sheets that every check passed**
  ([#92](https://github.com/MusaCAD/fabrication_pipeline/issues/92)):
  - A group frame was drawn in a signal type's own line pattern, 5 mm
    off its units, which is where their wires turn. It has a line
    pattern of its own (a long dash and three short ones) that no signal
    type can take, and each edge moves to stay 2 mm clear of a line
    beside it, a word or another unit; one with nowhere to go is named.
    The layout check reads a frame along a wire as `wire-on-wire`.
  - A thin wire could turn in the very corner a heavy one turned in and
    read as landing on its terminal. The router keeps corners off other
    wires, and the check reports one as `wire-corner-on-wire`.
  - A matrix's row names sat on their wires (the text-layout change
    fixed in v0.47.0). The check now also fails a line that rests on a
    word, not only one through it, and a TURNED matrix keeps its names
    off its wires.

### Added

- `samples/sample_group_frames.py`.

### Upgrading

No manifest change. Group frames print in the new pattern. A sheet with
a shared corner, or a frame with no clear place, redraws or is named.

## v0.47.0 — 2026-12-17

Words print where they were placed again.

### Fixed

- **A notes block printed on the parts list's top rule, and the layout
  check passed it**
  ([#87](https://github.com/MusaCAD/fabrication_pipeline/issues/87)).
  The cause was wider than the notes: MusaCAD now measures an MTEXT
  block as AutoCAD does — from the cap top of its first line to the
  baseline of its last — so a bottom-attached line sits ON its anchor
  and a middle-attached one is centred on it. The pipeline still
  modelled the old layout, so with a harness built against current
  MusaCAD every bottom-attached label printed two thirds of a letter
  lower than it had been placed and claimed, and every middle-attached
  one a third of a letter lower: the notes block on the rule, a
  matrix's row names on the wires they name, balloon numbers and frame
  cells off centre. `mtext_ink` now models the current layout, the hand
  coded lifts are gone (the notes, a table's title, a callout's stacked
  lines, a detail's letter, the multipole pole count, a matrix's row
  and column names, `cell_text`), and the shallow descenders (Q , $ _ |)
  are counted.
- The layout check reads a word the drawing prints against the title
  block, the parts table and the revision table: one within 0.5 mm of
  them is `text-on-furniture`, naming the words. It used to drop any
  word lying on the furniture as the furniture's own.

### Added

- `musa_plot --dump-mtext`: each MTEXT's real ink from MusaCAD's own
  layout (`common.dump_mtext`). `tests/test_mtext_layout.py` holds the
  pipeline's text model to it for every attachment, line count and
  turn, so the next layout change in MusaCAD fails a test instead of
  printing words on a rule.
- `samples/sample_notes_furniture.py`.

### Upgrading

**Rebuild the harness** (`tools/build.sh`): the pipeline now models
MusaCAD's current text layout, which a harness built before MusaCAD
bdf02a5 (2026-12-16) does not draw. Sheets redraw with their labels
where the engine placed them; no manifest change.

## v0.46.0 — 2026-12-17

A title-block field stays inside its own cell.

### Fixed

- **A long description ran out of its title-block cell, and no check
  saw it**
  ([#80](https://github.com/MusaCAD/fabrication_pipeline/issues/80)).
  Every field the sheet fills is measured against the cell the
  template's own rules draw round it; its text steps down to fit, to no
  less than 70 % of the template's height, and a field that does not
  fit even then fails the sheet naming the field and how many lines the
  cell holds — at /draw (refused by /export), at the lock
  (`manifest.titleblock_problems`) and in the layout check, which now
  reads every filled field back against its cell
  (`titleblock-field-overflows-cell`). A three-line description now
  prints, all of it, inside the DESCRIPTION cell.
- `samples/sample_titleblock.py`.

### Upgrading

No manifest change. A sheet whose title-block text ran out of its cell
now steps that text down, or fails naming the field: shorten it.

## v0.45.0 — 2026-12-17

Cutaway renders.

### Added

- **A cutaway on a render scene**
  ([#85](https://github.com/MusaCAD/fabrication_pipeline/issues/85)).
  `cut` states one plane (half taken away) or two (a quarter), each a
  point and a normal pointing at the side removed, `not_cut` the parts
  kept whole and an optional colour. FreeCAD cuts every other instance
  (`src/fc_scene.py`) and meshes each one's cut faces apart, so they are
  drawn in the cut's own colour without fighting the solid's own faces.
  The lock checks the planes, the not_cut entries and the colour.
- `samples/sample_render_cutaway.py`: a flanged sleeve with a quarter
  removed and its pin left whole.

## v0.44.0 — 2026-12-17

Exploded views with motion arrows.

### Added

- **Explode and arrows on a render scene**
  ([#84](https://github.com/MusaCAD/fabrication_pipeline/issues/84)).
  `explode` moves a named part a stated offset (first match wins);
  `arrows` draws, for a moved part, an arrow starting on the part and
  running the way and as far as it moves to go home, through the
  picture's own camera — or between two stated 3D points. Arrows that
  would lie along each other (parts on one axis) start apart across
  their parts. The arrows are drawn before the labels, which keep off
  them, and the layout check reads them as lines (wire-on-wire,
  wire-through-text); an arrow too short to read or starting on a hidden
  part is a fault. The lock checks every entry and refuses an arrow for
  a part nothing moves.
- `samples/sample_render_explode.py`: a three-part stack exploded
  along Z with two arrows.

## v0.43.0 — 2026-12-17

Words on a render: labels with leaders, and a sheet marking.

### Added

- **Labels and a marking on a render sheet**
  ([#86](https://github.com/MusaCAD/fabrication_pipeline/issues/86)).
  A scene's `labels` point at a 3D point or at a part (named as a colours
  entry names one); the render step finds each part's VISIBLE centroid
  from an unlit ID pass and each point's visibility from the depth
  buffer, and maps the picture's empty background. /draw stands each
  label's words on that background near its anchor, clear of every part,
  label and leader, with a leader landing on the part. A label whose
  anchor is hidden is `label-anchor-hidden`, which /export refuses. A
  sheet's `marking` is boxed at the top. The value check reads both.
- **`musa_plot --underlay`**: an image painted UNDER the ink. A render
  sheet's pictures are underlays now, so its labels stay in sight
  (sheets.json `underlays`; /export passes them on). Rebuild the harness
  (`tools/build.sh`).
- `samples/sample_render_labels.py`: five labels and a marking.

### Upgrading

Rebuild `tools/bin/musa_plot` with `tools/build.sh`. Re-run
`python3 src/shaded.py` before `/draw` for any render sheet.

## v0.42.0 — 2026-12-17

A 3D picture as a sheet of its own.

### Added

- **Render sheets**
  ([#83](https://github.com/MusaCAD/fabrication_pipeline/issues/83)).
  A top-level `render_sheets` list: each a sheet on the project's title
  block and paper (SCALE: NTS), with a title, notes and one or more
  SCENES side by side. A scene states its models (part or assembly
  documents, each with an id and an offset, so two assemblies stand side
  by side), its camera (a named view in FreeCAD's sense, or azimuth and
  elevation, and a zoom; parallel projection) and its colours — first
  match wins, by part file, instance path or label, or model, each with
  an opacity, so a guard can be drawn see-through. The scene format is
  documented in `src/render.py` and README, and is all manifest.
- `src/shaded.py` renders the scenes before `/draw`: FreeCAD meshes every
  part instance to its own STL (`src/fc_scene.py`), pyvista renders each
  scene at exactly the shape of its box with the camera framed from the
  scene's bounds, and the camera is saved beside the picture so the
  sheet can project a 3D point onto it. `/draw` refuses a missing or
  stale picture; `/export` stamps every picture; the value check reads
  the title, captions, notes and title block; the lock checks the format
  and keeps #79's numbering rule.
- `samples/sample_render.py` and `samples/make_render_model.py`.

### Upgrading

Nothing changes for an existing manifest. To add a render sheet, state
`render_sheets`, run `python3 src/shaded.py`, then `/draw` and `/export`.

## v0.41.0 — 2026-12-17

A zone inside a broken-out region can be drawn.

### Fixed

- **A zone inside a local section could be placed in neither view**
  ([#81](https://github.com/MusaCAD/fabrication_pipeline/issues/81)).
  A local (broken-out) section is drawn in place inside its own freehand
  boundary, but the zone check took it for a view beside the front view,
  so a zone in the region "reached into" the other view whichever one it
  was stated on. The local section is now a region of its parent
  (`nested_in`, `region_r`): a zone on `local:<label>` is refused only
  where it reaches out past the boundary, a zone on the front view only
  where its outline crosses it (`draw.zone_inside`, read off the
  outline's segments, so a rectangle crossing with every corner outside
  is caught too), and a zone wholly inside may be stated on either.
- `samples/sample_local_zones.py`: a contact circle and a seal ring
  inside a broken-out region of radius 21.

### Upgrading

No manifest change. A zone that was dropped or moved to dodge the fault
can be stated where it belongs.

## v0.40.0 — 2026-12-17

A diagram's wires keep lanes of their own, off every word, and the
layout check fails what it used to pass.

### Fixed

- **Wires drawn over each other and over terminal names, passed by the
  layout check**
  ([#82](https://github.com/MusaCAD/fabrication_pipeline/issues/82)).
  A wire ending on a symbol had no direction, so five wires to a relay
  matrix's rows turned onto its terminal column together and printed as
  one bar, through the row names. Every symbol connection point now has
  an outward direction (`symbols.port_dir`), so such wires are
  lane-planned like terminal-to-terminal ones, and the matrix's row and
  column names stand off the line a wire arrives along.
- A wire's planned route is kept wherever it is clean (a clean sheet
  redraws byte for byte); one that runs across a unit, through a word,
  along another wire, over another wire's terminal or out of its
  terminal the wrong way is re-routed through the sheet's lanes
  (`diagram.route_wires`), and one that cannot be is named under
  `placement:`. A tight bundle shortens its leads rather than merge.
- A symbol's designation, value and note are placed after the wires,
  clear of them; a connector along the top or bottom of a unit keeps
  clear of the side connectors' names; a wire ending on a unit's
  terminal is no longer exempt from crossing that unit.
- The layout check reads a diagram's lines and units and FAILS
  `wire-on-wire`, `wire-through-text`, `wire-across-unit` and
  `text-on-text`, and measures a turned word as it is drawn.
- `samples/sample_wire_lanes.py`; the other diagram samples' own checks
  now read their lines too. The interconnect sample's four wires that
  were drawn on one line now take four lanes.

### Upgrading

No manifest change. Redraw every interconnection sheet that carries
symbols or matrices: the layout check now reports what it passed
before, and /export refuses a sheet until it is clean.

## v0.39.0 — 2026-12-17

One diagram drawing may run to several sheets.

### Added

- **SHEET i OF n on diagram sheets**
  ([#79](https://github.com/MusaCAD/fabrication_pipeline/issues/79)).
  A set of diagram sheets that belong together is one document, but the
  lock refused two diagram sheets sharing a drawing number, so such a
  drawing could only be drawn as separate drawings, each SHEET 1 OF 1.
  Each sheet of it now states `"sheet_of": [i, n]` under the one
  `drg_no`, as a part or an assembly could since #24. The lock accepts
  the shared number only when every sheet states it, all agree on n and
  each sheet from 1 to n is drawn once, and names the sheet that is
  stated twice or drawn nowhere; a diagram still cannot share a part's
  or an assembly's number. The title block prints SHEET i OF n and the
  value check reads it back; /draw writes `<DRG>.musa`, `<DRG>_2.musa`,
  ... and names each finding by its sheet; /export plots
  `<DRG>_SH<i>.pdf` and merges them into `<DRG>.pdf`.
- `samples/sample_multisheet.py`: a four-sheet system diagram, run
  through the real lock, /draw and /export.

### Fixed

- A drawing's merged `<DRG>.pdf` follows each sheet's own `sheet_of`,
  so a sheet 2 listed before sheet 1 is still page 2.
- A manifest of diagram sheets that also carried a switched-off
  assembly sheet (`"enabled": false`) went looking for a model analysis
  it had no use for, and /draw died. It draws now.

### Upgrading

Nothing to change in a manifest. A drawing drawn as separate one-sheet
drawings can now take one number with `"sheet_of"` on each sheet.

## v0.38.0 — 2026-12-17

A diagram's grid is as big as what stands in it, and a table or legend
can stand beside the diagram at its own size.

### Changed

- **Each grid column and row sized to its own items**
  ([#78](https://github.com/MusaCAD/fabrication_pipeline/issues/78)).
  Every cell of a diagram's grid was the size of the biggest unit on
  the sheet, so one unit with a 16-way and an 11-way connector made
  every cell 67 x 70 mm, the cells holding a two-line box or one
  terminal symbol included, and a seven-column diagram needed 542 mm of
  width its contents did not. Each column is now as wide as its widest
  item and each row as tall as its tallest (`diagram.item_needs`); a
  unit with connectors widens its own column and row and nothing else,
  every plain box is still one size, every item stays centred in its
  cell so the arrows still meet the edges square, and the #68 margin
  still comes off the area first. A diagram that does not fit names its
  columns and rows in millimetres. A diagram with no connectors is the
  diagram it always was, byte for byte.
- **A table or the legend beside the diagram.** A band at the side was
  30 % of the drawing area's width whatever stood in it, so a pin-out
  wider than that stepped its text down to the floor or failed, and
  could only go above or below the boxes. A side band now widens to the
  natural width of its widest table or legend (`diagram.band_need`, up
  to `SIDE_MAX_FRAC` = 60 % of the area), a band above or below grows to
  the height its panels need, and panels stacked in one band share it
  by what each needs wherever equal shares would not hold them
  (`diagram._stack`). A band whose contents fitted at full text size
  keeps its old size, to the byte; a table that had stepped its text
  down now prints at full size.
- `samples/sample_grid.py`: a controller with a 16-way and an 11-way
  connector among nine plain boxes, its pin-out and the legend beside
  it, on A3 landscape — 264 x 126 mm of boxes where one cell for all
  would need 321 x 236 mm.

### Upgrading

Nothing to change in a manifest. Redraw a diagram sheet that carries
units with connectors (its grid comes out smaller), or a table that
printed below 2.5 mm (it now prints at full size). Every other sheet redraws
byte for byte.

## v0.37.0 — 2026-12-16

A callout keeps off another label's line, and the check stays.

### Fixed

- **A callout placed where it reads as one with its neighbour**
  ([#77](https://github.com/MusaCAD/fabrication_pipeline/issues/77)).
  A "THRU" note was placed 1.87 mm to the right of the `%%c50` beside
  it and printed `%%c50 THRU` — a bore the part does not have. The
  layout check reported it as `labels-read-as-one` (#59) and /export
  refused the sheet, with nothing in the manifest able to move either
  label: the ENGINE asked that question only in the callout ladder's
  last resort, and the diameter leader's own fallback — which drops a
  stranger into somebody else's callout column — asked only
  `anno_clearance`, a distance that says nothing about direction.
  `Layout.reads_as_one` holds the question now (which label standing on
  this one's LINE it would be read on with, or None) and every rung of
  both ladders asks it. A picture is not a word, so the pipeline's own
  pictorial box is not read on into (`Layout.READ_IGNORE`); a label
  under it is `annotation-hidden`, which is a different fault. The last
  resort is still the one rung allowed to fail the gap — a callout the
  vendor never sees is worse than one that is hard to read — so the
  least-bad rung is chosen twice over, the rungs that keep the gap
  first and only then the ones that do not, and a callout drawn on
  another label's line is named with its neighbour and its levers.
  A sheet with no label on another's line is the sheet it always was,
  byte for byte.

## v0.36.0 — 2026-12-16

A balloon's leader keeps off the sheet's own letters, and does not only
report that it did not.

### Fixed

- **A balloon leader a millimetre from a detail's letter**
  ([#76](https://github.com/MusaCAD/fabrication_pipeline/issues/76)).
  The layout check has reported a leader that passes within
  `LEADER_TEXT_CLEAR_MM` (1.0 printed mm) of a label naming something
  else since #61 — entering the ink is already too late, because at
  print resolution the eye reads the two as one mark. The FAN never
  asked that question: `draw.knee_spoilt` passed a row over only when
  the leader ran more than `LABEL_RUN_MM` (0.2 mm) INSIDE a label's
  ink. So on the general arrangement two balloon leaders came within
  0.94 mm and 0.77 mm of a detail's letter and the cutting plane's own
  "A", /export refused the sheet, and nothing appeared under
  `placement:` — no arrangement the manifest could state got out of it.
  The two ask the same question now: `knee_spoilt` turns down a row
  whose leader comes within that millimetre of a label AND ITS OWN
  SIGHT ARROW together (`draw.arrow_marks`, mirroring
  `layout_check._with_arrow` — a leader threading the gap between a
  letter and its arrow reads as labelled by the letter), with the same
  exception the check makes for the words standing at the leader's own
  knee. It is an ADDITION to the old rule, not a replacement: that one
  has no such exception, so a caption whose box holds the knee — a
  balloon circle landing on "DETAIL B (5:1)" — is still refused on the
  run alone (#51). Where the column is not long enough to pass that row
  over, the
  balloon is still drawn and the sheet names it with its levers, which
  is what #30's rule promises.
  Keeping a millimetre off every label asks for MORE rows than keeping
  out of their ink, and the rows that do it are lower — so a balloon
  stepped off one of them (#20) could end up crossing a letter the
  looser rows cleared, which is worse than the near miss. The two row
  lists are therefore ALTERNATIVES, not a fallback
  (`draw.fan_row_sets`): both are drawn and the fan keeps whichever
  arrangement reads better, as every other choice on the sheet is made,
  and a tie keeps the one that clears the ring. `draw.fan_mark` counts
  a near miss apart from ink on ink, ranking it below the ink and above
  the fan's length — counted as one thing, the fan preferred a single
  leader through a letter to two that merely passed close. A fan with
  no label near it is the fan it always was, byte for byte.

## v0.35.0 — 2026-12-16

A general arrangement can be told where to put an item's balloon.

### Fixed

- **`balloon_in` on a sheet listed by sub-assembly**
  ([#75](https://github.com/MusaCAD/fabrication_pipeline/issues/75)).
  On an assembly sheet with `"items": "sub_assembly"` (#46) each item is
  one sub-assembly, ballooned once and listed by its item number, and
  `draw.balloon_plan` has always read `balloon_in` keyed by those item
  numbers. The lock checked every balloon key against the PART ids
  alone, so `"balloon_in": {"01": "section"}` on a general arrangement
  failed with `balloon_in names no such part: 01` although item 01 is on
  the sheet and the engine knows where to put it — and `balloon_in` is
  the lever the layout check's own messages point to when a leader reads
  badly where the engine put it.
  `manifest.balloon_ids` answers the one question for the lot — what
  does this sheet balloon, and what is one of them called — so the lock
  and the engine cannot disagree about it. On a sheet listed by
  sub-assembly `balloon_in`, a detail's or a local section's `balloons`,
  `balloon_sides` and `not_shown` all name ITEM numbers (an entry with
  no `item` by its drawing number, as `draw.item_groups` keys it), and
  the message says "no such item". `section.not_sectioned` is
  deliberately not one of these: a cutting plane cuts parts however the
  sheet is listed. An ordinary assembly sheet names its parts exactly as
  before.

## v0.34.0 — 2026-12-16

A procedure is drawn with the shapes it is read by.

### Added

- **Flow-chart shapes, with decision branches**
  ([#74](https://github.com/MusaCAD/fabrication_pipeline/issues/74)).
  A reader of flow charts reads the SHAPE before the words — a rhombus
  is a question, a rounded end is where the chart starts or stops — and
  a diagram sheet had uniform rectangles and arrows on a grid, so a
  decision could not be drawn as a decision, its branches could not be
  labelled as outcomes, and start and stop could not be shown at all.
  A block states `"shape"`: `process` (the default, the box every block
  has always been), `terminator`, `decision` or `io`, drawn to ISO 5807.
  The standard fixes the shapes and not their proportions: the
  terminator's semicircular ends and the parallelogram's lean are the
  usual drawing-office figures, from secondary sources rather than the
  standard's own text, and the code says so where they are stated
  (interp.).
  The symbol is sized from its own LABEL and not the other way round: a
  rhombus inscribed in a box has half its width and half its height, so
  a decision asking the same question needs twice the box — and the
  grid is still ONE cell for every block, which is what keeps the
  symbols comparable and the flow lines meeting them square. A flow
  line meets the SYMBOL and not the box round it: a rhombus's four side
  mid-points are its own vertices, and a parallelogram's sloping sides
  are met half a lean in, while its top and bottom are met on the
  column's own centre line — leaning those would draw every vertical
  arrow on the sheet as a slope.
  A connector out of a decision states an `"outcome"` (YES, NO, PASS,
  HOLD), placed at the BRANCH, beside the leg where it leaves the
  question: out in the middle of a long run it reads as the name of the
  line, which is what a connector's own `label` is. A block states an
  optional `"step"`, the number the written procedure refers to it by,
  standing beside its own symbol and claimed like every other
  annotation; one with nowhere clear to stand is a fault naming the
  block. The sheet's own `"flow"` is `right` (every diagram drawn
  before this) or `down`, which is how a procedure is read.
  The value check claims every step number and outcome — the manifest
  IS the drawing — and the lock refuses an unknown shape, a flow-chart
  symbol with connectors on it, an unknown flow, and an outcome on a
  line that does not leave a decision.
  A sheet that states no shapes is the sheet it always was, byte for
  byte. `samples/sample_flowchart.py` draws an eleven-symbol
  incoming-inspection procedure with one decision and both branches on
  A3 portrait, which is the issue's own "done when".

## v0.33.0 — 2026-12-16

A diagram sheet can carry a table — a connector pin-out, a sequence of
operation — and both checks read it back.

### Added

- **Tables on a diagram sheet**
  ([#72](https://github.com/MusaCAD/fabrication_pipeline/issues/72)).
  A diagram sheet could carry a PANEL — a heading and a numbered or
  bulleted list — and nothing else in words. The same few fields over
  and over (a way number, a signal, what it does; a step, a phase, what
  each contactor is doing) read as a list far worse than they read as a
  table, and a connector pin-out or a sequence of operation is exactly
  that.
  `tables` on a diagram sheet is a list of them, each
  `{at, heading, columns, rows}`. A table claims a band of its own in
  the region it names and stacks with whatever shares it, exactly as a
  panel and the legend do. A column is a plain name or `{name, max}` —
  the widest it may PRINT, in millimetres, past which its cells wrap,
  which is what keeps a description column from stretching the whole
  table. Every column is as wide as its own content needs; a row is its
  tallest cell plus the clearance that text needs over and under it,
  and the ink is centred in its row, because text drawn hard against
  the rule over it reads as crossed out and the rule cuts the tops off
  its capitals. The text steps DOWN for the height as well as the width
  — a pin-out is long before it is wide — never below the legibility
  floor, and a table that still does not fit fails the sheet naming
  itself and the room it needed, in millimetres.
  The value check claims the heading, every column name and every cell:
  the manifest IS the drawing, so a dropped pin could be found nowhere
  else. The layout check reads each cell's printed ink back against its
  own column as it reads the parts table's (#48), under
  `table-cell-overflows-column` — a kind of its own, since a diagram
  sheet carries no parts table and must not be told one of its cells
  overflows one. The lock asks for a region it knows, a column with a
  name and a sane `max`, rows to put under the header, and every row
  the same length as the columns: a row that does not line up with its
  header reads as the wrong values under the wrong names.
  A sheet that states no tables is the sheet it always was, byte for
  byte. `samples/sample_tables.py` draws a 14-way pin-out and an
  8-step state table on A3 landscape, which is the issue's own "done
  when".

## v0.32.0 — 2026-12-16

Every line on a diagram carries the signal type it is, with a legend
that says what each one means.

### Added

- **Line types per signal type, with a legend**
  ([#71](https://github.com/MusaCAD/fabrication_pipeline/issues/71)).
  On a system or an interconnection diagram the reader has to tell a
  high-voltage measurement line from a low-level one, a control line
  from a data link, AT A GLANCE — which is a line type and a line
  weight (IEC 61082-1). Every connector was drawn in one style and one
  weight, and there was no legend.
  `signal_types` is a list, stated once at the top of the manifest and
  inherited by every diagram sheet, or on a sheet that differs. Each is
  `{id, name, style, weight}`: `style` is `continuous`, `dashed`,
  `dash_dot`, `short_dashed`, `dotted` or `dash_dot_dot`, and `weight`
  is the PRINTED width in millimetres (0.25 by default). A connector or
  a wire states `"signal": "<id>"` and is drawn in it. The first four
  styles are MusaCAD's own Linetype enum and the rest are loaded
  LTYPEDEFs — the machinery a zone's phantom outline already uses —
  authored in printed millimetres over LTSCALE_BASE, so a style reads
  the same at every sheet scale. An item that names no signal is drawn
  with the props tail it always had, to the byte, so a sheet that names
  no style is the sheet it always was (all seven existing samples
  render identical to v0.31.0).
  The `legend` is a panel of its own — `{at, heading}` — stacking with
  the panels that share its region, showing a short SAMPLE of each line
  in its own style and weight beside the name it stands for, stepping
  its text down to the legibility floor and failing the sheet rather
  than printing over what is already there. The value check claims the
  heading and every signal name, since the manifest IS the drawing.
  The lock refuses a signal type with no id or no name, an unknown
  style, a weight the record cannot carry, a connector or wire naming a
  signal type the sheet has not got, and a sheet that draws two or more
  signal types and states no legend — a line style nobody can decode
  says nothing. `"legend": false` says outright that the set explains
  them on a sheet of its own.
  `samples/sample_signals.py` draws seven boxes, eight connectors, five
  signal types and a legend on A3 landscape.

### Fixed

- **A connector drawn across a box said nothing.** A wire run across a
  unit has been a fault since #70, because it reads as a connection to
  that unit and names a signal it has not got. The connectors — which
  have always routed box edge to box edge with one elbow, over whatever
  stood between — were never asked. One rule now covers both
  (`draw.diagram_crossed`), naming the connector, the box and the
  levers.

## v0.31.0 — 2026-12-16

Diagram sheets draw units with connectors, terminal names and pin-to-pin
wires.

### Added

- **Units with connectors, terminal names and pin-to-pin wires**
  ([#70](https://github.com/MusaCAD/fabrication_pipeline/issues/70)).
  A block diagram says which unit talks to which. An INTERCONNECTION
  diagram (IEC 61082-1) says which TERMINAL talks to which terminal,
  which is what somebody with a crimp tool in their hand needs, and the
  pipeline could not draw one: a wire could only be drawn edge to edge
  between two boxes, and a terminal could only be spelled out in a
  label.
  A block now takes `ports`, a list of its own connectors, each
  `{ref, side, ways, terminals}` — a reference designation
  (IEC 81346-2), the side of the unit it stands on, how many ways it has
  and the name of every way used. A connector that states only its
  terminals has that many ways; one with more ways than names still
  draws them all, because it really has them. `wires` then runs from a
  named terminal to a named terminal,
  `"<block>.<connector>.<terminal>"` — or to anything a connector may
  name, a block, a symbol or a symbol's own connection point, so an
  earth or a screen is reached the same way.
  The connector is drawn ON the unit's outline, its designation beside
  it and each way's name reading INSIDE the unit, where there is room
  and where nothing else is drawn: outside, the names would stand in the
  very lane the wires leave by. A terminal is a POINT on that outline
  and a wire leaves it SQUARE to its own unit, so every leg is
  horizontal or vertical and a crossing is visible as a crossing. Each
  wire that has to jog takes a LANE OF ITS OWN, spread between the two
  stubs and ordered by whichever of the two arrangements crosses less
  often — one lane for a whole bundle drew their legs on top of each
  other, and two wires drawn over each other cannot be followed at all,
  which is worse than a crossing, since a crossing at least reads as
  one. A dot marks where wires JOIN and nowhere else (IS 12032 /
  IEC 617 03-02-01). A wire run ACROSS a unit is a fault naming it: it
  reads as a connection to that unit, and names a signal it has not got.
  A unit is as big as its own connectors and names need — a 14-way
  connector cannot be fitted into the box a two-line label needs — while
  every block WITHOUT connectors keeps the one uniform size, so a
  diagram that states no ports is the diagram it always was, byte for
  byte. The value check claims every designation and every terminal
  name, and the lock refuses a connector with no designation, an unknown
  side, a name used twice, a dot in any name a wire's end is read back
  from, and a wire whose end names nothing of this sheet.
  `samples/sample_interconnect.py` draws three units, five connectors,
  thirty terminals and twelve wires on A3 landscape.

### Fixed

- **A turned label claimed unturned ink.** `musa_writer.mtext_ink` took
  no rotation, so a label reading up the sheet claimed a box lying
  across it, and nothing placed afterwards knew where the words really
  were. It now mirrors `core/text/mtext.cpp`'s own `to_world`: the
  attachment offset is taken first and the result turned about the
  anchor. An unturned label is what it always was.

## v0.30.0 — 2026-12-16

A character the sheet's font cannot draw fails the sheet.

### Fixed

- **A character the font cannot draw prints as a gap, and the value
  check passes**
  ([#69](https://github.com/MusaCAD/fabrication_pipeline/issues/69)).
  A character the built-in stroke font has no glyph for is drawn as
  NOTHING — the pen advances a full cell and moves on — so an EN DASH in
  "CONCEPT – NOT FOR MANUFACTURE" printed as "CONCEPT   NOT FOR
  MANUFACTURE", in a diagram sheet's notes and in the title block's
  DESCRIPTION, with every check green: the value check compared the text
  STORED in the .musa with the manifest, and the stored text was right.
  The layout check does not look at glyphs. So a sheet went out reading
  differently from what the manifest states, and nothing said so.

### Added

- **`src/stroke_font.py` — what the sheet can draw.** Every printable
  ASCII character and 39 drafting symbols (the degree and plus-minus
  signs, the diameter, the hole callouts, the GD&T characteristics, the
  circled material-condition modifiers), transcribed from MusaCAD's own
  `stroke_font.cpp`, whose `has_glyph` is the engine's answer to the
  same question. `tests/test_stroke_font.py` reads that file and asserts
  the table still matches it, so the two cannot drift apart in silence.
  `python3 src/stroke_font.py` prints the list; with words or a file, it
  checks them.
- **The value check reads the characters** (`unprintable`). Both sides
  of the drawn sheet at the glyph: what the manifest states, so the
  fault is named where it can be fixed; what the sheet prints, which is
  the template's own words and everything the engine composed; and every
  DIM label, whose DIMPOST is the manifest's own text. NEVER waivable —
  what the reader sees is not what the manifest says, and no reason
  makes a gap legible. Each finding names the character, its code point,
  what to write instead (`INSTEAD`: the typography a word processor
  inserts has an ASCII spelling a drawing has always used) and what the
  paper would otherwise read.
- **The lock asks first** (`manifest.glyph_problems`), where the words
  were typed: every string in the manifest, whatever states it, except a
  path or a model name (`NOT_DRAWN_KEYS`) — nothing draws those — and
  read AS THE SHEET DRAWS IT, so `%%c40` needs a glyph for the diameter
  sign and a `\U+2013` escape is caught though the manifest's own bytes
  are ASCII. `python3 src/manifest.py glyphs <manifest.json>` runs the
  same check on a manifest in the making.

A manifest whose every stated character prints is untouched: the default
template is clean and every sample sheet redraws byte for byte.

## v0.29.0 — 2026-12-16

A split balloon fan sends what it cannot carry to the other column.

### Fixed

- **A split balloon fan can still cross itself after settling**
  ([#67](https://github.com/MusaCAD/fabrication_pipeline/issues/67)).
  A fan is ordered within its OWN column, so when its leaders still
  cross after `_uncross` and `_order_against_ink` have run, the rows
  that column can offer and the order its arrows must be seen in
  genuinely DISAGREE, and no exchange of pairs settles it. On the sheet
  this was found on — the section drawn under the front view, the
  detail island beside the left column — every leader from a low knee
  to a part at the far end of the front view crossed the section, so
  the parts that had to be reached from a high knee were exactly the
  ones the fan wanted at the bottom: the crossing-free order was
  generated and then rejected, because taking it left more balloons
  unplaced than the crossing one. What was never asked again is the
  SIDE, which `balloon_sides` chooses once by how far each arrow is
  from each column.
  The balloons the fan could not get right — the ones that cross, and
  the ones it could not place at all — are now sent to the other
  column, farthest reach first (`draw.fan_trouble`,
  `draw.fan_side_moves`) and TOGETHER: moving one at a time frees the
  column it came from to take the crossing-free order, which strands
  balloons it had been able to place, so each is added to the ones
  already sent over and the whole fan drawn again. A step is kept only
  when `fan_mark` says the whole arrangement reads better
  (`draw.fan_improves`, where a tie keeps what the sheet has); the walk
  stops as soon as nothing is wrong and never runs past
  `FAN_SIDE_TRIES`; a `balloon_sides` pin is never offered, because a
  pin is a decision like `balloon_in`; and what the walk settles is the
  engine's own `chosen_sides`, kept by every fan drawn after it. On the
  issue's fixture: five `leader-crossing` findings and one balloon that
  could not be placed at all become none, with all ten balloons on the
  sheet. A fan with nothing wrong with it is never asked, so it is the
  fan it always was — every sample sheet redraws byte for byte.
  `TheRowsItSteppedOntoTest` now asserts that no two leaders cross,
  where it asserted that the crossings were reported.

## v0.28.0 — 2026-12-16

A diagram sheet is drawn with the standard graphical symbols.

### Added

- **A library of graphical symbols, and a switching matrix**
  ([#73](https://github.com/MusaCAD/fabrication_pipeline/issues/73)).
  A diagram sheet could draw a labelled box and an arrow and nothing
  else, so an electrical or interconnection diagram had to spell out in
  prose what its reader reads from a SHAPE — a contact, a link, an
  earth, a connector. `src/symbols.py` holds 26 of them as geometry,
  each drawn to the figure of IS 12032 (the Indian adoption of IEC 617,
  where the symbol number is the same in both: IS 12032 Part 3 symbol
  03-02-02 is IEC 617-3 symbol 03-02-02) and each cited by that number
  in the code. Everything is built on the module of IEC 617-1 clause 1.8
  (M = 2.5 mm), so symbols of different sizes sit on one grid; where a
  proportion the standard does not fix was measured off its figure, the
  symbol's own comment says `(interp.)`.
  A diagram sheet takes `symbols`: `{type, ref, at | of, orientation,
  value, note, span}`. A symbol is an item of the sheet like a block —
  it takes a cell of the same grid, which the grid is laid out to
  reach; it is named by its reference designation (IEC 81346-2); its
  ink is claimed, so nothing else lands on it; and its CONNECTION
  POINTS are named, so a connector ends on `-R1.a`, the point itself,
  rather than near the symbol. The designation prints above it and the
  value below, and a label with nowhere clear to stand fails the sheet
  naming it rather than being dropped in silence. Turning is by right
  angle only: a mirrored standard symbol is a different symbol (a
  socket mirrored is not a plug).
  **The matrix is not a standard symbol.** IEC 617 / IS 12032 define no
  crosspoint and no switching-matrix symbol, so `matrix` draws the
  nearest one the standard has — the crossbar selector, 09-04-11
  (general symbol) and 09-04-12 (one connecting unit) — for N `rows` by
  M `cols`, each line ending in a terminal circle with its own name and
  its own port (`row:CH1`, `col:HI`). The N x M arrangement is
  documented as the designer's own, and a crossing carries no dot:
  a dot is 03-02-01, a connection of conductors, which a matrix does
  not have until it is operated.
  The value check claims every designation, value, note, row and column
  name and pole count — the manifest IS the drawing, so a designation
  that fell off on the way to the paper could be found nowhere else —
  and the lock checks the type, the orientation, the place, the span,
  and that a wire ends on a block, a symbol or one of its own
  connection points. `samples/sample_symbols.py` draws all 26 and an
  11 x 3 matrix.

### Changed

- A diagram sheet that states no `symbols` draws byte for byte as
  before, and a sheet of symbols with no blocks at all is now allowed —
  it draws something. A connector naming nothing the sheet has is
  refused as before, in words that now name all three things an end may
  be: "which is no block, symbol or connection point of this sheet".
- `draw.prim_records` turns a primitive into ink in one place, for the
  projector and the symbol library alike, and both read a `fill` (a
  solid-filled shape: a connection dot, a plug's heavy bar) as the
  closed loop of ink it is.

## v0.27.0 — 2026-12-16

A diagram's boxes keep off the sheet's own border.

### Fixed

- **A group frame round an edge block reaches off the drawing area**
  ([#68](https://github.com/MusaCAD/fabrication_pipeline/issues/68)).
  `diagram.lay_grid` spread the boxes over the whole area, so whenever
  the computed gap came out under `MAX_GAP_MM` the grid filled it
  exactly and the outermost boxes sat ON the area's edge — which is the
  sheet's own border line, so the box merged with the frame and lost the
  side it is drawn with, and a group framing a block in the first or
  last column (or the top or bottom row) could not be placed at all:
  a diagram with plenty of room died with "the group frame round A, B
  reaches off the drawing area". The room needed outside the outermost
  boxes now comes off the area BEFORE the grid is laid out, and the gaps
  pay for it: `BOX_MARGIN_MM` on every edge, plus `group_reserve` — the
  group pad where a group frames an edge block, and the caption band on
  top of it where that group is captioned and sits in the top or bottom
  row. A diagram that genuinely does not fit says so, naming the margin
  and the frames it kept room for.

### Added

- `ink-on-border`: the layout check reads the finished sheet for the
  drawing's own ink standing within `BORDER_CLEAR_MM` of the edge of the
  room it was given, or past it — the other half of the same fault,
  which no check reported. It is asked only of a sheet that states that
  area (`ctx._ink_area`, which a diagram sheet sets): a part sheet's ink
  is placed view by view, not laid out to an area.

### Changed

- `samples/sample_diagram.py` now carries equipment tags on its blocks
  (so the row of four really does fill its area, as the reported sheet
  did) and frames the first two blocks of that row — the case that used
  to die. Its `.musa` and PDF change accordingly; `sample_sheet`,
  `sample_assembly` and `sample_zones` render byte for byte as before.

## v0.26.0 — 2026-12-16

Regions that are not parts: a phantom outline, a label, and nothing else.

### Added

- **Phantom-outline zones**
  ([#66](https://github.com/MusaCAD/fabrication_pipeline/issues/66)).
  Some of what a drawing has to show is nobody's part — a keep-out
  envelope, a clamping or contact zone on a face, the space an adjacent
  item takes. ISO 128-2 draws such a region in a long-dashed
  double-dashed (phantom) outline, and it carries NO balloon, NO
  parts-table row and NO hatch: there is nothing to number, nothing to
  order and nothing to cut. A part sheet and an assembly sheet (and
  every `sub_assembly_sheets` entry) take `zones`: `{view, shape,
  label, ...}`, stated in that view's own coordinates like every other
  annotation, on any view the sheet draws (`front`, `section`,
  `detail:<label>`, `local:<label>`). The shapes are `circle`,
  `annulus`, `rect` and `cylinder` — a cylinder states the `axis` it
  runs along, `sight` (the circle its silhouette IS from that
  direction) or `h`/`v` with a `from`/`to` span (its silhouette
  rectangle), because a ring is drawn where a ring is SEEN and an
  annulus in a side view is a misdrawing, not a feature. The outline
  goes down with the views and is handed on as the drawing's own ink,
  so leaders, dimensions and balloons all keep off a region that is not
  theirs; the label stands beside its own outline, over the view and
  clear of its ink when nothing beside it is free, and is tied back by
  a thin line where it would otherwise read as somebody else's. A zone
  whose outline reaches into another view is a fault naming it. The
  value check claims every label — with no row and no balloon, the
  label is the only thing on the sheet that says what the region is —
  and the lock asks for a view this sheet draws, a shape the engine
  knows and the numbers that shape needs.
  `samples/sample_zones.py` draws four of them on a real assembly
  sheet.

### Changed

- `.musa` files can now LOAD a linetype. MusaCAD's own enum holds
  Continuous, Dashed, Center and Hidden and nothing else, so PHANTOM is
  an `LTYPEDEF` record (v40) referenced as kFirstLoadedLinetype plus its
  place in the drawing's table, with its pattern authored in printed
  millimetres so it reads the same at every sheet scale. A sheet that
  loads one says `MUSACAD 40`; a sheet that loads none is the v14 file
  it has always been, byte for byte.

## v0.25.0 — 2026-12-16

A half section: one view, half of it cut and half of it the outside
elevation.

### Added

- **Half sections**
  ([#65](https://github.com/MusaCAD/fabrication_pipeline/issues/65)). A
  symmetric article — a turned part, a flanged cover, a stack on one
  axis — is drawn with half its section cut and the other half left as
  the outside elevation: the inside and the outside in one view, in the
  room one view takes. A part sheet's `section`, and an assembly
  sheet's, takes `"half": "left"|"right"|"top"|"bottom"`, naming the
  half of the SECTION VIEW that is cut. It is the SAME cut: fc_project
  intersects its removal box with that half space, so the two halves
  come from one solid and can never disagree about where the part ends,
  and the cut faces are clipped to the half after the nesting is settled
  — so the hatch stops at the split, each part of an assembly keeps its
  own cut area, and an uncut part (`not_sectioned`) stays whole. The
  halves are divided by a thin chain CENTRE line, drawn where the
  projection says the plane fell; the outline the projection draws there
  is taken off the sheet, from the view's ink and from each instance's
  edges, because the cut piece really does have a planar face at the
  symmetry plane and a solid line there reads as an edge the part does
  not have — and the chain line would be invisible underneath it. The
  cutting plane on the parent view runs HALF WAY across it, to the
  article's own centre line, with one end stroke, one sight arrow and
  one letter (ASME Y14.3 / ISO 128-50), except where the symmetry plane
  is parallel to that view's screen, where it appears as an area and not
  as a line and the plane is drawn full length as before. The lock
  refuses a half that is not one of the four, or a half asked for where
  there is no section. `samples/sample_half_section.py` builds a real
  model, runs the real projections and draws a complete one. A full
  section states nothing and draws byte for byte as before.

## v0.24.0 — 2026-12-16

Two from the project set: a sheet with no model behind it, and the
callouts and feature dimensions an assembly sheet could not carry.

### Added

- **A diagram sheet: boxes, arrows and words with no model behind them**
  ([#63](https://github.com/MusaCAD/fabrication_pipeline/issues/63)). A
  drawing set sometimes has to explain a SYSTEM rather than a part — a
  block diagram for review, a flow overview at the front of a set, a
  wiring scheme. Every sheet this pipeline drew was built from an
  analysed FreeCAD model, so such a sheet could not be made through it at
  all, and one drawn elsewhere lost the project's title block, the paper
  handling and both checks with it. A manifest now states
  `diagram_sheets`: labelled **blocks** on a simple grid (`at`) or a
  left-to-right **flow**, every box one size; **connectors** with a
  one-way, two-way or plain arrow, joined straight within a row or a
  column and by ONE elbow otherwise, so every leg is horizontal or
  vertical and two arrows crossing is visible as a crossing, with a short
  label beside the longest leg; **text panels**, numbered or bulleted, in
  a named region (right/left/top/bottom), wrapping to their band and
  stepping down in size but never below the legibility floor; and an
  optional **group frame** with a caption. The sheet takes the paper it
  asks for on that paper's own title block, goes through the same Layout
  engine and the same zero-overlap rule, and is read by the value check
  (every stated label, caption, item and note — the manifest IS the
  drawing, so a dropped label could be found nowhere else) and the layout
  check. It has no scale, so it is plotted 1:1 and SCALE reads **NTS**.
  A diagram that does not fit DIES naming what did not fit, in
  millimetres, rather than drawing over the title block. `/draw` asks for
  no analysis and runs no projection when the manifest states nothing but
  diagrams, and says so when a manifest draws nothing at all. New module
  `src/diagram.py` (the geometry, testable without a sheet),
  `draw.build_diagram_sheet` (the ink and the collision ladder),
  `diagram.problems` at the lock, `verify.check_diagram`, and
  `samples/sample_diagram.py`, which draws and plots a complete one.


- **Text callouts and feature dimensions on an assembly sheet**
  ([#64](https://github.com/MusaCAD/fabrication_pipeline/issues/64)). A
  balloon names a PART. Naming a FEATURE — "TERMINAL 1", "KEEP CLEAR",
  "GASKET FACE" — or sizing one — a pitch circle, a pin diameter, a
  height above a face — could not be done on an assembly sheet at all:
  `callouts` existed only on part sheets, and an assembly dimensioned
  its overall width and height and nothing else. An assembly sheet, and
  every `sub_assembly_sheets` entry, now takes `callouts` and
  `location_dims` keyed to the views its balloons already name —
  `front`, `section`, `detail:<label>`, `local:<label>`. They are the
  part sheets' own machinery, so every leader rule applies unchanged;
  they go down before the balloons, and a callout's leader joins what a
  knee ROW must keep off, exactly as the cutting plane's sight arrows
  do. A dim on a detail is authored in the parent's true millimetres and
  reads true through that detail's DIMLFAC.
- **A location dim may say what it measures** (`"post"`, also
  [#64](https://github.com/MusaCAD/fabrication_pipeline/issues/64)): a
  DIMPOST with `<>` where the measurement goes — `"%%c<>"` for a
  diameter, `"<> PCD"` for a pitch circle, `"%%c<> PCD"` for both. The
  value is still the def-point distance, because MusaCAD composes prefix
  + measurement + suffix and nothing replaces the middle; reference
  brackets and a tolerance compose INTO it, so a dim with no post is the
  dim it always was, byte for byte. The engine lays out the composed
  label (it is what has to fit between the extension lines) and the
  value check reads the post WITH the value, as it reads a tolerance
  with one — a pitch circle printed as a bare length is a different
  statement. `samples/sample_assembly.py` draws and plots a complete
  sheet: a plan view and a section, three part numbers, four callouts
  and four feature dimensions, one of them a pitch circle on a 2:1
  detail.

### Fixed

- **A toleranced dimension was called a reference dimension** by the
  layout check, which says the vendor need not hold it. Only a BRACKETED
  value is a reference value (#37); a post may equally carry a tolerance
  (#41) or say what the dimension measures (#64), and each is now named
  as the reader sees it.
- **`leader-near-text` reported gaps wider than its own clearance**: the
  test inflated the label's rect by `LEADER_TEXT_CLEAR_MM` in x and in
  y, which reaches 1.41 times it at the corners, so a leader passing one
  was reported as "1.34 mm — closer than the 1.0 mm two marks need to
  read apart". What the message says is now what is measured. The five
  real cases issue #61 was found on are all well inside it and still
  report.

## v0.23.0 — 2026-12-16

Seven from the sslxbt set: the pipeline's own furniture drawn over the
drawing's own marks, a dimension line in the revision table, a manifest
that locked a dimension it could not draw, two callouts reading as one,
and a message that named a file nothing had written.

### Added

- **A minimum clearance between a leader and a label it passes**
  ([#61](https://github.com/MusaCAD/fabrication_pipeline/issues/61)).
  `leader-across-text` has asked since issue #36 whether a leader ENTERS
  somebody else's label, which at print resolution and with the pen's
  own width is already too late: five leaders on the set came within a
  millimetre of a label that names something else — 0.67, 0.77, 0.83,
  0.93 and 0.94 printed mm — and every check passed. `leader-near-text`
  reports one closer than `LEADER_TEXT_CLEAR_MM` (1.0); the next pair up
  on the same set stands 1.65 mm apart and reads perfectly. A cutting
  plane's letter and its own sight arrow are measured as ONE mark, since
  a leader threading the gap between them reads as labelled by the
  letter. The callout ladder asks the same question before it takes a
  rung (`Layout.near_label`, scored with the extension lines and the
  arrowheads in `place_callouts`), which cleared the M5 vent note on
  WQ-SSLXBT-TF07A-12. A balloon fan's ROWS are not stepped round for it
  — the sight arrows and the pictorial already settle those for the
  whole column at once, and a balloon the drawing does not carry is
  worse than one that is hard to read (issue #30) — so where no row is
  clear the sheet says so.
- **Two labels that read as one callout**
  ([#59](https://github.com/MusaCAD/fabrication_pipeline/issues/59)).
  On WQ-SSLXBT-TF07A-13 a `%%c40` naming the outside of a disc and the
  `THRU` of the bore beside it printed 2.0 mm apart on one line — one
  space of the stroke font — and read as `%%c40 THRU`, a bore 40 across
  that the part does not have. `annotation-crowded` measures in every
  direction at the clearance two blocks of text need, which is narrower
  than this and did not fire: along a line the eye runs from one label
  to the next, so the gap they need is a READING gap and it scales with
  the letters. `labels-read-as-one` reports a pair sharing a line closer
  than `READ_GAP_FRAC` (1.24 text heights, two spaces); the nearest
  legitimate pair on the same set stands 1.56 heights apart.
- **An annotation under the pictorial, and a label inside a detail**
  ([#56](https://github.com/MusaCAD/fabrication_pipeline/issues/56),
  [#62](https://github.com/MusaCAD/fabrication_pipeline/issues/62)).
  `annotation-hidden` (never waivable) reports a label or a sight arrow
  under the opaque stamp, and `label-inside-detail` a label standing
  inside somebody else's enlargement circle.

### Fixed

- **The pictorial and a detail's island placed over the cutting plane's
  own marks**
  ([#56](https://github.com/MusaCAD/fabrication_pipeline/issues/56),
  [#62](https://github.com/MusaCAD/fabrication_pipeline/issues/62)). On
  WQ-SSLXBT-TF07A-22, -24 and -25 the shaded pictorial was stamped over
  the letter "A" beside the cutting plane's sight arrow and over the
  arrowhead itself, so the letter printed NOWHERE: the section read
  "SECTION A-A" and the view it is cut from did not say where A was. On
  -23 detail B's boundary circle was drawn round the plane's letter at
  the other end of the view. Both have one cause — the pictorial and the
  detail islands are placed by the layout ladder BEFORE the plane is
  drawn, so its marks were not claims yet. `cutting_plane_zones` runs
  the real `cutting_plane` against a probe layout and hands back the
  rects it will claim, which both sheet builders pass to `pictorial_box`
  and `place_detail_view` as `zones`: no second copy of the geometry, so
  the reserved spot and the drawn mark cannot disagree.
- **A dimension line drawn through the revision table**
  ([#57](https://github.com/MusaCAD/fabrication_pipeline/issues/57)).
  The check that exists for ink in the furniture (issue #47) read the
  sheet's LINE, POLYLINE, ARC and CIRCLE records, and a dimension draws
  none of those — MusaCAD composes its dimension line and its extension
  lines from the DIM record at plot time. It reads `dim_ink` too now and
  names the dimension it belongs to. The engine's half: `_place_dim`
  tests the dim LINE's band against `Layout.on_block`, since the band
  test ignores the "reserved" claims the template's blocks are made as.
- **A location dim with no side locked, and then crashed /draw**
  ([#58](https://github.com/MusaCAD/fabrication_pipeline/issues/58)). A
  `location_dims` entry with no `side` passed the lock and died in the
  candidate ladder with a KeyError, on a manifest the pipeline itself
  had declared locked. Which side a length is dimensioned on is a
  DECISION — it is what keeps the dimension clear of the next view — so
  `manifest.location_dim_problems` asks for it by name, with the sides
  the dim's own orientation takes, and /draw asks again before it draws
  anything, because it may be pointed at any manifest file.
- **`/analyse --out` naming a file nothing had written**
  ([#60](https://github.com/MusaCAD/fabrication_pipeline/issues/60)).
  The stamped name was composed a second time for the message, so every
  `--out <name>` run reported a stamped path that does not exist. A
  drawing set copies that path into each manifest's `analysis`, which is
  what /draw and the lock read back (issue #45), so it is not
  decoration. The message names the file the copy was written from.

## v0.22.0 — 2026-12-15

Four from the sslxbt set: a drawing set whose every sheet showed the
whole product, a balloon fan that could not pass over the cutting
plane's letter, a symmetric tolerance that printed its control code, and
a cut area that printed as an empty outline.

### Added

- **A pictorial per sheet of a set**
  ([#52](https://github.com/MusaCAD/fabrication_pipeline/issues/52)).
  `shaded.py` rendered one assembly job — the manifest's own
  `assembly_file` — and the builder stamped that image on every assembly
  sheet, so each sub-assembly sheet of a set carried a picture of the
  whole product instead of the article it draws. Each assembly sheet is
  keyed by its own tag now (`assembly` for the general arrangement,
  `sub0`, `sub1`, ... per `sub_assembly_sheets` entry): shaded.py
  renders one job per sheet from the document THAT sheet draws, and
  sheets.json names the file the layout reserved room for, so /export
  stamps what was planned and fails loudly on a render that is not
  there. The only lever before was `"pictorial": false` on every entry.
- **An empty hatch reported off the finished sheet**
  ([#55](https://github.com/MusaCAD/fabrication_pipeline/issues/55)).
  `layout_check` reads every ANSI31 hatch record back and reports
  `hatch-empty` for one whose boundary no line of its own pattern falls
  inside — the pitch is fitted as the sheet is drawn, and this is the
  reading that says it printed.

### Fixed

- **A balloon fan that kept off a box the letter is not in**
  ([#53](https://github.com/MusaCAD/fabrication_pipeline/issues/53)). On
  the hull trim stack's A3-landscape sheet the leader of balloon 14 ran
  through the cutting plane's right-hand "A", and the fan would not pass
  that row over although the column had a dozen free rows. `fan_rows`
  and `knee_spoilt` read `Layout.labels`, and `detail_marker` recorded
  the CLAIM it reserved for its letter rather than the ink the letter
  draws, two thirds of a millimetre lower: a balloon beside the detail's
  own circle then looked spoilt at EVERY row, no row cleared the whole
  fan, and the skipping was abandoned for all of them. The letter's own
  ink is recorded now, so what the fan keeps off is where the letter is.
- **A symmetric tolerance that printed its control code**
  ([#54](https://github.com/MusaCAD/fabrication_pipeline/issues/54),
  [MusaCAD#164](https://github.com/MusaCAD/MusaCAD/issues/164)).
  `"tol_sym": 0.1` wrote DIMPOST `<> %%p0.10` and the sheet read
  `49 %%p0.10`: MusaCAD runs a dimension's own prefix and suffix through
  its code substitution and a STYLE's DIMPOST through nothing. The
  pipeline writes the GLYPH into DIMPOST now (`musa_writer.
  substitute_text`, which mirrors MusaCAD's own table), and the manifest
  and the pipeline go on spelling it `%%p`. The value check compares
  both sides AS THE SHEET PRINTS THEM, so a code that was never expanded
  can no longer match the code the manifest states; and a `%%` code left
  in a composed dimension label is an `unrendered` finding of its own,
  which no waiver covers.
- **A cut area that printed as an empty outline**
  ([#55](https://github.com/MusaCAD/fabrication_pipeline/issues/55)). A
  section plane crossing a radial M4 screw cuts a 4 mm disc — 2 mm on
  paper at 1:2 against an ANSI31 pitch of 3.175 mm — and the plotted
  section showed a plain ring with nothing in it, which a reader takes
  for a bore, with the balloon's own dot (ISO 6433) sitting inside what
  looks like a hole. Eighteen cut areas on the sslxbt set carried one
  hatch line or none; eleven carried none. The pitch is fitted to the
  region now — halved, which keeps the six styles apart, until it holds
  a couple of lines, down to a floor where hatch stops reading as hatch
  — and a region that holds none even there is filled solid, as a thin
  cut is. The same rule covers an assembly section, a detail of one and
  a part sheet's own; a region that already read is untouched.

## v0.21.0 — 2026-12-13

Five from the sslxbt set: a section that did not cut what was far from
its plane, a column pin the fan read in the other spelling, fan leaders
that crossed across the views sharing a column, tolerances on the
dimension line, and a WEIGHT cell the manifest may state.

### Added

- **A tolerance on the dimension line**
  ([#41](https://github.com/MusaCAD/fabrication_pipeline/issues/41)). A
  location dimension printed its measured value and nothing else, so a
  toleranced length — a groove width 3.6 +0.2/0, a step height
  0.28 +0.03/0 — had to be written in a leader note instead, away from
  the extension lines that show what is measured. A location dim now
  takes `"tol": "+0.2/0"` or `"tol_sym": 0.05` (printed `%%p0.05`), and
  a view's automatic overall dimensions take `extents_tol` /
  `extents_tol_sym` by axis or by view (`"tol"` / `"tol_sym"` inside an
  assembly's `extent_dims`). The tolerance is the dimension STYLE's
  DIMPOST, as the reference brackets are, so what stands in front of it
  is the measured def-point distance and nothing else — a toleranced
  value can no more be faked than any other. The value check reads the
  two as ONE claim: a dimension that prints `0.28` without its `+0.03/0`
  is a `changed` finding, because it reads as a size nobody has to hold
  to. A tolerance cannot sit on a reference value (held by nothing) or a
  basic one (controlled by its position tolerance), and no dimension
  carries two; the lock says so.
- **A WEIGHT cell the manifest may state**
  ([#43](https://github.com/MusaCAD/fabrication_pipeline/issues/43)).
  The cell was always computed from the modelled solid's volume and its
  material's density, which is right for a part drawn as itself and
  wrong for a sheet that draws one REPRESENTATIVE of several — a
  tabulated drawing whose variants differ in size, a kit row whose model
  is one disc of eight. `"weight": "SEE KIT TABLE"` (or `"174 g (KIT)"`,
  or per row as SIZE and REMARKS may be) replaces it with the words that
  are true, on the part's own sheet and on the assembly's table; the
  computed value is then not compared at all, the `weight-unknown` fault
  is not raised for a row that states its own, and a hardware group row
  prints only what every member of it states. The value check claims the
  stated text, which may well carry a number of its own.

### Fixed

- **A section that did not cut what was far from its plane**
  ([#49](https://github.com/MusaCAD/fabrication_pipeline/issues/49)). An
  uncut part running through cut parts — a screw in its hole, a rod
  through a disc stack, a pin in a knuckle — was drawn with no outline
  of its own: `section_cut` built its half-space from a slab four times
  the part's own extent CENTRED ON THE PLANE POINT, so a part far from
  that point kept all of its volume and was classified hidden. The slab
  is now built from the shape's own corners in the plane's frame, so
  every part is cut by the plane that cuts the assembly. And a part the
  drawing LISTS but draws no ink of its own for in a view meant to show
  it is reported (`part-<pid>`): a balloon pointing at an edge the part
  shares with its neighbour names the wrong part.
- **A column pin the fan read in the other spelling**
  ([#50](https://github.com/MusaCAD/fabrication_pipeline/issues/50)).
  `balloon_sides` pins were keyed by the manifest's own P.NO. string
  while the fan looked them up by the number as DRAWN, so every pin on a
  part numbered `"07"` was dropped in silence and the balloon took
  whichever side the engine preferred. Pins are matched as the drawing
  prints them now, at the lock and in the fan, and a pin the sheet
  cannot keep — an unknown P.NO., one the plan balloons elsewhere, one
  made when the fan came out as a single column — is a fault naming it
  and why, because a pin is a decision.
- **Fan leaders that crossed across the views sharing a column**
  ([#51](https://github.com/MusaCAD/fabrication_pipeline/issues/51)). A
  single column was ordered by landing height alone and never settled,
  so a column carrying balloons for a DETAIL and for the section below
  it crossed its own leaders; and a balloon stepped down the column for
  a view in its way could land below the balloons ordered after it, with
  nothing re-ordering the fan afterwards. One column is one fan now,
  whatever views its arrows land in: the arrangements are drawn and the
  sheet keeps the one that reads better (the balloons it could not
  place, then the ones it had to fault, then the leaders that cross, then
  the leaders on ink or a row they should not be on, and only then the
  total length), and a tie keeps today's fan, so a fan nothing improves
  is the fan it always was. The fan also keeps off the pipeline's own
  captions and letters, as it keeps off the sight arrows — a detail at
  the left of the sheet ran every leader of its column up through
  "DETAIL B (5:1)" — and when the column is not long enough for the
  skipping that would take, the plain rows are kept and the sheet says
  which balloon pays for it.

## v0.20.0 — 2026-12-13

Three from the sslxbt set: a drawing SET from one manifest, a section that
ran into the parts table unreported, and a REMARKS cell that overflowed
its column and the border unreported.

### Added

- **A drawing set from one manifest**
  ([#46](https://github.com/MusaCAD/fabrication_pipeline/issues/46)).
  v0.19.0 could read any assembly document as the top one, but a set of
  sheets still meant one working copy per sub-assembly — reports/,
  manifests/ and output/ are one per copy — and nothing tied the sheets
  together. `sub_assembly_sheets` is now a LIST of further assembly
  sheets in the same manifest, each naming the document it draws, the
  analysis /analyse wrote for that document (a sub-assembly's cut plane
  and scale are read from ITS OWN bbox, which the product's analysis does
  not carry), and its own drawing number, description, scale, paper,
  section, details and balloons. The same builder draws them all, so each
  sheet of a set gets every rule a single assembly sheet has, and each
  lists and balloons only the parts its own document uses.
- **A general arrangement listed and ballooned by SUB-ASSEMBLY**
  ([#46](https://github.com/MusaCAD/fabrication_pipeline/issues/46)).
  `assembly_sheet.items: "sub_assembly"` makes each item of the GA one
  sub-assembly: one table row carrying its item number, its description,
  how many of it the product uses and the drawing number of its own
  sheet — which is what sends the reader there — and one balloon on the
  view, with no rows and no balloons for its parts, which are listed on
  that sheet. A sub-assembly used twice is one row of two, as a part used
  twice has always been one row of two. The view's instances are
  collapsed per item before anything is placed, so the ink a balloon's
  arrow must land on is "this sub-assembly's and no other's" and every
  landing test downstream asks the right question unchanged. An entry may
  state its own MATERIAL, SIZE, WEIGHT and REMARKS cells; unstated, the
  REMARKS cell reads "SEE DRG".
- **Different REMARKS on the part's own sheet and in an assembly table**
  ([#48](https://github.com/MusaCAD/fabrication_pipeline/issues/48)). A
  part's `"size"` and `"remarks"` may now be a map — `{"sheet": "...",
  "assembly": "..."}` — because the two rows are read by different
  people: the assembly's reader wants the kit, the part's own sheet wants
  the stock it is cut from. A plain string still means both, byte for
  byte. The lock refuses a value that is neither, an unknown row key, and
  a map that states nothing for either row.

### Fixed

- **A section drawn into the parts table, and nothing reporting it**
  ([#47](https://github.com/MusaCAD/fabrication_pipeline/issues/47)). On
  a crowded sheet `place_views` kept the top headroom and gave the bottom
  reserve away, so the section was drawn over the parts rows — 64.8 sheet
  units into the band, the whole of it, measured on the fixture. The
  bottom reserve is now a HARD limit: the view group is clamped to the
  table's top edge, and a sheet with genuinely no room fails naming the
  table, the rows and the levers (a smaller scale, a bigger sheet, a
  continuation sheet) rather than drawing over it.
- **The layout check reads the furniture it stands on**
  ([#47](https://github.com/MusaCAD/fabrication_pipeline/issues/47)).
  The check treated the whole parts-table band and every title-block
  rect as the pipeline's own furniture and dropped the ink there, so view
  ink inside them was reported by nothing. The pipeline now records which
  entities it drew as furniture (the template, the parts rows, the dates)
  and the check reads any OTHER ink overlapping the parts table, the
  title block or the revision table as `ink-in-furniture`, naming how
  far into it the deepest ink reaches.
- **A REMARKS cell that overflowed its column and the border**
  ([#48](https://github.com/MusaCAD/fabrication_pipeline/issues/48)). An
  81-character remark was wrapped to two lines at the text floor and
  DRAWN ANYWAY, 2.6 times its column wide, across the cells beside it and
  out past the border — reported only in `layout.unresolved`, which
  /export never read, so a later /export plotted and delivered the sheet
  with a clean layout report. Cells now wrap HARDER before they give up
  (a comma-separated remark may break inside a part, the comma kept on
  the word it followed), the layout check measures every table cell's own
  printed ink against its column (`parts-cell-overflows-column`, naming
  the column, both widths and the text), and /export refuses any sheet
  drawn with something the engine could not place — there is no waiver
  for an annotation the sheet does not carry.

## v0.19.0 — 2026-12-13

Two from the sslxbt set: where the balloon columns go, and how to balloon
a part no view shows. Plus the answer to a question the set raised — yes,
a sub-assembly can be drawn on its own — and the plumbing it needed.

### Added

- **Local (broken-out) sections on an assembly sheet**
  ([#45](https://github.com/MusaCAD/fabrication_pipeline/issues/45)). A
  part no view shows — a vent screw and its bonded seal inside an end
  plug and behind the cut plane, a hinge pin in a boss, a radial screw at
  an angle the one section plane never passes through — had nowhere to
  put a balloon: its arrow landed on an edge it shares with the part
  around it, which names the wrong part.
  `assembly_sheet.local_sections` cuts the article where that part is:
  the assembly projected along the front view's own sight with the
  material in front of a plane at `depth_frac` removed, clipped to a
  region of the view, drawn IN PLACE inside a continuous thin freehand
  boundary (ISO 128-50 — a local section carries no cutting-plane line
  and no letter) and hatched as the section is, each cut part told from
  its neighbour. The view's own ink in the region goes with the material,
  instance edges and all, so no balloon lands on ink the sheet no longer
  draws. The cut is a view of its own for the balloons (`local:<label>`,
  which `balloon_in` may name) while its ink counts as the front view's
  for any leader reaching past it.
- **"NOT SHOWN, SEE NOTE"**
  ([#45](https://github.com/MusaCAD/fabrication_pipeline/issues/45)).
  When no cut can reach a part, `assembly_sheet.not_shown` lists it: no
  balloon anywhere, the parts-table row reading "NOT SHOWN, SEE NOTE",
  and the lock refusing the sheet unless it carries a fab note for that
  row to point at. The fault for a part nothing shows now NAMES it and
  the levers rather than reading `balloon-07-no-view-shows-it`.
- **`assembly_sheet.balloon_sides`**
  ([#44](https://github.com/MusaCAD/fabrication_pipeline/issues/44)).
  `"one"`, `"both"`, or `{"left": ["07"], "right": ["12"]}` to pin a part
  number to a column, kept whatever it costs — as `balloon_in` pins a
  view.
- **A drawing set from one model**
  ([#45](https://github.com/MusaCAD/fabrication_pipeline/issues/45)).
  `/analyse <dir> <sub_assembly.FCStd>` reads any assembly document as
  the top one — confirmed on a real sub-assembly fixture: its own
  instances, its own joints, its own parts and its own bbox — so a set is
  a general arrangement plus a sheet per sub-assembly. The file may now
  sit in a folder of the model directory (only its name used to reach
  FreeCAD). Each run keeps an immutable copy of its analysis, named by
  `--out <name>`, and the manifest records which run it was proposed
  from; /draw and the lock checks read that one, so a set's manifests
  redraw against their own models. A manifest naming none reads
  reports/analysis.json exactly as before.

### Fixed

- **Balloons all took one column on a long view**
  ([#44](https://github.com/MusaCAD/fabrication_pipeline/issues/44)). The
  fan split in two only when one column could not hold the balloons, so
  on a long slender article drawn across the sheet — the float at 1:2 on
  A2 landscape — the column on the right gave a part at the LEFT end a
  leader the whole length of the view, through four of its neighbours'
  leaders, while the left of the sheet stood empty. Both arrangements are
  drawn now and the sheet keeps the one that reads better: the balloons
  it could not place, then the placements it had to fault, then the
  leaders that cross, and only then the total leader length. A tie keeps
  the single column, so a fan that was already short is unchanged, byte
  for byte.

## v0.18.0 — 2026-12-13

Five from the sslxbt set: what a detail draws and dimensions, reference
dimensions, symmetry, and the two parts-table cells nobody could fill.

### Added

- **Reference (auxiliary) dimensions**
  ([#37](https://github.com/MusaCAD/fabrication_pipeline/issues/37)). A
  size that other dimensions already define — an overall length that is
  the sum of a chain, a span one dimension and a radius fix — is given
  for information, in brackets, with no tolerance (ISO 129-1). A
  location dim takes `"ref": true` and a view's automatic overall
  dimensions take `"extents_ref": ["h"]` (or `{"section": ["w"]}`, or
  `"ref"` inside an assembly's `extent_dims`), where before they could
  only be switched off all together. The brackets are the dimension
  STYLE's DIMPOST, so what stands between them is the measured
  def-point distance and nothing else. The value check claims it as a
  `reference dim` and reads the brackets both ways round — a reference
  value printed plain reads as a requirement, a required value printed
  in brackets reads as something nobody has to hold — and the layout
  check names it "the reference dimension (42)". BASIC and REFERENCE
  are exclusive, and the lock says so.

- **Symmetry, and widths as features of size**
  ([#38](https://github.com/MusaCAD/fabrication_pipeline/issues/38)).
  The ISO 1101 three-bar symbol, and `<kind>_w<width>` as a frame and
  datum target: two parallel faces — a plate's thickness, a slot's
  width, a tongue in a groove — whose datum is the median plane between
  them. What carries a width on a sheet is its own location dimension,
  so the frame attaches under it and the datum triangle stands in line
  with it, in place of one of its arrowheads. A width no dimension
  measures fails at the lock and at /draw, and a frame symbol the
  writer cannot draw is refused at the lock instead of failing the
  sheet mid-draw.

- **SIZE and REMARKS per part**
  ([#39](https://github.com/MusaCAD/fabrication_pipeline/issues/39)).
  Both cells always printed "-", and for a part with no sheet of its own
  that row is the only place the vendor learns its size and how it is
  made. Optional `"size"` and `"remarks"` fill them, on the assembly
  table, a continuation sheet and the part sheet's own row; a hardware
  group row states only what every member states, keeping its item
  count; and the value check counts them as stated, since they carry
  numbers and tolerances.

- **A part-level `suppress_radii`**
  ([#36](https://github.com/MusaCAD/fabrication_pipeline/issues/36)): a
  view mapped to radii in true millimetres, for a feature the sheet
  dimensions somewhere else.

### Fixed

- **A parent view dimensioned the circle its detail dimensions**
  ([#36](https://github.com/MusaCAD/fabrication_pipeline/issues/36)). A
  small bore called out on a DETAIL of a section still got the engine's
  own diameter dim on the section: dimensioned twice, to two
  precisions, with the stray leader running through the detail's own
  letter on a small parent view. A callout's `suppress_radii` silences
  a radius in the callout's own view, and a detail's callout lives in
  "detail", so nothing could reach the parent. Every radius the detail
  dimensions is now suppressed on the view the region was taken from —
  but only when every circle of that size lies inside the region, so
  four holes with one of them enlarged are still three holes the parent
  dimensions.

- **A detail of a section drew the lines the section leaves out**
  ([#40](https://github.com/MusaCAD/fabrication_pipeline/issues/40)).
  `detail_job` clipped the parent's hidden edges whatever the parent
  was, so an enlargement showed ink its own parent does not: a 0.5 mm
  ring turned on a domed end read as an insert sunk into the part. A
  detail now draws hidden edges only where its parent does — the front
  view and the end view, not a section or a flat pattern — in the one
  place that builds a detail job, so both sheet kinds and a
  continuation sheet's details obey it.

- **A leader could run through somebody else's label**
  ([#36](https://github.com/MusaCAD/fabrication_pipeline/issues/36)).
  The engine tests a rung against other leaders, against dimension ink
  and against the views' own ink, and never against the text already on
  the sheet. The layout check reports `leader-across-text`; a label
  standing at the leader's own knee is its own and is not reported.

## v0.17.2 — 2026-11-29

A part sheet that says it has no room for a pictorial.

### Fixed

- **`"pictorial": false` crashed /draw on a PART sheet**
  ([#35](https://github.com/MusaCAD/fabrication_pipeline/issues/35)). The
  option was added for a crowded assembly sheet and documented for part
  sheets too; the sheet drew correctly — the box unreserved, the corner
  drawing area again — and then died writing its own entry in
  sheets.json, because the part branch always wrote a `stamp` with
  `list(rect)` and a sheet with no pictorial has no rect. The assembly
  branch had guarded it since the option was added. Both now go through
  one `draw.stamp_entry`, which writes no `stamp` key at all for such a
  sheet; /export already read the key only when it was there. Found by
  the first real use of the option on a part sheet: a demonstration
  drawing made to plot identically under `musacad --plot`, which stamps
  no rasters.

## v0.17.1 — 2026-11-28

A bend table that told the vendor to fold the wrong way.

### Fixed

- The bend table's DIR column printed SheetMetal's `invert` flag as
  UP/DOWN. `invert` is an INPUT, and its sense depends on which edge the
  wall grows from: on one part invert=False folds toward +Z and on the
  next toward -Z. So the column read UP for a bend that goes AWAY from
  the face the sheet shows on seven of a project's nine formed parts,
  with nothing on the sheet to tell them apart — and a formed part bent
  the wrong way is scrap.
- **The column is gone.** `fc_shapes.bend_features` now MEASURES which
  way the material went, from the feature's own bounding box against its
  parent's, but that establishes only the FIRST bend of each chain: a
  sibling has already grown the box, so 16 of the project's 25 bends came
  back unknown and would have fallen back to the very flag being
  replaced. A direction that is right two thirds of the time, with
  nothing on the sheet to say which rows those are, is worse than none.
  The table is NO. / ANGLE / IN. R / FLANGE, the fold directions are in
  the folded views the sheet already draws and in the STEP that ships
  with it, and `toward` is recorded per bend for whatever can later
  establish the rest.

## v0.17.0 — 2026-11-28

A blank that earns a sheet of its own.

### Added

- `"split": "flat"` on a part gives its developed blank a SHEET OF ITS OWN
  under the same drawing number — SHEET 1 OF 2 keeps the folded views,
  SHEET 2 OF 2 is the blank alone, full height, with the callouts and
  dimensions authored against `"flat"` and the bend table that belongs
  with it. Each sheet plots to its own PDF and the two merge back into the
  drawing's file, the way a two-sheet drawing already did (issue #24), so
  CLAUDE.md's "i OF n" finally means for a part what it has always said.
  A part can run out of callout COLUMN long before it runs out of paper:
  the folded views and the blank are stacked on one sheet and share one
  column, and it is the blank's hole families that need naming. The
  project's own box reached eleven of them and no arrangement read —
  every spare rung belonged to somebody else, and moving families into
  the notes to make room took the sheet the other way until its own view
  caption had nowhere to go.
- A continuation sheet draws ONE view, which becomes its front view and
  takes the whole drawing area and the whole column
  (`_compose_part_sheet`'s `_single_view`). The sheet that keeps the
  folded views declares it too: the composer takes the flat PROJECTION
  whenever one exists and never asked whether the flat pattern was
  enabled, so disabling it left the blank on both sheets.
- `"split"` is refused on a part with no flat pattern, and for any view
  but the blank, rather than drawn wrong.
- Every finding names the SHEET, not just the drawing: a split drawing's
  two sheets share a number, so "ENC-01: ..." twice over read as one
  sheet carrying both sheets' faults.

## v0.16.11 — 2026-11-27

A sheet the engine placed and its own check refused.

### Fixed

- `Layout.collides` kept a flat 0.8 mm from every claim, while the layout
  check's `annotation-crowded` test — written against "the clearance the
  ENGINE keeps between its own annotation claims" — has since issue #33
  demanded `max(CROWD_MM, CROWD_FRAC x the label's own height)`, which is
  1.28 mm for an ordinary 3.2 mm callout. So the engine could place a
  callout 1.20 mm from a view caption, accept the placement, and then
  fail the finished sheet for it. There was no lever: the caption goes
  where its view goes, and every rung the callout was offered was equally
  legal, so the sheet could not be drawn at all. `place_callouts` now
  asks for the readability clearance and `collides` takes a `pad`; every
  other claim still asks the old question, so a view or a table tight
  against its neighbour keeps the spot it had.

## v0.16.10 — 2026-11-27

A second leader onto the feature a callout already named.

### Fixed

- A callout may list the radii to silence in its view (`suppress_radii`)
  and may silence its own (`suppress_dia_dim` with `circle_r`). The two
  were read as ALTERNATIVES, so a callout carrying both kept the engine's
  own diameter dim for its own circle whenever the list did not happen to
  name that radius — a second annotation onto the very feature the callout
  names. On a roomy sheet it is a diameter dim beside the ring; on a
  crowded one the engine cannot fit the label there and reaches out with a
  LEADER instead, from wherever it can find a knee. On the project's own
  sheet 01 that put a bare `%%c6.60` leader across the part from the other
  side, through a gland and across three extension lines, pointing at the
  hole whose callout already read `%%c6.60 SMA BULKHEAD`. The layout check
  duly reported the crossing — so the fault named a leader nobody had
  asked for, and the obvious reading was that the sheet had run out of
  room. Both keys now apply (draw.place_callouts).

## v0.16.9 — 2026-11-27

A magenta annotation with a black arrowhead.

### Fixed

- **A feature-control frame's leader was magenta and its arrowhead black.**
  `arrowhead()` took no props at all, so every caller got the drawing's own
  ink. That is right for the cutting plane's sight arrows, which is why it
  stays the default, but an annotation's arrowhead has to carry its own
  annotation's props. The FCF leader now passes them, and the colour-scheme
  rule -- annotation magenta, drawing black -- holds on every record.

## v0.16.8 — 2026-11-27

The other path a dimension's value could print across the part.

### Fixed

- **`dim_circles`' LEADER FALLBACK never tested its label against the drawn
  ink.** v0.16.4 put that test on the angled-dimension path and on the extent
  and location dims, but a diameter that falls through to a leader is placed
  by a second path, and there the strict pass checked the LEADER against the
  view and the label against other annotations -- never the label against the
  view. A `%%c6` printed straight across the hole cluster it pointed at, on
  both views of a real sheet, and every check passed it. The strict pass now
  skips a knee whose value would land on the part, and if no knee keeps it
  clear the dimension is still drawn and the sheet reports
  `dim-label-on-ink`.

## v0.16.7 — 2026-11-27

A dimension ending inside the opaque pictorial.

### Fixed

- **A dimension could run its extension line into the pictorial frame and
  stop there.** The box claimed kind `"reserved"` alongside the parts-table
  band, and the dim-band test ignores `"reserved"` by design, so nothing
  stopped a dimension reaching into it. The stamp is opaque, so that part of
  the dimension is not printed at all -- the same class of fault as a leader
  hidden under it. The box now claims its own kind, which the band test does
  not ignore, while the centring sum still excludes it so the frame does not
  drag the views off centre.

## v0.16.6 — 2026-11-27

The row rule printing through the material it names.

### Fixed

- **v0.16.2's cell-margin fix made the overflow six times worse.** MTEXT's
  `line_spacing` is a MULTIPLIER on its own 5/3 base pitch, not the pitch, so
  setting it to 1.2 gave 2.0 h of leading where 1.2 h was intended. Two lines
  then stood 37.5 units tall in a 30-unit row and the row's top rule printed
  through the middle of the first line -- the alloy or grade -- on 15 sheets
  of a real pack. It is 0.72 now, which times 5/3 is the 1.2 h always meant,
  and `fit_cell_text` sizes against the pitch MusaCAD will really use rather
  than against its own model of it. Every material fits with 0.67 mm of
  margin at full text size.

  The fix had been checked by arithmetic against that same wrong model and
  never against a rendered cell, so it reported success while printing
  through the text. The new test computes the ink height the way `mtext_ink`
  computes it, for every material and every column.

## v0.16.5 — 2026-11-27

An empty revision table on a taller paper.

### Fixed

- **Every cell of the revision table printed `-` on A3 portrait.** The table
  hugs the sheet's right edge and its TOP, and `SheetContext` had `fx` to move
  a title-block x with the right edge but nothing to move a y with the top.
  That was enough while the only bigger papers used were LANDSCAPE, where the
  height does not change and the widening's y is 0. A3 portrait grows the
  height by 683.7 template units, so `rev_row_positional` wrote its rows that
  far below their own table: none of the five positional replacements matched,
  and the sheet went out with no revision history at all. `SheetContext.fy`
  moves a y with the top, and the revision rows use it. The title block and
  the parts row are bottom-anchored and are unaffected, so every A4 sheet
  redraws byte for byte.

## v0.16.4 — 2026-11-26

A dimension's value printed across the part it dimensions.

### Fixed

- **A dimension's LABEL was never tested against the drawing's own ink.**
  `_place_dim` checks a label against other ANNOTATIONS, and `dim_circles`
  places its diameter labels with `ignore=("view",)`, so a value was free to
  print over a slot or a hole: on one pack a diameter read straight through a
  keyhole, another sat on a hole cluster, and a part edge ran through the
  middle of a third. The layout check passed all of them, and cannot do
  otherwise -- a DIM's label is composed by MusaCAD at plot time and is not in
  the .musa for it to read.

  Positions whose label lands on clear paper are now tried first, stably, so a
  dimension that was already clear keeps exactly the position it had. A
  diameter with no clear angle falls through to a leader, which is the
  standard answer anyway. Where nothing is clear the dimension still goes down
  -- a value read badly beats a dimension the drawing does not carry -- and
  the sheet reports `dim-label-on-ink` naming it, since nothing downstream
  can.

## v0.16.3 — 2026-11-26

A cutting size called impossible, and a check that passed because it read
nothing.

### Fixed

- **A flat pattern's blank was reported as an impossible dimension.** The
  blank a part folds FROM is bigger than the part, and that cutting size has
  to be on the drawing: the wall rail folds to 295 mm from a 339.8 mm blank.
  The impossible test measured it against the FOLDED bounding box and called
  the cutting size a stray model coordinate. It now allows dimensions up to
  the blank, and still catches a genuine stray beyond it.

- **Without the plot harness, the value check passed having read no
  dimension at all.** `dump_dims` needs `tools/bin/musa_plot`; absent it the
  dims list was empty, so the check reported on the text alone and printed its
  success line exactly as if it had examined every dimension. A fresh clone
  has no harness -- it is a build artifact -- so a whole pack was reported
  clean on its dimensions without one being read. The missing harness is now
  reported as `unchecked` and marked non-waivable, so /export refuses it.
  /export needs the harness to plot anyway. A check that degrades into a pass
  is worse than one that fails.

## v0.16.2 — 2026-11-26

A mass computed from the wrong material, and a table cell sitting on its rule.

### Fixed

- **24 sheets of one pack printed a mass up to 4.8x the truth.**
  `material_density` matched whole words against a name table that knew
  `ACRYLIC` and `POLYCARBONATE` but not `AA5052-H32`, `AA6063-T6`, `AISI 304`,
  `SGCC`, `PPS GF40` or `SILICONE`. All six fell through to a silent mild-steel
  default, so a 0.60 kg aluminium box printed 1.76 kg. The function's own
  docstring records the same fault happening once before, which is the tell: a
  name table is always incomplete, so the silent fallback was the real defect.
  Standard designations now resolve by FAMILY (`AA####`, `EN AC-#####`,
  `AISI 3##`/`4##`, `SGCC`, `PPS…GF##`, `SILICONE`, `FR4`), an unrecognised
  material returns None so the WEIGHT cell prints `-` instead of a figure
  derived from the wrong material, and the sheet reports `weight-unknown`
  naming it. A drawing that states a wrong mass is worse than one that states
  none.

- **A wrapped parts-table cell sat on the row rule.** MTEXT's 5/3 line pitch is
  prose leading; in a 30-unit row two lines of it left 0.1 mm of paper above
  the first line. Table leading is tighter: at 1.2 the same two lines keep
  full-size text and about 0.7 mm of margin top and bottom. Side padding also
  goes from 3.0 to 5.0 units, so a long spec no longer fills its cell to the
  side rules.

### Known

- A dimension's LABEL is tested against other annotations but not against the
  drawing's own ink, so a label can print across a slot or a hole. Seen on
  sheets 01, 18, 21 and 24 of a real pack, and the layout check passed all
  four. Not fixed here.

## v0.16.1 — 2026-11-26

Two faults the value check found on a real pack, one of them the value
check's own.

### Fixed

- **A wrapped title-block cell changed what it said.** `_wrap_cell` splits a
  long MATERIAL spec on its commas so it fits a 16 mm column, and it dropped
  the comma at each break: a material stated as `AA5052-H32, 2.0 THK` printed
  as `AA5052-H32 2.0 THK`. The value check read that as the sheet
  contradicting the manifest and refused /export, which was the right call --
  a wrap must never change the text. The comma now travels with the line it
  ends, on 9 sheets of the pack that found it.

- **A bend table's own cells read as values nobody stated.** `FURNITURE`
  recognised the table's `BEND TABLE` title but not its contents, so every
  `90%%d` in the ANGLE column, every `R2` in IN. R and every `UP` in DIR came
  back as an extra printed value -- 38 of them across one pack, enough to
  block the export on its own. The three cell forms are furniture now. The
  patterns are deliberately tight: `90 UP` and `R2 TYP` are still reported,
  because those would be a drawing saying something of its own.

## v0.16.0 — 2026-11-25

A detail that hatches like its section, a balloon that lands on its own
part, and a leader that leaves by the near edge:
[#31](https://github.com/MusaCAD/fabrication_pipeline/issues/31),
[#32](https://github.com/MusaCAD/fabrication_pipeline/issues/32),
[#33](https://github.com/MusaCAD/fabrication_pipeline/issues/33).

### Fixed

- **An assembly's DETAIL views hatched every cut part alike** (#31). In
  the section each part had its own hatch and neighbours were told apart
  (ISO 128-50); in a detail of that same section all twenty hatch groups
  came out at one angle and one spacing, so a plug and the tube it
  closes, a printed cradle and the shell around it, and a stack of three
  thin discs at 5:1 each read as one solid. The cause was one line:
  `detail_job` rebuilt each group as `{"outer", "holes"}` and dropped the
  instance it was cut from, so the colouring saw one unnamed part. The
  name travels through the clip now, and `draw.detail_hatches` hands the
  groups to `assembly_hatches` with the SECTION's own colouring — one
  part reads the same in both views, which is what lets the reader pair
  them, and it is safe because clipping to the circle only shrinks the
  cut areas, so every pair that meets inside it already met in the
  section. The THIN_SOLID rule runs again at the DETAIL's own scale,
  which is the point of drawing it: a 0.4 mm cut filled solid in the
  section is hatched in the enlargement. A part sheet's section has one
  part and no instances; its details are hatched exactly as before.
- **A balloon on a part whose every edge is shared pointed at its axis**
  (#32). A thin tube closed in on every side — its outside against the
  bore around it, its own bore a tenth of a millimetre off the part
  inside it, both ends against neighbours — draws no ink that is its
  alone at 1:5, so the arrow fell back to the instance's bounding-box
  CENTRE, which for a tube is a point inside the part running through
  it. Nothing reported it. The landing is a ladder now: ink that is this
  instance's own and no other's; failing that a DOT inside its own cut
  area (ISO 6433 — a leader that ends within the outline of the thing it
  names ends in a dot, drawn through a dimstyle whose arrow type is 3);
  failing that the same ink test again at a quarter of a millimetre. A
  landing that is only a shared edge, or that centre, is a FAULT naming
  the balloon and its levers. A thin cut takes the deepest point it has:
  a 0.3 mm wall holds no point a millimetre clear of its walls, and that
  tube is the part the fallback exists for.
- **The balloon plan took the first view that HELD the part** (#32),
  whether or not it drew any of it — so a logger buried in the hull was
  ballooned on the outside view, where its arrow had nothing of its own
  to land on. Thirteen of that sheet's twenty-six balloons were landing
  that way. `draw.balloon_plan` ranks the candidate views by what the
  arrow could land on there (`landing_kind`), and the manifest's own
  `balloon_in`, or a detail that lists the part, is still kept whatever
  it costs.
- **A nested detail's letter stood in a row with the others** (#32). A
  small region deep inside a view — detail D's 1.2 mm circle, drawn
  INSIDE detail C's — had nothing free within its own ring, so the
  letter walked its ladder out to the view's edge and landed 7 mm away,
  beside C's letter, naming neither. The letter is now kept within the
  ring its own circle asks for; where nothing near is free it is tried
  again OVER the view, as a section letter may be, provided it lands
  clear of the view's ink; and only then does the old ladder run, with a
  thin line TYING the letter to its circle.
- **A diameter leader could cross its whole view** (#33). On a 1:2 tube
  and a 1:1 short tube the outside-diameter callout's arrow stayed on
  the TOP edge, where the `at` put it, and the leader ran diagonally
  down across the view — through the centre line, through the hidden
  bore lines — to a column at the height of the view's lower half. The
  strict pass accepted it because nothing it tested was crossed:
  extension lines, arrowheads and other leaders were, the view's own
  ink was not. `draw.view_ink_crossings` counts what a rung would cross,
  discounting the ink at the arrow itself, and ranks it with the other
  ink — so the near end of the same drawn edge, which is the same
  feature, is taken while it is clear.
- **A diameter dim's label fell into a callout column** (#33) at exactly
  the 0.8 mm the engine keeps between its own claims, and printed as the
  middle line of two other notes. The dim_circles fallback asks for
  READING ROOM first — a rung that leaves its label 0.4 of a text height
  clear of every other annotation, and keeps its leader off the view it
  points into — and takes the old rung only when no such rung exists.

### Added

- **The sheet is composed every way and the best one kept** (#33).
  Keeping a callout off its own view's ink moves its arrow, and every
  annotation placed after it settles around the moved one: on a crowded
  sheet that can trade one long leader for a crossing, or push a callout
  onto a frame's arrowhead. It also interacts with the extension-line
  pass of #29 — a callout steered off an extension line may dive across
  the view instead, while one kept off the view clears the extension
  line too. So `build_part_sheet` draws every combination of the two and
  keeps the one that READS best: `draw.sheet_quality`, the LAYOUT
  CHECK's own count of faults on the finished sheet, then
  `leader_quality` (crossings, outline runs, other ink, view ink). A tie
  keeps the earlier pass, and `balance_regresses` holds the same line —
  a sheet does not become better by being centred. On the project's own
  set that took four part sheets' crossings of their own views from 66,
  11, 8 and 1 to 5, 10, 3 and 0 — and the assembly's from 150 to 126,
  where the balloons moved too — left the sheets it could not improve
  exactly as they were, and changed nothing else.
- **The whole dimension is seeded, not the segment crossed** (#33).
  `crossed_dim_ink` (was `crossed_ext_lines`) returns every segment of
  any dimension a callout's leader is left crossing — its line and its
  extension lines alike. Seeded with the one segment it crossed, a
  callout stepped a rung and landed on the next extension line along,
  which is the same dimension saying the same thing.
- **Two faults the check could not see** (#33):
  - `leader-across-own-view`: a SIZE leader (its label carries `%%c`)
    that crosses the view it points into three times or more, where the
    near end of the very edge its arrow sits on would cross two fewer.
    The alternative is read off the drawn ink, so the check names what
    moving the arrow would save. A note is never asked: its arrow means
    the spot it was put on;
  - `annotation-crowded` at a threshold that follows the text:
    `max(0.8 mm, 0.4 x the label's own height)`, which on an ordinary
    sheet is 1.28 mm. Half the leading between the lines of one
    callout's stack is what two strangers need to read apart. One pair
    is reported once, not once each way round.
- **`musa_writer.dimstyle(arrow_type=...)`**: core/properties.hpp's
  ArrowType — 0 filled (the house style), 1 tick, 2 open, 3 DOT. Only
  the sheets that need a dot write the extra style, so every other sheet
  writes the dimstyles it always did.

### Upgrade steps

1. `git -C <your pipeline clone> fetch --tags && git checkout v0.16.0`
2. `/draw` and read the new findings. Two kinds are new:
   - **`leader-across-own-view`** names a size callout whose arrow is on
     the far edge of its feature. The engine moves it where it can; one
     it cannot move stops /export until a `layout_waivers` entry names
     it, and the fix the finding suggests is usually a two-word manifest
     change — `"at": [<the near end>, <the same edge>]`.
   - **`annotation-crowded`** now fires at 1.28 mm rather than 0.8 mm on
     a 3.2 mm label. A crowded diameter label is usually cured by making
     that diameter a callout of its own.
3. An assembly sheet reports a **`balloon-<pid>`** fault for every part
   that no view can point at. /draw prints these under `placement:` —
   they are not findings on the sheet, because the sheet cannot say
   which ink is which part — and records them per sheet in sheets.json.
   Give such a part a detail view and list it in the detail's
   `balloons`, or name a view in `balloon_in`. The balloons themselves
   move to the view that can point at them, which changes the fan —
   look at the sheet.
4. Nothing else moves: a sheet with no crossing to avoid, no crowded
   label and no balloon with nowhere to land redraws byte for byte.

### Compatibility

Of the four real sets — eleven sslxbt part sheets, the TPE assembly and
its parts, amogha RES-41-LH-01 and `samples/out/RES-SAMPLE-01` — eleven
of the sixteen sheets redraw byte for byte, the TPE assembly and the
sample among them. The five that change are the ones that had the fault:
four moved a callout's arrow to the near end of its own edge (their
crossings of their own views falling 8→1, 8→0, 26→23 and 9→8) and one
moved a diameter label out of a callout column. The set's layout
findings go from thirteen to eleven, and the two that remain are the two
the engine could not improve — both now named, with the `at` that would
cure them. The suite is 731 tests.

## v0.15.0 — 2026-11-25

Where a leader may not go, and a balloon that says which one it is:
[#29](https://github.com/MusaCAD/fabrication_pipeline/issues/29),
[#30](https://github.com/MusaCAD/fabrication_pipeline/issues/30).

### Fixed

- **A leader across an extension line was only a warning** (#29), even
  where a clean route existed. A diameter callout anchored on the top
  edge of a cylinder, its column on the right, crossed the extension
  lines of the length dimensions above the view; anchored on the BOTTOM
  edge — the same circle — its leader crossed nothing. The project found
  that by hand, sheet after sheet, and nothing stopped the crossings it
  missed. Three things changed:
  - the engine walks its rungs a STRICT pass first, clear of the
    extension lines and of every other arrowhead as well, so a callout
    that was already clean takes the rung it always did;
  - then it tries the same feature's OTHER POINTS — the far end of the
    drawn edge the stated `at` lies on, its middle, and the silhouette
    line 2r away, which is the same circle (`draw.feature_edge_anchors`,
    taken off the projected ink). A callout with no `circle_r` keeps the
    spot it was given: a note's arrow means the place it was put;
  - and the crossing that is left is a FAULT, naming the dimension it
    crosses, so a reviewer can waive one crossing instead of a kind.
- **The engine could not avoid ink that was not there yet** (#29).
  Standard practice puts the dimension columns nearest the view and the
  leader notes outboard of them, so the callouts are placed BEFORE the
  overall dimensions — and when a callout chose its knee, those
  extension lines did not exist. The first pass is what tells it now:
  `draw.crossed_ext_lines` reads the segments off the finished layout and
  `build_part_sheet` composes once more with them as ink to keep off
  (carried through the balance loop by `shift_segs`, since seeded ink
  travels with the view group). On the real sheets that took four
  callouts' crossings to nil — three onto another knee, one onto the
  feature's other edge, every arrow still on the feature it names.
- **Every finding said 'balloon'** (#30). A balloon's leader carries no
  text of its own, so a sheet of them reported "the leader of 'balloon'
  crosses a dimension line" over and over: a reviewer could not tell
  which crossing they were accepting, and one `layout_waivers` string
  covered the lot, now and on every later redraw. Each balloon is named
  by its own NUMBER, read off the circle beside its knee
  (`layout_check.balloon_numbers`), and every dimension is named by what
  it measures.
- **The check stopped at the first kind of ink it found** (#30). A
  balloon that crossed a dimension line on its way INTO the pictorial was
  reported for the dimension alone, and the pictorial — which hides it
  altogether — went unsaid. Each kind is reported now.
- **A datum box was read by distance alone** (#29). Text reads ALONG a
  line: a box on the line below, just past that line's words, reads as
  that line's however near its own callout is in plain distance. The
  check asks that question first and only falls back to #27's distance
  rule for a box that shares nobody's line.

### Added

- **`extent_dims` — which view carries the overall dimensions** (#30),
  and on which side of it: `"front"` (the default, today's sheet
  exactly), `"section"`, `"none"`, or
  `{view, which: ["w"|"h"], width_side: top|bottom, height_side:
  left|right}`. The balloon columns stand on both sides of the views and
  a split fan reaches across the top of the drawing area, which is
  exactly where the front view's own overall dims go: on the real
  A3-landscape assembly sheet seven balloon leaders crossed a dimension
  line and the only lever was `front_extent_dims: false` — dropping
  dimensions a test facility asks for. The section carries no balloons
  when every part is ballooned on the front view. Checked at the lock
  (`manifest.assembly_sheet_problems`); `front_extent_dims: false` still
  means none.
- **A balloon fan passes over a row it cannot use** (#30). The cutting
  plane's sight arrows stand at the ends of the view, BETWEEN it and the
  column, so every leader from a row at their height crosses one
  whichever balloon sits there; and the pictorial's stamp is opaque, so a
  leader under it is not printed at all. Neither is settled by the fan's
  order, and stepping ONE balloon out of its row makes the fan cross
  itself — the order was settled against the rows. So the rows are
  settled first (`draw.fan_rows` + `knee_spoilt`), and `_uncross` and
  `_order_against_ink` are handed that row list. When the column is not
  long enough for the skipping it would take, the plain rows are kept — a
  balloon the drawing does not carry is worse than one that is hard to
  read — and the sheet names the balloon and its levers.
- **`"pictorial": false`** (#30): an assembly sheet or a part sheet may
  say it has no room for a shaded pictorial. A crowded sheet — 26
  balloons in two columns — has none, and a leader under the stamp is
  worse than no stamp.
- **Three faults the check could not see** (#29, #30):
  - `leader-through-arrowhead`: a shaft through another leader's
    arrowhead, where the crossing is AT that leader's end point and
    `leader-crossing` deliberately does not look — or two arrows landing
    in one place, where the sheet does not say which feature each names.
    The triangle is MusaCAD's own (`append_arrowhead`'s proportions, read
    at the arrow size the sheet's DIMSTYLE states);
  - `leader-hidden`: a leader under the pictorial, with how much of it is
    lost. **No waiver covers it** — `verify.waived` keeps a finding
    marked `waivable: False` live whatever the manifest names, because a
    leader that is not printed points at nothing;
  - `annotation-crowded`: two annotations closer than the 0.8 mm the
    engine itself keeps between its own claims — a diameter dim's label
    dropped into a callout column lands between two callouts and touches
    both. Anchored to a LEADER's label, so a notes block's own leading is
    not read as crowding, and a frame's cells belong to their frame.
- **A dimension's own ink on a label** (#29): `ink-on-text` now also
  reports a dimension line or an extension line through a label — into
  the BODY of the glyphs, so a line grazing the top of a letter box is
  not reported.

### Upgrade steps

1. `git -C <your pipeline clone> fetch --tags && git checkout v0.15.0`
2. `/draw` and look at the layout findings. Two things will have
   changed:
   - **a `leader-across-extension-line` is now a fault, not a warning.**
     The engine avoids most of them by itself (on the sslxbt set every
     one of them went away), but one it cannot avoid stops /export until
     a `layout_waivers` entry names it. The finding names the dimension,
     so the entry can be `"the leader of '%%c46.6 (SIZED TO ' crosses an
     extension line (the 128 mm dimension)"` and nothing else.
   - **a waiver that named a balloon crossing needs rewriting.** The
     findings now carry the balloon's number, so an old string like
     `"the leader of 'balloon' crosses a dimension line"` no longer
     matches — which is the point: it waived every balloon on the sheet.
3. On an assembly sheet whose balloon fan has to cross the overall
   dimensions, say where they go instead, e.g.
   `"extent_dims": {"view": "section", "which": ["w"], "width_side":
   "top"}`. On the sslxbt A3-landscape sheet that took the layout from
   nineteen findings to one.
4. A sheet that reports `leader-hidden` has no waiver. The levers are a
   bigger paper, `"pictorial": false` on that sheet, or the part
   ballooned in a detail view; the fault names them.
5. Nothing else moves: a sheet with no crossing to avoid redraws byte for
   byte.

### Compatibility

Of the four real sets — eleven sslxbt part sheets, the TPE assembly and
its parts, amogha RES-41-LH-01 and `samples/out/RES-SAMPLE-01` — twelve
of the sixteen sheets redraw byte for byte, both assembly sheets among
them. The four that change are exactly the four that had the fault: on
each, the engine moved a callout's knee or its arrow to the same
feature's other edge, and each lost a finding (one of them lost a leader
that was riding 63 mm of the part's own outline). The new checks report
nothing on the TPE, amogha or sample sheets as they were drawn before.
The suite is 650 tests; every one of the 45 mutations of this round's
behaviour is killed by it.

## v0.14.0 — 2026-11-25

The empty half of a widened sheet:
[#28](https://github.com/MusaCAD/fabrication_pipeline/issues/28).

### Fixed

- **A widened title block was stretched, not moved** (#28). The revision
  table, the parts row and the title block run from border to border on
  the A4 sheet, and `tools/widen_template.py` moved only the ends at or
  right of `LEFT_EDGE_X`. So each of those rules was stretched by the
  whole widening — 1228 template units, 221 printed mm on A3 landscape —
  and every A3 sheet went out with a row of empty cells across the top
  and an empty box the size of a postcard beside the title block. They
  hold nothing, they read as part of the title block, and they took a
  band 221 mm wide at the top and the bottom of the sheet that the
  drawing could have used. Both ends of those rules travel now and each
  band is CLOSED on its new left edge (`furniture_band` /
  `closing_rules`): the border runs through both bands and a corner mark
  lies outside it, so neither is furniture and neither moves, and a band
  that already carries its own left-hand side — the revision table does
  — is not given a second one.

### Added

- **The room the furniture leaves is drawing area** (#28).
  `common.sheet_geom` now returns `sheet_area` — the whole sheet inside
  the border — and `blocks`, the title block and the revision table
  reserved in it, beside the `drawing_area` it always returned, which
  stays the band between them. On A3 landscape that is a strip 221 mm
  wide over the full height of the sheet, 25% more drawing area, and it
  is beside the title block where a notes block or a table belongs.
  - The blocks are MEASURED off the template
    (`musa_writer.template_furniture`), never assumed: a variant widened
    before this fix has its rules stretched to the border, so its block
    spans the sheet, is absorbed into the area's own edge, and the sheet
    is the plain rect it always was. An A4 sheet likewise.
  - `draw.Layout` takes `sheet_area` as its area, claims each block and
    refuses any rect that overlaps one. So an annotation may use the
    freed band, and nothing may land on the title block.
  - `ctx.areas` is the band first and the whole sheet second, and that is
    the order every free-space search follows (`_free_spot`,
    `_lowest_free`, `place_notes`, `pictorial_box`). A sheet that fits as
    it always did is drawn as it always was; the new room is for the one
    that does not.
  - The views, the parts rows and the balloon columns stay in the band
    between the furniture. A view group centred in an L-shaped area has
    no meaning, and the strip adds height beside the title block, not
    width beside the drawing.
- **The layout check knows the template's own furniture** (#28): the
  title block's and the revision table's rules and text are furniture
  rather than the drawing's ink, now that they are inside the area, and
  an annotation that lands on them is reported as `text-off-sheet` —
  which the old area test used to catch for free.
- **A logo box belongs in the title block**:
  `template_elements_off_sheet` measures it against that block, because
  one in the drawing area would print under the views.

### Upgrade steps

1. `git -C <your pipeline clone> fetch --tags && git checkout v0.14.0`
2. **Nothing changes until you regenerate your paper templates.** A
   template widened by an older version keeps the sheet it had, and every
   sheet of every set redraws byte for byte.
3. To take the fix, regenerate each variant from your A4 title block and
   redraw:
   `python3 tools/widen_template.py <project>/fabrication/template/template_<co>.musa <same>_a3l.musa --paper A3 --landscape`
   then `/draw` and `/export`. The title block and the revision table
   come out at A4 width, closed on the left, and the drawing itself does
   not move — on the sslxbt set the three A3-landscape part sheets change
   in nothing but the template's own rules.
4. A sheet that was failing for want of room — a notes block or a bend
   table that would not fit — may now place it beside the title block.
   That is the new band being used; the layout check reads it as drawing
   area like any other.

### Compatibility

Every sheet of the four real sets — eleven sslxbt part sheets, the TPE
assembly and its parts, amogha RES-41-LH-01 and
`samples/out/RES-SAMPLE-01` — redraws byte for byte, the three A3
sheets among them included, because their template was widened by the
old script. Regenerated, those three change in their title block's own
rules and in nothing else: every dimension, note, leader and view line
is identical. The suite is 562 tests.

## v0.13.0 — 2026-11-25

Four faults a finished sheet carried and nothing asked about:
[#24](https://github.com/MusaCAD/fabrication_pipeline/issues/24),
[#25](https://github.com/MusaCAD/fabrication_pipeline/issues/25),
[#26](https://github.com/MusaCAD/fabrication_pipeline/issues/26) and
[#27](https://github.com/MusaCAD/fabrication_pipeline/issues/27).

### Fixed

- **/export plotted sheet 2 over sheet 1** (#24). A drawing that runs to
  two sheets — a continuation sheet for the parts table, or details on
  `"sheet": 2` — has two entries in sheets.json under ONE drawing number,
  and each was named after the drawing, so the second plot overwrote the
  first and the print set was built from that list of paths: it carried
  SHEET 2 OF 2 twice and SHEET 1 OF 2 not at all. The page count was
  right and every check before the plot passed, because each sheet's
  .musa was correct; only the PDF written for it was lost. Each sheet now
  gets its own file — `<DRG>_SH1.pdf`, `<DRG>_SH2.pdf`
  (`export.sheet_pdf_name`, by the sheet's own `sheet_of` when it states
  one, else by the order they were drawn) — and the drawing's `<DRG>.pdf`
  is those merged in sheet order. The print set carries every SHEET once;
  delivery takes the DRAWINGS and the print set, not the loose sheets. A
  one-sheet drawing keeps its plain `<DRG>.pdf`, byte for byte.
- **A tie rounded one way on A4 and the other way on A3** (#26). A
  362.625 mm tube printed `362.63` on A4 portrait and `362.62` on A3
  landscape, from one model and one manifest, and `--dump-dims` measured
  362.625 both times. Def points are placed full size at offsets that
  differ per paper, so the last bits of the subtraction land either side
  of the rounding boundary depending on where the view sits — and glibc's
  `%.2f` rounds an exact tie half-to-EVEN, which is neither of the two
  rules a drawing office uses. `draw.snap_value` / `snap_def_points` now
  move the far def point by a micrometre on a TIE ONLY, so the
  measurement is a hair past the boundary and rounds half AWAY FROM ZERO
  wherever the sheet puts it. A detail view's DIMLFAC is applied before
  the test, so what is snapped is the value the reader sees. Every other
  dimension is untouched, down to the byte: in the four real sets exactly
  two def points move, both on a tie, and both labels are the ones those
  sheets already printed on A4 — it is the A3 redraw that used to
  disagree.
- **A datum box sat beside the wrong callout** (#27). On a turned part at
  1:1 the triangle was on its own callout's leader, but the BOX one line
  below — 1.4 mm from `2 x M4 THRU WALL, 180%%d APART` and 4.0 mm from
  its own `%%c46.7 (SPIGOT)`. A box reads as belonging to the nearest
  label, so as printed the sheet named the M4 holes as datum A. A spot is
  legal now only when the datum's OWN callout is the nearest text to it
  (`datum_on_landing`'s `mine`, measuring with the new `rect_gap`
  against `Layout.anno_clearance(ignore=stack)`), and when no spot is,
  the sheet fails and says why — a datum on the wrong feature is worse
  than no datum at all.
- **A leader could run through the sheet's other ink** (#25). The engine
  knew about views, leaders and text boxes; a dimension LINE, the cutting
  plane's sight arrows and the pipeline's own pictorial frame were not
  claims, so nothing was ever asked about them — and a diameter leader
  left its circle, turned, and ran straight through a sight arrow, two
  arrowheads meeting so that neither reads as pointing at anything.
  `Layout.dim_lines` / `ext_lines` (recorded by `_claim_dim_ink` from
  `dim_segments`, which is MusaCAD's own dimension geometry) and
  `Layout.keep_off` (the sight arrows, the pictorial box) carry that ink
  as SEGMENTS; `Layout.crossing_ink` names what a rung of the ladder
  would cross, and `crosses_extension` asks about the extension lines,
  which only rank a rung — a crowded sheet sometimes has no way round
  one. Balloons are ORDERED against that ink rather than stepped round it
  (`draw.other_ink` + `_order_against_ink`): out of its fan slot a
  balloon crosses its neighbours, which says something false about the
  part, so an ink crossing costs 1 and a leader crossing 10.

### Added

- **The layout check reads all four** (#25, #27), off the finished .musa
  as the rest of it does:
  - `leader-across-dimension` — a leader across a dimension line, a
    sight arrow or the pictorial box. `dim_ink` rebuilds the dimension
    line and its two extension lines from the DIM records (the feet are
    the def points projected onto the dim line, as `core/dimension.cpp`
    computes them), and `cut_arrows` reads the filled triangle that is in
    the DRAWING's ink rather than the annotation's, with the shaft behind
    it;
  - `leader-across-extension-line` — a WARNING, for the same reason the
    engine only ranks it;
  - `callout-column-narrow` — a note coming out one word a line, which
    says the column beside the views is narrower than the note's own
    longest word and its leader has to cross the view to reach it. The
    fix is a shorter note or a bigger sheet, not another knee, so the
    fault names the words. A column is only read as a callout when it
    hangs off a LEADER's knee: a variants table's cells line up the same
    way and are nobody's note;
  - `datum-beside-wrong-callout` — a box nearer another callout's text
    than its own, with the text it would be read against. `datum_boxes`
    takes the triangle's tip to be the vertex FARTHEST from the box,
    which is the end that touches the feature.
- A crossing leader is reported per PAIR now, with coordinates when a
  leader has no label: every balloon's leader carries the same empty
  label, so a fan of sixteen crossing pairs used to report as one.

### Upgrade steps

1. `git -C <your pipeline clone> fetch --tags && git checkout v0.13.0`
2. **Re-run `/draw`, then `/export`.** Nothing in the manifest format
   changed; all four fixes are in the engine, the checks and the plot.
3. **Expect new layout findings on an assembly sheet that carries both
   dimensions and a big balloon fan.** They are real: a balloon leader
   really does cross the overall-length dimension when the fan spans the
   sheet above the view. The sheet's options are a shorter dimension set
   (`assembly_sheet.front_extent_dims: false` — the parts table carries
   the sizes), a bigger paper, or a `layout_waivers` entry naming the
   finding. The engine orders the fan to take as few as it can; it will
   not trade a leader crossing for one of these.
4. **Check the file names your delivery folder gets** (#24): a two-sheet
   drawing now delivers one `<DRG>.pdf` of two pages, and
   `<DRG>_SH1.pdf` / `<DRG>_SH2.pdf` stay in `output/pdf/` as the working
   copies. An older run's single-page `<DRG>.pdf` in the delivery folder
   is overwritten by the two-page one.
5. **Nothing to re-issue for #26.** Two def points move by a micrometre
   in the four real sets, and both dimensions print the label they
   printed before — they were already rounding away from zero on A4
   portrait. What changes is that they do so on A3 as well, where one of
   them came out a hundredth lower.

### Compatibility

Every sheet of the four real sets — eleven sslxbt part sheets, the TPE
assembly and its parts, amogha RES-41-LH-01 and
`samples/out/RES-SAMPLE-01` — redraws byte for byte except the four that
carried a fault: two sslxbt part sheets whose length was exactly on the
rounding boundary (#26), one whose datum box moves to its own callout
(#27), and one whose diameter leader now goes round the sight arrow
instead of through it (#25). The suite is 524 tests.

## v0.12.0 — 2026-11-24

What the checks were still missing, and what a model file shows when you
open it:
[#20](https://github.com/MusaCAD/fabrication_pipeline/issues/20),
[#21](https://github.com/MusaCAD/fabrication_pipeline/issues/21) and
[#23](https://github.com/MusaCAD/fabrication_pipeline/issues/23).

### Fixed

- **The value check read the parts table as unexplained values** (#21).
  `stated_assembly_values` counted only each part's description and
  drawing number as stated, so the MATERIAL cells — `SS 316`, `NBR 70`,
  `PA66`: numbers in their names — came out as `EXTRA`, along with the
  continuation sheet's own `PARTS TABLE CONTINUED FROM SHEET 1.` The only
  way through was a waiver for the drawing's own words. The table is now
  read AS PLANNED, cell by cell (`draw.parts_row_cells`, carried in the
  sheet's meta), which is what the sheet really prints: grouping
  bought-out hardware replaces several parts' rows with one of its own
  and a continuation sheet carries the rest. Material, size, remarks and
  the quantity from `part_usage` are stated values like the rest, so a
  material the table does NOT print now reads as MISSING, and the
  continuation note is furniture. On the real two-sheet assembly the
  value check goes from eleven findings to none.
- **A balloon leader could cross another view to reach its part** (#20).
  A split fan starts at the top of the drawing area and runs down past
  the section, so the balloons at the bottom of the column reached their
  parts in the FRONT view straight across the section's outline and
  hatch — pointing at a part through a view that says nothing about it.
  `_uncross` kept the leaders off each other; nothing kept them off
  another view. Every knee is now tested against the other views' ink
  (`draw.crosses_other_view`), and a balloon the section was in the way
  of is RE-PLANNED into the section when the section shows that part —
  the whole fan is then placed again, because every knee below it moves
  up. A `balloon_in` the manifest states is kept whatever it costs, and
  the layout check reports what is left. On the real 26-balloon sheet
  five part numbers move into the section, every number is still
  ballooned, and no leader crosses a view again.
- **Two details on a continuation sheet sat side by side**, sharing one
  balloon column, so every balloon of the far one reached it across the
  near one. They stack one above the other now, and the sheet's own
  balloons are kept off the detail outlines as the part sheets' leaders
  are.

### Added

- **The layout check reads leader-versus-view** (#20): `leader-across-view`
  reports a leader that reaches its feature through ink that is not its
  own view's. The views are found by clustering the sheet's own geometry
  — a sheet does not say which ink is which view and does not have to,
  since the views are drawn at least MIN_VIEW_GAP apart — and the
  parts-table band and the pictorial box are the pipeline's furniture
  rather than the drawing's ink.
- **/analyse reports what each FILE shows when it is opened** (#23), and
  /judge fails one that shows nothing. A model built by script can be
  saved with everything hidden: the geometry is all there, every check
  passes, and the only hint that something is wrong is an empty 3D view —
  the user has to expand each body to its last feature and unhide it by
  hand before they can see the part. `analysis["visibility"]` now carries
  one entry per file:
  - a PART file: each Body visible, and the Tip feature it ends on (the
    features and sketches behind the tip are hidden in the ordinary way
    and are not a finding);
  - an ASSEMBLY or sub-assembly: every instance link visible, with each
    sub-assembly read in its own document too — that is how its parts are
    seen when somebody opens that file.

  `Visibility` is an App property, so it reads the same headless as it
  does in the GUI, and `fc_tree` records it per instance. A file that
  opens with NOTHING visible is a FAIL at /judge; anything else hidden is
  a WARN, since the rest of the file is there to look at.

### Upgrade steps

1. `git -C <your pipeline clone> fetch --tags && git checkout v0.12.0`
2. **Re-run `/analyse` before `/judge`**: the visibility report comes from
   the FreeCAD side, so a judgement run against an older analysis.json
   simply says nothing about it (no false findings, no check either).
3. **Expect the visibility FAIL on script-built models.** A body whose
   tip feature is hidden shows nothing: unhide it (select in the tree,
   Space) and save, or set `Visibility` on the body and its tip in the
   generator before it saves.
4. **Drop any `value_waivers` you added for parts-table materials or the
   continuation note** (#21) — they are stated values and furniture now,
   and a stale waiver would hide a real difference.
5. Nothing to change for #20: it is in the placement engine. Re-run
   `/draw`; an assembly whose balloons had to cross a view will report
   different `ballooned` views in sheets.json, with the moved part
   numbers now in the view that shows them.

### Compatibility

Every sheet of the four real sets — eleven sslxbt part sheets, the TPE
assembly and its parts, amogha RES-41-LH-01 and
`samples/out/RES-SAMPLE-01` — redraws byte for byte. The sslxbt assembly
sheet changes only where it had the fault: five balloons move into the
section, and with both details on sheet 2 the set now passes both checks
with nothing left over.

## v0.11.0 — 2026-11-24

Three faults a real set carried past every check the pipeline had, the
check that would have caught them, and details on a second sheet:
[#16](https://github.com/MusaCAD/fabrication_pipeline/issues/16),
[#17](https://github.com/MusaCAD/fabrication_pipeline/issues/17),
[#18](https://github.com/MusaCAD/fabrication_pipeline/issues/18),
[#22](https://github.com/MusaCAD/fabrication_pipeline/issues/22) and
[#19](https://github.com/MusaCAD/fabrication_pipeline/issues/19).

### Fixed

- **A tapped hole's thread-end line was drawn at its mouth** (#16).
  `thread_lines` sorted the span and drew the line at the LOWER
  coordinate, though it documented `span[0]`. A blind hole drilled from a
  pocket floor at x = 888.6 and threaded 10 deep to x = 898.6 therefore
  got the thick line across the mouth it opens from, and the place where
  the thread really stops was left unmarked; only holes that happened to
  run toward lower coordinates came out right. The line now goes where
  the usable thread stops — `span[0]` as documented, or the new
  `"end_at"` when the span reads the other way round, which it usually
  does — and the lock refuses an `end_at` outside the threaded span.
- **The datum triangle covered the diameter sign of its own callout**
  (#17). Its tip sat exactly on the knee, where the leader's own label
  starts 0.4 x arrow further on, so the filled triangle blacked out the
  lower left of the first glyph: on a size callout that glyph is the ⌀,
  which a vendor cannot afford to read wrong. It showed on three of
  three such sheets in one set. The triangle now walks BACK along its
  leader — where ISO 1101 puts it anyway; it is the knee it no longer
  sits on — until its ink stands 0.6 mm clear of that text, and it never
  reaches back over the letter in its own box. The box keeps the spot it
  had, so a datum that already read correctly is untouched, and the
  triangle's ink is claimed like every other annotation's.
- **A leader could lie on the outline it points at, or cross another
  leader** (#18). The level knee heads the ladder, and on a roomy sheet
  that spot is almost always free, so a callout anchored on the
  silhouette of a turned part drew its leader ON that silhouette — one
  ran 76.8 mm along it — where the arrow can no longer be told from the
  part (ISO 128-22). In other orders one leader crossed another, so each
  appeared to point at the other's feature. Every rung is now tested
  against the view geometry and against the leaders already down, in
  printed millimetres; a knee also stays beside its own view rather than
  stepping into the next view's column. When the manifest's order is
  what makes two leaders cross, the sheet is re-composed with the
  callouts in FAN ORDER — the order their arrows are seen in from the
  column they share — and the better pass is kept: a fan cannot cross
  itself. When no rung is clean at all, the least bad one is drawn and
  the fault reported, because a callout the vendor never sees is worse
  than one whose leader crosses another. Balloons are ordered as ONE fan
  per side across every view that shares the column, and a fan now
  settles any crossing pair, not only neighbouring ones.
- **A detail view's caption could be crowded out by the notes under it.**
  The island `place_detail_view` reserved included a caption band, but
  nothing claimed it, so a leader note landed there and the caption had
  nowhere to go. The band is claimed with the view now — a reservation
  that yields, since a note has no ladder of alternatives and a caption
  has — and when it does yield the caption falls back to a shorter
  stand-off before it fails. A caption that cannot be placed at all says
  why.

### Added

- **The layout check** (#22), stage 4c, run inside /draw. The value check
  reads what a sheet SAYS; this one reads how it LOOKS, off the finished
  .musa, because the layout engine only ever tests the boxes it placed
  against each other — a leader is a line, not a box, and every fault
  above passed every check the pipeline had and was found by eye. It
  reports:
  - `leader-crossing` — two leaders cross, so each points at the other's
    feature;
  - `leader-on-outline` — a leader runs along drawn geometry, within
    0.5 mm for more than 3 printed mm;
  - `ink-on-text` — a symbol, datum triangle, frame or balloon lies on
    text (a balloon's own number, inside its circle, is not that);
  - `text-off-sheet` — annotation text outside the drawing area;
  - `leaders-parallel` — two leaders running together closer than 2 mm,
    a WARNING only: it reads badly but says nothing false.

  Every tolerance is in printed millimetres at any scale, and the parts
  table's rules and cells are the template's furniture rather than the
  drawing's ink. /draw prints the findings and records them per sheet in
  sheets.json (`layout_faults`, `layout_warnings`); /export refuses
  everything but the warning unless a manifest `"layout_waivers"` entry
  names it, exactly as `"value_waivers"` works for the value check.
- **Detail views on an assembly's continuation sheet** (#19). An entry of
  `assembly_sheet.detail_views` may say `"sheet": 2`: sheet 1 then keeps
  the views and the section, and sheet 2 carries the enlargements, THEIR
  BALLOONS and the rest of the parts table. The region is still circled
  on the view it comes from, on sheet 1, and the letter there reads
  "B (SH 2)" so the reader knows where to look. One balloon per part
  number still means one on the whole DRAWING, not one per sheet: a part
  shown best in a detail is ballooned with that detail, wherever it is.
  A continuation sheet is made for the details even when the table fits.

### Upgrade steps

1. `git -C <your pipeline clone> fetch --tags && git checkout v0.11.0`
2. **Tapped threads (#16): check every `end_line` you turned off.** The
   convention is `span = [thread end, mouth]`; where the span reads into
   the part instead, add `"end_at": <the thread end>` and drop
   `"end_line": false`. The lock will tell you if the coordinate is not
   on the thread.
3. **Datum callouts (#17): take the leading spaces out.** If you padded a
   callout's text to push its ⌀ clear of the triangle, remove the
   padding — the triangle moves itself now, and the padding will push the
   text further right than it needs to go.
4. **Leaders (#18): re-run `/draw` and read the two new reports.** Hand
   -chosen `at` points that worked around a leader riding an outline can
   stay, but most of them are no longer needed. A sheet whose band is
   genuinely full now says so instead of quietly crossing two leaders.
5. **The layout check (#22) can stop an export that used to pass.** It
   reports a real fault, so the fix is the sheet, not the check: move the
   callout's arrow, put the note on the other view, or give the part a
   bigger sheet. `"layout_waivers": ["<words from the finding>"]` in the
   manifest waives one deliberately, as `"value_waivers"` does.
6. **An assembly with more details than fit (#19):** add `"sheet": 2` to
   the ones that do not, and re-run. Nothing else changes; without it,
   every detail stays on sheet 1 as before.

### Compatibility

Four real sets redraw sheet for sheet: the TPE assembly and its parts and
amogha RES-41-LH-01 are byte-identical, and of thirteen sslxbt sheets the
two that carried none of these faults are byte-identical too. The ten
that changed each carried one — a datum triangle on a ⌀, a leader on an
outline, two leaders crossing — and the layout check counts 23 faults on
that set before and 5 after, all five on the one sheet whose annotation
band is genuinely full (it now says so). The value check is clean across
the set.

## v0.10.0 — 2026-11-24

Both open layout limits, and a regression of my own from v0.8.0:
[#13](https://github.com/MusaCAD/fabrication_pipeline/issues/13),
balloons on both sides of an assembly view, and
[#15](https://github.com/MusaCAD/fabrication_pipeline/issues/15).

### Fixed

- **A side-by-side section's own callouts had nowhere to land** (#13).
  With `"projection": "right"` (or `"left"`) and leaders on BOTH views,
  the front view's callouts opened the inter-view gap and nothing was
  reserved outside the group, so a callout on the section came out as
  `callout-<text>` in `unresolved` — and when the gap was capped the
  sheet died with "views exceed drawing area; pick a smaller scale",
  though the views fitted. Each view now gets its OWN column: the inner
  view's in the gap and the outer view's outside the group, each sized
  to its own callouts (`annotation_band_width(views=...)`), both
  reserved by `place_views` (`band_gap_w` beside `band_w`), with the
  group centred on both. The inner column wraps to the gap rather than
  to the sheet edge. When the columns genuinely do not fit, the message
  names them and their widths — the fix is a shorter callout, the other
  view, or a bigger sheet.
- **The logo printed off a widened sheet** (#15, a regression from
  v0.8.0). `tools/widen_template.py` wrote the new template's sidecar
  with the logo box already moved by the widening, and
  `SheetContext.logo_stamp` moved it again with `fx()`: on A3 landscape
  made from the A4 template the stamp landed at x ≈ 570 mm on a 420 mm
  sheet, so the sheet went out with the vector mark in the logo box and
  no logo image, and nothing noticed. The box is now copied UNMOVED, in
  the A4 template's own units, and the pipeline moves it exactly once.

### Added

- **Balloons on both sides of an assembly view.** One knee column holds
  about twenty balloons on a 190 mm drawing area; 26 part numbers need
  around 360 mm and failed one `balloon-<pid>` at a time. The fan now
  splits into two columns, one each side of the view
  (`draw.balloon_sides`), each balloon on the side its own ARROW is
  nearer — probed through `balloon_landing` itself — with the ones
  nearest the centre line moving over when a side is full
  (`_rebalance`), since a part out at the edge cannot change sides
  without its leader crossing the view. One balloon per P.NO. as before.

  Keeping the leaders from crossing took three things beyond the split: a
  split fan FIXES each landing where the fan was ordered from (it
  otherwise slides along the part's own edge as the knee moves), orders
  by the angle each landing subtends at the fan's MIDDLE (measured at the
  top, two landings of similar height order on a rounding), and then
  settles by exchanging any neighbours that would still cross
  (`_uncross`). A split fan also starts at the top of the drawing area
  rather than level with the view, and packs at a denser pitch — 2.5 mm
  between balloons instead of 4.

  The parts table gives way to the fan: the rows it cannot keep go to the
  continuation sheet, the fallback that was already reported. A missing
  balloon fails the sheet, while a table row has somewhere else to go. If
  two columns still cannot hold them, the sheet says so with the counts
  rather than dropping numbers.
- **The title block is checked against its own sheet** (#15).
  `mw.template_elements_off_sheet` checks every field and the logo box
  against the template's extents, and where the logo really stamps — so
  the lock catches a box given in the wrong units, with a message that
  names the fix. A field whose text is wider than the box the template
  drew for it is recorded per sheet (`SheetContext.field_overflow`), and
  `/export` refuses it — as it now refuses any stamp that lands outside
  the sheet window, which is the one failure neither the export nor the
  value check could see before, because a stamp off the paper is drawn
  nowhere at all.

### Upgrade steps

1. `git -C <your pipeline clone> fetch --tags && git checkout v0.10.0`
2. **If you worked around #15 by entering the A3 logo box in the A4
   template's units, that IS the convention now — but regenerate the
   template so the two agree:**
   `python3 tools/widen_template.py <a4>.musa <a3l>.musa --paper A3
   --landscape`, which copies the sidecar unmoved. If you hand-edited
   the sidecar, leave it in A4 units; the lock will tell you if it is
   wrong, and `/export` will stop before a logo prints off the sheet.
3. Nothing to change for #13 or the balloons: both are in the placement
   engine. Re-run `/draw`. An assembly sheet with more part numbers than
   one column can hold will now report `columns: 2` in sheets.json and
   may move more table rows to the continuation sheet — that is the fan
   taking the room it needs.

### Compatibility

Every sheet of four real sets — eleven sslxbt part sheets, the TPE
assembly and its parts, amogha RES-41-LH-01 and
`samples/out/RES-SAMPLE-01` — redraws byte for byte, and the value check
(#14) is clean across the live set. A sheet whose balloons fit one column
keeps the single fan it has always had, and a sheet with leaders on only
one view of a side-by-side pair keeps its single column.

## v0.9.0 — 2026-11-24

Two drawing conventions a real set needed, and the check that should have
caught what went out without them:
[#11](https://github.com/MusaCAD/fabrication_pipeline/issues/11),
[#12](https://github.com/MusaCAD/fabrication_pipeline/issues/12) and
[#14](https://github.com/MusaCAD/fabrication_pipeline/issues/14).

### Added

- **Tabulated drawings** (#11). A family that differs in ONE size is drawn
  once: the varying size carries a LETTER and a table gives its value per
  variant, with each one's mark and quantity. New part key:

  ```json
  "variants": {
    "letter": "T", "title": "TRIM DISC KIT %%c40",
    "dim": {"view": "section", "orient": "h", "side": "bottom",
            "a": [0.0, -20.0], "b": [5.0, -20.0]},
    "columns": ["MARK", "T", "QTY"],
    "rows": [["A", "5", "1"], ["B", "2", "3"],
             ["C", "1", "1"], ["D", "0.5", "2"]]
  }
  ```

  A DIM entity always prints the distance between its own def points —
  `core/dimension.cpp` composes prefix + measurement + suffix, and nothing
  replaces the middle — so the modelled variant's own 5 mm printed and
  read as the thickness of every disc in the kit. The workaround was to
  suppress the dimension and leave a leader note pointing at a paragraph.
  `draw.place_letter_dim` draws the dimension itself instead: the same
  extension lines, dimension line and filled arrowheads MusaCAD would
  draw for that style (`dim_arrowhead` matching `append_arrowhead`'s own
  proportions, so two kinds of arrow never appear on one sheet), with the
  letter where the value goes, placed and collision-checked through the
  same candidate ladder as any location dimension. The table goes in free
  space like the bend table — both now through `draw.place_table` — and
  fails the sheet rather than shrinking below the legibility floor. The
  lock checks the table has a column for the letter and every row is
  filled (`manifest.variants_problems`).
- **ISO 6410 for a tapped hole** (#12). `threads` drew the external
  convention only: a root line at the minor diameter inside the modelled
  crest. A tapped hole is modelled as its tap drill, so the solid's own
  edge is the minor diameter and the thread lived in the callout text
  alone — a sheet with an M6 x 13 deep on a ⌀5 x 16 drill showed only the
  drill. `"kind": "internal"` now draws it: a thin continuous line each
  side at the MAJOR diameter over the threaded span, the thread-end line
  where the usable thread stops short of the drill depth (on by default
  for an internal thread, since nothing else marks it), and a
  three-quarter thin arc at the major diameter — open in the upper-right
  quadrant — in a view that shows the hole as a circle
  (`"circles": [{"view": "front", "center": [0, 0]}]`). The section hatch
  already stops at the drill wall, where the solid ends, so the thread
  lines simply overlay it. The lock checks the thread is wider than its
  tap drill and that its span is a real length inside the part
  (`manifest.thread_problems`).
- **The value check** (#14). What the manifest STATES must be what the
  sheet PRINTS, and now the pipeline compares them. Nothing did before:
  the layout engine only guarantees that what it places does not overlap,
  and the qa-checker reads the PDF against the template rules — so a
  dropped tolerance and a model coordinate printed as a dimension both
  shipped while the draftsman's report said "every number kept".

  `src/verify.py` reads the stated values (callout and note text, GD&T
  tolerances and datum letters, thread designations, the variants table,
  the title block, and the value each location dimension must measure)
  and the printed ones (every MTEXT / TEXT / LEADER content in the .musa,
  plus every DIM label as MusaCAD itself composes it through
  `musa_plot --dump-dims`, so DIMLFAC and precision are already applied).
  Findings are of four kinds: `missing`, `changed` — which names the
  words that are not there, "the sheet is missing: f7" — `extra`, a
  printed VALUE the manifest does not account for, and `impossible`, a
  dimension bigger than the part it dimensions, which is what a model
  coordinate printed as a dimension looks like. Text wrapped across lines
  still matches, because the sheet is read as one running string both
  ways round (the notes block draws its lines bottom-up).

  /draw prints the findings and records them in sheets.json; /export
  REFUSES to run on any that is not waived by an explicit
  `"value_waivers"` entry in the manifest, named like every other waiver
  here. Over the eleven part sheets of a live set it reports nothing on
  the nine that place everything, and on the two that do not it names
  exactly what is missing — including a ⌀71.5 f7 (SPIGOT) callout that is
  not on the sheet at all.

### Compatibility

A manifest that asks for none of this gets none of it: every sheet of
four real sets — eleven sslxbt part sheets, the TPE assembly and its
parts, amogha RES-41-LH-01 and `samples/out/RES-SAMPLE-01` — redraws byte
for byte. The value check is new output, not new ink: it adds a `values`
list per sheet in sheets.json and a line to the /draw log.

## v0.8.0 — 2026-11-24

Three faults found drawing a real set, and the paper size they ran into:
[#7](https://github.com/MusaCAD/fabrication_pipeline/issues/7),
[#8](https://github.com/MusaCAD/fabrication_pipeline/issues/8),
[#9](https://github.com/MusaCAD/fabrication_pipeline/issues/9) and
[#10](https://github.com/MusaCAD/fabrication_pipeline/issues/10).

### Fixed

- **A feature control frame could still be drawn with no leader, and not
  reported** (#7). v0.7.0 made that a loud failure, but only on the paths
  it knew about: when the slot under a callout was taken, the widened
  ladder walked away from it and landed under a NEIGHBOUR's callout,
  where the frame needed no leader because a callout had been found at
  all. A frame is now emitted only when it TOUCHES its own size
  annotation — directly under or over it, overlapping across, with no
  other annotation in the gap (`draw._frame_attached`) — or carries a
  leader to it; otherwise the sheet fails with the reason and no frame
  ink is written. On the real sheets this moved a runout frame off a
  "2 x M4 ACROSS" note and onto its own ⌀51.8 spigot callout, and gave a
  perpendicularity frame that had been sitting under a stranger's ⌀180
  dimension a leader to the boss it controls.
- **A frame on a shoulder face leadered to the far side of the view**
  (#7). A face seen edge-on on a turned part is one short line EACH SIDE
  of the axis; `face_line` took the longest, which was as often the far
  one, and the leader then ran the width of the part, along the face
  line, through the section hatch. `face_lines` returns every segment of
  the face and `place_frame_near_face` takes the one it can reach by the
  shortest clear route; a route through the hatch (`hatch_polys` /
  `crosses_polys`) is taken only when there is no clear one.
- **A datum box crowded out by the callouts stacked under its own** (#7).
  Every spot within ±12 mm of the shoulder was the next callout's text,
  and datum A came out unresolved whatever order they were in. It now has
  the far end of its own landing to hang from (ISO 1101 5.3's extension
  of the dimension line) and, where even that is taken, the sheet is
  re-composed with the slot under that callout reserved
  (`draw.gdt_reserve`, claims of kind `"slot"` that only the frame and
  datum hung on it may use, released once they are placed). The retry
  runs only when the first pass failed, so a sheet whose GD&T already
  placed keeps the layout it had.
- **/judge judged a part drawn on ANOTHER part's sheet at the wrong
  scale** (#8). One disc of a kit, drawn 2:1 on the kit's sheet and
  carrying its DRG NO. with `sheet: false`, was judged at /judge's own
  suggested 1:1 and warned about thin features no manifest scale could
  clear, while the lock skipped it altogether. Both stages now resolve
  the sheet a part is drawn on (`judge.sheet_scales`) and judge it at
  that sheet's scale; a part no sheet draws at all is not judged for
  legibility, since nothing is drawn for it (`judge.not_drawn`).
- **Wrong quantities in a grouped assembly parts table** (#9). An O-ring
  used four times inside one sub-assembly printed P.NO. "17, 17, 17, 17"
  with QTY 16, a nut used six times across two printed "18, 18" with QTY
  12, and heading rows showed the number of parts under them (21, 22)
  where the sub-assembly itself is used once. Quantities now come from
  `part_usage`, once: `group_usage` counts instance paths per
  sub-assembly, every P.NO. gets exactly one row, a part used under
  several sub-assemblies is listed once in a common section instead of
  counted in each, a heading states the sub-assembly's own quantity
  (`sub_assembly_qty`) and carries no item number, a hardware group row
  lists each number once and only exists for two or more of a kind (so no
  row reads "1 ITEMS"), and TOTAL is the sum of the rows.
- **The pictorial box could be drawn across the parts table** (#9). The
  assembly sheet placed it before claiming the table's rows and without a
  floor, so it slid down into the bottom band; part sheets had always
  claimed the rows first.

### Added

- **A target may name WHICH feature of its size it means** (#7): size
  alone does not identify a feature on a tube bored the same at both
  ends, where the last callout authored silently won. A datum or frame
  target may carry a selector — `bore_r35.75@tail` for the callout whose
  manifest `"id"` is `tail`, or `bore_r35.75@x280` for its coordinate in
  the view's own axes — and a target that still fits two annotations
  fails, at the lock (`manifest.ambiguity_problem`) as well as at /draw.
- **Per-sheet paper size** (#10). A part entry or `assembly_sheet` may
  state `"paper": "A3L"` (or `{"size": "A3", "orientation":
  "landscape"}`) and is drawn on that paper's title block, named in the
  top-level `"templates": {"A3L": "/abs/path.musa"}`. One set may mix
  papers — an A3-landscape assembly sheet among A4 part sheets — and
  pdfunite merges them. The geometry is measured, not restated: a paper
  template is the A4 one widened (same units, same row pitch, same text,
  the same printed size, the title block travelling with the right edge),
  so `musa_writer.template_geom` takes the difference between the two
  furniture bounds as the widening and picks the smallest paper it fits.
  S0 therefore never changes — the title block prints identically on
  every sheet of a set and all the extra millimetres go to the drawing
  area. `tools/widen_template.py` makes such a template from the default
  one. sheets.json records each sheet's paper, /export plots on it and
  checks the harness agrees, /judge sizes the fit with `judge.area_mm`,
  and the lock checks the paper is one the harness is measured for and
  that a template exists for it.
- `manifest.quantity_problems` fails the lock when a manifest quantity
  has drifted from the model's own usage count.

### Compatibility

An existing manifest redraws byte for byte: no paper statement means A4
portrait with the measured S0 to the digit, and the GD&T retry pass runs
only where the first pass failed. Verified on four real sets — eleven
sslxbt part sheets, the TPE assembly and its parts, amogha RES-41-LH-01
and `samples/out/RES-SAMPLE-01`. Four sheets change, each because it
carried one of the faults above: two sslxbt sheets (the runout frame and
the two shoulder leaders), the TPE insert (its ⊥ frame was one of the
silently unleadered ones) and the sample (its datum now places, which
also lets the balance pass centre the sheet).

## v0.7.0 — 2026-11-24

Two GD&T cases common on turned parts could not be drawn
([#6](https://github.com/MusaCAD/fabrication_pipeline/issues/6)).

### Fixed

- **A datum on a feature of size the views show only EDGE-ON.** A turned
  part drawn as a side view and a section shows its spigot or bore as a
  pair of lines, never as a circle, and `place_datums` demanded a circle
  before it would hang the triangle on the feature's size callout — so a
  datum on a ⌀71.5 f7 spigot failed with `datum-A-no-size-dim-r…` although
  the callout was right there on the sheet. What a datum needs is the
  feature's SIZE dimension (ISO 1101 / ISO 5459), not a circle: when a
  callout carries that size — including an `at`-anchored one, which still
  carries `circle_r` — the triangle now goes on its leader's landing. The
  circle is used only for the other case, a datum in line with a diameter
  dimension.
- When nothing on the sheet carries that size, the failure now says what
  is missing and what would fix it: `datum-A: no size dimension for r23.5
  in view 'front' — add a %%c callout for it there, or a view showing the
  feature as a circle`.

### Added

- **Feature control frames on a plane face.** A face is drawn edge-on, so
  a perpendicularity, flatness or parallelism frame attaches to that line
  with a leader ending in an arrowhead on it (ISO 1101 5.2). New frame
  targets: `face_x<coord>` / `face_y<coord>` — a face at that coordinate
  in the view's own axes, the longest drawn edge there winning — and the
  named view edges `bottom_face` / `top_face` / `left_edge` /
  `right_edge`. Such a frame is placed BESIDE the view, square to its
  face, so the leader is short; parking it in the annotation band means a
  leader across the view and through whatever callouts stand between.
- A frame that can reach nothing in its view now FAILS instead of being
  drawn without a leader, pointing at no feature at all. The message says
  whether the feature is not drawn there or its leader has no clear route.
- `/finalise` checks each frame's target form and that every datum letter
  a frame refers to is a datum the sheet actually carries
  (`manifest.gdt_problems`) — a frame referring to a datum that is not on
  the drawing cannot be measured.

### Compatibility

Existing sheets are untouched: the wider search for a frame's position
only runs where no leader is possible at all. Verified byte-identical on
`samples/out/RES-SAMPLE-01`, the TPE assembly sheet and the amogha
RES-41-LH-01 sheet (real GD&T, two frames and a datum).

## v0.6.0 — 2026-11-24

Two issues from a live project, both blocking a locked manifest from
drawing in full:
[#4](https://github.com/MusaCAD/fabrication_pipeline/issues/4) and
[#5](https://github.com/MusaCAD/fabrication_pipeline/issues/5).

### Fixed

- **Thin features are judged at the scale the sheet is drawn at** (#4).
  `/judge` measured legibility with the scale it suggested itself, so a
  0.5 mm disc that /finalise puts on a 2:1 sheet — printing at a legible
  1.0 mm — was still reported as thin at 1:1 and had to be waived at the
  lock. It now takes the part's scale from the manifest (a locked one
  first, then a draft) and falls back to its own suggestion only when
  there is no manifest; the finding says which it used. `manifest.py lock`
  re-runs the same check, so a scale chosen at /finalise that is still too
  thin does not lock without a waiver, and one raised far enough needs no
  waiver at all. The judgement records `scale_used` beside
  `suggested_scale`.

### Added

- **Assembly sheets can carry a section** (#5). `assembly_sheet.section`
  works like a part sheet's — cutting plane, arrows, "SECTION A-A" — with
  the conventions an assembly needs (ISO 128-50):
  - every cut part is hatched SEPARATELY, and parts that touch in the cut
    get a different hatch angle or spacing. The styles come from colouring
    the adjacency graph of the cut areas, so the distinction follows the
    drawing rather than the part numbering;
  - `section.not_sectioned` lists the parts a section must not cut along
    their length — shafts, rods, screws, nuts, pins, O-rings. They are
    drawn whole inside the cut (`section_exempt` in fc_project, which cuts
    each instance separately);
  - a cut region thinner than 1 mm printed is filled solid.
- **Detail views on assembly sheets**: `assembly_sheet.detail_views`, a
  list of `{label, scale, of, center, radius, balloons}` using the part
  sheets' detail machinery from v0.4.0 (so their geometry is the parent
  view's own ink enlarged), each with its circle and letter on the parent
  view. A part too small to read in the main view is ballooned in the
  detail instead.
- **One balloon per part number on the whole sheet.** Balloons used to be
  drawn per INSTANCE, so a part with qty 3 carried three identical
  balloons. Each part number is now ballooned once, in the view that shows
  it best (the manifest's `balloon_in`, else the detail that lists it,
  else the section, else the front view), and every view's balloons share
  one knee column so leaders do not cross between views. A part number no
  view shows fails the sheet.
- **A parts table grouped by sub-assembly**, built on the v0.5.0 tree:
  `assembly_sheet.parts_table` `{group_by: none|sub_assembly,
  group_hardware, total}`. Grouped, each sub-assembly gets a heading row
  carrying its own quantity, followed by its parts, with a TOTAL row at
  the end. When the rows do not fit the drawing area the fallbacks run in
  order — group bought-out hardware into one row per kind, then move the
  rest onto a continuation sheet (same DRG NO., "SHEET 2 OF 2") — and the
  one used is reported in the /draw log and in `sheets.json`
  (`assembly_report`). Text is never shrunk below the template's floor.
- `/finalise` validates all of it (`manifest.assembly_sheet_problems`): the
  section's projection and the parts it names, each detail's parent view,
  standard-and-enlarging scale and free letter, the parts named by
  `balloons` / `balloon_in` and the views they point at, and the table's
  grouping mode.

### Changed

- The assembly composer may now return more than one sheet, so
  `build_assembly_sheet` returns a list and `sheets.json` gains
  `assembly_report` (and `sheet_of` when a table continues).
- **Defaults are the old sheet exactly**: no section, no details, an
  ungrouped table with no TOTAL row. An existing flat assembly sheet
  redraws byte-identical — except that a part with several instances now
  carries one balloon instead of one per instance, which is the point of
  the change.

## v0.5.0 — 2026-11-23

### Fixed

- **Nested sub-assemblies are followed to the real parts**
  ([#3](https://github.com/MusaCAD/fabrication_pipeline/issues/3)).
  `/analyse` followed every link exactly one level, so a sub-assembly file
  was reported as if it were a part and the parts inside it were never
  analysed at all. On the 700 W enclosure model (10 sub-assemblies, 100
  real parts) the analysis listed **10 parts — every one of them an
  assembly file** — and /finalise would have proposed a part sheet for
  each. It now reports 282 instances across those 10 sub-assemblies, 100
  real part files, and no findings.

  The new `src/fc_tree.py` walks both shapes a sub-assembly takes in
  FreeCAD 1.1 — an `Assembly::AssemblyLink`, which mirrors the
  sub-assembly's parts into the top document as links to links, and a
  plain `App::Link` straight at another file's `Assembly::AssemblyObject`
  — to any depth. It is shared by `fc_analyse` and `fc_project`, so the
  report and the sheet can never disagree about what is in the model.
  Specifically:
  - mirrors are no longer counted at the top level as well (every
    sub-assembly part used to appear twice, once with the wrong target);
  - a nested instance's placement and shape are composed with their
    parents', so a sub-assembly away from the origin is analysed AND drawn
    where it really is (it used to draw at the origin, over the top
    assembly's own parts);
  - a sub-assembly's joints are read from its own file and re-addressed to
    the parent's instance paths, and a reference reaching through a
    sub-assembly (`SUB1.SPLATE.Vertex1`) resolves, so correctly joined
    parts are no longer reported as unjoined;
  - a cyclic sub-assembly link is refused with a named chain instead of
    being followed. FreeCAD 1.1.1 saves such a model and then **segfaults**
    when asked for the link's shape, so the cycle is found before any shape
    is touched.
- `/judge` walks the whole tree: an instance is joined when a live joint
  names its path or anything inside it (a joint on a part of a rigid
  sub-assembly locates that sub-assembly), never because a sibling or a
  parent is joined — so a genuinely unjoined part one level down is still
  reported, by path (`SUB1/SHIM`). Grounding is checked per assembly
  document, the top one and each sub-assembly.

### Added

- `assembly.instances` in `analysis.json` is now a tree (`path`, `kind`,
  `children`, global `position`/`bbox` per node); `assembly.part_usage`
  maps each real part file to `{qty, used_in}` and
  `assembly.sub_assembly_files` lists the sub-assembly documents. The
  markdown report prints the tree and a "Parts used" table.
- `/finalise` takes each part's QTY from `part_usage`, so the parts table
  counts a part correctly across every sub-assembly that uses it.
- Balloons resolve an instance by path, so a balloon on a sub-assembly's
  part still finds the P.NO. of the real part file.
- Fixtures and tests for two-level assemblies: three joint types through a
  sub-assembly with no false warnings, an unjoined part one level down
  that still warns, one part file used by two sub-assemblies (analysed
  once, counted twice), a plain-link sub-assembly, and a cyclic pair.

### Note

- Issue [#1](https://github.com/MusaCAD/fabrication_pipeline/issues/1)
  (FreeCAD 1.1 joint references) shipped in **v0.2.0** and is unchanged
  here beyond moving its resolver into `fc_tree` alongside the new
  through-a-sub-assembly case.

## v0.4.0 — 2026-11-20

Three drafting features turned and tubular parts needed before boards could
be drawn ([#2](https://github.com/MusaCAD/fabrication_pipeline/issues/2)).

### Added

- **Enlarged detail views.** Manifest part `"detail_view": {label, scale,
  of, center, radius}` — `of` names the view the region is taken from
  (`front`, `section`, `aux` or `flat`), `center` and `radius` are in that
  view's own coordinates. The region is clipped out of the parent view's
  projected geometry (edges, arcs and section hatch alike), redrawn at its
  own standard scale inside a thin boundary circle, captioned
  `DETAIL B (2:1)`, and marked with a matching circle and letter on the
  parent view. It is placed in free space, clear of the other views'
  dimension gutters, and collision-checked like every other annotation —
  the two-views rule is now **two views plus an optional detail**.
  **Its dimensions read true millimetres.** A DIM always displays the
  distance between its own def points, so a detail drawn at k times size
  dimensions through a DIMSTYLE carrying `DIMLFAC = 1/k` (the new
  `DIMUNITS` record): a 2:1 detail on a 1:5 sheet is drawn 10x and its
  style's factor is 0.1. Detail dims are authored in the parent view's
  true millimetres; `/draw` moves them onto the enlarged geometry.
- **Datums on a feature of size.** A datum target may now name a feature
  instead of a view edge: `"target": "bore_r12.5"` (any `<kind>_r<radius>`,
  the radius always in true millimetres). The datum is then the feature's
  AXIS, so the triangle goes on that feature's own size annotation — the
  shoulder of its callout's leader, as ISO 1101 and ASME Y14.5 draw it, or
  in line with its diameter dimension line when it is dimensioned that way.
  A feature with no size annotation fails the sheet rather than carrying a
  triangle that identifies nothing, and the box is placed clear of other
  labels so it cannot be read as theirs.
- **Coaxiality and circular runout** feature control frames, beside the
  existing flatness, position and perpendicularity. Coaxiality's tolerance
  zone is cylindrical, so its value carries the diameter sign.
- `musa_plot --dump-dims` prints every dimension on a sheet with the label
  **MusaCAD itself composes** for it (its own `compute_dim_geometry`, the
  plot's path), then exits without plotting. `common.dump_dims()` parses
  it. This is the only way to check what a sheet reads, and it is what the
  detail-view tests assert against. Rebuild the harness (`tools/build.sh`)
  to get it.
- `samples/sample_sheet.py` draws `samples/out/RES-SAMPLE-01.pdf`, a
  bushing with a 2:1 detail of its retaining groove, a datum on its bore
  and coaxiality/runout frames. It goes through the real composer but
  needs no model and no FreeCAD, so it is a quick look at the layout
  engine after a change.

### Changed

- `/finalise` (`manifest.py lock`) validates the new keys: a detail view's
  parent must be a view the sheet carries, its scale must be a standard one
  that really enlarges, its label must be a single letter that does not
  collide with the section's, and its centre and radius must be usable.
  Datum targets must be a known view edge or a parsable `_r<radius>`.
- `place_callouts` also reports each callout's leader landing, and
  `place_datums` / `place_fcfs` take the per-view linear factors, so a
  radius target means the same feature whatever view it is resolved in.

## v0.3.0 — 2026-11-19

### Changed

- **Company title blocks are project files.** The pipeline ships only its
  default `templates/template.musa`; a project keeps its own title block
  in its own folder and the manifest names it by absolute path
  (`"template": "/path/to/project/fabrication/template/template_x.musa"`).
  A bare name still resolves inside `templates/`. Company templates are
  removed from `templates/`.
  **Upgrade:** copy any company template you used from `templates/` into
  its project and set the manifest's `"template"` to that absolute path.
- `/finalise` (`manifest.py lock`) refuses a template that is missing,
  does not parse, or whose logo does not resolve.

### Added

- **Company logos on the title block.** A template may carry a raster
  logo: a sidecar `<template stem>.logo.json` next to it names a PNG
  (relative to the template's folder) and a box in template units. `/draw`
  records each sheet's logo rectangle in `sheets.json` (scaled with the
  template and fitted to the image's aspect, so it prints at the same size
  at every sheet scale) and `/export` stamps it into the PDF next to the
  shaded pictorial. Templates without a sidecar plot exactly as before.
- `common.musa_plot_cmd` builds the harness command line; `run_musa_plot`
  takes any number of stamps.
- Tests for the logo sidecar, the stamp rectangle at several scales, the
  harness command, template resolution and the lock-time template check.

## v0.2.0 — 2026-11-18

### Fixed

- **Assembly joints in FreeCAD 1.1 are read again**
  ([#1](https://github.com/MusaCAD/fabrication_pipeline/issues/1)).
  `/analyse` built each joint's connection list from the joint's `OutList`,
  keeping the `App::Link` objects. FreeCAD 1.1's Assembly workbench writes
  joint references as `Reference1 = (AssemblyObject, ["LinkName.Vertex1",
  ...])`, so the `OutList` holds only the Assembly object and every joint
  but the grounded one came back connecting nothing — `/judge` then warned
  "instances with no joint" for parts that were in fact fully joined (on
  one 14-joint assembly, 13 of 14 instances were reported loose).
  `fc_analyse` now reads `Reference1`/`Reference2` and the grounded joint's
  `ObjectToGround`, resolving the instance from the head of the subname
  path, and still falls back to the `OutList` scan, so FreeCAD 1.0 and
  older assemblies (references pointing straight at the link) read exactly
  as before. A genuinely unjoined instance is still warned about.
- A suppressed joint is now reported as `"suppressed": true` in
  `analysis.json` and no longer counts as joining the instances it names —
  it sits in the tree but constrains nothing.

### Added

- ISO 6410 thread convention: the model carries the real helix, the
  orthographic views project the thread blank (manifest
  `"project_feature"`) and draw the root line from manifest `"threads"`.
- Angular references: a labelled centre line through each angularly placed
  feature, a `0 REF` datum label and a CCW direction arc.
- Bought-out items (manifest `"sheet": false`): P.NO. row and assembly
  balloon, no sheet of their own; print weight falls back to grams below
  0.01 kg.
- Sheet-metal and plain-solid parts: the part of a document is its tip
  solid (`src/fc_shapes.py`), and a `*_Flat` twin drives a flat-pattern
  view with a bend table.
- Standalone part packs: `/analyse <dir> --no-assembly` and `--parts`.
- `templates/template_solon.musa`.
- A test suite: `python3 -m unittest discover -s tests -v` (stdlib only).
  The assembly tests build throwaway FreeCAD 1.1 assemblies with the real
  Assembly workbench and run the FreeCAD-side scripts against them; they
  skip themselves when the FreeCAD AppImage is absent, and never touch
  `reports/`, `manifests/` or `output/`.

### Changed

- `judge.assembly_findings()` is now a function of the analysis dict
  rather than inline in `main()`, so the model-level checks are testable.
- `src/fc_analyse.py` only runs its entry point when `FABPIPE_ARGS` is
  set: FreeCAD's `-c` executes a script as a module named after the file,
  never as `__main__`, so a `__main__` guard would never fire and the
  module could not be imported by the tests.
- Layout engine, `musa_writer` and shaded-pictorial refinements.

## v0.1.0 — 2026-08-01 … 2026-11-18

The pipeline up to commit `2ca1234`, released retrospectively: FreeCAD
model analysis, fabrication judgement, the locked manifest, MusaCAD `.musa`
sheet composition with the collision-driven layout engine, and A4 portrait
PDF export with the `musa_plot` harness.
