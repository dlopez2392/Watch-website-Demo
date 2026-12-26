/**
 * Su misura: what a client may choose for each watch, and what it costs. Deliberately short. Every
 * option is a combination the house would actually make, and each one resolves to a full WatchSpec,
 * so the configurator shows the same parametric watch as the hero and the collection.
 */
import { WATCHES, watchById, type DialSpec, type WatchId, type WatchSpec } from './watches';

export interface Choice {
  id: string;
  name: string;
  /** one short fact about it */
  note: string;
  price: number;
  /** extra weeks at the bench */
  weeks?: number;
  /** one character for the order reference */
  code: string;
}

export interface CaseChoice extends Choice {
  metal: WatchSpec['caseMetal'];
}
export interface DialChoice extends Choice {
  dial: Partial<DialSpec>;
}
export interface HandChoice extends Choice {
  metal: WatchSpec['handMetal'];
}
export interface StrapChoice extends Choice {
  color: string;
  stitch: string;
  cloth?: boolean;
}

const STEEL: CaseChoice = { id: 'acciaio', name: 'Steel', note: '316L, polished and brushed', price: 0, code: 'S', metal: 'steel' };
const gold = (price: number): CaseChoice => ({ id: 'oro', name: 'Yellow gold', note: '18 ct, adds four weeks', price, weeks: 4, code: 'G', metal: 'gold' });

const BLUED = (price: number): HandChoice => ({ id: 'azzurrate', name: 'Blued steel', note: 'Coloured by heat, with markers to match', price, code: 'B', metal: 'blued' });
const POLISHED = (price: number): HandChoice => ({ id: 'lucidate', name: 'Polished steel', note: 'Mirror-polished, with markers to match', price, code: 'P', metal: 'steel' });
const GILT = (price: number): HandChoice => ({ id: 'oro', name: 'Gold', note: '18 ct, with markers to match', price, code: 'G', metal: 'gold' });

export const CHOICES: Record<WatchId, { cases: CaseChoice[]; dials: DialChoice[]; hands: HandChoice[] }> = {
  codice: {
    cases: [STEEL, gold(9600)],
    dials: [
      { id: 'avorio', name: 'Silver', note: 'Two-tone, ruled in sectors', price: 0, code: '1', dial: {} },
      { id: 'pietra', name: 'Stone grey', note: 'The grey of Florentine sandstone', price: 0, code: '2', dial: { base: '#a9afae', ring: '#98a09f', ink: '#12171a', accent: '#8a1f16' } },
      { id: 'notte', name: 'Midnight', note: 'Printed in ivory', price: 450, weeks: 1, code: '3', dial: { base: '#111a35', ring: '#1b2747', ink: '#e6e9e6', accent: '#e87a5e' } },
    ],
    hands: [BLUED(0), POLISHED(0), GILT(380)],
  },
  lungarno: {
    cases: [{ ...gold(0), note: '18 ct, polished' }],
    dials: [
      { id: 'avorio', name: 'Ivory lacquer', note: 'Eleven coats', price: 0, code: '1', dial: {} },
      { id: 'salmone', name: 'Salmon lacquer', note: 'Eleven coats', price: 900, weeks: 2, code: '2', dial: { base: '#dfb298', ring: '#dfb298', ink: '#2a1a13', accent: '#7a4a24' } },
      { id: 'ardesia', name: 'Slate lacquer', note: 'Eleven coats', price: 900, weeks: 2, code: '3', dial: { base: '#33373a', ring: '#33373a', ink: '#eeeade', accent: '#cdb07a' } },
    ],
    hands: [GILT(0), BLUED(250)],
  },
  tirreno: {
    cases: [STEEL],
    dials: [
      { id: 'notte', name: 'Midnight', note: 'Printed in ivory', price: 0, code: '1', dial: {} },
      { id: 'nero', name: 'Black', note: 'With a black bezel insert', price: 0, code: '2', dial: { base: '#0d0e10', ring: '#17181b', insert: '#0e0f12' } },
      { id: 'verde', name: 'Deep green', note: 'With a green bezel insert', price: 0, code: '3', dial: { base: '#0a2521', ring: '#0f3a34', insert: '#0b2a26' } },
    ],
    hands: [{ ...POLISHED(0), note: 'Filled with lume, the only hands we fit to a diver' }],
  },
  doppiofuso: {
    cases: [STEEL, gold(10400)],
    dials: [
      { id: 'ferrogallico', name: 'Ink brown', note: 'The brown-black of iron-gall ink', price: 0, code: '1', dial: {} },
      { id: 'pergamena', name: 'Parchment', note: 'Printed in dark brown', price: 0, code: '2', dial: { base: '#e3dfd3', ring: '#dbd6c9', ink: '#1d1916', accent: '#a82e1e', lume: '#3a2c22' } },
      { id: 'oltrarno', name: 'Evening blue', note: 'Printed in ivory', price: 450, weeks: 1, code: '3', dial: { base: '#121c36', ring: '#1a2747', accent: '#ea6a50' } },
    ],
    hands: [POLISHED(0), BLUED(250)],
  },
};

