import { Color, Group, LinearFilter, LinearMipmapLinearFilter, LinearSRGBColorSpace, Matrix4, Mesh, MirroredRepeatWrapping, NoColorSpace, NoToneMapping, PerspectiveCamera, PlaneGeometry, SRGBColorSpace, Scene, ShaderMaterial, Texture, Vector2, Vector3, Vector4, WebGLRenderer } from 'three';
import { fontsReady, bezelTexture, casebackTexture, dialTexture, engravingTexture, medallionTexture } from '../model/textures';
import { onStill, isStill } from '../lib/stillness';
import { onSun, sunValue } from '../lib/sun';
import type { WatchId, WatchSpec } from '../lib/watches';
import type { View, Viewer, ViewerEvents } from './api';
import { Wardrobe, finishOf } from './materials';
import { Running, load, type Assembly } from './model';
import { roomUniforms, setRoom } from './room';
import { REACH, Shadows, silhouette } from './shadows';
import { floorFragment, floorVertex } from './shade';
import { bitmap, hideTile, lookTable, noiseTile } from './tiles';
import { secondsAt } from './train';
import type { Photo } from './photo';

const BASE = `${import.meta.env.BASE_URL}models/`;
const TAU = Math.PI * 2;
const RAD = Math.PI / 180;
const START = 10 * 3600 + 9 * 60 + 36; // ten past ten, as in every picture on the site

/** How the table is turned, how high the eye stands, what must fit in the frame, and what it looks at (mm on the table). */
interface Pose {
  az: number;
  el: number;
  fit: number;
  dist: number;
  x: number;
  y: number;
  flip: number;
}
const POSES: Record<View, Omit<Pose, 'flip'>> = {
  three: { az: -20, el: 53, fit: 69, dist: 236, x: 0, y: -2 },
  dial: { az: -9, el: 71, fit: 41, dist: 210, x: 0, y: 0 },
  side: { az: -58, el: 17, fit: 60, dist: 230, x: 0, y: 0 },
  strap: { az: -34, el: 47, fit: 150, dist: 420, x: 0, y: 24 },
  back: { az: 14, el: 60, fit: 56, dist: 230, x: 0, y: 0 },
};
/** What the eye may do by hand. */
const EL: [number, number] = [6 * RAD, 88 * RAD];
/** tooth of the grain, polish (below zero: wet, with drops), brightness, depth of the tool marks */
const STONE: Record<WatchId, [number, number, number, number]> = { codice: [0.14, 0, 0.7, 2.2], lungarno: [0.05, 0.35, 0.86, 1], tirreno: [0.09, -1, 1, 1], doppiofuso: [0.05, 1, 0.88, 1] };

interface Stage {
  spec: WatchSpec;
  a: Assembly;
  stone: Texture;
  stoneN: Texture;
  /** mean colour of the slab */
  mean: Color;
}

export function createViewer(canvas: HTMLCanvasElement, ev: ViewerEvents): Viewer {
  let gl: WebGLRenderer;
  try {
    gl = new WebGLRenderer({ canvas, antialias: true, alpha: false, stencil: false, powerPreference: 'high-performance' });
  } catch (e) {
    throw new Error('This browser has no WebGL2, so the watch cannot be drawn live.', { cause: e });
  }
  return new Live(canvas, gl, ev);
}

class Live implements Viewer {
  private scene = new Scene();
  private table = new Group();
  private holder = new Group();
  private camera = new PerspectiveCamera(16, 1, 20, 2600);
  private floor: Mesh<PlaneGeometry, ShaderMaterial>;
  private u: ReturnType<typeof roomUniforms> & Record<string, { value: any }>; // eslint-disable-line @typescript-eslint/no-explicit-any
  private cuts: Record<string, { value: Texture | null }> = { bridge: { value: null }, gmt: { value: null }, ceramic: { value: null }, back: { value: null }, medal: { value: null } };
  private cutPx: Record<string, number> = { bridge: 2048, gmt: 2048, ceramic: 2048, back: 4096, medal: 2048 };
  private wardrobe: Wardrobe;
  private shadows: Shadows;
  private stages = new Map<WatchId, Promise<Stage>>();
  private stage: Stage | null = null;
  private basics: Promise<void> | null = null;
  private calibre: Running | null = null;
  private calibreJob: Promise<void> | null = null;
  private art = new Map<string, string>(); // what each drawn texture was drawn from

  private view: View = 'three';
  private now: Pose = { az: 0, el: 1, fit: 66, dist: 236, x: 0, y: 0, flip: 0 };
  private vel: Pose = { az: 0, el: 0, fit: 0, dist: 0, x: 0, y: 0, flip: 0 };
  private goal: Pose = { ...this.now };
  private speed = 4.6;
  private spin = 0;
  private lastTurn = 0;
  private pushed = 0;
  private pads = new Map<number, [number, number]>();
  private pinch = 0;
  private pinched = false;
  private free = { right: 0, bottom: 0 };

