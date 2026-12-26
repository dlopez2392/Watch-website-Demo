import { FINISH_GLSL, KIND } from './finish';
import { ROOM_GLSL } from './room';

/** Microfacet helpers shared by the live view and the path tracer. `ax` spreads along T, `ay` across it. */
export const BRDF_GLSL = /* glsl */ `
vec2 alphas(float rough, float aniso){
  float a = max(rough*rough, .0004), k = sqrt(1. - .9*clamp(aniso, 0., 1.));
  return vec2(min(a/k, 1.), a*k);
}
float D_ggx(vec3 h, float ax, float ay){ vec3 q = vec3(h.x/ax, h.y/ay, h.z); float d = dot(q, q); return 1./(PI*ax*ay*d*d); }
float lambda(vec3 v, float ax, float ay){ return .5*(sqrt(1. + (ax*ax*v.x*v.x + ay*ay*v.y*v.y)/max(v.z*v.z, 1e-6)) - 1.); }
vec3 schlick(vec3 f0, float c){ return f0 + (1. - f0)*pow(clamp(1. - c, 0., 1.), 5.); }
/* Karis' fit of the split sum */
vec2 dfg(float rough, float nv){
  vec4 r = rough*vec4(-1., -.0275, -.572, .022) + vec4(1., .0425, 1.04, -.04);
  float a = min(r.x*r.x, exp2(-9.28*nv))*r.x + r.y;
  return vec2(-1.04, 1.04)*a + r.zw;
}
mat3 frame_(vec3 n, vec3 t){ t = t - n*dot(n, t); float l = dot(t, t); t = l > 1e-6 ? t*inversesqrt(l) : normalize(cross(n, abs(n.x) < .7 ? vec3(1., 0., 0.) : vec3(0., 1., 0.))); return mat3(t, cross(n, t), n); }
`;

/** The last step of every picture: Blender's own view transform, looked up. */
export const VIEW_GLSL = /* glsl */ `
uniform sampler3D uLook;
uniform float uExposure;
vec3 view_(vec3 c, vec2 at){
  vec3 x = clamp((log2(max(c*uExposure, vec3(1e-6))) + 12.)/17., 0., 1.);
  float d = fract(52.9829189*fract(dot(at, vec2(.06711056, .00583715)))) - .5;   /* breaks up the steps of eight bits */
  return texture(uLook, x*(32./33.) + .5/33.).rgb + d/255.;
}
`;

