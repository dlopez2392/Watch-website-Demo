"""The calibre's hand finishes: perlage, Geneva stripes, anglage, sunray, circular grain, ruby, blued steel.

All patterns read OBJECT coordinates in millimetres (the parts carry the scale k), so stripes run on from bridge to bridge
and wheels keep their grain while they turn. Brushing is an anisotropic lobe spread ACROSS the scratches."""
import bpy, math, os
from . import common

GILT, SILVER, STEEL = (.86, .60, .26), (.80, .70, .54), (.60, .60, .62)
STRIPE_W, STRIPE_DIR = 2.2, math.radians(75)   # stripes cross the seam between the two bridges at a right angle
SPOT_R, SPOT_P, SPOT_Q = .56, .68, .60         # perlage: spot radius, pitch along a row, pitch between rows
LAP_R = 3.4                                    # radius of the lap that draws the Geneva stripes
ENGRAVING_SPAN = 32.6                          # the engraving is drawn on a square this wide, read from the back


class X:
    """A float socket with arithmetic, so that shaders read like formulas."""
    def __init__(s, nt, sock): s.nt, s.s = nt, sock

    def op(s, name, *a, clamp=False):
        n = s.nt.nodes.new('ShaderNodeMath'); n.operation, n.use_clamp = name, clamp
        for i, v in enumerate((s, *a)):
            if isinstance(v, X): s.nt.links.new(v.s, n.inputs[i])
            else: n.inputs[i].default_value = v
        return X(s.nt, n.outputs[0])
    def __add__(s, o): return s.op('ADD', o)
    def __sub__(s, o): return s.op('SUBTRACT', o)
    def __mul__(s, o): return s.op('MULTIPLY', o)
    def __truediv__(s, o): return s.op('DIVIDE', o)
    __radd__, __rmul__ = __add__, __mul__
    def __rsub__(s, o): return (s * -1) + o
    def __lt__(s, o): return s.op('LESS_THAN', o)
    def floor(s): return s.op('FLOOR')
    def sqrt(s): return s.op('SQRT')
    def mod(s, o): return s.op('FLOORED_MODULO', o)
    def abs(s): return s.op('ABSOLUTE')
    def pick(s, a, b): return b + s * (a - b)          # s is 0 or 1: a where 1


