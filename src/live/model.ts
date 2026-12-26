import { BufferAttribute, BufferGeometry, Color, Group, Matrix4, Mesh, ShaderMaterial, Vector2, Vector3, Vector4, type Texture } from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import type { WatchSpec } from '../lib/watches';
import { KIND } from './finish';
import { liveFragment, liveVertex } from './shade';
import { BEATS, HAIR, coilAt, trainAt } from './train';

/* ------------------------------------------------------------------ what each named finish is made of */

type RGB = [number, number, number];
export interface Finish {
  kind: keyof typeof KIND;
  c: RGB;
  metal?: number;
  rough: number;
  aniso?: number;
  f0?: number;
  coat?: [number, number];
  /** a second, broader lobe under the polish */
  haze?: number;
}
const STEEL: RGB = [0.6, 0.6, 0.62];
const GOLD: RGB = [0.86, 0.6, 0.27];
const m = (kind: Finish['kind'], c: RGB, rough: number, more: Partial<Finish> = {}): Finish => ({ kind, c, metal: 1, rough, ...more });
const d = (kind: Finish['kind'], c: RGB, rough: number, more: Partial<Finish> = {}): Finish => ({ kind, c, metal: 0, rough, f0: 0.04, ...more });

const TABLE: Record<string, Finish> = {
  steel_polished: m('polish', STEEL, 0.05),
  steel_brushed: m('brush', STEEL, 0.28, { aniso: 0.75 }),
  steel_circular: m('ring', STEEL, 0.26, { aniso: 0.7 }),
  steel_satin: m('satin', STEEL, 0.42),
  gold_polished: m('polish', GOLD, 0.05),
  gold_brushed: m('brush', GOLD, 0.27, { aniso: 0.7 }),
  gold_circular: m('ring', GOLD, 0.26, { aniso: 0.7 }),
  gold_satin: m('satin', GOLD, 0.42),
  index_steel: m('brush', STEEL, 0.34, { aniso: 0.75 }),
  blued: m('polish', [0.012, 0.035, 0.22], 0.1, { coat: [0.3, 0.04], f0: 0.04 }),
  paint_red: d('plain', [0.52, 0.06, 0.03], 0.4),
  dark: d('plain', [0.02, 0.02, 0.02], 0.6),
  gasket: d('plain', [0.01, 0.01, 0.01], 0.5),
  lume: d('lume', [0.8, 0.84, 0.7], 0.6),
  dial_lume: d('lume', [0.8, 0.89, 0.65], 0.45),
  lume_cream: d('lume', [0.8, 0.8, 0.7], 0.5),
  dial_rim: m('polish', [0.86, 0.86, 0.85], 0.13),
  bezel_print: d('ceramic', [0.02, 0.04, 0.12], 0.12, { coat: [0.6, 0.04] }),
  bezel_engraved: m('gmt', STEEL, 0.26, { aniso: 0.7 }),
  caseback: m('back', STEEL, 0.26, { aniso: 0.7 }),
  medallion: m('medal', STEEL, 0.28, { aniso: 0.75 }),
  strap_edge: d('edge', [0.1, 0.045, 0.02], 0.5),
  strap_lining: d('lining', [0.42, 0.27, 0.16], 0.65),
  strap_thread: d('thread', [0.72, 0.62, 0.46], 0.72),
  // the calibre
  plate: m('plate', [0.85, 0.7, 0.46], 0.33),
  bridge: m('bridge', [0.8, 0.7, 0.54], 0.25, { aniso: 0.78 }),
  bridge_side: m('brush', [0.76, 0.65, 0.48], 0.3, { aniso: 0.7 }),
  bridge_bevel: m('polish', [0.95, 0.87, 0.72], 0.075, { haze: 0.45 }),
  chaton: m('polish', [0.95, 0.7, 0.33], 0.09, { haze: 0.35 }),
  brass: m('turned', [0.86, 0.6, 0.26], 0.24, { aniso: 0.8 }),
  brass_polished: m('polish', [0.9, 0.65, 0.3], 0.06, { haze: 0.35 }),
  gilt: m('turned', [0.9, 0.66, 0.33], 0.2, { aniso: 0.8 }),
  steel_sunray: m('sunSteel', STEEL, 0.23, { aniso: 0.84 }),
  steel_grained: m('brush', [0.64, 0.64, 0.66], 0.22, { aniso: 0.75 }),
  steel_black: m('polish', [0.72, 0.72, 0.74], 0.05, { haze: 0.4 }),
  blued_screw: m('polish', [0.022, 0.06, 0.36], 0.065, { haze: 0.2 }),
  blued_slot: m('polish', [0.1, 0.15, 0.3], 0.3),
  blued_spring: m('coil', [0.035, 0.11, 0.52], 0.16),
  spring: m('polish', [0.05, 0.09, 0.28], 0.2),
  ruby: d('ruby', [0.1, 0.002, 0.008], 0.03, { f0: 0.076 }),
  sapphire: d('glass', [0, 0, 0], 0),
  sapphire_edge: d('glassEdge', [0.8, 0.86, 0.9], 0.2),
};

