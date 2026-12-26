import { ClampToEdgeWrapping, Data3DTexture, DataTexture, LinearFilter, LinearMipmapLinearFilter, NoColorSpace, RGBAFormat, RepeatWrapping, UnsignedByteType } from 'three';

/** Small tiling maps made on the spot: noise with its slopes, and the grain of calf. */
function rng(seed: number) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function tile(data: Uint8Array<ArrayBuffer>, n: number) {
  const t = new DataTexture(data, n, n, RGBAFormat, UnsignedByteType);
  t.wrapS = t.wrapT = RepeatWrapping;
  t.minFilter = LinearMipmapLinearFilter;
  t.magFilter = LinearFilter;
  t.generateMipmaps = true;
  t.colorSpace = NoColorSpace;
  t.needsUpdate = true;
  return t;
}

/**
 * Cubic noise, 128 cells high and `C` wide (32: long streaks), on 512 texels a side. R: value, G: another, B and A: the slopes
 * of R per cell.
 */
export function noiseTile(C = 128, seed = 3) {
  const D = 128;
  const N = 512;
  const weights = (K: number) => Array.from({ length: K }, (_, i) => i).map((i) => {
    const t = (i + 0.5) / K;
    const u = 1 - t;
    return { v: [(u * u * u) / 6, (3 * t * t * t - 6 * t * t + 4) / 6, (-3 * t * t * t + 3 * t * t + 3 * t + 1) / 6, (t * t * t) / 6], d: [(-u * u) / 2, (3 * t * t - 4 * t) / 2, (-3 * t * t + 2 * t + 1) / 2, (t * t) / 2] };
  });
  const K = N / C;
  const J = N / D;
  const wx = weights(K);
  const wy = weights(J);
  const make = (seed: number) => {
    const r = rng(seed);
    const g = new Float32Array(C * D).map(() => r() - 0.5);
    const val = new Float32Array(N * N);
    const du = new Float32Array(N * N);
    const dv = new Float32Array(N * N);
    // rows first, then columns
    const a = new Float32Array(D * N);
    const b = new Float32Array(D * N);
    for (let j = 0; j < D; j++)
      for (let x = 0; x < N; x++) {
        const i = (x / K) | 0;
        const q = wx[x % K];
        let s = 0;
        let d = 0;
        for (let m = 0; m < 4; m++) {
          const c = g[j * C + ((i + m - 1 + C) % C)];
          s += c * q.v[m];
          d += c * q.d[m];
        }
        a[j * N + x] = s;
        b[j * N + x] = d;
      }
    for (let y = 0; y < N; y++) {
      const j = (y / J) | 0;
      const q = wy[y % J];
      for (let x = 0; x < N; x++) {
        let s = 0;
        let d = 0;
        let u = 0;
        for (let m = 0; m < 4; m++) {
          const row = ((j + m - 1 + D) % D) * N + x;
          s += a[row] * q.v[m];
          d += a[row] * q.d[m];
          u += b[row] * q.v[m];
        }
        val[y * N + x] = s;
        dv[y * N + x] = d;
        du[y * N + x] = u;
      }
    }
    return { val, du, dv };
  };
  const p = make(seed);
  const q = make(seed + 5);
  const out = new Uint8Array(N * N * 4);
  const u8 = (v: number) => Math.max(0, Math.min(255, Math.round(127.5 + v * 255)));
  for (let i = 0; i < N * N; i++) {
    out[i * 4] = u8(p.val[i] * 1.25);
    out[i * 4 + 1] = u8(q.val[i] * 1.25);
    out[i * 4 + 2] = u8(p.du[i] * 0.9);
    out[i * 4 + 3] = u8(p.dv[i] * 0.9);
  }
  return tile(out, N);
}

