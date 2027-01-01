"""Build the airport in Blender and render it by day and by night. Runs inside Blender: blender -b --factory-startup -P scene.py -- JOB.json

pictures.py works everything out and writes JOB.json and its arrays; here the numbers only become objects. x is east, y north, z up, in meters from the
reference point. Night is one picture, lit by the real lamps. Day is a set of plain layers (color, direction, distance, shadow) from which ink.py draws.
"""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True                               # the skill folder stays as it was installed
import fixtures as F  # noqa: E402

BUILDING, GROUND, SMALL, SIDE, GLOWING, TREE = range(6)    # as in ink.py
GLOW = dict(blue=(.02, .12, 1), white=(1, .85, .6), red=(1, .02, .01), green=(.02, 1, .2), yellow=(1, .6, .02))
NIGHT_EXPOSURE = 6.1
LENS_AT_NIGHT, WINDOW_AT_NIGHT = 2., .0045                   # the exposure is that of a night photograph, so a lit room is a very small number


class Stage:
    """The collections of the scene, and a number for each object so that the day picture can tell them apart."""

    def __init__(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene, self.count = bpy.context.scene, 0
        self.scene.unit_settings.system = 'METRIC'
        self.groups = {}

    def add(self, ob, group, kind=None):
        if group not in self.groups:
            self.groups[group] = bpy.data.collections.new(group)
            self.scene.collection.children.link(self.groups[group])
        self.groups[group].objects.link(ob)
        if kind is not None:
            self.count += 1
            ob.pass_index = self.count * 8 + kind
        return ob


def colored(name, rough=.8):
    """A material that takes its color from the mesh."""
    m = F.material(name, (.5, .5, .5), rough=rough)
    if 'tint' not in m.node_tree.nodes:
        tint = m.node_tree.nodes.new('ShaderNodeVertexColor')
        tint.name, tint.layer_name = 'tint', 'Color'
        m.node_tree.links.new(tint.outputs['Color'], m.node_tree.nodes['Principled BSDF'].inputs['Base Color'])
    return m


def loose_mesh(name, triangles, colors):
    """One plain mesh of loose triangles with a color on each. Importing the models one by one takes minutes, this takes seconds."""
    points = triangles.reshape(-1, 3)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], np.arange(len(points)).reshape(-1, 3))
    rgba = np.repeat(np.c_[colors, np.ones(len(colors))], 3, 0).astype(np.float32)
    mesh.color_attributes.new('Color', 'FLOAT_COLOR', 'CORNER').data.foreach_set('color', rgba.ravel())
    return mesh


def add_buildings(stage, job, arrays):
    plain, room = colored('Building'), colored('Lit window', rough=.3)
    shader = room.node_tree.nodes['Principled BSDF']
    shader.inputs['Emission Color'].default_value, shader.inputs['Emission Strength'].default_value = (1, .62, .26, 1), WINDOW_AT_NIGHT
    for row in job['buildings']:
        data = arrays[row['array']]
        mesh = loose_mesh(row['name'], data[:, :9], data[:, 9:12])
        mesh.materials.append(plain)
        if row['lit']:
            mesh.materials.append(room)
            mesh.polygons.foreach_set('material_index', data[:, 12].astype(np.int32))
        ob = bpy.data.objects.new(row['name'], mesh)
        ob.location, ob.rotation_euler = row['at'], (0, 0, -math.radians(row['spin']))
        stage.add(ob, 'Buildings', BUILDING)['views'] = row['views']


def add_filler(stage, job, arrays):
    """Plain blocks for buildings without a model, and trees."""
    for row in job['filler']:
        data = arrays[row['array']]
        mesh = loose_mesh(row['name'], data[:, :9], data[:, 9:12])
        mesh.materials.append(colored(row['name'].split(' group')[0]))
        kind = TREE if row['array'].startswith('tree') else BUILDING
        stage.add(bpy.data.objects.new(row['name'], mesh), 'Filler', kind)['views'] = row['views']


def ground_material(name, picture):
    m = F.material(name, (.5, .5, .5), rough=.85)
    nodes, links = m.node_tree.nodes, m.node_tree.links
    image, dim = nodes.new('ShaderNodeTexImage'), nodes.new('ShaderNodeHueSaturation')
    image.name, image.extension, image.image, dim.name = 'picture', 'EXTEND', bpy.data.images.load(picture), 'dim'
    links.new(image.outputs[0], dim.inputs['Color'])
    links.new(dim.outputs[0], nodes['Principled BSDF'].inputs['Base Color'])
    return m


