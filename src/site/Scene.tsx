import { useEffect, useRef, useState } from 'react';
import { onSun, scrollSun, clearActive, isActive, pointSun, setActive, sunValue } from '../lib/sun';
import { isStill } from '../lib/stillness';
import { SunRange } from './SunControl';
import scenes from '../scenes.json';

/**
 * A path-traced picture whose light can be moved. The frames are one photograph taken at many hours; the two nearest
 * hours are blended, which for light is not a trick but arithmetic. Frames load coarse to fine, so the control answers
 * at once and gets smoother as the rest arrive.
 */
export type SceneId = keyof typeof scenes;
interface Shot {
  w: number;
  h: number;
  n: number;
  best: number;
}
type Meta = Record<'wide' | 'tall', Shot>;

/** Decoded pictures are large, so only this many bytes of them are kept per scene; the rest wait compressed. */
const DECODED = 150e6;
const thrifty = () => (navigator as { connection?: { saveData?: boolean } }).connection?.saveData === true;

const file = (id: string, shape: string, i: number) => `/scenes/${id}/${shape}/${String(i).padStart(3, '0')}.avif`;

/** The relightable pictures in the order they are met. */
const PATH: SceneId[] = ['hero', 'floor', 'codice', 'lungarno', 'tirreno', 'doppiofuso', 'finish', 'blue'];
export const touch = () => window.matchMedia('(pointer: coarse)').matches;

/** 0, n-1, then halves, quarters... */
function order(n: number, first: number): number[] {
  const out = [...new Set([first, 0, n - 1])];
  const seen = new Set(out);
  for (let step = Math.ceil(n / 2); step >= 1; step = step === 1 ? 0 : Math.ceil(step / 2)) {
    for (let i = 0; i < n; i += step) if (!seen.has(i)) (seen.add(i), out.push(i));
    if (step === 1) break;
  }
  return out;
}

const TALL = '(max-aspect-ratio: 4/5)';
export function useShape(): 'wide' | 'tall' {
  const q = TALL;
  const [tall, set] = useState(() => window.matchMedia(q).matches);
  useEffect(() => {
    const m = window.matchMedia(q);
    const f = () => set(m.matches);
    m.addEventListener('change', f);
    return () => m.removeEventListener('change', f);
  }, []);
  return tall ? 'tall' : 'wide';
}

