import argparse
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from fs24go import project  # noqa: E402
from fs24go.core import WorkspaceError, write_json  # noqa: E402

# Samples that the scan must find are put together here, so that this file itself holds none of them.
B = '\\'
WIN = 'C:' + B + 'Data' + B + 'x.txt'
UNC = B + B + 'server1' + B + 'share'
IP = '.'.join(('192', '168', '4', '20'))
MAIL = 'jane.doe' + '@' + 'mailhost.org'
KEY = 'sk-' + 'abc123' * 5


def go(*argv):
    """Runs one command as go.py would, without the other modules. Returns exit code, stdout, stderr."""
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest='command', required=True)
    for name, (text, add, run) in project.COMMANDS.items():
        p = sub.add_parser(name, help=text)
        if name != 'new':
            p.add_argument('--ws', default='.')
        add(p)
        p.set_defaults(run=run)
    args = parser.parse_args([str(a) for a in argv])
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = args.run(args) or 0
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.top = Path(self.folder.name).resolve()
        self.ws = self.top / 'ws'

    def tearDown(self):
        self.folder.cleanup()

    def make(self):
        go('new', 'xxxx', self.ws, '--name', 'Example Field', '--lat', '50', '--lon', '-8.5', '--up', '250')

    def run_ws(self, command, *args):
        return go(command, '--ws', self.ws, *args)

    def close(self, *numbers):
        """Mark sprints as done without the checks, as the start of a test."""
        state = self.read('state.json')
        state['sprints'].update({str(n): 'done' for n in numbers})
        write_json(self.ws / 'state.json', state)

    def read(self, name):
        return json.loads((self.ws / name).read_text(encoding='utf-8'))


class New(Base):
    def test_makes_the_workspace(self):
        self.make()
        airport = self.read('airport.json')
        self.assertEqual((airport['ident'], airport['lat'], airport['lon'], airport['up']), ('XXXX', 50, -8.5, 250))
        state = self.read('state.json')
        self.assertEqual(len(state['layers']), 14)
        self.assertEqual(sorted(state['sprints'], key=int), [str(n) for n in range(12)])
        self.assertEqual(self.read('decisions.json'), [])
        self.assertEqual((self.ws / '.gitignore').read_text(), 'local/\nreferences/\nout/\n')
        self.assertEqual((self.ws / 'sources.csv').read_text(), 'id,what,date,from,rights,used_for,file\n')
        for name in ('NEXT.md', 'WALK.md', 'local/README.md', 'layout', 'official', 'buildings', 'out', 'references'):
            self.assertTrue((self.ws / name).exists(), name)
        fixtures = (project.SKILL / 'references' / 'fixtures.csv').read_text(encoding='utf-8-sig')
        self.assertEqual((self.ws / 'lamps' / 'catalog.csv').read_text(encoding='utf-8'), fixtures)

    def test_refuses_used_folders(self):
        self.make()
        with self.assertRaisesRegex(WorkspaceError, 'airport.json'):
            self.make()
        other = self.top / 'other'
        other.mkdir()
        (other / 'notes.txt').write_text('x')
        with self.assertRaisesRegex(WorkspaceError, 'files in it'):
            go('new', 'XXXX', other, '--name', 'n', '--lat', '0', '--lon', '0')
        self.assertEqual([p.name for p in other.iterdir()], ['notes.txt'])

    def test_refuses_bad_values_and_makes_nothing(self):
        for ident, name, lat, lon in (('X', 'n', '0', '0'), ('../X', 'n', '0', '0'), ('XXXX', ' ', '0', '0'), ('XXXX', 'n', '91', '0'),
                                      ('XXXX', 'n', 'nan', '0'), ('XXXX', 'n', '0', '181')):
            with self.assertRaises(WorkspaceError, msg=(ident, name, lat, lon)):
                go('new', ident, self.ws, '--name', name, '--lat', lat, '--lon', lon)
            self.assertFalse(self.ws.exists())