class Sh:
    """One Principled material under construction."""
    def __init__(s, name, color, rough, metal=1, aniso=0):
        s.m = bpy.data.materials.new(name); s.m.use_nodes = True
        s.nt = s.m.node_tree; s.N, s.L = s.nt.nodes, s.nt.links
        s.p = next(n for n in s.N if n.type == 'BSDF_PRINCIPLED')
        s.set('Base Color', (*color, 1)); s.set('Roughness', rough); s.set('Metallic', metal); s.set('Anisotropic', aniso)
        s.color = color
        s.m.diffuse_color = (*color, 1)

    def set(s, k, v):
        if isinstance(v, X): s.L.new(v.s, s.p.inputs[k])
        elif hasattr(v, 'is_output'): s.L.new(v, s.p.inputs[k])
        else: s.p.inputs[k].default_value = v

    def split(s, vec):
        n = s.N.new('ShaderNodeSeparateXYZ'); s.L.new(vec, n.inputs[0])
        return [X(s.nt, o) for o in n.outputs]

    def xyz(s): return s.split(s.N.new('ShaderNodeTexCoord').outputs['Object'])

    def uv(s): return s.split(s.N.new('ShaderNodeUVMap').outputs[0])

    def vec(s, x, y, z=0.0):
        n = s.N.new('ShaderNodeCombineXYZ')
        for i, v in enumerate((x, y, z)):
            if isinstance(v, X): s.L.new(v.s, n.inputs[i])
            else: n.inputs[i].default_value = v
        return n.outputs[0]

    def noise(s, vec, detail=3, scale=1.0, white=False):
        """Noise centred on zero."""
        n = s.N.new('ShaderNodeTexWhiteNoise' if white else 'ShaderNodeTexNoise')
        s.L.new(vec, n.inputs['Vector'])
        if not white: n.inputs['Detail'].default_value, n.inputs['Scale'].default_value = detail, scale
        return X(s.nt, n.outputs['Value' if white else 0]) - .5

    def world(s, vec):
        n = s.N.new('ShaderNodeVectorTransform'); n.vector_type, n.convert_from, n.convert_to = 'VECTOR', 'OBJECT', 'WORLD'
        s.L.new(vec, n.inputs[0])
        return n.outputs[0]

    def vm(s, op, a, b=None):
        n = s.N.new('ShaderNodeVectorMath'); n.operation = op
        s.L.new(a, n.inputs[0])
        if b is not None: s.L.new(b, n.inputs[1])
        return n.outputs[0]

    def tilt(s, vec):
        """Lean the normal by a small object-space vector: how a shallow cut catches the light."""
        g = s.N.new('ShaderNodeNewGeometry').outputs['Normal']
        s.set('Normal', s.vm('NORMALIZE', s.vm('ADD', g, s.world(vec))))

    def far(s, near, far):
        """0 close by, 1 from afar: marks too fine for the picture are eased out instead of turning to a coarse pattern."""
        n = s.N.new('ShaderNodeMapRange'); n.interpolation_type = 'SMOOTHSTEP'
        s.L.new(s.N.new('ShaderNodeCameraData').outputs['View Distance'], n.inputs[0])
        n.inputs[1].default_value, n.inputs[2].default_value = near, far
        return X(s.nt, n.outputs[0])

    def haze(s, rough, weight):
        """A second, broader lobe under the polish. A real mirror finish always scatters a little, and that is what
        keeps a bevel alive when it faces a dark room."""
        q = s.N.new('ShaderNodeBsdfPrincipled')
        for i in s.p.inputs:
            j = q.inputs[i.identifier] if i.identifier in q.inputs else None
            if i.links: s.L.new(i.links[0].from_socket, q.inputs[i.name])
            elif j is not None and hasattr(i, 'default_value'): j.default_value = i.default_value
        q.inputs['Roughness'].default_value = rough
        mix = s.N.new('ShaderNodeMixShader'); mix.inputs[0].default_value = weight
        s.L.new(s.p.outputs[0], mix.inputs[1]); s.L.new(q.outputs[0], mix.inputs[2])
        s.L.new(mix.outputs[0], next(n for n in s.N if n.type == 'OUTPUT_MATERIAL').inputs[0])

    def shade(s, k, base=None):
        """Multiply the base colour by k."""
        n = s.N.new('ShaderNodeVectorMath'); n.operation = 'SCALE'
        if base is None: n.inputs[0].default_value = s.color
        else: s.L.new(base, n.inputs[0])
        s.L.new(k.s, n.inputs['Scale']); s.set('Base Color', n.outputs[0])
        return n.outputs[0]


def plate():
    s = Sh('plate', (.85, .70, .46), .27)
    X0, Y0, z = s.xyz()
    # a smaller peg for the floors of the pockets; the rows wander, because a hand moves the plate under the drill
    k = 1 + ((z < -1.3) * (z.op('GREATER_THAN', -1.7))) * .35
    v = s.vec(X0 * .33, Y0 * .33, .5)
    x = X0 * k + s.noise(v, 1) * .5
    y = Y0 * k + s.noise(v, 1, 1.23) * .5
    # Spots are struck row after row, each over the last: the visible one is the highest row, then the furthest along it.
    top = ((y + SPOT_R) / SPOT_Q).floor()
    def row(j):
        dy = y - j * SPOT_Q - s.noise(s.vec(j, 7.3), white=True) * .06
        w = (SPOT_R ** 2 - dy * dy).op('MAXIMUM', 0).sqrt()
        off = j.mod(2) * (SPOT_P / 2) + s.noise(s.vec(j, 3.1), white=True) * .12
        i = ((x + w - off) / SPOT_P).floor()
        dx = x - off - i * SPOT_P
        return dx, dy, i, j, dx < w
    a, b, c = row(top), row(top - 1), row(top - 2)
    dx, dy, i, j = (a[4].pick(a[n], b[4].pick(b[n], c[n])) for n in range(4))
    r = (dx * dx + dy * dy).sqrt() + 1e-4
    ux, uy = dx / r, dy / r
    rnd, rnd2 = s.noise(s.vec(i, j, 1.7), white=True), s.noise(s.vec(i, j, 9.2), white=True)
    close = 1 - s.far(45, 320) * .7
    s.set('Anisotropic', .30 + close * .38)
    s.set('Tangent', s.world(s.vec(ux, uy)))                       # scratches run round, so the lobe spreads along the radius
    rings = s.noise(s.vec(r * 60, rnd * 90, 0.0), 3)
    lip = ((r / SPOT_R).op('POWER', 24)) * .04                     # the abrasive digs in at its rim
    lean = rings * close * .15 - lip * close
    s.tilt(s.vec(ux * lean + rnd * close * .035, uy * lean - rnd2 * close * .035))
    s.set('Roughness', .32 + rnd2 * .08 + (1 - close) * .10)
    s.shade(1.0 + (rings * .14 + rnd * .08 - lip) * close)
    return s.m


