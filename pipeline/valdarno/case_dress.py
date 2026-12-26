"""Case, bezel, crown, crystal and caseback of the two dress watches: Codice 39 and Lungarno 36.

Shading rule used throughout: every machined surface is a *panel* (int face attribute > 0) and every softened edge
between two panels is a *blend* (-1). `harden` keeps panels true right up to the edge and lets the normals turn only
inside the blend, which is what draws one thin, unbroken line of light along an edge."""
import bpy, bmesh, math, os
import numpy as np
from mathutils import Vector
from mathutils.geometry import tessellate_polygon
from . import common
from .common import TAU
from .case_sport import _engraved

# Plan sizes are for a 39 mm case and scale with k = diameter / 39. Heights are millimetres on the finished watch.
STYLE = {
    'codice': dict(
        top=3.52, back=-6.98, seat=1.22, floor=-5.6, tip=-7.2, soft=False,
        arc=77, y0=14.3, lug_in=10.05, side=[(13.25, 17.6, 97), (12.5, 22.6, 100)], root=33, corner=(.9, .62),
        w=(.2, 1.1, .24, .16), d=(.16, .66), wb=(.5, .2), db=(1.15, .22), belly=.2, edge=.045, turn=1.12),
    'lungarno': dict(
        top=2.78, back=-6.12, seat=.92, floor=-4.75, tip=-6.3, soft=True,
        arc=84, y0=14.4, lug_in=9.8, side=[(12.75, 17.4, 98.5), (11.85, 22.4, 102)], root=36, corner=(1.2, .95),
        w=(.5, 1.12, .78, .18), d=(.18, .62), wb=(.34, .42), db=(1.0, .5), belly=.34, edge=.06, turn=1.35),
}
BAR = (21.2, -2.9)  # spring bar (y, z) for a 39 mm case; both scale with k, as in strap.py, which hangs on it


# ---------------------------------------------------------------- normals and turned parts
def harden(o, fix=None):
    """Custom normals from panels and blends. `fix` maps a panel to the exact normal (n, 3) of its surface at points (n, 3)."""
    me = o.data
    nl, nf = len(me.loops), len(me.polygons)
    vi, ed = np.empty(nl, int), np.empty(nl, int)
    me.loops.foreach_get('vertex_index', vi)
    start, total = np.empty(nf, int), np.empty(nf, int)
    me.polygons.foreach_get('loop_start', start); me.polygons.foreach_get('loop_total', total)
    fn, co = np.empty(nf * 3), np.empty(len(me.vertices) * 3)
    me.polygons.foreach_get('normal', fn); me.vertices.foreach_get('co', co)
    fn, co = fn.reshape(-1, 3), co.reshape(-1, 3)
    pan = np.empty(nf, int)
    me.attributes['panel'].data.foreach_get('value', pan)
    fi = np.repeat(np.arange(nf), total)
    k = np.arange(nl) - start[fi]
    nxt, prv = co[vi[start[fi] + (k + 1) % total[fi]]] - co[vi], co[vi[start[fi] + (k - 1) % total[fi]]] - co[vi]
    c = (nxt * prv).sum(1) / np.maximum(np.linalg.norm(nxt, axis=1) * np.linalg.norm(prv, axis=1), 1e-12)
    wn = fn[fi] * np.arccos(np.clip(c, -1, 1))[:, None]  # weighted by corner angle: independent of how a face is cut up
    lp = pan[fi]

    def gather(mask, key, n):
        s = np.zeros((n, 3)); np.add.at(s, key[mask], wn[mask]); return s
    uniq, key = np.unique(vi * 4096 + np.maximum(lp, 0), return_inverse=True)
    own = gather(lp > 0, key, len(uniq))[key]
    hard, loose = gather(lp > 0, vi, len(co))[vi], gather(lp <= 0, vi, len(co))[vi]
    has = np.linalg.norm(hard, axis=1) > 1e-9
    n = np.where((lp > 0)[:, None], own, np.where(has[:, None], hard, loose))
    for p, f in (fix or {}).items():
        touch = np.zeros(len(co), bool); touch[vi[lp == p]] = True
        m = touch[vi] & ((lp == p) | (lp < 0))
        n[m] = f(co[vi[m]])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    # where a drilling cuts through a softened edge the panels round a corner disagree: trust the face itself there
    lost = (lp < 0) & ((n * fn[fi]).sum(1) < .35)
    n[lost] = fn[fi][lost]
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
    me.shade_smooth()
    me.normals_split_custom_set(n.tolist())
    return o


def tag(bm, panel):
    """Faces made since the last call belong to `panel`."""
    lay = bm.faces.layers.int.get('panel') or bm.faces.layers.int.new('panel')
    new = [f for f in bm.faces if f[lay] == 0]
    for f in new:
        f[lay] = panel
    return new


def arc3(a, b, c, n, w=1.0):
    """Corner from a to c round b: a parabola, or with w = .7071 the true quarter circle."""
    return [(a * (1 - t) ** 2 + b * 2 * w * t * (1 - t) + c * t * t) / (1 + 2 * (w - 1) * t * (1 - t)) for t in (i / n for i in range(n + 1))]


