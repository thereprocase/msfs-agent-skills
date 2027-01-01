"""Lamps on buildings and poles: lamps-plan mounts every row of lamps/lamps.csv, lamps-sheet draws the fixture catalog.

A wall lamp goes onto the nearest wall, on its outside. A ceiling lamp goes up to the ceiling above it, a pole on a parking deck stands on the deck, and every
other pole on the ground. A lamp that fits nowhere is named in lamps/left-out.csv with the reason; nothing is dropped silently.

Doors and long walls without a known lamp get a likely one, in one style for each building. Those are guesses for the night look (how "assumed",
ids start with "likely-"), not findings.

Places are in meters east and north of each model's own origin, with north taken at that place: far from the equator north at the building and north at the
reference point of the airport are not the same direction.
"""
import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import shapely
import trimesh
from trimesh.triangles import closest_point

from .core import Frame, Workspace, WorkspaceError, read_json, write_json, write_rows

FIXTURES = Path(__file__).resolve().parents[2] / 'references' / 'fixtures.csv'
REACH = 3.5                 # a lamp farther from every wall than this is not moved onto one
MAST = 11.5                 # a pole higher than this carries mast heads
SAME_POLE = .8              # heads closer together than this share a pole
BIG_DOOR = 5.               # width of a door for vehicles or aircraft
DOOR_LIT = 9.               # a known lamp this close lights the door
FAMILY = {'wall': 'wall', 'flood': 'flood', 'ceiling': 'ceiling', 'pole': 'pole', 'mast': 'mast', 'obstruction': 'top'}
WORDS = {'gooseneck': 'W16', 'jelly': 'W11', 'bulkhead': 'W12', 'cylinder': 'W13', 'up/down': 'W13', 'triang': 'W15', 'uplight': 'W15', 'globe': 'P11',
         'lantern': 'P10', 'bollard': 'P12', 'vapor': 'C08', 'strip': 'C08', 'cobra': 'P08'}
LEFT_FIELDS = ('id', 'group', 'building', 'kind', 'reason')

# Fixtures for likely lamps. The first line that begins a word of "group/building" counts; lamps/styles.json can name a group or a building itself.
STYLE_KEYS = ('door', 'big_door', 'wall', 'high_wall')
STYLES = (
    (('terminal', 'concourse', 'pier', 'satellite'), ('W04 W14', 'W04', 'W04', 'W04')),
    (('old', 'historic', 'shed', 'barn'), ('W09 W11 W10', 'F07 W10', 'W09 W10', 'W10')),
    (('garage', 'parking', 'tower'), ('W12 W01', 'W03', 'W01 W12', 'W03')),
    (('fbo', 'office', 'admin', 'school'), ('W07 W13 W14', 'W05', 'W07 W01', 'W03')),
    (('cargo', 'freight', 'logistic'), ('W02 W12', 'W06 F03', 'W02 W03', 'W03')),
    (('guard', 'military', 'army', 'base'), ('W02 W01', 'F03 W06', 'W02 W03', 'W03')),
    (('',), ('W02 W07 W01', 'W06 W05 F02', 'W02 W07', 'W03')))
SKIP = ('canopy', 'tank', 'mast', 'radar', 'bridge', 'awning', 'shelter', 'solar')


class LeftOut(Exception):
    """This lamp cannot be placed; the text is the reason for left-out.csv."""


# ---------------------------------------------------------------- building models

def _part_color(mesh):
    """Linear color for each face, 0 to 1, as glTF keeps it."""
    visual, count = mesh.visual, len(mesh.faces)
    material = getattr(visual, 'material', None)
    if material is None:
        return (np.asarray(visual.face_colors)[:, :3] / 255.) ** 2.2
    factor = getattr(material, 'baseColorFactor', None)
    color = np.full(3, .6) if factor is None else np.array(factor[:3], float) / (255. if max(factor[:3]) > 1 else 1.)
    picture = getattr(material, 'baseColorTexture', None)
    if picture is not None:                                  # one mean color is enough for a plan and a distant view
        mean = (np.asarray(picture.convert('RGB').resize((8, 8))) / 255.).reshape(-1, 3).mean(0) ** 2.2
        color = mean * (1. if factor is None else color)
    return np.tile(color, (count, 1))


def _read_parts(file):
    """Parts of a GLB: (node and mesh name, material name, triangles as x, y, z, colors)."""
    try:
        scene = trimesh.load(file, force='scene')
    except (ValueError, OSError, KeyError) as error:
        raise WorkspaceError(f'{file} cannot be read as a model ({error})') from None
    for node in scene.graph.nodes_geometry:
        matrix, name = scene.graph[node]
        mesh = scene.geometry[name]
        if len(getattr(mesh, 'faces', ())):
            material = str(getattr(getattr(mesh.visual, 'material', None), 'name', ''))
            yield f'{node} {name}'.lower(), material.lower(), trimesh.transform_points(mesh.vertices, matrix)[mesh.faces], _part_color(mesh)


