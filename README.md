# Valdarno

A concept site for a fictional Florentine watch house, built to show what a product site can be.

Florence once told the hour by a blade of sun crossing a stone floor. This page is that floor, and the visitor moves the sun. Four watches lie on four Tuscan stones; every picture answers to the same light.

Valdarno, its people, its prices and its watches are invented. Nothing here is for sale.

## Run it

```bash
npm install
```

```bash
npm run dev
```

```bash
npm run build
```

Node 20 or newer. No environment variables, no third-party requests at runtime, fonts are self-hosted.

## How it works

There are no photographs and no generated images. The watches exist once, as Blender models written in Python, and everything is made from them.

| What you see | How it is made |
| --- | --- |
| Watches on stone | Path-traced in Cycles at many hours of the day. The browser holds the frames and blends the two nearest the sun's position on a canvas (`src/site/Scene.tsx`). |
| The movement coming apart | 64 path-traced frames, scrubbed by the scroll. Label positions are projected from the same scene (`pipeline/anchors.py`). |
| The watches worn | `pipeline/worn.py` renders each watch buckled or lying in a chosen pose; an image model builds the person or the place around it; `pipeline/lay.py` finds the head again and puts the rendered dial, hands and ring back, in the photograph's own light. The four together (`pipeline/quartet.py`) are path-traced whole. Full-size files are in `press/`. |
| The configurator | The same models at web detail, live in Three.js (`src/live/`). Dials, bezels and engraving are drawn as text and vector on a canvas, so any option is sharp. |
| Take the photograph | The configured watch is path-traced in the browser by a small tracer written for this site (`src/live/trace.ts`). |
| The running drawings | SVG from the calibre's own numbers (`src/lib/calibre.ts`), turning at the true ratios. |

One number, the sun's position, drives all of it (`src/lib/sun.ts`).

## Where things are

| Path | What it is |
| --- | --- |
| `src/site/` | The page, section by section |
| `src/live/` | The live watch: materials, room, shadows, photograph |
| `src/lib/` | The sun, scrolling, the watches, the calibre and the configurator's options as data |
| `src/model/` | Dial, bezel and engraving artwork, and the parametric calibre that the pipeline starts from |
| `pipeline/` | Blender models, stones, scenes, film and encoder |
| `docs/DESIGN.md` | The idea, type, colour, voice, and what was left out |
| `docs/PIPELINE.md` | Conventions for the models |

## Rebuild the pictures

Needs Python 3.13 with `bpy`, `fonttools`, `brotli`, `numpy`, `pillow` and `pillow-avif-plugin`. No GPU required; on four CPU cores the whole set takes a few hours. It can be stopped and resumed.

```bash
npm run art
```

```bash
BL=/path/to/venv/bin/python npm run render
```

```bash
/path/to/venv/bin/python pipeline/encode.py
```

The live models are exported with `pipeline/export_web.py` and packed with `npm run models`.

Fonts and libraries keep their own licences: see `public/licenses.txt`.

## Care taken

- The sun is a slider: arrow keys, Home and End move it, and it announces the hour. On a phone the light moves as you scroll, and the slider is left out so that nothing covers the words.
- `prefers-reduced-motion`, or "Stop all motion" in the footer, leaves every picture complete and still.
- Without WebGL the configurator shows the path-traced picture and every option still works.
- Decoded frames are capped per scene and released when a scene is far away; with Save-Data only a quarter are fetched.
