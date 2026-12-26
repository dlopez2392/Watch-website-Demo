"""Tirreno 41 and Doppio Fuso 40: case, bezel, crown, crystal, caseback.

Every surface is computed, not subdivided: each vertex carries its exact normal, so a reflection runs over a bevel
without a ripple. Neighbouring surfaces meet through small rolled edges, and those edges are what draws the line of light.
"""
import bpy, math, os
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import delaunay_2d_cdt
from . import common, materials
from .common import TAU, TEX

POL, BRU, CIR, SAT, DARK = range(5)  # material slots shared by all metal parts here


def _metal(spec):
    m = 'gold' if spec.get('caseMetal') == 'gold' else 'steel'
    return [f'{m}_polished', f'{m}_brushed', f'{m}_circular', f'{m}_satin', 'dark']


def _tex(spec, kind):
    """Artwork of the chosen dial variant (spec['variant'], e.g. 'nero'), else the standard one."""
    p = os.path.join(TEX, f"{spec['id']}-{spec.get('variant')}-{kind}.png")
    return p if os.path.exists(p) else os.path.join(TEX, f"{spec['id']}-{kind}.png")


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


# ---------------------------------------------------------------- mesh with exact normals

class Skin:
    """Collects patches of vertices with their own normals and UVs; patches touch but are not welded."""

    def __init__(self):
        self.P, self.N, self.U, self.A, self.F, self.M, self.n = [], [], [], [], [], [], 0

    def patch(self, P, N, U, F, mi, art=None):
        P, N, F = np.asarray(P, float), _unit(np.asarray(N, float)), np.asarray(F, int)
        q = P[F]  # wind every face the way its normals point
        g = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]) if F.shape[1] == 3 else np.cross(q[:, 2] - q[:, 0], q[:, 3] - q[:, 1])
        F = np.where(((g * N[F].mean(1)).sum(1) < 0)[:, None], F[:, ::-1], F)
        self.P.append(P); self.N.append(N); self.U.append(np.asarray(U, float)); self.F += (F + self.n).tolist()
        self.A.append(np.asarray(art, float) if art is not None else np.zeros((len(P), 2)))
        self.M += np.broadcast_to(mi, len(F)).tolist()
        self.n += len(P)

    def grid(self, P, N, U, mi, art=None):
        """P[row, column, 3]; `mi` is one material, one per row gap, or one per face [row gap, column gap]."""
        r, c = P.shape[:2]
        mi = np.asarray(mi)
        mi = mi if mi.ndim == 2 else np.repeat(np.broadcast_to(mi, r - 1), c - 1).reshape(r - 1, c - 1)
        i = np.arange(r * c).reshape(r, c)
        F = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
        self.patch(P.reshape(-1, 3), np.broadcast_to(N, P.shape).reshape(-1, 3), U.reshape(-1, 2), F, mi.ravel(),
                   None if art is None else art.reshape(-1, 2))

    def obj(self, name, mats, parent, M=None):
        P, N = np.concatenate(self.P), np.concatenate(self.N)
        if M is not None:
            R = np.array(M.to_3x3())
            P, N = P @ R.T + np.array(M.translation), N @ R.T
        me = bpy.data.meshes.new(name)
        me.from_pydata(P.tolist(), [], self.F)
        for m in mats:
            me.materials.append(common.mat(m) if isinstance(m, str) else m)
        me.polygons.foreach_set('material_index', self.M)
        vi = np.empty(len(me.loops), int)
        me.loops.foreach_get('vertex_index', vi)
        for layer, uv in (('UVMap', self.U), ('art', self.A)):
            if layer == 'UVMap' or any(a.any() for a in uv):
                me.uv_layers.new(name=layer).data.foreach_set('uv', np.concatenate(uv)[vi].ravel())
        me.uv_layers.active_index = 0
        me.polygons.foreach_set('use_smooth', [True] * len(self.F))
        me.normals_split_custom_set_from_vertices(N.tolist())
        me.update()
        o = bpy.data.objects.new(name, me)
        bpy.context.scene.collection.objects.link(o)
        o.parent = parent
        return o


def _angles(n):
    return np.linspace(0, TAU, n + 1)


def turn(sk, pts, theta, fm=POL, art=None, uv_art=False):
    """Turn (r, z, fillet radius, material of the edge that follows) about Z. Walking up, the outside is on the right.
    Fillets are true arcs and take material `fm` (None: that of the edge before). Flats keep exactly flat normals.
    `art` = R maps the picture square of half side R to the UVs: second layer, or the first with `uv_art`.
    A flat with material -1 is left out; the (r, z) ends of these gaps are returned, for `plate` to fill."""
    pts = [(*p, POL)[:4] if len(p) == 3 else p for p in pts]
    arc = 3 if len(theta) > 97 else 2  # with exact normals an arc needs few steps
    V = [np.array(p[:2], float) for p in pts]
    d = [_unit(b - a) for a, b in zip(V, V[1:])]
    nr = [np.array([e[1], -e[0]]) for e in d]
    out = [(V[0], nr[0], pts[0][3])]  # point, normal, material of the gap that follows
    for i in range(1, len(V) - 1):
        ang = math.acos(max(-1, min(1, float(d[i - 1] @ d[i]))))
        t = min(pts[i][2] * math.tan(ang / 2), .48 * np.linalg.norm(V[i] - V[i - 1]), .48 * np.linalg.norm(V[i + 1] - V[i]))
        if t < 1e-4 or ang < .01:
            out += [(V[i], nr[i - 1], None), (V[i], nr[i], pts[i][3])]
            continue
        rad, side = t / math.tan(ang / 2), math.copysign(1, d[i - 1][0] * d[i][1] - d[i - 1][1] * d[i][0])
        c = V[i] - d[i - 1] * t - nr[i - 1] * rad * side
        m = pts[i - 1][3] if fm is None else fm
        for k in range(arc + 1):
            s = k / arc
            n = _unit(nr[i - 1] * math.sin((1 - s) * ang) + nr[i] * math.sin(s * ang))
            out.append((c + n * rad * side, n, m if k < arc else pts[i][3]))
    out.append((V[-1], nr[-1], None))
    gaps = [(tuple(a[0]), tuple(b[0])) for a, b in zip(out, out[1:]) if a[2] == -1]
    out = [(p, n, None if m == -1 else m) for p, n, m in out]
    cs = np.stack([np.cos(theta), np.sin(theta)], -1)
    run, start, L = [], 0, 0.0
    lens = [0.0]
    for a, b in zip(out, out[1:]):
        L += float(np.linalg.norm(b[0] - a[0])); lens.append(L)
    rref = max(v[0] for v in V)
    for i, (p, n, m) in enumerate(out):
        if m is None or i == len(out) - 1:
            seg = out[start:i + 1]
            if len(seg) > 1:
                R = np.array([s[0] for s in seg]); Nn = np.array([s[1] for s in seg])
                P = np.stack([R[:, :1] * cs[:, 0], R[:, :1] * cs[:, 1], np.repeat(R[:, 1:], len(cs), 1)], -1)
                N = np.stack([Nn[:, :1] * cs[:, 0], Nn[:, :1] * cs[:, 1], np.repeat(Nn[:, 1:], len(cs), 1)], -1)
                U = np.stack(np.broadcast_arrays(theta[None] * rref / 10, np.array(lens[start:i + 1])[:, None] / 10), -1)
                A = None if art is None else np.stack([P[..., 0] / (2 * art) + .5, P[..., 1] / (2 * art) + .5], -1)
                sk.grid(P, N, A if uv_art else U, [s[2] for s in seg[:-1]], None if uv_art else A)
            start = i + 1
    return gaps


def dome(sk, r, z, rise, theta, mi=0, rows=12):
    """A spherical cap: rim radius r at height z, standing `rise` high."""
    rho = (r * r + rise * rise) / (2 * rise)
    a = np.linspace(math.asin(r / rho), 0, rows + 1)[:, None]
    N = np.stack(np.broadcast_arrays(np.sin(a) * np.cos(theta), np.sin(a) * np.sin(theta), np.cos(a)), -1)
    sk.grid(N * rho + np.array([0, 0, z + rise - rho]), N, np.stack(np.broadcast_arrays(theta[None] * r / 10, a * rho / 10), -1), mi)