const LIVE_GLSL = /* glsl */ `
varying vec3 vP, vW;
centroid varying vec3 vN;             /* bevels are often thinner than a pixel: never read a normal from beyond their edge */
centroid varying vec4 vC;
varying vec2 vU;
uniform mat4 uWatchInv, uShadowM;
uniform mat4 modelMatrix;
uniform highp sampler2DShadow uShadow;
uniform sampler2D uFloorLit, uArtDial;
uniform vec4 uTable;                  /* cos, sin of the table's turn; 1/width of the lit floor's square; its texels */
uniform vec4 uWell;                   /* dial height, radius of the opening, height of its rim, 1 if the watch has been set */
uniform vec4 uGlass, uGlassBack;      /* height at the middle, radius, 1/(radius of the dome), strength */
uniform vec3 uBounce, uWall;
uniform float uShadowTexel, uShadowWide;
const float SUN_R = .006;

vec3 ground(vec3 p, float b){
  vec2 q = vec2(uTable.x*p.x + uTable.y*p.y, uTable.x*p.y - uTable.y*p.x)*uTable.z;
  float e = max(abs(q.x), abs(q.y));
  vec3 c = textureLod(uFloorLit, q + .5, log2(max(b*uTable.z*uTable.w*2., 1.))).rgb;
  return mix(c, uBounce, smoothstep(.40, .5, e));
}
float lampSeen(vec3 p, vec3 n){
  vec4 q = uShadowM*vec4(p + n*.045, 1.);
  vec3 s = q.xyz*.5 + .5;
  if (max(abs(q.x), abs(q.y)) > .985 || s.z > 1.) return 1.;
  s.z -= .0002;
  float a = 0.;
  #ifdef SOFT
  for (int i = 0; i < 16; i++) { float r = sqrt((float(i) + .5)/16.)*2.6, t = float(i)*2.39996; a += texture(uShadow, vec3(s.xy + vec2(cos(t), sin(t))*r*uShadowTexel, s.z)); }
  return a/16.;
  #else
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) a += texture(uShadow, vec3(s.xy + vec2(x, y)*1.2*uShadowTexel, s.z));
  return a/9.;
  #endif
}
/* how much of the sky patch round the sun is in view: the same shadow, looked at through a wide opening */
float patchSeen(vec3 p, vec3 n){
  vec4 q = uShadowM*vec4(p + n*.09, 1.);
  vec3 s = q.xyz*.5 + .5;
  if (max(abs(q.x), abs(q.y)) > .93 || s.z > 1.) return 1.;
  s.z -= .0016;
  float a = 0.;
  for (int i = 0; i < 8; i++) { float r = sqrt((float(i) + .5)/8.)*uShadowWide, t = float(i)*2.39996 + .6; a += texture(uShadow, vec3(s.xy + vec2(cos(t), sin(t))*r, s.z)); }
  return a/8.;
}
float gPatch = 1.;
/* what stands in direction d: the room, the stone below, and, from inside the watch, its own dial and flange */
vec3 look(vec3 P, vec3 d, float b){
  float w = smoothstep(-max(b, .006), max(b, .006), -d.z);
  vec3 c = vec3(0.);
  if (w < 1.) { vec3 u = normalize(vec3(d.xy, max(d.z, 0.))); c = uFill + uCardL[0]*card(0, P, u, b)*gPatch + uCardL[1]*card(1, P, u, b); }
  if (w > 0.) { float t = min(max(P.z, 0.)/max(-d.z, .02), 900.); c = mix(c, mix(ground(P + d*t, b*t + .2), uFill, smoothstep(300., 900., t)), w); }
  vec3 p = (uWatchInv*vec4(P, 1.)).xyz, l = mat3(uWatchInv)*d;
  float r = length(p.xy);
  if (r < uWell.y*1.012 && p.z > uWell.x - .4 && p.z < uWell.z + .6) {
    float a = max(dot(l.xy, l.xy), 1e-5), h = dot(p.xy, l.xy), t = (-h + sqrt(max(h*h - a*(r*r - uWell.y*uWell.y), 0.)))/a;
    float z = p.z + l.z*t;
    c = mix(c, uWall*(.35 + .65*smoothstep(uWell.z, uWell.x, z)), 1. - smoothstep(-.02, .02 + b*t, z - uWell.z));
    if (l.z < 0.) {
      float s = max(uWell.x - p.z, 0.)/min(l.z, -.03);
      s = (uWell.x - p.z)/min(l.z, -.03);
      vec2 q = p.xy + l.xy*s;
      float in_ = 1. - smoothstep(uWell.y - .3, uWell.y, length(q));
      if (s > -.5) c = mix(c, textureLod(uArtDial, q/(2.*R0*uK) + .5, log2(max(b*s*60., 1.)) + 1.5 + 2.*step(.02, b)).rgb*uWall*1.6, in_*smoothstep(.0, .06 + b, -l.z));
    }
  }
  return c;
}
/* one pane of sapphire between the eye and P, coated: two faint mirrors of the room */
vec3 pane(vec4 g, float sgn, vec3 P, vec3 V, vec3 col){
  if (g.w <= 0.) return col;
  vec3 p = (uWatchInv*vec4(P, 1.)).xyz, v = mat3(uWatchInv)*V;
  if (v.z*sgn < .02 || (p.z - g.x)*sgn > -.02) return col;
  vec2 q = p.xy + v.xy*(g.x - p.z)/v.z;
  q = p.xy + v.xy*(g.x - sgn*dot(q, q)*.5*g.z - p.z)/v.z;
  float r = length(q);
  if (r > g.y) return col;
  vec3 n = normalize(vec3(q*g.z*sgn, 1.)*vec3(1., 1., sgn));
  float nv = dot(n, v), f = g.w*min(1., 2.*(.0152 + .9848*pow(1. - nv, 5.)))*smoothstep(g.y, g.y - .12, r);
  vec3 o = transpose(mat3(uWatchInv))*(vec3(q, g.x) - (uWatchInv*vec4(0., 0., 0., 1.)).xyz);
  vec3 d = transpose(mat3(uWatchInv))*reflect(-v, n);
  vec3 h = normalize(V + uLampD), nw = transpose(mat3(uWatchInv))*n;
  float dn = max(dot(h, nw), 0.), a = .009, k = dn*dn*(a*a - 1.) + 1.;
  vec3 sun = uLampE*max(dot(nw, uLampD), 0.)*a*a/(PI*k*k)*.25/max(nv, .1);
  return col*(1. - f) + f*(look(o, d, .002) + sun);
}

vec3 shade(S s, vec3 P, vec3 V, vec3 ng){
  vec3 N = s.N;
  float nv = dot(N, V);
  if (nv < .02) { N = normalize(N + V*(.02 - nv)); nv = max(dot(N, V), .02); }
  float shadow = dot(ng, uLampD) > -.15 ? lampSeen(P, ng) : 0.;
  gPatch = mix(.12, 1., dot(ng, uLampD) > -.15 ? patchSeen(P, ng) : .3);
  /* a surface that curves within one pixel is a rougher surface */
  vec3 dx = dFdx(s.N), dy = dFdy(s.N);
  float var = min(.25*(dot(dx, dx) + dot(dy, dy)), .12);
  vec2 al = alphas(s.rough, s.aniso);
  al = sqrt(al*al + var);
  vec3 F0 = mix(vec3(s.f0), s.base, s.metal);
  vec2 g = dfg(s.rough, nv);
  vec3 spec = F0*g.x + g.y*(s.f0 < .02 ? s.f0*50. : 1.);
  float occ = clamp(pow(nv + s.ao, exp2(-16.*s.rough - 1.)) - 1. + s.ao, 0., 1.);
  mat3 M = frame_(N, s.T);
  vec3 rad = vec3(0.);
  if (s.aniso > .05) {
    float sum = 0.;
    for (int i = 0; i < NS; i++) {
      float u = (float(i) + .5)/float(NS)*2. - 1., q = 1. - u*u;
      vec3 h = normalize(N + M[0]*al.x*u*inversesqrt(q)), d = reflect(-V, h);
      float w = max(dot(d, N), 0.);
      if (w <= 0.) continue;
      rad += w*look(P, d, max(1.4*al.y, 1.7*al.x/(float(NS)*q)));
      sum += w;
    }
    rad /= max(sum, 1e-3);
  } else {
    vec3 d = reflect(-V, N);
    rad = look(P, normalize(mix(d, N, al.x*.6)), 1.4*al.x);
    #ifdef HAZE
    rad = mix(rad, look(P, normalize(mix(d, N, .06)), .22), HAZE);
    #endif
  }
  /* the long tail of the lobe: what keeps brushed steel alive when the window stands outside its highlight */
  if (al.x > .03) rad = mix(rad, look(P, normalize(mix(reflect(-V, N), N, min(al.x*1.5, .5))), min(5.*sqrt(al.x*al.y), .9)), .2);
  vec3 near_ = uBounce*.35 + uFill*.4;                 /* what a crevice mirrors: mostly its own metal */
  vec3 c = spec*mix(near_*s.base, rad, occ);
  /* the sun itself */
  float nl = dot(N, uLampD);
  vec3 h = normalize(V + uLampD), hl = h*M, vl = V*M, ll = uLampD*M;
  float ax = al.x + SUN_R*.7, ay = al.y + SUN_R*.7;
  if (nl > 0.) {
    float D = D_ggx(hl, ax, ay), G = 1./(1. + lambda(vl, ax, ay) + lambda(ll, ax, ay));
    c += schlick(F0, dot(V, h))*uLampE*shadow*D*G/(4.*nv);
  }
  if (s.metal < .99) {
    float sl = (nl + s.soft)/((1. + s.soft)*(1. + s.soft)), up = .5 + .5*N.z;
    vec3 e = uLampE/PI*max(sl, 0.)*mix(shadow, 1., s.soft*.12) + uCardL[0]*cardE(0, P, N)*gPatch + uCardL[1]*cardE(1, P, N)*mix(s.ao, 1., .25) + mix(uBounce, uFill, up)*s.ao;
    c += s.base*(1. - s.metal)*(1. - spec)*e;
  }
  if (s.coat > 0.) {
    float cv = max(dot(s.coatN, V), .02), f = s.coat*(.04 + .96*pow(1. - cv, 5.));
    vec3 d = reflect(-V, s.coatN);
    float a = max(s.coatR*s.coatR, .002), hn = max(dot(s.coatN, h), 0.), k = hn*hn*((a + .004)*(a + .004) - 1.) + 1., cl = max(dot(s.coatN, uLampD), 0.);
    c = c*(1. - f) + f*(look(P, d, 1.4*a + sqrt(var))*clamp(s.ao*1.3, 0., 1.) + uLampE*shadow*cl*(a + .004)*(a + .004)/(PI*k*k)*.25/max(cl*cv, .05));
  }
  return c + s.glow;
}
`;

