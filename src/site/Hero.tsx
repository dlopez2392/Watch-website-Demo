import { useEffect } from 'react';
import { scrollToId } from '../lib/motion';
import { setSun } from '../lib/sun';
import { isStill } from '../lib/stillness';
import { SHEET } from './copy';
import Scene from './Scene';

export default function Hero() {
  // the page opens at first light, and the morning arrives once by itself
  useEffect(() => {
    if (isStill()) return setSun(0.3);
    let t0 = 0;
    let raf = 0;
    const run = (now: number) => {
      t0 ||= now;
      const k = Math.min(1, (now - t0) / 5200);
      setSun(0.03 + 0.3 * (1 - Math.pow(1 - k, 2.4)));
      if (k < 1) raf = requestAnimationFrame(run);
    };
    const start = setTimeout(() => (raf = requestAnimationFrame(run)), 500);
    const stop = () => {
      clearTimeout(start);
      cancelAnimationFrame(raf);
    };
    const events = ['pointermove', 'touchstart', 'wheel', 'keydown'] as const;
    events.forEach((e) => window.addEventListener(e, stop, { passive: true, once: true }));
    return () => {
      stop();
      events.forEach((e) => window.removeEventListener(e, stop));
    };
  }, []);

  return (
    <section className="hero" id="top" data-tone="serena" aria-labelledby="hero-h">
      <Scene id="hero" eager alt={`The name Valdarno cut into grey stone. ${SHEET.codice.alt}`} />
      <div className="hero-copy">
        <h1 id="hero-h">
          <span className="sr-only">Valdarno. </span>Mechanical watches, made in Florence to be seen by daylight.
        </h1>
        <p className="hero-hint">
          <span className="only-mouse">Move across the stone. You are holding the sun.</span>
          <span className="only-touch">Scroll, and the sun moves.</span>
        </p>
        <a
          className="go"
          href="#watches"
          onClick={(e) => {
            e.preventDefault();
            scrollToId('watches');
          }}
        >
          See the four watches
        </a>
      </div>
    </section>
  );
}