export const STRAPS: StrapChoice[] = [
  { id: 'cognac', name: 'Cognac calf', note: 'Cream stitching', price: 0, code: 'C', color: '#84522f', stitch: '#d9c3a0' },
  { id: 'seppia', name: 'Dark brown calf', note: 'Tonal stitching', price: 0, code: 'S', color: '#4a2f1e', stitch: '#8a6a4a' },
  { id: 'castagna', name: 'Chestnut calf', note: 'Saddle-stitched', price: 0, code: 'K', color: '#7d3423', stitch: '#b98a6a' },
  { id: 'ardesia', name: 'Slate calf', note: 'Grey stitching', price: 0, code: 'A', color: '#3d4045', stitch: '#a9a39a' },
  { id: 'vela-notte', name: 'Midnight sailcloth', note: 'Leather lining', price: 0, code: 'N', color: '#141d38', stitch: '#141d38', cloth: true },
  { id: 'vela-oliva', name: 'Olive sailcloth', note: 'Leather lining', price: 0, code: 'V', color: '#3b412f', stitch: '#3b412f', cloth: true },
];

const HOUSE_STRAP: Record<WatchId, string> = { codice: 'cognac', lungarno: 'seppia', tirreno: 'vela-notte', doppiofuso: 'castagna' };

export const ENGRAVING = { price: 180, max: 14 };
export const BASE_WEEKS = 14;

export interface Config {
  id: WatchId;
  metal: string;
  dial: string;
  hands: string;
  strap: string;
  engraving: string;
}

export function defaults(id: WatchId): Config {
  const c = CHOICES[id];
  return { id, metal: c.cases[0].id, dial: c.dials[0].id, hands: c.hands[0].id, strap: HOUSE_STRAP[id], engraving: '' };
}

/** What each watch was last set to, so that going to look at another loses nothing. */
const kept: Partial<Record<WatchId, Config>> = {};
/** Move to another watch: as it was left, or as it is pictured. The owner's letters go along. */
export function switchTo(c: Config, id: WatchId): Config {
  kept[c.id] = c;
  return { ...(kept[id] ?? defaults(id)), engraving: c.engraving };
}

/** Engravers cut letters, figures and a little punctuation, nothing else. */
const REFUSED = /[^A-Z0-9À-ÖØ-ÞŒ .&'·\-/]/g;
const upper = (s: string) => s.normalize('NFC').replace(/[‘’ʼ]/g, "'").toUpperCase();
export const cleanEngraving = (s: string) => upper(s).replace(REFUSED, '').replace(/\s+/g, ' ').slice(0, ENGRAVING.max);
export const refusedLetters = (s: string) => [...new Set(upper(s).match(REFUSED) ?? [])];

export interface Resolved {
  base: WatchSpec;
  metal: CaseChoice;
  dial: DialChoice;
  hands: HandChoice;
  strap: StrapChoice;
  engraving: string;
}

export function resolve(c: Config): Resolved {
  const base = watchById(c.id);
  const k = CHOICES[c.id];
  const pick = <T extends Choice>(list: T[], v: string) => list.find((o) => o.id === v) ?? list[0];
  return {
    base,
    metal: pick(k.cases, c.metal),
    dial: pick(k.dials, c.dial),
    hands: pick(k.hands, c.hands),
    strap: pick(STRAPS, c.strap),
    engraving: cleanEngraving(c.engraving).trim(),
  };
}

/** The configured watch, as a full description the model can be built from. */
export function toSpec(r: Resolved): WatchSpec {
  const { base } = r;
  return {
    ...base,
    caseMetal: r.metal.metal,
    dial: { ...base.dial, ...r.dial.dial },
    handMetal: r.hands.metal,
    // the applied indexes are cut from the same metal as the hands
    applied: base.applied === 'none' ? 'none' : r.hands.metal,
    strap: { color: r.strap.color, stitch: r.strap.stitch, label: r.strap.name, cloth: !!r.strap.cloth },
    engraving: r.engraving || undefined,
  };
}

const basePrice = (s: WatchSpec) => Number(s.price.replace(/[^0-9]/g, ''));
export const euro = (n: number) => `€\u00a0${n.toLocaleString('en-GB')}`;

export interface Bill {
  base: number;
  lines: { what: string; price: number }[];
  total: number;
  weeks: number;
}

export function bill(r: Resolved): Bill {
  const base = basePrice(r.base);
  const lines: Bill['lines'] = [];
  const add = (what: string, o: Choice) => {
    if (o.price) lines.push({ what, price: o.price });
  };
  add(`${r.metal.name} case`, r.metal);
  add(`${r.dial.name} dial`, r.dial);
  add(`${r.hands.name} hands`, r.hands);
  add(r.strap.name, r.strap);
  if (r.engraving) lines.push({ what: 'Engraving by hand', price: ENGRAVING.price });
  const weeks = BASE_WEEKS + [r.metal, r.dial, r.hands, r.strap].reduce((a, o) => a + (o.weeks ?? 0), 0);
  return { base, lines, total: base + lines.reduce((a, l) => a + l.price, 0), weeks };
}

/** The reference a workshop ticket would carry: V39.01 / G3B · C, with E for an engraving. */
export function reference(r: Resolved): string {
  return `${r.base.ref} / ${r.metal.code}${r.dial.code}${r.hands.code} · ${r.strap.code}${r.engraving ? ' · E' : ''}`;
}

export function encode(c: Config): string {
  return [c.id, c.metal, c.dial, c.hands, c.strap, cleanEngraving(c.engraving).trim()].join('~');
}

export function decode(s: string | null): Config | null {
  if (!s) return null;
  const [id, metal, dial, hands, strap, engraving = ''] = s.split('~');
  if (!WATCHES.some((w) => w.id === id)) return null;
  const r = resolve({ id: id as WatchId, metal, dial, hands, strap, engraving });
  return { id: id as WatchId, metal: r.metal.id, dial: r.dial.id, hands: r.hands.id, strap: r.strap.id, engraving: r.engraving };
}
