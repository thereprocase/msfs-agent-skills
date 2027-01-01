import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from fs24go.core import Frame, Picture, Workspace, WorkspaceError, line, write_json  # noqa: E402

try:
    from pyproj import Geod
except ImportError:
    Geod = None


class Earth(unittest.TestCase):
    @unittest.skipUnless(Geod, 'pyproj is not installed')
    def test_against_the_geodesic(self):
        earth = Geod(ellps='WGS84')
        for lat in (-54.8, -33.9, 0.0, 1.3, 44.47, 64.1, 78.2):
            frame = Frame(lat, 151.0, 37.0)
            for far, allowed in ((1000, .0001), (5000, .001)):
                for azimuth in range(0, 360, 15):
                    lon2, lat2, _ = earth.fwd(151.0, lat, azimuth, far)
                    e, n = frame.en(lat2, lon2)
                    a = math.radians(azimuth)
                    self.assertLess(math.hypot(e - far * math.sin(a), n - far * math.cos(a)), allowed, (lat, far, azimuth))

    def test_there_and_back(self):
        frame = Frame(44.4728, -73.1549, 310.87)
        for u, v in ((0, 0), (1234.5, -987.6), (-4000, 4000)):
            lat, lon = frame.latlon_uv(u, v)
            a, b = frame.uv(lat, lon)
            self.assertLess(math.hypot(a - u, b - v), 1e-5)

    def test_across_the_date_line(self):
        frame = Frame(-16.69, 179.99)
        e, _ = frame.en(-16.69, -179.99)
        self.assertAlmostEqual(e, 2 * frame.en(-16.69, 180.0)[0], places=2)
        self.assertAlmostEqual(frame.latlon(e, 0)[1], -179.99, places=6)

    def test_up_points_up(self):
        frame = Frame(50, 8, 90.0)
        u, v = frame.turn(100, 0)                       # a place to the east, with east as "up"
        self.assertAlmostEqual(v, 100)
        self.assertAlmostEqual(u, 0)

    def test_runway_line(self):
        length, heading = line(44.46576, -73.14176, 44.48067, -73.16588)
        back = line(44.48067, -73.16588, 44.46576, -73.14176)
        self.assertAlmostEqual(length, back[0], places=6)
        self.assertAlmostEqual((heading + 180) % 360, back[1], places=6)


class Files(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    def test_missing_workspace_says_what_to_do(self):
        with self.assertRaisesRegex(WorkspaceError, 'go.py new'):
            Workspace(self.root)

    def test_picture_view_and_shift(self):
        from PIL import Image
        frame = Frame(50.0, 8.0)
        image = Image.new('RGB', (400, 400), (255, 255, 255))
        step_lon, step_lat = .5 / frame.en(50.0, 9.0)[0], .5 / (frame.en(50.001, 8.0)[1] * 1000)
        image.paste((255, 0, 0), (298, 198, 303, 203))                   # a mark 50 m east of the middle
        image.save(self.root / 'a.png')
        (self.root / 'a.pgw').write_text('\n'.join(str(x) for x in (step_lon, 0, 0, -step_lat, 8.0 - 200 * step_lon, 50.0 + 200 * step_lat)))
        x, y = Picture(self.root / 'a.png').pixel(50.0, 8.0)
        self.assertAlmostEqual(x, 200, places=3)
        self.assertAlmostEqual(y, 200, places=3)
        out = Picture(self.root / 'a.png').view(frame, 50, 0, 10, (100, 100))
        self.assertLess(out.getpixel((52, 48))[1], 60)
        shifted = Picture(self.root / 'a.png', {'shift_e': 20}).view(frame, 70, 0, 10, (100, 100))
        self.assertLess(shifted.getpixel((52, 48))[1], 60)               # read at 50, trusted at 70

    def test_workspace_reads(self):
        write_json(self.root / 'airport.json', dict(ident='XXXX', name='Test', lat=50, lon=8))
        ws = Workspace(self.root)
        self.assertEqual(ws.features('pavement'), [])
        self.assertEqual(ws.rows('layout', 'lights.csv'), [])
        (self.root / 'airport.json').write_text('{broken', encoding='utf-8')
        with self.assertRaisesRegex(WorkspaceError, 'not valid JSON'):
            Workspace(self.root)
        self.assertEqual(json.loads('1'), 1)


if __name__ == '__main__':
    unittest.main()
