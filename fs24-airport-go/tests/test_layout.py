"""layout.py on small made-up airports: one in the southern hemisphere, one astride 180 degrees and one far north of the Arctic Circle."""
import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from fs24go import layout  # noqa: E402
from fs24go.core import Frame, Workspace, WorkspaceError, line, write_json, write_rows  # noqa: E402

SOUTH, DATELINE, NORTH = (-43.21, 171.34), (-16.69, 179.9999), (78.93, 11.86)
PLACES = (SOUTH, DATELINE, NORTH)


def run(commands, name, ws, *argv):
    """Run one command as go.py does, without needing the modules of other builders."""
    text, add, call = commands[name]
    parser = argparse.ArgumentParser()
    parser.add_argument('--ws', default='.')
    add(parser)
    args = parser.parse_args(['--ws', str(ws.root if isinstance(ws, Airport) else ws), *map(str, argv)])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = call(args) or 0
    return code, out.getvalue()


class Airport:
    """A 1000 m east-west runway with a taxiway 60 to 75 m north of it, written in meters and stored as lat and lon."""

    def __init__(self, root, where, up=0.0):
        self.root = Path(root)
        self.frame = Frame(*where, up)
        write_json(self.root / 'airport.json', dict(ident='TEST', name='Test Field', lat=where[0], lon=where[1], up=up))
        a, b = self.at(-500, 0), self.at(500, 0)
        write_rows(self.root / 'layout' / 'runways.csv',
                   [dict(name='09/27', lat1=a[0], lon1=a[1], lat2=b[0], lon2=b[1], width_m=30, displaced1_m=0, displaced2_m=0, surface='asphalt', source='test')],
                   layout.RUNWAY_FIELDS)
        self.geojson('layout/pavement.geojson', [self.box('taxi-a', 'taxiway', -400, 60, 400, 75)])

    def at(self, e, n):
        lat, lon = self.frame.latlon(e, n)
        return round(lat, 9), round(lon, 9)

    def box(self, ref, kind, e0, n0, e1, n1, **more):
        ring = [list(self.at(e, n))[::-1] for e, n in ((e0, n0), (e1, n0), (e1, n1), (e0, n1), (e0, n0))]
        return {'type': 'Feature', 'properties': dict(ref=ref, kind=kind, name=ref, **more), 'geometry': {'type': 'Polygon', 'coordinates': [ring]}}

    def geojson(self, name, features):
        write_json(self.root / name, {'type': 'FeatureCollection', 'features': features})

    def points(self, name, places, ids=True):
        rows = [dict(id=f'p{i}' if ids else '', lat=self.at(e, n)[0], lon=self.at(e, n)[1]) for i, (e, n) in enumerate(places)]
        write_rows(self.root / name, rows)
        return self.root / name

    def picture(self, marks, half=300, step=0.5):
        """A north-up picture in degrees with a red square at every mark, and its world file."""
        dlat = step / (self.frame.en(self.frame.lat + .001, self.frame.lon)[1] * 1000)
        dlon = step / (self.frame.en(self.frame.lat, self.frame.lon + .001)[0] * 1000)
        size = int(2 * half / step)
        image = Image.new('RGB', (size, size), (90, 110, 90))
        for e, n in marks:
            x, y = size // 2 + int(e / step), size // 2 - int(n / step)
            image.paste((255, 0, 0), (x - 8, y - 8, x + 9, y + 9))
        image.save(self.root / 'sim.png')
        world = (dlon, 0, 0, -dlat, self.frame.lon - (size // 2) * dlon, self.frame.lat + (size // 2) * dlat)
        (self.root / 'sim.pgw').write_text('\n'.join(map(str, world)))
        airport = json.loads((self.root / 'airport.json').read_text())
        write_json(self.root / 'airport.json', dict(airport, pictures={'sim': {'file': 'sim.png'}}, base='sim'))


class Case(unittest.TestCase):
    def folder(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)


def red(pixel):
    return pixel[0] > 180 and pixel[1] < 80 and pixel[2] < 80


class Sheets(Case):
    def test_not_mirrored_and_turned_with_up(self):
        # The mark is 120 m east and 60 m south of the reference point. With east up it must appear right of and above the middle.
        for where in PLACES:
            for up in (0.0, 90.0):
                with self.subTest(where=where, up=up):
                    a = Airport(self.folder(), where, up)
                    a.picture([(120, -60)])
                    u, v = a.frame.turn(120, -60)
                    grid = {'size': 400.0, 'left': -200.0, 'top': 200.0}
                    write_json(a.root / 'layout' / 'walk-grid.json', grid)
                    run(layout.COMMANDS, 'sheets', a, '--sector', 'A1', '--pixels', '440')
                    sheet = Image.open(a.root / 'out' / 'walk' / 'A1.jpg').convert('RGB')
                    # 440 px show 440 m, so one pixel is one meter.
                    x, y = 220 + u, layout.HEADER + 220 - v
                    self.assertTrue(red(sheet.getpixel((int(x), int(y)))))
                    self.assertFalse(red(sheet.getpixel((int(440 - x), int(y)))))
                    self.assertFalse(red(sheet.getpixel((int(x), int(2 * layout.HEADER + 440 - y)))))

    def test_layout_panel_draws_where_the_picture_has_it(self):
        a = Airport(self.folder(), DATELINE)
        a.picture([])
        write_json(a.root / 'layout' / 'walk-grid.json', {'size': 400.0, 'left': -200.0, 'top': 200.0})
        run(layout.COMMANDS, 'sheets', a, '--sector', 'A1', '--pixels', '440')
        sheet = Image.open(a.root / 'out' / 'walk' / 'A1.jpg').convert('RGB')
        # The north edge of the taxiway, 75 m north, on the second panel, both sides of 180 degrees.
        for e in (-150, 150):
            pixel = sheet.getpixel((440 + layout.PANEL_GAP + 220 + e, layout.HEADER + 220 - 75))
            self.assertTrue(pixel[0] > 150 and pixel[2] > 90 and pixel[1] < 110, pixel)

    def test_sector_names_stay_when_the_layout_grows(self):
        a = Airport(self.folder(), NORTH)
        code, text = run(layout.COMMANDS, 'sheets', a, '--pixels', '300')
        grid = (a.root / 'layout' / 'walk-grid.json').read_text()
        self.assertEqual(code, 0)
        self.assertIn('A1', text)
        a.geojson('layout/pavement.geojson', [a.box('far', 'apron', 900, -900, 950, -850)])
        run(layout.COMMANDS, 'sheets', a, '--pixels', '300')
        self.assertEqual((a.root / 'layout' / 'walk-grid.json').read_text(), grid)
        self.assertEqual(layout.row_letters(26), 'AA')
        u0, v0, u1, v1 = layout.sector_window(json.loads(grid), 'C2')
        self.assertEqual(layout.sector_of(json.loads(grid), (u0 + u1) / 2, (v0 + v1) / 2), 'C2')


class Offset(Case):
    def test_sign_is_what_airport_json_wants(self):
        for where in PLACES:
            with self.subTest(where=where):
                a = Airport(self.folder(), where)
                read = [(e, n) for e in range(-200, 201, 100) for n in (-90, 0, 130)]
                wrong = [(e + (.1 if i % 2 else -.1) + 3, n - 2) for i, (e, n) in enumerate(read)]
                wrong[3] = (wrong[3][0] + 15, wrong[3][1])          # one bad reading must not move the answer
                for ids in (True, False):
                    code, text = run(layout.COMMANDS, 'offset', a, a.points('a.csv', read, ids), a.points('b.csv', wrong, ids))
                    self.assertRegex(text, r'"shift_e": (2\.9|3\.0|3\.1)\d*, "shift_n": -(2\.00|1\.99|2\.01)')

    def test_noise_alone_is_zero(self):
        a = Airport(self.folder(), SOUTH)
        read = [(e * 40, 0) for e in range(12)]
        noisy = [(e + (1 if i % 2 else -1), n + (1 if i % 3 else -1.5)) for i, (e, n) in enumerate(read)]
        _, text = run(layout.COMMANDS, 'offset', a, a.points('a.csv', read), a.points('b.csv', noisy))
        self.assertIn('Zero is as good', text)


class Swapped(Case):
    def test_lat_and_lon_in_the_wrong_order_are_refused(self):
        for where in PLACES:
            with self.subTest(where=where):
                a = Airport(self.folder(), where)
                feature = a.box('x', 'apron', 0, 0, 20, 20)
                feature['geometry']['coordinates'][0] = [p[::-1] for p in feature['geometry']['coordinates'][0]]
                a.geojson('layout/pavement.geojson', [feature])
                with self.assertRaisesRegex(WorkspaceError, 'swapped'):
                    layout.ground(Workspace(a.root))

    def test_the_other_side_of_the_earth_is_not_near(self):
        frame = Frame(0.0, 10.0)
        with self.assertRaisesRegex(WorkspaceError, 'not near'):
            layout.place(frame, 0.0, -170.0, 'x')


class Runways(Case):
    def test_compare_with_a_survey(self):
        for where in PLACES:
            with self.subTest(where=where):
                a = Airport(self.folder(), where)
                # The survey has end 27 one meter south of ours (so ours is to the left, seen from 09) and lists the ends the other way round.
                p, q = a.at(500, -1), a.at(-500, 0)
                write_rows(a.root / 'survey.csv', [dict(name='27/09', lat1=p[0], lon1=p[1], lat2=q[0], lon2=q[1])])
                _, text = run(layout.COMMANDS, 'runways', a, '--ends', a.root / 'survey.csv')
                self.assertIn('1000.0', text)
                self.assertIn('end 27: ours is 1.00 m', text)
                self.assertIn('end 09: ours is 0.00 m', text)
                self.assertRegex(text, r'far end would lie 1\.00 m \(3\.3 ft\) to the left of')


class Bootstrap(Case):
    def test_from_downloaded_files(self):
        for where in (DATELINE, NORTH):
            with self.subTest(where=where):
                a = Airport(self.folder(), where)
                (a.root / 'layout' / 'runways.csv').unlink()
                p, q = a.at(-500, 0), a.at(500, 0)
                base = dict(airport_ident='TEST', width_ft='100', surface='ASP', closed='0', le_ident='09', le_latitude_deg=p[0], le_longitude_deg=p[1],
                            le_displaced_threshold_ft='', he_ident='27', he_latitude_deg=q[0], he_longitude_deg=q[1], he_displaced_threshold_ft='200')
                write_rows(a.root / 'runways.csv', [base, dict(base, airport_ident='OTHER'), dict(base, closed='1')])

                def way(i, tags, places):
                    return {'type': 'way', 'id': i, 'tags': tags, 'geometry': [dict(zip(('lat', 'lon'), a.at(*p))) for p in places]}
                ring = [(0, 100), (60, 100), (60, 140), (0, 140), (0, 100)]
                osm = {'elements': [way(1, {'aeroway': 'taxiway'}, [(-100, 40), (100, 40)]), way(2, {'aeroway': 'apron'}, ring),
                                    way(3, {'building': 'yes'}, ring), way(4, {'aeroway': 'taxiway', 'width': '75 ft'}, [(-100, 200), (100, 200)])]}
                write_json(a.root / 'osm.json', osm)
                run(layout.COMMANDS, 'bootstrap', a, '--ourairports', a.root, '--osm', a.root / 'osm.json')
                rows = Workspace(a.root).rows('layout', 'runways.csv')
                self.assertEqual([(r['name'], r['width_m'], r['displaced2_m']) for r in rows], [('09/27', '30.48', '60.96')])
                found = json.loads((a.root / 'official' / 'osm-pavement.geojson').read_text())
                self.assertIn('ODbL', found['license'])
                by = {f['properties']['ref']: f for f in found['features']}
                self.assertEqual(by['osm-way-1']['properties']['how'], 'assumed')
                self.assertEqual(by['osm-way-4']['properties']['how'], 'plan')
                lon, lat = by['osm-way-2']['geometry']['coordinates'][0][0]
                self.assertAlmostEqual(lat, where[0], delta=.01)
                shapes = layout.outlines(a.frame, [(f['properties'], 'Polygon', f['geometry']['coordinates']) for f in found['features']], 'x')
                areas = {p['ref']: s.area for p, s in shapes}
                self.assertAlmostEqual(areas['osm-way-1'], 200 * 15, delta=2)
                self.assertAlmostEqual(areas['osm-way-2'], 60 * 40, delta=2)
                self.assertAlmostEqual(areas['osm-way-4'], 200 * 22.86, delta=2)
                self.assertIn('ODbL', (a.root / 'sources.csv').read_text())
                (a.root / 'layout' / 'runways.csv').write_text('name\nmine\n')
                _, text = run(layout.COMMANDS, 'bootstrap', a, '--ourairports', a.root / 'runways.csv')
                self.assertIn('kept', text)
                self.assertIn('mine', (a.root / 'layout' / 'runways.csv').read_text())


    def test_a_wrong_file_leaves_nothing_half_done(self):
        a = Airport(self.folder(), SOUTH)
        (a.root / 'layout' / 'runways.csv').unlink()
        p, q = a.at(-500, 0), a.at(500, 0)
        write_rows(a.root / 'runways.csv', [dict(airport_ident='TEST', le_ident='09', he_ident='27', le_latitude_deg=p[0], le_longitude_deg=p[1], he_latitude_deg=q[0], he_longitude_deg=q[1])])
        for args in (('--ourairports', a.root / 'runways.csv', '--osm', a.root / 'gone.json'), ('--ourairports', a.root / 'gone.csv'), ('--ourairports', a.root / 'layout')):
            with self.assertRaisesRegex(WorkspaceError, 'is missing. Nothing was written'):
                run(layout.COMMANDS, 'bootstrap', a, *args)
        self.assertEqual(list((a.root / 'layout').glob('*.csv')), [])
        (a.root / 'bad.csv').write_bytes(b'\xff\xfea,b\x80')
        with self.assertRaisesRegex(WorkspaceError, 'not a CSV'):
            run(layout.COMMANDS, 'bootstrap', a, '--ourairports', a.root / 'bad.csv')
        (a.root / 'list.json').write_text('[1]')
        with self.assertRaisesRegex(WorkspaceError, 'Overpass'):
            run(layout.COMMANDS, 'bootstrap', a, '--osm', a.root / 'list.json')

    def test_query_needs_no_workspace(self):
        empty = self.folder()
        for where in PLACES:
            code, text = run(layout.COMMANDS, 'bootstrap', empty, '--query', '--lat', where[0], '--lon', where[1], '--ident', 'XXXX')
            self.assertEqual(code, 0)
            for part in ('data/airports.csv', 'data/runways.csv', 'XXXX', f'(around:3000,{where[0]:.6f},{where[1]:.6f})'):
                self.assertIn(part, text)
        for args, message in (((), '--lat LAT --lon LON'), (('--lat', '5'), 'both'), (('--lat', 'nan', '--lon', '5'), 'from -90'), (('--lat', '95', '--lon', '5'), 'from -90')):
            with self.assertRaisesRegex(WorkspaceError, message):
                run(layout.COMMANDS, 'bootstrap', empty, '--query', *args)
        self.assertIn('TEST', run(layout.COMMANDS, 'bootstrap', Airport(self.folder(), SOUTH), '--query')[1])

    def test_suggests_areas(self):
        a = Airport(self.folder(), SOUTH)

        def way(i, tags, e, n, size=30):
            ring = ((e, n), (e + size, n), (e + size, n + size), (e, n + size), (e, n))
            return {'type': 'way', 'id': i, 'tags': tags, 'geometry': [dict(zip(('lat', 'lon'), a.at(*p))) for p in ring]}
        write_json(a.root / 'osm.json', {'elements': [
            way(1, {'aeroway': 'apron'}, 0, 0, 100), way(2, {'building': 'yes', 'name': 'Main "$(rm)`; Hall'}, 120, 0), way(3, {'building': 'yes'}, 160, 0),
            way(4, {'building': 'yes'}, 0, 220), way(5, {'building': 'yes', 'name': 'Far farm'}, 1500, 0), way(6, {'building': 'yes'}, -60, 0, 5)]})
        _, text = run(layout.COMMANDS, 'bootstrap', a, '--osm', a.root / 'osm.json')
        self.assertIn('2 buildings have a name', text)
        self.assertRegex(text, r'U +135  V +15  Main')
        commands = [x for x in text.splitlines() if '--add-area' in x]
        self.assertEqual(len(commands), 2, text)
        self.assertRegex(commands[0], r'--add-area main-rm-hall "Main \(rm\) Hall" 155 15 +\(2 buildings\)')
        self.assertRegex(commands[1], r'--add-area group-2 "Group 2" 15 235 +\(1 building\)')


class Houses(Case):
    def sheet(self, a, *args):
        run(layout.COMMANDS, 'sheets', a, *args)
        return Image.open(next((a.root / 'out' / 'walk').glob('*.jpg'))).convert('RGB')

    def test_footprint_with_a_model_and_dot_without(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_lamps import hangar                        # 40 m wide, 30 m deep
        for turned in (0, 90):
            a = Airport(self.folder(), SOUTH)
            lat, lon = a.at(0, 200)
            entry = dict(file='big.glb', lat=lat, lon=lon, heading_true=turned)
            write_json(a.root / 'buildings' / 'g' / 'placements.json', [entry, dict(entry, file='none.glb'), dict(entry, file='//server/share/x.glb')])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(layout.footprints(Workspace(a.root)), [None] * 3)
            hangar().export(a.root / 'buildings' / 'g' / 'big.glb')
            with contextlib.redirect_stdout(io.StringIO()):
                shape, *others = layout.footprints(Workspace(a.root))
            self.assertEqual(others, [None, None])
            left, bottom, right, top = shape.bounds
            size = (right - left, top - bottom)
            self.assertAlmostEqual(size[turned // 90], 40.1, delta=.15)
            self.assertAlmostEqual(size[1 - turned // 90], 30.1, delta=.15)
            self.assertAlmostEqual((bottom + top) / 2, 200, delta=.2)
            self.sheet(a)

    def test_broken_model_is_a_dot(self):
        a = Airport(self.folder(), SOUTH)
        lat, lon = a.at(0, 200)
        write_json(a.root / 'buildings' / 'g' / 'placements.json', [dict(file='bad.glb', lat=lat, lon=lon)])
        (a.root / 'buildings' / 'g' / 'bad.glb').write_bytes(b'glTF no')
        _, text = run(layout.COMMANDS, 'sheets', a)
        self.assertIn('drawn as a dot', text)

    def test_new_workspace_without_its_base_image(self):
        a = Airport(self.folder(), SOUTH)
        airport = json.loads((a.root / 'airport.json').read_text())
        write_json(a.root / 'airport.json', dict(airport, base='sim', pictures={}))
        self.assertIn('plain paper', run(layout.COMMANDS, 'sheets', a)[1])

    def test_sector_outside_the_grid(self):
        a = Airport(self.folder(), SOUTH)
        for name in ('A9', 'C1', 'ZZ99'):
            with self.assertRaisesRegex(WorkspaceError, f'{name} is outside the grid. Sectors go from A1 to B4'):
                run(layout.COMMANDS, 'sheets', a, '--sector', name)
        self.assertFalse((a.root / 'out').exists())
        code, text = run(layout.COMMANDS, 'sheets', a, '--sector', 'b4')
        self.assertIn('B4', text)


class Missing(Case):
    def test_finds_the_apron_and_ignores_a_sliver(self):
        for where in PLACES:
            with self.subTest(where=where):
                a = Airport(self.folder(), where)
                a.geojson('official/survey.geojson', [a.box('wide', 'taxiway', -400, 59, 400, 76), a.box('ramp', 'apron', 100, 100, 130, 120),
                                                      a.box('shed', 'building', 200, 200, 260, 260)])
                code, text = run(layout.COMMANDS, 'missing', a)
                self.assertEqual(code, 0)
                self.assertIn('1 pieces', text)
                self.assertIn('checklist', text)
                found = json.loads((a.root / 'out' / 'missing.geojson').read_text())['features']
                lon, lat = found[0]['geometry']['coordinates'][0][0]
                self.assertLess(line(lat, lon, *a.at(115, 110))[0], 40)
                self.assertAlmostEqual(found[0]['properties']['area_m2'], 600, delta=5)
                self.assertTrue((a.root / 'out' / 'missing.png').is_file())


if __name__ == '__main__':
    unittest.main()
