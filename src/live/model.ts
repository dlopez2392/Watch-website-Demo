import { BufferAttribute, BufferGeometry, Group, Matrix4, Mesh, Vector3, type ShaderMaterial } from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { HAIR, coilAt, trainAt } from './train';

export interface Piece {
  mesh: Mesh<BufferGeometry, ShaderMaterial>;
  part: string;
  name: string;
}
export interface Assembly {
  root: Group;
  parts: Map<string, Group>;
  pieces: Piece[];
  k: number;
  kz: number;
  low: number;
  high: number;
}

const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);

/** Unpacks a file into plain float geometry in millimetres, one group per part, each turning about its own axis. */
export async function load(url: string): Promise<Assembly> {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: ${r.status}`);
  const gltf = await loader.parseAsync(await r.arrayBuffer(), '');
  const x = gltf.scene.userData as { k?: number; kz?: number; low?: number; high?: number; uv: [number, number] };
  const root = new Group();
  const parts = new Map<string, Group>();
  const pieces: Piece[] = [];
  gltf.scene.updateMatrixWorld(true);
  for (const node of gltf.scene.children) {
    const part = new Group();
    part.name = node.name;
    const axis = (node.userData.axis as number[] | undefined) ?? [0, 0, 0];
    part.position.fromArray(axis);
    parts.set(node.name, part);
    root.add(part);
    const M = new Matrix4().makeTranslation(-axis[0], -axis[1], -axis[2]).multiply(node.matrix);
    node.traverse((o) => {
      const src = o as Mesh;
      if (!src.isMesh) return;
      const g = src.geometry;
      const n = g.attributes.position.count;
      const P = new Float32Array(n * 3);
      const N = new Float32Array(n * 3);
      const A = new Uint8Array(n * 4);
      const U = new Float32Array(n * 2);
      const v = new Vector3();
      const { position, normal, color, uv } = g.attributes;
      for (let i = 0; i < n; i++) {
        v.fromBufferAttribute(position, i).applyMatrix4(M).toArray(P, i * 3);
        v.fromBufferAttribute(normal, i).normalize().toArray(N, i * 3);
        A[i * 4] = color.getX(i) * 255 + 0.5;
        A[i * 4 + 1] = color.getY(i) * 255 + 0.5;
        A[i * 4 + 2] = color.getZ(i) * 255 + 0.5;
        A[i * 4 + 3] = color.getW(i) * 255 + 0.5;
        if (uv) {
          U[i * 2] = (uv.getX(i) * x.uv[1] + x.uv[0]) * 10;
          U[i * 2 + 1] = (uv.getY(i) * x.uv[1] + x.uv[0]) * 10;
        }
      }
      const out = new BufferGeometry();
      out.setAttribute('position', new BufferAttribute(P, 3));
      out.setAttribute('normal', new BufferAttribute(N, 3));
      out.setAttribute('aux', new BufferAttribute(A, 4, true));
      out.setAttribute('uv', new BufferAttribute(U, 2));
      out.setIndex(new BufferAttribute(g.index!.array.slice() as Uint16Array, 1));
      const mesh = new Mesh<BufferGeometry, ShaderMaterial>(out);
      mesh.frustumCulled = false;
      part.add(mesh);
      pieces.push({ mesh, part: node.name, name: (src.material as { name: string }).name });
      g.dispose();
    });
  }
  return { root, parts, pieces, k: x.k ?? 1, kz: x.kz ?? 1, low: x.low ?? 0, high: x.high ?? 0 };
}

/* ------------------------------------------------------------------ the calibre, running */

export class Running {
  private coil: BufferGeometry;
  private n = 300;
  readonly piece: Piece;
  constructor(readonly a: Assembly) {
    // a flat ribbon wound on edge: four corners to a section
    const g = (this.coil = new BufferGeometry());
    const n = this.n;
    g.setAttribute('position', new BufferAttribute(new Float32Array(n * 24), 3));
    g.setAttribute('normal', new BufferAttribute(new Float32Array(n * 24), 3));
    g.setAttribute('aux', new BufferAttribute(new Uint8Array(n * 32).fill(200), 4, true));
    g.setAttribute('uv', new BufferAttribute(new Float32Array(n * 16), 2));
    const ix: number[] = [];
    for (let i = 0; i < n - 1; i++)
      for (let f = 0; f < 4; f++) {
        const p = i * 8 + f * 2;
        ix.push(p, p + 1, p + 9, p, p + 9, p + 8);
      }
    g.setIndex(ix);
    const mesh = new Mesh<BufferGeometry, ShaderMaterial>(g);
    mesh.frustumCulled = false;
    a.parts.get('hairspring')!.add(mesh);
    this.piece = { mesh, part: 'hairspring', name: 'blued_spring' };
    a.pieces.push(this.piece);
    this.set(0);
  }
  set(t: number) {
    const st = trainAt(t);
    for (const [name, a] of Object.entries(st)) this.a.parts.get(name)!.rotation.z = a;
    const P = this.coil.attributes.position.array as Float32Array;
    const N = this.coil.attributes.normal.array as Float32Array;
    const { z0, z1, w } = HAIR;
    for (let i = 0; i < this.n; i++) {
      const [r, a] = coilAt(i / (this.n - 1), st.balance);
      const c = Math.cos(a);
      const s = Math.sin(a);
      // back, outside, front, inside; every face has its own two corners, so the edges stay crisp
      const q = [
        [r - w / 2, z0, r + w / 2, z0, 0, -1],
        [r + w / 2, z0, r + w / 2, z1, 1, 0],
        [r + w / 2, z1, r - w / 2, z1, 0, 1],
        [r - w / 2, z1, r - w / 2, z0, -1, 0],
      ];
      q.forEach(([ra, za, rb, zb, nr, nz], f) => {
        const k = (i * 8 + f * 2) * 3;
        P[k] = ra * c;
        P[k + 1] = ra * s;
        P[k + 2] = za;
        P[k + 3] = rb * c;
        P[k + 4] = rb * s;
        P[k + 5] = zb;
        for (const o of [0, 3]) {
          N[k + o] = nr * c;
          N[k + o + 1] = nr * s;
          N[k + o + 2] = nz;
        }
      });
    }
    this.coil.attributes.position.needsUpdate = true;
    this.coil.attributes.normal.needsUpdate = true;
  }
}
