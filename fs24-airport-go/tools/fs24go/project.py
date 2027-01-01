"""The workspace and its progress: new, status, set, sprint, decide, page, scan. See references/workspace.md for the files."""
import base64
import html
import io
import math
import os
import re
import subprocess
import sys
import tokenize
import unicodedata
from datetime import date, datetime
from pathlib import Path

from .core import MAX_PIXELS, Workspace, WorkspaceError, find_program, read_json, write_json, write_text

SKILL = Path(__file__).resolve().parents[2]

LAYERS = (('base', 'Base image'), ('runways', 'Runways'), ('pavement', 'Pavement'), ('paint', 'Paint'), ('taxi_routes', 'Taxi routes'),
          ('signs', 'Signs'), ('airfield_lights', 'Airfield lights'), ('buildings', 'Buildings'), ('building_lights', 'Building lights'),
          ('terrain', 'Terrain'), ('materials', 'Materials'), ('jet_bridges', 'Jet bridges'), ('life', 'Life'), ('performance', 'Performance'))
SPRINTS = ('Charter', 'Sources and frame', 'Base image', 'First light', 'Ground walk', 'Building rough-in', 'Lights', 'Full load',
           'Terrain', 'Surfaces', 'Life', 'Speed and release')
STEPS = ('nothing', 'information', 'rough-in', 'in the simulator', 'finished')
# Work that is wasted when an earlier load shows that the chain or the base is wrong: (first sprint that waits, sprint that must be done, why).
GATES = ((8, 7, 'detail is made only after everything was seen in the simulator together'),
         (4, 3, 'nobody has seen yet that a package loads and lies in the right place'))
FOLDERS = ('layout', 'official', 'buildings', 'lamps', 'out', 'local', 'references')


# ---------------------------------------------------------------- files

def load_state(ws):
    file = ws.path('state.json')
    if not file.is_file():
        raise WorkspaceError(f'{file} is missing')
    state = read_json(file)
    if not (isinstance(state, dict) and isinstance(state.get('areas'), list) and isinstance(state.get('layers'), list)
            and isinstance(state.get('sprints'), dict)
            and all(isinstance(x, dict) and 'id' in x for x in state['areas'] + state['layers'])):
        raise WorkspaceError(f'{file}: needs "areas" and "layers" (lists with "id") and "sprints"; see references/workspace.md')
    return state


def load_decisions(ws):
    file = ws.path('decisions.json')
    found = read_json(file) if file.is_file() else []
    if not isinstance(found, list) or not all(isinstance(d, dict) for d in found):
        raise WorkspaceError(f'{file}: not a list of decisions')
    return found


def sprint_number(number):
    if not 0 <= number < len(SPRINTS):
        raise WorkspaceError(f'there is no sprint {number}; sprints are 0 to {len(SPRINTS) - 1}')
    return str(number)


def decided(decisions, number):
    return any(str(d.get('sprint')) == str(number) and str(d.get('words', '')).strip() for d in decisions)


def add_because(p):
    p.add_argument('--because', metavar='TEXT', help='go past a closed gate; the reason is recorded in decisions.json')


def pass_gate(ws, what, needed, why, because):
    """Stops work that an unfinished sprint does not allow yet, or records why it goes on."""
    if because is None:
        raise WorkspaceError(f'{what}: refused, because sprint {needed} ({SPRINTS[needed]}) is still open. Reason: {why}. '
                             f'Finish sprint {needed} first, or repeat the command with --because "TEXT" if the person wants it anyway')
    if not because.strip():
        raise WorkspaceError('--because is empty; give the reason')
    decisions = load_decisions(ws)
    # "words" stays empty: it holds only what the person wrote, and an entry with words would count as the decision of the sprint.
    decisions.append({'sprint': needed, 'when': datetime.now().isoformat(timespec='minutes'), 'words': '', 'means': f'{what} while sprint {needed} is open',
                      'because': because.strip()})
    write_json(ws.path('decisions.json'), decisions)
    print(f'gate of sprint {needed} passed, reason recorded in decisions.json')


def update_next(ws, state, decisions):
    """Keep the title of NEXT.md true, as long as nobody gave it another one."""
    file = ws.path('NEXT.md')
    if not file.is_file():
        return
    first, _, rest = file.read_text(encoding='utf-8-sig').partition('\n')
    ours = [f'# Next: sprint {n}, {name}' for n, name in enumerate(SPRINTS)]
    decided_too, finished = ', decided but not closed', '# Next: all sprints are done'
    if first.strip() not in ('# Next', finished, *ours, *(title + decided_too for title in ours)):
        return
    number = next_sprint(state)
    title = finished if number is None else ours[number] + (decided_too if decided(decisions, number) else '')
    write_text(file, f'{title}\n{rest}')


# ---------------------------------------------------------------- new

