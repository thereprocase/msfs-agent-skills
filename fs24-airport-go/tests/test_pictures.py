import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import shapely
from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'tools'), str(Path(__file__).resolve().parent)]
from blender import beam, launch  # noqa: E402
from fs24go import filler, ground as G, lamps, pictures as P  # noqa: E402
from fs24go.core import Frame, Workspace, WorkspaceError, write_json, write_rows  # noqa: E402
from test_lamps import hangar, make_airport, quiet, spot  # noqa: E402

PLACES = {'middle': (50.0, 8.0), 'far north': (78.25, 15.5), '180 degrees': (-16.69, 179.9995)}
BIG, FAR = (('hangars', 'big', hangar, (-150, 0), 30),), (('hangars', 'far', hangar, (4000, 0), 30),)


def add_ground(ws, up=0.):
    """One runway along `up`, 1,200 m by 30 m, one apron with a hole at u -150, v 0, and a few lights."""
    f = Frame(ws.frame.lat, ws.frame.lon, up)
    a, b = f.latlon_uv(0, -600), f.latlon_uv(0, 600)
    write_rows(ws.path('layout', 'runways.csv'), [dict(name='09/27', lat1=a[0], lon1=a[1], lat2=b[0], lon2=b[1], width_m=30, displaced1_m=0, displaced2_m=0, surface='asphalt')])

    def ring(u, v, r):
        return [f.latlon_uv(u + x * r, v + y * r)[::-1] for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1))]
    write_json(ws.path('layout', 'pavement.geojson'), dict(type='FeatureCollection', features=[
        dict(type='Feature', properties=dict(kind='apron', name='Ramp'), geometry=dict(type='Polygon', coordinates=[ring(-150, 0, 80), ring(-150, 50, 15)]))]))
    write_rows(ws.path('layout', 'lights.csv'), [dict(row='a', order=k, lat=p[0], lon=p[1], kind='taxiway edge', color='blue')
                                                 for k, p in enumerate(f.latlon_uv(-60, v) for v in range(-80, 81, 40))])
    return Workspace(ws.root)


def pixels(file, mode):
    with Image.open(file) as image:
        return np.asarray(image.convert(mode)).astype(int)


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def site(self, place='middle', buildings=BIG, rows=(), up=0., **airport):
        lat, lon = PLACES[place]
        root = self.root / f'{place} {len(list(self.root.iterdir()))}'
        return add_ground(make_airport(root, lat, lon, buildings, rows, up=up, **airport), up)


