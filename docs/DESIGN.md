# Valdarno, second edition: Light on stone

The brief for everyone who touches this site. It replaces the parchment-notebook look completely.

## The idea
Florence once told the hour by a blade of sunlight crossing a stone floor. The site is that floor.
The watches lie on Tuscan stone; the visitor moves the sun. Light is the interface: it reveals the
carved name, finds the bevel on a lug, sets a hand's shadow on a dial.

Every picture of a watch is **path-traced from our own model** (Blender Cycles) or drawn live from the
same model in the browser. No stock, no AI-generated watch pictures.

## What is out
Parchment, beige, sepia, Cormorant, italic romance, handwritten captions, mirrored writing, Polaroids,
tilted prints, kickers above headings, Roman-numeral section numbers, "TAV. III", decorative rules,
terracotta/sanguine accent, uppercase tracked micro-labels, fade-up-on-scroll on every block,
arrows inside buttons, invented statistics rows. If it feels like a luxury-brand template, cut it.

## Lettering
One family: **Ysabeau** (variable, `@fontsource-variable/ysabeau`), a humanist sans on a Garamond
skeleton. Reason: the tomb slabs in the floor of Santa Croce are lettered in sans-serif Roman capitals,
five centuries before sans serifs had a name. Ysabeau Office (`@fontsource-variable/ysabeau-office`)
for prices and measurements (tabular lining figures).
- Display: weight 300-400, sentence case, very large (clamp to ~9rem), tracking -0.02em, line-height 0.95.
- The wordmark VALDARNO is always capitals, weight 500, tracking 0.08em.
- Body: 1.125rem/1.5, weight 420. Nothing smaller than 0.9rem. No uppercase labels. No italics for style.
- Hierarchy comes from size and space, not from ornaments.

## Colour (all taken from stone and light)
| token | value | what |
| --- | --- | --- |
| `--serena` | #868d8c | pietra serena, lit |
| `--serena-deep` | #2a2f30 | pietra serena, in shade |
| `--notte` | #101514 | night floor, near-black with green in it |
| `--marmo` | #e9ecea | white marble, cool |
| `--marmo-2` | #d5dad8 | marble in shade |
| `--prato` | #1f4a40 | verde di Prato, serpentine: the one accent, used for the primary action and focus |
| `--prato-lit` | #8fc4b1 | the same on dark |
| `--sole` | #ffdca3 | sunlight; only ever used as light (gradients, glow on the sun control), never as a fill for UI |
Text: `--notte` on marble (>= 12:1), `--marmo` on dark. Secondary text must still pass 4.5:1.

## Layout and interaction
- The page is short: hero, four watches, calibre, bench, configurator, enquiry, footer. About 10-12 screens.
- Full-bleed pictures with type set directly on the stone, in the picture's quiet area. No cards, no frames, no borders round images.
- 12-column grid, 24px gutter, side margin clamp(20px, 4vw, 72px). Sharp corners; radius only on the sun control.
- One persistent control: **the sun**. A small disc on an arc. Drag it, use arrow keys, or just move the pointer across a scene. Not on phones: there the scroll moves the sun and the control is left out.
  It drives the light in whichever scene is on screen (a frame sequence) and in the live 3D.
- Motion: only light, the watches, and scroll-scrubbed sequences move. No reveal animations on text.
- Reduced motion: scenes show their best single frame; the sun control still works because it is the visitor who moves it.
- Every scene has a real text equivalent. Keyboard reaches everything. Touch targets >= 44px.
- Mobile is designed, not collapsed: portrait renders, thumb-reach controls, bottom sheet for the configurator.

## Voice
Plain, exact, confident. Short sentences. Italian only for proper names (watch names, stones, places). No puns, no poetry
about time. State what a thing is and why it is made that way. The brand is fictional; the footer and the enquiry form say so.

## The four scenes
| watch | stone | light |
| --- | --- | --- |
| Codice 39 | pietra serena, fine-tooled, with the carved name | low morning sun through a tall arch |
| Marignolle 36 | white Carrara marble, honed, grey veins | soft high noon, warm bounce |
| Tirreno 41 | black slate, wet, thin water film and beads | cold low sun, hard glints |
| Doppio Fuso 40 | verde di Prato (serpentine, dark green, white veins), polished | late sun, long warm shadow |