export default function Scene({
  id,
  alt,
  eager = false,
  progress,
  focus = '50% 50%',
}: {
  id: SceneId;
  alt: string;
  eager?: boolean;
  /** drives the frames instead of the sun (for sequences that belong to the scroll) */
  progress?: (listen: (v: number) => void) => () => void;
  focus?: string;
}) {
  const meta = scenes[id] as unknown as Meta;
  const shape = useShape();
  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [live, setLive] = useState(false);

  useEffect(() => {
    const el = box.current;
    const cv = canvas.current;
    if (!el || !cv) return;
    const g = cv.getContext('2d', { alpha: false });
    if (!g) return;
    setLive(false);
    const { w, h, n } = meta[shape];
    cv.width = w;
    cv.height = h;
    const files: (Blob | undefined)[] = new Array(n);
    const pics = new Map<number, ImageBitmap>();
    const decoding = new Set<number>();
    const room = Math.max(8, Math.floor((touch() ? DECODED / 2 : DECODED) / (w * h * 4)));
    let dead = false;
    let near = false;
    let seen = false;
    let loading = false;
    let v = progress ? 0 : sunValue();
    let x = v * (n - 1); // where the picture is, in frames: it follows the sun, then settles on a whole one
    let raf = 0;
    let rest = 0;
    let drawn = '';

    const nearest = (i: number, dir: 1 | -1) => {
      for (let k = i; k >= 0 && k < n; k += dir) if (pics.has(k)) return k;
      return -1;
    };
    const paint = () => {
      let a = nearest(Math.floor(x), -1);
      let b = nearest(Math.ceil(x), 1);
      if (a < 0) a = b;
      if (b < 0) b = a;
      if (a < 0) return;
      let mix = a === b ? 0 : (x - a) / (b - a);
      if (progress) mix = Math.round(mix); // moving parts are cut from frame to frame; only light may be mixed
      const key = `${a}/${b}/${mix.toFixed(3)}`;
      if (key === drawn) return;
      drawn = key;
      g.globalAlpha = 1;
      g.drawImage(pics.get(mix > 0.998 ? b : a)!, 0, 0, w, h);
      if (mix > 0.002 && mix < 0.998) {
        g.globalAlpha = mix;
        g.drawImage(pics.get(b)!, 0, 0, w, h);
      }
    };
    const decode = (i: number) => {
      const f = files[i];
      if (!f || pics.has(i) || decoding.has(i) || dead || !near) return;
      decoding.add(i);
      createImageBitmap(f)
        .then((p) => {
          decoding.delete(i);
          if (dead || !near) return p.close();
          pics.set(i, p);
          while (pics.size > room) {
            let far = -1;
            pics.forEach((_, k) => (far < 0 || Math.abs(k - x) > Math.abs(far - x)) && (far = k));
            pics.get(far)!.close();
            pics.delete(far);
          }
          drawn = '';
          paint();
          if (pics.size >= Math.min(3, n)) setLive(true);
        })
        .catch(() => decoding.delete(i));
    };
    const want = () => {
      const c = Math.round(x);
      for (let d = 0; d <= Math.floor(room / 2) - 1; d++) {
        if (decoding.size > 4) break;
        decode(c + d);
        if (d) decode(c - d);
      }
    };
    const settle = () => {
      const to = Math.round(x);
      x = Math.abs(to - x) < 0.01 ? to : x + (to - x) * 0.18;
      paint();
      raf = x === to ? 0 : requestAnimationFrame(settle);
    };
    const follow = (t: number) => {
      v = t;
      x = v * (n - 1);
      cancelAnimationFrame(raf);
      clearTimeout(rest);
      raf = 0;
      if (!seen) return;
      want();
      paint();
      if (!progress) rest = window.setTimeout(() => (raf = requestAnimationFrame(settle)), 160);
    };

    const load = async () => {
      if (loading) return;
      loading = true;
      let list = order(n, Math.round(v * (n - 1)));
      if (thrifty()) list = list.slice(0, Math.ceil(n / 4));
      list = list.filter((i) => !files[i]);
      let count = 0;
      const worker = async () => {
        while (list.length && !dead && near) {
          const i = list.shift()!;
          try {
            const r = await fetch(file(id, shape, i), { priority: count < 3 ? 'high' : 'low' } as RequestInit);
            if (!r.ok) continue;
            files[i] = await r.blob();
            if (++count <= 6 || Math.abs(i - x) < room / 2) decode(i);
          } catch {
            /* a missing hour is bridged by its neighbours */
          }
        }
      };
      await Promise.all([worker(), worker(), worker(), worker()]);
      loading = false; // whatever failed is asked for again on the next visit
    };
    /** Far from the window: keep the files, let go of the pictures. */
    const sleep = () => {
      pics.forEach((p) => p.close());
      pics.clear();
      drawn = '';
      setLive(false);
    };

    const stop = (progress ?? onSun)(follow);
    const ioNear = new IntersectionObserver(([e]) => ((near = e.isIntersecting) ? (load(), want()) : sleep()), { rootMargin: '100% 0px' });
    const ioSeen = new IntersectionObserver(
      ([e]) => {
        seen = e.isIntersecting;
        if (seen) follow(v);
      },
      { rootMargin: '10%' },
    );
    // where the words stand under the picture, the sun leaves before they arrive
    const apart = el.closest('.cut') !== null;
    const byScroll = !progress && touch();
    const ioMid = new IntersectionObserver((es) => {
      if (progress) return;
      if (!es[es.length - 1].isIntersecting) return clearActive(id);
      setActive(id);
      if (byScroll && id !== 'hero') passing(); // reached by a jump, there may be no further scroll to set the light
    }, { rootMargin: apart ? '-88% 0px -12% 0px' : '-50% 0px -50% 0px' });
    const passing = () => {
      if (!isActive(id) || isStill()) return;
      const r = el.getBoundingClientRect();
      const t = Math.min(1, Math.max(0, (window.innerHeight / 2 - r.top) / r.height));
      // every second stone is crossed the other way, so the light runs on from one to the next without a jump
      const back = PATH.indexOf(id) % 2 === 1;
      const u = back ? 1 - t : t;
      // a picture in the middle of the window stands in the light of eleven o'clock; noon and evening pass quickly
      scrollSun(u < 0.7 ? 0.08 + (u / 0.7) * 0.34 : 0.42 + ((u - 0.7) / 0.3) * 0.5);
    };
    const online = () => near && load();
    window.addEventListener('online', online);
    if (byScroll) window.addEventListener('scroll', passing, { passive: true });
    ioNear.observe(el);
    ioSeen.observe(el);
    ioMid.observe(el);
    return () => {
      dead = true;
      stop();
      window.removeEventListener('scroll', passing);
      window.removeEventListener('online', online);
      ioNear.disconnect();
      ioSeen.disconnect();
      ioMid.disconnect();
      clearActive(id);
      clearTimeout(rest);
      cancelAnimationFrame(raf);
      pics.forEach((p) => p.close());
    };
  }, [id, shape, meta, progress]);

  // a mouse carries the sun with it; a finger scrolls, so on touch the sun has its own control
  const move = (e: React.PointerEvent) => {
    if (progress || e.pointerType === 'touch') return;
    const r = box.current!.getBoundingClientRect();
    pointSun((e.clientX - r.left) / r.width);
  };

  return (
    <div className="scene" ref={box} onPointerMove={move} data-live={live} style={{ ['--focus' as string]: focus }}>
      <picture>
        <source type="image/avif" media={TALL} srcSet={file(id, 'tall', meta.tall.best)} width={meta.tall.w} height={meta.tall.h} />
        <source type="image/webp" media={TALL} srcSet={`/scenes/${id}/tall/best.webp`} width={meta.tall.w} height={meta.tall.h} />
        <source type="image/avif" srcSet={file(id, 'wide', meta.wide.best)} />
        <img src={`/scenes/${id}/wide/best.webp`} width={meta.wide.w} height={meta.wide.h} alt={alt} loading={eager ? 'eager' : 'lazy'} fetchPriority={eager ? 'high' : 'auto'} decoding="async" />
      </picture>
      <canvas ref={canvas} aria-hidden="true" />
      {!progress && <SunRange />}
    </div>
  );
}