class Ground(Folder):
    def canvas(self, ws):
        canvas = G.Canvas(-400, 700, 1., (800, 1400))
        G.draw_ground(canvas, G.Site(ws), G.Fonts())
        return canvas.image

    def test_same_picture_everywhere(self):
        """The same airport looks the same at 50 degrees, at 78 degrees and across 180 degrees, whatever points up."""
        for place in PLACES:
            for up in (0., 250.):
                with self.subTest(place, up=up):
                    image = self.canvas(self.site(place, (), up=up))
                    self.assertEqual(image.getpixel((409, 700)), G.FILLS['runway'])
                    self.assertEqual(image.getpixel((409, 104)), G.FILLS['runway'])         # the end at v 600 is row 100
                    self.assertEqual(image.getpixel((409, 95)), G.GRASS)
                    self.assertNotEqual(image.getpixel((190, 700)), G.GRASS)
                    self.assertEqual(image.getpixel((250, 650)), G.GRASS)                   # the hole in the apron
                    self.assertEqual(image.getpixel((250, 750)) == G.GRASS, False)

    def test_building_is_turned(self):
        """Heading 30: the hut in the north west corner of the roof comes to 10 + 30 degrees west of north, seen from the middle."""
        for place in PLACES:
            with self.subTest(place):
                site = G.Site(self.site(place))
                tri = site.model_uv(0)
                hut = tri[tri[..., 2].min(1) > 13].reshape(-1, 3)[:, :2].mean(0) - (-150, 0)
                t = math.radians(30)
                want = (-14 * math.cos(t) + 10 * math.sin(t), 10 * math.cos(t) + 14 * math.sin(t))
                self.assertLess(np.abs(hut - want).max(), .05)

    def test_north_at_the_building(self):
        """4 km east at 78 degrees north, north leans toward the meridian of the reference point, so to the west."""
        site = G.Site(self.site('far north', FAR))
        spin = site.places[0][1]
        self.assertAlmostEqual(-spin, math.degrees(4000 * math.tan(math.radians(78.25)) / 6.39e6), delta=.003)

    def test_terrain(self):
        ws = self.site()
        np.save(ws.path('t.npy'), np.array([[0., 10.], [20., 30.]]))
        write_json(ws.path('t.json'), dict(u0=0, v0=100, step=50))
        t = G.Terrain(ws.path('t.npy'))
        self.assertAlmostEqual(float(t.at(50, 100)) - float(t.at(0, 100)), 10, places=3)        # columns run along u
        self.assertAlmostEqual(float(t.at(0, 150)) - float(t.at(0, 100)), 20, places=3)
        with self.assertRaisesRegex(WorkspaceError, 'terrain'):
            G.Terrain(ws.path('none.npy'))


    def test_every_placement_is_drawn(self):
        """Two identical hangars share one file and so one name. Both must be there, and a lamp hangs on the one it names."""
        ws = self.site()
        file = ws.path('buildings', 'hangars', 'placements.json')
        first, = json.loads(file.read_text())
        lat, lon = ws.frame.latlon(150, 0)
        write_json(file, [first, dict(first, lat=lat, lon=lon, heading_true=0)])
        lamp = dict(model='hangars/big', fixture='W02', candela=100, cone=90, kelvin=4000, heading=180, tilt=45, how='seen', mount='wall', at=[0, -15, 8], out=[0, -1])
        write_json(ws.path('lamps', 'plan.json'), dict(attached=[dict(lamp, id='old'), dict(lamp, id='a', placement=0), dict(lamp, id='b', placement=1), dict(lamp, id='gone', placement=2)], poles=[]))
        site = G.Site(ws)
        self.assertEqual([round((b[0] + b[2]) / 300) for b in site.model_boxes()], [-1, 1])
        self.assertEqual([site.model_of(a) for a in site.plan['attached']], [0, 0, 1, None])
        job = P.SceneJob(site, ws.out('scene/x').parent, (960, 540), G.Fonts())
        with mock.patch('builtins.print'):
            job.write(['night'])
        self.assertEqual(len(job.job['buildings']), 2)
        at = {x['id']: x['at'] for x in job.job['lamps']}
        self.assertEqual(set(at), {'old', 'a', 'b'})
        self.assertLess(np.abs(np.subtract(at['b'], (150, -15, 8))).max(), .05)
        self.assertLess(np.abs(np.subtract(at['a'], at['old'])).max(), 1e-9)

    def test_numbers_out_of_range(self):
        for column, bad in (('width_m', '9999'), ('width_m', 'nan'), ('displaced1_m', '-5'), ('lat1', 'inf'), ('lon2', '')):
            with self.subTest(column, bad=bad):
                ws = self.site(buildings=())
                row, = ws.rows('layout', 'runways.csv')
                write_rows(ws.path('layout', 'runways.csv'), [dict(row, **{column: bad})])
                with self.assertRaisesRegex(WorkspaceError, column):
                    G.Site(ws)

    def test_terrain_outside_the_workspace(self):
        with self.assertRaisesRegex(WorkspaceError, 'outside'):
            G.Site(self.site(terrain=dict(file='../../secret.npy')))