const V = /* glsl */ `
attribute vec4 aux;
varying vec3 vP, vW;
centroid varying vec3 vN;
centroid varying vec4 vC;
varying vec2 vU;
void main(){
  vP = position; vN = normal; vC = aux; vU = uv;
  vec4 w = modelMatrix*vec4(position, 1.);
  vW = w.xyz;
  gl_Position = projectionMatrix*viewMatrix*w;
}`;

const branch0 = (k: keyof typeof KIND, body: string) => `${k === 'polish' ? '' : 'else '}if (KIND_ == ${KIND[k]}) { ${body} }\n`;
/** Chooses the finish. The live view fixes KIND_ when it compiles, the path tracer asks at every hit. */
export const PICK_GLSL = (kind: string, cut: (k: keyof typeof KIND) => string = () => 'uCut') => {
  const branch = (k: keyof typeof KIND, body: string) => branch0(k, body.replace(/\buCut\b/g, cut(k)));
  return (
    `
void finish(inout S s, vec3 p, vec2 uv, vec4 c, vec3 dpdu, float px, vec3 extra){
  #define KIND_ ${kind}
` +
  branch('polish', 'vec4 w = nz(p.xy*1.7 + p.z*1.3, 1.7, px); s.N = normalize(s.N + vec3(w.ba*.006, 0.)); s.T = vec3(1., 0., 0.);') +
  branch('brush', 'f_brush(s, dpdu, uv, px, 26.);') +
  branch('ring', 'f_ring(s, p, px, 26., 1.);') +
  branch('satin', 'vec4 w = nz(p.xy*18. + p.z*13., 18., px); s.N = normalize(s.N + vec3(w.ba, w.a)*.07); s.rough *= 1. + w.r*.3;') +
  branch('dial', 'f_dial(5, s, p, px, uArt);') +
  branch('dialRing', 'f_dial(6, s, p, px, uArt);') +
  branch('dialSeconds', 'f_dial(7, s, p, px, uArt);') +
  branch('lacquer', 'f_dial(8, s, p, px, uArt);') +
  branch('sunray', 'f_dial(9, s, p, px, uArt);') +
  branch('grained', 'f_dial(10, s, p, px, uArt);') +
  branch('lume', 'vec4 w = nz(p.xy*9., 9., px), g = nz(p.xy*44., 44., px); s.base *= 1. + w.r*.10; s.N = normalize(s.N + vec3(w.ba*.02 + g.ba*.05, 0.)); s.soft = .45;') +
  branch('leather', 'f_leather(s, uv, c, dpdu, px);') +
  branch('cloth', 'f_cloth(s, uv, c, dpdu, px);') +
  branch('edge', 'vec4 f = nz(uv*vec2(1.5, 6.), 6., px), w = nz(uv*.45, .45, px); s.base *= 1. + f.r*.5 + w.r*.35; s.rough = .50 + w.r*.25; s.f0 = .035; s.coat = .05; s.coatR = .3; s.coatN = s.N; s.N = normalize(s.N + vec3(f.ba, w.b)*.05);') +
  branch('lining', 'f_lining(s, uv, c, dpdu, px, extra, uStrapW);') +
    branch('thread', 'f_thread(s, uv, dpdu, px);') +
  branch('plate', 'if (abs(s.N.z) > .6) f_plate(s, p, px); else s.T = vec3(0., 0., 1.);') +
  branch(
    'bridge',
    `f_stripes(s, p, px);
    vec2 q = vec2(.5 - p.x/32.6, p.y/32.6 + .5);
    float l = log2(max(px*uCutPx/32.6, 1.)), e = max(.035, px*.6)/32.6, m = PRINT(uCut, q, l).a;
    vec2 g = vec2(PRINT(uCut, q - vec2(e, 0.), l).a - PRINT(uCut, q + vec2(e, 0.), l).a, PRINT(uCut, q + vec2(0., e), l).a - PRINT(uCut, q - vec2(0., e), l).a);
    engrave(s, m*extra.x, g*extra.x*seen(.10, px), .5, vec3(.006, .010, .035));`,
  ) +
  branch('turned', 'f_turned(s, p, px, false);') +
  branch('sunSteel', 'f_turned(s, p, px, true);') +
  branch('ruby', 's.glow = vec3(0.);') +
  branch('ceramic', 'vec3 a = PRINT(uCut, p.xy/(2.*19.2*uK) + .5, log2(max(px*uCutPx/(38.4*uK), 1.)) - .7).rgb; float m = st(.10, .45, lum(a)); s.base = mix(a, a, m); s.rough = mix(.12, .45, m); s.f0 = .04; s.coat = .6*(1. - m); s.coatR = .04; s.coatN = s.N;') +
  branch(
    'gmt',
    `f_ring(s, p, px, 26., 1.);
    vec2 q = p.xy/(2.*19.02*uK) + .5; float l = log2(max(px*uCutPx/(38.04*uK), 1.)) - .5, e = max(.045, px*.7)/(38.04*uK);
    float m = inkLum(uCut, q, l, .10, .32);
    vec2 g = vec2(inkLum(uCut, q + vec2(e, 0.), l + .5, .10, .32) - inkLum(uCut, q - vec2(e, 0.), l + .5, .10, .32), inkLum(uCut, q + vec2(0., e), l + .5, .10, .32) - inkLum(uCut, q - vec2(0., e), l + .5, .10, .32));
    if (s.N.z > .5) engrave(s, m, g*seen(.16, px), .75, vec3(.012, .012, .014));`,
  ) +
  branch(
    'back',
    `f_ring(s, p, px, 26., 1.);
    float r = length(p.xy)/uK, u = fract(atan(p.y, p.x)/TAU - .25), v = (r - 14.6)/2.8, L = TAU*r*uK;
    float l = log2(max(px*uCutPx/100., 1.)) - .5, e = max(.05, px*.7);
    float m = inkLum(uCut, vec2(u, v), l, .06, .50)*step(.03, v)*step(v, .97);
    vec2 g = vec2(inkLum(uCut, vec2(u + e/L, v), l, .06, .5) - inkLum(uCut, vec2(u - e/L, v), l, .06, .5), inkLum(uCut, vec2(u, v + e/(2.8*uK)), l, .06, .5) - inkLum(uCut, vec2(u, v - e/(2.8*uK)), l, .06, .5));
    vec2 rd = p.xy/length(p.xy);
    if (s.N.z < -.5) engrave(s, m, (vec2(-rd.y, rd.x)*g.x + rd*g.y)*seen(.16, px), .9, vec3(.03, .03, .033));`,
  ) +
  branch(
    'medal',
    `f_ring(s, p, px, 26., .4*st(0., 6., length(p.xy)));
    vec2 q = vec2(-p.x, p.y)/(2.*14.6*uK) + .5; float l = log2(max(px*uCutPx/(29.2*uK), 1.)) - .5, e = max(.05, px*.7)/(29.2*uK);
    float m = st(.1, .7, PRINT(uCut, q, l).a);
    vec2 g = vec2(PRINT(uCut, q - vec2(e, 0.), l).a - PRINT(uCut, q + vec2(e, 0.), l).a, PRINT(uCut, q + vec2(0., e), l).a - PRINT(uCut, q - vec2(0., e), l).a);
    if (abs(s.N.z) > .5) { vec3 n0 = s.N; engrave(s, m, g*seen(.12, px), .9, vec3(.045, .045, .05)); s.metal = 1.; }`,
  ) +
  branch('plain', 'vec4 w = nz(p.xy*7. + p.z*3., 7., px); s.rough *= 1. + w.r*.2;') +
  branch('coil', 's.T = vec3(0., 0., 1.);') +
  `}\n`
  );
};