def add_ground(stage, job, arrays):
    for row in job['grounds']:
        name = row['name']
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(arrays[name + '_points'], [], arrays[name + '_faces'])
        layer = mesh.uv_layers.new()
        layer.data.foreach_set('uv', arrays[name + '_uv'][arrays[name + '_faces'].ravel()].astype(np.float32).ravel())
        mesh.materials.append(ground_material(name, row['picture']))
        ob = stage.add(bpy.data.objects.new(name, mesh), 'Ground', GROUND)
        ob['views'] = row['views']
        ob.visible_shadow = False                            # the moon would draw the edge of the terrain onto the far land
    if 'side_points' in arrays:
        mesh = loose_mesh('Cut side', arrays['side_points'], arrays['side_colors'])
        mesh.materials.append(colored('Soil'))
        stage.add(bpy.data.objects.new('Cut side', mesh), 'Ground', SIDE)['views'] = 'day'
    if 'night' in job['views']:                              # dark land up to the horizon
        mesh = bpy.data.meshes.new('Far land')
        r, z = 30000, job['far_land']
        mesh.from_pydata([(-r, -r, z), (r, -r, z), (r, r, z), (-r, r, z)], [], [(0, 1, 2, 3)])
        mesh.materials.append(F.material('Far land', job['grass'], rough=.95))
        stage.add(bpy.data.objects.new('Far land', mesh), 'Ground', GROUND)['views'] = 'night'


def add_lamps(stage, job):
    catalog = {k['id']: k for k in job['catalog']}
    for lamp in job['lamps']:
        mesh, where = F.fixture_mesh(catalog[lamp['fixture']], lamp['kelvin'], lamp['tilt'])
        body = stage.add(bpy.data.objects.new(lamp['id'], mesh), 'Lamps', SMALL)
        body.location, body.rotation_euler = lamp['at'], (0, 0, -math.radians(lamp['facing']))
        body['fixture'], body['views'] = lamp['fixture'], lamp['views']
        for k, (candela, cone, direction) in enumerate(lamp['beams']):
            light = stage.add(F.spot(lamp['id'] + (f' beam {k + 1}' if k else ''), candela, cone, lamp['kelvin']), 'Lamps')
            turn = Matrix.Rotation(-math.radians(lamp['facing']), 3, 'Z')
            light.location = Vector(lamp['at']) + turn @ where
            light.rotation_mode, light.rotation_quaternion = 'QUATERNION', Vector(direction).to_track_quat('-Z', 'Y')   # a spot shines along its -z
            light.parent, light.matrix_parent_inverse = body, (Matrix.Translation(body.location) @ turn.to_4x4()).inverted()
    for pole in job['poles']:
        ob = stage.add(bpy.data.objects.new('pole', F.pole_mesh(pole['low'], pole['high'], pole['foot'])), 'Lamps', SMALL)
        ob.location, ob['views'] = pole['at'], pole['views']


def add_airfield(stage, job, arrays):
    size = job['light_size']
    for row in job['airfield']:
        color, places = row['color'], arrays[row['array']]
        corners = np.array([(-1, 0, 0), (0, -1, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, -1)]) * size
        faces = np.array([(a, b, c) for a, b in ((0, 1), (1, 2), (2, 3), (3, 0)) for c in (4, 5)])
        mesh = bpy.data.meshes.new(row['array'])
        mesh.from_pydata((places[:, None] + corners).reshape(-1, 3), [], (faces[None] + np.arange(len(places))[:, None, None] * 6).reshape(-1, 3))
        mesh.materials.append(F.material('Airfield ' + color, GLOW[color], glow=2.5))
        stage.add(bpy.data.objects.new(row['array'], mesh), 'Airfield lights', GLOWING)['views'] = row['views']


def add_camera(stage, name, view):
    data = bpy.data.cameras.new('Camera ' + name)
    data.sensor_fit, data.angle, data.clip_start, data.clip_end = 'HORIZONTAL', view['angle'], 1, 60000
    ob = stage.add(bpy.data.objects.new('Camera ' + name, data), 'Cameras')
    ob.location = view['eye']
    ob.rotation_mode, ob.rotation_quaternion = 'QUATERNION', (Vector(view['target']) - Vector(view['eye'])).to_track_quat('-Z', 'Y')
    scene = stage.scene
    scene.camera = ob
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = *view['size'], 100


def show(stage, view):
    """Only what belongs to this view."""
    for ob in stage.scene.objects:
        ob.hide_render = view not in ob.get('views', view) or (ob.type == 'LIGHT' and (ob.name == 'Sun') != (view == 'day'))


# ---------------------------------------------------------------- day