class Map(Folder):
    def test_nearly_nothing(self):
        for name, make in (('empty', lambda: make_airport(self.root / 'e', buildings=())), ('runway', lambda: self.site(buildings=()))):
            with self.subTest(name):
                self.assertEqual(P.draw_map(make(), 900, sharp=1).width, 900)

    def test_everything_everywhere(self):
        for place in PLACES:
            with self.subTest(place):
                ws = self.site(place)
                write_json(ws.path('state.json'), dict(areas=[dict(id='hangars', name='Hangars Łódź 羽田 \U0001f6e9 \u0a95', u=-150, v=0, layers=dict(buildings=2)), dict(id='new')],
                                                       layers=[dict(id='buildings', name='Buildings', step=1)], sprints={'0': 'done'}))
                image = P.draw_map(ws, 900, sharp=1)
                self.assertTrue(600 < image.height < 2400)

    def first_day(self):
        """Only what bootstrap writes: a runway, and outlines in official/."""
        ws = self.site(buildings=())
        found = json.loads(ws.path('layout', 'pavement.geojson').read_text())
        ws.path('layout', 'pavement.geojson').unlink()
        write_json(ws.path('official', 'osm-pavement.geojson'), found)
        house = [ws.frame.latlon_uv(u, v)[::-1] for u, v in ((-300, 200), (-270, 200), (-270, 220), (-300, 220), (-300, 200))]
        write_json(ws.path('official', 'osm-buildings.geojson'), dict(type='FeatureCollection', features=[
            dict(type='Feature', properties=dict(kind='building'), geometry=dict(type='Polygon', coordinates=[house]))]))
        return ws

    def test_first_day(self):
        ws = self.first_day()
        site = G.Site(ws)
        self.assertEqual(P.counts(site), '1 runway, 1 pavement outline, 1 building without a model, 5 airfield lights')
        self.assertIn('OpenStreetMap', P._remark(site))
        canvas = G.Canvas(-400, 700, 1., (800, 1400))
        G.draw_ground(canvas, site, G.Fonts())
        self.assertNotEqual(canvas.image.getpixel((250, 750)), G.GRASS)
        self.assertEqual(canvas.image.getpixel((250, 650)), G.GRASS)                        # its hole
        write_json(ws.path('layout', 'pavement.geojson'), json.loads(ws.path('official', 'osm-pavement.geojson').read_text()))
        self.assertEqual(G.Site(ws).outlines, [])                                           # the own layout takes over

    def test_fonts(self):
        fonts = G.Fonts()
        for text in ('Łódź é ä', '羽田空港', '\U000e0fff', ''):
            fonts.get(text, 20).getmask(text)
        with self.assertRaisesRegex(WorkspaceError, 'font'):
            G.Fonts('no-such-font.ttf')

    def test_progress(self):
        state = dict(areas=[dict(id='a', layers=dict(buildings=2)), dict(id='b')], layers=[dict(id='buildings', name='Buildings', step=1)], sprints={})
        self.assertEqual(P.layer_progress(state), [('Buildings', 1, True, '1 of 2 areas ahead')])
        self.assertEqual([P.area_progress(a, state) for a in state['areas']], [(2, False), (1, False)])

    def test_cards_do_not_cover_each_other(self):
        sizes, anchors = [(140, 60)] * 9, [(300 + 30 * k, 400 + 20 * k) for k in range(9)]
        spots = P.place_cards(sizes, anchors, np.zeros((160, 181)), 900, 800)
        for i, a in enumerate(spots):
            self.assertTrue(70 <= a[0] <= 830 and 30 <= a[1] <= 770)
            for b in spots[:i]:
                self.assertTrue(abs(a[0] - b[0]) >= 140 or abs(a[1] - b[1]) >= 60)


