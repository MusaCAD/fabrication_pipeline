# SPDX-License-Identifier: LGPL-3.0-or-later
# Copyright (C) 2026 Pranay Kiran
"""A modelled thread drawn as its BLANK. Runs INSIDE headless FreeCAD.

A screw from a fastener library, a supplier's stud or a tapped insert often
carries its REAL helix: on an M3 screw that is some 150 B-spline faces
where the plain screw has 19, and the hidden-line pass takes about a
hundred times as long over them (issue #104) — four such screws were 47 s,
and an assembly with a handful of them and a few detailed supplier models
never finished. It is not what a drawing shows either: ISO 6410 draws a
thread by convention, and an assembly drawing draws a fastener by its
simplified representation (ISO 6410-3), which is its blank — the outline
at the major diameter of an external thread, at the minor diameter of an
internal one. A projected helix is a scribble, which is why a part sheet
has always projected its thread blank (`project_feature`).

So an assembly's instances are looked over here before they are
projected. A THREAD is found by its geometry, not by who made it: faces
that are not planes, cylinders, cones, spheres or tori, lying in a thin
annulus about an axis the solid's own cylinders or cones share
(THREAD_DEPTH_FRAC of its outer radius at most), going all the way round
and running along it for more than twice their own depth. Faces that look
AWAY from the axis, with material inside the band, make it an EXTERNAL
thread; faces that look towards it, with material outside, an INTERNAL
one; anything else (a coil spring, a swept cable, whose faces look every
way) is neither and is left alone. The grooves are then
filled: an external thread with a cylinder at its crest, an internal one
with a tube from its crest into the material — cut back by any chamfer or
countersink cone on the same axis, so a chamfered tip keeps its chamfer —
and fused on. What comes out is checked (a valid single solid, nothing of
the helix left in the band); if it is not, the solid is drawn as modelled
and the reason is said, since a slow drawing is better than a wrong one.
"""

import math

import FreeCAD
import Part

V = FreeCAD.Vector

ANALYTIC = {"Part::GeomPlane", "Part::GeomCylinder", "Part::GeomCone",
            "Part::GeomSphere", "Part::GeomToroid"}
# the deepest band, as a fraction of its outer radius, still read as a
# thread: an ISO metric coarse thread is 0.61 P deep, which is under 0.3 of
# its radius from M1 up; a fine pitch is shallower
THREAD_DEPTH_FRAC = 0.4
# a thread may be ONE face: a fastener library cuts each turn into faces
# of its own, while a helix swept in one go (PartDesign's, Part's
# makePipeShell) gives one face a flank, all the way along
THREAD_MIN_FACES = 1
# and the band must run along its axis for more than this many depths
THREAD_MIN_SPAN_DEPTHS = 2.0
EDGE_SAMPLES = 12
# a long edge — a helix of many turns — is sampled more finely, or its
# points alias round the axis and miss whole sectors of it
EDGE_SAMPLES_MAX = 400
TOL = 1e-6


def _edge_points(face):
    out = []
    size = max(face.BoundBox.DiagonalLength, TOL)
    for e in face.Edges:
        n = int(min(EDGE_SAMPLES_MAX,
                    max(EDGE_SAMPLES, 20.0 * e.Length / size)))
        try:
            out += e.discretize(n)
        except Exception:
            out += [v.Point for v in e.Vertexes]
    return out


def _axes(solid):
    """The distinct axes of the solid's own cylinders and cones."""
    axes = []
    for f in solid.Faces:
        s = f.Surface
        if s.TypeId == "Part::GeomCylinder":
            c = V(s.Center)
        elif s.TypeId == "Part::GeomCone":
            c = V(s.Apex)
        else:
            continue
        d = V(s.Axis)
        if d.Length < TOL:
            continue
        d.normalize()
        if not any(_coaxial(c, d, a) for a in axes):
            axes.append((c, d))
    return axes


def _coaxial(c, d, axis, tol=1e-5):
    c0, d0 = axis
    if abs(abs(d.dot(d0)) - 1.0) > tol:
        return False
    w = c - c0
    return (w - d0 * w.dot(d0)).Length < tol * max(1.0, w.Length)


def _rz(p, axis):
    c, d = axis
    w = p - c
    z = w.dot(d)
    radial = w - d * z
    return z, radial.Length, radial


def _octant(radial, axis):
    _c, d = axis
    ref = V(1, 0, 0) if abs(d.x) < 0.9 else V(0, 1, 0)
    e1 = d.cross(ref)
    e1.normalize()
    e2 = d.cross(e1)
    a = math.atan2(radial.dot(e2), radial.dot(e1))
    return int(((a + math.pi) / (2 * math.pi)) * 8) % 8


def _perp(d):
    ref = V(1, 0, 0) if abs(d.x) < 0.9 else V(0, 1, 0)
    e1 = d.cross(ref)
    e1.normalize()
    return e1, d.cross(e1)


def _material_at(solid, axis, r, z):
    """Is there material at radius r, height z (one point: the classifier
    on a solid with a helix in it costs half a second a call)?"""
    c, d = axis
    e1, e2 = _perp(d)
    a = 0.3
    p = c + d * z + (e1 * math.cos(a) + e2 * math.sin(a)) * r
    return solid.isInside(p, TOL, True)


