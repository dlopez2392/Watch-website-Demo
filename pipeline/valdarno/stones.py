"""The four stone floors. Each function returns one object whose top is z = 0 (relief goes down from there).

Everything is generated here from seeds. Large pattern (veins, bedding, cleft relief) is synthesised once on a periodic
720 x 540 mm slab, fine grain on a small repeating tile, and both are cached in pipeline/out/stones: at render time Cycles
only looks up a few images. Relief you could feel with a fingernail is real geometry, anything finer is bump.
"""
import bpy, os, zlib, struct, math, hashlib, inspect
import numpy as np
from . import common

OUT = os.path.join(common.ROOT, 'out', 'stones')
W, H = 720., 540.  # the synthesised slab, mm; it wraps, so a larger floor simply repeats it
THICK = 24.


# ---------------------------------------------------------------- arrays: noise, sampling, cells
def _shape(px):
    return round(H / px), round(W / px)


def _filter(a, px, amp):
    ny, nx = a.shape
    return np.fft.irfft2(np.fft.rfft2(a) * amp(np.fft.rfftfreq(nx, px)[None], np.fft.fftfreq(ny, px)[:, None]), (ny, nx)).astype(np.float32)


def _blur(a, px, sigma):
    return _filter(a, px, lambda fx, fy: np.exp(-2 * (np.pi * sigma) ** 2 * (fx ** 2 + fy ** 2)))


def _noise(shape, px, lam, seed, rough=1., stretch=1., ang=0.):
    """Periodic fractal noise, mean 0, deviation 1. `lam` = largest feature in mm, `stretch` elongates it along `ang` degrees."""
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))

    def amp(fx, fy):
        f2 = ((fx * c + fy * s) * stretch) ** 2 + (fy * c - fx * s) ** 2
        a = (1 + f2 * lam * lam) ** (-(rough + 1) / 2)
        a[0, 0] = 0
        return a
    n = _filter(np.random.default_rng(seed).standard_normal(shape, dtype=np.float32), px, amp)
    return n / n.std()


def _at(a, px, x, y):
    """Bilinear lookup of a periodic slab array at millimetre positions."""
    ny, nx = a.shape
    u, v = (np.asarray(x) + W / 2) / px - .5, (np.asarray(y) + H / 2) / px - .5
    i, j = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    fu, fv = (u - i).astype(np.float32), (v - j).astype(np.float32)
    i0, j0, i1, j1 = i % nx, j % ny, (i + 1) % nx, (j + 1) % ny
    return (a[j0, i0] * (1 - fu) + a[j0, i1] * fu) * (1 - fv) + (a[j1, i0] * (1 - fu) + a[j1, i1] * fu) * fv


def _hash(*k):
    """Uniform [0, 1) from integer arrays."""
    h = np.uint64(1469598103934665603)
    for a in k:
        h = (h ^ (np.asarray(a).astype(np.int64) + 0x9E3779B9).astype(np.uint64)) * np.uint64(0x100000001B3)
        h ^= h >> np.uint64(29)
    h *= np.uint64(0xBF58476D1CE4E5B9)
    return ((h ^ (h >> np.uint64(32))) & np.uint64(0xFFFFFF)).astype(np.float32) / 2 ** 24


def _cells(u, v, nu, nv, seed, jitter=.9):
    """Periodic Voronoi on a unit lattice: distance to nearest point, to the nearest cell border, and the cell id."""
    iu, iv = np.floor(u).astype(np.int32), np.floor(v).astype(np.int32)
    f1, f2 = np.full(u.shape, 9., np.float32), np.full(u.shape, 9., np.float32)
    cid = np.zeros(u.shape, np.int32)
    for dv in (-1, 0, 1):
        for du in (-1, 0, 1):
            cu, cv = iu + du, iv + dv
            k = (cu % nu) + (cv % nv) * nu
            d = np.hypot(cu + .5 + (_hash(k, seed) - .5) * jitter - u, cv + .5 + (_hash(k, seed + 1) - .5) * jitter - v).astype(np.float32)
            near = d < f1
            f2 = np.where(near, f1, np.minimum(f2, d))
            cid = np.where(near, k, cid)
            f1 = np.where(near, d, f1)
    return f1, (f2 - f1) * .5, cid


def _step(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _mix(a, b, t):
    return a + (b - a) * t


# ---------------------------------------------------------------- cache and images
def _png(path, a):
    """Array with row 0 at the bottom -> PNG: 16-bit grey for 2D, 8-bit RGB for 3D. Values 0..1."""
    a = np.clip(a[::-1], 0, 1)
    grey = a.ndim == 2
    raw = (a * 65535 + .5).astype('>u2') if grey else (a * 255 + .5).astype(np.uint8)
    h, w = a.shape[:2]
    rows = np.zeros((h, 1 + raw[0].nbytes), np.uint8)
    rows[:, 1:] = np.frombuffer(raw.tobytes(), np.uint8).reshape(h, -1)
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n')
        for t, d in ((b'IHDR', struct.pack('>IIBBBBB', w, h, 16 if grey else 8, 0 if grey else 2, 0, 0, 0)), (b'IDAT', zlib.compress(rows.tobytes(), 1)), (b'IEND', b'')):
            f.write(struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d)))


def _bake(fn, *args, after=()):
    """Run fn(*args) -> {key: array} once and cache it. 'x_img' keys become PNG paths, the rest stay arrays. The cache key is
    the recipe's own source (and that of the recipes it builds on), so editing one stone re-bakes just that stone."""
    src = ''.join(map(inspect.getsource, (fn, *after, _noise, _cells))) + repr(args)
    key = hashlib.sha1(src.encode()).hexdigest()[:10]
    base = os.path.join(OUT, f'{fn.__name__.strip("_")}-{key}')
    done = base + '.npz'
    if not os.path.exists(done):
        os.makedirs(OUT, exist_ok=True)
        res, arr, tmp = fn(*args), {}, f'.{os.getpid()}'
        for k, a in res.items():  # write aside, then rename: several people may bake at once
            if k.endswith('_img'):
                _png(f'{base}-{k}.png{tmp}', a)
                os.replace(f'{base}-{k}.png{tmp}', f'{base}-{k}.png')
                arr[k] = f'{base}-{k}.png'
            else:
                arr[k] = a.astype(np.float32)
        with open(done + tmp, 'wb') as f:
            np.savez(f, **{k: np.array(v) for k, v in arr.items()})
        os.replace(done + tmp, done)
    z = np.load(done)
    return {k: os.path.join(OUT, os.path.basename(str(z[k]))) if k.endswith('_img') else z[k] for k in z.files}


# ---------------------------------------------------------------- meshes
def _mesh(name, co, quads, ngons=(), uv=True):
    """Fast numpy -> mesh, smooth shaded, UV = millimetres / 10."""
    me = bpy.data.meshes.new(name)
    nq, extra = len(quads), [i for n in ngons for i in n]
    loops = np.concatenate([quads.ravel(), np.array(extra, np.int64)]).astype(np.int32)
    start = np.concatenate([np.arange(nq) * 4, nq * 4 + np.cumsum([0] + [len(n) for n in ngons])[:-1]]).astype(np.int32)
    me.vertices.add(len(co)); me.vertices.foreach_set('co', co.astype(np.float32).ravel())
    me.loops.add(len(loops)); me.loops.foreach_set('vertex_index', loops)
    me.polygons.add(len(start)); me.polygons.foreach_set('loop_start', start)
    if uv:
        me.uv_layers.new(name='UVMap').data.foreach_set('uv', (co[loops, :2] / 10).astype(np.float32).ravel())
    me.update(calc_edges=True)
    me.shade_smooth()
    return me


def _object(name, me, material, parent=None):
    me.materials.append(material)
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.parent = parent
    return o


