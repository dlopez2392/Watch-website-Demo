"""$BL pipeline/export_web.py [codice,lungarno,tirreno,doppiofuso,calibre,stone,look]   -> public/models

The live watch's meshes. One GLB per watch, the calibre in one of its own (it is the same movement in every display back),
a small colour map of each stone, and Blender's own view transform as a lookup table, so that the browser's picture ends
in the same tones as the rendered ones. pipeline/export_web.mjs then packs the raw files from pipeline/out/web.

What travels with a vertex: position, exact normal, UV where a finish follows it (brushing, leather, thread), and a colour:
R how open the point is to the room (ambient occlusion, traced here), G burnish, B hem, A bend (strap only).
Materials travel by name only; src/live/finish.ts knows what each of them is.
"""
import json, math, os, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from valdarno import assemble, case_sport, common, movement, strap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW, OUT = os.path.join(common.ROOT, 'out', 'web'), os.path.join(ROOT, 'public', 'models')
IDS = ('codice', 'lungarno', 'tirreno', 'doppiofuso')
# finishes that need to know which way they were brushed, or how far along the strap they are
WITH_UV = {'steel_brushed', 'gold_brushed', 'steel_grained', 'bridge_side', 'index_steel', 'index_gold', 'strap_top', 'strap_keeper', 'strap_edge', 'strap_lining', 'strap_thread'}
SEE_THROUGH = {'sapphire', 'sapphire_edge', 'sapphire_clear'}
UV0, UV1 = -5.0, 64.0        # texture coordinates (1 unit = 10 mm) are stored as (uv - UV0) / UV1


def rename(name, wid):
    """One name for one finish, whichever watch it is on."""
    if name.startswith('dial_') and wid in name:
        rest = name.split(wid, 1)[1].strip('_')
        return 'dial_' + rest if rest in ('ring', 'seconds') else 'dial'
    for k in ('leather', 'sailcloth'):
        if name.startswith('strap_' + k): return 'strap_top'
    for k in ('keeper', 'edge', 'lining', 'thread'):
        if name.startswith('strap_' + k): return 'strap_' + k
    for k in ('bezel_print', 'bezel_engraved', 'caseback', 'medallion'):
        if name.startswith(k): return k
    return name


class Part:
    """A mesh in the frame of `frame` (an object, or None for the watch itself), as flat triangle corners."""

    def __init__(self, o, root, frame, wid):
        me = o.data
        M = (frame.matrix_world if frame else root.matrix_world).inverted() @ o.matrix_world
        W = root.matrix_world.inverted() @ o.matrix_world
        me.calc_loop_triangles()
        n, nl = len(me.loop_triangles), len(me.loops)
        L = np.empty(n * 3, np.int32); me.loop_triangles.foreach_get('loops', L)
        mi = np.empty(n, np.int32); me.loop_triangles.foreach_get('material_index', mi)
        vi = np.empty(nl, np.int32); me.loops.foreach_get('vertex_index', vi)
        co = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', co)
        N = np.empty(nl * 3, np.float32); me.corner_normals.foreach_get('vector', N)
        uv = np.zeros(nl * 2, np.float32)
        if me.uv_layers: me.uv_layers[0].data.foreach_get('uv', uv)
        self.C = np.zeros((nl, 4), np.float32); self.C[:, 0] = 1
        for i, k in ((1, 'burn'), (2, 'hem'), (3, 'bend')):
            if k in me.attributes:
                a = np.empty(len(me.vertices), np.float32); me.attributes[k].data.foreach_get('value', a)
                self.C[:, i] = np.clip(a[vi], 0, 1)
        co, N, uv = co.reshape(-1, 3), N.reshape(-1, 3), uv.reshape(-1, 2)
        turn = lambda m, v: v @ np.linalg.inv(np.array(m)[:3, :3])          # normals go by the inverse transpose
        unit = lambda v: v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)
        self.P = (co @ np.array(M)[:3, :3].T + np.array(M)[:3, 3])[vi]
        self.W = (co @ np.array(W)[:3, :3].T + np.array(W)[:3, 3])[vi]
        self.N, self.NW, self.uv = unit(turn(M, N)), unit(turn(W, N)), uv
        T = L.reshape(-1, 3)
        if np.linalg.det(np.array(M)[:3, :3]) < 0: T = T[:, ::-1]
        g = np.cross(self.P[T[:, 1]] - self.P[T[:, 0]], self.P[T[:, 2]] - self.P[T[:, 0]])
        ok = np.linalg.norm(g, axis=1) > 1e-9
        self.T, self.m = T[ok], mi[ok]
        self.mats = [rename(m.name, wid) for m in me.materials]

    def corners(self):
        """Merge equal corners: (positions, normals, uv, colour), and triangles per material name."""
        for name in dict.fromkeys(self.mats):
            sel = np.isin(self.m, [i for i, x in enumerate(self.mats) if x == name])
            T = self.T[sel]
            if not len(T): continue
            use = T.ravel()
            keys = [np.round(self.P[use] * 4000), np.round(self.N[use] * 2000), np.round(self.C[use] * 255)]
            if name in WITH_UV: keys.append(np.round(self.uv[use] * 4000))
            _, first, inv = np.unique(np.concatenate(keys, 1).astype(np.int64), axis=0, return_index=True, return_inverse=True)
            src, I = use[first], inv.reshape(-1, 3)
            I = I[(I[:, 0] != I[:, 1]) & (I[:, 1] != I[:, 2]) & (I[:, 0] != I[:, 2])]
            if len(I): yield name, self.P[src], self.N[src], self.uv[src] if name in WITH_UV else None, self.C[src], I


