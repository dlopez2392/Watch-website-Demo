"""Light, camera and render settings."""
import bpy, math, time
from mathutils import Vector


def aim(o, to):
    o.rotation_euler = (Vector(to) - o.location).to_track_quat('-Z', 'Y').to_euler()


def area(loc, size, energy, color=(1, 1, 1), to=(0, 0, 0), size_y=None):
    l = bpy.data.lights.new('area', 'AREA')
    l.energy, l.color, l.shape, l.size, l.size_y = energy, color, 'RECTANGLE', size, size_y or size
    o = bpy.data.objects.new('area', l)
    bpy.context.scene.collection.objects.link(o)
    o.location = loc
    aim(o, to)
    return o


def world(color=(.35, .42, .55), strength=.12):
    w = bpy.data.worlds.new('w')
    bpy.context.scene.world = w
    w.use_nodes = True
    b = w.node_tree.nodes['Background']
    b.inputs[0].default_value, b.inputs[1].default_value = (*color, 1), strength


def studio():
    """A neutral product rig for judging form and finish: tall window left, narrow strip right, broad top."""
    world()
    area((-160, 120, 150), 110, 9e5, (1, .93, .82), size_y=160)
    area((170, 40, 90), 40, 1.4e5, (.8, .9, 1), size_y=200)
    area((0, -60, 260), 160, 1.3e5, (.9, .95, 1))


def floor(z=-8, c=(.24, .25, .25)):
    bpy.ops.mesh.primitive_plane_add(size=1200, location=(0, 0, z))
    o = bpy.context.object
    m = bpy.data.materials.new('floor')
    m.use_nodes = True
    p = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    p.inputs['Base Color'].default_value, p.inputs['Roughness'].default_value = (*c, 1), .8
    o.data.materials.append(m)
    return o


def camera(loc, to=(0, 0, 0), lens=100, fstop=None):
    c = bpy.data.cameras.new('cam')
    c.lens, c.clip_end = lens, 5000
    o = bpy.data.objects.new('cam', c)
    bpy.context.scene.collection.objects.link(o)
    bpy.context.scene.camera = o
    o.location = loc
    aim(o, to)
    if fstop:
        c.dof.use_dof, c.dof.focus_distance, c.dof.aperture_fstop = True, (Vector(loc) - Vector(to)).length, fstop
    return o


VIEWS = {  # location, target, lens
    'three': ((-55, -120, 215), (0, -1, -3), 110), 'front': ((0, 0, 260), (0, 0, 0), 110), 'side': ((230, -60, 40), (0, 0, -3), 110),
    'low': ((-120, -190, 60), (0, 0, -3), 120), 'macro': ((-30, -70, 95), (0, -4, 0), 135), 'back': ((-55, -110, -215), (0, 0, -4), 110),
    'lug': ((60, -110, 70), (11, -20, -1), 180), 'top12': ((-40, 100, 150), (0, 12, 0), 180),
}


def render(path, w=560, h=None, spp=24, threads=2, look='AgX - Medium High Contrast', transparent=False, noise=.02):
    s = bpy.context.scene
    s.render.engine = 'CYCLES'
    c = s.cycles
    c.samples, c.use_denoising, c.use_adaptive_sampling, c.adaptive_threshold, c.max_bounces = spp, True, True, noise, 8
    c.sample_clamp_indirect = 12
    c.denoising_quality, c.denoising_prefilter = 'BALANCED', 'FAST'  # twice as quick, and it keeps more of the dial's grain
    s.render.resolution_x, s.render.resolution_y = w, h or w
    s.view_settings.view_transform, s.view_settings.look = 'AgX', look
    s.render.film_transparent = transparent
    s.render.threads_mode, s.render.threads = 'FIXED', threads
    s.render.image_settings.file_format = 'PNG'
    s.render.filepath = path
    t = time.time()
    bpy.ops.render.render(write_still=True)
    print(f'rendered {path} in {time.time() - t:.1f}s')
