"""Airfield lights from layout/lights.csv: checks, spacing sketches, and rows for the airport XML.

One line of the file is one light. Nothing here writes that file: proposals go to out/, because a proposed light is a guess until the person accepts it.
"""
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import shapely
from PIL import Image, ImageDraw
from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union

from .core import Workspace, WorkspaceError, read_json, wrap, write_rows, write_text
from .layout import AMBER, BLUE, CREAM, FOOT, INK, PAPER, RED, TEAL, TEXT, add_font, font, ground, north_arrow, paved, parts, place, read_csv, scale_bar

KINDS = ('taxiway edge', 'apron edge', 'runway edge', 'threshold', 'end', 'approach', 'guard light', 'papi', 'other')
HOWS = ('seen', 'plan', 'rule', 'assumed')
EDGE_KINDS = ('taxiway edge', 'apron edge', 'runway edge')          # rows that run along a pavement edge
MAY_BE_PAVED = ('threshold', 'end', 'approach', 'other')            # often set into the pavement on purpose
RUNWAY_SYSTEM = ('runway edge', 'threshold', 'end', 'approach', 'papi')
FIELDS = ['row', 'order', 'lat', 'lon', 'kind', 'color', 'how', 'confidence', 'heading', 'note']
FLUSH = re.compile(r'flush|in[- ]pavement|inset', re.I)
TOLERANCE = .5                      # a light this far inside an outline is on the edge, not on the pavement
SDK_NOTE = 'Not proven in MSFS 2024: load it and look.'
W, H = 1800, 1200                   # size of a sketch


def load(ws):
    """(lights, errors). A light with a broken place or number is reported and left out, so that the rest is still checked."""
    lights, errors = [], []
    for i, r in enumerate(ws.rows('layout', 'lights.csv'), 2):
        r = {k: (v or '').strip() for k, v in r.items() if k}
        try:
            r['p'] = place(ws.frame, r.get('lat'), r.get('lon'), f'lights.csv line {i}')
            r['n'] = float(r.get('order', ''))
        except WorkspaceError as error:
            errors.append(str(error))
            continue
        except ValueError:
            errors.append(f'lights.csv line {i}: order "{r.get("order", "")}" is not a number')
            continue
        r['line'], r['kind'], r['how'] = i, r.get('kind', '').lower(), r.get('how', '').lower()
        if not r.get('row'):
            errors.append(f'lights.csv line {i}: no row')
        if r['kind'] not in KINDS:
            errors.append(f'lights.csv line {i}: unknown kind "{r["kind"]}"')
        if r['how'] not in HOWS:
            errors.append(f'lights.csv line {i}: unknown how "{r["how"]}"')
        lights.append(r)
    return lights, errors


def rows_of(lights):
    rows = {}
    for light in lights:
        rows.setdefault(light.get('row', ''), []).append(light)
    for row in rows.values():
        row.sort(key=lambda light: light['n'])
    return rows


def name_of(light):
    return f'row {light.get("row", "")} order {light["n"]:g}'


def distance(meters):
    return f'{meters:.1f} m ({meters / FOOT:.0f} ft)'


def doubles(lights, closer=2.0):
    """Pairs nearer than `closer` meters, in one row or in two."""
    if len(lights) < 2:
        return []
    points = shapely.points([light['p'] for light in lights])
    a, b = shapely.STRtree(points).query(points, predicate='dwithin', distance=closer)
    found = [(lights[i], lights[j], math.dist(lights[i]['p'], lights[j]['p'])) for i, j in zip(a, b) if i < j]
    return [f for f in found if f[2] < closer]


