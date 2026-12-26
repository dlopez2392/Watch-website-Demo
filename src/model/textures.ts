import * as THREE from 'three';
import type { DialSpec } from '../lib/watches';

/** Every surface map is drawn in code, so the whole watch is one consistent hand. */

const SERIF = '"Ysabeau Variable", Optima, sans-serif';
const SANS = '"Ysabeau Office Variable", Optima, sans-serif';

/** Letters that stand for the subset we draw with, so that no other alphabet is fetched. */
const DRAWN = 'VALDARNO Aé0123456789·°';

export async function fontsReady(): Promise<void> {
  if (typeof document === 'undefined' || !document.fonts) return;
  try {
    await Promise.all([
      document.fonts.load(`600 40px ${SERIF}`, DRAWN),
      document.fonts.load(`500 40px ${SERIF}`, DRAWN),
      document.fonts.load(`500 40px ${SANS}`, DRAWN),
      document.fonts.load(`400 40px ${SANS}`, DRAWN),
    ]);
  } catch {
    /* draw with fallbacks */
  }
}

function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function canvas(w: number, h: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  return [c, c.getContext('2d')!];
}

function asTexture(c: HTMLCanvasElement, color: boolean, repeat = true): THREE.CanvasTexture {
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = color ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  t.anisotropy = 8;
  if (repeat) t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.needsUpdate = true;
  return t;
}

/** Fine parallel scratches: brushed steel. Reads as roughness and as a faint bump. */
export function brushedTexture(): THREE.CanvasTexture {
  const [c, g] = canvas(512, 256);
  const r = rng(11);
  g.fillStyle = 'rgb(205,205,205)';
  g.fillRect(0, 0, 512, 256);
  for (let i = 0; i < 2600; i++) {
    const y = r() * 256;
    const x = r() * 512;
    const l = 40 + r() * 320;
    const v = r() > 0.5 ? 255 : 120;
    g.strokeStyle = `rgba(${v},${v},${v},${0.05 + r() * 0.2})`;
    g.lineWidth = 0.5 + r() * 0.9;
    g.beginPath();
    g.moveTo(x, y);
    g.lineTo(x + l, y);
    g.moveTo(x - 512, y);
    g.lineTo(x + l - 512, y);
    g.stroke();
  }
  return asTexture(c, false);
}

/** Perlage: rows of overlapping circular grains, each laid over the last, as on a mainplate. */
export function perlageTexture(): THREE.CanvasTexture {
  const S = 512;
  const [c, g] = canvas(S, S);
  g.fillStyle = 'rgb(196,196,196)';
  g.fillRect(0, 0, S, S);
  const n = 8;
  const step = S / n;
  const R = step * 0.86;
  for (let j = -1; j <= n + 1; j++) {
    for (let i = -1; i <= n + 1; i++) {
      const cx = i * step + (j % 2 ? step / 2 : 0);
      const cy = j * step;
      const grad = g.createRadialGradient(cx, cy, 0, cx, cy, R);
      grad.addColorStop(0, 'rgb(184,184,184)');
      grad.addColorStop(0.5, 'rgb(214,214,214)');
      grad.addColorStop(0.86, 'rgb(190,190,190)');
      grad.addColorStop(1, 'rgb(158,158,158)');
      g.fillStyle = grad;
      g.beginPath();
      g.arc(cx, cy, R, 0, Math.PI * 2);
      g.fill();
      g.strokeStyle = 'rgba(255,255,255,0.12)';
      g.lineWidth = 1;
      for (let k = 1; k < 5; k++) {
        g.beginPath();
        g.arc(cx, cy, (R * k) / 5, 0, Math.PI * 2);
        g.stroke();
      }
    }
  }
  return asTexture(c, false);
}

/** Côtes de Genève: soft parallel waves across the bridges. */
export function stripesTexture(): THREE.CanvasTexture {
  const [c, g] = canvas(256, 64);
  const r = rng(5);
  const img = g.createImageData(256, 64);
  for (let x = 0; x < 256; x++) {
    const u = (x / 256) % 1;
    const wave = Math.pow(Math.abs(Math.sin(u * Math.PI)), 0.6);
    for (let y = 0; y < 64; y++) {
      const v = 150 + wave * 80 + (r() - 0.5) * 22;
      const i = (y * 256 + x) * 4;
      img.data[i] = img.data[i + 1] = img.data[i + 2] = v;
      img.data[i + 3] = 255;
    }
  }
  g.putImageData(img, 0, 0);
  return asTexture(c, false);
}