class Model:
    """One placed building as loose triangles: meters east, north, up from its origin, already turned to heading_true."""

    def __init__(self, group, place, folder, file, index=0):
        for key in ('file', 'lat', 'lon'):
            if key not in place:
                raise WorkspaceError(f'{folder / "placements.json"}: a building has no "{key}"')
        self.group, self.key = group, f"{group}/{Path(place['file']).stem}"
        self.lat, self.lon, self.grade = float(place['lat']), float(place['lon']), place.get('grade_m')
        self.frame = Frame(self.lat, self.lon)
        self.index, self.uid = index, (self.key, index)       # the same file may stand in several places
        names, materials, tri, color = zip(*_read_parts(file)) if file.is_file() else ((),) * 4
        if not tri:
            raise WorkspaceError(f'{file} is missing or has no faces')
        sizes = [len(t) for t in tri]
        h = math.radians(float(place.get('heading_true') or 0))
        raw = np.concatenate(tri)
        east, north = raw[..., 0], -raw[..., 2]              # glTF: x east, y up, z south
        self.tri = np.stack([east * math.cos(h) + north * math.sin(h), north * math.cos(h) - east * math.sin(h), raw[..., 1]], -1)
        self.color = np.concatenate(color)
        self.glass = np.repeat(['glass' in m for m in materials], sizes)
        self.door = np.repeat([bool(re.search(r'(?<!in)(?<!out)door', n)) for n in names], sizes)
        cross = np.cross(self.tri[:, 1] - self.tri[:, 0], self.tri[:, 2] - self.tri[:, 0])
        size = np.linalg.norm(cross, axis=1)
        good = size > 1e-6
        self.normal = cross[good] / size[good][:, None]
        self.tri, self.color, self.glass, self.door = self.tri[good], self.color[good], self.glass[good], self.door[good]
        self.low, self.high = self.tri.min((0, 1)), self.tri.max((0, 1))
        self.upright = np.abs(self.normal[:, 2]) < .3
        self._sections = {}

    def at(self, lat, lon):
        return np.array(self.frame.en(lat, lon))

    def near(self, q, margin=0.):
        return bool(np.all(q > self.low[:2] - margin) and np.all(q < self.high[:2] + margin))

    def levels(self, q):
        """Heights at which a vertical line through q cuts the model, lowest first."""
        a = self.tri[:, :, :2]
        d = np.roll(a, -1, 1) - a
        side = d[:, :, 0] * (q[1] - a[:, :, 1]) - d[:, :, 1] * (q[0] - a[:, :, 0])
        inside = (np.all(side >= -1e-9, 1) | np.all(side <= 1e-9, 1)) & (np.abs(self.normal[:, 2]) > .05)
        n, t = self.normal[inside], self.tri[inside, 0]
        return np.unique(np.round(t[:, 2] - ((q[0] - t[:, 0]) * n[:, 0] + (q[1] - t[:, 1]) * n[:, 1]) / n[:, 2], 3))

    def section(self, z):
        """The outline of everything at a height: line segments, (count, 2 ends, 2)."""
        z = round(float(z), 2) + .00137                      # never exactly at a vertex, so each cut triangle gives one segment
        if z not in self._sections:
            cut = self.tri[(self.tri[..., 2].min(1) < z) & (self.tri[..., 2].max(1) > z)]
            a, b = cut, np.roll(cut, -1, 1)
            crosses = (a[..., 2] - z) * (b[..., 2] - z) < 0
            a, b = a[crosses], b[crosses]
            points = a[:, :2] + (b - a)[:, :2] * ((z - a[:, 2]) / (b[:, 2] - a[:, 2]))[:, None]
            self._sections[z] = points.reshape(-1, 2, 2)
        return self._sections[z]

    def rays(self, start, directions, z):
        """Distance from start to the first wall in each level direction; infinite when nothing is in the way."""
        cut = self.section(z)
        if not len(cut):
            return np.full(len(directions), np.inf)
        a, edge = cut[:, 0] - start, cut[:, 1] - cut[:, 0]
        cross = directions[:, None, 0] * edge[None, :, 1] - directions[:, None, 1] * edge[None, :, 0]
        with np.errstate(divide='ignore', invalid='ignore'):
            far = (a[:, 0] * edge[:, 1] - a[:, 1] * edge[:, 0])[None] / cross
            along = (a[None, :, 0] * directions[:, None, 1] - a[None, :, 1] * directions[:, None, 0]) / cross
            hit = (np.abs(cross) > 1e-12) & (far > 1e-6) & (along >= 0) & (along <= 1)
        return np.where(hit, far, np.inf).min(1)

    def outside(self, point, normal):
        """+1 if `normal` points into the open there, -1 if its opposite does, 0 if the model does not tell (a free standing wall, a closed yard).

        Faces of a model may be wound either way, so the winding is no help. From the open side of a wall nearly every level ray away from it gets out.
        """
        base, score = math.atan2(normal[1], normal[0]), []
        for turn in (0., math.pi):
            angles = base + turn + np.radians(np.linspace(-75, 75, 13))
            fan = np.c_[np.cos(angles), np.sin(angles)]
            far = self.rays(np.asarray(point[:2]) + .4 * fan[6], fan, point[2])
            score.append((np.isinf(far).sum(), np.minimum(far, 60.).mean()))
        if abs(score[0][0] - score[1][0]) >= 3:
            return 1 if score[0][0] > score[1][0] else -1
        return 0

    def wall_span(self, point, out):
        """Lowest and highest place of the flat wall through a point, straight above and below it."""
        flat = (np.abs(self.normal[:, :2] @ out) > .95) & (np.abs((self.tri[:, 0, :2] - point[:2]) @ out) < .12)
        a = self.tri[flat]
        b = np.roll(a, -1, 1)
        along = np.array([-out[1], out[0]])
        s, t = (a[..., :2] - point[:2]) @ along, (b[..., :2] - point[:2]) @ along
        crosses = (np.minimum(s, t) <= .01) & (np.maximum(s, t) >= -.01) & (np.abs(t - s) > 1e-6)
        z = a[..., 2][crosses] + (b[..., 2] - a[..., 2])[crosses] * np.clip(-s[crosses] / (t - s)[crosses], 0, 1)
        return (float(z.min()), float(z.max())) if len(z) else (float(point[2]), float(point[2]))

    def part_at(self, point):
        """'door', 'glass' or '' for the face at a point."""
        up = np.flatnonzero(self.upright)
        far = np.linalg.norm(closest_point(self.tri[up], np.repeat(np.asarray(point, float)[None], len(up), 0)) - point, axis=1)
        touching = up[far < .15]
        return 'door' if self.door[touching].any() else 'glass' if self.glass[touching].any() else ''


