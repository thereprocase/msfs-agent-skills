"""All fixtures of a catalog on one picture, without labels. Runs inside Blender: blender -b --factory-startup -P sheet.py -- JOB.json

JOB.json: {"catalog": [rows], "picture": "FILE.png"}. Beside the picture it writes a .json with the grid and the triangle count of each fixture.
"""
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True                               # the skill folder stays as it was installed
import fixtures as F  # noqa: E402

ROW = 1.16                  # height of a cell, its width is 1
BACK = (.62, .60, .56)


def put(kind, x, z, scene):
    """One fixture, seen a little from the side; lamps that shine down are seen from below. Returns its triangle count."""
    kelvin = 'red' if kind['kelvin'] == 'red' else float(kind['kelvin'])
    mesh, _ = F.fixture_mesh(kind, kelvin, float(kind['beams'].split(';')[0].split('/')[2]))
    low = Vector([min(v.co[a] for v in mesh.vertices) for a in range(3)])
    high = Vector([max(v.co[a] for v in mesh.vertices) for a in range(3)])
    lift = -22 if kind['family'] in ('ceiling', 'pole', 'mast') and kind['shape'] not in ('lantern', 'globe', 'bollard') else 12
    turn = Matrix.Rotation(math.radians(lift), 4, 'X') @ Matrix.Rotation(math.radians(205), 4, 'Z')
    corners = [turn @ Vector((a, b, c)) for a in (low.x, high.x) for b in (low.y, high.y) for c in (low.z, high.z)]
    size = max(max(c.x for c in corners) - min(c.x for c in corners), (max(c.z for c in corners) - min(c.z for c in corners)) * 1.25)
    ob = bpy.data.objects.new(kind['id'], mesh)
    ob.matrix_world = Matrix.Translation((x, 0, z + .09)) @ Matrix.Scale(.74 / size, 4) @ turn @ Matrix.Translation(-(low + high) / 2)
    scene.collection.objects.link(ob)
    mesh.calc_loop_triangles()
    return len(mesh.loop_triangles)


def lights(scene, across, down):
    middle = Vector(((across - 1) / 2, 0, -(down - 1) / 2 * ROW))
    for at, power in (((-.2, -.6, .5), 9), ((.55, -.5, .2), 3.5), ((0, -.6, -.7), 1.6)):
        lamp = bpy.data.objects.new('light', bpy.data.lights.new('light', 'AREA'))
        lamp.location = middle + Vector(at) * 10
        lamp.data.energy, lamp.data.size = power * 100, 4
        lamp.rotation_mode, lamp.rotation_quaternion = 'QUATERNION', (middle - lamp.location).to_track_quat('-Z', 'Y')
        scene.collection.objects.link(lamp)
    world = bpy.data.worlds.new('paper')
    world.use_nodes = True
    world.node_tree.nodes['Background'].inputs[0].default_value = (.9, .87, .8, 1)
    world.node_tree.nodes['Background'].inputs[1].default_value = .6
    scene.world = world


def main(job):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene, rows = bpy.context.scene, job['catalog']
    across = max(1, min(10, math.ceil(math.sqrt(len(rows) * 1.75))))
    down = math.ceil(len(rows) / across)
    counts = {kind['id']: put(kind, k % across, -(k // across) * ROW, scene) for k, kind in enumerate(rows)}
    for m in bpy.data.materials:
        if m.name.startswith('Lamp lens'):
            m.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = .75
    lights(scene, across, down)
    cam = bpy.data.objects.new('camera', bpy.data.cameras.new('camera'))
    cam.data.type, cam.data.ortho_scale = 'ORTHO', max(across, down * ROW)
    cam.location, cam.rotation_euler = ((across - 1) / 2, -10, -(down - 1) / 2 * ROW), (math.radians(90), 0, 0)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.engine, scene.cycles.samples, scene.cycles.use_denoising = 'CYCLES', 24, True
    scene.render.film_transparent = True
    scene.view_settings.view_transform = 'Standard'
    cell = 240
    scene.render.resolution_x, scene.render.resolution_y = across * cell, round(down * ROW * cell)
    scene.render.filepath = job['picture']
    scene.render.image_settings.file_format, scene.render.image_settings.color_mode = 'PNG', 'RGBA'
    bpy.ops.render.render(write_still=True)
    Path(job['picture']).with_suffix('.json').write_text(json.dumps(dict(across=across, down=down, cell=cell, row=round(ROW * cell), triangles=counts)))


main(json.loads(Path(sys.argv[sys.argv.index('--') + 1]).read_text(encoding='utf-8')))
