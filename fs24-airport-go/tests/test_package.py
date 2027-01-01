"""package.py on small made-up airports: the files it writes, what it refuses, and the SDK's own schema when it is installed."""
import json
import math
import struct
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_layout import DATELINE, NORTH, PLACES, SOUTH, Airport, Case, run  # noqa: E402
from fs24go import airport_xml, package  # noqa: E402
from fs24go.core import WorkspaceError, find_program, line, read_json, write_json, write_rows  # noqa: E402
from fs24go.lights import FIELDS  # noqa: E402

SCHEMA = Path('C:/MSFS 2024 SDK/Tools/bin/bglcomp.xsd')
GUID = '{11111111-2222-3333-4444-555555555555}'
# Prints every complaint of the schema and nothing else.
CHECK = '''
$s = New-Object System.Xml.XmlReaderSettings
$s.ValidationType = 'Schema'
$s.ValidationFlags = 'ReportValidationWarnings'
[void]$s.Schemas.Add($null, $env:CHECK_SCHEMA)
# Output of a handler is lost, so the messages are collected.
$global:found = New-Object System.Collections.ArrayList
$s.add_ValidationEventHandler({ param($o, $e) [void]$global:found.Add($e.Message) })
foreach ($f in $env:CHECK_FILES.Split('|')) { $r = [System.Xml.XmlReader]::Create($f, $s); while ($r.Read()) {}; $r.Close() }
$global:found | Select-Object -Unique -First 40
Write-Output 'done'
'''


def complaints(*files):
    import os
    done = subprocess.run([find_program('powershell'), '-NoProfile', '-NonInteractive', '-Command', CHECK], capture_output=True, text=True, timeout=50,
                          env={**os.environ, 'CHECK_SCHEMA': str(SCHEMA), 'CHECK_FILES': '|'.join(map(str, files))})
    lines = done.stdout.strip().splitlines()
    return lines[:-1] if lines[-1:] == ['done'] else [done.stdout + done.stderr]


class Made(Case):
    def airport(self, where=SOUTH, **more):
        a = Airport(self.folder(), where)
        self.change(a, elevation_m=102.5, **more)
        return a

    def change(self, a, **more):
        write_json(a.root / 'airport.json', dict(read_json(a.root / 'airport.json'), **more))

    def rows(self, a, **more):
        from fs24go.core import Workspace
        rows = [dict(r, **more) for r in Workspace(a.root).rows('layout', 'runways.csv')]
        write_rows(a.root / 'layout' / 'runways.csv', rows)

    def runway_name(self, a):
        from fs24go.core import Workspace
        return Workspace(a.root).rows('layout', 'runways.csv')[0]['name']

    def make(self, a, *args):
        code, out = run(package.COMMANDS, 'package', a, *args)
        self.assertEqual(code, 0)
        return out

    def parsed(self, a, name='fs24-test', folder='project'):
        return ET.parse(a.root / folder / 'PackageSources' / 'scenery' / f'{name}.xml').getroot().find('Airport')

    def full(self, where=SOUTH):
        """An airport with one of everything."""
        a = self.airport(where)
        self.rows(a, displaced1_m=100, edge_lights='MEDIUM', markings='precision')
        write_rows(a.root / 'layout' / 'runway-profile.csv', [dict(runway=self.runway_name(a), ratio=r, height_m=h) for r, h in ((0, 100), (.4, 103.5), (1, 102))])
        hole = a.box('ramp', 'apron', -100, 90, 100, 190, surface='concrete:plates')
        hole['geometry']['coordinates'] += a.box('', '', -20, 120, 20, 160)['geometry']['coordinates']
        a.geojson('layout/pavement.geojson', [hole, a.box('a', 'taxiway', -400, 60, 400, 75), a.box('g', 'grass', 200, 90, 250, 140),
                                              a.box('h', 'building', 300, 90, 320, 120), a.box('r', 'runway', -500, -15, 500, 15)])
        a.geojson('layout/lines.geojson', [
            {'type': 'Feature', 'properties': dict(ref=kind, kind=kind), 'geometry': {'type': 'LineString', 'coordinates': [list(a.at(e, 67))[::-1] for e in (-300, 0, 300)]}}
            for kind in ('center', 'hold', 'edge', 'stand', 'other')])
        light = dict(how='seen', confidence='', heading='', note='')
        write_rows(a.root / 'layout' / 'lights.csv',
                   [dict(light, row='n', order=i, lat=a.at(e, 76)[0], lon=a.at(e, 76)[1], kind='taxiway edge', color='blue') for i, e in enumerate((0, 30, 60))]
                   + [dict(light, row='g', order=i, lat=a.at(e, 57)[0], lon=a.at(e, 57)[1], kind='guard light', color='amber', heading='180') for i, e in enumerate((5, 20))]
                   + [dict(light, row='rw', order=1, lat=a.at(0, 17)[0], lon=a.at(0, 17)[1], kind='runway edge', color='white')], FIELDS)

        def spot(name, e, n, **more):
            return dict(id=name, lat=a.at(e, n)[0], lon=a.at(e, n)[1], **more)
        write_json(a.root / 'layout' / 'taxi.json', dict(
            points=[spot('r1', 0, 0), spot('h1', 0, 40, hold=True), spot('a1', 0, 67)],
            stands=[spot('s1', 0, 100, heading=180, radius_m=12)],
            paths=[{'from': 'r1', 'to': 'h1', 'name': 'A'}, {'from': 'h1', 'to': 'a1', 'name': 'A', 'width_m': 18}, {'from': 's1', 'to': 'a1'},
                   {'from': 'r1', 'to': 'r1', 'runway': '09/27'}]))
        models = a.root / 'buildings' / 'east' / 'msfs' / 'hall'
        models.mkdir(parents=True)
        (models / 'hall.xml').write_text(f'<ModelInfo version="1.1" guid="{GUID}"><LODS><LOD ModelFile="hall_LOD00.gltf"/></LODS></ModelInfo>')
        (models / 'hall_LOD00.gltf').write_text('{}')
        write_json(a.root / 'buildings' / 'east' / 'placements.json',
                   [dict(file='hall.glb', lat=a.at(310, 100)[0], lon=a.at(310, 100)[1], heading_true=30), dict(file='hut.glb', lat=a.at(350, 100)[0], lon=a.at(350, 100)[1])])
        return a