def load_models(ws):
    models = []
    for file in sorted(ws.path('buildings').glob('*/placements.json')):
        placed = read_json(file)
        if not isinstance(placed, list):
            raise WorkspaceError(f'{file} is not a list of buildings')
        for index, place in enumerate(placed):
            if not isinstance(place, dict) or 'file' not in place:
                raise WorkspaceError(f'{file}: a building has no "file"')
            models.append(Model(file.parent.name, place, file.parent, ws.inside('buildings', file.parent.name, place['file']), index))
    return models


def footprint(model, frame):
    """Outline of a placed building seen from above, in u, v of the drawing frame."""
    flat = model.tri[:, :, :2]
    a, b = flat[:, 1] - flat[:, 0], flat[:, 2] - flat[:, 0]
    seen = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) > .002     # walls are lines from above
    shape = shapely.union_all(shapely.polygons(flat[seen]), grid_size=.01)
    return shapely.transform(shape, lambda points: np.array([frame.uv(*model.frame.latlon(e, n)) for e, n in points]))


# ---------------------------------------------------------------- walls

def compass(out):
    return math.degrees(math.atan2(out[0], out[1])) % 360


def toward(heading):
    return np.array([math.sin(math.radians(heading)), math.cos(math.radians(heading))])


def _planes(model, place, heading):
    """Closest upright faces to a place, one for each plane: (distance, point, normal)."""
    up = np.flatnonzero(model.upright)
    if not len(up):
        return
    near = closest_point(model.tri[up], np.repeat(place[None], len(up), 0))
    far = np.linalg.norm(near - place, axis=1)
    normal = model.normal[up][:, :2]
    normal = normal / np.linalg.norm(normal, axis=1)[:, None]
    score = far + (0 if heading is None else 1 - np.abs(normal @ toward(heading)))
    seen = set()
    for i in np.argsort(score, kind='stable'):
        if not far[i] <= REACH:
            continue
        line = normal[i] * (1 if (normal[i][0], normal[i][1]) > (0, 0) else -1)
        plane = (*np.round(line, 1), round(float(line @ near[i][:2]) * 2))
        if plane not in seen:
            seen.add(plane)
            yield float(far[i]), near[i], normal[i]
        if len(seen) == 8:
            return


def nearest_wall(model, q, height, heading=None):
    """The wall for a lamp: (score, distance, point on its outer face, outward direction, how far it came down), or None.

    Walls whose outside looks where the lamp shines win over nearer ones that look the other way, as between the front and the back of a narrow building.
    """
    box = model.tri[model.upright]
    close = np.all((box[..., :2].min(1) < q + REACH) & (box[..., :2].max(1) > q - REACH), 1)
    if not close.any():
        return None
    level = min(height, float(box[close][..., 2].max()) - .1)    # drawings may put it above the roof of our simpler model
    best = None
    for far, point, normal in _planes(model, np.append(q, level), heading):
        side = model.outside(point, normal)
        if side == 0:
            hint = toward(heading) if heading is not None else point[:2] - (model.low + model.high)[:2] / 2
            side = 1 if normal @ hint >= 0 else -1
        out = normal * side
        score = far + (0 if heading is None else 1 - float(out @ toward(heading)))
        if best is None or score < best[0]:
            best = (score, far, point, out)
    if best is None:
        return None
    score, far, point, out = best
    # From the inner face of a thick wall to its outer one.
    back = float(model.rays(point[:2] + out * .45, -out[None], point[2])[0])
    point = np.array([*(point[:2] + out * max(0., .45 - back) if back < .45 else point[:2]), point[2]])
    low, top = model.wall_span(point, out)
    if point[2] > top - .3:
        point[2] = max(top - .4, (low + top) / 2)
    return score, float(np.hypot(*(point[:2] - q))), point, out, max(0., height - point[2])


def outside_walls(model):
    """Straight outside walls seen from above: two ends and the outward direction. Low parts and short walls are left out."""
    flat = model.tri[:, :, :2]
    a, b = flat[:, 1] - flat[:, 0], flat[:, 2] - flat[:, 0]
    area = np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / 2
    pieces = shapely.polygons(flat[(area > .01) & (model.tri[:, :, 2].max(1) > 2.5)])
    shape = shapely.union_all(pieces, grid_size=.01).buffer(.3, join_style='mitre').buffer(-.3, join_style='mitre').simplify(.5)
    for part in getattr(shape, 'geoms', [shape]):
        if part.is_empty or part.area < 25:
            continue
        ring = np.array(shapely.geometry.polygon.orient(part, 1).exterior.coords)
        for p, q in zip(ring[:-1], ring[1:]):
            length = float(np.hypot(*(q - p)))
            if length > 6:
                yield p, q, np.array([q[1] - p[1], p[0] - q[0]]) / length