class Progress(Base):
    def setUp(self):
        super().setUp()
        self.make()

    def test_set_and_status(self):
        self.close(3)
        self.run_ws('set', '--add-area', 'terminal', 'Terminal', '-120', '40')
        self.assertIn('layer pavement: 2', self.run_ws('set', 'pavement', '2')[1])
        self.run_ws('set', 'terminal.buildings', '3')
        state = self.read('state.json')
        self.assertEqual(state['areas'][0], {'id': 'terminal', 'name': 'Terminal', 'u': -120.0, 'v': 40.0, 'layers': {'buildings': 3}})
        self.assertEqual(next(x for x in state['layers'] if x['id'] == 'pavement')['step'], 2)
        self.assertIn('area terminal, all 14 layers: 1 information', self.run_ws('set', 'terminal', '1')[1])
        self.assertEqual(set(self.read('state.json')['areas'][0]['layers'].values()), {1})
        write_json(self.ws / 'buildings' / 'g' / 'placements.json', [{}, {}])
        (self.ws / 'layout' / 'lights.csv').write_text('row,order\na,1\n')
        _, out, _ = self.run_ws('status')
        for text in ('terminal', '2 rough-in', 'Next open sprint: 0, Charter', 'Last decision: none', 'Airfield lights: 1', 'Buildings: 2', 'Lamps: 0'):
            self.assertIn(text, out)

    def test_set_refusals(self):
        before = (self.ws / 'state.json').read_bytes()
        for args, message in ((('nothing', '1'), 'layers: base, runways'), (('x.pavement', '1'), 'Valid ids'), (('pavement', '5'), 'step'),
                              (('pavement',), 'usage'), (('--add-area', 'pavement', 'P', '0', '0'), 'already'),
                              (('--add-area', 'a.b', 'P', '0', '0'), 'area id'), (('--add-area', 'a', 'P', 'east', '0'), 'numbers')):
            with self.assertRaisesRegex(WorkspaceError, message):
                self.run_ws('set', *args)
        self.assertEqual((self.ws / 'state.json').read_bytes(), before)

    def test_sprints_and_decisions(self):
        with self.assertRaisesRegex(WorkspaceError, 'no decision'):
            self.run_ws('sprint', '0', 'done')
        with self.assertRaisesRegex(WorkspaceError, 'comes first'):
            self.run_ws('sprint', '1', 'open')
        with self.assertRaisesRegex(WorkspaceError, 'empty'):
            self.run_ws('decide', '0', '--words', '   ')
        with self.assertRaisesRegex(WorkspaceError, 'no sprint 12'):
            self.run_ws('decide', '12', '--words', 'go')
        with self.assertRaisesRegex(WorkspaceError, '--when'):
            self.run_ws('decide', '0', '--words', 'go', '--when', 'yesterday')
        self.run_ws('decide', '0', '--words', 'go ahead', '--means', 'scope ok', '--when', '2026-01-31T19:40')
        self.assertEqual(self.read('decisions.json'), [{'sprint': 0, 'when': '2026-01-31T19:40', 'words': 'go ahead', 'means': 'scope ok'}])
        self.run_ws('sprint', '0', 'done')
        with self.assertRaisesRegex(WorkspaceError, 'no decision'):
            self.run_ws('sprint', '1', 'done')
        self.assertEqual(self.read('state.json')['sprints']['0'], 'done')
        _, out, _ = self.run_ws('status')
        self.assertIn('Next open sprint: 1, Sources and frame', out)
        self.assertIn('go ahead', out)

    def test_areas_come_move_and_go(self):
        from fs24go.core import Workspace
        frame = Workspace(self.ws).frame
        lat, lon = frame.latlon_uv(200, -300)
        self.run_ws('set', '--add-area', 'cargo', 'Cargo ramp', '--at', f'{lat},{lon}')
        area = self.read('state.json')['areas'][0]
        self.assertEqual((area['u'], area['v']), (200, -300))
        self.run_ws('set', 'cargo.buildings', '2')
        _, out, _ = self.run_ws('set', '--move', 'cargo', '-50', '-60.5')
        self.assertIn('from U 200.0, V -300.0 to U -50, V -60.5', out)
        self.run_ws('set', '--move', 'cargo', '--at', f'{lat},{lon}')
        area = self.read('state.json')['areas'][0]
        self.assertEqual((area['u'], area['v'], area['layers']), (200, -300, {'buildings': 2}))
        before = (self.ws / 'state.json').read_bytes()
        for args, message in ((('--move', 'gone', '1', '2'), 'Areas: cargo'), (('--move', 'cargo'), 'place once'), (('--move', 'cargo', '1'), 'usage'),
                              (('--move', 'cargo', '1', '2', '--at', '50,-8.5'), 'place once'), (('--add-area', 'a', 'A', '--at', '-8.5,50'), 'swapped'),
                              (('--add-area', 'a', 'A', '--at', '50'), 'LAT,LON'), (('--add-area', 'a', 'A'), 'place once'), (('--add-area', 'a', 'Two', 'words', '1', '2'), 'quotes'),
                              (('--add-area', 'a', 'A', 'nan', '2'), 'finite'), (('--remove', 'gone'), 'no area'), (('--remove', 'cargo', '--move', 'cargo', '1', '2'), 'only one'),
                              (('--remove', 'cargo', '--at', '50,-8.5'), 'does not go'), (('pavement', '1', '--at', '50,-8.5'), 'usage')):
            with self.assertRaisesRegex(WorkspaceError, message, msg=args):
                self.run_ws('set', *args)
        self.assertEqual((self.ws / 'state.json').read_bytes(), before)
        _, out, _ = self.run_ws('set', '--remove', 'cargo')
        self.assertIn('"Cargo ramp", U 200.0, V -300.0, steps: buildings 2', out)
        self.assertEqual(self.read('state.json')['areas'], [])

    def test_gates(self):
        self.run_ws('set', '--add-area', 'east', 'East', '0', '0')
        self.close(0)
        for n in (4, 9):
            self.run_ws('decide', n, '--words', 'fine')
        before = (self.ws / 'state.json').read_bytes(), (self.ws / 'decisions.json').read_bytes()
        for args in (('set', 'pavement', '3'), ('set', 'east', '4'), ('set', 'east.buildings', '3'), ('sprint', 4, 'done'), ('sprint', 9, 'done')):
            with self.assertRaisesRegex(WorkspaceError, 'refused.*--because'):
                self.run_ws(*args)
            with self.assertRaisesRegex(WorkspaceError, 'empty'):
                self.run_ws(*args, '--because', ' ')
        with self.assertRaisesRegex(WorkspaceError, 'unknown'):
            self.run_ws('set', 'nothing', '3', '--because', 'x')
        self.assertEqual(((self.ws / 'state.json').read_bytes(), (self.ws / 'decisions.json').read_bytes()), before)
        self.run_ws('sprint', 4, 'open')
        self.run_ws('set', 'pavement', '2')
        self.close(3)
        self.run_ws('sprint', 4, 'done')
        self.run_ws('set', 'pavement', '3')
        with self.assertRaisesRegex(WorkspaceError, r'sprint 7 \(Full load\) is still open'):
            self.run_ws('sprint', 9, 'done')

    def test_a_passed_gate_is_recorded_and_is_no_decision(self):
        self.close(0)
        self.run_ws('decide', 8, '--words', 'fine')
        self.run_ws('set', 'pavement', '3', '--because', 'the simulator is broken')
        found = self.read('decisions.json')[-1]
        self.assertEqual((found['sprint'], found['words'], found['because']), (3, '', 'the simulator is broken'))
        self.assertIn('pavement', found['means'])
        with self.assertRaisesRegex(WorkspaceError, 'no decision'):
            self.run_ws('sprint', 3, 'done')
        self.run_ws('sprint', 8, 'done', '--because', 'terrain only')
        self.assertEqual([d['sprint'] for d in self.read('decisions.json')[-2:]], [7, 3])
        self.assertIn('because: terrain only', self.run_ws('status')[1])
        self.run_ws('page', 8, '--ask', 'ok?')
        page = (self.ws / 'out/checkpoint-8.html').read_text(encoding='utf-8')
        self.assertIn('because: terrain only', page)
        self.assertEqual(page.count('<blockquote>'), 1)
        with self.assertRaisesRegex(WorkspaceError, 'no decision'):
            self.run_ws('sprint', 5, 'done', '--because', 'hurry')

    def test_title_of_next(self):
        file = self.ws / 'NEXT.md'
        rest = file.read_text(encoding='utf-8').split('\n', 1)[1]
        self.run_ws('decide', 0, '--words', 'go')
        self.assertEqual(file.read_text(encoding='utf-8'), '# Next: sprint 0, Charter, decided but not closed\n' + rest)
        self.run_ws('sprint', 0, 'done')
        self.assertEqual(file.read_text(encoding='utf-8'), '# Next: sprint 1, Sources and frame\n' + rest)
        for own in ('# Next: sprint 1, charts of the north side\nx\n', 'Plan\n', ''):
            file.write_text(own, encoding='utf-8')
            self.run_ws('decide', 1, '--words', 'go')
            self.assertEqual(file.read_text(encoding='utf-8'), own)
        file.unlink()
        self.run_ws('sprint', 1, 'done')
        self.assertFalse(file.exists())

    def test_broken_state_is_explained(self):
        write_json(self.ws / 'state.json', {'areas': {}})
        with self.assertRaisesRegex(WorkspaceError, 'state.json'):
            self.run_ws('status')