def _slab(name, size, step, height, patch=None):
    """A height field with a softened arris and sides. `patch` = (x0, x1, y0, y1, kx, ky, height2) replaces a rectangle by a grid
    kx, ky times finer; the coarse cells round it take the extra points into their own outline, so there is no seam."""
    w, h = size
    nx, ny = max(2, round(w / step[0])), max(2, round(h / step[1]))
    xs, ys = np.linspace(-w / 2, w / 2, nx + 1), np.linspace(-h / 2, h / 2, ny + 1)
    X, Y = np.meshgrid(xs, ys)
    Z = height(X, Y)
    Z[[0, -1]] -= .7; Z[:, [0, -1]] -= .7
    co = [np.stack([X, Y, Z], -1).reshape(-1, 3)]
    idx = np.arange(X.size).reshape(X.shape)
    q = np.stack([idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]], -1)
    keep, ngons, quads = np.ones(q.shape[:2], bool), [], []
    if patch:
        x0, x1, y0, y1, kx, ky, h2 = patch
        i0, i1 = np.clip(np.searchsorted(xs, [x0, x1]) + [-1, 1], 1, nx - 1)
        j0, j1 = np.clip(np.searchsorted(ys, [y0, y1]) + [-1, 1], 1, ny - 1)
        PX, PY = np.meshgrid(np.linspace(xs[i0], xs[i1], (i1 - i0) * kx + 1), np.linspace(ys[j0], ys[j1], (j1 - j0) * ky + 1))
        p = X.size + np.arange(PX.size).reshape(PX.shape)
        co.append(np.stack([PX, PY, h2(PX, PY)], -1).reshape(-1, 3))
        p[::ky, ::kx] = idx[j0:j1 + 1, i0:i1 + 1]  # share the coarse points (the unused doubles are dropped below)
        co[0].reshape(ny + 1, nx + 1, 3)[j0:j1 + 1, i0:i1 + 1, 2] = h2(X[j0:j1 + 1, i0:i1 + 1], Y[j0:j1 + 1, i0:i1 + 1])
        keep[j0:j1, i0:i1] = False
        quads.append(np.stack([p[:-1, :-1], p[:-1, 1:], p[1:, 1:], p[1:, :-1]], -1).reshape(-1, 4))
        for i in range(i0, i1):
            a = (i - i0) * kx
            for row, j, side in ((p[0], j0 - 1, 0), (p[-1], j1, 1)):
                keep[j, i] = False
                r = row[a:a + kx + 1]
                ngons.append([idx[j, i], idx[j, i + 1], *r[::-1]] if side == 0 else [*r, idx[j + 1, i + 1], idx[j + 1, i]])
        for j in range(j0, j1):
            a = (j - j0) * ky
            for col, i, side in ((p[:, 0], i0 - 1, 0), (p[:, -1], i1, 1)):
                keep[j, i] = False
                r = col[a:a + ky + 1]
                ngons.append([idx[j, i], *r, idx[j + 1, i]] if side == 0 else [idx[j, i], idx[j, i + 1], idx[j + 1, i + 1], *r[::-1]])
                if side: ngons[-1] = [idx[j, i + 1], idx[j + 1, i + 1], *r[::-1]]
    quads.append(q[keep])
    ring = np.concatenate([idx[0, :-1], idx[:-1, -1], idx[-1, :0:-1], idx[:0:-1, 0]])
    n0 = sum(len(c) for c in co)
    top, base = co[0][ring] - [0, 0, .5], co[0][ring] * [1, 1, 0] - [0, 0, THICK]
    co += [top, base]
    m = len(ring)
    k, l = np.arange(m), (np.arange(m) + 1) % m
    quads += [np.stack([ring[l], ring[k], n0 + k, n0 + l], -1), np.stack([n0 + l, n0 + k, n0 + m + k, n0 + m + l], -1)]
    co, quads = np.concatenate(co), np.concatenate(quads)
    used = np.zeros(len(co), bool)
    used[quads.ravel()] = True
    new = np.cumsum(used) - 1
    return _mesh(name, co[used], new[quads], [[int(new[i]) for i in n] for n in ngons])


def _peak(z, q=.995):
    """Height that counts as the top: a handful of grains may stand a hair above it."""
    return float(np.quantile(z.ravel()[::7], q))


# ---------------------------------------------------------------- shader helper
class _Sh:
    """Just enough sugar to write node graphs as expressions."""
    def __init__(self, name):
        self.m = bpy.data.materials.new(name)
        self.m.use_nodes = True
        self.t = self.m.node_tree
        self.t.nodes.clear()
        self.uv = self('UVMap').outputs[0]

    def __call__(self, kind, *args, props=None, **inputs):
        n = self.t.nodes.new('ShaderNode' + kind)
        for k, v in (props or {}).items():
            setattr(n, k, v)
        for k, v in [*enumerate(args), *((k.replace('_', ' '), v) for k, v in inputs.items())]:
            if isinstance(v, bpy.types.NodeSocket):
                self.t.links.new(v, n.inputs[k])
            elif v is not None:
                n.inputs[k].default_value = v
        return n

    def math(self, op, *a, clamp=False):
        return self('Math', *a, props=dict(operation=op, use_clamp=clamp)).outputs[0]

    def ramp(self, x, a, b, lo=0., hi=1.):
        return self('MapRange', x, a, b, lo, hi).outputs[0]

    def image(self, path, tile=None, color=False, interp='Cubic', warp=None):
        """Slab image when `tile` is None, else repeated every `tile` mm."""
        sc = (10 / tile, 10 / tile, 1) if tile else (10 / W, 10 / H, 1)
        v = self('Mapping', self.uv, (0, 0, 0) if tile else (.5, .5, 0), (0, 0, 0), sc).outputs[0]
        if warp:
            v = self('VectorMath', v, warp, props=dict(operation='ADD')).outputs[0]
        im = bpy.data.images.load(path, check_existing=True)
        im.colorspace_settings.name = 'sRGB' if color else 'Non-Color'
        return self('TexImage', v, props=dict(image=im, interpolation=interp)).outputs[0]

    def split(self, c):
        return self('SeparateColor', c).outputs

    def mixc(self, fac, a, b, mode='MIX'):
        n = self('Mix', props=dict(data_type='RGBA', blend_type=mode))
        for s, v in ((n.inputs[0], fac), (n.inputs[6], a), (n.inputs[7], b)):
            if isinstance(v, bpy.types.NodeSocket): self.t.links.new(v, s)
            else: s.default_value = v if s is n.inputs[0] or len(v) == 4 else (*v, 1)
        return n.outputs[2]

    def scale(self, col, f):
        return self('VectorMath', col, None, None, f, props=dict(operation='SCALE')).outputs[0]

    def bump(self, height, dist, normal=None):
        return self('Bump', Strength=1., Distance=dist, Height=height, Normal=normal).outputs[0]

    def out(self, shader):
        self('OutputMaterial', shader)
        return self.m


def _material(name, build):
    return bpy.data.materials.get(name) or build(_Sh(name)).m


# ================================================================ pietra serena
def _serena():
    # bedding: broad cloudy tone, long faint streaks along the bed, a few rusty iron stains
    px = .4
    s = _shape(px)
    tone = .032 * _noise(s, px, 90, 1, .9, 2, 14) + .018 * _noise(s, px, 16, 2, .8, 5, 14) + .022 * _noise(s, px, 3, 3, .6, 1.6, 14)
    rust = _step(2.0, 3.6, _noise(s, px, 16, 4, .7, 2, 14)) * .5
    warm = _noise(s, px, 60, 5, 1.)[..., None] * np.array([.003, .001, -.003], np.float32)
    col = np.array([.515, .541, .542], np.float32) * (1 + tone[..., None]) + warm
    col = _mix(col, np.array([.50, .44, .37], np.float32), rust[..., None])
    # grain: a packed bed of sand, 0.1-0.25 mm, each grain with its own tone and height, some of them mica
    n, tile = 3072, 90.
    p = tile / n
    g = (np.arange(n, dtype=np.float32) + .5) * p
    k = 520  # grains per side, 0.17 mm
    a, b = _noise((n, n), p, .3, 11, .5) * .035, _noise((n, n), p, .3, 12, .5) * .035
    r = np.empty((n, n, 3), np.float32)
    nick = _noise((n, n), p, .55, 16, .6, 6, 4)  # nicks in the chisel's edge drag faint lines along the push
    mid, mat, fine = _noise((n, n), p, 1.4, 13, .5), _noise((n, n), p, .5, 14, .3), _noise((n, n), p, .12, 15, .3)
    for j in range(0, n, 256):
        sl = slice(j, j + 256)
        d, edge, c = _cells((g[None] + a[sl]) * k / tile, (g[sl, None] + b[sl]) * k / tile, k, k, 7, 1.)
        e, f, q = _hash(c, 21), _hash(c, 22), _hash(c, 23)
        body = _step(.02, .16, edge)  # grains fade into the clay matrix, there is no outline round them
        t = .5 + .045 * mat[sl] + .035 * fine[sl] + body * ((f - .5) * .16 + .30 * (e > .90) + .16 * (e > .78) - .36 * (e < .10) - .14 * (e < .2))
        r[sl, :, 0] = t
        r[sl, :, 1] = .5 + .065 * mid[sl] + .016 * nick[sl] + .055 * mat[sl] + .03 * fine[sl] + body * (.22 * (f - .5) + .12 * (e > .78) - .22 * (e < .06))
        r[sl, :, 2] = np.where((q < .018) & (edge > .10 + .1 * f), .2 + .8 * q / .018, 0)
    return dict(slab_img=col, grain_img=r)


