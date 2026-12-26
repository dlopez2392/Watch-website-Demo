import { useEffect, useMemo, useRef, useState } from 'react';
import { PlateEscapement, PlateTrain } from '../plates/plates';
import { useShape } from './Scene';
import Scene from './Scene';
import { initPlates } from '../lib/motion';
import anchors from '../calibre-anchors.json';

/** The movement comes apart as the page is scrolled. `at` is where in the sequence each step is read. */
const STEPS: { at: number; part: string; title: string; text: string }[] = [
  { at: 0.0, part: '', title: 'Calibre V.31', text: '142 parts in 5.9 millimetres. We draw it, cut it and finish it here, and it goes into three of the four watches.' },
  { at: 0.26, part: 'barrel', title: 'The spring', text: 'Thirty turns of the crown wind 420 millimetres of steel ribbon into this drum. Unwinding takes fifty hours.' },
  { at: 0.48, part: 'thirdWheel', title: 'The train', text: 'Four wheels turn the slow push of the spring into speed. The barrel goes round once in eight hours, the last wheel once a minute.' },
  { at: 0.7, part: 'escapeWheel', title: 'The escapement', text: 'A ruby-tipped fork lets one tooth past, then stops the next. It does this six times a second, and it is the tick you hear.' },
  { at: 0.92, part: 'balance', title: 'The balance', text: 'A wheel of ten millimetres swings 270 degrees each way, three times a second. Fourteen gold screws round its rim set the rate.' },
];

type Anchors = Record<'wide' | 'tall', Record<string, [number, number][]>>;

export default function Calibre() {
  const track = useRef<HTMLDivElement>(null);
  const drawings = useRef<HTMLDivElement>(null);
  const dot = useRef<SVGGElement>(null);
  const [step, setStep] = useState(0);
  const shape = useShape();
  const subs = useRef(new Set<(v: number) => void>());
  const progress = useMemo(() => (f: (v: number) => void) => (subs.current.add(f), () => void subs.current.delete(f)), []);

  useEffect(() => {
    let raf = 0;
    let shown = -1;
    const read = () => {
      raf = 0;
      const el = track.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      const p = Math.min(1, Math.max(0, -r.top / Math.max(1, r.height - window.innerHeight)));
      const v = Math.min(1, p / 0.9);
      if (v === shown) return;
      shown = v;
      subs.current.forEach((f) => f(v));
      let i = 0;
      STEPS.forEach((s, k) => v >= s.at - 0.09 && (i = k));
      setStep(i);
      const pts = (anchors as unknown as Anchors)[shape]?.[STEPS[i].part];
      if (dot.current) {
        dot.current.style.opacity = pts ? '1' : '0';
        if (pts) {
          const x = v * (pts.length - 1);
          const a = pts[Math.floor(x)];
          const b = pts[Math.ceil(x)];
          const k = x % 1;
          dot.current.setAttribute('transform', `translate(${(a[0] + (b[0] - a[0]) * k) * 100} ${(a[1] + (b[1] - a[1]) * k) * 100})`);
        }
      }
    };
    const on = () => (raf ||= requestAnimationFrame(read));
    read();
    window.addEventListener('scroll', on, { passive: true });
    window.addEventListener('resize', on);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('scroll', on);
      window.removeEventListener('resize', on);
    };
  }, [shape]);

  useEffect(() => initPlates(drawings.current!), []);

  return (
    <section className="calibre" id="calibre" data-tone="dark" aria-labelledby="calibre-h">
      <h2 className="sr-only" id="calibre-h">
        The movement
      </h2>
      <div className="calibre-track" ref={track}>
        <div className="calibre-stage">
          <div className="calibre-pic">
            <Scene id="calibre" progress={progress} alt="The Calibre V.31 seen from the back: striped nickel-silver bridges, ruby bearings, blued screws and a golden balance. As the page scrolls it comes apart layer by layer." />
            <svg className="calibre-dot" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
              <g ref={dot}>
                <circle r="1.5" />
                <path d="M-1.5 0H-100" />
              </g>
            </svg>
          </div>
          <ol className="calibre-steps">
            {STEPS.map((s, i) => (
              <li key={s.title} data-on={i === step}>
                <h3>{s.title}</h3>
                <p>{s.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </div>

      <div className="drawings" data-tone="light" ref={drawings}>
        <header>
          <h3>The same parts, drawn, and running.</h3>
          <p>The gear teeth, the angles and the ratios are the ones we cut. The wheels keep your local time; the escapement runs at an eighth of its speed, so that you can follow it.</p>
        </header>
        <div className="drawing is-train">
          <PlateTrain />
        </div>
        <div className="drawing is-escapement">
          <PlateEscapement />
        </div>
      </div>
    </section>
  );
}