def grip(sk, theta, cut, dcut, R, r0, z0, h0, r1, z1, h1, e=.05, wall=POL, tooth=None, fade=.35, steps=5):
    """A turned rim whose wall is milled `cut(theta)` deep. The cones above and below run on into the cuts, as on the real part.
    r0,z0: inner edge of the lower cone, which would meet R after rising h0; r1,z1,h1 the same above. `wall`: material, or one
    per column gap. `tooth` = (depth, slope) are fine teeth that run out `fade` before either cone, so none ends in a needle."""
    rw = R - cut
    er, et = np.stack([np.cos(theta), np.sin(theta), 0 * theta], -1), np.stack([-np.sin(theta), np.cos(theta), 0 * theta], -1)
    ez = np.array([0, 0, 1.])
    nw = _unit(er * rw[:, None] + et * dcut[:, None])
    at = lambda r, z: er * np.broadcast_to(r, theta.shape)[:, None] + ez * np.broadcast_to(z, theta.shape)[:, None]
    m0, m1 = h0 / (R - r0), h1 / (R - r1)
    n0, n1 = _unit(er * m0 - ez), _unit(er * m1 + ez)
    zl, zh = z0 + (rw - r0) * m0, z1 - (rw - r1) * m1
    P, N, M = [at(r0, z0)], [n0], [POL]
    for sgn, zc, m, nc in ((1, zl, m0, n0), (-1, zh, -m1, n1)):
        a, b, c = at(rw - e, zc - e * m), at(rw, zc), at(rw, zc + sgn * e)
        rows = [(a * (1 - s) ** 2 + 2 * b * s * (1 - s) + c * s * s, _unit(nc * (1 - s) + nw * s)) for s in (0, .35, .7, 1)]
        if sgn < 0: rows = rows[::-1]
        P += [r[0] for r in rows]; N += [r[1] for r in rows]; M += [POL] * 3 + [wall if sgn > 0 else POL]
        if sgn > 0 and tooth:
            lo, hi = zl + e, zh - e
            q = fade / np.max(hi - lo)
            for t in np.concatenate([np.linspace(0, q, steps + 1)[1:], np.linspace(1 - q, 1, steps + 1)[:-1]]):
                x = np.clip(min(t, 1 - t) / q, 0, 1)
                env, denv = x * x * (3 - 2 * x), 6 * x * (1 - x) / q * (1 if t < .5 else -1)
                P.append(at(rw - tooth[0] * env, lo + (hi - lo) * t))
                N.append(_unit(er + et * ((dcut + tooth[1] * env) / rw)[:, None] + ez * (tooth[0] * denv / (hi - lo))[:, None]))
                M.append(wall)
    P.append(at(r1, z1)); N.append(n1)
    P, N = np.array(P), np.array(N)
    v = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P[:, 0], axis=0), axis=1))])
    M = np.array([np.broadcast_to(m, len(theta) - 1) for m in M[:len(P) - 1]])
    sk.grid(P, N, np.stack(np.broadcast_arrays(theta[None] * R / 10, v[:, None] / 10), -1), M)


def _bump(x, a):
    """Smooth 1..0 as |x| goes from a[0] to a[1], and its slope."""
    t = np.clip((np.abs(x) - a[0]) / (a[1] - a[0]), 0, 1)
    return 1 - t * t * (3 - 2 * t), -6 * t * (1 - t) / (a[1] - a[0]) * np.sign(x)


# ---------------------------------------------------------------- the middle of the case

class Plan:
    """The case seen from above: a closed, finely sampled outline, thinned where it is straight."""

    def __init__(self, right, left, step, turn_deg):
        """`right`/`left`: quarter outlines for y > 0 from (x, 0) to (0, y), already rounded. `left` is given with x > 0."""
        m = lambda q, sx, sy: [(sx * x, sy * y) for x, y in q]
        loop = m(right, 1, 1) + m(left, -1, 1)[::-1] + m(left, -1, -1) + m(right, 1, -1)[::-1]
        P = np.array(loop, float)
        P = P[np.linalg.norm(P - np.roll(P, 1, 0), axis=1) > 1e-6]
        L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(P, -1, 0) - P, axis=1))])
        n = int(L[-1] / .02)
        s = np.arange(n) * L[-1] / n
        Q = np.concatenate([P, P[:1]])
        P = np.stack([np.interp(s, L, Q[:, k]) for k in (0, 1)], -1)
        w = np.hanning(9)[1:-1]; w /= w.sum()  # take the facets of the source polyline out of the tangents
        for _ in range(3):
            P = sum(np.roll(P, k - 3, 0) * w[k] for k in range(7))
        T = _unit(np.roll(P, -1, 0) - np.roll(P, 1, 0))
        self.P, self.N, self.s = P, np.stack([T[:, 1], -T[:, 0]], -1), s
        T0 = np.roll(T, 1, 0)
        dth = np.abs(np.arcsin(np.clip(T0[:, 0] * T[:, 1] - T0[:, 1] * T[:, 0], -1, 1)))
        cost = np.cumsum((L[-1] / n) / step + dth / math.radians(turn_deg))
        self.keep = set(np.searchsorted(cost, np.arange(0, cost[-1], 1)).tolist())

    def pick(self, forced):
        """Indices to keep, never closer than a hair to a forced one."""
        n, f = len(self.P), sorted(forced)
        near = {(i + k) % n for i in f for k in range(-3, 4)}
        return np.array(sorted((self.keep - near) | set(f)))


class Edge:
    """The outer flank line of one side, run on past the lug tips, for measuring how far inside a point lies."""

    def __init__(self, side, sx):
        q = np.array(side, float)
        d = _unit(q[-1] - q[-6])
        q = np.concatenate([q, [q[-1] + d * k for k in np.linspace(.2, 4, 20)]])
        q = np.concatenate([q[::-1] * [1, -1], q[1:]]) * [sx, 1]
        L = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
        s = np.arange(0, L[-1], .04)
        P = np.stack([np.interp(s, L, q[:, k]) for k in (0, 1)], -1)
        T = _unit(np.gradient(P, axis=0))
        for _ in range(3):
            T[1:-1] = _unit(T[:-2] + 2 * T[1:-1] + T[2:])
        self.P, self.N, self.dir = P, np.stack([T[:, 1], -T[:, 0]], -1) * sx, sx

    def dist(self, X):
        d, n = np.empty(len(X)), np.empty((len(X), 2))
        for a in range(0, len(X), 4000):
            x = X[a:a + 4000]
            i = np.argmin(((x[:, None] - self.P[None]) ** 2).sum(-1), 1)
            # slide to the exact foot between samples, so that the normal varies without steps
            t = ((x - self.P[i]) * np.stack([-self.N[i][:, 1], self.N[i][:, 0]], -1) * self.dir).sum(1) / .04
            t = np.clip(t, -1, 1)
            j = np.clip(i + np.sign(t).astype(int), 0, len(self.P) - 1)
            t = np.abs(t)[:, None]
            m = _unit(self.N[i] * (1 - t) + self.N[j] * t)
            n[a:a + 4000] = m
            d[a:a + 4000] = -((x - (self.P[i] * (1 - t) + self.P[j] * t)) * m).sum(1)
        return d, n


def _inside(X, poly):
    c = np.zeros(len(X), bool)
    a, b = poly, np.roll(poly, -1, 0)
    for s in range(0, len(poly), 200):
        p, q = a[s:s + 200], b[s:s + 200]
        x, y = X[:, :1], X[:, 1:]
        hit = ((p[:, 1] > y) != (q[:, 1] > y)) & (x < (q[:, 0] - p[:, 0]) * (y - p[:, 1]) / (q[:, 1] - p[:, 1] + 1e-15) + p[:, 0])
        c ^= (hit.sum(1) % 2).astype(bool)
    return c