class Runway(Made):
    def test_ends_heading_and_starts(self):
        for where in PLACES:
            with self.subTest(where=where):
                a = self.airport(where)
                self.rows(a, displaced2_m=80)
                self.make(a, '--only', 'runways')
                airport = self.parsed(a)
                self.assertEqual((airport.get('ident'), airport.get('alt'), airport.get('altType')), ('TEST', '102.50', 'GEOID'))
                self.assertEqual(airport.find('DeleteAirport').get('deleteAllRunways'), 'TRUE')
                r = airport.find('Runway')
                self.assertEqual((r.get('number'), r.get('designator'), r.get('surface')), ('9', 'NONE', 'ASPHALT'))
                self.assertAlmostEqual(float(r.get('length')), 1000, delta=.01)
                self.assertAlmostEqual(float(r.get('heading')), 90, delta=.01)
                e, n = a.frame.en(float(r.get('lat')), float(r.get('lon')))
                self.assertLess(math.hypot(e, n), .01)
                self.assertEqual([(t.get('end'), t.get('length')) for t in r.findall('OffsetThreshold')], [('SECONDARY', '80.00')])
                starts = {s.get('end'): s for s in r.findall('RunwayStart')}
                for end, e0, heading in (('PRIMARY', -455, 90), ('SECONDARY', 455, 270)):
                    e, n = a.frame.en(float(starts[end].get('lat')), float(starts[end].get('lon')))
                    self.assertLess(math.hypot(e - e0, n), .05)
                    self.assertAlmostEqual(float(starts[end].get('heading')), heading, delta=.01)
                self.assertGreater(float(airport.get('airportTestRadius')), 500)

    def test_profile(self):
        """Without heights along it, the simulator flattens the land around a runway."""
        a = self.airport()
        self.assertIn('NO HEIGHT PROFILE', self.make(a, '--only', 'runways'))
        name = self.runway_name(a)
        file = a.root / 'layout' / 'runway-profile.csv'
        write_rows(file, [dict(runway=name, ratio=r, height_m=h) for r, h in ((1, 110), (0, 100), (.5, 102))])
        self.assertNotIn('NO HEIGHT PROFILE', self.make(a, '--only', 'runways'))
        r = self.parsed(a).find('Runway')
        self.assertEqual([x.tag for x in r][:4], ['RunwayDeformation'] * 3 + ['Markings'])
        self.assertEqual([(float(x.get('ratio')), float(x.get('alt')), x.get('altType')) for x in r.findall('RunwayDeformation')],
                         [(0, 100, 'GEOID'), (.5, 102, 'GEOID'), (1, 110, 'GEOID')])
        self.assertEqual((float(r.get('alt')), r.get('falloff')), (102, '30'))
        self.assertEqual([round(float(x.get('alt')), 2) for x in r.findall('RunwayStart')], [100.18, 109.28])
        for bad in ([(0, 100), (.9, 101)], [(0, 100), (0, 101), (1, 102)], [(0, 100), (2, 101)], [(0, 'x'), (1, 101)], [(0, 100), (1, '')]):
            write_rows(file, [dict(runway=name, ratio=r, height_m=h) for r, h in bad])
            with self.subTest(bad=bad), self.assertRaises(WorkspaceError):
                self.make(a, '--only', 'runways')
        write_rows(file, [dict(runway='27/09', ratio=r, height_m=100) for r in (0, 1)])
        with self.assertRaisesRegex(WorkspaceError, 'same end first'):
            self.make(a, '--only', 'runways')

    def test_profile_from_terrain(self):
        from fs24go import layout
        for where in PLACES:
            with self.subTest(where=where):
                a = self.airport(where)
                # Ground that rises by 1 m per 100 m toward the east.
                step, half = 10.0, 800.0
                u, v = np.meshgrid(np.arange(-half, half + 1, step), np.arange(-half, half + 1, step))
                t = a.frame.uv(*a.at(100, 0))
                np.save(a.root / 't.npy', 102.5 + (u * t[0] + v * t[1]) / 100 / 100)
                write_json(a.root / 't.json', dict(u0=-half, v0=-half, step=step))
                self.change(a, terrain=dict(file='t.npy'))
                code, out = run(layout.COMMANDS, 'runway-profile', a)
                self.assertEqual(code, 0)
                self.make(a, '--only', 'runways')
                r = self.parsed(a).find('Runway')
                points = [float(x.get('alt')) for x in r.findall('RunwayDeformation')]
                self.assertAlmostEqual(points[0], 97.5, delta=.02)
                self.assertAlmostEqual(points[-1], 107.5, delta=.02)
                with self.assertRaisesRegex(WorkspaceError, '--force'):
                    run(layout.COMMANDS, 'runway-profile', a)
                self.change(a, elevation_m=336)
                with self.assertRaisesRegex(WorkspaceError, 'feet or meters'):
                    run(layout.COMMANDS, 'runway-profile', a, '--force')
                self.change(a, elevation_m=102.5)
                write_json(a.root / 't.json', dict(u0=0, v0=0, step=step))
                with self.assertRaisesRegex(WorkspaceError, 'does not cover'):
                    run(layout.COMMANDS, 'runway-profile', a, '--force')

    def test_names(self):
        for name, ends in (('09/27', [('9', 'NONE'), ('27', 'NONE')]), ('18L/36R', [('18', 'LEFT'), ('36', 'RIGHT')]), ('N/S', [('NORTH', 'NONE'), ('SOUTH', 'NONE')]),
                           ('04W/22W', [('4', 'WATER'), ('22', 'WATER')]), ('H1', None), ('37/19', None), ('00/18', None), ('09', None), ('/', None), ('', None)):
            self.assertEqual(airport_xml.runway_ends(name), ends, name)

    def test_paint(self):
        a = self.airport()
        self.rows(a, surface='TURF')
        self.make(a, '--only', 'runways')
        r = self.parsed(a).find('Runway')
        self.assertEqual((r.get('surface'), r.find('Markings').get('ident')), ('GRASS', 'FALSE'))
        self.rows(a, surface='ASPH-G', markings='precision')
        self.change(a, paint_style='faa', surfaces={'asphalt': GUID})
        out = self.make(a)
        r = self.parsed(a).find('Runway')
        m = r.find('Markings')
        self.assertEqual([m.get(k) for k in ('ident', 'precision', 'leadingZeroIdent', 'alternateThreshold')], ['TRUE', 'TRUE', 'FALSE', 'FALSE'])
        self.assertEqual(r.get('surface'), GUID)
        self.assertNotIn('style', out)

    def test_words_for_surfaces(self):
        class Ws:
            airport = {}
        for text, name in (('asphalt', 'ASPHALT'), ('CON', 'CONCRETE'), ('concrete:plates', 'CONCRETE'), ('GRE', 'DIRT'), ('GRS', 'GRASS'), ('GVL', 'GRAVEL'),
                           ('unpaved', 'DIRT'), ('paved', 'ASPHALT'), ('', 'ASPHALT')):
            notes = []
            self.assertEqual(airport_xml.surface(Ws, text, notes)[1], name, text)
            self.assertEqual(notes, [])
        self.assertEqual(airport_xml.surface(Ws, 'xyz', notes)[1], 'ASPHALT')
        self.assertIn('"xyz" is not known', notes[0])

    def test_refusals_write_nothing(self):
        a = self.airport()
        for change, message in ((dict(elevation_m=''), 'elevation_m'), (dict(elevation_m='nan'), 'elevation_m'), (dict(package={'name': 'One'}), 'package name'),
                                (dict(paint_style='mine'), 'paint_style')):
            keep = (a.root / 'airport.json').read_bytes()
            self.change(a, **change)
            with self.assertRaisesRegex(WorkspaceError, message):
                self.make(a)
            (a.root / 'airport.json').write_bytes(keep)
        for change, message in ((dict(width_m=''), 'width_m'), (dict(displaced1_m=600, displaced2_m=600), 'displaced'), (dict(markings='some'), 'markings'),
                                (dict(edge_lights='BRIGHT'), 'edge_lights'), (dict(name='H1'), 'no runway')):
            keep = (a.root / 'layout/runways.csv').read_bytes()
            self.rows(a, **change)
            with self.assertRaisesRegex(WorkspaceError, message):
                self.make(a)
            (a.root / 'layout/runways.csv').write_bytes(keep)
        self.assertFalse((a.root / 'project').exists())

    def test_swapped_ends_are_told(self):
        a = self.airport()
        self.rows(a, name='27/09')
        self.assertIn('SWAPPED', self.make(a))