def _chisel(x, y):
    """Drove work: the mason walks a 12 mm chisel along the stone in bands. Every blow bites with a short step, then lifts out
    along a ramp until the next one, so each stroke can be read by itself. -> (height, bruise 0..1 where the edge crushed the grain)"""
    B, a = 11.5, math.radians(-4)
    u, v = x * math.cos(a) + y * math.sin(a), y * math.cos(a) - x * math.sin(a)
    v = v + 2.4 * np.sin(u / 61) + 1.1 * np.sin(u / 23 + 1)
    b0 = np.floor(v / B).astype(np.int64)
    h, bruise = np.zeros(x.shape, np.float32), np.zeros(x.shape, np.float32)
    for db in (-1, 0, 1):
        b = b0 + db
        q1, q2, q3, q4, q5 = (_hash(b, 7, s) for s in (31, 32, 33, 34, 35))
        s = v / B - b - .5 - (q1 - .5) * .24  # across the band, -.5 .. .5
        P = 1.8 + 1.2 * q3                    # blows sit wider apart in some bands than in others
        w = (u + s * B * np.tan((q2 - .5) * .30) + (q5 - .5) * 1.6 * s * s) * np.where(q5 < .3, -1, 1) / P + 40 * q4
        c0 = np.floor(w).astype(np.int64)
        for dc in (-2, -1, 0, 1):
            c = c0 + dc
            r1, r2, r3, r4, r5 = (_hash(b, c, k) for k in (36, 37, 38, 39, 40))
            t = (w - c - .55 * r1) * P + (r5 - .5) * 1.5 * s  # millimetres past the bite; no two edges are quite parallel
            deep = (.09 + .22 * r2 ** 1.2) * (r3 > .09) * (1 + (r4 - .5) * 1.7 * s)  # one corner digs in; some blows are missed
            env = _step(-.38, .50, t) * np.maximum(0, 1 - np.maximum(t, 0) / (P * (1.15 + .8 * r5))) ** .8 * _step(.62 + .06 * r1, .50, np.abs(s + .05 * np.sin(u * 1.3 + c)))
            h = np.maximum(h, deep * env)
            bruise = np.maximum(bruise, _step(-.6, -.2, t) * _step(.3, -.1, t) * _step(.6, .45, np.abs(s)) * np.clip(deep * 5 - .4, 0, 1))
    return -h, bruise


def _pieces(seg):
    """The font draws letters as overlapping strokes. Cut every segment exactly where another crosses it and keep the pieces with
    stone on one side only: what is left is the true outside edge, and it closes."""
    a, d, out = seg[:, 0], seg[:, 1] - seg[:, 0], []
    cross = lambda p, q: p[..., 0] * q[..., 1] - p[..., 1] * q[..., 0]
    for p, e in zip(a, d):
        den = cross(e, d)
        with np.errstate(divide='ignore', invalid='ignore'):
            t, u = cross(a - p, d) / den, cross(a - p, e) / den
        hit = (np.abs(den) > 1e-12) & (t > 0) & (t < 1) & (u > -1e-9) & (u < 1 + 1e-9)
        q = p + np.unique(np.r_[0, t[hit], 1])[:, None] * e
        out.append(np.stack([q[:-1], q[1:]], 1))
    out = np.concatenate(out)
    d = out[:, 1] - out[:, 0]
    n = np.hypot(*d.T)
    out, d, n = out[n > 1e-7], d[n > 1e-7], n[n > 1e-7]
    side = np.stack([-d[:, 1], d[:, 0]], 1) / n[:, None] * 4e-5
    mid = out.mean(1)
    return out[(_winding(seg, mid + side) != 0) != (_winding(seg, mid - side) != 0)]


def _glyphs(font, text):
    """Per letter, cap height 1: (closed contours for the inside test, true edge for the distance, left and right profile). None = space."""
    from fontTools.ttLib import TTFont
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    f = TTFont(font)
    gs, cmap, k, out = f.getGlyphSet(), f.getBestCmap(), 1 / f['OS/2'].sCapHeight, []
    rows = np.linspace(.02, .98, 97)
    for ch in text:
        if ch == ' ':
            out.append(None)
            continue
        pen = DecomposingRecordingPen(gs)
        gs[cmap[ord(ch)]].draw(pen)
        cont = []
        for op, a in pen.value:
            p = [np.array(q, float) for q in a]
            if op == 'moveTo': cont.append(p)
            elif op == 'lineTo': cont[-1] += p
            elif op == 'qCurveTo':
                on = [(p[i] + p[i + 1]) / 2 for i in range(len(p) - 2)] + [p[-1]]
                for c, e in zip(p[:-1], on):
                    s = cont[-1][-1]
                    cont[-1] += [s * (1 - t) ** 2 + c * 2 * t * (1 - t) + e * t * t for t in np.linspace(0, 1, 13)[1:]]
            elif op == 'curveTo':
                s, (c, d, e) = cont[-1][-1], p
                cont[-1] += [s * (1 - t) ** 3 + 3 * c * t * (1 - t) ** 2 + 3 * d * t * t * (1 - t) + e * t ** 3 for t in np.linspace(0, 1, 17)[1:]]
        seg = np.concatenate([np.stack([np.array(c), np.roll(c, -1, 0)], 1) for c in cont]) * k
        seg = seg[np.hypot(*(seg[:, 1] - seg[:, 0]).T) > 1e-7]
        edge = _pieces(seg)
        with np.errstate(divide='ignore', invalid='ignore'):
            t = (rows[:, None] - edge[:, 0, 1]) / (edge[:, 1, 1] - edge[:, 0, 1])
        X, on = edge[:, 0, 0] + t * (edge[:, 1, 0] - edge[:, 0, 0]), (t >= 0) & (t <= 1)
        out.append((seg, edge, np.where(on, X, 9.).min(1), np.where(on, X, -9.).max(1)))
    return out


def _spaced(glyphs, gap):
    """Optical spacing: the average white between neighbours is equal, as a letter cutter would set it out, so V-A and L-D do
    not fall apart. -> ([(contours, edge, x0, x1)] centred on 0, total width), cap height 1."""
    lim, x, prev, out = .30, 0., None, []  # white deeper than `lim` belongs to the letter, not to the gap
    for g in glyphs:
        if g is None:
            x += .45; prev = None
            continue
        seg, edge, lo, hi = g
        if prev is not None:
            s = np.linspace(-.35, .8, 461)
            white = np.minimum(np.minimum(lo - lo.min(), lim) + np.minimum(prev.max() - prev, lim) + s[:, None], 1.4 * lim).mean(1)
            x += s[np.argmin(np.abs(white - gap))]
        o = x - edge[..., 0].min()
        out.append((seg + [o, 0], edge + [o, 0], x, edge[..., 0].max() + o))
        x, prev = out[-1][3], hi
    c = np.array([(out[0][2] + out[-1][3]) / 2, .5])
    return [(s - c, e - c, a - c[0], b - c[0]) for s, e, a, b in out], out[-1][3] - out[0][2]


