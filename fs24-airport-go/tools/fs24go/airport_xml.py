"""The airport file for the simulator's scenery compiler, made from the workspace. package.py puts a project around it.

Names and attributes follow the SDK schema (Tools/bin/bglcomp.xsd) and the SDK pages "Airport", "Runway" and "Taxiway XML Properties".

Learned from a hand-made airport file that was built and loaded (2026-12-31):
- A Runway flattens the ground to its "alt", also beyond its edges and with applyFlatten off, unless it has RunwayDeformation points. See layout/runway-profile.csv.
- Three numbers in one attribute of a Light need a space after each comma ("255, 180, 0"). Without it the package tool stops with C2031.

Files of this tool itself are not proven in the simulator. Look at these in the first load:
- Heights: apart from runways with a profile all are the one "elevation_m", said to be above mean sea level (GEOID).
- Headings: the SDK says true north for runways. That a start at the far end faces back along the runway follows from it.
- Surfaces by name (ASPHALT): the SDK lists such names for painted lines. The airport that we have read uses GUIDs of materials instead.
- Which way a hold line faces when its points run the other way round, and the brightness and height of the edge lights.
"""
import re
import xml.etree.ElementTree as ET

import numpy as np
from shapely.geometry import box

from . import lights
from .core import Frame, WorkspaceError, line, number, read_json, wrap
from .layout import outlines, parts, place, runways

GUID = re.compile(r'\{?([0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12})\}?')
# Beginnings of the words that OurAirports, OpenStreetMap and people use. The first line that fits counts.
SURFACES = (('CONCRETE', ('conc', 'con', 'pcc', 'cement')), ('GRASS', ('gras', 'grs', 'turf', 'sod', 'green')), ('GRAVEL', ('grav', 'gvl', 'fine_gravel', 'compacted')),
            ('DIRT', ('dirt', 'earth', 'soil', 'ground', 'clay', 'laterite', 'unpaved', 'gre')), ('SAND', ('sand',)), ('WATER', ('wat',)), ('SNOW', ('snow',)),
            ('ICE', ('ice',)), ('CORAL', ('cor',)), ('ASPHALT', ('asp', 'bit', 'pave', 'paving', 'tarmac', 'mac', 'pem')))
HARD = ('ASPHALT', 'CONCRETE')
COMPASS = {'N': 'NORTH', 'NE': 'NORTHEAST', 'E': 'EAST', 'SE': 'SOUTHEAST', 'S': 'SOUTH', 'SW': 'SOUTHWEST', 'W': 'WEST', 'NW': 'NORTHWEST'}
LINES = {'center': 'DEFAULT', 'taxi': 'DEFAULT', 'stand': 'DEFAULT', 'hold': 'HOLD_SHORT_FORWARD', 'edge': 'EDGE_LINE_SOLID'}
# Identifiers of the United States, where runway numbers have no leading zero and the blocks look different.
FAA = re.compile(r'K[A-Z0-9]{3}|P[AFGHJKMOPTW][A-Z]{2}|T[IJ][A-Z]{2}')
START_IN = 45.0                     # a start this far from the end keeps the tail of a large aircraft on the pavement; the example airport uses the same
COLORS = {'blue': '0, 60, 255', 'white': '255, 244, 220', 'green': '0, 255, 90', 'red': '255, 20, 10', 'amber': '255, 180, 0', 'yellow': '255, 180, 0'}
FALLOFF = 30.0                      # meters over which the ground beside a runway with a profile goes back to its own height
DELETE = ('Aprons', 'Helipads', 'Runways', 'Starts', 'Taxiways', 'BoundaryFences', 'Jetways', 'ControlTowers', 'PaintedElements', 'LightSupports', 'TaxiwaySigns',
          'ApronLights')
# What pilots and controllers use stays from the simulator, because this tool does not write it.
KEEP = ('Approaches', 'Frequencies', 'Departures', 'Arrivals', 'ILSs', 'TerminalWaypoints', 'TerminalNDBs')


def yes(value):
    return 'TRUE' if value else 'FALSE'


def at(lat, lon):
    return {'lat': f'{float(lat):.8f}', 'lon': f'{wrap(float(lon)):.8f}'}