def turn(runs, ctx, e=.045, segs=None, bm=None, first=1):
    """Turned solid from runs [(points[(r, z)], material)] that share end points. Corners between runs become blends."""
    bm = bm or bmesh.new()
    bm.loops.layers.uv.get('UVMap') or bm.loops.layers.uv.new('UVMap')  # booleans merge UV layers by name
    bm.faces.layers.int.get('panel') or bm.faces.layers.int.new('panel')
    runs = [([Vector(p) for p in pts], m) for pts, m in runs]
    closed = (runs[0][0][0] - runs[-1][0][-1]).length < 1e-6
    n = 3 if ctx.lod == 'film' else 1
    cuts = []
    for i, (pts, m) in enumerate(runs):
        nxt, nm = runs[(i + 1) % len(runs)]
        if i == len(runs) - 1 and not closed:
            break
        u, v = pts[-2] - pts[-1], nxt[1] - nxt[0]
        if u.angle(v) > math.radians(172):
            continue
        a = pts[-1] + u * min(.42, e / u.length)
        b = pts[-1] + v * min(.42, e / v.length)
        cuts.append((arc3(a, pts[-1].copy(), b, n), min(m, nm)))
        pts[-1], nxt[0] = a, b
    for j, (pts, m) in enumerate(runs):
        common.lathe([([tuple(p) for p in pts], m)], segs or ctx.segs, bm); tag(bm, first + j)
    for pts, m in cuts:
        common.lathe([([tuple(p) for p in pts], m)], segs or ctx.segs, bm); tag(bm, -1)
    if closed:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def curve(a, b, c, n):
    """Smooth run from a to c pulled towards b."""
    return [tuple(p) for p in arc3(Vector(a), Vector(b), Vector(c), n)]


