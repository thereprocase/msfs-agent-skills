import contextlib
import csv
import io
import json
import math
import sys
import tempfile
import types
import unittest
from pathlib import Path

import numpy as np
import trimesh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from fs24go import lamps  # noqa: E402
from fs24go.core import Frame, Workspace, WorkspaceError, write_json, write_rows  # noqa: E402

COLUMNS = 'id,group,building,kind,fixture,lat,lon,height_m,heading,tilt,cone,lumens,candela,kelvin,how,confidence,evidence,note'.split(',')


def box(scene, name, size, center, color=(.55, .55, .52), material='wall'):
    """A box of a building in plain words: size and center as east, north, up at heading 0. The file gets glTF axes."""
    mesh = trimesh.creation.box((size[0], size[2], size[1]))
    mesh.apply_translation((center[0], center[2], -center[1]))
    mesh.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(name=material, baseColorFactor=(*color, 1.)))
    scene.add_geometry(mesh, node_name=name, geom_name=name + ' mesh')


def hangar():
    """40 m wide, 30 m deep, 12 m high. A 20 m door and a small one look south, a strip of glass looks east, a hut on the roof stands in the north west."""
    s = trimesh.Scene()
    box(s, 'body', (40, 30, 12), (0, 0, 6))
    box(s, 'door-1 left', (10, .2, 8), (-5, -15.05, 4), (.2, .3, .45))
    box(s, 'door-1 right', (10, .2, 8), (5, -15.05, 4), (.2, .3, .45))
    box(s, 'door-2', (1, .1, 2.1), (16, -15.05, 1.05), (.5, .1, .1))
    box(s, 'window', (.1, 12, 1.5), (20.05, 0, 6), (.3, .5, .6), 'glass blue')
    box(s, 'hut', (6, 5, 3), (-14, 10, 13.5), (.4, .4, .4))
    return s


def shed():
    """An open hall of thin walls, 20 x 12 x 5 m, with the south side missing: inside and outside are not told by the winding."""
    s = trimesh.Scene()
    box(s, 'north', (20, .2, 5), (0, 5.9, 2.5))
    box(s, 'west', (.2, 12, 5), (-9.9, 0, 2.5))
    box(s, 'east', (.2, 12, 5), (9.9, 0, 2.5))
    box(s, 'roof', (20.6, 12.6, .3), (0, 0, 5.15), (.5, .2, .15))
    return s


def deck():
    """Parking deck: a slab 4 m up on posts."""
    s = trimesh.Scene()
    box(s, 'slab', (50, 30, .4), (0, 0, 4))
    for x in (-24, 0, 24):
        for y in (-14, 14):
            box(s, f'post {x} {y}', (.5, .5, 3.8), (x, y, 1.9))
    return s


BUILDINGS = (('hangars', 'big', hangar, (0, 0), 0), ('hangars', 'turned', hangar, (150, 0), 30), ('old', 'hall', shed, (0, 120), 0), ('parking', 'deck-a', deck, (150, 120), 90))


def make_airport(root, lat=50.0, lon=8.0, buildings=BUILDINGS, rows=(), **airport):
    """A small airport. Returns the workspace and a function that gives lat, lon of meters in a building's own axes."""
    root, frame = Path(root), Frame(lat, lon, airport.get('up', 0.))
    write_json(root / 'airport.json', dict(ident='XTST', name='Test Field', lat=lat, lon=lon, **airport))
    placed = {}
    for group, name, make, at, heading in buildings:
        folder = root / 'buildings' / group
        folder.mkdir(parents=True, exist_ok=True)
        make().export(folder / f'{name}.glb')
        la, lo = frame.latlon(*at)
        placed.setdefault(group, []).append(dict(file=f'{name}.glb', lat=la, lon=lo, heading_true=heading, grade_m=100.))
    for group, places in placed.items():
        write_json(root / 'buildings' / group / 'placements.json', places)
    if rows:
        write_rows(root / 'lamps' / 'lamps.csv', rows, COLUMNS)
    return Workspace(root)