def _make_layers(material):
    """One small shader for each layer beside the real one of a material. Returns name -> output socket."""
    nodes, links = material.node_tree.nodes, material.node_tree.links
    base = nodes['Principled BSDF'].inputs['Base Color']
    source = nodes['picture'].outputs[0] if 'picture' in nodes else base.links[0].from_socket if base.links else None

    def emission(socket):
        e = nodes.new('ShaderNodeEmission')
        if socket:
            links.new(socket, e.inputs['Color'])
        else:
            e.inputs['Color'].default_value = base.default_value
        return e.outputs[0]
    half, join = nodes.new('ShaderNodeVectorMath'), nodes.new('ShaderNodeCombineXYZ')
    half.operation = 'MULTIPLY_ADD'
    half.inputs[1].default_value, half.inputs[2].default_value = (.5, .5, .5), (.5, .5, .5)
    links.new(nodes.new('ShaderNodeNewGeometry').outputs['True Normal'], half.inputs[0])
    links.new(nodes.new('ShaderNodeCameraData').outputs['View Distance'], join.inputs[0])
    links.new(nodes.new('ShaderNodeObjectInfo').outputs['Object Index'], join.inputs[1])
    white = nodes.new('ShaderNodeBsdfDiffuse')
    white.inputs['Color'].default_value = (1, 1, 1, 1)
    return dict(color=emission(source), normal=emission(half.outputs[0]), data=emission(join.outputs[0]), shade=white.outputs[0])


def _plain_cycles(scene):
    """One exact ray for each pixel: no soft edges, no noise, no graphics card needed."""
    scene.render.engine = 'CYCLES'
    c = scene.cycles
    c.device, c.samples, c.use_denoising, c.use_adaptive_sampling, c.max_bounces = 'CPU', 1, False, False, 0
    c.sample_clamp_direct = c.sample_clamp_indirect = 0
    c.pixel_filter_type, c.filter_width = 'BOX', .01
    scene.render.use_persistent_data, scene.render.film_transparent = True, False
    scene.view_settings.view_transform = 'Raw'
    scene.render.image_settings.file_format = 'OPEN_EXR'
    scene.render.image_settings.color_mode, scene.render.image_settings.color_depth = 'RGB', '32'


def _render_array(scene, file):
    scene.render.filepath = file
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(file)
    image.colorspace_settings.name = 'Non-Color'
    w, h = image.size
    values = np.empty(w * h * image.channels, np.float32)
    image.pixels.foreach_get(values)
    bpy.data.images.remove(image)
    Path(file).unlink()
    return values.reshape(h, w, -1)[::-1, :, :3]


def render_day(stage, job):
    scene, view = stage.scene, job['views']['day']
    sun = stage.add(bpy.data.objects.new('Sun', bpy.data.lights.new('Sun', 'SUN')), 'Sky')
    sun.data.energy, sun.data.angle = math.pi, 0
    sun.rotation_mode, sun.rotation_quaternion = 'QUATERNION', Vector(view['sun']).to_track_quat('Z', 'Y')
    add_camera(stage, 'day', view)
    show(stage, 'day')
    world = bpy.data.worlds.new('Nothing')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs[1].default_value = 0
    scene.world = world
    _plain_cycles(scene)
    used = [m for m in bpy.data.materials if m.node_tree and 'Principled BSDF' in m.node_tree.nodes]
    sockets = {m: _make_layers(m) for m in used}
    found = {}
    for layer in ('color', 'normal', 'data', 'shade'):
        for m in used:
            m.node_tree.links.new(sockets[m][layer], m.node_tree.nodes['Material Output'].inputs['Surface'])
        found[layer] = _render_array(scene, view['layers'] + f'.{layer}.exr')
    for m in used:
        m.node_tree.links.new(m.node_tree.nodes['Principled BSDF'].outputs[0], m.node_tree.nodes['Material Output'].inputs['Surface'])
    number = np.round(found['data'][..., 1]).astype(np.int32)
    np.savez(view['layers'], color=found['color'], normal=found['normal'] * 2 - 1, depth=found['data'][..., 0], number=number, kind=(number % 8).astype(np.uint8),
             shade=found['shade'][..., 0])
    scene.view_settings.view_transform, sun.data.energy = 'Standard', 4
    world.node_tree.nodes['Background'].inputs[0].default_value, world.node_tree.nodes['Background'].inputs[1].default_value = (.75, .85, 1, 1), .6


# ---------------------------------------------------------------- night

