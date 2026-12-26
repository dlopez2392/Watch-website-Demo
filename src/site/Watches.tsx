import { useRef, useState } from 'react';
import { WATCHES, type WatchId } from '../lib/watches';
import { setSun, useDusk } from '../lib/sun';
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
  const dusk = useDusk();
  const toggle = useRef<HTMLButtonElement>(null);
  return (
    <article
      className="watch"
      id={id}
      data-side={side}
      data-stone={id}
      data-open={open}
      data-tone={id === 'lungarno' && !dusk ? 'light' : 'dark'} // ink on the white marble by day; when it goes grey, so must the ink
      aria-labelledby={`${id}-h`}
      onKeyDown={(e) => {
        if (e.key !== 'Escape' || !open) return;
        setOpen(false);
        toggle.current?.focus();
      }}
    >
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
          <button ref={toggle} type="button" className="go" aria-controls={`${id}-more`} onClick={() => {
              if (!open) setSun(0.34); // the button lies where the sun is low; read the details by daylight
              setOpen(!open);
            }}>
            {open ? 'Close details' : 'Details'}
          </button>
        </div>
      </div>
      <div className="watch-more" id={`${id}-more`} hidden={!open} tabIndex={0} role="region" aria-label={`${w.name} in detail`} data-lenis-prevent>
        <p className="more-name">{w.name}</p>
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
          Each one is finished by hand for the way light falls on it. Three are brushed on the broad surfaces and polished on the edges; the Marignolle is polished all over. We laid each on stone so that you can move the sun and see.
        </p>
      </header>
      <Watch id="codice" side="left" />
      <Watch id="lungarno" side="right" />
      <Watch id="tirreno" side="left" />
      <Watch id="doppiofuso" side="right" />
    </section>
  );
}
