/**
 * What every surface is, as shader code: the finishes of pipeline/valdarno written once more for the browser. The live view and
 * the path tracer both call `finish`, so they cannot disagree about a brush mark. Lengths are millimetres in the frame of
 * the part; `px` is the size of a pixel there, and marks finer than a pixel fade into the roughness they would have made.
 */
export const KIND = {
  polish: 0, brush: 1, ring: 2, satin: 3, dial: 5, dialRing: 6, dialSeconds: 7, lacquer: 8, sunray: 9, grained: 10, lume: 11, leather: 12, cloth: 13,
  edge: 14, lining: 15, thread: 16, plate: 17, bridge: 18, turned: 19, sunSteel: 20, ruby: 21, ceramic: 22, gmt: 23, back: 24, medal: 25, plain: 26, coil: 27,
  glass: 28, glassEdge: 29,
} as const;

export const FINISH_GLSL = /* glsl */ `
struct S {
  vec3 base; float metal, rough, aniso;
  vec3 N, T;                 /* T: the way the highlight spreads, across the scratches */
  float coat, coatR; vec3 coatN;
  float f0, ao, soft;        /* soft: how much light creeps round an edge (lume, leather) */
  vec3 glow;
};
#ifdef TRACED
#define PRINT(t, uv, lod) textureLod(t, uv, lod)
#else
#define PRINT(t, uv, lod) texture(t, uv, -.75)     /* let the hardware follow the slant, and keep print crisp */
#endif
uniform sampler2D uNoise, uStreak, uHide;
uniform float uK;
uniform vec2 uStrapW;
uniform vec3 uInkBase, uInkRing, uInk, uAccent;
const float R0 = 16.3;

float lum(vec3 c){ return dot(c, vec3(.2126, .7152, .0722)); }
float st(float a, float b, float x){ x = clamp((x - a)/(b - a), 0., 1.); return x*x*(3. - 2.*x); }
/* noise about zero with its slopes per cell; c counts cells, f is cells per millimetre */
vec4 nz(vec2 c, float f, float px){ return textureLod(uNoise, c/128., log2(max(px*f*4., 1e-4))) - vec4(.5); }
/* the same, drawn out along u: 32 cells to the turn */
vec4 sk(vec2 c, float f, float px){ return textureLod(uStreak, c/vec2(32., 128.), log2(max(px*f*4., 1e-4))) - vec4(.5); }
float hash(float n){ return fract(sin(n*12.9898)*43758.5453); }
float hash2(vec2 p){ return fract(sin(dot(p, vec2(127.1, 311.7)))*43758.5453); }
float seen(float mm, float px){ return st(1.2, 3.5, mm/max(px, 1e-5)); }

/* streaks: v runs across them, u along; two widths of scratch */
vec2 streak(vec2 m, float f, float along, float px){
  vec4 a = sk(m*vec2(along, f), f, px), b = sk(m*vec2(along*.7, f*.29) + 37.3, f*.29, px);
  return vec2(a.a + b.a*.3, a.r + b.r*.4);          /* slope across, height */
}
/* the same round a circle: turns is a whole number of noise tiles per turn */
vec4 round_(float ang, float r, float turns, float along, float px, float o){
  return nz(vec2(ang/TAU*turns*128., r*along + o), turns*128./(TAU*max(r, .3)), px);
}
/* the share of ink in a texel, and that ink's own colour; sharp up close, plain coverage where a stroke is thinner than a pixel */
float inkOf(vec3 c, vec3 base, float px, out vec3 ink){
  vec3 a = uInk - base, b = uAccent - base, d = c - base;
  float x = dot(d, a)/dot(a, a), y = dot(d, b)/dot(b, b);
  float ex = length(d - a*x), ey = length(d - b*y);
  ink = ex < ey ? uInk : uAccent;
  x = ex < ey ? x : y;
  x = mix(clamp(x, 0., 1.), st(.2, .7, x), seen(.07, px));
  return lum(base) > .18 ? mix(x, sqrt(x), .5) : x;         /* a hairline of dark ink on a pale dial holds its own */
}
/* cut into the metal and filled: walls lean, the floor is dull */
void engrave(inout S s, float m, vec2 g, float depth, vec3 fill){
  s.N = normalize(s.N + vec3(g*depth, 0.));
  s.base = mix(s.base, fill, m); s.metal *= 1. - m; s.rough = mix(s.rough, .6, m); s.aniso *= 1. - m; s.f0 = mix(s.f0, .012, m);
  s.ao *= 1. - .35*m;
}
float inkLum(sampler2D t, vec2 uv, float lod, float lo, float hi){ return 1. - smoothstep(lo, hi, lum(PRINT(t, uv, lod).rgb)); }

void f_brush(inout S s, vec3 dpdu, vec2 uv, float px, float f){
  s.T = normalize(cross(s.N, dpdu));
  vec2 g = streak(uv, f, .3, px);
  s.N = normalize(s.N + s.T*g.x*.013);
  s.rough *= 1. + g.y*.5;
  s.base *= 1. + g.y*.08;
}
void f_ring(inout S s, vec3 p, float px, float f, float amt){
  float r = length(p.xy), a = atan(p.y, p.x)/TAU*32.;
  s.T = vec3(p.xy/max(r, 1e-3), 0.);
  s.T = normalize(s.T - s.N*dot(s.N, s.T) + vec3(0., 0., 1e-4));
  vec4 q = sk(vec2(a, r*f), f, px), w = sk(vec2(a*2., r*f*.31 + 9.), f*.31, px);
  float h = (q.r + w.r*.5)*amt;
  s.N = normalize(s.N + s.T*(q.a + w.a*.3)*.016*amt);
  s.rough *= 1. + h*.5;
  s.base *= 1. + h*.10;
}

void f_dial(int kind, inout S s, vec3 p, float px, sampler2D art){
  vec2 uv = p.xy/(2.*R0*uK) + .5;
  vec3 c = PRINT(art, uv, log2(max(px*3072./(2.*R0*uK), 1.)) - 1.).rgb;
  float r = length(p.xy)/uK, a = atan(p.y, p.x);
  vec3 base = kind == 6 || kind == 7 || kind == 9 ? uInkRing : uInkBase;
  vec3 dark;
  float ink = inkOf(c, base, px, dark);
  c = mix(c, base*(kind == 9 ? mix(vec3(1.), uInkBase/uInkRing, st(8.9, 16.3, r)) : vec3(1.)), smoothstep(.02, .25, ink));
  if (kind == 9) ink *= st(1.2, 1.6, r);
  float bare = 1. - ink;
  vec3 rad = vec3(p.xy/max(length(p.xy), 1e-3), 0.), tan_ = vec3(-rad.y, rad.x, 0.);
  float light = lum(base);
  if (kind == 5) {                                   /* frosted silver */
    vec4 g = nz(p.xy*27., 27., px), h = nz(p.yx*9. + 11., 9., px), q = nz(p.xy*1.7, 1.7, px);
    s.metal = .88*bare; s.rough = .43 - .10*st(.12, .3, g.g);
    s.N = normalize(s.N + bare*vec3(g.b*.09 + h.b*.03 + q.b*.006, g.a*.09 + h.a*.03 + q.a*.006, 0.));
    s.base = mix(c*(light > .18 ? 1.12 : 2.2), dark, ink);
  } else if (kind == 6) {                            /* turned chapter ring */
    float t = a/TAU*32.;
    vec4 g = sk(vec2(t*2., r*44.), 44., px), h = sk(vec2(t, r*13. + 5.), 13., px);
    s.N = normalize(s.N + bare*rad*(g.a*.05 + h.a*.022));
    s.metal = .85*bare; s.rough = .32 + (g.r + h.r*.6)*.24; s.aniso = .75*bare; s.T = rad;
    s.base = mix(c*(light > .18 ? 1.12 : 2.2)*(1. + h.r*.12), dark, ink);
  } else if (kind == 7) {                            /* azurage */
    vec2 d = p.xy/uK - vec2(0., -8.6);
    float rr = length(d), pitch = .048, t = rr/pitch, fine = seen(pitch*uK, px);
    rad = vec3(d/max(rr, 1e-3), 0.);
    float w = (1. - st(1.85, 2.05, rr)*.55)*(1. - st(3.12, 3.24, rr));
    float cut = (fract(t) < .5 ? 1. : -1.)*mix(.17, .23, hash(floor(t)));
    vec4 h = sk(vec2(atan(d.y, d.x)/TAU*32., rr*14.), 14., px);
    s.N = normalize(s.N + bare*rad*(cut*fine*w + h.a*.02*st(0., 1.4, rr)));
    s.metal = .85*bare; s.rough = mix(.34, .24, fine)*(1. + h.r*.3); s.aniso = bare*mix(.8, .6, fine)*mix(.4, 1., w); s.T = rad;
    s.base = mix(c*(light > .18 ? 1.12 : 2.2)*(1. + h.r*.10*st(0., 1.4, rr)), dark, ink);
  } else if (kind == 8) {                            /* lacquer */
    vec3 ivory = base.b > .6*base.r && light > .18 ? vec3(1.04, .985, .87) : vec3(1.);
    s.base = mix(c*ivory, dark, ink); s.metal = 0.; s.rough = .5; s.f0 = mix(.04, .02, ink);
    vec4 q = nz(p.xy*1.1, 1.1, px), w = nz(p.xy*.22, .22, px);
    s.coat = .85*bare; s.coatR = .06; s.coatN = normalize(s.N + vec3(q.ba*.0045 + w.ba*.0035, 0.));
    s.soft = .25;
  } else if (kind == 9) {                            /* sunray */
    vec4 A = round_(a, r, 3., .15, px, 0.), B = round_(a, r, 8., .4, px, 17.), C = round_(a, r, 23., 1.1, px, 41.);
    /* a scratch leans the surface round the circle: it flashes when the light finds it and goes dark again */
    float lean = A.b*.05 + B.b*.075 + C.b*.06;
    s.N = normalize(s.N + bare*tan_*lean);
    float tone = (1. - .5*st(5., 16.2, r))*(1. + A.r*.25);
    float gain = min(1., .024/max(light, 1e-4));
    s.base = mix(c*vec3(2.4, 2.3, 2.1)*gain*tone, dark, ink);
    s.metal = bare; s.rough = mix(.36 + B.r*.30, .4, ink); s.aniso = .85*bare; s.T = tan_;
    vec4 q = nz(p.xy*1.1, 1.1, px);
    s.coat = .45*bare; s.coatR = .12; s.coatN = normalize(vec3(q.ba*.004, 1.));
    s.f0 = .04;
  } else {                                           /* blasted matt */
    vec4 g = nz(p.xy*21., 21., px), h = nz(p.yx*47. + 5., 47., px);
    s.base = mix(c*clamp(.92 + (g.r + h.r*.6)*(light > .18 ? .5 : 1.5), .5, 1.3), dark, ink); s.metal = 0.; s.rough = mix(.58, .5, ink); s.f0 = .024;
    s.N = normalize(s.N + bare*vec3((g.ba + h.ba*.5)*.22, 0.));
  }
  /* the wall round the dial takes a little of the room from its edge */
  s.ao = 1. - .45*st(12.8, 16.6, r);
  if (kind != 9 && kind != 8) s.rough = mix(s.rough, .40, ink);
  if (kind != 8) s.f0 = mix(s.f0, .035, ink);
}

void f_leather(inout S s, vec2 m, vec4 c, vec3 dpdu, float px){
  vec3 U = normalize(dpdu - s.N*dot(dpdu, s.N)), V = cross(s.N, U);
  float burn = c.y, bend = c.a, raw = 1. - .92*burn;
  float lod = log2(max(px*32., 1e-4));
  vec4 h = textureLod(uHide, m/16., lod), h2 = textureLod(uHide, m.yx/37.7 + .31, lod - 1.2);
  vec4 cloud = nz(m*vec2(.10, .18), .18, px), mott = nz(m*1.1 + 4., 1.1, px), broad = nz(m*.32 + 7., .32, px), fold = nz(m*vec2(1.6, .22) + 13., 1.6, px);
  float fo = 1. - (1. - st(0., .11, abs(fold.r)))*bend*st(-.1, .16, nz(m*.13, .13, px).r);
  float tone = 1. + cloud.r*.62 + mott.r*.20 + broad.r*.30 - .14*h.a;
  tone *= (.90 + .10*fo)*(.88 + .13*h.r);
  vec3 hide = s.base*.93 + .07*dot(s.base, vec3(.3333));
  vec3 col = hide*vec3(tone, pow(max(tone, .01), 1.1), pow(max(tone, .01), 1.25));
  s.base = mix(col, s.base*vec3(.20, .150, .115), burn*.95);
  s.rough = .57 + broad.r*.35 + .12*h.a - .06*burn;
  s.f0 = .03; s.coat = .04; s.coatR = .35; s.coatN = s.N; s.soft = .15;
  vec2 g = (h.gb - .5)*.62*raw + (h2.gb - .5)*.20*raw + broad.ba*.02 + mott.ba*.018*raw + fold.ba*vec2(.10, .02)*bend*(1. - fo)*4.;
  s.N = normalize(s.N - U*g.x - V*g.y);
}

float yarn(float across, float along, float row){
  float q = across*2. - 1.;
  return .5*sqrt(max(1. - q*q*.96, 0.)) + .5*sin((along + row)*PI);
}
void f_cloth(inout S s, vec2 m, vec4 c, vec3 dpdu, float px){
  vec3 Ud = normalize(dpdu - s.N*dot(dpdu, s.N)), Vd = cross(s.N, Ud);
  float P = .36, hem = step(.5, c.z), an = mix(.0105, -.0873, hem);
  vec4 wob = nz(m*.5, .5, px);
  vec2 q = mat2(cos(an), sin(an), -sin(an), cos(an))*m/P + wob.rg*.5;
  vec2 i = floor(q), f = fract(q);
  float fine = seen(P, px);
  float ha = yarn(f.y, q.x, i.y), hb = yarn(f.x, q.y, i.x + 1.), warp = step(hb, ha);
  float h = max(ha, hb);
  vec4 fl = warp > .5 ? nz(m*vec2(.9, 22.), 22., px) : nz(m.yx*vec2(.9, 22.) + 40., 22., px);
  float sh = warp > .5 ? .94 + .2*hash(i.y) : .74 + .2*hash(i.x + 71.3);
  sh *= mix(.30, 1.08, st(.1, .9, h))*(.96 + fl.r*.9);
  vec4 broad = nz(m*vec2(.12, 1.4), 1.4, px);         /* no two yarns took the dye alike: that is what is left of the weave from afar */
  sh = mix(.80 + broad.r*.35, sh, fine)*mix(.55, 1., st(.05, .45, abs(c.z - .5)));
  s.base = (s.base*1.2 + .003)*sh;
  s.rough = .62; s.f0 = .024; s.soft = .1;
  vec2 g = warp > .5 ? vec2(cos((q.x + i.y)*PI)*.45, -(f.y*2. - 1.)*.75) : vec2(-(f.x*2. - 1.)*.75, cos((q.y + i.x + 1.)*PI)*.45);
  s.N = normalize(s.N + (Ud*-g.x + Vd*g.y)*.55*fine + Vd*broad.a*.05);
  s.ao *= mix(1., .5 + .5*st(.1, .7, h), fine);
}
void f_thread(inout S s, vec2 m, vec3 dpdu, float px){
  float lay = m.y*3./(TAU*.23) + m.x*2.7, fine = seen(.3, px);
  float ply = sqrt(abs(sin(lay*PI)));
  vec4 f = nz(vec2(lay*6., m.x*1.6), 16., px), z = nz(m*11., 11., px);
  float t = .55*ply + .35*st(-.2, .2, f.r) + .15*(z.r + .5);
  s.base *= mix(.72, mix(.30, 1.08, t), fine); s.rough = .72; s.f0 = .03; s.soft = .3;
  s.N = normalize(s.N + normalize(cross(s.N, dpdu))*cos(lay*PI)*.35*fine + vec3(z.b, z.a, 0.)*.1);
}

/* the hide's flesh side, and the back of the saddle stitch that holds it: w is half the strap's width at both ends */
void f_lining(inout S s, vec2 uv, vec4 c, vec3 dpdu, float px, vec3 thread, vec2 w){
  vec4 f = nz(uv*.25, .25, px), g = nz(uv*5., 5., px);
  s.base = mix(s.base*(1. + f.r*.5 + g.r*.3), s.base*.22, c.y*.85); s.rough = .64 - .16*c.y; s.f0 = .03;
  s.N = normalize(s.N + vec3(g.ba, f.a)*.07);
  float x = abs(uv.y - 60.), t = clamp((uv.x + 6.)/72., 0., 1.), half_ = mix(w.x, w.y, t*t*t*(t*(t*6. - 15.) + 10.)) - 2.4;
  float on = step(4., uv.x)*step(uv.x, 98.);
  /* along the sides, and across below the bar: distance along the seam from the middle of a stitch, and beside it */
  vec2 a = vec2((fract((uv.x - 6.3)/3.1) - .5)*3.1, x - half_), b = vec2((fract((uv.y - 60.)/3.1 + .5) - .5)*3.1, uv.x - 6.3);
  a.x += step(uv.x, 6.2)*9.; b.x += step(half_ - .1, x)*9.;
  a = vec2(max(abs(a.x) - .98, 0.), a.y); b = vec2(max(abs(b.x) - .98, 0.), b.y);
  vec2 q = dot(a, a) < dot(b, b) ? a : b;
  float d = length(q)/.25, st_ = on*st(1. + px*2., 1. - px*2., d), groove = on*(1. - st(.8, 2.6, d));
  float ply = .72 + .28*abs(sin((uv.x + uv.y)*5.)), fine = seen(.3, px);
  s.ao *= 1. - .55*groove*(1. - st_);
  s.base = mix(s.base*(1. - .4*groove), thread*mix(.85, ply*(1. - .45*d*d), fine), st_);
  s.rough = mix(s.rough, .72, st_); s.soft = .15;
}

/* perlage: spots struck row after row, each over the last */
void f_plate(inout S s, vec3 p, float px){
  const float SR = .56, SP = .68, SQ = .60;
  float k = p.z < -1.3 && p.z > -1.7 ? 1.35 : 1.;
  vec4 w0 = nz(p.xy*.33, .33, 0.);
  vec2 q = p.xy*k + w0.rg*.5;
  float top = floor((q.y + SR)/SQ), i = 0., j = top, dx = 0., dy = 0.;
  for (int n = 0; n < 3; n++) {
    j = top - float(n);
    dy = q.y - j*SQ - (hash(j + 7.3) - .5)*.06;
    float w = sqrt(max(SR*SR - dy*dy, 0.)), off = mod(j, 2.)*SP*.5 + (hash(j + 3.1) - .5)*.12;
    i = floor((q.x + w - off)/SP);
    dx = q.x - off - i*SP;
    if (dx < w) break;
  }
  float r = length(vec2(dx, dy)) + 1e-4;
  vec2 u = vec2(dx, dy)/r;
  float a1 = hash2(vec2(i, j) + 1.7) - .5, a2 = hash2(vec2(i, j) + 9.2) - .5, fine = seen(.10, px), spot = seen(.5, px);
  vec4 g = nz(vec2(r*22., a1*90.), 22., px);
  float lip = pow(min(r/SR, 1.), 24.)*.04;
  s.T = vec3(u, 0.); s.aniso = mix(.35, .68, fine)*spot;
  s.N = normalize(s.N + vec3(u*(g.b*.22*fine - lip) + vec2(a1, -a2)*.035, 0.)*spot);
  s.rough = .33 + a2*.08 + (1. - spot)*.12;
  s.base *= 1. + (g.r*.3*fine + a1*.10 - lip)*spot;
}
/* Geneva stripes: arcs of a spinning lap, bowed one way on the way out and the other on the way back */
void f_stripes(inout S s, vec3 p, float px){
  const float W = 2.2, LR = 3.4; const float c = .258819, d = .965926;
  float al = p.x*c + p.y*d, ac = p.y*c - p.x*d;
  float n = ac/W + nz(vec2(al*.5, ac*.05), .5, px).r*.02, k = floor(n), f = n - k - .5;
  float even = mod(k, 2.), side = 1. - 2.*even, lift = 1. - even, q = f*W, soft_ = st(0., 1., (.5 - abs(f))*W/max(px*1.6, .02));
  float bow = sqrt(LR*LR - q*q), front = al + side*bow, gy = -side*q/bow, ga = inversesqrt(gy*gy + 1.), gc = gy*ga;
  vec4 g = nz(vec2(front*20., ac*.35 + k*5.1), 20., px), e = nz(vec2(front*6., ac*.2 + k*3.3), 6., px);
  float ridge = pow(abs(f)*2., 34.)*.10*seen(.15, px);
  float lean = (side*.085 + f*.05)*soft_ - f*2.*ridge, mark = (g.b*.07 + e.b*.045)*soft_;
  float la = mark*ga, lc = lean + mark*gc;
  s.T = vec3(ga*c - gc*d, ga*d + gc*c, 0.);
  s.rough = .225 + lift*.05 + g.r*.10; s.aniso = .78;
  s.base *= (.95 + lift*.05)*(1. + g.r*.30 + e.r*.2) - ridge;
  s.N = normalize(s.N + vec3(la*c - lc*d, la*d + lc*c, 0.));
}
void f_turned(inout S s, vec3 p, float px, bool sun){
  float r = length(p.xy) + 1e-4, a = atan(p.y, p.x);
  vec3 u = vec3(p.xy/r, 0.), t = vec3(-u.y, u.x, 0.);
  if (abs(s.N.z) < .5) { s.T = abs(s.N.z) < .3 ? vec3(0., 0., 1.) : u; vec4 g = nz(vec2(a*20., p.z*30.), 30., px); s.rough *= 1. + g.r*.5; s.base *= 1. + g.r*.2; return; }
  if (sun) { vec4 g = round_(a, r, 2., .25, px, 0.), h = round_(a, r, 6., .6, px, 0.); s.T = t; s.N = normalize(s.N + t*(g.b*.10 + h.b*.10)); s.rough *= 1. + g.r*.5; s.base *= 1. + g.r*.4; }
  else { vec4 g = nz(vec2(a/TAU*128., r*30.), 30., px), h = nz(vec2(a/TAU*128., r*7.), 7., px); s.T = u; s.N = normalize(s.N + u*(g.a*.08 + h.a*.05)); s.rough *= 1. + (g.r + h.r)*.5; s.base *= 1. + (g.r + h.r)*.35; }
}
`;