def _facing(faces, axis):
    """Which way the band's faces look, on average: +1 is away from the
    axis (the material is inside them — an external thread), -1 towards
    it (an internal one). Each face is read where an edge of its own
    lies, since a trimmed face's parameter box can reach past it."""
    total = 0.0
    weight = 0.0
    for f in faces:
        for e in f.Edges:
            try:
                p = e.valueAt((e.FirstParameter + e.LastParameter) / 2)
                u, v = f.Surface.parameter(p)
                n = f.normalAt(u, v)
            except Exception:
                continue
            _z, r, radial = _rz(p, axis)
            if r < TOL:
                continue
            w = f.Area
            total += w * n.dot(radial) / r
            weight += w
    return total / weight if weight else 0.0


def _snap(solid, axis, r, near):
    """The radius of the solid's own cylinder on this axis nearest `r`,
    within `near` (a thread's CREST, modelled as a cylinder), else r: the
    fill must lie exactly on it, or the crest is left in strips."""
    best = r
    for f in solid.Faces:
        s = f.Surface
        if s.TypeId != "Part::GeomCylinder":
            continue
        d = V(s.Axis)
        d.normalize()
        if _coaxial(V(s.Center), d, axis) and abs(s.Radius - r) <= near \
                and abs(s.Radius - r) < abs(best - r) + (best == r) * near:
            best = s.Radius
    return best


# how strongly the band must face one way to be read as a thread
FACING_MIN = 0.2


def find_threads(solid):
    """Each thread of `solid`: {axis, kind, r_lo, r_hi, z0, z1, faces}.
    `kind` is "external" or "internal"; radii and heights are in the axis
    frame (z along the axis from its point)."""
    free = [f for f in solid.Faces if f.Surface.TypeId not in ANALYTIC]
    if len(free) < THREAD_MIN_FACES:
        return []
    pts = [(f, _edge_points(f)) for f in free]
    found, claimed = [], set()
    for axis in _axes(solid):
        cands = []
        for i, (f, ps) in enumerate(pts):
            if i in claimed or not ps:
                continue
            vals = [_rz(p, axis) for p in ps]
            r = [v[1] for v in vals]
            lo, hi = min(r), max(r)
            if lo > TOL and hi - lo <= THREAD_DEPTH_FRAC * hi:
                cands.append((i, lo, hi, vals))
        # one band per thread: faces whose radii overlap, and that follow
        # each other along the axis — two threads either side of a collar
        # are two threads
        cands.sort(key=lambda c: c[1])
        bands = []
        for c in cands:
            if bands and c[1] <= bands[-1]["hi"] + TOL:
                bands[-1]["hi"] = max(bands[-1]["hi"], c[2])
                bands[-1]["members"].append(c)
            else:
                bands.append({"lo": c[1], "hi": c[2], "members": [c]})
        groups = []
        for band in bands:
            gap = band["hi"] - band["lo"]
            run = None
            for c in sorted(band["members"],
                            key=lambda c: min(v[0] for v in c[3])):
                zlo = min(v[0] for v in c[3])
                zhi = max(v[0] for v in c[3])
                if run is not None and zlo <= run["zhi"] + gap:
                    run["members"].append(c)
                    run["zhi"] = max(run["zhi"], zhi)
                    run["lo"] = min(run["lo"], c[1])
                    run["hi"] = max(run["hi"], c[2])
                else:
                    run = {"lo": c[1], "hi": c[2], "zhi": zhi,
                           "members": [c]}
                    groups.append(run)
        for g in groups:
            ms = g["members"]
            if len(ms) < THREAD_MIN_FACES:
                continue
            depth = g["hi"] - g["lo"]
            if depth > THREAD_DEPTH_FRAC * g["hi"]:
                continue
            zs = [v[0] for m in ms for v in m[3]]
            z0, z1 = min(zs), max(zs)
            if z1 - z0 <= THREAD_MIN_SPAN_DEPTHS * depth:
                continue
            octs = {_octant(v[2], axis) for m in ms for v in m[3]
                    if v[1] > TOL}
            if len(octs) < 8:
                continue
            faces = [pts[m[0]][0] for m in ms]
            facing = _facing(faces, axis)
            zm = (z0 + z1) / 2
            lo, hi = g["lo"], g["hi"]
            if facing >= FACING_MIN and lo - 0.1 * depth > TOL \
                    and _material_at(solid, axis, lo - 0.1 * depth, zm):
                kind = "external"
                hi = _snap(solid, axis, hi, 0.05 * depth)
            elif facing <= -FACING_MIN \
                    and _material_at(solid, axis, hi + 0.1 * depth, zm):
                kind = "internal"
                lo = _snap(solid, axis, lo, 0.05 * depth)
            else:
                continue
            found.append({"axis": axis, "kind": kind, "r_lo": lo,
                          "r_hi": hi, "z0": z0, "z1": z1, "faces": faces})
            claimed.update(m[0] for m in ms)
    return found


