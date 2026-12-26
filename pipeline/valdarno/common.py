"""Shared modelling toolkit. Millimetres; +Z out of the dial, +Y to twelve."""
import bpy, bmesh, json, math, os
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, 'data')
TEX = os.path.join(ROOT, 'tex')
TAU = math.tau


class Ctx:
    def __init__(self, root, lod='film'):
        self.root, self.lod = root, lod

    @property
    def segs(self):
        return 256 if self.lod == 'film' else 96


def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def watches():
    return {w['id']: w for w in json.load(open(os.path.join(DATA, 'watches.json')))}


def mat(name):
    from . import materials
    return materials.get(name)


def empty(name, parent=None, loc=(0, 0, 0)):
    o = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(o)
    o.parent = parent
    o.location = loc
    return o


def obj(name, bm, mats, parent=None, loc=(0, 0, 0)):
    """bmesh -> object. `mats` is a list of material names; faces choose one by material_index."""
    me = bpy.data.meshes.new(name)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(mat(m))
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.parent = parent
    o.location = loc
    return o


def finish(o, angle=35, bevel=0, segments=3):
    """Real bevels on machined edges, then clean smooth-by-angle normals weighted by face area."""
    bpy.context.view_layer.objects.active = o
    for x in bpy.context.selected_objects:
        x.select_set(False)
    o.select_set(True)
    if bevel:
        m = o.modifiers.new('bevel', 'BEVEL')
        m.width, m.segments, m.limit_method, m.angle_limit = bevel, segments, 'ANGLE', math.radians(angle)
        m.harden_normals = True
        m.miter_outer = 'MITER_ARC'
        bpy.ops.object.modifier_apply(modifier=m.name)
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(angle))
    w = o.modifiers.new('wn', 'WEIGHTED_NORMAL')
    w.keep_sharp = True
    bpy.ops.object.modifier_apply(modifier=w.name)
    return o


def boolean(o, cutter, op='DIFFERENCE', keep=False):
    m = o.modifiers.new('b', 'BOOLEAN')
    m.object, m.operation, m.solver = cutter, op, 'EXACT'
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.modifier_apply(modifier=m.name)
    if not keep:
        bpy.data.objects.remove(cutter, do_unlink=True)
    return o


def fillet(pts, r, n=4):
    """Round the inner corners of an open (r, z) polyline. `r` is one radius or one per point."""
    out = [Vector(pts[0])]
    for i in range(1, len(pts) - 1):
        a, b, c = Vector(pts[i - 1]), Vector(pts[i]), Vector(pts[i + 1])
        rr = r[i] if isinstance(r, (list, tuple)) else r
        u, v = (a - b), (c - b)
        d = min(rr, u.length * 0.45, v.length * 0.45)
        if d <= 1e-5 or u.angle(v) > math.radians(175):
            out.append(b)
            continue
        p, q = b + u.normalized() * d, b + v.normalized() * d
        for k in range(n + 1):
            t = k / n
            out.append(p * (1 - t) ** 2 + b * 2 * t * (1 - t) + q * t * t)
    out.append(Vector(pts[-1]))
    return [(p.x, p.y) for p in out]


def lathe(runs, segs=256, bm=None):
    """Turn profile runs [(points[(r, z)], material_index)] about Z. Points go so that the outside is on the right-hand
    side when walking up; faces are recalculated outward by the caller if the solid is closed. UV: U round, V along."""
    bm = bm or bmesh.new()
    uv = bm.loops.layers.uv.verify()
    for pts, mi in runs:
        rings, vlen, acc = [], [], 0.0
        for i, (r, z) in enumerate(pts):
            if i:
                acc += math.hypot(r - pts[i - 1][0], z - pts[i - 1][1])
            vlen.append(acc / 10)
            if r < 1e-4:
                rings.append([bm.verts.new((0, 0, z))])
            else:
                rings.append([bm.verts.new((r * math.cos(TAU * s / segs), r * math.sin(TAU * s / segs), z)) for s in range(segs)])
        rmax = max(p[0] for p in pts)
        for i in range(len(pts) - 1):
            A, B = rings[i], rings[i + 1]
            for s in range(segs):
                t = (s + 1) % segs
                vs = [A[0], B[t], B[s]] if len(A) == 1 else [A[s], A[t], B[0]] if len(B) == 1 else [A[s], A[t], B[t], B[s]]
                f = bm.faces.new(vs)
                f.material_index = mi
                us = (s / segs) * TAU * rmax / 10
                ut = ((s + 1) / segs) * TAU * rmax / 10
                co = [((us + ut) / 2, vlen[i]), (ut, vlen[i + 1]), (us, vlen[i + 1])] if len(A) == 1 else \
                     [(us, vlen[i]), (ut, vlen[i]), ((us + ut) / 2, vlen[i + 1])] if len(B) == 1 else \
                     [(us, vlen[i]), (ut, vlen[i]), (ut, vlen[i + 1]), (us, vlen[i + 1])]
                for l, c in zip(f.loops, co):
                    l[uv].uv = c
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    return bm


def extrude(outline, z0, z1, bm=None, mi=0, side_mi=None, holes=()):
    """Extrude a closed (x, y) outline between z0 and z1, with optional holes. UV on caps: x/10, y/10."""
    from mathutils.geometry import tessellate_polygon
    bm = bm or bmesh.new()
    uv = bm.loops.layers.uv.verify()
    loops = [list(outline)] + [list(h) for h in holes]
    flat = [p for l in loops for p in l]
    lo = [bm.verts.new((x, y, z0)) for x, y in flat]
    hi = [bm.verts.new((x, y, z1)) for x, y in flat]
    if holes:
        tris = tessellate_polygon([[Vector((x, y, 0)) for x, y in l] for l in loops])
        caps = [[a, b, c] for a, b, c in tris]
    else:
        caps = [list(range(len(flat)))]
    for c in caps:
        for vs, flip in ((hi, False), (lo, True)):
            idx = c[::-1] if flip else c
            f = bm.faces.new([vs[i] for i in idx])
            f.material_index = mi
            for l in f.loops:
                l[uv].uv = (l.vert.co.x / 10, l.vert.co.y / 10)
    off = 0
    for l in loops:
        n, acc = len(l), 0.0
        for i in range(n):
            j = (i + 1) % n
            d = math.hypot(l[j][0] - l[i][0], l[j][1] - l[i][1])
            f = bm.faces.new([lo[off + i], lo[off + j], hi[off + j], hi[off + i]])
            f.material_index = mi if side_mi is None else side_mi
            for lp, c in zip(f.loops, [(acc / 10, z0 / 10), ((acc + d) / 10, z0 / 10), ((acc + d) / 10, z1 / 10), (acc / 10, z1 / 10)]):
                lp[uv].uv = c
            acc += d
        off += n
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def circle(r, n=64, c=(0, 0), a0=0.0):
    return [(c[0] + r * math.cos(a0 + TAU * i / n), c[1] + r * math.sin(a0 + TAU * i / n)) for i in range(n)]


def join(name, objs):
    for x in bpy.context.selected_objects:
        x.select_set(False)
    for x in objs:
        x.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    objs[0].name = name
    return objs[0]
