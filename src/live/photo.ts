import {
  AddEquation, BufferAttribute, BufferGeometry, CustomBlending, DataTexture, FloatType, FramebufferTexture, HalfFloatType, LinearFilter, LinearMipmapLinearFilter, MathUtils, Matrix4, NearestFilter, OneFactor, Quaternion, RGBAFormat, Vector2, Vector3, Vector4, WebGLRenderTarget, type PerspectiveCamera, type Scene, type Texture, type WebGLRenderer,
} from 'three';
import { MeshBVH, MeshBVHUniformStruct, SAH } from 'three-mesh-bvh';
import type { WatchSpec } from '../lib/watches';
import { KIND } from './finish';
import { finishOf } from './materials';
import type { Piece } from './model';
import { Pass } from './shadows';
import { developFragment, overlayFragment, traceFragment } from './trace';

/** What the camera shows beside the panel is the photograph; the rest of the frame is not worth tracing. */
interface Frame {
  gl: WebGLRenderer;
  scene: Scene;
  camera: PerspectiveCamera;
  free: { right: number; bottom: number };
  /** a renderer without a graphics card behind it */
  weak: boolean;
  /** what the lens is focused on */
  focus: Vector3;
  shine(jitter?: [number, number]): void;
  /** long edge of the finished picture, pixels */
  long: number;
}
export interface PhotoOptions extends Frame {
  uniforms: Record<string, { value: any }>; // eslint-disable-line @typescript-eslint/no-explicit-any
  cuts: Record<string, { value: Texture | null }>;
  cutPx: Record<string, number>;
  pieces: Piece[];
  spec: WatchSpec;
  /** longest wait for a finished picture, seconds */
  patience: number;
  progress(p: number): void;
}

const LENS = 0.9; // radius of the aperture, mm: a macro lens stopped well down
const SPP = 360;

/** The share of the canvas that belongs to the picture, from the upper left, and its size in pixels. */
function crop(f: Frame) {
  const c = f.gl.domElement;
  const w = Math.min(1, 1 - f.free.right + (f.free.right ? 0.03 : 0));
  const h = Math.min(1, 1 - f.free.bottom + (f.free.bottom ? 0.03 : 0));
  const pw = c.width * w;
  const ph = c.height * h;
  const k = Math.min(f.long / Math.max(pw, ph), f.gl.capabilities.maxTextureSize / Math.max(pw, ph));
  return { w, h, W: Math.round(pw * k), H: Math.round(ph * k) };
}
const frame = () => new Promise<void>((r) => requestAnimationFrame(() => r()));

async function toBlob(gl: WebGLRenderer, t: WebGLRenderTarget): Promise<Blob> {
  const { width: w, height: h } = t;
  const px = new Uint8Array(w * h * 4);
  gl.readRenderTargetPixels(t, 0, 0, w, h, px);
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const g = c.getContext('2d')!;
  const im = g.createImageData(w, h);
  for (let y = 0; y < h; y++) im.data.set(px.subarray((h - 1 - y) * w * 4, (h - y) * w * 4), y * w * 4);
  for (let i = 3; i < im.data.length; i += 4) im.data[i] = 255;
  g.putImageData(im, 0, 0);
  return new Promise((ok, no) => c.toBlob((b) => (b ? ok(b) : no(new Error('The picture could not be written.'))), 'image/png'));
}

/**
 * The picture a machine makes when it cannot trace: the live view many times over, each time from a slightly different point of
 * the lens, a different point of the sun and a different part of the pixel, and all of them averaged.
 */