def _rev(axis, za, zb, ra, rb):
    """The solid of revolution from the axis out to a radius running
    linearly from ra at za to rb at zb."""
    c, d = axis
    h = zb - za
    p0 = c + d * za
    if abs(ra - rb) < TOL:
        return Part.makeCylinder(ra, h, p0, d)
    return Part.makeCone(max(ra, 0.0), max(rb, 0.0), h, p0, d)


def _cones(solid, t):
    """The solid's cones on the thread's axis that reach into its band —
    a chamfer at a screw's tip, a countersink at a hole's mouth — each as
    (z_a, z_b, surface)."""
    out = []
    axis = t["axis"]
    depth = t["r_hi"] - t["r_lo"]
    for f in solid.Faces:
        s = f.Surface
        if s.TypeId != "Part::GeomCone":
            continue
        d = V(s.Axis)
        d.normalize()
        if not _coaxial(V(s.Apex), d, axis):
            continue
        vals = [_rz(p, axis) for p in _edge_points(f)]
        z = [v[0] for v in vals]
        r = [v[1] for v in vals]
        za, zb = min(z), max(z)
        if zb - za < TOL or zb < t["z0"] - depth or za > t["z1"] + depth:
            continue
        if max(r) < t["r_lo"] - TOL or min(r) > t["r_hi"] + TOL:
            continue
        # the radius off the cone's OWN surface, not a fit: the fill must
        # lie exactly on it, or the chamfer is left in pieces
        out.append((za, zb, s))
    return out


def _frustum(s, axis, za, zb):
    """The solid inside cone surface `s` between heights za and zb of the
    thread's axis, built ON THAT SURFACE: a cone made afresh from its
    radii is the same cone to the eye and a different one to the fuse,
    which then leaves the chamfer in pieces with an edge drawn between
    each."""
    c, d = axis
    ax = V(s.Axis)
    ax.normalize()
    vs = []
    for z in (za, zb):
        h = (c + d * z - V(s.Center)).dot(ax)
        vs.append(h / math.cos(s.SemiAngle))
    face = s.toShape(0.0, 2 * math.pi, min(vs), max(vs))
    caps = [Part.Face(Part.Wire([e])) for e in face.Edges
            if e.isClosed() and isinstance(e.Curve, Part.Circle)]
    shell = Part.Shell([face] + caps)
    # the caps' own normals are whatever their circles give them: sewing
    # makes the shell's faces agree, which an unsewn one does not
    shell.sewShape()
    solid = Part.Solid(shell)
    if not solid.isValid() or solid.Volume <= 0:
        raise ValueError("no solid could be made of the cone")
    return solid


def _same_cone(s1, s2, axis):
    """One cone surface in two faces' records (a chamfer the thread split
    in two keeps a surface each)."""
    if abs(s1.SemiAngle - s2.SemiAngle) > 1e-9:
        return False
    a1, a2 = V(s1.Axis), V(s2.Axis)
    a1.normalize()
    a2.normalize()
    if a1.dot(a2) < 0:
        return False
    z = 0.0
    r1, r2 = _cone_r(s1, axis, z), _cone_r(s2, axis, z)
    return abs(r1 - r2) <= 1e-7 * max(1.0, abs(r1))


def _cone_r(s, axis, z):
    """The radius of cone surface `s` at height z of the thread's axis."""
    c, d = axis
    ax = V(s.Axis)
    ax.normalize()
    h = (c + d * z - V(s.Center)).dot(ax)
    return s.Radius + h * math.tan(s.SemiAngle)


def _zones(solid, t):
    """The thread's cone zones, one per cone SURFACE: (z_a, z_b, surface,
    largest radius)."""
    zones = []
    for za, zb, cone in _cones(solid, t):
        for i, (ya, yb, other, _rm) in enumerate(zones):
            if _same_cone(cone, other, t["axis"]):
                za, zb = min(za, ya), max(zb, yb)
                zones[i] = (za, zb, other, 0.0)
                break
        else:
            zones.append((za, zb, cone, 0.0))
    return [(za, zb, cone, max(abs(_cone_r(cone, t["axis"], za)),
                               abs(_cone_r(cone, t["axis"], zb))))
            for za, zb, cone, _rm in zones]


def _stretches(z0, z1, zones):
    """What of [z0, z1] no cone zone covers."""
    out, cur = [], z0
    for za, zb, _c, _r in sorted(zones, key=lambda z: z[0]):
        if za > cur + TOL:
            out.append((cur, min(za, z1)))
        cur = max(cur, zb)
    if z1 > cur + TOL:
        out.append((cur, z1))
    return [(a, b) for a, b in out if b - a > TOL]


def _ring(axis, za, zb, r_in, r_out):
    return _rev(axis, za, zb, r_out, r_out).cut(
        _rev(axis, za, zb, r_in, r_in))