class Ground:
    """Where pavement and runways are."""

    def __init__(self, g):
        self.g, self.paved = g, paved(g)
        self.runways = unary_union([r['shape'] for r in g['runways'] if r['shape'] is not None])
        self.inner = self.paved.buffer(-1.0)
        shapely.prepare(self.paved)
        shapely.prepare(self.inner)
        shapely.prepare(self.runways)

    def depth(self, p):
        """Meters inside the pavement; 0 outside."""
        point = Point(p)
        return self.paved.boundary.distance(point) if self.paved.contains(point) else 0.0

    def on_runway(self, p):
        point = Point(p)
        return self.runways.contains(point) and self.runways.boundary.distance(point) > TOLERANCE

    def crosses(self, p, q):
        segment = LineString([p, q])
        return self.inner.intersects(segment) and self.inner.intersection(segment).length > 3.0


def gaps(row, limit=60.0):
    """(i, distance, usual spacing or None, why) for the steps of a sorted edge row that look too long."""
    steps = [math.dist(a['p'], b['p']) for a, b in zip(row[:-1], row[1:])]
    found = []
    for i, d in enumerate(steps):
        near = [steps[j] for j in (i - 1, i + 1) if 0 <= j < len(steps)]
        usual = [s for s in near if s <= limit]
        # Both neighbors must be about half: spacing that only changes at the end of a curve is not a skipped light.
        skipped = bool(near) and 1.7 <= d / max(max(near), .01) <= 2.3
        if d > limit or skipped:
            why = f'over {limit:g} m' if d > limit else 'twice its neighbors: a light skipped?'
            found.append((i, d, float(np.median(usual)) if usual else None, why))
    return found


def check(lights, land, limit=60.0):
    """(errors, warnings) as sentences."""
    errors, warnings = [], []
    for a, b, d in doubles(lights):
        errors.append(f'double: {name_of(a)} and {name_of(b)} are {d:.2f} m ({d / FOOT:.1f} ft) apart')
    for name, row in rows_of(lights).items():
        numbers = [light['n'] for light in row]
        if len(set(numbers)) != len(numbers):
            errors.append(f'out of order: row {name} has an order number twice')
        for i, light in enumerate(row):
            kind = light['kind']
            if kind in MAY_BE_PAVED or FLUSH.search(light.get('note', '')):
                continue
            if land.on_runway(light['p']):
                errors.append(f'on a runway: {name_of(light)} ({kind})')
                continue
            depth = land.depth(light['p'])
            if depth <= TOLERANCE:
                continue
            beside = [row[j] for j in (i - 1, i + 1) if 0 <= j < len(row)]
            mouth = len(beside) == 2 and all(land.depth(other['p']) <= TOLERANCE for other in beside)
            what = 'in front of a taxiway mouth' if mouth else 'on pavement'
            text = f'{what}: {name_of(light)} ({kind}), {depth:.1f} m ({depth / FOOT:.0f} ft) inside'
            # A runway edge light where a taxiway joins is real, but it has to be a flush one.
            if kind == 'runway edge':
                warnings.append(text + '. If it is a flush light, say "flush" in its note')
            else:
                errors.append(text)
        if len(row) < 2 or not all(light['kind'] in EDGE_KINDS for light in row):
            continue
        # A row that turns back on itself at one light was numbered wrongly.
        for a, b, c in zip(row, row[1:], row[2:]):
            v, w = np.subtract(b['p'], a['p']), np.subtract(c['p'], b['p'])
            size = np.linalg.norm(v) * np.linalg.norm(w)
            if size > 0 and np.dot(v, w) / size < -.7:
                errors.append(f'out of order: row {name} turns back at order {b["n"]:g}')
        crossing = set()
        for i, (a, b) in enumerate(zip(row[:-1], row[1:])):
            if a['kind'] != 'runway edge' and land.crosses(a['p'], b['p']):
                crossing.add(i)
                warnings.append(f'crosses pavement: row {name} between order {a["n"]:g} and {b["n"]:g}')
        for i, d, _, why in gaps(row, limit):
            if i not in crossing:
                warnings.append(f'gap: row {name} between order {row[i]["n"]:g} and {row[i + 1]["n"]:g}, {distance(d)}, {why}')
    return errors, warnings