/** Calf grain: pores, and the fine creases that run between them. */
export function leatherTexture(): THREE.CanvasTexture {
  const S = 512;
  const [c, g] = canvas(S, S);
  const r = rng(23);
  g.fillStyle = 'rgb(128,128,128)';
  g.fillRect(0, 0, S, S);
  // creases: short wandering lines, drawn twice so they tile
  g.lineCap = 'round';
  for (let i = 0; i < 520; i++) {
    let x = r() * S;
    let y = r() * S;
    let a = r() * Math.PI * 2;
    g.strokeStyle = `rgba(30,30,30,${0.1 + r() * 0.16})`;
    g.lineWidth = 0.7 + r() * 1.1;
    g.beginPath();
    g.moveTo(x, y);
    const n = 3 + Math.floor(r() * 5);
    for (let k = 0; k < n; k++) {
      a += (r() - 0.5) * 1.3;
      x += Math.cos(a) * (5 + r() * 9);
      y += Math.sin(a) * (5 + r() * 9);
      g.lineTo(x, y);
    }
    g.stroke();
  }
  for (let i = 0; i < 9000; i++) {
    const v = r() > 0.62 ? 215 : 40;
    g.fillStyle = `rgba(${v},${v},${v},${0.1 + r() * 0.2})`;
    const s = 0.7 + r() * 2.0;
    g.beginPath();
    g.ellipse(r() * S, r() * S, s, s * (0.5 + r() * 0.8), r() * 3, 0, Math.PI * 2);
    g.fill();
  }
  return asTexture(c, false);
}

/**
 * Sailcloth: a plain weave, sixteen threads to the tile, each over one and under the next.
 * Read as a bump and roughness map; the threads rise in the middle and dip where they cross under.
 */
export function weaveTexture(): THREE.CanvasTexture {
  const S = 512;
  const N = 16;
  const p = S / N;
  const [c, g] = canvas(S, S);
  const r = rng(41);
  g.fillStyle = 'rgb(60,60,60)';
  g.fillRect(0, 0, S, S);
  for (let i = 0; i < N; i++) {
    for (let j = 0; j < N; j++) {
      const warpOver = (i + j) % 2 === 0;
      const x = i * p;
      const y = j * p;
      const jitter = (r() - 0.5) * 18;
      // the thread on top, rounded across its width
      const grad = warpOver ? g.createLinearGradient(x, 0, x + p, 0) : g.createLinearGradient(0, y, 0, y + p);
      const hi = 205 + jitter;
      grad.addColorStop(0, 'rgb(70,70,70)');
      grad.addColorStop(0.5, `rgb(${hi},${hi},${hi})`);
      grad.addColorStop(1, 'rgb(70,70,70)');
      g.fillStyle = grad;
      if (warpOver) g.fillRect(x + p * 0.06, y, p * 0.88, p);
      else g.fillRect(x, y + p * 0.06, p, p * 0.88);
    }
  }
  // stray fibres
  for (let i = 0; i < 1400; i++) {
    g.strokeStyle = `rgba(230,230,230,${0.05 + r() * 0.1})`;
    g.lineWidth = 0.6;
    const x = r() * S;
    const y = r() * S;
    const a = r() > 0.5 ? 0 : Math.PI / 2;
    g.beginPath();
    g.moveTo(x, y);
    g.lineTo(x + Math.cos(a) * (4 + r() * 10), y + Math.sin(a) * (4 + r() * 10));
    g.stroke();
  }
  return asTexture(c, false);
}

/** Strap face: dyed calf, darker where the edges were burnished, saddle-stitched down both sides; or woven cloth with folded edges. */
export function strapTexture(color: string, stitch: string, cloth = false): THREE.CanvasTexture {
  const W = 256;
  const H = 512;
  const [c, g] = canvas(W, H);
  const r = rng(31);
  g.fillStyle = color;
  g.fillRect(0, 0, W, H);
  // the dye is never even: slow mottling
  for (let i = 0; i < 90; i++) {
    const x = r() * W;
    const y = r() * H;
    const rad = 30 + r() * 80;
    const grad = g.createRadialGradient(x, y, 0, x, y, rad);
    const light = r() > 0.5;
    grad.addColorStop(0, light ? (cloth ? 'rgba(200,215,255,0.05)' : 'rgba(255,225,190,0.07)') : cloth ? 'rgba(0,0,8,0.08)' : 'rgba(30,14,4,0.08)');
    grad.addColorStop(1, 'rgba(0,0,0,0)');
    g.fillStyle = grad;
    g.fillRect(x - rad, y - rad, rad * 2, rad * 2);
  }
  for (let i = 0; i < 5200; i++) {
    g.fillStyle = `rgba(${r() > 0.5 ? (cloth ? '210,220,245' : '255,235,210') : cloth ? '0,0,6' : '20,8,0'},${0.03 + r() * 0.07})`;
    g.fillRect(r() * W, r() * H, 1 + r() * 2, 1 + r() * 2);
  }
  // burnished edges
  for (const [x0, x1] of [
    [0, 34],
    [W, W - 34],
  ]) {
    const grad = g.createLinearGradient(x0, 0, x1, 0);
    // calf is burnished dark at the edge; cloth is folded under, and only a little darker
    const e = cloth ? '0,0,6' : '24,10,2';
    grad.addColorStop(0, `rgba(${e},${cloth ? 0.35 : 0.62})`);
    grad.addColorStop(0.3, `rgba(${e},${cloth ? 0.08 : 0.22})`);
    grad.addColorStop(1, `rgba(${e},0)`);
    g.fillStyle = grad;
    g.fillRect(Math.min(x0, x1), 0, 34, H);
  }
  if (stitch !== color) {
    // the groove the stitches lie in, then each stitch slanted, with its hole at either end
    // the canvas is twice as fine along the strap as across it
    const pitch = 64;
    for (const x of [31, W - 31]) {
      g.strokeStyle = 'rgba(20,8,0,0.3)';
      g.lineWidth = 7;
      g.beginPath();
      g.moveTo(x, 0);
      g.lineTo(x, H);
      g.stroke();
      for (let y = 4; y < H; y += pitch) {
        g.fillStyle = 'rgba(12,5,0,0.7)';
        g.beginPath();
        g.ellipse(x - 3, y, 2.6, 5, 0, 0, Math.PI * 2);
        g.ellipse(x + 3, y + pitch * 0.62, 2.6, 5, 0, 0, Math.PI * 2);
        g.fill();
        g.strokeStyle = 'rgba(20,8,0,0.35)';
        g.lineWidth = 6.6;
        g.lineCap = 'round';
        g.beginPath();
        g.moveTo(x - 2, y + 5);
        g.lineTo(x + 4, y + pitch * 0.62 - 2);
        g.stroke();
        g.strokeStyle = stitch;
        g.lineWidth = 4.2;
        g.beginPath();
        g.moveTo(x - 3, y + 4);
        g.lineTo(x + 3, y + pitch * 0.62 - 4);
        g.stroke();
        g.strokeStyle = 'rgba(255,255,255,0.28)';
        g.lineWidth = 1.2;
        g.beginPath();
        g.moveTo(x - 3.8, y + 7);
        g.lineTo(x + 1.6, y + pitch * 0.62 - 6);
        g.stroke();
      }
    }
  } else {
    // sailcloth weave
    g.strokeStyle = 'rgba(255,255,255,0.07)';
    g.lineWidth = 1.4;
    for (let y = 0; y < H; y += 6) {
      g.beginPath();
      g.moveTo(0, y);
      g.lineTo(W, y);
      g.stroke();
    }
    for (let x = 0; x < W; x += 6) {
      g.beginPath();
      g.moveTo(x, 0);
      g.lineTo(x, H);
      g.stroke();
    }
  }
  return asTexture(c, true);
}