class Page(Base):
    def setUp(self):
        super().setUp()
        self.make()

    def html(self):
        return (self.ws / 'out' / 'checkpoint-2.html').read_text(encoding='utf-8')

    def test_escapes_and_stays_self_contained(self):
        from PIL import Image
        Image.new('RGB', (3000, 1500), (10, 20, 30)).save(self.ws / 'out' / 'big.png')
        bad = '<script>x("a")</script>'
        self.run_ws('decide', '2', '--words', bad, '--means', bad)
        self.run_ws('page', '2', '--title', bad, '--picture', f'out/big.png={bad}', '--note', bad, '--doubt', bad, '--ask', bad,
                    '--ask', 'second?', '--number', f'{bad}={bad}')
        page = self.html()
        self.assertNotIn('<script', page)
        self.assertIn('&lt;script&gt;x(&quot;a&quot;)', page)
        self.assertNotRegex(page, r'(src|href)="(?!data:)')
        self.assertIn('data:image/jpeg;base64,', page)
        self.assertIn('second?', page)
        order = [page.index(x) for x in ('<h1>', 'Your decision', '<h2>Pictures', '<h2>Numbers', '<h2>Doubts', '<h2>Decisions so far')]
        self.assertEqual(order, sorted(order))
        import base64
        embedded = page.split('data:image/jpeg;base64,')[1].split('"')[0]
        self.assertEqual(Image.open(io.BytesIO(base64.b64decode(embedded))).size, (2400, 1200))

    def test_warns_about_old_pictures(self):
        from PIL import Image
        picture = self.top / 'small.png'
        Image.new('RGB', (20, 20)).save(picture)
        (self.ws / 'layout' / 'lines.geojson').write_text('{}')
        os.utime(picture, (1000, 1000))
        _, _, err = self.run_ws('page', '2', '--picture', str(picture))
        self.assertIn('older than', err)
        self.assertIn('Made before the last change', self.html())
        self.assertIn('data:image/png;base64,', self.html())
        os.utime(picture)
        later = picture.stat().st_mtime + 60
        os.utime(picture, (later, later))
        _, _, err = self.run_ws('page', '2', '--picture', str(picture), '--ask', 'good?')
        self.assertEqual(err, '')
        self.assertIn('no question', self.run_ws('page', '2', '--picture', str(picture), '--ask', ' ')[2])

    def test_takes_the_map_when_no_picture_is_named(self):
        from PIL import Image
        _, _, err = self.run_ws('page', '2', '--ask', 'good?')
        self.assertIn('no picture', err)
        file = self.ws / 'out' / 'map-small.png'
        Image.new('RGB', (20, 20)).save(file)
        now = file.stat().st_mtime
        os.utime(file, (now + 60, now + 60))
        _, out, err = self.run_ws('page', '2', '--ask', 'good?')
        self.assertEqual(err, '')
        self.assertIn('Planning map', self.html())
        self.assertIn('map-small.png', out)
        for name in ('state.json', 'layout/lines.geojson'):
            with self.subTest(newer=name):
                os.utime(file, (now + 60, now + 60))
                (self.ws / name).touch()
                os.utime(self.ws / name, (now + 120, now + 120))
                self.assertIn('older', self.run_ws('page', '2', '--ask', 'good?')[2])
                self.assertNotIn('data:image', self.html())
                os.utime(self.ws / name, (now, now))

    def test_refusals(self):
        (self.ws / 'out' / 'no.png').write_text('not a picture')
        for args, message in ((('--picture', 'gone.png=x'), 'missing'), (('--picture', 'out/no.png=x'), 'not a picture'),
                              (('--number', 'lights'), 'NAME=VALUE')):
            with self.assertRaisesRegex(WorkspaceError, message):
                self.run_ws('page', '2', *args)
        self.assertFalse((self.ws / 'out' / 'checkpoint-2.html').exists())


