"""Workspaces and files from somebody else: nothing of theirs may run, leave the folder, overwrite work or slip past the privacy scan."""
import contextlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from fs24go import lamps, layout, lights, project  # noqa: E402
from fs24go.core import Workspace, WorkspaceError, find_program, number, write_json, write_text  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / 'ws'
        self.airport(private_words=['Zoë'])

    def airport(self, **more):
        write_json(self.root / 'airport.json', dict(ident='XXXX', name='Test', lat=-33.0, lon=151.0, **more))

    def scan(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = project.run_scan(SimpleNamespace(ws=self.root, all=False))
        return code, out.getvalue()


class Programs(Case):
    def test_a_program_in_the_project_is_never_taken(self):
        name = 'tool.exe' if os.name == 'nt' else 'tool'
        planted = self.root / name
        planted.write_bytes(b'')
        planted.chmod(0o755)
        before, here = os.environ['PATH'], os.getcwd()
        self.addCleanup(os.environ.__setitem__, 'PATH', before)
        self.addCleanup(os.chdir, here)
        os.environ['PATH'] = str(self.root)
        self.assertIsNone(find_program('tool', self.root))
        self.assertIsNotNone(find_program('tool'))                       # found when the folder is not a project
        os.chdir(self.root)
        self.assertIsNone(find_program('tool'))

    @unittest.skipUnless(shutil.which('git'), 'git is not installed')
    def test_git_settings_of_the_project_do_not_run(self):
        git = lambda *a: subprocess.run(['git', '-C', str(self.root), *a], check=True, capture_output=True)
        git('init', '-q')
        marker = self.root.parent / 'ran'
        hook = self.root.parent / 'hook.sh'
        hook.write_text(f'#!/bin/sh\ntouch "{marker.as_posix()}"\n', newline='\n')
        hook.chmod(0o755)
        git('config', 'core.fsmonitor', hook.as_posix())
        subprocess.run(['git', '-C', str(self.root), 'ls-files', '--others'], capture_output=True)
        self.assertTrue(marker.exists(), 'the trap itself does not work, so this test proves nothing')
        marker.unlink()
        self.scan()
        self.assertFalse(marker.exists())


class Paths(Case):
    def test_files_stay_in_the_workspace(self):
        write_json(self.root.parent / 'secret.json', {})
        ws = Workspace(self.root)
        self.assertEqual(ws.inside('layout', '..', 'a.json'), self.root / 'a.json')
        for bad in ('../secret.json', str(self.root.parent / 'secret.json'), r'\\host\share\x.jpg', '//host/share/x.jpg'):
            with self.assertRaises(WorkspaceError, msg=bad):
                ws.inside(bad)

    def test_pictures_and_models_outside_are_refused(self):
        self.airport(pictures=dict(sim=dict(file='../x.png')))
        with self.assertRaisesRegex(WorkspaceError, 'outside'):
            Workspace(self.root).pictures()
        write_json(self.root / 'buildings' / 'a' / 'placements.json', [dict(file='../../../x.glb', lat=-33, lon=151)])
        with self.assertRaisesRegex(WorkspaceError, 'outside'):
            lamps.load_models(Workspace(self.root))

    def test_bad_airport_files(self):
        for text in ('5', '[]', '{"ident":"X","name":"n","lat":"a","lon":1}', '{"ident":"X","name":"n","lat":NaN,"lon":1}', '{"ident":"X","name":"n","lat":91,"lon":1}'):
            write_text(self.root / 'airport.json', text)
            with self.assertRaises(WorkspaceError, msg=text):
                Workspace(self.root)
        for value in ('nan', 'inf', '1e12', 'x', None):
            with self.assertRaises(WorkspaceError):
                number(value, 'width', 1, 200)


class NothingIsOverwritten(Case):
    def test_airport_file_survives_lights_xml(self):
        write_text(self.root / 'layout' / 'lights.csv', 'row,order,lat,lon,kind,color,how,confidence,heading,note\nA,1,-33.0,151.0,taxiway edge,blue,seen,,,\n'
                   'A,2,-33.0003,151.0,taxiway edge,blue,seen,,,\n')
        target = self.root / 'airport.xml'
        write_text(target, '<FSData><Airport/></FSData>')
        ask = SimpleNamespace(ws=self.root, out=str(target), all_kinds=False)
        with self.assertRaisesRegex(WorkspaceError, 'another name'):
            lights.run_xml(ask)
        self.assertIn('<Airport/>', target.read_text())
        ask.out = str(self.root / 'edge.xml')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual([lights.run_xml(ask), lights.run_xml(ask)], [0, 0])        # its own output may be made again

    def test_register_with_a_loose_comma(self):
        text = 'id,what,date,from,rights,used_for,file\na,one, two,,,,,x\n'
        write_text(self.root / 'sources.csv', text)
        with self.assertRaisesRegex(WorkspaceError, 'line 2'):
            layout.register(Workspace(self.root), dict(id='b'))
        self.assertEqual((self.root / 'sources.csv').read_text(), text)

    def test_outlines_are_kept_without_force(self):
        mine = self.root / 'official' / 'osm-pavement.geojson'
        write_text(mine, 'mine')
        write_json(self.root / 'osm.json', dict(elements=[]))
        with self.assertRaisesRegex(WorkspaceError, '--force'):
            layout.run_bootstrap(SimpleNamespace(ws=self.root, ourairports=None, osm=str(self.root / 'osm.json'), force=False, query=False, ident=None,
                                                 assume_widths=True, radius=3000))
        self.assertEqual(mine.read_text(), 'mine')


class Privacy(Case):
    def found(self, name, data):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        code, out = self.scan()
        file.unlink()
        return code == 1 and name.split('/')[0] in out

    def test_other_ways_to_write_a_word(self):
        self.airport()
        write_text(self.root / 'local' / 'private.txt', 'Zoë\n')
        self.assertEqual(self.scan()[0], 0)
        chunk = json.dumps(dict(asset=dict(copyright='someone@firm.co.nz'))).encode()
        glb = b'glTF' + struct.pack('<II', 2, 20 + len(chunk)) + struct.pack('<I', len(chunk)) + b'JSON' + chunk
        for name, data in (('a.json', json.dumps('by Zoë').encode()), ('b.md', unicodedata.normalize('NFD', 'by Zoë').encode()),
                           ('c.txt', 'written by Zoë today'.encode('utf-16-le')), ('d.txt', 'written by Zoë today'.encode('utf-16-be')),
                           ('e.md', '/home/łukasz/x'.encode()), ('f.md', b'/root/keys'), ('g.glb', glb)):
            self.assertTrue(self.found(name, data), name)

    def test_packed_files_are_named(self):
        (self.root / 'a.zip').write_bytes(b'PK\3\4')
        self.assertIn('NOT checked inside, open them yourself: a.zip', self.scan()[1])

    @unittest.skipUnless(shutil.which('git'), 'git is not installed')
    def test_repository_inside_the_repository(self):
        for folder in (self.root, self.root / 'vendor'):
            subprocess.run(['git', 'init', '-q', str(folder)], check=True, capture_output=True)
        self.assertTrue(self.found('vendor/x.md', 'by Zoë'.encode()))


class TwoOfAKind(Case):
    def test_each_placement_keeps_its_own_lamps(self):
        import trimesh
        box = trimesh.creation.box((20, 6, 20))
        box.apply_translation((0, 3, 0))
        folder = self.root / 'buildings' / 'north'
        folder.mkdir(parents=True)
        box.export(folder / 'hangar.glb')
        write_json(folder / 'placements.json', [dict(file='hangar.glb', lat=-33.0, lon=151.0), dict(file='hangar.glb', lat=-33.001, lon=151.0)])
        models = lamps.load_models(Workspace(self.root))
        self.assertEqual([m.index for m in models], [0, 1])
        self.assertEqual(len({m.uid for m in models}), 2)


if __name__ == '__main__':
    unittest.main()