def add_new(p):
    p.add_argument('ident', metavar='IDENT', help='ICAO or national code of the airport')
    p.add_argument('folder', metavar='FOLDER', help='new or empty folder for the workspace')
    p.add_argument('--name', required=True)
    p.add_argument('--lat', type=float, required=True, help='reference point near the middle, WGS84')
    p.add_argument('--lon', type=float, required=True)
    p.add_argument('--up', type=float, default=0.0, metavar='HEADING', help='true heading that points up in drawings')


def run_new(args):
    ident = args.ident.strip().upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9-]{1,7}', ident):
        raise WorkspaceError(f'ident "{args.ident}": use 2 to 8 letters, digits or hyphens')
    if not args.name.strip():
        raise WorkspaceError('--name is empty')
    if not (math.isfinite(args.lat) and -90 <= args.lat <= 90):
        raise WorkspaceError(f'--lat {args.lat}: must be between -90 and 90')
    if not (math.isfinite(args.lon) and -180 <= args.lon <= 180):
        raise WorkspaceError(f'--lon {args.lon}: must be between -180 and 180')
    if not math.isfinite(args.up):
        raise WorkspaceError(f'--up {args.up}: not a heading')
    root = Path(args.folder).resolve()
    if root.exists() and not root.is_dir():
        raise WorkspaceError(f'{root} is a file')
    if (root / 'airport.json').exists():
        raise WorkspaceError(f'{root} already has an airport.json')
    # A fresh "git init" is still an empty project.
    if root.is_dir() and any(entry.name != '.git' for entry in root.iterdir()):
        raise WorkspaceError(f'{root} has files in it; give a new or empty folder')
    # Read before anything is made, so a broken skill install leaves no half workspace.
    fixtures = SKILL / 'references' / 'fixtures.csv'
    if not fixtures.is_file():
        raise WorkspaceError(f'{fixtures} is missing from the skill')
    catalog = fixtures.read_text(encoding='utf-8-sig')

    for folder in FOLDERS:
        (root / folder).mkdir(parents=True, exist_ok=True)
    write_json(root / 'state.json', {'areas': [], 'layers': [{'id': i, 'name': n, 'step': 0} for i, n in LAYERS],
                                     'sprints': {str(n): 'open' for n in range(len(SPRINTS))}})
    write_json(root / 'decisions.json', [])
    write_text(root / 'NEXT.md', '# Next\n\nSprint 0, charter: scope, date, rights, quality.\nShown at the end: one page and an empty planning map.\n')
    write_text(root / 'WALK.md', '# Ground walk\n\nOne entry for each change: what changed, why, evidence.\n')
    write_text(root / 'sources.csv', 'id,what,date,from,rights,used_for,file\n')
    write_text(root / '.gitignore', 'local/\nreferences/\nout/\n')
    write_text(root / 'local' / 'README.md', '# Local\n\nPrivate notes. Never published.\n\n'
               'private.txt: one name or word on each line that `go.py scan` must find.\n')
    write_text(root / 'lamps' / 'catalog.csv', catalog)
    # Written last: its presence is what makes the folder a workspace.
    write_json(root / 'airport.json', {'ident': ident, 'name': args.name.strip(), 'lat': args.lat, 'lon': args.lon, 'up': args.up % 360,
                                       'pictures': {}, 'base': 'sim', 'private_words': []})
    print(f'made {root}\nnext: fill "areas" with go.py set --add-area, then read references/sprints.md for sprint 0')


# ---------------------------------------------------------------- status, set, sprint, decide

def table(rows):
    widths = [max(len(str(row[i])) for row in rows) for i in range(len(rows[0]))]
    return '\n'.join('  '.join(str(cell).ljust(w) for cell, w in zip(row, widths)).rstrip() for row in rows)


def step_text(step):
    return f'{step} {STEPS[step]}' if isinstance(step, int) and 0 <= step < len(STEPS) else f'{step} ?'


def next_sprint(state):
    return next((n for n in range(len(SPRINTS)) if state['sprints'].get(str(n)) != 'done'), None)


def count_buildings(ws):
    total = 0
    for file in sorted(ws.path('buildings').glob('*/placements.json')):
        found = read_json(file)
        if not isinstance(found, list):
            raise WorkspaceError(f'{file}: not a list of placements')
        total += len(found)
    return total


