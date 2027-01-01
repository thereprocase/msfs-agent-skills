"""Findings of the coordinate review, each with the numbers that showed it."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from fs24go import lamps, layout  # noqa: E402
from fs24go.core import Frame, Picture, Workspace, WorkspaceError, write_json, write_text  # noqa: E402

HEAD = 'name,lat1,lon1,lat2,lon2,width_m,displaced1_m,displaced2_m,surface,source\n'
WEST, EAST = '-33.0,150.985', '-33.0,151.015'


class Review(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        write_json(self.root / 'airport.json', dict(ident='XXXX', name='Test', lat=-33.0, lon=151.0))

    def runways(self, ours, survey=None):
        write_text(self.root / 'layout' / 'runways.csv', HEAD + ours + ',45,0,0,ASP,x\n')
        if survey:
            write_text(self.root / 'ends.csv', HEAD + survey + ',45,0,0,ASP,x\n')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            layout.run_runways(SimpleNamespace(ws=self.root, ends=str(self.root / 'ends.csv') if survey else None))
        return out.getvalue()

    def test_swapped_ends_are_told(self):
        good, swapped = f'09/27,{WEST},{EAST}', f'09/27,{EAST},{WEST}'
        self.assertNotIn('swapped', self.runways(good, good).lower())
        self.assertIn('ENDS ARE SWAPPED', self.runways(swapped, good))
        self.assertIn('look swapped', self.runways(swapped))
        other_way = self.runways(good, f'27/09,{EAST},{WEST}')
        self.assertNotIn('swapped', other_way.lower())
        self.assertIn('ours is 0.00 m', other_way)

    def test_a_real_shift_is_not_called_zero(self):
        random = np.random.default_rng(1)
        a = random.uniform(-1500, 1500, (200, 2))
        found = layout.robust_shift(a, a + (.65, -.93) + random.normal(0, 1, a.shape), ids=True)
        self.assertFalse(found['zero'])
        self.assertTrue(layout.robust_shift(a, a + .01, ids=True)['zero'])

    def test_world_file_of_the_same_kind(self):
        from PIL import Image
        Image.new('RGB', (4, 4)).save(self.root / 'sim.png')
        for end, step in (('pgw', 1), ('jgw', 2)):
            write_text(self.root / f'sim.{end}', f'{step}\n0\n0\n-{step}\n0\n0\n')
        self.assertEqual(Picture(self.root / 'sim.png').world[0], 1)

    def test_degrees_at_a_pole_are_refused(self):
        from PIL import Image
        Image.new('RGB', (4, 4)).save(self.root / 'p.png')
        with self.assertRaisesRegex(WorkspaceError, 'polar'):
            Picture(self.root / 'p.png', dict(world=[1, 0, 0, -1, 0, -88])).view(Frame(-90, 0), 0, 0, 100, (10, 10))

    def test_no_sector_outside_the_grid(self):
        grid = dict(left=0, top=0, size=400)
        self.assertEqual([layout.sector_of(grid, 10, -10), layout.sector_of(grid, 10, 10), layout.sector_of(grid, -10, -10)], ['A1', '', ''])

    def test_north_far_from_the_reference_point(self):
        frame = Frame(78.0, 15.0)
        lat, lon = frame.latlon(5000, 0)
        turn = frame.north_at(lat, lon)
        self.assertAlmostEqual(abs(turn), .21, delta=.02)
        self.assertEqual(Frame(0, 0).north_at(.01, 0), 0)

    def hangars(self, *places):
        import trimesh
        box = trimesh.creation.box((20, 12, 20))
        box.apply_translation((0, 6, 0))
        folder = self.root / 'buildings' / 'north'
        folder.mkdir(parents=True)
        box.export(folder / 'hangar.glb')
        write_json(folder / 'placements.json', [dict(file='hangar.glb', lat=-33.0, lon=151.0 + d / 93400, grade_m=g) for d, g in places])
        return lamps.load_models(Workspace(self.root))

    def test_neighbor_below_hides_nothing(self):
        for grade, hidden in ((100, True), (88, False)):
            with self.subTest(grade=grade):
                here, there = self.hangars((0, 100), (20.3, grade))
                likely = lamps.Likely(SimpleNamespace(models=[here, there]), {})
                self.assertEqual(likely.covered(here, np.array([10., 0., 4.]), np.array([1., 0.])), hidden)
            for f in (self.root / 'buildings' / 'north').iterdir():
                f.unlink()
            (self.root / 'buildings' / 'north').rmdir()

    def catalog(self):
        return {r['id']: r for r in Workspace(self.root).rows('lamps', 'catalog.csv')}

    def test_obstruction_light_without_height_stands_on_the_roof(self):
        import shutil
        models = self.hangars((0, 0))
        (self.root / 'lamps').mkdir()
        shutil.copy(Path(__file__).resolve().parents[1] / 'references' / 'fixtures.csv', self.root / 'lamps' / 'catalog.csv')
        plan = lamps.Plan(models, self.catalog(), Frame(-33.0, 151.0))
        plan.mount(dict(id='a', kind='obstruction', building='hangar', lat='-33.0', lon='151.0'), 1)
        self.assertEqual(plan.left, [])
        self.assertAlmostEqual(plan.attached[0]['at'][2], 12, places=2)

    def test_two_beams_of_different_width(self):
        two = {'X': dict(lumens='1000', kelvin='3000', beams='0.5/30/0;0.5/90/0', family='wall')}
        lamp = lamps.light_of(dict(kind='wall', candela='1000'), 'X', two)
        self.assertEqual(lamp['candela'], 1000)
        self.assertAlmostEqual(lamp['more'][0][0], 116, delta=1)


if __name__ == '__main__':
    unittest.main()
