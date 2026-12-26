import { Color, ShaderMaterial, Vector2, Vector3, Vector4, type Texture } from 'three';
import type { WatchSpec } from '../lib/watches';
import { KIND } from './finish';
import { liveFragment, liveVertex } from './shade';

/** The browser's half of pipeline/valdarno/materials.py: what each named finish is made of, keyed by the names in the GLBs. */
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
  /** the thread that shows on a lining; 1 in the first place for a bridge that carries the lettering */
  more?: RGB;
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
    const dye = lin(spec.strap.stitch);
    const thread = cloth ? (dye.map((v) => Math.min(1, v * 3.6 + 0.008)) as RGB) : dye;
    if (name === 'strap_top') return cloth ? d('cloth', c, 0.62) : d('leather', c, 0.55, { coat: [0.04, 0.35] });
    if (name === 'strap_keeper') return d('leather', scale(c, 1.05), 0.55, { coat: [0.04, 0.35] });
    if (name === 'strap_edge') return { ...TABLE.strap_edge, c: scale(c, cloth ? 0.8 : BURNISH) };
    if (name === 'strap_lining') return { ...TABLE.strap_lining, ...(cloth ? { c: [0.095, 0.058, 0.038] as RGB } : {}), more: thread };
    if (name === 'strap_thread') return { ...TABLE.strap_thread, c: thread };
  }
  if (name === 'bridge') return { ...TABLE.bridge, more: [part === 'bridges' ? 1 : 0, 0, 0] };
  const gold = spec.caseMetal === 'gold';
  const f = TABLE[gold ? name.replace(/^steel_/, 'gold_') : name] ?? TABLE.steel_satin;
  return gold && (name === 'caseback' || name === 'bezel_engraved' || name === 'medallion') ? { ...f, c: GOLD } : f;
}

/** Compiled looks are kept by finish, so that a change of colour only changes numbers. */
export class Wardrobe {
  private made = new Map<string, ShaderMaterial>();
  constructor(
    private shared: Record<string, { value: unknown }>,
    private samples: number,
    private soft: boolean,
  ) {}
  get(f: Finish, cut: { value: Texture | null } | null, cutPx: number): ShaderMaterial {
    const key = [f.kind, f.c.map((v) => v.toFixed(4)), f.metal, f.rough, f.aniso, f.f0, f.coat, f.haze, cut ? f.kind + cutPx : '', f.more].join('|');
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
          uMore: { value: new Vector3(...(f.more ?? [0, 0, 0])) },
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