class Everything(Made):
    def test_counts_and_places(self):
        a = self.full()
        out = self.make(a)
        airport = self.parsed(a)
        aprons = airport.findall('Aprons/Apron')
        by = {n: [x for x in aprons if x.get('displayName') == n] for n in ('ramp', 'a', 'g', 'h', 'r')}
        self.assertEqual([len(by[n]) for n in ('ramp', 'a', 'g', 'h', 'r')], [2, 1, 1, 0, 0])
        self.assertEqual((by['ramp'][0].get('surface'), by['g'][0].get('surface'), by['g'][0].get('priority')), ('CONCRETE', 'GRASS', '-1'))
        from shapely.geometry import Point, Polygon
        pieces = [Polygon([a.frame.en(float(v.get('lat')), float(v.get('lon'))) for v in x]) for x in by['ramp']]
        self.assertAlmostEqual(sum(p.area for p in pieces), 200 * 100 - 40 * 40, delta=.5)
        self.assertFalse(any(p.contains(Point(5, 140)) for p in pieces))
        self.assertEqual([x.get('type') for x in airport.findall('PaintedElements/PaintedLine')], ['DEFAULT', 'HOLD_SHORT_FORWARD', 'EDGE_LINE_SOLID', 'DEFAULT'])
        self.assertIn('1 lines not written', out)

    def test_every_light_preset_is_defined(self):
        a = self.full()
        self.make(a)
        airport = self.parsed(a)
        self.assertEqual(len(airport.findall('ApronEdgeLights/EdgeLights/Vertex')), 5)
        used = {x.get('preset') for x in airport.findall('ApronEdgeLights/EdgeLights')}
        self.assertEqual(used, {'TEST_TAXI_EDGE', 'TEST_GUARD'})
        self.assertEqual({x.get('name'): len(x) for x in airport.findall('LightPreset')}, {'TEST_TAXI_EDGE': 1, 'TEST_GUARD': 2})
        # The package tool stops at "255,180,0" (C2031), and the schema does not notice.
        for x in airport.findall('LightPreset/Light'):
            for key in ('color', 'direction', 'relativePosition'):
                self.assertRegex(x.get(key), r'^-?[\d.]+, -?[\d.]+, -?[\d.]+$')
        self.change(a, light_presets={'blue': 'DEFAULT_TAXI_EDGE', 'guard light': 'MY_GUARD'})
        self.make(a)
        airport = self.parsed(a)
        self.assertEqual({x.get('preset') for x in airport.findall('ApronEdgeLights/EdgeLights')}, {'DEFAULT_TAXI_EDGE', 'MY_GUARD'})
        self.assertEqual([x.get('name') for x in airport.findall('LightPreset')], ['MY_GUARD'])

    def test_taxi_graph(self):
        a = self.full()
        self.assertNotIn('NO TAXI ROUTES', self.make(a))
        airport = self.parsed(a)
        places = [int(x.get('index')) for x in airport if x.tag in ('TaxiwayPoint', 'TaxiwayParking')]
        self.assertEqual(places, [0, 1, 2, 3])
        self.assertEqual([x.get('type') for x in airport.findall('TaxiwayPoint')], ['NORMAL', 'HOLD_SHORT_NO_DRAW', 'NORMAL'])
        names = {x.get('index'): x.get('name') for x in airport.findall('TaxiName')}
        paths = airport.findall('TaxiwayPath')
        self.assertEqual([x.get('type') for x in paths], ['TAXI', 'TAXI', 'PARKING', 'RUNWAY'])
        self.assertEqual([names.get(x.get('name')) for x in paths], ['A', 'A', '', None])
        self.assertEqual((paths[2].get('start'), paths[2].get('end')), ('2', '3'))
        self.assertEqual((paths[3].get('number'), paths[3].get('name')), ('9', None))
        graph = read_json(a.root / 'layout/taxi.json')
        for change, message in ((dict(paths=[{'from': 'r1', 'to': 'gone'}]), '"gone"'), (dict(stands=[dict(graph['stands'][0], id='r1')]), 'nothing else'),
                                (dict(points={}), 'lists'), (dict(paths=[{'from': 'r1', 'to': 'h1', 'name': 'TOOLONGNAME'}]), 'longer than 8')):
            write_json(a.root / 'layout/taxi.json', dict(graph, **change))
            with self.assertRaisesRegex(WorkspaceError, message):
                self.make(a)
        (a.root / 'layout/taxi.json').unlink()
        self.assertIn('NO TAXI ROUTES', self.make(a))
        self.assertIsNone(self.parsed(a).find('TaxiwayPath'))

    def test_the_example_in_the_documentation(self):
        text = (Path(__file__).resolve().parents[1] / 'references' / 'workspace.md').read_text(encoding='utf-8')
        graph = json.loads(text.split('## layout/taxi.json')[1].split('```json')[1].split('```')[0])
        a = self.airport((50.0, 8.0))
        write_json(a.root / 'layout/taxi.json', graph)
        out = self.make(a)
        self.assertIn('4 taxi points, 1 stands, 4 taxi paths', out)
        self.assertNotIn('no path leads', out)

    def test_models(self):
        a = self.full()
        out = self.make(a)
        self.assertIn('1 buildings NOT in the package', out)
        self.assertIn('east/hut', out)
        project = a.root / 'project'
        self.assertTrue((project / 'PackageSources/ModelLib/east/hall/hall_LOD00.gltf').is_file())
        self.assertIn('<Type Version="1">ModelLib</Type>', (project / 'PackageDefinitions/fs24-test.xml').read_text())
        item = ET.parse(project / 'PackageSources/scenery/objects.xml').getroot().find('SceneryObject')
        self.assertEqual((item.find('LibraryObject').get('name'), float(item.get('heading'))), (GUID, 210))
        self.change(a, model_turn=0)
        self.make(a)
        self.assertEqual(float(ET.parse(project / 'PackageSources/scenery/objects.xml').getroot().find('SceneryObject').get('heading')), 30)
        (a.root / 'buildings/east/msfs/hall/hall_LOD00.gltf').unlink()
        with self.assertRaisesRegex(WorkspaceError, 'hall_LOD00.gltf is missing'):
            self.make(a)

    def test_only_runways_is_small(self):
        a = self.full()
        self.make(a, '--only', 'runways')
        self.assertEqual({x.tag for x in self.parsed(a)}, {'DeleteAirport', 'Runway'})
        self.assertNotIn('ModelLib', (a.root / 'project/PackageDefinitions/fs24-test.xml').read_text())
        self.assertFalse((a.root / 'project/PackageSources/scenery/objects.xml').exists())