/* ------------------------------------------------------------------ lettering */

/**
 * One hand for everything printed or cut: Ysabeau, a sans on a Roman skeleton like the tomb slabs of
 * Santa Croce. Three weights of line, three kinds of figure, and sizes given as the height of a capital
 * in millimetres, the way a pad printer's plate is specified.
 */
// fine as print goes, yet wide enough that the track survives in a picture of the whole watch
const LINE = { hair: 0.075, fine: 0.095, mark: 0.2 };

const face = (weight: number, family: string) => `${weight} 200px ${family}`;
const NAME = face(500, SERIF);
const SMALL = face(600, SANS);
const FIGURES = face(380, SANS);

/** Corrections by eye, in ems, on top of the font's kerning: open pairs drift apart once capitals are letterspaced. */
const OPTICAL: Record<string, number> = { VA: -0.05, LD: -0.03, DA: -0.03, RN: 0.02, TA: -0.03, LT: -0.04 };

/** Kerned and tracked positions in millimetres, centred on the ink itself and not on its side bearings. */
function typeset(g: CanvasRenderingContext2D, text: string, font: string, cap: number, tracking: number) {
  g.font = font;
  g.textAlign = 'left';
  g.textBaseline = 'alphabetic';
  const H = g.measureText('H').actualBoundingBoxAscent;
  const s = cap / H;
  const ch = [...text.replace(/\s+/g, ' ')];
  const x: number[] = [0];
  for (let i = 1; i < ch.length; i++) {
    // the pair less its second letter: an advance with the font's own kerning in it
    x.push(x[i - 1] + g.measureText(ch[i - 1] + ch[i]).width - g.measureText(ch[i]).width + (tracking + (tracking > 0.1 ? (OPTICAL[ch[i - 1] + ch[i]] ?? 0) : 0)) * 200);
  }
  const last = ch.length - 1;
  const a = -g.measureText(ch[0]).actualBoundingBoxLeft;
  const b = x[last] + g.measureText(ch[last]).actualBoundingBoxRight;
  return { ch, x: x.map((v) => (v - (a + b) / 2) * s), w: (b - a) * s, s, H, mid: ch.map((c) => (g.measureText(c).width / 2) * s) };
}

/** A line of lettering centred at (x, y) on the middle of its capitals. `rot` turns the baseline. */
function letter(g: CanvasRenderingContext2D, text: string, x: number, y: number, cap: number, font: string, color: string, tracking = 0, rot = 0) {
  g.save();
  const t = typeset(g, text, font, cap, tracking);
  g.translate(x, y);
  g.rotate(rot);
  g.scale(t.s, -t.s);
  g.fillStyle = color;
  t.ch.forEach((c, i) => g.fillText(c, t.x[i] / t.s, t.H / 2));
  g.restore();
}

/** Lettering round an arc centred on angle `at`; `inward` turns the tops of the letters to the centre, to be read from below. */
function arcLetter(g: CanvasRenderingContext2D, text: string, r: number, at: number, cap: number, font: string, color: string, tracking = 0, inward = false) {
  g.save();
  const t = typeset(g, text, font, cap, tracking);
  g.fillStyle = color;
  t.ch.forEach((c, i) => {
    const d = (t.x[i] + t.mid[i]) / r;
    const th = inward ? at + d : at - d;
    g.save();
    g.translate(Math.cos(th) * r, Math.sin(th) * r);
    g.rotate(th + (inward ? Math.PI / 2 : -Math.PI / 2));
    g.scale(t.s, -t.s);
    g.fillText(c, -t.mid[i] / t.s, t.H / 2);
    g.restore();
  });
  g.restore();
}