class SceneNumbers(Folder):
    def job(self, ws, area=None, views=('day', 'night'), **more):
        folder = ws.out('scene/x').parent
        job = P.SceneJob(G.Site(ws), folder, (960, 540), G.Fonts(), area, **more)
        job.write(list(views))
        return job.job

    def test_lamp_stands_and_shines_right(self):
        """A lamp on the south wall of a building turned by 30 degrees shines to 210, at the right place, also where north is not up."""
        for place, buildings in (('middle', BIG), ('far north', FAR), ('180 degrees', BIG)):
            with self.subTest(place):
                lat, lon = PLACES[place]
                name = buildings[0][1]
                row = dict(id='a', building=name, kind='flood', height_m=10, tilt=40, cone=50, candela=7000, heading=210, **spot(name, -15, -15.3, buildings, lat, lon))
                ws = self.site(place, buildings, [row])
                quiet(lamps.run_plan, ws=ws.root, every=18., no_likely=True, rows=None)
                lamp, = self.job(ws)['lamps']
                e, n = ws.frame.en(row['lat'], row['lon'])
                self.assertLess(math.hypot(lamp['at'][0] - e, lamp['at'][1] - n), .32)
                candela, cone, d = lamp['beams'][0]
                self.assertEqual((candela, cone), (7000, 50))
                north = G.Site(ws).places[0][1]
                want = math.radians(210 + north)
                self.assertLess(np.abs(np.array(d) - (math.sin(want) * math.cos(math.radians(40)), math.cos(want) * math.cos(math.radians(40)), -math.sin(math.radians(40)))).max(), 1e-3)
                self.assertAlmostEqual(lamp['facing'], (210 + north) % 360, delta=.01)

    def test_camera_sees_everything(self):
        points = np.array([(x, y, z) for x in (-900, 700) for y in (-300, 200) for z in (-10, 30)], float)
        for azimuth in (0, 77, 200):
            eye, target, right = P.fit_camera(points, azimuth, 30, .5, 16 / 9)
            self.assertAlmostEqual(math.degrees(math.atan2(*(eye - target)[:2])) % 360, azimuth, places=4)
            back = (eye - target) / np.linalg.norm(eye - target)
            rel = points - eye
            x = (rel @ right) / -(rel @ back) / math.tan(.25)
            y = (rel @ np.cross(back, right)) / -(rel @ back) / math.tan(.25) * 16 / 9
            self.assertLess(max(np.abs(x).max(), np.abs(y).max()), 1)

    def test_ground_pieces_fit(self):
        """The sharp piece lies exactly in the hole of the wide one."""
        def area(points, faces):
            p = points[faces][..., :2]
            d, e = p[:, 2] - p[:, 0], p[:, 3] - p[:, 1]
            return np.abs(d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0]).sum() / 2
        hole = (-31, -22, 47, 55)
        points, faces, uv = P.ground_mesh((-100, -200, 300, 400), 30, lambda u, v: u * 0, hole)
        self.assertAlmostEqual(area(points, faces), 400 * 600 - 78 * 77, places=3)
        self.assertTrue((uv.min(), uv.max()) == (0, 1))

    def test_by_day_only_the_block(self):
        ws = self.site(buildings=(*BIG, ('cargo', 'away', hangar, (900, 900), 0)))
        job = self.job(ws, 'hangars')
        self.assertEqual({b['name']: b['views'] for b in job['buildings']}, {'hangars/big': 'day night', 'cargo/away': 'night'})
        with self.assertRaisesRegex(WorkspaceError, 'cargo'):
            self.job(ws, 'unknown')

    def test_night_camera_on_a_hill(self):
        """The area lies 60 m above the middle of the airport; the camera has to frame it there."""
        ws = self.site(terrain=dict(file='t.npy'))
        u, v = np.meshgrid(np.arange(-1000, 1001, 40), np.arange(-1000, 1001, 40))
        np.save(ws.path('t.npy'), np.where(np.hypot(u + 150, v) < 200, 560., 500.))
        write_json(ws.path('t.json'), dict(u0=-1000, v0=-1000, step=40))
        for grade in (100., None):
            placed = ws.path('buildings', 'hangars', 'placements.json')
            write_json(placed, [dict(json.loads(placed.read_text())[0], grade_m=grade)])
            job = P.SceneJob(G.Site(Workspace(ws.root)), ws.out('scene/x').parent, (960, 540), G.Fonts(), 'hangars')
            job.write(['night'])
            self.assertAlmostEqual(job.job['buildings'][0]['at'][2], 60)
            view = job.job['views']['night']
            seen = P.project(job._corners(job.focus, 60., 72.), np.array(view['eye']), np.array(view['target']), view['angle'], 16 / 9)
            self.assertGreater(np.ptp(seen[:, 0]), 1.)
            self.assertLess(np.abs(seen).max(), .97)

    def test_heights_from_another_zero(self):
        """grade_m may count from another zero than the terrain; only the difference between buildings matters."""
        ws = self.site(terrain=dict(file='t.npy'))
        np.save(ws.path('t.npy'), np.full((50, 50), 612.))
        write_json(ws.path('t.json'), dict(u0=-1000, v0=-1000, step=40))
        self.assertAlmostEqual(self.job(Workspace(ws.root))['buildings'][0]['at'][2], 0)


