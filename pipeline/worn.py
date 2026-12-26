"""$BL pipeline/worn.py <shot> <out-dir> <px-wide> <spp> [--threads n]
A watch buckled round a wrist, in a chosen pose and light, twice over: `<shot>-guide.png` with a plain arm in it, from which an
image model makes the person, and `<shot>-watch.png` on nothing, which is laid back over the result, so that the watch in
the finished photograph is the watch."""
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
from mathutils import Matrix, Vector
from valdarno import common, stage, assemble, dial
from valdarno.scenes import feather

# eye: from the watch to the camera, in the watch's own axes (x to the crown and the hand, y to twelve, z out of the dial)
# turn: the direction of the hand on the picture, degrees from the right; at: where the watch stands on the picture (0..1 from the top left)
# wide: millimetres across the picture at the watch; key, rim: direction in the picture's axes (right, up, towards the camera), size, power, colour
SHOTS = {
    'collar': dict(wid='codice', eye=(.10, -.26, .95), turn=112, at=(.54, .62), wide=430, ratio=4 / 3, key=((-.85, .35, .55), 150, 1.0, (1, .90, .78)), fill=(.30, (.62, .72, .86))),
    'jaw': dict(wid='lungarno', eye=(.05, -.22, .97), turn=101, at=(.57, .66), wide=360, ratio=4 / 3, key=((-.75, .55, .60), 220, .85, (1, .92, .82)), fill=(.42, (.82, .84, .88))),
    'rope': dict(wid='tirreno', eye=(.12, -.42, .90), turn=18, at=(.52, .50), wide=290, ratio=2 / 3, key=((-.60, .75, .45), 90, 1.25, (1, .90, .76)), fill=(.42, (.50, .66, .88))),
    'wheel': dict(wid='doppiofuso', eye=(-.05, -.36, .93), turn=52, at=(.50, .54), wide=300, ratio=2 / 3, key=((-.80, .55, .40), 110, 1.05, (1, .82, .60)), fill=(.26, (.60, .70, .84))),
    # still lifes: no arm, the watch closed on its own strap or lying open
    'spray': dict(wid='tirreno', bare=True, front=3.2, eye=(-.34, -.10, .93), turn=-4, at=(.60, .47), wide=150, ratio=2 / 3, key=((-.70, .60, .30), 90, 1.9, (1, .86, .70)), fill=(.34, (.46, .60, .80))),
    'step': dict(wid='codice', bare=True, front=3.2, eye=(.40, -.06, .91), turn=3, at=(.50, .56), wide=125, ratio=4 / 3, key=((.85, .50, .42), 70, 2.4, (1, .88, .72)), fill=(.26, (.62, .72, .86))),
    'silk': dict(wid='lungarno', bare=True, front=3.2, pose='flat', eye=(.05, -.40, .91), turn=-32, at=(.50, .50), wide=135, ratio=4 / 3, key=((-.80, .50, .40), 160, 1.5, (1, .92, .82)), fill=(.42, (.86, .86, .86))),
    'table': dict(wid='doppiofuso', bare=True, front=3.2, pose='flat', eye=(0, -.16, .99), turn=24, at=(.56, .52), wide=250, ratio=2 / 3, key=((-.80, .55, .40), 90, 1.8, (1, .86, .68)), fill=(.30, (.70, .76, .84))),
}


def arm(skin=(.46, .27, .19)):
    n, X = 72, [-420, -200, -90, -40, -12, 14, 34, 60]
    R = [(44, 38), (40, 34), (34, 29), (30.5, 25), (29.5, 24), (29.5, 24), (31, 23), (36, 20)]
    v = [(x, ry * math.cos(2 * math.pi * i / n), -33.5 + rz * math.sin(2 * math.pi * i / n)) for x, (ry, rz) in zip(X, R) for i in range(n)]
    f = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(len(X) - 1) for i in range(n)]
    f += [tuple(range(n))[::-1], tuple((len(X) - 1) * n + i for i in range(n))]
    me = bpy.data.meshes.new('arm'); me.from_pydata(v, [], f); me.shade_smooth()
    o = bpy.data.objects.new('arm', me); bpy.context.scene.collection.objects.link(o)
    m = bpy.data.materials.new('skin'); m.use_nodes = True
    p = next(k for k in m.node_tree.nodes if k.type == 'BSDF_PRINCIPLED')
    p.inputs['Base Color'].default_value, p.inputs['Roughness'].default_value = (*skin, 1), .5
    me.materials.append(m)
    return o


