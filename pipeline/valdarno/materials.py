"""Cycles shaders by name. The browser has a matching table in src/live/materials.ts, keyed by the same names."""
import bpy, os, warnings
warnings.filterwarnings('ignore', category=DeprecationWarning)

STEEL, GOLD, BRASS = (.60, .60, .62), (.86, .60, .27), (.80, .60, .28)
# name: kind, colour, roughness, extras
NAMES = {
    'steel_polished': dict(c=STEEL, r=.05), 'steel_brushed': dict(c=STEEL, r=.28, aniso=.75, grain=1), 'steel_circular': dict(c=STEEL, r=.26, aniso=.7, grain=1),
    'steel_satin': dict(c=STEEL, r=.42), 'gold_polished': dict(c=GOLD, r=.05), 'gold_brushed': dict(c=GOLD, r=.27, aniso=.7, grain=1),
    'gold_circular': dict(c=GOLD, r=.26, aniso=.7, grain=1), 'gold_satin': dict(c=GOLD, r=.42),
    'blued': dict(c=(.012, .035, .22), r=.10, coat=.3), 'blued_screw': dict(c=(.015, .05, .30), r=.09, coat=.3), 'spring': dict(c=(.05, .09, .28), r=.2),
    'brass': dict(c=BRASS, r=.24, aniso=.5, grain=1), 'brass_polished': dict(c=BRASS, r=.07), 'gilt': dict(c=(.83, .60, .28), r=.18),
    'plate': dict(c=(.80, .60, .30), r=.36, perlage=1), 'bridge': dict(c=(.84, .65, .34), r=.30, stripes=1), 'bridge_side': dict(c=(.78, .58, .28), r=.36),
    'bridge_bevel': dict(c=(.88, .67, .34), r=.045), 'chaton': dict(c=GOLD, r=.08), 'ruby': dict(c=(.55, .005, .06), r=.02, metal=0, trans=.7, ior=1.76),
    'ceramic': dict(c=(.02, .03, .10), r=.10, metal=0, coat=.6), 'lume': dict(c=(.80, .84, .70), r=.75, metal=0), 'paint_red': dict(c=(.52, .06, .03), r=.4, metal=0),
    'leather': dict(c=(.24, .10, .04), r=.52, metal=0, leather=1), 'leather_lining': dict(c=(.42, .27, .16), r=.7, metal=0), 'leather_edge': dict(c=(.10, .045, .02), r=.35, metal=0),
    'thread': dict(c=(.72, .62, .46), r=.8, metal=0), 'sailcloth': dict(c=(.012, .02, .06), r=.8, metal=0, weave=1),
    'dark': dict(c=(.02, .02, .02), r=.6, metal=0), 'gasket': dict(c=(.01, .01, .01), r=.5, metal=0), 'engraving': dict(c=(.05, .05, .06), r=.5),
    'sapphire': dict(), 'dial': dict(c=(.7, .68, .6), r=.4, metal=0), 'bezel_print': dict(c=(.02, .04, .12), r=.12, metal=0, coat=.6),
}


def get(name):
    m = bpy.data.materials.get(name)
    if m:
        return m
    try:  # the movement's own finishes (stripes, perlage, anglage, ruby) live with the movement
        from . import movement_finish
        m = movement_finish.get(name)
        if m:
            return m
    except ImportError:
        pass
    d = NAMES[name]
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    p = next(n for n in N if n.type == 'BSDF_PRINCIPLED')
    if name == 'sapphire':
        out = next(n for n in N if n.type == 'OUTPUT_MATERIAL')
        mix, f, t, g = N.new('ShaderNodeMixShader'), N.new('ShaderNodeFresnel'), N.new('ShaderNodeBsdfTransparent'), N.new('ShaderNodeBsdfGlossy')
        f.inputs[0].default_value = 1.2  # coated on both faces: under one per cent is mirrored
        g.inputs['Roughness'].default_value = 0
        L.new(f.outputs[0], mix.inputs[0]); L.new(t.outputs[0], mix.inputs[1]); L.new(g.outputs[0], mix.inputs[2]); L.new(mix.outputs[0], out.inputs[0])
        return m
    p.inputs['Base Color'].default_value = (*d['c'], 1)
    p.inputs['Metallic'].default_value = d.get('metal', 1)
    p.inputs['Roughness'].default_value = d['r']
    p.inputs['Coat Weight'].default_value = d.get('coat', 0)
    p.inputs['Coat Roughness'].default_value = .04
    p.inputs['Transmission Weight'].default_value = d.get('trans', 0)
    if 'ior' in d:
        p.inputs['IOR'].default_value = d['ior']
    if 'aniso' in d:
        p.inputs['Anisotropic'].default_value = d['aniso']
        tan = N.new('ShaderNodeTangent'); tan.direction_type = 'UV_MAP'; L.new(tan.outputs[0], p.inputs['Tangent'])
        p.inputs['Anisotropic Rotation'].default_value = .25  # U runs along the brushing, so the highlight spreads across it
    if d.get('grain'):
        uv, mp, no, mr = N.new('ShaderNodeUVMap'), N.new('ShaderNodeMapping'), N.new('ShaderNodeTexNoise'), N.new('ShaderNodeMapRange')
        mp.inputs['Scale'].default_value = (3, 260, 1); no.inputs['Detail'].default_value = 4
        mr.inputs['To Min'].default_value, mr.inputs['To Max'].default_value = d['r'] * .7, d['r'] * 1.35
        L.new(uv.outputs[0], mp.inputs[0]); L.new(mp.outputs[0], no.inputs['Vector']); L.new(no.outputs[0], mr.inputs[0]); L.new(mr.outputs[0], p.inputs['Roughness'])
        bp = N.new('ShaderNodeBump'); bp.inputs['Strength'].default_value = .12; bp.inputs['Distance'].default_value = .01
        L.new(no.outputs[0], bp.inputs['Height']); L.new(bp.outputs[0], p.inputs['Normal'])
    return m


def with_image(name, path, new_name, metal=None, rough=None):
    """A copy of `name` whose colour comes from an image through the UV map."""
    m = get(name).copy()
    m.name = new_name
    nt = m.node_tree
    p = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED')
    im = nt.nodes.new('ShaderNodeTexImage')
    im.image = bpy.data.images.load(path, check_existing=True)
    im.interpolation = 'Cubic'
    im.extension = 'EXTEND'
    nt.links.new(im.outputs[0], p.inputs['Base Color'])
    if metal is not None: p.inputs['Metallic'].default_value = metal
    if rough is not None: p.inputs['Roughness'].default_value = rough
    return m