/**
 * How far to move a line of figures centred at (x, y) along its radius, so that its ink keeps the same distance
 * from both circles of a ring. Measured on the drawn shape: a 1 beside a 0 is nothing like its box.
 */
function centreInRing(text: string, x: number, y: number, cap: number, font: string, tracking: number, r0: number, r1: number) {
  const N = 256;
  const k = N / 6; // a 6 mm square round the figures
  const [, t] = canvas(N, N);
  t.setTransform(k, 0, 0, -k, N / 2, N / 2);
  letter(t, text, 0, 0, cap, font, '#000', tracking);
  const { data } = t.getImageData(0, 0, N, N);
  let lo = Infinity;
  let hi = 0;
  for (let i = 0; i < N * N; i++) {
    if (data[i * 4 + 3] < 128) continue;
    const q = Math.hypot(x + ((i % N) + 0.5 - N / 2) / k, y - (Math.floor(i / N) + 0.5 - N / 2) / k);
    lo = Math.min(lo, q);
    hi = Math.max(hi, q);
  }
  return hi ? (r0 + r1 - lo - hi) / 2 : 0;
}

/** Clock position: the angle of the i-th of n divisions, counted from twelve. */
const clock = (i: number, n: number) => Math.PI / 2 - (i / n) * Math.PI * 2;

/** The house signature. It is the same drawing on every dial; only its height on the dial changes. */
function signature(g: CanvasRenderingContext2D, y: number, ink: string, cap = 0.92) {
  letter(g, 'VALDARNO', 0, y, cap, NAME, ink, 0.14);
  letter(g, 'FIRENZE', 0, y - cap * 1.55, cap * 0.55, SMALL, ink, 0.24);
}

/* ------------------------------------------------------------------ dials */

const DIAL_R = 16.3;

interface Pen {
  g: CanvasRenderingContext2D;
  k: number;
  S: number;
}

function pen(S: number): [HTMLCanvasElement, Pen] {
  const [c, g] = canvas(S, S);
  const k = S / (DIAL_R * 2);
  g.translate(S / 2, S / 2);
  g.scale(k, -k); // millimetres, y up
  return [c, { g, k, S }];
}

const disc = (g: CanvasRenderingContext2D, r: number, color: string | CanvasGradient, x = 0, y = 0) => {
  g.fillStyle = color;
  g.beginPath();
  g.arc(x, y, r, 0, Math.PI * 2);
  g.fill();
};

const ring = (g: CanvasRenderingContext2D, r: number, w: number, color: string) => {
  g.strokeStyle = color;
  g.lineWidth = w;
  g.beginPath();
  g.arc(0, 0, r, 0, Math.PI * 2);
  g.stroke();
};

function ticks(g: CanvasRenderingContext2D, n: number, r0: number, r1: number, w: number, color: string, skip?: (i: number) => boolean) {
  g.strokeStyle = color;
  g.lineWidth = w;
  g.lineCap = 'butt';
  g.beginPath();
  for (let i = 0; i < n; i++) {
    if (skip?.(i)) continue;
    const a = clock(i, n);
    g.moveTo(Math.cos(a) * r0, Math.sin(a) * r0);
    g.lineTo(Math.cos(a) * r1, Math.sin(a) * r1);
  }
  g.stroke();
}

const flood = (g: CanvasRenderingContext2D, color: string | CanvasGradient) => {
  g.fillStyle = color;
  g.fillRect(-DIAL_R, -DIAL_R, DIAL_R * 2, DIAL_R * 2);
};

/** Even noise over the whole square, one grain about `mm` across: tooth on a frosted dial, and dither for a dark one. */
function grain(p: Pen, seed: number, mm: number, at: (r: () => number) => [number, number, number, number]) {
  const N = 512;
  const [c, t] = canvas(N, N);
  const img = t.createImageData(N, N);
  const r = rng(seed);
  for (let i = 0; i < img.data.length; i += 4) img.data.set(at(r), i);
  t.putImageData(img, 0, 0);
  const { g, S, k } = p;
  const s = Math.max(1, mm * k);
  g.save();
  g.setTransform(s, 0, 0, s, 0, 0);
  g.fillStyle = g.createPattern(c, 'repeat')!;
  g.fillRect(0, 0, S / s, S / s);
  g.restore();
}
const tooth = (amount: number) => (r: () => number): [number, number, number, number] => (r() > 0.5 ? [255, 255, 255, r() * amount * 255] : [0, 6, 12, r() * amount * 255]);

const SUB: [number, number] = [0, -8.6];
/** the lip of the seconds well, and the chapter ring; the relief map is cut to the same radii */
const WELL_R = 4.3;
const CHAPTER: [number, number] = [11.35, 14.7];

export interface DialOpts {
  /** the hour indexes are applied in metal, so they are not printed */
  applied?: boolean;
  /** the seconds dial is a real well in the dial, so its lip and shadow are not painted */
  sunk?: boolean;
}