class Face:
    """One broad side of the middle (sign +1 top, -1 bottom): z = T(x, |y|), minus a 45-degree bevel within w(x, |y|) of the
    flanks and one within `tip` = (y, width) of the lug ends; the two bevels meet in a mitre."""

    def __init__(self, sign, T, w, knees=(), tip=(99, 0), slope=1.0, bevel_mat=POL, face_mat=BRU):
        self.sign, self.T, self.w, self.knees, self.tip, self.slope, self.bm, self.fm = sign, T, w, knees, tip, slope, bevel_mat, face_mat

    def heights(self, X, edges):
        """How far under the broad face each bevel lies (negative: not reached), and the slope of both."""
        x, y, h, sy = X[:, 0], np.abs(X[:, 1]), .004, np.sign(X[:, 1])
        dR, nR = edges[0].dist(X); dL, nL = edges[1].dist(X)
        r = dR < dL
        d, n = np.where(r, dR, dL), np.where(r[:, None], nR, nL)
        dw = np.stack([self.w(x + h, y) - self.w(x - h, y), (self.w(x, y + h) - self.w(x, y - h)) * sy], -1) / (2 * h)
        return self.w(x, y) - d, y - self.tip[0] + self.tip[1], dw + n, np.stack([0 * y, sy], -1)

    def at(self, X, edges, soft=.012):
        x, y, h = X[:, 0], np.abs(X[:, 1]), .004
        g = np.stack([self.T(x + h, y) - self.T(x - h, y), (self.T(x, y + h) - self.T(x, y - h)) * np.sign(X[:, 1])], -1) / (2 * h)
        hf, ht, gf, gt = self.heights(X, edges)
        top = np.maximum(hf, ht)
        gb = np.where((hf > ht)[:, None], gf, gt)
        return self.T(x, y) - self.sign * self.slope * np.maximum(0, top), g - self.sign * self.slope * gb * (top > soft / 2)[:, None], -top


def middle(sk, plan, edges, faces, holes, step, e=.15, bulge=.05, segs=256, flank=BRU, c=.05):
    """Broad faces, rolled edges and flank as one skin. Every crease is a strip 2c wide between two constraint lines, over which
    the normal turns: straight to the last triangle, and wide enough to hold a line of light."""
    X, XN = plan.P.copy(), plan.N
    I1 = X - XN * e
    marks, moved = [], set()   # per face: line name -> outline samples where it leaves the face
    for f in faces:
        hf, ht, *_ = f.heights(I1, edges)
        y = np.abs(I1[:, 1])
        lines = {('m', s): np.where(np.maximum(hf, ht) > 0, hf - ht - s * c, np.nan) for s in (-1, 1)}
        lines |= {('f', s): np.where(hf > ht - .2, hf - s * c, np.nan) for s in (-1, 1)} | {('t', s): np.where(ht > hf - .2, ht - s * c, np.nan) for s in (-1, 1)}
        lines |= {(k, s): y - k - s * c for k in f.knees for s in (-1, 1)}
        mk = {}
        for name, l in lines.items():
            nx = np.roll(l, -1)
            mk[name] = np.nonzero((l * nx <= 0) & (np.abs(l) < .5) & (np.abs(nx) < .5) & (l != nx))[0]
            for i in mk[name]:  # slide the sample onto the line itself
                if i not in moved:
                    X[i] = X[i] + (X[(i + 1) % len(X)] - X[i]) * l[i] / (l[i] - nx[i])
                    moved.add(i)
        marks.append(mk)
    ix = plan.pick({int(i) for mk in marks for q in mk.values() for i in q})
    O, On, Os = X[ix], XN[ix], plan.s[ix]
    ring = O - On * e
    closed = np.arange(len(ix) + 1) % len(ix)
    su = np.append(Os, Os[0] + plan.s[-1] + plan.s[1])
    ends = []
    for f, rh, mk in zip(faces, holes, marks):
        # points: the ring, the hole, lines along each crease, rows across the bevels, and a loose field between
        th = _angles(segs)[:-1]
        n0 = len(ring)
        V, count = [ring, np.stack([np.cos(th), np.sin(th)], -1) * rh], [n0 + segs]
        E = [(i, (i + 1) % n0) for i in range(n0)] + [(n0 + i, n0 + (i + 1) % segs) for i in range(segs)]

        def free(q, gap=.06):
            return _inside(q, ring) & (np.linalg.norm(q, axis=1) > rh + .05) & np.array([np.min(((ring - p) ** 2).sum(1)) > gap ** 2 for p in q], bool)

        def line(q, name, reach):
            """A constraint line through the points `q`, tied at its ends to the outline. Lines may cross: the mesher splits them there."""
            q = q[free(q)]
            if not len(q): return
            base = count[0]
            V.append(q); count[0] += len(q)
            near = np.linalg.norm(np.diff(q, axis=0), axis=1) < reach
            E.extend((base + a, base + a + 1) for a in np.nonzero(near)[0])
            m = np.searchsorted(ix, mk[name])
            for a in {0, len(q) - 1} | {int(i) + j for i in np.nonzero(~near)[0] for j in (0, 1)}:
                if len(m):
                    d = np.linalg.norm(ring[m] - q[a], axis=1)
                    if d.min() < reach: E.append((base + a, int(m[np.argmin(d)])))

        near_knee = lambda q, d: np.any([np.abs(np.abs(q[:, 1]) - k) < c + d for k in f.knees], 0) if f.knees else np.zeros(len(q), bool)
        rows = []
        for ed in edges:
            # rows across the bevel start from the same feet as the ring, so its facets run square across it
            i = np.argmin(((ring[:, None] - ed.P[None]) ** 2).sum(-1), 1)
            foot = i[np.abs(((ring - ed.P[i]) * ed.N[i]).sum(1) + e) < .012]
            foot = np.unique(np.concatenate([foot, np.arange(0, foot.min(), 10), np.arange(foot.max() + 1, len(ed.P), 10)]))
            for lv in (.4, .7, -1, 1):
                q = ed.P[foot]
                for _ in range(4):
                    w = f.w(q[:, 0], np.abs(q[:, 1]))
                    q = ed.P[foot] - ed.N[foot] * (w * lv + e * (1 - lv) if abs(lv) < 1 else w - lv * c)[:, None]
                d, _ = ed.dist(q)  # drop points that a tight corner folds over
                ok = np.abs(d - ((ed.P[foot] - q) * ed.N[foot]).sum(1)) < .01
                hf, ht, *_ = f.heights(q, edges)
                if abs(lv) < 1:
                    ok &= (hf > ht + .15) & (ht < -.15) & ~near_knee(q, .12)
                    rows.append(q[ok][free(q[ok])])
                else:
                    ok &= (hf > ht - .4) & ~near_knee(q, .03)
                    line(q[ok], ('f', lv), 1.0 if step < 1 else 3.0)
            if f.tip[1]:
                yt, wt = f.tip
                sx, right = ed.dir, ed.P[:, 1] > 0
                for sy in (-1, 1):
                    a = np.nonzero(right if sy > 0 else ~right)[0]
                    a = a[np.argsort(np.abs(ed.P[a, 1]))]
                    for s in (-1, 1):
                        yy = np.arange(yt - wt - .1, yt - e, .08)   # the mitre: where both bevels are equally deep
                        q = np.column_stack([np.interp(yy, np.abs(ed.P[a, 1]), ed.P[a, 0]) - sx * .5, yy * sy])
                        for _ in range(6):
                            F = lambda p: (lambda h: h[0] - h[1])(f.heights(p, edges)) - s * c
                            v = F(q)
                            q = q - np.column_stack([v / ((F(q + [1e-3, 0]) - v) / 1e-3), 0 * v])
                        line(q, ('m', s), .8)
                        xe = float(np.interp(yt - wt, np.abs(ed.P[a, 1]), np.abs(ed.P[a, 0])))
                        q = np.column_stack([sx * np.arange(8, xe, .15), 0 * np.arange(8, xe, .15) + sy * (yt - wt + s * c)])
                        hf, ht, *_ = f.heights(q, edges)
                        line(q[hf < ht + .3], ('t', s), .8)
        for k in f.knees:
            for sy in (-1, 1):
                for s in (-1, 1):
                    x = np.arange(-26, 26, step * .5)
                    line(np.stack([x, 0 * x + sy * (k + s * c)], -1), (k, s), step * 1.2)
        bl = np.concatenate(V)
        for q in rows:
            V.append(q); count[0] += len(q)
        gx, gy = np.meshgrid(np.arange(-26, 26, step), np.arange(-27, 27, step))
        gx[::2] += step / 2
        q = np.stack([gx.ravel(), gy.ravel()], -1)
        q = q[_inside(q, ring) & (np.linalg.norm(q, axis=1) > rh + step * .4)]
        bl = np.concatenate([bl] + rows)
        V.append(q[[np.min(((bl - p) ** 2).sum(1)) > (step * .4) ** 2 for p in q]])
        vs, _, fs, *_ = delaunay_2d_cdt([Vector(p) for p in np.concatenate(V)], E, [], 0, 1e-5)
        vs, fs = np.array([tuple(v) for v in vs]), np.array(fs)
        cen = vs[fs].mean(1)
        fs = fs[_inside(cen, ring) & (np.linalg.norm(cen, axis=1) > rh * math.cos(math.pi / segs))]
        z, g, _ = f.at(vs, edges)
        _, _, off = f.at(vs[fs].mean(1), edges)
        N = np.stack([-g[:, 0], -g[:, 1], 1 + 0 * z], -1) * f.sign
        # straight grain from lug to lug; the crease strip is polished with the bevel
        sk.patch(np.column_stack([vs, z]), N, np.stack([vs[:, 1], vs[:, 0]], -1) / 10, fs, np.where(off > c * .6, f.fm, f.bm))
        # rolled edge from this face into the flank
        z, g, _ = f.at(ring, edges)
        zc = z + (g * (O - ring)).sum(1)
        a, b, cc = np.column_stack([ring, z]), np.column_stack([O, zc]), np.column_stack([O, zc - f.sign * e])
        na, nb = _unit(np.stack([-g[:, 0], -g[:, 1], 1 + 0 * z], -1) * f.sign), np.column_stack([On, 0 * z])
        ss = (0, .25, .5, .75, 1)
        P = np.array([a * (1 - s) ** 2 + 2 * b * s * (1 - s) + cc * s * s for s in ss])[:, closed]
        N = np.array([_unit(na * (1 - s) + nb * s) for s in ss])[:, closed]
        sk.grid(P, N, np.stack(np.broadcast_arrays(su[None] / 10, np.array(ss)[:, None] * .01), -1), POL)
        ends.append(cc[:, 2])
    # the flank swells by a few hundredths, so that a reflection has somewhere to travel
    t = np.linspace(0, 1, 9)[:, None]
    zt, zb = ends
    z = zb + (zt - zb) * t
    out, dout = bulge * 4 * t * (1 - t), bulge * 4 * (1 - 2 * t) / (zt - zb)
    P = np.stack([O[:, 0] + On[:, 0] * out, O[:, 1] + On[:, 1] * out, z], -1)[:, closed]
    N = np.stack(np.broadcast_arrays(On[:, 0], On[:, 1], -dout), -1)[:, closed]
    sk.grid(P, N, np.stack(np.broadcast_arrays(su[None] / 10, z[:, closed] / 10), -1), flank)