class Box(Made):
    def test_faces_point_outward(self):
        files = package.box_model('b')
        gltf, data = json.loads(files['b_LOD00.gltf']), files['b_LOD00.bin']
        self.assertEqual(gltf['buffers'][0]['byteLength'], len(data))

        def read(i, form):
            view = gltf['bufferViews'][gltf['accessors'][i]['bufferView']]
            self.assertEqual(view['byteOffset'] % 4, 0)
            return np.array(struct.unpack_from(f'<{view["byteLength"] // struct.calcsize(form)}{form}', data, view['byteOffset']))
        low, high = [], []
        for mesh in gltf['meshes']:
            part = mesh['primitives'][0]
            points, normal = read(part['attributes']['POSITION'], 'f').reshape(-1, 3), read(part['attributes']['NORMAL'], 'f').reshape(-1, 3)[0]
            for t in points[read(part['indices'], 'H')].reshape(-1, 3, 3):
                cross = np.cross(t[1] - t[0], t[2] - t[0])
                self.assertGreater(cross @ normal, 0, mesh['name'])
                self.assertAlmostEqual(abs(cross @ normal), np.linalg.norm(cross))
            self.assertGreater((points.mean(0) - (0, 5, 0)) @ normal, 4.9, mesh['name'])
            low.append(points.min(0)), high.append(points.max(0))
        self.assertEqual((np.min(low, 0).tolist(), np.max(high, 0).tolist()), ([-5, 0, -5], [5, 10, 5]))

    def test_stands_beside_the_runway(self):
        a = self.airport()
        self.assertIn('test box', self.make(a, '--only', 'runways', '--test-box'))
        item = ET.parse(a.root / 'project/PackageSources/scenery/objects.xml').getroot().find('SceneryObject')
        e, n = a.frame.en(float(item.get('lat')), float(item.get('lon')))
        self.assertLess(math.hypot(e, n + 45), .05)                         # eastbound runway, 30 m wide: 45 m to the right is south
        model = ET.parse(a.root / 'project/PackageSources/ModelLib/fs24-test-test-box/fs24-test-test-box.xml').getroot()
        self.assertEqual(model.get('guid'), item.find('LibraryObject').get('name'))