class Filler(Folder):
    def test_trees_keep_away(self):
        site = G.Site(self.site())
        box = (-500, -900, 500, 900)
        found = filler.scatter(site, box)
        self.assertGreater(len(found), 100)
        self.assertTrue(np.array_equal(found, filler.scatter(site, box)))                   # the same in every run
        beside = (np.abs(found[:, 1]) < 600) & (np.abs(found[:, 0]) < 149)
        self.assertFalse(beside.any())
        kept = shapely.union_all([shapely.Polygon(site.pavement[0][2][0]), *(shapely.box(*b) for b in site.model_boxes())])
        self.assertGreater(shapely.distance(kept, shapely.points(found[:, :2])).min(), 11)
        self.assertLessEqual(len(found), filler.TREES)

    def test_block_is_closed(self):
        ring = np.array([(0, 0), (30, 0), (30, 20), (10, 20), (10, 10), (0, 10), (0, 0)], float)
        tri, colors = filler.blocks([ring, ring + 500], (-5, -5, 50, 50), lambda u, v: u * 0)
        self.assertEqual(len(tri), len(colors))
        normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]) / 2
        self.assertAlmostEqual(np.abs(normal[:, 2]).sum(), 500)                             # the roof, and nothing of the one outside the box
        self.assertAlmostEqual(tri[..., 2].max(), filler.block_height(500))

    def test_options_and_caption(self):
        for trees in (True, False):
            job = P.SceneJob(G.Site(self.site()), self.root, (960, 540), G.Fonts(), trees=trees)
            job.write(['day'])
            self.assertEqual('invented' in job.caption.lines[2][0], trees)
            self.assertEqual(any(f['array'].startswith('trees') for f in job.job['filler']), trees)

    def test_block_of_ground_leaves_the_title_alone(self):
        corners = np.array([(u, v, z) for u in (-500, 500) for v in (-1700, 1700) for z in (-40, 20)], float)
        title = (-1, .6, .3, 1)
        eye, target, _ = P.frame_block(corners, [75, 105], .42, 16 / 9, title)
        hull = shapely.MultiPoint(P.project(corners, eye, target, .42, 16 / 9)).convex_hull
        self.assertFalse(hull.intersects(shapely.box(*title)))
        self.assertGreater(hull.area, 1.4)                                                  # of 4: larger than a third of the picture


class Beam(unittest.TestCase):
    def test_soft_edge_keeps_middle_and_lumens(self):
        for cone in (20, 50, 90, 120, 150):
            with self.subTest(cone):
                self.assertEqual(beam.share_at(cone, 0), 1)
                angles = np.radians(np.linspace(0, 90, 20001))
                share = np.array([beam.share_at(cone, math.degrees(a)) for a in angles])
                flux = np.trapezoid(share * np.sin(angles), angles)
                self.assertAlmostEqual(flux, 1 - math.cos(math.radians(cone / 2)), delta=.002)
                self.assertLess(np.abs(np.diff(share)).max(), .01)                          # no step
        self.assertAlmostEqual(beam.share_at(90, 45), .5, places=6)


    def test_same_candela_is_as_bright_in_any_color(self):
        for color in (*beam.COLORS.values(), beam.RED):
            light = np.array(color) * beam.watts(1000, color) @ (.2126, .7152, .0722)
            self.assertAlmostEqual(light, 1000 * 4 * math.pi / 683)


