import { useEffect, useRef, type ReactNode, type Ref } from 'react';
import {
  AX,
  BALANCE_R,
  BANKING,
  DEG,
  ESCAPE_R,
  GEAR,
  HAIRSPRING,
  MAINSPRING,
  PLATE_R,
  TAU,
  add,
  angleTo,
  barrelBridgeSegs,
  cockSegs,
  dist,
  escapeOutline,
  gearOutline,
  pitchR,
  polar,
  ptsToPath,
  segsToPoints,
  spiral,
  trainAt,
  trainBridgeSegs,
  translatePts,
  type Gear,
  type P2,
} from '../lib/calibre';
import { prefersReducedMotion } from '../lib/env';
import { onFrame } from '../lib/frame';
import { isStill } from '../lib/stillness';

/**
 * Plates are drawn in millimetres from the calibre's own data, the same numbers the
 * WebGL watch is built from. Strokes marked `data-draw` lay themselves down on scroll.
 */

const D = { 'data-draw': '', pathLength: 1 } as const;
const F = { 'data-fade': '' } as const;
const W = { c: 0.05, i: 0.085, h: 0.14, s: 0.075 };
const TEN_EIGHT = trainAt(10 * 3600 + 8 * 60 + 36.5);

interface SvgProps {
  viewBox: string;
  label: string;
  children: ReactNode;
  mode?: 'once' | 'scrub';
  className?: string;
  svgRef?: Ref<SVGSVGElement>;
}

export function PlateSvg({ viewBox, label, children, mode = 'once', className = '', svgRef }: SvgProps) {
  return (
    <svg ref={svgRef} className={`plate-svg ${className}`} viewBox={viewBox} data-plate={mode} role="img" aria-label={label}>
      {children}
    </svg>
  );
}

/** Geometry lives in a y-up frame; lettering is placed outside it so it reads the right way round. */
const Up = ({ children }: { children: ReactNode }) => <g transform="scale(1,-1)">{children}</g>;

const Key = ({ at, to, ch, size = 1.15, anchor = 'middle' }: { at: P2; to?: P2; ch: string; size?: number; anchor?: 'start' | 'middle' | 'end' }) => (
  <g {...F}>
    {to && <line className="s" x1={to[0]} y1={-to[1]} x2={at[0]} y2={-at[1]} strokeWidth={W.c} />}
    <text className="key halo" x={at[0] + (anchor === 'start' ? 0.3 : anchor === 'end' ? -0.3 : 0) * size} y={-at[1]} fontSize={size} textAnchor={anchor} dominantBaseline="central">
      {ch}
    </text>
  </g>
);

const Note = ({ at, children, size = 1.05, anchor = 'start', rot = 0 }: { at: P2; children: ReactNode; size?: number; anchor?: 'start' | 'middle' | 'end'; rot?: number }) => (
  <text {...F} className="halo" x={at[0]} y={-at[1]} fontSize={size} textAnchor={anchor} transform={rot ? `rotate(${rot} ${at[0]} ${-at[1]})` : undefined}>
    {children}
  </text>
);

function Wheel({ g, c, phase, hub, rim, spokes, fill = true }: { g: Gear; c: P2; phase: number; hub: number; rim: number; spokes: number; fill?: boolean }) {
  const rimIn = pitchR(g) - g.m * 1.25 - rim;
  return (
    <g>
      <path className={`i ${fill ? 'fill-paper' : ''}`} d={ptsToPath(translatePts(gearOutline(g, { phase }), c))} strokeWidth={W.i} {...D} />
      <circle className="i" cx={c[0]} cy={c[1]} r={rimIn} strokeWidth={W.c} {...D} />
      {Array.from({ length: spokes }, (_, k) => {
        const a = phase + 0.3 + (k / spokes) * TAU;
        const p0 = add(c, polar(hub, a));
        const p1 = add(c, polar(rimIn, a));
        return <line key={k} className="i" x1={p0[0]} y1={p0[1]} x2={p1[0]} y2={p1[1]} strokeWidth={W.i} {...D} />;
      })}
      <circle className="i fill-paper" cx={c[0]} cy={c[1]} r={hub} strokeWidth={W.i} {...D} />
    </g>
  );
}

