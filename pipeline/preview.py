"""$BL pipeline/preview.py <module[,module]> <watch> <out.png> [view] [px] [spp]   e.g. case_dress codice /tmp/x.png lug"""
import sys, os, importlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
from valdarno import common, stage
mods, wid, out = sys.argv[1].split(','), sys.argv[2], os.path.abspath(sys.argv[3])
view = sys.argv[4] if len(sys.argv) > 4 else 'three'
px, spp = int(sys.argv[5]) if len(sys.argv) > 5 else 560, int(sys.argv[6]) if len(sys.argv) > 6 else 24
common.reset()
root = common.empty('watch')
spec, ctx = common.watches()[wid], common.Ctx(root)
for m in mods:
    parts = importlib.import_module('valdarno.' + m).build(spec, ctx)
    print(m, {k: sum(len(o.data.polygons) for o in [v, *v.children_recursive] if o.type == 'MESH') for k, v in parts.items()})
stage.studio()
if view == 'back':
    root.rotation_euler = (0, 0, 0)
    for o in list(bpy.data.objects):
        if o.type == 'LIGHT': o.location.z *= -1; stage.aim(o, (0, 0, 0))
else:
    stage.floor(-60)
loc, to, lens = stage.VIEWS[view]
stage.camera(loc, to, lens)
os.nice(5)
stage.render(out, px, spp=spp)