def bridge(name='bridge', watch=None):
    s = Sh(name, SILVER, .25, aniso=.78)
    x, y, _ = s.xyz()
    c, d = math.cos(STRIPE_DIR), math.sin(STRIPE_DIR)
    along, across = x * c + y * d, y * c - x * d
    n = across / STRIPE_W + s.noise(s.vec(along * .5, across * .05), 1) * .02      # no rule guided the edge of a stripe
    k = n.floor(); f = n - k - .5
    side = 1 - k.mod(2) * 2
    lift = 1 - k.mod(2)
    # The lap spins as it is pushed along, so its marks are arcs across the stripe, bowed the other way on the way back.
    q = f * STRIPE_W
    bow = (LAP_R ** 2 - q * q).sqrt()
    front = along + side * bow
    gy = side * -1 * q / bow                                        # the direction in which the arcs follow one another
    ga = (gy * gy + 1).op('POWER', -.5); gc = gy * ga
    fine = 1 - s.far(110, 400) * .5
    grain = s.noise(s.vec(front * 34, across * .35, k * 5.1), 4)
    deep = s.noise(s.vec(front * 7, across * .2, k * 3.3), 2)
    ridge = ((f.abs() * 2).op('POWER', 34)) * .10                  # the burr where two stripes meet
    lean = side * .085 + f * .05 - f * 2 * ridge                    # the lap is held a little tilted: this is what flips
    mark = (grain * .10 + deep * .05) * fine
    la, lc = mark * ga, lean + mark * gc
    s.set('Tangent', s.world(s.vec(ga * c - gc * d, ga * d + gc * c)))
    s.set('Roughness', .225 + lift * .05 + grain * .08)
    col = s.shade((.95 + lift * .05) * (1 + (grain * .13 + deep * .07) * fine) - ridge)
    tilt = s.vec(la * c - lc * d, la * d + lc * c)
    if not watch:
        s.tilt(tilt)
        return s.m
    # the engraving: cut walls lean the normal, dark blue lacquer lies in the bottom
    im = s.N.new('ShaderNodeTexImage')
    im.image = bpy.data.images.load(engraving_image(watch), check_existing=True)
    im.extension, im.interpolation = 'CLIP', 'Cubic'
    s.L.new(s.vec(.5 - x / ENGRAVING_SPAN, y / ENGRAVING_SPAN + .5), im.inputs[0])
    cut = X(s.nt, im.outputs['Alpha'])
    mix = s.N.new('ShaderNodeMix'); mix.data_type = 'RGBA'
    A, B = [i for i in mix.inputs if i.type == 'RGBA']
    s.L.new(cut.s, mix.inputs[0]); s.L.new(col, A); B.default_value = (.006, .010, .035, 1)
    s.set('Base Color', next(o for o in mix.outputs if o.type == 'RGBA'))
    s.set('Metallic', 1 - cut)
    s.tilt(tilt)
    bp = s.N.new('ShaderNodeBump'); bp.invert = True
    bp.inputs['Strength'].default_value, bp.inputs['Distance'].default_value = .9, .05
    s.L.new(cut.s, bp.inputs['Height'])
    s.L.new(s.p.inputs['Normal'].links[0].from_socket, bp.inputs['Normal']); s.set('Normal', bp.outputs[0])
    return s.m


