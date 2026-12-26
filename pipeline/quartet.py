"""$BL pipeline/quartet.py <out.png> <px-wide> <spp> [t] [--threads n]   the four watches side by side, each on its own stone"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
from valdarno import common, stage, stones, dial, scenes

out, px, spp = os.path.abspath(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
t = float(sys.argv[4]) if len(sys.argv) > 4 and not sys.argv[4].startswith('--') else .3
th = int(sys.argv[sys.argv.index('--threads') + 1]) if '--threads' in sys.argv else 4
common.reset()
W, group, parts = 74, common.empty('stones'), []
for i, (wid, stone) in enumerate((('codice', stones.pietra_serena), ('lungarno', stones.marmo), ('tirreno', stones.ardesia_bagnata), ('doppiofuso', stones.verde_prato))):
    x = (i - 1.5) * W
    o = stone((W - .5, 300), **({'seat': (0, 2, 0)} if wid == 'tirreno' else {}))
    o.location.x += x; o.parent = group
    _, w, _ = scenes.place(wid, x, 2, 0)
    parts += [(n, p) for n, p in w.items() if not (wid == 'tirreno' and n == 'bezel')]


class All:
    def items(self): return parts


scenes.shoot(W * 4 - 6, (0, -.30, .95), (0, 0, 0), 90, 11)
scenes.Sun(low=13, high=56, sun=5.0, sky=.36, metal=.55, fill=.09, stone=group, watch=All(), mirror=.22, gloss=False)(t)
h = round(px * 9 / 16)
dial.fit_to_camera(px)
stage.render(out, px, h, spp=spp, threads=th)
