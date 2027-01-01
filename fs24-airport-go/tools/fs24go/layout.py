"""The ground: fill a new workspace from downloaded open data, compare it with surveys, and draw the sheets of the grid walk.

Places are turned into u, v meters of the drawing frame (core.Frame) as soon as they are read. Sizes, middles and "inside" tests are done in those meters only,
because arithmetic on lat and lon fails at 180 degrees and near the poles.
"""
import argparse
import csv
import datetime
import json
import math
import re
from pathlib import Path

import numpy as np
import shapely
from PIL import Image, ImageDraw, ImageFont
from shapely.geometry import LineString, Polygon, box
from shapely.ops import polygonize, unary_union

from .core import Workspace, WorkspaceError, line, polygons, read_json, write_json, write_rows

PAPER, INK, TEXT, TEAL, CREAM = (243, 239, 230), (29, 27, 24), (36, 60, 67), (15, 107, 120), (255, 253, 248)
OUTLINE, RED, BLUE, AMBER = (235, 20, 150), (215, 45, 30), (20, 90, 235), (255, 190, 30)
FOOT = 0.3048
FAR = 50_000.0                      # no part of an airport is this far from its reference point
RUNWAY_FIELDS = ['name', 'lat1', 'lon1', 'lat2', 'lon2', 'width_m', 'displaced1_m', 'displaced2_m', 'surface', 'source']
SOURCE_FIELDS = ['id', 'what', 'date', 'from', 'rights', 'used_for', 'file']
OURAIRPORTS = 'https://davidmegginson.github.io/ourairports-data/runways.csv'
OURAIRPORTS_PLACES = 'https://davidmegginson.github.io/ourairports-data/airports.csv'
OSM_RIGHTS = 'ODbL 1.0, (c) OpenStreetMap contributors'
# Used only for OSM lines that state no width. Everything made with them is marked as assumed.
ASSUMED_WIDTH = {'runway': 30.0, 'taxiway': 15.0, 'taxilane': 10.0}
NOT_PAVEMENT = ('grass', 'building')
HEADER, PANEL_GAP, MARGIN = 70, 10, 0.05


# ---------------------------------------------------------------------------------------------------------------- reading

def number(value, where, default=None):
    if value is None or str(value).strip() == '':
        if default is not None:
            return default
        raise WorkspaceError(f'{where}: a number is missing')
    try:
        result = float(value)
    except ValueError:
        raise WorkspaceError(f'{where}: "{value}" is not a number') from None
    if not math.isfinite(result):
        raise WorkspaceError(f'{where}: "{value}" is not a usable number')
    return result


def _direction(lat, lon):
    p, q = math.radians(lat), math.radians(lon)
    return math.cos(p) * math.cos(q), math.cos(p) * math.sin(q), math.sin(p)


def place(frame, lat, lon, where):
    """u, v of a place. A place far from the airport is nearly always lat and lon in the wrong order, so it is refused."""
    lat, lon = number(lat, where), number(lon, where)
    if abs(lat) <= 90 and abs(lon) <= 360:
        # The angle between the two directions from the earth's middle. A plane projection alone folds the far side back onto the airport.
        together = sum(a * b for a, b in zip(_direction(lat, lon), _direction(frame.lat, frame.lon)))
        if together > math.cos(FAR / 6.37e6):
            return frame.uv(lat, lon)
    raise WorkspaceError(f'{where}: {lat}, {lon} is not near the airport. Are lat and lon swapped?')


def read_csv(file):
    file = Path(file)
    if not file.is_file():
        raise WorkspaceError(f'{file} is missing')
    try:
        with open(file, encoding='utf-8-sig', newline='') as f:
            return list(csv.DictReader(f))
    except (UnicodeDecodeError, csv.Error) as error:
        raise WorkspaceError(f'{file} is not a CSV file in UTF-8 ({error})') from None


def runways(frame, rows, where='layout/runways.csv'):
    """Runways as dicts with ends in u, v, width in meters (None when unknown) and the outline when there is a width."""
    found = []
    for i, row in enumerate(rows, 2):
        at = f'{where} line {i}'
        a = place(frame, row.get('lat1'), row.get('lon1'), at)
        b = place(frame, row.get('lat2'), row.get('lon2'), at)
        width = number(row.get('width_m'), at, 0.0) or None
        shape = None
        if width and a != b:
            shape = LineString([a, b]).buffer(width / 2, cap_style='flat')
        found.append(dict(row, a=a, b=b, width=width, shape=shape))
    return found


def outlines(frame, features, where):
    """(properties, Polygon in u, v) for every polygon of a list of (properties, type, coordinates)."""
    found = []
    for props, kind, coordinates in features:
        for rings in polygons(kind, coordinates):
            turned = [[place(frame, p[1], p[0], f'{where} {props.get("ref", "")}') for p in ring] for ring in rings]
            if not turned or len(turned[0]) < 3:
                continue
            shape = Polygon(turned[0], [r for r in turned[1:] if len(r) > 2])
            found.append((props, shape if shape.is_valid else shape.buffer(0)))
    return found


def buildings(ws):
    found = []
    for file in sorted(ws.path('buildings').glob('*/placements.json')):
        for item in read_json(file):
            u, v = place(ws.frame, item.get('lat'), item.get('lon'), str(file))
            found.append((Path(str(item.get('file', ''))).stem, u, v, float(item.get('heading_true') or 0) + ws.frame.north_at(float(item['lat']), float(item['lon']))))
    return found


def footprints(ws):
    """Outline in u, v of each entry of buildings(ws), or None where the .glb is not there or cannot be read."""
    from .lamps import Model, footprint                      # needs trimesh, which the other commands of this file do not
    found = []
    for file in sorted(ws.path('buildings').glob('*/placements.json')):
        for item in read_json(file):
            shape = None
            try:
                # inside() comes before any look at the file: a path to a server must not even be tried.
                model = ws.inside('buildings', file.parent.name, str(item.get('file') or ''))
                if model.suffix.lower() == '.glb' and model.is_file():
                    shape = footprint(Model(file.parent.name, item, file.parent, model), ws.frame)
            except WorkspaceError as error:
                print(f'{error}. It is drawn as a dot.')
            found.append(None if shape is None or shape.is_empty else shape)
    return found


def ground(ws):
    """Everything of our layout that has a shape, in u, v."""
    frame = ws.frame
    every = outlines(frame, ws.features('pavement'), 'layout/pavement.geojson')
    strips = runways(frame, ws.rows('layout', 'runways.csv'))
    lines = []
    for props, kind, coordinates in ws.features('lines'):
        for part in coordinates if kind == 'MultiLineString' else [coordinates] if kind == 'LineString' else []:
            points = [place(frame, p[1], p[0], f'layout/lines.geojson {props.get("ref", "")}') for p in part]
            if len(points) > 1:
                lines.append((props, points))
    return {'pavement': [(p, s) for p, s in every if p.get('kind') not in NOT_PAVEMENT], 'outlines': every, 'runways': strips, 'lines': lines}


