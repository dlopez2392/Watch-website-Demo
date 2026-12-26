"""Dials: body, surface, applied indexes, lume. All lengths in the 39 mm reference layout, times k = diameter / 39.

build(spec, ctx) -> dict(dial=..., indexes=...). ctx.dial_art may name another set of artwork (a path prefix such as
'.../tex/codice-notte'; '-dial.png' is appended), and so may spec['variant'] ('notte'). The metal of the indexes follows spec['applied'].
Call fit_to_camera() after placing the camera: the finest textures then fade out where they would be smaller than a pixel.
"""
import bpy, bmesh, math, os
import numpy as np
from mathutils import Vector
from . import common as C

R, TOP = 16.3, 0.4                          # dial radius, height of its face above the mainplate
SUB, LIP, FLOOR, SINK = (0, -8.6), 4.37, 4.14, 0.35   # the sunk seconds dial of the Codice
HOLE = 0.77                                 # clears the cannon pinion
RING = (11.35, 14.7)                        # chapter ring of the Codice, under its two printed circles
GAP = 0.018                                 # applied parts stand on their feet a hair above the dial: a dark line
METAL = dict(blued='blued', gold='gold_polished', steel='steel_polished', none='steel_polished')
PROUD = dict(sector=.37, classic=.36, diver=.43, gmt=.30)   # top of the indexes above the dial face, for the hands


def index_top(spec):
    """Highest point of the applied indexes in mm: hands that sweep over them must clear this."""
    return (TOP + PROUD[spec['dial']['style']]) * spec['diameter'] / 39


# ------------------------------------------------------------------ surfaces

def fit_to_camera(px=None):
    """Tell the dial shaders how large a millimetre is in the picture: focal length in pixels of the scene camera."""
    sc = bpy.context.scene
    r, c = sc.render, sc.camera.data
    f = (px or max(r.resolution_x, r.resolution_y) * r.resolution_percentage / 100) * c.lens / c.sensor_width
    for m in bpy.data.materials:
        if m.node_tree and 'focal_px' in m.node_tree.nodes: m.node_tree.nodes['focal_px'].outputs[0].default_value = f