def run_status(args):
    ws = Workspace(args.ws)
    state, decisions = load_state(ws), load_decisions(ws)
    print(f'{ws.airport["ident"]}  {ws.airport["name"]}\n')
    if state['areas']:
        rows = [('AREA', 'NAME', 'U', 'V', 'OWN STEPS')]
        for a in state['areas']:
            own = ', '.join(f'{k} {v}' for k, v in (a.get('layers') or {}).items())
            rows.append((a['id'], a.get('name', ''), a.get('u', ''), a.get('v', ''), own or '-'))
        print(table(rows))
    else:
        print('No areas yet. Add them with: go.py set --add-area ID NAME U V')
    print()
    print(table([('LAYER', 'NAME', 'STEP')] + [(x['id'], x.get('name', ''), step_text(x.get('step', 0))) for x in state['layers']]))
    print()
    print(table([('SPRINT', 'NAME', 'STATE')] + [(n, name, state['sprints'].get(str(n), 'open')) for n, name in enumerate(SPRINTS)]))
    number = next_sprint(state)
    print('\nNext open sprint: ' + ('none, all done' if number is None else f'{number}, {SPRINTS[number]}'))
    if decisions:
        last = decisions[-1]
        said = last.get('words') or f'{last.get("means", "")}, because: {last.get("because", "")}'
        print(f'Last decision (sprint {last.get("sprint")}, {last.get("when", "")}): {said}')
    else:
        print('Last decision: none')
    print(f'Airfield lights: {len(ws.rows("layout", "lights.csv"))}   Buildings: {count_buildings(ws)}   Lamps: {len(ws.rows("lamps", "lamps.csv"))}')


def add_set(p):
    # argparse would take "-33.9,151.2" for an option without this.
    p._negative_number_matcher = re.compile(r'^-\.?\d')
    p.add_argument('target', nargs='?', metavar='AREA_OR_LAYER', help='area id, layer id or AREA.LAYER')
    p.add_argument('step', nargs='?', metavar='STEP', help='0 nothing, 1 information, 2 rough-in, 3 in the simulator, 4 finished')
    p.add_argument('--add-area', nargs='+', metavar=('ID', 'NAME_U_V'), help='new area; U, V are meters in the drawing frame, or use --at')
    p.add_argument('--move', nargs='+', metavar=('ID', 'U_V'), help='put an area somewhere else')
    p.add_argument('--remove', metavar='ID', help='take an area out of the plan')
    p.add_argument('--at', metavar='LAT,LON', help='place for --add-area or --move, instead of U V')
    add_because(p)


def area_place(ws, numbers, at):
    """u, v from two numbers or from --at LAT,LON."""
    if bool(numbers) == bool(at):
        raise WorkspaceError('give the place once: U V in meters, or --at LAT,LON')
    if at:
        from .layout import place
        pair = at.split(',')
        if len(pair) != 2:
            raise WorkspaceError(f'--at "{at}": use LAT,LON, for example --at 50.01,8.02')
        return tuple(round(x, 1) for x in place(ws.frame, *pair, '--at'))
    try:
        u, v = map(float, numbers)
    except ValueError:
        raise WorkspaceError('U and V must be two numbers (meters)') from None
    if not (math.isfinite(u) and math.isfinite(v)):
        raise WorkspaceError('the area needs finite U and V')
    return u, v


def change_area(ws, state, args):
    """--add-area, --move and --remove. Returns what was done."""
    areas = {a['id']: a for a in state['areas']}
    if args.add_area:
        if len(args.add_area) not in (2, 4):
            raise WorkspaceError('usage: set --add-area ID NAME U V, or set --add-area ID NAME --at LAT,LON (a name with spaces needs quotes)')
        ident, name, *numbers = args.add_area
        if not re.fullmatch(r'[A-Za-z0-9_-]+', ident):
            raise WorkspaceError(f'area id "{ident}": use letters, digits, "_" or "-"')
        # One shared name space, or "set ID STEP" would be ambiguous.
        if ident in areas or any(ident == x['id'] for x in state['layers']):
            raise WorkspaceError(f'"{ident}" is already an area or a layer')
        if not name.strip():
            raise WorkspaceError('the area needs a name')
        u, v = area_place(ws, numbers, args.at)
        state['areas'].append({'id': ident, 'name': name, 'u': u, 'v': v, 'layers': {}})
        return f'added area {ident} at U {u:g}, V {v:g}'
    ident = args.remove if args.remove is not None else args.move[0]
    if ident not in areas:
        raise WorkspaceError(f'no area "{ident}". Areas: {", ".join(areas) or "none yet"}')
    area = areas[ident]
    if args.remove is not None:
        if args.at:
            raise WorkspaceError('--at does not go with --remove')
        state['areas'] = [a for a in state['areas'] if a is not area]
        own = ', '.join(f'{k} {v}' for k, v in (area.get('layers') or {}).items())
        # Told in full, so that it can be typed in again.
        return f'removed area {ident} ("{area.get("name", "")}", U {area.get("u")}, V {area.get("v")}, steps: {own or "none"})'
    if len(args.move) not in (1, 3):
        raise WorkspaceError('usage: set --move ID U V, or set --move ID --at LAT,LON')
    before = area.get('u'), area.get('v')
    area['u'], area['v'] = area_place(ws, args.move[1:], args.at)
    return f'moved area {ident} from U {before[0]}, V {before[1]} to U {area["u"]:g}, V {area["v"]:g}'