def fan(n):
    """n directions over a hemisphere, thinned towards the horizon as light on a surface is."""
    i = np.arange(n) + .5
    r, a = np.sqrt(i / n), i * math.pi * (3 - math.sqrt(5))
    return np.stack([r * np.cos(a), r * np.sin(a), np.sqrt(1 - i / n)], 1)


def occlude(parts, walls, rays=40, reach=16.0, cull=True):
    """Traces the openness of every vertex against `walls` (triangles in the watch's frame), and drops what no light can reach."""
    V = np.concatenate([p.W[p.T].reshape(-1, 3) for p in walls])
    tree = BVHTree.FromPolygons(V.tolist(), np.arange(len(V)).reshape(-1, 3).tolist(), all_triangles=True)
    H = fan(rays)
    for p in parts:
        use = np.unique(p.T)
        key = np.concatenate([np.round(p.W[use] * 200), np.round(p.NW[use] * 20)], 1).astype(np.int64)
        _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
        ao = np.empty(len(first))
        for j, i in enumerate(use[first]):
            n = p.NW[i]
            t = np.cross(n, (1, 0, 0) if abs(n[0]) < .7 else (0, 1, 0)); t /= np.linalg.norm(t)
            D = H @ np.stack([t, np.cross(n, t), n])
            o, s = Vector(p.W[i] + n * .012), 0.0
            for d in D:
                h = tree.ray_cast(o, Vector(d), reach)[3]
                s += 1 if h is None else (h / reach) ** 1.0
            ao[j] = s / rays
        p.C[use, 0] = ao[inv.ravel()]
        if cull:
            dark = p.C[p.T, 0].max(1) < .035
            if dark.any():                                   # a face is kept if its middle sees anything at all
                for f in np.nonzero(dark)[0]:
                    c, n = p.W[p.T[f]].mean(0), p.NW[p.T[f]].mean(0)
                    n /= max(np.linalg.norm(n), 1e-9)
                    t = np.cross(n, (1, 0, 0) if abs(n[0]) < .7 else (0, 1, 0)); t /= np.linalg.norm(t)
                    o = Vector(c + n * .012)
                    if any(tree.ray_cast(o, Vector(d), reach)[0] is None for d in H @ np.stack([t, np.cross(n, t), n])): dark[f] = False
                p.T, p.m = p.T[~dark], p.m[~dark]


