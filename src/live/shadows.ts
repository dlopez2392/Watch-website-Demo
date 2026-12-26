import {
  BufferAttribute, BufferGeometry, CustomBlending, DepthTexture, DoubleSide, HalfFloatType, LessDepth, LessEqualCompare, LinearFilter, LinearMipmapLinearFilter, Mesh, NearestFilter, OneFactor, OrthographicCamera, PlaneGeometry, Matrix4, RGBAFormat, Scene, ShaderMaterial, UnsignedByteType, UnsignedIntType, Vector2, Vector3, WebGLRenderTarget, type WebGLRenderer,
} from 'three';
import type { Assembly } from './model';
import { SUN_SPREAD, type RoomUniforms } from './room';
import { floorLitFragment } from './shade';

export const REACH = 340; // side of the square of table that shadows are kept for, mm
const quadVertex = /* glsl */ `varying vec2 vUv; void main(){ vUv = uv; gl_Position = vec4(position.xy, 0., 1.); }`;

/** A pass over the whole of a target. */
export class Pass {
  private scene = new Scene();
  private cam = new OrthographicCamera();
  readonly mesh: Mesh<PlaneGeometry, ShaderMaterial>;
  constructor(fragmentShader: string, uniforms: Record<string, { value: unknown }>, defines: Record<string, string | number> = {}) {
    this.mesh = new Mesh(new PlaneGeometry(2, 2), new ShaderMaterial({ vertexShader: quadVertex, fragmentShader, uniforms, defines, depthTest: false, depthWrite: false }));
    this.mesh.frustumCulled = false;
    this.scene.add(this.mesh);
  }
  render(r: WebGLRenderer, to: WebGLRenderTarget | null) {
    r.setRenderTarget(to);
    r.render(this.scene, this.cam);
  }
  compile(r: WebGLRenderer) {
    return r.compileAsync(this.scene, this.cam);
  }
  dispose() {
    this.mesh.geometry.dispose();
    this.mesh.material.dispose();
  }
}

/** Everything of the watch that can stop light on its way to the table, as one soup of triangles in the watch's own frame. */
export function silhouette(a: Assembly, hidden: (part: string) => boolean): BufferGeometry {
  const use = a.pieces.filter((p) => !hidden(p.part) && !/sapphire|thread|gasket|dark/.test(p.name) && !['dial', 'indexes', 'hour', 'minute', 'seconds', 'gmt'].includes(p.part));
  let v = 0;
  let n = 0;
  use.forEach(({ mesh: { geometry: g } }) => ((v += g.attributes.position.count), (n += g.index!.count)));
  const P = new Float32Array(v * 3);
  const I = new Uint32Array(n);
  v = n = 0;
  for (const { mesh } of use) {
    const g = mesh.geometry;
    const p = g.attributes.position.array as Float32Array;
    const o = mesh.parent!.position;
    for (let i = 0; i < p.length; i += 3) {
      P[v * 3 + i] = p[i] + o.x;
      P[v * 3 + i + 1] = p[i + 1] + o.y;
      P[v * 3 + i + 2] = p[i + 2] + o.z;
    }
    const x = g.index!.array;
    for (let i = 0; i < x.length; i++) I[n + i] = x[i] + v;
    v += p.length / 3;
    n += x.length;
  }
  const out = new BufferGeometry();
  out.setAttribute('position', new BufferAttribute(P, 3));
  out.setIndex(new BufferAttribute(I, 1));
  return out;
}

const target = (n: number, over: object = {}) => new WebGLRenderTarget(n, n, { format: RGBAFormat, type: UnsignedByteType, minFilter: LinearFilter, magFilter: LinearFilter, depthBuffer: true, ...over });