def tuck(sk, amount, z0, z1):
    """Draw the flanks in towards the wrist: x shrinks by amount(|y|) as z falls from z0 to z1. Moves points and turns normals."""
    s = lambda t: (t := np.clip(t, 0, 1)) * t * (3 - 2 * t)
    def D(P):
        x = np.abs(P[:, 0])
        return np.column_stack([P[:, 0] - np.sign(P[:, 0]) * amount(np.abs(P[:, 1]), P[:, 0]) * s((x - 15) / 5) * s((z0 - P[:, 2]) / (z0 - z1)), P[:, 1:]])
    for i, (P, N) in enumerate(zip(sk.P, sk.N)):
        h = 1e-3
        J = np.stack([(D(P + h * a) - D(P - h * a)) / (2 * h) for a in np.eye(3)], -1)
        sk.P[i], sk.N[i] = D(P), _unit(np.einsum('nji,nj->ni', np.linalg.inv(J), N))


def _spline(pts, n=60, start=None, end=None):
    """Cubic through (y, x) knots, as an interpolating function; end slopes may be given."""
    x, y = np.array([p[0] for p in pts], float), np.array([p[1] for p in pts], float)
    N, h = len(x), np.diff(x)
    A, r = np.zeros((N, N)), np.zeros(N)
    for i in range(1, N - 1):
        A[i, i - 1:i + 2] = h[i - 1], 2 * (h[i - 1] + h[i]), h[i]
        r[i] = 6 * ((y[i + 1] - y[i]) / h[i] - (y[i] - y[i - 1]) / h[i - 1])
    A[0, 0] = A[-1, -1] = 1
    if start is not None: A[0, :2], r[0] = (2 * h[0], h[0]), 6 * ((y[1] - y[0]) / h[0] - start)
    if end is not None: A[-1, -2:], r[-1] = (h[-1], 2 * h[-1]), 6 * (end - (y[-1] - y[-2]) / h[-1])
    m = np.linalg.solve(A, r)

    def f(q):
        i = np.clip(np.searchsorted(x, q) - 1, 0, N - 2)
        a, b = x[i + 1] - q, q - x[i]
        return m[i] * a ** 3 / (6 * h[i]) + m[i + 1] * b ** 3 / (6 * h[i]) + (y[i] / h[i] - m[i] * h[i] / 6) * a + (y[i + 1] / h[i] - m[i + 1] * h[i] / 6) * b
    return f


def _common(sk, ctx, th, k, zs, rh, zt, zb, r_back, z_glass, z_bez, rin=16.0):
    """What both cases share inside: the seat under the bezel, the flange down to the dial, the bore, the bars and the crown tube."""
    turn(sk, [(rh, zt, 0, SAT), (rh, zt - .5, 0, SAT), (16.9 * k, zt - .5, 0, SAT)], th, None)
    # the bezel rides on a neck set well back and left dark, so that the gap above the case is a line of shadow all round
    turn(sk, [(rh - .35, zt - .5, 0, DARK), (rh - .35, z_bez + .1, 0, DARK)], th, None)
    # flange: a polished lip under the glass, then a turned slope down to the dial
    turn(sk, [(16.42 * k, z_glass, 0, POL), (16.34 * k, z_glass - .12, .05, CIR), (rin * k, .43 * k, .03, SAT), (16.5 * k, .43 * k, 0, SAT), (16.5 * k, zb, 0, SAT)], th)
    turn(sk, [(r_back, zb + .5, 0, SAT), (r_back, zb, 0, SAT)][::-1], th, None)
    for s in (1, -1):
        turn(bar := Skin(), [(.01, -10.6 * k, 0, SAT), (.7, -10.6 * k, .1, SAT), (.7, 10.6 * k, .1, SAT), (.01, 10.6 * k, 0, SAT)], _angles(20), None)
        yield bar.obj('spring_bar', zs['mats'], ctx.root, Matrix.Translation((0, s * 21.2 * k, -2.9 * k)) @ Matrix.Rotation(math.pi / 2, 4, 'Y'))


# ---------------------------------------------------------------- cut and raised lettering

