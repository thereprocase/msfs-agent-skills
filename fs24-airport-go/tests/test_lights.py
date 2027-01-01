"""lights.py on the same made-up airports: the mistakes it must catch, and the one it must never make (a proposed light on pavement)."""
import math
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_layout import DATELINE, NORTH, PLACES, SOUTH, Airport, Case, layout, run  # noqa: E402
from fs24go import lights  # noqa: E402
from fs24go.core import Workspace, write_json, write_rows  # noqa: E402


def row(a, name, places, kind='taxiway edge', how='seen', color='blue', **more):
    return [dict(dict(row=name, order=i + 1, lat=a.at(e, n)[0], lon=a.at(e, n)[1], kind=kind, color=color, how=how, confidence='high', heading='', note=''), **more)
            for i, (e, n) in enumerate(places)]


def save(a, rows):
    write_rows(a.root / 'layout' / 'lights.csv', rows, lights.FIELDS)


def verdict(a):
    ws = Workspace(a.root)
    found, errors = lights.load(ws)
    more, warnings = lights.check(found, lights.Ground(layout.ground(ws)))
    return errors + more, warnings


# The taxiway lies from 60 to 75 m north; its lights stand 1 m outside, at 59 and 76.
NORTH_SIDE = [(e, 76) for e in range(-300, 301, 30)]


class Check(Case):
    def test_good_rows_are_quiet(self):
        for where in PLACES:
            with self.subTest(where=where):
                a = Airport(self.folder(), where)
                save(a, row(a, 'n', NORTH_SIDE) + row(a, 's', [(e, 59) for e in range(-300, 301, 30)]))
                self.assertEqual(verdict(a), ([], []))

    def test_double_across_two_rows(self):
        for where in PLACES:
            with self.subTest(where=where):
                a = Airport(self.folder(), where)
                save(a, row(a, 'n', NORTH_SIDE) + row(a, 'other', [(1.5, 76), (1.5, 100)]))
                errors, _ = verdict(a)
                self.assertEqual(len([e for e in errors if e.startswith('double') and 'row n ' in e and 'row other ' in e]), 1, errors)

    def test_pavement_mouth_runway_order_and_words(self):
        a = Airport(self.folder(), SOUTH)
        mouth = [(0, 40), (0, 68), (0, 90)]                   # the middle one stands on the taxiway
        save(a, row(a, 'm', mouth) + row(a, 'r', [(200, 10), (230, 10)]) + row(a, 'o', [(-300, 90), (-240, 90), (-270, 90), (-210, 90)])
             + row(a, 'w', [(300, 100)], kind='lamp', how='guessed') + row(a, 't', [(-500, 5)], kind='threshold', color='green'))
        errors, _ = verdict(a)
        text = '\n'.join(errors)
        self.assertIn('in front of a taxiway mouth: row m order 2', text)
        self.assertIn('on a runway: row r order 1', text)
        self.assertIn('out of order: row o', text)
        self.assertIn('unknown kind "lamp"', text)
        self.assertIn('unknown how "guessed"', text)
        self.assertNotIn('row t', text)
        code, out = run(lights.COMMANDS, 'lights-check', a)
        self.assertEqual(code, 1)
        self.assertIn('seen 10', out)

    def test_gaps_and_skipped_light(self):
        a = Airport(self.folder(), NORTH)
        save(a, row(a, 'skip', [(e, 76) for e in (-300, -270, -240, -180, -150)]) + row(a, 'wide', [(e, 59) for e in (0, 30, 130, 160)])
             + row(a, 'curve', [(e, 110) for e in (0, 12, 24, 54, 84)]))
        _, warnings = verdict(a)
        text = '\n'.join(warnings)
        self.assertIn('row skip between order 3 and 4', text)
        self.assertIn('row wide between order 2 and 3', text)
        self.assertNotIn('curve', text)


