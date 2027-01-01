"""Shared base of all tools: meters on the ground, the workspace files, and pictures with coordinates.

Every tool must take its meters from Frame. A constant for "meters in a degree" typed by hand is the classic error: a value off by 0.06 percent moves things
2 m at the edge of an airport, and looks like a real offset between two sources.
"""
import csv
import json
import math
import os
import shutil
from pathlib import Path

# A stitched base image of a whole airport has about 0.9 gigapixels. Far more than that is a broken or hostile file.
MAX_PIXELS = 2_000_000_000
A, E2 = 6378137.0, 0.00669437999014          # WGS84


def meters_per_degree(lat):
    """East and north meters in one degree at a latitude, on the WGS84 ellipsoid."""
    s = 1 - E2 * math.sin(math.radians(lat)) ** 2
    return math.radians(A * math.cos(math.radians(lat)) / math.sqrt(s)), math.radians(A * (1 - E2) / s ** 1.5)


class Frame:
    """Local meters around the airport reference point: e east, n north, on the plane that touches the ellipsoid there.

    Works anywhere, the poles and 180 degrees included. Good to 1 mm within 5 km. Lat and lon times a fixed scale is not: lines of latitude curve, which is 0.1 m at 1 km and 2 to 4 m at 5 km.
    "North" is north at the reference point. 5 km east of it true north differs by about 0.04 degrees; line() gives headings at the place itself.

    u, v are the same meters turned for upright pictures: v points along `up` (degrees true), u to the right of it.
    """

    def __init__(self, lat, lon, up=0.0):
        self.lat, self.lon, self.up = float(lat), float(lon), float(up)
        self._c, self._s = math.cos(math.radians(up)), math.sin(math.radians(up))

    @staticmethod
    def _space(lat, lon):
        p, q = math.radians(lat), math.radians(lon)
        r = A / math.sqrt(1 - E2 * math.sin(p) ** 2)
        return r * math.cos(p) * math.cos(q), r * math.cos(p) * math.sin(q), r * (1 - E2) * math.sin(p)

    def en(self, lat, lon):
        # Longitude from the reference meridian keeps the numbers small and works across 180 degrees.
        x, y, z = self._space(float(lat), float(lon) - self.lon)
        x0, _, z0 = self._space(self.lat, 0.0)
        p = math.radians(self.lat)
        return y, (x0 - x) * math.sin(p) + (z - z0) * math.cos(p)

    def latlon(self, e, n):
        """Exact inverse: go up or down from the plane until the ellipsoid is met."""
        p = math.radians(self.lat)
        sp, cp = math.sin(p), math.cos(p)
        x0, _, z0 = self._space(self.lat, 0.0)
        x, y, z = x0 - n * sp, e, z0 + n * cp                          # a point of the plane; up is (cp, 0, sp)
        k = 1 / (1 - E2)
        a, b, c = cp * cp + k * sp * sp, x * cp + k * z * sp, x * x + y * y + k * z * z - A * A
        h = (-b + math.sqrt(b * b - a * c)) / a
        x, z = x + h * cp, z + h * sp
        lat = math.degrees(math.atan2(k * z, math.hypot(x, y)))
        return lat, wrap(self.lon + math.degrees(math.atan2(y, x)))

    def turn(self, e, n):
        return e * self._c - n * self._s, e * self._s + n * self._c

    def unturn(self, u, v):
        return u * self._c + v * self._s, -u * self._s + v * self._c

    def north_at(self, lat, lon):
        """True heading, seen at the reference point, of north at another place. Add it to a true heading there to draw it in this frame."""
        step = .001 if lat < 89.9 else -.001
        (e, n), (e1, n1) = self.en(lat, lon), self.en(float(lat) + step, lon)
        return math.degrees(math.atan2((e1 - e) * step, (n1 - n) * step))

    def uv(self, lat, lon):
        return self.turn(*self.en(lat, lon))

    def latlon_uv(self, u, v):
        return self.latlon(*self.unturn(u, v))


def wrap(lon):
    """A longitude between -180 and 180."""
    return (lon + 180) % 360 - 180


def line(lat1, lon1, lat2, lon2):
    """Length in meters and true heading at the middle, for runway-size distances, anywhere."""
    first = Frame(lat1, lon1)
    e, n = first.en(lat2, lon2)
    middle = Frame(*first.latlon(e / 2, n / 2))
    (e1, n1), (e2, n2) = middle.en(lat1, lon1), middle.en(lat2, lon2)
    return math.hypot(e2 - e1, n2 - n1), math.degrees(math.atan2(e2 - e1, n2 - n1)) % 360


class WorkspaceError(Exception):
    """Something the person can fix; shown without a traceback."""