def paved(g):
    """One shape of all pavement of ours. The small grow and shrink closes the hair gaps between polygons drawn one by one."""
    shapes = [s for _, s in g['pavement']] + [r['shape'] for r in g['runways'] if r['shape'] is not None]
    if not shapes:
        return Polygon()
    return unary_union(shapes).buffer(.05, join_style='mitre').buffer(-.05, join_style='mitre')


def parts(shape):
    if shape.geom_type == 'Polygon':
        return [] if shape.is_empty else [shape]
    return [p for g in getattr(shape, 'geoms', []) for p in parts(g)]


# ---------------------------------------------------------------------------------------------------------------- drawing

def font(file, size):
    try:
        return ImageFont.truetype(file, size) if file else ImageFont.load_default(size)
    except OSError:
        raise WorkspaceError(f'cannot read the font {file}') from None


def add_font(parser):
    parser.add_argument('--font', metavar='FILE.ttf', help='TrueType font for the pictures')


def north_arrow(draw, frame, x, y, size, color=INK, width=3):
    du, dv = frame.turn(0, 1)
    dx, dy = du, -dv
    tip, tail = (x + dx * size, y + dy * size), (x - dx * size, y - dy * size)
    draw.line((tail, tip), fill=color, width=width)
    head = [(tip[0] - dx * size * .8 + s * dy * size * .45, tip[1] - dy * size * .8 - s * dx * size * .45) for s in (1, -1)]
    draw.polygon([tip, *head], fill=color)


def scale_bar(draw, right, y, pixels, label, face):
    draw.line((right - pixels, y, right, y), fill=INK, width=4)
    for x in (right - pixels, right):
        draw.line((x, y - 7, x, y + 7), fill=INK, width=2)
    draw.text((right - pixels / 2, y - 8), label, font=face, fill=INK, anchor='mb')


# ---------------------------------------------------------------------------------------------------------------- bootstrap

def overpass_query(lat, lon, radius):
    around = f'(around:{radius:.0f},{float(lat):.6f},{float(lon):.6f})'
    return ('[out:json][timeout:90];\n(\n'
            f'  way["aeroway"]{around};\n  relation["aeroway"~"apron|taxiway|runway|terminal|hangar"]{around};\n'
            f'  way["building"]{around};\n  relation["building"]{around};\n'
            ');\nout body geom;')


def metres_tag(text):
    """An OSM width such as "23", "23 m", "75 ft" or "75'" in meters, or None."""
    found = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(m|ft|feet|')?\s*", str(text or ''))
    if not found:
        return None
    value = float(found[1].replace(',', '.')) * (1 if found[2] in (None, 'm') else FOOT)
    return value or None


def osm_rings(element, ways):
    """Outer and inner lines of a way or relation as lists of (lon, lat)."""
    def points(way):
        if way.get('geometry'):
            return [(p['lon'], p['lat']) for p in way['geometry'] if p]
        return [ways['nodes'][n] for n in way.get('nodes', []) if n in ways['nodes']]
    if element['type'] == 'way':
        return [points(element)], []
    outer, inner = [], []
    for member in element.get('members', []):
        if member.get('type') != 'way':
            continue
        way = member if member.get('geometry') else ways['ways'].get(member.get('ref'))
        if way:
            (inner if member.get('role') == 'inner' else outer).append(points(way))
    return outer, inner


def osm_features(data, frame, assume):
    """(pavement features, building features, notes) from an Overpass JSON answer."""
    elements = data.get('elements') if isinstance(data, dict) else None
    if not isinstance(elements, list):
        raise WorkspaceError('this is not an Overpass JSON answer: it has no "elements"')
    ways = {'nodes': {e['id']: (e['lon'], e['lat']) for e in elements if e['type'] == 'node' and 'lat' in e},
            'ways': {e['id']: e for e in elements if e['type'] == 'way'}}
    pavement, houses, notes = [], [], {'assumed width': 0, 'line without width, left out': 0, 'open or broken outline, left out': 0}

    def flat(points):
        return [frame.en(lat, lon) for lon, lat in points]

    def back(ring):
        return [[round(lon, 8), round(lat, 8)] for lat, lon in (frame.latlon(e, n) for e, n in ring)]

    for element in elements:
        tags = element.get('tags') or {}
        aeroway = tags.get('aeroway')
        if element['type'] not in ('way', 'relation'):
            continue
        if aeroway in ('terminal', 'hangar') or (tags.get('building') not in (None, 'no') and not aeroway):
            kind = 'building'
        elif aeroway in ('runway', 'taxiway', 'taxilane', 'apron', 'helipad'):
            kind = {'taxilane': 'taxiway', 'helipad': 'apron'}.get(aeroway, aeroway)
        else:
            continue
        outer, inner = osm_rings(element, ways)
        how, width_note, shapes = 'plan', '', []
        closed = element['type'] == 'way' and len(outer[0]) > 3 and outer[0][0] == outer[0][-1]
        as_line = element['type'] == 'way' and aeroway in ASSUMED_WIDTH and not (closed and tags.get('area') == 'yes')
        if as_line:
            width = metres_tag(tags.get('width'))
            if width is None:
                width = ASSUMED_WIDTH[aeroway] if assume else None
                if width is None:
                    notes['line without width, left out'] += 1
                    continue
                how, width_note = 'assumed', f'assumed width {width:.0f} m'
                notes['assumed width'] += 1
            if len(outer[0]) > 1:
                shapes = parts(LineString(flat(outer[0])).buffer(width / 2, cap_style='flat', join_style='round'))
        else:
            # Relation outlines often come in pieces; polygonize joins them into rings.
            rings = list(polygonize(unary_union([LineString(flat(r)) for r in outer if len(r) > 1])))
            holes = list(polygonize(unary_union([LineString(flat(r)) for r in inner if len(r) > 1])))
            if rings:
                shape = unary_union(rings)
                shapes = parts(shape.difference(unary_union(holes)) if holes else shape)
        if not shapes:
            notes['open or broken outline, left out'] += 1
            continue
        for i, shape in enumerate(shapes):
            ref = f'osm-{element["type"]}-{element["id"]}' + (f'-{i + 1}' if len(shapes) > 1 else '')
            name = tags.get('ref') or tags.get('name') or ''
            props = {'ref': ref, 'kind': kind, 'name': name, 'surface': tags.get('surface', ''), 'how': how}
            if width_note:
                props['width_note'] = width_note
            rings = [back(shape.exterior.coords), *(back(r.coords) for r in shape.interiors)]
            (houses if kind == 'building' else pavement).append({'type': 'Feature', 'properties': props, 'geometry': {'type': 'Polygon', 'coordinates': rings}})
    return pavement, houses, notes


def register(ws, row):
    """Add or replace one line of sources.csv, keeping whatever else the person wrote there."""
    rows = ws.rows('sources.csv')
    for number_in_file, r in enumerate(rows, 2):
        if None in r:
            raise WorkspaceError(f'sources.csv, line {number_in_file}: more cells than columns. Put text with a comma in quotes.')
    fields = list(rows[0]) if rows else []
    fields += [f for f in SOURCE_FIELDS if f not in fields]
    rows = [r for r in rows if r.get('id') != row['id']] + [row]
    write_rows(ws.path('sources.csv'), rows, fields)


def file_date(file):
    return datetime.date.fromtimestamp(Path(file).stat().st_mtime).isoformat()


def ourairports_rows(file, ident):
    rows, left_out = [], []
    for r in read_csv(file):
        if 'airport_ident' not in r:
            raise WorkspaceError(f'{file} is not the OurAirports runways.csv: it has no airport_ident column')
        if r['airport_ident'].strip().upper() != ident.upper():
            continue
        name = f'{r.get("le_ident", "")}/{r.get("he_ident", "")}'.strip('/')
        ends = [r.get(k, '').strip() for k in ('le_latitude_deg', 'le_longitude_deg', 'he_latitude_deg', 'he_longitude_deg')]
        if r.get('closed') == '1':
            left_out.append(f'{name}: closed')
        elif not all(ends):
            left_out.append(f'{name}: no coordinates for both ends')
        else:
            def meters(key, blank):
                return f'{float(r[key]) * FOOT:.2f}' if r.get(key, '').strip() else blank
            rows.append(dict(name=name, lat1=ends[0], lon1=ends[1], lat2=ends[2], lon2=ends[3], width_m=meters('width_ft', ''),
                             displaced1_m=meters('le_displaced_threshold_ft', '0'), displaced2_m=meters('he_displaced_threshold_ft', '0'),
                             surface=r.get('surface', ''), source='ourairports'))
    return rows, left_out


NEAR, TOGETHER, SMALL = 150.0, 60.0, 60.0                     # meters to pavement, meters between buildings of one area, square meters of a shed


def plain_name(text):
    """A name from a map that anybody can edit, safe to print inside a command: letters, digits and a few signs."""
    return re.sub(r'\s+', ' ', re.sub(r"[^\w .,()&+-]", ' ', str(text))).strip(' -')[:60]


def house_shapes(frame, houses):
    """(name, Polygon in u, v), largest first."""
    found = outlines(frame, [(f['properties'], f['geometry']['type'], f['geometry']['coordinates']) for f in houses], 'buildings')
    return sorted(((plain_name(p.get('name') or ''), s) for p, s in found), key=lambda x: -x[1].area)


def suggest_areas(shapes, land, most=12):
    """[(id, name, u, v, count)]: groups of buildings near pavement, largest first. Named after their largest named building."""
    near = [(name, s) for name, s in shapes if s.area >= SMALL and (land.is_empty or s.distance(land) <= NEAR)]
    if not near:
        return []
    blobs = parts(unary_union([s.buffer(TOGETHER / 2) for _, s in near]))
    groups = [[] for _ in blobs]
    tree = shapely.STRtree(blobs)
    for name, s in near:
        groups[tree.query(s, predicate='intersects')[0]].append((name, s))
    found, used = [], set()
    for group in sorted(groups, key=lambda g: -sum(s.area for _, s in g))[:most]:
        middle = unary_union([s for _, s in group]).centroid
        name = next((name for name, _ in group if name), f'Group {len(found) + 1}')
        ident = base = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:24].strip('-') or f'group-{len(found) + 1}'
        while ident in used:
            ident = f'{base}-{len(used) + 1}'
        used.add(ident)
        found.append((ident, name, middle.x, middle.y, len(group)))
    return found