def blank_thread(solid, t):
    """`solid` with thread `t` drawn as its blank.

    The band is CUT OUT over the thread's length — a ring from just inside
    the root (in the core of an external thread, in the air of an
    internal one) to past the crest (in air, or in the material) — and
    the blank put back: a cylinder at an external thread's crest, a tube
    from an internal thread's crest into the material, each cut back by
    any chamfer or countersink cone the band reaches, built on that
    cone's own surface. Filling the grooves in place would leave the
    fill's surface lying exactly on the crests and their helical edges,
    which OCC fuses badly on some helices (the result lost material),
    and would leave a chamfer in pieces; nothing is coincident here but
    the blank with the plain cylinder it continues. What the ring took
    that the blank does not put back is measured, and a thread whose ring
    would take something else of the part with it — a flange, a cross
    hole's surroundings — is refused, so the part is drawn as modelled."""
    axis = t["axis"]
    lo, hi, z0, z1 = t["r_lo"], t["r_hi"], t["z0"], t["z1"]
    depth = hi - lo
    ext = t["kind"] == "external"
    zones = _zones(solid, t)
    za0 = min([z0] + [z[0] for z in zones])
    zb1 = max([z1] + [z[1] for z in zones])
    rmax = max([hi] + [z[3] for z in zones])
    if ext:
        ring = _ring(axis, za0, zb1, lo - 0.1 * depth, rmax + depth)
        outer = None
    else:
        outer = rmax + 0.1 * depth
        ring = _ring(axis, za0, zb1, lo - 0.1 * depth, outer)
    back = []
    for a, b in _stretches(za0, zb1, zones):
        back.append(_rev(axis, a, b, hi, hi) if ext
                    else _ring(axis, a, b, lo, outer + 0.05 * depth))
    for za, zb, cone, rm in zones:
        frustum = _frustum(cone, axis, za, zb)
        if ext:
            # outside a chamfer is air: the blank keeps the chamfer
            back.append(frustum if rm <= hi + TOL else
                        frustum.common(_rev(axis, za, zb, hi, hi)))
        else:
            # inside a countersink is air: the blank keeps the countersink
            back.append(_ring(axis, za, zb, lo, outer + 0.05 * depth)
                        .cut(frustum))
    foreign = _foreign(solid, t, za0, zb1, lo - 0.1 * depth,
                       rmax + depth if ext else outer)
    if foreign:
        raise ValueError(f"something else of the part lies in the thread's "
                         f"band ({foreign}), which a blank would fill")
    blank_part = back[0] if len(back) == 1 else back[0].fuse(back[1:])
    lost = solid.common(ring).cut(blank_part).Volume
    if lost > 1e-6 * max(1.0, ring.Volume):
        raise ValueError(f"cutting the band out would take {lost:.4f} mm3 "
                         "of the part with it")
    return solid.cut(ring).fuse(blank_part)


def _foreign(solid, t, za, zb, r_in, r_out, every=False, own=()):
    """A face of the solid inside the ring that is not the thread's: the
    blank would fill whatever it bounds (a cross hole, a flat, a slot).
    The thread's own faces, cylinders and cones on its axis, planes square
    to the axis and planes lying in the band (a groove's end) are its.
    With `every`, all of them as a list of faces rather than the name of
    the first."""
    axis = t["axis"]
    c, d = axis
    lo, hi = t["r_lo"], t["r_hi"]
    eps = 1e-6 * max(1.0, r_out)
    found = []
    for f in solid.Faces:
        if any(f.isSame(g) for g in t["faces"]):
            continue
        vals = [_rz(p, axis) for p in _edge_points(f)]
        inside = [v for v in vals if za + eps < v[0] < zb - eps
                  and r_in + eps < v[1] < r_out - eps]
        if not inside:
            continue
        s = f.Surface
        tid = s.TypeId
        if tid in ("Part::GeomCylinder", "Part::GeomCone"):
            ax = V(s.Axis)
            ax.normalize()
            pt = V(s.Center) if tid == "Part::GeomCylinder" else V(s.Apex)
            if _coaxial(pt, ax, axis):
                continue
        elif tid == "Part::GeomPlane":
            n = V(s.Axis)
            if abs(abs(n.dot(d)) - 1.0) < 1e-6:
                continue
            r = [v[1] for v in vals]
            # a plane through the axis: the end of a thread's profile.
            # With `every` only that one is the thread's own — a FLAT
            # lying in the band is the part's (issue #106)
            through = abs(n.dot(c - V(s.Position))) <= 1e-3 * max(1.0, hi)
            if min(r) >= lo - 1e-4 and max(r) <= hi + 1e-4 \
                    and (through or not every):
                continue
        elif every and any(f.isSame(g) for g in own):
            continue
        if not every:
            return f"a {tid.split('::')[-1][4:].lower()} face"
        found.append(f)
    return found if every else ""


