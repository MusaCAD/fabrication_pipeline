# Fabrication Pipeline — Project Memory

FreeCAD assembly/part models → analysis → judgement → locked manifest →
MusaCAD (.musa) fabrication sheets → PDFs (A4 portrait, or the paper a
sheet states). Company: Renewable
Energy Systems Ltd (RES); drawings are drawn/designed by "Er. P. PRANAY".
Style target for every sheet: `reference/0982_001-1.pdf`.

License: LGPL-3.0-or-later (COPYING/COPYING.LESSER, SPDX tags per source
file, convention mirrored from MusaCAD). Org policy: NEVER add a Claude
co-author line to git commits.

## Usage vs development (session contract)
- DRAWING-GENERATION sessions (other chats): USE the pipeline via the slash
  commands only — never modify src/, tools/, .claude/, templates/ there.
  Per-project state (reports/, manifests/, output/) is gitignored and
  local to each project run.
- SOFTWARE-UPDATE sessions (this chat's lineage): modify the software,
  keep CLAUDE.md + README.md in sync, commit + push to
  git@github.com:MusaCAD/fabrication_pipeline.git (branch main).
- Per-project DELIVERY: every project states its folder (ask if not given);
  manifest "deliver_to" copies the final sheet PDFs + print_set there on
  /export (e.g. /home/pranay/projects/lisocl2/fabrication/). output/ stays
  a per-run working area only.
  ONE PDF PER SHEET (issue #24): a drawing that runs to two sheets has two
  entries in sheets.json under ONE drawing number, so each is plotted to
  its own file — `<DRG>_SH1.pdf`, `<DRG>_SH2.pdf` (export.sheet_pdf_name,
  by the sheet's own `sheet_of` when it states one, else by order) — and
  the drawing's `<DRG>.pdf` is those merged in sheet order (by
  `sheet_of`, whatever order sheets.json lists them in — issue #79). The print set
  carries every SHEET once in sheets.json order; delivery takes the
  DRAWINGS and the print set, not the loose sheets. A one-sheet drawing
  keeps its plain `<DRG>.pdf` exactly as before.
- A DEVELOPMENT RUN NEVER DELIVERS INTO A PROJECT'S FOLDERS (2026-12-15):
  reproducing a bug on a real manifest means plotting a real project's
  sheets, and a staged copy of that manifest carries the project's own
  `deliver_to` — so an /export run from a dev worktree OVERWROTE the 13
  tracked sheet PDFs in
  /home/pranay/projects/sslxbt/mechanical/fabrication/tf07a/, and the
  clean-up that followed then DELETED them; the project restored them
  from git. In a SOFTWARE-UPDATE session every output path —
  `deliver_to` first of all, and anything else a reproduction writes —
  points inside the worktree or the session scratchpad, before the run,
  not after it. /export is NOT run with a `deliver_to` outside them
  unless the user has said so for that run: the delivery folder is the
  project's, it holds files nothing in this repo tracks, and a dev run
  has no business writing there.
- MusaCAD gaps found while drafting are FILED UPSTREAM (gh issue on
  MusaCAD/MusaCAD) — see memory musacad-gap-issues; workarounds live in the
  harness (e.g. --min-lw 0.30 floors hairline text strokes, MusaCAD
  issue #19 — issue numbers elsewhere in this file are this repo's).
- tools/musacad-libs/ holds MusaCAD static libs built OUT-OF-TREE by
  tools/build.sh (musa_cad tree never modified/rebuilt in place); rebuild
  after every musa_cad pull so headers and libs never diverge.

## Fixed paths (do not guess others)
| What | Path | Access |
|---|---|---|
| This project | /home/pranay/projects/fabrication_pipeline/ | rw |
| Target models (Round 0) | /home/pranay/projects/lisocl2/extrusion_jig_x3/ | **READ-ONLY** |
| Top assembly | assembly_extrusion_jig.FCStd (in model dir) | READ-ONLY |
| MusaCAD dev source | /home/pranay/projects/musa_cad/ | **READ-ONLY** (API reference + prebuilt libs) |
| Drawing template | templates/template.musa | rw (treat as canonical) |
| Reference drawing | reference/0982_001-1.pdf | READ-ONLY (style target) |
| FreeCAD | /home/pranay/programs/FreeCAD_1.1.1-Linux-x86_64-py311.AppImage | executable |
| Plot harness | tools/bin/musa_plot (build: tools/build.sh) | built artifact |

## Toolchain facts (verified Phase 0, 2026-08-01)
### FreeCAD 1.1.1 headless
- `<AppImage> -c <script.py> </dev/null`; script must end
  `sys.stdout.flush(); os._exit(0)` (else hang / lost output).
- `-c` runs the file as a module named AFTER THE FILE, never as
  `__main__` — a `__main__` guard would never fire. fc_analyse.py therefore
  guards its entry on `"FABPIPE_ARGS" in os.environ`, so the tests can
  import it without running it.
- Args go via env var `FABPIPE_ARGS` (JSON list) — see src/common.run_freecad.
- `TechDraw.project(shape, dir)` works headlessly → 4 groups (visible
  hard/smooth, hidden hard/smooth); edges discretize to polylines.
- Assembly is FreeCAD 1.x builtin workbench (Assembly::AssemblyObject,
  App::Link instances, App::FeaturePython joints).
- SUB-ASSEMBLIES come in two shapes and both occur (issue #3):
  `Assembly::AssemblyLink` (the GUI's Insert Component on an assembly file)
  MIRRORS every part of the sub-assembly as an `App::Link` in the TOP
  document, each mirror pointing at the sub-file's own link (a link to a
  link) and owned by the AssemblyLink's `Group`; a plain `App::Link` whose
  `LinkedObject` is another file's `Assembly::AssemblyObject` mirrors
  nothing and keeps its children in that other document's `Group`. Either
  way the real part is `getLinkedObject(True)` and the part FILE is that
  object's document. src/fc_tree.py walks both, at any depth, and is shared
  by fc_analyse and fc_project so the report and the sheet see ONE tree.
  Hard-won facts: a mirror's placement and Shape are relative to its
  AssemblyLink (compose with the parent, or a sub-assembly draws at the
  origin); mirrors must be excluded from the top level or every part is
  counted twice; a sub-assembly's joints live in ITS OWN file and are read
  there; an instance is identified by PATH ("SUB1/SPLATE") everywhere —
  report, joints, balloons; and asking a CYCLIC link for its `Shape`
  SEGFAULTS FreeCAD 1.1.1, so fc_tree refuses a cycle (issue -> /judge
  FAIL) before any shape is touched.
- JOINT REFERENCES come in two layouts and both must be read (issue #1):
  1.1's Assembly workbench writes `Reference1 = (AssemblyObject,
  ["LinkName.Vertex1", ...])` — the instance is the HEAD of the subname
  path and the joint's `OutList` holds only the Assembly, so an OutList
  scan finds nothing; 1.0 and older write `(link, ["Vertex1", ...])`,
  where the referenced object IS the instance. GroundedJoint carries
  `ObjectToGround`. A reference may also reach THROUGH a sub-assembly, as
  a three-part subname `SUB1.SPLATE.Vertex1` (AssemblyLink, mirror,
  element). fc_tree.resolve_ref_path handles all of them with one rule —
  start at the referenced object when it is itself an instance, else at
  this assembly's instances, then walk down the subname while it keeps
  naming children — and joints also report `suppressed` (a suppressed
  joint is in the tree but constrains nothing) and `assembly` (which
  assembly document authored it; "" = the top one).
- Origin planes/axes have 1e100 bboxes — filter to PartDesign::Body.
- A PROJECTION IS TIMED PER VIEW AND KEPT (issue #104): an assembly with
  detailed bought-out models ran past one 600 s limit for the WHOLE pass,
  silently, and threw away the front views it had finished when the
  section pass ran out. draw.project_jobs now shares a pass's jobs among
  PROJECTION_WORKERS FreeCAD processes, and the limit
  (PROJECTION_TIMEOUT_S, `/draw --projection-timeout N`) is on ONE job:
  fc_project prints a `PROGRESS` line as each job and each long step
  (load, thread blank, cut, view, instance) starts and ends, and
  common.run_freecad's `on_line` reads them as they come, says a step
  that took over SLOW_STEP_S with the part it was on, and starts the
  clock again at each job. A job that runs out is named with the step in
  progress and the parts with the most faces. Each finished job is
  appended to `<out>.done` with every document that run had open (path,
  size, mtime), and kept in output/work/projections/ keyed by the
  request and the FreeCAD-side code (FC_SOURCES): the next /draw reuses
  it while those files are unchanged, so a rerun projects only what is
  left. `/draw --fresh` projects everything again. A pass with no jobs
  starts no FreeCAD at all.
- A FACE OCC WILL NOT CONVERT (issue #96): fc_project moves every shape
  into the view frame with `transformGeometry`, which converts every
  surface to a B-spline, and what the projection makes of a B-spline is
  what every sheet has always printed. OCC refuses some faces: the
  rounded bend of a swept hook-up wire is a torus whose v range BRepTools
  reports as v0 .. v0 + 2 pi, and where v0 starts part way round (3.28)
  the subtraction comes out ONE UNIT IN THE LAST PLACE over 2 pi, which
  Convert_TorusToBSplineSurface rejects — even under the identity — and
  the whole view died with it. fc_project.to_view keeps the old path
  wherever it works, byte for byte; where the whole shape refuses it is
  taken apart (a compound into its children, named by instance path; a
  compound of one keeps its parent's name), and a child that still
  refuses into its FACES: those that convert are converted, a refused
  face that is its own whole parameter rectangle (a pipe bend, a fillet,
  a turned band — area equal to the rectangle's) is rebuilt on its own
  surface trimmed PERIOD_TRIM short of one period and converted
  (`_one_period`), and any other refused face is moved EXACTLY
  (transformShape; the view matrix is a rotation). The faces are sewn
  back into one shell, so shared edges are drawn once. Nothing is left
  out, and every face not simply converted is named in the job's
  `warnings` — /draw prints them (`projection: warning:`), repeats them
  in its summary and records them in sheets.json
  (`projection_warnings`, absent when there are none). They are not
  faults: the view is complete. The exact surface is the LAST resort,
  not the first: OCC's hidden-line pass on an exact torus whose range
  starts part way round draws the seam a second time as a whole circle,
  so the wire came out with a ring round its bend. A converted shape's
  BoundBox is its poles' and an exact torus's is OCC's conservative one,
  so neither measures the drawing: the projected outline does.
  samples/sample_swept_wires.py + make_wire_model.py draw a general
  arrangement with the issue's wire, point for point.

### MusaCAD (source tree v0.10.0, kFormatVersion 51)
- No scripting API, no CLI args. We author `.musa` v14 text directly
  (grammar reverse-engineered from musa_cad/src/core/io/native_format.cpp)
  — the reader refuses only a version ABOVE its own kFormatVersion
  (include/musacad/core/io/document.hpp), so a v14 file still parses as
  MusaCAD moves on; the harness is what has to keep up, not the grammar
  and plot with our own harness `tools/bin/musa_plot` (extended copy of
  musa_cad/tools/plot_check.cpp, linked against the prebuilt release static
  libs — musa_cad tree itself is never modified or rebuilt).
- Harness: `QT_QPA_PLATFORM=offscreen tools/bin/musa_plot --file s.musa out.pdf
  --paper A4 --portrait --scale N:D --window x0,y0,x1,y1`
  → prints `[musa_plot] ok ... mm_per_unit=...` (parse this for QA);
  exit 1 + "parse FAILED" on bad .musa.
- `--dump-dims` prints one line per DIM — def points, measured distance and
  the LABEL MusaCAD composes for it (compute_dim_geometry, the plot's own
  path) — then exits without plotting. The only way to check what a sheet
  READS; common.dump_dims() parses it. Use it on every detail view.
- Parser is STRICT: exact token counts; TEXT/MTEXT need content + font lines
  (font line mandatory in v14, empty = stroke font); file starts
  `MUSACAD 14`, ends `END`; unknown record key kills the whole file.
- A TIE ROUNDS ONE WAY ON EVERY PAPER (issue #26): def points are placed
  full size at offsets that differ per paper, so a value exactly halfway
  between two printed ones (362.625 at two places) landed either side of
  the boundary depending on where the view sat, and glibc's `%.2f` rounds
  an exact tie half-to-EVEN — one model, one manifest, two different
  numbers on A4 and A3. draw.snap_value/snap_def_points move the far def
  point by a micrometre on a TIE ONLY (TIE_WINDOW), so the measurement is
  a hair past the boundary and rounds half AWAY FROM ZERO wherever the
  sheet puts it; every other dimension is left exactly as it was, down to
  the byte. A detail view's DIMLFAC is applied before the test, so what is
  snapped is the value the reader sees.
- DIM entities always display the measured def-point distance (cannot fake).
  The ONE honest lever is `DIMUNITS idx lunit frac rnd lfac aunit adec+1 alt
  altu altd altf altrnd post apost` (15 tokens exactly, v40): its `lfac`
  (DIMLFAC) multiplies every measured length before it is written. That is
  how an enlarged DETAIL view reads true millimetres — geometry at k times
  size, style at lfac = 1/k. musa_writer.dimunits() writes it; it must come
  AFTER the DIMSTYLE records (SheetContext.dimunits renders it there).
- MTEXT IS MEASURED AS AUTOCAD MEASURES IT (issue #87, MusaCAD bdf02a5,
  2026-12-16): a block's height runs from the cap top of its first line
  to the baseline of its LAST — (n-1) * 5/3 h + h, mw.mtext_block_h — so
  a BOTTOM attachment puts the last baseline ON its anchor and a MIDDLE
  one the middle of that height. It used to carry a whole line gap under
  the last line (bottom-attached text sat 0.667 h above its anchor,
  middle 0.333 h), the pipeline modelled that, and once the harness was
  rebuilt every such label printed lower than it was placed and claimed:
  a notes block's last line on the parts list's top rule, a matrix's row
  names on their wires, every balloon number a third of a letter low
  (mw.MC_DY was the old fudge, now 0). mw.mtext_ink models the new
  layout; mtext_anchor_for_ink turns an ink box into an anchor, so a
  caller never hand-codes a lift; glyph_descent knows the shallow
  descenders too (Q , $ _ | drop 1/6 h). `musa_plot --dump-mtext` prints
  each MTEXT's real ink from layout_mtext itself (common.dump_mtext), and
  tests/test_mtext_layout.py holds the model to it for every attachment,
  line count and turn — REBUILD THE HARNESS after every musa_cad pull.
  A LEADER's own label is a plain text run, not layout_mtext, and did
  not move.
- Angles in radians. `%%p` ±, `%%c` ⌀, `%%d` °. ANSI31 = section hatch.
- THE CODES ARE EXPANDED AT THE FILE'S EDGE (issue #54, MusaCAD #164):
  MusaCAD runs a TEXT, an MTEXT, a LEADER and a dimension's OWN prefix
  and suffix through `text::substitute_text`, and a STYLE's DIMPOST
  through nothing — so `"tol_sym": 0.1` printed `49 %%p0.10` on paper.
  mw.substitute_text mirrors that table (codes, `%%nnn`, `\U+XXXX`,
  the decoration toggles) and mw.dimunits puts the GLYPH in DIMPOST;
  everywhere else the pipeline goes on spelling it `%%p`. The composed
  label of a diameter or angular DIM already carries the glyph
  (verified with --dump-dims), so a `%%` left in one is always a fault.
- Always use src/musa_writer.py helpers, never hand-format records.

## Scale model (THE core invariant — hard rules)
- A sheet's paper and its template's aspect ratio are INVIOLABLE.
  Uniform scaling only. Non-uniform scaling of anything = bug.
- Sheets are authored in mm. Template is scaled uniformly by
  `t = S0 * den/num` (S0 = 0.180175 mm per template unit, the A4-portrait
  fit factor measured at 300 dpi); part geometry is placed FULL SIZE
  (1 unit = 1 mm) so DIM labels read true millimetres; the sheet is plotted
  `--scale num:den`. Result: template prints at constant size, part prints
  at exactly num:den, dims are truthful.
- Standard scales: 1:1, 1:2, 1:5, 1:10, 2:1, 5:1. The title block SCALE
  field must state the plotted scale exactly (export.py cross-checks
  mm_per_unit; qa-checker re-checks).
- If a part can't fit legibly: smaller standard scale, a BIGGER SHEET, or
  split across sheets — decided with the user, never by distorting the
  template.
- Template extents (units): (19.134764, 60.998651)–(1083.860831,
  1669.978313). Drawing area: x 58.545–1044.426, y 460.083–1516.995.
  Sheet window at scale num:den: (0,0)–(1064.726·t, 1608.980·t).
- PAPER PER SHEET (issue #10): a part entry or `assembly_sheet` may state
  `"paper": "A3L"` (or `{"size": "A3", "orientation": "landscape"}`);
  omitted = A4 portrait, so an existing manifest redraws unchanged. The
  sheet is then drawn on that paper's title block, named in the top-level
  `"templates": {"A3L": "/abs/path.musa"}` (the plain `"template"` stays
  the A4-portrait one). The whole set may MIX papers — one A3 assembly
  sheet among A4 part sheets — and pdfunite merges them.
  A paper template is the A4 one WIDENED, made by
  `tools/widen_template.py <src> <dst> --paper A3 --landscape`: same
  units, same row pitch, same text, same PRINTED size, with the trim
  frame stretched and the title block, parts table and revision table
  travelling with the right edge and the top. So S0 never changes, the
  title block prints identically on every sheet of a set, and all the
  extra millimetres go to the drawing area.
  musa_writer.template_geom MEASURES the widening from the file (bbox vs
  the default's) and picks the smallest paper it fits (paper_for) — a
  project states nothing but the paper it wants on the sheet. A template
  that is not such a variant fails there. common.PAPER_PAINTABLE holds
  what the harness can paint per paper, measured from musa_plot's own
  report at 300 dpi; SheetContext.fx moves a title-block x with the right
  edge; sheets.json records each sheet's paper, export.py plots and
  re-checks it, and judge.area_mm judges the fit on it.
  THE FURNITURE TRAVELS WHOLE (issue #28): the revision table, the parts
  row and the title block run border to border on the A4 sheet, so moving
  only their right-hand ends STRETCHED each of them by the whole widening
  — 221 mm on A3 landscape — and the sheet went out with a row of empty
  cells across the top and an empty box beside the title block, holding
  nothing and reading as part of the title block. Both ends move now and
  each band is CLOSED on its new left edge (widen_template.furniture_band
  / closing_rules; the border runs through both bands and a corner mark
  lies outside it, so neither is furniture and neither travels). The room
  they leave is DRAWING AREA: common.sheet_geom returns `sheet_area` (the
  whole sheet inside the border) and `blocks` (the furniture reserved in
  it) beside the unchanged `drawing_area`, which stays the band between
  them and is still where the views, the parts rows and the balloon
  columns go. The blocks are MEASURED off the file
  (musa_writer.template_furniture), so a variant widened before this —
  rules stretched to the border — gives a block that spans the sheet, is
  ABSORBED into the area's edge, and redraws byte for byte; an A4 sheet
  likewise. draw.Layout takes `sheet_area` as its area, claims each block
  and refuses a rect that overlaps one, so an annotation may use the
  freed band and nothing may land on the title block; `ctx.areas` is the
  band first and the whole sheet second, so every free-space search
  (_free_spot, _lowest_free, place_notes, pictorial_box) keeps today's
  answer where today's answer exists and uses the new room only when it
  must. layout_check takes the blocks too: their own rules and text are
  furniture, and an annotation that lands on them is `text-off-sheet`.
  A logo box belongs IN the title block — mw.template_elements_off_sheet
  measures it against that block, since one in the drawing area would
  print under the views.

## Drawing style rules (locked with user, from reference/0982_001-1.pdf)
- Per part: ONE sheet, TWO views. Front view (chosen per part at /finalise),
  fully dimensioned, upper band. ONE full section cut through the part
  middle: cutting-plane line (Center linetype) + solid arrowheads + "A"
  labels on the front view, ANSI31 hatch on cut faces, "SECTION A-A" label.
  Manifest `section.projection` ∈ {below, right, left} (default "below" =
  horizontal cut, reference style; right/left = vertical cutting plane
  projected to the side). Views stay feature-aligned on the shared axis;
  sight arrows are third-angle (away from the placed view) — flip in
  draw.py section_job + cutting_plane together if first-angle is requested.
  No extra views — features invisible in both views are flagged to the
  user, never silently added.
  A HALF SECTION SHOWS BOTH SIDES AT ONCE (issue #65): a symmetric
  article — a turned part, a flanged cover, a stack on one axis — states
  `"half": "left"|"right"|"top"|"bottom"` in its `section`, and that half
  of the SECTION VIEW is cut while the other half stays the outside
  elevation: the inside and the outside in one view, in the room one view
  takes. It is the SAME cut — fc_project intersects its removal box with
  that half space (section_cut's `half`), so the two halves come from ONE
  solid and can never disagree about where the part ends — and the cut
  faces are clipped to the half AFTER the nesting is settled
  (section_loops: a clipped loop's first vertex can lie on the split,
  where point-in-loop is a coin toss), so the hatch stops at the split
  and each part of an assembly still keeps its own area.
  The halves are divided by a thin chain CENTRE line, placed where
  fc_project says the plane fell (`half_split`, draw.half_split_line) —
  and the projection's own OUTLINE there has to come off
  (draw.strip_split_ink), because the cut piece really does have a planar
  face at the symmetry plane: drawn, it reads as an edge the part does
  not have and the chain line is invisible underneath it. It goes from
  the view's ink and from each instance's edges, so no balloon lands on
  ink the sheet no longer draws (issue #45's rule).
  The cutting plane on the parent view then runs HALF WAY across it, to
  the article's own centre line, with one end stroke, one sight arrow and
  one letter (ASME Y14.3 / ISO 128-50, draw.half_cut_side) — except where
  the symmetry plane is PARALLEL to that view's screen, a left/right half
  of a section projected below, which appears there as an area and not as
  a line: the plane is then drawn full length, as it always was. The lock
  refuses a half that is not one of the four, and a half asked for where
  there is no section (manifest.half_problems). An assembly sheet states
  it in its own `section` and every rule above holds there,
  `not_sectioned` included. A full section states nothing and draws byte
  for byte as before. samples/sample_half_section.py builds a real model,
  runs the real projections and draws a complete one.
- DETAIL VIEWS (the one sanctioned third view): manifest part
  `"detail_view": {label, scale, of: "front"|"section"|"aux"|"flat",
  center: [x, y], radius}` — centre and radius are in the PARENT view's own
  coordinates. The region is CLIPPED out of that view's projected
  primitives (draw.clip_prims / clip_loop_to_circle for hatch), so the
  detail is the parent's own ink enlarged and the two can never disagree.
  It is drawn k = (detail scale)/(sheet scale) times full size, bounded by
  a thin circle, captioned "DETAIL B (2:1)", with the matching circle +
  letter on the parent view. Its dims are authored in the parent's true
  millimetres (draw.detail_specs moves them) and read true through
  DIMLFAC = 1/k. It is placed in free space clear of the views' dimension
  gutters, with a DETAIL_PAD_MM ring for its own dims, and is
  collision-checked like everything else. /finalise refuses a detail whose
  parent view is not on the sheet, whose scale is not standard or does not
  enlarge, or whose label collides with the section's.
  WHAT THE DETAIL DIMENSIONS, THE PARENT DOES NOT (issue #36): a circle
  the detail dimensions — by a callout of its own or by the detail's own
  %%c dim — is not dimensioned again on the view it was taken from
  (draw.detail_covered_radii, merged into dim_circles' `suppress` before
  the parent views are dimensioned). A small bore called out on the
  detail still got the engine's automatic diameter on the section: the
  feature read twice, to two precisions, and on a small parent view that
  stray leader ran through the detail's own letter. `suppress_radii` on
  a callout silences a radius in the CALLOUT's view, and a detail's
  callout lives in "detail", so it could not reach the parent. A radius
  is only covered when EVERY circle of that size in the parent lies
  inside the region — four holes of one size with one of them enlarged
  are still three holes the parent must dimension — and what no detail
  covers can be named directly: part-level `"suppress_radii": {"section":
  [0.8]}`, a view mapped to radii in TRUE millimetres, checked at the
  lock (manifest.suppress_problems).
  IT DRAWS WHAT ITS PARENT DRAWS (issue #40): the enlargement carries the
  parent's HIDDEN edges only where the parent carries them
  (draw.draws_hidden / HIDDEN_EDGE_VIEWS — the front view and the end
  view do, a section and a flat pattern do not). detail_job used to clip
  the hidden list whatever the parent was, so a detail of a SECTION drew
  ink the section itself leaves out: a 0.5 mm ring turned on a domed end,
  enlarged 5:1, had the far side of its own circular edges drawn dashed
  across the cut face and read as an insert sunk into the part. One rule
  in detail_job, so both sheet kinds and a continuation sheet's details
  obey it.
- A REGION THAT IS NOT A PART (issue #66): a keep-out envelope, a
  clamping or contact zone on a face, the space an adjacent item takes.
  ISO 128-2 draws it in a long-dashed double-dashed (PHANTOM) outline and
  it takes NO balloon, NO parts-table row and NO hatch — nobody makes a
  keep-out. A part sheet and an assembly sheet both take `zones`:
  [{view, shape, label, ...}], stated in the VIEW's own coordinates like
  every other annotation, on any view that sheet draws. The shapes are
  `circle`, `annulus` (two rings), `rect` (a/b corners) and `cylinder`,
  which states the axis it runs along: `sight` draws the circle its
  silhouette IS from that direction, `h`/`v` with a `from`/`to` span
  draws the silhouette rectangle. A ring is drawn where a ring is SEEN —
  an annulus in a side view is a misdrawing, not a feature.
  The outline goes down WITH THE VIEWS and is handed on as the drawing's
  own ink (draw.place_zones -> `keep_off` and the view geometry), so
  leaders, dimensions and balloons all keep off a region that is not
  theirs; the label stands beside its own outline (zone_label_spot's
  rings), OVER the view and clear of its ink when nothing beside it is
  free (issue #32's rule), and is TIED back by a thin line past
  ZONE_TIE_MM, where it would otherwise read as somebody else's. A zone
  whose outline reaches into ANOTHER view is a fault naming it: it
  belongs to one view, and over the next one it reads as a feature of
  that view. EXCEPT A LOCAL SECTION (issue #81), which is drawn IN
  PLACE inside its own freehand boundary — a region of the front view,
  not a view beside it — so the two always overlapped and a zone in the
  broken-out region (the plan of a face hidden under a cover, where a
  zone is most often wanted) was refused whichever view it was stated
  on. The local job is marked `nested_in` its parent with its
  `region_r`, and draw.zone_inside reads the zone's outline SEGMENTS
  against the boundary circle: a zone on the front view is refused only
  where its outline CROSSES the boundary (half would read as the cut,
  half as the outside), and a zone on `local:<label>` only where it
  reaches out past it. A zone wholly inside the region may be stated on
  either. samples/sample_local_zones.py draws a contact circle on a
  local section and a seal ring on the front view inside it.
  A LEADER OUT OF A ZONE MAY CROSS IT (issue #88): the outline was ink
  that could never be a leader's own, so four pins inside a contact ring
  could not be called out at all — every knee on the sheet crossed the
  ring. Layout.zones keeps each zone, and crossing_ink passes over the
  outline of one that goes all the way round the arrow's target
  (draw.zone_encloses: anywhere inside an annulus's OUTER ring counts,
  its hole included, and a point ON the outline does not). Any other
  zone is still ink to keep off, running along the outline is still
  refused, and a slanting crossing ranks below a square one
  (Layout.zone_slant). THE LABEL GOES DOWN AFTER THE FEATURE DIMENSIONS
  (draw.place_zone_labels) and is tested against every dimension line,
  extension line and leader; once the overall dimensions are down it is
  asked again, and one a line now crosses is taken up and set down
  clear, or named. THE TIE meets the outline at ZONE_TIE_MIN_DEG or more
  and away from its corners (draw._tie_segment), and is drawn after the
  callouts and round them (issue #89), since a leader starts at one spot
  and a tie can end anywhere on its outline: it ran up a keep-out's
  own edge, where it could not be seen, and the layout check reports
  that now as `tie-on-outline`. samples/sample_zone_leaders.py draws
  five callouts out of three zones.
  The value check claims every label (verify._zone_claims —
  with no row and no balloon, the label is the only thing on the sheet
  that says what the region is) and the lock asks for a view this sheet
  draws, a shape the engine knows and the numbers that shape needs
  (manifest.zone_problems).
  PHANTOM IS A LINETYPE THE SHEET LOADS: MusaCAD's Linetype enum holds
  Continuous, Dashed, Center and Hidden and nothing else, so every other
  pattern is an `LTYPEDEF` record (v40) referenced as
  kFirstLoadedLinetype (4) + its place in the table
  (mw.ltypedef/use_linetype/loaded_props). The pattern is authored in
  PRINTED millimetres over LTSCALE_BASE, since LTSCALE already carries
  den/num, so it reads the same at every sheet scale. A sheet that loads
  one says `MUSACAD 40`; one that loads none is the v14 file it has
  always been, byte for byte. samples/sample_zones.py draws four.
- ANGULAR REFERENCES (for less technical vendors): manifest part "angle_refs"
  {"rays": [{angle, r0, r1, text}], "zero": {at, text}, "ccw": {r, a0, a1, at,
  lines}} draws a labelled centre line through each angularly placed feature,
  a "0%%d REF" datum label and a CCW direction arc (draw.py place_angle_refs,
  collision-checked against view ink + claims like every annotation).
- Per assembly: ONE sheet — front view, an optional SECTION, any number of
  DETAIL views, P.NO. balloons and the parts table (P.NO., DESCRIPTION,
  QTY, DRG NO., MATERIAL, SIZE, WEIGHT, REMARKS; "-" if unknown). All of it
  is manifest-stated under `assembly_sheet` and checked at the lock
  (manifest.assembly_sheet_problems), as a part sheet's decisions are:
  - `section` {enabled, projection, offset_frac, label, not_sectioned,
    half}.
    Each cut part is hatched SEPARATELY and parts that touch in the cut get
    a different hatch angle or spacing (ISO 128-50) — draw.py colours the
    adjacency graph of the cut areas, so it is about the drawing, not the
    part numbering. A cut region thinner than THIN_SOLID_MM printed is
    filled SOLID instead of hatched.
    AND A CUT AREA ALWAYS CARRIES INK (issue #55): a region smaller than
    its own hatch pitch got no line at all and printed as a BARE
    OUTLINE, which a reader takes for a hole — a section plane crossing
    a radial M4 screw cuts a 4 mm disc, 2 mm on paper at 1:2 against an
    ANSI31 pitch of 3.175 mm, with the balloon's own dot (ISO 6433)
    sitting inside what looks like a bore. draw.hatch_fit HALVES the
    spacing until the region holds a couple of lines
    (mw.hatch_lines_in counts them exactly: MusaCAD lays the family out
    from the pattern ORIGIN, so a line anywhere in the region's own
    extent along the perpendicular meets it), down to
    HATCH_PITCH_FLOOR_MM where hatch stops reading as hatch, and a
    region that holds none even there is filled SOLID. Halving keeps
    the six styles apart (1.0 and 1.6 become 0.5 and 0.8), so two parts
    that meet in the cut are still told apart; a region that already
    read is untouched, byte for byte. The same rule covers an assembly
    section, a DETAIL of one at its own scale and a part sheet's own
    (draw.section_hatches), the report names what was hatched close,
    and layout_check reads the finished sheet back as `hatch-empty`.
    `not_sectioned` lists the part ids a
    section must not cut along their length — shafts, rods, screws, nuts,
    pins, O-rings — resolved to instance paths and passed to fc_project as
    `section_exempt`, which leaves those parts whole inside the cut.
    THE PLANE CUTS WHAT IS FAR FROM IT TOO (issue #49): an uncut part
    running THROUGH cut parts — a screw in its hole, a rod through a disc
    stack, a pin in a knuckle — was drawn with no outline of its own,
    because fc_project.section_cut built its half-space from a slab four
    times the part's own extent CENTRED ON THE PLANE POINT: a part far
    from that point kept all of its volume and read as HIDDEN. The slab
    is built from the shape's own corners in the plane's frame now, so
    one plane cuts every part the assembly's cut passes through. And a
    part the table LISTS but whose own ink no view in the plan draws is a
    FAULT naming it (draw.parts_with_no_ink, `part-<pid>`): the balloon
    then lands on an edge the part SHARES with its neighbour, which names
    the wrong part, and the levers are a detail, a local section or
    `not_shown`.
    A DETAIL of that section is hatched the same way (issue #31):
    draw.detail_job carries each group's `instance` through the clip and
    draw.detail_hatches sends it to assembly_hatches with the SECTION's
    own colouring, so one part reads the same in both views and the
    reader can pair them — safe, because clipping to the circle only
    shrinks the cut areas, so every pair that meets inside it already met
    in the section. The THIN_SOLID test runs again at the DETAIL's own
    scale, which is the point of drawing it: a 0.4 mm cut filled solid in
    the section is hatched at 1:1 in the enlargement. A part sheet's
    section has one part and no instances, and its details keep the plain
    ANSI31 hatch, byte for byte.
  - `extent_dims` — WHICH VIEW carries the overall dimensions, and on
    which side of it (issue #30): `"front"` (the default, today's sheet
    exactly), `"section"`, `"none"`, or {view, which: ["w"|"h"],
    width_side: top|bottom, height_side: left|right}. The balloon
    columns stand on both sides of the views and a split fan reaches
    across the top of the drawing area — which is exactly where the
    front view's own overall dims go, so on the real A3-landscape sheet
    seven balloon leaders crossed a dimension line and the only lever was
    `front_extent_dims: false`, dropping dimensions a test facility asks
    for. The section carries no balloons when every part is ballooned on
    the front view. `draw.extent_dims_spec` reads it; the old
    `front_extent_dims: false` still means none.
  - `detail_views`: [{label, scale, of, center, radius, balloons, sheet}]
    — the part sheets' detail machinery (DIMLFAC and all), several per
    sheet, each with its circle and letter on the parent view. `"sheet":
    2` draws it on the CONTINUATION sheet instead (issue #19): sheet 1
    keeps the views and the section, sheet 2 carries the enlargements,
    their balloons and the rest of the table. The region is still marked
    on the view it comes from, and the letter there reads "B (SH 2)". A
    continuation sheet is made for the details even when the table fits. An assembly detail
    reserves only DETAIL_ASSEMBLY_PAD_MM of clearance: it carries no
    dimensions of its own, only balloons.
    THE LETTER BELONGS TO ITS OWN CIRCLE (issue #32): it is placed within
    the ring that circle asks for (DETAIL_LETTER_NEAR_MM, or a third of
    the radius on a big one). A small region deep inside a view — or one
    NESTED in another detail's circle, which is where this was found —
    has nothing free that near, so the same rings are tried again OVER
    the view, where a letter may sit as a section letter does provided it
    lands clear of the view's own ink; and only then does the old ladder
    run, with a thin line TYING the letter to its circle so it still
    names that region and not the detail it sits beside.
  - BALLOONS: ONE per P.NO. on the whole sheet, never one per instance —
    a part with qty 4 is one balloon. draw.balloon_plan picks the view
    that shows it best (manifest `balloon_in`, else the detail that lists
    it, else the view whose arrow has something of the part's own to land
    on) and every view's balloons share ONE knee column, so the leaders
    cannot cross between views. A P.NO. no view shows fails the sheet:
    the table would claim a part the drawing does not point at.
    WHERE THE ARROW MAY LAND (issue #32): ink that is that instance's own
    and no other's, a cell clear of every neighbour (draw.own_ink_spot);
    failing that, a DOT inside its own cut area (ISO 6433,
    draw.cut_area_spots + the "Dot" dimstyle, arrow_type 3), which is the
    one place on the sheet that is this part and nothing else; failing
    that, the same ink test again at a quarter of a millimetre. NEVER the
    instance's bounding-box centre, which for a tube is its axis, inside
    the part running through it — a thin tube closed in on every side
    fell back to it in silence and the balloon pointed at the wrong part.
    A landing that is only a shared edge, or that centre, is a FAULT
    naming the balloon, with the levers (a detail view, `balloon_in`).
    /draw prints the engine's own faults under `placement:` and records
    them per sheet: the finished sheet cannot report this one for
    itself, since it does not say which ink is which part.
    The PLAN asks the same question first: the front view used to be
    taken whenever it HELD the part, so a logger buried in the hull was
    ballooned on the outside view, which draws none of it;
    draw.landing_kind ranks the views by what the arrow could land on
    there, and a `balloon_in` or a detail that lists the part is still
    kept whatever it costs. A thin cut gets its dot at the deepest point
    it has: a 0.3 mm wall holds no point a millimetre clear of its walls,
    and that tube is the part this fallback exists for.
    AND THE MIDDLE OF A WALL THE GRID STEPS OVER (issue #98):
    cut_area_spots laid its grid over the cut area's BOX, so a ring
    0.27 mm wide in a 2.2 mm box (a receptacle's collar cut across its
    axis at 1:1, its outside the housing's bore and its inside a hair
    off the probe) had no grid point in it but on its own outline — no
    dot at all, or one on the boundary. Where the grid gets no point at
    least WALL_GRID_DEPTH_FRAC as deep as the wall's own middle,
    draw.wall_middle_spots finds that middle from the wall itself: a ray
    square to each boundary edge, both ways (no winding is promised),
    halfway to the first boundary on the far side, kept inside the area
    and off its islands, from at most WALL_RAYS edges a loop. A cut the
    grid reads is the cut it always was, byte for byte. A part a LOCAL
    SECTION was meant to cut but whose plane passes in front of or
    behind it has no cut area at all, and its fault now says so — the
    section, its `depth_frac` and that the depth is the lever
    (draw.uncut_local_lever) — rather than telling the reader to cut it
    with the local section it already has. At 1:1 a dot (MusaCAD's Dot:
    a diamond 0.7 x the arrow size across) is wider than such a ring,
    and touches the dot of a part inside it; a detail view is what
    makes the pair read apart. samples/sample_thin_collar.py draws the
    issue's ring.
    A balloon leader never crosses a view it does not point into
    (issue #20): every knee is tested against the other views' ink
    (draw.crosses_other_view), and a balloon the section was in the way
    of is RE-PLANNED into the section when the section shows that part —
    the whole fan is then placed again, because every knee below it
    moves up. A `balloon_in` the manifest states is kept whatever it
    costs, and the layout check reports what is left. On a continuation
    sheet the details stack one ABOVE the other for the same reason:
    side by side they share one column, and the far one's balloons would
    reach it across the near one.
    TWO COLUMNS when one cannot hold them: 26 numbers need about 360 mm
    of column and the A3-landscape drawing area is 190 mm, so the fan
    splits, one column each side of the view (draw.balloon_sides). Each
    balloon goes to the side its own ARROW is nearer — probed through
    balloon_landing itself — and the ones nearest the centre line move
    over when a side is full (_rebalance), because a part out at the edge
    cannot change sides without its leader crossing the view. A split fan
    starts at the top of the drawing area rather than at the view, packs
    at the dense pitch, FIXES each landing where the fan was ordered from,
    and is ordered by the angle each landing subtends at the fan's middle,
    then settled by exchanging any neighbours that would still cross
    (draw._uncross). The parts table gives way to it — the rows it cannot
    keep go to the continuation sheet, which is reported — because a
    missing balloon fails the sheet while a table row has somewhere else
    to go. If two columns still cannot hold them, the sheet says so with
    the counts.
    AND TWO COLUMNS WHEN THEY READ BETTER (issue #44): the split used to
    wait for an overflow, so a fan ONE column could hold took one — and on
    a long slender article drawn across the sheet (the float at 1:2 on A2
    landscape) that column, on the right, gave a part at the LEFT end a
    leader the whole length of the view, through four of its neighbours'
    leaders and over every other part's ink, while the left of the sheet
    stood empty. Both arrangements are drawn now and the sheet keeps the
    one that READS better: the balloons it could not place at all, then
    the placements it had to fault, then the leaders that cross each
    other, and only then the total leader LENGTH (draw.fan_quality,
    balloon_sides' `always`). Length comes last on purpose — a shorter fan
    that crosses is worse than a long one that does not — and a tie keeps
    the single column, so a fan that was already short is the fan it
    always was, byte for byte. `"balloon_sides": "one"` or `"both"`, or
    {"left": ["07"], "right": ["12"]}, says it outright: a PINNED balloon
    keeps its column whatever it costs, as `balloon_in` keeps its view.
    AS THE DRAWING PRINTS IT (issue #50): a pin is keyed by the number
    the sheet DRAWS — draw.disp_no, which strips the leading zero — at
    the lock and in the fan alike. Keyed by the manifest's own spelling
    at one end and the drawn one at the other, every pin on a part
    numbered "07" was dropped in silence and the balloon took whichever
    side the engine preferred. A pin the sheet cannot keep is a FAULT
    naming it and why (draw.stray_pin_faults): an unknown P.NO., one the
    plan balloons elsewhere, one made when the fan came out as a single
    column. A pin is a decision, and a decision the drawing ignores has
    to be said out loud.
    ONE COLUMN IS ONE FAN (issue #51): a single column used to be
    ordered by landing HEIGHT alone and never settled, so a column
    carrying a DETAIL's balloons and the section's below them crossed
    its own leaders; and a balloon stepped down the column for a view in
    its way (issue #20) could land below the balloons ordered after it,
    with nothing re-ordering the fan afterwards. `_uncross` and
    `_order_against_ink` now run for one column too (balloons_fan's
    `settle`), each arrangement is DRAWN and the sheet keeps the one
    that reads better — draw.fan_mark, which is fan_quality with the
    leaders that read badly counted between the crossings and the
    length — and a tie keeps today's fan, so a fan nothing improves is
    the fan it always was, byte for byte.
    AND IT KEEPS OFF THE PIPELINE'S OWN WORDS (issue #51): the view
    captions, the cutting plane's letters and a detail's letter on its
    parent are recorded as `Layout.labels` and read by knee_spoilt, so a
    leader through one of them spoils that row as a sight arrow does — a
    detail at the LEFT of the sheet with its balloons in the left column
    below it ran EVERY leader up through "DETAIL B (5:1)", which the
    layout check then reported as `leader-across-text`. The rows are
    tried with the whole keep-off list first and with the arrows and the
    pictorial alone second (fan_rows' `skipping`), so a fan that could
    keep off the arrows does not lose them to a caption it cannot; and
    a balloon that steps onto a row the fan passed over is walked once
    down a STRICT ladder that refuses those rows before the old one runs.
    A ROW THE FAN CANNOT USE (issue #30): the cutting plane's sight
    arrows stand at the ends of the view, BETWEEN it and the column, so
    every leader from a row at their height crosses one whichever balloon
    sits there; and the pictorial's stamp is OPAQUE, so a leader under it
    is not printed at all. Neither is settled by the fan's order, the way
    a dimension line is, and stepping ONE balloon out of its row makes
    the fan cross itself — the order was settled against the rows. So the
    rows are settled FIRST (draw.fan_rows + knee_spoilt): the pitch, with
    any such row passed over, and `_uncross` and `_order_against_ink` are
    then handed that row list. When the column is not long enough for the
    skipping it would take, the plain rows are kept — a balloon the
    drawing does not carry is worse than one that is hard to read — and
    the sheet names the balloon and the levers: a bigger paper,
    `"pictorial": false` (an assembly sheet or a part sheet may say it has
    no room for one), or that part ballooned in a detail view. The layout
    check reads the same thing back off the finished sheet as
    `leader-hidden`, which NO waiver covers.
    AND IT KEEPS OFF WHERE THE WORDS ARE (issue #53): `Layout.labels`
    holds the INK of each label, not the box the ladder claimed for it.
    draw.detail_marker recorded its claim — the same width and height
    at the MTEXT ANCHOR's y, two thirds of a millimetre above the
    letter — so a balloon landing beside a detail's own circle looked
    SPOILT at every row of the column; no row cleared the whole fan,
    `fan_rows` abandoned the skipping for all of them, and a balloon
    with a dozen free rows kept the one with the cutting plane's "A" on
    it. The letter's own mtext_ink is recorded now, so what the fan
    keeps off is where the letter is.
    AND A MILLIMETRE IS ALREADY TOO CLOSE (issue #76): the fan passed a
    row over only when its leader ran more than LABEL_RUN_MM INSIDE a
    label's ink, while the layout check has reported anything within
    LEADER_TEXT_CLEAR_MM of a label — measured to the letter and ITS OWN
    SIGHT ARROW together — since issue #61. So two leaders came within
    0.94 mm and 0.77 mm of a detail's letter and the cutting plane's
    "A", /export refused the sheet, and NOTHING appeared under
    `placement:` for anyone to act on. draw.knee_spoilt asks the check's
    own question now (draw.arrow_marks mirroring
    layout_check._with_arrow, with the same exception for the words
    standing at the leader's own knee), and where the column cannot pass
    that row over the balloon is drawn and NAMED with its levers, which
    is what issue #30's rule promises; draw.balloons_on_labels says it
    for whichever arrangement is KEPT, since the plain fan never asked
    about labels and so named nothing. Keeping a millimetre off every
    label asks for MORE rows than keeping out of their ink and the rows
    that do it are LOWER, so a balloon stepped off one of them
    (issue #20) could cross a letter the looser rows cleared: the two
    row lists are ALTERNATIVES and not a fallback (draw.fan_row_sets),
    both drawn and the arrangement that READS better kept, with a tie
    keeping the rows that clear the ring. draw.fan_mark counts a near
    miss APART from ink on ink, below the ink and above the length —
    counted as one thing, the fan preferred one leader through a letter
    to two that passed close. A fan with no label near it is the fan it
    always was, byte for byte.
    AND A COLUMN ITS LEADERS CAN REACH (issue #67): a fan is ordered
    within its OWN column, so when its leaders still cross after
    `_uncross` and `_order_against_ink` have run, the rows that column
    can offer and the order its arrows must be seen in DISAGREE, and no
    exchange of pairs settles it. On the sheet this was found on — the
    section drawn under the front view, the detail island beside the
    left column — every leader from a LOW knee to a part at the far end
    of the front view crossed the section, so the parts that had to be
    reached from a high knee were exactly the ones the fan wanted at the
    bottom, and one balloon could not be placed at all. What was never
    asked again is the SIDE: it is chosen once, by how far each arrow is
    from each column, and a part at the edge of the view cannot change
    sides later without its leader crossing the view. So the balloons
    the fan could not get right — the ones that cross, and the ones it
    could not place — are sent to the other column, FARTHEST REACH
    FIRST, because the shallowest leader is the one that has to come
    from high up and is exactly the one the fan wants at the bottom
    (draw.fan_trouble, fan_side_moves). They go TOGETHER: moving one at
    a time leaves the column it came from free to take the crossing-free
    order, which strands balloons it had been able to place, so each is
    added to the ones already sent over and the whole fan drawn again.
    A step is kept only when fan_mark says the WHOLE arrangement reads
    better (draw.fan_improves, where a tie keeps what the sheet has),
    the walk stops as soon as nothing is wrong and never runs past
    FAN_SIDE_TRIES, and a `balloon_sides` pin is never offered — a pin
    is a decision, like `balloon_in`. What the walk settles is the
    engine's own `chosen_sides` and is kept by every fan drawn after it,
    the section re-plan above included. A fan with nothing wrong with it
    is never asked, so it is the fan it always was, byte for byte.
  - A PART NO VIEW SHOWS (issue #45): a vent screw and its bonded seal
    inside an end plug and BEHIND the cut plane, a hinge pin in the boss
    of a tail, a radial screw at an angle the one section plane never
    passes through. The front view draws their hidden edges and nothing
    of their own, a detail only enlarges what its parent draws, and the
    balloon landed on an edge the part SHARES with the plug around it,
    which names the wrong part. `local_sections`: [{label, center,
    radius, depth_frac, balloons, not_sectioned}] cuts the article WHERE
    THAT PART IS — the whole assembly projected along the front view's
    own sight with the material in front of a plane at `depth_frac`
    removed (draw.assembly_local_job), clipped to the region as a detail
    is, drawn IN PLACE at the view's own scale inside a continuous thin
    FREEHAND boundary (ISO 128-50: a local section carries no
    cutting-plane line and no letter, draw.break_line) and hatched as the
    section is, each cut part told from its neighbour. The view's own ink
    in that region GOES (draw.punch_regions / clip_prims_outside): the
    material in front of the plane is gone, so the outside edges drawn
    there are gone with it — and each INSTANCE's edges go with them, so
    no balloon lands on ink the sheet no longer draws. The cut is a view
    of its own for the balloons (`local:<label>`, which `balloon_in` may
    name, and whose own `balloons` list pins parts to it), while its ink
    is the FRONT view's ink for every leader that has to reach past it
    (draw._same_view) — a region deep inside the view is reached by
    crossing the outline around it, which is not crossing a view the
    balloon does not point into. A part the front view can point at keeps
    its balloon there; one with only a shared edge takes the cut made for
    it. A local section is cut from the front view (the lock says so):
    a second plane through the SECTION would leave that view's own hatch
    inside the region.
    AND WHEN NO CUT CAN REACH IT: the fault NAMES the part and the levers,
    and `"not_shown": ["22", "23"]` answers it — those P.NO.s get no
    balloon anywhere, their table row reads "NOT SHOWN, SEE NOTE"
    (draw.NOT_SHOWN_REMARK, unless the part states remarks of its own),
    and the lock refuses the sheet unless it carries a fab note for the
    row to point at, and refuses a part that is both `not_shown` and
    ballooned.
  - SIZE and REMARKS are the part's own (issue #39): optional part keys
    `"size"` and `"remarks"` fill those cells, on the assembly's parts
    table and on the part's own row, wrapped like every other cell and
    failing the sheet rather than shrinking below the text floor. They
    matter most for a part with `sheet: false`, whose row is the only
    place the vendor learns how it is made ("CUT FROM GROUND ROD
    %%c1.5 h9 X 29.2", "A4-70, PASSIVATED"); unstated, the cell is the
    dash it always was. draw.cell_value reads them, the value check
    counts them as stated (they carry numbers and tolerances), and a
    HARDWARE GROUP row states only what every member states
    (draw.common_cell) — a size true of one of them would read as true
    of the lot — with the item count kept after the common remark.
    ONE KEY, TWO ROWS (issue #48): the two rows are read by different
    people — the assembly's reader wants the KIT, the part's own sheet
    wants the stock it is cut from — so either key may be a map,
    `{"sheet": "CUT FROM GROUND ROD %%c1.5 h9 X 29.2", "assembly":
    "1 KIT: 8 DISCS, 18 mm"}` (draw.CELL_ROWS, cell_value's `row`). A
    plain string still means both, byte for byte; the lock refuses a
    value that is neither, an unknown row key and a map that states
    nothing for either row (manifest.cell_problems).
    AND THE WEIGHT CELL IS THE PART'S OWN TOO (issue #43): it was always
    COMPUTED — the modelled solid's volume times its material's density —
    which is right for a part drawn as itself and wrong for a sheet that
    draws one REPRESENTATIVE of several: a tabulated drawing whose
    variants differ in size, a kit row whose model is one disc of eight.
    The cell printed that member's mass and the reader took it for the
    family's. `"weight": "SEE KIT TABLE"` (or "174 g (KIT)", or per row
    like the other two) replaces it with the words that are true
    (draw.weight_cell, stated_cell telling "nothing stated" from the dash
    the cell prints); the computed value is then not compared at all, the
    `weight-unknown` fault is not raised for a row that states its own,
    and a hardware GROUP row prints only what every member states. The
    value check claims the stated text — it carries numbers of its own —
    and the lock checks it like SIZE and REMARKS.
    AND IT NEVER OVERFLOWS (issue #48): an 81-character remark was
    wrapped to two lines at the text floor and DRAWN ANYWAY — 2.6 times
    its column wide, across the cells beside it and out past the border
    — reported only in `layout.unresolved`, which /export never read, so
    a later /export plotted and delivered it with a clean layout report.
    A cell wraps HARDER before it gives up (mw._wrap_cell's `fine` pass
    breaks inside a comma-separated part, the comma kept on the word it
    followed, and is taken only when it clears the floor, so a cell that
    already fitted is untouched); layout_check measures every cell's own
    printed ink against its column rect (mw.parts_cell_rects →
    `parts-cell-overflows-column`, naming the column, both widths and
    the text); and /export REFUSES any sheet drawn with something the
    engine could not place, since there is no waiver for an annotation
    the sheet does not carry.
  - CALLOUTS AND FEATURE DIMENSIONS (issue #64): a balloon names a
    PART — a number in a circle, read against the table — and sometimes
    what has to be named is a FEATURE ("TERMINAL 1", "KEEP CLEAR",
    "GASKET FACE") or sized (a pitch circle, a pin diameter, a height
    above a face). `callouts` existed only on part sheets and an
    assembly dimensioned its overall width and height and nothing else.
    An assembly sheet — and every `sub_assembly_sheets` entry — now
    takes `callouts` and `location_dims` of its own, keyed to the views
    the balloons already name: "front", "section", "detail:<label>",
    "local:<label>". They are the part sheets' OWN machinery, so every
    rule issues #18, #25, #29, #33 and #61 put into a leader applies
    unchanged, and a dim on a detail is authored in the parent's true
    millimetres (draw.detail_specs' `view`) and reads true through that
    detail's DIMLFAC. Both go down BEFORE the balloons — the dims first,
    as on a part sheet, since standard practice puts the dimension
    columns nearest the view and the leader notes outboard — so the fan
    is ordered against their ink, and a callout's leader is added to
    what a knee ROW must keep off, exactly as a sight arrow is
    (issue #30's rule): it stands between the view and the column at a
    height of its own, so stepping one balloon out of its slot only
    makes the fan cross itself. Nothing is RESERVED for the fan ahead of
    them — a balloon the fan then cannot place is the fault it has
    always been, named with its own number.
    THE ROOM ROUND THE VIEWS IS USED (issue #89): every callout and every
    balloon shared the one column right of the views, so a callout to the
    LEFT edge of a section crossed the whole section, a detail's balloons
    came up through its own caption, and the fan ran through whatever
    else stood in the column — with half the sheet empty.
    build_assembly_sheet draws the sheet as it always was
    (compose_assembly_sheet), and where that reads badly, or a callout's
    leader crosses the drawing, draws the other arrangements too
    (ASSEMBLY_PLANS) and keeps the one that reads best (assembly_mark:
    what it could not place, then every fault the engine and the finished
    sheet's check find, then how the callouts' leaders run). A tie keeps
    the sheet as it was. `near` puts a callout on the side of its view
    nearest its target ("edge" only those at the view's left edge), with
    the far side, above and below after it; `beside` gives a detail's
    balloons a column beside the detail; `lone` stands a one-column fan on
    the left, or the front view's balloons on one side and the section's
    on the other; `outboard` moves the column past the callouts' words,
    lets each run try a few starting heights (best_start, run_mark) and
    passes a dimension line over as it does a sight arrow; `cut` balloons
    a part both views show on the SECTION; `dims` puts the overall
    dimensions nearest the view, before the callouts. The callouts are
    told where the overall dimensions came out on the first drawing — or,
    where that one lost them, where they go when placed first — as issue
    #29's pass does on a part sheet, and go down in fan order where the
    stated order leaves two crossing. assembly_plans cuts
    the list to what this sheet has — by what it STATES, never by a
    clock, so one manifest is always the same drawing.
    A callout's own `"side": "left"|"right"|"top"|"bottom"` is a decision
    and the only side tried, on a part sheet too
    (manifest.callout_side_problems refuses any other). Words left of a
    knee are drawn line by line, since a LEADER's own label always runs
    on to its right.
    A CALLOUT ON A DETAIL STATES ITS `at` IN THE PARENT'S MILLIMETRES, as
    the detail's centre, radius and dimensions are (draw.detail_callouts).
    It used to be read in the detail's own enlarged frame, so the arrow
    landed in the part beside the one named; an `at` that is not in the
    region read the parent's way is one of those and stays where it is,
    which is how every manifest before this wrote it.
    A BALLOON NAMES A CUT PART ON ITS CUT: where the view cuts the part,
    its arrow lands on that area's edge, or in it with a dot, and not on
    a corner of the part seen beyond the plane (draw.on_own_cut); and it
    keeps BALLOON_OFF_ARROW_MM from a callout's arrow. In the other
    arrangements a part used several times is ballooned at the instance
    nearest its column (draw.nearest_twin). The layout check
    reads both back as `arrow-off-target`, from what the engine meant
    (ctx._targets), and does not ask a callout at a stated spot to move to
    the near end of its edge because its words quote a diameter.
    What ink is a part's OWN is worked out once per view
    (draw.own_ink_points): a fan asks thousands of times, and on a real
    sheet it was nearly all of the drawing time.
    An overall dimension whose side the manifest does not state tries the
    opposite side before it is unresolved, and a ROUND view's height,
    which is its width over again (draw.round_view), is let go where it
    has no room. samples/sample_assembly_room.py draws the sheet this was
    filed for.
    WHAT THE DIMENSION SAYS IT MEASURES (issue #64): a location dim may
    state its own `"post"` — a DIMPOST with "<>" where the measurement
    goes, `"%%c<>"` for a diameter, `"<> PCD"` for a pitch circle,
    `"%%c<> PCD"` for both. The value is still the def-point distance
    (MusaCAD composes prefix + measurement + suffix and nothing replaces
    the middle), so it can no more be faked than before; reference
    brackets and a tolerance compose INTO it (draw.dim_post), so a dim
    with no post is the dim it always was, byte for byte. The ENGINE
    lays out the composed label, because that is what has to fit between
    the extension lines; the value check reads the post WITH the value,
    as it reads a tolerance with one (`posted dim` — a pitch circle
    printed as a bare length is a different statement); and the layout
    check names the dimension by what the reader sees, calling only a
    BRACKETED value a reference dimension — a toleranced one used to be
    called one too, which says the vendor need not hold it. The lock
    checks every callout and dim names a view THIS sheet draws and that
    a post has somewhere for the measurement to go.
  - `parts_table` {group_by: none|sub_assembly, group_hardware, total}.
    Grouped by sub-assembly it uses the v0.5.0 tree: a heading row per
    sub-assembly carrying its own quantity, then its parts, then a TOTAL
    row. If the rows do not fit TABLE_AREA_FRAC of the drawing area the
    fallbacks run IN ORDER — group bought-out hardware into one row per
    kind, then move the rest to a continuation sheet (same DRG NO.,
    "SHEET 2 OF 2") — and the one actually used is REPORTED, in the /draw
    log and in sheets.json `assembly_report`. Text is never shrunk below
    musa_writer.PARTS_TEXT_FLOOR; a cell that cannot fit fails the sheet.
    QUANTITIES come from `part_usage`, ONCE (issue #9): one row per P.NO.
    whatever the grouping, its QTY the part's own usage count
    (draw.group_usage counts instance PATHS, so four O-rings in one
    sub-assembly are one row of four, not four rows); a heading row states
    the SUB-ASSEMBLY's own quantity (draw.sub_assembly_qty) and carries no
    item number; a part used under more than one sub-assembly is listed
    once under COMMON_GROUP and a top-level part under TOP_GROUP, so no
    row is ever counted twice; a hardware group row lists each P.NO. once
    and only exists for two or more of a kind; and TOTAL is the sum of the
    rows. manifest.quantity_problems fails the lock when a manifest qty
    has drifted from the model's.
  - `items` — WHAT THE SHEET IS A LIST OF (issue #46): `"part"` (the
    default, today's sheet exactly) or `"sub_assembly"`, which makes
    each item of a GENERAL ARRANGEMENT one sub-assembly: one row
    carrying its item number, its description, how many of it the
    product uses and the DRG NO. of its own sheet — which is what sends
    the reader there — and ONE balloon on the view, with no rows and no
    balloons for its parts, which are listed on that sheet. A
    sub-assembly used twice is one row of two, as a part used twice has
    always been (draw.item_rows, sub_instances matching each entry to
    the FIRST-LEVEL instances of the document it names). The view's
    instances are COLLAPSED per item before anything is placed
    (draw.collapse_instances: the union of the members' edges and
    boxes), so the ink a balloon's arrow must land on is "this
    sub-assembly's and no other's" and own_ink_spot, cut_area_spots and
    landing_kind all ask the right question without knowing it
    happened. An entry may state its own MATERIAL, SIZE, WEIGHT and
    REMARKS cells; unstated, REMARKS reads "SEE DRG".
    AND A BALLOON NAMES WHAT THE SHEET LISTS (issue #75): on such a
    sheet `balloon_in`, a detail's or a local section's `balloons`,
    `balloon_sides` and `not_shown` all name ITEM numbers, because that
    is what the sheet balloons. draw.balloon_plan always read them that
    way; the lock checked every one of them against the PART ids alone,
    so `"balloon_in": {"01": "section"}` on a general arrangement was
    refused although item 01 is on the sheet — and `balloon_in` is the
    lever the layout check's own messages point to when a leader reads
    badly where the engine put it. manifest.balloon_ids answers the one
    question for the lot ("what does this sheet balloon, and what is
    one of them called"), so the two halves cannot disagree, and the
    message says "no such item". `not_sectioned` is NOT one of these: a
    cutting plane cuts PARTS however the sheet is listed.
  - Defaults are the old sheet exactly: no section, no details, an
    ungrouped table, no `items`, so an existing assembly sheet redraws
    unchanged.
- A DRAWING SET FROM ONE MANIFEST (issue #46): `sub_assembly_sheets` is a
  LIST of further assembly sheets, each `{document, analysis, item,
  drg_no, description, ...}` plus everything an `assembly_sheet` may
  state (scale, paper, section, detail_views, local_sections, balloons).
  `document` names the assembly file it draws, relative to `model_dir` or
  absolute; `analysis` names the immutable copy /analyse wrote for THAT
  document, because a sub-assembly's cut plane and scale are read from
  ITS OWN bbox, which the product's analysis does not carry (an entry
  naming none fails the lock, with the `/analyse ... --out` to run).
  draw.assembly_sheets returns the GA first and then each entry as
  (spec, tag, document) — `sub0`, `sub1`, ... — and ONE builder draws
  them all: collect_jobs emits `<tag>:front`/`:section`/`:local:<label>`
  against that document, run_projections places each section plane in
  that sheet's own analysis bbox, and draw.sheet_manifest hands the
  builder a manifest whose `assembly_sheet` is THIS one and whose
  `parts` are the ones its document uses (the GA gets the manifest
  itself, unchanged, so it draws byte for byte as before). Every rule a
  single assembly sheet has therefore applies to every sheet of the set,
  and each sheet lists and balloons only its own parts. The lock checks
  the whole set (manifest.set_problems): each entry's document and
  analysis exist, each has a drg_no and a description, no two sheets
  share a drg_no, no two entries share an `item` when the GA is listed
  by sub-assembly, and each entry is run through
  assembly_sheet_problems naming itself. A manifest with no
  `sub_assembly_sheets` is the one sheet it always was.
  AND EVERY SHEET SHOWS ITS OWN ARTICLE (issue #52): the shaded
  pictorial is keyed by the sheet's own TAG — src/shaded.py renders one
  assembly job per sheet of the set, from the document THAT sheet draws,
  to `output/work/shaded/<tag>.png` (`assembly`, `sub0`, `sub1`, ...) —
  and the builder records the stem it reserved room for
  (`ctx._stamp_stem`), which is what sheets.json names and /export
  stamps. One render for the lot put a picture of the whole float on
  the sheet of one of its sub-assemblies, and the only lever was
  `"pictorial": false` on every entry. A missing render fails at
  /export, as a part sheet's does.
- A RENDER SHEET (issue #83): a concept or review package leads with 3D
  pictures of how an assembly works, on the same title block and in the
  same print set as its drawings. Top-level `render_sheets` is a LIST of
  them, each `{drg_no, description, paper, sheet_of, title, fab_notes,
  scenes}`, and each SCENE `{caption, models, camera, default, colours}`
  — the whole scene stated in the manifest, no code:
  - `models`: one or more documents (a part or an assembly, relative to
    model_dir or absolute), each with an `id` and an `offset` [x, y, z]
    in mm, so two assemblies can stand side by side in one picture;
  - `camera`: a named `view` (iso, front, back, left, right, top,
    bottom — FreeCAD's own sense, Z up, "front" looking along +Y) or
    `azimuth` (in the XY plane from +X towards +Y) and `elevation`, in
    degrees, plus `zoom` (1 = fit). The projection is PARALLEL, so a
    picture has no perspective a reader could take for a dimension;
  - `colours`: [{part|instance|model, colour, opacity}], FIRST MATCH
    WINS — `part` is the part FILE (stem, with or without .FCStd),
    `instance` the instance path or label (globs allowed), `model` the
    scene's own id, and they may be combined; `default` takes the rest.
    A colour is "#rrggbb", "#rgb" or one of render.COLOURS; opacity 0..1
    (0.25 = a see-through guard, drawn with depth peeling so it lies in
    the right order with what is behind it).
  THE PICTURES ARE MADE BEFORE /draw: src/shaded.py (render_sheets)
  works out each scene's BOX from the sheet alone (draw.render_geometry
  -> render.layout: the title at the top, the scenes side by side at one
  height, each caption under its picture, the notes' own room kept at
  the bottom), has FreeCAD mesh every PART INSTANCE of every model to an
  STL of its own in top-assembly coordinates plus its model's offset
  (src/fc_scene.py, through fc_tree, with an index of path, label, file,
  model and bbox), and renders each scene with pyvista at EXACTLY its
  box's shape (render.pixels, PX_PER_MM), so the picture is never
  stretched or letterboxed. The camera is FRAMED FROM THE BOUNDS
  (render.frame: a parallel camera whose half-height fits the scene at
  FILL), not measured off the pixels, and is written beside the picture
  (`<key>.camera.json`), so the sheet can project a 3D point onto the
  picture with the same arithmetic (render.image_point) — which is what
  labels, arrows and an exploded view's motion need. /draw
  (build_render_sheet) refuses a picture that is missing or was
  rendered for a box the sheet no longer has, draws a thin frame round
  each box, the title and the captions, places the notes, and records
  the pictures as `stamps` in sheets.json; /export stamps every one.
  SCALE reads NTS. The value check reads the title, the captions, the
  notes and the title block (verify.check_render); the layout check
  takes the picture boxes as furniture. The lock (render.problems) asks
  for a number and a description, scenes, models that exist, a view and
  angles it knows, colours and opacities it can draw, a colours entry
  that names a part and a model the scene has, and keeps issue #79's
  numbering rule: render sheets share a number only as the sheets of
  one drawing, and never a model sheet's or a diagram sheet's.
  samples/sample_render.py builds real assemblies, locks, renders,
  draws and exports two scenes side by side — the unit under a 25 %
  guard, and two assemblies placed apart from a stated azimuth.
  AND WHERE THE PICTURES STAND (issue #90): the box was the full-width
  band above the title block whatever the scene's shape, so a tall
  exploded stack printed at a third of the size the sheet had room for.
  There are two places now (render.BOXES, draw.render_layout): that
  BAND, with the notes' room kept under it, and the COLUMN beside a
  widened title block, the sheet's whole height, with the notes over the
  title block. src/shaded.py (choose_places) picks the one the scenes
  PRINT BIGGEST in — it alone knows their bounds, as the picture shows
  them, explode included — by the gain over all the sheet's scenes, and
  a gain under BOX_GAIN keeps the band. It writes the choice into each
  `<key>.camera.json` (`box`) and /draw follows it rather than choosing
  again; a picture with none is a band one. The sheet's own `"box":
  "band" | "column"` has the last word; a column the paper has not got,
  or that its title is too wide for, is refused by name.
  samples/sample_render_column.py prints a stack at 1:1.4 that came out
  at 1:2.6 in the band.
  AND WORDS ON THE PICTURE (issue #86): a picture for a reader who is
  not a specialist needs labels with leaders ("BATTERY", "CONTACTS MEET
  PINS AXIALLY") and a sheet-wide marking. A scene's `labels` are
  [{text, at: [x, y, z]} or {text, part|instance|model}] — a 3D point,
  or a part named exactly as a colours entry names one — and a sheet's
  `marking` is a line of words boxed at the very top (render.layout
  keeps its band above the title). The render step works the anchors
  out from the picture itself (shaded.label_anchors): an UNLIT pass
  paints every instance in a flat colour of its own (one pass without
  the see-through parts, one with), so a part's anchor is the middle of
  the pixels it SHOWS, moved onto the nearest of them so the arrow lands
  on the part; a point is visible where the depth buffer has nothing
  nearer the camera; and a map of the picture's empty background (one
  cell per GRID_PX pixels) is written with the camera. /draw
  (render_labels) projects each anchor onto the box and stands the
  words on EMPTY background near it — rings of LABEL_RINGS_MM, angles
  of LABEL_ANGLES — clear of every part, every other label and every
  other leader, the leader never through its own words; a label with no
  clear background is drawn where it covers least and named, and a
  label whose anchor the reader cannot see is `label-anchor-hidden` on
  the finished sheet (`ctx._extra_faults`, which sheet_layout_check
  adds to what it reads off the file), so /export refuses it.
  A SPOT THE FINISHED SHEET WOULD FAIL IS NOT A SPOT (issue #91): the
  ladder had tests of its own, which were not the check's, so it stood
  two labels 3.18 mm apart on one line where the check asks for 3.72,
  stacked two 0.88 mm apart, and put a label's words across a leader
  drawn before it. render_labels now puts every spot the ladder likes to
  layout_check itself, with what is already on the picture, and passes
  over one it finds anything wrong with. A label left with none goes
  FIRST on the next pass (LABEL_PASSES) and the pass that leaves the
  fewest is kept; one no pass can place is `label-unplaced` and NOT
  drawn. Further rings and angles (LABEL_MORE_*) are tried only where
  the plain ladder has nothing.
  THE PICTURE IS AN UNDERLAY: musa_plot paints a `--stamp` OVER the ink
  (the part sheets' pictorial is opaque, and a leader under it is
  `leader-hidden`), so tools/musa_plot.cpp gained `--underlay`, painted
  first, under every record; a render sheet records its pictures as
  `underlays` in sheets.json and /export hands them over as such. Its
  frames are the sheet's own furniture, and the boxes are not passed to
  the layout check as an opaque pictorial. The value check reads the
  marking and every label. samples/sample_render_labels.py puts five
  labels and a marking on a picture of two assemblies.
  AND AN EXPLODED VIEW (issue #84): a scene's `explode` is
  [{part|instance|model, offset: [dx, dy, dz]}] — the first entry naming
  a part moves it (render.explode_shift) — and its `arrows` are
  [{part|instance|model}] for a moved part, or [{from, to}] stated as
  two 3D points. The render step moves every named instance's mesh, and
  frames, anchors and maps the picture from where the parts NOW stand
  (shaded.render_scene: each index entry carries its `shift`). A part's
  arrow starts ON the part — the middle of the pixels it shows — and
  runs the way, and as far, as the part moves to go home: its offset
  reversed, through the picture's own camera. Parts that move along ONE
  axis (a stack, a pin in a bore) would put every arrow on one line, so
  an arrow that would lie along one already placed starts elsewhere
  across its part's width (shaded._along_uv). A part drawn SEE-THROUGH
  is in sight for its arrow as it is for its label (issue #91): the pass
  that leaves see-through parts out has no pixel of a guard in plain
  view, so its arrow was refused as hidden. It starts where the guard
  alone is seen, so it cannot read as the arrow of a part showing
  through. /draw (render_arrows)
  draws each as a line with a filled head at the home end, BEFORE the
  labels, which then keep off them (a leader may not cross one, and
  words may not stand on one), and hands them to the layout check as
  LINES (`ctx._wires`), so two drawn along each other are wire-on-wire
  and one through a word is wire-through-text; an arrow too short to
  read (under 1.5 heads) is `arrow-too-short` and one starting on a part
  nobody can see `arrow-anchor-hidden`. The lock asks every entry to
  name a part and state an offset, and refuses an arrow for a part no
  entry moves (an arrow from where it is to where it is shows nothing)
  and one stating both points and a part.
  samples/sample_render_explode.py draws a three-part stack assembled
  and, beside it, exploded along Z with two arrows.
  AND A CUTAWAY (issue #85): a scene's `cut` is {planes: [{point,
  normal}], not_cut: [part|instance|model], colour} — ONE plane takes
  half the article away, TWO a quarter (only where both sides meet);
  each normal points at the side taken away. src/fc_scene.py builds the
  removal solid inside FreeCAD (one big box standing on each plane,
  their common part with two) and CUTS every instance with it except
  the ones `not_cut` names (render.kept_whole — pins, screws, shafts
  stay whole, as a drawn section leaves them), using render.py's own
  matcher so the render and the cut name a part the same way. Each cut
  instance's faces lying on a cut plane are meshed APART from the rest
  of it and listed in the scene's index as a `cut_face` entry of the
  same instance — one mesh with both would have the solid's own face
  and the cut face fighting for the same pixels — and render.look draws
  every cut face in the cut's own colour (CUT_COLOUR, a pale red, the
  shade a sectioned face is given, kept out of render.COLOURS so it
  never reads as one more part), solid. A part a cut takes away
  entirely is left out. Labels, arrows and the framing read the cut
  parts as drawn. The lock asks for one or two planes, each a point and
  a non-zero normal, a not_cut entry that names a part and a colour it
  can draw. samples/sample_render_cutaway.py shows the turned sleeve
  whole and with a quarter cut away, the pin left whole.
- A SHEET WITH NO MODEL BEHIND IT (issue #63): a set sometimes has to
  explain a SYSTEM rather than a part — a block diagram for review, a flow
  overview at the front of a set, a wiring scheme. Every sheet this
  pipeline drew was built from an analysed FreeCAD model, so such a sheet
  could not be made through it at all, and one drawn elsewhere loses the
  title block, the paper handling and both checks with it. Top-level
  `diagram_sheets` is a LIST of them, each `{kind: "diagram", drg_no,
  description, paper, blocks, connectors, panels, groups, fab_notes}`:
  - BLOCKS carry an id and a label of one to four lines, and state `at`
    ([row, col]) or `flow` (a place in a left-to-right row) or neither,
    and then take the next free cell — the shortest diagram anybody can
    state is a list of labels. Every plain box is ONE size
    (diagram.plain_size): boxes of different sizes read as a hierarchy
    the manifest never stated. A unit with CONNECTORS is the one thing
    that breaks that rule, and only because it must (issue #70, below),
    and it widens ITS OWN column and row of the grid and nothing else
    (issue #78, below).
  - CONNECTORS state from, to, `arrow` (one | two | none) and `route`
    (auto | hv | vh), with an optional short label. Boxes in one row or
    one column are joined straight edge to edge; anything else takes ONE
    elbow (diagram.route), so every leg is horizontal or vertical and two
    arrows crossing is visible as a crossing. The label goes beside the
    LONGEST leg — a short one cannot hold it clear of the boxes at its
    ends — tried nearest the line first, both sides, then stepped along
    it, through the same collision ladder as any other annotation.
  - PANELS are a heading and a numbered or bulleted list in a named
    region (right | left | top | bottom); panels sharing one stack along
    it, the boxes get what the bands leave, and the words wrap to the
    band and step DOWN in size before the panel gives up — never below
    diagram.TEXT_FLOOR_MM, because a step nobody can read is a step
    nobody follows.
  - A GROUP frames several blocks with a caption; only its EDGES are
    claimed, so the boxes it frames keep their room. THE FRAME IS NOT A
    WIRE (issue #92): it was drawn in the Center pattern, which IS the
    `dash_dot` signal style, at a fixed 5 mm — exactly a wire's own lead
    — so its edge ran down the lane the control wires took and nobody
    could tell them apart. It has a linetype of its own now
    (diagram.GROUP_LINETYPE, a long dash and three short ones, which is
    in no signal style and which the lock refuses as one), and each EDGE
    is settled by itself (diagram.group_frame): GROUP_PAD_MM off its
    units as always, and where that is within GROUP_CLEAR_MM of a line
    beside it, under a word or across another unit, the nearest clear
    one of GROUP_PADS_MM. An edge with none is a fault naming it. The
    frame goes to the layout check as a LINE that ends on nothing, so an
    edge along a wire is `wire-on-wire`.
  The order is standard practice and it matters: the panels claim their
  bands, the boxes are laid out in what is left, the arrows are drawn and
  CLAIMED AS INK, and only then are the labels that need free space
  placed — so each is tested against every line already on the sheet.
  There is no scale (there is no model), so the sheet is plotted 1:1 and
  the title block's SCALE reads NTS (`sheet["scale_label"]`). The lock
  checks the whole list (diagram.problems: every sheet's own number and
  description, no two sharing a number unless they are sheets of one
  drawing (issue #79, below), no two blocks sharing an id, a
  connector naming a block the sheet does not have, an unknown arrow,
  route or region, a group framing a stranger) and paper_problems checks
  its paper and template like any other sheet's. The value check reads
  every stated label, caption, item and note back off the plotted file
  (verify.check_diagram — the manifest IS the drawing, so a dropped label
  could be found nowhere else) and the layout check reads how it came
  out. A diagram that does not fit DIES naming what did not fit, in
  millimetres, rather than drawing over the title block.
  AND THE GRID KEEPS OFF THE BORDER (issue #68): the gaps took whatever
  the boxes left, so whenever the computed gap came out under
  MAX_GAP_MM the grid filled its area EXACTLY and the outermost boxes
  sat on the area's own edge — which is the sheet's border line, so the
  box merged with the frame and lost the side it is drawn with, and a
  group framing a block in the first or last column (or the top or
  bottom row) could not be placed at all and killed a sheet with plenty
  of room. The room needed outside the outermost boxes now comes off
  the area BEFORE the grid is laid out and the gaps pay for it:
  diagram.BOX_MARGIN_MM for every edge, plus diagram.group_reserve —
  GROUP_PAD_MM where a group frames an edge block and the caption band
  on top of it where that group is captioned and sits in the top or
  bottom row. The layout check reads the same thing back off the
  finished sheet as `ink-on-border` (layout_check.BORDER_CLEAR_MM),
  asked only of a sheet that states the area its ink was laid out in
  (`ctx._ink_area`, which draw.sheet_layout_check passes) — a part
  sheet's ink is placed view by view, not laid out to an area.
  AND IT IS DRAWN WITH THE STANDARD SYMBOLS (issue #73): a box with a
  word in it says what a reader of an electrical or interconnection
  diagram reads from a SHAPE, so a contact, a link, an earth or a
  connector had to be spelled out in prose. `symbols` on a diagram
  sheet is a list of them, each `{type, ref, at|of, orientation,
  value, note, span}`: src/symbols.py holds the geometry of 26 of
  them, each drawn to the figure of IS 12032 — the Indian adoption of
  IEC 617, where the symbol NUMBER is the same in both (IS 12032 Part
  3 symbol 03-02-02 is IEC 617-3 symbol 03-02-02) — with that number
  recorded against it in the code. Everything is built on the module
  of IEC 617-1 clause 1.8 (M = 2.5 mm), so the symbols sit on one grid
  whatever their size, and where a ratio the standard does not fix was
  measured off its figure the comment says (interp.).
  A symbol is an ITEM of the diagram like a block: it takes a cell of
  the same grid (`at`, or `span` for a big one; `of` stands it beside
  a block), it is named by its reference designation (IEC 81346-2),
  its ink is CLAIMED so nothing else lands on it, and its CONNECTION
  POINTS are named — a wire ends on `-R1.a`, the point itself, rather
  than near the symbol. The designation stands above it and the value
  below (a designation printed underneath reads as the value); a
  label with nowhere clear to stand is a FAULT naming it, never a
  label dropped in silence. Turning is by right angle only: a
  mirrored standard symbol is a DIFFERENT symbol (a socket mirrored is
  not a plug), so the engine never makes one.
  THE MATRIX IS NOT A STANDARD SYMBOL: IEC 617 / IS 12032 defines no
  crosspoint and no switching-matrix symbol, so `matrix` draws the
  CROSSBAR SELECTOR — 09-04-11 the general symbol, 09-04-12 one
  connecting unit of one — for N `rows` by M `cols`, each line ending
  in a terminal circle with its own name and its own port
  (`row:CH1`, `col:HI`). The N x M arrangement is the designer's own
  and the docs say so; a CROSSING carries no dot, because a dot is
  03-02-01, a connection of conductors, which a matrix does not have
  until it is operated. Nothing here invents a number for a shape the
  standard does not draw.
  The value check claims every designation, value, note, row and
  column name and pole count (verify reads them through diagram.claims
  — the manifest IS the drawing); the lock checks the type, the
  orientation, the place, the span, and that a wire ends on a block, a
  symbol or one of its own connection points (symbols.problems,
  diagram.problems). A diagram sheet that states no symbols is the
  sheet it always was, byte for byte, and a sheet of symbols alone
  needs no blocks. samples/sample_symbols.py draws all 26 and an
  11 x 3 matrix.
  AND WHICH TERMINAL TALKS TO WHICH (issue #70): a block diagram says
  which unit talks to which. An INTERCONNECTION diagram (IEC 61082-1)
  says which TERMINAL talks to which terminal, which is what somebody
  with a crimp tool in their hand needs. A block takes `ports`: a list
  of its own connectors, each `{ref, side, ways, terminals}` — a
  reference designation (IEC 81346-2), the side of the unit it stands
  on, how many ways it has and the name of every way used; a connector
  that states only its terminals has that many ways, and one with more
  ways than names still draws them all, because it really has them.
  `wires` then runs from a named terminal to a named terminal,
  `"<block>.<connector>.<terminal>"` — or to anything a connector may
  name, a block, a symbol or a symbol's own connection point, so an
  earth or a screen is reached the same way.
  The connector is drawn ON the unit's outline with its designation
  beside it and each way's name reading INSIDE the unit, where there is
  room and where nothing else is drawn — outside, the names would stand
  in the very lane the wires leave by. A TERMINAL IS A POINT on that
  outline (diagram.terminal_points) and the wire leaves it SQUARE to
  its own unit (diagram.wire_route), so every leg is horizontal or
  vertical and a crossing is visible as a crossing. The single corner
  is taken only where it lies AHEAD of that first stub: behind it the
  wire turned at the outline among the neighbouring terminals, and
  where the far terminal stood behind the near one a right-hand
  connector's wire left GOING LEFT.
  EACH JOGGING WIRE TAKES A LANE OF ITS OWN (diagram.lane_plan): two
  terminals facing each other are joined through a lane between them,
  and ONE lane for a whole bundle drew their legs ON TOP of each other
  — two wires drawn over each other cannot be followed at all, which is
  worse than a crossing, since a crossing at least reads as one. The
  lanes are spread evenly between the two stubs, and WHICH ORDER is
  asked as the balloon fans ask it: both are routed and the one that
  crosses less often is kept (diagram.crossings; a tie keeps the plain
  one), so a bundle running pin to pin comes out clean whichever way it
  climbs. A dot goes where wires JOIN and nowhere else (IS 12032 /
  IEC 617 03-02-01, diagram.junctions): a point two wires end on, or
  one wire's end standing on another's run. A wire ACROSS a unit is a
  FAULT naming it, since it reads as a connection to that unit and
  names a signal it has not got.
  A unit with connectors is as big as its own connectors and names need
  (diagram.block_size) — a 14-way connector cannot be fitted into the
  box a two-line label needs — while every block WITHOUT them keeps the
  one uniform size (diagram.plain_size), so a diagram that states no
  ports is the diagram it always was, byte for byte. Its own label is
  centred in what its connectors leave of the box (diagram.label_rect),
  not on the outline, where it ran into the terminal names. A label
  turned on its side claims turned INK (mw.mtext_ink's `rotation`,
  mirroring core/text/mtext.cpp's to_world), so what the engine keeps
  off is where the words are.
  The value check claims every designation and every terminal name —
  the manifest IS the drawing — and the lock asks for a designation and
  a side it knows, refuses a name used twice on one connector, refuses
  a dot in a block id, a designation or a terminal name (a wire's end
  is read back by those dots), and refuses a wire whose end names
  nothing of this sheet (diagram.port_problems). A sheet that states no
  ports and no wires is the sheet it always was.
  samples/sample_interconnect.py draws three units, five connectors,
  thirty terminals and twelve wires on A3 landscape.
  AND NOTHING IN A WIRE'S WAY (issue #82): two interconnection sheets
  went out with five wires to a relay matrix's rows printed as ONE BAR,
  wires through the row names and through a unit's terminal names, a
  matrix note over its column names, one connector's designation over
  another's last terminal name and a unit's wires across its other
  connector — and both checks passed them. Four causes, four fixes:
  - A wire that ended on a SYMBOL had no direction, so it was never
    lane-planned and turned onto the symbol's own terminal line with
    every other wire that ended there. Every connection point now has
    an outward direction (symbols.port_dir, `dirs` in sym.build — out
    from the symbol's origin along the dominant axis; a matrix's rows
    face left and its columns down, turned with the symbol), so such a
    wire is planned like one between two terminals. The matrix's names
    stand OFF the line a wire arrives along: a row's above its own
    line, short of the terminal; a column's beside its wire, level
    where it fits before the next column and turned a quarter where it
    does not.
  - The engine routed without asking what was in the way. A wire's
    planned route (straight, its bundle lane, or one corner) is still
    KEPT wherever it is clean, so a clean sheet is the sheet it always
    was, byte for byte; a route that runs across a unit, within
    WIRE_GAP_MM of a unit's outline between its two leads, through a
    word (WIRE_TEXT_CLEAR_MM), along another wire (closer than
    WIRE_GAP_MM, which prints as one conductor), over another wire's
    terminal (a crossing within a lead's length of where that wire
    ends reads as a connection), or that leaves its terminal the wrong
    way, takes another route: diagram.route_wires tries the sheet's
    lanes (one WIRE_LANE_MM grid for the whole sheet) as Z, U and L
    shapes, fewest corners, then full leads, then shortest, and keeps
    the first clean one. Wires are routed in turn, so a wire left with
    none is routed FIRST on the next pass, and the pass leaving fewest
    stuck is kept; one still stuck is drawn the least bad way and NAMED
    under `placement:`. A bundle whose evenly spread lanes would come
    closer than WIRE_GAP_MM shortens its leads to WIRE_MIN_STUB_MM to
    make room (lane_plan's `gap`/`min_stub`). Wires that share an end
    are one conductor and may meet; a wire drawn into a whole BLOCK
    (no terminal) is routed as before, and that block's own words are
    not in its way.
  - A symbol's designation, value and note were placed BEFORE the
    wires. They are placed after them now (draw.diagram_symbol_labels),
    clear of every line, the corners beside the symbol tried after its
    four sides; a label with nowhere clear is drawn where it would have
    stood and named as a fault, since a label the reader never sees is
    worse than one a wire runs through.
  - A connector along the top or the bottom of a unit now keeps clear
    of the names of the connectors down its sides (block_size and
    port_geom reserve that corner horizontally); a unit with
    connectors on one side only is unchanged. And a wire ending on one
    of a unit's TERMINALS no longer exempts that unit from the
    wire-across-unit test (draw.diagram_crossed): only an end naming
    the block itself does.
  THE LAYOUT CHECK READS THE LINES: SheetContext `_wires` (every wire
  and connector as name, points, ends) and `_units` (blocks and
  symbols) go to check_sheet, which FAILS `wire-on-wire` (two lines
  along each other closer than 1.0 printed mm for more than 0.5 mm,
  not sharing an end), `wire-through-text` (a line through any word on
  the sheet), `wire-across-unit` (a line across a unit or a symbol it
  does not end on) and `text-on-text` (one word over another — asked of
  a sheet that states its lines, a diagram). text_ink now measures a
  TURNED word as it is drawn (it ignored MTEXT's rotation, so a
  terminal name reading up the sheet was measured lying across it).
  AND TWO WIRES NEVER SHARE A CORNER (issue #92): a thin wire that
  turned in the very point a heavy one turned in lay along it for no
  length and crossed it nowhere, so neither the router nor the check saw
  it, and the sheet read as the thin wire landing on the heavy wire's
  terminal. diagram.bends_on finds a bend of one line closer than the
  wire gap to another; route_faults counts it as wrong, and the check
  reports it as `wire-corner-on-wire` — except between wires that share
  a terminal. `wire-through-text` also fails a line RESTING on a word
  (within 0.3 mm, half a heavy line), not only one through it: a
  matrix's row names stood on their wires and passed. And a matrix's
  names are placed from each connection point and the way its wire
  arrives there (symbols._matrix_names), so a TURNED matrix keeps them
  off its wires too. samples/sample_group_frames.py draws two framed
  units with six control wires between them and a matrix on heavy wires.
  samples/sample_wire_lanes.py draws five wires from an 11-way
  connector to an 11 x 3 matrix's rows, the matrix's columns down to
  an instrument, a unit with connectors on two sides and a unit whose
  upper connector's wires run past its lower one, all clean.
  AND EACH SIGNAL IN ITS OWN LINE (issue #71): the reader has to tell a
  high-voltage measurement line from a low-level one, a control line
  from a data link, AT A GLANCE — which is a line TYPE and a line
  WEIGHT (IEC 61082-1). `signal_types` is a list, stated once at the
  top of the manifest and inherited by every diagram sheet (resolved in
  diagram.resolve, so the lock, the builder and the claims cannot
  disagree about what a style means), or on a sheet that differs.
  Each is `{id, name, style, weight}`: `style` is one of continuous,
  dashed, dash_dot, short_dashed, dotted or dash_dot_dot, `weight` the
  PRINTED width in millimetres (0.25 by default, 2.55 at most, which is
  what the record carries). A connector or a wire states
  `"signal": "<id>"` and is drawn in it. The first four styles are
  MusaCAD's own Linetype enum; the rest are LOADED LTYPEDEFs, the
  machinery a zone's phantom outline uses, authored in printed
  millimetres over LTSCALE_BASE so a style reads the same at every
  sheet scale (draw.diagram_signal_props). An item that names no signal
  gets the props tail it always had, to the byte — mw.line_props with
  nothing stated IS mw.P — so a sheet that names no style is the sheet
  it always was.
  THE LEGEND IS WHAT MAKES A STYLE MEAN ANYTHING: `legend` is a panel
  of its own, `{at, heading}`, stacking with the panels that share its
  region, showing a short SAMPLE of each line in its own style and
  weight beside the name it stands for, stepping its text down to the
  legibility floor and failing the sheet rather than printing over what
  is there (draw.diagram_legend). The value check claims the heading
  and every signal name — the manifest IS the drawing — and the lock
  REFUSES a sheet that draws two or more signal types and states no
  legend: a line style nobody can decode says nothing. `"legend":
  false` says outright that the set explains them on a sheet of its
  own, which is the one way such a sheet may carry none.
  AND A CONNECTOR ACROSS A BOX IS A FAULT TOO (issue #71): the rule a
  wire has had since #70 — a line drawn over a box reads as a
  connection to it — covers the connectors now (draw.diagram_crossed,
  one rule for both), naming the connector, the box and the levers.
  samples/sample_signals.py draws seven boxes, eight connectors, five
  signal types and a legend on A3 landscape.
  AND THE SAME FEW FIELDS OVER AND OVER ARE A TABLE (issue #72): a
  connector PIN-OUT, a sequence of operation, a schedule of terminal
  assignments. A sheet could carry a PANEL — a heading and a numbered
  or bulleted list — and nothing else in words, and a way number, a
  signal and what it does read as a list far worse than they read as a
  table. `tables` on a diagram sheet is a list of them, each
  `{at, heading, columns, rows}`: it claims a band of its own in the
  region it names and stacks with whatever shares it, exactly as a
  panel and the legend do. A column is a plain name, or
  `{name, max}` — the widest it may PRINT, in millimetres, past which
  its cells WRAP, which is what keeps a description column from
  stretching the whole table (diagram.tables / table_cells /
  table_block, draw.diagram_table). Every column is as wide as its own
  content needs; a row is its tallest cell plus the clearance that
  text needs over and under it (TABLE_ROW_PAD_FRAC of the letters,
  since text drawn hard against the rule over it reads as crossed out
  and the rule cuts the tops off its capitals), and the ink is centred
  in its row. The text steps DOWN for the height as well as the width —
  a pin-out is long before it is wide — never below diagram.
  TEXT_FLOOR_MM, and a table that still does not fit DIES naming
  itself and the room it needed, in millimetres.
  The value check claims the heading, every column name and every cell
  (the manifest IS the drawing, so a dropped pin could be found nowhere
  else), and the layout check reads each cell's printed ink back
  against its own column as it reads the parts table's (issue #48) —
  under `table-cell-overflows-column`, a kind of its own, since a
  diagram sheet carries no parts table and must not be told one of its
  cells overflows one. The lock asks for a region it knows, a column
  with a name and a sane `max`, rows to put under the header, and every
  row the same length as the columns — a row that does not line up with
  its header reads as the wrong values under the wrong names
  (diagram.table_problems). A sheet that states no tables is the sheet
  it always was, byte for byte. samples/sample_tables.py draws a 14-way
  pin-out and an 8-step state table on A3 landscape.
  AND A PROCEDURE IS DRAWN WITH THE SHAPES IT IS READ BY (issue #74,
  ISO 5807): a reader of flow charts reads the SHAPE before the words —
  a rhombus is a question, a rounded end is where the chart starts or
  stops — and a diagram sheet had uniform rectangles and nothing else,
  so a decision could not be drawn as a decision and its branches could
  not be labelled as outcomes. A block states `"shape"`: `process` (the
  default, the box every block has always been, to the byte),
  `terminator`, `decision` or `io`. ISO 5807 fixes the SHAPES and not
  their proportions: the terminator's semicircular ends and the
  parallelogram's lean (diagram.IO_SLANT_FRAC) are the usual
  drawing-office figures, from secondary sources rather than the
  standard's own text, and the code says so (interp.).
  The symbol is sized from its own LABEL and not the other way round
  (diagram.shape_outer / shape_inner): a rhombus inscribed in a box has
  half its width and half its height, so a decision asking the same
  question needs twice the box — and the GRID is still ONE cell for
  every block, which is what keeps the symbols comparable and the flow
  lines meeting them square. A flow line meets the SYMBOL and not the
  box round it (diagram.shape_edge): a rhombus's four side mid-points
  are its own vertices, a terminator's are the extreme of each end arc
  and the middle of each straight, and a parallelogram's SLOPING sides
  are met half a lean in — while its top and bottom are met on the
  column's own centre line, because leaning those would draw every
  vertical arrow on the sheet as a slope.
  A connector out of a decision states an `"outcome"` (YES, NO, PASS,
  HOLD), placed at the BRANCH — beside the leg where it leaves the
  question, which is where it says which way the reader goes. Out in
  the middle of a long run it reads as the name of the line, which is
  what a connector's own `label` is. A block states an optional
  `"step"`, the number the written procedure refers to it by, standing
  beside its own symbol (the inside is the label's, and a rhombus has
  no corner to spare) and claimed like every other annotation; a step
  number with nowhere clear to stand is a FAULT naming the block. The
  sheet's own `"flow"` is `right` (every diagram drawn before this) or
  `down`, which is how a procedure is read.
  The value check claims every step number and outcome — the manifest
  IS the drawing — and the lock refuses an unknown shape, a flow-chart
  symbol with connectors on it (a connector stands on a unit's outline,
  which a flow-chart symbol has not got), an unknown flow, and an
  outcome on a line that does not leave a decision. A sheet that states
  no shapes is the sheet it always was, byte for byte.
  samples/sample_flowchart.py draws an eleven-symbol inspection
  procedure with one decision and both branches on A3 portrait.
  AND EACH COLUMN AND ROW IS AS BIG AS ITS OWN ITEMS (issue #78): the
  grid was one cell size for the whole sheet, the biggest unit's, so
  one unit with a 16-way and an 11-way connector made every cell 67 x
  70 mm — the cells holding a two-line box or one terminal symbol
  included — and a seven-column diagram asked for 542 mm of width its
  contents did not need. Each column is now as wide as its widest item
  and each row as tall as its tallest (diagram.item_needs: a unit with
  connectors asks for block_size, every plain box for the one
  plain_size), a column or row with no item in it — or one past the
  items, that only a symbol reaches — is a plain one, and the gaps take
  what the columns leave exactly as before (diagram._grid's `cw`/`rh`,
  read by cell_rect). Each item stays centred in its own cell, so two
  in one row share a centre line and the arrows between them still
  meet the edges square; the #68 margin comes off the area first as
  before; and a diagram that does not fit names its columns and rows
  in millimetres. Where every column is the plain size — every diagram
  that states no connectors — the old arithmetic is used, to the digit.
  THE BANDS BESIDE IT ARE AS BIG AS WHAT STANDS IN THEM: a band at the
  side was PANEL_FRAC of the width whatever stood in it, so a pin-out
  wider than that stepped its text down to the floor or failed, and
  the only place left for it was above or below the boxes. A side band
  now widens to the natural width of its widest TABLE or LEGEND
  (diagram.band_need — a text panel wraps, so it asks for none), up to
  SIDE_MAX_FRAC of the area so the boxes keep the rest; a band above or
  below grows to the height its panels need; and panels stacked in one
  band share it by what EACH needs wherever equal shares would not hold
  them (diagram._stack), the spare room shared evenly. A band whose
  contents fitted the old one at their full text size keeps it, to the
  byte; one whose table had stepped down now prints it at full size
  (the real switching-concept sheet's test table: 2.0 mm to 2.5 mm).
  samples/sample_grid.py draws a controller with a 16-way and an 11-way
  connector among nine plain boxes, its pin-out and the legend beside
  it, on A3 landscape — 264 x 126 mm of boxes where one cell for all
  would need 321 x 236 mm, which that sheet does not have.
  /draw asks for no analysis and runs no projection when the manifest
  states nothing but diagrams — an assembly sheet switched off
  (`"enabled": false`) asks for no model either, which it used to — and
  one that draws nothing at all says so.
  AND ONE DRAWING MAY RUN TO SEVERAL SHEETS (issue #79): a system
  interconnection diagram on two sheets, a switching concept and its
  arrangement, an overview and the detail sheets it points to, is ONE
  document — one drawing number, SHEET 1 OF n to SHEET n OF n, as a part
  or an assembly could be since issue #24. Each diagram sheet of it
  states `"sheet_of": [i, n]` under the one `drg_no`. The lock accepts
  the shared number only when EVERY sheet of it states sheet_of, all
  agree on n and each i from 1 to n is drawn once
  (diagram._shared_number_problems, naming the sheet stated twice or
  drawn nowhere); a sheet that stands alone may state [1, 1] and
  nothing else, a switched-off sheet is not one of them, and a diagram
  still cannot take a part's or an assembly's number (a model sheet and
  a diagram are not one drawing). The title block prints SHEET i OF n
  and the value check claims it (verify.stated_diagram_values), /draw
  writes `<DRG>.musa`, `<DRG>_2.musa`, ... with `sheet_of` in each
  sheets.json entry and names every finding `<DRG> SH<i>`, and /export
  plots `<DRG>_SH<i>.pdf` and merges them into `<DRG>.pdf` in SHEET
  order whatever order the manifest listed them in. A cross-reference
  between the sheets ("SEE SHEET 2", "FROM SHEET 1") is a block's or a
  panel's own words, read by the value check like any other.
  samples/sample_multisheet.py locks, draws and exports a four-sheet
  system diagram, the whole way a project does.
  samples/sample_diagram.py draws and plots a complete one.
- THREADS: model the REAL helix in the .FCStd (PartDesign::SubtractiveHelix,
  ISO 60%%d V truncated to d3 = d - 1.2269*P) so the model and the shaded
  pictorial are a true twin — but NEVER project it: a 20+ turn helix
  scribbles the view. Orthographic views project the thread BLANK via
  manifest part `"project_feature": "<feature name>"` (fc_project walks back
  to that feature; assembly links follow the same map), and the thread is
  drawn by ISO 6410 convention from manifest `"threads"` — a root line at
  the minor dia over the threaded span, `end_line` only where no diameter
  step already draws that edge. The end line goes where the usable thread
  STOPS: `span[0]` by convention, or `"end_at"` when the span reads the
  other way round (issue #16 — it used to be drawn at the lower span
  coordinate, so a hole threaded toward +x got it across its own mouth and
  the place the thread really ends was unmarked; the lock checks `end_at`
  lies inside the span). Section hatch runs out to the crest, so the
  root lines simply overlay it. At M2.5/1:1 the 0.24 mm crest-root gap is
  under the 0.30 mm stroke floor and prints as one heavier band: normal for
  small threads — the DESIGNATION carries the spec, not the line-work.
  AN ASSEMBLY'S MODELLED THREADS ARE DRAWN AS THEIR BLANK (issue #104):
  a fastener library's screw or a supplier's stud carries its helix and
  has no `project_feature` to fall back on — on an M3 screw some 150
  faces where the plain one has 19, a hundred times the hidden-line time
  and a scribble on paper. fc_project blanks every instance of an
  assembly job (`thread_blanks`, on unless a job says false) through
  src/fc_threads.py, once per part FILE and object (fc_tree's `_object`,
  stripped from the analysis like `_document`) and moved to each
  instance. A thread is found by GEOMETRY, whoever made it: non-analytic
  faces in a thin annulus (THREAD_DEPTH_FRAC of its radius) about an axis
  the solid's own cylinders or cones share, all the way round, longer
  than twice their depth, split where they leave a gap along the axis
  (two threads either side of a collar are two); faces looking AWAY from
  the axis with material inside make it external, looking towards it
  with material outside internal; anything else (a coil spring) is left
  alone. The band is CUT OUT by a ring whose surfaces lie in the core or
  air inside and air or material outside, never on a crest, and the
  blank put back: a cylinder at an external crest, a tube from an
  internal crest into the material, each cut back by a chamfer or
  countersink cone on the axis built ON THAT CONE'S OWN SURFACE (a cone
  made afresh from its radii is a different surface to the fuse and
  FreeCAD's refine does not merge cones, so the chamfer came out in
  pieces). Filling the grooves in place instead put the fill exactly on
  the crests' helical edges, which OCC fused into a solid with less
  volume than it started with. The blank is refused — the part drawn as
  modelled and said in the job's warnings — when another face lies in
  the band (a cross hole the blank would fill), when the ring would take
  material the blank does not put back, when it is not one valid solid
  or reaches outside the part, or when the helix is still there. Each
  thread blanked is said (`projection:` and sheets.json
  `projection_notes`). A blank equals the part made without its thread
  to 1e-6 of its volume (tests/test_thread_blank.py); a part sheet still
  draws its own thread through `project_feature` and `threads`, and a
  render keeps the helix, since a picture is not a drawing.
  samples/sample_thread_blanks.py + make_thread_model.py draw a plate
  clamped by two screws and two nuts with PartDesign helices: 84 s and a
  helix per fastener before, 15 s and their blanks after.
  A BLANK KEEPS WHAT ELSE IS IN THE BAND (issue #106): a bought-in
  part's thread is seldom a plain one. A panel connector has a flat or
  two milled across it, a relief groove and an O-ring groove; a ring nut
  has slots through its thread; a screw may be drilled across. Each is a
  face in the band, the blank above refused the part, and the helix,
  drawn as modelled behind a panel, printed as ONE BLACK RING over the
  flats in front of it. Where the plain blank is refused,
  fc_threads.blank_kept builds it as the part's own CROSS-SECTION, kept
  to the major diameter (the minor one for an internal thread): a
  torus or sphere on the axis that faces the same way as the thread (a
  groove floor) is a zone of the part's own, like a chamfer cone; a
  plane through the axis is an end of the band, and any other face in
  the band (a flat, a slot's side, a cross hole) splits the ring, and a
  piece of it that is AIR in the part (asked by points, since OCC's
  booleans between a plane and a helix solid come back empty) is left
  out of the blank. The blank is clipped to the ring, so a cross hole
  through the core stays a hole; the ring runs Z_MARGIN_FRAC of the
  depth past the helix, so no sliver of thread is left at its ends;
  booleans run fuzzy at the part's own tolerance; and the faces cut
  along copies of the part's surfaces are merged (UnifySameDomain). It
  is checked harder than the plain blank: one valid solid, no volume
  lost, inside the part's tight box, no helix left, and CHECK_POINTS
  points that agree with the part everywhere outside the bands.
  WHERE A THREAD STILL HAS TO BE DRAWN AS MODELLED, ITS HELIX IS LEFT
  OUT OF THE HIDDEN LINES: the visible lines are the full projection's,
  the hidden ones come from the shape without any face lying wholly in
  the band (fc_threads.without_helix: the crest and root of a truncated
  thread are cylinder strips whose edges are its turns), plus the edges
  that only the helix hid lying along an edge the full pass hid. The
  warning says so. And the layout check reports `hidden-lines-solid`.
  samples/sample_thread_flats.py draws a panel connector with two flats
  and two grooves through a panel, held by a slotted round nut, both
  drawn as their blanks at 2:1.
  A TAPPED HOLE is the other way round (`"kind": "internal"`, issue #12):
  it is modelled as its tap drill, so the solid's own edge is the MINOR
  dia and what has to be drawn is the MAJOR one — a thin continuous line
  each side over the threaded span, the thread-end line where the usable
  thread stops (short of the drill depth; on by default, since nothing
  else marks it), and, in a view that shows the hole as a circle, a
  three-quarter thin arc at the major dia open in the upper-right quadrant
  (manifest `"circles": [{"view", "center"}]`). The hatch stops at the
  drill wall, where the solid ends, and the thread lines overlay it. The
  lock checks the thread is wider than its tap drill and its span is a
  real length inside the part (manifest.thread_problems).
- A LOCATION DIM STATES ITS SIDE (issue #58): `location_dims` entries
  state `view`, `orient` ("h"/"v"), `a`, `b` and `side` — and the SIDE is
  a decision, not a default: a 'v' dim stands against the view's left or
  right edge, an 'h' dim above or below it, and which one is what keeps
  it clear of the next view. One written without it locked and then died
  in the candidate ladder with a KeyError, on a manifest the pipeline
  itself had declared locked. manifest.location_dim_problems asks for it
  by name with the sides that orientation takes, and /draw asks again
  before it draws anything, since it may be pointed at any manifest file
  with --manifest.
- REFERENCE DIMENSIONS (issue #37): a size other dimensions already fix —
  an overall length that is the sum of a chain, a span one dimension and a
  radius settle — is AUXILIARY (ISO 129-1): its value prints in brackets,
  `(42)`, and no tolerance applies to it. `"ref": true` on a location dim
  says so, and `"extents_ref": ["h"]` (or `{"section": ["w"]}`, and `"ref"`
  inside an assembly's `extent_dims`) says it of a view's automatic overall
  dimensions, which could only be switched off all together before. The
  brackets are the STYLE's DIMPOST (draw.REF_POST, musa_writer.dimunits'
  `post`), so what stands between them is the measured def-point distance
  and nothing else — a reference value can no more be faked than any
  other. The value check claims it as a `reference dim` and reads the
  brackets both ways round: a reference value printed without them reads
  as a requirement, a required value printed with them reads as something
  nobody has to hold, and each is a finding naming which. The layout check
  calls it "the reference dimension (42)" (layout_check.dim_posts). BASIC
  and REFERENCE are exclusive — a boxed value is controlled by a position
  tolerance, a bracketed one is held by nothing — and the lock says so
  (manifest.reference_problems).
- A TOLERANCE ON THE DIMENSION LINE (issue #41): a location dim printed
  its measured value and nothing else, so a toleranced length — a groove
  width 3.6 +0.2/0, a step height 0.28 +0.03/0 — had to go in a leader
  NOTE, away from the extension lines that show what is measured, which
  on a small step is exactly the wrong place for it. A location dim takes
  `"tol": "+0.2/0"` (deviations as they stand, upper over lower on the
  one line MusaCAD's dimension text gives us) or `"tol_sym": 0.05`
  (printed `%%p0.05`, ISO 14405-1), and a view's automatic overall
  dimensions take `extents_tol` / `extents_tol_sym` — by axis, which
  means the front view, or by view, as `extents_ref` is written — with
  `"tol"` / `"tol_sym"` inside an assembly's `extent_dims`. It is the
  STYLE's DIMPOST again (draw.dim_tol_post, `<> +0.2/0`; the space is
  carried as \x1f, so DIMPOST is one token and the record stays 15 —
  layout_check.dim_posts therefore splits on the SPACE, not on
  whitespace), so what stands in front of it is the measured def-point
  distance and nothing else. The label the ENGINE lays out carries the
  tolerance too: it is what the reader sees, so it is what the layout
  keeps clear. The value check reads the two as ONE claim (a
  `toleranced dim`): a dimension that prints `0.28` without its
  `+0.03/0` reads as a size nobody has to hold to, and the value is read
  off the label's FIRST word, so the numbers in a tolerance cannot stand
  in for it. A tolerance is a REQUIREMENT, so it cannot sit on a
  reference value or a basic one, and one dimension carries one
  tolerance (manifest._tol_problems / _extent_tol_problems).
- TABULATED DRAWINGS (issue #11): a family that differs in ONE size is
  drawn once. Manifest part `"variants"` {letter, title, dim {view,
  orient, a, b, side}, columns, rows}: the varying size is dimensioned
  with the LETTER and the table gives its value per variant, with each
  one's mark and quantity. A DIM always prints the distance between its
  own def points — MusaCAD composes prefix + measurement + suffix, and
  nothing replaces the middle — so draw.place_letter_dim draws the
  dimension itself (the same extension lines, dimension line and filled
  arrowheads, dim_arrowhead matching core/dimension.cpp's own
  proportions) with the letter where the value goes, placed and
  collision-checked through the same ladder as any location dim. The
  table goes in free space like the bend table (both through
  draw.place_table) and fails the sheet rather than shrinking below the
  legibility floor. The lock checks the table has a column for the letter
  and every row is filled (manifest.variants_problems).
- BOUGHT-OUT items (standard fasteners etc.): manifest part `"sheet": false`
  — the part keeps its P.NO. row and assembly balloon but gets no sheet of
  its own, and its DRG NO. carries the standard (e.g. "IS 1364-3"). Nobody
  fabricates it, so nothing is drawn for it. WEIGHT falls back to grams
  below 0.01 kg (small hardware would otherwise print "0.00 kg").
- SHEET METAL and non-PartDesign parts: a part document's part is its TIP
  solid (fc_shapes.tips — PartDesign bodies, SheetMetal feature chains and
  plain Part::Feature solids all qualify; containers and origins never do).
  A `*_Flat` twin marks sheet metal: the vendor cuts a blank and bends it,
  so the part gets a flat-pattern view (developed blank + bend table,
  draw.py bend_rows) from manifest `"flat_pattern"` {object, view,
  thickness_mm, blank_mm, bends}. A flat pattern with no bend features is
  rejected at /finalise — a blank with no bend table is just a flat part,
  which takes a plain two-view sheet.
- VISIBILITY (issue #23): a model built by script can be saved with
  everything hidden — the geometry is all there, every check passes, and
  the file opens showing nothing, so the user has to expand each body to
  its last feature and unhide it by hand. fc_analyse reports, per FILE,
  what it shows (`analysis["visibility"]`: one entry for the top
  assembly, one per sub-assembly document and one per part): a part's
  every Body and the Tip feature it ends on must be visible (the
  features and sketches behind the tip are hidden in the ordinary way
  and are not a finding), an assembly's every instance link must be, and
  a sub-assembly is read in ITS OWN document too, which is how its parts
  are seen when that file is opened. `Visibility` is an App property, so
  it reads the same headless as in the GUI; fc_tree records it per
  instance. judge.visibility_findings turns a file that opens with
  NOTHING visible into a FAIL and anything else hidden into a WARN.
- STANDALONE PARTS: `/analyse <dir> --no-assembly` (and `--parts <files>`)
  analyses a part pack with no assembly document; the analysis carries an
  empty assembly stub and /judge skips every assembly-level check.
- NESTED ASSEMBLIES in the report: `assembly.instances` is a TREE (each
  node: name, label, path, kind part|assembly, target_file, children, with
  GLOBAL position/bbox), `assembly.part_usage` maps each real part file to
  {qty, used_in: [paths]} — one part analysed once however many instances
  use it, counted per instance — and `assembly.sub_assembly_files` lists
  the sub-assembly documents. /finalise takes each part's QTY from
  part_usage, so the parts table counts correctly across sub-assemblies.
  /judge joins an instance if a live joint names its path or anything
  INSIDE it (a joint on a part of a rigid sub-assembly locates that
  sub-assembly), never by what a sibling or a parent carries, so a
  genuinely unjoined part one level down is still reported — by path.
- A SUB-ASSEMBLY IS A DRAWING OF ITS OWN (issue #45): `/analyse <dir>
  <sub_assembly.FCStd>` reads ANY assembly document as the top one, so a
  drawing SET is a general arrangement plus a sheet per sub-assembly, each
  with its own parts table, balloons and DRG NO. (confirmed on a real
  two-part sub-assembly: its own instances, its own joints — they live in
  that file — its own parts and its own bbox, which is what the scale and
  the cut plane are chosen from). The file may sit in a FOLDER of the
  model dir, named as a path relative to it: only its name used to reach
  FreeCAD, which looked for it in the wrong place. Each run keeps an
  immutable copy of its analysis — `--out <name>` names it
  `reports/analysis_<name>.json`, otherwise it is stamped with the time —
  and the manifest /finalise proposes records that path (`"analysis"`),
  which /draw and the lock checks read (common.analysis_for), so a set's
  manifests each redraw against their own model however many assemblies
  the project has analysed since. A manifest that names none — every one
  written before this — reads reports/analysis.json exactly as before.
  The locked manifest is still written to manifests/manifest.json, so a
  set keeps a named copy of each (the project's own convention) and draws
  it with `/draw --manifest <path>`.
- Round 0 output: 4 part sheets + 1 assembly sheet + merged print set.
- COMPANY TITLE BLOCKS ARE PROJECT FILES, never pipeline files: the
  pipeline is a tool and holds no project or company information. A
  project keeps its title block in its own folder (e.g.
  <project>/fabrication/template/template_<company>.musa) and the manifest
  names it by absolute path: top-level `"template": "/abs/path.musa"`
  (omitted = the pipeline's default templates/template.musa; a bare name
  resolves only inside templates/). A variant keeps template.musa's
  geometry and extents exactly (the scale model rests on them) and changes
  only its text, the vector mark in the logo box (x 800.9–1044.4,
  y 335–430 template units) and an optional raster logo: sidecar
  `<stem>.logo.json` next to it, {"png": path relative to the template's
  folder, "box": [x0, y0, x1, y1] template units}. manifest.py lock checks
  the template parses and its logo resolves; draw.py writes each sheet's
  "logo" stamp (SheetContext.logo_stamp: box scaled by t, letterboxed to
  the PNG's aspect, so it prints the same size at every sheet scale) and
  export.py hands it to musa_plot as a second --stamp after the pictorial.
- Title block per sheet: DESCRIPTION, DRG NO., SCALE, REV (00), SHEET
  field, dates DD-MM-YY, DESIGNED/DRAWN = "Er. P. PRANAY" (template
  default). General notes/tolerance block (IS 2102) stays as in the
  template.
- SHEET numbering: each DRG NO. is an independent document → "SHEET 1 OF
  1". Revisions are PER SHEET: part-level "rev" + "revisions" (up to 3
  rows) override the manifest-level defaults; dia of round features uses a
  circumference LEADER with %%c (vendor style), not a linear width dim. "i OF n" ONLY when one part splits across sheets under a single DRG
  NO. (manifest "sheet_of": [i, n]), or one DIAGRAM drawing runs to
  several sheets (issue #79). NEVER numbered across the print set.
- Front-view choice, section positions, DRG NO. numbering, GD&T callouts,
  and fabrication notes are per-part USER DECISIONS at /finalise, elicited
  ONE question at a time conversationally (never batch-blocked) —
  src/manifest.py only proposes defaults.
- THE VALUE CHECK (issue #14, src/verify.py, run inside /draw): what the
  manifest STATES must be what the sheet PRINTS. The layout engine only
  guarantees that what it places does not overlap and the qa-checker reads
  the PDF against the template rules, so neither caught a dropped
  tolerance or a model coordinate printed as a dimension — while the
  report said "every number kept". stated = callout and note text, GD&T
  tolerances and datum letters, thread designations, the variants table,
  the title block, the VALUE each location dim must measure, and — on an
  assembly sheet — every cell of the parts table AS PLANNED
  (draw.parts_row_cells, carried in the sheet's meta): grouping
  bought-out hardware replaces several parts' rows with one of its own
  and a continuation sheet carries the rest, so reading the manifest's
  parts list instead reported a material with a number in its name as an
  EXTRA nobody asked for (issue #21); printed =
  every MTEXT/TEXT/LEADER content in the .musa plus every DIM label as
  MusaCAD composes it (dump_dims, so DIMLFAC and precision are applied).
  Six kinds of finding — missing, changed (it names the words that are
  not there: "the sheet is missing: f7"), extra (a printed VALUE the
  manifest does not account for; the pipeline's own furniture and the
  template's text are known), impossible (a dim bigger than the part,
  which is what a model coordinate looks like), unrendered (a %%-code
  still standing in a composed DIM label, issue #54 — never waived,
  because a code is not a value) and unprintable (below). BOTH SIDES ARE
  READ AS THE SHEET
  PRINTS THEM (issue #54): the manifest and the pipeline spell a symbol
  with its control code ("%%c40", "%%p0.05") and MusaCAD draws the
  glyph, so every string compared here — the claims, the printed text,
  the template's own words, the FURNITURE patterns and a
  `value_waivers` entry — goes through mw.substitute_text first
  (verify.shown). Raw against raw, a code that was never expanded
  matched the code the manifest states and passed. A DIM's label is NOT
  rendered: it is what MusaCAD itself composed, so a code left in it is
  a code the reader will see. Wrapped text still matches
  because the sheet is read as one running string both ways round (the
  notes block draws bottom-up). /draw prints and records them; /export
  REFUSES to run on any that is not waived by an explicit manifest
  `"value_waivers"` entry.
  AND THE READER HAS TO SEE THE CHARACTERS (issue #69): a character the
  sheet's own font has no glyph for is drawn as NOTHING — the pen
  advances a full cell and moves on — so an EN DASH in "CONCEPT – NOT
  FOR MANUFACTURE" printed as a gap, in a diagram's notes and in the
  title block's DESCRIPTION, while every check passed: the text STORED
  in the file was right and only the paper was wrong. src/stroke_font.py
  is the font's table — every printable ASCII character and 39 symbols,
  transcribed from musa_cad's own stroke_font.cpp (whose `has_glyph` is
  the engine's answer to the same question), with
  tests/test_stroke_font.py reading that file back so the two cannot
  drift apart in silence. The value check reads BOTH sides at the glyph
  (`unprintable`, NEVER waivable: what the reader sees is not what the
  manifest says) — what the manifest states, so the fault is named where
  it can be fixed, what the sheet prints, which is the template's own
  words and everything the engine composed, and every DIM label, whose
  DIMPOST is the manifest's own text. The LOCK asks first
  (manifest.glyph_problems), where the words were typed: every string in
  the manifest, whatever states it, except a path or a model name
  (NOT_DRAWN_KEYS) — nothing draws those — and read AS THE SHEET DRAWS
  IT, so `%%c40` needs a glyph for the diameter sign and a `\U+2013`
  escape is caught though the manifest's own bytes are ASCII. Each
  finding names the character, its code point, what to write instead
  (stroke_font.INSTEAD: the typography a word processor inserts has an
  ASCII spelling a drawing has always used) and what the paper would
  otherwise read. `python3 src/manifest.py glyphs <manifest.json>` runs
  the lock's own check on a manifest in the making, and
  `python3 src/stroke_font.py` prints the list.
- WHERE A LEADER MAY GO (issue #18): a leader must meet its feature at an
  angle and keep clear of the other leaders. place_callouts (and the
  diameter-leader fallback in dim_circles) tests every rung of its ladder
  against the view geometry and against the leaders already down:
  `leader_runs_along` measures the COLLINEAR run (ISO 128-22 — a leader
  lying on the outline it points at is no longer an arrow) and
  `Layout.leader_crossings` the transverse ones. The level knee is still
  tried first, so a leader that was already clear keeps what it had.
  The dim_circles fallback asks for READING ROOM before it takes a rung
  (issue #33): its label is a stranger in the callout column, so a rung
  that leaves it ANNO_READ_FRAC of its own height clear of every other
  annotation — and keeps its leader off the view it points into — is
  taken first, and only then the rung it would have taken before.
  A knee also belongs BESIDE its own view (KNEE_BESIDE_MM): stepping
  further lands it in the next view's column, which its leader then has
  to cross. When the first pass leaves a callout with nowhere clean,
  build_part_sheet re-composes with the callouts in FAN ORDER —
  `draw.fan_order`, the order their arrows are seen in from the column
  they share, one view at a time and then across the sheet — and keeps
  whichever pass does better; a fan cannot cross itself. When no rung is
  clean at all the LEAST BAD one is drawn and the fault recorded in
  `Layout.faults` (a callout the vendor never sees is worse than one whose
  leader crosses another), and the layout check reports it on the finished
  sheet. Balloons are one fan per side across every view that shares the
  column, settled by exchanging ANY crossing pair, not only neighbours.
  THE OTHER INK (issue #25): a dimension LINE, the cutting plane's sight
  arrows and the pipeline's own pictorial frame are not claims, so nothing
  used to be asked about them — and a diameter leader ran clean through a
  sight arrow, two arrowheads meeting. `Layout.dim_lines` / `ext_lines`
  (recorded by _claim_dim_ink from dim_segments, MusaCAD's own geometry)
  and `Layout.keep_off` (the sight arrows, the pictorial box) carry them
  as SEGMENTS; `Layout.crossing_ink` names what a rung would cross and
  `crosses_extension` asks about the extension lines, which only rank a
  rung — a crowded sheet sometimes has no way round one. Balloons are
  ORDERED against that ink rather than stepped round it
  (draw.other_ink + `_order_against_ink`): out of its fan slot a balloon
  crosses its neighbours, which says something false about the part, so an
  ink crossing costs 1 and a leader crossing 10. A callout column narrower
  than its own longest word comes out ONE WORD A LINE and its leader then
  crosses the view to reach it: that is a fault naming the words, because
  the fix is a shorter note or a bigger sheet, not another knee.
  THE SAME FEATURE'S OTHER EDGE (issue #29): an extension line and
  another leader's ARROWHEAD are now things the engine tries to avoid
  before it accepts either. place_callouts walks its rungs a STRICT pass
  first (clear of those two as well), then — for a size callout, whose
  feature is a circle — the same feature's OTHER POINTS: the far end of
  the drawn edge the stated `at` lies on, its middle, and the silhouette
  line 2r away, which is the same circle (draw.feature_edge_anchors, off
  the projected ink; a callout with no `circle_r` keeps the spot it was
  given, because a note's arrow means the place it was put). Only then
  does the old ladder run, so a callout that was already clear takes the
  rung it always did. `Layout.arrow_clash` is the arrowhead test — the
  triangle is dim_arrow_tri, core/dimension.cpp's own proportions — and
  it catches both a shaft through somebody else's arrowhead and two
  arrows landing in one place.
  THE INK THAT IS NOT THERE YET (issue #29): standard practice puts the
  dimension columns nearest the view and the leader notes outboard of
  them, so the callouts are placed BEFORE the overall dimensions — and
  when a callout chose its knee, the extension lines of the length
  dimensions did not exist. The engine cannot avoid what is not there, so
  the first pass is what tells it: `draw.crossed_dim_ink` reads those
  segments off the finished layout, build_part_sheet composes ONCE MORE
  with them as ink to keep off (`ext_ahead`, carried through the balance
  loop by `shift_segs`, since seeded ink travels with the view group),
  and the pass that crosses fewer of them wins. On the real sheets that
  moved four callouts — three onto a clean knee and one onto the
  feature's other edge — and took their crossings to nil. The WHOLE of
  each dimension is seeded, its line and its extension lines alike
  (issue #33): seeded with the one segment it crossed, a callout stepped
  a rung and landed on the next one along, which is the same dimension
  saying the same thing (`_ink_dim` reads the two names as one).
  ITS OWN VIEW'S INK (issue #33): a diameter anchored on the TOP edge of
  a cylinder with its column on the right ran diagonally down across the
  whole view — through the centre line, through the hidden bores — and
  the strict pass accepted it, because extension lines, arrowheads and
  other leaders were tested and the view's own ink was not. From the
  BOTTOM edge at the end nearest the column — the same circle, one of
  `feature_edge_anchors` — it crosses nothing. `draw.view_ink_crossings`
  counts what a rung would cross, discounting the ink at the arrow
  itself (the feature it names), and ranks it with the other ink.
  It is ANOTHER COMPOSITION, not a new rule in the first: stepping one
  arrow moves every callout placed after it, which on a crowded sheet
  trades a long leader for a crossing. And it INTERACTS with the seeded
  pass above — a callout steered off an extension line may dive across
  the view instead, while one kept off the view clears the extension
  line too — so build_part_sheet draws every combination of the two
  (seeds on/off x view-ink on/off) and keeps the one that READS best:
  `draw.sheet_quality`, the layout check's own count of faults on the
  finished sheet, then `leader_quality` (crossings, outline runs, other
  ink, view ink). A tie keeps the earlier pass, so a sheet nothing
  improves is the sheet it always was — and `balance_regresses` holds
  the same line, since a sheet does not become better by being centred.
  On the project's own set that took four part sheets' crossings of
  their own views from 66, 11, 8 and 1 to 5, 10, 3 and 0, and the
  assembly's from 150 to 126, and changed nothing else.
  AND OFF ANOTHER LABEL'S LINE (issue #77): the reading gap two labels
  need to read as TWO — the one layout_check has measured as
  `labels-read-as-one` since issue #59 — was asked by the callout
  ladder's LAST RESORT and by nothing else, so a "THRU" note was placed
  1.87 mm to the right of the `%%c50` beside it, printed "%%c50 THRU" —
  a bore the part does not have — and /export then refused the sheet
  with no lever able to move either one. `Layout.reads_as_one` holds
  that question now (which label standing on this one's LINE it would
  be read on with, or None) and the ladder asks it of EVERY rung, the
  DIAMETER LEADER's own fallback included: that fallback drops a
  stranger into somebody else's callout column and had only
  `anno_clearance`, which is a DISTANCE and says nothing about
  direction. A picture is not a word, so the pipeline's own pictorial
  box is not read on into (Layout.READ_IGNORE; a label UNDER it is
  `annotation-hidden`, which is a different fault). The LAST RESORT is
  still the one rung allowed to fail the gap — a callout the vendor
  never sees is worse than one that is hard to read — so the least-bad
  rung is chosen twice over, the rungs that KEEP the gap first and only
  then the ones that do not, and a callout drawn on another label's
  line is NAMED with its neighbour and its levers (a shorter note, the
  arrow moved, the other view, a bigger sheet). A sheet with no label
  on another's line is the sheet it always was, byte for byte.
  AND OFF THE CUTTING PLANE'S LINE, AND A PITCH UNDER A NOTE (issue
  #34): a lip's diameter ran across the end of the cutting plane's line,
  which was nobody's ink, and an outside diameter stood flush under a
  two-line note, 1.38 mm below it where the note's own lines stand
  2.56 mm apart, and read as its third line. The part of that line
  BESIDE the view (CUT_OVERSHOOT_MM, foot of the sight arrow to the
  outline) is in `Layout.keep_off` now as draw.CUT_LINE_INK — no "arrow"
  in the name, since that word makes a balloon ROW spoilt — and over the
  view it stays a chain line a leader may cross. Two callouts of a
  column keep STACK_LEADING (0.8 h, the white of a note's own 1.8 h
  pitch) between them unless one stands a knee further out
  (Layout.reads_as_next, layout_check.reads_as_next_line). It is asked
  in further COMPOSITIONS (`keep_pitch`), drawn only where two callouts
  stand that close (draw.close_labels), and the fan orders are drawn
  once more with the pitch and the own-view rule where the finished
  sheet still has a fault: a callout whose one clean knee was taken by
  the one placed before it needs all three together.
  A BALLOON across that line is drawn again with its arrow on its
  knee's own side of it (`land_side`, draw.balloons_over_cut_line), and
  that is tried BEFORE any other arrangement: it moves one arrow, where
  moving the column took every balloon to the far side of the article.
- THE LAYOUT CHECK (issue #22, src/layout_check.py, run inside /draw):
  what the manifest states is the value check's business; this one reads
  how the sheet LOOKS, off the finished .musa, because the engine only
  ever tests the boxes it placed against each other. It reports leaders
  that cross, a leader running along drawn geometry (within 0.5 mm for
  more than 3 printed mm), a leader that reaches its feature THROUGH
  another view (issue #20 — the views are found by clustering the
  sheet's own ink, since a sheet does not say which ink is which view
  and does not have to: the views are drawn MIN_VIEW_GAP apart), a
  symbol / triangle / frame / balloon lying on text, a leader across a
  dimension line, a sight arrow or the pictorial box (`dim_ink` rebuilds
  both lines from the DIM records, `cut_arrows` reads the filled triangle
  in the drawing's own ink with the shaft behind it), a callout column
  that came out one word a line (`narrow_columns`, anchored to a LEADER's
  knee so a table's cells are not read as somebody's note), a datum box
  nearer another callout than its own (`datum_boxes`, the triangle's tip
  being the vertex FARTHEST from the box), annotation text outside the
  drawing area, and — as a WARNING — two leaders running together closer
  than 2 mm. /draw prints them and records them per
  sheet; /export refuses everything but the warning unless a manifest
  `"layout_waivers"` entry names it. Tolerances are in PRINTED
  millimetres at any scale; the parts-table band and the pictorial box
  are the pipeline's own furniture, not the drawing's ink.
  EVERY KIND OF INK IT CROSSES, NAMED (issues #29, #30): a leader that
  crossed a dimension line on its way into the pictorial was reported for
  the dimension alone — the check stopped at the first kind it found —
  and the pictorial, which HIDES it, went unsaid. Each kind is reported
  now, and each names the dimension it belongs to (`dim_ink` tags every
  segment through `_dim_name`: the measured def-point distance times the
  style's DIMLFAC, which is what the reader sees). Every BALLOON is named
  by its own number (`balloon_numbers` reads the circle beside the knee,
  `leader_name` matches them), because a sheet of them all read "the
  leader of 'balloon'" and one waiver string covered the lot. What the
  check adds this round:
    leader-across-extension-line  now a FAULT, not a warning: the engine
                                  tries the feature's other edge first;
    leader-through-arrowhead      a shaft through another leader's
                                  arrowhead, or two arrows landing in one
                                  place (`arrowhead` + `seg_meets_poly`);
    hatch-empty                   a section hatch with no line of its
                                  own pattern inside its boundary
                                  (issue #55) — a cut area smaller than
                                  the pitch prints as a bare outline and
                                  reads as a hole;
    leader-hidden                 a leader UNDER the pictorial, whose
                                  stamp is opaque (`inside_run` measures
                                  how much is lost). NEVER WAIVABLE —
                                  verify.waived keeps a finding marked
                                  `waivable: False` live whatever the
                                  manifest names;
    annotation-crowded            two annotations closer than the 0.8 mm
                                  the engine itself keeps between its own
                                  claims, anchored to a LEADER's label so
                                  a notes block's own leading is not read
                                  as crowding, and a frame's cells belong
                                  to their frame;
    ink-on-text                   also a DIMENSION's own line or
                                  extension line through a label — into
                                  the BODY of the glyphs, so a line
                                  grazing the top of a letter box is not
                                  reported;
    datum-beside-wrong-callout    also a box on another callout's own
                                  LINE, just past its words: text reads
                                  ALONG a line, so that is what the box
                                  reads as however near its own callout
                                  may be in plain distance. Only a box
                                  sharing nobody's line is judged by
                                  distance (#27's rule).
  AND A LEADER THROUGH SOMEBODY ELSE'S LABEL (issue #36):
    leader-across-text            a leader whose shaft runs through a
                                  label that names something else — the
                                  engine tests a rung against other
                                  leaders, dimension ink and the views'
                                  own ink, and never against the text
                                  already on the sheet. Found on a
                                  diameter leader through the letter B
                                  naming the detail beside it. A label
                                  standing at the leader's own knee is
                                  its own and is not reported.
  AND THIS ROUND (issue #33):
    leader-across-own-view        a SIZE leader (its label carries %%c)
                                  that crosses the view it points into
                                  LONG_WAY_CROSS times or more, where the
                                  near end of the very edge its arrow
                                  sits on — the same feature, found off
                                  the drawn ink — crosses LONG_WAY_SAVE
                                  fewer. A note is never asked: its
                                  arrow means the spot it was put on;
    annotation-crowded            now `max(CROWD_MM, CROWD_FRAC x the
                                  label's own height)`, which on an
                                  ordinary sheet is 1.28 mm rather than
                                  0.8: the diameter dim's %%c75.50 that
                                  fell into a callout column sat at
                                  exactly the clearance the engine keeps
                                  between claims and printed as the
                                  middle line of their note. Half the
                                  leading of a callout's own stack is
                                  what two strangers need to read apart,
                                  and one pair is reported once.
  AND A WORD ON THE FURNITURE (issue #87): every text test drops a word
  lying on a title-block, parts-table or revision-table block as that
  furniture's own, so a notes block placed in the room a widened title
  block leaves printed its last line on the parts list's top rule and
  passed. The pipeline's own records are known (SheetContext.furniture),
  so any OTHER word whose ink comes within FURNITURE_TEXT_CLEAR_MM
  (0.5 mm) of a block is `text-on-furniture`, naming the words and the
  block.
  AND THE CUTTING PLANE'S LINE, AND A NOTE'S NEXT LINE (issue #34):
  `leader-across-dimension` covers that line beside the view
  (cut_line_ends: the chain line with a thick shaft square on its end,
  which a centre line has not), and `label-reads-as-next-line` is a
  callout flush under another's note of two lines or more and nearer to
  it than those lines stand to each other (callout_stacks reads each
  note's lines off the sheet).
  AND A DIAGRAM'S WIRES (issues #82, #92): `wire-on-wire`,
  `wire-corner-on-wire`, `wire-through-text`,
  `wire-across-unit` and `text-on-text`, read off the lines the engine
  names (see the diagram sheets above).
  AND WHAT THE FURNITURE COVERS, AND WHAT READS AS ONE (issues #56, #57,
  #59, #61, #62):
    leader-near-text              a leader that passes within
                                  LEADER_TEXT_CLEAR_MM (1.0 printed mm)
                                  of a label naming something else.
                                  Entering the ink is already too late:
                                  five leaders on the real set came
                                  within a millimetre and every check
                                  passed (0.67 to 0.94), while the next
                                  pair up stands 1.65 mm apart and
                                  reads. A cutting plane's letter and
                                  its own sight arrow are measured as
                                  ONE mark, since a leader threading the
                                  gap between them reads as labelled by
                                  the letter. The callout ladder asks
                                  the same before it takes a rung
                                  (Layout.near_label); a balloon fan's
                                  ROWS are not stepped round for it, so
                                  where no row is clear the sheet says
                                  so (issue #30's rule);
    labels-read-as-one            two labels sharing a line closer than
                                  READ_GAP_FRAC (1.24 text heights, two
                                  spaces of the stroke font): a %%c40
                                  and the THRU of the bore beside it
                                  printed one space apart and read as
                                  "%%c40 THRU", a bore the part does not
                                  have. Crowding is measured in every
                                  direction at the clearance two blocks
                                  of text need; along a line the eye
                                  runs from one to the next, so the gap
                                  is a READING gap and it scales with
                                  the letters;
    annotation-hidden             a label or a sight arrow under the
                                  opaque pictorial stamp — NEVER
                                  waivable, like leader-hidden. The
                                  engine's half is cutting_plane_zones:
                                  the plane's marks are claimed before
                                  the pictorial and the detail islands
                                  are placed, by running the real
                                  cutting_plane against a probe layout,
                                  so the reserved spot and the drawn
                                  mark cannot disagree;
    label-inside-detail           a label standing inside somebody
                                  else's enlargement circle, where it
                                  reads as naming what the detail shows;
    hidden-lines-solid            hidden lines that print as one black
                                  patch (issue #106): a disc SOLID_INK_MM
                                  across lies wholly under their ink,
                                  drawn at the floor pen, over a patch
                                  SOLID_PATCH_MM wide or more (a flat
                                  meeting two circles inks one such disc
                                  and nothing round it). A helix behind
                                  another part is the usual cause;
    frame-unattached              a feature control frame the engine
                                  hung on its annotation further off
                                  than it touches, with no leader to it
                                  (issue #103);
    gdt-mark-off-feature          a datum triangle or a frame's arrow
                                  on no material (issue #102): its
                                  point touches none of the view's ink,
                                  no leader and no dimension line;
    ink-in-furniture              now reads the DIMENSIONS too and names
                                  the one it belongs to (issue #57): a
                                  DIM draws no LINE record — MusaCAD
                                  composes its dimension line and
                                  extension lines from the def points at
                                  plot time — so an overall dimension at
                                  the height of the revision table was
                                  reported by nothing. The engine's half
                                  is Layout.on_block, which _place_dim
                                  asks of the dim LINE's band, since the
                                  band test ignores the "reserved"
                                  claims the blocks are made as.
- SIDE-BY-SIDE SECTIONS (issue #13): with `projection: right|left` and
  leaders on BOTH views, each view gets its OWN callout column — the
  inner view's in the inter-view gap, the outer view's outside the group
  — each sized to its own callouts (annotation_band_width(views=...)),
  both reserved by place_views (`band_gap_w` + `band_w`) and the group
  centred with both. The inner column wraps to the gap, not to the sheet
  edge (place_callouts `limits`). When the columns genuinely do not fit,
  the failure names THEM and their widths: the views fit, and the fix is
  a shorter callout, the other view, or a bigger sheet — not the scale,
  which is what the old message said.
- TEMPLATE INTEGRITY (issue #15): a title block's own elements have to be
  on the sheet. mw.template_elements_off_sheet checks every field and the
  logo box against the template's extents, AND where the logo really
  stamps — on a widened paper the box travels with the right edge
  (SheetContext.fx), so a box already moved by the widening is moved
  twice and lands off the paper. tools/widen_template.py therefore copies
  the sidecar box UNMOVED, in the A4 template's own units. A field whose
  text is wider than the box the template drew for it is recorded per
  sheet (SheetContext.field_overflow) and /export refuses it, as it
  refuses a stamp that lands outside the sheet window.
  A FIELD IN ITS OWN CELL (issue #80): a three-line description printed
  its last line over the REF. DRG. NO. row below it and both checks
  passed — the value check found the words, and the layout check never
  read the title block, which is furniture. Every field the sheet FILLS
  is now measured against the CELL the template's own rules draw round
  it (mw.template_rules: its LINEs and the sides of its POLYLINEs, the
  border included; mw.field_cell), and its text steps down until it
  fits, no further than FIELD_FLOOR_FRAC of the template's own height
  (mw.field_fit); a field that does not fit even there prints at the
  floor and goes into SheetContext.field_overflow naming the field, the
  cell and how many lines it holds, which /export refuses. The lock asks
  the same question of every sheet of the set, in its own paper's title
  block (manifest.titleblock_problems), and the layout check reads each
  filled field's printed ink back against its cell
  (SheetContext.field_cells -> `titleblock-field-overflows-cell`). A
  field that fitted is the field it always was, byte for byte.
  samples/sample_titleblock.py draws a three-line description on A3
  landscape.
- Layout quality (hard, enforced in draw.py + qa-checker): view group
  centered horizontally and vertically balanced in the drawing area; ZERO
  overlaps (dim text vs geometry, dim vs dim, leaders vs views) and ZERO
  intrusion into title block / parts table / revision table / border —
  bounding-box collision checks with standard-practice auto-nudge; if a
  collision is unresolvable, fail the sheet loudly, never ship it.
  THE TABLE IS NOT HEADROOM (issue #47): draw.place_views balanced the
  group by `vpad = min(max(centered, 24mm), max(need_top, free -
  bottom_reserve))`, which on a crowded sheet keeps the TOP band and
  gives the BOTTOM one away — so an assembly section was drawn 64.8
  sheet units into the parts rows, the whole band, and shipped. The
  bottom reserve is now HARD (`bottom_hard`, passed by both sheet
  builders): the group is clamped to the table's top edge, and a sheet
  with genuinely no room DIES naming the table, the rows and the levers
  (a smaller scale, a bigger sheet, a continuation sheet, a split).
  AND THE CHECK READS THE FURNITURE IT STANDS ON (issue #47):
  layout_check treated the whole parts-table band and every title-block
  rect as the pipeline's own furniture and dropped the ink inside them,
  so view ink there was reported by NOTHING. SheetContext.furniture now
  records what the pipeline itself drew (the template, the parts rows,
  the dates) and check_sheet takes it, so any OTHER ink overlapping the
  parts table, the title block or the revision table is
  `ink-in-furniture`, naming how far into it the deepest ink reaches.

## Pipeline stages
| Stage | Command | Script | Output |
|---|---|---|---|
| 1 analyse | /analyse <dir> | src/analyse.py (+fc_analyse.py in FreeCAD) | reports/analysis.json+.md |
| 2 judge | /judge | src/judge.py | reports/judgement.json+.md |
| 3 finalise | /finalise | src/manifest.py propose/lock (interactive) | manifests/manifest.json (locked) |
| 3b render | (before /draw, render sheets) | src/shaded.py (+fc_scene.py in FreeCAD, src/render.py, pyvista) | output/work/render/*.png + *.camera.json |
| 4 draw | /draw | src/draw.py (+fc_project.py in FreeCAD, src/diagram.py + src/symbols.py for diagram sheets, src/render.py for render sheets) | output/musa/*.musa + sheets.json |
| 4b values | (inside /draw) | src/verify.py (+ src/stroke_font.py) | sheets.json "values" per sheet |
| 4c layout | (inside /draw) | src/layout_check.py | sheets.json "layout_faults" per sheet |
| 5 export | /export | src/export.py → tools/bin/musa_plot, pdfunite | output/pdf/*.pdf + print_set.pdf |
| all | /pipeline <dir> | stages 1–5 with MANDATORY pause after /judge | — |

Subagents: model-analyst (FreeCAD interrogation), draftsman (.musa
composition/rework), qa-checker (verify PDFs after every /export). The
qa-checker checks an assembly sheet against the rules of ITS OWN kind
(issue #99): `"view": "iso"` is the isometric wireframe, and any other is
an orthographic general arrangement from `front_view` — section, details,
local sections, `extent_dims`, balloons and `not_shown` as the manifest
states them — which it used to fail for not being isometric. Coverage
counts the sheets sheets.json lists, so a bought-out part (`sheet: false`)
is not a missing PDF, and a diagram or render sheet's SCALE reads NTS.

## Ground rules
- READ-ONLY scope (precise): existing MODEL documents under
  /home/pranay/projects/lisocl2/extrusion_jig_x3/ and the musa_cad source
  tree — never modify them; never doc.save() an existing model. SANCTIONED
  writes inside lisocl2/ (user-directed): NEW part files we create (e.g.
  spacer_5mm/spacer_10mm/press_tool, ours to regenerate) and the
  per-project delivery folder (e.g. lisocl2/fabrication/).
- /judge reports model issues; the user fixes models in FreeCAD themself.
- THIN FEATURES are judged at the scale the SHEET is drawn at (issue #4):
  /judge uses the manifest's scale for that part (a locked manifest first,
  then a draft), and its own suggestion only when no manifest exists;
  manifest.py lock re-runs the same check (judge.thin_feature_finding), so
  a scale chosen at /finalise that is still too thin does not lock without
  a waiver, and one raised far enough needs no waiver at all. A part with
  `sheet: false` is judged at the scale of the sheet that DOES draw it —
  the sibling sheet whose DRG NO. it carries, e.g. a kit disc on the kit's
  2:1 sheet — and one no sheet draws at all (a bought-out item) is not
  judged for legibility: nothing is drawn, so no scale could clear it.
  judge.sheet_scales/not_drawn decide both, and the lock calls the same
  two, so /judge and /finalise never disagree about a part's scale
  (issue #8).
- Out of scope (Round 0): 3D-print workflows, CAM/G-code, BOM costing,
  other model folders. GD&T IS in scope (amended at /finalise, Round 0):
  drawings must be vendor-publishable — measurable datum labels + feature
  control frames (flatness / position / perpendicularity) approved per part
  during /finalise elicitation, plus per-sheet fabrication notes
  (deburr/chamfer, N-grade finish, treatments, process notes). No
  decorative GD&T; reference-drawing conventions are the defaults.
  SYMBOLS: flatness, position, perpendicularity, coaxiality (concentric
  circles; its zone is a cylinder, so the tolerance carries %%c),
  circular runout (oblique arrow) and SYMMETRY (issue #38 — three
  horizontal bars, the middle one longer; its zone is two parallel
  PLANES, so its tolerance carries no %%c) — musa_writer._FCF_SYMBOLS,
  and the lock refuses a symbol that is not one of them
  (manifest.frame_symbol_problem).
  A WIDTH IS A FEATURE OF SIZE TOO (issue #38): two parallel faces — a
  plate's thickness, a slot's width, a tongue in a groove — are named
  `<kind>_w<width>` (`slot_w6.35`, with the same `@` selector as a
  radius), in TRUE millimetres, and their datum is the MEDIAN PLANE
  between them. The annotation that carries a width is its own LOCATION
  DIM, so that is what the frame attaches under (draw.width_anchor, from
  place_location_dims) and what the datum triangle stands in line with,
  in place of one of its arrowheads (ISO 1101, draw.datum_on_dim_line).
  A width no dimension on that view measures fails at the lock
  (manifest.width_ambiguity_problem) and at /draw: a datum or a frame on
  a feature the sheet does not state points at nothing. A REFERENCE
  dimension carries neither — a bracketed value is held by nothing.
  THE CAPTION GIVES WAY TO THAT FRAME (issue #42): a width dimensioned at
  the foot of a view has its frame where "DETAIL B (5:1)" or "SECTION
  A-A" already stands, and the sheet failed. The frame has that one
  place and a caption has a ladder, so where such a frame or datum found
  no room the sheet is composed again (`late_caption`) with the room
  under the dimension claimed before the callouts (draw.width_slots) and
  that view's caption placed after the GD&T (LATE_STANDOFFS). And a
  dimension whose ink runs through a callout's WORDS is told to the next
  composition like one its leader crosses (draw.crossed_dim_ink): an
  extension line through a bore's callout left its frame no room.
  A FRAME HANGS ONLY WHERE IT TOUCHES (issue #103): `_frame_attached`
  took a frame as its annotation's up to FRAME_ATTACH_MM (16 mm) away,
  provided no other annotation's claim lay between them, and a caption
  is not claimed as an annotation. So a symmetry frame that could not
  hang on its slot's width stepped two rungs down, sat on "SECTION A-A"
  8 mm from its dimension with no leader, and read as part of the
  caption. Beside two widths it would read as the other one's. A WIDTH's
  frame now hangs only on a rung within FRAME_TOUCH_MM (3 printed mm).
  Failing that, it stands IN LINE with its own dimension line, past one
  of the extension lines, joined by a straight leader whose arrow meets
  that extension line (draw.frame_in_line, ISO 1101's picture of a
  tolerance on a median plane). Failing that, the old rungs are kept,
  with a leader that comes in along the dimension line onto its foot
  (draw.width_leader). Any frame further off than it touches gets a
  leader, whatever its feature. A width's frame drawn beside its
  dimension is noted as `unhung` on the layout, which also asks for #42's
  late-caption drawing, and a drawing that HANGS the frame wins the tie.
  #42's own hinge is one of these: its late drawing hung the frame 8 mm
  under the dimension, on "DETAIL B (5:1)". It is drawn in line now. A
  frame that touched is the frame it always was, byte for byte. The engine records each frame it hangs
  WITHOUT a leader against the annotation it belongs to
  (ctx._hung_frames). The layout check reads the finished sheet for a
  leader leaving that frame, and reports one standing further off than
  it touches with none as `frame-unattached`.
  samples/sample_slot_frame.py draws the issue's slot.
  DATUMS: a datum triangle is SET BACK along its leader until its own ink
  clears the callout's text (issue #17): on the knee, where the leader's
  label starts, the filled triangle covered the first glyph — on a size
  callout the diameter sign, the one glyph a vendor cannot afford to read
  wrong. It stays on the leader (ISO 1101), or on the extension of the
  landing past the text (ISO 1101 5.3) when the shoulder is crowded; it
  never reaches back over the letter in its own box, and its ink is
  claimed like every other annotation's.
  A BOX READS AS THE NEAREST LABEL'S (issue #27): the triangle was on the
  right leader but the box one line below, 1.4 mm from the next callout's
  text and 4.0 mm from its own — read as printed, the sheet named the
  wrong feature as the datum. A spot is legal only when the datum's OWN
  callout is the nearest text to it (draw.datum_on_landing `mine`, which
  measures with `rect_gap` against `Layout.anno_clearance(ignore=stack)`);
  when no spot is, the sheet fails and says so, because a datum on the
  wrong feature is worse than no datum at all. And TEXT READS ALONG A
  LINE (issue #29): the check asks first which label the box sits just
  after on its OWN line, whatever the distances say, since a box on the
  line below reads as that line's — `datum-beside-wrong-callout` either
  way.
  A target naming a view edge (bottom_face / short_edge /
  long_edge) marks a SURFACE. A datum on a FEATURE OF SIZE — a bore or a
  spigot, whose datum is its AXIS — uses `"target": "<kind>_r<radius>"`
  (e.g. `bore_r12.5`, radius always in TRUE mm, in any view) and the
  triangle goes on that feature's own size annotation: the shoulder of its
  callout leader (ISO 1101 / ASME Y14.5), or in line with its diameter
  dimension line when it is dimensioned that way. No size annotation for
  that feature = the sheet fails; a datum triangle on an undimensioned
  feature is not a datum.
  TWO FEATURES OF ONE SIZE (issue #7): size alone does not name a feature
  on a tube bored the same at both ends, so a target may carry a SELECTOR
  — `bore_r35.75@tail` (the callout whose manifest `"id"` is `tail`) or
  `bore_r35.75@x280` / `@y-30` (the feature's coordinate in the view's own
  axes, written as a callout's `at` is). A target that still fits two
  annotations FAILS, at the lock (manifest.ambiguity_problem) and at
  /draw (draw.resolve_feature_anchor): attaching to whichever callout came
  last is a sheet that says something the designer did not.
  A FRAME IS ITS FEATURE'S OR IT IS NOTHING (issue #7): a stack is emitted
  only when it TOUCHES its own size annotation — directly under or over
  it, with no other annotation in the gap (draw._frame_attached) — or
  carries a leader to it. Otherwise the sheet fails with the reason; no
  frame ink is written for a failure. When a crowded callout column leaves
  no room, draw.gdt_reserve re-composes the sheet with that callout's slot
  reserved (claims of kind "slot", which only the frame and datum hung on
  it may use, released once they are placed); the datum's own last resort
  is the far end of its landing — ISO 1101 5.3's extension of the
  dimension line.
  EDGE-ON FEATURES (issue #6): a turned part drawn as a side view and a
  section never shows its spigot or bore as a CIRCLE — they are pairs of
  lines — and that is fine. The datum needs the feature's SIZE dimension,
  not a circle: when a callout carries that size (an `at`-anchored one
  still carries `circle_r`), the triangle goes on its landing. A circle is
  used only for the in-line-with-the-diameter-dimension case. When neither
  is on the sheet the failure names the view and says to add a %%c callout
  there or a view showing the feature as a circle.
  FRAMES ON A PLANE FACE: a face is drawn EDGE-ON, so a perpendicularity /
  flatness / parallelism frame attaches to that line with a leader and an
  arrowhead on it (ISO 1101 5.2). Target `face_x<coord>` / `face_y<coord>`
  (the view's own axes) or a named view edge (bottom_face / top_face /
  left_edge / right_edge). One face can be drawn as SEVERAL segments — a
  shoulder on a turned part is one short line each side of the axis — so
  draw.face_lines returns them all and place_frame_near_face takes the one
  it can reach by the shortest clear route, never routing through the
  section hatch while a clear route exists (draw.hatch_polys /
  crosses_polys; issue #7). It puts such a frame BESIDE the view, square
  to the face, so the leader is short — parking it in the annotation band
  means a leader across the view and through the callouts. A frame that
  can reach nothing in its view FAILS loudly: an unleadered frame points
  at no feature at all. /finalise checks every frame target's form and
  that each frame's datum letters are datums the sheet carries
  (manifest.gdt_problems).
  A FACE WITH GAPS IN IT (issue #102): a named edge is the view's
  BOUNDING line, and a plane is not always continuous along it. Three
  pads under a plate, two feet, a land each side of a slot all lie on it
  with nothing between them, so a datum triangle or a flatness arrow put
  wherever along that line suited the layout stood in a gap: in line
  with the faces, on no material. draw.face_stretches reads the parts of
  the line the view really DRAWS. A datum takes a spot of its ladder
  only where its triangle meets one of them. Failing every spot, each
  box slides along the face onto the nearest stretch (the shortest slide
  first), so its stem stays square. A frame's arrow is never put in a
  gap (leader_point_on_line's `on`). A frame IN LINE with such a face
  meets the near end of the nearest stretch, and its leader becomes the
  face's extension line (ISO 1101). A frame spot whose only route runs
  through the section's hatch no longer stops the search for one with a
  clear route. A continuous face is one stretch the width of the view,
  so its marks stand where they always stood, byte for byte. The layout
  check reads it back as `gdt-mark-off-feature`: a datum triangle or a
  frame's arrow whose point lies on none of the view's ink, a leader it
  hangs on (or that leader's landing extended) or a dimension line
  (layout_check.gdt_marks). samples/sample_padded_plate.py draws the
  issue's plate.
- reports/, manifests/, output/ are generated artifacts (gitignored).
- TESTS: `python3 -m unittest discover -s tests -v` (stdlib unittest, no
  venv). tests/make_fixtures.py builds throwaway FreeCAD assemblies in a
  temp dir with the real Assembly workbench; FreeCAD-dependent tests skip
  themselves when the AppImage is absent. The suite never writes to
  reports/, manifests/ or output/, so it is safe mid-project. Add tests
  with every fix.
- Python 3.12 stdlib only (no venv); pdfunite/pdfinfo/pdftoppm (poppler)
  for PDF ops; Qt 6.4.2 system-wide for the harness build.