const Pinion = ({ g, c, phase }: { g: Gear; c: P2; phase: number }) => (
  <path className="i fill-paper" d={ptsToPath(translatePts(gearOutline(g, { phase, add: 0.9, ded: 1.1 }), c))} strokeWidth={W.c} {...D} />
);

const Pivot = ({ c, r = 0.16 }: { c: P2; r?: number }) => <circle className="fill-s" cx={c[0]} cy={c[1]} r={r} {...F} />;

/** A jewel seen in plan: the stone as a red-chalk ring round its pivot. */
const Jewel = ({ c, r = 0.5 }: { c: P2; r?: number }) => (
  <g {...F}>
    <circle className="s" cx={c[0]} cy={c[1]} r={r} strokeWidth={r * 0.2} />
    <circle className="fill-s" cx={c[0]} cy={c[1]} r={r * 0.3} />
  </g>
);

/** Lines that cannot be drawn in one stroke: outlines of what lies on the far side. */
const Hidden = ({ pts, w = W.c, dash = '0.42 0.3' }: { pts: P2[]; w?: number; dash?: string }) => (
  <path className="c" d={ptsToPath(pts)} strokeWidth={w} strokeDasharray={dash} {...F} />
);

const num = (n: number, d = 1) => n.toFixed(d);

/**
 * A dimension as a draughtsman leaves it, in red chalk: extension lines from the two points, the
 * dimension line between them at `off` to the left of a→b, and the figure written along it.
 */
function Dim({ a, b, off, label, size = 0.6, gap = 0.55 }: { a: P2; b: P2; off: number; label: string; size?: number; gap?: number }) {
  const dir = angleTo(a, b);
  const n = polar(1, dir + Math.PI / 2);
  const sg = Math.sign(off) || 1;
  const pa: P2 = [a[0] + n[0] * off, a[1] + n[1] * off];
  const pb: P2 = [b[0] + n[0] * off, b[1] + n[1] * off];
  const ext = (p: P2, q: P2): string => `M${p[0] + n[0] * sg * size * 0.3} ${p[1] + n[1] * sg * size * 0.3}L${q[0] + n[0] * sg * size * 0.45} ${q[1] + n[1] * sg * size * 0.45}`;
  const tick = (q: P2) => {
    const t = polar(size * 0.32, dir + Math.PI / 4);
    return `M${q[0] - t[0]} ${q[1] - t[1]}L${q[0] + t[0]} ${q[1] + t[1]}`;
  };
  const mid: P2 = [(pa[0] + pb[0]) / 2 + n[0] * sg * size * gap, (pa[1] + pb[1]) / 2 + n[1] * sg * size * gap];
  let deg = (-dir * 180) / Math.PI;
  if (deg > 90 || deg < -90) deg += 180;
  return (
    <g>
      <g transform="scale(1,-1)">
        <path className="s" d={`${ext(a, pa)}${ext(b, pb)}`} strokeWidth={size * 0.06} {...F} />
        <path className="s" d={`M${pa[0]} ${pa[1]}L${pb[0]} ${pb[1]}${tick(pa)}${tick(pb)}`} strokeWidth={size * 0.09} {...D} />
      </g>
      <text {...F} className="dim halo" x={mid[0]} y={-mid[1]} fontSize={size} textAnchor="middle" dominantBaseline="central" transform={`rotate(${deg} ${mid[0]} ${-mid[1]})`}>
        {label}
      </text>
    </g>
  );
}

/* ------------------------------------------------------------ plates that run */

/** Whatever is wrapped in this turns, slides or swings once the plate has been drawn. */
const Live = ({ id, children }: { id: string; children: ReactNode }) => <g data-live={id}>{children}</g>;

interface Mover {
  /** turn every element with this name about a point; radians, anticlockwise in the plate's own frame */
  spin(id: string, rad: number, about: P2): void;
  /** slide every element with this name */
  shift(id: string, dx: number, dy: number): void;
  all(id: string): Element[];
}

/**
 * Sets a plate in motion. Nothing moves until its lines have finished drawing (the page marks the
 * svg `data-drawn`), nor while it is off screen, nor for a visitor who has asked for less motion.
 * `tick` receives the seconds since the plate began to move and a factor that eases from 0 to 1,
 * so that the drawing leaves its drawn pose gently instead of jumping.
 */
