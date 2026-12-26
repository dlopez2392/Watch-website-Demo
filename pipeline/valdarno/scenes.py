"""Every picture on the site. A scene builds itself once; `light(t)` then puts the sun at an hour, t = 0..1.

The sun is two things at once: a small hard lamp that throws the shadows, and a large soft patch of sky around it
that gives polished metal something to reflect. They travel together, left to right.
"""
import bpy, math
from mathutils import Vector
from . import common, stage, stones, assemble

rad = math.radians
TAU = 2 * math.pi


def lerp(a, b, k): return a + (b - a) * k
def mix(a, b, k): return tuple(lerp(x, y, k) for x, y in zip(a, b))


def feather(o, inner=.15):
    """Fades an area light towards its edges, so polished stone and sapphire never mirror a hard-edged card."""
    l = o.data; l.use_nodes = True
    N, L = l.node_tree.nodes, l.node_tree.links
    em = next(n for n in N if n.type == 'EMISSION')
    g, sub, ln, mr = N.new('ShaderNodeNewGeometry'), N.new('ShaderNodeVectorMath'), N.new('ShaderNodeVectorMath'), N.new('ShaderNodeMapRange')
    sub.operation, ln.operation, mr.interpolation_type = 'SUBTRACT', 'LENGTH', 'SMOOTHERSTEP'
    sub.inputs[1].default_value = (.5, .5, 0)
    mr.inputs['From Min'].default_value, mr.inputs['From Max'].default_value = inner, .5
    mr.inputs['To Min'].default_value, mr.inputs['To Max'].default_value = 2.2, 0
    L.new(g.outputs['Parametric'], sub.inputs[0]); L.new(sub.outputs[0], ln.inputs[0]); L.new(ln.outputs['Value'], mr.inputs[0]); L.new(mr.outputs[0], em.inputs['Strength'])
    return o


def only(light, objs, include):
    """Light linking: this lamp shines on (or spares) these objects and everything inside them."""
    c = bpy.data.collections.new('link')
    light.light_linking.receiver_collection = c
    for o in objs:
        for x in [o, *o.children_recursive]:
            c.objects.link(x)
    for m in c.collection_objects:
        m.light_linking.link_state = 'INCLUDE' if include else 'EXCLUDE'


class Sun:
    """`mirror` is how much of the sky patch the stone is allowed to reflect: polished marble would otherwise wash out."""
    def __init__(self, low=7, high=62, az=(172, 8), sun=5.0, sky=1.0, soft=.012, size=170, warm=(1, .66, .38), noon=(1, .93, .84), fill=.10, fill_c=(.42, .52, .66),
                 at=(0, 0, 0), window=None, card=.5, stone=None, mirror=1.0, dawn=.5, gloss=True, metal=.62, watch=None):
        self.__dict__.update(locals())
        # The hard sun falls on stone, leather and dial. On brushed steel it would burn to flat white, so the case gets a trace of it and
        # is lit by the sky patch, as a photographer would flag it; sapphire never shows the sun's own disc.
        shell = [p for n, p in (watch or {}).items() if n in ('case', 'bezel', 'crown', 'caseback')]
        glass = [p for n, p in (watch or {}).items() if n == 'crystal']
        self.lamps = []
        def lamp(k, objs=(), include=False, glossy=True):
            l = bpy.data.lights.new('sun', 'SUN'); l.angle = soft
            o = bpy.data.objects.new('sun', l); bpy.context.scene.collection.objects.link(o)
            if objs: only(o, objs, include)
            o.visible_glossy = glossy
            self.lamps.append((o, k))
        rest = [x for x in [stone, *shell, *glass] if x]
        lamp(metal if stone else 1.0, rest)
        if stone: lamp(1.0, [stone], True, gloss)
        if shell: lamp(.03, shell, True)
        self.patches = []
        for part in ((None,) if not stone else (False, True)):
            p = feather(stage.area((0, 0, 300), size, 1, size_y=size * 1.5))
            p.visible_camera = False
            if part is not None: only(p, [stone], part)
            self.patches.append((p, mirror if part else 1.0))
        # what stands behind the photographer: a wide, dim, cool sheet, so that the facets turned to the camera are never black
        self.back = feather(stage.area((0, -330, 210), 420, card * 2.4e5, (.80, .88, 1), size_y=200))
        self.back.visible_camera = False
        if stone: only(self.back, [stone], False)
        stage.world(fill_c, fill)
        self.gobo = None
        if window:
            # a Florentine two-light window: a pair of round-headed lights on a colonnette, a roundel above, one arch round all
            w, h, d = window
            o = [(-2400, -2400), (2400, -2400), (2400, 2400), (-2400, 2400)]
            g = w * .045; lw = w / 2 - g; r = lw / 2
            def light(cx): return [(cx - r, -h), (cx + r, -h)] + [(cx + r * math.cos(a), r * math.sin(a)) for a in [math.pi * i / 32 for i in range(33)]]
            rr = w * .15
            rose = [(rr * math.cos(TAU * i / 40), r + rr * .92 + rr * math.sin(TAU * i / 40)) for i in range(40)]
            bm = common.extrude(o, 0, 1, holes=[light(-w / 4 - g / 4)[::-1], light(w / 4 + g / 4)[::-1], rose[::-1]])
            self.gobo = common.obj('window', bm, ['dark'])
            for v in ('camera', 'glossy', 'diffuse', 'transmission'):
                setattr(self.gobo, f'visible_{v}', False)
            self.dist = d

    def __call__(self, t):
        s = math.sin(math.pi * t)
        el, az = rad(lerp(self.low, self.high, s ** .85)), rad(lerp(*self.az, t))
        d = Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))
        c = mix(self.warm, self.noon, s ** .6)
        at = Vector(self.at)
        for o, k in self.lamps:
            o.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()
            o.data.energy = self.sun * k * lerp(self.dawn, 1, s)
            o.data.color = c
        for p, k in self.patches:
            p.location = at + d * 330
            stage.aim(p, at)
            p.data.energy = self.sky * k * lerp(2.3e5, 1.5e5, s)
            p.data.color = mix(c, (1, 1, 1), .45)
        if self.gobo:
            self.gobo.location = at + d * self.dist
            self.gobo.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()


