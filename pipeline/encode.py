"""$BL pipeline/encode.py [scene ...]   pipeline/out PNG frames -> public/scenes AVIF, stills, thumbnails and src/scenes.json"""
import glob, json, os, sys
import pillow_avif  # noqa: F401
from concurrent.futures import ProcessPoolExecutor
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BEST = {'hero': .30, 'floor': .30, 'codice': .30, 'lungarno': .34, 'tirreno': .30, 'doppiofuso': .30, 'calibre': 0, 'finish': .34, 'blue': .34}
CENTRE = {'codice': .755, 'tirreno': .755, 'lungarno': .235, 'doppiofuso': .237}  # where the watch lies in its picture, for the thumbnail
Q = {'wide': 52, 'tall': 50}


LIFT = {'lungarno': 1.16}  # the white marble came out a little grey: midtones up, black and white held


NOTTE = (16, 21, 20, 255)  # --notte in the stylesheet: the calibre is rendered without a ground and laid on the page's own


def flat(src):
    im = Image.open(src).convert('RGBA')
    k = LIFT.get(src.split(os.sep)[-3])
    if k: im = im.point([round(255 * (i / 255) ** (1 / k)) for i in range(256)] * 3 + list(range(256)))
    ground = Image.new('RGBA', im.size, NOTTE)
    ground.alpha_composite(im)
    return ground.convert('RGB')


def one(job):
    src, dst, size, q = job
    im = flat(src)
    if im.size != tuple(size): im = im.resize(size, Image.LANCZOS)
    im.save(dst, quality=q, speed=5)
    return os.path.getsize(dst)


def main():
    meta_path = f'{ROOT}/src/scenes.json'
    meta = json.load(open(meta_path))
    jobs = []
    for name in sys.argv[1:] or [d for d in os.listdir(f'{ROOT}/pipeline/out') if d in meta]:
        for shape in ('wide', 'tall'):
            src = sorted(glob.glob(f'{ROOT}/pipeline/out/{name}/{shape}/[0-9][0-9][0-9].png'))
            if not src: continue
            dst = f'{ROOT}/public/scenes/{name}/{shape}'
            os.makedirs(dst, exist_ok=True)
            for f in glob.glob(dst + '/*'): os.remove(f)
            size = Image.open(src[0]).size
            jobs += [(s, f'{dst}/{i:03d}.avif', size, Q[shape]) for i, s in enumerate(src)]
            best = round(BEST[name] * (len(src) - 1))
            meta[name][shape] = dict(w=size[0], h=size[1], n=len(src), best=best)
            flat(src[best]).save(f'{dst}/best.webp', quality=78, method=6)  # for browsers without AVIF
            if shape == 'wide':
                im = flat(src[best])
                im.save(f'{ROOT}/public/scenes/{name}/still.avif', quality=60)
                im.save(f'{ROOT}/public/scenes/{name}/still.webp', quality=78, method=6)
                w, h = im.size
                x = round(CENTRE.get(name, .5) * w); r = round(h * .42)
                im.crop((x - r, h // 2 - r, x + r, h // 2 + r)).resize((200, 200), Image.LANCZOS).save(f'{ROOT}/public/scenes/{name}/thumb.webp', quality=82)
    with ProcessPoolExecutor(4) as ex: total = sum(ex.map(one, jobs))
    json.dump(meta, open(meta_path, 'w'), indent=2)
    print(f'{len(jobs)} frames, {total / 1e6:.1f} MB')


if __name__ == '__main__': main()