def number(value, name, low, high, default=None):
    """A finite number between low and high. An empty value gives the default, or is refused when there is none."""
    if value is None or str(value).strip() == '':
        if default is not None:
            return default
        raise WorkspaceError(f'{name}: a number is missing')
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise WorkspaceError(f'{name}: "{value}" is not a number') from None
    if not low <= result <= high:
        raise WorkspaceError(f'{name}: {value} is not between {low} and {high}')
    return result


def find_program(name, *not_in):
    """Full path of a program on PATH, or None. Never one from the current folder or a project folder: Windows looks there first, and a project may come from
    somebody else."""
    found = shutil.which(name)
    if not found or Path(found).suffix.lower() in ('.bat', '.cmd') or not Path(found).is_absolute():
        return None
    place = Path(found).resolve()
    return None if any(place.is_relative_to(Path(folder).resolve()) for folder in (Path.cwd(), *not_in)) else str(place)


class Workspace:
    """A project folder with airport.json at its top. See references/workspace.md for every file."""

    def __init__(self, folder):
        self.root = Path(folder).resolve()
        file = self.root / 'airport.json'
        if not file.is_file():
            raise WorkspaceError(f'{self.root} has no airport.json. Use --ws FOLDER if the workspace is somewhere else, or make one first:\n'
                                 '  python tools/go.py new IDENT FOLDER --name "AIRPORT NAME" --lat LAT --lon LON --up RUNWAY_HEADING\n'
                                 'LAT and LON: the reference point in degrees. RUNWAY_HEADING: the true heading that points up in drawings')
        self.airport = read_json(file)
        if not isinstance(self.airport, dict):
            raise WorkspaceError(f'{file} must hold one object in braces')
        for key in ('ident', 'name', 'lat', 'lon'):
            if key not in self.airport:
                raise WorkspaceError(f'airport.json: "{key}" is missing')
        where = 'airport.json: '
        self.frame = Frame(number(self.airport['lat'], where + 'lat', -90, 90), number(self.airport['lon'], where + 'lon', -180, 180),
                           number(self.airport.get('up'), where + 'up', -360, 360, 0.0))

    def path(self, *parts):
        return self.root.joinpath(*parts)

    def inside(self, *parts):
        """A path that a data file names. It must stay in the workspace: a project from somebody else could point at your files or at a server."""
        text = '/'.join(str(p) for p in parts)
        if str(parts[-1]).startswith(('\\\\', '//')):
            raise WorkspaceError(f'{parts[-1]}: a network path is not allowed here')
        file = self.root.joinpath(*parts).resolve()
        if not file.is_relative_to(self.root):
            raise WorkspaceError(f'{text}: outside the workspace. Copy the file into the workspace, for example to references/')
        return file

    def out(self, name):
        target = self.root / 'out' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def features(self, name):
        """Features of layout/NAME.geojson as (properties, geometry type, coordinates as lon, lat). An absent file is an empty list."""
        file = self.path('layout', f'{name}.geojson')
        if not file.is_file():
            return []
        found = read_json(file)
        if found.get('type') != 'FeatureCollection':
            raise WorkspaceError(f'{file} is not a GeoJSON FeatureCollection')
        return [(f.get('properties') or {}, f['geometry']['type'], f['geometry']['coordinates']) for f in found['features'] if f.get('geometry')]

    def rows(self, *parts):
        """A CSV file as a list of dicts. An absent file is an empty list."""
        file = self.path(*parts)
        if not file.is_file():
            return []
        with open(file, encoding='utf-8-sig', newline='') as f:
            return list(csv.DictReader(f))

    @property
    def base(self):
        """Name of the picture that the layout lives on, or None. The first one when airport.json does not say."""
        return self.airport.get('base') or next(iter(self.airport.get('pictures', {})), None)

    def pictures(self):
        """Pictures with coordinates named in airport.json: {name: Picture}, lined up with the ground of the layout.

        The layout lives on the base picture, because the simulator prints that picture at its own coordinates and the layout has to cover it. In airport.json
        each shift leads to the survey. Here the base picture's shift is taken off all of them: the base gets none, the others get the way to the base.
        """
        specs = self.airport.get('pictures', {})
        base = specs.get(self.base, {})
        found = {}
        for name, spec in specs.items():
            if not isinstance(spec, dict) or 'file' not in spec:
                raise WorkspaceError(f'airport.json: picture "{name}" has no "file"')
            own = {k: number(spec.get(k), f'{name} {k}', -1e4, 1e4, 0.0) - number(base.get(k), f'base {k}', -1e4, 1e4, 0.0) for k in ('shift_e', 'shift_n')}
            found[name] = Picture(self.inside(spec['file']), {**spec, **own})
        return found


def read_json(file):
    try:
        return json.loads(Path(file).read_text(encoding='utf-8-sig'))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise WorkspaceError(f'{file}: not valid JSON ({error})') from None
    except OSError as error:
        raise WorkspaceError(f'{file} cannot be read ({error.strerror})') from None