const lin = (hex: string): RGB => {
  const c = new Color(hex); // three keeps colours linear once parsed
  return [c.r, c.g, c.b];
};
const scale = (c: RGB, f: number | RGB): RGB => c.map((v, i) => Math.min(1, v * (typeof f === 'number' ? f : f[i]))) as RGB;
const BURNISH: RGB = [0.2, 0.15, 0.115];
const HAND = { steel: 'steel', gold: 'gold', blued: 'blued' } as const;

/** The finish of a named material on one part of one configured watch. */
export function finishOf(name: string, part: string, spec: WatchSpec): Finish {
  const hand = part === 'hour' || part === 'minute' || part === 'seconds' || part === 'indexes';
  if (hand && name.startsWith('steel_')) {
    const metal = part === 'indexes' ? (spec.applied === 'none' ? 'steel' : spec.applied) : HAND[spec.handMetal];
    return metal === 'blued' ? TABLE.blued : TABLE[name.replace('steel', metal)];
  }
  if (name === 'index_steel') return spec.applied === 'blued' ? { ...TABLE.blued, kind: 'brush', rough: 0.3, aniso: 0.75 } : { ...TABLE.index_steel, c: spec.applied === 'gold' ? GOLD : STEEL };
  if (name.startsWith('dial')) {
    const silver: Partial<Finish> = { metal: 0.88, f0: 0.04 };
    if (name === 'dial_ring') return d('dialRing', [1, 1, 1], 0.32, { ...silver, aniso: 0.75 });
    if (name === 'dial_seconds') return d('dialSeconds', [1, 1, 1], 0.3, { ...silver, aniso: 0.7 });
    if (name === 'dial') {
      const s = spec.dial.style;
      return s === 'sector' ? d('dial', [1, 1, 1], 0.43, silver) : s === 'classic' ? d('lacquer', [1, 1, 1], 0.5, { coat: [0.85, 0.06] }) : s === 'diver' ? d('sunray', [1, 1, 1], 0.36, { metal: 1, aniso: 0.85, coat: [0.45, 0.12] }) : d('grained', [1, 1, 1], 0.58);
    }
  }
  if (name === 'lume_cream') return { ...TABLE.lume_cream, c: lin(spec.dial.lume ?? '#e9e2cf').map((v) => Math.pow(v, 1.4)) as RGB };
  if (name.startsWith('strap_')) {
    const c = lin(spec.strap.color);
    const cloth = !!spec.strap.cloth;
    if (name === 'strap_top') return cloth ? d('cloth', c, 0.62) : d('leather', c, 0.55, { coat: [0.04, 0.35] });
    if (name === 'strap_keeper') return d('leather', scale(c, 1.05), 0.55, { coat: [0.04, 0.35] });
    if (name === 'strap_edge') return { ...TABLE.strap_edge, c: scale(c, cloth ? 0.8 : BURNISH) };
    if (name === 'strap_lining') return cloth ? { ...TABLE.strap_lining, c: [0.095, 0.058, 0.038] } : TABLE.strap_lining;
    if (name === 'strap_thread') {
      const t = lin(spec.strap.stitch);
      return { ...TABLE.strap_thread, c: cloth ? (t.map((v) => Math.min(1, v * 3.6 + 0.008)) as RGB) : t };
    }
  }
  const gold = spec.caseMetal === 'gold';
  const f = TABLE[gold ? name.replace(/^steel_/, 'gold_') : name] ?? TABLE.steel_satin;
  return gold && (name === 'caseback' || name === 'bezel_engraved' || name === 'medallion') ? { ...f, c: GOLD } : f;
}

