import { useEffect, useMemo, useRef, useState } from 'react';
import { hasWebGL2 } from '../lib/env';
import { scrollToId } from '../lib/motion';
import { clearActive, scrollSun, setActive } from '../lib/sun';
import { SunRange } from './SunControl';
import { WATCHES, type WatchId } from '../lib/watches';
import { CHOICES, ENGRAVING, STRAPS, bill, cleanEngraving, encode, euro, refusedLetters, resolve, switchTo, toSpec, type Choice, type Config } from '../lib/configure';
import type { Viewer } from '../live/api';
import { SHEET } from './copy';
import { touch } from './Scene';

type Tab = 'watch' | 'case' | 'dial' | 'hands' | 'strap' | 'back';
const TABS: [Tab, string][] = [['watch', 'Watch'], ['case', 'Case'], ['dial', 'Dial'], ['hands', 'Hands'], ['strap', 'Strap'], ['back', 'Engraving']];
const METAL = { steel: 'linear-gradient(120deg,#8d9294,#f1f3f3 38%,#a9aeb0 52%,#dfe2e2 70%,#777c7e)', gold: 'linear-gradient(120deg,#9c7434,#f7e2ae 38%,#c0944a 52%,#eccf8f 70%,#8a6428)', blued: 'linear-gradient(120deg,#0c1a52,#5d7bd8 38%,#17307f 52%,#2f4fb0 70%,#0a1440)' };

function Pick({ group, options, value, onPick, paint }: { group: string; options: Choice[]; value: string; onPick(id: string): void; paint(o: Choice): React.CSSProperties }) {
  return (
    <div className="picks" role="radiogroup" aria-label={group}>
      {options.map((o) => (
        <label key={o.id} className="pick">
          <input type="radio" name={`a-${group}`} checked={o.id === value} onChange={() => onPick(o.id)} />
          <span className="pick-face" style={paint(o)} aria-hidden="true" />
          <span className="pick-name">{o.name}</span>
          <span className="pick-note">{o.price ? `${o.note}, + ${euro(o.price)}` : o.note}</span>
        </label>
      ))}
    </div>
  );
}

export const LANDSCAPE_PHONE = '(max-height: 520px) and (orientation: landscape)';

