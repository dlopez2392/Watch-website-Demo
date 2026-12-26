import { useEffect, useMemo, useRef, useState } from 'react';
import { PlateEscapement, PlateTrain } from '../plates/plates';
import { useShape } from './Scene';
import Scene from './Scene';
import { initPlates, scrollToY } from '../lib/motion';
import anchors from '../calibre-anchors.json';

/**
 * The movement comes apart as the page is scrolled, and each part is read when it lies open: from the balance, which comes
 * away first, back to the spring that drives it. `at` is where in the sequence a step is read.
 */
const STEPS: { at: number; part: string; mark: string; title: string; text: string }[] = [
  { at: 0, part: '', mark: 'Whole', title: 'Calibre V.31', text: '142 parts, 5.9 mm thick. We draw it, cut it and finish it here, and it goes into three of the four watches.' },
  { at: 0.36, part: 'balance', mark: 'Balance', title: 'The balance', text: 'A wheel 10 mm across swings 270 degrees each way, three times a second. Fourteen gold screws round its rim bring it into balance; the regulator above it sets the rate.' },
  { at: 0.77, part: 'escapeWheel', mark: 'Escapement', title: 'The escapement', text: 'Two ruby pallets take turns to stop this wheel and let it go. It happens six times a second, half a tooth at a time, and it is the tick you hear.' },
  { at: 0.88, part: 'thirdWheel', mark: 'Train', title: 'The train', text: 'Four wheels turn the slow push of the spring into speed. The barrel goes round once in eight hours, the last wheel once a minute.' },
  { at: 0.99, part: 'barrel', mark: 'Spring', title: 'The spring', text: 'This drum holds 420 mm of steel ribbon. Thirty turns of the crown wind it, and it takes fifty hours to run down.' },
];
const LEAD = 0.09;
/** Scroll to sequence: the first two thirds open quickly, the rest leaves time to read. */
const open = (p: number) => (p < 0.4 ? (p / 0.4) * 0.66 : Math.min(1, 0.66 + ((p - 0.4) / 0.5) * 0.34));
const scrollFor = (v: number) => (v < 0.66 ? (v / 0.66) * 0.4 : 0.4 + ((v - 0.66) / 0.34) * 0.5);

type Anchors = Record<'wide' | 'tall', Record<string, [number, number][]>>;

export default function Calibre() {
  const track = useRef<HTMLDivElement>(null);
  const drawings = useRef<HTMLDivElement>(null);
  const dot = useRef<SVGGElement>(null);
  const [step, setStep] = useState(0);
  const shape = useShape();
  const tall = shape === 'tall' ? 133.333 : 100;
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
      const v = open(p);
      if (v === shown) return;
      shown = v;
      subs.current.forEach((f) => f(v));
      let i = 0;
      STEPS.forEach((s, k) => v >= s.at - LEAD && (i = k));
      setStep(i);
      const pts = (anchors as unknown as Anchors)[shape]?.[STEPS[i].part];
      if (dot.current) {
        dot.current.style.opacity = pts ? '1' : '0';
        if (pts) {
          const x = v * (pts.length - 1);
          const a = pts[Math.floor(x)];
          const b = pts[Math.ceil(x)];
          const k = x % 1;
          dot.current.setAttribute('transform', `translate(${(a[0] + (b[0] - a[0]) * k) * 100} ${(a[1] + (b[1] - a[1]) * k) * tall})`);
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
  }, [shape, tall]);

  const go = (i: number) => {
    const el = track.current!;
    const top = el.getBoundingClientRect().top + window.scrollY;
    scrollToY(top + scrollFor(STEPS[i].at) * (el.offsetHeight - window.innerHeight));
  };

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
            <svg className="calibre-dot" viewBox={`0 0 100 ${tall}`} aria-hidden="true">
              <g ref={dot}>
                <circle r="1.5" />
                <path d="M-1.5 0H-100" />
              </g>
            </svg>
          </div>
          <div className="calibre-marks" role="group" aria-label="Parts of the movement">
            {STEPS.map((s, i) => (
              <button key={s.mark} type="button" aria-current={i === step ? 'step' : undefined} onClick={() => go(i)}>
                <span>{s.mark}</span>
              </button>
            ))}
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
          <h3>
            The same parts, drawn<span className="live-note">, and running</span>.
          </h3>
          <p>The gear teeth, the angles and the ratios are the ones we cut. <span className="live-note">The wheels keep your local time; the escapement runs at an eighth of its speed, so that you can follow it.</span></p>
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
