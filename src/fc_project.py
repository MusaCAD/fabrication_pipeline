# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""FreeCAD-side 2D view generation. Runs INSIDE headless FreeCAD.

    FABPIPE_ARGS='["<request.json>", "<out.json>"]' AppImage -c fc_project.py

Request (all geometry in real mm):
{
  "jobs": [{
    "id": "base_empty:front",
    "file": "/abs/part.FCStd",            # or "assembly": true + file
    "view_dir": [0,0,-1],                  # camera looks along this vector
    "up": [0,1,0],                         # sheet +Y
    "section": null | {                    # full section: material in front of
        "plane_point": [x,y,z],            # the plane (toward viewer) removed
        "plane_normal": [x,y,z],
        "half": null | {                   # HALF section (issue #65): the
          "point": [x,y,z],                # material comes away on the
          "normal": [x,y,z]                # +normal side of THIS plane only
        }
    }
  }]
}

Response per job: visible/hidden edge lists (segments, circles, arcs,
polylines) in 2D view coordinates, plus hatch loops for section cut faces
and per-instance 2D bbox/centroid for assemblies (balloon anchors). A
half section also reports `half_split` — its symmetry plane's point and
normal in view coordinates, which is where the sheet draws the split.
A job that had to draw a face another way — one OCC will not convert to a
B-spline (issue #96, to_view) — also reports `warnings`, one line per
solid naming its faces; a job with none carries no such key.
Read-only: documents are never saved.
"""

import json
import math
import os
import sys
import time

import FreeCAD
import Part
import TechDraw

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fc_shapes  # noqa: E402  (needs the path above)
import fc_threads  # noqa: E402
import fc_tree  # noqa: E402

EPS = 1e-6


class Step:
    """A step of a job, said as it starts and as it ends (issue #104): a
    projection that runs long was silent until the limit killed it, and
    nobody could say which part was slow. /draw reads these lines as they
    come, names the step in progress when a job runs out of time, and
    starts a job's clock again at each `begin`."""

    def __init__(self, job, what, **info):
        self.job, self.what, self.info = job, what, info

    def __enter__(self):
        progress(job=self.job, step=self.what, state="begin", **self.info)
        self.t0 = time.time()
        return self

    def __exit__(self, *exc):
        progress(job=self.job, step=self.what, state="done",
                 seconds=round(time.time() - self.t0, 2))
        return False


def progress(**rec):
    print("PROGRESS " + json.dumps(rec), flush=True)


def p(*a):
    print(*a, flush=True)


def view_basis(view_dir, up):
    d = FreeCAD.Vector(*view_dir)
    d.normalize()
    u = FreeCAD.Vector(*up)
    u = u - d * u.dot(d)
    if u.Length < EPS:
        raise ValueError("up parallel to view_dir")
    u.normalize()
    # Screen right = sight x up (d points INTO the screen). Sanity: plan view
    # d=(0,0,-1), u=(0,1,0) -> r=(1,0,0) = east, as expected.
    r = d.cross(u)
    return r, u, d


def to_view_matrix(view_dir, up):
    """World -> view: x=right, y=up, z=depth (toward viewer negative)."""
    r, u, d = view_basis(view_dir, up)
    m = FreeCAD.Matrix(r.x, r.y, r.z, 0,
                       u.x, u.y, u.z, 0,
                       -d.x, -d.y, -d.z, 0,
                       0, 0, 0, 1)
    return m


def classify_edge(e):
    """Return a serializable 2D primitive for an edge already in view space
    (z flattened). Falls back to a discretized polyline."""
    c = e.Curve
    try:
        if isinstance(c, Part.Line) or c.TypeId == "Part::GeomLineSegment":
            a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
            if (a - b).Length < EPS:
                return None
            return {"t": "seg", "a": [a.x, a.y], "b": [b.x, b.y]}
    except Exception:
        pass
    try:
        if isinstance(c, Part.Circle):
            ctr = c.Center
            if e.Closed:
                return {"t": "circle", "c": [ctr.x, ctr.y], "r": c.Radius}
            a0 = e.FirstParameter
            a1 = e.LastParameter
            # circle axis may be -Z in view space -> reverse sweep
            if c.Axis.z < 0:
                a0, a1 = -a1, -a0
            return {"t": "arc", "c": [ctr.x, ctr.y], "r": c.Radius,
                    "a0": a0, "a1": a1}
    except Exception:
        pass
    try:
        pts = e.discretize(Deflection=0.02)
        pl = [[q.x, q.y] for q in pts]
        circ = _fit_closed_circle(pl)
        if circ is not None:
            return circ
        return {"t": "poly", "pts": pl}
    except Exception:
        return None


def _fit_closed_circle(pl):
    """Recover full circles that HLR delivered as dense polylines (curve
    type is not preserved by projectEx). Kaasa least-squares fit — exact for
    points on a circle regardless of sampling — then a tight residual gate."""
    if len(pl) < 8:
        return None
    if math.hypot(pl[0][0] - pl[-1][0], pl[0][1] - pl[-1][1]) > 0.05:
        return None
    pts = pl[:-1] if pl[0] == pl[-1] else pl
    n = len(pts)
    sx = sy = sxx = syy = sxy = sxz = syz = sz = 0.0
    for x, y in pts:
        z = x * x + y * y
        sx += x; sy += y; sz += z
        sxx += x * x; syy += y * y; sxy += x * y
        sxz += x * z; syz += y * z
    # solve [sxx sxy sx; sxy syy sy; sx sy n] * [a b c] = [sxz syz sz]
    def det3(m):
        return (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
                - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
                + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
    M = [[sxx, sxy, sx], [sxy, syy, sy], [sx, sy, float(n)]]
    D = det3(M)
    if abs(D) < 1e-12:
        return None
    rhs = [sxz, syz, sz]
    def col_replaced(k):
        return [[rhs[i] if j == k else M[i][j] for j in range(3)]
                for i in range(3)]
    a = det3(col_replaced(0)) / D
    b = det3(col_replaced(1)) / D
    c = det3(col_replaced(2)) / D
    cx, cy = a / 2.0, b / 2.0
    rr = c + cx * cx + cy * cy
    if rr <= 0:
        return None
    r = math.sqrt(rr)
    if r < 0.05:
        return None
    # A real full circle spans its own diameter. A shallow chain of arcs --
    # a cast corner radius, a rounded slot end -- fits some enormous circle
    # whose centre is off the part, and a tolerance that scaled with r used
    # to wave those through: at r = 350 the gate was 3.5 mm, so a 290 mm
    # housing outline passed and drew a circle twice the size of the sheet.
    w = max(x for x, _ in pts) - min(x for x, _ in pts)
    h = max(y for _, y in pts) - min(y for _, y in pts)
    if max(w, h) < 1.6 * r:
        return None
    if max(abs(math.hypot(x - cx, y - cy) - r) for x, y in pts) > \
            min(0.01 * r + 0.01, 0.05):
        return None
    return {"t": "circle", "c": [cx, cy], "r": r}


SURFACE_KINDS = {"Part::GeomToroid": "torus", "Part::GeomCylinder": "cylinder",
                 "Part::GeomCone": "cone", "Part::GeomSphere": "sphere",
                 "Part::GeomPlane": "plane",
                 "Part::GeomSurfaceOfRevolution": "surface of revolution",
                 "Part::GeomSurfaceOfExtrusion": "surface of extrusion",
                 "Part::GeomOffsetSurface": "offset surface"}


# How far short of a whole period a rebuilt face is trimmed (radians, or
# whatever the surface's own parameter is): a whole period plus one unit in
# the last place is what OCC refuses, and 1e-12 of it on a 2 mm bend is a
# few femtometres of the article.
PERIOD_TRIM = 1e-12
# A face is its own parameter rectangle when the rectangle's area is the
# face's, to this fraction.
RECT_AREA_TOL = 1e-6


def _convert(shape, m):
    """The B-spline conversion every view has always been drawn through —
    one function, so the fallbacks below can be driven by the tests."""
    return shape.transformGeometry(m)


def _one_period(face):
    """`face` rebuilt on its own surface over its own parameter rectangle,
    with a range that runs past the surface's period trimmed back to one
    period — or None where that is not the same face.

    This is what OCC refuses (issue #96): BRepTools reports the v range
    of a pipe's torus bend as v0 .. v0 + 2pi, and where v0 starts part
    way round (3.28 on the wire it was found on) the subtraction comes out
    one unit in the last place over 2pi, which Convert_TorusToBSpline-
    Surface rejects. The face itself is fine. A face that is its whole
    rectangle — a pipe bend, a fillet, a turned band — is the rectangle
    of its own surface, so trimmed a hair short of the period it is the
    same face, and it converts. A face trimmed INSIDE its rectangle (a
    hole in it, a boolean through it) is not, and is left alone."""
    try:
        srf = face.Surface
        u0, u1, v0, v1 = face.ParameterRange
        over = False
        if srf.isUPeriodic() and u1 - u0 >= srf.UPeriod():
            u1, over = u0 + srf.UPeriod() * (1 - PERIOD_TRIM), True
        if srf.isVPeriodic() and v1 - v0 >= srf.VPeriod():
            v1, over = v0 + srf.VPeriod() * (1 - PERIOD_TRIM), True
        if not over:
            return None
        rebuilt = Part.RectangularTrimmedSurface(srf, u0, u1, v0, v1).toShape()
        if abs(rebuilt.Area - face.Area) > RECT_AREA_TOL * face.Area:
            return None
        return rebuilt
    except Exception:  # noqa: BLE001 - OCC raises its own types
        return None


def _faces_to_view(shape, m):
    """Each face of `shape` moved into the view frame on its own: the
    B-spline conversion where it works, the face rebuilt over one period
    where that is the same face (_one_period), its exact surface where
    neither is. Returns the moved faces and, for every face that was not
    simply converted, (name, kind of surface, how it was drawn, error)."""
    out, notes = [], []
    for i, f in enumerate(shape.Faces):
        try:
            out.append(_convert(f, m))
            continue
        except Exception as e:  # noqa: BLE001 - OCC raises its own types
            err = repr(e)
        name = f"Face{i + 1}"
        kind = SURFACE_KINDS.get(f.Surface.TypeId, f.Surface.TypeId)
        rebuilt = _one_period(f)
        if rebuilt is not None:
            try:
                out.append(_convert(rebuilt, m))
                notes.append((name, kind, "rebuilt", err))
                continue
            except Exception:  # noqa: BLE001
                pass
        exact = f.copy()
        exact.transformShape(m, True)
        out.append(exact)
        notes.append((name, kind, "exact", err))
    return out, notes


HOW_DRAWN = {
    "rebuilt": "its parameter range runs past a whole period, so it was "
               "rebuilt on its own surface over one period and converted",
    "exact": "drawn from its exact surface",
}


def to_view(shape, m, name="", warn=None, names=None):
    """`shape` moved into the view frame of the rotation `m`.

    transformGeometry is the path every sheet has always been drawn
    from, and it still is wherever it works: it converts every surface
    to a B-spline on the way, and what the projection makes of a
    B-spline is what the drawings have always printed. OCC cannot
    convert every face, though (issue #96): the rounded bend of a swept
    hook-up wire raised Convert_TorusToBSplineSurface even under the
    identity, and the whole view died with it.

    So where the whole shape refuses, it is taken apart — a compound
    into its children, each tried on its own (`names` gives them their
    instance paths), and a child that still refuses into its FACES: the
    faces that convert are converted, a refused face is rebuilt over one
    period where that is the same face (_one_period) and otherwise moved
    exactly — transformShape, a rigid move of the model's own surface,
    which `m` always is — and the faces are sewn back into one shell, so
    the edges they share are drawn once and the hidden-line pass sees
    one article. Not one face is left out. Every face that was not
    simply converted is reported in `warn` by name, with what was done
    to it, so the sheet's record says which part was drawn another way.

    The exact surface is the last resort and not the first: OCC's
    hidden-line pass on an exact torus whose range starts part way round
    draws the seam a second time as a whole circle, so the bend of the
    wire this was found on came out with a ring round it."""
    try:
        return _convert(shape, m)
    except Exception:  # noqa: BLE001 - OCC raises its own types
        pass
    if shape.ShapeType in ("Compound", "CompSolid"):
        kids = shape.childShapes()
        if kids:
            out = []
            for i, kid in enumerate(kids):
                # a compound of one (a boolean's result) is that one
                kname = (names[i] if names and i < len(names)
                         else name if len(kids) == 1 and name
                         else f"{name or 'shape'}[{i + 1}]")
                out.append(to_view(kid, m, kname, warn))
            return Part.makeCompound(out)
    if not shape.Faces:
        # a wire or an edge: its curves, moved exactly
        exact = shape.copy()
        exact.transformShape(m, True)
        if warn is not None:
            warn.append(f"{name or 'shape'}: its {shape.ShapeType.lower()} "
                        "could not be converted to a B-spline; drawn from "
                        "its exact curves, nothing left out")
        return exact
    faces, notes = _faces_to_view(shape, m)
    moved = Part.makeCompound(faces)
    try:
        sewn = moved.copy()
        sewn.sewShape()
        if len(sewn.Faces) == len(faces):
            moved = sewn
    except Exception:  # noqa: BLE001 - unsewn, every face still drawn
        pass
    if warn is not None:
        for how in ("rebuilt", "exact"):
            mine = [n for n in notes if n[2] == how]
            if mine:
                said = ", ".join(f"{f} ({kind})" for f, kind, _h, _e in mine)
                warn.append(f"{name or 'shape'}: {said} could not be "
                            f"converted to a B-spline ({mine[0][3]}); "
                            f"{HOW_DRAWN[how]}, nothing left out")
    return moved


def _hlr(s):
    """(visible edges, hidden edges) of a shape already in the view frame.
    projectEx returns [V, V1, VN, VO, H, H1, HN, HO]: the outline groups
    (VO/HO) carry curved-surface silhouettes that plain project() omits
    (e.g. bore tangent lines). First half visible, second half hidden."""
    try:
        groups = TechDraw.projectEx(s, FreeCAD.Vector(0, 0, 1))
    except Exception:
        groups = TechDraw.project(s, FreeCAD.Vector(0, 0, 1))
    vis, hid = [], []
    for gi, g in enumerate(groups):
        (vis if gi < len(groups) / 2 else hid).extend(g.Edges)
    return vis, hid


# how near (mm) an edge of the quiet pass must lie to an edge the full
# pass hid, all along it, to be one of the edges the full pass hid
QUIET_MATCH = 1e-3


def _on_edges(e, boxes):
    """Does edge `e` lie on the edges `boxes` lists ((bbox, edge) pairs),
    at a quarter, half and three quarters of its length?"""
    for k in (0.25, 0.5, 0.75):
        p = e.valueAt(e.FirstParameter
                      + k * (e.LastParameter - e.FirstParameter))
        v = Part.Vertex(p)
        hit = False
        for bb, h in boxes:
            if (bb.XMin - QUIET_MATCH <= p.x <= bb.XMax + QUIET_MATCH
                    and bb.YMin - QUIET_MATCH <= p.y <= bb.YMax + QUIET_MATCH
                    and h.distToShape(v)[0] <= QUIET_MATCH):
                hit = True
                break
        if not hit:
            return False
    return True


def project_shape(shape, view_dir, up, warn=None, name="", names=None,
                  quiet=None):
    """HLR-project `shape`; returns (visible, hidden) 2D primitive lists.
    A face the B-spline conversion refuses is drawn another way and
    reported in `warn` (to_view, issue #96).

    `quiet` is `shape` without the faces in the band of a thread that had
    to be drawn as modelled (issue #106, fc_threads.without_helix). Its visible lines are drawn as they are,
    but its hidden ones are taken from `quiet`: a helix's hidden edges,
    turn upon turn behind each other, printed as a solid black patch over
    whatever stood in front of it. An edge that only the helix hid is
    visible in `quiet`, and is kept hidden where it lies along an edge
    the full pass hid."""
    m = to_view_matrix(view_dir, up)
    s = to_view(shape, m, name, warn, names)
    vis_e, hid_e = _hlr(s)
    if quiet is not None:
        q_vis, q_hid = _hlr(to_view(quiet, m, name))
        boxes = [(h.BoundBox, h) for h in hid_e]
        hid_e = q_hid + [e for e in q_vis if _on_edges(e, boxes)]
    vis, hid = [], []
    for bucket, edges in ((vis, vis_e), (hid, hid_e)):
        for e in edges:
            prim = classify_edge(e)
            if prim is not None:
                bucket.append(prim)
    return vis, hid


def _half_space_box(shape, point, normal, pad=None):
    """A box covering everything of `shape` on the +normal side of the
    plane through `point`, or None when nothing of it is there.

    Built from THIS SHAPE's own corners in the plane's frame, which is
    what makes one plane cut every part an assembly's section passes
    through however far from the plane point it sits (issue #49).

    NB: assigning Shape.Placement REPLACES the shape's location (it does
    not compose with a prior translate()), so the lateral offset is baked
    into the placement base — a corner-anchored box would cut only a
    quadrant, leaving phantom tool-wall edges through the part centre."""
    n = FreeCAD.Vector(*normal)
    n.normalize()
    pt = FreeCAD.Vector(*point)
    rot = FreeCAD.Rotation(FreeCAD.Vector(0, 0, 1), n)
    inv = rot.inverted()
    bb = shape.BoundBox
    local = [inv.multVec(FreeCAD.Vector(x, y, z) - pt)
             for x in (bb.XMin, bb.XMax)
             for y in (bb.YMin, bb.YMax)
             for z in (bb.ZMin, bb.ZMax)]
    if pad is None:
        pad = max(1.0, 0.01 * max(bb.XLength, bb.YLength, bb.ZLength, 1.0))
    x0 = min(q.x for q in local) - pad
    x1 = max(q.x for q in local) + pad
    y0 = min(q.y for q in local) - pad
    y1 = max(q.y for q in local) + pad
    h = max(q.z for q in local) + pad
    if h <= 0.0:
        return None                       # none of it is on that side
    box = Part.makeBox(x1 - x0, y1 - y0, h)
    base = pt + rot.multVec(FreeCAD.Vector(x0, y0, 0.0))
    box.Placement = FreeCAD.Placement(base, rot)
    return box


def section_cut(shape, plane_point, plane_normal, half=None):
    """Remove the material of `shape` on the +normal side of the plane
    (the side toward the viewer) with a half-space slab.

    The slab is sized and placed from THIS SHAPE's own bounding box, in the
    plane's own frame: laterally it spans the shape with margin, and along
    the normal it runs from the plane up past the shape's far corner. That
    matters for an ASSEMBLY, which is cut part by part (issue #49): the
    slab used to be centred laterally on the PLANE POINT with a size taken
    from the part's own extent, so a part farther from that point than its
    own size was MISSED ENTIRELY and kept 100% of its material — the
    section then drew it solid, in front of everything behind it, with the
    hatch painted over it, because section_loops' own slice() does not care
    where the cutting box went. A disc 60 mm off the plane point hid the
    rod running through it; a plug hid the screw in its tapped hole, which
    is the symptom issue #49 was filed for. A part with nothing in front of
    the plane is returned untouched, which is the same solid the cut would
    have left and one boolean less.

    NB: assigning Shape.Placement REPLACES the shape's location (it does
    not compose with a prior translate()), so the lateral offset must be
    baked into the placement base — a corner-anchored box would cut only a
    quadrant, leaving phantom tool-wall edges through the part center."""
    box = _half_space_box(shape, plane_point, plane_normal)
    if box is None:
        return shape                      # none of it is in front of the cut
    if half:
        # A HALF SECTION (issue #65): the material in front of the plane
        # comes away on ONE side of the symmetry plane only, so the same
        # view shows the inside on that side and the outside on the
        # other. The removal box is intersected with the half space that
        # is cut; nothing of this shape on the cut side means nothing to
        # remove, and the shape is returned whole.
        keep = _half_space_box(shape, half["point"], half["normal"])
        if keep is None:
            return shape
        box = box.common(keep)
        if not box.Solids:
            return shape
    return shape.cut(box)


def _point_in_loop(pt, loop):
    """Even-odd ray-crossing test."""
    x, y = pt
    inside = False
    j = len(loop) - 1
    for i in range(len(loop)):
        xi, yi = loop[i]
        xj, yj = loop[j]
        if (yi > y) != (yj > y) and \
                x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _loop_area(loop):
    a = 0.0
    for i in range(len(loop)):
        x0, y0 = loop[i - 1]
        x1, y1 = loop[i]
        a += x0 * y1 - x1 * y0
    return abs(a) / 2.0


def _clip_half(loop, point, normal):
    """Sutherland-Hodgman: the part of `loop` on the +normal side of the
    2D line through `point`. [] when none of it is."""
    out = []
    n = len(loop)
    for i in range(n):
        a, b = loop[i - 1], loop[i]
        da = (a[0] - point[0]) * normal[0] + (a[1] - point[1]) * normal[1]
        db = (b[0] - point[0]) * normal[0] + (b[1] - point[1]) * normal[1]
        if da >= 0.0:
            out.append(list(a))
        if (da > 0.0) != (db > 0.0) and abs(da - db) > 1e-12:
            t = da / (da - db)
            out.append([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])
    return out


def half_in_view(half, view_dir, up):
    """A half section's symmetry plane as the VIEW sees it (issue #65):
    its point and its normal in view coordinates, where the plane is a
    straight line. The sheet draws the split line along it, and the cut
    faces are clipped to the +normal side."""
    m = to_view_matrix(view_dir, up)          # a pure rotation
    q = m.multiply(FreeCAD.Vector(*half["point"]))
    hv = FreeCAD.Vector(*half["normal"])
    hv.normalize()
    w = m.multiply(hv)
    return {"point": [round(q.x, 6), round(q.y, 6)],
            "normal": [round(w.x, 6), round(w.y, 6)]}


def section_loops(shape, plane_point, plane_normal, view_dir, up, half=None,
                  warn=None, name=""):
    """Material cross-section of the ORIGINAL solid at the cutting plane via
    Shape.slice(): closed wires -> view coords -> nested (outer, holes)
    groups by even-odd containment depth.

    `half` is a HALF SECTION's symmetry plane (issue #65): the solid is
    cut on one side of it only, so the cut faces — and therefore the
    hatch — exist on that side only. The slice is taken on the whole
    solid, as it always is, and each loop is clipped to the half here, in
    the view's own coordinates where the plane is a straight line."""
    n = FreeCAD.Vector(*plane_normal)
    n.normalize()
    pt = FreeCAD.Vector(*plane_point)
    m = to_view_matrix(view_dir, up)
    hp = hn = None
    if half:
        hv = half_in_view(half, view_dir, up)
        hp, hn = hv["point"], hv["normal"]
    loops = []
    for w in shape.slice(n, pt.dot(n)):
        tw = to_view(w, m, name, warn)   # returns a generic Shape
        wire = tw.Wires[0] if tw.Wires else None
        if wire is None:
            continue
        pts = wire.discretize(Deflection=0.02)
        loop = [[q.x, q.y] for q in pts]
        if len(loop) >= 3 and _loop_area(loop) > 1e-3:
            loops.append(loop)
    # containment depth: even = outer boundary, odd = hole
    depth = []
    for i, lp in enumerate(loops):
        d = sum(1 for k, other in enumerate(loops)
                if k != i and _point_in_loop(lp[0], other))
        depth.append(d)
    groups = []
    for i, lp in enumerate(loops):
        if depth[i] % 2 == 0:
            groups.append({"outer": lp, "holes": [], "_area": _loop_area(lp),
                           "_idx": i})
    for i, lp in enumerate(loops):
        if depth[i] % 2 == 1:
            containing = [g for g in groups
                          if _point_in_loop(lp[0], loops[g["_idx"]])]
            if containing:
                min(containing, key=lambda g: g["_area"])["holes"].append(lp)
    for g in groups:
        g.pop("_area")
        g.pop("_idx")
    if hn is not None:
        # clipped AFTER the nesting, not before: a clipped loop's first
        # vertex can lie ON the split, where point-in-loop is a coin toss.
        # (A \ B) n H == (A n H) \ (B n H), so the region is the same one.
        groups = _clip_groups(groups, hp, hn)
    return groups


def _clip_groups(groups, point, normal):
    """Each cut-face group kept on the +normal side of the split."""
    out = []
    for g in groups:
        outer = _clip_half(g["outer"], point, normal)
        if len(outer) < 3 or _loop_area(outer) <= 1e-3:
            continue                       # none of this area is cut
        holes = []
        for h in g["holes"]:
            ch = _clip_half(h, point, normal)
            if len(ch) >= 3 and _loop_area(ch) > 1e-3:
                holes.append(ch)
        out.append(dict(g, outer=outer, holes=holes))
    return out


def bounds_of(prims):
    mn = [1e300, 1e300]
    mx = [-1e300, -1e300]

    def upd(x, y):
        mn[0] = min(mn[0], x); mn[1] = min(mn[1], y)
        mx[0] = max(mx[0], x); mx[1] = max(mx[1], y)

    for pr in prims:
        if pr["t"] == "seg":
            upd(*pr["a"]); upd(*pr["b"])
        elif pr["t"] in ("circle", "arc"):
            upd(pr["c"][0] - pr["r"], pr["c"][1] - pr["r"])
            upd(pr["c"][0] + pr["r"], pr["c"][1] + pr["r"])
        elif pr["t"] == "poly":
            for q in pr["pts"]:
                upd(*q)
    return mn, mx


# a part file's solid with its threads drawn as their blank (issue #104),
# made once per file however many instances use it: (blank or None, notes,
# problem), keyed by (file, feature)
_BLANKS = {}


def blanked(sh, key, job_id, path, warn):
    """`sh` with every modelled thread drawn as its blank (fc_threads),
    placed where `sh` is. The blank is made once per part file, in the
    part's own frame, and each instance is the blank moved to its own
    place. A thread found but not blanked is drawn as modelled and said in
    the job's warnings, naming the instance."""
    base = sh.copy()
    base.Placement = FreeCAD.Placement()
    bb = base.BoundBox
    # the instance's geometry in its own frame is part of the key: two
    # instances share a blank only when the solid really is the same
    key = (key, tuple(round(v, 6) for v in (bb.XMin, bb.YMin, bb.ZMin,
                                            bb.XMax, bb.YMax, bb.ZMax)),
           len(base.Faces))
    if key not in _BLANKS:
        with Step(job_id, "thread blank", instance=path,
                  faces=len(base.Faces)):
            kept = []
            b, notes, problem = fc_threads.blank(base, kept)
        _BLANKS[key] = (None if b is base else b, notes, problem, kept)
    b, notes, problem, kept = _BLANKS[key]
    if problem:
        warn.append(f"{path}: {problem}; projected as modelled, its helix "
                    "left out of the hidden lines")
    if b is None:
        # what is drawn as modelled, where this instance has it
        return sh, [], [fc_threads.moved(t, sh.Placement) for t in kept]
    out = b.copy()
    out.Placement = sh.Placement
    return out, notes, [fc_threads.moved(t, sh.Placement) for t in kept]


def load_shape(job, warn=None, notes=None, modelled=None):
    doc = FreeCAD.openDocument(job["file"])
    if job.get("assembly"):
        # per-target thread-blank overrides, keyed by the part file
        blanks = job.get("link_features") or {}
        shapes, inst = [], []
        # the REAL parts, through every sub-assembly, each already placed in
        # top-assembly coordinates (fc_tree). A flat scan of App::Links
        # would take an AssemblyLink's mirror links at their placement
        # INSIDE the sub-assembly and miss the AssemblyLink itself, drawing
        # a nested assembly's parts at the wrong place (issue #3).
        for node in fc_tree.leaves(fc_tree.walk(doc)):
            if node.get("broken"):
                continue
            sh = node.get("_shape")
            tgt = node.get("target_file")
            feat = blanks.get(tgt)
            if feat:
                part_doc = FreeCAD.getDocument(node["_document"]) \
                    if node.get("_document") else None
                src = next((o for o in (part_doc.Objects if part_doc else [])
                            if o.Name == feat or o.Label == feat), None)
                if src is None or src.Shape.isNull():
                    raise ValueError(f"no feature {feat!r} in {tgt}")
                sh = src.Shape.copy()
                plc = node.get("_placement")
                if plc is not None:
                    sh.Placement = plc.multiply(sh.Placement)
            elif sh is not None and not sh.isNull() \
                    and job.get("thread_blanks", True):
                # a modelled helix is a scribble on paper and the slowest
                # thing a projection meets: an assembly draws a fastener
                # by its blank (ISO 6410-3), as a part sheet draws its own
                # thread blank through `project_feature`
                sh, said, kept = blanked(sh, (tgt or node["path"],
                                              node.get("_object")),
                                         job.get("id"), node["path"],
                                         warn if warn is not None else [])
                if modelled is not None:
                    modelled += kept
                if notes is not None:
                    notes += [f"{node['path']}: {n} drawn as its blank"
                              for n in said]
            if sh is not None and not sh.isNull():
                shapes.append(sh)
                inst.append((node["path"], node["label"], sh))
        comp = Part.makeCompound([s for s in shapes])
        return comp, inst
    feat = job.get("project_feature")
    if feat:
        # Draw an EARLIER feature than the body tip. Modelled threads are the
        # reason this exists: the solid must carry the real helix, but a
        # projected 60-turn helix is a scribble — drawings show the thread
        # blank plus the ISO 6410 convention lines instead.
        for obj in doc.Objects:
            if obj.Name == feat or obj.Label == feat:
                if obj.Shape.isNull():
                    raise ValueError(f"project_feature {feat} has no shape")
                return obj.Shape, None
        raise ValueError(f"no feature {feat!r} in " + job["file"])
    want = job.get("project_object")
    if want:
        # the flat pattern is a separate solid in the same document, so the
        # developed view is an ordinary projection of a named object
        for obj in doc.Objects:
            if obj.Name == want or obj.Label == want:
                if obj.Shape.isNull():
                    raise ValueError(f"project_object {want} has no shape")
                return obj.Shape, None
        raise ValueError(f"no object {want!r} in " + job["file"])
    tip, _flat = fc_shapes.tips(doc)
    if tip is None:
        raise ValueError("no solid body in " + job["file"])
    return tip.Shape, None


def heaviest(instances, n=3):
    """The instances with the most faces, which is where a projection's
    time goes: named when a job begins, so a run that is cut off can say
    what it was busy with."""
    sized = sorted(((len(sh.Faces), name) for name, _l, sh in instances),
                   reverse=True)
    return [f"{name} ({k} faces)" for k, name in sized[:n]]


def run_job(job):
    jid = job["id"]
    # what had to be drawn another way (issue #96), said once per job
    warn = []
    notes = []
    # threads drawn as modelled, placed: their helix stays out of the
    # hidden lines (issue #106)
    modelled = []
    with Step(jid, "load"):
        shape, instances = load_shape(job, warn, notes, modelled)
    faces = len(shape.Faces)
    progress(job=jid, state="loaded", faces=faces,
             instances=len(instances) if instances else 0,
             heaviest=heaviest(instances) if instances else [])
    view_dir = job["view_dir"]
    up = job["up"]
    out = {"id": jid}
    # a part sheet's solid is named by its file, an assembly's by the
    # instance path of each part in the compound
    pname = os.path.basename(job.get("file") or "") or "shape"
    names = [i[0] for i in instances] if instances else None
    sec = job.get("section")
    target = shape
    cut_by_instance = {}
    if sec and instances:
        # An ASSEMBLY section is cut part by part, not as one solid, for two
        # reasons (ISO 128-50): each part's cut area has to be hatched on its
        # own so neighbours can be told apart, and a shaft, screw, nut, pin
        # or O-ring is NOT sectioned along its length — it is drawn whole in
        # the middle of the cut. `section_exempt` lists those instances.
        exempt = set(job.get("section_exempt") or [])
        pieces, groups = [], []
        for name, label, sh in instances:
            if name in exempt:
                pieces.append(sh)
                cut_by_instance[name] = sh
                continue
            with Step(jid, "cut", instance=name, faces=len(sh.Faces)):
                piece = section_cut(sh, sec["plane_point"],
                                    sec["plane_normal"], sec.get("half"))
                pieces.append(piece)
                cut_by_instance[name] = piece
                for g in section_loops(sh, sec["plane_point"],
                                       sec["plane_normal"], view_dir, up,
                                       sec.get("half"), warn, name):
                    g["instance"] = name
                    g["label"] = label
                    groups.append(g)
        target = Part.makeCompound(pieces)
        out["hatch_groups"] = groups
    elif sec:
        target = section_cut(shape, sec["plane_point"], sec["plane_normal"],
                             sec.get("half"))
        out["hatch_groups"] = section_loops(
            shape, sec["plane_point"], sec["plane_normal"], view_dir, up,
            sec.get("half"), warn, pname)
    quiet = fc_threads.without_helix(target, modelled) if modelled \
        else None
    with Step(jid, "view", faces=len(target.Faces)):
        vis, hid = project_shape(target, view_dir, up, warn, pname, names,
                                 quiet)
    out["visible"] = vis
    out["hidden"] = hid
    out["bounds"] = bounds_of(vis)
    if sec and sec.get("half"):
        # where the sheet draws the split between the cut half and the
        # outside half (issue #65)
        out["half_split"] = half_in_view(sec["half"], view_dir, up)
    if instances is not None:
        m = to_view_matrix(view_dir, up)
        anchors = []
        for name, label, sh in instances:
            # in a section view a balloon must land on what is actually
            # drawn, so the anchor follows the CUT piece
            sh = cut_by_instance.get(name, sh)
            bb = to_view(sh, m, name, warn).BoundBox
            # the instance projected ALONE: lets the sheet decide which of
            # the assembly's visible edges belong to this part only, so a
            # balloon can land on an edge that is unambiguously its own
            with Step(jid, "instance", instance=name, faces=len(sh.Faces)):
                ivis, _ = project_shape(sh, view_dir, up, warn, name)
            anchors.append({"name": name, "label": label,
                            "center": [round((bb.XMin + bb.XMax) / 2, 6),
                                       round((bb.YMin + bb.YMax) / 2, 6)],
                            "bbox": [round(bb.XMin, 6), round(bb.YMin, 6),
                                     round(bb.XMax, 6), round(bb.YMax, 6)],
                            "edges": ivis})
        out["instances"] = anchors
    if warn:
        # one line per solid however many passes met it (the view, the
        # instance alone, its anchor box)
        out["warnings"] = [f"{job['id']}: {w}" for w in dict.fromkeys(warn)]
    if notes:
        # what was drawn by convention rather than as modelled: a thread
        # as its blank (issue #104). Not a fault; recorded so the sheet's
        # record says so. Absent where there is none.
        out["notes"] = [f"{jid}: {n}" for n in dict.fromkeys(notes)]
    return out


def documents():
    """Every document open in this run, as (path, size, mtime): what a
    finished job may have read, which /draw checks before it reuses the
    job's result in a later run (issue #104). A superset, since the
    documents earlier jobs opened stay open — never too few."""
    out = []
    for d in FreeCAD.listDocuments().values():
        fn = getattr(d, "FileName", "")
        if fn and os.path.exists(fn):
            st = os.stat(fn)
            out.append([fn, st.st_size, st.st_mtime_ns])
    return sorted(out)


def main():
    req_path, out_path = json.loads(os.environ["FABPIPE_ARGS"])
    with open(req_path) as f:
        req = json.load(f)
    results = []
    # each job as it finishes, one line apiece: when /draw has to stop a
    # run that has gone past its limit, the jobs already done are kept
    # (issue #104)
    done_path = out_path + ".done"
    for job in req["jobs"]:
        progress(job=job["id"], state="job")
        try:
            res = run_job(job)
        except Exception as e:  # report per-job, keep going
            res = {"id": job["id"], "error": repr(e)}
        results.append(res)
        if "error" not in res:
            with open(done_path, "a") as f:
                f.write(json.dumps({"result": res,
                                    "documents": documents()}) + "\n")
    with open(out_path, "w") as f:
        json.dump({"jobs": results}, f)
    p("PROJECTION_WRITTEN", out_path)


# FreeCAD's `-c` executes this file as a module named after the file, not as
# __main__, so a __main__ guard would never fire. The harness always sets
# FABPIPE_ARGS; its absence means we are being imported (by the tests), as
# fc_analyse.py has always allowed.
if "FABPIPE_ARGS" in os.environ:
    main()
    sys.stdout.flush()
    os._exit(0)
