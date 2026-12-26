// node pipeline/export_web.mjs [codice ...]   packs pipeline/out/web/*.glb into public/models with EXT_meshopt_compression.
// Positions keep 15 bits over a part's box and normals 12: with fewer, the reflections in polished steel break into steps.
import { mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { MeshoptEncoder } from 'meshoptimizer';
await MeshoptEncoder.ready;
const RAW = 'pipeline/out/web';
const OUT = 'public/models';
mkdirSync(OUT, { recursive: true });
const want = process.argv.slice(2);
const pad = (n) => (4 - (n % 4)) % 4;

for (const file of readdirSync(RAW).filter((f) => f.endsWith('.glb') && (!want.length || want.includes(f.slice(0, -4))))) {
  const src = readFileSync(`${RAW}/${file}`);
  const n = src.readUInt32LE(12);
  const j = JSON.parse(src.subarray(20, 20 + n).toString());
  const bin = src.subarray(28 + n);
  const read = (i) => {
    const a = j.accessors[i];
    const v = j.bufferViews[a.bufferView];
    const T = { 5126: Float32Array, 5125: Uint32Array, 5121: Uint8Array }[a.componentType];
    const b = bin.subarray(v.byteOffset, v.byteOffset + v.byteLength);
    return new T(b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength));
  };
  const chunks = [];
  let at = 0;
  let flat = 0; // where the views would lie unpacked, as the extension asks to be told
  const views = [];
  const accessors = [];
  const put = (bytes, count, stride, mode, filter, target, acc) => {
    const enc = Buffer.from(MeshoptEncoder.encodeGltfBuffer(bytes, count, stride, mode));
    const byteLength = count * stride;
    views.push({ buffer: 1, byteOffset: flat, byteLength, ...(mode === 'ATTRIBUTES' ? { byteStride: stride } : {}), target, extensions: { EXT_meshopt_compression: { buffer: 0, byteOffset: at, byteLength: enc.length, byteStride: stride, count, mode, ...(filter ? { filter } : {}) } } });
    chunks.push(enc, Buffer.alloc(pad(enc.length)));
    at += enc.length + pad(enc.length);
    flat += byteLength + pad(byteLength);
    accessors.push({ bufferView: views.length - 1, count, ...acc });
    return accessors.length - 1;
  };
  for (const node of j.nodes) {
    const mesh = j.meshes[node.mesh];
    if (!mesh.primitives.length) continue;
    const boxes = mesh.primitives.map((p) => j.accessors[p.attributes.POSITION]);
    const lo = [0, 1, 2].map((c) => Math.min(...boxes.map((b) => b.min[c])));
    const hi = [0, 1, 2].map((c) => Math.max(...boxes.map((b) => b.max[c])));
    const s = Math.max(...hi.map((h, c) => h - lo[c])) / 32766;
    const mid = lo.map((l) => l);
    const origin = node.translation;
    // the box goes into the node; the part's own axis, which hands and wheels turn about, into its extras
    node.translation = mid.map((m, c) => +(m + origin[c]).toFixed(6));
    node.scale = [s, s, s];
    if (origin.some((v) => Math.abs(v) > 1e-6)) node.extras = { axis: origin.map((v) => +v.toFixed(6)) };
    for (const p of mesh.primitives) {
      const index = read(p.indices);
      const P = read(p.attributes.POSITION);
      const N = read(p.attributes.NORMAL);
      const C = read(p.attributes.COLOR_0);
      const U = p.attributes.TEXCOORD_0 === undefined ? null : read(p.attributes.TEXCOORD_0);
      const [remap, count] = MeshoptEncoder.reorderMesh(index, true, true); // reorders `index` in place
      const pos = new Uint16Array(count * 4);
      const nrm = new Float32Array(count * 4);
      const col = new Uint8Array(count * 4);
      const tex = U && new Uint16Array(count * 2);
      remap.forEach((to, from) => {
        if (to === 0xffffffff) return;
        for (let c = 0; c < 3; c++) {
          pos[to * 4 + c] = Math.round((P[from * 3 + c] - mid[c]) / s);
          nrm[to * 4 + c] = N[from * 3 + c];
        }
        col.set(C.subarray(from * 4, from * 4 + 4), to * 4);
        if (U) for (let c = 0; c < 2; c++) tex[to * 2 + c] = Math.round(U[from * 2 + c] * 65535);
      });
      const u8 = (a) => new Uint8Array(a.buffer);
      const max = [0, 1, 2].map((c) => { let m = 0; for (let i = c; i < pos.length; i += 4) m = Math.max(m, pos[i]); return m; });
      const min = [0, 1, 2].map((c) => { let m = 65535; for (let i = c; i < pos.length; i += 4) m = Math.min(m, pos[i]); return m; });
      p.attributes = {
        POSITION: put(u8(pos), count, 8, 'ATTRIBUTES', '', 34962, { componentType: 5123, type: 'VEC3', min, max }),
        NORMAL: put(MeshoptEncoder.encodeFilterOct(nrm, count, 8, 12), count, 8, 'ATTRIBUTES', 'OCTAHEDRAL', 34962, { componentType: 5122, normalized: true, type: 'VEC3' }),
        COLOR_0: put(col, count, 4, 'ATTRIBUTES', '', 34962, { componentType: 5121, normalized: true, type: 'VEC4' }),
        ...(U ? { TEXCOORD_0: put(u8(tex), count, 4, 'ATTRIBUTES', '', 34962, { componentType: 5123, normalized: true, type: 'VEC2' }) } : {}),
      };
      const short = count < 65536;
      p.indices = put(u8(short ? Uint16Array.from(index) : index), index.length, short ? 2 : 4, 'TRIANGLES', '', 34963, { componentType: short ? 5123 : 5125, type: 'SCALAR' });
    }
  }
  j.nodes = j.nodes.filter((x) => j.meshes[x.mesh].primitives.length);
  j.scenes[0].nodes = j.nodes.map((_, i) => i);
  j.scenes[0].extras = j.extras;
  delete j.extras;
  Object.assign(j, { accessors, bufferViews: views, buffers: [{ byteLength: at }, { byteLength: flat, extensions: { EXT_meshopt_compression: { fallback: true } } }] });
  j.extensionsUsed = j.extensionsRequired = ['EXT_meshopt_compression', 'KHR_mesh_quantization'];
  let head = Buffer.from(JSON.stringify(j));
  head = Buffer.concat([head, Buffer.alloc(pad(head.length), ' ')]);
  const u32 = (...v) => Buffer.from(new Uint32Array(v).buffer);
  writeFileSync(`${OUT}/${file}`, Buffer.concat([u32(0x46546c67, 2, 28 + head.length + at, head.length, 0x4e4f534a), head, u32(at, 0x004e4942), ...chunks]));
  console.log(file, (statSync(`${OUT}/${file}`).size / 1024).toFixed(0), 'KB', 'json', head.length);
}