class Glb:
    """Just enough of a glTF writer: nodes with an optional origin, one primitive per material."""

    def __init__(self, extras):
        self.j = dict(asset=dict(version='2.0', generator='valdarno'), scene=0, scenes=[dict(nodes=[])], nodes=[], meshes=[], materials=[], accessors=[], bufferViews=[], extras=extras)
        self.b, self.tris = bytearray(), {}

    def put(self, a, ct, kind, target, norm=False, bounds=False):
        while len(self.b) % 4: self.b.append(0)
        self.j['bufferViews'].append(dict(buffer=0, byteOffset=len(self.b), byteLength=a.nbytes, target=target))
        self.b += a.tobytes()
        acc = dict(bufferView=len(self.j['bufferViews']) - 1, componentType=ct, count=len(a) if kind != 'SCALAR' else a.size, type=kind)
        if norm: acc['normalized'] = True
        if bounds: acc.update(min=a.min(0).tolist(), max=a.max(0).tolist())
        self.j['accessors'].append(acc)
        return len(self.j['accessors']) - 1

    def material(self, name):
        for i, m in enumerate(self.j['materials']):
            if m['name'] == name: return i
        self.j['materials'].append(dict(name=name))
        return len(self.j['materials']) - 1

    def node(self, name, parts, at=(0, 0, 0)):
        by = {}
        for p in parts:
            for m, *arrays in p.corners(): by.setdefault(m, []).append(arrays)
        prims, count = [], 0
        for m, chunks in by.items():
            off, I = 0, []
            for c in chunks: I.append(c[4] + off); off += len(c[0])
            P, N, C = (np.concatenate([c[i] for c in chunks]) for i in (0, 1, 3))
            at_ = dict(POSITION=self.put(P.astype('<f4'), 5126, 'VEC3', 34962, bounds=True), NORMAL=self.put(N.astype('<f4'), 5126, 'VEC3', 34962),
                       COLOR_0=self.put((C * 255 + .5).astype('u1'), 5121, 'VEC4', 34962, norm=True))
            if m in WITH_UV:
                uv = (np.concatenate([c[2] for c in chunks]) - UV0) / UV1
                assert uv.min() >= 0 and uv.max() <= 1, (name, m, uv.min(), uv.max())
                at_['TEXCOORD_0'] = self.put(uv.astype('<f4'), 5126, 'VEC2', 34962)
            I = np.concatenate(I)
            count += len(I)
            prims.append(dict(attributes=at_, indices=self.put(I.ravel().astype('<u4'), 5125, 'SCALAR', 34963), material=self.material(m)))
        self.j['meshes'].append(dict(name=name, primitives=prims))
        self.j['nodes'].append(dict(name=name, mesh=len(self.j['meshes']) - 1, translation=[float(x) for x in at]))
        self.j['scenes'][0]['nodes'].append(len(self.j['nodes']) - 1)
        self.tris[name] = count

    def save(self, path):
        while len(self.b) % 4: self.b.append(0)
        self.j['buffers'] = [dict(byteLength=len(self.b))]
        head = json.dumps(self.j, separators=(',', ':')).encode()
        head += b' ' * (-len(head) % 4)
        with open(path, 'wb') as f:
            f.write(struct.pack('<III', 0x46546C67, 2, 20 + len(head) + 8 + len(self.b)) + struct.pack('<II', len(head), 0x4E4F534A) + head + struct.pack('<II', len(self.b), 0x004E4942) + self.b)
        print(os.path.basename(path), 'triangles', sum(self.tris.values()), self.tris, f'{os.path.getsize(path) / 1e6:.2f} MB raw')


def meshes(o):
    return [x for x in (o, *o.children_recursive) if x.type == 'MESH' and not x.hide_render and x.name != 'engraving']


MOVING = ('hour', 'minute', 'seconds', 'gmt')


relief = case_sport.relief