def elevation(ws):
    if ws.airport.get('elevation_m') in (None, ''):
        raise WorkspaceError('airport.json has no "elevation_m". Ask for the field elevation above mean sea level (AIP, chart, or elevation_ft in OurAirports '
                             'airports.csv times 0.3048) and add it in meters, for example "elevation_m": 102.1')
    return number(ws.airport['elevation_m'], 'airport.json: elevation_m', -500, 9000)


def height(ws):
    return {'alt': f'{elevation(ws):.2f}', 'altType': 'GEOID'}


def surface(ws, text, notes, default='ASPHALT'):
    """(what to write, native name). airport.json "surfaces" can give the GUID of a material for a word or a native name."""
    text = str(text or '').strip()
    if GUID.fullmatch(text):
        return '{' + GUID.fullmatch(text)[1].upper() + '}', 'ASPHALT'
    chosen = {str(k).lower(): str(v) for k, v in (ws.airport.get('surfaces') or {}).items()}
    name = next((name for name, words in SURFACES if text.lower().startswith(words)), None) if text else default
    if name is None:
        if text.lower() not in chosen:
            notes.append(f'surface "{text}" is not known, used {default}')
        name = default
    return chosen.get(text.lower()) or chosen.get(name.lower()) or name, name


# ---------------------------------------------------------------- runways

def runway_ends(name):
    """[(number, designator)] for end 1 and end 2, or None when it is not a runway name, such as the H1 of a helipad."""
    found = []
    for text in str(name).upper().split('/'):
        match = re.fullmatch(r'\s*(?:(\d{1,2})([LRCW]?)|([NS]?[EW]?))\s*', text)
        if match and match[1] and 1 <= int(match[1]) <= 36:
            found.append((str(int(match[1])), {'L': 'LEFT', 'R': 'RIGHT', 'C': 'CENTER', 'W': 'WATER'}.get(match[2], 'NONE')))
        elif match and match[3]:
            found.append((COMPASS[match[3]], 'NONE'))
        else:
            return None
    return found if len(found) == 2 else None


def markings(ws, row, native, notes):
    """Attributes of the runway paint. The column "markings" of runways.csv says none, basic or precision."""
    level = (row.get('markings') or '').strip().lower() or ('basic' if native in HARD else 'none')
    if level not in ('none', 'basic', 'precision'):
        raise WorkspaceError(f'layout/runways.csv: markings "{level}" must be none, basic or precision')
    style = str(ws.airport.get('paint_style') or '').lower()
    if not style:
        style = 'faa' if FAA.fullmatch(str(ws.airport['ident'])) else 'icao'
        notes.append(f'runway paint in {style} style, judged by the identifier: "paint_style" in airport.json sets it (faa or icao)')
    if style not in ('faa', 'icao'):
        raise WorkspaceError('airport.json: "paint_style" must be faa or icao')
    basic, full, icao = level != 'none', level == 'precision', style == 'icao'
    return dict({k: yes(basic) for k in ('edges', 'threshold', 'dashes', 'ident')}, **{k: yes(full) for k in ('fixedDistance', 'touchdown', 'precision')},
                **{k: yes(icao) for k in ('leadingZeroIdent', 'alternateThreshold', 'alternateTouchdown', 'alternateFixedDistance', 'alternatePrecision')},
                **{k: 'FALSE' for k in ('singleEnd', 'primaryClosed', 'secondaryClosed')})


def profiles(ws):
    """{runway name: [(ratio from end 1, height above mean sea level)]} from layout/runway-profile.csv."""
    where, found = 'layout/runway-profile.csv', {}
    for i, row in enumerate(ws.rows('layout', 'runway-profile.csv'), 2):
        ratio = number(row.get('ratio'), f'{where} line {i}: ratio', 0, 1)
        found.setdefault(str(row.get('runway') or '').strip(), []).append((ratio, number(row.get('height_m'), f'{where} line {i}: height_m', -500, 9000)))
    for name, points in found.items():
        points.sort()
        ratios = [r for r, _ in points]
        if len(set(ratios)) != len(ratios) or ratios[0] != 0 or ratios[-1] != 1:
            raise WorkspaceError(f'{where}: runway "{name}" needs points from ratio 0 (end 1) to 1 (end 2), each ratio once')
    return found


def height_at(points, ratio):
    return {'alt': f'{float(np.interp(ratio, *zip(*points))):.3f}', 'altType': 'GEOID'}


