// Hands the pipeline what only the browser code knows: the printed artwork, the calibre as meshes, and the specs.
import '@fontsource-variable/ysabeau';
import '@fontsource-variable/ysabeau-office';
import * as THREE from 'three';
import { GLTFExporter } from 'three/examples/jsm/exporters/GLTFExporter.js';
import { WATCHES, watchById } from '../../src/lib/watches';
import { CHOICES, defaults, resolve, toSpec } from '../../src/lib/configure';
import { AX, LV, zOf, JEWELS, SCREWS } from '../../src/lib/calibre';
import { buildWatch } from '../../src/model/buildWatch';
import { bezelTexture, casebackTexture, dialReliefTexture, dialTexture, engravingTexture, fontsReady, medallionTexture } from '../../src/model/textures';

const png = (t: THREE.Texture | null) => (t ? (t.image as HTMLCanvasElement).toDataURL('image/png').split(',')[1] : null);
const b64 = (buf: ArrayBuffer) => {
  const b = new Uint8Array(buf);
  let s = '';
  for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode(...b.subarray(i, i + 32768));
  return btoa(s);
};

const jobs: Record<string, () => Promise<string | null> | string | null> = {
  'data/watches.json': () => btoa(unescape(encodeURIComponent(JSON.stringify(WATCHES, null, 1)))),
  'data/calibre.json': () => btoa(JSON.stringify({ AX, LV, z: Object.fromEntries(Object.entries(LV).map(([k, v]) => [k, Array.isArray(v) ? v.map(zOf) : zOf(v as number)])), JEWELS, SCREWS }, null, 1)),
  'data/movement.glb': async () => {
    const m = buildWatch(watchById('codice'), { movement: true, detail: 1, textureSize: 2048 });
    m.tick(10 * 3600 + 9 * 60 + 36);
    m.pose(() => 0, () => 0);
    const out = new THREE.Group();
    const keep = new Set(['mainplate', 'barrel', 'centreWheel', 'thirdWheel', 'fourthWheel', 'escapeWheel', 'palletFork', 'balance', 'hairspring', 'balanceCock', 'bridges', 'keyless', 'jewels', 'screws']);
    for (const p of m.parts) if (keep.has(p.id)) out.add(p.group);
    const kill: THREE.Object3D[] = [];
    out.traverse((o) => {
      if ((o as unknown as { isLineSegments2?: boolean }).isLineSegments2 || o.userData.proxy) kill.push(o);
      // shaders are written in Blender; only names and UVs travel
      const mesh = o as THREE.Mesh;
      if (mesh.isMesh) {
        const strip = (x: THREE.Material) => new THREE.MeshStandardMaterial({ name: x.name || 'engraving', color: '#888888' });
        mesh.material = Array.isArray(mesh.material) ? mesh.material.map(strip) : strip(mesh.material);
      }
    });
    kill.forEach((o) => o.parent?.remove(o));
    return b64((await new GLTFExporter().parseAsync(out, { binary: true })) as ArrayBuffer);
  },
};
const S = 4096;
const art = (id: string, spec: ReturnType<typeof watchById>) => {
  const diver = spec.bezel === 'dive';
  const opts = { applied: spec.applied !== 'none' || diver, sunk: spec.seconds === 'small' && spec.dial.style === 'sector' };
  jobs[`tex/${id}-dial.png`] = () => png(dialTexture(spec.dial, S, opts));
  jobs[`tex/${id}-relief.png`] = () => png(dialReliefTexture(spec.dial, S));
  if (spec.bezel !== 'smooth') jobs[`tex/${id}-bezel.png`] = () => png(bezelTexture(diver ? 'dive' : 'gmt', diver ? 19.2 : 19.02, S / 2, spec.dial.insert));
};
for (const w of WATCHES) {
  art(w.id, w);
  if (w.displayBack) {
    // every calibre says what it is: the same parsing as buildMovement.ts
    const cal = w.specs.find(([k]) => k === 'Calibre')![1];
    jobs[`tex/${w.id}-engraving.png`] = () => png(engravingTexture(S, Number(/(\d+) jewels/.exec(cal)![1]), cal.split(',')[0]));
    jobs[`tex/${w.id}-caseback.png`] = () => png(casebackTexture(`VALDARNO · FIRENZE · ${w.name.toUpperCase()} · REF. ${w.ref} · N° 001`, undefined, S * 2));
  }
  for (const d of CHOICES[w.id].dials.slice(1)) art(`${w.id}-${d.id}`, toSpec(resolve({ ...defaults(w.id), dial: d.id })));
}
jobs['tex/engraving.png'] = () => png(engravingTexture(S, 19, 'V.31'));
jobs['tex/tirreno-medallion.png'] = () => png(medallionTexture('LIVORNO', '300 M  ·  30 BAR', S / 2));

declare global { interface Window { jobs: string[]; run(name: string): Promise<string | null> } }
fontsReady().then(() => {
  window.run = async (n) => jobs[n]();
  window.jobs = Object.keys(jobs);
});