def doors(model):
    """Outside doors: middle of the top edge, width, outward direction. Touching parts are one door, so the leaves of a sliding door count together."""
    tri = model.tri[model.door]
    if not len(tri):
        return
    low, high = tri.min(1) - .08, tri.max(1) + .08
    group = np.arange(len(tri))
    for i in range(len(tri)):                                # join boxes that touch
        touch = np.all((low <= high[i]) & (high >= low[i]), 1)
        group[np.isin(group, group[touch])] = group[touch].min()
    for number in np.unique(group):
        v = tri[group == number].reshape(-1, 3)
        flat = v[:, :2] - v[:, :2].mean(0)
        along = np.linalg.svd(flat, full_matrices=False)[2][0]
        reach = flat @ along
        width, tall = float(np.ptp(reach)), float(np.ptp(v[:, 2]))
        if width < .5 or tall < 1.5:
            continue
        out = np.array([-along[1], along[0]])
        middle = v[:, :2].mean(0) + along * (reach.min() + reach.max()) / 2
        side = model.outside((*middle, v[:, 2].min() + tall / 2), out)
        if side:                                             # a door with no way out on either side is inside the building
            yield np.array([*middle, v[:, 2].max()]), width, out * side


# ---------------------------------------------------------------- catalog and light values

def load_catalog(ws=None):
    rows = ws.rows('lamps', 'catalog.csv') if ws else []
    if not rows:
        import csv
        with open(FIXTURES, encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
    return {r['id']: r for r in rows}


def number(row, key, low=-1e9, high=1e9):
    """A number of a row, or None when the cell is empty. Text that is not a number is a reason to leave the lamp out, not to guess."""
    text = str(row.get(key) or '').strip()
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not low <= value <= high:
        raise LeftOut(f'{key} "{text}" is not a usable number')
    return value


def add_note(lamp, text):
    lamp['note'] = '; '.join(x for x in (lamp.get('note'), text) if x)


def solid_angle(cone):
    return 2 * math.pi * (1 - math.cos(math.radians(min(cone, 360)) / 2))


def beams_of(kind):
    """Cones of a catalog fixture: (share of the lumens or None, fixed candela or None, cone, tilt below horizontal)."""
    out = []
    for beam in kind['beams'].split(';'):
        share, cone, tilt = beam.split('/')
        fixed = float(share[:-2]) if share.endswith('cd') else None
        out.append((None if fixed else float(share), fixed, float(cone), float(tilt)))
    return out


def mounting(kind):
    """Usual mounting height in meters, the middle of the catalog's range."""
    try:
        values = [float(x) for x in kind['mounting_m'].split('-')]
        return sum(values) / len(values)
    except (ValueError, KeyError):
        return 3.5


def pick_fixture(row, catalog, height):
    """The fixture a row names, or the catalog fixture of the right mounting that is closest in light output and color."""
    text = (row.get('fixture') or '').strip()
    if text.upper() in catalog:
        return text.upper()
    family = FAMILY[row['kind']]
    if family == 'top':
        return 'R02' if re.search('twin|double', ' '.join(map(str, row.values())).lower()) else 'R01'
    for word, key in WORDS.items():
        if word in text.lower() and key in catalog and catalog[key]['family'] == family:
            return key
    if family == 'pole' and (height or 0) > MAST:
        family = 'mast'
    red = (row.get('kelvin') or '').strip().lower() == 'red'
    kelvin = 4000. if red else number(row, 'kelvin', 500, 30000) or 4000.
    lumens = number(row, 'lumens', 0)
    if not lumens and row.get('candela') and row.get('cone'):
        lumens = number(row, 'candela', 0) * solid_angle(number(row, 'cone', 1, 360))

    def miss(key):
        kind = catalog[key]
        light = abs(math.log(lumens / float(kind['lumens']))) if lumens else .5 * abs(math.log(3000 / float(kind['lumens'])))
        return light + abs(kelvin - float(kind['kelvin'])) / 1200
    return min((k for k, v in catalog.items() if v['family'] == family and v['kelvin'] != 'red'), key=miss)


def light_of(row, key, catalog):
    """Fixture, candela, cone, kelvin and tilt. What the row says wins over the catalog. `more` holds the other beams of a fixture with two."""
    kind = catalog[key]
    own_lumens = number(row, 'lumens', 0)
    lumens = own_lumens or float(kind['lumens'])
    candela, cone = number(row, 'candela', 0), number(row, 'cone', 1, 360)
    kelvin = (row.get('kelvin') or '').strip().lower() or kind['kelvin']
    kelvin = 'red' if kelvin == 'red' or row['kind'] == 'obstruction' else number(dict(kelvin=kelvin), 'kelvin', 500, 30000)
    beams, first, first_cone = [], beams_of(kind)[0][0], cone or beams_of(kind)[0][2]
    for share, fixed, width, tilt in beams_of(kind):
        width = cone or width
        if candela:                                          # the same lumens in a wider beam give fewer candela
            light = candela * (share / first * solid_angle(first_cone) / solid_angle(width) if share and first else 1.)
        elif own_lumens:
            light = own_lumens * (share or 1.) / solid_angle(width)
        else:
            light = fixed or lumens * share / solid_angle(width)
        beams.append([round(light, 1), width, tilt])
    own = number(row, 'tilt', -90, 90)
    lamp = dict(fixture=key, candela=beams[0][0], cone=beams[0][1], kelvin=kelvin, heading=0., tilt=beams[0][2] if own is None else own, how=row.get('how') or '')
    return dict(lamp, more=beams[1:]) if beams[1:] else lamp


# ---------------------------------------------------------------- mounting the known lamps

def building_name(row):
    return re.sub(r'\.glb$', '', (row.get('building') or '').strip(), flags=re.I)


class Plan:
    """Collects lamps on models and on poles, and everything that has to be told about them."""

    def __init__(self, models, catalog, frame):
        self.models, self.catalog, self.frame = models, catalog, frame
        self.attached, self.heads, self.left, self.notes = [], [], [], Counter()
        self.swaps = []                                      # sentences about rows that did not get what they name
        self.taken = defaultdict(list)                       # model uid -> places that have a lamp

    def attach(self, model, lamp, mount, at, **more):
        self.attached.append(dict(lamp, model=model.key, placement=model.index, mount=mount, at=[round(float(x), 3) for x in at], **more))
        self.taken[model.uid].append(np.array(at, float))

    def mount(self, row, number_in_file):
        name = (row.get('id') or '').strip() or f'row-{number_in_file}'
        try:
            kind = (row.get('kind') or '').strip().lower()
            if kind not in FAMILY:
                raise LeftOut(f'kind "{kind}" is not one of {", ".join(FAMILY)}')
            row = dict(row, kind=kind, on_top=not str(row.get('height_m') or '').strip())
            lat, lon = number(row, 'lat', -90, 90), number(row, 'lon', -360, 360)
            if lat is None or lon is None:
                raise LeftOut('no place')
            height = number(row, 'height_m', 0, 500)
            key = pick_fixture(row, self.catalog, height)
            if height is None:
                height = mounting(self.catalog[key])
                self.notes['height from the catalog'] += 1
            lamp = dict(id=name, **light_of(row, key, self.catalog))
            swaps = []
            asked = (row.get('fixture') or '').strip()
            if asked and asked.upper() not in self.catalog:
                swaps.append(f'{asked} is not in the catalog, used {key}')
            heading = number(row, 'heading', -360, 720)
            lamp['heading'] = None if heading is None else heading % 360
            count = len(self.attached)
            MOUNT[kind](self, row, lamp, lat, lon, height)
            if len(self.attached) > count:                   # attach() keeps a copy, so the note goes there
                lamp = self.attached[-1]
                swaps += self.other_building(row, lamp['model'])
            for text in swaps:
                add_note(lamp, text)
                self.swaps.append(f'{name}: {text}')
        except LeftOut as reason:
            self.left.append(dict(id=name, group=row.get('group', ''), building=row.get('building', ''), kind=row.get('kind', ''), reason=str(reason)))

    def other_building(self, row, used):
        """What to say when the lamp is not on the building that its row names."""
        asked, used = building_name(row), used.split('/', 1)[1]
        if not asked or asked == used:
            return []
        there = any(m.key.split('/', 1)[1] == asked for m in self.models)
        return [f'building {asked} has no place for it, used {used}' if there else f'no building {asked}, used {used}']

    def choices(self, row, lat, lon, margin):
        """Models near a place, in two rounds: the building the row names, then the others."""
        near = [(m, m.at(lat, lon)) for m in self.models]
        near = [(m, q) for m, q in near if m.near(q, margin)]
        name = building_name(row)
        named = [(m, q) for m, q in near if name and m.key.split('/', 1)[1] == name]
        return [x for x in (named, [p for p in near if p not in named] if named else near) if x]

    def to_pole(self, lamp, lat, lon, height):
        lamp['heading'] = round(lamp['heading'] or 0., 1)
        self.heads.append((lat, lon, height, lamp))


def _mount_wall(plan, row, lamp, lat, lon, height):
    if row['kind'] == 'flood' and not (row.get('building') or '').strip():
        plan.to_pole(lamp, lat, lon, height)
        return
    for choices in plan.choices(row, lat, lon, REACH):
        found = [(w, m) for m, q in choices if (w := nearest_wall(m, q, height, lamp['heading']))]
        if not found:
            continue
        (_, moved, point, out, down), model = min(found, key=lambda x: x[0][0])
        if moved > REACH:
            continue
        given = lamp['heading']
        if given is None or toward(given) @ out < .26:       # closer than 15 degrees to its own wall, or into it
            lamp['heading'] = compass(out)
            if given is not None:
                lamp['heading_given'] = round(given, 1)
                plan.notes['turned away from its wall'] += 1
        if down > .05:
            lamp['lowered'] = round(down, 2)
            plan.notes['lowered to the top of the wall'] += 1
        lamp['heading'] = round(lamp['heading'], 1) % 360
        plan.attach(model, lamp, 'wall', point, out=[round(float(x), 4) for x in out], moved=round(moved, 2))
        return
    raise LeftOut(f'no wall within {REACH} m')


def _mount_ceiling(plan, row, lamp, lat, lon, height):
    lamp['heading'] = round(lamp['heading'] or 0., 1)
    rounds = plan.choices(row, lat, lon, REACH)
    for choices in rounds:
        found = []
        for m, q in choices:
            levels = m.levels(q)
            free = np.diff(np.r_[0., levels])                # a ceiling has room below it; the upper side of the same slab has not
            found += [(abs(z - height), m, q, z) for z, room in zip(levels, free) if room > 1.5 and height - 1 < z < height + 2.5]
        if found:
            _, m, q, z = min(found, key=lambda x: x[0])
            plan.attach(m, lamp, 'ceiling', (*q, z))
            return
    for choices in rounds:
        found = [(w, m) for m, q in choices if (w := nearest_wall(m, q, height))]
        if found:
            (_, moved, point, out, _), m = min(found, key=lambda x: x[0][0])
            plan.notes['hung beside a wall, the canopy is missing in the model'] += 1
            plan.attach(m, lamp, 'ceiling', (*(point[:2] + out * .5), height), moved=round(moved, 2), note='no canopy in the model')
            return
    raise LeftOut('no ceiling above and no wall near')


def _mount_pole(plan, row, lamp, lat, lon, height):
    for m in plan.models:
        q = m.at(lat, lon)
        if not m.near(q):
            continue
        levels = m.levels(q)
        if len(levels) and levels.max() > height:
            raise LeftOut(f'stands inside {m.key}')
        deck = [z for z in levels if 1.5 < z < height - 1]
        if deck:
            lamp['heading'] = round(lamp['heading'] or 0., 1)
            plan.attach(m, lamp, 'deck', (*q, height), base=round(float(max(deck)), 3))
            return
    plan.to_pole(lamp, lat, lon, height)


def _mount_top(plan, row, lamp, lat, lon, height):
    lamp['heading'] = round(lamp['heading'] or 0., 1)
    pole, height = height, 1e4 if row.get('on_top') else height          # without a height it belongs on the roof, not on the nearest floor
    for choices in plan.choices(row, lat, lon, REACH):
        found = []
        for m, q in choices:
            levels = m.levels(q)
            if len(levels):
                z = float(levels[np.abs(levels - height).argmin()])
                found.append((abs(z - height), m, (*q, z), 0.))
                continue
            place = np.array([*q, min(height, m.high[2])])
            near = closest_point(m.tri, np.repeat(place[None], len(m.tri), 0))
            far = np.hypot(*(near - place)[:, :2].T)
            best = np.lexsort((-near[:, 2], np.round(far, 1)))[0]
            if far[best] <= REACH:
                found.append((abs(near[best][2] - height) + far[best], m, near[best], float(far[best])))
        if found:
            _, m, at, moved = min(found, key=lambda x: x[0])
            plan.attach(m, lamp, 'top', at, moved=round(moved, 2))
            return
    if (row.get('building') or '').strip():
        raise LeftOut('no model below')
    plan.to_pole(lamp, lat, lon, pole)


MOUNT = {'wall': _mount_wall, 'flood': _mount_wall, 'ceiling': _mount_ceiling, 'pole': _mount_pole, 'mast': _mount_pole, 'obstruction': _mount_top}


def gather_poles(heads, frame):
    """Heads close together share a pole at the middle of their places."""
    groups = []
    for lat, lon, height, lamp in heads:
        p = np.array(frame.en(lat, lon))
        for group in groups:
            if np.hypot(*(np.mean(group['at'], 0) - p)) < SAME_POLE:
                break
        else:
            group = dict(at=[], heads=[], height=[])
            groups.append(group)
        group['at'].append(p), group['heads'].append(lamp), group['height'].append(height)
    poles = []
    for group in groups:
        lat, lon = frame.latlon(*np.mean(group['at'], 0))
        top = max(group['height'])
        heads = [lamp if h > top - .1 else dict(lamp, height=round(h, 2)) for lamp, h in zip(group['heads'], group['height'])]
        poles.append(dict(lat=round(lat, 9), lon=round(lon, 9), height=round(top, 2), heads=heads))
    return poles


# ---------------------------------------------------------------- likely lamps

def words_of(key):
    return re.findall(r'[^\W\d_]+', key.lower())

def check_fixtures(names, catalog, where):
    wrong = [n for n in names if catalog.get(n, {}).get('family') not in ('wall', 'flood')]
    if wrong or not names:
        raise WorkspaceError(f'{where}: {", ".join(wrong) or "nothing"} is not a wall or flood fixture of the catalog')


def load_styles(ws, catalog):
    """lamps/styles.json: {"GROUP" or "GROUP/building" or "default": {"door": ["W02"], "big_door": [..], "wall": [..], "high_wall": [..]}, "skip": ["canopy"]}"""
    file = ws.path('lamps', 'styles.json')
    styles = read_json(file) if file.is_file() else {}
    if not isinstance(styles, dict):
        raise WorkspaceError(f'{file}: needs an object of groups')
    for name, style in styles.items():
        if name != 'skip':
            for key, fixtures in style.items() if isinstance(style, dict) else [('', None)]:
                if key not in STYLE_KEYS or not isinstance(fixtures, list):
                    raise WorkspaceError(f'{file}: "{name}" needs lists named {", ".join(STYLE_KEYS)}')
                check_fixtures(fixtures, catalog, f'{file}: "{name}"')
    return styles


def style_of(model, styles):
    """One fixture for each use. The choice hangs on the name, so it is the same in every run."""
    words = next(values for names, values in STYLES if any(w.startswith(names) for w in [*words_of(model.key), '']))
    style = {k: v.split() for k, v in zip(STYLE_KEYS, words)}
    for name in ('default', model.group, model.key):
        style.update(styles.get(name, {}))
    pick = int(hashlib.sha256(model.key.encode()).hexdigest(), 16)
    return {k: v[pick % len(v)] for k, v in style.items()}


class Likely:
    """Adds assumed lamps to a plan. Known lamps always win."""

    def __init__(self, plan, styles):
        self.plan, self.styles, self.counts = plan, styles, Counter()
        self.skip = [w.lower() for w in styles.get('skip', SKIP)]

    def models(self):
        return [m for m in self.plan.models if m.high[2] > 2.6 and not any(w.endswith((s, s + 's')) for w in words_of(m.key) for s in self.skip)]

    def free(self, model, place, apart):
        return all(np.linalg.norm(a[:2] - place[:2]) >= apart for a in self.plan.taken[model.uid])

    def covered(self, model, point, out):
        """Is the place against or inside another building?"""
        for other in self.plan.models:
            if other is not model:
                lat, lon = model.frame.latlon(*(point[:2] + out * .6))
                q = other.at(lat, lon)
                # Heights count from the ground of each model; compare them above sea level when both are known.
                step = other.grade - model.grade if None not in (other.grade, model.grade) else 0.
                if other.near(q) and len(z := other.levels(q)) and z.max() + step > point[2]:
                    return True
        return False

    @staticmethod
    def wall_behind(model, place, out, height):
        """The wall under the eaves: outlines from above follow the roof, which may hang 4 m over."""
        back = float(model.rays(place + out * .5, -out[None], height)[0])
        return nearest_wall(model, place + out * (.6 - back), height, compass(out)) if back < 5 else None

    def put(self, model, place, out, height, fixture, what, tilt=None):
        """Put one lamp on the wall behind a place. Returns False when there is no good wall there."""
        wall = self.wall_behind(model, place, out, height)
        if not wall:
            return False
        _, moved, point, direction, _ = wall
        if moved > 1 or abs(point[2] - height) > .6 or direction @ out < .7 or self.covered(model, point, direction):
            return False
        row = dict(kind='wall', how='assumed', tilt=tilt)
        name = f'likely-{what}-{model.key.replace("/", "-")}{f"-at{model.index}" if model.index else ""}-{self.counts[what, model.uid] + 1}'
        lamp = dict(id=name, **light_of(row, fixture, self.plan.catalog))
        lamp['heading'] = round(compass(direction), 1) % 360
        self.plan.attach(model, lamp, 'wall', point, out=[round(float(x), 4) for x in direction])
        self.counts[what, model.uid] += 1
        return True

    def over_doors(self):
        for model in self.models():
            style = style_of(model, self.styles)
            for top, width, out in doors(model):
                big = width >= BIG_DOOR
                if not self.free(model, top, DOOR_LIT if not big else max(DOOR_LIT, width / 2)):
                    continue
                low, high = model.wall_span(np.array([*top[:2], top[2] - .1]), out)
                height = min(top[2] + (.9 if big else .45), model.high[2] - .4)
                # A door up to the roof leaves no wall above it, so the lamp goes beside it.
                side = np.array([-out[1], out[0]]) * (width / 2 + .6)
                for place, z in ((top[:2], height), (top[:2] + side, min(3.2, high - .5)), (top[:2] - side, min(3.2, high - .5))):
                    if z >= 2 and self.put(model, place, out, z, style['big_door' if big else 'door'], 'door'):
                        break

    def along_rows(self, rows):
        for model in self.plan.models:
            for row in rows:
                if any(model.key.startswith(b) for b in row['buildings']):
                    for p, q, out in outside_walls(model):
                        if row.get('facing') is None or out @ toward(row['facing']) >= math.cos(math.radians(row.get('within', 72))):
                            self._row(model, row, p, q, out)

    def _row(self, model, row, p, q, out):
        length, every = float(np.hypot(*(q - p))), float(row['every'])
        if length < every * .6:
            return
        count = max(1, round(length / every))
        for k in range(count):
            place = p + (q - p) * (k + .5) / count
            roof = model.levels(place - out * .8)
            top = float(roof.max()) if len(roof) else float(model.high[2])
            height = top - .9 if row.get('height') is None else float(row['height'])
            if 2 <= height <= top - .5 and all(np.linalg.norm(a - [*place, height]) >= min(every * .45, 4) for a in self.plan.taken[model.uid]):
                self.put(model, place, out, height, row['fixtures'][k % len(row['fixtures'])], 'row', row.get('tilt'))

    def on_dark_walls(self, every):
        for model in self.models():
            style = style_of(model, self.styles)
            for p, q, out in outside_walls(model):
                length = float(np.hypot(*(q - p)))
                count = max(1, round(length / every))
                for k in range(count):
                    self._light_stretch(model, p + (q - p) * (k + .5) / count, (q - p) / count, out, every, style)

    def _light_stretch(self, model, middle, stretch, out, every, style):
        """One lamp for a piece of wall: in its middle, or as near to it as there is wall and not a door or a window."""
        for shift in (0., .12, -.12, .24, -.24):
            place = middle + stretch * shift
            if not self.free(model, place, every * .55):
                return
            roof = model.levels(place - out * .6)
            top = float(roof.max()) if len(roof) else float(model.high[2])
            high = top > 7.5 and np.hypot(*stretch) > 9
            for step in (0., .9, -.9, 1.8):                  # between two bands of windows
                height = min(6.5 if high else 3.4, top - .6) + step
                if not 2 <= height <= top - .4:
                    continue
                wall = self.wall_behind(model, place, out, height)
                if wall and not model.part_at(wall[2]) and self.put(model, place, out, height, style['high_wall' if high else 'wall'], 'wall'):
                    return


def load_line_rows(ws, name, catalog):
    """Rows along chosen walls: [{"buildings": ["terminal/main"], "facing": 90, "within": 72, "height": 3.3, "every": 7, "fixtures": ["W09", "W04"], "tilt": 35}]

    Without "height" the row runs under the roof edge. Without "facing" it goes around the building.
    """
    file = Path(name) if name else ws.path('lamps', 'rows.json')
    if not file.is_file():
        if name:
            raise WorkspaceError(f'{file} is missing')
        return []
    rows = read_json(file)
    for row in rows if isinstance(rows, list) else [None]:
        if not isinstance(row, dict) or not isinstance(row.get('buildings'), list) or not isinstance(row.get('fixtures'), list) or not float(row.get('every') or 0) >= 1:
            raise WorkspaceError(f'{file}: each row needs "buildings" (list), "fixtures" (list) and "every" (1 m or more)')
        check_fixtures(row['fixtures'], catalog, file)
    return rows


# ---------------------------------------------------------------- commands

def make_plan(models, rows, catalog, frame, styles=None, line_rows=(), every=18., likely=True):
    plan = Plan(models, catalog, frame)
    for count, row in enumerate(rows, 1):
        plan.mount(row, count)
    extra = Likely(plan, styles or {})
    extra.along_rows(line_rows)
    if likely:
        extra.over_doors()
        extra.on_dark_walls(every)
    return plan, gather_poles(plan.heads, frame), Counter({w: sum(n for (what, _), n in extra.counts.items() if what == w) for w in ('door', 'row', 'wall')})


def _report(plan, poles, likely, rows):
    lamps = [*plan.attached, *(h for p in poles for h in p['heads'])]
    print(f'{len(rows)} lamps in lamps.csv: {len(plan.attached) - sum(likely.values())} on buildings, {len(plan.heads)} on {len(poles)} poles, {len(plan.left)} left out')
    print('mounted:', ', '.join(f'{k} {n}' for k, n in sorted(Counter(a['mount'] for a in plan.attached).items())) or 'none on buildings')
    moved = sorted(a['moved'] for a in plan.attached if 'moved' in a)
    if moved:
        print(f'moved to the wall: middle {np.median(moved):.2f} m, nine of ten under {np.percentile(moved, 90):.2f} m, largest {moved[-1]:.2f} m')
        far = [a for a in plan.attached if a.get('moved', 0) > 2]
        if far:
            print('  more than 2 m, look at these:', ', '.join(a['id'] for a in far[:12]) + (' ...' if len(far) > 12 else ''))
    lowered = max((a.get('lowered', 0) for a in plan.attached), default=0)
    for note, count in sorted(plan.notes.items()):
        print(f'{note}: {count}' + (f' (largest {lowered:.1f} m)' if note.startswith('lowered') else ''))
    for sentence in plan.swaps:
        print(sentence)
    print(f'likely lamps (assumed): {likely["door"]} at doors, {likely["row"]} in rows, {likely["wall"]} on dark walls')
    print('fixtures:', ', '.join(f'{k} {n}' for k, n in sorted(Counter(x['fixture'] for x in lamps).items())) or 'none')
    double = [k for k, n in Counter((r.get('id') or '').strip() for r in rows).items() if k and n > 1]
    if double:
        print('ids used more than once:', ', '.join(double[:12]))
    for reason, count in Counter(x['reason'] for x in plan.left).most_common():
        print(f'left out: {count} x {reason}')


def add_plan(p):
    p.add_argument('--every', type=float, default=18., metavar='METERS', help='wall length for one likely lamp (default 18)')
    p.add_argument('--no-likely', action='store_true', help='only the lamps of lamps.csv, and the rows')
    p.add_argument('--rows', metavar='FILE.json', help='rows of lamps along chosen walls (default: lamps/rows.json if it is there)')


def run_plan(args):
    ws = Workspace(args.ws)
    if not args.every >= 3:
        raise WorkspaceError('--every must be 3 m or more')
    catalog = load_catalog(ws)
    styles, line_rows = load_styles(ws, catalog), load_line_rows(ws, args.rows, catalog)
    rows, models = ws.rows('lamps', 'lamps.csv'), load_models(ws)
    if not rows and not models:
        raise WorkspaceError('there is no lamps/lamps.csv and no building in buildings/, so there is nothing to plan')
    plan, poles, likely = make_plan(models, rows, catalog, ws.frame, styles, line_rows, args.every, not args.no_likely)
    write_json(ws.path('lamps', 'plan.json'), dict(attached=plan.attached, poles=poles))
    write_rows(ws.path('lamps', 'left-out.csv'), plan.left, LEFT_FIELDS)
    _report(plan, poles, likely, rows)
    print(f'wrote {ws.path("lamps", "plan.json")} and left-out.csv')


def add_sheet(p):
    from blender.launch import add_option
    add_option(p)
    p.add_argument('--font', metavar='FILE', help='font for the labels')


def run_sheet(args):
    from blender.launch import run
    from .pictures import label_sheet                        # pictures needs the models of this file, so not at the top
    ws = Workspace(args.ws)
    catalog, raw, target = load_catalog(ws), ws.out('scene/sheet-raw.png'), ws.out('lamps-sheet.png')
    job = raw.with_suffix('.job.json')
    write_json(job, dict(catalog=list(catalog.values()), picture=str(raw)))
    run('sheet.py', [job], args.blender, log=raw.with_suffix('.log'))
    label_sheet(raw, json.loads(raw.with_suffix('.json').read_text(encoding='utf-8')), catalog, target, args.font)
    print(f'wrote {target}: {len(catalog)} fixtures')


COMMANDS = {
    'lamps-plan': ('mount the lamps of lamps.csv on buildings and poles, and add likely ones', add_plan, run_plan),
    'lamps-sheet': ('draw all fixtures of the catalog on one labeled picture', add_sheet, run_sheet),
}
