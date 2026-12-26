import { useState } from 'react';
import { isStill, setStill } from '../lib/stillness';

export default function Footer() {
  const [still, set] = useState(isStill());
  return (
    <footer className="foot" data-tone="dark">
      <p className="foot-name">Valdarno</p>
      <p>
        Valdarno is a fictional watch house, invented to show what a product site can be. The four watches were modelled for it in full and path-traced, and the configurator draws the same models live in your browser. The people and places in the photographs were made by an image model, and the true dials laid into them. Nothing here is for sale.
      </p>
      <p>
        The lettering is Ysabeau, a sans serif on Renaissance proportions. The tomb slabs in the floor of Santa Croce were cut in letters like these in the 1400s.
      </p>
      <button type="button" className="go" onClick={() => (setStill(!still), set(!still))}>
        {still ? 'Allow motion' : 'Stop all motion'}
      </button>
    </footer>
  );
}