def _outlines(text, size, space=1, res=3):
    """Outlines of a line of type as closed loops, metal of the letter on the left; and its width."""
    c = bpy.data.curves.new('t', 'FONT')
    c.body, c.size, c.space_character, c.resolution_u, c.fill_mode = text, size, space, res, 'NONE'
    c.font = bpy.data.fonts.load(os.path.join(common.ROOT, 'fonts', 'Ysabeau-600.ttf'), check_existing=True)
    o = bpy.data.objects.new('t', c)
    bpy.context.scene.collection.objects.link(o)
    bpy.context.view_layer.update()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    bpy.data.objects.remove(o)
    P, nxt = np.array([v.co.xy for v in me.vertices]), {}
    for e in me.edges:
        a, b = e.vertices
        nxt.setdefault(a, []).append(b); nxt.setdefault(b, []).append(a)
    loops, seen = [], set()
    for v in range(len(P)):
        if v in seen: continue
        q, prev = [v], None
        while True:
            n = [x for x in nxt[q[-1]] if x != prev]
            prev = q[-1]
            if not n or n[0] == v: break
            q.append(n[0])
        seen |= set(q)
        L = P[q]
        loops.append(L[np.linalg.norm(L - np.roll(L, 1, 0), axis=1) > 1e-4])
    out = []
    for i, L in enumerate(loops):
        deep = sum(_inside(L[:1], M)[0] for j, M in enumerate(loops) if j != i)
        a = (L[:, 0] * np.roll(L[:, 1], -1) - np.roll(L[:, 0], -1) * L[:, 1]).sum()
        out.append(L if (a > 0) == (deep % 2 == 0) else L[::-1])
    return out, P[:, 0].max()


def _grow(L, d):
    """Offset a loop by d, away from the letter's metal; also the normals of the edges before and after each corner."""
    T = _unit(np.roll(L, -1, 0) - L)
    n1 = np.stack([T[:, 1], -T[:, 0]], -1)
    n0 = np.roll(n1, 1, 0)
    return L + d * (n0 + n1) / np.maximum(1 + (n0 * n1).sum(1), .35)[:, None], n0, n1


def _fill(loops):
    """Triangles between closed loops, by even-odd."""
    V, E, n = np.concatenate(loops), [], 0
    for L in loops:
        E += [(n + i, n + (i + 1) % len(L)) for i in range(len(L))]; n += len(L)
    vs, _, fs, *_ = delaunay_2d_cdt([Vector(p) for p in V], E, [], 0, 1e-6)
    vs, fs = np.array([tuple(v) for v in vs]), np.array(fs)
    cen = vs[fs].mean(1)
    return vs, fs[sum(_inside(cen, L).astype(int) for L in loops) % 2 == 1]


def relief(sk, loops, z, h, e, wall, top):
    """Letters standing h proud of the plane z (h > 0) or cut into it (h < 0), with a rolled lip of radius e that takes the light.
    Returns the loops where the letter meets the plane: the holes for `plate`."""
    up = h > 0
    rows = [(-e, h, 0), (-.7 * e, h - .1 * e, .35), (-.1 * e, h - .7 * e, .8), (0, h - e, 1), (0, -.01, 1)] if up else \
           [(e, 0, 0), (.7 * e, -.1 * e, .35), (.1 * e, -.7 * e, .8), (0, -e, 1), (-.012, h, 1)]
    for L in loops:
        Q = [(_grow(L, o), dz, s) for o, dz, s in rows]
        _, n0, n1 = Q[0][0]
        sharp = (n0 * n1).sum(1) < .87
        nv = _unit(n0 + n1)
        a, b = np.arange(len(L)), np.roll(np.arange(len(L)), -1)
        P = np.array([[np.column_stack([q[0][i], 0 * i + z + dz]) for i in (a, b)] for q, dz, _ in Q])          # row, end, edge
        H = [np.where(sharp[a][:, None], n1[a], nv[a]), np.where(sharp[b][:, None], n1[a], nv[b])]
        N = np.array([[np.column_stack([(s if up else -s) * n, 0 * a + 1 - s]) for n in H] for _, _, s in Q])
        r, m = len(rows), len(L)
        i = np.arange(r * 2 * m).reshape(r, 2, m)
        F = np.stack([i[:-1, 0], i[:-1, 1], i[1:, 1], i[1:, 0]], -1).reshape(-1, 4)
        P = P.reshape(-1, 3)
        sk.patch(P, N.reshape(-1, 3), P[:, :2] / 10, F, wall)
    vs, fs = _fill([_grow(L, rows[0][0] if up else rows[-1][0])[0] for L in loops])
    sk.patch(np.column_stack([vs, 0 * vs[:, 0] + z + h]), np.broadcast_to([0, 0, 1.], (len(vs), 3)), vs / 10, fs, top)
    return [_grow(L, rows[0][0])[0] for L in loops]


def plate(sk, ra, rb, z, holes, theta, mi):
    """A flat ring grained round, with holes. Made in two halves, parted between letters, so that the grain has no seam."""
    ang = [np.arctan2(h[:, 1], h[:, 0]) for h in holes]
    gap = lambda t: min([np.abs((a - t + math.pi) % TAU - math.pi).min() for a in ang], default=1)
    t0, t1 = (max(np.linspace(c - .1, c + .1, 81), key=gap) for c in (0, math.pi))
    ring = lambda r, t: np.stack([np.cos(t), np.sin(t)], -1) * r
    for lo, hi in ((t0, t1), (t1, t0 + TAU)):
        t = np.sort(lo + (theta[:-1] - lo) % TAU)
        t = np.concatenate([[lo], t[(t > lo + 1e-3) & (t < hi - 1e-3)], [hi]])
        rim = np.concatenate([ring(rb, t), ring(ra, t)[::-1]])
        vs, fs = _fill([rim] + [h for h, a in zip(holes, ang) if (np.mean((a - lo) % TAU)) < hi - lo])
        a = lo - .5 + (np.arctan2(vs[:, 1], vs[:, 0]) - lo + .5) % TAU
        sk.patch(np.column_stack([vs, 0 * a + z]), np.broadcast_to([0, 0, 1.], (len(vs), 3)), np.stack([a * rb, np.linalg.norm(vs, axis=1)], -1) / 10, fs, mi)


def _round_text(text, r, size, res):
    """Lettering that closes round a ring of radius r, first letter just past twelve, read with the ring facing you."""
    w1, w2 = _outlines(text, size, 1, 1)[1], _outlines(text, size, 2, 1)[1]
    loops, w = _outlines(text, size, 1 + (TAU * r - .3 * size - w1) / (w2 - w1), res)
    out = []
    for L in loops:
        a = math.pi / 2 - (L[:, 0] + .4 * size) / r
        out.append(np.stack([(r + L[:, 1]) * np.cos(a), (r + L[:, 1]) * np.sin(a)], -1))
    return out


# ---------------------------------------------------------------- shaders

