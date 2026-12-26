"""Puts a whole watch together. Returns (root, parts, spec, ctx)."""
import bpy
import numpy as np
from . import common


def watch(wid, pose='flat', lod='film', movement=None, time=(10, 9, 36), overrides=None, parent=None):
    from . import case_dress, case_sport, dial, hands, strap
    spec = {**common.watches()[wid], **(overrides or {})}
    root = common.empty(f'watch_{wid}', parent)
    ctx = common.Ctx(root, lod)
    ctx.pose = pose
    parts = {}
    parts.update((case_dress if wid in ('codice', 'lungarno') else case_sport).build(spec, ctx))
    ctx.floor = lowest(root)  # the strap lies on the same table as the case
    for m in (dial, hands, strap):
        parts.update(m.build(spec, ctx))
    if movement if movement is not None else spec.get('displayBack'):
        from . import movement as mv
        parts.update(mv.build(spec, ctx))
    hands.set_time(parts, *time, spec)
    return root, parts, spec, ctx


def lowest(root):
    """World z of the lowest vertex, to set a watch down on a floor without sinking or floating."""
    bpy.context.view_layer.update()
    z = 1e9
    for o in root.children_recursive:
        if o.type == 'MESH' and not o.hide_render and len(o.data.vertices):
            v = np.empty(len(o.data.vertices) * 3, np.float32)
            o.data.vertices.foreach_get('co', v)
            M = np.array(o.matrix_world)
            z = min(z, float((v.reshape(-1, 3) @ M[2, :3]).min() + M[2, 3]))
    return z