def propose(lights, land, limit=60.0, beside=6.0):
    """(new lights, reasons for gaps left alone). Only straight runs beside pavement get a proposal: anything else needs eyes."""
    proposed, left = [], []
    for name, row in rows_of(lights).items():
        if len(row) < 2 or not all(light['kind'] in EDGE_KINDS for light in row):
            continue
        for i, d, usual, _ in gaps(row, limit):
            a, b = row[i], row[i + 1]
            where = f'row {name} between order {a["n"]:g} and {b["n"]:g}'
            count = max(2, round(d / usual) if usual else math.ceil(d / limit))
            points = [tuple(np.add(a['p'], np.subtract(b['p'], a['p']) * k / count)) for k in range(1, count)]
            every = [a['p'], *points, b['p']]
            away = [land.paved.distance(Point(p)) for p in every]
            if land.paved.is_empty:
                reason = 'there are no pavement outlines to check against'
            elif b['n'] <= a['n']:
                reason = 'the two lights have the same order number'
            elif any(land.depth(p) > TOLERANCE or land.on_runway(p) for p in every):
                reason = 'it would put a light on pavement'
            elif land.crosses(a['p'], b['p']):
                reason = 'the straight line crosses pavement'
            elif max(away) > beside:
                reason = f'it leaves the pavement edge by more than {beside:g} m'
            elif max(away) - min(away) > 1.5:
                reason = 'the edge is not straight there'
            else:
                new = [dict(row=name, order=f'{a["n"] + (b["n"] - a["n"]) * k / count:g}', p=p, kind=a['kind'], color=a.get('color', ''),
                            how='rule', confidence='low', heading='', note=f'proposed: gap of {d:.0f} m divided evenly') for k, p in enumerate(points, 1)]
                if any(math.dist(n['p'], o['p']) < 2 for n in new for o in lights + proposed):
                    reason = 'a light of another row is already there'
                else:
                    proposed += new
                    continue
            left.append(f'{where}: no proposal, {reason}')
    return proposed, left


# ---------------------------------------------------------------------------------------------------------------- lights-check

def add_check(p):
    p.add_argument('--gap', type=float, default=60, help='longest step in an edge row without a warning, in meters (default 60, about 200 ft)')
    p.add_argument('--fix-gaps', action='store_true', help='write proposals for straight edges to out/lights-proposed.csv (never to lights.csv)')


def run_check(args):
    ws = Workspace(args.ws)
    if not ws.rows('layout', 'lights.csv'):
        raise WorkspaceError('layout/lights.csv is missing or empty')
    if args.gap <= 0:
        raise WorkspaceError('--gap must be more than 0')
    g = ground(ws)
    land = Ground(g)
    lights, errors = load(ws)
    found, warnings = check(lights, land, args.gap)
    errors += found
    count = {how: sum(light['how'] == how for light in lights) for how in HOWS}
    print(f'{len(lights)} lights in {len(rows_of(lights))} rows. ' + ', '.join(f'{how} {n}' for how, n in count.items()))
    if not g['pavement']:
        print('No pavement outlines in the layout: only the runways were used to judge what is paved.')
    for title, sentences in (('ERRORS', errors), ('warnings', warnings)):
        if sentences:
            print(f'{title} ({len(sentences)})')
            for sentence in sentences:
                print('  ' + sentence)
    if not errors and not warnings:
        print('No doubles, gaps or lights on pavement found.')
    if args.fix_gaps:
        proposed, left = propose(lights, land, args.gap)
        for reason in left:
            print('  ' + reason)
        for light in proposed:
            light['lat'], light['lon'] = (f'{v:.8f}' for v in ws.frame.latlon_uv(*light['p']))
        write_rows(ws.out('lights-proposed.csv'), proposed, FIELDS)
        print(f'{len(proposed)} proposed lights in out/lights-proposed.csv. Look at each; lights.csv was not changed.')
    return 1 if errors else 0