def one_runway(ws, row, where, notes, points=None):
    """The Runway element, or None. End 1 of the file is the PRIMARY end: the number painted there is the number of the element."""
    ends = runway_ends(row.get('name'))
    if not ends:
        notes.append(f'NOT WRITTEN: "{row.get("name")}" is not a pair of runway names such as 09/27')
        return None
    first, second = ((float(row[f'lat{i}']), float(row[f'lon{i}'])) for i in (1, 2))
    length, heading = line(*first, *second)
    if not row['width']:
        raise WorkspaceError(f'{where}: runway {row["name"]} needs width_m')
    moved = [number(row.get(f'displaced{i}_m'), f'{where} displaced{i}_m', 0, length, 0.0) for i in (1, 2)]
    if length < 50 or sum(moved) >= length:
        raise WorkspaceError(f'{where}: runway {row["name"]} is {length:.0f} m long with {sum(moved):.0f} m of displaced thresholds. Check the ends.')
    if ends[0][0].isdigit() and abs((heading - 10 * int(ends[0][0]) + 180) % 360 - 180) > 90:
        notes.append(f'{row["name"]}: THE ENDS LOOK SWAPPED. End 1 to end 2 is {heading:.0f} degrees true, but {ends[0][0]} is painted at end 1. See go.py runways')
    frame = Frame(*first)
    e, n = frame.en(*second)
    written, native = surface(ws, row.get('surface'), notes)
    runway = ET.Element('Runway', **at(*frame.latlon(e / 2, n / 2)), **(height_at(points, .5) if points else height(ws)), heading=f'{heading:.5f}', length=f'{length:.3f}', width=f'{row["width"]:.2f}',
                        surface=written, number=ends[0][0], designator=ends[0][1], primaryTakeoff='TRUE', primaryLanding='TRUE', secondaryTakeoff='TRUE',
                        secondaryLanding='TRUE', groundMerging='TRUE', excludeVegetationAround='TRUE')
    if any(d != 'NONE' for _, d in ends):
        runway.set('primaryDesignator', ends[0][1])
        runway.set('secondaryDesignator', ends[1][1])
    # The order of these parts is fixed by the schema.
    if points:
        runway.set('falloff', f'{FALLOFF:g}')
        for ratio, _ in points:
            ET.SubElement(runway, 'RunwayDeformation', ratio=f'{ratio:.9f}', **height_at(points, ratio))
    else:
        notes.append(f'{row["name"]}: NO HEIGHT PROFILE. The simulator will flatten the runway and the ground around it to {elevation(ws):.1f} m. See go.py runway-profile')
    ET.SubElement(runway, 'Markings', **markings(ws, row, native, notes))
    edge = (row.get('edge_lights') or 'NONE').strip().upper()
    if edge not in ('NONE', 'LOW', 'MEDIUM', 'HIGH'):
        raise WorkspaceError(f'{where}: edge_lights "{edge}" must be NONE, LOW, MEDIUM or HIGH')
    ET.SubElement(runway, 'Lights', edge=edge, center='NONE')
    for end, meters in zip(('PRIMARY', 'SECONDARY'), moved):
        if meters:
            ET.SubElement(runway, 'OffsetThreshold', end=end, length=f'{meters:.2f}')
    inside = min(START_IN, length / 10) / length
    for end, part, turn in (('PRIMARY', inside, 0), ('SECONDARY', 1 - inside, 180)):
        ET.SubElement(runway, 'RunwayStart', end=end, **at(*frame.latlon(e * part, n * part)), **(height_at(points, part) if points else height(ws)), heading=f'{(heading + turn) % 360:.5f}')
    return runway


def add_runways(ws, airport, notes):
    where = 'layout/runways.csv'
    rows = runways(ws.frame, ws.rows('layout', 'runways.csv'))
    shapes = profiles(ws)
    unknown = sorted(set(shapes) - {str(r['name']).strip() for r in rows})
    if unknown:
        raise WorkspaceError(f'layout/runway-profile.csv: no runway is named {", ".join(unknown)} in {where}. The names must be the same, with the same end first')
    made = [r for r in (one_runway(ws, row, where, notes, shapes.get(str(row['name']).strip())) for row in rows) if r is not None]
    if not made:
        raise WorkspaceError(f'{where} has no runway. An airport needs at least one; see go.py bootstrap')
    airport.extend(made)
    if all(r.find('Lights').get('edge') == 'NONE' for r in made):
        notes.append('runways have no edge lights: add a column edge_lights (LOW, MEDIUM, HIGH) to layout/runways.csv')
    return len(made)