def set_step(state, target, step):
    """Returns what was set, in words."""
    areas, layers = {a['id']: a for a in state['areas']}, {x['id']: x for x in state['layers']}
    valid = f'areas: {", ".join(areas) or "none yet"}\nlayers: {", ".join(layers) or "none"}'
    area, dot, layer = target.partition('.')
    if target in layers:
        layers[target]['step'] = step
        return f'layer {target}'
    if dot and area in areas and layer in layers:
        areas[area].setdefault('layers', {})[layer] = step
        return target
    if target in areas:
        # An area has no step of its own, only per layer.
        areas[target]['layers'] = {name: step for name in layers}
        return f'area {target}, all {len(layers)} layers'
    raise WorkspaceError(f'unknown "{target}". Valid ids:\n{valid}')


def run_set(args):
    ws = Workspace(args.ws)
    state = load_state(ws)
    jobs = [x for x in (args.add_area, args.move, args.remove) if x is not None]
    if jobs:
        if len(jobs) > 1 or args.target is not None:
            raise WorkspaceError('give only one of --add-area, --move, --remove, or a target and step')
        done = change_area(ws, state, args)
        write_json(ws.path('state.json'), state)
        print(done)
        return
    if args.target is None or args.step is None or args.at:
        raise WorkspaceError('usage: set AREA_OR_LAYER STEP, set AREA.LAYER STEP, or set with --add-area, --move or --remove')
    if args.step not in ('0', '1', '2', '3', '4'):
        raise WorkspaceError(f'step "{args.step}": must be 0, 1, 2, 3 or 4')
    step = int(args.step)
    done = f'{set_step(state, args.target, step)}: {step_text(step)}'
    if step >= 3 and state['sprints'].get('3') != 'done':
        pass_gate(ws, f'setting {args.target} to step {step_text(step)}', 3, GATES[1][2], args.because)
    write_json(ws.path('state.json'), state)
    print(done)


def add_sprint(p):
    p.add_argument('number', type=int, metavar='N')
    p.add_argument('state', choices=('open', 'done'))
    add_because(p)


def run_sprint(args):
    ws = Workspace(args.ws)
    state, key = load_state(ws), sprint_number(args.number)
    if args.number and state['sprints'].get('0') != 'done':
        raise WorkspaceError('sprint 0 (charter) comes first; finish it before any other sprint')
    if args.state == 'done' and not decided(load_decisions(ws), args.number):
        raise WorkspaceError(f'sprint {key} has no decision. Show the checkpoint, then: go.py decide {key} --words "..."')
    if args.state == 'done':
        # One reason covers both gates; each that is passed gets its own record.
        for first, needed, why in GATES:
            if args.number >= first and state['sprints'].get(str(needed)) != 'done':
                pass_gate(ws, f'closing sprint {key} ({SPRINTS[args.number]})', needed, why, args.because)
    state['sprints'][key] = args.state
    write_json(ws.path('state.json'), state)
    update_next(ws, state, load_decisions(ws))
    print(f'sprint {key}, {SPRINTS[args.number]}: {args.state}')


def add_decide(p):
    p.add_argument('number', type=int, metavar='N')
    p.add_argument('--words', required=True, help='what the person wrote, unchanged')
    p.add_argument('--means', default='', help='your reading of it in one line')
    p.add_argument('--when', help='ISO date and time (default: now)')


def run_decide(args):
    ws = Workspace(args.ws)
    sprint_number(args.number)
    if not args.words.strip():
        raise WorkspaceError('--words is empty; only what the person wrote is a decision')
    when = args.when or datetime.now().isoformat(timespec='minutes')
    try:
        datetime.fromisoformat(when)
    except ValueError:
        raise WorkspaceError(f'--when "{when}": use a form like 2026-01-31T19:40') from None
    decisions = load_decisions(ws)
    decisions.append({'sprint': args.number, 'when': when, 'words': args.words, 'means': args.means})
    write_json(ws.path('decisions.json'), decisions)
    update_next(ws, load_state(ws), decisions)
    print(f'recorded decision for sprint {args.number}')


# ---------------------------------------------------------------- page

LARGE = 2400

