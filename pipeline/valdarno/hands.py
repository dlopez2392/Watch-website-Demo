"""Hands. Each hand is one mesh pointing to twelve, its origin on its own axis, so rotation_euler.z = -angle sets it.

Every hand is a skin over rungs that run from the outline to the centre line: underside, rounded edge, flank, crest, and
where there is a window its lip, its wall and the pillow of lume. loft() places the rungs on curved outlines (leaf, needle),
frame() on straight ones (sword, baton, spear), where every inner line is a true offset of the edge.
The bevels are part of the skin, which keeps their width even round eyes, shoulders and tips.
"""
import bpy, bmesh, math
import numpy as np
from mathutils import noise, Vector
from . import common
from .common import TAU
from .dial import SINK, SUB, TOP, lume_material

# reference millimetres (39 mm watch), scaled by k. z is the underside of the hand; the dial top is 0.4.
Z = dict(gmt=.68, hour=.95, minute=1.30, seconds=1.65, small=TOP - SINK + .21)  # the small seconds turn inside the sunk dial
METAL = {'blued': ('blued', 'blued'), 'gold': ('gold_polished', 'gold_brushed'), 'steel': ('steel_polished', 'steel_brushed')}


# ---------------------------------------------------------------- outlines: half width as a function of y
def ramp(y, a, b):
    t = np.clip((y - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def disc(y, r, c=0.0):
    return np.sqrt(np.clip(r * r - (y - c) ** 2, 0, None))


def cap(y, end, c):
    """Elliptical closing factor over the last c before `end` (c < 0 closes a lower end)."""
    return np.sqrt(np.clip(1 - np.clip((y - (end - c)) / c, 0, 1) ** 2, 0, 1))


def stations(specials, f, tol, step):
    """Sample y densely, evaluate f(y) -> columns, and keep only the rows the shape needs (Douglas-Peucker)."""
    y0, y1 = specials[0], specials[-1]
    off = np.geomspace(1e-5, 1.5, 160)
    ys = np.concatenate([np.linspace(y0, y1, 1600)] + [np.concatenate([[p], p - off, p + off]) for p in specials])
    ys = np.unique(ys[(ys >= y0) & (ys <= y1)])
    rows = np.column_stack([ys, *f(ys)])
    keep = {int(np.searchsorted(ys, p)) for p in specials}
    ks = sorted(keep)
    todo = list(zip(ks, ks[1:]))
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        P, d = rows[a + 1:b], rows[b] - rows[a]
        v = P - rows[a]
        t = np.clip(v @ d / (d @ d), 0, 1)
        e = np.linalg.norm(v - t[:, None] * d, axis=1)
        i = int(e.argmax())
        if e[i] < tol and rows[b, 0] - rows[a, 0] < step:
            continue
        m = a + 1 + i if e[i] >= tol else (a + b) // 2
        keep.add(m)
        todo += [(a, m), (m, b)]
    return rows, sorted(keep)


# ---------------------------------------------------------------- the skin
def skin(bm, k, z, rungs, mats, drop, ends, wobble=0.):
    """Mesh a list of rungs [(plain, grain, [(x, y, z, tag)])] on both sides of the axis. Points run from the middle of the underside
    round the edge and over the top to the centre line. tag: 0 edge, 1 flank, 2 land, 3 lume. mats = (edge, left flank,
    right flank, land, lume). A plain rung gives its flank the edge finish; `grain` is the way the flank is brushed.
    `ends` = where the tip starts to bend down, and the tip."""
    uv = bm.loops.layers.uv.verify()
    cache = {}

    def vert(p, sx):
        x, y, zz, tag = p
        if tag == 3 and wobble and x > 0:
            zz += wobble * noise.noise(Vector((sx * x * 5, y * 5, z * 9)))
        zz -= drop * max(0, (y - ends[0]) / (ends[1] - ends[0])) ** 2
        co = (sx * x * k, y * k, (z + zz) * k)
        key = tuple(round(c, 5) for c in co)
        if key not in cache:
            cache[key] = bm.verts.new(co)
        return cache[key]

    for sx in (1, -1):
        grid = [[vert(p, sx) for p in r[2]] for r in rungs]
        for i in range(len(grid) - 1):
            for j in range(len(grid[0]) - 1):
                vs = [grid[i][j], grid[i][j + 1], grid[i + 1][j + 1], grid[i + 1][j]]
                vs = [v for q, v in enumerate(vs) if v not in vs[:q]]
                if len(vs) < 3 or all(abs(v.co.x) < 1e-5 for v in vs) or bm.faces.get(vs):
                    continue
                f = bm.faces.new(vs if sx > 0 else vs[::-1])
                tag = rungs[i][2][j + 1][3]
                gx, gy = rungs[i][1] if tag == 1 else (0, 1)
                gx *= sx
                f.material_index = mats[0] if tag == 0 or (tag < 3 and rungs[i][0]) else \
                    mats[2 if sx > 0 else 1] if tag == 1 else mats[tag + 1]
                for lp in f.loops:
                    x, y = lp.vert.co.x / 10, lp.vert.co.y / 10
                    lp[uv].uv = (x * gx + y * gy, x * gy - y * gx)


def loft(bm, k, z, specials, shape, mats, *, lod='film', b=.028, rb=.018, hollow=0., n=1, drop=.05):
    """Hands with curved outlines and a ridge. shape(y) -> half width, edge height, crest height."""
    film = lod == 'film'
    rows, idx = stations(specials, shape, .0012 if film else .006, .35 if film else 3)
    y0, y1 = rows[0, 0], rows[-1, 0]
    dy, dw = np.gradient(rows[:, 0]), np.gradient(rows[:, 1])

    def rung(i):
        y, w, e, h = rows[i]
        l = math.hypot(dy[i], dw[i])
        nx, ny = dy[i] / l, -dw[i] / l
        if i in (0, len(rows) - 1):
            nx, ny = 0, -1 if i == 0 else 1
        clampy = lambda v, d: min(max(v, y0 + d), y1 - d)
        inset = lambda d: (max(w - nx * d, 0), clampy(y - ny * d, d))
        px, py = inset(b)
        cy = clampy(y, b * 1.3)
        lx = min(rb, px)
        P = [(0, cy, 0, 0), (px, py, 0, 0), (w, y, b, 0), (w, y, e - b, 0), (*inset(b * .293), e - b * .293, 0), (px, py, e, 0)]
        P += [(px + (lx - px) * s, py + (cy - py) * s, e + (h - e) * s - hollow * 4 * s * (1 - s) * min(1, px / .4), 1)
              for s in (j / n for j in range(1, n + 1))]
        return False, (0, 1), P + [(0, cy, h + rb * .12, 0)]

    skin(bm, k, z, [rung(i) for i in idx], mats, drop, (y1 * .72, y1))


def paste(d, dome):
    """Lume is laid as a paste: at distance d from the wall it has risen steeply and then levels off in a low pillow."""
    return dome * (.75 * (1 - math.exp(-d / .035)) + .25 * (1 - math.exp(-d / .25)))


V2 = lambda x, y: np.array((x, y), float)
polar = lambda a: V2(math.cos(a), math.sin(a))


class Rung:
    """A section square to the outline: at(d) is the point a distance d inside the edge, d0 the distance at the centre line.
    Near a corner it runs from the rounded edge at O to I at depth D and then follows the mitre m."""
    def __init__(self, O, m, plain=False, I=None, D=0.):
        self.O, self.m, self.plain, self.I, self.D = O, m, plain, O if I is None else I, D
        self.grain = (0, 1) if plain else (m[1], -m[0])
        self.d0 = D + self.I[0] / -m[0] if m[0] < -1e-6 else 9.

    def at(self, d):
        d = min(d, self.d0)
        p = self.O + (self.I - self.O) * (d / self.D) if d < self.D else self.I + (d - self.D) * self.m
        return V2(max(p[0], 0) if d < self.d0 else 0, p[1])


def corner(P, ua, ub, r, n):
    """A corner at P rounded with radius r, as points from one tangent to the other."""
    t = r * math.tan(math.acos(min(1, ua @ ub)) / 2)
    return [(1 - s) ** 2 * (P - t * ua) + 2 * s * (1 - s) * P + s * s * (P + t * ub) for s in (j / n for j in range(n + 1))]


def frame(bm, k, z, L, pts, mats, *, lod='film', eye, tip, c, e, slope, b=.026, rail=0., win=None, lip=.03, fil=.9, soft=.05, eps=.009,
          depth=.09, dome=.055, bow=0., drop=.03):
    """Hands made of flat facets. The outline is an eye, then straight lines through `pts` [(x, y)] to a tip of radius `tip`.
    The flanks rise from every edge at one slope until they reach the land at the distance c, or meet in a ridge.
    All inner lines are true offsets of the outline, as if one cutter had gone round the hand; mitres and creases are
    therefore straight, and each carries a hair of a bevel. win = (y0, y1) is a lume window at the distance `rail`, round at
    its ends; y1 = None lets it run into the point of the head."""
    film = lod == 'film'
    h = lambda d: e + slope * (d - b)
    hc, step, nl = h(c), .3 if film else 2.5, 9 if film else 3
    pts = [V2(*p) for p in pts]
    C = V2(0, L - tip)                                   # the last line is tangent to the tip
    q = pts[-1] - C
    T = C + tip * polar(math.atan2(q[1], q[0]) + math.acos(tip / np.linalg.norm(q)))
    ends = pts + [T]
    U = [(p1 - p0) / np.linalg.norm(p1 - p0) for p0, p1 in zip(ends, ends[1:])]
    N = [V2(u[1], -u[0]) for u in U]
    # eye and neck: an arc, and a fillet of radius `fil` that touches it and the first line
    g = N[0] @ pts[0] + fil
    F = g * N[0] + math.sqrt((eye + fil) ** 2 - g * g) * U[0]
    aF = math.atan2(F[1], F[0])
    arc = lambda a0, a1, deg: np.linspace(a0, a1, max(2, math.ceil(abs(a1 - a0) / math.radians(deg if film else deg * 2.5)) + 1))
    R = [Rung(eye * polar(a), -polar(a), True) for a in arc(-math.pi / 2, aF, 5)]
    R[0].m = V2(0, 1); R[0].d0 = eye
    aN = math.atan2(N[0][1], N[0][0])
    R += [Rung(F + fil * polar(a), polar(a)) for a in arc(aF + math.pi, aN + math.pi, 5)[1:]]
    s0 = (F - fil * N[0] - pts[0]) @ U[0]                # where the first line starts, measured along it
    foot = lambda i, p: Rung(ends[i] + U[i] * ((p - ends[i]) @ U[i]), -N[i])

    # the window: its half outline as (point, direction away from the lume), with the line of the edge each point belongs to
    W, off = [], [N[i] @ ends[i] - rail for i in range(len(U))]
    if win:
        cy = (win[0] + off[0]) / (1 + N[0][1])
        W += [((V2(0, cy) + (off[0] - N[0][1] * cy) * polar(a), polar(a)), 0) for a in arc(-math.pi / 2, aN, 9)]
        if win[1]:
            cy = (win[1] - off[0]) / (1 - N[0][1])
            W += [((V2(0, cy) + (off[0] - N[0][1] * cy) * polar(a), polar(a)), 0) for a in arc(aN, math.pi / 2, 9)]
        else:
            rw = .13
            cy = (off[1] - rw) / N[1][1]
            W += [((V2(0, cy) + rw * polar(a), polar(a)), 1) for a in arc(math.atan2(N[1][1], N[1][0]), math.pi / 2, 9)]

    def at(i, s, lit=False):
        """The section at the distance s along line i; `lit` ones end at the wall of the window."""
        p = ends[i] + U[i] * s
        return Rung(p, -N[i]), (p - N[i] * rail, N[i]) if lit else None

    def line(i, s0, s1, lit=False):
        return [at(i, s, lit) for s in np.linspace(s0, s1, max(1, math.ceil((s1 - s0) / step)) + 1)[1:-1]]

    out = [(r, None) for r in R]
    a = s0
    for i in range(len(U)):
        last = i == len(U) - 1
        full = np.linalg.norm(ends[i + 1] - ends[i])
        if not last:
            V, turn = ends[i + 1], math.acos(min(1, U[i] @ U[i + 1]))
            m = -(N[i] + N[i + 1]) / (1 + N[i] @ N[i + 1])
            through = win and not win[1]                 # the window passes this corner
            deep = rail if through else min(V[0] / -m[0], 9)
            convex = U[i][0] * U[i + 1][1] - U[i][1] * U[i + 1][0] > 0
            half = math.tan(turn / 2)
            clear = (.14 if through else soft) * half + eps * 2 + (deep * half if convex else 0)
            b1 = full - clear
        else:
            b1 = full
        mine = [w for w in W if w[1] == i]
        cuts = [(foot(i, w[0]), w) for w, _ in mine]     # one section through every point of the window's ends
        pos = [(r.O - ends[i]) @ U[i] for r, _ in cuts]
        if not mine:
            out += [] if last else line(i, a, b1)
        elif through and i == 0:
            out += [*line(0, a, pos[0] - .05), at(0, pos[0] - .05), *cuts, *line(0, pos[-1], b1, True)]
        elif through:
            out += [*line(i, a, pos[0], True), *cuts]
        else:
            j = max(range(len(pos) - 1), key=lambda q: pos[q + 1] - pos[q])
            out += [*line(0, a, pos[0] - .05), at(0, pos[0] - .05), *cuts[:j + 1], *line(0, pos[j], pos[j + 1], True),
                    *cuts[j + 1:], at(0, pos[-1] + .05), *line(0, pos[-1] + .05, b1)]
        if last:
            P = V2(0, (N[i] @ ends[i] - c) / N[i][1])    # where the two creases meet and the ridge begins
            sp = (P - ends[i]) @ U[i]
            s1 = max([a, *pos])
            if sp > s1 + .1:
                out.append(at(i, s1 + .05))
                out += [*line(i, s1, sp), (foot(i, P), None)]
            out += line(i, max(sp, s1), full)
            out += [(Rung(C + tip * polar(t), -polar(t)), None) for t in arc(math.atan2(N[i][1], N[i][0]), math.pi / 2, 15)]
            out[-1][0].m, out[-1][0].d0 = V2(0, -1), tip
            break
        # the corner: a rounded edge that runs into a mitre
        n = 6 if film else 2
        D = max(2.2 * b, .06)
        wc = corner(V + rail * m, U[i], U[i + 1], .14, n) if through else [None] * (n + 1)
        rung = []
        for j, O in enumerate(corner(V, U[i], U[i + 1], soft, n)):
            t = 2 * j / n - 1
            u = U[i] if t < 0 else U[i + 1]
            rung.append(Rung(O, m, I=V + D * m + eps * t * u, D=D))
            rung[-1].grain = u
        if through:
            wc = [(w, N[i] + (N[i + 1] - N[i]) * j / n) for j, w in enumerate(wc)]
            mid = wc[n // 2]
            out += [(rung[0], w) for w in wc[:n // 2]] + [(r, mid) for r in rung] + [(rung[-1], w) for w in wc[n // 2 + 1:]]
        else:
            out += [(r, None) for r in rung]
        a = clear

    contour = np.array([w[0] for _, w in out if w is not None]) if win else None

    def wall(p):
        """Distance from p to the wall of the window."""
        A, B = contour[:-1], contour[1:]
        d = B - A
        t = np.clip(((p - A) * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0, 1)
        return float(np.linalg.norm(A + t[:, None] * d - p, axis=1).min())

    def section(r, wn):
        w = None if wn is None else wn[0]
        q = lambda d, zz, tag: (*r.at(d), zz, tag)
        d1, d2 = min(c, r.d0) - eps, min(c + eps, r.d0)
        top = hc if r.d0 > c else h(r.d0 - eps * .5)
        yc = r.at(r.d0)[1] if w is None else w[1]
        P = [(0, yc, 0, 0), q(b, 0, 0), q(0, b, 0), q(0, e - b, 0), q(b * .293, e - b * .293, 0), q(b, e, 0), q(d1, h(d1), 1), q(d2, top, 0)]
        K = r.at(d2)
        G = V2(0, yc) if w is None else w + wn[1] * lip * .4
        gap, land = np.linalg.norm(G - K), max(rail - c, .1)
        for s in (land * .5, land, gap):                 # the land is crowned a hundredth, so a highlight rolls off instead of clipping
            s = min(s, gap)
            P.append((*(K + (G - K) * (s / gap if gap else 0)), top + bow * (1 - max(0, 1 - s / land) ** 2), 2))
        hw = P[-1][2]
        if w is None:
            return r.plain, r.grain, P + [(0, yc, hw, 2)] * (2 + nl)
        P += [(*w, hw - lip * .3, 0), (max(w[0] - .006, 0), w[1], hw - depth, 0)]
        for j in range(1, nl + 1):
            x = w[0] * (1 - j / nl) ** 1.5
            P.append((x, w[1], hw - depth + paste(wall(V2(x, w[1])), dome), 3))
        return r.plain, r.grain, P

    skin(bm, k, z, [section(*o) for o in out], mats, drop, (L * .72, L), .004 * film)


def turned(bm, k, pts, r, mi, segs):
    """A turned part from a closed profile, its corners rounded by r."""
    pts = common.fillet([(max(a, 0) * k, c * k) for a, c in pts], r * k, 3 if segs > 60 else 2)
    common.lathe([(pts, mi)], segs, bm)


def ring(bm, k, z0, z1, r, bore, mi, segs):
    """Collet: a chamfered ring with one turned step, open at the bore."""
    s = (r - bore) * .45
    turned(bm, k, [(0, z0), (r, z0), (r, z1 - .055), (r - .04, z1), (r - s, z1), (r - s - .015, z1 - .028),
                   (bore, z1 - .028), (bore - .012, z1 - .12), (0, z1 - .12)], .014, mi, segs)


def button(bm, k, z0, z1, r, mi, segs):
    """Domed cap on a short neck; the neck leaves a dark seam against the collet."""
    h = min(.7 * r, (z1 - z0) * .72)
    zc = z1 - h
    arc = [(r * math.sin(a), zc + h * math.cos(a)) for a in (math.pi / 2 * i / 9 for i in range(8, -1, -1))]
    common.lathe([([(a * k, c * k) for a, c in [(0, z0), (r * .93, z0), (r * .93, zc - .03), (r, zc - .012), (r, zc)] + arc], mi)], segs, bm)


def plot(bm, k, y, z, r, segs):
    """A dot of lume on a needle: a turned cup with a polished lip, filled like the plots on the dial."""
    rl = r - .15
    cup = common.fillet([(0, -.012), (r, -.012), (r, .10), (r - .04, .15), (rl, .15), (rl, .105)], .014, 3)
    fill = [(rl * (1 - t) ** 1.5, .105 + paste(rl - rl * (1 - t) ** 1.5, .06)) for t in np.linspace(0, 1, 11)]
    old = set(bm.verts)
    common.lathe([([(a * k, (z + c) * k) for a, c in run], mi) for run, mi in ((cup, 0), (fill, 2))], segs, bm)
    bmesh.ops.translate(bm, verts=[v for v in bm.verts if v not in old], vec=(0, y * k, 0))


def make(name, bm, mats, ctx, loc=(0, 0, 0)):
    outward(bm)
    return common.finish(common.obj(name, bm, mats, ctx.root, loc), 40)


def outward(bm):
    """Recalculated normals can come out inside out on thin blades, so each closed shell is checked by its signed volume."""
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    todo = set(bm.faces)
    while todo:
        shell, front = set(), [todo.pop()]
        while front:
            f = front.pop()
            shell.add(f)
            near = {g for e in f.edges for g in e.link_faces} & todo
            todo -= near
            front += near
        o = next(iter(shell)).verts[0].co.copy()
        if sum((f.calc_center_median() - o).dot(f.normal) * f.calc_area() for f in shell) < 0:
            bmesh.ops.reverse_faces(bm, faces=list(shell))


# ---------------------------------------------------------------- the families
def eyed(w, r, f):
    """Join the blade w(y) to the round eye of radius r with a true fillet of radius f that touches both."""
    lo, hi = .01, math.pi / 2
    for _ in range(40):                                  # turn the fillet's centre round the eye until it touches the blade
        t = (lo + hi) / 2
        x, y = (r + f) * math.sin(t), (r + f) * math.cos(t)
        dw = float(w(y + .01) - w(y - .01)) / .02
        lo, hi = (lo, t) if x - f * math.hypot(1, dw) > w(y) else (t, hi)
    a, b = y * r / (r + f), y + f * dw / math.hypot(1, dw)
    return lambda q: np.where(q < a, disc(q, r), np.where(q > b, w(q), x - np.sqrt(np.clip(f * f - (q - y) ** 2, 0, None))))


def leaf(L, W, r, neck, t, e, ridge):
    a = math.log(.5) / math.log(.45)  # puts the widest point at 45 percent

    def bare(y):
        s = np.clip(y / L, 1e-6, 1)
        return W * np.abs(np.sin(np.pi * s ** a)) ** 1.22 + neck * (1 - s) ** 1.5 + .028
    outline = eyed(bare, r, .7)

    def shape(y):
        w = outline(y) * cap(y, L, .05)
        g = ramp(y, r * .8, r + 1.1)
        top = e + ridge * np.clip(w / W, 0, 1) ** .75
        return w, t + (e - t) * g, t + (top - t) * g
    return (-r, 0, r, L), shape


def needle(L, r, w0, w1, e, tail):
    """Seconds hand. tail = [(y, half width)] of the counterweight, from the eye outwards."""
    ty, tw = zip(*[(-100, tail[-1][1]), *tail[::-1], (0, w0)])
    end = -tail[-1][0]
    soft = np.linspace(-.05, .05, 9)

    front = eyed(lambda y: w0 + (w1 - w0) * np.clip(y / L, 0, 1) ** .8, r, r * .6)
    back = eyed(lambda y: sum(np.interp(-y + d, ty, tw) for d in soft) / len(soft), r, r * .6)

    def shape(y):
        w = np.where(y < 0, back(-y), front(y))
        w = w * cap(y, L, .04) * cap(y, -end, -tail[-1][1] * .8)
        return w, 0 * y + e, e + .035 * np.clip(w / w0, 0, 1)
    return (-end, -r, 0, r, L), shape


def cream(spec, film):
    """The dial's own luminous paste in the colour the spec gives it (the Doppio Fuso's ivory)."""
    m = lume_material(film)
    if spec['dial']['style'] == 'diver':
        return m.name                                    # exactly the paste of the plots
    own = bpy.data.materials.get('lume_cream') or m.copy()
    own.name = 'lume_cream'
    # a little deeper than the spec's screen colour, or it melts into the brushed steel beside it
    c = [((v / 255 + .055) / 1.055) ** (2.4 * 1.4) for v in bytes.fromhex(spec['dial']['lume'][1:])]
    mix = next(n for n in own.node_tree.nodes if n.type == 'MIX')
    mix.inputs[6].default_value, mix.inputs[7].default_value = (*(v * .9 for v in c), 1), (*c, 1)
    paint = next(n for n in own.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs
    paint['Base Color'].default_value = (*c, 1)           # the browser's plain version
    paint['Subsurface Weight'].default_value = 0          # the channel is so slim that scattered light would drain its colour
    return 'lume_cream'


def build(spec, ctx):
    k = spec['diameter'] / 39
    pol, bru = METAL[spec['handMetal']]
    film = ctx.lod == 'film'
    segs = 96 if film else 40
    kind, sec = spec['hands'], spec['seconds']
    cap_mat = 'gold_polished' if spec['handMetal'] == 'gold' else 'steel_polished'
    M = [pol, bru, cream(spec, film) if spec['dial'].get('lume') else 'lume', cap_mat]
    out = {}

    def blade(z, form, left=0, **o):
        bm = bmesh.new()
        loft(bm, k, z, *form, (0, left, 0, 0, 2), lod=ctx.lod, **o)
        return bm

    def facets(z, L, pts, mats, **o):
        bm = bmesh.new()
        frame(bm, k, z, L, pts, mats, lod=ctx.lod, **o)
        return bm

    def post(bm, z0, z1, r, mi=3):
        """Pipe or skirt below a hand, in polished metal: what one sees between dial and hand is the hand's own collet."""
        turned(bm, k, [(0, z0), (r, z0), (r, z1), (0, z1)], .025, mi, segs)

    zh, zm, zs = Z['hour'], Z['minute'], Z['seconds']
    if kind == 'leaf':
        # hollow enough that some part of a flank always finds a light; polished gold can still turn black where it mirrors
        # shadow, so the gold hands have one flank satin-brushed and stay gold from every side
        n, o = (8 if film else 4), dict(hollow=.06, rb=.012, b=.022, left=int(spec['handMetal'] == 'gold'))
        hour = blade(zh, leaf(9.9, .76, 1.12, .20, .15, .075, .20), n=n, drop=.03, **o)
        minute = blade(zm, leaf(14.7, .56, .94, .17, .14, .07, .17), n=n, drop=.09, **o)
        rh, rm = .98, .80
    elif kind == 'sword':
        o = dict(slope=.42, b=.026, lip=.045)
        hour = facets(zh, 9.9, [(.38, 0), (1.26, 7.0)], (0, 1, 0, 0, 2), eye=1.3, tip=.06, c=.36, rail=.42, win=(2.25, None), e=.08, drop=.03, **o)
        minute = facets(zm, 14.7, [(.36, 0), (.98, 12.0)], (0, 1, 0, 0, 2), eye=1.08, tip=.055, c=.29, rail=.345, win=(2.6, None), e=.075, drop=.08, **o)
        rh, rm = 1.08, .88
    else:
        o = dict(slope=.55, b=.024, lip=.03, bow=.012)
        hour = facets(zh, 9.9, [(.60, 0), (.66, 9.3)], (0, 0, 0, 1, 2), eye=1.2, tip=.10, c=.15, rail=.45, win=(2.3, 8.75), e=.09, drop=.03, **o)
        minute = facets(zm, 14.7, [(.51, 0), (.56, 14.2)], (0, 0, 0, 1, 2), eye=1.0, tip=.08, c=.13, rail=.395, win=(2.2, 13.7), e=.085, drop=.08, **o)
        rh, rm = 1.04, .84

    centre, gmt = sec == 'centre', spec.get('gmtHand')
    post(hour, .25, zh + .02, .55)                                       # the hour pipe going down through the dial
    if not gmt:
        post(hour, TOP + .12, zh + .02, .74, 0)                          # skirt of the collet: a dark gap, not a bare pipe
    ring(hour, k, zh + .05, zm - .03, rh, .66, 0, segs)
    post(minute, zh, zm + .02, .55)
    if centre:
        ring(minute, k, zm + .05, zs - .03, rm, .50, 0, segs)
    else:
        ring(minute, k, zm + .05, zm + .29, rm, .56, 0, segs)
        button(minute, k, zm + .1, zm + .47, .50, 3, segs)
    out['hour'], out['minute'] = make('hour', hour, M, ctx), make('minute', minute, M, ctx)

    if sec != 'none':
        if centre:
            z = zs
            tail = [(-1.5, .115), (-4.4, .30)] if kind == 'sword' else [(-1.4, .105), (-4.3, .21)]
            bm = blade(z, needle(15.3, .56, .115, .035, .075, tail), hollow=-.012, n=3, b=.02, rb=.01, drop=.10)
            if kind == 'sword':
                plot(bm, k, 10.6, z, .58, segs)
            button(bm, k, z + .02, z + .36, .44, 3, segs)
            post(bm, zm, z + .02, .2)
            loc = (0, 0, 0)
        else:                                                            # down in its well, just under the rim
            z = Z['small']
            bm = blade(z, needle(3.6, .34, .066, .018, .055, [(-.45, .07), (-1.65, .17)]), hollow=-.01, n=3, b=.016, rb=.008, drop=.02)
            button(bm, k, z + .01, z + .21, .25, 3, segs)
            post(bm, 0, z + .02, .11)
            post(bm, TOP - SINK + .07, z + .02, .19, 0)
            loc = (SUB[0] * k, SUB[1] * k, 0)
        out['seconds'] = make('seconds', bm, M, ctx, loc)

    if gmt:
        z = Z['gmt']
        # a small spear whose tip touches the red 24-hour ring (r = 10) and whose head stays outside the figures
        bm = facets(z, 10.0, [(.15, 0), (.15, 8.38), (.48, 8.60)], (0, 0, 0, 0, 0), eye=1.18, tip=.04, c=.42, slope=.34, b=.022, e=.055, soft=.025, eps=.02, drop=.03)
        ring(bm, k, z + .05, zh - .03, 1.0, .64, 0, segs)
        post(bm, TOP + .12, z + .02, .80, 0)
        out['gmt'] = make('gmt', bm, ['paint_red'], ctx)
    return out


def set_time(parts, h, m, s, spec, home=None):
    """Turn the hands to h:m:s. `home` is the 24-hour reading of the red hand; by default six hours ahead,
    which is Florence for somebody in New York. Extra keys in parts are left alone."""
    mm = m + s / 60
    hh = h + mm / 60
    turn = {'hour': hh / 12, 'minute': mm / 60, 'seconds': s / 60, 'gmt': (hh + 6 if home is None else home) / 24}
    for name, t in turn.items():
        if name in parts:
            parts[name].rotation_euler = (0, 0, -TAU * (t % 1))
