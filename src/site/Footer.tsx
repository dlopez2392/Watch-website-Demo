import { useState } from 'react';
import { isStill, setStill } from '../lib/stillness';

export default function Footer() {
  const [still, set] = useState(isStill());
  return (
    <footer className="foot" data-tone="dark">
      <p className="foot-name">Valdarno</p>
      <p>
        Valdarno is a fictional watch house, invented to show what a product site can be. The four watches were modelled for it in full and path-traced, and the configurator draws the same models live in your browser. Nothing here is for sale.
      </p>
      <p>
        The lettering is Ysabeau, a sans serif on Renaissance proportions. The tomb slabs in the floor of Santa Croce were cut in letters like these in the 1400s.
      </p>
      <button type="button" className="go" aria-pressed={still} onClick={() => (setStill(!still), set(!still))}>
        {still ? 'Let things move' : 'Stop all movement'}
      </button>
    </footer>
  );
}