class Nodes:
    """Just enough sugar to write a shader as arithmetic. Heights are real millimetres."""
    def __init__(self, name):
        self.m = bpy.data.materials.new(name)
        self.m.use_nodes = True
        self.t = self.m.node_tree
        self.p = next(n for n in self.t.nodes if n.type == 'BSDF_PRINCIPLED')

    def plug(self, sock, v):
        if isinstance(v, bpy.types.NodeSocket): self.t.links.new(v, sock)
        else: sock.default_value = (*v, 1) if isinstance(v, tuple) and len(v) == 3 and sock.type == 'RGBA' else v

    def add(self, kind, ins=(), out=0, **props):
        n = self.t.nodes.new(kind)
        for a, v in props.items(): setattr(n, a, v)
        for i, v in dict(ins).items(): self.plug(n.inputs[i], v)
        return n.outputs[out]

    def math(self, op, a, b=0, c=0): return self.add('ShaderNodeMath', {0: a, 1: b, 2: c}, operation=op)
    def mul(self, a, b): return self.math('MULTIPLY', a, b)
    def plus(self, a, b): return self.math('ADD', a, b)
    def lerp(self, t, a, b): return self.add('ShaderNodeMix', {0: t, 2: a, 3: b})
    def mix(self, t, a, b, blend='MIX'): return self.add('ShaderNodeMix', {0: t, 6: a, 7: b}, out=2, data_type='RGBA', blend_type=blend)

    def step(self, v, lo, hi, a=0., b=1.):
        return self.add('ShaderNodeMapRange', {0: v, 1: lo, 2: hi, 3: a, 4: b}, interpolation_type='SMOOTHSTEP')

    def noise(self, co, scale, detail=2, rough=.5):
        return self.add('ShaderNodeTexNoise', {'Vector': co, 'Scale': scale, 'Detail': detail, 'Roughness': rough})

    def bump(self, height, **k):
        return self.add('ShaderNodeBump', {'Height': height, 'Strength': 1, 'Distance': 1, **k})

    def detail(self, mm):
        """1 where a texture of this pitch is several pixels wide, 0 where it would only shimmer."""
        f = self.t.nodes.get('focal_px')
        if not f:
            f = self.t.nodes.new('ShaderNodeValue')
            f.name, f.outputs[0].default_value = 'focal_px', 5000   # a 1600 px picture at 112 mm
        return self.step(self.math('DIVIDE', self.mul(f.outputs[0], mm), self.add('ShaderNodeCameraData', out=2)), 1.2, 3.5)

    def peel(self, co):
        """Orange peel: enough to make the edge of a reflected window waver, too little to be seen by itself."""
        return self.plus(self.mul(self.noise(co, 1.1, 1), .004), self.mul(self.noise(co, .22, 1), .012))

    def raised(self, ink):
        """Printed ink has a rounded edge up close; from afar that edge fills a whole pixel and would only flash in the sun."""
        return self.mul(ink, self.mul(self.detail(.05), INK))

    def grey(self, v): return self.add('ShaderNodeCombineColor', {0: v, 1: v, 2: v})

    def polar(self):
        """radius in mm, unit direction, and noise coordinates that stretch along the radius or round the circle"""
        co = self.add('ShaderNodeTexCoord', out=3)
        flat = self.add('ShaderNodeVectorMath', {0: co, 1: (1, 1, 0)}, operation='MULTIPLY')
        r = self.add('ShaderNodeVectorMath', {0: flat}, out=1, operation='LENGTH')
        return co, r, self.add('ShaderNodeVectorMath', {0: flat}, operation='NORMALIZE')

    def with_r(self, d, spread, r, along):
        """A coordinate that varies `spread` per unit of direction and `along` per mm of radius."""
        z = self.add('ShaderNodeCombineXYZ', {2: self.mul(r, along)})
        s = self.add('ShaderNodeVectorMath', {0: d, 3: spread}, operation='SCALE')
        return self.add('ShaderNodeVectorMath', {0: s, 1: z}, operation='ADD')

    def set(self, **k):
        for a, v in k.items(): self.plug(self.p.inputs[a.replace('_', ' ')], v)


def _lin(c): return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def art(n, path):
    """The printed artwork: colour, and a mask of where there is ink, found by contrast with the bare dial."""
    img = bpy.data.images.load(path, check_existing=True)
    img.reload()
    w, h = img.size
    row = int(h * (.5 + 2.4 / (2 * R))) * w * 4                     # a line through the empty middle of the dial
    px = np.array(img.pixels[row + w: row + 3 * w]).reshape(-1, 4)  # its central half
    base = _lin(np.median(px[:, :3], axis=0))
    col = n.add('ShaderNodeTexImage', {'Vector': n.add('ShaderNodeUVMap')}, image=img, interpolation='Cubic', extension='EXTEND')
    rgb = n.add('ShaderNodeSeparateColor', {0: col})
    sep = rgb.node.outputs
    # red ink and gold ink are both short of blue; cream and red inks are both rich in red
    light = base[1] > .18
    ink = n.step(sep[2], base[2] * .28, base[2] * .55, 1., 0.) if light else n.step(sep[0], base[0] + .10, base[0] + .32)
    return col, ink, tuple(float(x) for x in base), light


INK = .009  # pad-printed ink stands about this proud