def _winding(seg, p):
    a, b, y = seg[:, 0], seg[:, 1], p[:, 1:2]
    up, dn = (a[:, 1] <= y) & (b[:, 1] > y), (a[:, 1] > y) & (b[:, 1] <= y)
    side = (b[:, 0] - a[:, 0]) * (y - a[:, 1]) - (p[:, :1] - a[:, 0]) * (b[:, 1] - a[:, 1])
    return (up & (side > 0)).sum(1) - (dn & (side < 0)).sum(1)


def _inside(seg, edge, x, y):
    """Distance to the edge for points inside the letter, 0 outside. Inside is asked of the original contours, which are closed."""
    p = np.stack([x, y], 1)
    out = np.zeros(len(p))
    a, d = edge[:, 0], edge[:, 1] - edge[:, 0]
    dd = (d * d).sum(1)
    for i in range(0, len(p), 20000):
        q = p[i:i + 20000]
        w = np.flatnonzero(_winding(seg, q))
        q = q[w]
        if len(q):
            t = np.clip(((q[:, None] - a) * d).sum(2) / dd, 0, 1)
            e = a + t[..., None] * d - q[:, None]
            out[i + w] = np.sqrt((e * e).sum(2).min(1))
    return out


def _carve(spec):
    """-> (bounds, dist(x, y), slope, info): a true V section. Depth is proportional to the distance from the edge, so both walls keep
    one angle and meet on the skeleton of the letter; wide strokes run deeper than thin ones."""
    glyphs = _glyphs(spec.get('font') or os.path.join(common.ROOT, 'fonts', 'Ysabeau-500.ttf'), spec['text'])
    size, gap = spec.get('size', 34), spec.get('gap', .42)
    letters, wide = _spaced(glyphs, gap)
    if spec.get('width'):  # fit the word: first by tracking, within what still reads as one word, then by size
        want = spec['width'] / size
        if 'size' in spec and 'gap' not in spec:
            g = np.linspace(.22, .55, 34)
            gap = float(g[np.argmin([abs(_spaced(glyphs, q)[1] - want) for q in g])])
            letters, wide = _spaced(glyphs, gap)
        size = spec['width'] / wide
    letters = [(s * size, e * size, a * size, b * size) for s, e, a, b in letters]
    at, deep, r = spec.get('at', (0, 0)), spec.get('depth', .05 * size), 3
    box = (letters[0][2] + at[0] - r, letters[-1][3] + at[0] + r, at[1] - size * .52 - r, at[1] + size * .52 + r)

    def dist(x, y):
        x, y = x - at[0], y - at[1]
        d = np.zeros(x.shape)
        for seg, edge, a, b in letters:
            m = (x > a - .01) & (x < b + .01) & (np.abs(y) < size * .56)
            d[m] = np.maximum(d[m], _inside(seg, edge, x[m], y[m]))
        return d
    st = .2  # a distance can never change faster than the ground covered: catches an edge that does not close
    t = dist(*np.meshgrid(np.arange(box[0], box[1], st), np.arange(box[2], box[3], st)))
    assert max(np.abs(np.diff(t, axis=0)).max(), np.abs(np.diff(t, axis=1)).max()) < 1.2 * st, 'letter outline is not closed'
    # `depth` is taken at half the main stroke; a letter cutter does not go steeper than 60 degrees
    return box, dist, min(deep / (.046 * size), 1.73), dict(width=wide * size, size=size, gap=gap)


def _serena_shader(s, files):
    slab = s.image(files['slab_img'], color=True)
    tone, hgt, _ = s.split(s.image(files['grain_img'], 90))[:3]
    _, _, mica = s.split(s.image(files['grain_img'], 90, interp='Closest'))[:3]
    tool = s('Attribute', props=dict(attribute_name='tool')).outputs['Fac']
    col = s.scale(slab, s.math('MULTIPLY', s.ramp(tone, 0, 1, .36, 1.02), s.ramp(tool, 0, 1, .84, 1.14)))
    col = s.mixc(s.math('MULTIPLY', .35, 1.), col, (.115, .135, .155))  # the blue in the grey
    n = s.bump(hgt, .085)
    stone = s('BsdfPrincipled', Base_Color=col, Roughness=.82, Normal=n, Specular_IOR_Level=.3, Diffuse_Roughness=.6).outputs[0]
    # mica: tiny mirrors lying near the bed; the one number per flake gives its tilt and direction
    az = s.math('MULTIPLY', mica, 6.2832 * 7)
    tilt = s.math('MULTIPLY', s.math('FRACT', s.math('MULTIPLY', mica, 41.7)), .62)
    xy = s.math('SINE', tilt)
    v = s('CombineXYZ', s.math('MULTIPLY', xy, s.math('COSINE', az)), s.math('MULTIPLY', xy, s.math('SINE', az)), s.math('COSINE', tilt)).outputs[0]
    v = s('VectorTransform', v, props=dict(vector_type='NORMAL', convert_from='OBJECT', convert_to='WORLD')).outputs[0]
    flake = s('BsdfAnisotropic', (.40, .40, .38, 1), .30, Normal=v).outputs[0]
    s.out(s('MixShader', s.math('MULTIPLY', s.math('GREATER_THAN', mica, .1), .045), stone, flake).outputs[0])
    return s


def pietra_serena(size, carve=None, lod='film', parent=None):
    """Blue-grey Florentine sandstone, drove-tooled. carve = dict(text, font, size (cap height, mm), at (centre), depth, gap, width).
    `width` fits the word to that many mm; what came out is stored on the object as word_width, word_size and word_gap."""
    files = _bake(_serena)
    web = lod == 'web'
    und = _noise(_shape(4.), 4., 160, 41, 1.2)
    rough = _noise(_shape(.4), .4, 2.4, 42, .7)

    def ground(x, y):
        n = _at(rough, .4, x, y)
        h, bruise = _chisel(x + .13 * n, y)  # the edge breaks grain by grain
        # a floor that has been walked on: the ridges are worn down a little more in some places than in others
        return h * (.85 + .18 * _at(und, 4., y, x)) + .010 * n + .05 * _at(und, 4., x, y), bruise
    # the bites run nearly along Y, so the grid can be three times coarser that way
    step = (4., 7.) if web else (.36, 1.1)
    top = _peak(ground(*np.meshgrid(np.linspace(-100, 100, 700), np.linspace(-80, 80, 500)))[0])
    patch, info = None, {}
    if carve:
        (x0, x1, y0, y1), dist, slope, info = _carve(carve)
        wob, facet = _noise(_shape(.2), .2, 1.1, 43, .8), _noise(_shape(.4), .4, 5, 44, .6)

        def cut(x, y):
            d = dist(x + .035 * _at(wob, .2, x, y), y + .035 * _at(wob, .2, y, x))  # so does the arris
            wall = (.022 * _at(wob, .2, x, y) + .03 * _at(facet, .4, x, y)) * _step(0, .6, d)
            return (ground(x, y)[0] - top) * np.exp(-d / .35) - slope * d + wall
        patch = (x0, x1, y0, y1, *((4, 7) if web else (3, 9)), cut)
    me = _slab('pietra_serena', size, step, lambda x, y: ground(x, y)[0] - top, patch)
    # bruised bites are paler, hollows hold a little dirt; inside the cut the stone is fresh
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get('co', co)
    x, y, z = co.reshape(-1, 3).T
    b = ground(x, y)[1]
    me.attributes.new('tool', 'FLOAT', 'POINT').data.foreach_set('value', np.clip(.66 + z * 1.6 + .5 * b * (z > -.4), .1, 1).astype(np.float32))
    o = _object('pietra_serena', me, _material('pietra_serena', lambda s: _serena_shader(s, files)), parent)
    for k, v in info.items():
        o['word_' + k] = v
    return o