# ----------------------------------------------- a blank that keeps the rest
#
# The blank above fills the band all the way round. That is the blank of a
# plain screw or nut, and it refuses a part with anything else in the band
# (issue #106): a threaded body with a FLAT along it (a D-cut panel
# connector), a ring nut whose SLOTS run through its thread, a cross hole.
# Each of those is drawn by its blank too — a D-cut cylinder, a nut with
# its slots — so where the plain blank is refused it is built again, and
# this time the band is first CUT UP by the surfaces of every face that is
# not the thread's, each carried right across the band (a flat's plane, a
# slot's sides and floor, a hole's cylinder), and every piece with no
# material of the part in it is left out of the blank. A piece the thread
# runs through holds the part's material at every turn, so only what the
# other features took away comes out, whatever they are and whoever
# modelled them. A torus or sphere turning about the thread's axis inside
# the band (an O-ring groove's floor) is the part's own outline there, as
# a chamfer's cone is, and the blank follows it.
#
# The same attempt is less exact about where the band ends: a zone ending
# a few hundred-thousandths of a millimetre short of the band's end left a
# piece of blank that thin, which OCC's boolean cannot cut (a ring nut's
# countersink), and a thread face reaching a little past its sampled end
# left a sliver of helix on the crest (a cap screw from a library). Zone
# ends that near the band's are taken to it, and the band reaches
# Z_MARGIN_FRAC of its depth past the thread at each end.
#
# What it makes is checked harder than the plain blank, since it decides
# what to leave out: it must hold the WHOLE part, and add material nowhere
# but inside the thread's band.

# below this fraction of its points in the part, a piece of the cut-up
# band is air
AIR_FRAC = 0.02
# how far past the thread's sampled ends the band reaches
Z_MARGIN_FRAC = 0.05


def _revolves(s, axis):
    """Does this torus or sphere turn about the thread's axis?"""
    c = V(s.Center)
    if s.TypeId == "Part::GeomSphere":
        w = c - axis[0]
        d = axis[1]
        return (w - d * w.dot(d)).Length < 1e-5 * max(1.0, w.Length)
    ax = V(s.Axis)
    ax.normalize()
    return _coaxial(c, ax, axis)


def _round_zones(solid, t):
    """The tori and spheres turning about the thread's axis that reach
    into its band, as (zones, others). A ZONE is one lying within the
    band whose inside is the part's own outline there (a groove's rounded
    floor, as a chamfer's cone is): (z_a, z_b, region, largest radius),
    `region` being the solid inside that surface between z_a and z_b,
    built on the surface itself. Every OTHER face of such a surface (a
    relief groove the thread runs out into, cut by a whole tube) cuts the
    band up as a flat does, and is listed for that."""
    axis = t["axis"]
    lo, hi = t["r_lo"], t["r_hi"]
    depth = hi - lo
    tol = 1e-4
    groups = []
    for f in solid.Faces:
        s = f.Surface
        if s.TypeId not in ("Part::GeomToroid", "Part::GeomSphere") \
                or not _revolves(s, axis):
            continue
        vals = [_rz(p, axis) for p in _edge_points(f)]
        if not vals:
            continue
        r = [v[1] for v in vals]
        z = [v[0] for v in vals]
        if max(r) < lo - tol or min(r) > hi + tol \
                or max(z) < t["z0"] - depth or min(z) > t["z1"] + depth:
            continue
        _u0, _u1, v0, v1 = f.ParameterRange
        for g in groups:
            if _same_round(g["s"], s):
                break
        else:
            g = {"s": s, "v": [v0, v1], "z": [min(z), max(z)],
                 "r": [min(r), max(r)], "faces": []}
            groups.append(g)
        g["faces"].append(f)
        g["v"] = [min(g["v"][0], v0), max(g["v"][1], v1)]
        g["z"] = [min(g["z"][0], min(z)), max(g["z"][1], max(z))]
        g["r"] = [min(g["r"][0], min(r)), max(g["r"][1], max(r))]
    zones, others = [], []
    for g in groups:
        region = None
        if g["r"][0] >= lo - tol and g["r"][1] <= hi + tol:
            region = _inside_round(g)
        if region is not None:
            # its inside has to be what the blank says it is: material
            # under an external thread, air in an internal one — read off
            # the way its faces look, as a thread's own are (_facing)
            facing = _facing(g["faces"], axis)
            if not (facing >= FACING_MIN if t["kind"] == "external"
                    else facing <= -FACING_MIN):
                region = None
        if region is None:
            others += g["faces"]
        else:
            zones.append((g["z"][0], g["z"][1], region, g["r"][1]))
    return zones, others


def _inside_round(g):
    """The solid inside a torus or sphere between its faces' own
    parameter bounds, closed by flat caps, or None."""
    try:
        face = g["s"].toShape(0.0, 2 * math.pi, g["v"][0], g["v"][1])
        caps = [Part.Face(Part.Wire([e])) for e in face.Edges
                if e.isClosed() and isinstance(e.Curve, Part.Circle)]
        shell = Part.Shell([face] + caps)
        shell.sewShape()
        region = Part.Solid(shell)
        if region.Volume < 0:
            region.complement()
        if not region.isValid() or region.Volume <= 0:
            return None
        return region
    except Exception:  # noqa: BLE001 - not a closed region
        return None


def _same_round(a, b):
    if a.TypeId != b.TypeId or (V(a.Center) - V(b.Center)).Length > 1e-7:
        return False
    if a.TypeId == "Part::GeomSphere":
        return abs(a.Radius - b.Radius) < 1e-7
    return (abs(a.MajorRadius - b.MajorRadius) < 1e-7
            and abs(a.MinorRadius - b.MinorRadius) < 1e-7)