def sector(name, path, k, zone=''):
    """Silvered brass in three finishes: frosted centre, circular-grained chapter ring, turned seconds dial."""
    n = Nodes(name)
    co, r, d = n.polar()
    col, ink, base, light = art(n, path)
    bare = n.math('SUBTRACT', 1., ink)
    if not zone:             # brushed-in silver powder: crystals of a few hundredths, two fields that never line up, so no weave shows
        turned = n.add('ShaderNodeMapping', {'Vector': co, 'Rotation': (0, 0, .65)})
        grain = n.add('ShaderNodeTexVoronoi', {'Vector': turned, 'Scale': 27})
        fine = n.detail(.04)
        h = n.mul(n.plus(n.mul(grain, .0040), n.mul(n.noise(co, 45.3, 2, .6), .0028)), fine)
        glint = n.step(n.noise(turned, 31, 1), .5, .75, 0., .09)         # a few crystals lie flat and flash
        metal, rough, an = .88, n.math('SUBTRACT', n.lerp(fine, .46, .40), glint), 0
    elif zone == '_ring':    # finite scratches lying round the circle
        g = n.noise(n.with_r(d, 7, r, 70), 1, 3, .65)
        h = n.plus(n.mul(g, .0016), n.mul(n.noise(n.with_r(d, 1.5, r, 9), 1, 1), .0012))
        metal, rough, an = .85, n.step(g, .3, .7, .25, .40), .75
    else:                    # azurage: V cuts at 0.048 mm pitch, no two quite the same depth
        t, fine = n.math('DIVIDE', r, .048 * k), n.detail(.048 * k)
        cut = n.add('ShaderNodeTexWhiteNoise', {'W': n.math('FLOOR', t)}, noise_dimensions='1D')
        h = n.mul(n.mul(n.math('PINGPONG', t, .5), n.lerp(cut, .0040, .0056)), fine)
        h = n.plus(h, n.mul(n.noise(n.with_r(d, 3, r, 40), 1, 2), .0010))
        # shallower under the figures and none under the track: that band is left smooth to be printed on
        h = n.mul(h, n.mul(n.step(r, 1.85 * k, 2.05 * k, 1., .45), n.step(r, 3.12 * k, 3.24 * k, 1., 0.)))
        metal, rough, an = .85, n.lerp(fine, .34, .24), n.lerp(fine, .8, .6)
    silver = n.mix(1., col, tuple([.86 if light else 2.2] * 3), 'MULTIPLY')  # metal shows only what it reflects: give it back some light
    n.set(Base_Color=n.mix(ink, silver, col), Metallic=n.mul(bare, metal), Roughness=n.lerp(ink, rough, .38),
          Normal=n.bump(n.plus(n.mul(bare, h), n.raised(ink))))
    if zone:                 # the highlight spreads across the grooves, so the tangent is radial
        n.set(Anisotropic=n.mul(bare, an), Anisotropic_Rotation=.25, Tangent=n.add('ShaderNodeTangent', direction_type='RADIAL', axis='Z'))
    return n.m


def lacquer(name, path, k):
    """Ivory lacquer: a soft base under a polished clear coat whose orange peel shows only in reflections."""
    n = Nodes(name)
    co, r, d = n.polar()
    col, ink, base, light = art(n, path)
    ivory = n.mix(1., col, (1.04, .985, .87), 'MULTIPLY') if base[2] > .6 * base[0] and light else col   # many coats of ivory: warmer than the pigment
    n.set(Base_Color=n.mix(ink, ivory, col), Roughness=.5, Specular_IOR_Level=n.lerp(ink, .5, .25), Coat_Weight=n.mul(n.math('SUBTRACT', 1., ink), .85), Coat_Roughness=.06, Coat_IOR=1.5,
          Subsurface_Weight=.12, Subsurface_Radius=(.9, .7, .45), Subsurface_Scale=.25,
          Normal=n.bump(n.raised(ink)), Coat_Normal=n.bump(n.plus(n.peel(co), n.raised(ink))))
    return n.m