export class Shadows {
  readonly map: WebGLRenderTarget;
  /** r: share of the sun hidden by the watch, g: share of the sky patch */
  readonly shade: WebGLRenderTarget;
  /** r: share of the whole room hidden */
  readonly ao: WebGLRenderTarget;
  readonly lit: WebGLRenderTarget;
  private cam = new OrthographicCamera(-1, 1, 1, -1, 0, 1);
  private depth = new ShaderMaterial({ vertexShader: 'void main(){ gl_Position = projectionMatrix*viewMatrix*modelMatrix*vec4(position, 1.); }', fragmentShader: 'void main(){ gl_FragColor = vec4(1.); }', side: DoubleSide, colorWrite: false });
  private flat: ShaderMaterial;
  private flatScene = new Scene();
  private flatMesh: Mesh<BufferGeometry, ShaderMaterial>;
  private flatCam = new OrthographicCamera();
  private litPass: Pass;

  constructor(
    private u: RoomUniforms & Record<string, { value: unknown }>,
    readonly size: number,
  ) {
    const d = new DepthTexture(size, size, UnsignedIntType);
    d.compareFunction = LessEqualCompare;
    d.minFilter = d.magFilter = LinearFilter;
    this.map = target(size, { depthTexture: d, minFilter: NearestFilter, magFilter: NearestFilter });
    this.shade = target(size);
    this.ao = target(512);
    this.lit = target(512, { type: HalfFloatType, depthBuffer: false, generateMipmaps: true, minFilter: LinearMipmapLinearFilter });
    // Each light sample lays the watch flat on the table. Within one sample all of it lies at one depth, so a point is counted
    // once however many layers cross it; the next sample lies a step nearer.
    this.flat = new ShaderMaterial({
      uniforms: { uM: { value: new Matrix4() }, uL: { value: new Vector3() }, uDir: { value: 0 }, uZ: { value: 0 }, uJit: { value: new Vector2() }, uAdd: { value: new Vector3() } },
      vertexShader: /* glsl */ `
        uniform mat4 uM; uniform vec3 uL; uniform vec2 uJit; uniform float uDir, uZ;
        void main(){
          vec3 p = (uM*vec4(position, 1.)).xyz;
          vec3 d = uDir > .5 ? uL : uL - p;
          vec2 q = p.xy - d.xy*max(p.z, 0.)/max(d.z, .01);
          gl_Position = vec4(q/${(REACH / 2).toFixed(1)} + uJit, uZ, 1.);
        }`,
      fragmentShader: 'uniform vec3 uAdd; void main(){ gl_FragColor = vec4(uAdd, 1.); }',
      side: DoubleSide,
      depthFunc: LessDepth,
      blending: CustomBlending,
      blendSrc: OneFactor,
      blendDst: OneFactor,
      transparent: true,
    });
    this.flatMesh = new Mesh(new BufferGeometry(), this.flat);
    this.flatMesh.frustumCulled = false;
    this.flatScene.add(this.flatMesh);
    this.litPass = new Pass(floorLitFragment, u);
    u.uShadow.value = d;
    u.uShadowTexel.value = 1 / size;
    u.uFloorShade.value = this.shade.texture;
    u.uFloorAO.value = this.ao.texture;
    u.uFloorLit.value = this.lit.texture;
  }

  setCaster(g: BufferGeometry) {
    this.flatMesh.geometry.dispose();
    this.flatMesh.geometry = g;
  }

  /** The sun's own shadows on the watch: depth from the sun over the head of the watch. `jitter` moves the sun within its disc. */
  sun(r: WebGLRenderer, scene: Scene, centre: Vector3, radius: number, jitter?: [number, number]) {
    const d = this.u.uLampD.value.clone();
    if (jitter) {
      const x = new Vector3().crossVectors(d, new Vector3(0, 0, 1)).normalize();
      const y = new Vector3().crossVectors(x, d);
      d.addScaledVector(x, (jitter[0] * SUN_SPREAD) / 2).addScaledVector(y, (jitter[1] * SUN_SPREAD) / 2).normalize();
    }
    const c = this.cam;
    c.left = c.bottom = -radius;
    c.right = c.top = radius;
    c.near = 0;
    c.far = 400;
    c.position.copy(centre).addScaledVector(d, 200);
    c.up.set(0, 1, 0.01);
    c.lookAt(centre);
    c.layers.set(1);
    c.updateProjectionMatrix();
    c.updateMatrixWorld(true);
    (this.u.uShadowM.value as Matrix4).multiplyMatrices(c.projectionMatrix, c.matrixWorldInverse);
    const auto = r.autoClear;
    r.autoClear = true;
    scene.overrideMaterial = this.depth;
    r.setRenderTarget(this.map);
    r.render(scene, c);
    scene.overrideMaterial = null;
    r.autoClear = auto;
    r.setRenderTarget(null);
  }