def _across(f, box):
    """Face `f`'s surface carried right across `box` (a BoundBox): the
    tool that cuts the band up along it."""
    s = f.Surface
    big = 2.0 * box.DiagonalLength + 1.0
    centre = box.Center
    u0, u1, v0, v1 = s.bounds()
    try:
        uc, vc = s.parameter(centre)
    except Exception:  # noqa: BLE001 - no projection: use the face's own
        uc, vc = f.Surface.parameter(f.CenterOfMass)

    def clamp(a, b, mid):
        lo_, hi_ = max(a, mid - big), min(b, mid + big)
        return lo_, hi_
    u0, u1 = clamp(u0, u1, uc)
    v0, v1 = clamp(v0, v1, vc)
    return s.toShape(u0, u1, v0, v1)


def _fuzz(solid):
    """The fuzzy value the booleans of a blank that keeps the rest run
    with: the part's own tolerance, where its maker left one above
    FUZZ_MIN (a supplier's ring nut came with edges toleranced 0.002 mm,
    and every exact boolean against its countersink did nothing at all),
    else none — an exact model's booleans stay exact."""
    tol = max([v.Tolerance for v in solid.Vertexes]
              + [e.Tolerance for e in solid.Edges] + [0.0])
    return min(tol * 1.5, FUZZ_MAX) if tol > FUZZ_MIN else None


# the part's own tolerance above which booleans are run fuzzy, and the
# most they ever are
FUZZ_MIN = 1e-5
FUZZ_MAX = 0.01


class _Ops:
    """Booleans run fuzzy, or exact, as the part asks (_fuzz)."""

    def __init__(self, fz):
        self.fz = fz

    def _do(self, how, a, b):
        b = b if isinstance(b, list) else [b]
        if self.fz:
            return getattr(a, how)(b, self.fz)
        return getattr(a, how)(b[0] if len(b) == 1 else b)

    def cut(self, a, b):
        return self._do("cut", a, b)

    def common(self, a, b):
        return self._do("common", a, b)

    def fuse(self, a, b):
        return self._do("fuse", a, b)


def _air_pieces(solid, t, ring, foreign, za, zb):
    """The pieces of `ring`, cut up along every foreign face and every
    plane square to the axis inside it, that hold no material of the
    part."""
    axis = t["axis"]
    d = axis[1]
    tools = []
    for f in foreign:
        if f.Surface.TypeId not in ("Part::GeomPlane", "Part::GeomCylinder",
                                    "Part::GeomCone", "Part::GeomToroid",
                                    "Part::GeomSphere"):
            raise ValueError(f"something else of the part lies in the "
                             f"thread's band (a {f.Surface.TypeId[10:]} "
                             f"face), which a blank cannot follow")
        tools.append(_across(f, ring.BoundBox))
    eps = 1e-6 * max(1.0, ring.BoundBox.DiagonalLength)
    planes = []
    for f in solid.Faces:
        s = f.Surface
        if s.TypeId != "Part::GeomPlane" \
                or abs(abs(V(s.Axis).dot(d)) - 1.0) > 1e-6:
            continue
        z = _rz(f.CenterOfMass, axis)[0]
        if za + eps < z < zb - eps \
                and not any(abs(z - q) < eps for q in planes) \
                and f.common(ring).Area > 0:
            planes.append(z)
            tools.append(_across(f, ring.BoundBox))
    if not tools:
        return []
    # the result's SOLIDS are the ring's pieces (its faces the tools')
    res, _mp = ring.generalFuse(tools)
    return [p for p in res.Solids if p.Volume > 0 and _is_air(solid, p)]


# how many points of a piece are asked whether they are in the part
AIR_POINTS = 24
AIR_TRIES = 4000


def _halton(i, base):
    f, r = 1.0, 0.0
    while i > 0:
        f /= base
        r += f * (i % base)
        i //= base
    return r


def _is_air(solid, piece):
    """Does this piece of the band hold none of the part? Asked of points
    inside it (a fixed Halton set, so one model is one drawing), not by a
    boolean: OCC cannot intersect a plane with some helices (a PartDesign
    internal thread) and then returns an empty common, which read as
    air. A piece too thin to hold the points is kept."""
    bb = piece.BoundBox
    pts = []
    for i in range(1, AIR_TRIES):
        p = V(bb.XMin + _halton(i, 2) * bb.XLength,
              bb.YMin + _halton(i, 3) * bb.YLength,
              bb.ZMin + _halton(i, 5) * bb.ZLength)
        if piece.isInside(p, 1e-7, False):
            pts.append(p)
            if len(pts) == AIR_POINTS:
                break
    if len(pts) < AIR_POINTS // 2:
        return False
    inside = sum(1 for p in pts if solid.isInside(p, 1e-7, True))
    return inside < AIR_FRAC * len(pts)