def sunray(name, path, k):
    """Brass brushed from the centre outwards, dyed, darkened to the edge and lacquered flat."""
    n = Nodes(name)
    co, r, d = n.polar()
    col, ink, base, light = art(n, path)
    ink = n.mul(ink, n.step(r, 1.2 * k, 1.6 * k))        # the artwork glows at the very centre: that is not ink
    bare = n.math('SUBTRACT', 1., ink)
    # Scratches of three widths. They live only in the slope round the circle and in the roughness, so a ray lights up when the
    # light finds it and goes dark again. Heights grow with the radius because a scratch of one angle does too.
    a, b, c = (n.noise(n.with_r(d, s, r, z), 1, 2, .6) for s, z in ((110, .15), (330, .4), (950, 1.1)))
    h = n.mul(n.mul(r, .1), n.plus(n.plus(n.mul(a, .0015), n.mul(b, .0012)), n.mul(n.mul(c, .0004), n.detail(.02))))
    tone = n.mul(n.step(r, 5 * k, 16.2 * k, 1., .5), n.step(a, .3, .7, .95, 1.05))
    gain = min(1, .024 / float(np.dot(base, (.21, .72, .07))))           # a lighter dye needs less help to show as metal
    dye = n.mix(1., n.mix(1., col, (2.4 * gain, 2.3 * gain, 2.1 * gain), 'MULTIPLY'), n.grey(tone), 'MULTIPLY')
    n.set(Base_Color=n.mix(ink, dye, col), Metallic=bare, Roughness=n.lerp(ink, n.step(b, .3, .7, .29, .43), .4),
          Anisotropic=n.mul(bare, .85), Tangent=n.add('ShaderNodeTangent', direction_type='RADIAL', axis='Z'),
          Normal=n.bump(n.plus(n.mul(bare, h), n.raised(ink))),
          Coat_Weight=n.mul(bare, .45), Coat_Roughness=.12, Coat_Normal=n.bump(n.plus(n.peel(co), n.raised(ink))))
    return n.m


def grained(name, path, k):
    """Matt, sprayed and blasted: a tooth of a few hundredths of a millimetre that eats the light."""
    n = Nodes(name)
    co, r, d = n.polar()
    col, ink, base, light = art(n, path)
    bare = n.math('SUBTRACT', 1., ink)
    g = n.noise(co, 21, 4, .65)
    shade = n.grey(n.step(g, .32, .66, .62, 1.18))       # pigment sits thinner on the peaks
    n.set(Base_Color=n.mix(ink, n.mix(1., col, shade, 'MULTIPLY'), col), Roughness=n.lerp(ink, .58, .5), Specular_IOR_Level=.3,
          Normal=n.bump(n.plus(n.mul(n.mul(bare, g), .013), n.raised(ink))))
    return n.m


def lume_material(film=True):
    """Luminous compound: a cream of fine crystals in resin, faintly translucent, with the soft sheen of a cast surface."""
    m = bpy.data.materials.get('dial_lume')
    if m: return m
    n = Nodes('dial_lume')
    co = n.add('ShaderNodeTexCoord', out=3)
    tint = n.mix(n.step(n.noise(co, 9, 2), .3, .7), (.785, .875, .635), (.81, .90, .66))   # hands.py recolours this node
    n.set(Base_Color=(.80, .89, .65), Roughness=.45, Specular_IOR_Level=.5)
    if film:
        n.set(Base_Color=tint, Normal=n.bump(n.mul(n.noise(co, 44, 2, .6), n.mul(n.detail(.03), .004))),
              Subsurface_Weight=.45, Subsurface_Radius=(.8, .9, .5), Subsurface_Scale=.3)
    return n.m


def plain(name, path, relief=None, **k):
    """The same dial for the browser: only what a GLB can carry. `relief` holds roughness in G and metalness in B."""
    n = Nodes(name)
    tex = lambda p, **o: n.add('ShaderNodeTexImage', {'Vector': n.add('ShaderNodeUVMap')}, image=bpy.data.images.load(p, check_existing=True), **o)
    n.set(Base_Color=tex(path), **k)
    if relief:
        im = tex(relief)
        im.node.image.colorspace_settings.name = 'Non-Color'
        rgb = n.add('ShaderNodeSeparateColor', {0: im}).node.outputs
        n.set(Roughness=rgb[1], Metallic=rgb[2])
    return n.m