# ---------------------------------------------------------------- pavement and paint

def without_holes(shape):
    """Pieces that cover a polygon. An Apron element is one outline without holes, so the shape is cut through the middle of each hole."""
    if not shape.interiors:
        return [shape] if shape.area > .05 else []
    left, bottom, right, top = shape.bounds
    x = shape.interiors[0].centroid.x
    halves = box(left - 1, bottom - 1, x, top + 1), box(x, bottom - 1, right + 1, top + 1)
    return [piece for half in halves for p in parts(shape.intersection(half)) for piece in without_holes(p)]


def add_aprons(ws, airport, notes):
    """Everything of layout/pavement.geojson but runways and buildings. Grass lies lowest, because the simulator does not promise an order at equal priority."""
    group = ET.Element('Aprons')
    for props, shape in outlines(ws.frame, ws.features('pavement'), 'layout/pavement.geojson'):
        kind = props.get('kind')
        if kind in ('runway', 'building'):
            continue
        written, _ = surface(ws, props.get('surface'), notes, 'GRASS' if kind == 'grass' else 'ASPHALT')
        priority = int(number(props.get('priority'), f'pavement {props.get("ref", "")}: priority', -1000, 1000, -1 if kind == 'grass' else 0))
        for whole in parts(shape):
            for piece in without_holes(whole):
                apron = ET.SubElement(group, 'Apron', displayName=str(props.get('ref') or kind or 'pavement'), surface=written, drawSurface='TRUE', drawDetail='TRUE',
                                      localUV='TRUE', priority=str(priority), groundMerging='TRUE', excludeVegetationAround='FALSE', excludeVegetationInside='TRUE')
                for u, v in list(piece.exterior.coords)[:-1]:
                    ET.SubElement(apron, 'Vertex', **at(*ws.frame.latlon_uv(u, v)))
    if len(group):
        airport.append(group)
    return len(group)


def add_lines(ws, airport, notes):
    group, unknown = ET.Element('PaintedElements'), 0
    for props, kind, coordinates in ws.features('lines'):
        paint = props.get('paint') or LINES.get(props.get('kind'))
        where = f'layout/lines.geojson {props.get("ref", "")}'
        if paint and not re.fullmatch(r'[A-Z_]{3,40}', str(paint)):
            raise WorkspaceError(f'{where}: paint "{paint}" is not a PaintedLine type of the SDK, such as WIDE_WHITE')
        for points in coordinates if kind == 'MultiLineString' else [coordinates] if kind == 'LineString' else []:
            if not paint or len(points) < 2:
                unknown += 1
                continue
            for p in points:
                place(ws.frame, p[1], p[0], where)
            # ALL_POINTS: the line goes straight from point to point, as drawn. Otherwise the simulator makes curves of its own.
            element = ET.SubElement(group, 'PaintedLine', displayName=str(props.get('ref') or props.get('kind')), type=str(paint), trueAngle='ALL_POINTS')
            for p in points:
                ET.SubElement(element, 'Vertex', **at(p[1], p[0]))
    if unknown:
        notes.append(f'{unknown} lines not written: kind "other" needs the property "paint" with a PaintedLine type of the SDK')
    if len(group):
        airport.append(group)
    return len(group)


# ---------------------------------------------------------------- lights

def light_preset(name, kind, color):
    """A LightPreset. The numbers are guesses by eye, the two flashing halves of a guard light come from an existing airport. No fixture is drawn by day."""
    preset = ET.Element('LightPreset', name=name)
    common = dict(color=COLORS.get(color, COLORS['white']), direction='0, 0, 0', fade='NO_FADE')
    if kind == 'guard light':
        for side, phase in (('0.2', '0'), ('-0.2', '0.625')):
            ET.SubElement(preset, 'Light', type='UNIDIRECTIONAL', intensity='200', radius='0.25', relativePosition=f'0.45, 0, {side}', duration='0.625', period='1.25',
                          phase=phase, boostDayLight='TRUE', **common)
    else:
        ET.SubElement(preset, 'Light', type='OMNIDIRECTIONAL', intensity='30', radius='0.1', relativePosition='0.3, 0, 0', boostDayLight='FALSE', **common)
    return preset