# ---------------------------------------------------------------------------------------------------------------- lights-sketch

def crossings(strips):
    found = []
    for i, a in enumerate(strips):
        for b in strips[i + 1:]:
            hit = LineString([a['a'], a['b']]).intersection(LineString([b['a'], b['b']]))
            if hit.geom_type == 'Point':
                found.append((f'crossing {a.get("name", "")} x {b.get("name", "")}', (hit.x, hit.y)))
    return found


def default_places(strips, lights, wide):
    places = []
    for r in strips:
        names = str(r.get('name', '')).split('/')
        for i, p in enumerate((r['a'], r['b'])):
            end = names[i].strip() if len(names) == 2 else f'{r.get("name", "")}-{i + 1}'
            places.append((f'end-{end}', p))
    places += crossings(strips)
    if lights:
        points = np.array([light['p'] for light in lights])
        high = wide * H / W
        near = [int((np.abs(points - p) < (wide / 2, high / 2)).all(1).sum()) for p in points]
        places.append(('most-lights', tuple(points[int(np.argmax(near))])))
    return places


def named_place(ws, strips, lights, text, wide):
    pair = re.fullmatch(r'\s*(ll:|uv:)?\s*(-?[\d.]+)\s*,\s*(-?[\d.]+)\s*', text)
    if pair:
        try:
            a, b = float(pair[2]), float(pair[3])
        except ValueError:
            raise WorkspaceError(f'--at {text}: not two numbers') from None
        label = f'at {pair[2]},{pair[3]}'
        if pair[1] == 'uv:':
            return label, (a, b)
        # Without a prefix, two numbers that are a lat and lon near the airport are read so; anything else is meters.
        try:
            return label, place(ws.frame, a, b, '--at')
        except WorkspaceError:
            if pair[1] == 'll:':
                raise
            return label, (a, b)
    wanted = text.lower()
    known = default_places(strips, lights, wide)
    for name, p in known:
        if wanted in (name.lower(), name.lower().removeprefix('end-')):
            return name, p
    state = ws.path('state.json')
    for area in read_json(state).get('areas', []) if state.is_file() else []:
        if wanted in (str(area.get('id', '')).lower(), str(area.get('name', '')).lower()) and 'u' in area and 'v' in area:
            return str(area.get('id') or area['name']), (float(area['u']), float(area['v']))
    raise WorkspaceError(f'--at {text}: not a place. Use lat,lon or u,v, an area of state.json, or one of: {", ".join(n for n, _ in known)}')


def mark(d, kind, color, solid, x, y, unit):
    paint = {'blue': BLUE, 'white': (255, 255, 255), 'green': (40, 160, 80), 'red': RED, 'amber': AMBER, 'yellow': AMBER}.get(color.lower(), TEAL)
    r, w = 8 * unit, 2 * unit
    if kind == 'guard light':
        d.rectangle((x - r, y - r * .75, x + r, y + r * .75), fill=AMBER if solid else CREAM, outline=INK if solid else AMBER, width=w)
    elif kind in RUNWAY_SYSTEM:
        d.polygon([(x, y - r * 1.3), (x + r * 1.3, y), (x, y + r * 1.3), (x - r * 1.3, y)], fill=paint if solid else CREAM, outline=INK, width=w)
    else:
        outline = INK if paint == (255, 255, 255) else paint
        d.ellipse((x - r, y - r, x + r, y + r), fill=paint if solid else CREAM, outline=outline, width=2 * w)