class FindBlender(Folder):
    def test_not_from_the_workspace_or_here(self):
        name = 'blender.exe' if sys.platform == 'win32' else 'blender'
        for folder in ('here', 'project', 'good'):
            (self.root / folder).mkdir()
            (self.root / folder / name).write_bytes(b'x')
            (self.root / folder / name).chmod(0o755)
        (self.root / 'good' / 'blender.bat').write_text('exit')
        here = Path.cwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.root / 'here')
        path = os.pathsep.join(str(self.root / f) for f in ('here', 'project', 'good')) + os.pathsep + '.'
        with mock.patch.dict(os.environ, PATH=path, BLENDER=''), mock.patch('builtins.print') as said:
            self.assertEqual(Path(launch.find_blender(workspace=self.root / 'project')), self.root / 'good' / name)
            self.assertEqual(said.call_count, 2)
            with self.assertRaisesRegex(WorkspaceError, 'workspace'):
                launch.find_blender(str(self.root / 'project' / name), self.root / 'project')
            for bad in ('blender', str(self.root / 'good' / 'blender.bat') if sys.platform == 'win32' else 'x/blender'):
                with self.assertRaisesRegex(WorkspaceError, 'full path'):
                    launch.find_blender(bad)


@unittest.skipUnless(launch.has_blender(), 'Blender is not installed')
class InBlender(Folder):
    def render(self, ws, **more):
        args = dict(ws=ws.root, view='night', area='hangars', azimuth=None, size='240x136', save=None, no_trees=False, engine='cycles', blender=None, font=None)
        return quiet(P.run_scene, **{**args, **more})

    def test_light_falls_in_front_of_the_wall(self):
        """One lamp on the south wall: bright from the south, dark from the north. It must neither shine into the wall nor sit behind it."""
        ws = self.site(buildings=(('hangars', 'big', hangar, (-150, 0), 0),),
                       rows=[dict(id='a', building='big', kind='flood', height_m=8, candela=9000, cone=100, tilt=45, heading=180,
                            **spot('big', -15, -15, (('', 'big', None, (-150, 0), 0),)))])
        quiet(lamps.run_plan, ws=ws.root, every=18., no_likely=True, rows=None)
        light = {}
        for azimuth in (180., 0.):
            self.render(ws, azimuth=azimuth)
            light[azimuth] = np.percentile(pixels(ws.path('out', 'scene-hangars-night.png'), 'L'), 97)
        self.assertGreater(light[180.], light[0.] + 40)

    def test_day_and_saved_file(self):
        ws = self.site()
        self.render(ws, view='day', save=str(self.root / 'a.blend'))
        image = pixels(ws.path('out', 'scene-hangars-day.png'), 'RGB')
        self.assertEqual(image.shape, (136, 240, 3))
        self.assertLess(np.abs(image[-1, 0] - G.PAPER).max(), 4)
        self.assertLess(image.sum(2).min(), 200)                                        # there is ink
        self.assertGreater((self.root / 'a.blend').stat().st_size, 20000)

    def test_sheet(self):
        ws = self.site(buildings=())
        quiet(lamps.run_sheet, ws=ws.root, blender=None, font=None)
        grid = json.loads(ws.path('out', 'scene', 'sheet-raw.json').read_text())
        self.assertEqual(set(grid['triangles']), set(lamps.load_catalog()))
        self.assertTrue(all(12 <= n <= 150 for n in grid['triangles'].values()))
        self.assertGreater(pixels(ws.path('out', 'lamps-sheet.png'), 'L').shape[1], 2000)


if __name__ == '__main__':
    unittest.main()