def engraving_image(watch, size=4096):
    """The train bridge's lettering with this watch's calibre and jewel count, drawn once into pipeline/tex as it is read
    through the caseback. The layout is engravingTexture's in src/model/textures.ts."""
    path = os.path.join(common.TEX, f'engraving-{watch}.png')
    if os.path.exists(path): return path
    from PIL import Image, ImageDraw, ImageFont
    cal = dict(common.watches()[watch].get('specs', [])).get('Calibre', 'V.31, 19 jewels').split(',')
    mm, img = size / ENGRAVING_SPAN, Image.new('L', (size, size), 0)
    def line(text, r, at, cap, weight, track):
        f = ImageFont.truetype(os.path.join(common.ROOT, 'fonts', f'Ysabeau-{weight}.ttf'), 400)
        box = f.getbbox('H'); px = cap * mm / (box[3] - box[1])       # cap height in pixels
        wide = lambda t: f.getlength(t, features=['lnum'])            # lining figures; pairs keep the font's own kerning
        x = [0]
        for a_, b_ in zip(text, text[1:]): x.append(x[-1] + wide(a_ + b_) - wide(b_) + track * 400)
        mid = (x[-1] + wide(text[-1])) / 2
        for ch, x0 in zip(text, x):
            th = at + (x0 + wide(ch) / 2 - mid) * px / (r * mm)
            tile = Image.new('L', (900, 900), 0)
            ImageDraw.Draw(tile).text((450 - wide(ch) / 2, 450 - (box[1] + box[3]) / 2), ch, 255, f, features=['lnum'])
            n = round(900 * px)
            tile = tile.resize((n, n), Image.LANCZOS).rotate(math.degrees(th) + 90, Image.BICUBIC)
            at_ = (round(size / 2 + math.cos(th) * r * mm - n / 2), round(size / 2 - math.sin(th) * r * mm - n / 2))
            img.paste(255, at_, tile)
    a = math.radians(250)
    line('VALDARNO', 12.55, a - .2, .84, 500, .16)
    line('FIRENZE', 12.74, a + .36, .46, 600, .26)
    line(f'CAL. {cal[0]} · {cal[-1].split()[0]} RUBINI · N° 001', 10.85, a + .02, .42, 600, .19)
    out = Image.new('RGBA', (size, size), (16, 24, 47, 0)); out.putalpha(img); out.save(path, optimize=True)
    return path


def grained(name, color, rough, aniso=.7, depth=.10):
    """Straight grain along U, for flanks and undersides."""
    s = Sh(name, color, rough, aniso=aniso)
    u, v, _ = s.uv()
    g = s.noise(s.vec(u * 6, v * 420), 4)
    t = s.N.new('ShaderNodeTangent'); t.direction_type = 'UV_MAP'
    across = s.vm('CROSS_PRODUCT', s.N.new('ShaderNodeNewGeometry').outputs['Normal'], t.outputs[0])
    s.set('Tangent', across)
    n = s.N.new('ShaderNodeVectorMath'); n.operation = 'SCALE'
    s.L.new(across, n.inputs[0]); s.L.new((g * depth * 2).s, n.inputs['Scale'])
    s.set('Normal', s.vm('NORMALIZE', s.vm('ADD', s.N.new('ShaderNodeNewGeometry').outputs['Normal'], n.outputs[0])))
    s.set('Roughness', rough + g * .12)
    s.shade(1 + g * .22)
    return s.m


def turned(name, color, rough, aniso=.8, sun=False):
    """Grain about the object's own axis: circular (sun=False) or a sunray."""
    s = Sh(name, color, rough, aniso=aniso)
    x, y, _ = s.xyz()
    r = (x * x + y * y).sqrt() + 1e-4
    ux, uy = x / r, y / r
    if sun:
        g = s.noise(s.vec(ux * 46, uy * 46, r * .25), 4)
        s.set('Tangent', s.world(s.vec(uy * -1, ux)))
        s.tilt(s.vec(uy * g * -.20, ux * g * .20))
    else:
        g = s.noise(s.vec(r * 38, ux * .8, uy * .8), 4)
        s.set('Tangent', s.world(s.vec(ux, uy)))
        s.tilt(s.vec(ux * g * .16, uy * g * .16))
    s.set('Roughness', rough + g * .10)
    s.shade(1 + g * .20)
    return s.m


