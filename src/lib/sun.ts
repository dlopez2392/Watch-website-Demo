import { useSyncExternalStore } from 'react';
import { isStill } from './stillness';

/**
 * The one control on the page. `target` is where the visitor has put the sun (0 = first light, 1 = last light);
 * `value` follows it with a little weight. Scenes and the live watch read `value` every frame.
 */
type Frame = (value: number) => void;
let target = 0.16;
let value = 0.16;
let raf = 0;
let last = 0;
const frames = new Set<Frame>();
const slow = new Set<() => void>();
let shown = Math.round(target * 100);

function tick(now: number) {
  const dt = Math.min(0.05, (now - last) / 1000 || 0.016);
  last = now;
  value = isStill() ? target : value + (target - value) * (1 - Math.exp(-dt * 5.5));
  if (Math.abs(target - value) < 0.0004) value = target;
  frames.forEach((f) => f(value));
  raf = value === target ? 0 : requestAnimationFrame(tick);
}

export function setSun(t: number) {
  target = Math.min(1, Math.max(0, t));
  if (!raf) {
    last = performance.now();
    raf = requestAnimationFrame(tick);
  }
  const s = Math.round(target * 100);
  if (s !== shown) {
    shown = s;
    slow.forEach((f) => f());
  }
}
let heldAt = -1e9;
/** Moved by hand on the control: the scroll leaves it alone for a while. */
export function holdSun(t: number) {
  heldAt = performance.now();
  setSun(t);
}
/** Carried by the mouse across a picture. A light set by hand is left where it was put for a while. */
export function pointSun(t: number) {
  if (performance.now() - heldAt > 6000) setSun(t);
}
/** Moved by scrolling past a scene, where there is no mouse to carry it. */
export function scrollSun(t: number) {
  if (performance.now() - heldAt > 6000) setSun(t);
}
export const sunValue = () => value;

/** Called on every frame in which the light moves, and once at the start. */
export function onSun(f: Frame): () => void {
  frames.add(f);
  f(value);
  return () => frames.delete(f);
}

/** The target in whole hundredths, for the control itself. */
export const useSun = () => useSyncExternalStore((f) => (slow.add(f), () => slow.delete(f)), () => shown / 100, () => 0.16);

/** Whether the sun is low enough for a white stone to have gone grey. */
export const useDusk = () => useSyncExternalStore((f) => (slow.add(f), () => slow.delete(f)), () => shown < 11 || shown > 89, () => false);

/** The sun crosses the page between seven in the morning and seven in the evening. */
export function sunHour(t: number): string {
  const m = Math.round((7 + t * 12) * 12) * 5;
  return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, '0')}`;
}
export function sunWords(t: number): string {
  const where = t < 0.25 ? 'low, from the left' : t < 0.42 ? 'climbing, from the left' : t < 0.58 ? 'high' : t < 0.75 ? 'falling, from the right' : 'low, from the right';
  return `${sunHour(t)}, ${where}`;
}

/** The scene that owns the light just now: the one nearest the middle of the window. */
let active: string | null = null;
const activeSubs = new Set<() => void>();
export function setActive(id: string | null) {
  if (id === active) return;
  active = id;
  activeSubs.forEach((f) => f());
}
export const isActive = (id: string) => active === id;
/** Let go of the light, unless another scene has already taken it. */
export const clearActive = (id: string) => active === id && setActive(null);
export const useActive = () => useSyncExternalStore((f) => (activeSubs.add(f), () => activeSubs.delete(f)), () => active, () => null);

/** The slider in a scene that has the keyboard's attention, so that the sun on screen can show it. */
let keyed = false;
const keyedSubs = new Set<() => void>();
export function setKeyed(v: boolean) {
  keyed = v;
  keyedSubs.forEach((f) => f());
}
export const useKeyed = () => useSyncExternalStore((f) => (keyedSubs.add(f), () => keyedSubs.delete(f)), () => keyed, () => false);
