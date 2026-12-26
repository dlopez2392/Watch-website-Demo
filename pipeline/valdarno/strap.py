"""Strap and pin buckle.

Everything soft is modelled in *strap space* (s along the strap from the spring bar, x across, h above the lining) and
then bent along a centre line by `Curve.place`. That way one strap serves both poses, and stitches, creases and holes
stay glued to the leather. The reference line is the lining, not the middle: padding only ever grows outward.
"""
import bpy, math
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import delaunay_2d_cdt
from . import common, materials

LEN_A, LEN_B = 75.0, 115.0            # spring bar to buckle hinge / spring bar to tip
HOLES = [57 + 6 * i for i in range(7)]
PIN = 1                               # which hole the tongue uses when closed
HOLE_R, SLOT, SLOT_L = 1.08, 1.6, 4.4
STITCH_D, CREASE_D, PITCH, THREAD_R = 2.4, 1.2, 3.1, .23
ROW_LUG, ROW_BUCKLE = 6.3, LEN_A - 8  # cross rows that hold the folds round the spring bar and the buckle bar
KEEPERS, KEEP_T = (62.9, 52.0), .75   # fixed, sliding (stations on the short half); wall thickness
HEM = .32                             # how far the turned hem of the cloth strap stands proud
BURNISH = (.20, .150, .115)           # what wax and friction leave of the hide's colour at a cut edge


def ss(a, b, x):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return t * t * t * (t * (6 * t - 15) + 10)


