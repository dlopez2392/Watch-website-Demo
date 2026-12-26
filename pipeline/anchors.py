"""$BL pipeline/anchors.py   Where the named parts of the calibre sit in every frame -> src/calibre-anchors.json (x, y as 0..1 of the picture)"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
from valdarno import common, scenes

SIZE = {'wide': (1200, 1200, 64), 'tall': (900, 1200, 48)}
out = {}
for shape, (w, h, n) in SIZE.items():
    common.reset()
    bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y = w, h
    s = scenes.calibre(shape)
    out[shape] = {p: [] for p in ('barrel', 'thirdWheel', 'escapeWheel', 'balance')}
    for i in range(n):
        s(i / (n - 1))
        for p, a in out[shape].items(): a.append(s.anchor(p))
json.dump(out, open(os.path.join(common.ROOT, '..', 'src', 'calibre-anchors.json'), 'w'), separators=(',', ':'))
print({k: {p: (a[0], a[-1]) for p, a in v.items()} for k, v in out.items()})
