"""Calibro V.31, rebuilt for close-ups. Pivots, tooth counts and heights come from data/calibre.json (src/lib/calibre.ts);
the pieces themselves are cut here, with real bevels, sinks, slots and pivots.

`m` is a height measured from the bridge side of the mainplate towards the caseback; z(m) = -1.8 - m. The back of the
watch is -Z. Everything is modelled for the 39 mm watch and each part object carries the scale k = diameter / 39; its
height kz can be a little less, so that the calibre stays clear of the glass in the caseback."""
import bpy, json, math, os
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import delaunay_2d_cdt
from . import common
from .common import TAU

CAL = json.load(open(os.path.join(common.DATA, 'calibre.json')))
AX, LV = {k: tuple(v) for k, v in CAL['AX'].items()}, CAL['LV']
CAL_D = lambda a, b: math.hypot(AX[b][0] - AX[a][0], AX[b][1] - AX[a][1])
PLATE_R, PLATE_T, POCKET = 15.5, 1.8, .30
DEG = math.pi / 180
LEAN = False                                                       # set by build() for the browser: fewer points per tooth
GEAR = dict(barrel=(80, .17), centrePinion=(10, .17), centreWheel=(64, .16), thirdPinion=(8, .16), thirdWheel=(60, .13), fourthPinion=(8, .13),
            fourthWheel=(72, .11), escapePinion=(6, .11), ratchet=(48, .2), crownWheel=(32, .2), hourWheel=(36, .15), minuteWheel=(24, .15))
ESCAPE_TEETH, ESCAPE_R, BALANCE_R, BEATS = 15, 2.42, 5.0, 6
ESCAPE_D, LEVER = CAL_D('pallet', 'escape'), 7.5 * math.pi / 180      # lever: distance to the escape wheel, swing to either side
PIN_R, BOB = .60, CAL_D('pallet', 'balance')                         # impulse pin's radius on the roller; lever to balance
LOCK, LOCK_AT, DRAW = .13, 42 * math.pi / 180, 12 * math.pi / 180   # how deep a tooth locks on a stone, where, and the stone's draw
GLASS = dict(codice=6.261, lungarno=5.401, doppiofuso=6.40)        # depth of the caseback glass's inner face (case_*.py)
HIGHEST, AIR = 6.15, .15                                           # top of the calibre at k = 1, and the air left above it
HAIR = dict(r0=.58, r1=3.36, turns=11.5, a1=(.4 + .5 * TAU))       # a1: where the outer coil is pinned
z = lambda m: -PLATE_T - m
pitch = lambda g: GEAR[g][0] * GEAR[g][1] / 2
polar = lambda r, a: (r * math.cos(a), r * math.sin(a))
add = lambda a, b: (a[0] + b[0], a[1] + b[1])
angle_to = lambda a, b: math.atan2(b[1] - a[1], b[0] - a[0])
dist = lambda a, b: math.hypot(b[0] - a[0], b[1] - a[1])

# How far each part travels when the calibre is taken apart, in the order it is assembled: plate, power, train,
# escapement, bridges, winding, regulating organ. Vertical only, so every pivot stays above its jewel.
EXPLODE = {
    'mainplate': (0, 0, 28), 'barrel': (0, 0, 19), 'centreWheel': (0, 0, 13.5), 'fourthWheel': (0, 0, 9), 'thirdWheel': (0, 0, 6),
    'escapeWheel': (0, 0, 3), 'palletFork': (0, 0, 0), 'bridges': (0, 0, -6), 'jewels': (0, 0, -10.5), 'keyless': (0, 0, -14.5),
    'balance': (0, 0, -21), 'hairspring': (0, 0, -25), 'balanceCock': (0, 0, -30), 'screws': (0, 0, -36)}


# ---------------------------------------------------------------- plan geometry
def ccw(p):
    p = np.asarray(p, float)
    p = p[np.linalg.norm(p - np.roll(p, 1, 0), axis=1) > 1e-3]        # repeated points would throw the bevels
    x, y = p[:, 0], p[:, 1]
    return p if (x * np.roll(y, -1) - np.roll(x, -1) * y).sum() > 0 else p[::-1]


def inset(p, d):
    """Move a closed outline to its left by d (one number, or one per edge); corners stay sharp, as a file leaves them."""
    e = np.roll(p, -1, 0) - p
    n = np.stack([-e[:, 1], e[:, 0]], 1) / np.maximum(np.linalg.norm(e, axis=1), 1e-9)[:, None]
    d = np.broadcast_to(np.asarray(d, float), len(p))
    n0, d0 = np.roll(n, 1, 0), np.roll(d, 1)
    det = n0[:, 0] * n[:, 1] - n0[:, 1] * n[:, 0]
    ok = np.abs(det) > .02
    s = np.where(ok, det, 1)
    v = np.stack([(d0 * n[:, 1] - d * n0[:, 1]) / s, (n0[:, 0] * d - n[:, 0] * d0) / s], 1)
    a = n0 + n
    a = a / np.maximum((a * a).sum(1), 1e-9)[:, None] * (d0 + d)[:, None]
    return p + np.where(ok[:, None], v, a)


def arc(c, r, a0, a1, step=4):
    n = max(2, math.ceil(abs(a1 - a0) / step))
    return [add(c, polar(r, (a0 + (a1 - a0) * i / n) * DEG)) for i in range(n + 1)]


def soften(p, r, concave=False, n=6, tol=22):
    """Round the convex corners of an outline by about r and leave the re-entrant ones sharp: the sign of a hand-cut bridge."""
    p = ccw(p)
    N = len(p)
    d = np.linalg.norm(np.roll(p, -1, 0) - p, axis=1)
    def walk(i, step, dist_):
        q = i
        while True:
            j = (q + step) % N
            l = d[q] if step > 0 else d[j]
            if l >= dist_ or j == i: return p[q] + (p[j] - p[q]) * min(1, dist_ / l), q
            dist_ -= l; q = j
    kill, new = set(), {}
    for i in range(N):
        a, b = p[i] - p[i - 1], p[(i + 1) % N] - p[i]
        turn = math.degrees(math.atan2(a[0] * b[1] - a[1] * b[0], a @ b))
        if turn > tol or (concave and turn < -tol):
            A, qa = walk(i, -1, r); B, qb = walk(i, 1, r)
            t = np.linspace(0, 1, n + 1)[:, None]
            new[i] = (1 - t) ** 2 * A + 2 * t * (1 - t) * p[i] + t * t * B
            j = qa
            while j != i: kill.add(j); j = (j + 1) % N
            j = qb
            while j != i: kill.add(j); j = (j - 1) % N
    out = []
    for i in range(N):
        if i in new: out.extend(new[i])
        elif i not in kill: out.append(p[i])
    return np.array(out)


def gear(g, add_=.95, ded=1.25, phase=0.0):
    """Ogival watch teeth; one is centred on `phase`."""
    N, m = GEAR[g]
    rp = N * m / 2
    ra, rr, p = rp + m * add_, rp - m * ded, TAU / N
    prof = [(-.3, rr), (-.235, rp), (-.16, ra - .34 * m), (-.07, ra - .03 * m), (.07, ra - .03 * m), (.16, ra - .34 * m), (.235, rp), (.3, rr)]
    if LEAN: prof = [prof[i] for i in (0, 1, 3, 4, 6, 7)]
    return [polar(r, phase + (k + f) * p) for k in range(N) for f, r in prof]


def scallop(R, d, rs, at, bite, n=8, step=6):
    """Circle R joined with (bite=False) or notched by small circles rs at distance d: a chaton and the screws at its rim."""
    if not at: return arc((0, 0), R, 0, 360, step)[:-1]
    be = math.acos((R * R + d * d - rs * rs) / (2 * R * d))
    ga = math.atan2(R * math.sin(be), R * math.cos(be) - d) / DEG
    out = []
    for i, a in enumerate(at):
        sweep = (-ga, ga - 360) if bite else (-ga, ga)
        out += arc(polar(d, a * DEG), rs, a + sweep[0], a + sweep[1], (360 - 2 * ga if bite else 2 * ga) / n)
        b = at[i + 1] if i + 1 < len(at) else at[0] + 360
        out += arc((0, 0), R, a + be / DEG, b - be / DEG, step)[1:-1]
    return out


