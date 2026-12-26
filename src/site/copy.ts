import type { WatchId } from '../lib/watches';

/** Every word about the four watches, in one place. */
export const SHEET: Record<WatchId, { stone: string; line: string; body: string; facts: string; alt: string; specs: [string, string][] }> = {
  codice: {
    stone: 'Pietra serena',
    line: 'A sector dial, blued hands, and a movement you wind every morning.',
    body: 'The first watch with our own calibre. The dial is silvered, ruled in sectors and sunk at six for the seconds. The hands are steel, turned blue over a flame at 290 degrees.',
    facts: '39 mm steel, hand-wound',
    alt: 'The Codice 39 lying on tooled grey sandstone: a steel dress watch with a silver sector dial, blue steel hands, small seconds at six, on a brown calf strap.',
    specs: [['Case', '316L steel or 18 ct gold, 39 × 10.5 mm'], ['Lug to lug', '46.8 mm'], ['Strap width', '20 mm'], ['Crystal', 'Domed sapphire, front and back'], ['Calibre', 'V.31, hand-wound, 19 jewels, 21,600 A/h'], ['Power reserve', '50 hours'], ['Water resistance', '5 bar'], ['Made', '300 a year, numbered']],
  },
  lungarno: {
    stone: 'White marble',
    line: 'Gold, lacquer and two hands. There is nothing else on it.',
    body: 'Thirty-six millimetres and under nine thick. The dial takes eleven coats of ivory lacquer, each one polished before the next. It has no seconds hand, because a dress watch has no use for one.',
    facts: '36 mm yellow gold, hand-wound',
    alt: 'The Lungarno 36 on white marble with grey veins: a slim yellow-gold watch with an ivory lacquer dial, gold batons and two gold leaf hands, on a dark brown strap.',
    specs: [['Case', '18 ct yellow gold, 36 × 8.9 mm'], ['Lug to lug', '43.2 mm'], ['Strap width', '18 mm'], ['Crystal', 'Domed sapphire, front and back'], ['Calibre', 'V.31/S, hand-wound, 17 jewels, 21,600 A/h'], ['Power reserve', '50 hours'], ['Water resistance', '3 bar'], ['Made', '60 a year, numbered']],
  },
  tirreno: {
    stone: 'Wet slate',
    line: 'Three hundred metres, and legible at the first glance.',
    body: 'Drawn in 1974 for the harbour pilots at Livorno. The bezel turns one way only, in 120 clicks. The crown screws down between two guards, and every marker is raised and filled with lume.',
    facts: '41 mm steel, automatic, 300 m',
    alt: 'The Tirreno 41 on wet black slate: a steel dive watch with a midnight-blue dial, raised luminous markers, sword hands and a ceramic timing bezel, on a sailcloth strap.',
    specs: [['Case', '316L steel, 41 × 12.6 mm'], ['Lug to lug', '48.5 mm'], ['Strap width', '21 mm'], ['Bezel', 'One-way, 120 clicks, ceramic insert'], ['Crystal', 'Flat sapphire'], ['Calibre', 'V.40A, automatic, 25 jewels, 28,800 A/h'], ['Power reserve', '60 hours'], ['Water resistance', '30 bar, 300 m']],
  },
  doppiofuso: {
    stone: 'Green marble of Prato',
    line: 'Two time zones, one red hand.',
    body: 'The red hand goes round once a day and stays on home time. The twenty-four hours are engraved into the steel bezel and filled, so they cannot wear off.',
    facts: '40 mm steel, hand-wound, second time zone',
    alt: 'The Doppio Fuso 40 on polished dark green marble: a steel travel watch with a black-brown dial, a red twenty-four hour hand and an engraved steel bezel, on a chestnut strap.',
    specs: [['Case', '316L steel or 18 ct gold, 40 × 11.2 mm'], ['Lug to lug', '47.6 mm'], ['Strap width', '20 mm'], ['Bezel', 'Fixed, engraved 24 hours'], ['Crystal', 'Domed sapphire, front and back'], ['Calibre', 'V.31/F, hand-wound, 23 jewels, 21,600 A/h'], ['Power reserve', '48 hours'], ['Water resistance', '10 bar'], ['Made', '200 a year, numbered']],
  },
};