def sketch(ws, args, name, middle, land, lights, old):
    """One plan picture. The shapes are drawn at twice the size and reduced; text goes on afterwards."""
    frame, g = ws.frame, land.g
    cu, cv = middle
    s = W / args.wide
    high = args.wide * H / W
    view = box(cu - args.wide / 2, cv - high / 2, cu + args.wide / 2, cv + high / 2)
    image = Image.new('RGB', (2 * W, 2 * H), PAPER)
    d = ImageDraw.Draw(image)
    at = lambda p: (2 * (W / 2 + (p[0] - cu) * s), 2 * (H / 2 - (p[1] - cv) * s))
    inside = lambda p: view.contains(Point(p))
    near = view.buffer(50)

    for part in parts(land.paved.intersection(near)):
        d.polygon([at(c) for c in part.exterior.coords], fill=(196, 192, 182))
        for hole in part.interiors:
            d.polygon([at(c) for c in hole.coords], fill=PAPER)
    for r in g['runways']:
        if r['shape'] is not None:
            for part in parts(r['shape'].intersection(near)):
                d.polygon([at(c) for c in part.exterior.coords], fill=(168, 164, 156))
    for props, points in g['lines']:
        if LineString(points).intersects(near):
            color = {'center': (196, 148, 0), 'taxi': (196, 148, 0), 'hold': RED}.get(props.get('kind'), CREAM)
            d.line([at(p) for p in points], fill=color, width=4)
    for p in old:
        if inside(p):
            x, y = at(p)
            d.line((x - 7, y - 7, x + 7, y + 7), fill=RED, width=3)
            d.line((x - 7, y + 7, x + 7, y - 7), fill=RED, width=3)

    labels = []
    for row in rows_of(lights).values():
        for a, b in zip(row[:-1], row[1:]):
            if a['kind'] in ('guard light', 'papi') or not LineString([a['p'], b['p']]).intersects(view):
                continue
            d.line((at(a['p']), at(b['p'])), fill=BLUE, width=3)
            labels.append((a['p'], b['p']))
    seen = other = 0
    for light in lights:
        if not inside(light['p']):
            continue
        x, y = at(light['p'])
        solid = light['how'] == 'seen'
        seen, other = seen + solid, other + (not solid)
        mark(d, light['kind'], light.get('color', ''), solid, x, y, 2)
    image = image.resize((W, H), Image.Resampling.LANCZOS)
    d = ImageDraw.Draw(image)

    face, small, big = font(args.font, 21), font(args.font, 22), font(args.font, 40)
    unit = FOOT if args.unit == 'ft' else 1.0
    taken = []
    for p, q in labels:
        x, y = ([c / 2 for c in at(p)], [c / 2 for c in at(q)])
        dx, dy = y[0] - x[0], y[1] - x[1]
        size = math.hypot(dx, dy)
        if size < 34:
            continue
        # The number goes on the grass side of the row, where it does not hide pavement.
        step = 18 / s
        beside = ((p[0] + q[0]) / 2 + dy / size * step, (p[1] + q[1]) / 2 + dx / size * step)
        side = -1 if land.paved.contains(Point(beside)) else 1
        m = ((x[0] + y[0]) / 2 + side * dy / size * 20, (x[1] + y[1]) / 2 - side * dx / size * 20)
        text = f'{math.dist(p, q) / unit:.0f}'
        area = box(*d.textbbox(m, text, font=face, anchor='mm'))
        if 85 < m[1] < H - 70 and 15 < m[0] < W - 15 and not any(area.intersects(t) for t in taken):
            taken.append(area)
            d.text(m, text, font=face, fill=INK, anchor='mm', stroke_width=3, stroke_fill=PAPER)

    d.rectangle((0, 0, W, 72), fill=CREAM)
    title = name if name.startswith(('at ', 'crossing ')) else name.replace('-', ' ')
    d.text((24, 36), f'{ws.airport["ident"]}  {title}', font=big, fill=TEXT, anchor='lm')
    d.text((W - 70, 36), 'N', font=small, fill=INK, anchor='rm')
    d.text((W - 110, 36), f'{seen} seen, {other} by plan, rule or guess. Spacing in {"feet" if args.unit == "ft" else "meters"}', font=small, fill=TEAL, anchor='rm')
    north_arrow(d, frame, W - 40, 36, 22)
    d.rectangle((0, H - 56, W, H), fill=CREAM)
    legend = [('taxiway edge', 'blue', True, 'seen'), ('taxiway edge', 'blue', False, 'plan, rule or assumed'), ('guard light', 'amber', True, 'guard light'),
              ('runway edge', 'white', True, 'runway lights (color as filed)')]
    if args.compare:
        legend.append(('old', '', True, f'compared: {Path(args.compare).name}'))
    x, y = 30, H - 28
    for kind, color, solid, text in legend:
        if kind == 'old':
            d.line((x - 5, y - 5, x + 5, y + 5), fill=RED, width=2)
            d.line((x - 5, y + 5, x + 5, y - 5), fill=RED, width=2)
        else:
            mark(d, kind, color, solid, x, y, 1)
        d.text((x + 18, y), text, font=small, fill=INK, anchor='lm')
        x += 56 + d.textlength(text, font=small)
    if args.unit == 'ft':
        feet = 300 if args.wide > 150 else 50
        bar, label = feet * FOOT, f'{feet} ft ({feet * FOOT:.0f} m)'
    else:
        bar = 50 if args.wide > 150 else 10
        label = f'{bar} m ({bar / FOOT:.0f} ft)'
    scale_bar(d, W - 30, H - 18, bar * s, label, font(args.font, 18))
    safe = re.sub(r'[^\w.-]+', '-', name)
    image.save(ws.out(f'lights/{safe}.png'))
    return safe, seen, other