class Folder(Made):
    def test_never_over_the_work_of_others(self):
        a = self.airport()
        other = Path(self.folder())
        (other / 'notes.txt').write_text('mine')
        with self.assertRaisesRegex(WorkspaceError, 'not made by this command'):
            self.make(a, '--out', other)
        self.assertEqual([f.name for f in other.iterdir()], ['notes.txt'])
        with self.assertRaisesRegex(WorkspaceError, 'not made by this command'):
            self.make(a, '--out', a.root)

    def test_changed_files_are_kept_without_force(self):
        a = self.airport()
        self.make(a)
        file = a.root / 'project/PackageSources/scenery/fs24-test.xml'
        (a.root / 'project/Packages').mkdir()
        (a.root / 'project/Packages/built.bgl').write_text('x')
        self.make(a)
        file.write_text('<edited/>')
        with self.assertRaisesRegex(WorkspaceError, 'changed since'):
            self.make(a)
        self.assertEqual(file.read_text(), '<edited/>')
        self.make(a, '--force')
        self.assertIsNotNone(self.parsed(a))
        self.assertTrue((a.root / 'project/Packages/built.bgl').is_file())

    def test_things_that_went_away(self):
        a = self.airport()
        self.make(a, '--test-box')
        self.make(a)
        project = a.root / 'project'
        self.assertFalse((project / 'PackageSources/ModelLib/fs24-test-test-box/fs24-test-test-box.xml').exists())
        self.assertEqual(len(ET.parse(project / 'PackageSources/scenery/objects.xml').getroot()), 0)

    def test_marker_cannot_reach_out(self):
        a = self.airport()
        project, victim = a.root / 'project', a.root / 'layout' / 'runways.csv'
        write_json(project / package.MARKER, dict(files={'../layout/runways.csv': '0'}))
        with self.assertRaisesRegex(WorkspaceError, 'damaged'):
            self.make(a, '--force')
        self.assertTrue(victim.is_file())


@unittest.skipUnless(SCHEMA.is_file() and find_program('powershell'), 'the MSFS 2024 SDK is not installed')
class Schema(Made):
    def test_valid_by_the_sdk(self):
        files = []
        for where in (SOUTH, DATELINE, NORTH):
            a = self.full(where)
            self.make(a, '--test-box')
            files += sorted((a.root / 'project/PackageSources/scenery').glob('*.xml'))
            self.make(a, '--only', 'runways', '--out', a.root / 'small')
            files += sorted((a.root / 'small/PackageSources/scenery').glob('*.xml'))
        self.assertEqual(len(files), 9)
        self.assertEqual(complaints(*files), [])

    def test_the_check_finds_mistakes(self):
        a = self.airport()
        self.make(a)
        file = a.root / 'project/PackageSources/scenery/fs24-test.xml'
        file.write_text(file.read_text(encoding='utf-8').replace('altType="GEOID"', 'altType="MOON"'), encoding='utf-8')
        self.assertTrue(complaints(file))


if __name__ == '__main__':
    unittest.main()