def write_text(file, text):
    """Write in one step, UTF-8 and LF, so that a stopped tool never leaves half a file."""
    file = Path(file)
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_name(file.name + '.part')
    part.write_text(text, encoding='utf-8', newline='\n')
    os.replace(part, file)


def write_json(file, value):
    write_text(file, json.dumps(value, indent=1, ensure_ascii=False) + '\n')


def write_rows(file, rows, fields=None):
    fields = list(fields or rows[0])
    file = Path(file)
    file.parent.mkdir(parents=True, exist_ok=True)
    part = file.with_name(file.name + '.part')
    with open(part, 'w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fields, lineterminator='\n', extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    os.replace(part, file)


def polygons(kind, coordinates):
    """Outer rings and holes of a Polygon or MultiPolygon geometry."""
    return coordinates if kind == 'MultiPolygon' else [coordinates] if kind == 'Polygon' else []


class Picture:
    """A picture with a world file (.jgw, .pgw, .tfw, .wld beside it) or six numbers under "world" in its spec.

    spec: crs ("EPSG:4326" when absent; a projected one needs pyproj), shift_e and shift_n: meters to ADD to a place read from this picture to reach
    the ground you draw on (see Workspace.pictures), and "date", "source", "rights" for the register.
    """

    def __init__(self, file, spec=None):
        self.file, self.spec = Path(file), dict(spec or {})
        if not self.file.is_file():
            raise WorkspaceError(f'picture {self.file} is missing')
        numbers = self.spec.get('world')
        if numbers is None:
            # The world file of a sim.jpg must not serve a sim.png of another size beside it.
            kind = self.file.suffix.lower()
            for end in ({'.jpg': '.jgw', '.jpeg': '.jgw', '.png': '.pgw', '.tif': '.tfw', '.tiff': '.tfw'}.get(kind, kind + 'w'), kind + 'w', '.wld'):
                beside = self.file.with_suffix(end)
                if beside.is_file():
                    numbers = [float(x) for x in beside.read_text().split()]
                    break
        if numbers is None or len(numbers) != 6:
            raise WorkspaceError(f'picture {self.file.name} has no world file')
        # World file order: x per column, y per column, x per row, y per row, x and y of the middle of the first pixel.
        self.world, self._project, self._image = [float(x) for x in numbers], None, None
        crs = self.spec.get('crs', 'EPSG:4326')
        if crs != 'EPSG:4326':
            try:
                from pyproj import Transformer
            except ImportError:
                raise WorkspaceError(f'{self.file.name} uses {crs}; install pyproj to read it') from None
            self._project = Transformer.from_crs('EPSG:4326', crs, always_xy=True)

    @property
    def image(self):
        if self._image is None:
            from PIL import Image
            Image.MAX_IMAGE_PIXELS = MAX_PIXELS
            self._image = Image.open(self.file)
            self._image.load()
            self._image = self._image.convert('RGB')
        return self._image

    def pixel(self, lat, lon):
        """Column and row (middle of the first pixel is 0, 0) of a place as it appears in this picture, without the shift."""
        a, d, b, e, c, f = self.world
        # A picture that crosses 180 degrees counts on past it, so take the longitude nearest to its corner.
        x, y = self._project.transform(float(lon), float(lat)) if self._project else (c + wrap(float(lon) - c), float(lat))
        det = a * e - b * d
        return (e * (x - c) - b * (y - f)) / det, (a * (y - f) - d * (x - c)) / det

    def view(self, frame, u, v, wide, size):
        """Cut a turned window: center u, v and width in meters, size in pixels. The shift is applied."""
        from PIL import Image
        if not self._project and abs(frame.lat) > 89:
            raise WorkspaceError(f'{self.file.name}: a picture in degrees cannot be used at a pole. Convert it to a polar projection (EPSG:3031 or 3413)')
        w, h = size
        high = wide * h / w
        de, dn = float(self.spec.get('shift_e', 0)), float(self.spec.get('shift_n', 0))

        def at(du, dv):
            e, n = frame.unturn(u + du, v + dv)
            x, y = self.pixel(*frame.latlon(e - de, n - dn))
            return x + .5, y + .5
        # Small squares, each with its own four corners: one straight mapping for the whole window drifts far from the equator.
        cols, lines = [round(w * k / 8) for k in range(9)], [round(h * k / 8) for k in range(9)]
        place = {(x, y): at((x / w - .5) * wide, (.5 - y / h) * high) for x in cols for y in lines}
        mesh = [((x0, y0, x1, y1), (*place[x0, y0], *place[x0, y1], *place[x1, y1], *place[x1, y0]))
                for x0, x1 in zip(cols, cols[1:]) for y0, y1 in zip(lines, lines[1:]) if x1 > x0 and y1 > y0]
        return self.image.transform((w, h), Image.Transform.MESH, mesh, Image.Resampling.BICUBIC, fillcolor=(214, 208, 196))