# ================================================================ marmo
def _marmo():
    px = .25
    s = _shape(px)
    yy, xx = np.mgrid[0:s[0], 0:s[1]].astype(np.float32) * px
    # Veins are the planes of old cracks, squeezed until they nearly follow one another. A ramp across the bed counts them off and
    # slower noise bends them: the ramp always wins, so a vein runs on across the slab and can never close into a ring.
    wx, wy = 11 * _noise(s, px, 200, 51, 1.4) + 1.1 * _noise(s, px, 18, 52, .8), 11 * _noise(s, px, 200, 53, 1.4) + 1.1 * _noise(s, px, 18, 54, .8)
    fold = lambda a: _at(a, px, xx + px / 2 - W / 2 + wx, yy + px / 2 - H / 2 + wy)

    def veins(kx, ky, width, bend, seed, frac):
        """kx, ky: how many veins cross the slab each way (whole numbers, so it wraps). -> signed distance in mm, width there"""
        f = kx * (xx + wx) / W + ky * (yy + wy) / H + bend * _noise(s, px, 150, seed, 1.5, 2.5, 32) + .055 * bend * _noise(s, px, 26, seed + 1, 1.)
        c = np.round(f)
        u = c % 1000
        off = .5 * (_hash(u, seed) - .5)  # uneven spacing
        g = np.hypot(*np.gradient(f, px))
        d = (f - c - off) / np.maximum(g, .3 * np.hypot(kx / W, ky / H))
        along = _noise(s, px, 130, seed + 2, 1., 3, 32) + 1.6 * (_hash(u, seed + 3) - .5)  # veins thin out and swell again
        return d, width * _step(frac, frac + 1.5, along) * (.55 + .9 * _step(-1.4, 1.4, _noise(s, px, 24, seed + 4, .8)))
    soft = np.zeros(s, np.float32)
    sdf = np.full(s, -9., np.float32)
    for args, bleed, k in (((-3, 4, .95, .34, 61, -.9), 8., .50), ((-4, 11, .40, .30, 64, -.3), 4.5, .32), ((-13, 15, .22, .5, 69, .1), 2.4, .20)):
        d, w = veins(*args)
        on = np.clip(w / args[2], 0, 1.3)
        # one wall of the crack stayed sharp, over the other the grey bled away into the white
        soft = np.maximum(soft, k * on * np.where(d > 0, np.exp(-(np.maximum(d, 0) / (bleed * (.4 + .6 * on))) ** .8), np.exp(-(d / .5) ** 2)))
        sdf = np.maximum(sdf, np.where(d > 0, .6 * (w - d), w * .6 + 1.6 * d))
    # soft bands of grey, parallel to the veins, and the drifting cloud between them
    band = _step(-.2, 2.3, fold(_noise(s, px, 75, 71, .9, 6, 32)))
    cloud = _step(-.6, 2.4, fold(_noise(s, px, 120, 74, 1., 2.4, 32)))
    broken = np.clip(.80 + .20 * _noise(s, px, 1.6, 72, .4), 0, 1.15)
    grey = np.clip(soft * broken + .22 * band + .07 * cloud, 0, 1)
    col = _mix(np.array([.930, .930, .918], np.float32), np.array([.47, .50, .53], np.float32), grey[..., None])
    col = _mix(col, np.array([.80, .74, .63], np.float32), (.35 * _step(1.6, 3.2, fold(_noise(s, px, 40, 76, .9, 3, 32))))[..., None])  # a breath of iron
    col *= 1 + .012 * _noise(s, px, 3, 73, .4)[..., None]
    # calcite crystals, about 0.5 mm: one number each. The pits a hone leaves where a crystal pulled out are few, round and single.
    n, tile = 2048, 100.
    p = tile / n
    g = (np.arange(n, dtype=np.float32) + .5) * p
    k = 190
    wa, wb = .3 * _noise((n, n), p, 1.5, 81, .4), .3 * _noise((n, n), p, 1.5, 82, .4)
    _, edge, c = _cells(g[None] * k / tile + wa, g[:, None] * k / tile + wb, k, k, 74, 1.)
    q = 20   # one possible pit per 5 mm square
    r, _, c2 = _cells(*np.broadcast_arrays(g[None] * q / tile, g[:, None] * q / tile), q, q, 75, 1.)
    rad = .07 + .16 * _hash(c2, 77) ** 3
    pit = np.sqrt(np.clip(1 - (r * tile / q / rad) ** 2, 0, 1)) * (_hash(c2, 78) < .34)
    return dict(slab_img=col, vein_img=np.clip(.5 + sdf / 4, 0, 1), grain_img=np.stack([.02 + .98 * _hash(c, 79), pit, np.clip(edge * 2.2, 0, 1)], -1))


def _marmo_shader(s, files):
    slab = s.image(files['slab_img'], color=True)
    grain = files['grain_img']
    _, pit, seam = s.split(s.image(grain, 100))[:3]
    cryst = s.split(s.image(grain, 100, interp='Closest'))[0]
    # the core of a vein is cut here from its distance, so it stays a line in macro; crystals nibble at its edge
    core = s.ramp(s.math('ADD', s.image(files['vein_img']), s.ramp(cryst, 0, 1, -.028, .028)), .48, .53)
    spar = s.math('FRACT', s.math('MULTIPLY', cryst, 57.3))
    # sugar: each crystal passes a little more or less light, and the joints between them a little less
    col = s.scale(slab, s.math('MULTIPLY', s.ramp(spar, 0, 1, .88, 1.055), s.ramp(seam, 0, .5, .94, 1.)))
    col = s.mixc(s.math('MULTIPLY', core, s.ramp(spar, 0, 1, .35, .80)), col, (.33, .36, .39))
    col = s.mixc(s.math('MULTIPLY', pit, .15), col, (.30, .29, .27))
    # honing leaves every crystal at its own tilt of a degree or two; one in a dozen shows a bright cleavage face
    az, face = s.math('MULTIPLY', cryst, 6.2832 * 13), s.math('GREATER_THAN', spar, .975)
    tilt = s.math('ADD', s.math('MULTIPLY', s.math('FRACT', s.math('MULTIPLY', cryst, 91.7)), .02), s.math('MULTIPLY', face, .10))
    v = s('CombineXYZ', s.math('MULTIPLY', tilt, s.math('COSINE', az)), s.math('MULTIPLY', tilt, s.math('SINE', az)), 1.).outputs[0]
    v = s('VectorTransform', v, props=dict(vector_type='NORMAL', convert_from='OBJECT', convert_to='WORLD')).outputs[0]
    n = s.bump(s.math('SUBTRACT', s.math('MULTIPLY', seam, .012), pit), .16, s('VectorMath', v, props=dict(operation='NORMALIZE')).outputs[0])
    rough = s.math('ADD', s.math('SUBTRACT', s.ramp(spar, 0, 1, .20, .42), s.math('MULTIPLY', face, .08)), s.math('MULTIPLY', pit, .4))
    return s.out(s('BsdfPrincipled', Base_Color=col, Roughness=rough, Normal=n, IOR=1.55,
                   Subsurface_Weight=.6, Subsurface_Radius=(1., .85, .7), Subsurface_Scale=1.8).outputs[0]) and s


def _flat(name, size, lod, wave):
    """A polished or honed slab: true to a few hundredths of a millimetre, never perfectly flat."""
    u = _noise(_shape(4.), 4., 120, 81, 1.6)
    st = (50., 50.) if lod == 'web' else (4., 4.)
    return _slab(name, size, st, lambda x, y: wave * (_at(u, 4., x, y) - 2.5))


def marmo(size, lod='film', parent=None):
    """Honed white Carrara with soft grey veins."""
    files = _bake(_marmo)
    return _object('marmo', _flat('marmo', size, lod, .012), _material('marmo', lambda s: _marmo_shader(s, files)), parent)