def _groove(path, by_alpha, close, soft, bold):
    """From the artwork: a mask (red) and the profile of a cutter (green), whose walls run `soft` pixels wide outside the mask.
    `close` fuses hatching finer than any graver into solid facets; `bold` thickens strokes to the width of a cutter, all in
    pixels. Also returns the picture itself with its strokes thickened to fill the mask."""
    name = 'groove_' + os.path.basename(path)[:-4]
    im = bpy.data.images.load(path, check_existing=True)
    w, h = im.size
    A = np.empty(w * h * 4, np.float32); im.pixels.foreach_get(A); A = A.reshape(h, w, 4)

    def spread(a, n, f):
        for i in range(n):   # square and diamond steps in turn: nearly a disc
            b = f(f(a, np.roll(a, 1, 0)), np.roll(a, -1, 0))
            src = b if i % 2 else a
            a = f(f(b, np.roll(src, 1, 1)), np.roll(src, -1, 1))
        return a
    m = np.clip((A[..., 3] - .1) / .6 if by_alpha else (.42 - A[..., 2]) / .22, 0, 1)   # blue tells dark or red ink from any metal
    m = spread(spread(spread(m, close, np.maximum), close, np.minimum), bold, np.maximum)
    d = spread(m, soft // 2, np.maximum)
    for ax in (0, 1, 0, 1):
        d = sum(np.roll(d, k, ax) for k in range(-(soft // 2), soft // 2 + 1)) / (2 * (soft // 2) + 1)
    d = np.maximum(d, m * .98)
    out = []
    for nm, px, space in ((name, np.stack([m, d, 0 * m, 0 * m + 1], -1), 'Non-Color'), (name + '_ink', np.concatenate([spread(A[..., :3], bold + 2, np.minimum), 0 * m[..., None] + 1], -1), 'sRGB')):
        g = bpy.data.images.new(nm, w, h, float_buffer=False)
        g.colorspace_settings.name = space
        g.pixels.foreach_set(px.astype(np.float32).ravel()); g.pack()
        out.append(g)
    return out


def _engraved(base, name, path, fill, depth, by_alpha, close=0, soft=4, bold=1, layer='art'):
    """Metal cut and filled through a mask: inside it the surface sinks, stops being bright metal and takes `fill`
    (a colour, or None for the picture's own). The walls of the cut stay bare metal, a lit line round each stroke.
    The picture sits on the UV layer `layer`; the first carries the grain."""
    m = bpy.data.materials.get(name)
    if m: return m
    m = common.mat(base).copy()
    m.name = name
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    p = next(n for n in N if n.type == 'BSDF_PRINCIPLED')
    uv, sep = N.new('ShaderNodeUVMap'), N.new('ShaderNodeSeparateColor')
    uv.uv_map = layer
    tex = []
    for im in _groove(path, by_alpha, close, soft, bold):
        t = N.new('ShaderNodeTexImage')
        t.image, t.interpolation, t.extension = im, 'Cubic', 'EXTEND'
        L.new(uv.outputs[0], t.inputs[0]); tex.append(t)
    L.new(tex[0].outputs[0], sep.inputs[0])
    mask = sep.outputs[0]

    def mix(sock, inside, colour=False):
        x = N.new('ShaderNodeMix'); x.data_type = 'RGBA' if colour else 'FLOAT'
        a, b, o = ((6, 7, 2) if colour else (2, 3, 0))
        L.new(mask, x.inputs[0])
        old = p.inputs[sock]
        if old.is_linked: L.new(old.links[0].from_socket, x.inputs[a])
        else: x.inputs[a].default_value = old.default_value
        if hasattr(inside, 'node'): L.new(inside, x.inputs[b])
        else: x.inputs[b].default_value = inside
        L.new(x.outputs[o], old)
    mix('Base Color', tex[1].outputs[0] if fill is None else (*fill, 1), True)
    if not by_alpha: mix('Metallic', 0.0)
    mix('Roughness', .6)
    mix('Specular IOR Level', .15)
    mix('Anisotropic', 0.0)
    b = N.new('ShaderNodeBump'); b.invert = True
    b.inputs['Strength'].default_value, b.inputs['Distance'].default_value = 1, depth
    old = p.inputs['Normal']
    if old.is_linked: L.new(old.links[0].from_socket, b.inputs['Normal'])
    L.new(sep.outputs[1], b.inputs['Height']); L.new(b.outputs[0], old)
    return m


def _sapphire(edge):
    """Two glasses. Clear: a coated face that does not bend light, whose reflection is the same from both sides (the Fresnel
    node turns the index over behind a face, and would mirror the dial back onto itself). Edge: real sapphire, bent light and all,
    for wall and chamfer, which is where a thick crystal shows; it casts no shadow, as there are no caustics here to fill it."""
    name = 'sapphire_edge' if edge else 'sapphire_clear'
    m = bpy.data.materials.get(name)
    if m: return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    N, L = m.node_tree.nodes, m.node_tree.links
    N.clear()
    out, mix, clear = N.new('ShaderNodeOutputMaterial'), N.new('ShaderNodeMixShader'), N.new('ShaderNodeBsdfTransparent')
    if edge:
        path, glass = N.new('ShaderNodeLightPath'), N.new('ShaderNodeBsdfGlass')
        glass.inputs['Color'].default_value, glass.inputs['IOR'].default_value, glass.inputs['Roughness'].default_value = (.95, .98, 1, 1), 1.77, .02
        clear.inputs[0].default_value = (.85, .88, .9, 1)
        L.new(path.outputs['Is Shadow Ray'], mix.inputs[0]); L.new(glass.outputs[0], mix.inputs[1]); L.new(clear.outputs[0], mix.inputs[2])
    else:
        geo, ior, fr, gl = N.new('ShaderNodeNewGeometry'), N.new('ShaderNodeMapRange'), N.new('ShaderNodeFresnel'), N.new('ShaderNodeBsdfGlossy')
        gl.inputs['Roughness'].default_value = 0
        ior.inputs['To Min'].default_value, ior.inputs['To Max'].default_value = 1.2, 1 / 1.2
        L.new(geo.outputs['Backfacing'], ior.inputs[0]); L.new(ior.outputs[0], fr.inputs[0]); L.new(fr.outputs[0], mix.inputs[0])
        L.new(clear.outputs[0], mix.inputs[1]); L.new(gl.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs[0])
    return m


GLASS = lambda: [_sapphire(False), _sapphire(True)]


# ---------------------------------------------------------------- Tirreno 41

def _tirreno(spec, ctx):
    k, film, root, mats = spec['diameter'] / 39, ctx.lod == 'film', ctx.root, _metal(spec)
    zb = -7.9                       # caseback
    top = zb + spec['thickness']    # crystal
    zt, zc = 1.55, -5.75            # middle of the case
    stem, th, step = -1.2 * k, _angles(ctx.segs), .7 if film else 1.7
    half, tip = spec['lugWidth'] / 2, spec['lugToLug'] / 2

    # --- plan: a cushion that opens outside the bezel, then draws in to the lug tips
    side = _spline([(0, 20.5), (6, 20.28), (12, 19.35), (17.5, 17.45), (22, 14.95), (tip, 13.35)], start=0)
    ys = np.linspace(0, tip, 240)
    left = [(float(side(y)), y) for y in ys]
    def guard(y):                   # the guards rise out of the flank and are cut back square for the crown
        t = np.clip((13.4 - y) / (13.4 - 5.4), 0, 1)
        return side(y) + 2.75 * t ** 3 * (10 - 15 * t + 6 * t * t)
    gy = 4.25
    rtop = [(float(guard(y)), y) for y in np.linspace(gy, tip, 240)]
    lug = [(half, tip), (half, 19.6)]
    body = [(half * (1 - i / 24), 19.6 + .75 * (1 - (1 - i / 24) ** 2)) for i in range(1, 25)]
    def rounded(first, outer):
        q = common.fillet([outer[-2], outer[-1], (half, tip)], .75, 8)[1:-1]
        r = common.fillet([(half + 1.2, tip), (half, tip), (half, 21)], .45, 6)[1:-1]
        s = common.fillet([(half, 21), (half, 19.6), body[3]], .8, 10)[1:-1]
        return first + outer[:-1] + q + r + s + body[3:]
    xn = 21.0                       # floor of the notch: leaves a strip of brushed top between crown and bezel
    notch = common.fillet([(xn, 0), (xn, gy - .25), (float(guard(gy)), gy), rtop[12]], [0, .9, 1.05, 0], 10)
    qr, ql = rounded(notch[:-1], rtop[12:]), rounded([], left)
    plan = Plan(qr, ql, .4 if film else 1.4, 7 if film else 11)
    edges = [Edge(notch[:-1] + rtop[12:], 1), Edge(left, -1)]

    # the top is dead flat under the whole bezel and only then falls away to the lug tips, as if turned about twelve to six
    T = lambda x, y: zt - 4.2 * (np.clip(np.hypot(.6 * x, y) - 19.2, 0, None) / 5.85) ** 1.7
    B = lambda x, y: zc + .35 * (np.clip(y - 17, 0, None) / (tip - 17)) ** 2
    wide = _spline([(0, .36), (5, .5), (12, .95), (17.5, 1.3), (22, 1.05), (tip + 5, .7)])
    wt = lambda x, y: wide(y) - .16 * (x > 20) * _bump(y, (3.6, 6))[0]
    wb = lambda x, y: .8 - .35 * (1 - _bump(y, (17, 22.5))[0])
    sk = Skin()
    middle(sk, plan, edges, [Face(1, T, wt, tip=(tip, .5)), Face(-1, B, wb, tip=(tip, .45), face_mat=SAT)], [19.3, 18.75], step, segs=ctx.segs)
    # the guards lean in below the crown, the cushion a little everywhere
    tuck(sk, lambda y, x: .45 + np.where(x > 0, 1.5, 0) * (guard(np.clip(y, 5.5, 30)) - side(np.clip(y, 5.5, 30))) / 2.75, zt - 1.2, zc)
    parts = {}
    case = common.empty('case', root)
    bars = list(_common(sk, ctx, th, k, dict(mats=mats), 19.3, zt, zc, 18.75, top - 1.75, zt + .16))
    # the crown tube, seen between crown and flank
    tube = Skin()
    turn(tube, [(2.75, -.6, 0, SAT), (2.75, .05, .04, SAT), (2.1, .05, .04, SAT), (2.1, .9, 0, SAT)], _angles(64), None)
    X = Matrix.Translation((xn, 0, stem)) @ Matrix.Rotation(math.pi / 2, 4, 'Y')
    for o in [sk.obj('case_middle', mats, case), tube.obj('crown_tube', mats, case, X), *bars]:
        o.parent = case
    parts['case'] = case

    # --- bezel: 24 scallops, satin in the hollow; the polished lands between carry 120 fine teeth, one for each click
    bez = common.empty('bezel', root)
    R, z0, z1, ri, ro = 20.4, zt + .16, top - .98, 16.78 * k, 18.62 * k
    nt, ns = (6, 14) if film else (4, 8)
    pitch, land = TAU / 24, .30          # land: share of the pitch that keeps its teeth
    tooth = pitch * land / 5
    tt = np.concatenate([np.linspace(-land / 2, land / 2, 5 * nt, endpoint=False) * pitch, np.linspace(land / 2, 1 - land / 2, ns, endpoint=False) * pitch])
    ang = np.append(np.concatenate([tt + i * pitch for i in range(24)]), (24 - land / 2) * pitch) + math.pi / 2
    u = np.mod(ang - math.pi / 2 + pitch / 2, pitch) - pitch / 2
    # one hollow: an arc, its shoulders rounded over by a moving average
    fine = np.linspace(-pitch, pitch, 6001)
    arc = .62 * np.clip(1 - ((np.abs(np.mod(fine, pitch) - pitch / 2)) / (pitch * (1 - land) / 2 + .004)) ** 2, 0, None)
    wn = np.hanning(int(.9 / R / (fine[1] - fine[0])))
    arc = np.convolve(arc, wn / wn.sum(), 'same')
    cut, dcut = np.interp(u, fine, arc), np.interp(u, fine, np.gradient(arc, fine))
    on = np.abs(u) <= pitch * land / 2 + 1e-9
    teeth = [np.where(on, .08 * (1 + np.cos(TAU * u / tooth)), 0), np.where(on, -.08 * TAU / tooth * np.sin(TAU * u / tooth), 0)]
    b = Skin()
    grip(b, ang, cut, dcut, R, R - .84, z0, .30, ro + .13, z1 - .08, .40, e=.09, wall=np.where(on[:-1] & on[1:], POL, SAT), tooth=teeth, fade=.24, steps=4 if film else 2)
    # rim round the insert, its little ditch, and underneath
    turn(b, [(ro + .15, z1 - .095, 0, POL), (ro + .03, z1, .05, POL), (ro + .01, z1 - .35, 0, DARK), (ri - .01, z1 - .35, 0, DARK), (ri - .02, z1 + .30, .05, POL),
             (16.56 * k, z1 + .30, .05, POL), (16.56 * k, zt, 0, SAT)], th)
    turn(b, [(17 * k, z0 + .02, 0, SAT), (R - .82, z0, 0, SAT)], th, None)
    b.obj('bezel_ring', mats, bez)
    # ceramic insert: slightly conical, edges broken, sunk between the two rims
    c = Skin()
    a, h = ro - .035, z1 - .06
    turn(c, [(a, h - .3, 0, 0), (a, h, .07, 0), (ri + .035, h + .27, .07, 0), (ri + .035, h - .2, 0, 0)], th, 0, art=19.2 * k, uv_art=True)
    ins = f"bezel_print_{os.path.basename(_tex(spec, 'bezel'))[:-10]}"
    ceramic = bpy.data.materials.get(ins) or materials.with_image('bezel_print', _tex(spec, 'bezel'), ins)
    c.obj('bezel_insert', [ceramic], bez)
    # a luminous pearl in its own steel cup, held in the mouth of the chevron at twelve
    rp, q = 18.17 * k, .42
    zp = h + .27 * (a - rp) / (a - ri)
    M = Matrix.Translation((0, rp, zp)) @ Matrix.Rotation(-math.atan(.27 / (a - ri)), 4, 'X')
    ps = _angles(48 if film else 24)
    p = Skin()
    turn(p, [(q, -.1, 0, 0), (q, .12, .05, 0), (q - .1, .12, .04, 0), (q - .12, 0, 0, 0)], ps, 0)
    turn(p, [(q - .11, .02, 0, 1), (q - .2, .10, .2, 1), (.001, .13, 0, 1)], ps, 1)
    p.obj('bezel_pip', [mats[0], 'lume'], bez, M)
    parts['bezel'] = bez

    # --- flat sapphire with a broad polished chamfer, standing clear of the bezel
    g = Skin()
    rg = 16.5 * k
    turn(g, [(rg - .2, top - 1.75, 0, 1), (rg, top - 1.55, .05, 1), (rg, top - .40, .06, 1), (rg - .40, top, .06, 0), (.001, top + .0001, 0, 0)], th, 1)
    parts['crystal'] = g.obj('crystal', GLASS(), root)

    parts['crown'] = _crown(spec, ctx, mats, R=3.5, L=3.5, x=xn + .3, stem=stem, n=24, depth=.30, big=True)

    # --- screwed back: six slots for the key in a brushed rim, the wind rose in the middle
    bk = common.empty('caseback', root)
    d = Skin()
    nseg = 24 if film else 8
    a6 = np.sort(np.concatenate([i * TAU / 6 + np.concatenate([np.linspace(-.16, .16, 21 if film else 13), np.linspace(.18, TAU / 6 - .18, nseg)]) for i in range(6)]))
    a6 = np.append(a6, a6[0] + TAU)
    dd = np.mod(a6 + TAU / 12, TAU / 6) - TAU / 12
    n6, dn6 = _bump(dd, (.095, .125))
    Rb = 18.45
    flip = Matrix.Rotation(math.pi, 4, 'Y')  # modelled face up, then turned over: x changes sign
    zf = -zb
    grip(d, a6, 1.55 * n6, 1.55 * dn6, Rb, Rb - .02, -zc - .3, .02, Rb - 2.1, zf - .02, .62, e=.07, wall=BRU)
    rm = 14.6 * k
    turn(d, [(Rb - 2.05, zf - .035, 0, POL), (Rb - 2.25, zf + .0, .08, CIR), (rm + .35, zf, .05, POL), (rm + .15, zf - .16, .04, POL), (rm, zf - .16, .03, POL), (rm - .1, zf - .09, .05, 5),
             (.001, zf - .06, 0, 5)], th, art=rm)
    med = _engraved(mats[BRU], 'medallion', _tex(spec, 'medallion'), (.045, .045, .05), .10, True, close=4)
    o = d.obj('caseback_body', mats + [med], bk, flip)
    parts['caseback'] = bk
    return parts


def _crown(spec, ctx, mats, R, L, x, stem, n, depth, big):
    """Fluted crown, modelled standing on Z and laid along X. Flutes die into turned chamfers at both ends; the end is turned
    down to a satin ground from which the V of the maker stands up polished."""
    film = ctx.lod == 'film'
    m = (12 if big else 10) if film else (6 if big else 4)
    a = _angles(n * m)
    # flat-bottomed grooves with soft shoulders between rounded lands
    f, df = .5 - .5 * np.cos(a * n), .5 * n * np.sin(a * n)
    sk = Skin()
    grip(sk, a, depth * f * f * (3 - 2 * f), depth * 6 * f * (1 - f) * df, R, R - .7, 0, .45, R - .62, L - .02, .5, e=.06)
    sa = _angles(96 if film else 48)
    rc = R - .66
    turn(sk, [(R - .60, L - .034, 0, POL), (rc, L, .06, POL), (rc - .32, L, .05, POL), (rc - .42, L - .16, .04, SAT), (.001, L - .15, 0, SAT)], sa)
    size = 3.6 if big else 3.1
    V, w = _outlines('V', size, 1, 3)
    mid = (V[0][:, 1].min() + V[0][:, 1].max()) / 2
    # upright when the watch lies on its back: a quarter turn, as the crown is laid down along X
    V = [np.stack([-(q[:, 1] - mid), q[:, 0] - (q[:, 0].min() + q[:, 0].max()) / 2], -1) for q in V]
    relief(sk, V, L - .152, .12, .035, POL, POL)
    turn(sk, [(.4, .0, 0, SAT), (R - .7, 0, 0, SAT)], sa, None)
    return sk.obj('crown', mats, ctx.root, Matrix.Translation((x, 0, stem)) @ Matrix.Rotation(math.pi / 2, 4, 'Y'))


# ---------------------------------------------------------------- Doppio Fuso 40

def _doppiofuso(spec, ctx):
    k, film, root, mats = spec['diameter'] / 39, ctx.lod == 'film', ctx.root, _metal(spec)
    zb = -7.3
    top = zb + spec['thickness']
    zt, zc = 1.4, -5.55
    stem, th, step = -1.2 * k, _angles(ctx.segs), .7 if film else 1.7
    half, tip, R = spec['lugWidth'] / 2, spec['lugToLug'] / 2, 20.0

    # --- plan: a round body, and lugs whose outer faces are planes that leave it at a tangent
    xt = 13.05
    d = math.hypot(xt, tip)
    a0 = math.atan2(tip, xt) - math.acos(R / d)     # where the tangent from the lug tip touches the circle
    side = [(R * math.cos(t), R * math.sin(t)) for t in np.linspace(0, a0, 120)]
    p0, p1 = np.array(side[-1]), np.array([xt, tip])
    side += [tuple(p0 + (p1 - p0) * t) for t in np.linspace(0, 1, 60)[1:]]
    yb = 19.55
    body = [(half * (1 - i / 24), yb + .45 * (1 - (1 - i / 24) ** 2)) for i in range(25)]
    q = side[:-1] + common.fillet([side[-2], side[-1], (half, tip)], .4, 6)[1:-1] + common.fillet([(half + 1, tip), (half, tip), (half, 21)], .35, 6)[1:-1] \
        + common.fillet([(half, 21), (half, yb), body[3]], .8, 10)[1:-1] + body[3:]
    plan = Plan(q, q, .4 if film else 1.4, 7 if film else 11)
    edges = [Edge(side, 1), Edge(side, -1)]
    # flat out to the end of the body, then the lugs break twice on their way down: facets, not a curve
    k1, k2, s1, s2 = 20.12, 21.95, .62, 1.3
    knee = lambda y, a, r=.05: np.where(y < a - r, 0, np.where(y > a + r, y - a, (y - a + r) ** 2 / (4 * r)))
    T = lambda x, y: zt - s1 * knee(y, k1) - (s2 - s1) * knee(y, k2)
    B = lambda x, y: zc + .24 * knee(y, 19.5, 1.0)
    wide = _spline([(0, .34), (6, .42), (12, .8), (17, 1.15), (22, 1.05), (tip + 5, .8)])
    sk = Skin()
    middle(sk, plan, edges, [Face(1, T, lambda x, y: wide(y), (k1, k2), (tip, .45)), Face(-1, B, lambda x, y: .9 - .4 * (1 - _bump(y, (17, 22))[0]), tip=(tip, .4), face_mat=SAT)],
           [19.25, 18.5], step, bulge=.03, segs=ctx.segs)
    case = common.empty('case', root)
    parts = {'case': case}
    bars = list(_common(sk, ctx, th, k, dict(mats=mats), 19.25, zt, zc, 18.5, top - 1.6, zt + .13))
    tube = Skin()
    turn(tube, [(2.0, -.6, 0, SAT), (2.0, .7, 0, SAT)], _angles(48), None)
    for o in [sk.obj('case_middle', mats, case), tube.obj('crown_tube', mats, case, Matrix.Translation((R, 0, stem)) @ Matrix.Rotation(math.pi / 2, 4, 'Y')), *bars]:
        o.parent = case

    # --- fixed bezel: one ring, flat face grained round, bright chamfers inside and out, numerals sunk in the face
    z0, z1, Rb, ro, ri = zt + .13, zt + 1.68, 19.55, 18.72 * k, 16.98 * k
    b = Skin()
    turn(b, [(17 * k, z0, 0, SAT), (Rb - .1, z0, 0, POL), (Rb, z0 + .1, .05, BRU), (Rb, z1 - .52, .06, POL), (ro, z1, .04, 5), (ri, z1, .04, POL),
             (16.72 * k, z1 - .2, .04, POL), (16.64 * k, z1 - .2, .03, POL), (16.64 * k, zt, 0, POL)], th, art=19.02 * k)
    num = _engraved(mats[CIR], f"bezel_engraved_{mats[CIR].split('_')[0]}_{os.path.basename(_tex(spec, 'bezel'))[:-10]}", _tex(spec, 'bezel'), None, .10, False, soft=2, bold=3)
    parts['bezel'] = b.obj('bezel', mats + [num], root)

    # --- low domed sapphire standing a little proud of the bezel, chamfered
    rg, ze, rise = 16.6 * k, z1 + .2, .34
    zr = top - rise
    g = Skin()
    turn(g, [(rg - .2, top - 1.6, 0, 1), (rg, top - 1.4, .05, 1), (rg, zr - .30, .05, 1), (rg - .32, zr, .05, 0), (rg - .4, zr + .0015, 0, 0)], th, 1)
    dome(g, rg - .4, zr + .0015, rise - .0015, th)
    parts['crystal'] = g.obj('crystal', GLASS(), root)

    parts['crown'] = _crown(spec, ctx, mats, R=3.0, L=3.0, x=20.32, stem=stem, n=40, depth=.17, big=False)

    # --- display back: a pressed ring, brushed flat with lettering, polished slopes, sapphire inside
    bk = common.empty('caseback', root)
    rw, Ro, zf = 14.6 * k, 18.2, -zb
    c = Skin()
    (a, z), (b, _) = sorted(turn(c, [(Ro, -zc - .3, 0, BRU), (Ro, zf - .75, .06, POL), (Ro - .95, zf, .07, -1), (rw + .65, zf, .07, POL), (rw, zf - .42, .05, SAT), (rw, -zc - .1, 0, SAT),
                                     (16.4 * k, -zc - .1, 0, SAT)], th)[0])
    # the lettering is cut into the flat of the ring: sunk floor, lit walls, rolled lip
    said = dict(spec['specs'])
    text = f"VALDARNO  FIRENZE  ·  {spec['name'].upper()}  ·  REF. {spec['ref']}  ·  CALIBRO {said.get('Calibre', 'V.31').split(',')[0]}  ·  {said.get('Water', '10 bar').upper()}  ·  N° 001 / 200  ·"
    holes = relief(c, _round_text(text, (a + b) / 2 - .36, 1.05, 3 if film else 1), z, -.09, .025, POL, DARK)
    plate(c, a, b, z, holes, th, CIR)
    c.obj('caseback_ring', mats, bk, Matrix.Rotation(math.pi, 4, 'Y'))
    w = Skin()
    turn(w, [(rw - .02, zf - .9, 0, 1), (rw - .02, zf - .52, .04, 1), (rw - .2, zf - .38, .04, 0), (.001, zf - .36, 0, 0)], th, 1)
    w.obj('caseback_glass', GLASS(), bk, Matrix.Rotation(math.pi, 4, 'Y'))
    parts['caseback'] = bk
    return parts


def build(spec, ctx):
    parts = (_tirreno if spec['bezel'] == 'dive' else _doppiofuso)(spec, ctx)
    for o in parts.values():
        o.parent = ctx.root
    return parts