def place(wid, x, y, turn, floor=0.0, tilt=(0, 0), **kw):
    root, parts, spec, ctx = assemble.watch(wid, **kw)
    root.rotation_euler = (rad(tilt[0]), rad(tilt[1]), rad(turn))
    root.location = (x, y, 0)
    root.location.z = floor - assemble.lowest(root)
    return root, parts, spec


def shoot(width, frm, to=(0, 0, 0), lens=70, fstop=8, shape='wide'):
    """A camera whose frame is `width` mm wide at the target, looking from the direction `frm`."""
    side = lens if shape == 'wide' else lens * 16 / 9   # the sensor's long side is the picture's long side
    d = Vector(frm).normalized() * (width * side / 36)
    return stage.camera(Vector(to) + d, to, lens, fstop)


def hero(shape):
    tall = shape == 'tall'
    if tall:
        o = stones.pietra_serena((330, 560), carve=dict(text='VALDARNO', width=71, depth=1.7, at=(0, 53)))
        _, w, _ = place('codice', 7, 2, -58)
        shoot(103, (0, -.38, .92), (0, -4, 0), 60, 11, shape)
    else:
        o = stones.pietra_serena((520, 380), carve=dict(text='VALDARNO', width=166, depth=2.0, at=(0, 31)))
        _, w, _ = place('codice', 37, -24, -56)
        shoot(192, (0, -.42, .91), (0, -1, 0), 62, 11)
    return Sun(low=6, high=54, sun=6.6, fill=.09, sky=.55, stone=o, watch=w)


def floor(shape):
    stones.marmo((900, 1200) if shape == 'tall' else (1500, 900))
    stage.camera((0, -160, 900), (0, 0, 0), 60)
    return Sun(low=20, high=58, window=(250, 330, 900), sun=7.5, sky=.0, card=0, fill=.34, fill_c=(.70, .80, .95), soft=.006)


def codice(shape):
    tall = shape == 'tall'
    o = stones.pietra_serena((420, 520))
    _, w, _ = place('codice', *((3, 24, -54) if tall else (27, 1, -18)))
    shoot(66 if tall else 106, (-.10, -.46, .88), (0, 2, 0), 80, 8, shape)
    return Sun(low=13, high=56, sun=6, sky=.40, metal=.52, fill=.08, stone=o, watch=w, mirror=1)


def lungarno(shape):
    tall = shape == 'tall'
    o = stones.marmo((420, 520))
    _, w, _ = place('lungarno', *((-3, 24, 54) if tall else (-27, 1, 18)))
    shoot(62 if tall else 101, (.10, -.46, .88), (0, 2, 0), 80, 8, shape)
    return Sun(low=14, high=60, warm=(1, .70, .44), sun=3.0, fill=.13, fill_c=(.58, .72, .98), sky=.32, stone=o, watch=w, mirror=.12, gloss=False)


def tirreno(shape):
    tall = shape == 'tall'
    at = (3, 24, -54) if tall else (29, 2, -20)
    o = stones.ardesia_bagnata((420, 520), seat=at)
    _, w, _ = place('tirreno', *at)
    w = {n: p for n, p in w.items() if n != 'bezel'}   # its bezel is ceramic: the sun may have it
    shoot(72 if tall else 114, (-.10, -.60, .79), (0, 3, 1), 80, 8, shape)
    return Sun(low=10, high=46, warm=(1, .70, .46), noon=(.94, .97, 1), sun=5.6, fill=.10, fill_c=(.30, .42, .60), sky=.72, metal=.6, stone=o, watch=w, mirror=.30)