# ================================================================ verde di Prato
def _verde():
    px = .18
    s = _shape(px)
    yy, xx = np.mgrid[0:s[0], 0:s[1]].astype(np.float32) * px
    w1, w2 = _noise(s, px, 60, 91, 1.9), _noise(s, px, 60, 92, 1.9)
    f1, f2 = _noise(s, px, 7, 93, 1.9), _noise(s, px, 7, 94, 1.9)

    def net(nu, nv, warp, fine, seed):
        """Crack network on the borders of cells. -> distance to the nearest crack (mm), cell id."""
        d, c = np.empty(s, np.float32), np.empty(s, np.int32)
        for j in range(0, s[0], 256):
            sl = slice(j, j + 256)
            _, d[sl], c[sl] = _cells((xx[sl] + warp * w1[sl] + fine * f1[sl]) * nu / W, (yy[sl] + warp * w2[sl] + fine * f2[sl]) * nv / H, nu, nv, seed, 1.)
        d *= W / nu
        # dragging the rock stretched these distances: divide by their slope, or a crack swells into a blot where it was pulled out
        g = np.hypot(*(np.maximum(np.abs(np.roll(d, 1, a) - d), np.abs(np.roll(d, -1, a) - d)) for a in (0, 1))) / px
        return d / np.clip(_blur(g, px, .4), .12, 1.5), c
    (db, cb), (ds, cs), (dh, ch) = net(13, 9, 5, .35, 101), net(44, 35, 3, .35, 111), net(150, 113, 1.6, .3, 121)
    zone = _step(-.5, 1.4, _noise(s, px, 60, 131, .8))  # where the rock was crushed finer
    # A crack opens and closes along its length. The finer ones spring from the wider ones and taper to nothing on the way out,
    # so every vein can be followed back to where it came from.
    big = .80 * _step(-1.3, 1.9, _noise(s, px, 48, 106, 1.2)) ** 1.5 + .03
    reach = 9 + 9 * zone + 5 * _noise(s, px, 30, 113, .8)
    small = (.05 + .30 * _step(-.5, 1.8, _noise(s, px, 20, 116, 1.))) * np.clip(1.25 - db / np.maximum(reach, 2), 0, 1)
    # edges: hairs are clean, wide veins have crumbled, and one length is always cleaner than the next
    crumb = _noise(s, px, 1.6, 117, .6) * _step(-.8, 1.2, _noise(s, px, 25, 118, .8))
    wb, ws = big - db + .13 * np.clip(big, 0, 1) * crumb, np.where(small > .02, small - ds + .10 * small * crumb, -9)
    sdf = np.maximum(wb, ws)  # stored as a distance and cut in the shader: an edge stays sharp however close the camera comes
    # hairlines finer than the image can cut are drawn as a faint coverage instead
    hair = np.exp(-(dh / .10) ** 2) * np.clip(1.4 - np.minimum(db, ds * 1.4) / (4 + 6 * zone), 0, 1) * _step(-.9, .9, _noise(s, px, 9, 126, .8))
    # inside the wide veins the calcite was broken again and healed: a few green cross fractures between blocks of spar
    ex, blk = np.empty(s, np.float32), np.empty(s, np.int32)
    for j in range(0, s[0], 256):
        sl = slice(j, j + 256)
        _, ex[sl], blk[sl] = _cells((xx[sl] + .5 * f1[sl]) * 400 / W, (yy[sl] + .5 * f2[sl]) * 300 / H, 400, 300, 127, 1.)
    heal = np.exp(-(ex * 1.8 / .07) ** 2) * (_hash(blk, 128) < .45)
    # body: near-black green blocks, each a little different, with paler talc-green clouds and dark magnetite specks
    cloud = np.clip(_step(.0, 2.0, _noise(s, px, 34, 132, 1.1) + .5 * (_hash(cb, 5) - .5)), 0, 1)
    # the body is a felt of serpentine blades: two crossing sets, each block of rock favouring one
    lean = _step(.35, .65, _hash(cb, 8))
    fog = _step(-.6, 2.4, _mix(_noise(s, px, 5, 133, .75, 4, 35), _noise(s, px, 5, 138, .75, 4, -50), lean))
    dark, mid, pale = (np.array(v, np.float32) for v in ([.070, .135, .115], [.155, .285, .235], [.40, .545, .465]))
    col = _mix(dark, mid, np.clip(.16 + .50 * fog + .34 * (_hash(cs, 6) - .5) + .36 * _hash(cb, 7), 0, 1)[..., None])
    col = _mix(col, pale, (np.clip(cloud * (.25 + .75 * fog), 0, 1) * .62)[..., None])
    col = _mix(col, pale, (.30 * _step(1.7, 2.3, _noise(s, px, 1.1, 139, .5, 3, 35)))[..., None])  # bastite flecks
    # the net-like 'snakeskin' that gives serpentine its name: small angular scales with darker joints
    col *= (1 + .34 * (_hash(ch, 9) - .5) - .30 * np.exp(-(dh / .14) ** 2) * _step(-1, 1, _noise(s, px, 18, 140, .8)))[..., None]
    speck = _step(1.9, 2.6, _noise(s, px, 1.6, 134, .2))
    col = _mix(col, np.array([.035, .05, .045], np.float32), (speck * .8)[..., None])
    near = _blur(np.clip(sdf * 3, 0, 1), px, .8) * .45  # a green-white selvage beside the wide veins
    col = _mix(col, pale, np.clip(near, 0, .5)[..., None])
    col = _mix(col, np.array([.50, .63, .555], np.float32), (.62 * np.clip(hair, 0, 1))[..., None])
    n, tile = 1024, 40.
    p = tile / n
    q = [np.clip(.5 + .16 * _noise((n, n), p, l, 137 + i, r), 0, 1) for i, (l, r) in enumerate(((1.2, .4), (1.2, .4), (.25, .2)))]
    milk = np.clip(.5 + .16 * _noise(s, px, 2.5, 136, .5) + .22 * (_hash(blk, 129) - .5), 0, 1)
    return dict(slab_img=col, vein_img=.5 + np.clip(sdf, -1.5, 1.5) / 3, milk_img=np.stack([milk, np.clip(heal, 0, 1), zone], -1), grain_img=np.stack(q, -1))


def _verde_shader(s, files):
    grain = s.image(files['grain_img'], 40)
    # nudging the lookup by a few hundredths of a millimetre gives veins a crystalline edge finer than the slab image itself
    nudge = s('VectorMath', s('VectorMath', grain, (-.5, -.5, -.5), props=dict(operation='ADD')).outputs[0], (.2 / W, .2 / H, 0), props=dict(operation='MULTIPLY')).outputs[0]
    slab, dist = s.image(files['slab_img'], color=True, warp=nudge), s.image(files['vein_img'], warp=nudge)
    fine = s.split(grain)[2]
    cloud, heal, _ = s.split(s.image(files['milk_img'], warp=nudge))[:3]
    edge = s.ramp(dist, .5 - .010, .5 + .010)
    # calcite is translucent: at the lip and in thin veins the green shows through, only the heart of a wide one is white
    deep = s.ramp(dist, .5, .66)
    milk = s.math('MULTIPLY', s.ramp(s.math('POWER', deep, .6), 0, 1, .50, 1.), s.math('MULTIPLY', s.ramp(cloud, .2, .8, .70, 1.), s.ramp(fine, 0, 1, .84, 1.08)))
    milk = s.math('MULTIPLY', milk, s.math('SUBTRACT', 1., s.math('MULTIPLY', heal, .55)))
    vein = s.math('MULTIPLY', edge, milk, clamp=True)
    white = s.mixc(deep, (.50, .64, .55), (.74, .775, .72))
    col = s.mixc(vein, s.scale(slab, s.ramp(fine, 0, 1, .82, 1.18)), white)
    # calcite is softer than serpentine, so the veins polish a touch lower and duller
    n = s.bump(vein, -.006)
    rough = s.math('ADD', s.ramp(fine, 0, 1, .06, .16), s.math('MULTIPLY', vein, .16))
    return s.out(s('BsdfPrincipled', Base_Color=col, Roughness=rough, Normal=n, IOR=1.56, Specular_IOR_Level=.15, Coat_Weight=1., Coat_Roughness=.03, Coat_IOR=1.5,
                   Subsurface_Weight=s.math('MULTIPLY', vein, .4), Subsurface_Radius=(.6, .8, .6), Subsurface_Scale=.8).outputs[0]) and s


def verde_prato(size, lod='film', parent=None):
    """Polished dark green serpentine with a white vein network."""
    files = _bake(_verde)
    return _object('verde_prato', _flat('verde_prato', size, lod, .006), _material('verde_prato', lambda s: _verde_shader(s, files)), parent)


# ================================================================ ardesia bagnata
SLATE = .18  # mm per sample of the slate relief; its water is kept at half that
POOL = SLATE * 2
# The renderer picks reflection or refraction by weight, and water reflects only 3%: at preview sample counts the mirror drowns in
# noise. So a pool passes this much light and the stone under it is paler by the same factor: same picture, a third of the noise.
POOL_TINT = .42


