import '@fontsource-variable/ysabeau';
import '@fontsource-variable/ysabeau-office';
import './styles/base.css';
import './styles/site.css';
import { useEffect, useLayoutEffect, useState } from 'react';
import { initScroll, scrollToId } from './lib/motion';
import { decode, defaults, encode, switchTo, type Config } from './lib/configure';
import type { WatchId } from './lib/watches';
import Nav from './site/Nav';
import Hero from './site/Hero';
import Watches from './site/Watches';
import Calibre from './site/Calibre';
import Bench from './site/Bench';
import Atelier from './site/Atelier';
import Worn from './site/Worn';
import Enquire from './site/Enquire';
import Footer from './site/Footer';
import SunControl from './site/SunControl';

const KEEP = 'valdarno:config';
const sent = () => new URLSearchParams(location.hash.slice(1)).get('c');
function first(): Config {
  let kept: string | null = null;
  try {
    kept = sessionStorage.getItem(KEEP);
  } catch {
    /* storage may be blocked */
  }
  return decode(sent()) ?? decode(kept) ?? defaults('codice');
}

export default function App() {
  const [config, setConfig] = useState<Config>(first);

  // the browser looks for the fragment before there is a page to find it in
  useLayoutEffect(() => {
    const how = (performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming | undefined)?.type;
    if (how === 'reload' || how === 'back_forward') return;
    const el = document.getElementById(sent() ? 'atelier' : location.hash.slice(1));
    if (!el) return;
    let moved = false;
    const stop = () => (moved = true);
    const go = () => !moved && el.scrollIntoView({ behavior: 'instant' });
    go();
    document.fonts.ready.then(go);
    (['wheel', 'touchstart', 'keydown', 'pointerdown'] as const).forEach((e) => window.addEventListener(e, stop, { once: true, passive: true }));
  }, []);
  useEffect(() => initScroll(), []);
  useEffect(() => {
    const on = (e: Event) => {
      setConfig((c) => (c.id === (e as CustomEvent<WatchId>).detail ? c : switchTo(c, (e as CustomEvent<WatchId>).detail)));
      scrollToId('atelier');
    };
    window.addEventListener('valdarno:configure', on);
    return () => window.removeEventListener('valdarno:configure', on);
  }, []);
  // a reload finds the watch as it was left; the note stays in this tab
  useEffect(() => {
    try {
      sessionStorage.setItem(KEEP, encode(config));
    } catch {
      /* not remembered */
    }
  }, [config]);

  return (
    <>
      <a className="skip" href="#watches">
        Skip to the watches
      </a>
      <Nav />
      <main>
        <Hero />
        <Watches />
        <Calibre />
        <Bench />
        <Worn />
        <Atelier config={config} onChange={setConfig} />
        <Enquire config={config} />
      </main>
      <Footer />
      <SunControl />
    </>
  );
}