def add_sketch(p):
    # argparse would take "-33.9,151.2" for an option without this.
    p._negative_number_matcher = re.compile(r'^-\.?\d')
    p.add_argument('--at', action='append', metavar='NAME|lat,lon|u,v',
                   help='place to draw; may be given more than once. Prefix ll: or uv: to say what two numbers are (default: runway ends, crossings, busiest place)')
    p.add_argument('--wide', type=float, default=330, help='width of the picture in meters (default 330, about 1100 ft)')
    p.add_argument('--compare', metavar='OLD.csv', help='older lights (lat, lon) drawn as small crosses')
    p.add_argument('--unit', choices=('ft', 'm'), default='ft', help='unit of the spacing numbers (default ft)')
    add_font(p)


def run_sketch(args):
    ws = Workspace(args.ws)
    if not 30 <= args.wide <= 5000:
        raise WorkspaceError('--wide is in meters, from 30 to 5000')
    land = Ground(ground(ws))
    lights, errors = load(ws)
    for error in errors:
        print(error)
    old = []
    if args.compare:
        rows = read_csv(args.compare)
        if rows and ('lat' not in rows[0] or 'lon' not in rows[0]):
            raise WorkspaceError(f'{args.compare} needs the columns lat and lon')
        old = [place(ws.frame, r['lat'], r['lon'], f'{args.compare} line {i}') for i, r in enumerate(rows, 2)]
    strips = land.g['runways']
    places = [named_place(ws, strips, lights, text, args.wide) for text in args.at] if args.at else default_places(strips, lights, args.wide)
    if not places:
        raise WorkspaceError('no runways and no lights: nothing to draw. Use --at')
    for name, middle in places:
        safe, seen, other = sketch(ws, args, name, middle, land, lights, old)
        print(f'out/lights/{safe}.png: {seen} seen, {other} other')
    return 0


# ---------------------------------------------------------------------------------------------------------------- lights-xml

def preset_name(presets, kind, color):
    """(preset, True when airport.json names it)."""
    for key in (f'{kind}/{color}', 'guard light' if kind == 'guard light' else color, color):
        if key in presets:
            return presets[key], True
    if kind == 'guard light':
        return 'CUSTOM_GUARD', False
    if color == 'blue':
        return 'DEFAULT_TAXI_EDGE', False
    return 'CUSTOM_' + re.sub(r'\W+', '_', color or 'nocolor').upper(), False