/* ------------------------------------------------------------------ meshes */

export interface Piece {
  mesh: Mesh<BufferGeometry, ShaderMaterial>;
  part: string;
  name: string;
}
export interface Assembly {
  root: Group;
  parts: Map<string, Group>;
  pieces: Piece[];
  k: number;
  kz: number;
  low: number;
  high: number;
}

const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);

/** Unpacks a file into plain float geometry in millimetres, one group per part, each turning about its own axis. */
export async function load(url: string): Promise<Assembly> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  const gltf = await loader.parseAsync(await r.arrayBuffer(), '');
  const x = gltf.scene.userData as { k?: number; kz?: number; low?: number; high?: number; uv: [number, number] };
  const root = new Group();
  const parts = new Map<string, Group>();
  const pieces: Piece[] = [];
  gltf.scene.updateMatrixWorld(true);
  for (const node of gltf.scene.children) {
    const part = new Group();
    part.name = node.name;
    const axis = (node.userData.axis as number[] | undefined) ?? [0, 0, 0];
    part.position.fromArray(axis);
    parts.set(node.name, part);
    root.add(part);
    const M = new Matrix4().makeTranslation(-axis[0], -axis[1], -axis[2]).multiply(node.matrix);
    node.traverse((o) => {
      const src = o as Mesh;
      if (!src.isMesh) return;
      const g = src.geometry;
      const n = g.attributes.position.count;
      const P = new Float32Array(n * 3);
      const N = new Float32Array(n * 3);
      const A = new Uint8Array(n * 4);
      const U = new Float32Array(n * 2);
      const v = new Vector3();
      const { position, normal, color, uv } = g.attributes;
      for (let i = 0; i < n; i++) {
        v.fromBufferAttribute(position, i).applyMatrix4(M).toArray(P, i * 3);
        v.fromBufferAttribute(normal, i).normalize().toArray(N, i * 3);
        A[i * 4] = color.getX(i) * 255 + 0.5;
        A[i * 4 + 1] = color.getY(i) * 255 + 0.5;
        A[i * 4 + 2] = color.getZ(i) * 255 + 0.5;
        A[i * 4 + 3] = color.getW(i) * 255 + 0.5;
        if (uv) {
          U[i * 2] = (uv.getX(i) * x.uv[1] + x.uv[0]) * 10;
          U[i * 2 + 1] = (uv.getY(i) * x.uv[1] + x.uv[0]) * 10;
        }
      }
      const out = new BufferGeometry();
      out.setAttribute('position', new BufferAttribute(P, 3));
      out.setAttribute('normal', new BufferAttribute(N, 3));
      out.setAttribute('aux', new BufferAttribute(A, 4, true));
      out.setAttribute('uv', new BufferAttribute(U, 2));
      out.setIndex(new BufferAttribute(g.index!.array.slice() as Uint16Array, 1));
      const mesh = new Mesh<BufferGeometry, ShaderMaterial>(out);
      mesh.frustumCulled = false;
      part.add(mesh);
      pieces.push({ mesh, part: node.name, name: (src.material as { name: string }).name });
      g.dispose();
    });
  }
  return { root, parts, pieces, k: x.k ?? 1, kz: x.kz ?? 1, low: x.low ?? 0, high: x.high ?? 0 };
}