def spot(building, east, north, buildings=BUILDINGS, lat=50.0, lon=8.0):
    """lat, lon of a place given in the axes of a building before it was turned, by plain trigonometry and not by the code under test."""
    _, _, _, at, heading = next(b for b in buildings if b[1] == building)
    a = math.radians(heading)
    home = Frame(*Frame(lat, lon).latlon(*at))
    la, lo = home.latlon(east * math.cos(a) + north * math.sin(a), north * math.cos(a) - east * math.sin(a))
    return dict(lat=repr(la), lon=repr(lo))


def quiet(run, **args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        run(types.SimpleNamespace(**args))
    return out.getvalue()


class Airport(unittest.TestCase):
    where = dict(lat=50.0, lon=8.0)

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def plan(self, *rows, **options):
        buildings = options.pop('buildings', BUILDINGS)
        ws = make_airport(self.folder.name, buildings=buildings, rows=[{**dict(how='seen'), **r} for r in rows], **self.where)
        args = {**dict(ws=self.folder.name, every=18., no_likely=True, rows=None), **options}
        self.told = quiet(lamps.run_plan, **args)
        with open(ws.path('lamps', 'left-out.csv'), encoding='utf-8') as f:
            self.left = list(csv.DictReader(f))
        return json.loads(ws.path('lamps', 'plan.json').read_text(encoding='utf-8'))

    def near(self, place, expected, allowed=.03):
        self.assertLess(np.abs(np.subtract(place, expected)).max(), allowed, (place, expected))

    def spot(self, building, east, north):
        return spot(building, east, north, **self.where)


class Mounting(Airport):
    def test_wall_lamp_sits_on_the_outside(self):
        for north, heading in ((-14., 180), (-16., 180), (-14., ''), (-16., '')):        # measured a little inside or outside, with and without a heading
            a = self.plan(dict(id='a', building='big', kind='wall', height_m=10, heading=heading, **self.spot('big', -2, north)))['attached'][0]
            self.near(a['at'], (-2, -15, 10))
            self.assertEqual((a['out'], a['heading'], a['mount'], a['model']), ([0, -1], 180, 'wall', 'hangars/big'))

    def test_wall_with_two_faces(self):
        """A lamp noted inside of a thin wall must come out on the other face, or the wall hides it."""
        a = self.plan(dict(id='a', building='hall', kind='wall', height_m=3, **self.spot('hall', 2, 5.5)))['attached'][0]
        self.near(a['at'], (2, 6, 3))
        self.assertEqual(a['out'], [0, 1])

    def test_lamp_does_not_shine_into_its_wall(self):
        a = self.plan(dict(id='a', building='big', kind='wall', height_m=10, heading=0, **self.spot('big', -2, -15.2)))['attached'][0]
        self.assertEqual((a['out'], a['heading'], a['heading_given']), ([0, -1], 180, 0))
        self.assertIn('turned away from its wall: 1', self.told)

    def test_oblique_heading_is_kept(self):
        a = self.plan(dict(id='a', building='big', kind='flood', height_m=10, heading=225, **self.spot('big', -2, -15)))['attached'][0]
        self.assertEqual((a['out'], a['heading']), ([0, -1], 225))

    def test_heading_decides_between_front_and_back(self):
        """In the corner two walls are as near; the lamp belongs on the one it shines from."""
        for heading, out in ((180, [0, -1]), (90, [1, 0])):
            a = self.plan(dict(id='a', building='big', kind='wall', height_m=10, heading=heading, **self.spot('big', 19.5, -14.5)))['attached'][0]
            self.near(a['out'], out)

    def test_turned_building(self):
        """The east window wall of a building turned 30 degrees clockwise looks to 120. A mirrored model or a turn the wrong way puts it elsewhere."""
        a = self.plan(dict(id='a', building='turned', kind='wall', height_m=9, heading=120, **self.spot('turned', 20.3, 5)))['attached'][0]
        t = math.radians(30)
        self.near(a['at'], (20 * math.cos(t) + 5 * math.sin(t), 5 * math.cos(t) - 20 * math.sin(t), 9))
        self.near(a['out'], (math.sin(math.radians(120)), math.cos(math.radians(120))), .001)
        self.assertLess(a['moved'], .35)

    def test_model_is_not_mirrored(self):
        """The hut stands in the north west of the roof and nowhere else."""
        self.plan()
        model = next(m for m in lamps.load_models(Workspace(self.folder.name)) if m.key == 'hangars/big')
        tops = {(e, n): model.levels(np.array([e, n])).max() for e in (-14, 14) for n in (-10, 10)}
        self.assertEqual(tops, {(-14, -10): 12, (-14, 10): 15, (14, -10): 12, (14, 10): 12})

    def test_above_the_roof(self):
        a = self.plan(dict(id='a', building='big', kind='flood', height_m=19, heading=180, **self.spot('big', 8, -15)))['attached'][0]
        self.near(a['at'], (8, -15, 11.6))
        self.assertAlmostEqual(a['lowered'], 7.4)

    def test_ceiling_deck_and_top(self):
        found = self.plan(dict(id='c', building='deck-a', kind='ceiling', height_m=3, **self.spot('deck-a', 5, 3)),
                          dict(id='p', building='deck-a', kind='pole', height_m=10, **self.spot('deck-a', -9, 3)),
                          dict(id='t', building='big', kind='obstruction', height_m=30, **self.spot('big', -14, 10)))['attached']
        by = {a['id']: a for a in found}
        self.near(by['c']['at'], (3, -5, 3.8))                         # turned 90 degrees: its east is south
        self.assertEqual((by['c']['mount'], by['c']['tilt']), ('ceiling', 90))
        self.near(by['p']['at'], (3, 9, 10))
        self.assertEqual((by['p']['mount'], by['p']['base']), ('deck', 4.2))
        self.near(by['t']['at'], (-14, 10, 15))
        self.assertEqual((by['t']['kelvin'], by['t']['candela'], by['t']['fixture']), ('red', 32, 'R01'))


class Values(Airport):
    def test_own_numbers_win(self):
        a = self.plan(dict(id='a', building='big', kind='wall', fixture='W02', height_m=10, heading=180, tilt=20, cone=33, candela=1234, kelvin=2700,
                           **self.spot('big', -2, -15)))['attached'][0]
        self.assertEqual([a[k] for k in ('fixture', 'candela', 'cone', 'tilt', 'kelvin', 'how')], ['W02', 1234, 33, 20, 2700, 'seen'])

    def test_candela_from_own_cone(self):
        a = self.plan(dict(id='a', building='big', kind='wall', fixture='W02', height_m=10, cone=60, lumens=1000, **self.spot('big', -2, -15)))['attached'][0]
        self.assertAlmostEqual(a['candela'], 1000 / (2 * math.pi * (1 - math.cos(math.radians(30)))), delta=.1)

    def test_two_beams(self):
        a = self.plan(dict(id='a', building='big', kind='wall', fixture='W13', height_m=10, candela=500, **self.spot('big', -2, -15)))['attached'][0]
        self.assertEqual((a['candela'], a['tilt'], a['more']), (500, 90, [[500, 45, -90]]))

    def test_nearest_fixture(self):
        found = self.plan(dict(id='a', building='big', kind='wall', height_m=10, lumens=12000, kelvin=2100, **self.spot('big', -2, -15)),
                          dict(id='b', kind='mast', height_m=25, lumens=42000, kelvin=5700, **self.spot('big', 0, -60)))
        self.assertEqual((found['attached'][0]['fixture'], found['poles'][0]['heads'][0]['fixture']), ('W10', 'M01'))


class NothingLost(Airport):
    def test_every_row_is_somewhere(self):
        place = self.spot('big', -2, -15)
        rows = [dict(id='ok', building='big', kind='wall', height_m=10, **place), dict(id='far', building='big', kind='wall', height_m=3, **self.spot('big', 0, -60)),
                dict(id='odd', kind='candle', height_m=3, **place), dict(id='text', building='big', kind='wall', height_m='ten', **place),
                dict(id='nowhere', kind='pole', height_m=8), dict(id='indoors', kind='pole', height_m=8, **self.spot('big', 0, 0)),
                dict(building='big', kind='ceiling', height_m=3, **self.spot('big', 0, -40)), dict(id='nan', kind='pole', height_m='nan', **place),
                dict(id='p1', kind='pole', height_m=8, heading=10, **self.spot('big', 0, -50)), dict(id='p2', kind='pole', height_m=8, heading=190, **self.spot('big', .3, -50))]
        found = self.plan(*rows)
        kept = [a['id'] for a in found['attached']] + [h['id'] for p in found['poles'] for h in p['heads']]
        self.assertEqual(sorted(kept), ['ok', 'p1', 'p2'])
        self.assertEqual(len(found['poles']), 1)
        self.assertEqual({r['id'] for r in self.left}, {'far', 'odd', 'text', 'nowhere', 'indoors', 'row-7', 'nan'})
        self.assertTrue(all(r['reason'] for r in self.left))
        self.assertIn('7 left out', self.told)

    def test_missing_height_and_wrong_building_name(self):
        a = self.plan(dict(id='a', building='renamed', kind='wall', **self.spot('big', -16, -15)))['attached'][0]
        self.assertEqual(a['model'], 'hangars/big')
        self.assertGreater(a['at'][2], 2)
        self.assertIn('height from the catalog: 1', self.told)
        self.assertIn('a: no building renamed, used big', self.told)
        self.assertEqual(a['note'], 'no building renamed, used big')

    def test_every_swap_is_told(self):
        place = self.spot('big', -16, -15)
        found = self.plan(dict(id='L1', building='big.glb', kind='wall', fixture='w02', height_m=3, **place), dict(id='L2', building='big', kind='wall', fixture='W99', height_m=5, **place),
                          dict(id='L3', building='hall', kind='wall', fixture='gooseneck', height_m=7, **place), dict(id='L4', kind='pole', fixture='P99', height_m=8, **self.spot('big', 0, -50)),
                          dict(id='L5', building='big', kind='wall', fixture='W99', height_m=3, **self.spot('big', 0, -60)))
        lamps_by = {x['id']: x for x in [*found['attached'], *(h for p in found['poles'] for h in p['heads'])]}
        self.assertNotIn('note', lamps_by['L1'])
        self.assertEqual(lamps_by['L2']['note'], f'W99 is not in the catalog, used {lamps_by["L2"]["fixture"]}')
        self.assertEqual(lamps_by['L3']['note'], 'gooseneck is not in the catalog, used W16; building hall has no place for it, used big')
        self.assertIn('P99', lamps_by['L4']['note'])
        for name in ('L2', 'L4'):
            self.assertIn(f'{name}: {lamps_by[name]["note"]}', self.told)
        self.assertEqual(self.told.count('is not in the catalog'), 3)           # L1 is there, L5 was left out with its own reason

    def test_note_of_the_tool_stays(self):
        a = self.plan(dict(id='c', building='hall', kind='ceiling', fixture='X1', height_m=3, **self.spot('big', 0, -16)))['attached'][0]
        self.assertTrue(a['note'].startswith('no canopy in the model; X1 is not in the catalog'), a['note'])


class LikelyLamps(Airport):
    def test_doors_and_dark_walls(self):
        found = self.plan(no_likely=False)['attached']
        self.assertTrue(found)
        for a in found:
            self.assertTrue(a['id'].startswith('likely-'))
            self.assertEqual(a['how'], 'assumed')
            out = np.array(a['out'])
            self.assertGreater(lamps.toward(a['heading']) @ out, .99)
        big = [a for a in found if a['model'] == 'hangars/big']
        over = [a for a in big if a['id'].startswith('likely-door')]
        self.near(sorted(a['at'][0] for a in over), (0, 16), .1)            # two leaves are one door; the small door has its own lamp
        self.assertTrue(all(a['out'] == [0, -1] for a in over))
        self.assertEqual({tuple(a['out']) for a in big}, {(0, -1), (0, 1), (1, 0), (-1, 0)})
        self.assertEqual(len({a['id'] for a in found}), len(found))

    def test_outside_of_the_open_hall(self):
        for a in (a for a in self.plan(no_likely=False)['attached'] if a['model'] == 'old/hall'):
            e, n, _ = a['at']
            self.assertTrue(abs(e) > 9.95 or n > 5.95, a['at'])

    def test_known_lamp_wins(self):
        known = dict(id='k', building='big', kind='wall', height_m=3, heading=180, **self.spot('big', 16, -15))
        found = self.plan(known, no_likely=False)['attached']
        self.assertFalse([a for a in found if a['id'] != 'k' and a['model'] == 'hangars/big' and np.hypot(a['at'][0] - 16, a['at'][1] + 15) < 8])

    def test_styles_and_rows(self):
        folder = Path(self.folder.name) / 'lamps'
        write_json(folder / 'styles.json', {'hangars': {'door': ['W11'], 'big_door': ['F06']}, 'skip': ['hall', 'deck']})
        write_json(folder / 'line.json', [dict(buildings=['hangars/turned'], facing=210, within=20, height=9.5, every=8, fixtures=['W09', 'W04'], tilt=50)])
        found = self.plan(no_likely=False, rows=str(folder / 'line.json'))['attached']
        row = [a for a in found if a['id'].startswith('likely-row')]
        self.assertEqual([a['fixture'] for a in row], ['W09', 'W04', 'W09', 'W04', 'W09'])
        self.assertTrue(all(a['heading'] == 210 and a['tilt'] == 50 and a['at'][2] == 9.5 for a in row))
        self.assertEqual({a['fixture'] for a in found if a['model'] == 'hangars/big' and 'door' in a['id']}, {'W11', 'F06'})
        self.assertFalse([a for a in found if a['model'].split('/')[0] in ('old', 'parking')])
        write_json(folder / 'styles.json', {'hangars': {'door': ['C01']}})
        with self.assertRaisesRegex(WorkspaceError, 'C01'):
            self.plan(no_likely=False)


class FarNorth(Mounting):
    """The same checks at 78 degrees north."""
    where = dict(lat=78.25, lon=15.5)

    def test_heading_is_from_north_at_the_building(self):
        """4 km east of the reference point north has turned by 0.17 degrees, which moves a place 20 m from the origin of a model by 6 cm."""
        buildings = (('hangars', 'big', hangar, (4000, 0), 0),)
        home = Frame(*Frame(**self.where).latlon(4000, 0))
        lat, lon = home.latlon(20.2, 10)
        a = self.plan(dict(id='a', building='big', kind='wall', height_m=9, lat=repr(lat), lon=repr(lon)), buildings=buildings)['attached'][0]
        self.near(a['at'], (20, 10, 9), .002)


class DateLine(Mounting):
    """The same checks with 180 degrees running through the airport."""
    where = dict(lat=-16.69, lon=179.9995)

    def test_poles_on_both_sides(self):
        frame = Frame(**self.where)
        edge = frame.en(-16.69, 180)[0]
        a, b = frame.latlon(edge - .2, -70), frame.latlon(edge + .2, -70)
        self.assertLess(a[1] * b[1], 0)
        poles = self.plan(*(dict(id=i, kind='pole', height_m=8, lat=repr(p[0]), lon=repr(p[1])) for i, p in (('a', a), ('b', b))))['poles']
        self.assertEqual(len(poles), 1)
        self.near(frame.en(poles[0]['lat'], poles[0]['lon']), (edge, -70), .01)


if __name__ == '__main__':
    unittest.main()