def report_buildings(ws, pavement, houses, most=40):
    shapes = house_shapes(ws.frame, houses)
    named = [(name, s.centroid) for name, s in shapes if name]
    if named:
        print(f'{len(named)} buildings have a name, largest first:')
        for name, c in named[:most]:
            print(f'  U {round(c.x):7}  V {round(c.y):7}  {name}')
        if len(named) > most:
            print(f'  and {len(named) - most} more in official/osm-buildings.geojson')
    land = unary_union([s for _, s in outlines(ws.frame, [(f['properties'], f['geometry']['type'], f['geometry']['coordinates']) for f in pavement], 'pavement')])
    areas = suggest_areas(shapes, land)
    if areas:
        print('Suggested areas: groups of buildings near pavement. Join, rename or leave out as you like:')
        for ident, name, u, v, count in areas:
            print(f'  python tools/go.py set --ws "{ws.root}" --add-area {ident} "{name}" {round(u)} {round(v)}     ({count} building{"s" if count > 1 else ""})')


def print_query(args):
    """Works without a workspace, so that the first look at an airport needs nothing but its place."""
    if (args.lat is None) != (args.lon is None):
        raise WorkspaceError('give both --lat and --lon')
    lat, lon = args.lat, args.lon
    if lat is None:
        if not (Path(args.ws) / 'airport.json').is_file():
            raise WorkspaceError('there is no workspace here. Say where the airport is: go.py bootstrap --query --lat LAT --lon LON --ident IDENT, or use --ws FOLDER')
        ws = Workspace(args.ws)
        lat, lon, ident = ws.airport['lat'], ws.airport['lon'], args.ident or ws.airport['ident']
    else:
        ident = args.ident or 'the airport'
    if not (abs(float(lat)) <= 90 and abs(float(lon)) <= 180 and 100 <= args.radius <= 20000):
        raise WorkspaceError('--lat must be from -90 to 90, --lon from -180 to 180, --radius from 100 to 20000 meters')
    print('OurAirports, public domain:')
    print(f'  place, name and elevation: {OURAIRPORTS_PLACES}   (find {ident} in the column ident)')
    print(f'  runways: {OURAIRPORTS}   (find {ident} in the column airport_ident)')
    print('OpenStreetMap: paste this into https://overpass-turbo.eu and export the raw data as JSON (data is ODbL):\n')
    print(overpass_query(lat, lon, args.radius))