STYLE = """
:root{color-scheme:light dark;--paper:rgb(243,239,230);--ink:rgb(29,27,24);--text:rgb(36,60,67);--teal:rgb(15,107,120);--peach:rgb(255,217,171);--cream:rgb(255,253,248)}
@media (prefers-color-scheme:dark){:root{--paper:rgb(22,24,25);--ink:rgb(240,236,228);--text:rgb(196,210,212);--teal:rgb(104,194,204);--peach:rgb(86,60,40);--cream:rgb(33,37,38)}}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--text);font:1rem/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;overflow-wrap:anywhere}
main{max-width:60rem;margin:0 auto;padding:1.5rem 1rem 4rem}
h1,h2{color:var(--ink);font-family:Georgia,"Times New Roman",serif;font-weight:normal;line-height:1.2}
h1{font-size:1.9rem;margin:.2rem 0}
h2{font-size:1.25rem;margin:2.2rem 0 .8rem;border-bottom:2px solid var(--teal);padding-bottom:.2rem}
.over{color:var(--teal);margin:0}
.ask{background:var(--peach);color:var(--ink);border-radius:.6rem;padding:.2rem 1.2rem .6rem;margin-top:1.4rem}
.ask h2{margin-top:.8rem;border:0}
figure,.card{background:var(--cream);border-radius:.6rem;margin:0 0 1.2rem;padding:.7rem}
img{display:block;width:100%;height:auto;border-radius:.3rem;cursor:zoom-in}
figcaption{margin-top:.5rem}
.shot{display:block;position:relative}
.shot input{position:absolute;opacity:0}
.shot input:focus-visible+img{outline:3px solid var(--teal)}
.shot input:checked+img{position:fixed;inset:0;z-index:9;width:100%;height:100%;object-fit:contain;background:var(--paper);border-radius:0;cursor:zoom-out}
.stale{color:var(--teal);font-weight:bold}
table{border-collapse:collapse;width:100%}
td{padding:.35rem .5rem;border-bottom:1px solid var(--paper);vertical-align:top}
td+td{text-align:right;color:var(--ink)}
blockquote{margin:.3rem 0;color:var(--ink);white-space:pre-wrap}
"""


def add_page(p):
    p.add_argument('number', type=int, metavar='N')
    p.add_argument('--title')
    for flag, metavar, text in (('--picture', 'FILE=CAPTION', 'picture with its caption'), ('--note', 'TEXT', 'a note'),
                                ('--doubt', 'TEXT', 'what is not sure'), ('--ask', 'TEXT', 'a question for the person'),
                                ('--number', 'NAME=VALUE', 'a figure')):
        dest = {'--picture': 'pictures', '--note': 'notes', '--doubt': 'doubts', '--ask': 'asks', '--number': 'numbers'}[flag]
        p.add_argument(flag, dest=dest, nargs='+', action='extend', default=[], metavar=metavar, help=text)