def watch(wid):
    common.reset()
    base = common.watches()[wid]
    # the lettering round the back is cut live, so that it can carry a name: leave the band plain
    case_sport._round_text = (lambda *a: [])
    case_sport.relief = lambda sk, loops, *a: relief(sk, loops, *a) if len(loops) else []
    over = dict(handMetal='steel', applied='none' if base['applied'] == 'none' else 'steel')
    if wid != 'lungarno': over['caseMetal'] = 'steel'
    root, parts, spec, ctx = assemble.watch(wid, pose='flat', lod='web', movement=False, time=(0, 0, 0), overrides=over)
    bpy.context.view_layer.update()
    k = spec['diameter'] / 39
    # what a choice of strap changes: the other kind, built on the same bars
    house = strap.is_cloth(spec)
    kinds = {('cloth' if house else 'leather'): [x for n in ('strap_a', 'strap_b') for x in meshes(parts[n])]}
    buckles = {('cloth' if house else 'leather'): meshes(parts['buckle'])}
    other = {**spec, 'strap': {**spec['strap'], 'label': 'Calf' if house else 'sailcloth'}}
    alt = strap.build(other, ctx)
    bpy.context.view_layer.update()
    kinds['leather' if house else 'cloth'] = [x for n in ('strap_a', 'strap_b') for x in meshes(alt[n])]
    buckles['leather' if house else 'cloth'] = meshes(alt['buckle'])

    P = lambda objs, frame=None: [Part(o, root, frame, wid) for o in objs]
    nodes = {}
    for n in ('case', 'bezel', 'crown', 'crystal', 'caseback', 'dial', 'indexes'): nodes[n] = P(meshes(parts[n]))
    for p in nodes['crystal'] + nodes['caseback']:           # the ground rim of a glass, which a dress crystal does not tell apart here
        if p.mats == ['sapphire', 'sapphire']: p.mats = ['sapphire', 'sapphire_edge']
        p.mats = ['sapphire' if m == 'sapphire_clear' else m for m in p.mats]
    if wid == 'doppiofuso':
        for p in nodes['caseback']: p.mats = ['caseback' if m.endswith('_circular') else m for m in p.mats]
    for n in kinds: nodes['strap_' + n] = P(kinds[n]) + P(buckles[n])
    hands = {n: P(meshes(parts[n]), parts[n]) for n in MOVING if n in parts}

    def clear(ps):
        """The walls that stop light: everything but the sapphire."""
        out = []
        for p in ps:
            q = object.__new__(Part); q.__dict__ = dict(p.__dict__)
            keep = np.array([m not in SEE_THROUGH for m in p.mats])[p.m]
            q.T = p.T[keep]
            if len(q.T): out.append(q)
        return out
    main = 'strap_cloth' if house else 'strap_leather'
    side = 'strap_leather' if house else 'strap_cloth'
    static = [p for n, ps in nodes.items() if n != side for p in ps]
    t = time.time()
    occlude(static, clear(static))
    occlude(nodes[side], clear([p for n, ps in nodes.items() if n != main for p in ps]))
    for n, ps in hands.items(): occlude(ps, clear(nodes['dial'] + nodes['bezel'] + nodes['case'] + ps), cull=True)
    print(f'light traced in {time.time() - t:.1f}s')

    low = min(float(p.W[p.T][..., 2].min()) for p in static if len(p.T))
    high = max(float(p.W[p.T][..., 2].max()) for p in nodes['crystal'] + nodes['bezel'] if len(p.T))
    kz = min(k, (movement.GLASS.get(wid, 99) - movement.AIR) / movement.HIGHEST)
    g = Glb(dict(k=k, kz=kz, low=low, high=high, uv=[UV0, UV1]))
    for n, ps in nodes.items(): g.node(n, ps)
    for n, ps in hands.items(): g.node(n, ps, parts[n].matrix_world.translation)
    g.save(os.path.join(RAW, wid + '.glb'))