/** Compiled looks are kept by finish, so that a change of colour only changes numbers. */
export class Wardrobe {
  private made = new Map<string, ShaderMaterial>();
  constructor(
    private shared: Record<string, { value: unknown }>,
    private samples: number,
    private soft: boolean,
  ) {}
  get(f: Finish, cut: { value: Texture | null } | null, cutPx: number, letter = 0): ShaderMaterial {
    const key = [f.kind, f.c.map((v) => v.toFixed(4)), f.metal, f.rough, f.aniso, f.f0, f.coat, f.haze, cut ? f.kind + cutPx : '', letter].join('|');
    let mat = this.made.get(key);
    if (!mat) {
      const glass = f.kind === 'glassEdge';
      mat = new ShaderMaterial({
        name: f.kind,
        vertexShader: liveVertex,
        fragmentShader: liveFragment,
        uniforms: {
          ...this.shared,
          uBase: { value: new Vector3(...f.c) },
          uSurf: { value: new Vector4(f.metal ?? 1, f.rough, f.aniso ?? 0, f.f0 ?? 0.04) },
          uCoat: { value: new Vector2(...(f.coat ?? [0, 0.1])) },
          uCut: cut ?? { value: null },
          uCutPx: { value: cutPx },
          uLetter: { value: letter },
        },
        defines: { KIND_LIVE: KIND[f.kind], NS: this.samples, ...(f.haze ? { HAZE: f.haze.toFixed(2) } : {}), ...(this.soft ? { SOFT: 1 } : {}) },
        transparent: glass,
        depthWrite: !glass,
        premultipliedAlpha: true,
      });
      this.made.set(key, mat);
    }
    return mat;
  }
  dispose() {
    this.made.forEach((x) => x.dispose());
    this.made.clear();
  }
}

/* ------------------------------------------------------------------ the calibre, running */

export class Running {
  private coil: BufferGeometry;
  private n = 300;
  readonly piece: Piece;
  constructor(readonly a: Assembly) {
    // a flat ribbon wound on edge: four corners to a section
    const g = (this.coil = new BufferGeometry());
    const n = this.n;
    g.setAttribute('position', new BufferAttribute(new Float32Array(n * 24), 3));
    g.setAttribute('normal', new BufferAttribute(new Float32Array(n * 24), 3));
    g.setAttribute('aux', new BufferAttribute(new Uint8Array(n * 32).fill(200), 4, true));
    g.setAttribute('uv', new BufferAttribute(new Float32Array(n * 16), 2));
    const ix: number[] = [];
    for (let i = 0; i < n - 1; i++)
      for (let f = 0; f < 4; f++) {
        const p = i * 8 + f * 2;
        ix.push(p, p + 1, p + 9, p, p + 9, p + 8);
      }
    g.setIndex(ix);
    const mesh = new Mesh<BufferGeometry, ShaderMaterial>(g);
    mesh.frustumCulled = false;
    a.parts.get('hairspring')!.add(mesh);
    this.piece = { mesh, part: 'hairspring', name: 'blued_spring' };
    a.pieces.push(this.piece);
    this.set(0);
  }
  set(t: number) {
    const st = trainAt(t);
    for (const [name, a] of Object.entries(st)) this.a.parts.get(name)!.rotation.z = a;
    const P = this.coil.attributes.position.array as Float32Array;
    const N = this.coil.attributes.normal.array as Float32Array;
    const { z0, z1, w } = HAIR;
    for (let i = 0; i < this.n; i++) {
      const [r, a] = coilAt(i / (this.n - 1), st.balance);
      const c = Math.cos(a);
      const s = Math.sin(a);
      // back, outside, front, inside; every face has its own two corners, so the edges stay crisp
      const q = [
        [r - w / 2, z0, r + w / 2, z0, 0, -1],
        [r + w / 2, z0, r + w / 2, z1, 1, 0],
        [r + w / 2, z1, r - w / 2, z1, 0, 1],
        [r - w / 2, z1, r - w / 2, z0, -1, 0],
      ];
      q.forEach(([ra, za, rb, zb, nr, nz], f) => {
        const k = (i * 8 + f * 2) * 3;
        P[k] = ra * c;
        P[k + 1] = ra * s;
        P[k + 2] = za;
        P[k + 3] = rb * c;
        P[k + 4] = rb * s;
        P[k + 5] = zb;
        for (const o of [0, 3]) {
          N[k + o] = nr * c;
          N[k + o + 1] = nr * s;
          N[k + o + 2] = nz;
        }
      });
    }
    this.coil.attributes.position.needsUpdate = true;
    this.coil.attributes.normal.needsUpdate = true;
  }
}
export { BEATS };