class Fix(Case):
    def test_proposals_only_beside_a_straight_edge(self):
        for where in PLACES:
            with self.subTest(where=where):
                a = Airport(self.folder(), where)
                save(a, row(a, 'straight', [(e, 76) for e in (-300, -270, -240, -150, -120)])
                     # across the runway, across the taxiway, and far out on the grass: none of these may be filled
                     + row(a, 'across', [(350, -60), (350, -30), (350, 30), (350, 60)])
                     + row(a, 'far', [(e, 300) for e in (0, 30, 130, 160)]))
                before = (a.root / 'layout' / 'lights.csv').read_bytes()
                code, out = run(lights.COMMANDS, 'lights-check', a, '--fix-gaps')
                self.assertEqual((a.root / 'layout' / 'lights.csv').read_bytes(), before)
                new = Workspace(a.root).rows('out', 'lights-proposed.csv')
                self.assertEqual([r['row'] for r in new], ['straight', 'straight'], out)
                for r, e in zip(new, (-210, -180)):
                    u, v = a.frame.uv(float(r['lat']), float(r['lon']))
                    self.assertLess(math.hypot(u - e, v - 76), .05)
                    self.assertEqual(r['how'], 'rule')
                self.assertIn('no proposal', out)

    def test_never_on_pavement_when_the_edge_bulges(self):
        a = Airport(self.folder(), DATELINE)
        a.geojson('layout/pavement.geojson', [a.box('taxi-a', 'taxiway', -400, 60, 400, 75), a.box('bulge', 'apron', -40, 75, 40, 90)])
        save(a, row(a, 'n', [(e, 76) for e in (-120, -90, -60, 60, 90, 120)]))
        _, out = run(lights.COMMANDS, 'lights-check', a, '--fix-gaps')
        self.assertEqual(Workspace(a.root).rows('out', 'lights-proposed.csv'), [])
        self.assertIn('pavement', out)


class Xml(Case):
    def test_one_vertex_for_each_light(self):
        a = Airport(self.folder(), SOUTH)
        save(a, row(a, 'n', NORTH_SIDE) + row(a, 'g', [(0, 56), (0, 79)], kind='guard light', color='amber', heading='180')
             + row(a, 'rw', [(0, 17), (60, 17)], kind='runway edge', color='white'))
        airport = Workspace(a.root).airport
        write_json(a.root / 'airport.json', dict(airport, light_presets={'guard light': 'MY_GUARD'}))
        code, out = run(lights.COMMANDS, 'lights-xml', a)
        self.assertEqual(code, 0, out)
        root = ET.parse(a.root / 'out' / 'edge-lights.xml').getroot()
        rows = {e.get('preset'): e for e in root.findall('EdgeLights')}
        self.assertEqual(set(rows), {'DEFAULT_TAXI_EDGE', 'MY_GUARD'})
        self.assertEqual(rows['MY_GUARD'].get('heading'), '180')
        self.assertEqual({e.get('snapToVertices') for e in rows.values()}, {'TRUE'})
        vertices = root.findall('.//Vertex')
        self.assertEqual(len(vertices), len(NORTH_SIDE) + 2)
        first = a.at(*NORTH_SIDE[0])
        found = rows['DEFAULT_TAXI_EDGE'].find('Vertex')
        self.assertAlmostEqual(float(found.get('lat')), first[0], places=7)
        self.assertAlmostEqual(float(found.get('lon')), first[1], places=7)
        self.assertIn('runway', out)


class Sketch(Case):
    def test_default_places_and_places_by_name(self):
        for where in (SOUTH, DATELINE):
            with self.subTest(where=where):
                a = Airport(self.folder(), where)
                save(a, row(a, 'n', NORTH_SIDE))
                _, out = run(lights.COMMANDS, 'lights-sketch', a)
                for name in ('end-09', 'end-27', 'most-lights'):
                    self.assertTrue((a.root / 'out' / 'lights' / f'{name}.png').is_file(), out)
                lat, lon = a.at(0, 76)
                _, out = run(lights.COMMANDS, 'lights-sketch', a, '--at', f'{lat},{lon}', '--at', '0,76', '--unit', 'm',
                             '--compare', a.root / 'layout' / 'lights.csv')
                # Both ways of naming the place show the same lights.
                counts = [line.split(': ')[1] for line in out.splitlines()]
                self.assertEqual(counts, ['11 seen, 0 other'] * 2)


if __name__ == '__main__':
    unittest.main()