def add_lights(ws, airport, notes):
    """Edge lights through lights.to_xml. Presets belong to one airport, so each name used here is defined here, except DEFAULT_ names that airport.json asks for."""
    found, errors = lights.load(ws)
    if errors:
        raise WorkspaceError('layout/lights.csv has errors, see go.py lights-check: ' + '; '.join(errors[:3]))
    if not found:
        return 0
    text, more = lights.to_xml(ws, found)
    group = ET.fromstring(text)
    if not len(group):
        notes.extend(more)
        return 0
    notes.extend(n for n in more if not n.startswith('preset names'))
    given = {str(k).lower(): str(v) for k, v in (ws.airport.get('light_presets') or {}).items()}
    rename, define, guessed = {}, {}, set()
    for light in found:
        kind, color = light['kind'], light.get('color', '').lower()
        name, mapped = lights.preset_name(given, kind, color)
        own = name if mapped else f'{ws.airport["ident"]}_{name.removeprefix("CUSTOM_").removeprefix("DEFAULT_")}'
        rename[name] = own
        if not own.startswith('DEFAULT_'):
            define[own] = (kind, color)
            if kind != 'guard light' and color not in COLORS:
                guessed.add(color or 'no color')
    used = set()
    for row in group:
        row.set('preset', rename[row.get('preset')])
        used.add(row.get('preset'))
    if guessed:
        notes.append(f'light colors not known, written as white: {", ".join(sorted(guessed))}')
    airport.extend(light_preset(name, *define[name]) for name in sorted(used & set(define)))
    airport.append(group)
    return len(group.findall('.//Vertex'))


# ---------------------------------------------------------------- taxi routes

def taxi_index(items, start, what, seen):
    for i, item in enumerate(items, start):
        name = str(item.get('id', '')) if isinstance(item, dict) else ''
        if not name or name in seen:
            raise WorkspaceError(f'layout/taxi.json: {what} {i - start + 1} needs an "id" that nothing else has ("{name}")')
        seen[name] = i


def add_taxi(ws, airport, notes):
    """The graph of layout/taxi.json (format in references/workspace.md). Returns (points, stands, paths), or None without the file."""
    file = ws.path('layout', 'taxi.json')
    if not file.is_file():
        notes.append('NO TAXI ROUTES: there is no layout/taxi.json. Aircraft can start on the runways only; no parking, no traffic, no taxi guidance')
        return None
    graph = read_json(file)
    points, stands, paths = (graph.get(k, []) if isinstance(graph, dict) else None for k in ('points', 'stands', 'paths'))
    if not all(isinstance(x, list) for x in (points, stands, paths)):
        raise WorkspaceError(f'{file}: needs the lists "points", "stands" and "paths"; see references/workspace.md')
    index, names = {}, ['']
    # Points and stands share one row of numbers: the SDK page asks for that.
    taxi_index(points, 0, 'point', index)
    taxi_index(stands, len(points), 'stand', index)
    for p in points:
        place(ws.frame, p.get('lat'), p.get('lon'), f'layout/taxi.json {p["id"]}')
        # NO_DRAW: the hold line itself comes from layout/lines.geojson.
        ET.SubElement(airport, 'TaxiwayPoint', index=str(index[str(p['id'])]), type='HOLD_SHORT_NO_DRAW' if p.get('hold') else 'NORMAL',
                      orientation='REVERSE' if p.get('reverse') else 'FORWARD', **at(p['lat'], p['lon']))
    for i, s in enumerate(stands, 1):
        where = f'layout/taxi.json {s["id"]}'
        place(ws.frame, s.get('lat'), s.get('lon'), where)
        ET.SubElement(airport, 'TaxiwayParking', index=str(index[str(s['id'])]), type=str(s.get('type') or 'RAMP_GA_MEDIUM'), name=str(s.get('name') or 'PARKING'),
                      number=str(int(number(s.get('number'), f'{where} number', 0, 9999, i))), heading=f'{number(s.get("heading"), f"{where} heading", -360, 360):.2f}',
                      radius=f'{number(s.get("radius_m"), f"{where} radius_m", 1, 200):.1f}', **at(s['lat'], s['lon']))
    made = [taxi_path(p, i, index, {str(s['id']) for s in stands}, names) for i, p in enumerate(paths, 1)]
    for i, name in enumerate(names):
        ET.SubElement(airport, 'TaxiName', index=str(i), name=name)
    airport.extend(made)
    reached = {str(p.get(k)) for p in paths for k in ('from', 'to')}
    alone = [str(x['id']) for x in points + stands if str(x['id']) not in reached]
    if alone:
        notes.append(f'layout/taxi.json: no path leads to {", ".join(alone[:12])}')
    return len(points), len(stands), len(paths)