def build(shot, grey=True):
    s = SHOTS[shot]
    root, parts, spec, ctx = assemble.watch(s['wid'], pose=s.get('pose', 'closed'))
    a = None if s.get('bare') else arm(s.get('skin', (.46, .27, .19)))
    d = Vector(s['eye']).normalized()
    # the picture's axes, turned so that the hand points along `turn`
    hx = (Vector((1, 0, 0)) - d * d.x).normalized(); hy = d.cross(hx)
    t = math.radians(-s['turn'])
    right, up = hx * math.cos(t) + hy * math.sin(t), -hx * math.sin(t) + hy * math.cos(t)
    lens = 85
    dist = s['wide'] * lens / 36 * (1 if s['ratio'] <= 1 else 1)
    cam = stage.camera((0, 0, 0), (0, 0, 1), lens)
    cam.data.sensor_fit = 'HORIZONTAL'
    M = Matrix((right, up, d)).transposed().to_4x4(); M.translation = d * dist
    cam.matrix_world = M
    cam.data.shift_x = .5 - s['at'][0]
    cam.data.shift_y = (s['at'][1] - .5) * s['ratio']
    P = lambda v: right * v[0] + up * v[1] + d * v[2]
    (k, size, power, col), (fs, fc) = s['key'], s['fill']
    feather(stage.area(P(Vector(k).normalized()) * 420, size, 1.6e6 * power, col, size_y=size * 1.5)).visible_camera = False
    feather(stage.area(P(Vector((.9, .1, .5)).normalized()) * 460, 260, 2.6e5 * power, fc)).visible_camera = False
    feather(stage.area(P(Vector((0, .2, 1))) * 620, 500, 3.2e5 * s.get('front', 1), fc)).visible_camera = False
    stage.world(fc, fs)
    return s, a, parts


if __name__ == '__main__':
    shot, out, px, spp = sys.argv[1], os.path.abspath(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
    th = int(sys.argv[sys.argv.index('--threads') + 1]) if '--threads' in sys.argv else 4
    only = sys.argv[sys.argv.index('--only') + 1] if '--only' in sys.argv else 'both'
    common.reset()
    s, a, parts = build(shot)
    h = round(px * s['ratio'])
    dial.fit_to_camera(max(px, h))
    if only in ('both', 'guide'):
        stage.render(f'{out}/{shot}-guide.png', px, h, spp=spp, threads=th)
    if only in ('both', 'watch'):
        if a: a.is_holdout = True
        stage.render(f'{out}/{shot}-watch.png', px, h, spp=spp, threads=th, transparent=True)
    if only in ('both', 'mask'):
        # which pixels are dial and hands (with the lettered ring), and which are the whole head
        print('parts', list(parts))
        for o in parts['crystal'], *parts['crystal'].children_recursive: o.hide_render = True
        ring = ('bezel',) if s['wid'] in ('tirreno', 'doppiofuso') else ()
        rest = [n for n in parts if n.startswith(('strap', 'buckle', 'keeper', 'spring', 'pin'))]
        body = [n for n in parts if n in ('case', 'crown', 'caseback', 'bezel', 'crystal') and n not in ring]
        for name, out_of_it in (('head', rest), ('dial', rest + body)):
            for n, p in parts.items():
                for o in [p, *p.children_recursive]: o.is_holdout = n in out_of_it
            if a: a.is_holdout = True
            stage.render(f'{out}/{shot}-{name}.png', px, h, spp=8, threads=th, transparent=True)