def data_uri(file):
    """Every picture is encoded again, which also drops camera metadata such as the place and the owner."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    try:
        with Image.open(file) as source:
            form = source.format
            image = ImageOps.exif_transpose(source)
            image.load()
    except (UnidentifiedImageError, OSError) as error:
        raise WorkspaceError(f'{file}: not a picture that can be read ({error})') from None
    large = max(image.size) > LARGE
    buffer = io.BytesIO()
    image = image.convert('RGBA')
    if large:
        image.thumbnail((LARGE, LARGE), Image.Resampling.LANCZOS)
    if form == 'PNG' and not large:
        image.save(buffer, 'PNG', optimize=True)
        kind = 'png'
    else:
        flat = Image.new('RGB', image.size, (255, 255, 255))
        flat.paste(image, mask=image.getchannel('A'))
        flat.save(buffer, 'JPEG', quality=85 if large else 90, optimize=True)
        kind = 'jpeg'
    return f'data:image/{kind};base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')


def newest_change(ws):
    times = [(f.stat().st_mtime, f) for folder in ('layout', 'buildings', 'lamps') for f in ws.path(folder).rglob('*') if f.is_file()]
    return max(times, default=(0, None))


def map_picture(ws, changed):
    """The planning map for a page that names no picture, or nothing. An old map shows the wrong progress, so it is not taken."""
    file = ws.path('out', 'map-small.png')
    if not file.is_file():
        print('warning: no picture on this page. Use --picture, or run go.py map first', file=sys.stderr)
        return []
    if file.stat().st_mtime < max(changed, ws.path('state.json').stat().st_mtime):
        print('warning: no picture on this page, out/map-small.png is older than the last change. Run go.py map, then page again', file=sys.stderr)
        return []
    print('no --picture given: the planning map out/map-small.png is on the page')
    return ['out/map-small.png=Planning map']


def run_page(args):
    ws = Workspace(args.ws)
    state, decisions = load_state(ws), load_decisions(ws)
    key = sprint_number(args.number)
    e = lambda value: html.escape(str(value), quote=True)
    changed, changed_file = newest_change(ws)

    figures = []
    for item in args.pictures or map_picture(ws, changed):
        name, _, caption = item.partition('=')
        file = ws.path(name) if ws.path(name).is_file() else Path(name)
        if not file.is_file():
            raise WorkspaceError(f'picture {name} is missing')
        caption = caption or file.stem
        stale = ''
        if file.stat().st_mtime < changed:
            newer = changed_file.relative_to(ws.root).as_posix()
            print(f'warning: {name} is older than {newer}; make it again or say so', file=sys.stderr)
            stale = f'<div class="stale">Made before the last change to {e(newer)}.</div>'
        figures.append(f'<figure><label class="shot"><input type="checkbox" aria-label="Show large">'
                       f'<img src="{data_uri(file)}" alt="{e(caption)}"></label><figcaption>{e(caption)}{stale}</figcaption></figure>')

    numbers = []
    for item in args.numbers:
        name, sign, value = item.partition('=')
        if not sign or not name.strip():
            raise WorkspaceError(f'--number "{item}": use NAME=VALUE')
        numbers.append(f'<tr><td>{e(name)}</td><td>{e(value)}</td></tr>')

    def listing(items):
        return '<ul>' + ''.join(f'<li>{e(x)}</li>' for x in items) + '</ul>'

    title = args.title or SPRINTS[args.number]
    done = sum(state['sprints'].get(str(n)) == 'done' for n in range(len(SPRINTS)))
    sprint_state = state['sprints'].get(key, 'open')
    parts = [f'<p class="over">{e(ws.airport["ident"])} &middot; {e(ws.airport["name"])} &middot; {date.today().isoformat()}</p>',
             f'<h1>{e(title)}</h1>',
             f'<p>Sprint {key}, {e(SPRINTS[args.number])}: {e(sprint_state)}. {done} of {len(SPRINTS)} sprints done.</p>']
    if not any(x.strip() for x in args.asks):
        print('warning: no question on this page. A checkpoint ends with one to three questions, add them with --ask', file=sys.stderr)
    if args.asks:
        parts.append(f'<section class="ask"><h2>Your decision</h2>{listing(args.asks)}</section>')
    if args.notes:
        parts.append(f'<h2>Notes</h2>{listing(args.notes)}')
    if figures:
        parts.append('<h2>Pictures</h2>' + ''.join(figures))
    if numbers:
        parts.append(f'<h2>Numbers</h2><div class="card"><table>{"".join(numbers)}</table></div>')
    if args.doubts:
        parts.append(f'<h2>Doubts</h2>{listing(args.doubts)}')
    if decisions:
        parts.append('<h2>Decisions so far</h2>')
        for d in decisions:
            means = f'<div>Read as: {e(d["means"])}</div>' if d.get('means') else ''
            if d.get('because'):                             # a gate that was passed, not something the person wrote
                means = f'<div>{e(d.get("means", ""))}, because: {e(d["because"])}</div>'
            words = f'<blockquote>{e(d["words"])}</blockquote>' if d.get('words') else ''
            parts.append(f'<div class="card"><div class="over">Sprint {e(d.get("sprint", "?"))} &middot; {e(d.get("when", ""))}</div>'
                         f'{words}{means}</div>')

    # The policy makes the browser itself refuse scripts and anything from the net.
    page = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src data:; style-src \'unsafe-inline\'">\n'
            '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            f'<title>{e(ws.airport["ident"])}: {e(title)}</title>\n<style>{STYLE}</style>\n</head>\n<body>\n<main>\n'
            + '\n'.join(parts) + '\n</main>\n</body>\n</html>\n')
    target = ws.out(f'checkpoint-{key}.html')
    write_text(target, page)
    print(f'wrote {target} ({target.stat().st_size // 1024} KB)')


# ---------------------------------------------------------------- scan

def has_digit_and_letter(text):
    return any(c.isdigit() for c in text) and any(c.isalpha() for c in text)


# A drive letter must stand alone, so that "https://" is not one. A lower-case letter with backslashes needs two levels,
# because a string such as "s:\nfoo" in code is an escape, not a path.
WINDOWS_PATH = re.compile(r'(?<![A-Za-z0-9%\\])(?:'
                          r'[A-Z]:(?:\\{1,2}|/(?!/))[^\\/\s"\'<>|*?:]{2,}'
                          r'|[a-z]:(?:\\{1,2}|/(?!/))[^\\/\s"\'<>|*?:()\[\]]{2,}(?:\\{1,2}|/)[^\\/\s"\'<>|*?:]+)')
# Random bytes hold a letter, a colon and a slash often enough. In a binary file a path counts from two printable levels on.
BINARY_PATH = re.compile(r'(?<![A-Za-z0-9%\\])[A-Za-z]:(\\{1,2}|/)[\w .()~$@+,&-]{2,}(?:\\{1,2}|/)[\w .()~$@+,&-]{2,}')
# Not after a word character, so that a web address with /home/ in it does not count.
HOME_PATH = re.compile(r'(?<![\w.-])(?:/mnt/[a-z]/|/[a-z]/Users/|/home/|/Users/|/root/)[\w][\w.-]*')
# A network share as written, or with every backslash doubled as in JSON.
UNC_PATH = re.compile(r'(?<![\\\w:])(?:\\\\[A-Za-z0-9][\w.-]+\\[A-Za-z0-9_$][\w$.-]*|\\{4}[A-Za-z0-9][\w.-]+\\\\[A-Za-z0-9_$][\w$.-]*)')
# Includes 100.64/10, which private overlay networks use.
PRIVATE_IP = re.compile(r'(?<![\w.])(?:10(?:\.\d{1,3}){3}|192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}'
                        r'|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])(?:\.\d{1,3}){2})(?!\w|\.\d)')
EMAIL = re.compile(r'(?<![\w.%+-])([A-Za-z0-9._%+-]+)@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})(?![\w-])')
KEYS = re.compile(r'(?<![A-Za-z0-9_-])(?:sk-(?=[A-Za-z_-]*\d)[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_\w{30,}'
                  r'|glpat-[A-Za-z0-9_-]{20,}|hf_[A-Za-z0-9]{30,}|AKIA[0-9A-Z]{16}(?![0-9A-Z])|AIza[A-Za-z0-9_-]{35}|xox[abprs]-[A-Za-z0-9-]{20,})'
                  r'|-----BEGIN [A-Z ]*PRIVATE KEY-----')
ASSIGNED = re.compile(r'(?i)(?:api[_-]?key|secret|token|passw(?:or)?d)["\']?\s*[:=]\s*["\']([A-Za-z0-9_+/=-]{16,})["\']')
# First part of the "domain" in matrix products such as nr@np.array.
CODE_NAMES = {'np', 'numpy', 'jnp', 'cp', 'torch', 'scipy', 'self'}


def is_address(match, following):
    local, domain = match.group(1).lower(), match.group(2).lower()
    labels = domain.split('.')
    if labels[0] in CODE_NAMES or following in ('(', '['):
        return False
    if labels[-1] in ('png', 'jpg', 'jpeg', 'webp', 'gif', 'svg'):           # icon@2x.png
        return False
    if local == 'noreply' or '.'.join(labels[-2:]) in ('example.com', 'example.org', 'example.net'):
        return False
    return not (local == 'git' and domain in ('github.com', 'gitlab.com'))


def python_prose(text):
    """Strings and comments of Python source by line. In code itself "@" is an operator, never part of an address.
    None when the file does not tokenize, and then every line is looked at."""
    prose = {}
    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type in (tokenize.STRING, tokenize.COMMENT) or tokenize.tok_name[token.type] == 'FSTRING_MIDDLE':
                for offset, part in enumerate(token.string.split('\n')):
                    prose.setdefault(token.start[0] + offset, []).append(part)
    except (tokenize.TokenError, SyntaxError, ValueError):
        return None
    return {number: ' '.join(parts) for number, parts in prose.items()}


def mask(word):
    return word[0] + '*' * (len(word) - 1)


def word_pattern(word):
    # Short words match only on their own, or they would hit inside ordinary words. Longer ones match anywhere, to be safe.
    body = re.escape(unicodedata.normalize('NFC', word))
    return re.compile(body if len(word) > 3 else rf'(?<![^\W_]){body}(?![^\W_])', re.IGNORECASE)


# Formats that keep their text packed. Nothing in them can be checked by looking at the bytes.
PACKED = {'.zip', '.7z', '.rar', '.gz', '.blend', '.docx', '.xlsx', '.pptx', '.pdf', '.psd', '.kra', '.sqlite', '.db'}


def unicode_text(data):
    """Text of a file and whether it is binary. UTF-16 often comes without a mark; then every other byte is zero."""
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return data.decode('utf-16', errors='replace'), False
    head = data[:2000]
    for start, code in ((1, 'utf-16-le'), (0, 'utf-16-be')):
        if len(head) >= 8 and head[start::2].count(0) > .6 * len(head[start::2]) and head[1 - start::2].count(0) < .1 * len(head[1 - start::2]):
            return data.decode(code, errors='replace'), False
    if data[:4] == b'glTF' and len(data) > 20:                   # the JSON part of a GLB is text
        return data[20:20 + int.from_bytes(data[12:16], 'little')].decode('utf-8', errors='replace'), False
    return data.decode('utf-8-sig', errors='replace'), b'\0' in data[:8192]


def plain(text):
    """Letters as people type them: JSON escapes resolved, and accents joined to their letter."""
    text = re.sub(r'(?<!\\)\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), text)
    return unicodedata.normalize('NFC', text)


def scan_file(file, words):
    """Hits in one file as (line number, kind). Line 0 means a binary file."""
    data = file.read_bytes()
    text, binary = unicode_text(data)
    if data[:4] == b'glTF':
        # Names of mesh data can also hide behind the JSON part; look there for private words only.
        text += '\n' + data[20:].decode('utf-8', errors='ignore').replace('\n', ' ') if words else ''
    prose = python_prose(text) if file.suffix == '.py' and not binary else None
    hits = []
    for number, content in enumerate([text] if binary else text.split('\n'), 1):
        content = plain(content)
        kinds = [f'private word {mask(word)}' for word, pattern in words if pattern.search(content)]
        if (BINARY_PATH if binary else WINDOWS_PATH).search(content):
            kinds.append('Windows path')
        if HOME_PATH.search(content):
            kinds.append('home path')
        # Random bytes look like the other shapes too often to report them in binary files.
        if not binary:
            if UNC_PATH.search(content):
                kinds.append('network path')
            if PRIVATE_IP.search(content):
                kinds.append('private IP address')
            mail = content if prose is None else prose.get(number, '')
            if any(is_address(m, mail[m.end():m.end() + 1]) for m in EMAIL.finditer(mail)):
                kinds.append('e-mail address')
            if KEYS.search(content) or any(has_digit_and_letter(m.group(1)) for m in ASSIGNED.finditer(content)):
                kinds.append('API key or secret')
        hits += [(0 if binary else number, kind) for kind in kinds]
    return hits


def tracked_files(root, everything):
    """Relative paths to look through, as text with forward slashes."""
    if not everything:
        git = find_program('git', root)
        try:
            # A repository can name a program in its own settings that git starts here. Switch that off.
            done = git and subprocess.run([git, '-c', 'core.fsmonitor=false', '-c', f'core.hooksPath={os.devnull}', '-C', str(root), 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                                  capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            done = None
        # An empty list happens when an outer repository ignores the whole folder; "nothing to scan" must not read as clean.
        if done and done.returncode == 0 and done.stdout:
            names = {name for name in done.stdout.decode('utf-8', errors='surrogateescape').split('\0') if name}
            # Git names a repository inside this one only as a folder.
            inner = {n for n in names if (root / n).is_dir()}
            return sorted((names - inner) | {f'{n.rstrip("/")}/{f}' for n in inner for f in tracked_files(root / n, True)})
    found = []
    for folder, folders, files in os.walk(root):
        top = Path(folder) == root
        skip = {'.git', '__pycache__'} | ({'local', 'references', 'out'} if top and not everything else set())
        folders[:] = [f for f in folders if f not in skip]
        found += [(Path(folder) / f).relative_to(root).as_posix() for f in files]
    return sorted(found)


def add_scan(p):
    p.add_argument('--all', action='store_true', help='every file, also local/, references/, out/ and ignored ones')


def run_scan(args):
    ws = Workspace(args.ws)
    words = ws.airport.get('private_words', [])
    if not isinstance(words, list):
        raise WorkspaceError('airport.json: "private_words" must be a list')
    private = ws.path('local', 'private.txt')
    if private.is_file():
        words = words + [x for x in private.read_text(encoding='utf-8-sig').splitlines() if not x.lstrip().startswith('#')]
    words = [(w, word_pattern(w)) for w in dict.fromkeys(str(x).strip() for x in words) if w]

    count = hits = 0
    packed = []
    for name in tracked_files(ws.root, args.all):
        file = ws.path(name)
        # The word list itself would only report its own content.
        if name == 'local/private.txt' or not file.is_file():
            continue
        count += 1
        if file.suffix.lower() in PACKED:
            packed.append(name)
        found = scan_file(file, words)
        shown = name
        for word, pattern in words:
            if pattern.search(name):
                found.insert(0, (0, f'private word {mask(word)} in the file name'))
            shown = pattern.sub(lambda m: mask(m.group(0)), shown)
        for number, kind in found:
            print(f'{shown}:{number or "-"}: {kind}')
        hits += len(found)
    if packed:
        print(f'NOT checked inside, open them yourself: {", ".join(packed[:20])}{" and more" if len(packed) > 20 else ""}')
    print(f'{count} files looked through, {hits} hits. The history of the repository and text inside pictures are not checked.')
    return 1 if hits else 0


COMMANDS = {
    'new': ('make a workspace for an airport', add_new, run_new),
    'status': ('areas, layers, sprints and counts', lambda p: None, run_status),
    'set': ('set the step of an area or layer; add, move or remove an area', add_set, run_set),
    'sprint': ('open a sprint or mark it done', add_sprint, run_sprint),
    'decide': ('record the decision of the person, in their words', add_decide, run_decide),
    'page': ('write one self-contained HTML checkpoint page', add_page, run_page),
    'scan': ('find private words, paths, addresses and keys before publishing', add_scan, run_scan),
}
