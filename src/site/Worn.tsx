import type { WatchId } from '../lib/watches';
import { WATCHES } from '../lib/watches';
import { configure } from './Watches';

/** The watches away from their stones. Made by pipeline/worn.py, quartet.py and lay.py: see the note in the footer. */
type Shot = { file: string; id: WatchId; w: number; h: number; alt: string; line: string; sizes: string };
const SHOTS: Shot[] = [
  { file: 'jaw', id: 'lungarno', w: 1760, h: 2336, line: 'Thin enough to forget under silk.', sizes: '(max-width: 900px) 100vw, 42vw', alt: 'A woman with dark wavy hair and an ivory silk blouse looks out of a window, her fingers resting against her cheek. On her wrist, the gold Marignolle on a brown strap.' },
  { file: 'wheel', id: 'doppiofuso', w: 2124, h: 1416, line: 'Home on the red hand, wherever the road is.', sizes: '(max-width: 900px) 100vw, 58vw', alt: 'A hand in a camel coat on the wooden wheel of an old car, cypress hills beyond the windscreen in evening light. On the wrist, the Doppio Fuso with its dark dial and engraved ring.' },
  { file: 'rope', id: 'tirreno', w: 2400, h: 1600, line: 'Salt does it no harm.', sizes: '100vw', alt: 'A wet, sun-tanned forearm on a small wooden boat, the hand holding a thick rope, dark blue sea behind. On the wrist, the Tirreno on its navy strap.' },
  { file: 'step', id: 'codice', w: 1760, h: 2336, line: 'Back on the stone it was drawn for.', sizes: '(max-width: 900px) 100vw, 42vw', alt: 'The Codice standing on a worn stone step in afternoon sun, crossed by the shadows of olive leaves.' },
  { file: 'collar', id: 'codice', w: 1760, h: 2336, line: 'Wound this morning, like every morning.', sizes: '(max-width: 900px) 100vw, 50vw', alt: 'A man with grey hair and a short grey beard straightens the collar of his linen shirt on a stone staircase, looking towards the window. On his wrist, the Codice on its tan strap.' },
  { file: 'spray', id: 'tirreno', w: 2400, h: 1600, line: 'It has been here before.', sizes: '100vw', alt: 'The Tirreno standing on a wet black rock as a wave breaks behind it, its blue dial clear among the drops.' },
  { file: 'table', id: 'doppiofuso', w: 2400, h: 1600, line: 'Two times, one table.', sizes: '(max-width: 900px) 100vw, 58vw', alt: 'The Doppio Fuso lying open on a walnut desk between an old map, an espresso, a green notebook and a pair of glasses, in long window light.' },
  { file: 'silk', id: 'lungarno', w: 1760, h: 2336, line: 'Gold keeps the light a little longer.', sizes: '(max-width: 900px) 100vw, 42vw', alt: 'The Marignolle lying open on folds of ivory silk beside a white magnolia.' },
];
const set = (f: string) => `/worn/${f}-700.avif 700w, /worn/${f}-1200.avif 1200w, /worn/${f}-2000.avif 2000w`;

export default function Worn() {
  return (
    <section className="worn" id="worn" data-tone="light" aria-labelledby="worn-h">
      <header className="statement">
        <h2 id="worn-h">Then they leave the bench.</h2>
        <p>We can choose the stone and the hour. After that the watch goes out into a daylight we have no say in: at a window, on a road, too close to the sea.</p>
      </header>
      <picture className="worn-all">
        <source media="(max-width: 700px)" type="image/avif" srcSet={set('quartet-tall')} sizes="100vw" />
        <source media="(max-width: 700px)" type="image/webp" srcSet="/worn/quartet-tall.webp" />
        <source type="image/avif" srcSet={set('quartet')} sizes="100vw" />
        <img src="/worn/quartet.webp" width={2350} height={1322} loading="lazy" decoding="async" alt="The four watches side by side, each on its own stone: the Codice on grey sandstone, the Marignolle on white marble, the Tirreno on wet slate and the Doppio Fuso on green marble." />
      </picture>
      <div className="worn-grid">
        {SHOTS.map((s) => {
          const name = WATCHES.find((w) => w.id === s.id)!.name;
          return (
            <figure key={s.file} data-shot={s.file}>
              <picture>
                <source type="image/avif" srcSet={set(s.file)} sizes={s.sizes} />
                <img src={`/worn/${s.file}.webp`} width={s.w} height={s.h} loading="lazy" decoding="async" alt={s.alt} />
              </picture>
              <figcaption>
                <span>
                  <strong>{name}</strong> {s.line}
                </span>
                <a className="go" href="#atelier" onClick={configure(s.id)} aria-label={`Configure the ${name}`}>
                  Configure
                </a>
              </figcaption>
            </figure>
          );
        })}
      </div>
    </section>
  );
}