def add_bootstrap(p):
    p.add_argument('--ourairports', metavar='FOLDER_OR_runways.csv', help='OurAirports runways.csv that you downloaded (public domain)')
    p.add_argument('--osm', metavar='FILE.json', help='Overpass JSON answer that you downloaded (ODbL)')
    p.add_argument('--query', action='store_true', help='print the Overpass query and the OurAirports addresses, and do nothing else')
    p.add_argument('--radius', type=float, default=3000, help='meters around the reference point for --query (default 3000, about 9800 ft)')
    p.add_argument('--lat', type=float, help='for --query without a workspace')
    p.add_argument('--lon', type=float, help='for --query without a workspace')
    p.add_argument('--ident', help='identifier in OurAirports, if it differs from airport.json')
    p.add_argument('--assume-widths', action=argparse.BooleanOptionalAction, default=True,
                   help='make outlines for OSM lines without a width, marked as assumed (default: yes)')
    p.add_argument('--force', action='store_true', help='overwrite an existing layout/runways.csv')


def run_bootstrap(args):
    if args.query:
        print_query(args)
        return 0
    ws = Workspace(args.ws)
    ident = args.ident or ws.airport['ident']
    if not args.ourairports and not args.osm:
        raise WorkspaceError('give --ourairports and/or --osm, or --query to see where to get the files')
    file = Path(args.ourairports or '')
    file = file / 'runways.csv' if file.is_dir() else file
    # Both are looked for before anything is written, or a typing error in one leaves half a start.
    for given, wanted in ((args.ourairports, file), (args.osm, Path(args.osm or ''))):
        if given and not wanted.is_file():
            raise WorkspaceError(f'{wanted} is missing. Nothing was written. go.py bootstrap --query says where to get the files')
    if args.ourairports:
        rows, left_out = ourairports_rows(file, ident)
        for note in left_out:
            print(f'left out {note}')
        if not rows:
            raise WorkspaceError(f'no usable runway for {ident} in {file}. OurAirports may use another identifier: try --ident')
        runways(ws.frame, rows, str(file))                       # refuses an airport that is somewhere else
        target = ws.path('layout', 'runways.csv')
        if target.exists() and not args.force:
            print('layout/runways.csv exists and was kept. Use --force to replace it.')
        else:
            write_rows(target, rows, RUNWAY_FIELDS)
            register(ws, dict(id='ourairports-runways', what='runway ends and sizes', date=file_date(file), rights='public domain',
                              used_for='layout/runways.csv', file=file.name, **{'from': OURAIRPORTS}))
            print(f'layout/runways.csv: {len(rows)} runways. OurAirports is not a survey; check the ends against an official one.')
    if args.osm:
        there = [n for n in ('osm-pavement', 'osm-buildings') if ws.path('official', f'{n}.geojson').exists()]
        if there and not args.force:
            raise WorkspaceError(f'official/{there[0]}.geojson exists and was kept. Use --force to replace it.')
        data = read_json(args.osm)
        pavement, houses, notes = osm_features(data, ws.frame, args.assume_widths)
        for name, features in (('osm-pavement', pavement), ('osm-buildings', houses)):
            write_json(ws.path('official', f'{name}.geojson'), {'type': 'FeatureCollection', 'license': OSM_RIGHTS, 'features': features})
            register(ws, dict(id=name, what=name.replace('-', ' '), date=file_date(args.osm), rights=OSM_RIGHTS,
                              used_for=f'official/{name}.geojson', file=Path(args.osm).name, **{'from': 'openstreetmap.org via Overpass'}))
            print(f'official/{name}.geojson: {len(features)} outlines')
        for note, count in notes.items():
            if count:
                print(f'  {note}: {count}')
        report_buildings(ws, pavement, houses)
        print(f'These files are {OSM_RIGHTS}. Anything you publish that is derived from them must credit OSM and keep that license.')
    return 0


# ---------------------------------------------------------------------------------------------------------------- runways

def add_profile(p):
    p.add_argument('--step', type=float, default=75.0, help='meters between two points (default 75)')
    p.add_argument('--force', action='store_true', help='overwrite layout/runway-profile.csv')


def run_profile(args):
    """Heights along each runway from the terrain grid: the median across the middle 10 m, or across the whole width of a narrower runway."""
    from .airport_xml import elevation
    from .ground import Terrain
    ws = Workspace(args.ws)
    spec, rows, target = ws.airport.get('terrain'), runways(ws.frame, ws.rows('layout', 'runways.csv')), ws.path('layout', 'runway-profile.csv')
    if not spec:
        raise WorkspaceError('airport.json has no "terrain". The profile needs a grid of bare ground heights above mean sea level, see references/workspace.md')
    if not rows:
        raise WorkspaceError('layout/runways.csv is missing or empty')
    if target.exists() and not args.force:
        raise WorkspaceError('layout/runway-profile.csv exists. Use --force to replace it')
    if not 5 <= args.step <= 1000:
        raise WorkspaceError('--step must be 5 to 1000 meters')
    terrain = Terrain(ws.inside(spec.get('file', '') if isinstance(spec, dict) else spec))
    field = elevation(ws)
    found = []
    for row in rows:
        a, b = np.array(row['a']), np.array(row['b'])
        length = float(np.hypot(*(b - a)))
        if length < 50:
            raise WorkspaceError(f'runway {row["name"]} is {length:.0f} m long. Check the ends.')
        along = (b - a) / length
        side, ratios = np.array([-along[1], along[0]]), np.linspace(0, 1, max(2, round(length / args.step) + 1))
        half = min(5.0, (row['width'] or 10) / 2)
        spots = (a + ratios[:, None] * (b - a))[:, None] + np.linspace(-half, half, 11)[None, :, None] * side
        z = terrain.sea_level(spots[..., 0], spots[..., 1])
        if np.isnan(z).all(axis=1).any():
            raise WorkspaceError(f'runway {row["name"]}: the terrain grid does not cover it from end to end')
        heights = np.nanmedian(z, axis=1)
        if abs(float(np.median(heights)) - field) > 30:
            raise WorkspaceError(f'runway {row["name"]}: the terrain says {np.median(heights):.1f} m, elevation_m says {field:.1f} m. Check feet or meters, and sea level or ellipsoid')
        slope = np.abs(np.diff(heights)) / (length / (len(ratios) - 1)) * 100
        print(f'{row["name"]:10}{len(ratios):4} points, {heights[0]:.2f} m at end 1, {heights[-1]:.2f} m at end 2, {heights.min():.2f} to {heights.max():.2f} m, steepest {slope.max():.2f} percent')
        if slope.max() > 3:
            print(f'{row["name"]}: STEEPER THAN A RUNWAY. Look for a building, a bridge or a gap in the terrain grid')
        found += [dict(runway=str(row['name']).strip(), ratio=f'{r:.9f}', height_m=f'{h:.3f}') for r, h in zip(ratios, heights)]
    write_rows(target, found, ['runway', 'ratio', 'height_m'])
    print(f'layout/runway-profile.csv: {len(found)} points. Compare the ends with the published threshold elevations.')


