import { useEffect, useRef, useState } from 'react';
import { scrollToId } from '../lib/motion';

const LINKS: [string, string][] = [['watches', 'Watches'], ['calibre', 'Calibre'], ['bench', 'Finishing'], ['worn', 'Worn'], ['atelier', 'Configure'], ['enquire', 'Write to us']];

export default function Nav() {
  const [open, setOpen] = useState(false);
  const [tone, setTone] = useState('light');
  const [away, setAway] = useState(false);
  const menu = useRef<HTMLDialogElement>(null);

  // the bar takes its colour from whatever section lies under it
  useEffect(() => {
    const io = new IntersectionObserver((es) => es.forEach((e) => e.isIntersecting && setTone((e.target as HTMLElement).dataset.tone ?? 'light')), { rootMargin: '-36px 0px -96% 0px' });
    const all = document.querySelectorAll('[data-tone]');
    all.forEach((el) => io.observe(el));
    // a sheet opened over a pale picture turns the ground under the bar dark
    const turned = new MutationObserver((ms) => ms.forEach((m) => (io.unobserve(m.target as Element), io.observe(m.target as Element))));
    all.forEach((el) => turned.observe(el, { attributeFilter: ['data-tone'] }));
    return () => (io.disconnect(), turned.disconnect());
  }, []);
  // out of the way while reading on, back at the first scroll up
  useEffect(() => {
    let y = window.scrollY;
    const f = () => {
      const d = window.scrollY - y;
      if (Math.abs(d) < 6) return;
      setAway(d > 0 && window.scrollY > window.innerHeight * 0.6);
      y = window.scrollY;
    };
    window.addEventListener('scroll', f, { passive: true });
    return () => window.removeEventListener('scroll', f);
  }, []);
  useEffect(() => {
    if (open) menu.current?.showModal();
    else menu.current?.close();
  }, [open]);

  const go = (id: string) => (e: React.MouseEvent) => {
    e.preventDefault();
    setOpen(false);
    requestAnimationFrame(() => scrollToId(id));
  };
  return (
    <header className="nav" data-on={tone} data-away={away}>
      <a className="nav-home" href="#top" onClick={go('top')}>
        Valdarno
      </a>
      <nav aria-label="Main">
        {LINKS.map(([id, t]) => (
          <a key={id} href={`#${id}`} onClick={go(id)}>
            {t}
          </a>
        ))}
      </nav>
      <button type="button" className="nav-menu" aria-haspopup="dialog" onClick={() => setOpen(true)}>
        Menu
      </button>
      <dialog className="menu" data-lenis-prevent ref={menu} aria-label="Menu" onClose={() => setOpen(false)}>
        <button type="button" onClick={() => setOpen(false)}>
          Close
        </button>
        {LINKS.map(([id, t]) => (
          <a key={id} href={`#${id}`} onClick={go(id)}>
            {t}
          </a>
        ))}
      </dialog>
    </header>
  );
}
