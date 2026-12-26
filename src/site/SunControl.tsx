import { useRef, useState } from 'react';
import { holdSun, setKeyed, sunHour, sunWords, useActive, useKeyed, useSun } from '../lib/sun';

const W = 220;
const H = 46;
const at = (t: number): [number, number] => [14 + t * (W - 28), H - 12 - Math.sin(Math.PI * t) * (H - 26)];

/** The sun on its arc, for the hand. Present whenever the picture on screen can be relit. */
export default function SunControl() {
  const t = useSun();
  const active = useActive();
  const keyed = useKeyed();
  const svg = useRef<SVGSVGElement>(null);
  const [held, setHeld] = useState(false);

  const drag = (e: React.PointerEvent) => {
    const r = svg.current!.getBoundingClientRect();
    holdSun(((e.clientX - r.left) / r.width) * (W / (W - 28)) - 14 / (W - 28));
  };
  const [x, y] = at(t);
  return (
    <div className="sun" data-on={active !== null} data-scene={active} data-held={held} data-keyed={keyed} aria-hidden="true">
      <div
        className="sun-slider"
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          setHeld(true);
          drag(e);
        }}
        onPointerMove={(e) => held && drag(e)}
        onPointerUp={() => setHeld(false)}
        onPointerCancel={() => setHeld(false)}
      >
        <svg ref={svg} viewBox={`0 0 ${W} ${H}`} width={W} height={H}>
          <path d={`M${Array.from({ length: 41 }, (_, i) => at(i / 40).map((n) => n.toFixed(1)).join(' ')).join('L')}`} />
          <circle cx={x} cy={y} r={held ? 11 : 9} />
        </svg>
        <span className="sun-hour">{sunHour(t)}</span>
      </div>
    </div>
  );
}

/** The same sun for the keyboard and the screen reader: one in every picture that can be relit, in reading order. */
export function SunRange() {
  const t = useSun();
  return (
    <input
      className="sr-only"
      type="range"
      min={0}
      max={100}
      step={2}
      value={Math.round(t * 100)}
      aria-label="Move the sun"
      aria-valuetext={sunWords(t)}
      onChange={(e) => holdSun(Number(e.target.value) / 100)}
      onFocus={() => setKeyed(true)}
      onBlur={() => setKeyed(false)}
    />
  );
}