def runway_key(name):
    return tuple(sorted(part.strip().upper().lstrip('0') for part in str(name).split('/')))


def end_name(name, i):
    # The painted number is taken from the name only: it is magnetic in most places and true in some, so a heading cannot give it.
    pieces = str(name).split('/')
    return pieces[i].strip() if len(pieces) == 2 else str(i + 1)


def add_runways(p):
    p.add_argument('--ends', metavar='FILE.csv', help='surveyed ends with the columns name,lat1,lon1,lat2,lon2')


def run_runways(args):
    ws = Workspace(args.ws)
    rows = ws.rows('layout', 'runways.csv')
    if not rows:
        raise WorkspaceError('layout/runways.csv is missing or empty')
    runways(ws.frame, rows)                                      # same checks as for drawing
    survey = {}
    if args.ends:
        found = read_csv(args.ends)
        runways(ws.frame, found, args.ends)
        survey = {runway_key(r.get('name')): r for r in found}
    print(f'{"runway":10}{"length m":>10}{"length ft":>11}{"true 1>2":>10}{"width m":>9}{"width ft":>10}{"displaced 1 m / ft":>21}{"displaced 2 m / ft":>21}')
    notes = []
    for row in rows:
        ends = [(float(row['lat1']), float(row['lon1'])), (float(row['lat2']), float(row['lon2']))]
        length, heading = line(*ends[0], *ends[1])
        width, d1, d2 = (number(row.get(k), 'layout/runways.csv', 0.0) for k in ('width_m', 'displaced1_m', 'displaced2_m'))
        wide = (f'{width:9.1f}{width / FOOT:10.0f}' if width else f'{"?":>9}{"?":>10}')
        moved = ''.join(f'{f"{d:.1f} / {d / FOOT:.0f}":>21}' for d in (d1, d2))
        print(f'{row["name"]:10}{length:10.1f}{length / FOOT:11.0f}{heading:10.3f}{wide}{moved}')
        painted = re.match(r'\s*(\d{1,2})[LCRlcr]?\s*/', str(row['name']))
        # Names are magnetic and old, so only a difference that cannot come from that counts.
        if painted and abs((heading - 10 * int(painted[1]) + 180) % 360 - 180) > 90:
            notes.append(f'{row["name"]}: the heading from end 1 to end 2 is {heading:.0f}, but {painted[1]} is painted at end 1. The ends look swapped.')
        if not args.ends:
            continue
        other = survey.get(runway_key(row['name']))
        if other is None:
            notes.append(f'{row["name"]}: not in {Path(args.ends).name}')
            continue
        true = [(float(other['lat1']), float(other['lon1'])), (float(other['lat2']), float(other['lon2']))]
        # The survey may list the ends the other way round. Its name says so; the nearer end must not decide, or swapped ends would look perfect.
        first = [runway_key(str(r['name']).split('/')[0]) for r in (row, other)]
        if first[0] != first[1]:
            true.reverse()
        if line(*ends[0], *true[1])[0] < line(*ends[0], *true[0])[0]:
            notes.append(f'{row["name"]}: THE ENDS ARE SWAPPED against the survey. End 1 must be where {end_name(row["name"], 0)} is painted. Displaced thresholds belong to the ends too.')
        for i in range(2):
            distance, direction = line(*true[i], *ends[i])
            toward = f' toward {direction:03.0f} deg true' if distance >= .05 else ''
            notes.append(f'{row["name"]} end {end_name(row["name"], i)}: ours is {distance:.2f} m ({distance / FOOT:.1f} ft) from the survey{toward}')
        true_length, true_heading = line(*true[0], *true[1])
        turn = (heading - true_heading + 180) % 360 - 180
        aside = length * math.sin(math.radians(turn))
        side = 'to the right of' if aside > 0 else 'to the left of'
        meaning = 'on' if abs(aside) < .05 else f'{abs(aside):.2f} m ({abs(aside) / FOOT:.1f} ft) {side}'
        longer = length - true_length
        notes.append(f'{row["name"]}: heading differs by {turn:+.3f} deg, length by {longer:+.1f} m ({longer / FOOT:+.0f} ft). '
                     f'With end {end_name(row["name"], 0)} placed exactly, the far end would lie {meaning} the surveyed centerline.')
    for note in notes:
        print(note)
    return 0


# ---------------------------------------------------------------------------------------------------------------- offset

