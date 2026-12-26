import { AX } from '../lib/calibre';

/**
 * The calibre at t seconds, as pipeline/valdarno/movement.py poses it for the pictures: every wheel turns by its real tooth
 * counts, each meshed so that a gap meets a tooth, and the escapement steps with the balance. Six beats a second.
 */
const TAU = Math.PI * 2;
const DEG = Math.PI / 180;
type P = [number, number];
const N = { barrel: 80, centrePinion: 10, centreWheel: 64, thirdPinion: 8, fourthPinion: 8, thirdWheel: 60, fourthWheel: 72, escapePinion: 6 };
const LEVER = 7.5 * DEG;
export const BEATS = 6;
const PIN = 0.6;
const at = (a: P, b: P) => Math.atan2(b[1] - a[1], b[0] - a[0]);
const BOB = Math.hypot(AX.balance[0] - AX.pallet[0], AX.balance[1] - AX.pallet[1]);

const mesh = (phi: number, na: number, a: P, nb: number, b: P) => {
  const al = at(a, b);
  return al + Math.PI - ((0.5 - ((al - phi) * na) / TAU) * TAU) / nb;
};
function going(steps: number) {
  const fourth = -(steps / BEATS / 60) * TAU;
  const third = mesh(fourth, N.fourthPinion, AX.fourth as P, N.thirdWheel, AX.third as P);
  const centre = mesh(third, N.thirdPinion, AX.third as P, N.centreWheel, AX.centre as P);
  const barrel = mesh(centre, N.centrePinion, AX.centre as P, N.barrel, AX.barrel as P);
  const escape = mesh(fourth, N.fourthWheel, AX.fourth as P, N.escapePinion, AX.escape as P);
  return { barrel, centreWheel: centre, thirdWheel: third, fourthWheel: fourth, escapeWheel: escape };
}
function escapement(beats: number) {
  const n = Math.round(beats);
  const th = Math.sin(beats * Math.PI) * 270 * DEG;
  const way = n % 2 === 0 ? 1 : -1;
  let phi = Math.abs(th) < 60 * DEG ? Math.atan2(-PIN * Math.sin(th), BOB - PIN * Math.cos(th)) : -Math.sign(th);
  phi = Math.max(-LEVER, Math.min(LEVER, phi));
  const p = (LEVER - way * phi) / (2 * LEVER);
  const q = Math.min(1, Math.max(0, (p - 0.24) / 0.6));
  return { th, phi, steps: n - 0.06 * Math.min(1, p / 0.24, (1 - p) / 0.2) + q * q * (3 - 2 * q) };
}
/** Angles about +Z by part name. */
export function trainAt(t: number): Record<string, number> {
  const e = escapement(t * BEATS);
  return { ...going(e.steps), palletFork: at(AX.pallet as P, AX.balance as P) + e.phi, balance: e.th };
}
/** The seconds hand moves in beats, as the escapement lets it. */
export const secondsAt = (t: number, beats = BEATS) => Math.floor(t * beats) / beats;

/** The hairspring: outer end pinned, inner end turning with the balance. Centre line as (radius, angle). */
export const HAIR = { r0: 0.58, r1: 3.36, turns: 11.5, a1: 0.4 + 0.5 * TAU, z0: -5.24, z1: -5.08, w: 0.042 };
export function coilAt(t: number, theta: number): [number, number] {
  return [HAIR.r0 + (HAIR.r1 - HAIR.r0) * t, HAIR.a1 - (1 - t) * (HAIR.turns * TAU - theta)];
}