async function exposures(f: Frame, n: number, alive: () => boolean, step: (p: number) => void): Promise<WebGLRenderTarget | null> {
  const { gl, scene, camera } = f;
  const { w, h, W, H } = crop(f);
  const one = new WebGLRenderTarget(W, H, { format: RGBAFormat, minFilter: NearestFilter, magFilter: NearestFilter });
  const ext = gl.getContext().getExtension('EXT_color_buffer_float') ?? gl.getContext().getExtension('EXT_color_buffer_half_float');
  const sum = new WebGLRenderTarget(W, H, { format: RGBAFormat, type: ext ? HalfFloatType : undefined, depthBuffer: false, minFilter: NearestFilter, magFilter: NearestFilter });
  const out = new WebGLRenderTarget(W, H, { format: RGBAFormat, depthBuffer: false, generateMipmaps: true, minFilter: LinearMipmapLinearFilter, magFilter: LinearFilter });
  const add = new Pass('varying vec2 vUv; uniform sampler2D uOne; uniform float uK; void main(){ gl_FragColor = vec4(texture2D(uOne, vUv).rgb*uK, 1.); }', { uOne: { value: one.texture }, uK: { value: 1 } });
  Object.assign(add.mesh.material, { transparent: true, blending: CustomBlending, blendEquation: AddEquation, blendSrc: OneFactor, blendDst: OneFactor });
  const end = new Pass('varying vec2 vUv; uniform sampler2D uOne; uniform float uK; void main(){ gl_FragColor = vec4(texture2D(uOne, vUv).rgb*uK, 1.); }', { uOne: { value: sum.texture }, uK: { value: 1 / n } });
  const count = ext ? n : 1;
  end.mesh.material.uniforms.uK.value = 1 / count;
  const eye = camera.clone();
  const base = eye.position.clone();
  const right = new Vector3().setFromMatrixColumn(camera.matrixWorld, 0);
  const up = new Vector3().setFromMatrixColumn(camera.matrixWorld, 1);
  const FW = W / w;
  const FH = H / h;
  const auto = gl.autoClear;
  let done = false;
  try {
    gl.setRenderTarget(sum);
    gl.setClearColor(0, 0);
    gl.clear();
    let t = performance.now();
    for (let i = 0; i < count; i++) {
      const r = Math.sqrt((i + 0.5) / count);
      const a = i * 2.399963;
      eye.position.copy(base).addScaledVector(right, LENS * r * Math.cos(a)).addScaledVector(up, LENS * r * Math.sin(a));
      eye.up.copy(camera.up);
      eye.lookAt(f.focus);
      const jx = MathUtils.euclideanModulo(i * 0.7548776662, 1) - 0.5;
      const jy = MathUtils.euclideanModulo(i * 0.5698402909, 1) - 0.5;
      eye.setViewOffset(FW, FH, (FW * f.free.right) / 2 + jx, (FH * f.free.bottom) / 2 + jy, W, H);
      eye.updateMatrixWorld(true);
      f.shine([Math.cos(a * 1.7) * r, Math.sin(a * 1.7) * r]);
      gl.autoClear = true;
      gl.setRenderTarget(one);
      gl.render(scene, eye);
      gl.autoClear = false;
      add.render(gl, sum);
      gl.autoClear = auto;
      // hand the thread back often enough for the page to stay alive
      if (performance.now() - t > 14 || i % 4 === 3) {
        gl.setRenderTarget(null);
        step((i + 1) / count);
        await frame();
        t = performance.now();
        if (!alive()) return null;
      }
    }
    end.render(gl, out);
    done = true;
    return out;
  } finally {
    gl.autoClear = auto;
    if (alive()) gl.setRenderTarget(null);
    [one, sum].forEach((t) => t.dispose());
    if (!done) out.dispose();
    add.dispose();
    end.dispose();
  }
}

/** A still without the show, for a picture saved from the live view. */
export async function still(f: Frame): Promise<Blob> {
  const t = await exposures(f, f.weak ? 12 : 48, () => true, () => undefined);
  try {
    return await toBlob(f.gl, t!);
  } finally {
    t?.dispose();
  }
}