const F = /* glsl */ `
uniform sampler2D uArt, uCut;
uniform vec3 uBase;
uniform vec4 uSurf;      /* metal, roughness, anisotropy, F0 */
uniform vec2 uCoat;
uniform float uCutPx;
uniform vec3 uMore;     /* the thread of a lining; whether a bridge carries the lettering */
${ROOM_GLSL}
${FINISH_GLSL}
${BRDF_GLSL}
${VIEW_GLSL}
${LIVE_GLSL}
`;

const MAIN = /* glsl */ `
void main(){
  vec3 V = normalize(cameraPosition - vW);
  vec3 dx = dFdx(vP), dy = dFdy(vP);
  vec3 n = normalize(vN);
  float px = .5*(length(dx) + length(dy));
  vec2 ux = dFdx(vU), uy = dFdy(vU);
  float det = ux.x*uy.y - ux.y*uy.x;
  vec3 dpdu = (dx*uy.y - dy*ux.y)*(det < 0. ? -1. : 1.);
  if (dot(dpdu, dpdu) < 1e-16) dpdu = vec3(0., 1., 0.);
  #if KIND_LIVE == 28
    discard;
  #endif
  mat3 M = mat3(normalize(modelMatrix[0].xyz), normalize(modelMatrix[1].xyz), normalize(modelMatrix[2].xyz));
  #if KIND_LIVE == 29
    /* the ground rim of a sapphire: it gathers the window and hides what lies behind */
    vec3 N = normalize(M*n); if (dot(N, V) < 0.) N = -N;
    float nv = max(dot(N, V), .03), f = .035 + .965*pow(1. - nv, 5.);
    vec3 d = reflect(-V, N), t = refract(-V, N, 1./1.6);
    vec3 e = (uCardL[0]*cardE(0, vW, N) + uCardL[1]*cardE(1, vW, N) + uFill + uLampE/PI*max(dot(N, uLampD), 0.)*.5)*vec3(.80, .86, .90);
    vec3 c = e*.55 + f*look(vW, d, .03)*1.4;
    float a = clamp(.20 + f, 0., .85);
    gl_FragColor = vec4(view_(c/max(a, .2)*a*1.4, gl_FragCoord.xy)*a, a);
  #else
    S s;
    s.base = uBase; s.metal = uSurf.x; s.rough = uSurf.y; s.aniso = uSurf.z; s.f0 = uSurf.w;
    s.N = n; s.T = vec3(1., 0., 0.); s.coat = uCoat.x; s.coatR = uCoat.y; s.coatN = n; s.ao = vC.x; s.soft = 0.; s.glow = vec3(0.);
    finish(s, vP, vU, vC, dpdu, px, uMore);
    s.N = normalize(M*s.N); s.coatN = normalize(M*s.coatN); s.T = normalize(M*s.T);
    vec3 ng = normalize(M*n);
    if (dot(ng, V) < -.05 && !gl_FrontFacing) { s.N = -s.N; s.coatN = -s.coatN; ng = -ng; }
    #if KIND_LIVE == 21
      /* a ruby: dark wine in the body, lit from behind through its rim */
      float nv = max(dot(s.N, V), 0.);
      vec3 t = refract(-V, s.N, 1./1.76);
      vec3 back = look(vW, reflect(t, s.N), .25)*.5 + uBounce*.4 + uCardL[0]*cardE(0, vW, s.N)*.6;
      s.glow = back*mix(vec3(.62, .012, .05), vec3(.95, .16, .24), pow(1. - nv, 2.))*mix(.35, 1., s.ao);
      s.base = vec3(.10, .002, .008);
    #endif
    vec3 c = shade(s, vW, V, ng);
    gPatch = 1.;
    c = pane(uGlass, 1., vW, V, c);
    c = pane(uGlassBack, -1., vW, V, c);
    gl_FragColor = vec4(view_(c, gl_FragCoord.xy), 1.);
  #endif
}`;