def windows(r1, r0, n, w1, w0, r=.25, a0=0.0):
    """The openings between n spokes that taper from half-width w0 at the hub to w1 at the rim."""
    out = []
    for k in range(n):
        a, b = a0 + TAU * k / n, a0 + TAU * (k + 1) / n
        o = arc((0, 0), r1, (a + math.asin(w1 / r1)) / DEG, (b - math.asin(w1 / r1)) / DEG, 5)
        i = arc((0, 0), r0, (b - math.asin(w0 / r0)) / DEG, (a + math.asin(w0 / r0)) / DEG, 9)
        out.append(soften(o + i, r))
    return out


def smooth(pts, n=8):
    """Catmull-Rom through the points, for wires and swan necks."""
    p = np.array([2 * np.array(pts[0]) - pts[1], *pts, 2 * np.array(pts[-1]) - pts[-2]], float)
    out = []
    for i in range(1, len(p) - 2):
        t = np.linspace(0, 1, n, endpoint=False)[:, None]
        a, b, c, d = p[i - 1:i + 3]
        out.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3))
    return np.vstack([*out, p[-2:-1]])


def strip(path):
    """Outline of a flat spring from rows (x, y, half-width), with rounded ends."""
    p = smooth(path)
    t = np.gradient(p[:, :2], axis=0)
    t /= np.linalg.norm(t, axis=1)[:, None]
    n = np.stack([-t[:, 1], t[:, 0]], 1)
    end = lambda c, h, a: [add(c, polar(h, a + s * DEG)) for s in (-60, -30, 0, 30, 60)]
    L, R = p[:, :2] + n * p[:, 2:], p[:, :2] - n * p[:, 2:]
    return ccw([*R, *end(p[-1, :2], p[-1, 2], math.atan2(t[-1, 1], t[-1, 0])), *L[::-1], *end(p[0, :2], p[0, 2], math.atan2(-t[0, 1], -t[0, 0]))])


def fill(loops):
    """Triangles of a region with holes, as indices into the loops laid end to end."""
    faces, n = [], 0
    for p in loops:
        faces.append(list(range(n, n + len(p)))[::-1 if faces else 1]); n += len(p)      # the solver wants every face anticlockwise
    _, _, tri, back, _, inside = delaunay_2d_cdt([Vector(q) for p in loops for q in p], [], faces, 1, 1e-7)
    if any(not b for b in back): print('movement: outline crosses itself', len(loops), loops[0].mean(0).round(2))
    return [tuple(back[i][0] for i in t) for t, f in zip(tri, inside) if set(f) == {0} and all(back[i] for i in t)]


# ---------------------------------------------------------------- solids
class Solid:
    """Collects faces with a material and UVs. Material on the left of an outline; outsides face out by construction."""
    def __init__(s, names): s.names, s.v, s.f, s.mi, s.uv = names, [], [], [], []

    def face(s, idx, m, uv): s.f.append(idx); s.mi.append(s.names.index(m)); s.uv.extend(uv)

    def slab(s, outer, z0, z1, b0=None, b1=None, holes=(), mats=('', '', '', ''), scale=None, polar_uv=0, caps=(True, True)):
        """A flat part between z0 (the back) and z1. b = (width, height, segments) of the bevel on that side, a shade
        convex like a hand-rolled anglage. mats: back face, bevels, walls, front face. scale: bevel size per loop."""
        loops = [ccw(outer)] + [ccw(h)[::-1] for h in holes]
        scale = scale or [1] * len(loops)
        def bevel(b):
            w, h, n = b
            t = np.linspace(0, 1, n + 1)
            q = .27                                     # control point: normals sweep from 15 to 65 degrees, so some of it always finds a light
            return [(w * ((1 - a) ** 2 + 2 * a * (1 - a) * q), h * (a * a + 2 * a * (1 - a) * q)) for a in t]
        B0 = bevel(b0) if b0 else [(0, 0)]
        B1 = bevel(b1)[::-1] if b1 else [(0, 0)]
        rows = [(w, h, 0) for w, h in B0] + [(w, h, 1) for w, h in B1]      # (inset, height, measured from which face)
        base, cap = [], ([], [])
        for L, sc in zip(loops, scale):
            sc_h = sc if np.isscalar(sc) else 1
            rings = []
            for q, (w, h, side) in enumerate(rows):
                p = inset(L, w * np.asarray(sc)) if w else L
                rings.append(len(s.v))
                zz = z1 - h * sc_h if side else z0 + h * sc_h
                s.v.extend((x, y, zz) for x, y in p)
                if q in (0, len(rows) - 1): cap[side].append(p)
            base.append(rings)
            n = len(L)
            u = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(L, -1, 0) - L, axis=1))]) / 10
            for k in range(len(rings) - 1):
                wall = k == len(B0) - 1
                za, zb = rows[k][1] / 10, rows[k + 1][1] / 10
                if wall: za, zb = 0, (z1 - z0) / 10
                for i in range(n):
                    j = (i + 1) % n
                    s.face((rings[k] + i, rings[k] + j, rings[k + 1] + j, rings[k + 1] + i), mats[2] if wall else mats[1],
                           ((u[i], za), (u[i + 1], za), (u[i + 1], zb), (u[i], zb)))
        for side in (0, 1):
            if not caps[side]: continue
            P = cap[side]
            idx = np.concatenate([np.arange(len(p)) + base[i][0 if side == 0 else -1] for i, p in enumerate(P)])
            flat = np.vstack(P)
            for t in fill(P):
                a, b, c = (flat[i] for i in t)
                up = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) > 0
                if up != (side == 1): t = t[::-1]
                s.face(tuple(int(idx[i]) for i in t), mats[0] if side == 0 else mats[3], s._cap_uv([flat[i] for i in t], polar_uv))
        return s

    @staticmethod
    def _cap_uv(p, R):
        if not R: return [(x / 10, y / 10) for x, y in p]
        a = [math.atan2(y, x) for x, y in p]
        a = [t + TAU if t < max(a) - math.pi else t for t in a]
        return [(t * R / 10, math.hypot(x, y) / 10) for t, (x, y) in zip(a, p)]

    def turn(s, prof, mats, segs=48, c=(0, 0)):
        """Lathe a profile of (r, z) that starts on the axis at the back and walks round the outside to the front."""
        rings, acc = [], [0]
        rmax = max(p[0] for p in prof)
        for i, (r, zz) in enumerate(prof):
            rings.append(len(s.v))
            if r < 1e-6: s.v.append((c[0], c[1], zz))
            else: s.v.extend((c[0] + r * math.cos(TAU * k / segs), c[1] + r * math.sin(TAU * k / segs), zz) for k in range(segs))
            if i: acc.append(acc[-1] + math.hypot(r - prof[i - 1][0], zz - prof[i - 1][1]) / 10)
        for i in range(len(prof) - 1):
            A, B, ra, rb = rings[i], rings[i + 1], prof[i][0] > 1e-6, prof[i + 1][0] > 1e-6
            if not (ra or rb): continue
            mt = mats if isinstance(mats, str) else mats[min(i, len(mats) - 1)]
            for k in range(segs):
                j, u0, u1 = (k + 1) % segs, k / segs * TAU * rmax / 10, (k + 1) / segs * TAU * rmax / 10
                if ra and rb: s.face((A + k, A + j, B + j, B + k), mt, ((u0, acc[i]), (u1, acc[i]), (u1, acc[i + 1]), (u0, acc[i + 1])))
                elif rb: s.face((A, B + j, B + k), mt, ((u0, acc[i]), (u1, acc[i + 1]), (u0, acc[i + 1])))
                else: s.face((A + k, A + j, B), mt, ((u0, acc[i]), (u1, acc[i]), (u0, acc[i + 1])))
        return s

    def loft(s, rings, m, cut=None):
        """Skin equal closed loops from the back towards the front and cap the first. `cut` finishes the last chord: a slot's wall."""
        n, b = len(rings[0]), len(s.v)
        for q in rings: s.v.extend(q)
        uv = lambda *i: [(s.v[j][0] / 10, s.v[j][1] / 10) for j in i]
        for k in range(len(rings) - 1):
            for i in range(n):
                j = (i + 1) % n
                f = (b + k * n + i, b + k * n + j, b + k * n + n + j, b + k * n + n + i)
                s.face(f, cut if cut and k == len(rings) - 2 and j == 0 else m, uv(*f))
        f = tuple(b + i for i in range(n))[::-1]
        s.face(f, m, uv(*f))

    def add(s, o, M=Matrix()):
        b = len(s.v)
        s.v.extend(tuple(M @ Vector(v)) for v in o.v)
        s.f.extend(tuple(i + b for i in f) for f in o.f)
        s.mi.extend(s.names.index(o.names[i]) for i in o.mi)
        s.uv.extend(o.uv)
        return s

    def object(s, name, parent, loc=(0, 0, 0), sharp=24):
        me = bpy.data.meshes.new(name)
        me.from_pydata(s.v, [], s.f)
        for n in s.names: me.materials.append(common.mat(n))
        me.polygons.foreach_set('material_index', s.mi)
        me.uv_layers.new(name='UVMap').data.foreach_set('uv', np.asarray(s.uv, 'f').ravel())
        me.shade_smooth()
        me.set_sharp_from_angle(angle=sharp * DEG)
        # where two finishes meet the edge is crisp, however gently the surface turns there
        e, m = np.empty(len(me.loops), int), np.repeat(s.mi, [len(f) for f in s.f])
        me.loops.foreach_get('edge_index', e)
        lo, hi = np.full(len(me.edges), 99), np.full(len(me.edges), -1)
        np.minimum.at(lo, e, m); np.maximum.at(hi, e, m)
        old = np.empty(len(lo), bool); me.edges.foreach_get('use_edge_sharp', old)
        me.edges.foreach_set('use_edge_sharp', old | (lo != hi))
        me.validate()
        o = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(o)
        o.parent, o.location = parent, loc
        return o


