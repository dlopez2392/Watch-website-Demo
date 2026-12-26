import { BVHShaderGLSL } from 'three-mesh-bvh';
import { FINISH_GLSL, KIND } from './finish';
import { ROOM_GLSL } from './room';
import { BRDF_GLSL, PICK_GLSL, STONE_GLSL, VIEW_GLSL } from './shade';

/**
 * The path tracer. It walks the same meshes, wears the same finishes and stands in the same room as the live view, but follows
 * the light itself: soft shadows, metal seen in metal, gold on marble. One sample per pixel and pass; `uPrev` holds the sum so
 * far with the count in alpha. Lights are sampled at every bounce and weighed against what the surface sampled by itself.
 */
export const traceFragment = /* glsl */ `
#define TRACED
precision highp isampler2D;
precision highp usampler2D;
#define BVH_STACK_DEPTH 40
${BVHShaderGLSL.common_functions}
${BVHShaderGLSL.bvh_struct_definitions}
${BVHShaderGLSL.bvh_ray_functions}
uniform BVH uBvh;
uniform sampler2D uVert, uPiece, uPrev;
uniform sampler2D uArt, uCutA, uCutB;
uniform vec2 uCutAB;
uniform mat4 uCamW, uCamP, uWatchInv;
uniform vec4 uCrop;               /* the part of the frame that is traced: origin and size in NDC */
uniform vec2 uSizePx;
uniform vec3 uFocus;
uniform float uLens;
uniform int uPass;
uniform vec4 uGlass, uGlassBack;
float uCutPx = 1.;
${ROOM_GLSL}
${FINISH_GLSL}
${BRDF_GLSL}
${STONE_GLSL}
${PICK_GLSL('gKind', (k) => (k === 'back' || k === 'medal' ? 'uCutB' : 'uCutA')).replace('void finish', 'int gKind = 0;\nvoid finish')}

uvec4 seed;
float rnd(){
  seed = seed*1664525u + 1013904223u;
  seed.x += seed.y*seed.w; seed.y += seed.z*seed.x; seed.z += seed.x*seed.y; seed.w += seed.y*seed.z;
  seed ^= seed >> 16u;
  seed.x += seed.y*seed.w; seed.y += seed.z*seed.x; seed.z += seed.x*seed.y; seed.w += seed.y*seed.z;
  return float(seed.x >> 8u)/16777216.;
}

/* Heitz' visible normals */
vec3 vndf(vec3 v, float ax, float ay){
  vec3 h = normalize(vec3(ax*v.x, ay*v.y, v.z));
  float l = h.x*h.x + h.y*h.y;
  vec3 a = l > 1e-7 ? vec3(-h.y, h.x, 0.)*inversesqrt(l) : vec3(1., 0., 0.), b = cross(h, a);
  float r = sqrt(rnd()), p = TAU*rnd(), x = r*cos(p), y = r*sin(p), s = .5*(1. + h.z);
  y = (1. - s)*sqrt(1. - x*x) + s*y;
  vec3 n = x*a + y*b + sqrt(max(0., 1. - x*x - y*y))*h;
  return normalize(vec3(ax*n.x, ay*n.y, max(1e-5, n.z)));
}
struct Lobes { mat3 M, C; vec2 a; float ac, coat, pc, ps, pd; vec3 f0, diff; };
Lobes lobes(S s, vec3 V){
  Lobes b;
  b.M = frame_(s.N, s.T); b.C = frame_(s.coatN, vec3(1., 0., 0.));
  b.a = max(alphas(s.rough, s.aniso), vec2(.0016)); b.ac = max(s.coatR*s.coatR, .0016); b.coat = s.coat;
  b.f0 = mix(vec3(s.f0), s.base, s.metal); b.diff = s.base*(1. - s.metal);
  float fc = s.coat*schlick(vec3(.04), abs(dot(s.coatN, V))).x, fs = max(lum(schlick(b.f0, abs(dot(s.N, V)))), .02), fd = lum(b.diff);
  b.pc = fc > 0. ? max(fc, .12) : 0.;
  b.ps = (1. - b.pc)*(fd > 0. ? clamp(fs/(fs + fd), .15, 1.) : 1.);
  b.pd = 1. - b.pc - b.ps;
  return b;
}
/* reflected light times cosine, and the chance of having picked l */
vec3 eval(Lobes b, vec3 V, vec3 L, out float pdf){
  vec3 v = V*b.M, l = L*b.M, c = vec3(0.);
  pdf = 0.;
  float fcv = b.coat > 0. ? b.coat*schlick(vec3(.04), abs(dot(b.C[2], V))).x : 0.;
  if (l.z > 0. && v.z > 0.) {
    vec3 h = normalize(v + l);
    float D = D_ggx(h, b.a.x, b.a.y), lv = lambda(v, b.a.x, b.a.y), ll = lambda(l, b.a.x, b.a.y);
    vec3 F = schlick(b.f0, dot(v, h));
    c = F*D/((1. + lv + ll)*4.*v.z) + b.diff/PI*l.z*(1. - F);
    pdf = b.ps*D/((1. + lv)*4.*v.z) + b.pd*l.z/PI;
  }
  c *= 1. - fcv;
  if (b.coat > 0.) {
    v = V*b.C; l = L*b.C;
    if (l.z > 0. && v.z > 0.) {
      vec3 h = normalize(v + l);
      float D = D_ggx(h, b.ac, b.ac), lv = lambda(v, b.ac, b.ac), ll = lambda(l, b.ac, b.ac);
      c += b.coat*schlick(vec3(.04), dot(v, h)).x*D/((1. + lv + ll)*4.*v.z);
      pdf += b.pc*D/((1. + lv)*4.*v.z);
    }
  }
  return c;
}
vec3 pick(Lobes b, vec3 V){
  float u = rnd();
  if (u < b.pc) { vec3 v = V*b.C; return b.C*reflect(-v, vndf(v, b.ac, b.ac)); }
  if (u < b.pc + b.ps) { vec3 v = V*b.M; return b.M*reflect(-v, vndf(v, b.a.x, b.a.y)); }
  float r = sqrt(rnd()), p = TAU*rnd();
  return b.M*vec3(r*cos(p), r*sin(p), sqrt(max(0., 1. - r*r)));
}

/* ---- lights: the sun, the patch of sky round it, the sheet behind the camera ---- */
const float SUN_R = .006;
const vec3 CHANCE = vec3(.42, .43, .15);
float cardPdf(int i, vec3 o, vec3 d){
  vec3 n = cross(uCardX[i], uCardY[i]);
  float k = dot(d, n); if (k < .02) return 0.;
  float t = dot(uCardP[i] - o, n)/k; if (t <= 0.) return 0.;
  vec3 h = o + d*t - uCardP[i];
  vec2 q = vec2(dot(h, uCardX[i]), dot(h, uCardY[i]))/uCardS[i];
  return dot(q, q) > .25 ? 0. : t*t/(k*PI*.25*uCardS[i].x*uCardS[i].y);
}
float lightPdf(vec3 o, vec3 d){
  float s = dot(d, uLampD) > cos(SUN_R) ? 1./(PI*SUN_R*SUN_R) : 0.;
  return CHANCE.x*s + CHANCE.y*cardPdf(0, o, d) + CHANCE.z*cardPdf(1, o, d);
}
vec3 emitted(vec3 o, vec3 d){
  vec3 c = uFill + uCardL[0]*card(0, o, d, 0.) + uCardL[1]*card(1, o, d, 0.);
  if (dot(d, uLampD) > cos(SUN_R)) c += uLampE/(PI*SUN_R*SUN_R);
  return c;
}
vec3 toLight(vec3 o){
  float u = rnd(), r = sqrt(rnd()), p = TAU*rnd();
  vec2 q = r*vec2(cos(p), sin(p));
  if (u < CHANCE.x) { mat3 M = frame_(uLampD, vec3(0., 0., 1.)); return normalize(uLampD + (M[0]*q.x + M[1]*q.y)*SUN_R); }
  int i = u < CHANCE.x + CHANCE.y ? 0 : 1;
  return normalize(uCardP[i] + uCardX[i]*q.x*.5*uCardS[i].x + uCardY[i]*q.y*.5*uCardS[i].y - o);
}

/* ---- the scene ---- */
bool mesh(vec3 o, vec3 d, out float t, out uvec4 f, out vec3 bary, out vec3 ng){
  float side; t = INFINITY; f = uvec4(0u); bary = vec3(0.); ng = vec3(0., 0., 1.);
  return bvhIntersectFirstHit(uBvh, o, d, f, ng, bary, side, t);
}
vec4 vtx(uint i, uint k){ return texelFetch1D(uVert, i*3u + k); }
vec4 pce(int i, int k){ return texelFetch(uPiece, ivec2(k, i), 0); }
vec3 turn_(vec4 q, vec3 v){ return v + 2.*cross(q.xyz, cross(q.xyz, v) + q.w*v); }
bool clear_(vec3 o, vec3 d){
  if (d.z < 0.) return false;
  float t; uvec4 f; vec3 b, n;
  for (int i = 0; i < 4; i++) {
    if (!mesh(o, d, t, f, b, n)) return true;
    if (int(pce(int(vtx(f.x, 0u).w), 1).w) != ${KIND.glassEdge}) return false;
    o += d*(t + .004);
  }
  return true;
}
/* where a ray meets a pane of sapphire; the watch's own frame */
float pane(vec4 g, float sgn, vec3 o, vec3 d, out vec3 n){
  n = vec3(0., 0., sgn);
  if (g.w <= 0.) return INFINITY;
  vec3 p = (uWatchInv*vec4(o, 1.)).xyz, l = mat3(uWatchInv)*d;
  float t = (g.x - p.z)/l.z;
  for (int i = 0; i < 2; i++) { vec2 q = p.xy + l.xy*t; t = (g.x - sgn*dot(q, q)*.5*g.z - p.z)/l.z; }
  vec2 q = p.xy + l.xy*t;
  if (!(t > .003) || length(q) > g.y) return INFINITY;
  n = transpose(mat3(uWatchInv))*normalize(vec3(q*g.z*sgn, 1.)*vec3(1., 1., sgn));
  return t;
}

vec3 radiance(vec3 o, vec3 d, float px){
  vec3 L = vec3(0.), T = vec3(1.);
  float last = -1.;                      /* chance of the direction we came by; below zero for the eye and for clean mirrors */
  bool eye = true;
  float dull = 0.;                       /* once light has been scattered, sharp mirrors further on are blunted: no fireflies */
  int bounce = 0;
  for (int step_ = 0; step_ < STEPS; step_++) {
    float t; uvec4 f; vec3 bary, ng;
    bool hit = mesh(o, d, t, f, bary, ng);
    float tf = d.z < -1e-4 ? -o.z/d.z : INFINITY;
    bool ground = tf < (hit ? t : INFINITY) && tf > 0.;
    if (ground) t = tf;
    /* sapphire on the way */
    vec3 n1, n2;
    float p1 = pane(uGlass, 1., o, d, n1), p2 = pane(uGlassBack, -1., o, d, n2);
    float tp = min(p1, p2);
    if (tp < (hit || ground ? t : INFINITY)) {
      vec3 n = p1 < p2 ? n1 : n2;
      float c = abs(dot(d, n)), F = min(1., (p1 < p2 ? uGlass.w : uGlassBack.w)*2.*(.0152 + .9848*pow(1. - c, 5.))), P = clamp(F*2., .08, .9);
      if (rnd() < P) { T *= F/P; o += d*tp; d = reflect(d, n); o += d*.004; last = -1.; eye = false; continue; }
      T *= (1. - F)/(1. - P);
    }
    if (!hit && !ground) {
      if (eye) { L += T*uFill*.35; break; }
      vec3 e = emitted(o, d);
      float w = 1.;
      if (last > 0.) { float q = lightPdf(o, d); w = last*last/(last*last + q*q); }
      vec3 a = T*e*w;
      L += bounce > 1 ? min(a, vec3(10.)) : min(a, vec3(400.));
      break;
    }
    vec3 P = o + d*t, V = -d, Ng;
    S s;
    s.coat = 0.; s.coatR = .1; s.soft = 0.; s.glow = vec3(0.); s.ao = 1.; s.aniso = 0.; s.T = vec3(1., 0., 0.);
    float foot = eye ? px*t : max(.02, px*t);
    if (ground) {
      float k = smoothstep(170., 620., length(P.xy));
      if (eye) L += T*uFill*.35*k;
      T *= 1. - k;
      vec2 q = vec2(uTable.x*P.x + uTable.y*P.y, uTable.x*P.y - uTable.y*P.x);
      Stone g = stone(q, foot);
      s.base = g.c*uStoneK.z; s.metal = 0.; s.rough = .8; s.f0 = .02;
      s.N = normalize(vec3(uTable.x*g.n.x - uTable.y*g.n.y, uTable.y*g.n.x + uTable.x*g.n.y, g.n.z));
      s.coat = .62*g.gloss*mix(.35, 1., uMirror.x); s.coatR = mix(.32, .04, g.gloss); s.coatN = s.N;
      Ng = vec3(0., 0., 1.);
      eye = false;
    } else {
      vec4 a0 = vtx(f.x, 0u), b0 = vtx(f.y, 0u), c0 = vtx(f.z, 0u), a1 = vtx(f.x, 1u), b1 = vtx(f.y, 1u), c1 = vtx(f.z, 1u), a2 = vtx(f.x, 2u), b2 = vtx(f.y, 2u), c2 = vtx(f.z, 2u);
      int id = int(a0.w);
      vec4 m0 = pce(id, 0), m1 = pce(id, 1), m2 = pce(id, 2), rot = pce(id, 3);
      gKind = int(m1.w);
      Ng = dot(ng, d) > 0. ? -ng : ng;
      vec3 p = a0.xyz*bary.x + b0.xyz*bary.y + c0.xyz*bary.z, n = normalize(a1.xyz*bary.x + b1.xyz*bary.y + c1.xyz*bary.z);
      vec2 uv = a2.xy*bary.x + b2.xy*bary.y + c2.xy*bary.z;
      vec4 col = vec4(1., a2.zw*bary.x + b2.zw*bary.y + c2.zw*bary.z, a1.w*bary.x + b1.w*bary.y + c1.w*bary.z);
      vec2 e1 = b2.xy - a2.xy, e2 = c2.xy - a2.xy;
      float det = e1.x*e2.y - e1.y*e2.x;
      vec3 dpdu = ((b0.xyz - a0.xyz)*e2.y - (c0.xyz - a0.xyz)*e1.y)*(det < 0. ? -1. : 1.);
      if (dot(dpdu, dpdu) < 1e-14) dpdu = vec3(0., 1., 0.);
      if (gKind == ${KIND.glassEdge}) {
        /* a thin veil over clear glass, as the renderer has it */
        vec3 N = turn_(rot, n); if (dot(N, V) < 0.) N = -N;
        float F = .035 + .965*pow(1. - max(dot(N, V), 0.), 5.), u = rnd();
        if (u < .25) { s.base = vec3(.80, .86, .90); s.metal = 0.; s.rough = .22; s.f0 = .04; s.N = N; s.coatN = N; }
        else { float Q = clamp(F*1.5, .1, .8); if (rnd() < Q) { T *= F/Q; o = P + Ng*.003; d = reflect(d, N); last = -1.; eye = false; } else { T *= (1. - F)/(1. - Q); o = P + d*.006; } continue; }
      } else {
        s.base = m0.rgb; s.metal = m0.w; s.rough = m1.x; s.aniso = m1.y; s.f0 = m1.z; s.coat = m2.x; s.coatR = m2.y; s.N = n; s.coatN = n;
        uCutPx = gKind == ${KIND.back} || gKind == ${KIND.medal} ? uCutAB.y : uCutAB.x;
        finish(s, p, uv, col, dpdu, foot, pce(id, 4).xyz);
        s.N = normalize(turn_(rot, s.N)); s.coatN = normalize(turn_(rot, s.coatN)); s.T = turn_(rot, s.T);
        if (m2.w > 0. && rnd() < m2.w) s.rough = .30;                          /* the broad lobe under a polish */
        if (dot(turn_(rot, n), Ng) < 0.) { s.N = -s.N; s.coatN = -s.coatN; }
        if (gKind == ${KIND.ruby}) { s.base = vec3(.42, .010, .035); s.f0 = .076; s.rough = .5; s.coat = 1.; s.coatR = .04; s.coatN = s.N; L += T*vec3(.05, .002, .005)*lum(uCardL[0]); }
      }
      eye = false;
    }
    /* a leaning normal must not look away from the eye */
    if (dot(s.N, V) < .01) s.N = normalize(s.N + V*(.011 - dot(s.N, V)));
    if (dot(s.coatN, V) < .01) s.coatN = normalize(s.coatN + V*(.011 - dot(s.coatN, V)));
    s.rough = max(s.rough, dull); s.coatR = max(s.coatR, dull);
    Lobes b = lobes(s, V);
    vec3 at = P + Ng*.004;
    vec3 l = toLight(at);
    float pdf;
    if (dot(l, Ng) > 0.) {
      vec3 c = eval(b, V, l, pdf);
      float q = lightPdf(at, l);
      if (q > 0. && max(c.r, max(c.g, c.b)) > 1e-6 && clear_(at, l)) {
        vec3 a = T*c*emitted(at, l)*q/(q*q + pdf*pdf);
        L += bounce > 0 ? min(a, vec3(10.)) : min(a, vec3(400.));
      }
    }
    vec3 w = pick(b, V);
    if (dot(w, Ng) <= 0.) break;
    vec3 c = eval(b, V, w, pdf);
    if (!(pdf > 1e-6)) break;
    T *= c/pdf;
    last = pdf;
    dull = max(dull, pdf < 2. ? .40 : pdf < 40. ? .27 : pdf < 400. ? .13 : 0.);
    o = at; d = w;
    if (++bounce > BOUNCES) break;
    float go = min(max(T.r, max(T.g, T.b)), .97);
    if (bounce > 1) { if (rnd() > go) break; T /= go; }
  }
  return L;
}

void main(){
  vec4 prev = texelFetch(uPrev, ivec2(gl_FragCoord.xy), 0);
  seed = uvec4(uvec2(gl_FragCoord.xy), uint(uPass)*2654435769u + 17u, uint(gl_FragCoord.x*7919. + gl_FragCoord.y*104729.));
  rnd(); rnd();
  /* a soft filter a little wider than a pixel */
  vec2 j = vec2(rnd() + rnd(), rnd() + rnd()) - 1.;
  vec2 ndc = uCrop.xy + (gl_FragCoord.xy + j*.85)/uSizePx*uCrop.zw;
  vec4 a = uCamP*vec4(ndc, -1., 1.);
  vec3 o = uCamW[3].xyz, d = normalize(mat3(uCamW)*(a.xyz/a.w));
  vec3 fwd = -uCamW[2].xyz;
  float dist = dot(uFocus - o, fwd);
  vec3 f = o + d*dist/dot(d, fwd);
  float r = sqrt(rnd())*uLens, p = TAU*rnd();
  o += uCamW[0].xyz*r*cos(p) + uCamW[1].xyz*r*sin(p);
  d = normalize(f - o);
  float px = abs(uCamP[1][1])*uCrop.w/uSizePx.y;
  vec3 c = radiance(o, d, px*.7);
  if (!(dot(c, c) < 1e12)) c = vec3(0.);
  gl_FragColor = prev + vec4(c, 1.);
}
`;