export const liveVertex = V;
export const liveFragment = `${F}\n${PICK_GLSL('KIND_LIVE')}\n${MAIN}`;

/** The slab of stone. */
export const floorVertex = /* glsl */ `varying vec3 vW; void main(){ vec4 w = modelMatrix*vec4(position, 1.); vW = w.xyz; gl_Position = projectionMatrix*viewMatrix*w; }`;
export const STONE_GLSL = /* glsl */ `
uniform sampler2D uStone, uStoneN;
uniform vec4 uStoneK;    /* kind of stone: tooth of the grain, polish, brightness, depth of the tool marks */
uniform vec4 uTable;
struct Stone { vec3 c; vec3 n; float gloss; };
/* Drops standing on the slate, at most one to a cell. Each is a cap of water: it shows the stone below shrunk and shifted, keeps
   dark towards the sun and gathers its light on the far side. */
void drops(inout Stone s, vec2 q, float cell, vec2 size, float chance, float o, float px){
  if (size.y < px*.6) return;
  vec2 id = floor(q/cell);
  vec4 h = vec4(hash2(id + o), hash2(id*1.7 + o + 3.1), hash2(id*2.3 + o + 7.7), hash2(id*3.1 + o + 11.3));
  if (h.x > chance) return;
  float r = mix(size.x, size.y, h.y*h.y), show = smoothstep(px*1.3, px*3.2, r);
  if (show <= 0.) return;
  vec2 c = (id + .5 + (h.zw - .5)*(1. - 2.4*r/cell))*cell, d = q - c;
  if (min(length(c) - 25., max(abs(c.x) - 13., abs(c.y + 14.) - 122.)) < r + 1.) return;
  if (textureLod(uStoneN, c/420. + .5, 0.).b > .8) return;
  float a = atan(d.y, d.x), e = r*(1. + .10*sin(2.*a + h.z*TAU) + .06*sin(3.*a + h.w*TAU)), l = length(d), t = l/e;
  vec2 sun = vec2(uTable.x*uLampD.x + uTable.y*uLampD.y, uTable.x*uLampD.y - uTable.y*uLampD.x), u = d/max(l, 1e-4);
  sun *= inversesqrt(max(dot(sun, sun), 1e-4));
  float away = -dot(u, sun), in_ = smoothstep(px*.7, -px*.7, l - e)*show;
  s.c *= 1. - .35*show*(1. - in_)*smoothstep(1.6, 1., t)*smoothstep(-.2, 1., away);
  if (in_ > 0.) {
    vec3 k = textureLod(uStone, (q - d*.42)/420. + .5, 0.).rgb;
    float rim = smoothstep(.45, .92, t)*smoothstep(1.02, .94, t);
    k *= .74 + 1.5*rim*smoothstep(.2, 1., away) - .34*smoothstep(.1, 1., -away)*t*t;
    s.c = mix(s.c, k, in_); s.gloss = mix(s.gloss, 1., in_);
    float tilt = .58*mix(t, t*t, .35);                            /* gravity flattens the top */
    s.n = normalize(mix(s.n, vec3(u*tilt, sqrt(1. - tilt*tilt)), in_));
  }
}
/* q: millimetres on the table */
Stone stone(vec2 q, float px){
  vec2 uv = q/420. + .5;
  Stone s;
  s.c = texture(uStone, uv).rgb;
  vec3 m = texture(uStoneN, uv).rgb;
  vec4 a = nz(q*7.9, 7.9, px), b = nz(q*3.1 + 31., 3.1, px);
  s.c *= 1. + uStoneK.x*(a.r*3. + b.r*1.2);
  s.gloss = max(m.b, uStoneK.y);
  if (uStoneK.y > .9) {              /* the veins of the serpentine, cut again where the picture has run out of pixels */
    float t = (lum(s.c) - .06)/.42, k = clamp(px*2.6, .06, .5);
    s.c = mix(s.c, mix(s.c*vec3(.62, .72, .66), vec3(.60, .64, .58), smoothstep(.36 - k, .36 + k, t)), smoothstep(.12, .34, t));
  }
  vec2 g = (m.rg - .501)*2.*mix(uStoneK.w, .38, m.b) + (a.ba*.8 + b.ba*.3)*uStoneK.x*(1. - m.b);
  s.n = normalize(vec3(g, 1.));
  if (uStoneK.y < 0.) {
    drops(s, q, 5.3, vec2(.10, .55), .42, 1., px); drops(s, q, 13., vec2(.35, 1.4), .45, 5., px); drops(s, q, 27., vec2(1., 3.7), .6, 9., px);
  }
  return s;
}
`;
export const floorFragment = /* glsl */ `
varying vec3 vW;
uniform mat4 uWatchInv;
uniform sampler2D uFloorShade, uFloorAO;
${ROOM_GLSL}
${FINISH_GLSL}
${BRDF_GLSL}
${VIEW_GLSL}
${STONE_GLSL}
void main(){
  vec3 V = normalize(cameraPosition - vW);
  vec2 q = vec2(uTable.x*vW.x + uTable.y*vW.y, uTable.x*vW.y - uTable.y*vW.x);
  vec3 dx = dFdx(vW), dy = dFdy(vW);
  float px = .5*(length(dx) + length(dy));
  Stone s = stone(q, px);
  vec3 N = normalize(vec3(uTable.x*s.n.x - uTable.y*s.n.y, uTable.y*s.n.x + uTable.x*s.n.y, s.n.z));
  vec2 uv = q*uTable.z + .5;
  vec3 sh = vec3(texture(uFloorShade, uv).rg, texture(uFloorAO, uv).r);                 /* sun, sky patch, room: how much of each is hidden by the watch */
  float in_ = 1. - smoothstep(.46, .5, max(abs(uv.x - .5), abs(uv.y - .5)));
  sh *= in_;
  vec3 e = uLampE/PI*max(dot(N, uLampD), 0.)*(1. - sh.r) + uCardL[0]*cardE(0, vW, N)*(1. - sh.g) + (uCardL[1]*cardE(1, vW, N) + uFill)*(1. - sh.b);
  vec3 c = s.c*uStoneK.z*e;
  {
    float nv = max(dot(N, V), .02);
    vec2 g = dfg(.62, nv);
    vec3 d = normalize(mix(reflect(-V, N), N, .25));
    c += (1. - s.gloss)*(.03*g.x + g.y*.8)*(uFill*(1. - sh.b) + uMirror.x*uCardL[0]*card(0, vW, d, .45)*(1. - sh.g) + uCardL[1]*card(1, vW, d, .45)*(1. - sh.b));
  }
  if (s.gloss > .01) {
    float nv = max(dot(N, V), .02), f = .62*s.gloss*(.04 + .96*pow(1. - nv, 5.)), a = mix(.10, .0016, s.gloss);
    vec3 d = reflect(-V, N), h = normalize(V + uLampD);
    float hn = max(dot(N, h), 0.), k = hn*hn*((a + .005)*(a + .005) - 1.) + 1.;
    vec3 r = c*smoothstep(.05, -.15, d.z) + uFill*(1. - sh.b) + uMirror.x*uCardL[0]*card(0, vW, d, a*1.4)*(1. - sh.g) + uCardL[1]*card(1, vW, d, a*1.4)*(1. - .7*sh.b);
    c = c*(1. - f) + f*(r + uMirror.y*uLampE*(1. - sh.r)*max(dot(N, uLampD), 0.)*(a + .005)*(a + .005)/(PI*k*k)*.25/nv);
  }
  float far = length(vW.xy);
  c = mix(c, uFill*.35, smoothstep(170., 620., far));
  gl_FragColor = vec4(view_(c, gl_FragCoord.xy), 1.);
}`;
/** The same stone seen by the metal above it: light leaving each point of the table, kept small and blurred by its mip chain. */
export const floorLitFragment = /* glsl */ `
varying vec2 vUv;
uniform sampler2D uFloorShade, uFloorAO;
${ROOM_GLSL}
${FINISH_GLSL}
${STONE_GLSL}
void main(){
  vec2 q = (vUv - .5)/uTable.z;
  vec3 w = vec3(uTable.x*q.x - uTable.y*q.y, uTable.y*q.x + uTable.x*q.y, 0.), n = vec3(0., 0., 1.);
  vec3 sh = vec3(texture(uFloorShade, vUv).rg, texture(uFloorAO, vUv).r);
  vec3 e = uLampE/PI*uLampD.z*(1. - sh.r) + uCardL[0]*cardE(0, w, n)*(1. - sh.g) + (uCardL[1]*cardE(1, w, n) + uFill)*(1. - sh.b);
  gl_FragColor = vec4(texture(uStone, q/420. + .5).rgb*uStoneK.z*e, 1.);
}`;
