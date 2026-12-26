import Lenis from 'lenis';
import { isStill, onStill } from './stillness';

let lenis: Lenis | null = null;

/** Slightly weighted scrolling, so that scroll-driven pictures move evenly under a stepped mouse wheel. */
export function initScroll(): () => void {
  const apply = (still: boolean) => {
    lenis?.destroy();
    lenis = still ? null : new Lenis({ lerp: 0.11, smoothWheel: true, autoRaf: true, allowNestedScroll: true });
  };
  apply(isStill());
  const off = onStill(apply);
  return () => {
    off();
    lenis?.destroy();
    lenis = null;
  };
}

function glide(to: HTMLElement | number) {
  if (lenis) lenis.scrollTo(to, { duration: 1.4, easing: (t) => 1 - Math.pow(1 - t, 4) });
  else if (typeof to === 'number') window.scrollTo({ top: to, behavior: 'instant' });
  else to.scrollIntoView();
}
export const scrollToY = (y: number) => glide(y);

/** Go to a section, and leave a step behind for the Back button. */
export function scrollToId(id: string) {
  const el = document.getElementById(id);
  if (!el) return;
  if (location.hash !== `#${id}`) history.pushState(null, '', `#${id}`);
  glide(el);
  if (el.tabIndex < 0) el.tabIndex = -1;
  el.focus({ preventScroll: true });
}

/** Drawings lay themselves down stroke by stroke when they come into view, then start running (`data-drawn`). */
export function initPlates(root: ParentNode): () => void {
  const plates = [...root.querySelectorAll<SVGSVGElement>('svg[data-plate]')];
  const timers: number[] = [];
  const done = (svg: SVGSVGElement) => {
    svg.classList.remove('will-draw', 'is-drawing');
    svg.setAttribute('data-drawn', 'true');
  };
  const io = new IntersectionObserver(
    (es) => {
      for (const e of es) {
        if (!e.isIntersecting) continue;
        const svg = e.target as SVGSVGElement;
        io.unobserve(svg);
        const strokes = svg.querySelectorAll<SVGElement>('[data-draw]');
        strokes.forEach((s, i) => (s.style.transitionDelay = `${((i / strokes.length) * 1.3).toFixed(2)}s`));
        svg.classList.add('is-drawing');
        timers.push(window.setTimeout(() => svg.setAttribute('data-drawn', 'true'), 2700));
      }
    },
    { threshold: 0.3 },
  );
  const finish = (still: boolean) => still && (io.disconnect(), plates.forEach(done));
  if (isStill()) finish(true);
  else plates.forEach((s) => (s.classList.add('will-draw'), io.observe(s)));
  const off = onStill(finish);
  return () => {
    off();
    io.disconnect();
    timers.forEach(clearTimeout);
  };
}