def _night_sky(stage):
    world = bpy.data.worlds.new('Night')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs[0].default_value = (.10, .16, .34, 1)
    nodes, links = world.node_tree.nodes, world.node_tree.links
    place, split, ramp = nodes.new('ShaderNodeTexCoord'), nodes.new('ShaderNodeSeparateXYZ'), nodes.new('ShaderNodeMapRange')
    for socket, value in zip(('From Min', 'From Max', 'To Min', 'To Max'), (0, .3, .0024, .0009)):        # a little lighter at the horizon
        ramp.inputs[socket].default_value = value
    links.new(place.outputs['Generated'], split.inputs[0])
    links.new(split.outputs[2], ramp.inputs['Value'])
    seen, pick = nodes.new('ShaderNodeLightPath'), nodes.new('ShaderNodeMix')    # the camera sees a darker sky than the one that lights the ground
    pick.data_type, pick.inputs[2].default_value = 'FLOAT', .0035
    links.new(seen.outputs['Is Camera Ray'], pick.inputs[0])
    links.new(ramp.outputs[0], pick.inputs[3])
    links.new(pick.outputs[0], nodes['Background'].inputs[1])
    stage.scene.world = world
    moon = stage.add(bpy.data.objects.new('Moon', bpy.data.lights.new('Moon', 'SUN')), 'Sky')
    moon.data.energy, moon.data.color, moon.rotation_euler = .006, (.55, .7, 1), (math.radians(50), 0, math.radians(200))      # far below any lamp


def _eevee(scene):
    scene.render.engine = 'BLENDER_EEVEE' if bpy.app.version >= (5, 0, 0) else 'BLENDER_EEVEE_NEXT'
    scene.eevee.taa_render_samples = 32
    scene.eevee.light_threshold = .0001                      # otherwise a mast 35 m high lights nothing


def _cycles(scene):
    scene.render.engine = 'CYCLES'
    c = scene.cycles
    c.device, c.samples, c.use_denoising, c.max_bounces = 'CPU', 64, True, 3
    c.pixel_filter_type, c.filter_width = 'BLACKMAN_HARRIS', 1.5


def _is_black(file):
    image = bpy.data.images.load(file)
    values = np.empty(image.size[0] * image.size[1] * image.channels, np.float32)
    image.pixels.foreach_get(values)
    bpy.data.images.remove(image)
    return values.reshape(-1, 4)[:, :3].max() < .004 if len(values) else True


def render_night(stage, job):
    scene, view = stage.scene, job['views']['night']
    _night_sky(stage)
    lamps = [ob for ob in bpy.data.objects if ob.type == 'LIGHT' and ob.data.type == 'SPOT']
    spots = [ob.data for ob in lamps]
    for ob in lamps:                                         # the fast renderer has room for about 2000 shadows
        ob.data.use_shadow = ob['candela'] >= (2200 if len(spots) > 400 else 0)
    for m in bpy.data.materials:
        if m.name.startswith('Lamp lens'):
            m.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = LENS_AT_NIGHT
        if m.node_tree and 'dim' in m.node_tree.nodes:
            m.node_tree.nodes['dim'].inputs['Value'].default_value, m.node_tree.nodes['dim'].inputs['Saturation'].default_value = .5, .9
    add_camera(stage, 'night', view)
    show(stage, 'night')
    scene.render.use_persistent_data = False
    scene.view_settings.view_transform, scene.view_settings.exposure = 'AgX', NIGHT_EXPOSURE
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode, scene.render.image_settings.color_depth = 'RGBA', '8'
    scene.render.filepath = view['picture']
    if job['engine'] != 'cycles':
        try:
            _eevee(scene)
            bpy.ops.render.render(write_still=True)
            if not _is_black(view['picture']):
                print('GO night with EEVEE')
                return
        except RuntimeError as error:
            print('EEVEE failed:', error)
    for light in spots:
        light.use_shadow = True
    _cycles(scene)
    bpy.ops.render.render(write_still=True)
    print('GO night with Cycles')


def main(job):
    arrays = dict(np.load(job['arrays']))
    stage = Stage()
    add_ground(stage, job, arrays)
    add_buildings(stage, job, arrays)
    add_filler(stage, job, arrays)
    add_lamps(stage, job)
    add_airfield(stage, job, arrays)
    if 'day' in job['views']:
        render_day(stage, job)
    if 'night' in job['views']:
        render_night(stage, job)
    if job.get('save'):
        bpy.ops.file.pack_all()
        bpy.ops.wm.save_as_mainfile(filepath=job['save'], compress=True)
        print('GO saved')


main(json.loads(Path(sys.argv[sys.argv.index('--') + 1]).read_text(encoding='utf-8')))