def blank_kept(solid, t):
    """`solid` with thread `t` drawn as its blank, KEEPING whatever else of
    the part lies in its band (see above). Raises ValueError where it
    cannot."""
    axis = t["axis"]
    lo, hi, z0, z1 = t["r_lo"], t["r_hi"], t["z0"], t["z1"]
    depth = hi - lo
    ext = t["kind"] == "external"
    margin = Z_MARGIN_FRAC * depth
    ops = _Ops(_fuzz(solid))
    zones = [(za, zb, ("cone", cone), rm) for za, zb, cone, rm
             in _zones(solid, t)]
    rounds, _others = _round_zones(solid, t)
    zones += [(za, zb, ("round", region), rm) for za, zb, region, rm
              in rounds]
    za0 = min([z0 - margin] + [z[0] for z in zones])
    zb1 = max([z1 + margin] + [z[1] for z in zones])
    rmax = max([hi] + [z[3] for z in zones])
    outer = None if ext else rmax + 0.1 * depth
    r_out = rmax + depth if ext else outer
    ring = _ring(axis, za0, zb1, lo - 0.1 * depth, r_out)
    back = []
    for a, b in _stretches(za0, zb1, zones):
        back.append(_rev(axis, a, b, hi, hi) if ext
                    else _ring(axis, a, b, lo, outer + 0.05 * depth))
    for za, zb, (kind, what), rm in zones:
        region = _frustum(what, axis, za, zb) if kind == "cone" else what
        if ext:
            back.append(region if rm <= hi + TOL or kind == "round" else
                        ops.common(region, _rev(axis, za, zb, hi, hi)))
        else:
            back.append(ops.cut(_ring(axis, za, zb, lo, outer + 0.05 * depth),
                                region))
    own = [f for f in solid.Faces if f.Surface.TypeId in
           ("Part::GeomToroid", "Part::GeomSphere")
           and not any(f.isSame(g) for g in _others)
           and _revolves(f.Surface, axis)]
    foreign = _foreign(solid, t, za0, zb1, lo - 0.1 * depth, r_out,
                       every=True, own=own)
    blank_part = back[0] if len(back) == 1 else ops.fuse(back[0], back[1:])
    # the blank is the BAND's: what lies inside it is the part's own and
    # stays as it is (a cross hole through the core)
    blank_part = ops.common(blank_part, ring)
    air = _air_pieces(solid, t, ring, foreign, za0, zb1)
    if air:
        blank_part = ops.cut(blank_part, air)
    # where the blank may differ from the part, for _checked to ask
    t["_ring"] = (za0, zb1, lo - 0.1 * depth, r_out)
    return ops.fuse(ops.cut(solid, ring), blank_part)


def in_band(f, t, any_type=False):
    """Is face `f` a face of thread `t`'s helix: not elementary, and
    lying in its band? With `any_type`, any face lying wholly in the band:
    the crest and root of a truncated thread are cylinder strips, and
    their edges are the helix's own turns."""
    if f.Surface.TypeId in ANALYTIC and not any_type:
        return False
    axis = t["axis"]
    vals = [_rz(p, axis) for p in _edge_points(f)]
    if not vals:
        return False
    r = [v[1] for v in vals]
    z = [v[0] for v in vals]
    return (min(r) >= t["r_lo"] - 1e-4 and max(r) <= t["r_hi"] + 1e-4
            and min(z) >= t["z0"] - 1e-4 and max(z) <= t["z1"] + 1e-4)


def _helix_left(shape, t):
    """Faces that are not elementary and still lie in the band."""
    return any(in_band(f, t) for f in shape.Faces)


def moved(t, placement):
    """Thread `t` as it stands once its part is placed by `placement`."""
    c, d = t["axis"]
    d2 = placement.Rotation.multVec(d)
    d2.normalize()
    return dict(t, axis=(placement.multVec(c), d2))


def without_helix(shape, threads):
    """`shape`'s faces less every face lying in these threads' bands, as
    one compound — what the hidden-line pass is asked about where a thread
    has to be drawn as modelled (issue #106). Not only the helix's own
    flanks: a truncated thread's crest and root are cylinder strips
    bounded by its turns, and left in they draw every turn again."""
    faces = [f for f in shape.Faces
             if not any(in_band(f, t, True) for t in threads)]
    return Part.makeCompound(faces)


def _within(bb, outer):
    tol = 1e-6 * max(1.0, outer.DiagonalLength)
    return (bb.XMin >= outer.XMin - tol and bb.XMax <= outer.XMax + tol
            and bb.YMin >= outer.YMin - tol and bb.YMax <= outer.YMax + tol
            and bb.ZMin >= outer.ZMin - tol and bb.ZMax <= outer.ZMax + tol)


def describe(t):
    dia = 2 * (t["r_hi"] if t["kind"] == "external" else t["r_lo"])
    return (f"{t['kind']} thread %%c{dia:.2f} x {t['z1'] - t['z0']:.2f} "
            f"({len(t['faces'])} faces)")


# how near two faces' surfaces may be and still be merged into one face
UNIFY_LINEAR = 1e-6
UNIFY_ANGULAR = 1e-7


def _unify(shape):
    """`shape` with the faces lying on one surface merged into one. The
    blank that keeps the rest cuts the band along COPIES of the part's own
    surfaces, and removeSplitter does not take a copy of a torus for the
    torus it was copied from: a relief groove came out in four faces with
    an edge drawn between each."""
    u = Part.ShapeUpgrade.UnifySameDomain(shape)
    u.setLinearTolerance(UNIFY_LINEAR)
    u.setAngularTolerance(UNIFY_ANGULAR)
    u.build()
    return u.shape()