def _ardesia():
    px = SLATE
    s = _shape(px)
    # cleft: slate parts along thin leaves. A slow uneven field cut into terraces gives plateaus with ragged, lobed edges.
    f = 2.1 * _noise(s, px, 210, 141, 1.6, 1.7, 22) + .12 * _noise(s, px, 26, 142, 1.4, 1.8, 22) + .006 * _noise(s, px, 3, 143, 1.)
    k = np.floor(f)
    t = f - k
    leaf = .16 + .5 * _hash(k, 144) ** 2  # thickness of each leaf, mm
    order = np.arange(k.min(), k.max() + 2)
    level = np.concatenate([[0], np.cumsum(.16 + .5 * _hash(order, 144) ** 2)])
    base = level[(k - k.min()).astype(int)]
    chip = .5 + .5 * np.clip(_noise(s, px, 14, 145, .6), -1, 1)  # some edges break clean, some feather out
    h = base + leaf * _step(1 - (.012 + .20 * chip ** 1.5), 1., t)
    h = h * .8 + .13 * _noise(s, px, 60, 146, 1.4, 2, 22) + .020 * _noise(s, px, 6, 147, .9, 7, 22) + .006 * _noise(s, px, 1.2, 148, .5, 3, 22)
    # slide the pattern so that the broadest level plateau lies under the origin, where a watch will be
    q, c = 6, px * 6
    g = h[::q, ::q].astype(np.float32)
    mean = _blur(g, c, 34)
    score = np.sqrt(np.maximum(_blur(g * g, c, 34) - mean ** 2, 0)) - .25 * mean
    j, i = np.unravel_index(score.argmin(), score.shape)
    h = np.roll(h, (s[0] // 2 - j * q, s[1] // 2 - i * q), (0, 1)).astype(np.float32)
    low = _blur(h, px, .3)  # what the mesh can carry; the rest becomes bump
    rest = h - low
    amp = float(np.quantile(np.abs(rest), .9995))
    # each leaf is a different layer of mud: tone steps with the terrace, and drifts and streaks along it
    tint = np.roll(_hash(k, 156), (s[0] // 2 - j * q, s[1] // 2 - i * q), (0, 1))
    tone = np.clip(.5 + .34 * (tint - .5) + .13 * _noise(s, px, 80, 150, .9, 2, 22) + .11 * _noise(s, px, 5, 151, .5, 5, 22), 0, 1)
    damp = np.clip(.5 + .20 * _noise(s, px, 34, 152, 1., 1.3, 22) - .16 * np.clip((h - _blur(h, px, 9)) * 3, -1, 1), 0, 1)
    rust = _step(1.6, 3.2, _noise(s, px, 22, 153, .8, 2, 22))
    n = 2048
    g = 60. / n
    grain = np.clip(.5 + .13 * _noise((n, n), g, .28, 154, .2, 2.5, 22) + .07 * _noise((n, n), g, .12, 155, .1), 0, 1)
    return dict(low=low, rest_img=np.clip(.5 + .5 * rest / amp, 0, 1), amp=np.array(amp), tone_img=np.stack([tone, damp, rust], -1), grain_img=grain)


def _print(seat, x, y):
    """Distance outside the shape a watch leaves on the floor: the case, and the strap opened flat. seat = (x, y, turn in degrees)."""
    x, y = (x - seat[0] + W / 2) % W - W / 2, (y - seat[1] + H / 2) % H - H / 2
    c, s = math.cos(math.radians(seat[2])), math.sin(math.radians(seat[2]))
    u, v = x * c + y * s, y * c - x * s
    return np.minimum(np.hypot(u, v) - 26, np.maximum(np.abs(u) - 13, np.abs(v + 14) - 125))


def _acqua(seat):
    """Where the slate meets a watch it is level and dry; elsewhere water stands in the hollows."""
    low, px = _bake(_ardesia)['low'], POOL
    h = (low[::2, ::2] + low[1::2, ::2] + low[::2, 1::2] + low[1::2, 1::2]) / 4
    s = h.shape
    X, Y = np.meshgrid((np.arange(s[1]) + .5) * px - W / 2, (np.arange(s[0]) + .5) * px - H / 2)
    d = _print(seat, X, Y)
    # z = 0 is where the watch rests: the high points under it, not the highest chip on the whole slab
    zero = float(np.quantile(h[d < 0], .99))
    h = ((h - zero) * (1 - .7 * _step(26, 2, d))).astype(np.float32)
    soft = _blur(h, px, 1.6)
    spill = _blur(h, px, 26) - .10 + .10 * _noise(s, px, 60, 149, .8) - 2 * _step(20, 6, d)
    shore = _blur((soft < spill).astype(np.float32), px, 1.2)  # surface tension rounds the shore and drops slivers
    wet = shore > .5
    gy, gx = np.gradient(shore, px)
    out = np.clip((shore - .5) / np.maximum(np.hypot(gx, gy), .05), -.8, 0)  # mm outside the shore: lets it run between grid points
    # Between shores the surface obeys curvature = (height - level) / capillary length^2: dead flat pools whose rim, standing
    # proud of the stone, turns down to meet it at some 20-30 degrees. That rim is what draws a bright line round a pool.
    lam = 1.9 / px
    lev = _blur(spill, px, 14) + .85
    z = np.where(wet, lev, soft + .45 * out).astype(np.float32)
    for _ in range(170):  # damped: plain Jacobi leaves a checkerboard behind, which the mirror shows as orange peel
        z = np.where(wet, .25 * z + .75 * (np.roll(z, 1, 0) + np.roll(z, -1, 0) + np.roll(z, 1, 1) + np.roll(z, -1, 1) + lev / lam ** 2) / (4 + 1 / lam ** 2), z)
    core = _step(.9, 1., _blur(wet.astype(np.float32), px, 1.))
    z = _mix(z, _blur(z, px, .7), core)
    return dict(zero=np.array(zero), water=z, wet=wet.astype(np.float32), wet_img=np.clip(_blur(wet.astype(np.float32), px, 2.5), 0, 1))


def _ardesia_shader(s, files, wet_img):
    tone, damp, rust = s.split(s.image(files['tone_img']))[:3]
    rest, grain, shore = s.image(files['rest_img']), s.image(files['grain_img'], 60), s.image(wet_img)
    col = s.mixc(tone, (.022, .027, .033), (.105, .119, .132))
    col = s.mixc(s.math('MULTIPLY', rust, .4), col, (.15, .095, .055))
    col = s.scale(col, s.ramp(grain, 0, 1, .62, 1.38))
    # three states: drying stone is paler and matt, damp stone dark under a film that still shows the grain, and round the pools
    # (which are a surface of their own) the film is thick enough to turn glossy. Under a pool there is no film at all.
    wet = s.math('MAXIMUM', s.ramp(damp, .46, .60), s.ramp(shore, .02, .3))
    under = s.ramp(shore, .50, .57)
    n = s.bump(grain, .022, s.bump(rest, 2 * float(files['amp'])))
    film = s.bump(grain, .004, s.bump(rest, float(files['amp'])))
    coat = s.math('MULTIPLY', s.math('MULTIPLY', wet, s.ramp(damp, .45, .85, .30, .85)), s.math('SUBTRACT', 1., under))
    rough = s.math('SUBTRACT', s.ramp(damp, .45, .8, .30, .15), s.ramp(shore, .05, .4, 0, .07))
    return s.out(s('BsdfPrincipled', Base_Color=s.scale(col, s.math('MULTIPLY', s.ramp(wet, 0, 1, 1.35, .75), s.ramp(under, 0, 1, 1., .8 / POOL_TINT))), Roughness=s.ramp(wet, 0, 1, .55, .7), Normal=n, Specular_IOR_Level=s.ramp(wet, 0, 1, .35, 0.),
                   Coat_Weight=coat, Coat_Roughness=rough, Coat_IOR=1.36, Coat_Normal=film).outputs[0]) and s


def _water_shader(s):
    """Clear water. Shadow rays pass straight through, otherwise the stone below would be lit by caustics alone, that is, not at
    all. Under a drop they are bent by hand: dim where the ray leaves near the rim, brighter than daylight where it crosses squarely."""
    # roughness .08 is a lobe of 0.4 degrees, a mirror to the eye; a perfect one gives the denoiser no surface to hold on to
    bead = s('Attribute', props=dict(attribute_name='bead')).outputs['Fac']
    tint = s.ramp(bead, 0, 1, POOL_TINT ** 2, .42)  # refraction is tinted by the square root of the base colour
    w = s('BsdfPrincipled', Base_Color=s('CombineColor', tint, tint, tint).outputs[0], Roughness=.08, IOR=1.333, Transmission_Weight=1.).outputs[0]
    square = s.math('SUBTRACT', 1., s('LayerWeight', .5).outputs['Facing'])
    lens = s.math('ADD', s.ramp(square, .1, .8, .12, .8), s.ramp(square, .85, 1., 0., .7))
    f = s.math('ADD', s.math('MULTIPLY', bead, lens), s.math('MULTIPLY', s.math('SUBTRACT', 1., bead), .92))
    clear = s('BsdfTransparent', s('CombineColor', f, f, f).outputs[0]).outputs[0]
    return s.out(s('MixShader', s('LightPath').outputs['Is Shadow Ray'], w, clear).outputs[0]) and s


def _beads(size, stone, wet, lod, dry):
    """Drops standing on the damp stone. Outline: one to three run-together circles. Section: a cap that gravity flattens as it
    grows. dry(x, y) = distance outside the places that must stay clear."""
    rng = np.random.default_rng(160)
    n = int(size[0] * size[1] / (500 if lod == 'web' else 6))
    r = np.sort(np.minimum((.5 if lod == 'web' else .13) * (1 - rng.random(n)) ** (-1 / 1.5), 3.4))[::-1]
    x, y = (rng.random(n) - .5) * (size[0] - 10), (rng.random(n) - .5) * (size[1] - 10)
    crowd = _noise(_shape(2.), 2., 46, 161, .5)
    ok = (_at(crowd, 2., x, y) > rng.random(n) * 2.4 - 1.1) & (dry(x, y) > r * 1.5 + 1)
    for a in np.linspace(0, math.tau, 7)[:-1]:  # clear of the pools
        ok &= _at(wet, POOL, x + (r * 1.5 + .4) * np.cos(a), y + (r * 1.5 + .4) * np.sin(a)) < .3
    x, y, r = x[ok], y[ok], r[ok]
    keep = np.ones(len(r), bool)  # a small drop that touches a larger one has already run into it
    for i in range(int((r > .28).sum())):
        if keep[i]:
            keep[i + 1:] &= np.hypot(x[i + 1:] - x[i], y[i + 1:] - y[i]) > (r[i + 1:] + r[i]) * 1.3
    x, y, r = x[keep], y[keep], r[keep]
    lam = 2.7  # capillary length of water, mm
    I0 = lambda k: np.i0(k)
    I1 = lambda k: (np.cos(_TH) * np.exp(np.cos(_TH) * k[..., None])).mean(-1)
    co, quads, off = [], [], 0
    for lo, hi, seg, rings in ((1.4, 9, 48, 10), (.5, 1.4, 24, 6), (0, .5, 10, 3)):
        if lod == 'web': seg, rings = seg // 3, max(2, rings // 3)
        m = (r >= lo) & (r < hi)
        if not m.any(): continue
        X, Y, R = x[m][:, None, None], y[m][:, None, None], r[m][:, None, None]
        q = rng.random((9, m.sum(), 1, 1))
        ph = np.linspace(0, math.tau, seg, endpoint=False)[None, None]
        e = np.sin(np.linspace(0, 1, rings + 1) * math.pi / 2)[None, :, None]  # rings gather at the rim, where the drop is steep
        out = np.ones_like(ph * R) ** 8
        for a, b, c, on in ((q[0], q[1], q[2], q[3] < np.clip(.25 + R * .25, 0, .8)), (q[4], q[5], q[6], q[7] < np.clip(R * .14, 0, .5))):
            b, c = .45 + .4 * b, .35 + .65 * c  # radius and offset of a circle that has run into the first
            dc, ds = c * np.cos(ph - a * math.tau), c * np.sin(ph - a * math.tau)
            out = out + on * np.maximum(dc + np.sqrt(np.maximum(b * b - ds * ds, 0)), 0) ** 8 * (b > np.abs(ds))
        edge = R * .92 * out ** (1 / 8) * (1 + .05 * np.cos(3 * ph + q[8] * 6))
        k = R / lam
        rise = 2 * np.tan(np.radians(35 + 40 * q[8] / (1 + .25 * R)) / 2) * lam / I1(k) * (I0(k) - I0(k * e))
        px, py = X + edge * e * np.cos(ph), Y + edge * e * np.sin(ph)
        mid = stone(X, Y)
        pz = rise + mid * (1 - e ** 2) + np.minimum(stone(px, py), mid + .25 * R) * e ** 2 - .03
        co.append(np.stack([px, py, pz], -1).reshape(-1, 3))
        i = off + np.arange(m.sum())[:, None, None] * (rings + 1) * seg + np.arange(rings)[None, :, None] * seg
        a, b = np.arange(seg)[None, None], (np.arange(seg) + 1)[None, None] % seg
        quads.append(np.stack([i + a, i + seg + a, i + seg + b, i + b], -1).reshape(-1, 4))
        off += m.sum() * (rings + 1) * seg
    return np.concatenate(co), np.concatenate(quads)


_TH = (np.arange(24) + .5) * math.pi / 24


def ardesia_bagnata(size, lod='film', parent=None, clear=(), seat=(0, 0, 0)):
    """Riven black slate under water: drying patches, a damp film, standing pools and beads (child object 'ardesia_acqua').
    seat = (x, y, turn in degrees) is where the watch will lie: there the cleft is level with its high points at z = 0, and dry of
    pools and beads. clear = [(x, y, radius)] keeps further places free of beads."""
    files = _bake(_ardesia)
    pools = _bake(_acqua, tuple(float(v) for v in seat), after=(_ardesia, _print))
    low, zero = files['low'], float(pools['zero'])
    stone = lambda x, y: (_at(low, SLATE, x, y) - zero) * (1 - .7 * _step(26, 2, _print(seat, x, y)))
    st = 6. if lod == 'web' else .5
    o = _object('ardesia_bagnata', _slab('ardesia', size, (st, st), stone), _material('ardesia_bagnata', lambda s: _ardesia_shader(s, files, pools['wet_img'])), parent)
    # the pools are meshed on the very grid they were solved on: resampling them would put a ripple in the mirror
    k = 12 if lod == 'web' else 1
    i, j = (np.arange(math.ceil((-m + 4) / 2 / POOL), int((m - 4) / 2 / POOL), k) for m in size)
    ny, nx = pools['water'].shape
    X, Y = np.meshgrid((i + .5) * POOL, (j + .5) * POOL)
    at = np.ix_((j + ny // 2) % ny, (i + nx // 2) % nx)
    Z, wet = pools['water'][at], pools['wet'][at]
    idx = np.arange(X.size).reshape(X.shape)
    q = np.stack([idx[:-1, :-1], idx[:-1, 1:], idx[1:, 1:], idx[1:, :-1]], -1).reshape(-1, 4)
    q = q[(wet.ravel() > .5)[q].any(1)]
    co = np.stack([X, Y, Z], -1).reshape(-1, 3)
    used = np.unique(q)
    back = np.zeros(len(co), np.int64); back[used] = np.arange(len(used))
    dry = lambda x, y: np.min([_print(seat, x, y), *(np.hypot(x - a, y - b) - r for a, b, r in clear)], 0)
    bc, bq = _beads(size, stone, pools['wet'], lod, dry)
    me = _mesh('acqua', np.concatenate([co[used], bc]), np.concatenate([back[q], bq + len(used)]), uv=False)
    me.attributes.new('bead', 'FLOAT', 'POINT').data.foreach_set('value', (np.arange(len(me.vertices)) >= len(used)).astype(np.float32))
    _object('ardesia_acqua', me, _material('acqua', _water_shader), o)
    return o


FLOORS = dict(codice=pietra_serena, lungarno=marmo, tirreno=ardesia_bagnata, doppiofuso=verde_prato)


def build(spec, ctx):
    """For pipeline/preview.py: the stone that belongs to a watch, as a small sample."""
    o = FLOORS[spec['id']]((240, 180), lod=ctx.lod, parent=ctx.root)
    return {'floor': o}
