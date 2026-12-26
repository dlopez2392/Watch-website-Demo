"""$BL pipeline/film.py <scene> <wide|tall> <frames> <px-wide> <spp> [t,t,t | a:b] [--out dir] [--threads n]
Renders a scene's hours to pipeline/out/<scene>/<shape>/NNN.png. Frames that exist are kept, so it can be stopped and resumed."""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
from valdarno import common, dial, scenes, stage

a = [x for x in sys.argv[1:] if not x.startswith('--')]
opt = {sys.argv[i][2:]: sys.argv[i + 1] for i in range(len(sys.argv) - 1) if sys.argv[i].startswith('--')}
for v in opt.values():
    if v in a: a.remove(v)
name, shape, n, px, spp = a[0], a[1], int(a[2]), int(a[3]), int(a[4])
which = a[5] if len(a) > 5 else f'0:{n}'
idx = range(*[int(x) for x in which.split(':')]) if ':' in which else [int(x) for x in which.split(',')]
RATIO = {'wide': 9 / 16, 'tall': 16 / 9}
out = opt.get('out', os.path.join(common.ROOT, 'out', name, shape))
os.makedirs(out, exist_ok=True)
common.reset()
t0 = time.time()
light = scenes.SCENES[name](shape)
bpy.context.scene.render.use_persistent_data = True
print(f'built {name} {shape} in {time.time() - t0:.1f}s', flush=True)
for i in idx:
    path = os.path.join(out, f'{i:03d}.png')
    if os.path.exists(path): continue
    light(i / max(1, n - 1))
    h = getattr(light, 'ratio', {}).get(shape, RATIO[shape])
    dial.fit_to_camera(max(px, px * h))
    stage.render(path + '.part.png', px, round(px * h), spp=spp, threads=int(opt.get('threads', 4)), transparent=getattr(light, 'transparent', False), noise=float(opt.get('noise', .05)))
    os.replace(path + '.part.png', path)
    sys.stdout.flush()