/** Turns the sum into the picture: a light touch of smoothing where few samples have fallen, then the view transform. */
export const developFragment = /* glsl */ `
varying vec2 vUv;
uniform sampler2D uSum;
uniform float uSoft;
${VIEW_GLSL}
vec3 at(ivec2 p){ vec4 c = texelFetch(uSum, clamp(p, ivec2(0), textureSize(uSum, 0) - 1), 0); return c.rgb/max(c.a, 1.); }
void main(){
  ivec2 p = ivec2(gl_FragCoord.xy);
  vec3 c = at(p);
  if (uSoft > 0.) {
    /* neighbours of nearly the same tone, measured on a log scale, lend a hand; edges and print are left alone */
    vec3 l = log2(c + .02), sum = c; float w = 1.;
    for (int y = -2; y <= 2; y++) for (int x = -2; x <= 2; x++) {
      if (x == 0 && y == 0) continue;
      vec3 n = at(p + ivec2(x, y)), e = (log2(n + .02) - l)/uSoft;
      float k = exp(-dot(e, e) - float(x*x + y*y)*.22);
      sum += n*k; w += k;
    }
    c = sum/w;
  }
  gl_FragColor = vec4(view_(c, gl_FragCoord.xy), 1.);
}`;

/** Lays the developing picture over the last live frame, stronger as it gains samples. */
export const overlayFragment = /* glsl */ `
varying vec2 vUv;
uniform sampler2D uBack, uFront;
uniform vec4 uRect;      /* where the picture lies in the canvas, 0..1 from the lower left */
uniform float uMix;
void main(){
  vec3 b = texture(uBack, vUv).rgb;
  vec2 q = (vUv - uRect.xy)/uRect.zw;
  float in_ = step(0., q.x)*step(q.x, 1.)*step(0., q.y)*step(q.y, 1.);
  gl_FragColor = vec4(mix(b, texture(uFront, q).rgb, in_*uMix), 1.);
}`;