def rounded(r0, r1, zb, zf, e=.03, bore=True):
    """Ring profile with softened edges, back face first."""
    p = [(r0, zb + e), (r0 + e, zb), (r1 - e, zb), (r1, zb + e), (r1, zf - e), (r1 - e, zf), (r0 + e, zf), (r0, zf - e), (r0, zb + e)]
    return p if r0 > 0 else [(0, zb), (r1 - e, zb), (r1, zb + e), (r1, zf - e), (r1 - e, zf), (0, zf)]


CUT = dict(blued_screw='blued_slot', chaton='gold_satin')         # the finish inside a slot


def screw(r, top, depth, a=0.0, slot=.17, mat='blued_screw', shank=0, n=36, cham=.07, dome=.030):
    """A slotted screw whose head shows at z = top (its back) and is `depth` thick. The slot is a real cut, 40% deep."""
    s = Solid([mat, CUT[mat], 'steel_satin'])
    floor = top + min(depth * .5, r * .42)
    h, u, R, d0 = slot * r / .7 / 2, a * DEG, r - cham, dome * r
    # each half of the head is a D, straight along the slot. From the crown to the wall: the polishing tin leaves the head
    # faintly domed, the rim has a wide chamfer, the slot's lips a narrow one that draws a fine double line
    lip = min(.022, h * .3)
    crown = np.linspace(1.3 * (h + lip) / R, 1, 3 if LEAN else 9)
    prof = [(R * q, d0 * q * q, lip) for q in crown] + [(r - cham * .42, d0 + cham * .28, lip * .4), (r, d0 + cham * .8, 0), (r, floor - top, 0)]
    for turn in (0, math.pi):
        rings = []
        for q, dz, w in prof:
            al = math.asin((h + w) / q)
            rings.append([(*polar(q, u + turn + al + (math.pi - 2 * al) * i / (n // 2)), top + dz) for i in range(n // 2 + 1)])
        s.loft(rings, mat, CUT[mat])
    s.turn([(0, floor), (r, floor), (r, top + depth), (0, top + depth)], [CUT[mat], mat], n)
    if shank: s.turn([(r * .5, top + depth), (r * .5, top + depth + shank - .08), (r * .4, top + depth + shank), (0, top + depth + shank)], 'steel_satin', 16)
    return s


# ---------------------------------------------------------------- parts
def outlines(step):
    """Plan of the bridges. Convex corners are eased, re-entrant ones left sharp."""
    BR, E, G = PLATE_R - .5, -15, .10
    def on(off, r, a):
        d = polar(1, a * DEG); k = math.sqrt(r * r - off * off)
        return (d[0] * k - d[1] * off, d[1] * k + d[0] * off)
    deg = lambda p: math.atan2(p[1], p[0]) / DEG
    a, b, c, d = on(G, 2.85, E), on(G, BR, E), on(-G, BR, 118), on(-G, 2.85, 118)
    barrel = [a, *arc((0, 0), BR, deg(b), deg(c), step), *arc((0, 0), 2.85, deg(d), deg(a), step * 2)[:-1]]
    a, b = on(-G, 2.6, E), on(-G, BR, E)
    cut = BALANCE_R + .56                                       # close to the balance, so that the escape jewel keeps its land
    train = [a, *arc((0, 0), BR, deg(b), -128, step), *arc(AX['balance'], cut, -75, 35, step), *arc((0, 0), 2.6, 150, deg(a), step * 2)[:-1]]
    return soften(barrel, .55), soften(train, .55)


def cock_outline(step):
    """Broad foot that follows the plate's edge, waisted arm, round head; the arm meets the head in two sharp inner angles."""
    F, B = CAL['SCREWS'][6]['at'], AX['balance']
    L, d = dist(F, B), angle_to(F, B)
    head, neck, foot = 2.0, 1.45, 2.75
    side = [(x, foot) for x in np.arange(-6, 1.1, .1)]
    side += [(1.1 + (5.4 - 1.1) * t, foot + (neck - foot) * (t * t * (3 - 2 * t))) for t in np.linspace(0, 1, 13)]
    a = math.asin(neck / head) / DEG
    pts = side + arc((L, 0), head, 180 - a, -180 + a, step * 1.5) + [(x, -w) for x, w in side[::-1]]
    c, n = math.cos(d), math.sin(d)
    out = [(F[0] + x * c - y * n, F[1] + x * n + y * c) for x, y in pts]
    out = [p for p in out if math.hypot(*p) < 14.25]                      # the foot ends on an arc inside the caseback's ring
    a0, a1 = (math.atan2(p[1], p[0]) / DEG for p in (out[-1], out[0]))
    return soften(out + arc((0, 0), 14.3, a0, a1, step)[1:-1], 1.0), d, L


SPUN = ('brass', 'brass_polished', 'brass_polished', 'brass')


def wheel(g, m, n, rim, hub, w, seg, thick=.16, a0=0.0):
    """Crossed-out wheel: circular grain on the faces, polished bevels on the arms, and only a hair of one on the teeth."""
    s = Solid(['brass', 'brass_polished', 'steel_black', 'steel_polished'])
    N, mod = GEAR[g]
    R = pitch(g) - mod * 1.25 - rim
    holes = windows(R, hub, n, w * .42, w * .62, min(.22, hub * .15), a0)
    s.slab(gear(g), z(m + thick / 2), z(m - thick / 2), (.065, .05, seg), None if LEAN else (.03, .03, 1), holes, SPUN, [mod * .14 / .065] + [1] * n, polar_uv=R)
    return s


def pinion(s, g, span, seg=1):
    a, b = z(span[1]), z(span[0])
    return s.slab(gear(g, .9, 1.1), a, b, (.03, .03, 1), None if LEAN else (.03, .03, 1), mats=('steel_polished',) * 4)


def arbor(s, r, back, front, piv, mb=3.32, mf=-.2, c=(0, 0), segs=24):
    """Staff with a shoulder and a fine burnished pivot at each end. Heights in m."""
    cone = min(.16, (r - piv) * 1.2)
    p = [(0, mb), (piv * .8, mb), (piv, mb - .03), (piv, back + cone * .3), (piv + .02, back + cone * .2), (r - .02, back - .01), (r, back - .04),
         (r, front + .04), (r - .02, front + .01), (piv + .02, front), (piv, front - .03), (piv, mf), (0, mf)]
    return s.turn([(q, z(h)) for q, h in p], 'steel_polished', segs, c)


def jewel(s, at, r, top, thick=.42, hole=.23, segs=48):
    """Ruby with a turned oil sink and a hole for the pivot; the sink's rim and the stone's edge are both rounded."""
    h, c = r * hole, r * .66
    cup = [(h + (c - h) * t, top + .17 * r / .5 * (1 - t ** 2.1)) for t in np.linspace(0, 1, 9)]
    prof = [*cup, (c + .02, top - .004), (r - .07, top), (r - .025, top + .018), (r, top + .06), (r, top + thick - .03), (r - .03, top + thick), (h, top + thick), cup[0]]
    s.turn(prof, 'ruby', segs, at)


def chaton(s, at, r, top, wide=.34, segs=64, depth=.55, bore=.34, screws=()):
    """Gold setting pressed into the bridge: a flat land notched for its screws, a polished bowl down to the stone, a lip
    burnished over it, and a gold floor underneath that sends the light back up through the ruby."""
    R, w = r + wide, r + .02 + wide * .46
    bowl = [(r + .02 + (w - r - .02) * q, top + .02 + .045 * (1 - q) ** 1.8) for q in np.linspace(0, 1, 3 if LEAN else 8)]
    prof = [(r - .03, top + .075), (r - .005, top + .058), *bowl, (w + .03, top + .02), (w + .03, top + depth), (r * bore, top + depth), (r * bore, top + depth - .05),
            (r + .005, top + depth - .05), (r + .005, top + .11), (r - .03, top + .075)]
    s.turn(prof, ['chaton'] * (len(prof) - 5) + ['gold_satin'] * 2 + ['chaton'], segs, at)
    out = scallop(R, r + SCREW_D, SCREW_S, screws, True, 5 if LEAN else 14, 360 / segs)
    e = min(.03, wide * .12)
    s.slab(np.array(out) + at, top, top + depth, (e, e, 1 if LEAN else 3), None, [np.array(common.circle(w, segs)) + at], ('chaton',) * 4, caps=(True, False))


def lever():
    """Plan of the pallet fork in its own frame (fork towards +x), and the frames of its two stones: tip and direction.
    Each stone is placed where a tooth locks on it with the lever at rest, then turned back into the lever's frame."""
    rot = lambda p, a: (p[0] * math.cos(a) - p[1] * math.sin(a), p[0] * math.sin(a) + p[1] * math.cos(a))
    st = []
    for sg in (1, -1):                                                     # exit stone, entry stone
        x, y = polar(ESCAPE_R - LOCK, sg * LOCK_AT)
        st.append((rot((x - ESCAPE_D, y), -sg * LEVER), sg * LOCK_AT + DRAW - sg * LEVER))
    H = lambda i, u, v: add(st[i][0], rot((u, v), st[i][1]))
    horn = [(2.80, .155), (2.88, .33), (2.80, .51), (2.52, .47), (2.24, .33), (1.98, .17), (1.6, .135), (1.1, .13), (.68, .16)]
    ex = [*horn, *smooth([(.68, .16), (.40, .27), (.12, .72), (-.20, 1.35), H(0, .78, -.11)], 5)[1:], H(0, .78, .37), H(0, .34, .37), H(0, .34, -.11), *smooth([H(0, .34, -.11), (-.46, 1.25), (-.31, .62), (-.33, .12)], 5)[1:]]
    en = [*smooth([(-.33, -.12), (-.33, -.55), (-.50, -1.05), H(1, .34, .37)], 5), H(1, .34, -.11), H(1, .78, -.11), *smooth([H(1, .78, .37), (-.05, -1.1), (.14, -.66), (.40, -.27), (.68, -.16)], 5), *[(x, -y) for x, y in horn[-2::-1]]]
    return soften([(2.34, -.155), (2.34, .155), *ex, *en], .07, n=4, tol=30), st


SCREW_D, SCREW_S = .47, .213                                       # chaton screws: distance from the stone's edge, radius of their sinks


def build(spec, ctx):
    global LEAN
    film = ctx.lod == 'film'
    LEAN = not film
    pick = lambda a, b: a if film else b
    step, seg, segs = pick(2.0, 5), pick(3, 1), pick(192, 64)
    k = spec['diameter'] / 39
    kz = min(k, (GLASS.get(spec['id'], 99) - AIR) / HIGHEST)
    parts = {}

    def part(name, at=(0, 0)):
        o = common.empty(name, ctx.root, (at[0] * k, at[1] * k, 0))
        o.scale = (k, k, kz)
        o['k'], o['kz'], o['home'] = k, kz, o.location[:]
        parts[name] = o
        return o

    shifted = lambda s, at, rot=0.0: Matrix.Translation((at[0], at[1], 0)) @ Matrix.Rotation(rot, 4, 'Z')
    BRIDGE = ('bridge', 'bridge_bevel', 'bridge_side', 'bridge_side')
    TRAIN = (f"bridge_{spec['id']}", *BRIDGE[1:]) if film else BRIDGE     # carries this watch's own lettering
    F, P = tuple(CAL['SCREWS'][6]['at']), tuple(CAL['SCREWS'][7]['at'])
    centre, bal = AX['centre'], AX['balance']
    barrel_o, train_o = outlines(step)
    cock_o, cd, cl = cock_outline(step)

    # ---- mainplate: perlage, pockets for the balance and the barrel, a stepped and bevelled rim, motion work underneath
    o = part('mainplate')
    s = Solid(['plate', 'brass_polished', 'bridge_side', 'brass', 'steel_grained', 'steel_polished', 'ruby', 'chaton'])
    pockets = [common.circle(5.48, pick(160, 64), bal), common.circle(7.05, pick(180, 64), AX['barrel'])]
    s.slab(common.circle(PLATE_R - .28, segs), z(0), z(-POCKET), (.07, .06, pick(2, 1)), None, pockets, ('plate', 'brass_polished', 'bridge_side', 'plate'), caps=(True, False))
    s.slab(common.circle(PLATE_R, segs), z(-POCKET), 0, (.06, .06, pick(2, 1)), (.12, .12, pick(2, 1)), mats=('plate', 'brass_polished', 'bridge_side', 'plate'))
    for n in ('third', 'fourth', 'escape', 'pallet'):         # lower jewels, set flush in the plate
        lvl = -POCKET if n == 'pallet' else 0
        jewel(s, AX[n], .46, z(lvl + .03), .2, .3, pick(32, 16))
        s.turn(rounded(.47, .58, z(lvl + .035), z(lvl - .1), .02), 'brass_polished', pick(32, 16), AX[n])
        s.turn([(0, -.05), (.46, -.05), (.46, .05), (.40, .07), (.12, .07), (0, .03)], 'ruby', pick(24, 12), AX[n])
    rest = angle_to(AX['pallet'], bal)
    for sg in (1, -1):                                          # banking pins
        s.turn([(0, z(LV['pallet'] + .12)), (.08, z(LV['pallet'] + .12)), (.11, z(LV['pallet'] + .08)), (.11, z(-POCKET))], 'steel_polished', 12,
               add(AX['pallet'], polar(1.72, rest + sg * (LEVER + math.atan2(.27, 1.70)))))
    pal_y = ('brass', 'brass_polished', 'brass_polished', 'brass')
    s.slab(gear('hourWheel'), .04, .26, (.02, .02, 1), (.03, .03, 1), [common.circle(.95, 24)], pal_y)
    s.turn(rounded(.55, .94, .04, .36, .03), 'brass_polished', 32)
    s.slab(np.array(gear('minuteWheel')) + AX['minuteWheel'], .04, .22, (.02, .02, 1), (.03, .03, 1), mats=pal_y)
    cover = soften([(8.0, -2.7), (14.1, -3.5), (14.5, 1.3), (12.0, 3.5), (8.5, 2.5), (7.2, .1)], .9)
    s.slab(cover, .02, .30, None, (.10, .08, pick(3, 1)), mats=('steel_grained', 'steel_polished', 'steel_polished', 'steel_grained'))
    s.turn([(0, 0), (.95, 0), (.95, .05), (.9, .08), (.56, .08), (.5, .05), (0, .05)], 'chaton', 32, bal)
    s.object('mainplate_mesh', o)

    # ---- barrel: toothed drum, lid that lifts off, mainspring inside
    o = part('barrel', AX['barrel'])
    s = Solid(['brass', 'brass_polished', 'steel_polished'])
    a, b = LV['barrelTeeth']
    s.slab(gear('barrel'), z(b), z(a), (.024, .024, 1), None if LEAN else (.024, .024, 1), mats=SPUN, polar_uv=6)
    s.turn([(1.2, z(b) - .005), (1.25, z(b + .05)), (5.7, z(b + .05)), (5.78, z(b) - .005)], ['brass_polished', 'brass', 'brass_polished'], segs)
    s.turn([(6.42, z(a)), (6.42, z(.30)), (6.38, z(.25)), (6.09, z(.25)), (6.05, z(.29)), (6.05, z(a) + .001), (0, z(a) + .001)], ['brass_polished'] * 5 + ['brass'], segs)
    s.turn([(q, z(h)) for q, h in [(0, LV['keyless'][1]), (.62, LV['keyless'][1]), (.62, 1.62), (1.1, 1.6), (1.15, 1.55), (1.15, .30), (.55, .28), (.55, -.05), (0, -.05)]], 'steel_polished', 32)
    s.object('barrel_mesh', o)
    s = Solid(['spring'])
    n = pick(1100, 260)
    t = np.linspace(0, 1, n)
    ribbon(s, 1.35 + (5.86 - 1.35) * t, t * 18.5 * TAU, z(1.16), z(.36), .12)
    s.object('mainspring', o, sharp=40)
    s = Solid(['brass', 'brass_polished'])
    s.turn([(1.22, z(.30)), (5.96, z(.30)), (6.0, z(.27)), (6.0, z(.19)), (5.94, z(.15)), (4.6, z(.15)), (4.55, z(.12)), (1.9, z(.12)), (1.85, z(.15)), (1.25, z(.15)), (1.22, z(.18)), (1.22, z(.30))],
           ['brass', 'brass_polished', 'brass_polished', 'brass_polished', 'brass', 'brass_polished', 'brass', 'brass_polished', 'brass', 'brass_polished'], segs)
    lid = s.object('barrel_lid', o)
    lid['lift'] = 4.5

    # ---- going train
    o = part('centreWheel')
    s = wheel('centreWheel', LV['centreWheel'], 5, .50, 1.05, .52, seg)
    s.turn([(.42, z(2.06)), (.62, z(2.06)), (.70, z(2.02)), (.74, z(1.88))], 'steel_black', 40)
    pinion(s, 'centrePinion', LV['centrePinion'])
    arbor(s, .42, 2.78, -.0, .13, 3.30, -2.18)
    s.turn([(0, z(1.0)), (.42, z(1.0)), (.42, .34), (.38, .38), (0, .38)], 'steel_polished', 24)
    s.object('centreWheel_mesh', o)

    o = part('thirdWheel', AX['third'])
    s = wheel('thirdWheel', LV['thirdWheel'], 5, .42, .74, .42, seg, a0=.3)
    s.turn([(.22, z(2.50)), (.40, z(2.50)), (.47, z(2.46)), (.50, z(2.33))], 'steel_black', 32)
    pinion(s, 'thirdPinion', LV['thirdPinion'])
    arbor(s, .24, 2.78, .04, .11)
    s.object('thirdWheel_mesh', o)

    o = part('fourthWheel', AX['fourth'])
    s = wheel('fourthWheel', LV['fourthWheel'], 5, .40, .72, .38, seg)
    s.turn([(.2, z(1.56)), (.38, z(1.56)), (.45, z(1.52)), (.48, z(1.38))], 'steel_black', 32)
    pinion(s, 'fourthPinion', LV['fourthPinion'])
    arbor(s, .22, 2.78, .04, .11)
    s.turn([(.2, z(.1)), (.2, .60), (.18, .62), (0, .62)], 'steel_polished', 16)      # carries the seconds hand
    s.object('fourthWheel_mesh', o)

    o = part('escapeWheel', AX['escape'])
    s = Solid(['steel_black', 'steel_polished', 'steel_grained'])
    pr = [(-.16, 1.74), (.02, 1.92), (.20, 2.28), (.30, ESCAPE_R), (.40, TOOTH_R), (.335, 2.22), (.285, 1.98), (.24, 1.74)]   # club teeth, undercut so that only the tip locks
    q = escape_phase()
    s.slab([polar(r, q + (i + f) * TAU / ESCAPE_TEETH) for i in range(ESCAPE_TEETH) for f, r in pr], z(LV['escapeWheel'] + .06), z(LV['escapeWheel'] - .06),
           (.035, .03, pick(2, 1)), (.02, .02, 1), windows(1.46, .52, 5, .09, .13, .12, q), ('steel_grained', 'steel_black', 'steel_polished', 'steel_grained'), [.6] + [1] * 5)
    s.turn([(.15, z(2.22)), (.28, z(2.22)), (.33, z(2.18)), (.34, z(2.06))], 'steel_black', 24)
    pinion(s, 'escapePinion', LV['escapePinion'])
    arbor(s, .16, 2.80, .04, .08)
    s.object('escapeWheel_mesh', o)

    # ---- lever: a slim fork with horns and guard pin, two ruby stones set in slots
    o = part('palletFork', AX['pallet'])
    s = Solid(['steel_grained', 'steel_black', 'steel_polished', 'ruby'])
    fork, stones = lever()
    zl = z(LV['pallet'])
    s.slab(fork, zl - .08, zl + .07, (.04, .035, pick(3, 1)), (.02, .02, 1), mats=('steel_grained', 'steel_black', 'steel_polished', 'steel_polished'))
    s.turn(rounded(0, .27, zl - .15, zl, .04), 'steel_black', 24)
    s.slab([(1.95, -.08), (2.40, -.05), (2.57, -.02), (2.57, .02), (2.40, .05), (1.95, .08)], z(1.80), z(1.70), (.012, .012, 1), (.012, .012, 1), mats=('steel_polished',) * 4)   # guard dart, held by its pin
    s.turn([(0, zl - .10), (.045, zl - .10), (.06, zl - .085), (.06, z(1.67)), (0, z(1.67))], 'steel_polished', 12, (2.10, 0))
    arbor(s, .15, 2.24, -POCKET + .06, .08, 2.52, -POCKET - .15)
    for at, turn in stones:                                       # the end face slopes, and drives the lever as a tooth slides off it
        st = Solid(['ruby']).slab([(0, 0), (.92, 0), (.92, .26), (-.10, .26)], -.10, .09, (.015, .015, 1), (.015, .015, 1), mats=('ruby',) * 4)
        s.add(st, Matrix.Translation((*at, zl)) @ Matrix.Rotation(turn, 4, 'Z'))
    s.object('palletFork_mesh', o)

    # ---- balance: turned rim with a groove, two bevelled arms, fourteen gold timing screws, double roller and impulse pin
    o = part('balance', bal)
    s = Solid(['gilt', 'brass_polished', 'steel_polished', 'steel_black', 'ruby', 'steel_satin', 'chaton', 'gold_satin'])
    a, b = z(LV['balanceRim'][1]), z(LV['balanceRim'][0])
    R, r = BALANCE_R, 4.34
    prof = [(r, a + .05), (r + .05, a), (r + .20, a), (r + .215, a + .018), (r + .245, a + .018), (r + .26, a), (R - .06, a), (R, a + .06), (R, b - .06), (R - .06, b), (r + .05, b), (r, b - .05), (r, a + .05)]
    s.turn(prof, ['brass_polished', 'gilt', 'brass_polished', 'brass_polished', 'brass_polished', 'gilt', 'brass_polished', 'brass_polished', 'brass_polished', 'gilt', 'brass_polished', 'brass_polished'], segs)
    side = [(4.42, .46), (4.1, .37), (3.4, .29), (2.0, .31), (1.35, .44), (.98, .72), (.70, .94)]
    arm = np.vstack([side[:1], smooth(side[1:], 4)])
    arms = np.vstack([arm, (arm * (-1, 1))[::-1], arm * (-1, -1), (arm * (1, -1))[::-1]])
    s.slab(arms, a + .05, b - .08, (.07, .06, seg), (.04, .04, 1), mats=('gilt', 'brass_polished', 'brass_polished', 'gilt'))
    zm = (a + b) / 2
    ts = Solid(['chaton', 'gold_satin', 'steel_satin']).add(screw(.185, 0, .34, 0, .16, 'chaton', n=pick(24, 12), cham=.035))
    ts.turn([(.09, .34), (.09, .56)], 'chaton', 10)
    for i in range(14):
        th = i / 14 * TAU + TAU / 28
        s.add(ts, Matrix.Rotation(th, 4, 'Z') @ Matrix.Translation((R + .36, 0, zm)) @ Matrix.Rotation(-math.pi / 2, 4, 'Y') @ Matrix.Rotation(.9 * i, 4, 'Z'))
    s.turn([(q, z(h)) for q, h in [(0, 3.77), (.04, 3.77), (.05, 3.74), (.05, 3.64), (.12, 3.56), (.17, 3.52), (.17, 3.50), (.50, 3.50), (.53, 3.47), (.53, 3.27), (.50, 3.24), (.62, 3.20), (.62, 2.80), (.34, 2.74),
                                   (.30, 2.70), (.30, 2.34), (.82, 2.34), (.84, 2.32), (.84, 2.18), (.82, 2.16), (.26, 2.16), (.26, 1.60), (.17, 1.55), (.17, -.12), (.05, -.2), (.05, -.45), (0, -.45)]], 'steel_polished', pick(48, 24))
    # the table roller lies behind the fork and hangs its ruby pin into the slot; the small safety roller lies in front of
    # it, with a crescent that lets the guard dart by while the pin is in the fork
    way = angle_to(bal, AX['pallet'])
    s.slab(scallop(.84, .84, .17, [way / DEG], True, pick(12, 6), pick(6, 15)), z(1.84), z(1.66), (.02, .02, 1), (.02, .02, 1), mats=('steel_polished', 'steel_black', 'steel_black', 'steel_polished'))
    s.turn([(q, z(h)) for q, h in [(0, 2.36), (.10, 2.36), (.10, 1.90), (.08, 1.88), (0, 1.88)]], 'ruby', 16, polar(PIN_R, way))
    s.object('balance_mesh', o)

    # ---- hairspring: rebuilt by pose() as the balance winds and unwinds it
    o = part('hairspring', bal)
    s = Solid(['blued_spring'])
    n = pick(900, 300)
    t = np.linspace(0, 1, n)
    ribbon(s, *coil(t, 0), z(LV['hairspring'][1]), z(LV['hairspring'][0]), .042)
    h = s.object('hairspring_coil', o, sharp=40)
    h['coil'] = n
    s = Solid(['steel_polished'])
    s.turn([(q, z(m)) for q, m in [(0, 3.62), (.17, 3.62), (.17, 3.24), (.14, 3.21), (0, 3.21)]], 'steel_polished', 20, polar(HAIR['r1'], HAIR['a1']))
    s.object('stud', o)

    # ---- cock with its foot, regulator and swan neck
    o = part('balanceCock')
    s = Solid(['bridge', 'bridge_bevel', 'bridge_side', 'steel_black', 'steel_polished', 'steel_grained', 'blued_screw', 'blued_slot', 'steel_satin', 'dark', 'brass_polished'])
    sink = lambda r, at, n=pick(72, 28): common.circle(r, n, at)
    a, b = z(LV['cock'][1]), z(LV['cock'][0])
    s.slab(cock_o, a, b, (.26, .20, seg), (.05, .05, 1), [sink(.93, bal), sink(.76, F)], BRIDGE, [1, .4, .4])
    foot = [p for p in inset(cock_o, .10) if (p[0] - F[0]) * math.cos(cd) + (p[1] - F[1]) * math.sin(cd) < 1.75]
    s.slab(foot, b - .001, z(0), (.0001, .0001, 1), (.05, .05, 1), mats=('bridge_side',) * 4)
    s.turn([(0, z(LV['cock'][1] - .42)), (.78, z(LV['cock'][1] - .42))], 'bridge_side', 32, F)          # floor of the screw's sink
    s.turn([(0, z(LV['cock'][1] - .47)), (.95, z(LV['cock'][1] - .47))], 'bridge_side', 32, bal)
    back = angle_to(bal, F)
    loc = lambda u, v: add(bal, (u * math.cos(back) - v * math.sin(back), u * math.sin(back) + v * math.cos(back)))
    for v in (1.6, -1.6):                                                                                # dowels
        s.turn([(0, a - .03), (.24, a - .03), (.28, a + .01), (.28, a + .1)], 'steel_polished', 24, loc(cl - .8, v))
    # regulator, with a drop-shaped tail
    ring = arc((0, 0), 1.46, 18, 342, step * 2)
    tail = [(1.75, -.24), (2.6, -.13), (3.6, -.09), (4.0, -.17), (4.35, -.20), (4.72, -.12), (5.05, 0)]
    reg = np.array([loc(*p) for p in [*ring, *tail, *[(x, -y) for x, y in tail[-2::-1]]]])
    s.slab(reg, a - .15, a - .005, (.05, .045, seg), None, [sink(1.0, bal)], ('steel_grained', 'steel_black', 'steel_polished', 'steel_polished'))
    # curb pins: a short arm of the regulator holds the outer coil between them
    ca = ha = HAIR['a1'] - back
    ca -= .62
    arm = strip([(*polar(1.35, ca - .06), .17), (*polar(2.2, ca - .02), .12), (*polar(2.9, ca), .12), (*polar(3.38, ca), .15)])
    s.slab(np.array([loc(*p) for p in arm]), a - .12, a - .005, (.045, .04, seg), None, mats=('steel_grained', 'steel_black', 'steel_polished', 'steel_polished'))
    for dr in (-.075, .075):
        s.turn([(0, a - .135), (.032, a - .135), (.045, a - .12), (.045, z(3.24)), (.03, z(3.225)), (0, z(3.225))], 'brass_polished', pick(16, 8), add(bal, polar(3.336 + dr, back + ca)))
    # stud carrier, reaching over the edge of the cock to the pinned end of the spring
    car = strip([(*polar(1.7, ha - .34), .26), (*polar(2.3, ha - .16), .20), (*polar(2.9, ha - .02), .24), (*polar(3.36, ha), .33), (*polar(3.55, ha), .30)])
    s.slab(np.array([loc(*p) for p in car]), a - .10, a - .005, (.045, .04, seg), None, mats=('steel_grained', 'steel_black', 'steel_polished', 'steel_polished'))
    s.turn([(q, h) for q, h in [(0, a - .16), (.12, a - .16), (.15, a - .13), (.15, z(3.5)), (0, z(3.5))]], 'steel_polished', 20, add(bal, polar(HAIR['r1'], HAIR['a1'])))
    # swan neck: presses the regulator's tail against a micrometer screw
    sw = strip([(*loc(7.55, .05), .46), (*loc(7.05, .42), .40), (*loc(6.4, .84), .19), (*loc(5.5, 1.04), .125), (*loc(4.6, 1.06), .11), (*loc(3.95, .92), .10), (*loc(3.72, .56), .095), (*loc(4.02, .31), .085), (*loc(4.32, .29), .08)])
    s.slab(sw, a - .17, a - .015, (.05, .05, seg), (.02, .02, 1), mats=('steel_black', 'steel_black', 'steel_polished', 'steel_polished'))
    s.add(screw(.36, a - .25, .09, 0, n=pick(32, 16), cham=.05), shifted(s, loc(7.42, .12), .7))
    s.slab(soften([loc(4.02, -.62), loc(4.68, -.62), loc(4.68, -1.18), loc(4.02, -1.18)], .10), a - .215, a, (.05, .05, seg), None, mats=('steel_black',) * 4)
    M = Matrix.Translation((*loc(4.35, 0), a - .105)) @ Matrix.Rotation(back, 4, 'Z') @ Matrix.Rotation(-math.pi / 2, 4, 'X')  # its axis lies across the cock
    mic = Solid(['blued_screw', 'blued_slot', 'steel_satin', 'steel_polished']).add(screw(.125, 1.50 - 3.0, .18, .4, .15, n=pick(24, 12), cham=.025))
    mic.turn([(.065, -1.33), (.065, -.24), (.03, -.20), (0, -.20)], 'steel_polished', 12)
    s.add(mic, M)
    # the index: fine cuts filled with black, a plus and a minus
    for i in range(-5, 6):
        c, h, w = 2.1 * i * DEG, .34 if i % 5 == 0 else .20, .012
        s.slab([loc(q * math.cos(c) - v * math.sin(c), q * math.sin(c) + v * math.cos(c)) for q, v in ((5.2, -w), (5.2 + h, -w), (5.2 + h, w), (5.2, w))], a - .004, a + .001, mats=('dark',) * 4)
    s.object('balanceCock_mesh', o)

    # ---- bridges, standing on pillars at the plate's edge
    o = part('bridges')
    s = Solid(list(dict.fromkeys([*BRIDGE, *TRAIN])))
    a, b = z(LV['bridge'][1]), z(LV['bridge'][0])
    J = {n: j for n, j in zip(('centre', 'third', 'fourth', 'escape', 'pallet', 'balance'), CAL['JEWELS'])}
    wide = lambda n: .17 if n == 'escape' else .34
    J['escape'] = {**J['escape'], 'r': .38}
    seat = lambda n: J[n]['r'] + wide(n) + .035
    small = {'centre': (100, 220, 340), 'third': (35, 155, 275), 'fourth': (90, 210, 330)}        # three screws hold each large chaton
    # the bridge is bored for a chaton, and bored again at its rim for the screws
    bore = lambda n: np.array(scallop(seat(n), J[n]['r'] + SCREW_D, SCREW_S, small.get(n, ()), False, pick(14, 5), pick(4, 15))) + AX[n]
    b_sc, t_sc = SCREWS['barrel'], SCREWS['train']
    s.slab(barrel_o, a, b, (.26, .20, seg), (.05, .05, 1), [sink(.77, p) for p in b_sc] + [sink(.66, AX['barrel'])], BRIDGE, [1] + [.4] * len(b_sc) + [.2])
    s.slab(train_o, a, b, (.26, .20, seg), (.05, .05, 1), [bore(n) for n in ('centre', 'third', 'fourth', 'escape')] + [sink(.77, p) for p in t_sc], TRAIN, [1, .2, .2, .2, .15] + [.4] * len(t_sc))
    for p in b_sc + t_sc: s.turn([(0, a + .40), (.79, a + .40)], 'bridge_side', 32, p)
    for n in ('centre', 'third', 'fourth', 'escape'): s.turn([(0, b - .03), (seat(n) + .02, b - .03)], 'bridge_side', 32, AX[n])
    for n, at in small.items():
        for q in at: s.turn([(0, a + .10), (SCREW_S + .012, a + .10)], 'bridge_side', pick(24, 10), add(AX[n], polar(J[n]['r'] + SCREW_D, q * DEG)))
    for a0, a1 in ((-13.6, 23), (84, 116.6), (-126.5, -16.4)):
        s.slab(soften(arc((0, 0), 14.88, a0, a1, step) + arc((0, 0), 13.15, a1, a0, step), .3), b - .001, z(0), (.0001, .0001, 1), (.05, .05, 1), mats=('bridge_side',) * 4)
    # pallet cock: a small polished-edged finger
    d = angle_to(AX['pallet'], P) / DEG
    cap = soften([*arc(P, .82, d - 100, d + 100, 10), *arc(AX['pallet'], .64, d + 118, d + 242, 10)], .3)
    a2, b2 = z(LV['palletBridge'][1]), z(LV['palletBridge'][0])
    s.slab(cap, a2, b2, (.09, .08, seg), (.03, .03, 1), [sink(J['pallet']['r'] + .01, AX['pallet'], 40)], BRIDGE, [1, .4])
    s.turn([(.62, b2), (.62, z(-POCKET))], 'bridge_side', 24, P)
    s.object('bridges_mesh', o)
    if not film:                                                     # the browser cannot cut the lettering into the stripes
        e = Solid([f"engraving_{spec['id']}"])
        h = 16.3
        e.v, e.f, e.mi, e.uv = [(-h, -h, a - .006), (-h, h, a - .006), (h, h, a - .006), (h, -h, a - .006)], [(0, 1, 2, 3)], [0], [(1, 0), (1, 1), (0, 1), (0, 0)]
        e.object('engraving', o)

    # ---- winding: ratchet and crown wheel with sunray faces, click and its spring
    o = part('keyless')
    a, b = z(LV['keyless'][1]), z(LV['keyless'][0])
    ph = 163 * DEG - 21.5 * TAU / 48                                  # a gap waits for the click's beak
    ph2 = mesh_phase(ph, 48, AX['barrel'], 32, AX['crownWheel'])
    for g, at, phase, inner in (('ratchet', AX['barrel'], ph, 1.55), ('crownWheel', AX['crownWheel'], ph2, 1.25)):
        s = Solid(['steel_sunray', 'steel_black', 'steel_polished'])
        root = pitch(g) - .2 * .9
        s.slab(gear(g, .8, .9, phase), a, b, (.05, .05, pick(2, 1)), None if LEAN else (.03, .03, 1), [common.circle(root - .17, segs)], ('steel_black', 'steel_black', 'steel_black', 'steel_polished'), [1, .4])
        s.turn([(root - .165, a + .06), (root - .20, a + .035), (inner + .06, a + .035), (inner, a - .02), (inner - .07, a - .035), (0, a - .035)][::-1],
               ['steel_black', 'steel_black', 'steel_black', 'steel_sunray', 'steel_black'], segs)
        s.object(g, o, (*at, 0))
    s = Solid(['steel_grained', 'steel_black', 'steel_polished'])
    C = SCREWS['click'][0]
    beak = add(AX['barrel'], polar(4.70, 163 * DEG))
    g = pick(6, 2)                                                 # everything flows but the beak, which is filed square
    cl_ = [*arc((0, 0), .53, 78, 278, pick(3, 15)), *smooth([(.30, -.40), (.55, -.21), (.88, -.02), (1.3, .17), (1.72, .30), (1.98, .33)], g), (2.11, .16), (2.18, -.01), (2.29, -.01),
           *smooth([(2.40, .18), (2.46, .46), (2.32, .73), (1.95, .89), (1.4, .87), (.80, .70), (.35, .55)], g)]
    L = dist(C, beak); rot = angle_to(C, beak)
    cl_ = np.array([add(C, (x * L / 2.235 * math.cos(rot) - y * math.sin(rot), x * L / 2.235 * math.sin(rot) + y * math.cos(rot))) for x, y in soften(cl_, .045, n=pick(4, 2))])
    s.slab(cl_, a, b + .03, (pick(.06, .04), .05, seg), (.02, .02, 1), mats=('steel_grained', 'steel_black', 'steel_polished', 'steel_polished'))
    # the spring lies along the click's flank and touches it with a rounded pad
    S = SCREWS['spring'][0]
    fl, up = add(C, (1.30 * math.cos(rot) - .87 * math.sin(rot), 1.30 * math.sin(rot) + .87 * math.cos(rot))), polar(1, rot)
    fl = min(map(tuple, cl_), key=lambda p: dist(p, fl))
    on = lambda u, v: (fl[0] + u * up[0] - v * up[1], fl[1] + u * up[1] + v * up[0])
    sp = strip([(S[0] - .30, S[1] - .22, .40), (S[0] + .12, S[1] + .10, .42), (-2.50, 9.94, .20), (-1.78, 10.12, .115), (-1.06, 9.72, .10), (-.76, 8.95, .09), (*on(1.25, .40), .08), (*on(.55, .20), .08), (*on(.05, .125), .105), (*on(-.08, .125), .105)])
    s.slab(sp, a + .05, b + .02, (.045, .04, seg), (.02, .02, 1), mats=('steel_grained', 'steel_black', 'steel_polished', 'steel_polished'))
    s.object('click', o)

    # ---- jewels in gold chatons; the balance has a domed endstone
    o = part('jewels')
    s = Solid(['ruby', 'chaton', 'gold_satin'])
    js = pick(64, 24)
    for n, j in J.items():
        t = z(j['level'])
        if n == 'balance':
            chaton(s, bal, j['r'], t - .05, segs=js, depth=.44, bore=.12)
            R = j['r'] - .005                                      # a cabochon: one continuous curve from crown to girdle
            s.turn([(R * math.sin(q), t + .10 - .27 * math.cos(q) ** .8) for q in np.linspace(0, math.pi / 2, pick(18, 7))[:-1]] + [(R, t + .10), (R, t + .28), (R - .03, t + .31), (0, t + .31)], 'ruby', js, bal)
        elif j['chaton']:
            chaton(s, AX[n], j['r'], t - .035, wide(n), js, screws=small.get(n, ()))
            jewel(s, AX[n], j['r'], t + .035, segs=js)
        else:
            jewel(s, AX[n], j['r'], t - .02, .24, segs=js)
    s.object('jewels_mesh', o)

    # ---- screws
    o = part('screws')
    s = Solid(['blued_screw', 'blued_slot', 'steel_satin'])
    n = pick(48, 20)
    seen = [(p, .70, LV['bridge'][1] + .05, .42, .8) for p in b_sc] + [(p, .70, LV['bridge'][1] + .05, .42, 0) for p in t_sc[2:]] + [(p, .70, LV['bridge'][1] + .05, .42, .8) for p in t_sc[:2]]
    seen += [(F, .70, LV['cock'][1] + .05, .42, 1.2), (P, .46, LV['palletBridge'][1] + .17, .17, .8), (C, .40, LV['keyless'][1] + .13, .13, .5), (S, .32, LV['keyless'][1] + .08, .13, .5),
             (AX['barrel'], 1.12, LV['keyless'][1] + .27, .24, 0), (AX['crownWheel'], .92, LV['keyless'][1] + .24, .21, 0)]
    for i, (p, r, m, dp, sh) in enumerate(seen):
        big = r > .8
        s.add(screw(r, z(m), dp, 0, .15 if big else .17, shank=sh, n=n + (24 if big and film else 0), cham=.10 if big else .07), shifted(s, p, (i * 47 + 20) * DEG))
    for n_, at in small.items():                                    # flat black-polished heads, flush with the chaton they clamp
        for i, q in enumerate(at):
            s.add(screw(.185, z(LV['bridge'][1]) - .035, .13, 0, .17, n=pick(32, 12), cham=.028, dome=.01), shifted(s, add(AX[n_], polar(J[n_]['r'] + SCREW_D, q * DEG)), at[0] + i * 1.9))
    s.object('screws_mesh', o)

    pose(parts, 0.0)
    bpy.context.view_layer.update()
    low = kz * max(-v[2] for p in parts.values() for c in p.children for v in c.bound_box)
    assert low < GLASS.get(spec['id'], 99) - .12, f'the calibre touches the caseback glass: {low:.3f}'
    return parts


_S = [s['at'] for s in CAL['SCREWS']]
# Two bridge screws of the old layout stood under the crown wheel and inside the ratchet's teeth; the first moves clear, the
# second becomes the click's pivot.
SCREWS = {'barrel': [polar(13.35, 21.5 * DEG), tuple(_S[1])], 'train': [tuple(p) for p in _S[3:6]], 'click': [tuple(_S[2])], 'spring': [(-3.15, 9.25)]}


# ---------------------------------------------------------------- springs and motion
def coil(t, theta):
    """Radius and angle along the hairspring when the balance stands at theta: the stud end stays, the collet end turns."""
    return HAIR['r0'] + (HAIR['r1'] - HAIR['r0']) * t, HAIR['a1'] - (1 - t) * (HAIR['turns'] * TAU - theta)


def ribbon_co(r, a, z0, z1, w):
    c, s_ = np.cos(a), np.sin(a)
    ring = lambda q, h: np.stack([q * c, q * s_, np.full_like(r, h)], 1)
    return np.stack([ring(r - w / 2, z0), ring(r + w / 2, z0), ring(r + w / 2, z1), ring(r - w / 2, z1)], 1).reshape(-1, 3)


def ribbon(s, r, a, z0, z1, w):
    b, n = len(s.v), len(r)
    s.v.extend(map(tuple, ribbon_co(r, a, z0, z1, w)))
    u = np.concatenate([[0], np.cumsum(np.hypot(np.diff(r * np.cos(a)), np.diff(r * np.sin(a))))]) / 10
    m = s.names[0]
    for i in range(n - 1):
        for e in range(4):
            f, v = (e + 1) % 4, e * .03
            s.face((b + i * 4 + e, b + i * 4 + f, b + i * 4 + 4 + f, b + i * 4 + 4 + e)[::-1], m, ((u[i + 1], v), (u[i + 1], v + .02), (u[i], v + .02), (u[i], v)))
    s.face((b, b + 1, b + 2, b + 3), m, [(0, 0)] * 4); s.face(tuple(b + n * 4 - 1 - i for i in range(4)), m, [(0, 0)] * 4)


def mesh_phase(phi, na, a, nb, b):
    """Rotation of gear B so that its gap meets A's tooth on the line of centres."""
    al = angle_to(a, b)
    return al + math.pi - (.5 - (al - phi) * na / TAU) * TAU / nb


TOOTH_R = ESCAPE_R - .015                                          # the locking tip of a club tooth


def escapement(beats):
    """Balance angle, lever angle and steps of the escape wheel after so many beats. The three follow from one another: the
    impulse pin carries the lever while it is in the fork, and the lever lets a tooth go once it has cleared the lock."""
    n, th = round(beats), math.sin(beats * math.pi) * 270 * DEG
    way = 1 if n % 2 == 0 else -1
    phi = math.atan2(-PIN_R * math.sin(th), BOB - PIN_R * math.cos(th)) if abs(th) < 60 * DEG else -math.copysign(1, th)
    phi = max(-LEVER, min(LEVER, phi))
    p = (LEVER - way * phi) / (2 * LEVER)
    # drawing the stone out pushes the wheel back a hair, then the tooth drives the lever, drops on the other stone and
    # is let in by its draw
    q = min(1, max(0, (p - .24) / .60))
    return th, phi, n - .06 * min(1, p / .24, (1 - p) / .20) + q * q * (3 - 2 * q)


def going_train(steps):
    """Angles of the wheels after the escape wheel has made so many steps of half a tooth."""
    N = lambda g: GEAR[g][0]
    fourth = -(steps / BEATS / 60) * TAU
    third = mesh_phase(fourth, N('fourthPinion'), AX['fourth'], N('thirdWheel'), AX['third'])
    centre = mesh_phase(third, N('thirdPinion'), AX['third'], N('centreWheel'), AX['centre'])
    barrel = mesh_phase(centre, N('centrePinion'), AX['centre'], N('barrel'), AX['barrel'])
    escape = mesh_phase(fourth, N('fourthWheel'), AX['fourth'], N('escapePinion'), AX['escape'])
    return dict(barrel=barrel, centreWheel=centre, thirdWheel=third, fourthWheel=fourth, escapeWheel=escape)


def escape_phase():
    """Turns the escape teeth against their pinion so that at step 0 a tooth tip rests on the exit stone."""
    on = LOCK_AT + ((TOOTH_R - ESCAPE_R + LOCK) * math.tan(DRAW) - .008) / TOOTH_R
    return angle_to(AX['pallet'], AX['balance']) + on - .40 * TAU / ESCAPE_TEETH - going_train(0)['escapeWheel']


def train_at(t):
    """The calibre at t seconds since midnight; trainAt of src/lib/calibre.ts, with the beat timed by the balance itself."""
    th, phi, steps = escapement(t * BEATS)
    return dict(going_train(steps), palletFork=angle_to(AX['pallet'], AX['balance']) + phi, balance=th)


def pose(parts, t_seconds, explode=0.0):
    """Set the calibre to a time, and take it apart by `explode` (0 assembled, 1 fully apart)."""
    st = train_at(t_seconds)
    for name, o in parts.items():
        if 'home' not in o or name not in EXPLODE: continue
        o.location = [h + e * explode * q for h, e, q in zip(o['home'], EXPLODE[name], (o['k'], o['k'], o['kz']))]
        if name in st: o.rotation_euler[2] = st[name]
        for c in o.children:
            if 'lift' in c: c.location.z = c['lift'] * explode
            if 'coil' in c:
                t = np.linspace(0, 1, c['coil'])
                c.data.vertices.foreach_set('co', ribbon_co(*coil(t, st['balance']), z(LV['hairspring'][1]), z(LV['hairspring'][0]), .042).astype('f').ravel())
                c.data.update()