def _checked(sol, threads, make, strict):
    """`sol` with every thread blanked by `make`, or ValueError naming
    what is wrong with it. `strict` adds what a blank that leaves things
    out must also be: the whole part, and nothing outside the bands."""
    cur = sol
    for t in threads:
        cur = make(cur, t)
    cur = cur.removeSplitter()
    if strict:
        cur = _unify(cur)
    if not cur.isValid() or len(cur.Solids) != 1:
        raise ValueError("the blank is not one valid solid")
    if cur.Volume < sol.Volume - 1e-6 * max(1.0, sol.Volume):
        raise ValueError("the blank lost material")
    # a merged face's box can be looser than the face: the tight one
    if not (_within(cur.optimalBoundingBox(), sol.optimalBoundingBox())
            if strict else _within(cur.BoundBox, sol.BoundBox)):
        raise ValueError("the blank reaches outside the part")
    if any(_helix_left(cur, t) for t in threads):
        raise ValueError("the helix is still there")
    if strict:
        for t in threads:
            lost, added = _compare(sol, cur, t, threads)
            if lost:
                raise ValueError(f"the blank does not hold the whole part "
                                 f"({lost} of {CHECK_POINTS} points in the "
                                 f"band)")
            if added:
                raise ValueError(f"the blank adds material outside the "
                                 f"thread's band ({added} of {CHECK_POINTS} "
                                 f"points)")
    return cur


# how many points of a band the blank that keeps the rest is checked at
CHECK_POINTS = 160


def _in_some_band(p, threads):
    """Is point p in the band of one of these threads?"""
    for t in threads:
        z, r, _rad = _rz(p, t["axis"])
        depth = t["r_hi"] - t["r_lo"]
        m = 2 * Z_MARGIN_FRAC * depth
        if t["z0"] - m <= z <= t["z1"] + m \
                and t["r_lo"] - 0.1 * depth <= r <= t["r_hi"] + 0.1 * depth:
            return True
    return False


def _compare(sol, cur, t, threads=None):
    """(lost, added): how many of CHECK_POINTS points where the blank may
    differ from the part (the ring blank_kept cut out) are in the part and
    not in the blank, and in the blank, not in the part and outside every
    thread's band (two threads either side of a groove each fill their
    own, which lies in the other's ring). Asked of points, not by booleans: OCC cannot intersect
    a plane with some helices (a PartDesign internal thread), and a
    boolean that fails returns an empty or a whole shape — which reads
    as a part held, or a part lost, with nothing to say which."""
    za, zb, r_in, r_out = t["_ring"]
    c, d = t["axis"]
    e1, e2 = _perp(d)
    lost = added = 0
    for i in range(1, CHECK_POINTS + 1):
        # evenly over the ring's volume: r by the square root
        r = math.sqrt(r_in ** 2 + _halton(i, 2) * (r_out ** 2 - r_in ** 2))
        a = 2 * math.pi * _halton(i, 3)
        z = za + _halton(i, 5) * (zb - za)
        p = c + d * z + (e1 * math.cos(a) + e2 * math.sin(a)) * r
        in_cur = cur.isInside(p, 1e-6, True)
        in_band = _in_some_band(p, threads or [t])
        if in_cur and in_band:
            continue            # the blank's to fill: nothing to ask
        # the part with its helix is the slow one to ask
        in_sol = sol.isInside(p, 1e-6, True)
        if in_sol and not in_cur:
            lost += 1
        elif in_cur and not in_sol:
            added += 1
    return lost, added


def blank(shape, kept=None):
    """(shape, notes, problem): `shape` with every thread found drawn as its
    blank, a line per thread for the record, and the reason when a thread
    was found but could not be blanked (the shape is then returned as it
    came). A shape with no thread comes back untouched, the same object.

    The plain blank is tried first, and where it is refused the blank
    that keeps what else lies in the band (issue #106); the reason given
    is the plain blank's, followed by the other's. Every thread left as
    modelled is appended to `kept`, when it is given, so the projection
    can leave its helix out of the hidden lines."""
    solids = shape.Solids
    if not solids:
        return shape, [], None
    out, notes, problem, changed = [], [], None, False
    for sol in solids:
        threads = find_threads(sol)
        if not threads:
            out.append(sol)
            continue
        try:
            cur = _checked(sol, threads, blank_thread, False)
        except Exception as e:  # noqa: BLE001 - any OCC failure
            try:
                cur = _checked(sol, threads, blank_kept, True)
            except Exception as e2:  # noqa: BLE001 - any OCC failure
                problem = (f"{len(threads)} thread(s) found "
                           f"({describe(threads[0])}) but not drawn as a "
                           f"blank: {e}; nor keeping the rest of the band: "
                           f"{e2}")
                out.append(sol)
                if kept is not None:
                    kept += threads
                continue
        out.append(cur.Solids[0])
        notes += [describe(t) for t in threads]
        changed = True
    if not changed:
        return shape, notes, problem
    res = out[0] if len(out) == 1 and shape.ShapeType == "Solid" \
        else Part.makeCompound(out)
    return res, notes, problem
