import { useState } from 'react';
import { WATCHES, type WatchId } from '../lib/watches';
import { SHEET } from './copy';
import Scene from './Scene';

export const configure = (id: WatchId) => (e: React.MouseEvent) => {
  e.preventDefault();
  window.dispatchEvent(new CustomEvent('valdarno:configure', { detail: id }));
};

function Watch({ id, side }: { id: WatchId; side: 'left' | 'right' }) {
  const w = WATCHES.find((x) => x.id === id)!;
  const s = SHEET[id];
  const [open, setOpen] = useState(false);
  return (
    <article className="watch" id={id} data-side={side} data-stone={id} data-tone={id === 'lungarno' ? 'light' : 'dark'} aria-labelledby={`${id}-h`}>
      <Scene id={id} alt={s.alt} />
      <div className="watch-copy">
        <h3 id={`${id}-h`}>{w.name}</h3>
        <p className="watch-line">{s.line}</p>
        <p className="watch-facts">
          {s.facts}
          <br />
          <span className="num">From {w.price}</span>
        </p>
        <div className="watch-do">
          <a className="btn" href="#atelier" onClick={configure(id)}>
            Configure
          </a>
          <button type="button" className="go" aria-expanded={open} aria-controls={`${id}-more`} onClick={() => setOpen(!open)}>
            {open ? 'Close details' : 'Details'}
          </button>
        </div>
      </div>
      <div className="watch-more" id={`${id}-more`} hidden={!open}>
        <p>{s.body}</p>
        <dl>
          {s.specs.map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      </div>
    </article>
  );
}

export default function Watches() {
  return (
    <section className="watches" id="watches" aria-labelledby="watches-h">
      <header className="statement on-floor" data-tone="light">
        <Scene id="floor" alt="" />
        <h2 id="watches-h">We make four watches.</h2>
        <p>
          Each one is finished by hand for the way light falls on it: brushed where it should be quiet, polished where it should not. So we have laid each on stone, and left the sun to you.
        </p>
      </header>
      <Watch id="codice" side="left" />
      <Watch id="lungarno" side="right" />
      <Watch id="tirreno" side="left" />
      <Watch id="doppiofuso" side="right" />
    </section>
  );
}
