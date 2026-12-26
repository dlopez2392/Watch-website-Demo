import '@fontsource-variable/ysabeau';
import '@fontsource-variable/ysabeau-office';
import './styles/base.css';
import './styles/site.css';
import { useEffect, useRef, useState } from 'react';
import { initScroll, scrollToId } from './lib/motion';
import { decode, defaults, encode, switchTo, type Config } from './lib/configure';
import type { WatchId } from './lib/watches';
import Nav from './site/Nav';
import Hero from './site/Hero';
import Watches from './site/Watches';
import Calibre from './site/Calibre';
import Bench from './site/Bench';
import Atelier from './site/Atelier';
import Enquire from './site/Enquire';
import Footer from './site/Footer';
import SunControl from './site/SunControl';

export default function App() {
  const [config, setConfig] = useState<Config>(() => decode(new URLSearchParams(location.search).get('c')) ?? defaults('codice'));
  const touched = useRef(false);
  const change = (c: Config) => {
    touched.current = true;
    setConfig(c);
  };

  useEffect(() => initScroll(), []);
  useEffect(() => {
    const on = (e: Event) => {
      touched.current = true;
      setConfig((c) => switchTo(c, (e as CustomEvent<WatchId>).detail));
      scrollToId('atelier');
    };
    window.addEventListener('valdarno:configure', on);
    return () => window.removeEventListener('valdarno:configure', on);
  }, []);
  // the address carries the configuration, so it can be sent to someone or come back to
  useEffect(() => {
    if (!touched.current) return;
    const t = setTimeout(() => {
      const u = new URL(location.href);
      u.searchParams.set('c', encode(config));
      history.replaceState(history.state, '', u);
    }, 400);
    return () => clearTimeout(t);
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
        <Atelier config={config} onChange={change} />
        <Enquire config={config} />
      </main>
      <Footer />
      <SunControl />
    </>
  );
}