/** What differs between the printed colours of a sector dial and its surface: the drawing is one, so the two maps cannot part. */
interface SectorPaint {
  ink: string;
  accent: string;
  ground(): void;
  chapter(): void;
  well(): void;
}

function sectorDial({ g }: Pen, c: SectorPaint, o: DialOpts) {
  const [r0, r1] = CHAPTER;
  c.ground();
  c.chapter();
  ring(g, r0, LINE.fine, c.ink);
  ring(g, r1, LINE.fine, c.ink);
  // The sectors. The three spokes that would run into the name and the two that would graze the seconds are left out.
  ring(g, 3.55, LINE.hair, c.ink);
  ticks(g, 12, 3.55, r0, LINE.hair, c.ink, (i) => ![2, 3, 4, 8, 9, 10].includes(i));
  // railway
  ring(g, 15.05, LINE.hair, c.ink);
  ring(g, 15.6, LINE.hair, c.ink);
  ticks(g, 60, 15.05, 15.6, LINE.hair, c.ink);
  ticks(g, 12, 15.05, 15.6, LINE.mark, c.ink);
  for (let h = 0; h < 12; h++) {
    const a = clock(h, 12);
    if (h === 6) continue;
    if (h % 2 === 0) {
      const mid = (r0 + r1) / 2;
      const set = [1.62, FIGURES, h === 10 ? -0.06 : -0.03] as const; // the 10 lies across the ring: set a little tighter
      const q = mid + centreInRing(String(h || 12), Math.cos(a) * mid, Math.sin(a) * mid, ...set, r0, r1);
      letter(g, String(h || 12), Math.cos(a) * q, Math.sin(a) * q, set[0], set[1], c.ink, set[2]);
    } else if (!o.applied) {
      g.save();
      g.rotate(a);
      g.fillStyle = c.ink;
      g.fillRect(11.95, -0.2, 2.15, 0.4);
      g.restore();
    }
  }
  signature(g, 7.75, c.ink);

  g.save();
  g.translate(...SUB);
  c.well();
  if (!o.sunk) ring(g, WELL_R - 0.05, LINE.fine, c.ink);
  ring(g, 3.3, 0.055, c.ink);
  ticks(g, 60, 3.3, 3.62, 0.06, c.ink);
  ticks(g, 12, 3.3, 3.85, 0.1, c.ink);
  for (const s of [60, 15, 30, 45]) {
    const a = clock(s, 60);
    letter(g, String(s), Math.cos(a) * 2.42, Math.sin(a) * 2.5, 0.64, face(500, SANS), s === 60 ? c.accent : c.ink);
  }
  g.restore();
}

function classicDial(p: Pen, d: DialSpec) {
  const { g } = p;
  flood(g, d.base);
  grain(p, 9, 0.01, tooth(0.02));
  // pearl minutes, a shade fuller at the hours
  for (let i = 0; i < 60; i++) disc(g, i % 5 ? 0.085 : 0.15, d.ink, Math.cos(clock(i, 60)) * 15.2, Math.sin(clock(i, 60)) * 15.2);
  letter(g, 'XII', 0, 12.5, 2.05, face(380, SERIF), d.ink, 0.02);
  signature(g, 7.3, d.ink);
}

function diverDial(p: Pen, d: DialSpec, o: DialOpts) {
  const { g } = p;
  const grad = g.createRadialGradient(0, 0, 1, 0, 0, DIAL_R);
  grad.addColorStop(0, d.ring);
  grad.addColorStop(0.55, d.ring);
  grad.addColorStop(1, d.base);
  flood(g, grad);
  // sunray: the brush leaves faint uneven rays, and no star at the middle
  const r = rng(29);
  const rays = g.createConicGradient(0, 0, 0);
  const n = 1600;
  for (let i = 0; i <= n; i++) rays.addColorStop(i / n, r() > 0.5 ? `rgba(170,195,255,${r() * 0.03})` : `rgba(0,0,10,${r() * 0.09})`);
  flood(g, rays);
  grain(p, 5, 0.01, tooth(0.025));
  ticks(g, 60, 14.95, 15.55, 0.075, d.ink, (i) => i % 5 === 0);
  ticks(g, 12, 14.95, 15.75, 0.2, d.ink);
  // painted plots, for a dial without applied ones: a pale surround, then the lume
  for (let h = 0; h < 12 && !o.applied; h++) {
    g.save();
    g.rotate(clock(h, 12));
    g.translate(12.4, 0);
    for (const [k, color] of [[1.14, '#c9ccd0'], [1, d.lume!]] as const) {
      g.fillStyle = color;
      g.beginPath();
      if (h === 0) {
        g.moveTo(-1.5 * k, 0);
        g.lineTo(1.3 * k, 1.45 * k);
        g.lineTo(1.3 * k, -1.45 * k);
      } else if (h % 3 === 0) g.rect(-1.5 * k, -0.62 * k, 3 * k, 1.24 * k);
      else g.arc(0, 0, 0.98 * k, 0, Math.PI * 2);
      g.fill();
    }
    g.restore();
  }
  signature(g, 7.0, d.ink);
  letter(g, d.model, 0, -5.8, 0.6, SMALL, d.ink, 0.28);
  letter(g, '300 m', 0, -7.15, 0.56, face(540, SANS), d.ink, 0.08);
}