/** Sixteen millimetres of calf: fine irregular cells of two sizes, and pores in clusters. R height, G and B its slopes, A pores. */
export function hideTile(N = 512) {
  const cells = (n: number, seed: number) => {
    const r = rng(seed);
    const px = new Float32Array(n * n).map(() => r());
    const py = new Float32Array(n * n).map(() => r());
    return (x: number, y: number) => {
      const ix = Math.floor(x);
      const iy = Math.floor(y);
      let a = 9;
      let b = 9;
      for (let j = -1; j <= 1; j++)
        for (let i = -1; i <= 1; i++) {
          const k = ((iy + j + n) % n) * n + ((ix + i + n) % n);
          const dx = ix + i + px[k] - x;
          const dy = iy + j + py[k] - y;
          const d = dx * dx + dy * dy;
          if (d < a) {
            b = a;
            a = d;
          } else if (d < b) b = d;
        }
      return [Math.sqrt(a), Math.sqrt(b)];
    };
  };
  const st = (a: number, b: number, x: number) => {
    const t = Math.max(0, Math.min(1, (x - a) / (b - a)));
    return t * t * (3 - 2 * t);
  };
  const big = cells(52, 23);
  const small = cells(118, 29);
  const pore = cells(48, 31);
  const T = Math.PI * 2;
  const h = new Float32Array(N * N);
  const p = new Float32Array(N * N);
  for (let y = 0; y < N; y++)
    for (let x = 0; x < N; x++) {
      const u = x / N;
      const v = y / N;
      // wobble the lookup so that no cell is a clean polygon
      const wu = u + 0.0055 * Math.sin(T * (7 * v + 3 * u)) + 0.0028 * Math.sin(T * (19 * v - 11 * u) + 1) + 0.0011 * Math.sin(T * (53 * v + 31 * u) + 2);
      const wv = v + 0.0055 * Math.sin(T * (6 * u - 4 * v) + 2) + 0.0028 * Math.sin(T * (23 * u + 9 * v) + 4) + 0.0011 * Math.sin(T * (47 * u - 37 * v) + 5);
      const a = big((wu + 1) * 52, (wv + 1) * 52);
      const b = small((wu + 1) * 118, (wv + 1) * 118);
      const c = pore((wu + 1) * 48, (wv + 1) * 48)[0];
      const cl = st(-0.1, 0.8, Math.sin(T * (3 * u + 2 * v)) * Math.sin(T * (2 * u - 3 * v) + 1) + 0.4 * Math.sin(T * (5 * u + 4 * v) + 3));
      const po = (1 - st(0.08, 0.24, c)) * cl;
      p[y * N + x] = po;
      h[y * N + x] = 0.5 * st(0, 0.5, a[1] - a[0]) + 0.5 * st(0, 0.56, b[1] - b[0]) - po * 0.9;
    }
  const out = new Uint8Array(N * N * 4);
  const mm = 16 / N;
  for (let y = 0; y < N; y++)
    for (let x = 0; x < N; x++) {
      const i = y * N + x;
      const gx = (h[y * N + ((x + 1) % N)] - h[y * N + ((x - 1 + N) % N)]) / (2 * mm);
      const gy = (h[((y + 1) % N) * N + x] - h[((y - 1 + N) % N) * N + x]) / (2 * mm);
      const s = 0.013 / 0.62;
      out[i * 4] = Math.max(0, Math.min(255, (h[i] * 0.5 + 0.5) * 255));
      out[i * 4 + 1] = Math.max(0, Math.min(255, 127.5 + gx * s * 255));
      out[i * 4 + 2] = Math.max(0, Math.min(255, 127.5 + gy * s * 255));
      out[i * 4 + 3] = p[i] * 255;
    }
  return tile(out, N);
}

/** The view transform: 33 steps a side, green running down the rows of each blue slab. */
export async function lookTable(url: string) {
  const im = await bitmap(url);
  const c = document.createElement('canvas');
  c.width = im.width;
  c.height = im.height;
  const g = c.getContext('2d', { willReadFrequently: true })!;
  g.drawImage(im, 0, 0);
  const d = g.getImageData(0, 0, im.width, im.height).data;
  const t = new Data3DTexture(new Uint8Array(d.buffer.slice(0)), 33, 33, 33);
  t.format = RGBAFormat;
  t.type = UnsignedByteType;
  t.minFilter = t.magFilter = LinearFilter;
  t.wrapS = t.wrapT = t.wrapR = ClampToEdgeWrapping;
  t.unpackAlignment = 1;
  t.needsUpdate = true;
  return t;
}

export async function bitmap(url: string): Promise<ImageBitmap> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  return createImageBitmap(await r.blob(), { colorSpaceConversion: 'none', premultiplyAlpha: 'none' });
}
