"""Shared base of all tools: meters on the ground, the workspace files, and pictures with coordinates.

Every tool must take its meters from Frame. A constant for "meters in a degree" typed by hand is the classic error: a value off by 0.06 percent moves things
2 m at the edge of an airport, and looks like a real offset between two sources.
"""
import csv
import json
import math
import os
from pathlib import Path

A, E2 = 6378137.0, 0.00669437999014          # WGS84


def meters_per_degree(lat):
    """East and north meters in one degree at a latitude, on the WGS84 ellipsoid."""
    s = 1 - E2 * math.sin(math.radians(lat)) ** 2
    return math.radians(A * math.cos(math.radians(lat)) / math.sqrt(s)), math.radians(A * (1 - E2) / s ** 1.5)


class Frame:
    """Local meters around the airport reference point: e east, n north, on the plane that touches the ellipsoid there.

    Good to 1 mm within 5 km. Lat and lon times a fixed scale is not: lines of latitude curve, which is 0.1 m at 1 km and 2 to 4 m at 5 km.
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
        mx, my = meters_per_degree(self.lat)
        lat, lon = self.lat + n / my, self.lon + e / mx
        for _ in range(6):
            a, b = self.en(lat, lon)
            lat, lon = lat + (n - b) / my, lon + (e - a) / mx
        return lat, (lon + 180) % 360 - 180

    def turn(self, e, n):
        return e * self._c - n * self._s, e * self._s + n * self._c

    def unturn(self, u, v):
        return u * self._c + v * self._s, -u * self._s + v * self._c

    def uv(self, lat, lon):
        return self.turn(*self.en(lat, lon))

    def latlon_uv(self, u, v):
        return self.latlon(*self.unturn(u, v))


def line(lat1, lon1, lat2, lon2):
    """Length in meters and true heading at the middle, for runway-size distances."""
    mx, my = meters_per_degree((float(lat1) + float(lat2)) / 2)
    e, n = (float(lon2) - float(lon1)) * mx, (float(lat2) - float(lat1)) * my
    return math.hypot(e, n), math.degrees(math.atan2(e, n)) % 360


class WorkspaceError(Exception):
    """Something the person can fix; shown without a traceback."""


class Workspace:
    """A project folder with airport.json at its top. See references/workspace.md for every file."""

    def __init__(self, folder):
        self.root = Path(folder).resolve()
        file = self.root / 'airport.json'
        if not file.is_file():
            raise WorkspaceError(f'{self.root} has no airport.json. Make a workspace first: go.py new IDENT FOLDER --lat .. --lon ..')
        self.airport = read_json(file)
        for key in ('ident', 'name', 'lat', 'lon'):
            if key not in self.airport:
                raise WorkspaceError(f'airport.json: "{key}" is missing')
        self.frame = Frame(self.airport['lat'], self.airport['lon'], self.airport.get('up', 0.0))

    def path(self, *parts):
        return self.root.joinpath(*parts)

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

    def pictures(self):
        """Pictures with coordinates named in airport.json: {name: Picture}."""
        return {name: Picture(self.path(spec['file']), spec) for name, spec in self.airport.get('pictures', {}).items()}


def read_json(file):
    try:
        return json.loads(Path(file).read_text(encoding='utf-8-sig'))
    except json.JSONDecodeError as error:
        raise WorkspaceError(f'{file}: not valid JSON ({error})') from None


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
    the truth you trust (the survey), and "date", "source", "rights" for the register.
    """

    def __init__(self, file, spec=None):
        self.file, self.spec = Path(file), dict(spec or {})
        if not self.file.is_file():
            raise WorkspaceError(f'picture {self.file} is missing')
        numbers = self.spec.get('world')
        if numbers is None:
            for end in ('.jgw', '.pgw', '.tfw', '.wld', self.file.suffix + 'w'):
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
            Image.MAX_IMAGE_PIXELS = None
            self._image = Image.open(self.file)
            self._image.load()
            self._image = self._image.convert('RGB')
        return self._image

    def pixel(self, lat, lon):
        """Column and row (middle of the first pixel is 0, 0) of a place as it appears in this picture, without the shift."""
        x, y = self._project.transform(float(lon), float(lat)) if self._project else (float(lon), float(lat))
        a, d, b, e, c, f = self.world
        det = a * e - b * d
        return (e * (x - c) - b * (y - f)) / det, (a * (y - f) - d * (x - c)) / det

    def view(self, frame, u, v, wide, size, truth=True):
        """Cut a turned window: center u, v and width in meters, size in pixels. With truth, the shift is applied so that surveyed places fit."""
        from PIL import Image
        w, h = size
        high = wide * h / w
        de, dn = (float(self.spec.get('shift_e', 0)), float(self.spec.get('shift_n', 0))) if truth else (0., 0.)

        def at(du, dv):
            e, n = frame.unturn(u + du, v + dv)
            x, y = self.pixel(*frame.latlon(e - de, n - dn))
            return x + .5, y + .5
        o, r, d = at(-wide / 2, high / 2), at(wide / 2, high / 2), at(-wide / 2, -high / 2)
        data = ((r[0] - o[0]) / w, (d[0] - o[0]) / h, o[0], (r[1] - o[1]) / w, (d[1] - o[1]) / h, o[1])
        return self.image.transform((w, h), Image.Transform.AFFINE, data, Image.Resampling.BICUBIC, fillcolor=(214, 208, 196))