function gmtDial(p: Pen, d: DialSpec) {
  const { g } = p;
  flood(g, d.base);
  disc(g, 10.0, d.ring);
  grain(p, 17, 0.02, tooth(0.05));
  ring(g, 14.85, LINE.hair, d.ink);
  ticks(g, 60, 14.85, 15.4, LINE.fine, d.ink);
  ticks(g, 12, 14.85, 15.65, LINE.mark, d.ink);
  // The second zone, in the red of the hand that reads it. The figures stand inside the hand's arrowhead
  // (radius 8.5 to 10.85), so the hour it points at is never covered.
  ring(g, 10.0, LINE.hair, d.accent);
  ticks(g, 24, 9.7, 10.0, LINE.fine, d.accent);
  ticks(g, 12, 9.3, 10.0, LINE.fine, d.accent);
  for (let h = 2; h <= 24; h += 2) {
    const a = clock(h, 24);
    letter(g, String(h), Math.cos(a) * 8.1, Math.sin(a) * 8.1, 0.66, face(500, SANS), d.accent);
  }
  signature(g, 5.1, d.ink, 0.86);
  letter(g, d.model, 0, -4.7, 0.5, SMALL, d.ink, 0.3);
}

export function dialTexture(d: DialSpec, size = 2048, o: DialOpts = {}): THREE.CanvasTexture {
  const [c, p] = pen(size);
  const { g } = p;
  if (d.style === 'sector') {
    const paint: SectorPaint = {
      ink: d.ink,
      accent: d.accent,
      ground() {
        flood(g, d.base);
        grain(p, 3, 0.02, tooth(0.05));
      },
      chapter() {
        annulus(g, ...CHAPTER, d.ring);
        // the lathe's marks: barely a change of tone here, the relief map does the work
        const r = rng(7);
        for (let q = CHAPTER[0] + 0.02; q < CHAPTER[1]; q += 0.022) ring(g, q, 0.024, r() > 0.5 ? `rgba(255,255,255,${r() * 0.12})` : `rgba(20,30,40,${r() * 0.05})`);
      },
      well: () => disc(g, WELL_R, d.ring),
    };
    sectorDial(p, paint, o);
  } else if (d.style === 'classic') classicDial(p, d);
  else if (d.style === 'diver') diverDial(p, d, o);
  else gmtDial(p, d);
  return asTexture(c, true, false);
}

function annulus(g: CanvasRenderingContext2D, r0: number, r1: number, color: string) {
  g.fillStyle = color;
  g.beginPath();
  g.arc(0, 0, r1, 0, Math.PI * 2);
  g.arc(0, 0, r0, 0, Math.PI * 2, true);
  g.fill();
}

/**
 * The surface of a sector dial, as data: red is height, green roughness, blue metalness.
 * The centre is frosted and dry; the chapter ring is turned on a lathe and takes the light like
 * metal; the seconds dial is cut with fine concentric grooves; and the ink stands a hair proud of
 * all three, satin and not metallic, so black stays black whatever the light does to the silver.
 */
export function dialReliefTexture(d: DialSpec, size = 1024, o: DialOpts = { applied: true, sunk: true }): THREE.CanvasTexture | null {
  if (d.style !== 'sector') return null;
  const [c, p] = pen(size);
  const { g } = p;
  const r = rng(41);
  const px = (h: number, rough: number, metal: number) => `rgb(${Math.round(h)},${Math.round(rough * 255)},${Math.round(metal * 255)})`;
  const ink = px(196, 0.42, 0);
  sectorDial(
    p,
    {
      ink,
      accent: ink,
      ground: () => grain(p, 41, 0.022, (q) => [128 + (q() - 0.5) * 90, (0.54 + q() * 0.14) * 255, 0.1 * 255, 255]),
      chapter() {
        annulus(g, ...CHAPTER, px(128, 0.4, 0.62));
        for (let q = CHAPTER[0]; q < CHAPTER[1]; q += 0.034) ring(g, q, 0.036, px(128 + (r() - 0.5) * 140, 0.3 + r() * 0.18, 0.62));
        for (const q of CHAPTER) ring(g, q, 0.12, px(40, 0.5, 0.3)); // a hairline step at either edge, under the printed line
      },
      well() {
        disc(g, WELL_R, px(150, 0.34, 0.55));
        // azurage inside the track; the track itself is left smooth to be printed on
        for (let q = 0.12; q < 3.25; q += 0.13) ring(g, q, 0.065, px(66, 0.3, 0.55));
      },
    },
    o,
  );
  return asTexture(c, false, false);
}