class Scan(Base):
    def setUp(self):
        super().setUp()
        self.make()

    def put(self, name, text):
        (self.ws / name).parent.mkdir(parents=True, exist_ok=True)
        (self.ws / name).write_text(text, encoding='utf-8')

    def test_a_new_workspace_is_clean(self):
        code, out, _ = self.run_ws('scan')
        self.assertEqual(code, 0, out)

    def test_hits(self):
        self.put('local/private.txt', '# names\nQuillfeather\n')
        samples = [('quillfeather was here', 'private word Q***********'), (WIN, 'Windows path'),
                   (json.dumps(WIN), 'Windows path'), ('D:' + '/work/a', 'Windows path'), ('/ho' + 'me/sam/a', 'home path'),
                   ('/Us' + 'ers/sam', 'home path'), (UNC, 'network path'), (json.dumps(UNC), 'network path'),
                   (f'host {IP}.', 'private IP address'), (f'write to {MAIL}.', 'e-mail address'), (KEY, 'API key'),
                   ('gh' + 'p_' + 'a1' * 20, 'API key'), ('api_key = "' + 'a1b2' * 6 + '"', 'API key')]
        self.put('notes.md', '\n'.join(text for text, _ in samples))
        code, out, _ = self.run_ws('scan')
        self.assertEqual(code, 1)
        for number, (text, kind) in enumerate(samples, 1):
            self.assertIn(f'notes.md:{number}: {kind}', out, text)
        self.assertNotIn('uillfeather', out)
        self.assertNotIn(KEY, out)

    def test_false_alarms(self):
        self.put('local/private.txt', 'Ed\n')
        self.put('code.py', 'y = nr@np.array(x)\nz = a@' + 'weights.data\nprint("%s:\\nmore" % y)\np = r"\\bfoo\\b\\d+"\n# nr@np.array edge\n')
        self.put('text.md', 'https://example.org/home/page\nicon@2x.png git@github.com:o/r someone@example.com\n'
                            'version 10.0.26200 and 8.8.8.8, task-force-of-the-very-long-name-2026\nmoved, seeded\n'
                            'ratio a:b, see https://host.test/c:/x\n')
        code, out, _ = self.run_ws('scan')
        self.assertEqual(code, 0, out)

    def test_private_word_in_name_and_binary(self):
        self.put('local/private.txt', 'Quillfeather\n')
        (self.ws / 'Quillfeather.bin').write_bytes(b'\0\0 Quillfeather \0')
        code, out, _ = self.run_ws('scan')
        self.assertEqual(code, 1)
        self.assertIn('in the file name', out)
        self.assertNotIn('uillfeather', out)

    def test_drive_letters_in_binary_files(self):
        noise = b'\xff\xd8\xff\xe0\0\0'
        for name, data in (('a.jpg', b'K:\\ab\0'), ('b.jpg', b'k:/x\x01\x02/\x03'), ('c.jpg', b'Q:\\ab\x07cd\\\xfe\xfe'), ('d.jpg', b'see http://a.test/bc/de')):
            (self.ws / name).write_bytes(noise + data + noise)
        code, out, _ = self.run_ws('scan')
        self.assertEqual(code, 0, out)
        for i, text in enumerate((WIN, WIN.replace(B, '/'), 'D:' + B + 'My Work' + B + 'J\u00fcrgen' + B + 'x')):
            (self.ws / f'real-{i}.jpg').write_bytes(noise + text.encode() + noise)
        code, out, _ = self.run_ws('scan')
        self.assertEqual(out.count('Windows path'), 3, out)

    def test_private_folders_only_with_all(self):
        for folder in ('local', 'references', 'out'):
            self.put(f'{folder}/a.txt', IP)
        self.assertEqual(self.run_ws('scan')[0], 0)
        code, out, _ = self.run_ws('scan', '--all')
        self.assertEqual(code, 1)
        self.assertEqual(out.count('private IP address'), 3)

    @unittest.skipUnless(shutil.which('git'), 'git is not installed')
    def test_follows_git_ignore(self):
        subprocess.run(['git', 'init', '-q', str(self.ws)], check=True, capture_output=True, timeout=30)
        with open(self.ws / '.gitignore', 'a') as f:
            f.write('secret.txt\n')
        self.put('secret.txt', IP)
        self.assertEqual(self.run_ws('scan')[0], 0)
        self.put('open.txt', IP)
        code, out, _ = self.run_ws('scan')
        self.assertEqual(code, 1)
        self.assertNotIn('secret.txt', out)


if __name__ == '__main__':
    unittest.main()