/** Meshes as the tracer reads them: one tree of triangles in the room, what each corner carries, and what each piece is made of. */
function gather(o: PhotoOptions) {
  const use = o.pieces.filter((p) => p.mesh.visible && p.mesh.parent!.visible);
  let nv = 0;
  let ni = 0;
  use.forEach(({ mesh: { geometry: g } }) => ((nv += g.attributes.position.count), (ni += g.index!.count)));
  const W = 2048;
  const P = new Float32Array(nv * 3);
  const I = new Uint32Array(ni);
  const vert = new Float32Array(W * Math.ceil((nv * 3) / W) * 4);
  const piece = new Float32Array(use.length * 5 * 4);
  const v = new Vector3();
  const q = new Quaternion();
  const e = new Vector3();
  let a = 0;
  let b = 0;
  use.forEach((p, id) => {
    const g = p.mesh.geometry;
    const M: Matrix4 = p.mesh.matrixWorld;
    const { position, normal, aux, uv } = g.attributes;
    const f = finishOf(p.name, p.part, o.spec);
    M.decompose(e, q, v);
    piece.set([...f.c, f.metal ?? 1, f.rough, f.aniso ?? 0, f.f0 ?? 0.04, KIND[f.kind], f.coat?.[0] ?? 0, f.coat?.[1] ?? 0.1, 0, f.haze ?? 0, q.x, q.y, q.z, q.w, ...(f.more ?? [0, 0, 0]), 0], id * 20);
    const n = position.count;
    for (let i = 0; i < n; i++) {
      v.fromBufferAttribute(position, i);
      vert.set([v.x, v.y, v.z, id, normal.getX(i), normal.getY(i), normal.getZ(i), aux.getW(i), uv.getX(i), uv.getY(i), aux.getY(i), aux.getZ(i)], (a + i) * 12);
      v.applyMatrix4(M).toArray(P, (a + i) * 3);
    }
    const x = g.index!.array;
    for (let i = 0; i < x.length; i++) I[b + i] = x[i] + a;
    a += n;
    b += x.length;
  });
  const geo = new BufferGeometry();
  geo.setAttribute('position', new BufferAttribute(P, 3));
  geo.setIndex(new BufferAttribute(I, 1));
  const bvh = new MeshBVH(geo, { strategy: SAH, maxLeafSize: 6 } as ConstructorParameters<typeof MeshBVH>[1]);
  const tree = new MeshBVHUniformStruct();
  tree.updateFrom(bvh);
  const tex = (d: Float32Array<ArrayBuffer>, w: number, h: number) => {
    const t = new DataTexture(d, w, h, RGBAFormat, FloatType);
    t.minFilter = t.magFilter = NearestFilter;
    t.needsUpdate = true;
    return t;
  };
  geo.dispose();
  return { tree, vert: tex(vert, W, vert.length / 4 / W), piece: tex(piece, 5, use.length) };
}

export class Photo {
  private alive = true;
  private held = false;
  private back: FramebufferTexture;
  private front: WebGLRenderTarget | null = null;
  private overlay: Pass;
  private kit: { dispose(): void }[] = [];

  constructor(private o: PhotoOptions) {
    // keep the last live frame: the photograph grows out of it
    const { gl } = o;
    const c = gl.domElement;
    this.back = new FramebufferTexture(c.width, c.height);
    this.back.minFilter = this.back.magFilter = NearestFilter;
    gl.setRenderTarget(null);
    gl.render(o.scene, o.camera);
    gl.copyFramebufferToTexture(this.back);
    this.overlay = new Pass(overlayFragment, { uBack: { value: this.back }, uFront: { value: null }, uRect: { value: new Vector4() }, uMix: { value: 0 } });
  }
  start() {
    void this.make().catch((e) => {
      if (!this.alive) return;
      console.warn('The photograph fell back to a still.', e);
      return this.fallBack().catch(() => this.alive && this.o.progress(1));
    });
  }
  pause(on: boolean) {
    this.held = on;
    if (!on && this.front) this.show(1);
  }
  private show(mix: number) {
    if (!this.front) return;
    const { w, h } = crop(this.o);
    const u = this.overlay.mesh.material.uniforms;
    u.uFront.value = this.front.texture;
    u.uRect.value.set(0, 1 - h, w, h);
    u.uMix.value = mix;
    this.o.gl.setViewport(0, 0, this.o.gl.domElement.clientWidth, this.o.gl.domElement.clientHeight);
    this.overlay.render(this.o.gl, null);
  }

