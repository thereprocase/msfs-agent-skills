import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'tools'), str(Path(__file__).resolve().parent)]
from blender.launch import has_blender  # noqa: E402
from fs24go import lamps, pictures as P  # noqa: E402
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
        canvas = P.Canvas(-400, 700, 1., (800, 1400))
        P.draw_ground(canvas, P.Site(ws), P.Fonts())
        return canvas.image

    def test_same_picture_everywhere(self):
        """The same airport looks the same at 50 degrees, at 78 degrees and across 180 degrees, whatever points up."""
        for place in PLACES:
            for up in (0., 250.):
                with self.subTest(place, up=up):
                    image = self.canvas(self.site(place, (), up=up))
                    self.assertEqual(image.getpixel((409, 700)), P.FILLS['runway'])
                    self.assertEqual(image.getpixel((409, 104)), P.FILLS['runway'])         # the end at v 600 is row 100
                    self.assertEqual(image.getpixel((409, 95)), P.GRASS)
                    self.assertNotEqual(image.getpixel((190, 700)), P.GRASS)
                    self.assertEqual(image.getpixel((250, 650)), P.GRASS)                   # the hole in the apron
                    self.assertEqual(image.getpixel((250, 750)) == P.GRASS, False)

    def test_building_is_turned(self):
        """Heading 30: the hut in the north west corner of the roof comes to 10 + 30 degrees west of north, seen from the middle."""
        for place in PLACES:
            with self.subTest(place):
                site = P.Site(self.site(place))
                m = site.models[0]
                tri = site.model_uv(m)
                hut = tri[tri[..., 2].min(1) > 13].reshape(-1, 3)[:, :2].mean(0) - (-150, 0)
                t = math.radians(30)
                want = (-14 * math.cos(t) + 10 * math.sin(t), 10 * math.cos(t) + 14 * math.sin(t))
                self.assertLess(np.abs(hut - want).max(), .05)

    def test_north_at_the_building(self):
        """4 km east at 78 degrees north north leans toward the meridian of the reference point, so to the west."""
        site = P.Site(self.site('far north', FAR))
        spin = site.places['hangars/far'][1]
        self.assertAlmostEqual(-spin, math.degrees(4000 * math.tan(math.radians(78.25)) / 6.39e6), delta=.003)

    def test_terrain(self):
        ws = self.site()
        np.save(ws.path('t.npy'), np.array([[0., 10.], [20., 30.]]))
        write_json(ws.path('t.json'), dict(u0=0, v0=100, step=50))
        t = P.Terrain(ws.path('t.npy'))
        self.assertAlmostEqual(float(t.at(50, 100)) - float(t.at(0, 100)), 10, places=3)        # columns run along u
        self.assertAlmostEqual(float(t.at(0, 150)) - float(t.at(0, 100)), 20, places=3)
        with self.assertRaisesRegex(WorkspaceError, 'terrain'):
            P.Terrain(ws.path('none.npy'))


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

    def test_fonts(self):
        fonts = P.Fonts()
        for text in ('Łódź é ä', '羽田空港', '\U000e0fff', ''):
            fonts.get(text, 20).getmask(text)
        with self.assertRaisesRegex(WorkspaceError, 'font'):
            P.Fonts('no-such-font.ttf')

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
        job = P.SceneJob(P.Site(ws), folder, (960, 540), P.Fonts(), area, **more)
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
                north = P.Site(ws).places[f'hangars/{name}'][1]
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

    def test_heights_from_another_zero(self):
        """grade_m may count from another zero than the terrain; only the difference between buildings matters."""
        ws = self.site(terrain=dict(file='t.npy'))
        np.save(ws.path('t.npy'), np.full((50, 50), 612.))
        write_json(ws.path('t.json'), dict(u0=-1000, v0=-1000, step=40))
        self.assertAlmostEqual(self.job(Workspace(ws.root))['buildings'][0]['at'][2], 0)


@unittest.skipUnless(has_blender(), 'Blender is not installed')
class InBlender(Folder):
    def render(self, ws, **more):
        args = dict(ws=ws.root, view='night', area='hangars', azimuth=None, size='240x136', save=None, engine='cycles', blender=None, font=None)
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
        self.assertLess(np.abs(image[-1, 0] - P.PAPER).max(), 4)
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