export default function Atelier({ config, onChange }: { config: Config; onChange(c: Config): void }) {
  const [tab, setTab] = useState<Tab>('watch');
  const r = useMemo(() => resolve(config), [config]);
  const b = useMemo(() => bill(r), [r]);
  const k = CHOICES[config.id];
  const [can3d, setCan3d] = useState(hasWebGL2);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [turned, setTurned] = useState(false);
  const [photo, setPhoto] = useState<number | null>(null);
  const [copied, setCopied] = useState(false);

  const box = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const viewer = useRef<Viewer | null>(null);
  const here = useRef(false);
  const held = useRef(false);

  // letters reach the metal once the visitor pauses
  const [cut, setCut] = useState(r.engraving);
  useEffect(() => {
    const t = setTimeout(() => setCut(r.engraving), 350);
    return () => clearTimeout(t);
  }, [r.engraving]);
  const spec = useMemo(() => toSpec({ ...r, engraving: cut }), [r.base, r.metal, r.dial, r.hands, r.strap, cut]); // eslint-disable-line react-hooks/exhaustive-deps
  const latest = useRef(spec);
  latest.current = spec;
  /** Put a watch on the stone. A download that fails shows the picture of the chosen watch and offers another try. */
  const put = (s: typeof spec) =>
    viewer.current?.show(s).then(
      () => setFailed(false),
      (err) => {
        console.warn(err);
        if (s !== latest.current) return;
        setReady(false);
        setFailed(true);
      },
    );
  const start = useRef(() => {});

  useEffect(() => {
    const el = box.current;
    if (!el || !can3d) return;
    let dead = false;
    let started = false;
    start.current = async () => {
      if (viewer.current) return put(latest.current);
      let made;
      try {
        made = await import('../live/viewer');
      } catch (err) {
        console.warn(err);
        return void (dead || setFailed(true));
      }
      if (dead) return;
      try {
        viewer.current = made.createViewer(canvas.current!, { onReady: () => (setReady(true), setFailed(false)), onPhotograph: setPhoto, onLost: () => setCan3d(false) });
      } catch (err) {
        console.warn(err);
        return setCan3d(false);
      }
      put(latest.current);
    };
    const near = new IntersectionObserver(
      (es) => {
        // several entries can arrive at once; the first may be stale
        if (started || !es.some((e) => e.isIntersecting)) return;
        started = true;
        start.current();
      },
      { rootMargin: '700px 0px' },
    );
    const seen = new IntersectionObserver((es) => viewer.current?.run(es[es.length - 1].isIntersecting));
    const mid = new IntersectionObserver((es) => {
      here.current = es[es.length - 1].isIntersecting;
      if (here.current && !held.current) {
        setActive('atelier');
        if (touch()) scrollSun(0.28); // the last picture leaves the sun low; begin here in a good light
      } else clearActive('atelier');
    }, { rootMargin: '-50% 0px -50% 0px' });
    [near, seen, mid].forEach((o) => o.observe(el));
    return () => {
      dead = true;
      [near, seen, mid].forEach((o) => o.disconnect());
      viewer.current?.dispose();
      viewer.current = null;
    };
  }, [can3d]);
  useEffect(() => void put(spec), [spec]); // eslint-disable-line react-hooks/exhaustive-deps
  // a photograph keeps the light it was taken in
  useEffect(() => {
    held.current = photo !== null;
    if (held.current) clearActive('atelier');
    else if (here.current) setActive('atelier');
  }, [photo]);
  useEffect(() => {
    const low = window.matchMedia(LANDSCAPE_PHONE);
    const fit = () => (low.matches ? viewer.current?.inset(0.46, 0) : viewer.current?.inset(window.innerWidth > 900 ? 0.34 : 0, window.innerWidth > 900 ? 0 : 0.44));
    fit();
    window.addEventListener('resize', fit);
    return () => window.removeEventListener('resize', fit);
  }, [ready]);

  // the field keeps what was typed; only what can be cut goes to the watch
  const [letters, setLetters] = useState(config.engraving);
  const refused = refusedLetters(letters);

  const set = (p: Partial<Config>) => onChange({ ...config, ...p });
  const open = (t: Tab) => {
    setTab(t);
    viewer.current?.look(t === 'back' ? 'back' : t === 'dial' || t === 'hands' ? 'dial' : t === 'case' ? 'side' : t === 'strap' ? 'strap' : 'three');
  };

  const drag = useRef<{ x: number; y: number } | null>(null);
  const keys = (e: React.KeyboardEvent) => {
    const m: Record<string, [number, number]> = { ArrowLeft: [-0.05, 0], ArrowRight: [0.05, 0], ArrowUp: [0, -0.05], ArrowDown: [0, 0.05] };
    if (!m[e.key]) return;
    e.preventDefault();
    viewer.current?.turn(...m[e.key]);
    setTurned(true);
  };
  const tabKeys = (e: React.KeyboardEvent) => {
    const i = TABS.findIndex(([t]) => t === tab);
    const to = e.key === 'ArrowRight' ? i + 1 : e.key === 'ArrowLeft' ? i - 1 : e.key === 'Home' ? 0 : e.key === 'End' ? TABS.length - 1 : -9;
    if (to === -9) return;
    e.preventDefault();
    const t = TABS[(to + TABS.length) % TABS.length][0];
    open(t);
    document.getElementById(`tab-${t}`)?.focus();
  };
  const copy = async () => {
    const u = `${location.origin}${location.pathname}#c=${encodeURIComponent(encode(config))}`;
    if (window.matchMedia('(pointer: coarse)').matches && navigator.share) {
      try {
        return await navigator.share({ url: u, title: `Valdarno ${r.base.name}` });
      } catch (err) {
        if ((err as Error).name === 'AbortError') return;
      }
    }
    try {
      await navigator.clipboard.writeText(u);
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    } catch {
      window.prompt('Copy this link', u);
    }
  };
  const save = async () => {
    const blob = await viewer.current?.save();
    if (!blob) return;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `valdarno-${config.id}.png`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  };

  const describe = `Your ${r.base.name}: ${r.metal.name.toLowerCase()} case, ${r.dial.name.toLowerCase()} dial, ${r.hands.name.toLowerCase()} hands, ${r.strap.name.toLowerCase()}${r.engraving ? `, engraved ${r.engraving}` : ''}`;

  return (
    <section className="atelier" id="atelier" data-tone="serena" aria-labelledby="atelier-h">
      <div className="atelier-stage" ref={box} data-ready={ready} data-photo={photo !== null}>
        <picture data-watch={config.id}>
          <source type="image/avif" srcSet={`/scenes/${config.id}/still.avif`} />
          <img src={`/scenes/${config.id}/still.webp`} alt={can3d && !failed ? '' : SHEET[config.id].alt} width={1920} height={1080} loading="lazy" decoding="async" />
        </picture>
        {can3d && (
          <canvas
            ref={canvas}
            tabIndex={ready ? 0 : -1}
            role="application"
            aria-roledescription="turntable"
            aria-label={describe}
            aria-describedby="a-turn"
            onKeyDown={keys}
            onPointerDown={(e) => {
              e.currentTarget.setPointerCapture(e.pointerId);
              drag.current = { x: e.clientX, y: e.clientY };
            }}
            onPointerMove={(e) => {
              const d = drag.current;
              if (!d) return;
              const s = Math.min(e.currentTarget.clientWidth, e.currentTarget.clientHeight);
              viewer.current?.turn((e.clientX - d.x) / s, (e.clientY - d.y) / s);
              if (!turned) setTurned(true);
              drag.current = { x: e.clientX, y: e.clientY };
            }}
            onPointerUp={() => (drag.current = null)}
            onPointerCancel={() => (drag.current = null)}
          />
        )}
      </div>

      {can3d && ready && (
        <div className="atelier-tools">
          {photo === null && !turned && (
            <span className="turn-hint">
              <span className="only-mouse">Drag to turn it.</span>
              <span className="only-touch">Drag to turn it, pinch to come closer.</span>
            </span>
          )}
          {photo !== null && <span>{photo < 1 ? `Tracing light, ${Math.round(photo * 100)}%` : 'Finished'}</span>}
          {photo !== null && photo >= 1 && (
            <button type="button" className="go" onClick={save}>
              Save picture
            </button>
          )}
          <button type="button" className="go" onClick={() => (photo === null ? viewer.current?.photograph() : viewer.current?.release())}>
            {photo === null ? 'Take the photograph' : 'Back to live view'}
          </button>
        </div>
      )}
      <span className="sr-only" id="a-turn">
        Arrow keys turn the watch, plus and minus move nearer and further.
      </span>
      <span className="sr-only" role="status">
        {photo === null ? '' : photo < 1 ? 'Taking the photograph. This can take a minute.' : 'The photograph is finished.'}
      </span>
      {!can3d && <p className="atelier-tools">The live watch cannot be shown here. The picture is the standard {r.base.name}; your choices count in the price and in the form below.</p>}
      {can3d && failed && (
        <div className="atelier-tools" role="status">
          <span>The live watch did not load.</span>
          <button type="button" className="go" onClick={() => start.current()}>
            Try again
          </button>
        </div>
      )}
      {can3d && <SunRange />}
      <button type="button" className="go share" onClick={copy}>
        {copied ? 'Copied' : 'Share'}
      </button>

      <div className="panel">
        <h2 id="atelier-h">Configure</h2>
        <div className="tabs" role="tablist" aria-label="What to choose" onKeyDown={tabKeys}>
          {TABS.map(([t, name]) => (
            <button key={t} id={`tab-${t}`} type="button" role="tab" aria-selected={t === tab} aria-controls="panel" tabIndex={t === tab ? 0 : -1} onClick={() => open(t)}>
              {name}
            </button>
          ))}
        </div>
        <div className="panel-body" id="panel" data-lenis-prevent role="tabpanel" aria-labelledby={`tab-${tab}`}>
          {tab === 'watch' && (
            <Pick
              group="Watch"
              options={WATCHES.map((w) => ({ id: w.id, name: w.name, note: `${SHEET[w.id].facts.split(',')[0]}, from ${w.price}`, price: 0, code: '' }))}
              value={config.id}
              onPick={(id) => onChange(switchTo(config, id as WatchId))}
              paint={(o) => ({ background: `url(/scenes/${o.id}/thumb.webp) center / cover` })}
            />
          )}
          {tab === 'case' && (
            <>
              <Pick group="Case" options={k.cases} value={r.metal.id} onPick={(metal) => set({ metal })} paint={(o) => ({ background: METAL[k.cases.find((c) => c.id === o.id)!.metal] })} />
              {k.cases.length === 1 && <p className="panel-note">The {r.base.name} is made in {k.cases[0].metal === 'gold' ? 'gold' : 'steel'} only.</p>}
            </>
          )}
          {tab === 'dial' && (
            <Pick
              group="Dial"
              options={k.dials}
              value={r.dial.id}
              onPick={(dial) => set({ dial })}
              paint={(o) => {
                const d = { ...r.base.dial, ...k.dials.find((x) => x.id === o.id)!.dial };
                return { background: `radial-gradient(circle at 50% 50%, ${d.base} 0 46%, ${d.ring} 47% 100%)` };
              }}
            />
          )}
          {tab === 'hands' && <Pick group="Hands" options={k.hands} value={r.hands.id} onPick={(hands) => set({ hands })} paint={(o) => ({ background: METAL[k.hands.find((h) => h.id === o.id)!.metal] })} />}
          {tab === 'strap' && <Pick group="Strap" options={STRAPS} value={r.strap.id} onPick={(strap) => set({ strap })} paint={(o) => ({ background: STRAPS.find((s) => s.id === o.id)!.color })} />}
          {tab === 'back' && (
            <div className="field engrave">
              <label htmlFor="a-engrave">Up to {ENGRAVING.max} characters, cut round the back</label>
              <input
                id="a-engrave"
                value={letters}
                maxLength={ENGRAVING.max}
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                placeholder="A.M. 21.VI.24"
                aria-describedby="a-engrave-note"
                onChange={(e) => {
                  setLetters(e.target.value);
                  set({ engraving: cleanEngraving(e.target.value) });
                }}
              />
              <p role="status">{refused.length > 0 && `We cannot cut ${refused.map((c) => `“${c}”`).join(' or ')}. It is left out.`}</p>
              <p id="a-engrave-note">
                By hand, {euro(ENGRAVING.price)}. {config.engraving.length} of {ENGRAVING.max} used.
              </p>
            </div>
          )}
        </div>
        <div className="panel-end">
          <p>
            <output className="total num" aria-live="polite">
              {euro(b.total)}
            </output>
            <span>{r.base.name}, about {b.weeks} weeks</span>
          </p>
          <a
            className="btn"
            href="#enquire"
            onClick={(e) => {
              e.preventDefault();
              scrollToId('enquire');
            }}
          >
            Enquire
          </a>
          <button type="button" className="go" onClick={copy}>
            {copied ? 'Copied' : 'Copy link'}
          </button>
        </div>
      </div>
    </section>
  );
}