  private begin(r: WebGLRenderer, to: WebGLRenderTarget) {
    r.setRenderTarget(to);
    r.setClearColor(0, 0);
    r.clear();
  }
  private add(r: WebGLRenderer, i: number, l: Vector3, dir: boolean, k: [number, number, number]) {
    const u = this.flat.uniforms;
    u.uL.value.copy(l);
    u.uDir.value = dir ? 1 : 0;
    u.uZ.value = 0.98 - i * 0.012;
    u.uAdd.value.set(...k);
    // each sample falls elsewhere in the texel, which rounds the steps off the edges
    u.uJit.value.set((((i * 0.7548776662) % 1) - 0.5) * 2.6, (((i * 0.5698402909) % 1) - 0.5) * 2.6).divideScalar(this.size);
    r.render(this.flatScene, this.flatCam);
  }

  /** How much of the room the watch hides from the table. Changes only when the watch does. */
  room(r: WebGLRenderer, toTable: Matrix4, n: number) {
    this.flat.uniforms.uM.value.copy(toTable);
    const auto = r.autoClear;
    r.autoClear = false;
    this.begin(r, this.ao);
    for (let i = 0; i < n; i++) {
      const q = Math.sqrt(((i + 0.5) / n) * 0.94);
      const a = i * 2.399963;
      this.add(r, i, new Vector3(q * Math.cos(a), q * Math.sin(a), Math.sqrt(1 - q * q)), true, [1 / n, 0, 0]);
    }
    r.setRenderTarget(null);
    r.autoClear = auto;
  }

  /** The two shadows that travel with the sun, laid on the table, and then the lit stone for the metal to look at. */
  table(r: WebGLRenderer, toTable: Matrix4, turn: number, hard: number, soft: number) {
    this.flat.uniforms.uM.value.copy(toTable);
    const auto = r.autoClear;
    r.autoClear = false;
    this.begin(r, this.shade);
    const { uLampD, uCardP, uCardX, uCardY, uCardS } = this.u;
    const Z = new Vector3(0, 0, 1);
    const d = uLampD.value;
    const x = new Vector3().crossVectors(d, Z).normalize();
    const y = new Vector3().crossVectors(x, d);
    let i = 0;
    for (let k = 0; k < hard; k++, i++) {
      const q = (Math.sqrt((k + 0.5) / hard) * SUN_SPREAD) / 2;
      const a = k * 2.399963;
      this.add(r, i, d.clone().addScaledVector(x, q * Math.cos(a)).addScaledVector(y, q * Math.sin(a)).applyAxisAngle(Z, -turn), true, [1 / hard, 0, 0]);
    }
    for (let k = 0; k < soft; k++, i++) {
      const q = 0.36 * Math.sqrt((k + 0.5) / soft);
      const a = k * 2.399963 + 0.7;
      const l = uCardP.value[0].clone().addScaledVector(uCardX.value[0], q * Math.cos(a) * uCardS.value[0].x).addScaledVector(uCardY.value[0], q * Math.sin(a) * uCardS.value[0].y);
      l.z = Math.max(l.z, 16);
      this.add(r, i, l.applyAxisAngle(Z, -turn), false, [0, 1 / soft, 0]);
    }
    r.autoClear = auto;
    this.litPass.render(r, this.lit);
    r.setRenderTarget(null);
  }

  async compile(r: WebGLRenderer) {
    await Promise.all([this.litPass.compile(r), r.compileAsync(this.flatScene, this.flatCam)]);
  }
  dispose() {
    [this.map, this.shade, this.ao, this.lit].forEach((t) => t.dispose());
    this.map.depthTexture?.dispose();
    this.depth.dispose();
    this.flat.dispose();
    this.flatMesh.geometry.dispose();
    this.litPass.dispose();
  }
}