function useLive(tick: (m: Mover, seconds: number, ease: number) => void, always = false) {
  const ref = useRef<SVGSVGElement>(null);
  const fn = useRef(tick);
  fn.current = tick;
  useEffect(() => {
    const svg = ref.current;
    if (!svg || prefersReducedMotion()) return;
    const cache = new Map<string, Element[]>();
    const all = (id: string) => {
      let list = cache.get(id);
      if (!list) cache.set(id, (list = Array.from(svg.querySelectorAll(`[data-live="${id}"]`))));
      return list;
    };
    const mover: Mover = {
      all,
      spin: (id, rad, c) => {
        const v = `rotate(${(rad / DEG).toFixed(2)} ${c[0].toFixed(3)} ${c[1].toFixed(3)})`;
        for (const el of all(id)) el.setAttribute('transform', v);
      },
      shift: (id, dx, dy) => {
        const v = `translate(${dx.toFixed(3)} ${dy.toFixed(3)})`;
        for (const el of all(id)) el.setAttribute('transform', v);
      },
    };
    let visible = false;
    let began = 0;
    const io = new IntersectionObserver(([e]) => (visible = e.isIntersecting), { threshold: 0.12 });
    io.observe(svg);
    // paused time is taken out of the clock, so a plate picks up where it stopped
    let held = 0;
    let last = 0;
    const off = onFrame((now) => {
      const dt = last ? now - last : 0;
      last = now;
      if (isStill()) {
        held += dt;
        return;
      }
      if (!visible || (!always && svg.dataset.drawn !== 'true')) return;
      if (!began) began = now;
      const sec = (now - began - held) / 1000;
      const k = Math.min(1, sec / 1.8);
      fn.current(mover, sec, k * k * (3 - 2 * k));
    });
    return () => {
      io.disconnect();
      off();
    };
  }, [always]);
  return ref;
}

const wrapPi = (a: number) => {
  let x = (a + Math.PI) % TAU;
  if (x < 0) x += TAU;
  return x - Math.PI;
};
const clockNow = () => {
  const d = new Date();
  return d.getHours() * 3600 + d.getMinutes() * 60 + d.getSeconds() + d.getMilliseconds() / 1000;
};

/**
 * Carries a drawing from the pose it was drawn in to the live one by the short way round, and then
 * follows it: `to(key, live, drawn, ease)` returns how far to turn.
 */
function follower() {
  const base = new Map<string, number>();
  return (key: string, live: number, drawn: number, ease: number) => {
    let b = base.get(key);
    if (b === undefined) base.set(key, (b = wrapPi(live - drawn) - live));
    return (live + b) * ease;
  };
}

/** Shown only where the plate actually moves. */
const LiveNote = ({ at, children, size = 0.46, anchor = 'start' }: { at: P2; children: ReactNode; size?: number; anchor?: 'start' | 'middle' | 'end' }) => (
  <text {...F} className="halo live-note" x={at[0]} y={-at[1]} fontSize={size} textAnchor={anchor}>
    {children}
  </text>
);

/* ------------------------------------------------------------ shared parts */

const BEATS = 6; // a second, at 21,600 an hour

const PALLET_OUTLINE: P2[] = [
  [2.78, -0.17], [2.3, -0.17], [2.3, 0.17], [2.78, 0.17], [2.78, 0.5], [2.2, 0.46], [1.85, 0.2], [0.55, 0.22], [0.3, 0.4],
  [-0.55, 1.05], [-0.86, 1.45], [-1.22, 1.16], [-0.75, 0.5], [-0.62, 0],
  [-0.75, -0.5], [-1.22, -1.16], [-0.86, -1.45], [-0.55, -1.05], [0.3, -0.4], [0.55, -0.22], [1.85, -0.2], [2.2, -0.46], [2.78, -0.5],
];
const rot = (p: P2, a: number): P2 => [p[0] * Math.cos(a) - p[1] * Math.sin(a), p[0] * Math.sin(a) + p[1] * Math.cos(a)];
const REST = angleTo(AX.pallet, AX.balance);
const forkAt = (a: number) => PALLET_OUTLINE.map((p) => add(AX.pallet, rot(p, a)));
const stoneAt = (sy: number, a: number): P2[] => {
  const c: P2 = [-1.2, sy * 1.38];
  const dir = Math.atan2(-sy * 1.3, -2.06);
  return ([[-0.41, -0.15], [0.41, -0.15], [0.41, 0.15], [-0.41, 0.15]] as P2[]).map((p) => add(AX.pallet, rot(add(c, rot(p, dir)), a)));
};