/** Bezel inserts are painted flat and mapped onto a ring whose outer radius is `R` mm. */
export function bezelTexture(kind: 'dive' | 'gmt', R: number, size = 1024, insert?: string): THREE.CanvasTexture {
  const [c, g] = canvas(size, size);
  const k = size / (R * 2);
  g.translate(size / 2, size / 2);
  g.scale(k, -k);
  // the middle of the flat that shows on the finished bezels (16.8-18.8 on the diver, 17.0-18.7 on the travel watch)
  const mid = R - (kind === 'dive' ? 1.39 : 1.17);
  const at = (a: number, text: string, cap: number, weight: number, color: string) => letter(g, text, Math.cos(a) * mid, Math.sin(a) * mid, cap, face(weight, SANS), color, 0, a - Math.PI / 2);
  g.fillStyle = insert ?? (kind === 'dive' ? '#0b1429' : '#b9bbbe');
  g.fillRect(-R, -R, R * 2, R * 2);
  if (kind === 'dive') {
    const ink = '#e6e9e4';
    // every minute for the first quarter, where a diver needs it, then every five
    ticks(g, 60, mid - 0.1, mid + 0.6, 0.11, ink, (i) => i > 15 || i % 5 === 0);
    ticks(g, 12, mid - 0.6, mid + 0.6, 0.3, ink, (i) => i % 3 === 0);
    for (const m of [15, 30, 45]) at(clock(m, 60), String(m), 1.2, 560, ink);
    // zero is a chevron pointing at the dial; its mouth leaves 0.17 mm of bare ceramic round the luminous pearl set there
    const V: [number, number][] = [[-1.32, 0.72], [-0.92, 0.72], [0, -0.5], [0.92, 0.72], [1.32, 0.72], [0.16, -0.8], [-0.16, -0.8]];
    g.fillStyle = ink;
    g.beginPath();
    V.forEach(([x, y]) => g.lineTo(x, mid + y));
    g.fill();
  } else {
    const r = rng(13);
    for (let q = 16.9; q < R; q += 0.022) ring(g, q, 0.024, r() > 0.5 ? `rgba(255,255,255,${r() * 0.16})` : `rgba(40,44,48,${r() * 0.1})`);
    const ink = '#16181a';
    ticks(g, 24, mid - 0.3, mid + 0.3, 0.13, ink, (i) => i % 6 === 0);
    for (let h = 6; h <= 24; h += 6) at(clock(h, 24), String(h), 1.08, 480, ink);
  }
  return asTexture(c, true, false);
}

/** Engraving round the caseback, as a tone map wrapped once around a ring 14.6 to 17.4 mm: letters cut dark, tops outward. */
export function casebackTexture(text: string, personal?: string, W = 4096): THREE.CanvasTexture {
  const H = W / 32;
  const [c, g] = canvas(W, H);
  g.fillStyle = '#d2d2d2';
  g.fillRect(0, 0, W, H);
  // millimetres on the ring's mean circumference, so letters keep their proportions
  const L = Math.PI * 2 * 16;
  g.scale(W / L, -H / 2.8);
  g.translate(0, -1.4);
  const ink = '#3c3c3c';
  // the house line in small capitals; an owner's line, if there is one, a size larger
  const lines = text.split('·').map((s) => s.trim()).filter(Boolean).map((s) => ({ s, cap: 0.86, font: SMALL, track: 0.16 }));
  if (personal?.trim()) lines.push({ s: personal.trim(), cap: 1.3, font: NAME, track: 0.12 });
  const widths = lines.map((l) => typeset(g, l.s, l.font, l.cap, l.track).w);
  // whatever is left of the circle is shared out equally between the lines, with a point in each gap
  const gap = (L - widths.reduce((a, b) => a + b, 0)) / lines.length;
  let x = gap / 2;
  lines.forEach((l, i) => {
    letter(g, l.s, x + widths[i] / 2, 0, l.cap, l.font, ink, l.track);
    x += widths[i] + gap;
    disc(g, 0.13, ink, x - gap / 2, 0);
    if (i === lines.length - 1) disc(g, 0.13, ink, 0, 0); // the last point straddles the seam: half at either end
  });
  return asTexture(c, true);
}

/**
 * The engraving on the train bridge, drawn as it is read through the caseback (so east and west are
 * exchanged). Transparent but for the letters, which are filled with midnight lacquer.
 */
export function engravingTexture(size = 1024, jewels = 19, calibre = 'V.31'): THREE.CanvasTexture {
  const [c, p] = pen(size);
  const { g } = p;
  const ink = '#10182f';
  const at = (250 * Math.PI) / 180;
  // both words stand on one baseline
  arcLetter(g, 'VALDARNO', 12.55, at - 0.2, 0.84, NAME, ink, 0.16, true);
  arcLetter(g, 'FIRENZE', 12.74, at + 0.36, 0.46, SMALL, ink, 0.26, true);
  arcLetter(g, `CAL. ${calibre}  ·  ${jewels} RUBINI  ·  N° 001`, 10.85, at + 0.02, 0.42, SMALL, ink, 0.19, true);
  const t = asTexture(c, true, false);
  t.premultiplyAlpha = false;
  return t;
}

/**
 * The medallion engraved on a solid caseback: a Mediterranean wind rose, the eight winds named by their
 * initials as on a Livornese chart, with a line of lettering above it and another below. Transparent
 * but for the cut lines, which are laid over the brushed back.
 */