def taxi_path(p, count, index, stands, names):
    where = f'layout/taxi.json path {count}'
    ends = [str(p.get(k)) for k in ('from', 'to')] if isinstance(p, dict) else ['']
    for end in ends:
        if end not in index:
            raise WorkspaceError(f'{where}: no point or stand "{end}"')
    if ends[0] in stands:
        ends.reverse()                                       # a parking path ends at the stand in the airports that we have read
    kind = 'RUNWAY' if p.get('runway') else 'PARKING' if ends[1] in stands else 'TAXI'
    # The pavement and the paint are drawn by aprons and lines. The compiler refused paths without a weight limit (observed).
    element = ET.Element('TaxiwayPath', type=kind, start=str(index[ends[0]]), end=str(index[ends[1]]), width=f'{number(p.get("width_m"), f"{where} width_m", 1, 200, 15.0):.1f}',
                         weightLimit='0', surface='ASPHALT', drawSurface='FALSE', drawDetail='FALSE', centerLine='FALSE')
    if kind == 'RUNWAY':
        runway = runway_ends(p['runway'])
        if not runway:
            raise WorkspaceError(f'{where}: runway "{p["runway"]}" is not a pair such as 09/27')
        element.set('number', runway[0][0])
        element.set('designator', runway[0][1])
        return element
    name = str(p.get('name') or '')
    if len(name) > 8:
        raise WorkspaceError(f'{where}: the name "{name}" is longer than 8 letters')
    if name not in names:
        names.append(name)
    if len(names) > 256:
        raise WorkspaceError('layout/taxi.json: more than 255 taxiway names')
    element.set('name', str(names.index(name)))
    return element


# ---------------------------------------------------------------- the whole file

def reach(ws, airport):
    """airportTestRadius: parts outside it may stop the build, so it covers all of them with room to spare."""
    far = (ws.frame.en(float(x.get('lat')), float(x.get('lon'))) for x in airport.iter() if x is not airport and x.get('lat'))
    return max((e * e + n * n) ** .5 for e, n in far) + 500


def airport_file(ws, only_runways=False):
    """(FSData element, {what: count}, notes)."""
    notes = []
    root = ET.Element('FSData', version='9.0')
    name = str(ws.airport['name'])
    airport = ET.SubElement(root, 'Airport', name=name[:48], displayName=f'{ws.airport["ident"]} - {name}', ident=str(ws.airport['ident'])[:8],
                            **at(ws.airport['lat'], ws.airport['lon']), **height(ws), applyFlatten='FALSE', isOnTIN='FALSE', tinColorCorrection='TRUE')
    if ws.airport.get('magvar') not in (None, ''):
        airport.set('magvar', f'{number(ws.airport["magvar"], "airport.json: magvar", -360, 360):g}')
    ET.SubElement(airport, 'DeleteAirport', **{f'deleteAll{k}': 'TRUE' for k in DELETE}, **{f'deleteAll{k}': 'FALSE' for k in KEEP})
    count = {'runways': add_runways(ws, airport, notes)}
    if not only_runways:
        count['aprons'] = add_aprons(ws, airport, notes)
        count['painted lines'] = add_lines(ws, airport, notes)
        count['edge lights'] = add_lights(ws, airport, notes)
        graph = add_taxi(ws, airport, notes)
        if graph:
            count.update(zip(('taxi points', 'stands', 'taxi paths'), graph))
    airport.set('airportTestRadius', f'{reach(ws, airport):.0f}')
    return root, count, list(dict.fromkeys(notes))