def calibre():
    """The movement in its own 39 mm frame, every moving part about its own axis. Light is traced with the case round it."""
    common.reset()
    root, parts, spec, ctx = assemble.watch('codice', pose='flat', lod='web', time=(0, 0, 0))
    bpy.context.view_layer.update()
    names = [n for n in parts if n in movement.EXPLODE]
    P = {n: [Part(o, root, parts[n], 'codice') for o in meshes(parts[n])] for n in names}
    for ps in P.values():
        for p in ps: p.mats = ['bridge' if m == 'bridge_codice' else m for m in p.mats]
    case = [Part(o, root, None, 'codice') for n in ('case', 'caseback', 'dial') for o in meshes(parts[n])]
    walls = [p for ps in (*P.values(), case) for p in ps]
    for p in walls:
        if any(m in SEE_THROUGH for m in p.mats): p.T = p.T[:0]
    t = time.time()
    occlude([p for ps in P.values() for p in ps], [p for p in walls if len(p.T)], reach=8.0)
    print(f'light traced in {time.time() - t:.1f}s')
    g = Glb(dict(uv=[UV0, UV1]))
    for n in names:
        if n == 'hairspring':                                # its coil breathes with the balance: the browser winds it
            for p in P[n]:
                keep = np.array([m != 'blued_spring' for m in p.mats])[p.m]
                p.T, p.m = p.T[keep], p.m[keep]
        g.node(n, P[n], parts[n].matrix_world.translation)
    g.save(os.path.join(RAW, 'calibre.glb'))


def look():
    """Blender's AgX, medium high contrast, sampled on a lattice of 33 steps from 2^-12 to 2^5."""
    from PIL import Image
    common.reset()
    n, lo, hi = 33, -12., 5.
    s = np.linspace(0, 1, n)
    B, G, R = np.meshgrid(s, s, s, indexing='ij')
    lat = 2 ** (lo + (hi - lo) * np.stack([R, G, B], -1)).reshape(n * n, n, 3)
    px = np.ones((n * n, n, 4), np.float32); px[..., :3] = lat[::-1]
    im = bpy.data.images.new('lattice', n, n * n, float_buffer=True); im.colorspace_settings.name = 'Linear Rec.709'
    im.pixels.foreach_set(px.ravel()); im.update()
    sc = bpy.context.scene
    sc.view_settings.view_transform, sc.view_settings.look = 'AgX', 'AgX - Medium High Contrast'
    f = sc.render.image_settings
    f.file_format, f.color_depth, f.color_mode = 'PNG', '8', 'RGB'
    tmp = os.path.join(RAW, 'look.png')
    im.save_render(tmp, scene=sc)
    Image.open(tmp).convert('RGB').save(os.path.join(OUT, 'look.webp'), lossless=True, quality=100, method=6)


SPAN = 420.0                    # the baked square of floor, mm
STONE_PX = dict(codice=1536, lungarno=1536, tirreno=2048, doppiofuso=2048)