def sm(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * t * (t * (6 * t - 15) + 10)


# ---------------------------------------------------------------- mid-case
def heights(S, k):
    """Top and underside of the lugs as functions of |y|: (z, slope). The top turns over with steadily growing
    curvature, so a reflection runs down the lug without a break."""
    y0, y1 = S['y0'] * k, 23.4 * k
    u = np.linspace(0, 1, 600)
    phi = math.radians(S['arc']) * (u ** S['turn'])
    step = lambda f: np.concatenate([[0], np.cumsum((f[1:] + f[:-1]) / 2)])
    run, drop = step(np.cos(phi)), step(np.sin(phi))
    L = (y1 - y0) / run[-1]
    ys, zs = y0 + run * L, S['seat'] - drop * L

    def top(y):
        y = np.abs(y); return np.interp(y, ys, zs), np.interp(y, ys, -np.tan(phi))
    b0 = 16.5 * k

    def under(y):
        f = lambda v: S['floor'] + (S['tip'] - S['floor']) * sm(b0, y1, np.abs(v))
        return f(y), (f(np.abs(y) + .01) - f(np.abs(y) - .01)) / .02
    return top, under, ys


def outline(S, k, ctx):
    """One quarter of the plan, three o'clock to twelve, with the length marks that steer the bevels."""
    f = 1 if ctx.lod == 'film' else .5
    N = lambda n: max(2, round(n * f))
    R, D = 19.5 * k, lambda a: Vector((math.cos(math.radians(a)), math.sin(math.radians(a))))

    def sweep(p, a, ka, q, b, n):
        """Quintic from p to q with set directions and curvatures (none at q). The plan then bends without a jump
        where the round case turns into a lug, or a polished flank would show a kink in every reflection there."""
        L = (q - p).length
        c1, c4 = p + D(a) * L / 5, q - D(b) * L / 5
        c = (p, c1, p + D(a) * L * .4 + D(a + 90) * ka * L * L / 20, q - D(b) * L * .4, c4, q)
        return [sum((x * (math.comb(5, m) * t ** m * (1 - t) ** (5 - m)) for m, x in enumerate(c)), Vector((0, 0))) for t in (i / n for i in range(1, n + 1))]
    p0 = D(S['root']) * R
    pts = [D(S['root'] * i / N(26)) * R for i in range(N(26) + 1)]
    marks = [len(pts) - 1]
    (x1, y1, a1), (x2, y2, a2) = S['side']
    p1, p2 = Vector((x1, y1)) * k, Vector((x2, y2)) * k
    pts += sweep(p0, S['root'] + 90, 1 / R, p1, a1, N(26)) + sweep(p1, a1, 0, p2, a2, N(16))
    # tip: the outer side runs on to the end face, both corners rounded wider than the bevel that follows them
    yt, xi, (ro, ri) = 23.4 * k, S['lug_in'] * k, [c * k for c in S['corner']]
    c = p2 + D(a2) * ((yt - p2.y) / D(a2).y)
    pts[-1] = c - D(a2) * ro
    marks.append(len(pts) - 1)
    pts += arc3(pts[-1].copy(), c, Vector((c.x - ro, yt)), 9 if f == 1 else 7, .7071)[1:]
    gap = c.x - ro - xi - ri
    if gap < .3:  # a very short flat would fold over once the bevel is set in from it: let the corners meet instead
        ri += gap
    pts += arc3(Vector((xi + ri, yt)), Vector((xi, yt)), Vector((xi, yt - ri)), 7 if f == 1 else 6, .7071)[0 if gap >= .3 else 1:]
    marks.append(len(pts) - 1)
    # down the inner face, a small cutter radius at the root, then round the case to twelve
    yr = math.sqrt(R * R - xi * xi)
    root = Vector((xi, yr))
    rf = .55 * k
    a0 = math.degrees(math.atan2(yr, xi)) + math.degrees(rf / R)
    a, b = Vector((xi, yr + rf)), D(a0) * R
    top = pts[-1].y
    pts += [Vector((xi, top + (a.y - top) * i / N(12))) for i in range(1, N(12) + 1)]
    pts += arc3(a, root, b, N(6))[1:]
    marks.append(len(pts) - 1)
    pts += [D(a0 + (90 - a0) * i / N(18)) * R for i in range(1, N(18) + 1)]
    return np.array([tuple(p) for p in pts]), marks


def middle(S, k, ctx, mats, name):
    """Mid-case and lugs in one skin: rings run round the whole plan, so flank, bevel and lug are a single surface."""
    top, under, ys = heights(S, k)
    q, (m0, m1, m2, m3) = outline(S, k, ctx)
    s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
    s0, s1, s2, s3 = s[m0], s[m1], s[m2], s[m3]
    (w0, wm, wt, wi), mid = S['w'], s0 + .5 * (s1 - s0)
    w = w0 + (wm - w0) * sm(.25 * s0, mid, s) - (wm - wt) * sm(mid + .1 * (s1 - mid), s1 + .6, s) - (wt - wi) * sm(s2 - .2, s2 + 2, s)
    side = sm(.6 * s0, mid, s)  # 0 on the flank of the case, 1 out on the lugs
    d = S['d'][0] + S['d'][1] * w
    wb, db = (a + (b - a) * side for a, b in (S['wb'], S['db']))
    belly = S['belly'] * (1 - sm(-.2 * s1, s1, s))  # dies out slowly along the lug, gone before the corner of the tip
    # mirror the quarter: 12 to 9, 9 to 6, 6 to 3
    at = np.stack([w, d, wb, db, belly], 1)
    q2, a2 = np.concatenate([q, (q * (-1, 1))[-2::-1]]), np.concatenate([at, at[-2::-1]])
    P, A = np.concatenate([q2, (q2 * (1, -1))[-2:0:-1]]), np.concatenate([a2, a2[-2:0:-1]])
    t = np.roll(P, -1, 0) - np.roll(P, 1, 0)
    nrm = np.stack([t[:, 1], -t[:, 0]], 1) / np.linalg.norm(t, axis=1)[:, None]
    w, d, wb, db, belly = A.T
    e = S['edge']

    def at_(inset, z=None, f=None):
        xy = P - nrm * np.broadcast_to(inset, w.shape)[:, None]
        return np.column_stack([xy, f(xy[:, 1])[0] if f else z])
    (zt, st), (zu, su) = top(P[:, 1]), under(P[:, 1])
    # w and d are measured on the metal, not in plan: along a side the lug's slope stretches the depth, on the steep
    # end it shortens the inset instead, so the bevel can run round the tip as one even line
    out_y = nrm[:, 1] * np.sign(P[:, 1])  # how far a step outwards is a step along the lug
    w = w / np.sqrt(1 + (st * out_y) ** 2)
    zl = zt - np.minimum(d * np.sqrt(1 + st ** 2 * (1 - out_y ** 2)), .42 * (zt - zu))
    zb = zu + np.minimum(db * np.sqrt(1 + su ** 2 * (1 - out_y ** 2)), .38 * (zt - zu))
    film = ctx.lod == 'film'
    ne, nk = (2 if film else 1), (10 if film else 5)
    lo, hi, inn, out = at_(belly, zb), at_(belly, zl), at_(belly + w, f=top), at_(belly + wb, f=under)
    capt, capb = at_(belly + w + e, f=top), at_(belly + wb + e, f=under)
    flank = [at_(belly * (2 * v - 1) ** 2, zb + (zl - zb) * v) for v in np.linspace(0, 1, nk + 1)]
    toward = lambda a, b: a + (b - a) * np.minimum(.4, e / np.maximum(np.linalg.norm(b - a, axis=1), 1e-9))[:, None]
    rings, pan = [], []

    def add(rs, p):  # p: the panel of the strip that leads to each ring
        for r in rs:
            rings.append(r); pan.append(p)
    if S['soft']:  # polished by hand: the flank rolls into the top, tangent to both, with no edge at all
        nr, g = 12 if film else 5, 4 * belly / (zl - zb)  # g: lean of the barrelled flank where it ends

        def roll(low, end, inset, f, g):
            """Edge whose control point is where the two surfaces' own tangents cross, so neither join shows. The
            curvature starts and ends at nothing, as on metal that was only ever touched by a polishing wheel."""
            m = f(end[:, 1])[1] * out_y
            x = np.minimum((belly + g * (end[:, 2] + m * inset - low[:, 2])) / (1 + g * m), belly + .92 * (inset - belly))
            c = at_(x, end[:, 2] + m * (inset - x))
            p, q = low + (c - low) * .55, end + (c - end) * .55
            return [low * (1 - t) ** 4 + 4 * p * t * (1 - t) ** 3 + 6 * c * (t * (1 - t)) ** 2 + 4 * q * t ** 3 * (1 - t) + end * t ** 4 for t in np.linspace(0, 1, nr + 1)]
        add(roll(lo, out, belly + wb, under, -g)[::-1], -1); add(flank[1:], 1); add(roll(hi, inn, belly + w, top, g)[1:], -1)
    else:
        f0, f1 = toward(lo, flank[1]), toward(hi, flank[-2])
        b0, b1, c0, c1 = toward(lo, out), toward(out, lo), toward(hi, inn), toward(inn, hi)
        add([capb], -1); add(arc3(capb, out, b1, ne)[1:], -1); add([b0], 3)
        add(arc3(b0, lo, f0, ne)[1:], -1); add([*flank[1:-1], f1], 1)
        add(arc3(f1, hi, c0, ne)[1:], -1); add([c1], 2); add(arc3(c1, inn, capt, ne)[1:], -1)
    bm = bmesh.new()
    uv, lay = bm.loops.layers.uv.new('UVMap'), bm.faces.layers.int.new('panel')
    V = [[bm.verts.new(p) for p in r] for r in rings]
    n = len(P)
    u = np.concatenate([[0], np.cumsum(np.linalg.norm(np.roll(P, -1, 0) - P, axis=1))]) / 10
    vl = np.concatenate([[0], np.cumsum([np.linalg.norm(rings[j + 1] - rings[j], axis=1).max() for j in range(len(rings) - 1)])]) / 10
    for j in range(len(rings) - 1):
        for i in range(n):
            i2 = (i + 1) % n
            f = bm.faces.new([V[j][i], V[j][i2], V[j + 1][i2], V[j + 1][i]])
            f[lay], f.material_index = pan[j + 1], 1 if pan[j + 1] == 1 else 0
            for l, c in zip(f.loops, ((u[i], vl[j]), (u[i + 1], vl[j]), (u[i + 1], vl[j + 1]), (u[i], vl[j + 1]))):
                l[uv].uv = c

    def cap(ring, f, panel, r, up):
        """Close the skin with the lug tops (or undersides), leaving the bore open."""
        hole = [bm.verts.new((*c, f(c[1])[0])) for c in common.circle(r, ctx.segs)]
        vs = ring + hole
        for tri in tessellate_polygon([[Vector((v.co.x, v.co.y, 0)) for v in ring], [Vector((v.co.x, v.co.y, 0)) for v in hole]]):
            a, b, c = (vs[i] for i in tri)
            if abs((b.co.xy - a.co.xy).cross(c.co.xy - a.co.xy)) < 1e-9:
                continue
            flip = ((b.co.xy - a.co.xy).cross(c.co.xy - a.co.xy) > 0) != up
            fa = bm.faces.new([a, c, b] if flip else [a, b, c]); fa[lay] = panel
        return hole

    def rule(f, panel, rows):
        """Cut a cap into rows of constant y, which lie true on the curve of the lug."""
        old = set(bm.verts)
        for y in rows:
            g = [x for x in bm.faces if x[lay] == panel and min(v.co.y for v in x.verts) < y < max(v.co.y for v in x.verts)]
            g = list({e_ for x in g for e_ in x.edges} | {v for x in g for v in x.verts}) + g
            bmesh.ops.bisect_plane(bm, geom=g, dist=1e-4, plane_co=(0, y, 0), plane_no=(0, 1, 0))
        for v in bm.verts:
            if v not in old:
                v.co.z = f(v.co.y)[0]
        for x in bm.faces:
            if x[lay] == panel:
                x.material_index = 1
                for l in x.loops:  # brushed along the lug
                    l[uv].uv = (l.vert.co.y / 10, l.vert.co.x / 10)
    nr = 34 if film else 10
    ty = np.interp(np.linspace(0, 1, nr + 1)[:-1], np.linspace(0, 1, len(ys)), ys)
    by = np.linspace(16.5 * k, 23.4 * k, nr // 2)[1:-1]
    a = cap(V[-1], top, 4, 17.8 * k, True)  # well under the bezel, clear of the widest bevel
    b = cap(V[0], under, 5, 18.72 * k, False)
    for i in range(len(a)):  # the bore closes the skin into a true solid, so the drilling below cuts cleanly
        bm.faces.new([a[i], a[(i + 1) % len(a)], b[(i + 1) % len(a)], b[i]])[lay] = 7
    rule(top, 4, [*ty, *-ty])
    rule(under, 5, [*by, *-by])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = common.obj(name, bm, mats)
    # blind holes for the spring bars, drilled from between the lugs
    h = .46 * k  # the mouth is countersunk by a hair, so the hole is ringed with light
    prof = [([(0, -.3), (h + .37, -.3)], 0), ([(h + .37, -.3), (h, .07)], 0), ([(h, .07), (h, 1.0)], 0), ([(h, 1.0), (0, 1.25)], 0)]
    for sx in (1, -1):
        for sy in (1, -1):
            c = turn(prof, ctx, .02, 32 if film else 14, first=8)
            bmesh.ops.recalc_face_normals(c, faces=c.faces)
            for v in c.verts:
                x, y, z = v.co
                v.co = (sx * (S['lug_in'] * k + z), sy * (BAR[0] * k + y), BAR[1] * k + x)
            if sx < 0:
                bmesh.ops.reverse_faces(c, faces=c.faces)
            common.boolean(o, common.obj('drill', c, mats))

    grain = np.empty(len(o.data.loops) * 2)
    o.data.uv_layers['UVMap'].data.foreach_get('uv', grain)
    assert (np.abs(grain.reshape(-1, 2)).sum(1) == 0).mean() < .1, 'the drilling lost the grain UVs of the case'

    def normal(f, up):
        def g(co):
            s_ = f(co[:, 1])[1] * np.sign(co[:, 1])
            r = np.column_stack([0 * s_, -s_, np.ones_like(s_)]); return r if up else -r
        return g
    return harden(o, {4: normal(top, True), 5: normal(under, False)})


# ---------------------------------------------------------------- crown
def crown(S, k, ctx, mats, codice):
    """Turned about its stem (local X), origin on the stem so it can be wound."""
    film = ctx.lod == 'film'
    N, R, L, amp, land, e = (28, 3.0, 2.75, .15, .5, .045) if codice else (36, 2.3, 1.75, .085, .46, .025)
    # One flute, as offsets round the rim in millimetres: a true arc left by a round cutter between flat-crested lands,
    # its two mouths eased. Crest, eased mouth and hollow are separate panels, so each land keeps one straight highlight.
    pitch = TAU * R / N
    h = pitch * (1 - land) / 2
    rho = (h * h + amp * amp) / (2 * amp)
    a0 = math.asin(h / rho)
    na, ne = (7, 2) if film else (4, 1)
    a1 = a0 - e / rho
    hollow = [Vector((rho * math.sin(a), rho * math.cos(a) - rho + amp)) for a in np.linspace(-a1, a1, na + 1)]
    mouth = arc3(hollow[-1], Vector((h, 0)), Vector((h + e, 0)), ne)[1:]
    sec = [Vector((-p.x, p.y)) for p in mouth[::-1]] + hollow + mouth
    col = [-1] * ne + [6] * na + [-1] * ne + [3]  # panel of the strip after each point
    th = np.concatenate([[(i * pitch + p.x) / R for p in sec] for i in range(N)])
    cut, col = np.tile([p.y / amp for p in sec], N), col * N
    dome, af, ab = (.55, L - .52, .22) if codice else (.16, L - .4, .16)  # flutes run between ab and af
    r1 = R - (.36 if codice else .27)  # radius of the end cap
    # (axial, radius, flute depth, panel leading here or None for the flute's own, material)
    P = [(.5, 1.62 * k, 0, 1, 1), (0, 1.62 * k, 0, 1, 1), (0, 1.66 * k, 0, -1, 0), (0, R - .20, 0, 2, 0), (.03, R - .15, 0, -1, 0), (ab - .1, R - .03, 0, 8, 0), (ab - .05, R, 0, -1, 0)]
    crest = lambda a: R + .02 * math.sin(math.pi * (a - ab) / (af - ab))
    t = np.linspace(0, 1, 6 if film else 3)  # the cutter lifts out in a short round run at either end
    lift = [(x, amp * math.sqrt(1 - (1 - x) ** 2)) for x in t]
    run = .16 if codice else .11
    P += [(ab + run * x, crest(ab + run * x), f, None if x else 9, 0) for x, f in lift]
    P += [(a, crest(a), amp, None, 0) for a in np.linspace(ab + run, af - run, 5 if film else 3)[1:-1]]
    P += [(af - run * x, crest(af - run * x), f, None, 0) for x, f in lift[::-1]]
    # a plain turned chamfer, then a step, then the domed, polished end
    P += [(af + .05, R, 0, 9, 0)] + [(af + .05 + p.x, R - p.y, 0, -1, 0) for p in arc3(Vector((0, 0)), Vector((.04, 0)), Vector((.07, .03)), 2)[1:]]
    P += [(L - .05, r1 + .04, 0, 10, 0), (L, r1 - .02, 0, -1, 0), (L, r1 - .05, 0, 4, 0), (L - .06, r1 - .08, 0, -1, 0), (L - .06, r1 - .11, 0, -1, 0), (L + .02, r1 - .15, 0, -1, 0)]
    r2 = r1 - .18
    end = lambda r: L + .07 + dome * (1 - (r / r2) ** 2) ** .9 if r < r2 else L + .07
    P += [(end(r2 * math.cos(a)), r2 * math.cos(a), 0, 5 if i else -1, 0) for i, a in enumerate(np.linspace(0, math.pi / 2, 14 if film else 6)[:-1])]
    bm = bmesh.new()
    uv, lay = bm.loops.layers.uv.new('UVMap'), bm.faces.layers.int.new('panel')
    ring = [[bm.verts.new((a, (r - f * c) * math.cos(t), (r - f * c) * math.sin(t))) for t, c in zip(th, cut)] for a, r, f, _, _ in P]
    n = len(th)
    for j in range(1, len(P)):
        for i in range(n):
            f = bm.faces.new([ring[j - 1][i], ring[j - 1][(i + 1) % n], ring[j][(i + 1) % n], ring[j][i]])
            f[lay], f.material_index = P[j][3] or col[i], P[j][4]
            for l, c in zip(f.loops, ((i, j - 1), (i + 1, j - 1), (i + 1, j), (i, j))):
                l[uv].uv = (c[0] / n * TAU * R / 10, P[c[1]][0] / 10)
    tip = bm.verts.new((end(0), 0, 0))
    for i in range(n):
        f = bm.faces.new([ring[-1][i], ring[-1][(i + 1) % n], tip]); f[lay] = 5
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if sum(f.calc_center_median().x * f.normal.x for f in bm.faces if f[lay] == 5) < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    o = harden(common.obj('crown', bm, mats))
    # the raised V: one thick stroke, one thin, flaring a little at the ends like a cut letter
    h = r2 * .64
    left = [(-.86, .8), (-.42, .8), (.06, -.42), (.52, .8), (.80, .8), (.13, -.9), (-.10, -.9)]
    pts = []
    for a, b in zip(left, left[1:] + left[:1]):
        pts += [(a[0] + (b[0] - a[0]) * i / 6, a[1] + (b[1] - a[1]) * i / 6) for i in range(6)]
    v = common.extrude([(x * h, y * h) for x, y in pts][::-1], -.08, .15, mi=1, side_mi=0)
    bmesh.ops.triangulate(v, faces=[f for f in v.faces if len(f.verts) > 4])
    for p in v.verts:
        x, y, z = p.co
        p.co = (end(math.hypot(x, y)) + z, x, y)
    common.finish(common.obj('crown_v', v, mats, o), 40, .045, 2 if film else 1)
    return o


# ---------------------------------------------------------------- the rest
def sapphire_edge():
    """The ground rim of a sapphire. The clear shader cannot bend light, so what a real rim does (gather the window and
    glow pale, hiding what lies behind) is given to it directly: a thin frosted veil over clear glass."""
    m = bpy.data.materials.get('sapphire_edge')
    if m:
        return m
    m = common.mat('sapphire').copy()
    m.name = 'sapphire_edge'
    N, L = m.node_tree.nodes, m.node_tree.links
    out, clear = (next(n for n in N if n.type == t) for t in ('OUTPUT_MATERIAL', 'MIX_SHADER'))
    veil, mix = N.new('ShaderNodeBsdfPrincipled'), N.new('ShaderNodeMixShader')
    veil.inputs['Base Color'].default_value, veil.inputs['Roughness'].default_value = (.80, .86, .90, 1), .22
    veil.inputs['Coat Weight'].default_value = .5
    mix.inputs[0].default_value = .2
    L.new(clear.outputs[0], mix.inputs[1]); L.new(veil.outputs[0], mix.inputs[2]); L.new(mix.outputs[0], out.inputs[0])
    return m


def glass_disc(r, z0, z1, rise, thick, ctx, name, n, ch=.14, out=1):
    """A sapphire with a ground edge: flat or domed top, matching underside, tiny polished chamfers. z0 < z1 always;
    `out` says which face the world sees, +1 the upper (front crystal) or -1 the lower (caseback)."""
    dome = lambda z, h: [(r - ch - (r - ch) * i / n, z + h * (1 - (1 - i / n) ** 2)) for i in range(n + 1)]
    low = [(a, b) for a, b in dome(z1 - thick, max(rise * .9, 0))][::-1] if rise else [(0, z0), (r - ch, z0)]
    z0 = low[-1][1]
    runs = [(low, 0), ([low[-1], (r, z0 + ch * .8)], 1), ([(r, z0 + ch * .8), (r, z1 - ch * .8)], 1), ([(r, z1 - ch * .8), (r - ch, z1)], 1), (dome(z1, rise), 0)]
    bm = turn(runs, ctx, .03)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    # The far face looks the same way as the near one: the shader does not bend rays, so a back-facing exit would
    # reflect everything at low angles and turn the glass black.
    # The outer chamfer is turned round for the opposite reason: seen from inside it does reflect everything, like the
    # ground edge of a real sapphire, and draws a fine bright ring.
    lay = bm.faces.layers.int['panel']
    rim = 4 if out > 0 else 2
    bmesh.ops.reverse_faces(bm, faces=[f for f in bm.faces if f[lay] == rim or f[lay] != 6 - rim and f.normal.z * out < -.3])
    o = harden(common.obj(name, bm, ['sapphire', 'sapphire']))
    if ctx.lod == 'film':  # a Cycles shader; the browser keeps plain 'sapphire'
        o.data.materials[1] = sapphire_edge()
    return o


def gasket(r0, r1, z0, z1, ctx, name, parent):
    """The seal that shows as a hair-thin dark line between a glass and its seat."""
    o = harden(common.obj(name, turn([([(r0, z0), (r1, z0)], 0), ([(r1, z0), (r1, z1)], 0), ([(r1, z1), (r0, z1)], 0), ([(r0, z1), (r0, z0)], 0)], ctx, .02, min(ctx.segs, 128)), ['gasket']))
    o.parent = parent
    return o


def bezel(S, k, ctx, mats, codice):
    n = 7 if ctx.lod == 'film' else 4
    s = S['seat']
    if codice:
        P, C = 0, 1  # polished chamfer, circular-brushed land, polished lip
        runs = [([(16.95, s + .02), (18.72, s + .02)], P), ([(18.72, s + .02), (18.8, s + .1)], P), ([(18.8, s + .1), (19.02, s + .1)], P),
                ([(19.02, s + .1), (19.02, s + .3)], P), (curve((19.02, s + .3), (18.86, s + .68), (18.42, s + .86), n), P),
                ([(18.42, s + .86), (18.36, s + .80)], P), ([(18.36, s + .80), (17.52, s + 1.06)], C), ([(17.52, s + 1.06), (17.48, s + 1.24)], P),
                (curve((17.48, s + 1.24), (17.32, s + 1.36), (16.98, s + 1.37), n), P), ([(16.98, s + 1.37), (16.84, s + 1.24)], P), ([(16.84, s + 1.24), (16.84, s + .02)], P),
                ([(16.84, s + .02), (16.95, s + .02)], P)]
    else:
        P = 0  # one soft convex swell from the case to the crystal
        z1, z0 = s + 1.16, s + .1
        a = [i / (n * 3) for i in range(n * 3 + 1)]
        swell = [(16.98 + 2.06 * math.cos(t * math.pi / 2) ** .92, z0 + (z1 - z0) * (math.sin(t * math.pi / 2) ** .82)) for t in a]
        runs = [([(16.95, s + .02), (18.66, s + .02)], P), ([(18.66, s + .02), (18.74, s + .08)], P), ([(18.74, s + .08), swell[0]], P), (swell, P),
                ([swell[-1], (16.85, z1 - .1)], P), ([(16.85, z1 - .1), (16.85, s + .02)], P), ([(16.85, s + .02), (16.95, s + .02)], P)]
    o = harden(common.obj('bezel', turn([([(r * k, z) for r, z in p], m) for p, m in runs], ctx), mats))
    return o


def rehaut(S, k, ctx, mats, z1):
    """The flange that falls from the glass to the dial, with the movement ring behind it."""
    d = .4 * k
    a = [((16.12, d + .06), (16.12, d + .2)), ((16.12, d + .2), (16.62, z1)), ((16.62, z1), (16.84, z1)), ((16.84, z1), (16.84, S['seat'] - .06)),
         ((16.84, S['seat'] - .06), (18.7, S['seat'] - .1)), ((18.7, S['seat'] - .1), (18.7, S['floor'] + .1)), ((18.7, S['floor'] + .1), (16.5, S['floor'] + .1)),
         ((16.5, S['floor'] + .1), (16.5, d + .06)), ((16.5, d + .06), (16.12, d + .06))]
    m = [0, 1, 0, 0, 2, 2, 2, 2, 2]
    bm = turn([([(p[0] * k, p[1]), (q[0] * k, q[1])], i) for (p, q), i in zip(a, m)], ctx, .03)
    return harden(common.obj('rehaut', bm, mats))


def screw(ctx, mats, r):
    """Flat polished head with a chamfered rim; the slot's lips are eased so that both catch the light."""
    film = ctx.lod == 'film'
    o = common.obj('screw', turn([([(0, -.35), (r, -.35)], 0), ([(r, -.35), (r, .02)], 0), ([(r, .02), (r - .07, .09)], 0),
                                  (curve((r - .07, .09), (r * .5, .10), (0, .10), 4 if film else 2), 0)], ctx, .02, 40 if film else 18), mats)
    a, b = .10, .17  # half width of the slot, and of its mouth
    s = common.extrude([(-a, -.12), (a, -.12), (a, .065), (b, .135), (b, .5), (-b, .5), (-b, .135), (-a, .065)], -1, 1)
    for v in s.verts:
        x, y, z = v.co
        v.co = (z, x, y)
    bmesh.ops.recalc_face_normals(s, faces=s.faces)
    s.normal_update()
    lay = s.faces.layers.int.new('panel')
    for i, f in enumerate(s.faces):
        f[lay] = 30 + i
    return harden(common.boolean(o, common.obj('slot', s, mats)))


def caseback(S, k, ctx, M):
    """Screwed display back. The flat between radii 14.6k and 17.4k carries the engraving through UV layer 'ring'."""
    zb, zf = S['back'], S['floor']
    zs = zb + (.55 if not S['soft'] else .42)  # the flange that takes the screws sits lower than the ring
    runs = [([(14.6, zb), (17.4, zb)], 3), ([(17.4, zb), (17.48, zb + .11)], 0), ([(17.48, zb + .11), (17.48, zs)], 0), ([(17.48, zs), (18.6, zs)], 1),
            ([(18.6, zs), (18.66, zs + .08)], 0), ([(18.66, zs + .08), (18.66, zf + .4)], 0), ([(18.66, zf + .4), (15.9, zf + .4)], 2),
            ([(15.9, zf + .4), (15.9, zb + .75)], 2), ([(15.9, zb + .75), (14.42, zb + .75)], 2), ([(14.42, zb + .75), (14.42, zb + .16)], 0), ([(14.42, zb + .16), (14.6, zb)], 0)]
    o = common.obj('caseback', turn([([(r * k, z) for r, z in p], m) for p, m in runs], ctx, .035), M)
    rs, r = 18.04 * k, .44 * k
    bores = []
    for i in range(6):
        a = TAU * (i + .5) / 6
        # each bore opens in a polished countersink, the bright ring round the screw
        g, f = r + .025, .075
        c = turn([([(0, zs - .2), (g + f + .2, zs - .2)], 0), ([(g + f + .2, zs - .2), (g, zs + f)], 0), ([(g, zs + f), (g, zs + .3)], 0), ([(g, zs + .3), (0, zs + .3)], 0)],
                 ctx, .01, 40 if ctx.lod == 'film' else 18, first=20)
        bmesh.ops.recalc_face_normals(c, faces=c.faces)
        bmesh.ops.translate(c, verts=c.verts, vec=(rs * math.cos(a), rs * math.sin(a), 0))
        common.boolean(o, common.obj('bore', c, M))
        bores.append(a)
    harden(o)
    head = screw(ctx, [M[0]], r)
    for i, a in enumerate(bores):
        s = head if not i else bpy.data.objects.new('screw', head.data)
        if i:
            bpy.context.scene.collection.objects.link(s)
        s.parent, s.location = o, (rs * math.cos(a), rs * math.sin(a), zs + .075)
        s.rotation_euler = (math.pi, 0, a + (.35, 1.9, 2.7, .9, 2.2, 1.3)[i])  # tightened by hand, so no two slots agree
    me = o.data
    me.uv_layers.new(name='ring', do_init=False)
    me.uv_layers.active_index, me.uv_layers[0].active_render = 0, True  # the grain follows the first layer
    ring = me.uv_layers['ring']
    co = [v.co for v in me.vertices]
    for p in me.polygons:  # u runs clockwise from twelve as read from behind; v = 1 is the outer edge, the tops of the letters
        us = [((math.atan2(co[i].y, co[i].x) / TAU - .25) % 1, (math.hypot(co[i].x, co[i].y) / k - 14.6) / 2.8) for i in p.vertices]
        wrap = max(u for u, _ in us) - min(u for u, _ in us) > .5
        for l, (u, v) in zip(p.loop_indices, us):
            ring.data[l].uv = (u + (1 if wrap and u < .5 else 0), v)
    g = glass_disc(14.36 * k, zb + .10, zb + .60, 0, 0, ctx, 'back_glass', 1, out=-1)
    gasket(14.37 * k, 14.41 * k, zb + .24, zb + .5, ctx, 'back_gasket', o)
    g.parent = o
    return o


def spring_bar(S, k, ctx, mats, sy):
    half = S['lug_in'] * k
    b, m = half - .18, 40 if ctx.lod == 'film' else 14
    p = [([(0, half + .8), (.36, half + .8)], 0), ([(.36, half + .8), (.36, b)], 0), ([(.36, b), (.78, b)], 0), ([(.78, b), (.78, b - .5)], 0), ([(.78, b - .5), (.62, b - .62)], 0),
         ([(.62, b - .62), (.62, b - 1.1)], 0), ([(.62, b - 1.1), (.8, b - 1.2)], 0), ([(.8, b - 1.2), (.8, 0)], 0)]
    bm = turn(p, ctx, .04, m)
    g = bmesh.ops.duplicate(bm, geom=bm.faces[:] + bm.edges[:] + bm.verts[:])['geom']
    for v in (x for x in g if isinstance(x, bmesh.types.BMVert)):
        v.co.z *= -1
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    for v in bm.verts:
        v.co = (v.co.z, v.co.x * k, v.co.y * k)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = harden(common.obj('spring_bar', bm, mats))
    o.location = (0, sy * BAR[0] * k, BAR[1] * k)
    return o


def build(spec, ctx):
    k, codice = spec['diameter'] / 39, spec['id'] != 'lungarno'
    S = STYLE['codice' if codice else 'lungarno']
    m = 'gold' if spec['caseMetal'] == 'gold' else 'steel'
    POL, BRU, CIR, SAT = (f'{m}_{x}' for x in ('polished', 'brushed', 'circular', 'satin'))
    if not codice:
        BRU = CIR = POL  # the Lungarno is polished everywhere
    case = middle(S, k, ctx, [POL, BRU], 'case')
    lip = S['seat'] + (1.37 if codice else 1.16)       # top of the bezel
    proud, rise = (.40, S['top'] - lip - .40) if codice else (.28, S['top'] - lip - .28)
    glass = glass_disc(16.72 * k, 0, lip + proud, rise, .95 if codice else .72, ctx, 'crystal', 9 if ctx.lod == 'film' else 6)
    z1 = min(v.co.z for v in glass.data.vertices) - .03
    kids = [rehaut(S, k, ctx, [POL, CIR, SAT], z1)] + [spring_bar(S, k, ctx, ['steel_satin'], s) for s in (1, -1)]
    # crown tube: a slim collar that stays visible in the gap between case and crown
    tube = turn([([(1.95, 19.0), (1.95, 19.56)], 0), ([(1.95, 19.56), (1.4, 19.56)], 0), ([(1.4, 19.56), (1.4, 21)], 0)], ctx, .06, 64 if ctx.lod == 'film' else 32)
    for v in tube.verts:
        x, y, z = v.co
        v.co = (z * k, x * k, y * k - 1.2 * k)
    kids.append(harden(common.obj('crown_tube', tube, [POL])))
    for o in kids:
        o.parent = case
    # the ring round the glass is cut and filled with the watch's own lettering
    ring = _engraved(f'{m}_circular', f"caseback_{spec['id']}{'_gold' if m == 'gold' else ''}", os.path.join(common.TEX, f"{spec['id']}-caseback.png"), (.03, .03, .033), .05, False, soft=2, layer='ring').name
    parts = dict(case=case, bezel=bezel(S, k, ctx, [POL, CIR], codice), crown=crown(S, k, ctx, [POL, SAT], codice), crystal=glass,
                 caseback=caseback(S, k, ctx, [POL, f'{m}_circular', SAT, ring]))
    parts['crown'].location = (19.5 * k + .38, 0, -1.2 * k)
    gasket(16.735 * k, 16.825 * k, S['seat'] + .3, lip - .26, ctx, 'crystal_gasket', parts['bezel'])
    for n, o in parts.items():
        o.name, o.parent = n, ctx.root
        for c in (o, *o.children_recursive):
            uv = c.data.uv_layers
            if 'UVMap' not in uv:  # solids from common.extrude come with an unnamed layer
                uv[0].name = 'UVMap'
            for x in [u.name for u in uv if u.name not in ('UVMap', 'ring')]:
                uv.remove(uv[x])
    return parts