const Mainspring = ({ c, phase, w = 0.04 }: { c: P2; phase: number; w?: number }) => (
  <path className="i" d={ptsToPath(translatePts(spiral(MAINSPRING.r0, MAINSPRING.r1, MAINSPRING.turns, 760, phase), c), false)} strokeWidth={w} {...D} />
);

/* ------------------------------------------------------------ Tav. II */

export function PlateTrain() {
  const s = TEN_EIGHT;
  const chain = [AX.barrel, AX.centre, AX.third, AX.fourth, AX.escape, AX.pallet, AX.balance];
  const lever = REST + 7.5 * DEG;
  const arm = REST + 70 * DEG;
  // once drawn, the train takes up the time of day and runs: one turn a minute at the fourth wheel
  const to = useRef(follower()).current;
  const svgRef = useLive((m, _sec, k) => {
    const n = trainAt(clockNow());
    m.spin('barrel', to('barrel', n.barrel, s.barrel, k), AX.barrel);
    m.spin('centre', to('centre', n.centre, s.centre, k), AX.centre);
    m.spin('third', to('third', n.third, s.third, k), AX.third);
    m.spin('fourth', to('fourth', n.fourth, s.fourth, k), AX.fourth);
    m.spin('escape', to('escape', n.escape, s.escape, k), AX.escape);
    m.spin('lever', (n.pallet - 7.5 * DEG) * k, AX.pallet);
    m.spin('balance', n.balance * k, AX.balance);
  });
  return (
    <PlateSvg svgRef={svgRef} viewBox="-20.5 -20.5 41 41" label="Plan of the going train from the dial side: barrel, centre, third and fourth wheels, escape wheel, lever and balance, drawn in mesh with their tooth counts; the bridges behind are shown in broken line.">
      <Up>
        <circle className="c" r={18.6} strokeWidth={W.c} {...D} />
        <line className="c" x1={-20} y1={0} x2={20} y2={0} strokeWidth={W.c} {...D} />
        <line className="c" x1={0} y1={-20} x2={0} y2={20} strokeWidth={W.c} {...D} />
        {Array.from({ length: 60 }, (_, i) => {
          const a = (i / 60) * TAU;
          const r0 = i % 5 === 0 ? 17.8 : 18.2;
          return <line key={i} className="c" x1={Math.cos(a) * r0} y1={Math.sin(a) * r0} x2={Math.cos(a) * 18.6} y2={Math.sin(a) * 18.6} strokeWidth={W.c} {...F} />;
        })}
        <circle className="i" r={PLATE_R} strokeWidth={W.h} {...D} />
        <circle className="i" r={PLATE_R - 0.45} strokeWidth={W.c} {...D} />
        {/* what stands behind the wheels: the two bridges and the balance cock */}
        <Hidden pts={segsToPoints(barrelBridgeSegs())} />
        <Hidden pts={segsToPoints(trainBridgeSegs())} />
        <Hidden pts={segsToPoints(cockSegs())} />
        {/* balance, furthest from the eye */}
        <circle className="i" cx={AX.balance[0]} cy={AX.balance[1]} r={BALANCE_R} strokeWidth={W.i} {...D} />
        <circle className="i" cx={AX.balance[0]} cy={AX.balance[1]} r={4.36} strokeWidth={W.c} {...D} />
        <Live id="balance">
          {[1, -1].map((sg) => {
            const p0 = add(AX.balance, polar(4.36, arm + (sg > 0 ? 0 : Math.PI)));
            const p1 = add(AX.balance, polar(0.84, arm + (sg > 0 ? 0 : Math.PI)));
            return <line key={sg} className="i" x1={p0[0]} y1={p0[1]} x2={p1[0]} y2={p1[1]} strokeWidth={0.5} strokeLinecap="butt" strokeOpacity={0.28} {...F} />;
          })}
        </Live>
        <path className="c" d={ptsToPath(translatePts(spiral(HAIRSPRING.r0, HAIRSPRING.r1, HAIRSPRING.turns, 420, 0.4), AX.balance), false)} strokeWidth={0.03} {...D} />
        <circle className="i fill-paper" cx={AX.balance[0]} cy={AX.balance[1]} r={0.84} strokeWidth={W.c} {...D} />
        {/* then the train, furthest first, so nearer wheels cover them */}
        <Live id="third">
          <Wheel g={GEAR.thirdWheel} c={AX.third} phase={s.third} hub={0.72} rim={0.42} spokes={5} />
        </Live>
        <Live id="escape">
          <path className="i fill-paper" d={ptsToPath(translatePts(escapeOutline(s.escape), AX.escape))} strokeWidth={W.i} {...D} />
          <circle className="i" cx={AX.escape[0]} cy={AX.escape[1]} r={1.42} strokeWidth={W.c} {...D} />
        </Live>
        <Live id="lever">
          <path className="i fill-paper" d={ptsToPath(forkAt(lever))} strokeWidth={W.c} {...D} />
          <path className="fill-s" d={ptsToPath(stoneAt(1, lever))} {...F} />
          <path className="fill-s" d={ptsToPath(stoneAt(-1, lever))} {...F} />
        </Live>
        <Live id="centre">
          <Wheel g={GEAR.centreWheel} c={AX.centre} phase={s.centre} hub={1.0} rim={0.5} spokes={5} />
        </Live>
        <Live id="third">
          <Pinion g={GEAR.thirdPinion} c={AX.third} phase={s.third} />
        </Live>
        <Live id="fourth">
          <Wheel g={GEAR.fourthWheel} c={AX.fourth} phase={s.fourth} hub={0.7} rim={0.4} spokes={6} />
          <Pinion g={GEAR.fourthPinion} c={AX.fourth} phase={s.fourth} />
        </Live>
        <Live id="escape">
          <Pinion g={GEAR.escapePinion} c={AX.escape} phase={s.escape} />
        </Live>
        <Live id="barrel">
          <path className="i fill-paper" d={ptsToPath(translatePts(gearOutline(GEAR.barrel, { phase: s.barrel }), AX.barrel))} strokeWidth={W.i} {...D} />
          <circle className="i" cx={AX.barrel[0]} cy={AX.barrel[1]} r={6.05} strokeWidth={W.c} {...D} />
          <Mainspring c={AX.barrel} phase={s.barrel} />
        </Live>
        <circle className="i fill-paper" cx={AX.barrel[0]} cy={AX.barrel[1]} r={1.15} strokeWidth={W.i} {...D} />
        <Live id="centre">
          <Pinion g={GEAR.centrePinion} c={AX.centre} phase={s.centre} />
        </Live>
        {/* the line of centres, in red chalk, and a jewel at every pivot */}
        <path className="s" d={ptsToPath(chain, false)} strokeWidth={W.s} {...D} />
        <Pivot c={AX.barrel} />
        <Jewel c={AX.centre} r={0.42} />
        <Jewel c={AX.third} r={0.36} />
        <Jewel c={AX.fourth} r={0.36} />
        <Jewel c={AX.escape} r={0.3} />
        <Jewel c={AX.pallet} r={0.26} />
        <Jewel c={AX.balance} r={0.38} />
      </Up>
      <Key ch="Barrel" anchor="start" at={[14.4, 14.2]} to={add(AX.barrel, polar(6.9, 45 * DEG))} />
      <Key ch="Centre" anchor="end" at={[-7.2, 9.4]} to={add(AX.centre, polar(5.2, 135 * DEG))} />
      <Key ch="Third" anchor="start" at={[16.4, -7.4]} to={add(AX.third, polar(3.95, -15 * DEG))} />
      <Key ch="Fourth" at={[5.2, -17.0]} to={add(AX.fourth, polar(4.0, -60 * DEG))} />
      <Key ch="Escape" at={[-5.0, -17.0]} to={add(AX.escape, polar(2.4, 250 * DEG))} />
      <Key ch="Balance" at={[-14.6, -11.6]} to={add(AX.balance, polar(4.9, 235 * DEG))} />
      <Note at={add(AX.barrel, [0, 7.5])} anchor="middle" size={0.82}>
        80 teeth
      </Note>
      <Note at={[-5.3, 3.3]} anchor="end" size={0.82}>
        64 teeth
      </Note>
      <Note at={[7.1, -4.2]} size={0.82}>
        60 teeth
      </Note>
      <Note at={[1.0, -13.5]} size={0.82}>
        72 teeth
      </Note>
      <Note at={[-6.9, -10.4]} anchor="end" size={0.82}>
        15 teeth
      </Note>
      <Note at={[-19.6, 18.6]}>from the dial side</Note>
      <LiveNote at={[19.6, 18.6]} anchor="end" size={0.95}>
        your local time
      </LiveNote>
      <Note at={[-19.6, -19.5]} size={0.92}>
        64 : 8 × 60 : 8 = 60 : 1
      </Note>
      <Note at={[19.6, -19.5]} anchor="end" size={0.95}>
        {num(PLATE_R * 2)} mm
      </Note>
    </PlateSvg>
  );
}

