import Lenis from 'lenis';
import { prefersReducedMotion } from './env';

let lenis: Lenis | null = null;

/** Slightly weighted scrolling, so that scroll-driven pictures move evenly under a stepped mouse wheel. */
export function initScroll(): () => void {
  if (prefersReducedMotion()) return () => {};
  lenis = new Lenis({ lerp: 0.11, smoothWheel: true, autoRaf: true });
  return () => {
    lenis?.destroy();
    lenis = null;
  };
}

export function scrollToId(id: string) {
  const el = document.getElementById(id);
  if (!el) return;
  if (lenis) lenis.scrollTo(el, { duration: 1.4, easing: (t) => 1 - Math.pow(1 - t, 4) });
  else el.scrollIntoView();
  if (el.tabIndex < 0) el.tabIndex = -1;
  el.focus({ preventScroll: true });
}

/** Drawings lay themselves down stroke by stroke when they come into view, then start running (`data-drawn`). */
export function initPlates(root: ParentNode): () => void {
  if (prefersReducedMotion()) return () => {};
  const timers: number[] = [];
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
  root.querySelectorAll<SVGSVGElement>('svg[data-plate]').forEach((s) => (s.classList.add('will-draw'), io.observe(s)));
  return () => {
    io.disconnect();
    timers.forEach(clearTimeout);
  };
}