def robust_shift(a, b, ids=False, reach=30.0):
    """Shift to ADD to the points a (e, n) to reach b. Without ids, points are paired when each is the other's nearest."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    shift = np.zeros(2)
    for _ in range(1 if ids else 6):
        if ids:
            pairs = [(i, i) for i in range(len(a))]
        else:
            d = np.linalg.norm(a[:, None, :] + shift - b[None, :, :], axis=2)
            nearest = d.argmin(1)
            pairs = [(i, j) for i, j in enumerate(nearest) if d[:, j].argmin() == i and d[i, j] <= reach]
        if not pairs:
            raise WorkspaceError(f'no pair of points is within {reach:.0f} m. Check that both files are the same place, or raise --reach')
        diff = np.array([b[j] - a[i] for i, j in pairs])
        keep = np.ones(len(diff), bool)
        for _ in range(4):
            middle = np.median(diff[keep], axis=0)
            miss = np.linalg.norm(diff - middle, axis=1)
            keep = miss <= max(3 * 1.4826 * np.median(miss[keep]), .5)
        shift = np.median(diff[keep], axis=0)
    used = diff[keep]
    spread = 1.4826 * np.median(np.abs(used - shift), axis=0)
    # Standard error of a median.
    error = float(np.linalg.norm(1.2533 * spread / math.sqrt(len(used))))
    before, after = (float(np.median(np.linalg.norm(used - s, axis=1))) for s in (0, shift))
    return dict(shift=shift, spread=spread, error=error, before=before, after=after, used=len(used), pairs=len(diff),
                zero=float(np.hypot(*shift)) <= max(2 * error, .05))


def add_offset(p):
    p.add_argument('a', metavar='A.csv', help='places read from the picture or source to be corrected: lat, lon and optionally id')
    p.add_argument('b', metavar='B.csv', help='the same places from the source you trust (the survey)')
    p.add_argument('--reach', type=float, default=30, help='largest distance for a pair without ids, in meters (default 30, about 100 ft)')


def run_offset(args):
    ws = Workspace(args.ws)
    sets = []
    for name in (args.a, args.b):
        rows = read_csv(name)
        if not rows or 'lat' not in rows[0] or 'lon' not in rows[0]:
            raise WorkspaceError(f'{name} needs the columns lat and lon and at least one row')
        for i, r in enumerate(rows, 2):
            place(ws.frame, r['lat'], r['lon'], f'{name} line {i}')
        # East and north, not u and v: airport.json shifts are to the east and north.
        sets.append([((r.get('id') or '').strip(), ws.frame.en(float(r['lat']), float(r['lon']))) for r in rows])
    by_a, by_b = ({i: p for i, p in s if i} for s in sets)
    common = [i for i in by_a if i in by_b]
    if common:
        found = robust_shift([by_a[i] for i in common], [by_b[i] for i in common], ids=True)
        how = 'paired by id'
    else:
        found = robust_shift([p for _, p in sets[0]], [p for _, p in sets[1]], reach=args.reach)
        how = 'paired by nearness. In evenly spaced rows this can pair neighbors: give ids if the shift may be near the spacing'
    (e, n), (se, sn) = found['shift'], found['spread']
    print(f'{found["pairs"]} pairs {how}; {found["used"]} used after trimming.')
    print(f'shift_e {e:+.2f}   shift_n {n:+.2f}   (meters to ADD to A to reach B; in feet {e / FOOT:+.1f} and {n / FOOT:+.1f})')
    print(f'spread of the pairs: east {se:.2f} m, north {sn:.2f} m; uncertainty of the shift about {found["error"]:.2f} m')
    print(f'middle miss: {found["before"]:.2f} m with no shift, {found["after"]:.2f} m with this shift')
    if found['used'] < 5:
        print(f'Only {found["used"]} pairs: too few to judge the shift. Read more points.')
    elif found['zero']:
        print('Zero is as good: the shift is not larger than its own uncertainty. Keep shift_e 0 and shift_n 0.')
    else:
        print(f'For airport.json, in the picture that A was read from: "shift_e": {e:.2f}, "shift_n": {n:.2f}')
    return 0


# ---------------------------------------------------------------------------------------------------------------- walk sheets

def row_letters(i):
    return (row_letters(i // 26 - 1) if i >= 26 else '') + chr(65 + i % 26)


def sector_window(grid, name):
    found = re.fullmatch(r'([A-Z]+)(\d+)', name.upper())
    if not found or int(found[2]) < 1:
        raise WorkspaceError(f'"{name}" is not a sector name such as B3')
    row = 0
    for letter in found[1]:
        row = row * 26 + ord(letter) - 64
    size, column = grid['size'], int(found[2]) - 1
    u0, v1 = grid['left'] + column * size, grid['top'] - (row - 1) * size
    return u0, v1 - size, u0 + size, v1


def sector_range(grid, shapes):
    """(rows, columns) that the layout reaches."""
    _, bottom, right, _ = shapely.total_bounds(shapes)
    return max(1, math.ceil((grid['top'] - bottom) / grid['size'])), max(1, math.ceil((right - grid['left']) / grid['size']))


def asked_sectors(grid, shapes, names):
    """The names in capitals. One outside the grid is refused, because its sheet would be empty paper that looks like a result."""
    size, (rows, columns) = grid['size'], sector_range(grid, shapes)
    for name in names:
        u0, _, _, v1 = sector_window(grid, name)
        if round((grid['top'] - v1) / size) >= rows or round((u0 - grid['left']) / size) >= columns:
            raise WorkspaceError(f'sector {name.upper()} is outside the grid. Sectors go from A1 to {row_letters(rows - 1)}{columns}')
    return [name.upper() for name in names]


def sector_of(grid, u, v):
    if v > grid['top'] or u < grid['left']:
        return ''                                            # outside the grid, which starts at A1
    return f'{row_letters(int((grid["top"] - v) // grid["size"]))}{int((u - grid["left"]) // grid["size"]) + 1}'


def content(ws, g):
    """Every shape of the layout, to find the squares that need a sheet."""
    lights = [shapely.Point(place(ws.frame, r.get('lat'), r.get('lon'), 'layout/lights.csv')) for r in ws.rows('layout', 'lights.csv')]
    return [s for _, s in g['outlines']] + [r['shape'] or LineString([r['a'], r['b']]) for r in g['runways']] \
        + [LineString(p) for _, p in g['lines']] + lights + [shapely.Point(u, v) for _, u, v, _ in buildings(ws)]


def walk_grid(ws, shapes, size, new=False):
    """The grid is kept in layout/walk-grid.json, so that a sector keeps its name when the layout grows. WALK.md refers to these names."""
    file = ws.path('layout', 'walk-grid.json')
    left, bottom, right, top = shapely.total_bounds(shapes)
    if file.is_file() and not new:
        grid = read_json(file)
        if size and size != grid['size']:
            raise WorkspaceError(f'the sectors are {grid["size"]:.0f} m. Add --new-grid to change the size (sector names change)')
        if left < grid['left'] - .01 or top > grid['top'] + .01:
            print('Some of the layout is left of or above the grid and gets no sheet. --new-grid renames the sectors and covers it.')
        return grid
    size = size or 400.0
    if not 20 <= size <= 5000:
        raise WorkspaceError('--size is the width of a square in meters, from 20 to 5000')
    grid = {'size': size, 'left': math.floor(left / size) * size, 'top': math.ceil(top / size) * size}
    write_json(file, grid)
    return grid


def draw_layout(size, to_pixel, g, lights, houses, face):
    """Our layout as a transparent picture, drawn at twice the size and reduced so that the lines are smooth."""
    big = Image.new('RGBA', (size * 2, size * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    at = lambda p: tuple(2 * c for c in to_pixel(p))

    def path(points, color, width):
        d.line([at(p) for p in points], fill=INK + (170,), width=width + 3, joint='curve')
        d.line([at(p) for p in points], fill=color, width=width, joint='curve')

    for _, shape in g['outlines']:
        for ring in (shape.exterior, *shape.interiors):
            path(ring.coords, OUTLINE, 4)
    for r in g['runways']:
        path(r['shape'].exterior.coords if r['shape'] is not None else [r['a'], r['b']], OUTLINE, 4)
    for props, points in g['lines']:
        color = {'center': (255, 205, 0), 'taxi': (255, 205, 0), 'hold': (255, 70, 50), 'stand': (80, 230, 120)}.get(props.get('kind'), (255, 255, 255))
        path(points, color, 3)
    for light, p in lights:
        x, y = at(p)
        fill = BLUE if light.get('how') == 'seen' else CREAM
        d.ellipse((x - 9, y - 9, x + 9, y + 9), fill=INK)
        d.ellipse((x - 7, y - 7, x + 7, y + 7), fill=fill, outline=BLUE, width=3)
    for name, u, v, heading, (du, dv), shape in houses:
        x, y = at((u, v))
        if shape is not None:
            for part in parts(shape):
                for ring in (part.exterior, *part.interiors):
                    path(ring.coords, AMBER, 4)
        else:
            d.rectangle((x - 9, y - 9, x + 9, y + 9), fill=AMBER, outline=INK, width=3)
            d.line((x, y, x + du * 26, y - dv * 26), fill=INK, width=4)
        d.text((x + 16, y), name, font=face, fill=CREAM, anchor='lm', stroke_width=4, stroke_fill=INK)
    return big.resize((size, size), Image.Resampling.LANCZOS)


def add_sheets(p):
    p.add_argument('--size', type=float, help='width of a square in meters (default 400, about 1300 ft; kept for later runs)')
    p.add_argument('--sector', action='append', metavar='B3', help='only this sector; may be given more than once')
    p.add_argument('--picture', nargs='+', metavar='NAME', help='other pictures to set beside the base image (default: all)')
    p.add_argument('--pixels', type=int, default=900, help='width of one panel in pixels (default 900)')
    p.add_argument('--new-grid', action='store_true', help='lay the sectors out again; their names change')
    add_font(p)


def run_sheets(args):
    ws = Workspace(args.ws)
    frame, g = ws.frame, ground(ws)
    shapes = content(ws, g)
    if not shapes:
        raise WorkspaceError('the layout is empty: nothing to walk')
    if not 200 <= args.pixels <= 3000:
        raise WorkspaceError('--pixels must be from 200 to 3000')
    grid = walk_grid(ws, shapes, args.size, args.new_grid)
    pictures = ws.pictures()
    # A new workspace already names its base image, long before there is one.
    base = ws.base if pictures else None
    unknown = [n for n in [base, *(args.picture or [])] if n and n not in pictures]
    if unknown:
        raise WorkspaceError(f'airport.json has no picture "{unknown[0]}"')
    others = [n for n in (args.picture or pictures) if n != base]
    if not base:
        print('No picture in airport.json: the sheets show the layout on plain paper.')
    tree = shapely.STRtree(shapes)
    if args.sector:
        names = asked_sectors(grid, shapes, args.sector)
    else:
        # A shape may cover several squares, so test each square against the shapes near it.
        rows, columns = sector_range(grid, shapes)
        every = [f'{row_letters(r)}{c + 1}' for r in range(rows) for c in range(columns)]
        names = [n for n in every if len(tree.query(box(*sector_window(grid, n)), predicate='intersects'))]
    lights = [(r, place(frame, r.get('lat'), r.get('lon'), 'layout/lights.csv')) for r in ws.rows('layout', 'lights.csv')]
    houses = [(*h, frame.turn(math.sin(math.radians(h[3])), math.cos(math.radians(h[3]))), shape) for h, shape in zip(buildings(ws), footprints(ws))]
    size = args.pixels
    big, small = font(args.font, 34), font(args.font, 20)
    label, names_face = font(args.font, 26), font(args.font, 30)
    for name in names:
        u0, v0, u1, v1 = sector_window(grid, name)
        wide = (u1 - u0) * (1 + 2 * MARGIN)
        cu, cv, scale = (u0 + u1) / 2, (v0 + v1) / 2, size / wide
        to_pixel = lambda p: ((p[0] - cu) * scale + size / 2, size / 2 - (p[1] - cv) * scale)
        view = box(cu - wide, cv - wide, cu + wide, cv + wide)
        near = {'outlines': [(p, s) for p, s in g['outlines'] if s.intersects(view)],
                'runways': [r for r in g['runways'] if (r['shape'] or LineString([r['a'], r['b']])).intersects(view)],
                'lines': [(p, q) for p, q in g['lines'] if LineString(q).intersects(view)]}
        overlay = draw_layout(size, to_pixel, near, [(r, p) for r, p in lights if view.contains(shapely.Point(p))],
                              [h for h in houses if view.intersects(h[5] or shapely.Point(h[1], h[2]))], names_face)

        def photo(picture):
            if picture is None:
                return Image.new('RGB', (size, size), PAPER)
            return pictures[picture].view(frame, cu, cv, wide, (size, size))

        plain = photo(base)
        both = plain.convert('RGBA')
        both.alpha_composite(overlay)
        panels = [(base or 'no picture', plain), ('layout', both.convert('RGB'))] + [(n, photo(n)) for n in others]
        sheet = Image.new('RGB', (len(panels) * (size + PANEL_GAP) - PANEL_GAP, size + HEADER), PAPER)
        d = ImageDraw.Draw(sheet)
        for i, (title, panel) in enumerate(panels):
            x = i * (size + PANEL_GAP)
            sheet.paste(panel, (x, HEADER))
            # Corner marks show the square itself; the rest of the panel is overlap with its neighbors.
            (ax, ay), (bx, by) = to_pixel((u0, v1)), to_pixel((u1, v0))
            for cx, cy, sx, sy in ((ax, ay, 1, 1), (bx, ay, -1, 1), (ax, by, 1, -1), (bx, by, -1, -1)):
                corner = [(x + cx + sx * 22, HEADER + cy), (x + cx, HEADER + cy), (x + cx, HEADER + cy + sy * 22)]
                d.line(corner, fill=INK, width=5)
                d.line(corner, fill=CREAM, width=2)
            spec = pictures[title].spec if title in pictures else {}
            d.text((x + 12, HEADER + 10), f'{title}  {spec.get("date", "")}'.strip(), font=small, fill=CREAM, stroke_width=3, stroke_fill=INK)
        lat, lon = frame.latlon_uv(cu, cv)
        title = f'{ws.airport["ident"]}  {name}'
        d.text((16, HEADER // 2), title, font=big, fill=TEXT, anchor='lm')
        d.text((16 + d.textlength(title, font=big) + 24, HEADER // 2), f'{lat:.5f}, {lon:.5f}', font=small, fill=TEAL, anchor='lm')
        north_arrow(d, frame, sheet.width - 36, HEADER // 2, 22)
        d.text((sheet.width - 66, HEADER // 2), 'N', font=label, fill=INK, anchor='rm')
        bar = 100 if wide > 150 else 20
        scale_bar(d, sheet.width - 100, HEADER - 18, bar * scale, f'{bar} m ({bar / FOOT:.0f} ft)', small)
        sheet.save(ws.out(f'walk/{name}.jpg'), quality=88)
    print(f'{len(names)} sheets of {grid["size"]:.0f} m ({grid["size"] / FOOT:.0f} ft) in out/walk: {" ".join(names)}')
    return 0


# ---------------------------------------------------------------------------------------------------------------- missing

def add_missing(p):
    p.add_argument('--official', metavar='NAME', help='only official/NAME.geojson (default: every file there)')
    p.add_argument('--min', type=float, default=40, help='smallest piece to list, in square meters (default 40, about 430 square feet)')
    add_font(p)


def run_missing(args):
    ws = Workspace(args.ws)
    files = [ws.path('official', f'{args.official}.geojson')] if args.official else sorted(ws.path('official').glob('*.geojson'))
    official = []
    for file in files:
        if not file.is_file():
            raise WorkspaceError(f'{file} is missing')
        features = [(f.get('properties') or {}, f['geometry']['type'], f['geometry']['coordinates'])
                    for f in read_json(file).get('features', []) if f.get('geometry')]
        official += [(p, s) for p, s in outlines(ws.frame, features, file.name) if p.get('kind') not in NOT_PAVEMENT]
    if not official:
        raise WorkspaceError('no official pavement. Run bootstrap --osm, or put GeoJSON polygons into official/')
    ours = paved(ground(ws))
    gaps = unary_union([s for _, s in official]).difference(ours)
    # Strips narrower than 3 m are only a different idea of the same edge.
    opened = gaps.buffer(-1.5).buffer(1.5).intersection(gaps)
    found = sorted((p for p in parts(opened) if p.area >= args.min), key=lambda p: -p.area)
    grid_file = ws.path('layout', 'walk-grid.json')
    grid = read_json(grid_file) if grid_file.is_file() else None
    features, table = [], []
    tree = shapely.STRtree([s for _, s in official])
    for i, piece in enumerate(found, 1):
        spot = piece.representative_point()
        lat, lon = ws.frame.latlon_uv(spot.x, spot.y)
        sources = [official[j][0] for j in tree.query(piece, predicate='intersects') if official[j][1].intersection(piece).area > 1]
        names = ', '.join(sorted({f'{p.get("kind", "")} {p.get("name", "")}'.strip() for p in sources}))
        if any(p.get('how') == 'assumed' for p in sources):
            names += ' (official width is assumed)'
        sector = sector_of(grid, spot.x, spot.y) if grid else ''
        table.append(f'{i:4}{piece.area:10.0f}{piece.area / FOOT ** 2:10.0f}  {lat:11.6f} {lon:12.6f}  {sector:6} {names}')
        rings = [[[round(b, 8), round(a, 8)] for a, b in (ws.frame.latlon_uv(u, v) for u, v in r.coords)] for r in (piece.exterior, *piece.interiors)]
        features.append({'type': 'Feature', 'geometry': {'type': 'Polygon', 'coordinates': rings},
                         'properties': {'ref': f'missing-{i}', 'kind': 'other', 'name': names, 'area_m2': round(piece.area)}})
    write_json(ws.out('missing.geojson'), {'type': 'FeatureCollection', 'features': features})
    draw_missing(ws, args, ours, official, found)
    print(f'{len(found)} pieces of official pavement, {args.min:.0f} square meters or more, are not in the layout.')
    if table:
        print(f'{"no":>4}{"sq m":>10}{"sq ft":>10}  {"lat":>11} {"lon":>12}  {"sector":6} official')
        print('\n'.join(table))
    print('This is a checklist, not a shape to copy: look at each place in the base image and decide. See out/missing.png.')
    return 0


def draw_missing(ws, args, ours, official, found):
    left, bottom, right, top = shapely.total_bounds([s for _, s in official] + ([ours] if not ours.is_empty else []))
    pad = max(right - left, top - bottom) * .03 + 10
    left, bottom, right, top = left - pad, bottom - pad, right + pad, top + pad
    scale = 2000 / max(right - left, top - bottom)
    # Wide enough for the title and the legend even when the airport is a thin north and south strip.
    width, height = max(round((right - left) * scale), 1100), round((top - bottom) * scale)
    shift = (width - (right - left) * scale) / 2
    image = Image.new('RGB', (width * 2, (height + 2 * HEADER) * 2), PAPER)
    d = ImageDraw.Draw(image)
    at = lambda p: (2 * (shift + (p[0] - left) * scale), 2 * (HEADER + (top - p[1]) * scale))

    def fill(shape, color, outline=None):
        for p in parts(shape):
            d.polygon([at(c) for c in p.exterior.coords], fill=color, outline=outline, width=2)
            for hole in p.interiors:
                d.polygon([at(c) for c in hole.coords], fill=PAPER, outline=outline, width=2)

    fill(ours, (170, 166, 156))
    for _, shape in official:
        for ring in (shape.exterior, *shape.interiors):
            d.line([at(c) for c in ring.coords], fill=TEAL, width=3)
    for piece in found:
        fill(piece, RED, INK)
    image = image.resize((width, height + 2 * HEADER), Image.Resampling.LANCZOS)
    d = ImageDraw.Draw(image)
    face, big, small = font(args.font, 22), font(args.font, 34), font(args.font, 20)
    for i, piece in enumerate(found, 1):
        spot = piece.representative_point()
        x, y = at((spot.x, spot.y))
        d.text((x / 2, y / 2), str(i), font=face, fill=INK, anchor='mm', stroke_width=3, stroke_fill=CREAM)
    d.text((16, HEADER // 2), f'{ws.airport["ident"]}  official pavement not in the layout', font=big, fill=TEXT, anchor='lm')
    y = height + HEADER + HEADER // 2
    x = 16
    for color, text in (((170, 166, 156), 'our pavement'), (TEAL, 'official outline'), (RED, 'missing: a checklist')):
        d.rectangle((x, y - 9, x + 18, y + 9), fill=color)
        d.text((x + 26, y), text, font=small, fill=INK, anchor='lm')
        x += 60 + d.textlength(text, font=small)
    bar = next((b for b in (500, 200, 100, 50, 20) if b * scale < width / 4), 10)
    scale_bar(d, width - 90, height + HEADER + 45, bar * scale, f'{bar} m ({bar / FOOT:.0f} ft)', small)
    north_arrow(d, ws.frame, width - 40, y, 22)
    d.text((width - 70, y), 'N', font=small, fill=INK, anchor='rm')
    image.save(ws.out('missing.png'))


COMMANDS = {
    'bootstrap': ('start runways, pavement and buildings from OurAirports and OpenStreetMap files that you downloaded', add_bootstrap, run_bootstrap),
    'runways': ('table of runway length, true heading, width and displaced thresholds, compared with surveyed ends', add_runways, run_runways),
    'runway-profile': ('heights along each runway from the terrain grid, so that the simulator does not flatten it', add_profile, run_profile),
    'offset': ('robust shift between two sets of points, and whether it is worth anything', add_offset, run_offset),
    'sheets': ('grid walk sheets: base image, layout on it, and other aerials, sector by sector', add_sheets, run_sheets),
    'missing': ('official pavement that the layout does not have (a checklist)', add_missing, run_missing),
}