def rgb(hexa, f=1.0):
    c = [int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(min(1, f * (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)) for v in c)


# ---------------------------------------------------------------- centre lines

class Curve:
    """A planar centre line in (y, z), arc-length sampled. `side` +1 for the twelve o'clock half, -1 for six."""
    STEP = .25

    def __init__(self, pts, side, length=None, sway=0.0, roll=None):
        p = np.asarray(pts, float)
        acc = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
        self.length = length or acc[-1]
        self.s = np.arange(0, min(acc[-1], self.length) + 1e-6, self.STEP)
        self.p = np.stack([np.interp(self.s, acc, p[:, i]) for i in (0, 1)], 1)
        g = np.gradient(self.p, self.STEP, axis=0)
        self.a = np.unwrap(np.arctan2(g[:, 1], g[:, 0]))
        self.k = np.gradient(self.a, self.STEP)
        self.side, self.sway, self.roll = side, sway, roll or (lambda s: 0 * s)

    def frame(self, s):
        """(y, z), tangent and normal at stations s; straight beyond both ends."""
        s = np.asarray(s, float)
        c = np.clip(s, 0, self.s[-1])
        a = np.interp(c, self.s, self.a)
        t = np.stack([np.cos(a), np.sin(a)], -1)
        p = np.stack([np.interp(c, self.s, self.p[:, i]) for i in (0, 1)], -1) + (s - c)[..., None] * t
        return p, t, np.stack([-t[..., 1], t[..., 0]], -1) * self.side

    def place(self, s, x, h):
        """Strap space to world (n, 3). Leather on a table never lies dead straight, hence the sway and roll."""
        s, x, h = (np.asarray(v, float) for v in np.broadcast_arrays(s, x, h))
        p, t, n = self.frame(s)
        r = self.roll(s)
        x, h = x * np.cos(r) - h * np.sin(r), h * np.cos(r) + x * np.sin(r)
        yz = p + h[..., None] * n
        return np.stack([-self.side * x + self.sway * (np.clip(s, 0, None) / 100) ** 2, yz[..., 0], yz[..., 1]], -1)

    def bend(self, s):
        return np.interp(np.clip(s, 0, self.s[-1]), self.s, np.abs(self.k))


def bspline(ctrl, n=60):
    """Clamped uniform cubic B-spline: curvature is continuous, which is what makes a bend look like a bend."""
    c = np.asarray(ctrl, float)
    c = np.vstack([2 * c[0] - c[1], c, 2 * c[-1] - c[-2]])
    t = np.linspace(0, 1, n, endpoint=False)[:, None]
    seg = [((1 - t) ** 3 * c[i] + (3 * t ** 3 - 6 * t ** 2 + 4) * c[i + 1] + (-3 * t ** 3 + 3 * t ** 2 + 3 * t + 1) * c[i + 2] + t ** 3 * c[i + 3]) / 6
           for i in range(len(c) - 3)]
    return np.vstack(seg + [c[-2][None]])


def floor_z(ctx, k):
    fl = getattr(ctx, 'floor', None)
    return -7.2 * k if fl is None else fl


def _start(k, deg):
    """First lining point and direction for a strap that hangs at `deg` below horizontal from the bar."""
    a, bar = math.radians(-deg), np.array([21.2 * k, -2.9 * k])
    t = np.array([math.cos(a), math.sin(a)])
    return bar - nose(k) * np.array([-t[1], t[0]]), t


def nose(k):
    return 1.45 * k


def is_cloth(spec):
    return 'sailcloth' in spec['strap']['label'].lower()


def proud(spec):
    """Highest point above `thick`: the crown of the stitches, on top of the hem if there is one."""
    return .18 + HEM * is_cloth(spec)


def strap_curve(ctx, spec):
    """Centre lines (lining side) of both halves for the current pose: {'a': Curve, 'b': Curve}."""
    k = spec['diameter'] / 39
    if getattr(ctx, 'pose', 'closed') == 'flat':
        fl = floor_z(ctx, k)
        p0, t = _start(k, 24)
        q = 21.2 * k
        # height of the lining above the floor; the short half rides on its free keeper and the buckle, the long one arches and lifts its tip
        a = [p0, p0 + 5 * t] + [(q + y, fl + z) for y, z in ((14, .35), (23, .07), (33, .2), (43, .92), (51, 1.17), (59, .92), (66, .55), (72, .42), (78, .38), (84, .38))]
        b = [p0, p0 + 5 * t] + [(q + y, fl + z) for y, z in ((14, .3), (23, .06), (34, .08), (46, 1.0), (58, 2.1), (70, 1.7), (81, .45), (91, .12), (101, .8), (110, 2.6), (119, 5.2))]
        flip = lambda c: bspline(c) * np.array([-1, 1])
        return {'a': Curve(bspline(a), 1, LEN_A, sway=-1.1),
                'b': Curve(flip(b), -1, LEN_B, sway=2.2, roll=lambda s: .035 * ss(35, 60, s) - .10 * ss(70, 115, s))}

    p0, t = _start(k, 47)

    def base(total):
        lo, hi = 10.0, 70.0
        for _ in range(28):               # deepen the loop until the lining has the right length
            d = (lo + hi) / 2
            Y, z0 = 32.5 * k ** .5, -21.0
            half = [p0, p0 + 6 * t, (Y * .985, z0 + 3), (Y * .985, z0 - .40 * d), (Y * .74, z0 - .83 * d), (Y * .36, z0 - 1.0 * d), (0, z0 - 1.035 * d)]
            c = bspline(half + [(-y, z) for y, z in half[-2::-1]])
            n = np.hypot(*np.diff(c, axis=0).T).sum()
            lo, hi = (d, hi) if n < total else (lo, d)
        return c

    at, gap = 2.6, proud(spec) + .10      # `at`: how far in front of the hinge the tongue goes through
    total = LEN_A + HOLES[PIN] + at
    for _ in range(9):                    # the climb over the buckle adds length: iterate until the hole meets the tongue
        c = base(total)
        a = Curve(c, 1, LEN_A)
        six = Curve(c[::-1], -1)
        hinge = six.length - LEN_A
        u = np.arange(0, six.length, .25)
        over = 75 - (u - hinge)           # station of the short half underneath
        # the strap is pulled down hard in front of the bar: the steeper it dives, the more squarely the tongue goes through
        lift = ss(hinge - 7.4, hinge + 1.6, u) * (thick(over, k) + gap + .62 * np.exp(-((u - hinge - .8) / 3.4) ** 2))
        tip = hinge + LEN_B - HOLES[PIN]
        lift = lift + .9 * ss(tip - 20, tip, u)
        p, _, n = six.frame(u)
        pts = p + lift[:, None] * n
        out = {'a': a, 'b': Curve(pts, -1, LEN_B)}
        total -= (sum(pierce(ctx, spec, out)[::2]) / 2 - HOLES[PIN]) * .9
    return out


def pierce(ctx, spec, curves):
    """Where the tongue goes through the long half: (centre, half length) of the hole on the grain side, then on the lining.
    A tongue goes through at a slant and drags the hole with it, so the two openings are neither round nor above each other."""
    hinge, M = buckle_frame(ctx, spec, curves)
    y = np.linspace(.3, 8, 160)
    h, th = tongue_h(y), tongue_t(y)
    g = np.gradient(h, y)
    n = np.stack([-g, np.ones_like(g)], 1) / np.sqrt(1 + g * g)[:, None]
    s = np.arange(HOLES[PIN] - 12, HOLES[PIN] + 12, .02)
    p, _, N = curves['b'].frame(s)
    lev = np.linspace(0, float(thick(HOLES[PIN], spec['diameter'] / 39)), 9)
    span = []
    for f in (1, -1):
        q = np.stack([y, h], 1) + f * th[:, None] * n
        w = (q @ M[1:, 1:])[:, None] + hinge[1:]           # frame (y, z) to world (y, z)
        d = ((w - p[None]) ** 2).sum(-1).argmin(1)
        span.append(np.interp(lev, ((w[:, 0] - p[d]) * N[d]).sum(1), s[d]))
    f = lev / lev[-1]
    out = []
    for need, pull, gap in ((np.max(span, 0), 1, .46), (np.min(span, 0), -1, .28)):    # tight where the strap pulls, open opposite
        line = need[0] + (need[-1] - need[0]) * f          # the walls are straight, the tongue is not: clear its belly
        out.append((need[[-1, 0]] + pull * (max(0, (pull * (need - line)).max()) + gap)))
    (hi_t, hi_b), (lo_t, lo_b) = out
    ht, hb = max(HOLE_R + .1, (hi_t - lo_t) / 2), max(HOLE_R + .1, (hi_b - lo_b) / 2)
    return hi_t - ht, ht, hi_b - hb, hb


# ---------------------------------------------------------------- the strap body in strap space

def edge_t(s, k):
    """Thickness at the stitched margin."""
    return 2.9 * k + (2.15 - 2.9 * k) * ss(0, 60, s)


def pad(s):
    return 1.2 * ss(2, 13, s) * (1 - ss(14, 62, s))


def thick(s, k):
    return edge_t(s, k) + pad(s) + .05


class Body:
    """Shape functions of one strap half. Distances d are measured from the finished (cut and burnished) edge."""

    def __init__(self, spec, long, film, hole=None):
        self.k = spec['diameter'] / 39
        self.long, self.film, self.hole = long, film, hole      # hole: see `pierce`; None while nothing goes through
        self.w0, self.w1 = spec['lugWidth'] / 2 - .2, spec['lugWidth'] / 2 - 2
        self.cloth = is_cloth(spec)
        self.L = LEN_B if long else LEN_A
        self.r0, self.r1 = nose(self.k), 1.1
        self.rng = np.random.default_rng(7 + long)
        self.ph = self.rng.uniform(0, 6.28, 12)
        # soft folds on the hollow side of the bend in front of the buckle: (station, depth, reach, bow, half width)
        g = self.rng
        self.creases = [(s + g.normal(0, .15), g.uniform(.045, .085), g.uniform(3.6, 5.4), g.normal(0, .5), g.uniform(.26, .42)) for s in (54.9, 56.3, 58.1, 59.3)] if long and hole and not self.cloth else []
        self.outline()
        self.stitch_points()
        # how much longer the hide is than its plan, from the middle of the strap out to the edge: keeps grain and weave true over the shoulder
        d = np.linspace(0, 5, 501)
        slope = np.gradient(self.margin(d), d)
        ex = (np.sqrt(1 + slope ** 2) - 1) * .01
        self.extra = lambda q: np.interp(q, d, ex[::-1].cumsum()[::-1])

    def width(self, s):
        return self.w0 + (self.w1 - self.w0) * ss(-6, 66, s)

    def outline(self):
        ds = .55 if self.film else 1.9
        n = 7 if self.film else 4
        s0 = list(-self.r0 * np.cos(np.linspace(0, math.pi / 2, n)))[:-1]       # stations round the spring bar
        if self.long:
            # an ogive tip: two arcs meeting in a point that the maker has just taken the sharpness off
            tl, W = 13.5, self.w1
            R = (tl * tl + W * W) / (2 * W)
            a1 = math.asin(tl / R)
            a = np.linspace(0, a1, 60)
            tip = np.stack([self.L - tl + R * np.sin(a), W - R * (1 - np.cos(a))], 1)
            tip[-1, 1] = 0
            full = np.vstack([tip, tip[-2::-1] * [1, -1]])
            acc = np.r_[0, np.cumsum(np.hypot(*np.diff(full, axis=0).T))]
            u = np.linspace(0, acc[-1], 801)
            full = np.stack([np.interp(u, acc, full[:, i]) for i in (0, 1)], 1)
            g = np.exp(-(np.arange(-90, 91) / 13.0) ** 2); g /= g.sum()
            e = np.pad(full, ((90, 90), (0, 0)), mode='reflect', reflect_type='odd')
            full = np.stack([np.convolve(e[:, i], g, 'valid') for i in (0, 1)], 1)
            m = 2 * int(acc[-1] / ds / 2)
            full = np.stack([np.interp(np.linspace(0, acc[-1], m + 1), u, full[:, i]) for i in (0, 1)], 1)
            st = np.r_[s0, np.linspace(0, self.L - tl, int((self.L - tl) / ds))[:-1]]
            up = np.vstack([np.stack([st, self.width(st)], 1), full])
            run = np.vstack([up, np.stack([st, -self.width(st)], 1)[::-1]])      # +x side out, round the tip, back
        else:
            s1 = list(self.L + self.r1 * np.sin(np.linspace(0, math.pi / 2, n)))[1:]
            st = np.r_[s0, np.linspace(0, self.L, int(self.L / ds)), s1]
            run = np.stack([st, self.width(st)], 1)
        self.st, self.run = st, run
        d = np.gradient(run, axis=0)
        d /= np.linalg.norm(d, axis=1)[:, None]
        self.inward = np.stack([d[:, 1], -d[:, 0]], 1)
        # dense polyline for true distances
        t = np.linspace(0, len(run) - 1, 6 * len(run))
        self.dense = np.stack([np.interp(t, np.arange(len(run)), run[:, i]) for i in (0, 1)], 1)

    def dist(self, s, x):
        """Distance to the finished edge."""
        s, x = np.atleast_1d(np.asarray(s, float)), np.atleast_1d(np.asarray(x, float))
        out = np.maximum(self.width(s) - np.abs(x), 0)
        if self.long:
            m = s > self.L - 20
            if m.any():
                q, D = np.stack([s[m], x[m]], 1), self.dense[self.dense[:, 0] > self.L - 26]
                out[m] = np.sqrt(((q[:, None] - D[None]) ** 2).sum(-1)).min(1)
        return out

    def stitch_points(self):
        """Seams: `lines` are runs of needle holes, `pins` every awl slit as (s, x, direction). The long half is sewn round its
        tip, starting from a hole on the point; cross rows close both ends of the fold."""
        if self.long:
            t = np.linspace(0, 1, 4000)
            i = t * (len(self.run) - 1)
            f = lambda a: np.stack([np.interp(i, np.arange(len(a)), a[:, j]) for j in (0, 1)], 1)
            p = f(self.run) + STITCH_D * f(self.inward)
            p = p[self.dist(p[:, 0], p[:, 1]) > STITCH_D - .03]
            p = p[p[:, 1] >= -1e-3]
            p = p[np.argsort(p[:, 0])]
            p = np.vstack([p, [p[-1, 0] + p[-1, 1] * .3, 0]])[::-1]
            p = p[p[:, 0] > ROW_LUG]
            acc = np.r_[0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
            u = np.linspace(0, acc[-1], round(acc[-1] / PITCH) + 1)
            q = np.stack([np.interp(u, acc, p[:, j]) for j in (0, 1)], 1)
        else:
            u = np.linspace(ROW_BUCKLE, ROW_LUG, round((ROW_BUCKLE - ROW_LUG) / PITCH) + 1)
            q = np.stack([u, self.width(u) - STITCH_D], 1)
        self.lines = [(q, 1), (q * [1, -1], -1)]
        for c in ([q[-1]] if self.long else [q[-1], q[0]]):
            x = np.linspace(c[1], -c[1], round(2 * c[1] / PITCH) + 1)
            self.lines.append((np.stack([np.full(len(x), c[0]), x], 1), 1))
        self.axes, pins = [], []
        for n, (q, sg) in enumerate(self.lines):
            e = np.gradient(q, axis=0)
            e /= np.linalg.norm(e, axis=1)[:, None]
            a = .80 * e + .60 * sg * np.stack([-e[:, 1], e[:, 0]], 1)        # the awl is held at a slant
            self.axes.append(a)
            pins.append(np.c_[q, a][slice(1, -1) if n > 1 else slice(None) if n == 0 or not self.long else slice(1, None)])
        self.pins = np.vstack(pins)
        self.rows = [q[0, 0] for q, _ in self.lines[2:]]

    def seam(self, s, x, reach=1.3):
        """Distance to the nearest seam (9 when far away)."""
        out = np.full(len(s), 9.)
        for q, _ in self.lines:
            lo, hi = q.min(0) - reach, q.max(0) + reach
            m = np.flatnonzero((s > lo[0]) & (s < hi[0]) & (x > lo[1]) & (x < hi[1]))
            if len(m):
                P, a, d = np.stack([s[m], x[m]], 1)[:, None], q[:-1][None], np.diff(q, axis=0)[None]
                f = np.clip(((P - a) * d).sum(-1) / (d * d).sum(-1), 0, 1)[..., None]
                out[m] = np.minimum(out[m], np.sqrt(((P - a - f * d) ** 2).sum(-1).min(1)))
        return np.where(out < reach, out, 9.)

    def slit(self, s, x):
        """0..1, one in the middle of an awl slit. On the web lod the lattice is too coarse for a slit, so it is a soft pit."""
        out = np.zeros(len(s))
        a, b = (.44, .17) if self.film else (.6, .5)
        for i in range(0, len(self.pins), 16):
            p = self.pins[i:i + 16]
            m = np.flatnonzero((s > p[:, 0].min() - 1.5) & (s < p[:, 0].max() + 1.5))
            if len(m):
                d = np.stack([s[m], x[m]], 1)[:, None] - p[None, :, :2]
                u, v = (d * p[None, :, 2:]).sum(-1), d[..., 1] * p[None, :, 2] - d[..., 0] * p[None, :, 3]
                out[m] = np.maximum(out[m], np.exp(-((u / a) ** 2 + (v / b) ** 2) ** 1.5).max(1))
        return out

    def cut_hole(self, i, top=True):
        """(centre, half length) of punched hole i on one side."""
        return (self.hole[0:2] if top else self.hole[2:4]) if self.hole and i == PIN else (HOLES[i], HOLE_R)

    def cuts(self, s, x, top=True):
        """Distance to punched holes or to the tongue slot (large when there is none near)."""
        if self.long:
            hs = [self.cut_hole(i, top) for i in range(len(HOLES))]
            return np.min([np.hypot(np.maximum(np.abs(s - c) - (a - HOLE_R), 0), x) for c, a in hs], axis=0) - HOLE_R
        c = self.L - SLOT_L
        return np.where(s < c, np.hypot(s - c, x), np.abs(x)) - SLOT

    def wrinkle(self, s, x):
        """Broad transverse ripples where the leather has been bent, and a few real folds; the fine grain is in the shader."""
        p, f = self.ph, 0
        for i, (w, a) in enumerate(((1.05, .5), (1.75, .3), (2.9, .2))):
            f = f + a * np.sin(w * s + p[i] + .9 * np.sin(.35 * x + p[i + 3]) + .5 * np.sin(.23 * s + p[i + 6]))
        zone = .35 + .5 * np.exp(-((s - 9) / 7) ** 2) + (.6 * np.exp(-((s - HOLES[PIN]) / 5) ** 2) if self.long else 0)
        zone = zone * ss(0, 3, s) * (1 if self.long else 1 - ss(self.L - 9, self.L - 4, s))    # glued flat over the bars
        f = f * zone * (.016 if self.cloth else .026)
        for i, c in enumerate(self.creases):
            q = (s - self.crease_at(c, x)) / c[4]
            f = f - c[1] * (np.exp(-q * q) - .35 * np.exp(-((np.abs(q) - 1.9) / .9) ** 2)) * (1 - ss(.35, 1, np.abs(x - .8 * math.sin(p[i])) / c[2]))
        return f

    @staticmethod
    def crease_at(c, x):
        return c[0] + c[3] * (x / 5) ** 2 + .16 * np.sin(1.3 * x + 9 * c[1] / .08)

    def _nose(self, s, h):
        """Fold the sheet round the spring bar (and round the buckle's bar on the short half)."""
        f = np.sqrt(np.clip(1 - (np.minimum(s, 0) / self.r0) ** 2, 0, 1))
        h = self.r0 + (h - self.r0) * f
        if not self.long:
            f = np.sqrt(np.clip(1 - (np.maximum(s - self.L, 0) / self.r1) ** 2, 0, 1))
            h = self.r1 + (h - self.r1) * f
        return h

    def margin(self, d):
        """Height of the margin relative to a plain slab: rounded shoulder, and on cloth a hem turned over a cord."""
        q = np.clip(1 - d / .62, 0, 1)
        return HEM * self.cloth * (1 - ss(3.05, 3.6, d)) - (.55 + HEM * self.cloth) * (1 - np.sqrt(np.clip(1 - q * q, 0, 1)))

    def top(self, s, x, sink=True):
        s, x = np.atleast_1d(np.asarray(s, float)), np.atleast_1d(np.asarray(x, float))
        d, w, c = self.dist(s, x), self.width(s), self.cuts(s, x)
        E = edge_t(s, self.k)
        t = np.clip((d - STITCH_D - .35) / (w - STITCH_D - .35), 0, 1)
        h = E + pad(s) * (1 - (1 - t) ** 2.7) + .05 * (1 - (1 - np.clip(d / w, 0, 1)) ** 2)
        live = ss(1.5, 5, s) * (1 if self.long else 1 - ss(self.L - 6, self.L - 3, s))
        h = h + self.margin(d) - (1 - live) * HEM * self.cloth * np.clip(d / .62, 0, 1) * (1 - ss(3.05, 3.6, d))
        if not self.cloth:
            run = ss(-.5, 1.5, s) * (1 if self.long else 1 - ss(self.L - 2, self.L, s))
            h = h - run * (.13 * np.exp(-((d - CREASE_D) / .12) ** 2) - .03 * np.exp(-((d - CREASE_D) / .4) ** 2))
        q = np.clip(1 - c / .3, 0, 1)      # the punch drags the surface down a little at the rim
        h = h - .22 * (1 - np.sqrt(np.clip(1 - q * q, 0, 1))) - .05 * np.exp(-(np.clip(c, 0, 9) / .7) ** 2)
        if self.hole:                      # the tongue pulls a lip up on the side that takes the load
            c0, a0 = self.hole[:2]
            h = h + .13 * np.exp(-((np.hypot((s - c0 - a0 - .55) / .75, x / 1.1)) ** 2))
        if sink:
            m = self.seam(s, x)
            h = h - .07 * np.exp(-(m / .7) ** 2) - .08 * np.exp(-(m / .27) ** 2) - (.55 if self.film else .22) * self.slit(s, x)
        return self._nose(s, h + self.wrinkle(s, x) * np.clip(d / 1.5, 0, 1) * np.clip(c / 1., 0, 1))

    def bottom(self, s, x):
        s, x = np.atleast_1d(np.asarray(s, float)), np.atleast_1d(np.asarray(x, float))
        d, c = self.dist(s, x), self.cuts(s, x, False)
        q, qc = np.clip(1 - d / .5, 0, 1), np.clip(1 - c / .2, 0, 1)
        h = .4 * (1 - np.sqrt(1 - q * q)) + .12 * (1 - np.sqrt(np.clip(1 - qc * qc, 0, 1)))
        h = h + .24 * np.exp(-(self.seam(s, x) / .5) ** 2)          # channel: the thread must not carry the strap
        for lo, hi in self.flaps():                                   # the skived end of the fold is one thin layer more
            h = h - .28 * ss(lo[0], lo[1], s) * (1 - ss(hi[0], hi[1], s))
        return self._nose(s, h)

    def flaps(self):
        f = [((.5, 3), (9.4, 9.55))]
        return f if self.long else f + [((60.35, 60.5), (self.L - 5, self.L - 1))]

    # ---- meshing

    def columns(self, fine=False):
        """Lattice columns as fractions of the half width; twice as many round the folds, where stations are close."""
        n = max(5, int(self.w1 * 2 / (1.15 if self.film else 2.4))) | 1
        return np.linspace(-1, 1, 2 * n - 1 if fine else n)

    def unroll(self, P):
        """Plan with the folds laid out flat, so that triangles round a bar follow it instead of cutting across."""
        s = P[:, 0].copy()
        a = s < 0
        s[a] = self.r0 * np.arcsin(np.clip(s[a] / self.r0, -1, 1))
        if not self.long:
            b = s > self.L
            s[b] = self.L + self.r1 * np.arcsin(np.clip((s[b] - self.L) / self.r1, -1, 1))
        return np.stack([s, P[:, 1]], 1)

    def loops(self, top=True):
        """Closed cut lines in (s, x): the outer outline first, then punched holes. Counter-clockwise outline."""
        cols = self.columns(True)[1:-1]
        if self.long:
            w = self.run[0, 1]
            end = np.stack([np.full(len(cols), self.run[0, 0]), cols * w], 1)
            out = np.vstack([self.run, end])[::-1]
            n = 28 if self.film else 12
            a = np.arange(n) / n * math.tau
            punch = lambda c, l: np.stack([c + HOLE_R * np.cos(a) + np.sign(np.round(np.cos(a), 6)) * (l - HOLE_R), HOLE_R * np.sin(a)], 1)
            return [out] + [punch(*self.cut_hole(i, top)) for i in range(len(HOLES))]
        w, w1, sA, sB = self.run[0, 1], self.run[-1, 1], self.run[0, 0], self.run[-1, 0]
        m = 9 if self.film else 5
        a = np.linspace(math.pi / 2, -math.pi / 2, 2 * m - 1)
        c = self.L - SLOT_L
        side = self.st[self.st > c + .2][::-1]
        U = np.vstack([np.stack([side, np.full(len(side), SLOT)], 1), np.stack([c - SLOT * np.cos(a), SLOT * np.sin(a)], 1),
                       np.stack([side, np.full(len(side), -SLOT)], 1)[::-1]])
        e1 = (cols * w1)[(cols * w1 > SLOT + .15)][::-1]
        e0 = cols * w
        out = np.vstack([self.run, np.stack([np.full(len(e1), sB), e1], 1), U, np.stack([np.full(len(e1), sB), -e1], 1)[::-1],
                         (self.run * [1, -1])[::-1], np.stack([np.full(len(e0), sA), e0], 1)])
        return [out[::-1]]

    def sheet(self, rows, step, top=True):
        """Triangulate the plan with points on offset rows, so creases and shoulders have edges running along them."""
        loops = self.loops(top)
        border = np.vstack(loops)
        pts, ties = [], []
        mir = [1] if self.long else [1, -1]
        for d in rows:
            p = self.run + d * self.inward
            ok = (self.dist(p[:, 0], p[:, 1]) > d - .02) & (p[:, 0] > -self.r0 + 1e-3) & (p[:, 0] < self.L + self.r1 - 1e-3)
            if self.film and d > .3:       # inside the shoulder every other station will do, except round the tip
                ok &= (np.arange(len(p)) % 2 == 0) | (self.long & (p[:, 0] > self.L - 16))
            at = np.flatnonzero(ok)
            for m in mir:
                if d < 1.7:                    # tie the points of each row together: a crease must not be bridged by stray triangles
                    base = len(border) + sum(map(len, pts))
                    ties += [(base + i, base + i + 1) for i in np.flatnonzero((np.diff(at) < 3) & (p[at[1:], 0] < self.L - 16 * self.long))]
                pts.append(p[ok] * [1, m])
        lip = (.05, .13, .3, .6) if self.film else (.10, .3, .7)
        if self.long:
            for l in loops[1:]:
                c = np.sign(np.round(l - l.mean(0), 6)) * [np.ptp(l[:, 0]) / 2 - HOLE_R, 0] + l.mean(0)
                pts += [c + (l - c) * (1 + e / HOLE_R) for e in lip]
        else:
            c = self.L - SLOT_L
            for e in lip[1:]:
                a = np.linspace(math.pi / 2, -math.pi / 2, 13 if self.film else 7)
                pts.append(np.stack([c - (SLOT + e) * np.cos(a), (SLOT + e) * np.sin(a)], 1))
                q = self.st[(self.st > c + .2) & (self.st < self.L + self.r1 - 1e-3)]
                pts += [np.stack([q, np.full(len(q), m * (SLOT + e))], 1) for m in (1, -1)]
        # interior lattice: follows the taper; tight stations round the bars
        F = self.columns()
        S, F = np.meshgrid(np.arange(step, self.L - .3 * step, step), F)
        S = S + (np.arange(len(S)) % 2)[:, None] * step * .5 * ((S > 1) & (S < self.L - 2))
        fold = self.st[(self.st < .01) | (self.st > self.L - .01)]
        S2, F2 = np.meshgrid(fold[(fold > -self.r0 + 1e-3) & (fold < self.L + self.r1 - 1e-3)], self.columns(True))
        S, F = np.r_[S.ravel(), S2.ravel()], np.r_[F.ravel(), F2.ravel()]
        g = np.stack([S, F * self.width(S)], 1)
        extra = []                          # stations that need their own lines: cross rows, flaps, folds, awl slits
        across = lambda s, f=self.columns(): np.stack([np.full(len(f), s), f * self.width(s)], 1)
        for r in self.rows:
            extra += [across(r + o) for o in ((-.7, -.45, -.27, -.13, 0, .13, .27, .45, .7) if self.film and top else (-.6, 0, .6))]
        if not top:
            extra += [across(e + o) for lo, hi in self.flaps() for e in (lo[0], hi[0]) if e > 1 and e < self.L - 8 for o in (-.03, .05, .1, .18)]
        elif self.film:
            f = np.linspace(-1, 1, 25)
            extra += [np.stack([self.crease_at(c, f * c[2]) + o * c[4], f * c[2]], 1) for c in self.creases for o in (-2.6, -1.7, -1, -.5, 0, .5, 1, 1.7, 2.6)]
        if extra:
            extra = np.vstack(extra)
            far = np.sqrt(((g[:, None] - extra[None]) ** 2).sum(-1).min(1)) > .3 * step
            g = np.vstack([g[far], extra])
        g = g[(self.dist(g[:, 0], g[:, 1]) > rows[-1] + .3) & (self.cuts(g[:, 0], g[:, 1], top) > lip[-1] + .3)]
        if self.film and top:
            a = np.arange(8) / 8 * math.tau
            star = np.vstack([[[0, 0]]] + [np.stack([r * .30 * np.cos(a + o), r * .125 * np.sin(a + o)], 1) for r, o in ((.6, 0), (1.1, .39), (1.65, 0), (2.3, .39))])
            u, v = self.pins[:, None, 2:], np.stack([-self.pins[:, 3], self.pins[:, 2]], 1)[:, None]
            star = self.pins[:, None, :2] + star[None, :, :1] * u + star[None, :, 1:] * v
            clear = lambda q: np.concatenate([((q[i:i + 400, None] - self.pins[None, :, :2]) ** 2).sum(-1).min(1) for i in range(0, len(q), 400)]) > .30 ** 2
            pts = [q[clear(q)] for q in pts if len(q)]
            g = np.vstack([g[clear(g)], star.reshape(-1, 2)])
        if self.long:
            g = g[g[:, 0] < self.L - rows[-1] - 1]
        P = np.vstack([border] + pts + [g])
        U = self.unroll(P)
        U[len(border):] += self.rng.uniform(-1e-4, 1e-4, (len(P) - len(border), 2))
        edges, o = [], 0
        for l in loops:
            edges += [(o + i, o + (i + 1) % len(l)) for i in range(len(l))]
            o += len(l)
        _, _, faces, orig, _, _ = delaunay_2d_cdt([Vector(p) for p in U], edges + ties, [], 0, 1e-7, True)
        back = np.array([o[0] for o in orig])
        F = back[np.array(faces)]
        C = P[F].mean(1)
        keep = (self.cuts(C[:, 0], C[:, 1], top) > -.01) & (np.abs(C[:, 1]) < self.width(C[:, 0]) - .002)    # no slivers outside the taper
        if self.long:                       # outside the tip the plain width test is too generous
            t = C[:, 0] > self.L - 14
            half = np.interp(C[t, 0], *self._tip())
            keep[t] &= np.abs(C[t, 1]) < half + .02
        F = F[keep]
        a, b, c = U[F[:, 0]], U[F[:, 1]], U[F[:, 2]]
        area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
        F[area < 0] = F[area < 0][:, ::-1]
        return P, F[np.abs(area) > 1e-7], loops

    def _tip(self):
        t = self.dense[(self.dense[:, 0] > self.L - 16) & (self.dense[:, 1] >= 0)]
        t = t[np.argsort(t[:, 0])]
        return t[:, 0], t[:, 1]

    def build(self, name, curve, mats, parent, origin):
        film = self.film
        top_rows = (.03, .10, .21, .38, .62, .88, 1.05, 1.14, 1.2, 1.26, 1.35, 1.55, 1.85, 2.1, 2.28, 2.4, 2.52, 2.7, 2.95, 3.2, 3.5, 3.9) if film else (.10, .32, .62, 1.02, 1.2, 1.38, 2.0, 2.4, 2.8, 3.7)
        P, F, loops = self.sheet(top_rows, .95 if film else 3.2)
        Q, G, low = self.sheet((.06, .2, .5, 1.9, 2.4, 2.9) if film else (.25,), 2.2 if film else 5, False)
        ht, hb = self.top(P[:, 0], P[:, 1]), self.bottom(Q[:, 0], Q[:, 1])
        dt, db = self.dist(P[:, 0], P[:, 1]), self.dist(Q[:, 0], Q[:, 1])
        ct = np.clip(self.cuts(P[:, 0], P[:, 1]), 0, 9)
        sm = self.seam(P[:, 0], P[:, 1])
        burn = [np.clip(.75 * self.slit(P[:, 0], P[:, 1]) + np.exp(-(dt / .42) ** 1.6) + .20 * np.exp(-((dt - CREASE_D) / .2) ** 2) + .16 * np.exp(-(sm / .4) ** 2) + .7 * np.exp(-ct / .3), 0, 1),
                np.clip(np.exp(-(db / .75) ** 2) + .5 * np.exp(-np.clip(self.cuts(Q[:, 0], Q[:, 1], False), 0, 9) / .3), 0, 1)]
        if self.cloth:                      # nobody burnishes the lining of a cloth strap
            burn[1] = burn[1] * .3
        if self.hole:                      # wax and dirt collect on the lip that the tongue rides on
            burn[0] = np.clip(burn[0] + .35 * np.exp(-(np.hypot((P[:, 0] - self.hole[0] - self.hole[1]) / .8, P[:, 1] / 1.1)) ** 2), 0, 1)
        # texture runs on over the shoulder and down the wall at its true size
        e = .01
        grad = np.stack([(self.dist(P[:, 0] + a, P[:, 1] + b) - self.dist(P[:, 0] - a, P[:, 1] - b)) / (2 * e) for a, b in ((e, 0), (0, e))], 1)
        grad[P[:, 0] < self.L - 20] *= [0, 1]
        ex = self.extra(dt)
        V, uv, B = [np.c_[P, ht], np.c_[Q, hb]], [P - grad * ex[:, None], Q + [0, 60]], burn
        # walls: convex like a burnished edge, with one faint glue line; a cloth strap shows the turned cloth above and its lining below
        fr = (.12, .34, .58, .63, .68, .85, 1.) if film else (.33, .67, 1.)
        faces, fm, base, off, offb = [], [], len(P) + len(Q), 0, 0
        for li, (l, lb) in enumerate(zip(loops, low)):
            n = len(l)
            i = np.arange(n)
            j = (i + 1) % n
            tan = l[j] - l[i - 1]
            out = np.stack([tan[:, 1], -tan[:, 0]], 1) / np.linalg.norm(tan, axis=1)[:, None] * (1 if li == 0 else -1)
            hi, lo = ht[off:off + n], hb[offb:offb + n]
            uo = uv[0][off:off + n]
            idx = [off + i]
            for f in fr:                    # the last ring repeats the lining's border so that it can carry its own UV; welded in mesh()
                bulge = (.13 if li == 0 else .03) * math.sin(math.pi * min(f, 1)) ** .7 * np.clip((hi - lo) / 1.5, 0, 1) if f < 1 else 0 * hi
                if li == 0 and film:
                    bulge = bulge - (.09 if self.cloth else .03) * math.exp(-((f - .63) / .03) ** 2) * (hi - lo > .5)
                V.append(np.c_[l + (lb - l) * f + out * bulge[:, None], hi + (lo - hi) * f])
                uv.append(uo + out * ((hi - lo) * f)[:, None])
                B.append(np.full(n, .3 if self.cloth and li == 0 and f > .64 else 1.))
                idx.append(base + i)
                base += n
            for q, f in enumerate(fr):
                A, D = idx[q], idx[q + 1]
                f4 = np.stack([A[i], D[i], D[j], A[j]], 1)
                if li:                      # hole loops run the same way round, but their material is on the outside
                    f4 = f4[:, ::-1]
                thin = ((hi - lo)[i] < 1e-6) & ((hi - lo)[j] < 1e-6)
                faces.append(f4[~thin])
                fm.append(np.full((~thin).sum(), (0 if f < .64 else 2) if self.cloth and li == 0 else 1))
            off, offb = off + n, offb + n
        V, uv, B = np.vstack(V), np.vstack(uv), np.concatenate(B)
        allf = [tuple(f) for f in F] + [tuple(f[::-1] + len(P)) for f in G] + [tuple(f) for f in np.vstack(faces)]
        mi = np.r_[np.zeros(len(F), int), np.full(len(G), 2), np.concatenate(fm)]
        bend = np.clip(.03 + curve.bend(V[:, 0]) * 5 + .4 * np.exp(-((V[:, 0] - 8) / 6) ** 2) + (.6 * np.exp(-((V[:, 0] - 58) / 4) ** 2) if self.hole else 0), 0, 1)
        d = np.r_[dt, db, np.zeros(len(V) - len(P) - len(Q))]
        hem = 1 - ss(3.0, 3.5, d)          # crosses 0.5 on the fold line of the cloth
        return mesh(name, curve.place(*V.T), allf, mats, mi, uv / 10, parent, origin, {'burn': B, 'bend': bend, 'hem': hem}, merge=1e-5, sharp=50)

    def threads(self, name, curve, mat, parent, origin):
        """Saddle stitches: each one crosses from one end of a slanted awl slit to the other end of the next, lies half sunk in
        the leather, turns down on a round arc at both ends, and no two are quite alike."""
        V, F, U, ends, o, g = [], [], [], [], 0, self.rng
        turn = .52
        for under, nc, na, ns in ([(0, 3, 4, 10), (1, 2, 2, 5)] if self.film else [(0, 1, 2, 6)]):
            phi = np.arange(ns) / ns * math.tau - math.pi / 2                 # UV seam underneath, buried in the leather
            th = math.pi / 2 * (np.arange(1, na + 1) / na) ** 1.25         # stations bunch where the turn shows, not where it is buried
            for (line, _), axes in zip(self.lines, self.axes):
                for i in range(len(line) - 1):
                    p, q = line[i] + .24 * axes[i], line[i + 1] - .24 * axes[i + 1]
                    if under:                                                 # behind, the thread takes the other diagonal
                        p, q = line[i] - .24 * axes[i], line[i + 1] + .24 * axes[i + 1]
                    e = q - p
                    L = np.linalg.norm(e) / 2
                    e = e / (2 * L)
                    side = np.array([-e[1], e[0]])
                    r = THREAD_R * (1 + g.normal(0, .03))
                    m = np.linspace(-(L - turn), L - turn, nc) if nc > 1 else np.zeros(1)
                    a = np.r_[-(L - turn) - turn * np.sin(th[::-1]), m, L - turn + turn * np.sin(th)]
                    drop = np.r_[(1 - np.cos(th[::-1])), 0 * m, 1 - np.cos(th)] * (.68 + g.normal(0, .03))
                    path = (p + q) / 2 + side * g.normal(0, .02) + np.outer(a, e) + np.outer(.03 * g.normal() * (1 - (a / L) ** 2), side)
                    arc = (.06 + g.normal(0, .012)) * (1 - (a / L) ** 2)
                    if under:
                        z = self.bottom(path[:, 0], path[:, 1]) - .01 + drop
                    else:
                        z = self.top(path[:, 0], path[:, 1], sink=False) - .075 + arc - drop
                    t = np.stack([np.gradient(a), np.gradient(z)], 1)
                    t /= np.linalg.norm(t, axis=1)[:, None]
                    r = r * (1 + .05 * np.sin(g.uniform(0, 6.3) + a * g.uniform(3, 6)))[:, None]      # spun yarn is never a clean rod
                    A, B = (r * 1.08 * np.cos(phi))[..., None], (r * (.55 if under else .80) * np.sin(phi))[..., None]
                    C = np.c_[path, z][:, None]
                    N = np.stack([-t[:, 1] * e[0], -t[:, 1] * e[1], t[:, 0]], 1)[:, None]
                    V.append((C + A * np.r_[side, 0] + B * N).reshape(-1, 3))
                    nr = len(a)
                    i0, j = np.meshgrid(np.arange(nr - 1), np.arange(ns), indexing='ij')
                    k = (j + 1) % ns
                    # (e, side, up) is always right-handed, so this winding faces outward on every stitch
                    F.append(np.stack([i0 * ns + j, i0 * ns + k, (i0 + 1) * ns + k, (i0 + 1) * ns + j], -1).reshape(-1, 4) + o)
                    ends.append(np.stack([o + np.arange(ns)[::-1], o + (nr - 1) * ns + np.arange(ns)]))
                    o += nr * ns
                    acc = np.r_[0, np.cumsum(np.hypot(np.diff(a), np.diff(z)))]
                    U.append(np.stack([np.repeat(acc + g.uniform(0, 50), ns), np.tile(phi * THREAD_R, nr)], -1))
        V, F, U = np.vstack(V), np.vstack(F), np.vstack(U)
        E = [e for pair in ends for e in pair]                                # buried caps: every stitch is a closed solid
        cap = U[np.concatenate(E)]
        U = U[F]
        # the quad that closes the ring would run the texture backwards: carry it on past the seam instead
        U[..., 1] = np.where(np.ptp(U[..., 1], axis=1)[:, None] > 3 * THREAD_R, U[..., 1] % (math.tau * THREAD_R), U[..., 1])
        return mesh(name, curve.place(*V.T), [*F, *E], [mat], None, np.vstack([U.reshape(-1, 2), cap]) / 10, parent, origin, sharp=180)


def mesh(name, V, F, mats, mi, uv, parent, origin=(0, 0, 0), attrs=None, merge=0, sharp=None, solid=False):
    """numpy -> object. `uv` is per vertex or per loop. `solid` turns a closed part right side out if it is not."""
    if solid:
        W = np.asarray(V) - np.mean(V, 0)
        vol = sum(np.einsum('ij,ij->', W[A[:, 0]], np.cross(W[A[:, n]], W[A[:, n + 1]])) for m in {len(f) for f in F}
                  for A in [np.array([f for f in F if len(f) == m])] for n in range(1, m - 1))
        if vol < 0:
            F = [tuple(f)[::-1] for f in F]
    me = bpy.data.meshes.new(name)
    me.from_pydata((np.asarray(V) - np.asarray(origin)).tolist(), [], [tuple(int(i) for i in f) for f in F])
    for m in mats:
        me.materials.append(common.mat(m))
    if mi is not None:
        me.polygons.foreach_set('material_index', np.asarray(mi, dtype=np.int32))
    li = np.empty(len(me.loops), dtype=np.int32)
    me.loops.foreach_get('vertex_index', li)
    uv = np.asarray(uv, dtype=np.float32)
    me.uv_layers.new(name='UVMap').data.foreach_set('uv', (uv if len(uv) == len(li) and len(uv) != len(V) else uv[li]).ravel())
    for key, val in (attrs or {}).items():
        me.attributes.new(key, 'FLOAT', 'POINT').data.foreach_set('value', np.asarray(val, dtype=np.float32))
    if merge:
        import bmesh
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=merge)
        bm.to_mesh(me)
        bm.free()
    me.update()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.parent, o.location = parent, origin
    if sharp:
        me.shade_smooth()
        me.set_sharp_from_angle(angle=math.radians(sharp))
    return o


def sweep(rings, closed_path=False, caps=False):
    """Quads between consecutive closed rings of equal size. Returns faces."""
    n, m = len(rings), len(rings[0])
    F = []
    for i in range(n if closed_path else n - 1):
        a, b = i * m, ((i + 1) % n) * m
        F += [(a + j, a + (j + 1) % m, b + (j + 1) % m, b + j) for j in range(m)]
    if caps:
        F += [tuple(range(m))[::-1], tuple((n - 1) * m + j for j in range(m))]
    return F


# ---------------------------------------------------------------- keepers

def keeper(name, body, stack, slack, curve, s0, mats, parent, origin, film, skew=0.0, lean=0.0, fixed=False):
    """A leather band over the strap. `stack` is the height it has to clear, `slack` how far an empty loop billows. The fixed one
    is sewn in between leather and lining, so it comes out of the strap's edge; the sliding one is a closed ring, lapped below."""
    w = float(body.width(s0)) + (.12 if fixed else .22)
    hi, half, r = stack + .12 + slack, 2.6 if fixed else 2.35, 1.2 + .5 * slack
    b = .10 + .28 * slack                   # slack leather bellies out at the sides
    up = [(w + .05, .9), (w + .5 * b, .3 * hi), (w + b, .58 * hi), (w + .6 * b + .12, hi - r), (w + .10, hi + .02), (w - r, hi + .06 + .08 * slack), (w * .45, hi + .14 - .10 * slack)]
    low = [(w - 1.3, .98), (w - .5, .98), (w + .02, .92)] if fixed else [(w * .5, -.10), (w - 1.1, -.10), (w - .1, -.10), (w + .04, .25)]
    c = np.array(low + up[fixed:] + [(0, hi + .16 - .16 * slack)])
    c = np.vstack([c, c[-2::-1] * [-1, 1]])
    if fixed:
        path = bspline(c, 20)
    else:
        c = np.vstack([c, [[0, -.10]]])
        path = bspline(np.vstack([c[-3:], c, c[:3]]), 20)[20 * 3:-20 * 3 - 1]
    acc = np.r_[0, np.cumsum(np.hypot(*np.diff(np.vstack([path, path[:1]]), axis=0).T))]
    total = acc[-2] if fixed else acc[-1]
    n = int(total / (.55 if film else 1.15))
    u = np.linspace(0, total, n + 1)[:n + bool(fixed)]
    path = np.stack([np.interp(u, acc, np.r_[path[:, i], path[0, i]]) for i in (0, 1)], 1)
    t = np.gradient(path, axis=0) if fixed else np.roll(path, -1, 0) - np.roll(path, 1, 0)
    nrm = np.stack([t[:, 1], -t[:, 0]], 1) / np.linalg.norm(t, axis=1)[:, None]
    # band section, (along s, outward): a barely domed grain side with one soft creased line, rounded rims, flat flesh side
    th, g = KEEP_T, half - .8
    if film:
        arc = [(half - .26 + .26 * math.sin(a), th - .27 + .27 * math.cos(a)) for a in np.linspace(0, math.pi / 2, 6)]
        sec = [(0, th + .06), (g * .5, th + .05), (g - .28, th + .025), (g - .12, th + .005), (g, th - .035), (g + .12, th + .005), (g + .3, th + .01)] + arc + [(half + .02, th * .42), (half - .03, .14), (half - .16, .02), (g, 0)]
    else:
        sec = [(0, th + .05), (half - .25, th), (half, th - .25), (half, .1)]
    sec = np.array(sec + [(-a, o) for a, o in sec[::-1] if a > 1e-6])
    nx = np.roll(sec, -1, 0)
    mid = np.abs(sec[:, 0] + nx[:, 0]) / 2
    kind = np.where((sec[:, 1] + nx[:, 1] < .2) & (mid < half - .05), 2, np.where((np.minimum(sec[:, 1], nx[:, 1]) < th * .55) & (mid > half - .3), 1, 0))
    lap = 0 if fixed else .16 * ss(-5.0, -4.8, path[:, 0]) * (1 - ss(0, 4, path[:, 0])) * (path[:, 1] < .3)
    A, O = np.meshgrid(sec[:, 0], sec[:, 1])[0], sec[:, 1][None] * (1 + np.reshape(lap, (-1, 1)) / th)
    A = A[:1] * np.ones((len(path), 1))
    X, H = path[:, :1] + O * nrm[:, :1], path[:, 1:] + O * nrm[:, 1:]
    V = np.stack([s0 + A + skew * X + math.tan(lean) * H, X, H], -1).reshape(-1, 3)
    run = np.stack(np.broadcast_arrays(u[:, None] + 7 * s0, A + 90), -1).reshape(-1, 2)
    m = len(sec)
    F = sweep(V.reshape(len(path), m, 3), not fixed, caps=fixed)
    UV = np.array([run[i] for f in F for i in f])
    if not fixed:                             # the closing ring of quads carries on past the seam
        q = UV[-4 * m:].reshape(m, 4, 2)
        q[:, 2:, 0] += total
    burn = np.tile(np.exp(-(np.maximum(0, half - np.abs(sec[:, 0])) / .32) ** 1.5) * (sec[:, 1] > -1), len(path))
    if fixed:                                 # darkened where it is tucked in and glued
        burn = np.maximum(burn, np.exp(-np.repeat(np.minimum(u, total - u), m) / 1.3))
    F = [tuple(f) for f in F]
    mi = np.r_[np.tile(kind, len(path) - fixed), [1, 1] if fixed else []].astype(int)
    return mesh(name, curve.place(*V.T), F, mats, mi, UV / 10, parent, origin, {'burn': burn, 'bend': np.full(len(V), .25), 'hem': 0 * burn}, sharp=50, solid=True)


# ---------------------------------------------------------------- buckle

BAR_R, CB_IN, CB_OUT, FRAME_H, ARCH = .75, 8.6, 11.35, .95, .45
WRAP = .58                            # the tongue's strip where it is folded round the bar
RC = BAR_R + .05 + WRAP / 2           # radius of that fold
LEAVE = math.radians(119)             # where on the bar the tongue leaves it


def arch(y):
    """The frame follows the wrist."""
    return -ARCH * (np.clip(y, 0, None) / CB_OUT) ** 2


def tongue_h(y):
    """Centre line of the tongue above the bar: it leaves its loop on a tangent, climbs straight through the strap and bows
    down to its seat on the crossbar."""
    y0, h0, m0 = RC * math.cos(LEAVE), RC * math.sin(LEAVE), -1 / math.tan(LEAVE)
    h1, m1, D = float(frame_h(10) + arch(10)) - .38 + .47, -.16, 11 - y0
    f = (np.asarray(y, float) - y0) / D
    return h0 + m0 * D * f * (1 - f) ** 2 + (h1 - h0) * f * f * (3 - 2 * f) - m1 * D * f * f * (1 - f)


def tongue_t(y):
    """Half thickness: flat strip round the bar, forged thicker where it does its work."""
    return WRAP / 2 + (.47 - WRAP / 2) * ss(.2, 2.6, y)


def tongue_w(y):
    """Half width: a full loop on the bar, a waist that goes through the hole, a slight swell, then a taper."""
    return .82 + .40 * (1 - ss(0, 1.5, y)) + .13 * ss(3.5, 6.5, y) - .16 * ss(6.5, 11, y)


def frame_h(y):
    """Half thickness: round ears at the hinge, slim arms, full crossbar."""
    y = np.asarray(y, float)
    h = .80 + .32 * np.exp(-(y / 1.7) ** 2) + (FRAME_H - .80) * ss(4, 8.6, y)
    return h * np.sqrt(np.clip(1 - (np.clip(-y, 0, None) / 1.4) ** 2, 0, 1))


def chamfered(W, H, c, cb, camber, film):
    """Closed section (a in 0..W, h) with polished chamfers, broken corners and a barely crowned top. Returns points, kinds."""
    e = min(.055, c * .2)
    q = .7071 * e
    def cut(p, d0, d1):                     # a two-facet radius on each corner so that every arris catches light
        return [(p[0] - d0[0] * e, p[1] - d0[1] * e), (p[0] + (d1[0] - d0[0]) * e * .22, p[1] + (d1[1] - d0[1]) * e * .22), (p[0] + d1[0] * e, p[1] + d1[1] * e)] if film else [p]
    R = .7071
    pts, kind = [], []
    def add(ps, k):
        for p in ps:
            pts.append(p); kind.append(k)
    add(cut((c, H), (-1, 0), (-R, -R)), 1)
    add(cut((0, H - c), (-R, -R), (0, -1)), 1)
    add(cut((0, -H + cb), (0, -1), (R, -R)), 1)
    add(cut((cb, -H), (R, -R), (1, 0)), 1)
    kind[-1] = 2
    add(cut((W - cb, -H), (1, 0), (R, R)), 1)
    add(cut((W, -H + cb), (R, R), (0, 1)), 1)
    add(cut((W, H - c), (0, 1), (-R, R)), 1)
    add(cut((W - c, H), (-R, R), (-1, 0)), 1)
    kind[-1] = 0
    for f in ((.75, .5, .25) if film else ()):
        add([(c + (W - 2 * c) * f, H + camber * (1 - (2 * f - 1) ** 2))], 0)
    return pts, kind


def buckle_frame(ctx, spec, curves):
    """Hinge point and the buckle's own axes (rows X, Y, Z) in world space."""
    A = curves['a']
    hinge = A.place(LEN_A, 0, 1.1)
    hinge = hinge.reshape(3)
    X = A.place(LEN_A, -1, 1.1).reshape(3) - hinge   # strap space runs x the other way; this keeps X, Y, Z right-handed
    Y = A.place(LEN_A + 1, 0, 1.1).reshape(3) - hinge
    Y /= np.linalg.norm(Y)
    Z = np.cross(X, Y)
    a = buckle_tilt(ctx, spec, curves, hinge, Y, Z)
    return hinge, np.stack([X, Y * math.cos(a) + Z * math.sin(a), Z * math.cos(a) - Y * math.sin(a)])


def buckle(ctx, spec, curves, parent, film):
    """Pin buckle: a bowed U-shaped frame hinged on a bar, and a tongue that wraps the bar and rests in a seat."""
    metal = 'gold' if spec['caseMetal'] == 'gold' else 'steel'
    mats = [metal + '_brushed', metal + '_polished', metal + '_satin']
    hinge, M = buckle_frame(ctx, spec, curves)
    put = lambda P: np.asarray(P) @ M + hinge

    # frame: matching samples on the inner and outer outline of half the U, then mirrored
    wi = spec['lugWidth'] / 2 - 2 + .4
    wo = wi + 2.0
    na, nc, nb = (16, 13, 7) if film else (6, 5, 2)
    ri, ro = 1.7, 3.6
    I, O = [], []
    ys = np.r_[-1.4 * np.cos(np.linspace(0, math.pi / 2, 9 if film else 4)), np.linspace(0, 1, na)[1:] * (CB_IN - ri)]
    waist = lambda y: .22 * math.sin(math.pi * min(1, max(0, y / 9)))       # the arms draw in a touch
    for y in ys:
        f = max(0, y) / (CB_IN - ri)
        I.append((wi, y)); O.append((wo - waist(y), y if y < 0 else f * (CB_OUT - ro - .55)))
    bow = lambda x: .55 * (1 - (x / wo) ** 2)                                # crossbar outer edge is a shallow arc
    for a in np.linspace(0, math.pi / 2, nc)[1:]:
        I.append((wi - ri + ri * math.cos(a), CB_IN - ri + ri * math.sin(a)))
        x = wo - ro + ro * math.cos(a)
        O.append((x - waist(CB_OUT - ro - .55) * math.cos(a), CB_OUT - ro - .55 + ro * math.sin(a) + bow(x) * math.sin(a)))
    xi, xo = I[-1][0], O[-1][0]
    f = np.linspace(0, 1, nb + 1)[1:-1] * .8
    seat = [1.45, 1.3, 1.15, 1.0, .6, 0] if film else [1.4, 1.05, 0]
    for g in f:
        I.append((xi + (1.7 - xi) * g / .8, CB_IN)); x = xo + (1.7 - xo) * g / .8; O.append((x, CB_OUT - .55 + bow(x)))
    for x in seat:
        I.append((x, CB_IN)); O.append((x, CB_OUT - .55 + bow(x)))
    I, O = np.array(I), np.array(O)
    I, O = np.vstack([I, I[-2::-1] * [-1, 1]]), np.vstack([O, O[-2::-1] * [-1, 1]])
    rings, uv, mi = [], [], []
    path = np.r_[0, np.cumsum(np.hypot(*np.diff((I + O) / 2, axis=0).T))]
    for i, o, u in zip(I, O, path):
        W = np.linalg.norm(o - i); e = (o - i) / W
        hy = (i[1] + o[1]) / 2
        H = max(float(frame_h(hy)), 1e-3)
        c = .34 * min(1, H / .8)
        dip = .38 * float(1 - ss(1.0, 1.38, abs(i[0]))) if hy > CB_IN else 0
        sec, kind = chamfered(W, H, c, min(.2, H * .3), .04, film)
        ring = []
        for (a, h) in sec:
            q = i + e * a
            hh = h - (dip if h > 0 else 0)
            ring.append((q[0], q[1], hh + float(arch(q[1]))))
            uv.append((q[1], q[0]))
        rings.append(ring); mi.append(kind)
    V = np.array(rings).reshape(-1, 3)
    F = sweep(rings, caps=True)
    m = [k for kind in mi[:-1] for k in kind] + [1, 1]
    F = [f[::-1] for f in F]
    root = mesh('buckle', put(V), F, mats, m, np.array(uv) / 10, parent, hinge, merge=1e-5, solid=True)
    common.finish(root, 30)

    # hinge bar with its riveted ends just proud of the ears
    ns = 32 if film else 12
    prof = [(-wo - .02, .0), (-wo - .02, .5), (-wo + .06, .6), (-wo + .3, .6), (-wo + .3, BAR_R), (wo - .3, BAR_R), (wo - .3, .6), (wo - .06, .6), (wo + .02, .5), (wo + .02, .0)]
    a = np.arange(ns) / ns * math.tau
    rings = [[(x, max(r, 1e-3) * math.cos(t), max(r, 1e-3) * math.sin(t)) for t in a] for x, r in prof]
    V = np.array(rings).reshape(-1, 3)
    bar = mesh('buckle_bar', put(V) - hinge, sweep(rings, caps=True), [mats[1]], None, V[:, :2] / 10, root, solid=True)
    common.finish(bar, 30)

    # tongue: one strip that wraps the bar from below, then runs out to the crossbar
    ph = np.radians(np.linspace(-50, math.degrees(LEAVE) - 360, 24 if film else 8))
    P = [(RC * math.cos(p), RC * math.sin(p)) for p in ph]
    end_y = 11.0
    yb = np.linspace(RC * math.cos(LEAVE) + .25, end_y, 32 if film else 10)
    run = list(zip(yb, tongue_h(yb)))
    nose_y = [end_y + .75 * math.sin(t) for t in np.linspace(0, math.pi / 2, 7 if film else 3)[1:]]      # stations bunch up at the very tip
    slope = (run[-1][1] - run[-2][1]) / (run[-1][0] - run[-2][0])
    run += [(y, run[len(yb) - 1][1] + slope * (y - end_y) - .10 * ((y - end_y) / .75) ** 2) for y in nose_y]
    P = np.array(P + run)
    t = np.gradient(P, axis=0); t /= np.linalg.norm(t, axis=1)[:, None]
    n = np.stack([-t[:, 1], t[:, 0]], 1)
    nw = len(ph)
    rings, uv, mi = [], [], []
    for i, (p, e) in enumerate(zip(P, n)):
        y = max(0, p[0]) if i >= nw else 0
        w, th = float(tongue_w(y)), float(tongue_t(y))
        if y > end_y:
            f = math.sqrt(max(1e-4, 1 - ((y - end_y) / .76) ** 2))
            w, th = w * f, th * (.45 + .55 * f)
        sec, kind = chamfered(2 * w, th, min(.24, th * .55, w * .5), min(.12, th * .3, w * .3), .03, film)
        rings.append([(a - w, *(p + e * h)) for a, h in sec])
        uv += [(y if i >= nw else (i - nw) * .2, a) for a, h in sec]
        mi.append(kind)
    V = np.array(rings).reshape(-1, 3)
    F = [f[::-1] for f in sweep(rings, caps=True)]
    m = [k for kind in mi[:-1] for k in kind] + [1, 1]
    tongue = mesh('buckle_tongue', put(V) - hinge, F, mats, m, np.array(uv) / 10, root, solid=True)
    common.finish(tongue, 30)
    return root


def buckle_tilt(ctx, spec, curves, hinge, Y, Z):
    """Swing the frame until the crossbar rests on the floor (flat) or on the long half (closed)."""
    k = spec['diameter'] / 39
    ys = np.linspace(CB_IN - .3, CB_OUT, 12)
    low = -frame_h(ys) + arch(ys)
    if getattr(ctx, 'pose', 'closed') == 'flat':
        fl = floor_z(ctx, k)
        for a in np.linspace(.4, -.4, 801):
            z = hinge[2] + ys * (Y[2] * math.cos(a) + Z[2] * math.sin(a)) + low * (Z[2] * math.cos(a) - Y[2] * math.sin(a))
            if z.min() < fl + .015:
                return a
        return 0
    s = np.linspace(40, 75, 200)
    p = curves['b'].place(s, 0, float(thick(60, k)) + proud(spec) + .03) - hinge
    y, h = p @ Y, p @ Z
    for a in np.linspace(-.5, .6, 1101):
        yy, hh = y * math.cos(a) + h * math.sin(a), h * math.cos(a) - y * math.sin(a)
        m = (yy > CB_IN - .4) & (yy < CB_OUT + .3)
        if m.any() and (hh[m] < -frame_h(yy[m]) + arch(yy[m]) - .05).all():
            return a
    return 0


# ---------------------------------------------------------------- materials

def derive(base, name, color, build):
    """New material `name` from a library one: same BSDF, our own node work. `base` is kept for the browser's lookup."""
    m = bpy.data.materials.get(name)
    if m:
        return name
    m = materials.get(base).copy()
    m.name = name
    m['base'], m['tint'] = base, color
    nt = m.node_tree
    for n in list(nt.nodes):
        if n.type not in ('BSDF_PRINCIPLED', 'OUTPUT_MATERIAL'):
            nt.nodes.remove(n)
    p = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    p.inputs['Base Color'].default_value = (*color, 1)
    m.diffuse_color = (*color, 1)
    build(Nodes(nt), p, color)
    return name


class Nodes:
    """A tiny expression layer over shader nodes. Sockets or numbers in, sockets out."""

    def __init__(self, nt):
        self.nt = nt

    def set(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket):
            self.nt.links.new(v, sock)
        elif isinstance(v, (tuple, list)) and len(v) == 3 and sock.type == 'RGBA':
            sock.default_value = (*v, 1)
        else:
            sock.default_value = v

    def new(self, kind, ins=None, **props):
        n = self.nt.nodes.new('ShaderNode' + kind)
        for a, v in props.items():
            setattr(n, a, v)
        for a, v in (ins or {}).items():
            self.set(n.inputs[a], v)
        return n

    def m(self, op, a, b=0., c=0.):
        n = self.new('Math', operation=op)
        for i, v in enumerate((a, b, c)):
            self.set(n.inputs[i], v)
        return n.outputs[0]

    def add(self, a, b): return self.m('ADD', a, b)
    def mul(self, a, b): return self.m('MULTIPLY', a, b)

    def step(self, x, lo, hi, a=0., b=1.):
        return self.new('MapRange', {'Value': x, 'From Min': lo, 'From Max': hi, 'To Min': a, 'To Max': b}, interpolation_type='SMOOTHSTEP').outputs[0]

    def mm(self, sx=1., sy=1.):
        """UV in millimetres, scaled."""
        return self.new('Mapping', {'Vector': self.new('UVMap').outputs[0], 'Scale': (10 * sx, 10 * sy, 1)}).outputs[0]

    def noise(self, v, scale=1., detail=3., rough=.5, dist=0.):
        return self.new('TexNoise', {'Vector': v, 'Scale': scale, 'Detail': detail, 'Roughness': rough, 'Distortion': dist}).outputs[0]

    def attr(self, name):
        return self.new('Attribute', attribute_name=name).outputs['Fac']

    def mix(self, f, a, b, blend='MIX'):
        n = self.new('Mix', data_type='RGBA', blend_type=blend)
        s = [i for i in n.inputs if i.enabled]
        for i, v in zip(s, (f, a, b)):
            self.set(i, v)
        return next(o for o in n.outputs if o.enabled)

    def bump(self, h, dist, normal=None):
        """Height in 0..1 times `dist` millimetres."""
        ins = {'Height': h, 'Distance': dist, 'Strength': 1.}
        if normal is not None:
            ins['Normal'] = normal
        return self.new('Bump', ins).outputs[0]


def calf(n, p, c):
    """Full-grain calf: fine irregular cells everywhere, small pores in clusters, folds that open only where the strap bends,
    wax that sits unevenly. Relief does the work; colour only follows it faintly."""
    uv = n.mm()
    burn, bend = n.attr('burn'), n.attr('bend')
    def warp(f, scale):                                                  # wobble the coordinates so that no cell is a clean polygon
        mix = n.new('Mix', data_type='VECTOR')
        s = [i for i in mix.inputs if i.enabled]
        for i, v in zip(s, (f, uv, n.new('TexNoise', {'Vector': uv, 'Scale': scale, 'Detail': 5., 'Roughness': .6}).outputs['Color'])):
            n.set(i, v)
        return next(o for o in mix.outputs if o.enabled)
    v = warp(.22, 1.6)
    patch = n.step(n.noise(uv, .16, 2.), .34, .68, .55, 1.)             # grain is never even across a hide
    cells = lambda sc, hi: n.step(n.new('TexVoronoi', {'Vector': v, 'Scale': sc}, feature='DISTANCE_TO_EDGE').outputs['Distance'], 0, hi)
    grain = n.add(n.mul(cells(3.3, .25), .5), n.mul(cells(7.5, .28), .5))
    pore = n.new('TexVoronoi', {'Vector': warp(.12, 2.3), 'Scale': 3.9, 'Randomness': 1.}).outputs['Distance']
    pore = n.mul(n.step(pore, .06, .19, 1., 0.), n.step(n.noise(uv, .55, 2.), .44, .60))
    fold = n.noise(n.mm(.8, .16), 1., 2., .45, .6)                     # long across the strap, short along it
    fold = n.step(n.m('ABSOLUTE', n.add(fold, -.5)), 0, .10)            # ridged: soft valleys
    fold = n.add(1., n.mul(n.add(fold, -1.), n.mul(bend, n.step(n.noise(uv, .13, 1.), .40, .66))))
    cloud, mott = n.noise(n.mm(.05, .09), 1., 4., .55), n.noise(uv, .8, 5., .6)
    tone = n.add(n.step(cloud, .3, .7, .68, 1.06), n.mul(n.add(mott, -.5), .26))
    tone = n.mul(tone, n.mul(n.add(1., n.mul(pore, -.14)), n.mul(n.add(.90, n.mul(fold, .10)), n.add(.91, n.mul(grain, .10)))))
    hide = tuple(x * .93 + .07 * sum(c) / 3 for x in c)                   # dye never covers the hide completely
    col = n.mix(1., hide, n.new('CombineColor', {0: tone, 1: n.m('POWER', tone, 1.1), 2: n.m('POWER', tone, 1.25)}).outputs[0], 'MULTIPLY')
    n.set(p.inputs['Base Color'], n.mix(n.mul(burn, .95), col, tuple(x * f for x, f in zip(c, BURNISH))))
    wax = n.step(n.noise(uv, .22, 4., .6), .32, .68)
    n.set(p.inputs['Roughness'], n.add(n.add(.50, n.mul(wax, .14)), n.add(n.mul(pore, .12), n.mul(burn, -.06))))
    n.set(p.inputs['Coat Weight'], .04); n.set(p.inputs['Coat Roughness'], .35)
    n.set(p.inputs['Specular IOR Level'], .38)
    raw = n.add(1., n.mul(burn, -.92))                                   # burnishing irons the grain flat towards the edge
    b = n.bump(n.noise(uv, .5, 2.), .03)
    b = n.bump(n.mul(fold, raw), .035, b)
    b = n.bump(n.mul(raw, n.add(n.mul(n.mul(grain, patch), .8), n.mul(pore, -.8))), .016, b)
    n.set(p.inputs['Normal'], n.bump(n.mul(raw, n.noise(uv, 9., 4., .65)), .008, b))


def cloth(n, p, c):
    """Sailcloth: a plain weave of flat, slightly shiny yarns, each its own shade. The hem is the same cloth folded back, so its
    weave runs a few degrees off."""
    P = .36
    rot = lambda a: n.new('SeparateXYZ', {0: n.new('Mapping', {'Vector': n.new('UVMap').outputs[0], 'Scale': (10 / P,) * 3, 'Rotation': (0, 0, math.radians(a))}).outputs[0]})
    hem = n.m('GREATER_THAN', n.attr('hem'), .5)
    A, B = rot(.6), rot(-5.)
    pick = lambda i: n.add(n.mul(A.outputs[i], n.m('SUBTRACT', 1., hem)), n.mul(B.outputs[i], hem))
    wob = n.mul(n.add(n.noise(n.mm(), .5, 2.), -.5), .5)                 # no weave is ruled with a straightedge
    U, V = n.add(pick(0), wob), n.add(pick(1), wob)
    iu, iv, fu, fv = n.m('FLOOR', U), n.m('FLOOR', V), n.m('FRACT', U), n.m('FRACT', V)
    def yarn(across, along, row):
        """A flat yarn that swims over one neighbour and under the next."""
        q = n.add(n.mul(across, 2.), -1.)
        crown = n.m('SQRT', n.m('MAXIMUM', n.add(1., n.mul(n.mul(q, q), -.96)), 0.))
        return n.add(n.mul(crown, .5), n.mul(n.m('SINE', n.mul(n.add(along, row), math.pi)), .5))
    ha, hb = yarn(fv, U, iv), yarn(fu, V, n.add(iu, 1.))
    warp = n.m('GREATER_THAN', ha, hb)
    weft = n.m('SUBTRACT', 1., warp)
    h = n.m('SMOOTH_MAX', ha, hb, .06)
    fil = n.add(n.mul(warp, n.noise(n.mm(.9, 22), 1., 2.)), n.mul(weft, n.noise(n.mm(22, .9), 1., 2.)))     # filaments follow the yarn on top
    ra = n.new('TexWhiteNoise', {'W': iv}, noise_dimensions='1D').outputs['Value']
    rb = n.new('TexWhiteNoise', {'W': n.add(iu, 71.3)}, noise_dimensions='1D').outputs['Value']
    shade = n.add(n.mul(warp, n.add(.94, n.mul(ra, .20))), n.mul(weft, n.add(.74, n.mul(rb, .20))))
    shade = n.mul(n.mul(shade, n.step(h, .1, .9, .30, 1.08)), n.add(.78, n.mul(fil, .44)))
    # the fold line of the hem lies in its own small shadow
    line = n.m('ABSOLUTE', n.add(n.attr('hem'), -.5))
    shade = n.mul(shade, n.step(line, .05, .45, .55, 1.))
    lit = tuple(min(1, x * 1.2 + .003) for x in c)
    n.set(p.inputs['Base Color'], n.mix(1., lit, n.new('CombineColor', {0: shade, 1: shade, 2: shade}).outputs[0], 'MULTIPLY'))
    n.set(p.inputs['Roughness'], n.add(.55, n.mul(fil, .2)))
    n.set(p.inputs['Specular IOR Level'], .3)
    n.set(p.inputs['Normal'], n.bump(fil, .012, n.bump(h, .09)))


def edge(n, p, c):
    """Burnished edge: fibres rubbed down with wax to one dark satin skin. Short broken fibres, never long streaks."""
    f, w = n.noise(n.mm(1.5, 6), 1., 4., .6), n.noise(n.mm(), .45, 3.)
    n.set(p.inputs['Base Color'], n.mix(n.add(n.mul(f, .6), n.mul(w, .4)), tuple(x * .86 for x in c), tuple(x * 1.12 for x in c)))
    n.set(p.inputs['Roughness'], n.step(w, .3, .7, .43, .56))
    n.set(p.inputs['Coat Weight'], .05); n.set(p.inputs['Coat Roughness'], .3)
    n.set(p.inputs['Normal'], n.bump(n.noise(n.mm(), .9, 3.), .03, n.bump(f, .008)))


def lining(n, p, c):
    uv, burn = n.mm(), n.attr('burn')
    f, g = n.noise(uv, .25, 4.), n.noise(uv, 5., 4., .65)
    col = n.mix(n.step(f, .3, .7), tuple(x * .85 for x in c), tuple(min(1, x * 1.1) for x in c))
    n.set(p.inputs['Base Color'], n.mix(n.mul(burn, .85), col, tuple(x * .22 for x in c)))      # the burnisher catches the lining too
    n.set(p.inputs['Roughness'], n.add(.64, n.mul(burn, -.16)))
    n.set(p.inputs['Normal'], n.bump(g, .02))


def linen(n, p, c):
    """Waxed linen: three plies in a tight lay, fibres following the twist, a little dirt held between them."""
    sep = n.new('SeparateXYZ', {0: n.mm()})
    lay = n.add(n.mul(sep.outputs[1], 3 / (math.tau * THREAD_R)), n.mul(sep.outputs[0], 2.7))
    ply = n.m('SQRT', n.m('ABSOLUTE', n.m('SINE', n.mul(lay, math.pi))))
    f = n.noise(n.new('CombineXYZ', {0: n.mul(lay, 6.), 1: n.mul(sep.outputs[0], 1.6)}).outputs[0], 1., 4., .75)
    fuzz = n.noise(n.mm(), 11., 2., .7)
    t = n.add(n.mul(ply, .55), n.add(n.mul(n.step(f, .3, .7), .35), n.mul(fuzz, .15)))
    n.set(p.inputs['Base Color'], n.mix(t, tuple(x * .30 for x in c), tuple(min(1, x * 1.08) for x in c)))
    n.set(p.inputs['Roughness'], .72)
    n.set(p.inputs['Sheen Weight'], .3); n.set(p.inputs['Sheen Roughness'], .5)
    n.set(p.inputs['Normal'], n.bump(fuzz, .010, n.bump(f, .034, n.bump(ply, .042))))


def strap_materials(spec):
    i, c, st = spec['id'], rgb(spec['strap']['color']), rgb(spec['strap']['stitch'])
    sail = is_cloth(spec)
    dark = tuple(x * f for x, f in zip(c, BURNISH))
    lin = (.095, .058, .038) if sail else materials.NAMES['leather_lining']['c']
    top = derive('sailcloth', f'strap_sailcloth_{i}', c, cloth) if sail else derive('leather', f'strap_leather_{i}', c, calf)
    if sail:
        st = tuple(min(1, x * 3.6 + .008) for x in st)    # same dye as the cloth, but waxed thread returns more light
        dark = tuple(x * .8 for x in c)
    return {'top': top, 'keeper': derive('leather', f'strap_keeper_{i}', tuple(x * 1.05 + .001 for x in c), calf) if sail else top,
            'edge': derive('leather_edge', f'strap_edge_{i}', dark, edge), 'lining': derive('leather_lining', f'strap_lining_{i}', lin, lining),
            'thread': derive('thread', f'strap_thread_{i}', st, linen)}


# ---------------------------------------------------------------- assembly

def build(spec, ctx):
    film, k = ctx.lod == 'film', spec['diameter'] / 39
    curves, M, closed = strap_curve(ctx, spec), strap_materials(spec), getattr(ctx, 'pose', 'closed') != 'flat'
    body = {'a': Body(spec, False, film), 'b': Body(spec, True, film, pierce(ctx, spec, curves) if closed else None)}
    parts = {}
    for key, side in (('a', 1), ('b', -1)):
        # origin on the spring bar, so that a half can be swung or taken off about its real axis
        origin = (0, side * 21.2 * k, -2.9 * k)
        o = body[key].build('strap_' + key, curves[key], [M['top'], M['edge'], M['lining']], ctx.root, origin)
        t = body[key].threads(f'strap_{key}_thread', curves[key], M['thread'], o, (0, 0, 0))
        t.data.transform(Matrix.Translation(-Vector(origin)))
        parts['strap_' + key] = o
        spring_bar(o, spec, k, film)
    band = [M['keeper'], M['edge'], M['lining']]
    for i, s in enumerate(KEEPERS):
        stack = float(thick(s, k)) + proud(spec) + (float(thick(s + 15, k)) + proud(spec) + .10 if closed else 0)
        loose = dict(skew=.03, lean=math.radians(-4)) if i else {}
        o = keeper(f'strap_a_keeper{i}', body['a'], stack, 0 if closed else (.9, 1.25)[i], curves['a'], s, band, parts['strap_a'], (0, 0, 0), film, fixed=i == 0, **loose)
        o.data.transform(Matrix.Translation(-parts['strap_a'].location))
    parts['buckle'] = buckle(ctx, spec, curves, ctx.root, film)
    return parts


def spring_bar(parent, spec, k, film):
    """Collar ends of the spring bar, seen only when the strap is off the watch; slimmer than the case's own bar."""
    w, n = spec['lugWidth'] / 2, 20 if film else 8
    prof = [(-w - .35, .0), (-w - .35, .32 * k), (-w - .08, .36 * k), (-w - .05, .5 * k), (w + .05, .5 * k), (w + .08, .36 * k), (w + .35, .32 * k), (w + .35, .0)]
    a = np.arange(n) / n * math.tau
    rings = [[(x, max(r, 1e-3) * math.cos(t), max(r, 1e-3) * math.sin(t)) for t in a] for x, r in prof]
    V = np.array(rings).reshape(-1, 3)
    o = mesh(parent.name + '_bar', V, sweep(rings, caps=True), ['steel_satin'], None, V[:, :2] / 10, parent, solid=True)
    return common.finish(o, 30)