def to_xml(ws, lights, everything=False):
    """(XML text, notes). One vertex for each light; lights of a row that need another preset or heading get their own element."""
    presets = {str(k).lower(): str(v) for k, v in ws.airport.get('light_presets', {}).items()}
    groups, skipped, notes, unmapped = {}, 0, [], set()
    for name, row in rows_of(lights).items():
        for light in row:
            if light['kind'] in RUNWAY_SYSTEM and not everything:
                skipped += 1
                continue
            heading = light.get('heading', '') if light['kind'] == 'guard light' or light['kind'] in RUNWAY_SYSTEM else ''
            if light['kind'] == 'guard light' and not heading:
                notes.append(f'guard light without a heading: {name_of(light)}')
            preset, mapped = preset_name(presets, light['kind'], light.get('color', '').lower())
            if not mapped:
                unmapped.add(preset)
            groups.setdefault((name, preset, heading), []).append(light)
    root = ET.Element('ApronEdgeLights')
    for i, ((name, preset, heading), row) in enumerate(groups.items(), 1):
        element = ET.SubElement(root, 'EdgeLights', displayName=f'Lights {name}', preset=preset, snapToVertices='TRUE', ref=f'lights-{i}')
        if heading:
            try:
                element.set('heading', f'{float(heading) % 360:g}')
            except ValueError:
                notes.append(f'heading "{heading}" of row {name} is not a number')
        for light in row:
            ET.SubElement(element, 'Vertex', lat=f'{float(light["lat"]):.8f}', lon=f'{wrap(float(light["lon"])):.8f}')
        if len(row) == 1:
            notes.append(f'row {name} has one light: check that the simulator draws an element with one vertex')
    ET.indent(root, ' ')
    if skipped:
        notes.append(f'{skipped} runway, threshold, approach and PAPI lights left out: the Runway element draws those (--all-kinds to include)')
    if unmapped:
        notes.append(f'preset names not set in airport.json "light_presets": {", ".join(sorted(unmapped))}. Each needs a <LightPreset> in the airport file '
                     'or must be known to the simulator')
    comment = ('<!-- Put this element inside the Airport element of the airport XML, replacing any ApronEdgeLights there. '
               f'Every preset name must exist as a LightPreset in that file or be known to the simulator. {SDK_NOTE} -->\n')
    return comment + ET.tostring(root, encoding='unicode') + '\n', notes


def add_xml(p):
    p.add_argument('--out', metavar='FILE.xml', help='where to write (default out/edge-lights.xml)')
    p.add_argument('--all-kinds', action='store_true', help='also write runway, threshold, end, approach and PAPI lights')


def run_xml(args):
    ws = Workspace(args.ws)
    lights, errors = load(ws)
    if errors:
        for error in errors:
            print(error)
        print('Nothing written: fix these first (lights-check).')
        return 1
    if not lights:
        raise WorkspaceError('layout/lights.csv is missing or empty')
    text, notes = to_xml(ws, lights, args.all_kinds)
    target = Path(args.out) if args.out else ws.out('edge-lights.xml')
    # The output is a piece of an airport file. Written over the whole file it would destroy it.
    if target.exists() and not target.read_text(encoding='utf-8', errors='replace').startswith(text.split('\n', 1)[0][:60]):
        raise WorkspaceError(f'{target} exists and was not written by this command. Choose another name.')
    write_text(target, text)
    for note in notes:
        print(note)
    print(f'{text.count("<Vertex ")} lights in {text.count("<EdgeLights ")} EdgeLights rows written to {target}. {SDK_NOTE}')
    return 0


COMMANDS = {
    'lights-check': ('doubles, gaps, lights on pavement and rows out of order in layout/lights.csv', add_check, run_check),
    'lights-sketch': ('plan sketches of light spacing at runway ends, crossings and busy places', add_sketch, run_sketch),
    'lights-xml': ('EdgeLights rows for the MSFS 2024 airport XML. A preset name must exist in the file or be known to the simulator; '
                   'this was not proven for 2024', add_xml, run_xml),
}
