import { Vector2, Vector3 } from 'three';
import type { WatchId } from '../lib/watches';

/**
 * The light in the room, measure for measure the rig of pipeline/valdarno/scenes.py: a hard sun, a large feathered patch of
 * sky that travels with it, a wide dim sheet behind the camera, and a faint even fill. Nothing here is an environment map:
 * the shaders ask the room directly what stands in a direction, so reflections stay sharp, shift with the point that looks,
 * and follow the sun at no cost. Millimetres, Z up.
 */
interface RigSpec {
  low: number;
  high: number;
  sun: number;
  sky: number;
  warm: [number, number, number];
  noon: [number, number, number];
  fill: number;
  fillC: [number, number, number];
  card: number;
  /** how much of the sky patch, and of the sun's own disc, polished stone may show: marble would wash out */
  mirror: [number, number];
}
const base: RigSpec = { low: 7, high: 62, sun: 5, sky: 0.62, warm: [1, 0.68, 0.4], noon: [1, 0.93, 0.84], fill: 0.1, fillC: [0.42, 0.52, 0.66], card: 0.5, mirror: [1, 1] };
const RIGS: Record<WatchId, RigSpec> = {
  codice: { ...base, low: 13, high: 56 },
  lungarno: { ...base, low: 14, high: 60, warm: [1, 0.72, 0.47], sun: 3.4, sky: 0.7, fill: 0.24, fillC: [0.64, 0.76, 0.95], mirror: [0.2, 0] },
  tirreno: { ...base, low: 10, high: 46, warm: [1, 0.72, 0.48], noon: [0.94, 0.97, 1], sky: 0.8, fillC: [0.3, 0.42, 0.6], mirror: [0.4, 1] },
  doppiofuso: { ...base, low: 13, high: 54, mirror: [0.08, 0] },
};

export const SUN_SPREAD = 0.012; // the sun's width as the lamp has it, radians
const SIZE = 170;
const FEATHER = 2.2; // brightness at the middle of a feathered card
const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const RAD = Math.PI / 180;

export interface RoomUniforms {
  [k: string]: { value: unknown };
  uLampD: { value: Vector3 };
  uLampE: { value: Vector3 };
  uCardP: { value: Vector3[] };
  uCardX: { value: Vector3[] };
  uCardY: { value: Vector3[] };
  uCardL: { value: Vector3[] };
  uCardS: { value: Vector2[] };
  uFill: { value: Vector3 };
  uMirror: { value: Vector2 };
}

export function roomUniforms(): RoomUniforms {
  const v = () => ({ value: [new Vector3(), new Vector3()] });
  return { uLampD: { value: new Vector3(0, 0, 1) }, uLampE: { value: new Vector3() }, uCardP: v(), uCardX: v(), uCardY: v(), uCardL: v(), uCardS: { value: [new Vector2(), new Vector2()] }, uFill: { value: new Vector3() }, uMirror: { value: new Vector2(1, 1) } };
}

const X = new Vector3();
const Y = new Vector3();
/** Hang a card at `p`, facing `at`, its Y as upright as can be. */
function hang(u: RoomUniforms, i: number, p: Vector3, at: Vector3, w: number, h: number, power: number, c: [number, number, number]) {
  const d = at.clone().sub(p).normalize();
  X.crossVectors(d, Y.set(0, 0, 1));
  if (X.lengthSq() < 1e-6) X.set(1, 0, 0);
  X.normalize();
  Y.crossVectors(X, d).normalize();
  u.uCardP.value[i].copy(p);
  // X cross Y points out of the back, away from the watch
  u.uCardX.value[i].copy(X);
  u.uCardY.value[i].copy(Y);
  u.uCardS.value[i].set(w, h);
  const L = (power / (Math.PI * w * h)) * FEATHER;
  u.uCardL.value[i].set(c[0] * L, c[1] * L, c[2] * L);
}

/** Put the sun at t, 0..1, for one watch's stone. */
export function setRoom(u: RoomUniforms, id: WatchId, t: number) {
  const r = RIGS[id];
  const s = Math.sin(Math.PI * t);
  const el = lerp(r.low, r.high, Math.pow(s, 0.85)) * RAD;
  const az = lerp(172, 8, t) * RAD;
  const d = new Vector3(Math.cos(el) * Math.cos(az), Math.cos(el) * Math.sin(az), Math.sin(el));
  const k = Math.pow(s, 0.6);
  const c = r.warm.map((w, i) => lerp(w, r.noon[i], k)) as [number, number, number];
  const e = r.sun * lerp(0.55, 1, s);
  u.uLampD.value.copy(d);
  u.uLampE.value.set(c[0] * e, c[1] * e, c[2] * e);
  const zero = new Vector3();
  hang(u, 0, d.clone().multiplyScalar(330), zero, SIZE, SIZE * 1.5, r.sky * lerp(3.2e5, 6e5, s), c.map((x) => lerp(x, 1, 0.45)) as [number, number, number]);
  hang(u, 1, new Vector3(0, -330, 210), zero, 420, 200, r.card * 2.4e5, [0.8, 0.88, 1]);
  u.uMirror.value.set(...r.mirror);
  u.uFill.value.set(r.fillC[0] * r.fill, r.fillC[1] * r.fill, r.fillC[2] * r.fill);
}

export const ROOM_GLSL = /* glsl */ `
uniform vec3 uLampD, uLampE, uFill;
uniform vec3 uCardP[2], uCardX[2], uCardY[2], uCardL[2];
uniform vec2 uCardS[2], uMirror;
#define PI 3.14159265
#define TAU 6.2831853
float smoother(float x){ x = clamp(x, 0., 1.); return x*x*x*(x*(x*6. - 15.) + 10.); }
/* brightness of card i seen from o along d by a surface that blurs by b radians */
float card(int i, vec3 o, vec3 d, float b){
  vec3 n = cross(uCardX[i], uCardY[i]);
  float k = dot(d, n);
  if (k < .02) return 0.;
  float t = dot(uCardP[i] - o, n)/k;
  if (t <= 0.) return 0.;
  vec3 h = o + d*t - uCardP[i];
  vec2 w = b*t/uCardS[i];
  vec2 g = .17/sqrt(.0289 + w*w);
  vec2 q = vec2(dot(h, uCardX[i]), dot(h, uCardY[i]))/uCardS[i]*g;
  return g.x*g.y*(1. - smoother((length(q) - .15)/.35));
}
/* the room above the horizon */
vec3 sky(vec3 o, vec3 d, float b){
  return uFill + uCardL[0]*card(0, o, d, b) + uCardL[1]*card(1, o, d, b);
}
/* what card i gives a surface facing n (irradiance over pi); wrap: how far round the edge its width reaches */
float cardE(int i, vec3 p, vec3 n){
  vec3 l = uCardP[i] - p;
  float d2 = dot(l, l);
  l *= inversesqrt(d2);
  vec3 m = cross(uCardX[i], uCardY[i]);
  float c = dot(n, l), w = .3;
  c = c > w ? c : c < -w ? 0. : (c + w)*(c + w)/(4.*w);
  return uCardS[i].x*uCardS[i].y*.3456*max(dot(l, m), 0.)*c/(d2*PI);
}
`;