  private on = true;
  private dead = false;
  private lost = false;
  private raf = 0;
  private timer = 0;
  private last = 0;
  private clock = 0;
  private token = 0;
  private dirty = { frame: true, sun: true, watch: true };
  private settled = false;
  private weak: boolean;
  private small: boolean;
  private ratio: number;
  private slow = 0;
  private photo: Photo | null = null;
  private photoJob = 0;
  /** seconds a photograph may take, and its long edge */
  private patience = 75;
  private long = 1680;
  private off: (() => void)[] = [];

  constructor(
    private canvas: HTMLCanvasElement,
    private gl: WebGLRenderer,
    private ev: ViewerEvents,
  ) {
    const dbg = gl.getContext().getExtension('WEBGL_debug_renderer_info');
    const name = dbg ? String(gl.getContext().getParameter(dbg.UNMASKED_RENDERER_WEBGL)) : '';
    this.weak = /swiftshader|llvmpipe|software|basic render/i.test(name);
    this.small = matchMedia('(max-width: 900px), (pointer: coarse)').matches;
    this.ratio = this.weak ? 1 : Math.min(devicePixelRatio || 1, 2);
    gl.toneMapping = NoToneMapping;
    gl.outputColorSpace = LinearSRGBColorSpace; // the shaders end in display values themselves
    gl.autoClear = true;
    gl.info.autoReset = true;

    const v4 = (...a: [number, number, number, number]) => ({ value: new Vector4(...a) });
    this.u = Object.assign(roomUniforms(), {
      uNoise: { value: null },
      uStreak: { value: null },
      uHide: { value: null },
      uLook: { value: null },
      uExposure: { value: 1 },
      uK: { value: 1 },
      uStrapW: { value: new Vector2(10, 8) },
      uInkBase: { value: new Vector3() },
      uInkRing: { value: new Vector3() },
      uInk: { value: new Vector3() },
      uAccent: { value: new Vector3() },
      uArt: { value: null as Texture | null },
      uArtDial: { value: null as Texture | null },
      uWatchInv: { value: new Matrix4() },
      uShadowM: { value: new Matrix4() },
      uShadow: { value: null },
      uShadowTexel: { value: 1 / 2048 },
      uShadowWide: { value: 0.02 },
      uFloorLit: { value: null },
      uFloorShade: { value: null },
      uFloorAO: { value: null },
      uTable: v4(1, 0, 1 / REACH, 512),
      uWell: v4(0.4, 16.4, 2, 1),
      uGlass: v4(0, 0, 0, 0),
      uGlassBack: v4(0, 0, 0, 0),
      uBounce: { value: new Vector3() },
      uWall: { value: new Vector3() },
      uStone: { value: null as Texture | null },
      uStoneN: { value: null as Texture | null },
      uStoneK: v4(1, 0, 1, 1),
    });
    this.wardrobe = new Wardrobe(this.u, this.weak ? 5 : this.small ? 7 : 9, !this.small && !this.weak);
    this.shadows = new Shadows(this.u, this.small || this.weak ? 1024 : 2048);
    this.floor = new Mesh(new PlaneGeometry(3200, 3200), new ShaderMaterial({ name: 'stone', vertexShader: floorVertex, fragmentShader: floorFragment, uniforms: this.u }));
    this.floor.frustumCulled = false;
    this.floor.renderOrder = 5; // after the watch, which hides much of it
    this.table.add(this.holder);
    this.scene.add(this.table, this.floor);
    this.scene.matrixWorldAutoUpdate = true;
    this.camera.up.set(0, 0, 1);
    this.camera.layers.enable(1);
    this.jump('three');

    this.prepareOnce().catch(() => undefined); // reported by show()

    const ro = new ResizeObserver(() => this.size());
    ro.observe(canvas);
    const io = new IntersectionObserver((es) => this.glimpse(es[es.length - 1].isIntersecting));
    io.observe(canvas);
    this.off.push(
      () => ro.disconnect(),
      () => io.disconnect(),
      onSun(() => this.touch('sun')),
      onStill(() => this.touch('frame')),
    );
    const listen = <K extends keyof HTMLElementEventMap>(k: K, f: (e: HTMLElementEventMap[K]) => void, o?: AddEventListenerOptions) => {
      canvas.addEventListener(k, f, o);
      this.off.push(() => canvas.removeEventListener(k, f, o));
    };
    listen('pointerdown', (e) => {
      this.pads.set(e.pointerId, [e.clientX, e.clientY]);
      this.spin = 0;
      if (this.pads.size === 2) {
        this.pinch = this.gap();
        this.pinched = true;
      }
    });
    listen('pointermove', (e) => {
      if (!this.pads.has(e.pointerId)) return;
      this.pads.set(e.pointerId, [e.clientX, e.clientY]);
      if (this.pads.size !== 2) return;
      const g = this.gap();
      if (this.pinch > 0) this.zoom(g / this.pinch);
      this.pinch = g;
    });
    const up = (e: PointerEvent) => {
      this.pads.delete(e.pointerId);
      if (!this.pads.size) {
        this.pinched = false;
        if (performance.now() - this.lastTurn > 60) this.spin = 0;
        this.touch('frame');
      }
    };
    listen('pointerup', up);
    listen('pointercancel', up);
    // a trackpad's pinch arrives as a wheel with ctrl held; a plain wheel belongs to the page
    listen('wheel', (e) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      this.zoom(Math.exp(-e.deltaY * 0.01));
    }, { passive: false });
    listen('keydown', (e) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === '+' || e.key === '=') this.zoom(1.15);
      else if (e.key === '-') this.zoom(1 / 1.15);
    });
    listen('webglcontextlost' as keyof HTMLElementEventMap, (e) => {
      e.preventDefault();
      this.lost = true;
      this.stop();
      this.endPhoto();
      // give the browser a moment to hand the context back before giving the picture up
      this.lossTimer = window.setTimeout(() => this.lost && !this.dead && this.ev.onLost?.(), 6000);
    });
    listen('webglcontextrestored' as keyof HTMLElementEventMap, () => {
      clearTimeout(this.lossTimer);
      this.lost = false;
      this.settled = false;
      this.touch('watch');
    });
    this.size();
  }

  /** Shared textures, once; a failed download is forgotten so that it can be tried again. */
  private prepareOnce(): Promise<void> {
    this.basics ??= this.prepare().catch((e) => {
      this.basics = null;
      throw e;
    });
    return this.basics;
  }
  private lossTimer = 0;
  private async prepare() {
    const [look] = await Promise.all([lookTable(`${BASE}look.webp`), fontsReady()]);
    this.u.uLook.value = look;
    this.u.uNoise.value = noiseTile();
    this.u.uStreak.value = noiseTile(32, 11);
    this.u.uHide.value = hideTile();
  }

  /* -------------------------------------------------- loading and dressing */

  private fetchStage(spec: WatchSpec): Promise<Stage> {
    let p = this.stages.get(spec.id);
    if (!p) {
      p = (async () => {
        const [a, c, n] = await Promise.all([load(`${BASE}${spec.id}.glb`), bitmap(`${BASE}stone-${spec.id}.webp`), bitmap(`${BASE}stone-${spec.id}-n.webp`)]);
        const tex = (im: ImageBitmap, color: boolean) => {
          // an ImageBitmap cannot be flipped on upload, and row 0 must be the near edge of the table
          const cv = document.createElement('canvas');
          cv.width = im.width;
          cv.height = im.height;
          const g = cv.getContext('2d')!;
          g.drawImage(im, 0, 0);
          im.close();
          const t = new Texture(cv);
          t.colorSpace = color ? SRGBColorSpace : NoColorSpace;
          t.wrapS = t.wrapT = MirroredRepeatWrapping;
          t.minFilter = LinearMipmapLinearFilter;
          t.magFilter = LinearFilter;
          t.anisotropy = 8;
          t.needsUpdate = true;
          return t;
        };
        const stone = tex(c, true);
        const one = document.createElement('canvas');
        one.width = one.height = 1;
        const g = one.getContext('2d')!;
        g.imageSmoothingQuality = 'high';
        g.drawImage(stone.image as HTMLCanvasElement, 0, 0, 1, 1);
        const px = g.getImageData(0, 0, 1, 1).data;
        return { spec, a, stone, stoneN: tex(n, false), mean: new Color().setRGB(px[0] / 255, px[1] / 255, px[2] / 255, SRGBColorSpace) };
      })();
      p.catch(() => this.stages.delete(spec.id));
      this.stages.set(spec.id, p);
    }
    return p;
  }

  async show(spec: WatchSpec): Promise<void> {
    const token = ++this.token;
    if (this.photo || this.photoJob) this.release();
    const [stage] = await Promise.all([this.fetchStage(spec), this.prepareOnce()]);
    if (this.dead || token !== this.token) return;
    const fresh = this.stage !== stage;
    this.dress(stage, spec);
    if (fresh) {
      const first = !this.stage;
      this.holder.clear();
      this.holder.add(stage.a.root);
      this.stage = stage;
      stage.spec = spec;
      this.setUniforms(stage, spec);
      if (first) this.jump(this.view);
      else if (!this.handled) this.look(this.view);
      if (first) {
        this.pose(0);
        await this.gl.compileAsync(this.scene, this.camera).catch(() => undefined);
        await this.shadows.compile(this.gl).catch(() => undefined);
        if (this.dead || token !== this.token) return;
      }
    }
    stage.spec = spec;
    this.settled = false;
    this.touch('watch');
    this.tick(performance.now());
    this.ev.onReady?.();
    if (spec.displayBack) {
      if (this.goal.flip > 0) void this.fetchCalibre();
      else (window.requestIdleCallback ?? ((f: () => void) => setTimeout(f, 800)))(() => void this.fetchCalibre());
    }
  }

  private draw(slot: string, from: string, make: () => Texture): Texture {
    const at = slot === 'dial' ? this.u.uArt : this.cuts[slot];
    if (this.art.get(slot) !== from || !at.value) {
      (at.value as Texture | null)?.dispose();
      const t = make();
      t.anisotropy = 8;
      at.value = t;
      this.art.set(slot, from);
    }
    return at.value as Texture;
  }

  /** Materials, colours, engraving: everything about a watch that is a choice. */
  private dress(stage: Stage, spec: WatchSpec) {
    const { a } = stage;
    const cloth = !!spec.strap.cloth;
    a.parts.get('strap_cloth')!.visible = cloth;
    a.parts.get('strap_leather')!.visible = !cloth;
    const max = this.gl.capabilities.maxTextureSize;
    const big = !this.small && !this.weak && max >= 8192;
    const diver = spec.bezel === 'dive';
    const { style, model: _, insert, ...ink } = spec.dial;
    const opts = { applied: spec.applied !== 'none' || diver, sunk: spec.seconds === 'small' && style === 'sector' };
    this.draw('dial', JSON.stringify([spec.id, ink]), () => dialTexture(spec.dial, big ? 3072 : 2048, opts));
    this.u.uArtDial.value = this.u.uArt.value;
    if (diver) this.draw('ceramic', insert ?? '', () => bezelTexture('dive', 19.2, 2048, insert));
    if (spec.bezel === 'gmt') this.draw('gmt', 'gmt', () => bezelTexture('gmt', 19.02, 2048));
    const name = spec.engraving ?? '';
    if (spec.displayBack) {
      this.cutPx.back = big ? 8192 : 4096;
      this.draw('back', spec.id + name, () => casebackTexture(`VALDARNO · FIRENZE · ${spec.name.toUpperCase()} · REF. ${spec.ref} · N° 001`, name || undefined, this.cutPx.back));
      const cal = spec.specs.find(([k]) => k === 'Calibre')![1];
      this.draw('bridge', cal, () => engravingTexture(2048, Number(/(\d+) jewels/.exec(cal)?.[1] ?? 19), cal.split(',')[0]));
    } else this.draw('medal', name, () => (name ? medallionTexture(name, 'LIVORNO  ·  300 M', 2048) : medallionTexture('LIVORNO', '300 M  ·  30 BAR', 2048)));

    for (const p of a.pieces) this.clothe(p, spec);
    if (this.stage === stage || !this.stage) this.setUniforms(stage, spec);
    this.shadows.setCaster(silhouette(a, (n) => n === (cloth ? 'strap_leather' : 'strap_cloth')));
  }
  private clothe(p: Assembly['pieces'][number], spec: WatchSpec) {
    const f = finishOf(p.name, p.part, spec);
    const slot = f.kind in this.cuts ? f.kind : '';
    p.mesh.material = this.wardrobe.get(f, slot ? this.cuts[slot] : null, slot ? this.cutPx[slot] : 1);
    p.mesh.visible = f.kind !== 'glass';
    p.mesh.renderOrder = f.kind === 'glassEdge' ? 10 : 0;
    const casts = f.kind !== 'glass' && f.kind !== 'glassEdge';
    if (casts) p.mesh.layers.enable(1);
    else p.mesh.layers.set(0);
  }

  private setUniforms(stage: Stage, spec: WatchSpec) {
    const u = this.u;
    const { a } = stage;
    const lin = (to: Vector3, hex: string) => {
      const c = new Color(hex);
      to.set(c.r, c.g, c.b);
    };
    lin(u.uInkBase.value, spec.dial.base);
    lin(u.uInkRing.value, spec.dial.ring);
    lin(u.uInk.value, spec.dial.ink);
    lin(u.uAccent.value, spec.dial.accent);
    u.uK.value = a.k;
    u.uStrapW.value.set(spec.lugWidth / 2 - 0.2, spec.lugWidth / 2 - 2);
    u.uStone.value = stage.stone;
    u.uStoneN.value = stage.stoneN;
    u.uStoneK.value.set(...STONE[spec.id]);
    u.uWell.value.set(0.4 * a.k, 16.4 * a.k, a.high - 0.8, 1);
    // the panes, measured from their own meshes: height at the middle, radius, how much they swell, and what the coating leaves of
    // the reflection
    const pane = (part: string, up: number) => {
      let zc = -1e9;
      let r = 0;
      let ze = 0;
      const ps = a.pieces.filter((p) => p.part === part && p.name === 'sapphire');
      for (const p of ps) {
        const g = p.mesh.geometry.attributes;
        for (let i = 0; i < g.position.count; i++) if (g.normal.getZ(i) * up > 0.5) zc = Math.max(zc, g.position.getZ(i) * up);
        for (let i = 0; i < g.position.count; i++) {
          const q = Math.hypot(g.position.getX(i), g.position.getY(i));
          const z = g.position.getZ(i) * up;
          if (g.normal.getZ(i) * up > 0.5 && z > zc - 1.3 && q > r) [r, ze] = [q, z];
        }
      }
      return ps.length && r ? ([zc * up, r, (2 * (zc - ze)) / (r * r), 0.5] as const) : ([0, 0, 0, 0] as const);
    };
    u.uGlass.value.set(...pane('crystal', 1));
    u.uGlassBack.value.set(...pane('caseback', -1));
  }

  private fetchCalibre(): Promise<void> {
    this.calibreJob ??= (async () => {
      const run = new Running(await load(`${BASE}calibre.glb`));
      if (this.dead) return;
      this.calibre = run;
      this.touch('watch');
    })().catch((e) => {
      this.calibreJob = null; // asked for again the next time the watch is turned over
      console.warn('The movement could not be loaded.', e);
    });
    return this.calibreJob;
  }
  /** Hang the movement in whichever watch is showing its back. */
  private seatCalibre() {
    const c = this.calibre;
    const s = this.stage;
    if (!c || !s) return;
    const show = s.spec.displayBack && this.now.flip > 0.02;
    if (show && c.a.root.parent !== s.a.root) {
      s.a.root.add(c.a.root);
      c.a.root.scale.set(s.a.k, s.a.k, s.a.kz);
      for (const p of c.a.pieces) this.clothe(p, s.spec);
    }
    c.a.root.visible = show;
  }

  /* -------------------------------------------------- the eye */

  private poseFor(v: View): Pose {
    const p = POSES[v];
    const id = this.stage?.spec.id;
    // the two that lie turned the other way in their pictures lie so here
    const az = v === 'three' && (id === 'lungarno' || id === 'doppiofuso') ? -p.az : p.az;
    return { ...p, az: az * RAD, el: p.el * RAD, flip: v === 'back' ? 1 : 0 };
  }
  private jump(v: View) {
    this.view = v;
    this.goal = this.poseFor(v);
    this.now = { ...this.goal };
    (Object.keys(this.vel) as (keyof Pose)[]).forEach((k) => (this.vel[k] = 0));
  }
  look(v: View) {
    if (this.photo || this.photoJob) this.release();
    this.view = v;
    this.handled = false;
    const g = this.poseFor(v);
    // go the short way round
    g.az += Math.round((this.now.az - g.az) / TAU) * TAU;
    this.goal = g;
    this.spin = 0;
    this.speed = 4.6;
    if (isStill()) {
      this.now = { ...g };
      (Object.keys(this.vel) as (keyof Pose)[]).forEach((k) => (this.vel[k] = 0));
    }
    if (v === 'back' && this.stage?.spec.displayBack) void this.fetchCalibre();
    this.touch('watch');
  }
  private gap() {
    const [a, b] = [...this.pads.values()];
    return Math.hypot(a[0] - b[0], a[1] - b[1]);
  }
  turn(dx: number, dy: number) {
    if (this.pinched) return;
    if (this.photo || this.photoJob) this.release();
    const t = performance.now();
    const dt = Math.max(8, t - this.lastTurn) / 1000;
    this.lastTurn = t;
    this.speed = 16;
    this.handled = true;
    const a = dx * 3.4;
    this.goal.az += a;
    if (this.pads.size) this.spin = this.spin * 0.6 + Math.max(-7, Math.min(7, a / dt)) * 0.4;
    const el = this.goal.el + dy * 2.4;
    this.goal.el = Math.min(EL[1], Math.max(EL[0], el));
    // pushed on past the edge of the table, the watch turns over
    if (el < EL[0]) {
      this.pushed += EL[0] - el;
      if (this.pushed > 0.45) {
        this.pushed = 0;
        this.look(this.goal.flip > 0.5 ? 'three' : 'back');
      }
    } else this.pushed = Math.max(0, this.pushed - Math.abs(dy));
    this.touch('frame');
  }
  zoom(k: number) {
    if (this.photo || this.photoJob) this.release();
    this.speed = Math.max(this.speed, 10);
    this.goal.fit = Math.min(190, Math.max(16, this.goal.fit / k));
    this.touch('frame');
  }
  inset(right: number, bottom: number) {
    if (right === this.free.right && bottom === this.free.bottom) return;
    this.free = { right, bottom };
    this.touch('frame');
  }

  private size() {
    const w = this.canvas.clientWidth;
    const h = this.canvas.clientHeight;
    if (!w || !h || this.dead) return;
    this.sharp(this.ratio);
    this.gl.setSize(w, h, false);
    if (this.photo || this.photoJob) this.release();
    this.dirty.frame = true;
    // a cleared canvas must be filled again before it is shown
    if (this.stage && !this.lost && this.on) this.tick(performance.now());
  }

  private dots = 0;
  /** Pixels drawn per CSS pixel. */
  private sharp(r: number) {
    if (Math.abs(r - this.dots) < 0.05) return;
    this.dots = r;
    this.gl.setPixelRatio(r);
  }

  /** One step of the springs that carry eye and watch to where they were asked to go. True while anything still moves. */
  private step(dt: number): boolean {
    let moving = false;
    if (this.spin && !this.pads.size) {
      this.goal.az += this.spin * dt;
      this.spin *= Math.exp(-dt * 3.2);
      if (Math.abs(this.spin) < 0.01) this.spin = 0;
      else moving = true;
    }
    const w = this.speed;
    const e = Math.exp(-w * dt);
    const eps: Pose = { az: 2e-4, el: 2e-4, fit: 0.01, dist: 0.05, x: 0.005, y: 0.005, flip: 4e-4 };
    for (const k of Object.keys(this.now) as (keyof Pose)[]) {
      const d = this.now[k] - this.goal[k];
      if (!d && !this.vel[k]) continue;
      // critically damped, solved exactly, so that it is the same at any frame rate
      const c = this.vel[k] + w * d;
      this.now[k] = this.goal[k] + (d + c * dt) * e;
      this.vel[k] = (this.vel[k] - w * c * dt) * e;
      if (Math.abs(this.now[k] - this.goal[k]) < eps[k] && Math.abs(this.vel[k]) < eps[k] * 8) {
        this.now[k] = this.goal[k];
        this.vel[k] = 0;
      } else moving = true;
    }
    return moving;
  }

  private pose(t: number) {
    const s = this.stage;
    const p = this.now;
    this.table.rotation.z = p.az;
    if (s) {
      // turned about its long axis, lifted clear of the stone on the way over, and set down on its crystal
      const a = p.flip * Math.PI;
      const down = -s.a.low * Math.cos(a / 2) ** 2 + s.a.high * Math.sin(a / 2) ** 2;
      this.holder.rotation.y = a;
      this.holder.position.z = down + Math.sin(a) * 30;
      const parts = s.a.parts;
      const h = (START + t) / 3600;
      const set = (n: string, turns: number) => {
        const o = parts.get(n);
        if (o) o.rotation.z = -TAU * (turns % 1);
      };
      set('hour', h / 12);
      set('minute', h);
      set('seconds', secondsAt(START + t, s.spec.id === 'tirreno' ? 8 : 6) / 60);
      set('gmt', (h + 6) / 24);
      this.seatCalibre();
      if (this.calibre?.a.root.visible) this.calibre.set(START + t);
    }
    const { clientWidth: W, clientHeight: H } = this.canvas;
    const c = this.camera;
    const aspect = (W || 1) / (H || 1);
    const fw = 1 - this.free.right;
    const fh = 1 - this.free.bottom;
    const tall = p.fit / Math.min(fw * aspect, fh);
    c.fov = (2 * Math.atan(tall / 2 / p.dist)) / RAD;
    c.aspect = aspect;
    c.near = Math.max(20, p.dist - 160);
    c.far = p.dist + 2400;
    const at = this.at;
    const [x, y] = [p.x * (1 - 2 * p.flip), p.y];
    at.set(x * Math.cos(p.az) - y * Math.sin(p.az), x * Math.sin(p.az) + y * Math.cos(p.az), 6 + Math.sin(p.flip * Math.PI) * 22);
    c.position.set(at.x, at.y - Math.cos(p.el) * p.dist, at.z + Math.sin(p.el) * p.dist);
    c.up.set(0, Math.sin(p.el), Math.cos(p.el));
    c.lookAt(at);
    c.setViewOffset(W || 1, H || 1, ((W || 1) * this.free.right) / 2, ((H || 1) * this.free.bottom) / 2, W || 1, H || 1);
    this.scene.updateMatrixWorld(true);
    c.updateMatrixWorld(true);
    this.u.uTable.value.set(Math.cos(p.az), Math.sin(p.az), 1 / REACH, 512);
    this.u.uWatchInv.value.copy(this.holder.matrixWorld).invert();
  }
  /** the visitor has moved the watch since a view was last chosen */
  private handled = false;
  private at = new Vector3();
  private toTable = new Matrix4();

  /* -------------------------------------------------- light */

  private light(full: boolean) {
    const s = this.stage!;
    const u = this.u;
    // turned over, the watch is held a little towards the light: polished bridges want a higher sun than a dial does
    const off = sunValue() - 0.5;
    const near = Math.sign(off) * (Math.abs(off) <= 0.2 ? Math.abs(off) : 0.2 + (Math.abs(off) - 0.2) * 0.25);
    setRoom(u, s.spec.id, 0.5 + off + (near - off) * Math.min(1, Math.max(0, this.now.flip)));
    // rough sums of what the table and the dial throw back, for whatever looks at them
    const e = this.level;
    const zp = u.uCardP.value[0];
    const sky = (170 * 255 * 0.3456 * Math.max(0, zp.z / 330)) / (330 * 330 * Math.PI);
    e.set(0, 0, 0).addScaledVector(u.uLampE.value, u.uLampD.value.z / Math.PI).addScaledVector(u.uCardL.value[0], sky).addScaledVector(u.uCardL.value[1], 0.045).add(u.uFill.value);
    u.uBounce.value.set(e.x * s.mean.r, e.y * s.mean.g, e.z * s.mean.b);
    const gold = s.spec.caseMetal === 'gold';
    u.uWall.value.copy(e).multiplyScalar(0.62).multiply(gold ? this.tint.set(1, 0.75, 0.42) : this.tint.set(0.72, 0.72, 0.74));
    this.toTable.copy(this.table.matrixWorld).invert().multiply(this.holder.matrixWorld);
    if (this.dirty.watch || this.moved) this.shadows.room(this.gl, this.toTable, full ? 48 : 10);
    const few = this.weak ? 5 : 8;
    this.shadows.table(this.gl, this.toTable, this.now.az, full ? 10 : 3, full ? 30 : few);
    this.shine();
  }
  private level = new Vector3();
  private tint = new Vector3();
  private moved = false;
  private flipWas = -1;

  /** The sun's shadows on the watch itself. */
  private shine(jitter?: [number, number]) {
    const s = this.stage!;
    const c = this.at2.set(0, 0, -1).applyMatrix4(this.holder.matrixWorld);
    this.shadows.sun(this.gl, this.scene, c, 27.5 * s.a.k, jitter);
  }
  private at2 = new Vector3();

  /* -------------------------------------------------- the clock */

  private touch(what: 'frame' | 'sun' | 'watch') {
    this.dirty[what] = true;
    this.dirty.frame = true;
    if (what !== 'frame') this.settled = false;
    this.wake();
  }
  private wake() {
    if (this.raf || this.dead || !this.on || this.lost || !this.stage) return;
    clearTimeout(this.timer);
    this.timer = 0;
    this.raf = requestAnimationFrame((t) => {
      this.raf = 0;
      this.tick(t);
    });
  }
  private stop() {
    cancelAnimationFrame(this.raf);
    clearTimeout(this.timer);
    this.raf = this.timer = 0;
  }
  run(on: boolean) {
    this.asked = on;
    this.gate();
  }
  /** Nobody looks at a canvas that is off the screen, whatever the page asks for. */
  private glimpse(on: boolean) {
    this.inView = on;
    this.gate();
  }
  private asked = true;
  private inView = true;
  private gate() {
    const on = this.asked && this.inView;
    if (on === this.on) return;
    this.on = on;
    if (on) this.touch('frame');
    else this.stop();
    this.photo?.pause(!on);
    this.last = 0;
  }

  private tick(t: number) {
    if (this.dead || this.lost || !this.stage) return;
    if (this.photo) return;
    const gap = this.last ? (t - this.last) / 1000 : 0.016;
    const dt = Math.min(0.05, Math.max(0.001, gap));
    this.last = t;
    const live = !isStill();
    if (live) this.clock += Math.min(Math.max(gap, 0), 1.1);
    const az = this.now.az;
    const moving = this.step(dt);
    const turned = az !== this.now.az || this.flipWas !== this.now.flip;
    this.moved = this.flipWas !== this.now.flip;
    this.flipWas = this.now.flip;
    this.pose(this.clock);
    const busy = moving || this.dirty.sun || this.dirty.watch || turned;
    if (busy) {
      const rest = !moving && !this.dirty.sun;
      this.light(rest);
      this.settled = rest;
    } else if (!this.settled) {
      this.dirty.watch = true;
      this.light(true);
      this.settled = true;
    } else this.shine();
    this.dirty = { frame: false, sun: false, watch: false };
    // at rest an ordinary screen gets four dots to the pixel; the balance, which never rests, does not
    const running = live && this.now.flip > 0.5 && !!this.calibre?.a.root.visible;
    this.sharp(!busy && !running && !this.weak && this.ratio < 1.5 ? Math.min(2, this.ratio * 2) : this.ratio);
    this.gl.setRenderTarget(null);
    this.gl.render(this.scene, this.camera);
    this.adapt(moving, gap);

    if (moving || !this.settled || busy) this.wake();
    else {
      this.last = 0;
      this.speed = 4.6;
      const s = this.stage.spec;
      const back = this.now.flip > 0.5;
      // at rest: the balance swings at the back; in front the seconds hand steps with every beat; two hands alone need nobody
      const next = !live ? 0 : this.weak ? 1000 : back ? (this.calibre?.a.root.visible ? 33 : 0) : s.seconds === 'none' ? 0 : s.id === 'tirreno' ? 125 : 1000 / 6;
      if (next && this.on) {
        const t0 = t;
        this.timer = window.setTimeout(() => {
          this.timer = 0;
          this.last = t0;
          this.wake();
        }, Math.max(4, next - (this.weak ? 0 : 6)));
      }
    }
  }
  /** Fewer pixels if the machine cannot keep up while things move. */
  private adapt(moving: boolean, gap: number) {
    if (!moving || this.weak) return;
    this.slow = gap > 0.03 && gap < 0.4 ? this.slow + 1 : Math.max(0, this.slow - 0.5);
    if (this.slow > 14 && this.ratio > 0.8) {
      this.slow = 0;
      this.ratio = Math.max(0.8, this.ratio * 0.8);
    }
  }

  /* -------------------------------------------------- the photograph */

  photograph() {
    if (!this.stage || this.photo || this.photoJob || this.lost) return;
    const job = (this.photoJob = Date.now());
    this.stop();
    this.ev.onPhotograph?.(0);
    void (async () => {
      try {
        const { Photo } = await import('./photo');
        if (job !== this.photoJob || this.dead) return;
        this.now = { ...this.goal };
        this.spin = 0;
        this.pose(this.clock);
        this.dirty.watch = true;
        this.light(true);
        this.settled = true;
        const s = this.stage!;
        this.photo = new Photo({
          gl: this.gl,
          scene: this.scene,
          camera: this.camera,
          uniforms: this.u,
          cuts: this.cuts,
          cutPx: this.cutPx,
          pieces: [...s.a.pieces, ...(this.calibre?.a.root.visible ? this.calibre.a.pieces : [])],
          spec: s.spec,
          free: this.free,
          weak: this.weak,
          focus: this.at.clone(),
          patience: this.patience,
          long: this.long,
          shine: (j) => this.shine(j),
          progress: (p) => this.ev.onPhotograph?.(p),
        });
        this.photoJob = 0;
        this.photo.start();
        if (!this.on) this.photo.pause(true);
      } catch (e) {
        console.warn(e);
        this.photoJob = 0;
        this.endPhoto();
      }
    })();
  }
  private endPhoto() {
    if (!this.photo && !this.photoJob) return;
    this.photoJob = 0;
    this.photo?.dispose();
    this.photo = null;
    this.ev.onPhotograph?.(null);
  }
  release() {
    this.endPhoto();
    this.settled = false;
    this.last = 0;
    this.touch('watch');
  }
  async save(): Promise<Blob> {
    if (this.photo) return this.photo.blob();
    if (!this.stage || this.lost) throw new Error('There is no picture to save yet.');
    // no photograph has been taken: take the supersampled still, quickly
    const { still } = await import('./photo');
    this.stop();
    try {
      return await still({ gl: this.gl, scene: this.scene, camera: this.camera, free: this.free, weak: this.weak, focus: this.at.clone(), long: this.long, shine: (j) => this.shine(j) });
    } finally {
      this.release();
    }
  }

  dispose() {
    if (this.dead) return;
    this.dead = true;
    this.token++;
    this.stop();
    clearTimeout(this.lossTimer);
    this.photo?.dispose();
    this.off.forEach((f) => f());
    const drop = (a: Assembly) => a.pieces.forEach((p) => p.mesh.geometry.dispose());
    this.stages.forEach((p) => void p.then((s) => (drop(s.a), s.stone.dispose(), s.stoneN.dispose()), () => undefined));
    if (this.calibre) drop(this.calibre.a);
    this.wardrobe.dispose();
    this.shadows.dispose();
    this.floor.geometry.dispose();
    this.floor.material.dispose();
    for (const k of ['uNoise', 'uStreak', 'uHide', 'uLook', 'uArt']) (this.u[k].value as Texture | null)?.dispose();
    Object.values(this.cuts).forEach((c) => c.value?.dispose());
    this.gl.dispose();
    // hand the context back at once: browsers allow only a few
    if (!this.lost) this.gl.forceContextLoss();
  }
}
