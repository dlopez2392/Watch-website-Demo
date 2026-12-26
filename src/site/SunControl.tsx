import { useRef, useState } from 'react';
import { holdSun, sunHour, sunWords, useActive, useSun } from '../lib/sun';

const W = 220;
const H = 46;
const at = (t: number): [number, number] => [14 + t * (W - 28), H - 12 - Math.sin(Math.PI * t) * (H - 26)];

/** The sun on its arc. Present whenever the picture on screen can be relit. */
export default function SunControl() {
  const t = useSun();
  const active = useActive();
  const svg = useRef<SVGSVGElement>(null);
  const [held, setHeld] = useState(false);

  const drag = (e: React.PointerEvent) => {
    const r = svg.current!.getBoundingClientRect();
    holdSun(((e.clientX - r.left) / r.width) * (W / (W - 28)) - 14 / (W - 28));
  };
  const key = (e: React.KeyboardEvent) => {
    const step = e.shiftKey ? 0.1 : 0.03;
    const to: Record<string, number> = { ArrowRight: t + step, ArrowUp: t + step, ArrowLeft: t - step, ArrowDown: t - step, PageUp: t + 0.15, PageDown: t - 0.15, Home: 0, End: 1 };
    if (!(e.key in to)) return;
    e.preventDefault();
    holdSun(to[e.key]);
  };
  const [x, y] = at(t);
  return (
    <div className="sun" data-on={active !== null} data-scene={active} data-held={held}>
      <div
        className="sun-slider"
        role="slider"
        tabIndex={active === null ? -1 : 0}
        aria-label="Move the sun"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(t * 100)}
        aria-valuetext={sunWords(t)}
        onKeyDown={key}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          setHeld(true);
          drag(e);
        }}
        onPointerMove={(e) => held && drag(e)}
        onPointerUp={() => setHeld(false)}
        onPointerCancel={() => setHeld(false)}
      >
        <svg ref={svg} viewBox={`0 0 ${W} ${H}`} width={W} height={H} aria-hidden="true">
          <path d={`M${Array.from({ length: 41 }, (_, i) => at(i / 40).map((n) => n.toFixed(1)).join(' ')).join('L')}`} />
          <circle cx={x} cy={y} r={held ? 11 : 9} />
        </svg>
        <span className="sun-hour">{sunHour(t)}</span>
      </div>
    </div>
  );
}