  private async fallBack() {
    this.scrap();
    const t = await exposures(this.o, this.o.weak ? 16 : 64, () => this.alive, (p) => this.o.progress(Math.min(0.99, p)));
    if (!this.alive || !t) return void t?.dispose();
    this.front = t;
    this.show(1);
    this.o.progress(1);
  }

  private async make() {
    const { o } = this;
    const { gl, uniforms: u, camera } = o;
    const ctx = gl.getContext() as WebGL2RenderingContext;
    if (o.weak || !ctx.getExtension('EXT_color_buffer_float') || ctx.getParameter(ctx.MAX_TEXTURE_IMAGE_UNITS) < 16) return this.fallBack();
    await frame();
    if (!this.alive) return;
    const { w, h, W, H } = crop(o);
    const mesh = gather(o);
    this.kit.push(mesh.vert, mesh.piece, mesh.tree as unknown as { dispose(): void });
    const target = () => {
      const t = new WebGLRenderTarget(W, H, { format: RGBAFormat, type: FloatType, minFilter: NearestFilter, magFilter: NearestFilter, depthBuffer: false });
      this.kit.push(t);
      return t;
    };
    let from = target();
    let to = target();
    const back = o.spec.displayBack;
    const slotA = back && o.pieces.some((p) => p.part === 'bridges') ? 'bridge' : o.spec.bezel === 'dive' ? 'ceramic' : o.spec.bezel === 'gmt' ? 'gmt' : 'bridge';
    const slotB = back ? 'back' : 'medal';
    const pass = new Pass(
      traceFragment,
      {
        ...u,
        uBvh: { value: mesh.tree },
        uVert: { value: mesh.vert },
        uPiece: { value: mesh.piece },
        uPrev: { value: null },
        uCutA: o.cuts[slotA],
        uCutB: o.cuts[slotB],
        uCutAB: { value: new Vector2(o.cutPx[slotA], o.cutPx[slotB]) },
        uCamW: { value: camera.matrixWorld.clone() },
        uCamP: { value: camera.projectionMatrixInverse.clone() },
        uCrop: { value: new Vector4(-1, 1 - 2 * h, 2 * w, 2 * h) },
        uSizePx: { value: new Vector2(W, H) },
        uFocus: { value: o.focus },
        uLens: { value: LENS },
        uPass: { value: 0 },
      },
      { STEPS: 12, BOUNCES: 6 },
    );
    this.kit.push(pass);
    const develop = new Pass(developFragment, { uSum: { value: null }, uSoft: { value: 0 }, uLook: u.uLook, uExposure: u.uExposure });
    this.kit.push(develop);
    this.front = new WebGLRenderTarget(W, H, { format: RGBAFormat, depthBuffer: false, generateMipmaps: true, minFilter: LinearMipmapLinearFilter, magFilter: LinearFilter });
    // the program is long; let it compile beside the page where the browser can
    const report = gl.debug.onShaderError;
    let broken = false;
    gl.debug.onShaderError = () => (broken = true);
    this.kit.push({ dispose: () => (gl.debug.onShaderError = report) });
    await pass.compile(gl);
    if (!this.alive) return;
    while (ctx.getError() && !ctx.isContextLost()); // whatever came before is not ours
    gl.setRenderTarget(to);
    gl.setClearColor(0, 0);
    gl.clear();
    gl.setRenderTarget(from);
    gl.clear();
    const whole = ctx.checkFramebufferStatus(ctx.FRAMEBUFFER) === ctx.FRAMEBUFFER_COMPLETE;
    gl.setRenderTarget(null);
    if (!whole || ctx.getError()) throw new Error('There is no room for a picture of this size.');

    // Tiles: as much of the picture per frame as the machine does in about a fiftieth of a second.
    let area = 160 * 160;
    let x = 0;
    let y = 0;
    let spp = 0;
    let shown = 0;
    let lastShown = 0;
    let row = 0;
    const begun = performance.now();
    let held = 0;
    let t = begun;
    // a tab in the background is given no frames: that time says nothing about the machine
    let away = 0;
    let hid = document.hidden ? begun : 0;
    const looked = () => {
      if (document.hidden) hid = performance.now();
      else if (hid) {
        away += performance.now() - hid;
        hid = 0;
      }
    };
    document.addEventListener('visibilitychange', looked);
    this.kit.push({ dispose: () => document.removeEventListener('visibilitychange', looked) });
    const uni = pass.mesh.material.uniforms;
    while (this.alive) {
      if (this.held) {
        await new Promise((r) => setTimeout(r, 200));
        held += performance.now() - t;
        t = performance.now();
        away = 0;
        continue;
      }
      const side = Math.max(16, Math.round(Math.sqrt(area)));
      const tw = Math.min(area > W * 64 ? W : side, W - x);
      if (x === 0) row = Math.min(Math.max(16, area > W * 64 ? Math.round(area / W) : side), H - y);
      uni.uPrev.value = from.texture;
      uni.uPass.value = spp;
      to.scissorTest = true;
      to.scissor.set(x, y, tw, row);
      const auto = gl.autoClear;
      gl.autoClear = false;
      pass.render(gl, to);
      gl.autoClear = auto;
      gl.setRenderTarget(null);
      if (broken) throw new Error('This graphics driver cannot compile the tracer.');
      x += tw;
      if (x >= W) {
        x = 0;
        y += row;
        if (y >= H) {
          y = 0;
          spp++;
          [from, to] = [to, from];
        }
      }
      ctx.flush();
      const time = (performance.now() - begun - held) / 1000;
      const frac = (spp + (y + (x / W) * row) / H) / SPP;
      const p = Math.min(1, Math.max(frac, (time / o.patience) * (spp >= 24 ? 1 : 0.5)));
      if (spp > shown && (performance.now() - lastShown > 260 || p >= 1)) {
        shown = spp;
        lastShown = performance.now();
        develop.mesh.material.uniforms.uSum.value = from.texture;
        develop.mesh.material.uniforms.uSoft.value = Math.min(0.9, 1.6 / Math.sqrt(spp));
        develop.render(gl, this.front);
        this.show(Math.min(1, spp / 20));
      }
      if (p >= 1 && x === 0 && y === 0 && shown === spp) break;
      o.progress(Math.min(0.99, p));
      await frame();
      const now = performance.now();
      const ms = now - t - away;
      held += away;
      away = 0;
      t = now;
      area = MathUtils.clamp(area * MathUtils.clamp(20 / Math.max(ms, 4), 0.6, 1.25), 24 * 24, W * H);
      // a machine that would need many minutes gets the other kind of picture
      if (time > 6 && frac * SPP < 24 && (time / Math.max(frac * SPP, 1e-3)) * 24 > o.patience) {
        this.front.dispose();
        this.front = null;
        return this.fallBack();
      }
      if (ctx.isContextLost()) return;
    }
    if (!this.alive) return;
    this.scrap();
    o.progress(1);
  }
  /** What only the making of the picture needed. */
  private scrap() {
    this.kit.forEach((k) => k.dispose());
    this.kit = [];
  }

  async blob(): Promise<Blob> {
    if (!this.front) throw new Error('The picture is not finished.');
    return toBlob(this.o.gl, this.front);
  }
  dispose() {
    this.alive = false;
    this.scrap();
    this.front?.dispose();
    this.back.dispose();
    this.overlay.dispose();
    this.o.gl.setRenderTarget(null);
  }
}