/* ------------------------------------------------------------ Tav. III */

export function PlateEscapement() {
  const s = TEN_EIGHT;
  const a = REST + 7.5 * DEG;
  const pin = add(AX.balance, polar(0.72, angleTo(AX.balance, AX.pallet) + 18 * DEG));
  const swing = (sign: number, r: number) => add(AX.pallet, polar(r, REST + sign * 7.5 * DEG));
  const cx = -6.15;
  const cy = -5.75;
  const h = 6.05;
  const ax = polar(1, angleTo(AX.escape, AX.balance));
  // Once drawn it runs at an eighth of its speed, so the beat can be followed: the pin comes round on
  // the roller, enters the fork and throws the lever across; one tooth escapes; the pin leaves again.
  const svgRef = useLive((m, sec, k) => {
    const beats = 1.5 + (sec * BEATS) / 8;
    const n = Math.round(beats);
    const x = beats - n;
    const t = Math.min(1, Math.max(0, (x + 0.03) / 0.06));
    const across = t * t * (3 - 2 * t);
    const side = Math.abs(n) % 2 === 0 ? 1 : -1;
    const swing = Math.sin(Math.PI * beats) * 270 * DEG;
    m.spin('lever', (side * (1 - 2 * across) - 1) * 7.5 * DEG, AX.pallet);
    m.spin('escape', ((n - 2 + across) * TAU) / 30, AX.escape);
    m.spin('pin', (swing - 18 * DEG) * k, AX.balance);
  });
  return (
    <PlateSvg svgRef={svgRef} viewBox={`${cx - h} ${-cy - h} ${h * 2} ${h * 2}`} label="The Swiss lever escapement at five times life size: the fifteen-tooth escape wheel, the lever with its two ruby pallets between the banking pins, and the roller of the balance with its impulse pin.">
      <defs>
        <clipPath id="esc-clip">
          <rect x={cx - h + 0.35} y={-cy - h + 0.35} width={h * 2 - 0.7} height={h * 2 - 0.7} />
        </clipPath>
      </defs>
      <Up>
        {/* the line of centres */}
        <line className="c" x1={AX.escape[0] - ax[0] * 4.2} y1={AX.escape[1] - ax[1] * 4.2} x2={AX.balance[0] + ax[0] * 3.4} y2={AX.balance[1] + ax[1] * 3.4} strokeWidth={0.03} {...D} />
        {/* balance: its rim passes over the lever, so only an arc of it is given */}
        <g clipPath="url(#esc-clip)">
          <circle className="c" cx={AX.balance[0]} cy={AX.balance[1]} r={BALANCE_R} strokeWidth={0.05} {...D} />
          <circle className="c" cx={AX.balance[0]} cy={AX.balance[1]} r={4.36} strokeWidth={0.03} {...D} />
        </g>
        <circle className="i fill-paper" cx={AX.balance[0]} cy={AX.balance[1]} r={0.84} strokeWidth={0.055} {...D} />
        <circle className="i" cx={AX.balance[0]} cy={AX.balance[1]} r={0.5} strokeWidth={0.03} {...D} />
        {/* escape wheel */}
        <circle className="c" cx={AX.escape[0]} cy={AX.escape[1]} r={ESCAPE_R} strokeWidth={0.03} {...D} />
        <Live id="escape">
          <path className="i fill-paper" d={ptsToPath(translatePts(escapeOutline(s.escape), AX.escape))} strokeWidth={0.055} {...D} />
          <circle className="i" cx={AX.escape[0]} cy={AX.escape[1]} r={1.42} strokeWidth={0.035} {...D} />
          {[0, 1, 2].map((k) => {
            const an = s.escape + 0.2 + (k / 3) * TAU;
            const p0 = add(AX.escape, polar(0.5, an));
            const p1 = add(AX.escape, polar(1.42, an));
            return <line key={k} className="i" x1={p0[0]} y1={p0[1]} x2={p1[0]} y2={p1[1]} strokeWidth={0.26} strokeLinecap="butt" strokeOpacity={0.3} {...F} />;
          })}
          <circle className="i fill-paper" cx={AX.escape[0]} cy={AX.escape[1]} r={0.5} strokeWidth={0.05} {...D} />
          <Pinion g={GEAR.escapePinion} c={AX.escape} phase={s.escape} />
        </Live>
        {/* the swing of the lever, and the pins that bound it */}
        <line className="s" x1={AX.pallet[0]} y1={AX.pallet[1]} x2={swing(1, 5.5)[0]} y2={swing(1, 5.5)[1]} strokeWidth={0.03} {...D} />
        <line className="s" x1={AX.pallet[0]} y1={AX.pallet[1]} x2={swing(-1, 5.5)[0]} y2={swing(-1, 5.5)[1]} strokeWidth={0.03} {...D} />
        <path className="s" d={ptsToPath([-7.5, -3.75, 0, 3.75, 7.5].map((d) => add(AX.pallet, polar(5.2, REST + d * DEG))), false)} strokeWidth={0.035} {...D} />
        <path className="c" d={ptsToPath(forkAt(REST - 7.5 * DEG))} strokeWidth={0.035} strokeDasharray="0.16 0.12" {...F} />
        {/* the lever and its stones */}
        <Live id="lever">
          <path className="i fill-paper" d={ptsToPath(forkAt(a))} strokeWidth={0.06} {...D} />
          <path className="fill-s" d={ptsToPath(stoneAt(1, a))} {...F} />
          <path className="fill-s" d={ptsToPath(stoneAt(-1, a))} {...F} />
        </Live>
        {BANKING.map((p, i) => (
          <circle key={i} className="i fill-paper" cx={p[0]} cy={p[1]} r={0.11} strokeWidth={0.04} {...D} />
        ))}
        <Live id="pin">
          <circle className="fill-s" cx={pin[0]} cy={pin[1]} r={0.13} {...F} />
        </Live>
        <Jewel c={AX.pallet} r={0.2} />
        <Jewel c={AX.escape} r={0.22} />
        <Jewel c={AX.balance} r={0.24} />
      </Up>
      <Dim a={add(AX.escape, [-ESCAPE_R, 0])} b={add(AX.escape, [ESCAPE_R, 0])} off={-3.25} label={`∅ ${num(ESCAPE_R * 2, 2)}`} size={0.44} />
      <Dim a={AX.pallet} b={AX.escape} off={3.3} label={num(dist(AX.pallet, AX.escape), 2)} size={0.44} />
      <Key ch="Escape wheel" size={0.5} anchor="start" at={[-0.55, -8.55]} to={add(AX.escape, polar(2.2, -20 * DEG))} />
      <Key ch="Lever" size={0.5} at={[-10.9, -7.2]} to={add(AX.pallet, rot([1.2, -0.2], a))} />
      <Key ch="Ruby pallets" size={0.5} at={[-8.6, -10.3]} to={stoneAt(-1, a)[1]} />
      <Key ch="Roller" size={0.5} at={[-6.6, -0.6]} to={add(AX.balance, polar(0.9, 50 * DEG))} />
      <Note at={add(AX.pallet, polar(6.0, REST))} size={0.46} anchor="middle">
        15°
      </Note>
      <LiveNote at={[cx + h - 0.55, cy + h - 0.95]} anchor="end">
        an eighth of its speed
      </LiveNote>
    </PlateSvg>
  );
}
