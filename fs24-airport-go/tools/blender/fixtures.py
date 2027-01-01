"""Bodies of the catalog fixtures, and the materials and spots of a lamp. Runs inside Blender.

Each shape is a small function in SHAPES. It adds boxes, prisms and cones of 6 to 10 sides (16 to 124 triangles) and returns the place where the light starts.
Axes of a fixture: the wall or the arm is at y 0 and +y points away from it, z is up, x runs along the wall. Ceiling lamps hang from z 0, pole lamps start at
the pole top, bollards and lanterns stand on z 0.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

COLORS = {2100: (1, .36, .05), 3000: (1, .62, .32), 3500: (1, .70, .43), 4000: (1, .78, .55), 5000: (1, .89, .79), 5700: (1, .95, .91)}
RED = (1, .02, .01)
MAST = 11.5


def color_of(kelvin):
    if kelvin == 'red':
        return 'red', RED
    key = min(COLORS, key=lambda k: abs(k - float(kelvin)))
    return str(key), COLORS[key]


def material(name, color, glow=0., rough=.5, metal=0.):
    found = bpy.data.materials.get(name)
    if found:
        return found
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    s = m.node_tree.nodes['Principled BSDF']
    s.inputs['Base Color'].default_value = (*color, 1)
    s.inputs['Roughness'].default_value, s.inputs['Metallic'].default_value = rough, metal
    if glow:
        s.inputs['Emission Color'].default_value, s.inputs['Emission Strength'].default_value = (*color, 1), glow
    return m


class Parts:
    """Collects boxes, tubes and prisms into one mesh, with one slot for each material."""

    def __init__(self, dark=None, lens=None):
        self.bm, self.slots, self.dark, self.lens = bmesh.new(), [], dark, lens

    def _slot(self, mat):
        if mat not in self.slots:
            self.slots.append(mat)
        return self.slots.index(mat)

    def _add(self, geometry, matrix, mat):
        bmesh.ops.transform(self.bm, matrix=matrix, verts=geometry['verts'])
        index = self._slot(mat)
        for face in {f for v in geometry['verts'] for f in v.link_faces}:
            face.material_index = index

    def box(self, size, center, mat, turn=Matrix.Identity(4)):
        self._add(bmesh.ops.create_cube(self.bm, size=1), turn @ Matrix.Translation(center) @ Matrix.Diagonal((*size, 1)), mat)

    def tube(self, low, high, r1, r2, mat, sides=8, turn=Matrix.Identity(4)):
        g = bmesh.ops.create_cone(self.bm, cap_ends=True, segments=sides, radius1=r1, radius2=r2, depth=high - low)
        self._add(g, turn @ Matrix.Translation((0, 0, (low + high) / 2)), mat)

    def loft(self, first, second, mat, turn=Matrix.Identity(4)):
        """A closed body between two outlines with the same number of corners."""
        a, b = [self.bm.verts.new(p) for p in first], [self.bm.verts.new(p) for p in second]
        n = len(a)
        faces = [self.bm.faces.new(a), self.bm.faces.new(b[::-1])] + [self.bm.faces.new((a[k], b[k], b[(k + 1) % n], a[(k + 1) % n])) for k in range(n)]
        for f in faces:
            f.material_index = self._slot(mat)
        bmesh.ops.transform(self.bm, matrix=turn, verts=a + b)
        bmesh.ops.recalc_face_normals(self.bm, faces=faces)

    def prism(self, profile, width, mat, turn=Matrix.Identity(4)):
        """A y, z outline drawn out over the width."""
        self.loft([(-width / 2, y, z) for y, z in profile], [(width / 2, y, z) for y, z in profile], mat, turn)

    def mesh(self, name):
        mesh = bpy.data.meshes.new(name)
        self.bm.to_mesh(mesh)
        self.bm.free()
        for mat in self.slots:
            mesh.materials.append(mat)
        return mesh


# ---------------------------------------------------------------- wall lamps

def wedge(p, w, d, h, tilt):
    p.prism([(0, -h / 2), (d * .55, -h / 2), (d, h * .1), (d * .8, h / 2), (0, h / 2)], w, p.dark)
    p.prism([(d * .12, -h / 2 - .008), (d * .52, -h / 2 - .008), (d * .52, -h / 2 + .01), (d * .12, -h / 2 + .01)], w * .84, p.lens)
    return 0, d * .6, -h / 2 - .08


def slab(p, w, d, h, tilt):
    p.box((w * .3, d * .5, h), (0, d * .25, 0), p.dark)
    turn = Matrix.Translation((0, d * .45, h * .2)) @ Matrix.Rotation(math.radians(12), 4, 'X')
    p.box((w, d, .07), (0, d * .3, 0), p.dark, turn)
    p.box((w * .86, d * .7, .012), (0, d * .32, -.04), p.lens, turn)
    return turn @ Vector((0, d * .35, -.12))


def curve(p, w, d, h, tilt):
    p.prism([(0, -h / 2), (d * .5, -h / 2), (d * .85, -h * .25), (d, h * .1), (d * .85, h * .4), (d * .5, h / 2), (0, h / 2)], w, p.dark)
    p.prism([(d * .5, -h / 2 - .006), (d * .86, -h * .26), (d * .84, -h * .22), (d * .48, -h / 2 + .01)], w * .88, p.lens)
    return 0, d * .8, -h / 2 - .06


def refractor(p, w, d, h, tilt):
    p.box((w, d * .42, h), (0, d * .21, 0), p.dark)
    p.prism([(d * .42, -h * .42), (d * .85, -h * .36), (d, -h * .05), (d * .72, h * .2), (d * .42, h * .24)], w * .9, p.lens)
    return 0, d + .08, -h * .15


def jar(p, w, d, h, tilt):
    turn = Matrix.Translation((0, d * .55, 0))
    p.box((w * .8, .03, w * .8), (0, .015, h * .3), p.dark)
    p.tube(h * .2, h / 2, w * .5, w * .4, p.dark, 8, turn)
    p.box((.03, d * .5, .03), (0, d * .25, h * .35), p.dark)
    p.tube(-h / 2, h * .2, w * .3, w * .46, p.lens, 8, turn)
    return 0, d * .55, -h / 2 - .08


def bulkhead(p, w, d, h, tilt):
    p.box((w, d * .45, h), (0, d * .22, 0), p.dark)
    p.box((w * .82, d * .55, h * .72), (0, d * .68, 0), p.lens)
    return 0, d + .06, 0


def cylinder(p, w, d, h, tilt):
    turn = Matrix.Translation((0, d * .62, 0))
    p.box((w * .6, d * .4, w * .6), (0, d * .2, 0), p.dark)
    p.tube(-h / 2, h / 2, w / 2, w / 2, p.dark, 10, turn)
    for z in (-h / 2 - .004, h / 2 + .004):
        p.tube(z - .004, z + .004, w * .4, w * .4, p.lens, 10, turn)
    return 0, d * .62, 0


def halfround(p, w, d, h, tilt):
    outline = [(-w / 2, 0), (w / 2, 0), (w * .38, d * .72), (0, d), (-w * .38, d * .72)]

    def ring(k, z):
        return [(x * k, max(y * k, .004), z) for x, y in outline]
    p.loft(ring(1, -h / 2), ring(.8, h / 2), p.dark)
    p.loft(ring(.82, -h / 2 - .01), ring(.82, -h / 2), p.lens)
    return 0, d * .6, -h / 2 - .08


def uplight(p, w, d, h, tilt):
    outline = [(-w / 2, 0), (w / 2, 0), (0, d)]

    def ring(k, z):
        return [(x * k, max(y * k, .004), z) for x, y in outline]
    p.loft(ring(1, -h / 2), ring(1, h / 2), p.dark)
    p.loft(ring(.82, h / 2), ring(.82, h / 2 + .01), p.lens)
    return 0, d * .6, h / 2 + .08


def gooseneck(p, w, d, h, tilt):
    for a, b in (((0, 0, h * .2), (0, d * .35, h * .75)), ((0, d * .35, h * .75), (0, d * .7, h * .55))):
        a, b = Vector(a), Vector(b)
        p.tube(0, (b - a).length, .014, .014, p.dark, 6, Matrix.Translation(a) @ (b - a).to_track_quat('Z', 'Y').to_matrix().to_4x4())
    shade = Matrix.Translation((0, d * .72, h * .3))
    p.tube(0, h * .55, w / 2, w * .12, p.dark, 10, shade)
    p.tube(-.006, .004, w * .42, w * .42, p.lens, 10, shade)
    return 0, d * .72, h * .3 - .08


def linear(p, w, d, h, tilt):
    p.box((w, d, h), (0, d / 2, 0), p.dark)
    p.box((w * .96, d * .7, .01), (0, d / 2, -h / 2 - .004), p.lens)
    return 0, d * .6, -h / 2 - .08


# ---------------------------------------------------------------- floods: the head turns with the tilt

def _flood(p, w, thick, tall, tilt, foot=.06):
    p.box((foot, .12, .1), (0, .06, 0), p.dark)
    turn = Matrix.Translation((0, .12, 0)) @ Matrix.Rotation(math.radians(-min(tilt, 88)), 4, 'X')
    p.box((w, thick, tall), (0, thick / 2, 0), p.dark, turn)
    p.box((w * .86, .012, tall * .8), (0, thick + .004, 0), p.lens, turn)
    return turn


def knuckle(p, w, d, h, tilt):
    return _flood(p, w, d, h, tilt) @ Vector((0, d + .1, 0))


def yoke(p, w, d, h, tilt):
    turn = _flood(p, w, min(d, h), max(d, h), tilt)
    for x in (-w / 2 - .015, w / 2 + .015):
        p.box((.02, .16, .05), (x, .08, 0), p.dark)
    return turn @ Vector((0, min(d, h) + .1, 0))


def hood(p, w, d, h, tilt):
    turn = _flood(p, w, d, h, tilt)
    p.box((w, .22, .012), (0, d + .11, h / 2), p.dark, turn)
    return turn @ Vector((0, d + .1, 0))


def slabflood(p, w, d, h, tilt):
    return _flood(p, w, min(d, h), max(d, h), tilt, .12) @ Vector((0, min(d, h) + .1, 0))


# ---------------------------------------------------------------- ceilings

def round_(p, w, d, h, tilt):
    p.tube(-h, .01, w / 2, w / 2, p.dark, 10)
    p.tube(-h - .008, -h + .004, w * .42, w * .42, p.lens, 10)
    return 0, 0, -h - .08


def square(p, w, d, h, tilt):
    p.box((w, d, h), (0, 0, -h / 2 + .005), p.dark)
    p.box((w * .9, d * .84, .012), (0, 0, -h - .002), p.lens)
    return 0, 0, -h - .08


# ---------------------------------------------------------------- poles and tops

def shoebox(p, w, d, h, tilt):
    p.box((.07, .18, .07), (0, .09, 0), p.dark)
    p.box((w, d, h), (0, .18 + d / 2, 0), p.dark)
    p.box((w * .8, d * .7, .012), (0, .18 + d / 2, -h / 2 - .003), p.lens)
    return 0, .18 + d * .55, -h * .6 - .08


def cobra(p, w, d, h, tilt):
    steel, body = material('Lamp housing, gray', (.36, .36, .36), metal=.4), Matrix.Translation((0, 1.5, 0))
    p.tube(0, 1.5, .03, .03, steel, 6, Matrix.Rotation(math.radians(-90), 4, 'X'))
    p.prism([(0, -.03), (d * .3, -h * .6), (d * .9, -h * .5), (d, 0), (d * .6, h * .45), (0, .05)], w, steel, body)
    p.box((w * .7, d * .5, .012), (0, d * .6, -h * .58), p.lens, body)
    return 0, 1.5 + d * .55, -h * .6 - .08


def lantern(p, w, d, h, tilt):
    p.tube(0, h * .12, .06, w * .3, p.dark, 8)
    p.tube(h * .12, h * .65, w * .26, w * .42, p.lens, 8)
    p.tube(h * .65, h, w * .55, w * .08, p.dark, 8)
    return 0, 0, h * .4


def globe(p, w, d, h, tilt):
    p.tube(0, h * .15, .07, .1, p.dark, 8)
    p.tube(h * .15, h * .5, w * .28, w * .5, p.lens, 10)
    p.tube(h * .5, h, w * .5, w * .2, p.lens, 10)
    return 0, 0, h * .5


def bollard(p, w, d, h, tilt):
    p.tube(0, h * .8, w / 2, w / 2, p.dark, 8)
    p.tube(h * .8, h * .9, w * .4, w * .4, p.lens, 8)
    p.tube(h * .9, h, w / 2, w / 2, p.dark, 8)
    return 0, 0, h * .85


def _beacon(p, h, x):
    turn = Matrix.Translation((x, 0, 0))
    p.tube(0, h * .4, .05, .06, p.dark, 8, turn)
    p.tube(h * .4, h, .065, .04, p.lens, 8, turn)


def dome(p, w, d, h, tilt):
    _beacon(p, h, 0)
    return 0, 0, h * .75


def twin(p, w, d, h, tilt):
    p.box((w, .05, .05), (0, 0, .025), p.dark)
    _beacon(p, h, -w / 2 + .07)
    _beacon(p, h, w / 2 - .07)
    return 0, 0, h * .75


SHAPES = dict(wedge=wedge, slab=slab, curve=curve, refractor=refractor, jar=jar, bulkhead=bulkhead, cylinder=cylinder, halfround=halfround, uplight=uplight,
              gooseneck=gooseneck, linear=linear, knuckle=knuckle, yoke=yoke, hood=hood, box=knuckle, slabflood=slabflood, round=round_, square=square,
              strip=square, shoebox=shoebox, cube=shoebox, cobra=cobra, lantern=lantern, globe=globe, bollard=bollard, dome=dome, twin=twin)
TURNING = ('knuckle', 'yoke', 'hood', 'box', 'slabflood')    # only these look different at another tilt


def fixture_mesh(kind, kelvin, tilt, cache={}):
    """Mesh of a catalog fixture and the place of its light. Lamps of the same look share one mesh."""
    shape = kind['shape'] if kind['shape'] in SHAPES else 'wedge'
    lens, color = color_of(kelvin)
    key = (kind['id'], lens, round(tilt) if shape in TURNING else None)
    if key not in cache:
        old = kind.get('era') == 'old'
        body = material('Lamp housing, gray', (.36, .36, .36), metal=.4) if old else material('Lamp housing', (.045, .045, .05), rough=.45, metal=.6)
        parts = Parts(body, material(f'Lamp lens {lens}', color, glow=8))
        where = SHAPES[shape](parts, float(kind['width_m']), float(kind['depth_m']), float(kind['height_m']), tilt)
        cache[key] = parts.mesh('fixture ' + ' '.join(str(k) for k in key if k is not None)), Vector(where)
    return cache[key]


def pole_mesh(low, high, foot, cache={}):
    """A steel pole from low to high, with a concrete base when it stands on the ground."""
    key = (round(low, 1), round(high, 1), foot)
    if key not in cache:
        steel, stone = material('Lamp pole', (.16, .16, .17), rough=.4, metal=.7), material('Lamp pole base', (.42, .41, .39), rough=.9)
        parts, tall, mast = Parts(), high - low > 3, high - low > MAST
        if foot:
            parts.tube(low - .4, low + (.45 if tall else .05), .3 if tall else .17, .3 if tall else .17, stone, 10)
        parts.tube(low, high + .1, .2 if mast else .085, .1 if mast else .055, steel, 8)
        cache[key] = parts.mesh(f'pole {key[1] - key[0]:.1f} m')
    return cache[key]


def spot(name, candela, cone, kelvin):
    """A Blender spot with the brightness of a lamp. Blender wants watts of a light that shines all around: candela * 4 pi / 683."""
    data = bpy.data.lights.new(name, 'SPOT')
    data.color, data.spot_size, data.spot_blend = color_of(kelvin)[1], math.radians(min(cone, 180)), .35
    data.energy, data.shadow_soft_size = candela * 4 * math.pi / 683, .12
    ob = bpy.data.objects.new(name, data)
    ob['candela'], ob['cone'], ob['kelvin'] = candela, cone, str(kelvin)
    return ob