def doppiofuso(shape):
    tall = shape == 'tall'
    o = stones.verde_prato((420, 520))
    _, w, _ = place('doppiofuso', *((-3, 24, 54) if tall else (-29, 1, 20)))
    shoot(69 if tall else 110, (.10, -.50, .86), (0, 2, 0), 80, 8, shape)
    return Sun(low=13, high=54, sun=5.0, sky=.30, metal=.48, stone=o, watch=w, mirror=.05, gloss=False)


SCENES = {f.__name__: f for f in (hero, floor, codice, lungarno, tirreno, doppiofuso)}


# ---------------- the movement on its own, and the close-ups ----------------
class Explode:
    """The calibre seen from the back, coming apart. t is the scroll, not the sun; the light stands still."""
    ratio = {'wide': 1, 'tall': 4 / 3}

    def __init__(self, shape):
        from . import movement
        self.mv = movement
        spec = common.watches()['codice']
        self.root = common.empty('calibre')
        self.parts = movement.build(spec, common.Ctx(self.root))
        self.tilt = common.empty('tilt'); self.root.parent = self.tilt
        stage.world((.30, .36, .40), .06)
        # one window up on the left, a sheet overhead for the closed movement, a sheet behind for the opened one, a cool edge on the right
        for loc, size, e, col, sy in (((-170, 90, 190), 110, 5e5, (1, .84, .64), 190), ((0, 95, 290), 210, 3.2e5, (1, .97, .92), 210), ((10, 270, -30), 330, 2.7e5, (1, .95, .88), 210),
                                      ((190, 20, 60), 40, 2.6e5, (.74, .86, 1), 260), ((0, -260, 120), 300, 1.1e5, (.80, .90, 1), 120)):
            feather(stage.area(loc, size, e, col, size_y=sy)).visible_camera = False
        self.cam = stage.camera((0, -150, 250), (0, 0, 0), 100)
        self.shape = shape
        self.transparent = True

    def __call__(self, t):
        k = min(1, max(0, (t - .06) / .94)); k = k * k * (3 - 2 * k)
        self.mv.pose(self.parts, 36576.2 + t * 7, k)
        # bridges towards the eye: the watch is turned over, then leans back as it opens so that every layer shows
        self.root.rotation_euler = (0, math.pi, 0)
        self.tilt.rotation_euler = (rad(lerp(0, -46, k)), rad(lerp(0, 10, k)), rad(lerp(-16, 12, k)))
        at = Vector((0, lerp(0, 6, k), 0))
        self.cam.location = at + Vector((0, -.42, .91)).normalized() * lerp(112, 240, k) * (1 if self.shape == 'wide' else 1.18)
        stage.aim(self.cam, at)

    def anchor(self, name):
        from bpy_extras.object_utils import world_to_camera_view
        bpy.context.view_layer.update()
        o = self.parts[name]
        ms = [x for x in [o, *o.children_recursive] if x.type == 'MESH']
        pts = [m.matrix_world @ Vector(c) for m in ms for c in m.bound_box]
        c = sum(pts, Vector()) / len(pts)
        v = world_to_camera_view(bpy.context.scene, self.cam, c)
        return [round(v.x, 4), round(1 - v.y, 4)]


def calibre(shape):
    return Explode(shape)


def finish(shape):
    """A bevel, stripes, a jewel and a blued screw, a few millimetres across."""
    from . import movement
    root = common.empty('calibre'); movement.build(common.watches()['codice'], common.Ctx(root))
    root.rotation_euler = (0, math.pi, rad(-28))
    stage.floor(-40, (.01, .012, .012))
    stage.camera((-6, -52, 44) if shape == 'wide' else (-4, -46, 60), (1.5, -1.5, 3.4), 105, 2.2)
    s = Sun(low=14, high=58, sun=1.4, sky=.95, fill=.08, card=1.1); s.ratio = {'wide': 9 / 16, 'tall': 4 / 3}
    return s


def blue(shape):
    root, parts, spec = place('codice', 0, 0, 34)
    z = root.location.z
    stage.floor(0, (.02, .022, .022))
    stage.camera((-20, -42, z + 40) if shape == 'wide' else (-14, -40, z + 52), (1.4, .4, z + 1.2) if shape == 'wide' else (-1.6, 2.2, z + 1.2), 105, 2.0)
    s = Sun(low=16, high=60, sun=2.6, sky=.7, fill=.10, watch=parts); s.ratio = {'wide': 9 / 16, 'tall': 4 / 3}
    return s


SCENES.update(calibre=calibre, finish=finish, blue=blue)