export function medallionTexture(above: string, below: string, size = 1024): THREE.CanvasTexture {
  const [c, p] = pen(size);
  const { g } = p;
  // cut steel reads as a darker, duller grey, not as black paint
  const ink = 'rgba(48, 50, 54, 0.86)';
  ring(g, 13.75, 0.09, ink);
  arcLetter(g, above, 12.35, Math.PI / 2, 1.0, NAME, ink, 0.24);
  arcLetter(g, below, 12.35, -Math.PI / 2, 0.85, SMALL, ink, 0.18, true);
  ring(g, 10.95, 0.09, ink);
  ring(g, 10.35, 0.05, ink);
  ticks(g, 64, 10.35, 10.95, 0.05, ink);
  ticks(g, 8, 10.35, 10.95, 0.16, ink);
  // the rose, facet by facet: one side of each point is hatched as an engraver would, the other left bright
  const point = (a: number, len: number, w: number) => {
    g.save();
    g.rotate(a);
    const half = (s: number) => {
      g.beginPath();
      g.moveTo(0, 0);
      g.lineTo(len, 0);
      g.lineTo(w, s * w);
      g.closePath();
    };
    g.lineJoin = 'miter';
    g.lineWidth = 0.07;
    g.strokeStyle = g.fillStyle = ink;
    half(1);
    g.stroke();
    half(-1);
    g.stroke();
    g.clip();
    g.lineWidth = 0.075;
    g.beginPath();
    for (let x = 0; x < len; x += 0.15) {
      g.moveTo(x, 0);
      g.lineTo(x + w * 0.9, -w * 1.1);
    }
    g.stroke();
    g.restore();
  };
  const clear = (a: number, len: number, w: number) => {
    // the long points lie over the short ones
    g.save();
    g.globalCompositeOperation = 'destination-out';
    g.rotate(a);
    g.beginPath();
    g.moveTo(0, 0);
    g.lineTo(w, w);
    g.lineTo(len, 0);
    g.lineTo(w, -w);
    g.fill();
    g.restore();
  };
  for (let i = 1; i < 8; i += 2) point(clock(i, 8), 6.0, 1.0);
  for (let i = 0; i < 8; i += 2) clear(clock(i, 8), 8.1, 1.25);
  for (let i = 0; i < 8; i += 2) point(clock(i, 8), 8.1, 1.25);
  // Tramontana, Grecale, Levante, Scirocco, Ostro, Libeccio, Ponente, Maestrale
  [...'TGLSOLPM'].forEach((ch, i) => letter(g, ch, Math.cos(clock(i, 8)) * (i % 2 ? 7.6 : 9.2), Math.sin(clock(i, 8)) * (i % 2 ? 7.6 : 9.2), i % 2 ? 0.95 : 1.15, face(600, SERIF), ink));
  const t = asTexture(c, true, false);
  t.premultiplyAlpha = false;
  return t;
}

/* ---------------- contact shading ---------------- */

type Pt = [number, number];

/** Paints soft occlusion in millimetres: where one part stands over or against another, less of the room reaches it. */
export interface AOPainter {
  /** a soft shadow under a closed outline */
  poly(pts: Pt[], blur: number, k: number): void;
  disc(c: Pt, r: number, blur: number, k: number): void;
  /** darkening that grows from radius r0 to r1 about c, held inside the circle of radius max(r0, r1) */
  ring(c: Pt, r0: number, r1: number, k: number): void;
}

/**
 * An ambient-occlusion map for a flat part, read through planar UVs: u = x / span + 0.5, v = y / span + 0.5.
 * It only dims the light from the surroundings, so the key light and its shadows are untouched.
 */
export function aoTexture(size: number, span: number, paint: (p: AOPainter) => void): THREE.CanvasTexture {
  const [c, g] = canvas(size, size);
  g.fillStyle = '#fff';
  g.fillRect(0, 0, size, size);
  const k = size / span;
  const X = (x: number) => (x / span + 0.5) * size;
  const Y = (y: number) => (0.5 - y / span) * size;
  // a blurred shape is drawn as the shadow of a copy pushed off the canvas
  const soft = (blur: number, alpha: number, path: () => void) => {
    g.save();
    g.shadowColor = `rgba(0,0,0,${alpha})`;
    g.shadowBlur = blur * k;
    g.shadowOffsetX = size * 3;
    g.translate(-size * 3, 0);
    g.fillStyle = '#000';
    g.beginPath();
    path();
    g.fill();
    g.restore();
  };
  paint({
    poly(pts, blur, a) {
      soft(blur, a, () => pts.forEach(([x, y], i) => (i ? g.lineTo(X(x), Y(y)) : g.moveTo(X(x), Y(y)))));
    },
    disc([x, y], r, blur, a) {
      soft(blur, a, () => g.arc(X(x), Y(y), r * k, 0, Math.PI * 2));
    },
    ring([x, y], r0, r1, a) {
      const lo = Math.min(r0, r1);
      const hi = Math.max(r0, r1);
      const grad = g.createRadialGradient(X(x), Y(y), lo * k, X(x), Y(y), hi * k);
      // eased, so the shading gathers into the corner instead of a straight ramp
      for (let i = 0; i <= 8; i++) {
        const t = i / 8;
        const e = r1 > r0 ? t * t * t : (1 - t) ** 3;
        grad.addColorStop(t, `rgba(0,0,0,${(a * e).toFixed(4)})`);
      }
      g.fillStyle = grad;
      g.beginPath();
      g.arc(X(x), Y(y), hi * k, 0, Math.PI * 2);
      g.fill();
    },
  });
  const t = asTexture(c, false, false);
  t.anisotropy = 4;
  return t;
}