def polished(name, color, rough=.05, wave=.012, haze=(.28, .35)):
    """Black polish: a mirror with the faint waviness of a hand on tin."""
    s = Sh(name, color, rough)
    x, y, z = s.xyz()
    v = s.vec(x * 1.7, y * 1.7, z * 1.7)
    s.tilt(s.vec(s.noise(v, 1) * wave * 2, s.noise(v, 1, 1.31) * wave * 2))
    if haze: s.haze(*haze)
    return s.m


def ruby():
    s = Sh('ruby', (.95, .30, .38), .012, metal=0)
    s.set('Transmission Weight', .93); s.set('IOR', 1.76)
    s.set('Coat Weight', .25); s.set('Coat Roughness', .01)
    # colour deepens with the path through the stone, so thin rims glow pink and the body is wine red
    va = s.N.new('ShaderNodeVolumeAbsorption')
    va.inputs['Color'].default_value, va.inputs['Density'].default_value = (.95, .04, .16, 1), 1.5
    out = next(n for n in s.N if n.type == 'OUTPUT_MATERIAL')
    s.L.new(va.outputs[0], out.inputs['Volume'])
    s.m.diffuse_color = (.6, .01, .07, 1)
    return s.m


def blued_screw():
    """Flame-blued, black-polished steel: cornflower, with violet where the heat ran a little further."""
    s = Sh('blued_screw', (.018, .060, .36), .065)
    x, y, z = s.xyz()
    n = s.noise(s.vec(x * 1.3, y * 1.3, z), 2)
    mix = s.N.new('ShaderNodeMix'); mix.data_type = 'RGBA'
    A, B = [i for i in mix.inputs if i.type == 'RGBA']
    A.default_value, B.default_value = (.014, .070, .40, 1), (.045, .030, .30, 1)
    s.L.new(((n * 2.4) + .45).op('ADD', 0, clamp=True).s, mix.inputs[0])
    s.set('Base Color', next(o for o in mix.outputs if o.type == 'RGBA'))
    s.set('Specular Tint', (.55, .70, 1, 1))
    return s.m


def engraving(watch):
    """A decal for the browser build; the film shader cuts the same lettering into 'bridge_<watch>' itself."""
    s = Sh('engraving_' + watch, (.02, .03, .10), .35, metal=.3)
    im = s.N.new('ShaderNodeTexImage')
    im.image = bpy.data.images.load(engraving_image(watch), check_existing=True)
    im.extension = 'CLIP'
    s.L.new(im.outputs[0], s.p.inputs['Base Color']); s.L.new(im.outputs['Alpha'], s.p.inputs['Alpha'])
    return s.m


FINISHES = {
    'plate': plate, 'bridge': bridge, 'ruby': ruby, 'blued_screw': blued_screw,
    'bridge_side': lambda: grained('bridge_side', (.76, .65, .48), .30),
    'bridge_bevel': lambda: polished('bridge_bevel', (.95, .87, .72), .075, .012, (.30, .45)),
    'chaton': lambda: polished('chaton', (.95, .70, .33), .09, .02),
    'brass': lambda: turned('brass', GILT, .24),
    'brass_polished': lambda: polished('brass_polished', (.90, .65, .30), .06),
    'gilt': lambda: turned('gilt', (.90, .66, .33), .20),
    'steel_sunray': lambda: turned('steel_sunray', STEEL, .23, .84, sun=True),
    'steel_grained': lambda: grained('steel_grained', (.64, .64, .66), .22, .75, .08),
    'steel_black': lambda: polished('steel_black', (.72, .72, .74), .05, .02, (.30, .40)),
    'blued_spring': lambda: polished('blued_spring', (.035, .11, .52), .16, haze=None),
    'blued_slot': lambda: polished('blued_slot', (.10, .15, .30), .30, .05, None),
}


def get(name):
    if name in FINISHES: return FINISHES[name]()
    kind, _, watch = name.partition('_')
    if watch in common.watches():                                  # the lettering differs from watch to watch
        if kind == 'bridge': return bridge(name, watch)
        if kind == 'engraving': return engraving(watch)
    return None