def stone(wid):
    """The floor of a watch from straight above, as two pictures: its colour, and its surface (normal x, y and gloss)."""
    from PIL import Image
    from valdarno import stage, stones
    common.reset()
    o = stones.FLOORS[wid]((SPAN + 40, SPAN + 40))
    m = o.data.materials[0]
    N, L = m.node_tree.nodes, m.node_tree.links
    p = next(n for n in N if n.type == 'BSDF_PRINCIPLED')
    sock = lambda k: p.inputs[k].links[0].from_socket if p.inputs[k].is_linked else None
    out = next(n for n in N if n.type == 'OUTPUT_MATERIAL')
    em = N.new('ShaderNodeEmission')
    vm = N.new('ShaderNodeVectorMath'); vm.operation = 'MULTIPLY_ADD'
    vm.inputs[1].default_value = vm.inputs[2].default_value = (.5, .5, .5)
    c = stage.camera((0, 0, 100), (0, 0, 0), 50)
    c.rotation_euler = (0, 0, 0)
    c.data.type, c.data.ortho_scale = 'ORTHO', SPAN
    s = bpy.context.scene
    water = [x for x in o.children_recursive]
    for w in water:                                          # the browser sets its own drops, sharp at any distance
        if 'bead' in w.data.attributes:
            import bmesh
            bm = bmesh.new(); bm.from_mesh(w.data)
            lay = bm.verts.layers.float['bead']
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if v[lay] > .5], context='VERTS')
            bm.to_mesh(w.data); bm.free()
    stage.world((0, 0, 0), 0)

    def shot(tag, space):
        s.render.engine = 'CYCLES'
        s.cycles.samples, s.cycles.use_denoising, s.cycles.max_bounces = 12, False, 2
        s.render.resolution_x = s.render.resolution_y = STONE_PX[wid]
        s.view_settings.view_transform, s.view_settings.look = 'Raw' if space else 'Standard', 'None'
        s.render.threads_mode, s.render.threads = 'FIXED', 2
        s.render.image_settings.file_format = 'PNG'
        s.render.filepath = os.path.join(RAW, f'stone-{wid}-{tag}.png')
        bpy.ops.render.render(write_still=True)
        return Image.open(s.render.filepath).convert('RGB')

    L.new(em.outputs[0], out.inputs[0])
    for w in water: w.hide_render = True
    L.new(sock('Base Color'), em.inputs[0])
    col = shot('c', 0)
    n = sock('Coat Normal') or sock('Normal')
    L.new(n, vm.inputs[0]); L.new(vm.outputs[0], em.inputs[0])
    for w in water:                                          # pools and beads show their own surface
        w.hide_render = False
        mw = bpy.data.materials.new('water'); mw.use_nodes = True
        t = mw.node_tree; q = t.nodes.new('ShaderNodeEmission'); g = t.nodes.new('ShaderNodeNewGeometry')
        v = t.nodes.new('ShaderNodeVectorMath'); v.operation = 'MULTIPLY_ADD'; v.inputs[1].default_value = v.inputs[2].default_value = (.5, .5, .5)
        t.links.new(g.outputs['Normal'], v.inputs[0]); t.links.new(v.outputs[0], q.inputs[0])
        t.links.new(q.outputs[0], next(x for x in t.nodes if x.type == 'OUTPUT_MATERIAL').inputs[0])
        w.data.materials[0] = mw
    nor = np.asarray(shot('n', 1), np.float32)
    # gloss: how much of a mirror the surface wears, 0 dry stone, 1 water or polish
    if wid == 'tirreno':
        for l in list(em.inputs[0].links): L.remove(l)
        L.new(sock('Coat Weight'), em.inputs[0])
        for w in water:
            t = w.data.materials[0].node_tree; q = next(x for x in t.nodes if x.type == 'EMISSION')
            for l in list(q.inputs[0].links): t.links.remove(l)
            q.inputs[0].default_value = (1, 1, 1, 1)
        gloss = np.asarray(shot('g', 1), np.float32)[..., 0]
    else:
        gloss = np.full(nor.shape[:2], {'codice': 0, 'lungarno': 90, 'doppiofuso': 255}[wid], np.float32)
    a = np.asarray(col, np.float32)
    if wid == 'tirreno':                                     # the film shader pales the stone under a pool; take that out again
        lin = lambda v: np.where(v <= .04045, v / 12.92, ((v + .055) / 1.055) ** 2.4)
        srgb = lambda v: np.where(v <= .0031308, v * 12.92, 1.055 * v ** (1 / 2.4) - .055)
        under = np.clip((gloss - 235) / 15, 0, 1)[..., None]
        a = srgb(lin(a / 255) * (1 - under * (1 - .42))) * 255
    Image.fromarray(np.clip(a + .5, 0, 255).astype('u1')).save(os.path.join(OUT, f'stone-{wid}.webp'), quality={'codice': 80, 'tirreno': 72}.get(wid, 68), method=6)
    pack = np.dstack([nor[..., 0], nor[..., 1], gloss])
    Image.fromarray(np.clip(pack + .5, 0, 255).astype('u1')).resize((1536, 1536) if wid == 'codice' else (1024, 1024), Image.LANCZOS).save(os.path.join(OUT, f'stone-{wid}-n.webp'), quality=84, method=6)
    for t in ('', '-n'): print(f'stone-{wid}{t}.webp', os.path.getsize(os.path.join(OUT, f'stone-{wid}{t}.webp')) // 1024, 'KB')


if __name__ == '__main__':
    os.makedirs(RAW, exist_ok=True); os.makedirs(OUT, exist_ok=True)
    for a in (sys.argv[1].split(',') if len(sys.argv) > 1 else (*IDS, 'calibre', 'look', *('stone-' + w for w in IDS))):
        t = time.time()
        {'calibre': calibre, 'look': look}.get(a, lambda: stone(a[6:]) if a.startswith('stone-') else watch(a))()
        print(a, f'{time.time() - t:.1f}s', flush=True)