# ------------------------------------------------------------------ the body

def dial_uv(o, k, c=(0, 0)):
    uv = o.data.uv_layers.active.data
    for l in o.data.loops:
        v = o.data.vertices[l.vertex_index].co
        uv[l.index].uv = ((v.x + c[0]) / (2 * R * k) + .5, (v.y + c[1]) / (2 * R * k) + .5)


def body(name, top, mats, parent, segs, k, well=False):
    """A brass blank 0.4 mm thick. `top` holds the runs of the face from the centre hole out: [(points, material)]."""
    r0, z0 = top[0][0][0]
    r1, z1 = top[-1][0][-1]
    b = .05
    h = .02                                              # the hole is silvered or lacquered with the face; the outer edge stays bare brass
    runs = [([(r0 - h, 0), (r0 - h, z0 - h), (r0 - h * .7, z0 - h * .3), (r0, z0)], 0)] + top
    runs += [([(r1, z1), (r1 + b * .7, z1 - b * .3), (r1 + b, z1 - b), (r1 + b, 0), (r0 - h, 0)], len(mats))]
    bm = C.lathe([([(r * k, z * k) for r, z in p], m) for p, m in runs], segs)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = C.obj(name, bm, [*mats, 'brass'], parent)
    if well:
        cut = C.obj('cut', C.extrude(C.circle((LIP + .07) * k, segs // 2, (SUB[0] * k, SUB[1] * k)), -1, 1), ['brass'])
        C.boolean(o, cut)
    C.finish(o, 30)
    dial_uv(o, k)
    return o


def seconds_well(name, mat, frost, parent, segs, k):
    """Floor, and the rim cut round it: a narrow polished chamfer, then an upright silvered wall that ends in a dark seam.
    Separate objects with their origin at six, because the turning is about that point."""
    at = (SUB[0] * k, SUB[1] * k, 0)
    zf, seam = TOP - SINK, FLOOR + .055
    bm = C.lathe([([(.20 * k, 0), (.20 * k, (zf - .02) * k), (.22 * k, zf * k), ((FLOOR + .01) * k, zf * k), ((FLOOR + .025) * k, (zf - .015) * k),
                    ((FLOOR + .025) * k, (zf - .08) * k), (LIP * k, (zf - .08) * k)], 0)], segs // 2)
    if max(bm.faces, key=lambda f: f.calc_area()).normal.z < 0: bmesh.ops.reverse_faces(bm, faces=bm.faces)
    floor = C.finish(C.obj(name + '_seconds', bm, [mat], parent, at), 30)
    dial_uv(floor, k, at)
    c = .11                                              # the chamfer, at 45 degrees
    top = C.fillet([(LIP + .06, TOP - .06), (LIP + .055, TOP + .006), (LIP, TOP + .006), (LIP - c, TOP + .006 - c), (seam + .012, zf + .1)],
                   [0, .012, .015, .015, 0], 3)
    i = next(i for i, p in enumerate(top) if p[1] < TOP + .006 - c)
    bm = C.lathe([([(r * k, z * k) for r, z in run], m) for run, m in ((top[:i + 1], 0), (top[i:] + [(seam, zf - .05)], 1))], segs // 2)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if sum(f.normal.z for f in bm.faces) < 0: bmesh.ops.reverse_faces(bm, faces=bm.faces)
    if 'dial_rim' not in bpy.data.materials:             # cut silver: brighter than steel, and not quite a mirror
        Nodes('dial_rim').set(Base_Color=(.86, .86, .85), Metallic=1., Roughness=.13)
    rim = C.finish(C.obj(name + '_well', bm, ['dial_rim', frost], parent, at), 25)
    dial_uv(rim, k, at)


# ------------------------------------------------------------------ applied parts

def baton(bm, a, r0, r1, w0, w1, top, wall, land, end, z, k, off=0., strips=1, mi=0):
    """A faceted bar from radius r0 to r1 at angle a: upright walls, two long facets, two end facets and a `land` on top.
    The facets are cut in `strips` that together turn a few degrees: a dead flat mirror this small shows one dead flat tone."""
    ca, sa = math.cos(a), math.sin(a)
    put = lambda x, y, h: bm.verts.new(((x * ca - (y + off) * sa) * k, (x * sa + (y + off) * ca) * k, (z + h) * k))
    uv = bm.loops.layers.uv.verify()

    def rect(t):
        e, a0, a1 = end * t, w0 + (land - w0) * t, w1 + (land - w1) * t
        h = wall + (top - wall) * (t + .14 * t * (1 - t))
        return [put(x, y, h) for x, y in ((r0 + e, -a0 / 2), (r1 - e, -a1 / 2), (r1 - e, a1 / 2), (r0 + e, a0 / 2))]
    R = [[put(x, y, 0) for x, y in ((r0, -w0 / 2), (r1, -w1 / 2), (r1, w1 / 2), (r0, w0 / 2))]] + [rect(i / strips) for i in range(strips + 1)]
    bm.faces.new(R[0][::-1])
    for A, B in zip(R, R[1:]):
        for i in range(4): bm.faces.new([A[i], A[(i + 1) % 4], B[(i + 1) % 4], B[i]])
    f = bm.faces.new(R[-1])
    f.material_index = mi
    for l, (u, v) in zip(f.loops, ((0, 0), (r1 - r0, 0), (r1 - r0, land), (0, land))): l[uv].uv = (u * k / 10 + a, v * k / 10)


def table_steel(metal, film):
    """Steel or gold brushed along the bar. The light spreads across the brushing, so the tangent is turned to lie across it."""
    name = 'index_' + metal.split('_')[0]
    if name in bpy.data.materials: return name
    n = Nodes(name)
    n.set(Base_Color=tuple(C.mat(metal).node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value)[:3], Metallic=1., Roughness=.34)
    if film:
        co = n.add('ShaderNodeMapping', {'Vector': n.add('ShaderNodeUVMap'), 'Scale': (6, 420, 1)})
        g = n.noise(co, 1, 3, .6)
        n.set(Roughness=n.step(g, .3, .7, .27, .42), Normal=n.bump(n.mul(g, .0012)),
              Anisotropic=.75, Anisotropic_Rotation=.25, Tangent=n.add('ShaderNodeTangent', direction_type='UV_MAP'))
    return name


def batons(name, bars, metal, parent, z, k, film, bevel, brushed):
    """All bars in one mesh, with real bevels, standing on small feet so that a dark line runs under them."""
    bm, fm = bmesh.new(), bmesh.new()
    for a, r0, r1, w0, w1, top, wall, land, end, off in bars:
        baton(bm, a, r0, r1, w0, w1, top, wall, land, end, z + GAP, k, off, 3 if film else 2, int(brushed))
        baton(fm, a, r0 + .04, r1 - .04, w0 - .08, w1 - .08, GAP + .02, GAP + .01, .1, .01, z - .005, k, off)
    for b in (bm, fm): bmesh.ops.recalc_face_normals(b, faces=b.faces)
    o = C.finish(C.obj(name, bm, [metal, table_steel(metal, film)] if brushed else [metal], parent), 30, bevel=bevel * k, segments=3 if film else 1)
    return C.join(name, [o, C.obj('feet', fm, ['dark'], parent)])


def corners(pts, rc, n):
    """A convex outline as corner centres with their arcs, so that insetting is only a change of radius."""
    out, m = [], len(pts)
    P = [Vector(p) for p in pts]
    nrm = [Vector(((P[(i + 1) % m] - P[i]).y, -(P[(i + 1) % m] - P[i]).x)).normalized() for i in range(m)]
    for i in range(m):
        a, b = nrm[i - 1], nrm[i]
        c = P[i] - (a + b) * rc / (1 + a.dot(b))
        t0 = math.atan2(a.y, a.x)
        dt = (math.atan2(b.y, b.x) - t0) % C.TAU
        out += [(c, t0 + dt * j / n) for j in range(n + 1)]
    return out


def depth_in(P, Q):
    """How deep the points P lie inside the closed outline Q: the harmonic mean of the distance to the wall in every direction.
    Unlike the plain distance it has no creases along the middle, just as a drop of thick paint has none."""
    a = Q[None] - P[:, None]
    b = np.roll(a, -1, 1)
    e = (b - a) / np.linalg.norm(b - a, axis=2, keepdims=True)
    d = a[..., 0] * e[..., 1] - a[..., 1] * e[..., 0]
    return 1 / (((b * e).sum(2) / np.linalg.norm(b, axis=2) - (a * e).sum(2) / np.linalg.norm(a, axis=2)) / d).sum(1)


def plot(bm, arcs, rc, a, z, k, film):
    """One luminous plot: a polished frame whose top falls outwards, and a cushion of lume that swells above its inner lip."""
    ca, sa = math.cos(a), math.sin(a)
    H, W = .33, .22                                      # height of the inner lip, width of the frame

    def ring(pts, h):
        return [bm.verts.new((((x + 12.4) * ca - y * sa) * k, ((x + 12.4) * sa + y * ca) * k, (z + g) * k)) for (x, y), g in zip(pts, np.broadcast_to(h, len(pts)))]

    def skin(rings, mi):
        for A, B in zip(rings, rings[1:]):
            for i in range(len(A)):
                j = (i + 1) % len(A)
                f = bm.faces.new([A[i], A[j], B[j], B[i]])
                f.material_index, f.smooth = mi, True
    outline = lambda d: np.array([c + Vector((math.cos(t), math.sin(t))) * (rc - d) for c, t in arcs])
    # undercut foot (a dark line on the dial), wall, a top that slopes 17 degrees outwards, rounded lip, inner wall
    prof = C.fillet([(.045, 0), (.045, .02), (0, .045), (0, H - .085), (.05, H - .045), (W - .035, H), (W, H - .035), (W, H - .16)],
                    [0, .01, .012, .03, .025, .03, .03, 0], 3 if film else 1)
    skin([ring(outline(d), h) for d, h in prof], 0)

    q, step = outline(W - .004), .18 if film else .6     # the outline again, with points along its straight sides
    Q = np.concatenate([p + (r - p) * (np.arange(m) / m)[:, None] for p, r in zip(q, np.roll(q, -1, 0))
                        for m in [max(1, round(np.linalg.norm(r - p) / step))]])
    mid, n = Q.mean(0) if len(arcs) % 4 else np.zeros(2), 10 if film else 4
    top = float(depth_in(mid[None], Q)[0])
    dome = [ring(Q, H - .085)]
    for i in range(1, n):
        P = mid + (Q - mid) * (1 - (i / n) ** 1.6)
        t = np.clip(depth_in(P, Q) / top, 0, 1)
        dome.append(ring(P, H - .085 + (PROUD['diver'] - H + .085) * (1 - (1 - t) ** 2.4)))
    skin(dome, 1)
    tip = ring(mid[None], PROUD['diver'])[0]
    for i in range(len(Q)):
        f = bm.faces.new([dome[-1][i], dome[-1][(i + 1) % len(Q)], tip])
        f.material_index, f.smooth = 1, True


def plots(name, parent, z, k, film):
    bm = bmesh.new()
    n = 8 if film else 3
    dot = [(Vector((0, 0)), C.TAU * i / (n * 6)) for i in range(n * 6)]
    bar, tri = [(-1.6, -.74), (1.6, -.74), (1.6, .74), (-1.6, .74)], [(-1.75, 0), (1.42, -1.72), (1.42, 1.72)]
    for h in range(12):
        a = C.TAU * (.25 - h / 12)
        if h == 0: plot(bm, corners(tri, .32, n), .32, a, z, k, film)
        elif h % 3 == 0: plot(bm, corners(bar, .30, n), .30, a, z, k, film)
        else: plot(bm, dot, 1.12, a, z, k, film)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    lume_material(film)
    return C.finish(C.obj(name, bm, ['steel_polished', 'dial_lume'], parent), 35)


# ------------------------------------------------------------------ assembly

def build(spec, ctx):
    k, film, style = spec['diameter'] / 39, ctx.lod == 'film', spec['dial']['style']
    prefix = getattr(ctx, 'dial_art', None) or os.path.join(C.TEX, spec['id'])
    if spec.get('variant') and os.path.exists(f"{prefix}-{spec['variant']}-dial.png"): prefix += '-' + spec['variant']
    path, name = prefix + '-dial.png', 'dial_' + os.path.basename(prefix)
    for m in [m for m in bpy.data.materials if m.name.startswith(name)]: m.name = 'old'   # always rebuilt from the current artwork
    T, edge, segs = TOP, R - .05, ctx.segs
    h0 = HOLE + .02
    if not film:
        rel = prefix + '-relief.png'
        face = lambda suffix='': plain(name + suffix, path, rel if os.path.exists(rel) else None, **dict(
            classic=dict(Roughness=.4, Coat_Weight=1., Coat_Roughness=.07), diver=dict(Metallic=.6, Roughness=.36, Coat_Weight=.45, Coat_Roughness=.12)).get(style, dict(Roughness=.6))).name
    else:
        make = dict(sector=sector, classic=lacquer, diver=sunray, gmt=grained)[style]
        face = lambda suffix='': make(name + suffix, path, k, *([suffix] if style == 'sector' else [])).name
    if style == 'sector':
        mats = [face(), face('_ring')]
        a, b = RING
        top = [([(h0, T), (a, T)], 0), ([(a, T), (a + .03, T - .03), (b - .03, T - .03), (b, T)], 1), ([(b, T), (edge, T)], 0)]
        dial = body('dial', top, mats, ctx.root, segs, k, well=True)
        seconds_well('dial', face('_seconds'), mats[0], dial, segs, k)
    elif style == 'classic':     # the lacquer rolls off towards the edge
        roll = [(14.3 + (edge - 14.3) * i / 8, T - .13 * (i / 8) ** 2.2) for i in range(9)]
        dial = body('dial', [([(h0, T), *roll], 0)], [face()], ctx.root, segs, k)
    else:
        dial = body('dial', [([(h0, T), (edge, T)], 0)], [face()], ctx.root, segs, k)

    if style == 'diver':
        return dict(dial=dial, indexes=plots('indexes', ctx.root, T, k, film))
    bars, top = [], PROUD[style] - GAP
    for h in range(12):
        a, half = C.TAU * (.25 - h / 12), 1.5 if h % 3 == 0 else 1.22
        lo, hi = 12.6 - half, 12.6 + half
        if style == 'sector' and h % 2:
            bars.append((a, 11.95, 14.12, .52, .52, top, .13, .045, .34, 0))
        elif style == 'classic' and h:
            bars.append((a, lo, hi, .36, .48, top, .11, .045, .30, 0))
        elif style == 'gmt':
            bars += [(a, lo, hi, *(2 * [.60 if h == 0 else .68]), top, .10, .26 if h == 0 else .30, .20, o) for o in ((-.52, .52) if h == 0 else (0,))]
    z = T - .03 if style == 'sector' else T              # the Codice's batons stand on the recessed ring
    return dict(dial=dial, indexes=batons('indexes', bars, METAL[spec['applied']], ctx.root, z, k, film, .03 if style == 'gmt' else .022, style == 'gmt'))
