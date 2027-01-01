"""What the map and the scene share: fonts for any script, a workspace in drawing meters, and the drawing of ground and buildings from above.

Both pictures draw the ground with draw_ground, so what is wrong on the map is wrong in the scene too. Everything is in the u, v frame of core.Frame, in meters.
"""
import math
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely
from PIL import Image, ImageDraw, ImageFont

from .core import MAX_PIXELS, Frame, WorkspaceError, number, polygons, read_json
from .lamps import load_models
from .project import LAYERS

Image.MAX_IMAGE_PIXELS = MAX_PIXELS
PAPER, INK, TEXT, SOFT = (243, 239, 230), (29, 27, 24), (36, 60, 67), (76, 96, 101)
TEAL, AMBER, CREAM, PEACH = (15, 107, 120), (232, 150, 70), (255, 253, 248), (255, 217, 171)
GRASS, WHITE, YELLOW = (207, 214, 172), (250, 248, 240), (222, 160, 40)
FILLS = {'runway': (150, 149, 143), 'taxiway': (190, 186, 175), 'apron': (221, 214, 199), 'road': (250, 246, 236), 'other': (228, 221, 205), 'grass': GRASS}
SOFT_RUNWAYS = {'grass': (176, 194, 134), 'turf': (176, 194, 134), 'gravel': (200, 186, 158), 'dirt': (196, 174, 140), 'sand': (222, 204, 160),
                'snow': (240, 244, 246), 'ice': (222, 236, 242), 'water': (132, 186, 205)}
LIGHTS = {'blue': (38, 92, 190), 'white': (255, 250, 225), 'yellow': (244, 196, 48), 'red': (206, 52, 40), 'green': (40, 150, 80)}


# ---------------------------------------------------------------- text in any script

FONT_FILES = ('bahnschrift.ttf', 'Avenir Next.ttc', 'DejaVuSans-Bold.ttf', 'NotoSans-SemiBold.ttf', 'seguisb.ttf', 'arialbd.ttf', 'Arial Bold.ttf', 'LiberationSans-Bold.ttf',
              'YuGothB.ttc', 'msyhbd.ttc', 'malgunbd.ttf', 'LeelUIsb.ttf', 'NirmalaB.ttf', 'Nirmala.ttc', 'ebrimabd.ttf', 'NotoSansCJK-Bold.ttc', 'PingFang.ttc',
              'Hiragino Sans GB.ttc', 'Arial Unicode.ttf', 'NotoSansArabic-Bold.ttf', 'NotoSansThai-Bold.ttf', 'NotoSansDevanagari-Bold.ttf', 'unifont.ttf')


@lru_cache(maxsize=None)
def _open_font(name, size):
    """A font at a size, or None when it is not on this computer."""
    try:
        font = ImageFont.truetype(name, size)
    except OSError:
        return None
    try:
        font.set_variation_by_name('SemiBold')
    except (OSError, ValueError, NotImplementedError, AttributeError):
        pass                                                 # not a font with weights
    return font


@lru_cache(maxsize=None)
def _has(name, letter):
    """Does a font have a letter? A missing one draws the same box as a code that no font has."""
    font = _open_font(name, 24)
    if font is None:
        return False
    shape, none = font.getmask(letter), font.getmask('\U0010fffe')
    return letter.isspace() or not (shape.size == none.size and bytes(shape) == bytes(none))


class Fonts:
    """Picks for each text the first font that has all of its letters, or the one that has most of them. Never fails."""

    def __init__(self, given=None):
        if given and _open_font(given, 24) is None:
            raise WorkspaceError(f'--font {given} cannot be opened as a font')
        self.names = ([given] if given else []) + list(FONT_FILES)

    def get(self, text, size):
        size, letters, best = max(4, round(size)), set(text), (0, None)
        for name in self.names:
            score = sum(_has(name, c) for c in letters)
            if score > best[0]:
                best = (score, name)
            if score == len(letters):
                break
        return _open_font(best[1], size) if best[1] else ImageFont.load_default(size)


class Pen:
    """Draws in points on a picture; k is pixels for each point."""

    def __init__(self, image, k, fonts):
        self.image, self.k, self.fonts, self.draw = image, k, fonts, ImageDraw.Draw(image)

    def width(self, text, size):
        return self.fonts.get(text, size * self.k).getlength(text) / self.k

    def fit(self, text, size, width, smallest=.6):
        """Text and size that fit in a width: smaller first, then shorter."""
        text, least = ' '.join(str(text).split()), size * smallest
        while size > least and self.width(text, size) > width:
            size -= .5
        if self.width(text, size) > width:
            while len(text) > 1 and self.width(text + '...', size) > width:
                text = text[:-1].rstrip()
            text += '...'
        return text, size

    def text(self, x, y, text, size, fill=TEXT, anchor='lm'):
        self.draw.text((x * self.k, y * self.k), text, font=self.fonts.get(text, size * self.k), fill=fill, anchor=anchor)

    def line(self, points, fill, width):
        self.draw.line([(x * self.k, y * self.k) for x, y in points], fill=fill, width=max(1, round(width * self.k)), joint='curve')

    def box(self, x0, y0, x1, y1, fill, edge=None, width=1., radius=0.):
        self.draw.rounded_rectangle([v * self.k for v in (x0, y0, x1, y1)], radius * self.k, fill=fill, outline=edge, width=max(1, round(width * self.k)) if edge else 0)

    def disc(self, x, y, r, fill, edge=None, width=1.):
        self.draw.ellipse([v * self.k for v in (x - r, y - r, x + r, y + r)], fill=fill, outline=edge, width=max(1, round(width * self.k)) if edge else 0)

    def chip(self, x, y, text, size, fill, color, edge, angle=0.):
        """A small label with its middle at x, y, turned by an angle."""
        k, w, h = self.k, self.width(text, size) + size * .8, size * 1.5
        tile = Image.new('RGBA', (round(w * k) + 4, round(h * k) + 4))
        d = ImageDraw.Draw(tile)
        d.rounded_rectangle((1, 1, w * k, h * k), h * k * .22, fill=fill, outline=edge, width=max(1, round(size * .07 * k)) if edge else 0)
        d.text((w * k / 2, h * k / 2), text, font=self.fonts.get(text, size * k), fill=color, anchor='mm')
        tile = tile.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
        self.image.paste(tile, (round(x * k - tile.width / 2), round(y * k - tile.height / 2)), tile)


# ---------------------------------------------------------------- the airport in drawing meters

class Terrain:
    """Ground heights on a grid: a .npy file, rows along v and columns along u, with a .json beside it that has u0, v0 (of the first cell) and step."""

    def __init__(self, file):
        try:
            grid, spec = np.load(file).astype(float), read_json(Path(file).with_suffix('.json'))
            self.u0, self.v0, self.step = (float(spec[k]) for k in ('u0', 'v0', 'step'))
        except (OSError, ValueError, KeyError) as error:
            raise WorkspaceError(f'terrain {file}: needs a .npy grid and a .json with u0, v0 and step ({error})') from None
        if grid.ndim != 2 or min(grid.shape) < 2 or not np.isfinite(grid).any() or not 0 < self.step < 1e6 or not np.isfinite((self.u0, self.v0)).all():
            raise WorkspaceError(f'terrain {file}: not a grid of heights')
        self.middle = float(np.nanmedian(grid[np.isfinite(grid)]))
        self.grid, self.known = np.where(np.isfinite(grid), grid, self.middle), np.isfinite(grid)

    def sea_level(self, u, v):
        """Heights as they are in the file, NaN beyond the grid and where one of the four cells around has none."""
        rows, cols = self.grid.shape
        x, y = (np.asarray(u, float) - self.u0) / self.step, (np.asarray(v, float) - self.v0) / self.step
        inside = (x >= 0) & (x <= cols - 1) & (y >= 0) & (y <= rows - 1)
        j, i = np.clip(x, 0, cols - 1.000001).astype(int), np.clip(y, 0, rows - 1.000001).astype(int)
        known = self.known[i, j] & self.known[i, j + 1] & self.known[i + 1, j] & self.known[i + 1, j + 1]
        return np.where(inside & known, self.at(u, v) + self.middle, np.nan)

    def at(self, u, v):
        rows, cols = self.grid.shape
        x = np.clip((np.asarray(u, float) - self.u0) / self.step, 0, cols - 1.000001)
        y = np.clip((np.asarray(v, float) - self.v0) / self.step, 0, rows - 1.000001)
        i, j = y.astype(int), x.astype(int)
        a, b, g = x - j, y - i, self.grid
        return (g[i, j] * (1 - a) + g[i, j + 1] * a) * (1 - b) + (g[i + 1, j] * (1 - a) + g[i + 1, j + 1] * a) * b - self.middle


class Site:
    """Everything of a workspace that can be drawn, in u, v."""

    def __init__(self, ws):
        self.ws, self.frame = ws, ws.frame
        self.pavement = [(p.get('kind') or 'other', str(p.get('name') or ''), [self.uv(r) for r in rings])
                         for p, kind, c in ws.features('pavement') for rings in polygons(kind, c)]
        self.outlines = [] if self.pavement else self._outlines()
        self.lines = []
        for p, kind, c in ws.features('lines'):
            for part in {'LineString': [c], 'MultiLineString': c}.get(kind, []):
                self.lines.append((p.get('kind') or 'other', str(p.get('name') or ''), self.uv(part)))
        self.runways = [self._runway(r) for r in ws.rows('layout', 'runways.csv')]
        self.lights = [(*ws.frame.uv(*_lat_lon(r, 'lat', 'lon', 'lights.csv')), _light_color(r)) for r in ws.rows('layout', 'lights.csv')]
        self.models = load_models(ws)
        self.places = [self._place(m) for m in self.models]      # by position: two placements may share one file, and so one key
        self.slots = {m.uid: k for k, m in enumerate(self.models)}
        plan = ws.path('lamps', 'plan.json')
        self.plan = read_json(plan) if plan.is_file() else dict(attached=[], poles=[])
        file = ws.airport.get('terrain')
        self.terrain = Terrain(ws.inside(file.get('file', '') if isinstance(file, dict) else file)) if file else None
        self.houses = self._footprints()

    def uv(self, points):
        try:
            found = np.array([self.frame.uv(p[1], p[0]) for p in points], float).reshape(-1, 2)
        except (TypeError, ValueError, IndexError):
            found = np.array([[math.nan, math.nan]])
        if not np.isfinite(found).all():
            raise WorkspaceError('an outline or line in layout/ or official/ has a coordinate that is not a number')
        return found

    def _runway(self, row):
        name = str(row.get('name') or '')
        what = f'layout/runways.csv: runway "{name}"'
        a, b = (np.array(self.frame.uv(*_lat_lon(row, f'lat{k}', f'lon{k}', 'runways.csv'))) for k in (1, 2))
        return dict(name=name, a=a, b=b, width=number(row.get('width_m'), f'{what}: width_m', 1, 200, 30.), surface=str(row.get('surface') or '').lower(),
                    shift=[number(row.get(f'displaced{k}_m'), f'{what}: displaced{k}_m', 0, 5000, 0.) for k in (1, 2)])

    def _place(self, model):
        """Where a model stands, and how far north at that place is turned clockwise from north of the drawing frame. That is nothing near the equator and
        shows in the far north."""
        e, n = self.frame.en(model.lat, model.lon)
        e2, n2 = self.frame.en(*Frame(model.lat, model.lon).latlon(0, 100))
        return np.array([e, n]), math.degrees(math.atan2(e2 - e, n2 - n))

    def model_of(self, lamp):
        """Position of the building that a lamp of plan.json hangs on, or None when it is gone. Plans without "placement" mean the first one of that name."""
        if lamp.get('placement') is not None:
            return self.slots.get((lamp['model'], lamp['placement']))
        return min((k for (key, _), k in self.slots.items() if key == lamp['model']), default=None)

    def turned(self, k, east, north):
        """Meters of the axes of model number k as e, n of the airport."""
        at, spin = self.places[k]
        c, s = math.cos(math.radians(spin)), math.sin(math.radians(spin))
        return at[0] + east * c + north * s, at[1] + north * c - east * s

    def model_uv(self, k):
        """Triangles of a model as u, v, z."""
        tri = self.models[k].tri
        u, v = self.frame.turn(*self.turned(k, tri[..., 0], tri[..., 1]))
        return np.stack([u, v, tri[..., 2]], -1)

    def model_boxes(self):
        """u0, v0, u1, v1 of each model, in the order of self.models."""
        flat = [self.model_uv(k)[..., :2] for k in range(len(self.models))]
        return [(*t.min((0, 1)), *t.max((0, 1))) for t in flat]

    def _outlines(self):
        """Pavement of the open map data that bootstrap wrote, as long as the layout has none of its own. It is a guess to look at, not a layout."""
        file = self.ws.path('official', 'osm-pavement.geojson')
        found = read_json(file).get('features', []) if file.is_file() else []
        out = []
        for f in found:
            p, g = f.get('properties') or {}, f.get('geometry') or {}
            out += [(p.get('kind') or 'other', str(p.get('name') or ''), [self.uv(r) for r in rings]) for rings in polygons(g.get('type'), g.get('coordinates')) if rings]
        return [x for x in out if x[0] != 'building' and len(x[2][0]) > 3]

    def uses_open_map(self):
        """Is anything drawn from OpenStreetMap files? Its license asks for the credit."""
        return bool(self.outlines) or (bool(self.houses) and any(self.ws.path('official').glob('osm-*building*.geojson')))

    def _footprints(self):
        """Outlines of buildings that have no model yet."""
        rings = [r[0] for k, _, r in self.pavement if k == 'building' and len(r[0]) > 2]
        for file in sorted(self.ws.path('official').glob('*building*.geojson')):
            for f in read_json(file).get('features', []):
                g = f.get('geometry') or {}
                rings += [self.uv(r[0]) for r in polygons(g.get('type'), g.get('coordinates')) if r and len(r[0]) > 2]
        shapes = [shapely.Polygon(r).buffer(0) for r in rings]
        models = [shapely.box(*b) for b in self.model_boxes()]
        tree, kept = shapely.STRtree(models), []
        for s in shapes:
            if s.area < 12 or any(models[i].intersection(s).area > .3 * s.area for i in tree.query(s)) or any(k.intersects(s.centroid) for k in kept):
                continue
            kept.append(s)
        return [np.array(p.exterior.coords) for s in kept for p in getattr(s, 'geoms', [s])]

    def box(self, far=2500., lights=True):
        """Extent of what is there: u0, v0, u1, v1. Plain houses around the airport do not count. Single things very far away, as an approach light with a typing error, do not count."""
        points = [r for k, _, rings in self.pavement + self.outlines if k not in ('road', 'grass') for r in rings]
        points += [np.array([r['a'], r['b']]) + d for r in self.runways for d in (-r['width'] / 2, r['width'] / 2)]
        points += [np.reshape(b, (2, 2)) for b in self.model_boxes()]
        core = np.concatenate(points) if points else np.array([[-400., -300.], [400., 300.]])
        low, high = core.min(0), core.max(0)
        rest = [p for p in [(u, v) for u, v, _ in self.lights if lights] + [(a['u'], a['v']) for a in areas_of(load_progress(self.ws))]
                if np.all(np.array(p) > low - far) and np.all(np.array(p) < high + far)]
        if rest:
            low, high = np.minimum(low, np.min(rest, 0)), np.maximum(high, np.max(rest, 0))
        return (*map(float, low), *map(float, high))

    def ground(self, u, v):
        """Terrain height at a place, 0 without terrain."""
        return self.terrain.at(u, v) if self.terrain else np.zeros(np.shape(u))


def _lat_lon(row, lat, lon, file):
    return number(row.get(lat), f'layout/{file}: {lat}', -90, 90), number(row.get(lon), f'layout/{file}: {lon}', -360, 360)


def _light_color(row):
    text = (row.get('color') or '').lower()
    for name in LIGHTS:
        if name in text:
            return name
    return 'yellow' if 'amber' in text or 'orange' in text or row.get('kind') == 'guard light' else {'threshold': 'green', 'end': 'red', 'runway edge': 'white',
                                                                                                    'approach': 'white', 'papi': 'white'}.get(row.get('kind'), 'blue')


def load_progress(ws):
    """state.json, or an empty one: the map has to work on the first day."""
    file = ws.path('state.json')
    state = read_json(file) if file.is_file() else {}
    return dict(areas=state.get('areas') or [], layers=state.get('layers') or [dict(id=i, name=n, step=0) for i, n in LAYERS], sprints=state.get('sprints') or {})


def areas_of(state):
    return [a for a in state['areas'] if all(isinstance(a.get(k), (int, float)) and math.isfinite(a[k]) for k in 'uv')]


# ---------------------------------------------------------------- the ground, for map and scene

class Canvas:
    """A picture of a piece of ground: u0 is its left edge, v1 its top edge, scale is pixels for each meter."""

    def __init__(self, u0, v1, scale, size, color=GRASS):
        self.u0, self.v1, self.scale, self.image = u0, v1, scale, Image.new('RGB', size, color)
        self.draw = ImageDraw.Draw(self.image)

    def px(self, points):
        p = np.asarray(points, float).reshape(-1, 2)
        return list(map(tuple, np.c_[(p[:, 0] - self.u0) * self.scale, (self.v1 - p[:, 1]) * self.scale].tolist()))

    def line(self, points, color, meters, least=1):
        if len(points) > 1:
            self.draw.line(self.px(points), fill=color, width=max(least, round(meters * self.scale)), joint='curve')

    def fill(self, rings, color):
        """A polygon; the inside of its holes is left alone."""
        outer = self.px(rings[0])
        if len(outer) < 3:
            return
        if len(rings) == 1:
            self.draw.polygon(outer, fill=color)
            return
        x, y = zip(*outer)
        x0, y0, x1, y1 = max(0, int(min(x))), max(0, int(min(y))), min(self.image.width, int(max(x)) + 2), min(self.image.height, int(max(y)) + 2)
        if x1 <= x0 or y1 <= y0:
            return
        mask = Image.new('L', (x1 - x0, y1 - y0))
        d = ImageDraw.Draw(mask)
        for k, ring in enumerate(rings):
            if len(ring) > 2:
                d.polygon([(a - x0, b - y0) for a, b in self.px(ring)], fill=0 if k else 255)
        self.image.paste(color, (x0, y0), mask)

    def dashes(self, points, color, meters, on, off, least=1):
        """A broken line whose rhythm runs on through the corners, so that a curve of many short pieces is broken too."""
        points = np.asarray(points, float)
        far = np.r_[0, np.cumsum(np.hypot(*np.diff(points, axis=0).T))]
        for start in np.arange(0, far[-1], on + off):
            stop = min(start + on, far[-1])
            s = np.r_[start, far[(far > start) & (far < stop)], stop]
            self.line(np.c_[np.interp(s, far, points[:, 0]), np.interp(s, far, points[:, 1])], color, meters, least)


def _contours(canvas, terrain):
    """Height as a light tint with contour lines."""
    step = 4
    w, h = canvas.image.width // step + 1, canvas.image.height // step + 1
    u, v = np.meshgrid(canvas.u0 + np.arange(w) * step / canvas.scale, canvas.v1 - np.arange(h) * step / canvas.scale)
    z = terrain.at(u, v)
    low, high = np.percentile(z, (2, 98))
    every = next((s for s in (1, 2, 5, 10, 20, 50, 100) if (high - low) / s <= 18), 200)
    k = np.clip((z - low) / max(high - low, 4), 0, 1)[..., None]
    tint = np.array((190, 203, 158)) * (1 - k) + np.array((216, 221, 184)) * k
    band = np.floor(z / every).astype(int)
    for size, color in ((1, (181, 191, 147)), (5, (160, 172, 126))):
        b, edge = band // size, np.zeros(z.shape, bool)
        edge[1:] |= b[1:] != b[:-1]
        edge[:, 1:] |= b[:, 1:] != b[:, :-1]
        tint[edge] = color
    canvas.image.paste(Image.fromarray(tint.astype(np.uint8)).resize((w * step, h * step), Image.Resampling.BILINEAR), (0, 0))


def runway_outline(r):
    d = (r['b'] - r['a']) / max(np.hypot(*(r['b'] - r['a'])), 1e-6)
    s = np.array([-d[1], d[0]]) * r['width'] / 2
    return np.array([r['a'] + s, r['b'] + s, r['b'] - s, r['a'] - s])


def soft_color(surface):
    return next((color for word, color in SOFT_RUNWAYS.items() if word in surface), None)


def _draw_pavement(canvas, site, ink):
    order = {k: n for n, k in enumerate(('other', 'road', 'apron', 'taxiway', 'grass', 'runway'))}
    shapes = sorted(((k if k in order else 'other', rings) for k, _, rings in site.pavement if k != 'building'), key=lambda x: order[x[0]])
    shapes += [('runway', [runway_outline(r)]) for r in site.runways if not soft_color(r['surface'])]
    for r in site.runways:
        if soft_color(r['surface']):
            canvas.fill([runway_outline(r)], soft_color(r['surface']))
            ring = runway_outline(r)
            canvas.dashes([*ring, ring[0]], INK, 1., 18, 12)
    for kind, rings in shapes:                               # all outlines first: where two pavements meet the fill covers the line
        if kind != 'grass':
            for ring in rings:
                canvas.line([*ring, *ring[:2]], INK, ink * (.55 if kind in ('road', 'other') else 1))
    for kind, rings in shapes:
        canvas.fill(rings, FILLS[kind])
        if kind == 'apron':
            _slabs(canvas, rings)
        if kind == 'grass':
            canvas.line([*rings[0], *rings[0][:2]], INK, ink / 2)


def _pale(color):
    return tuple(round(c * .72 + p * .28) for c, p in zip(color, CREAM))


def _draw_outlines(canvas, site, ink):
    """Pavement that is only known from open map data: paler, with a broken edge around all of it together."""
    runways = shapely.union_all([shapely.Polygon(runway_outline(r)) for r in site.runways])
    shapes = {}
    for kind, _, rings in site.outlines:
        shape = shapely.Polygon(rings[0], [r for r in rings[1:] if len(r) > 3]).buffer(0)
        if kind == 'runway' and shape.area and shape.intersection(runways).area > .5 * shape.area:
            continue                                         # the same runway as in runways.csv
        shapes.setdefault(kind if kind in FILLS else 'other', []).append(shape)

    def parts(shape):
        return [[np.array(p.exterior.coords), *(np.array(h.coords) for h in p.interiors)] for p in shapely.get_parts(shape) if p.geom_type == 'Polygon' and not p.is_empty]
    for kind in ('other', 'road', 'apron', 'taxiway', 'grass', 'runway'):
        for rings in parts(shapely.union_all(shapes.get(kind, []))):
            canvas.fill(rings, _pale(FILLS[kind]))
            if kind == 'apron':
                _slabs(canvas, rings)
    for rings in parts(shapely.union_all([s for k, v in shapes.items() if k != 'grass' for s in v])):
        for ring in rings:
            canvas.dashes(ring, INK, ink, max(9, 7 * ink), max(6, 4.5 * ink))


def _slabs(canvas, rings, every=7.6):
    """Joints of the concrete slabs, only as a drawing texture."""
    if every * canvas.scale < 7:
        return
    (u0, v0), (u1, v1) = rings[0].min(0), rings[0].max(0)
    shape = shapely.Polygon(rings[0], [r for r in rings[1:] if len(r) > 3]).buffer(0)
    lines = [[(u, v0), (u, v1)] for u in np.arange(math.ceil(u0 / every) * every, u1, every)] + [[(u0, v), (u1, v)] for v in np.arange(math.ceil(v0 / every) * every, v1, every)]
    if not lines or len(lines) > 4000:
        return
    for part in shapely.get_parts(shapely.intersection(shapely.linestrings(lines), shape)):
        if part.geom_type == 'LineString' and not part.is_empty:
            canvas.line(np.array(part.coords), (205, 198, 183), .12)


def _draw_lines(canvas, site):
    for kind, _, points in site.lines:
        if kind == 'hold':
            canvas.line(points, INK, 1.8)
            canvas.dashes(points, (244, 196, 48), 1.1, 1.5, .9)
        elif kind == 'taxi':
            canvas.dashes(points, (206, 176, 110), .35, 6, 6)
        else:
            canvas.line(points, WHITE if kind == 'other' else YELLOW, .5)


def _number(canvas, text, middle, up, high, fonts):
    """A runway number painted on the ground, to be read by somebody who looks along `up`."""
    lines = [''.join(c for c in text if c.isdigit()) or text, ''.join(c for c in text if not c.isdigit())] if any(c.isdigit() for c in text) else [text]
    px = high * canvas.scale
    if px < 4:
        return
    tile = Image.new('L', (round(px * 2.4), round(px * 2.6)))
    d = ImageDraw.Draw(tile)
    for k, part in enumerate(p for p in lines if p):
        d.text((tile.width / 2, px * (.55 + 1.15 * k) + (px * .55 if len([p for p in lines if p]) == 1 else 0)), part, font=fonts.get(part, px), fill=255, anchor='mm')
    tile = tile.rotate(math.degrees(math.atan2(-up[0], up[1])), expand=True, resample=Image.Resampling.BICUBIC)
    (x, y), = canvas.px([middle])
    canvas.image.paste(WHITE, (round(x - tile.width / 2), round(y - tile.height / 2)), tile)


def _draw_runway_paint(canvas, r, fonts):
    length, w = float(np.hypot(*(r['b'] - r['a']))), r['width']
    if soft_color(r['surface']) or length < 100:
        return
    d = (r['b'] - r['a']) / length
    s = np.array([d[1], -d[0]])

    def bar(a0, a1, b0, b1):
        canvas.draw.polygon(canvas.px([r['a'] + d * a + s * b for a, b in ((a0, b0), (a1, b0), (a1, b1), (a0, b1))]), fill=WHITE)
    names, paved = [n.strip() for n in r['name'].replace('-', '/').split('/')], length > 900
    near, far = r['shift'][0], length - r['shift'][1]
    if paved:
        for b in (-w / 2 + .6, w / 2 - 1.5):
            bar(0, length, b, b + .9)
    end = 85 if paved else 30
    for k in np.arange(near + end + 30, far - end - 60, 61):
        bar(k, k + 36.6, -.5, .5)
    for start, sign, name, shift in ((near, 1, names[0], r['shift'][0]), (far, -1, names[1] if len(names) > 1 else '', r['shift'][1])):
        if paved:
            for b in np.linspace(3, w / 2 - 3, max(2, round(w / 7.5))):
                for q in (-1, 1):
                    bar(start + sign * 6, start + sign * 51, q * b - .9, q * b + .9)
            if length > 1500:
                for q in (-1, 1):
                    bar(start + sign * 300, start + sign * 345, q * w * .2, q * w * .2 + q * min(6., w * .15))
        if shift > 20:
            bar(start - .5, start + .5, -w / 2, w / 2)
            for k in np.arange(25, shift - 10, 45):          # arrows toward the threshold
                tip, back = start - sign * k, start - sign * (k + 24)
                bar(back, tip - sign * 8, -.5, .5)
                canvas.draw.polygon(canvas.px([r['a'] + d * tip, *(r['a'] + d * (tip - sign * 10) + s * q for q in (-3, 3))]), fill=WHITE)
        _number(canvas, name, r['a'] + d * (start + sign * end), d * sign, min(26., w * .62), fonts)


def draw_ground(canvas, site, fonts, ink=1.3):
    """Grass, pavement and paint, back to front."""
    if site.terrain:
        _contours(canvas, site.terrain)
    _draw_outlines(canvas, site, ink)
    _draw_pavement(canvas, site, ink)
    _draw_lines(canvas, site)
    for r in site.runways:
        _draw_runway_paint(canvas, r, fonts)


# ---------------------------------------------------------------- buildings from above

def _shifted(mask, dx, dy):
    """The mask moved by whole pixels, without coming back in on the other side."""
    out, (h, w) = np.zeros_like(mask), mask.shape
    if abs(dx) < w and abs(dy) < h:
        out[max(0, dy):h + min(0, dy), max(0, dx):w + min(0, dx)] = mask[max(0, -dy):h + min(0, -dy), max(0, -dx):w + min(0, -dx)]
    return out


def draw_model(canvas, tri, color):
    """One building seen from above: three bands of light, outlines, and a short shadow."""
    from blender.ink import grow, srgb
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(normal, axis=1)
    normal = normal / np.maximum(size, 1e-9)[:, None] * np.where(normal[:, 2] < 0, -1, 1)[:, None]
    seen = (normal[:, 2] > .03) & (size > 1e-6) & (tri[..., 2].max(1) > -.2)
    if not seen.any():
        return
    tri, normal, color = tri[seen], normal[seen], color[seen]
    order = np.argsort(tri[..., 2].max(1) + tri[..., 2].mean(1) * .01, kind='stable')
    tri, normal, color = tri[order], normal[order], color[order]
    xy = np.array(canvas.px(tri[..., :2])).reshape(-1, 3, 2)
    pad = round(14 * canvas.scale) + 4
    x0, y0 = np.floor(xy.min((0, 1))).astype(int) - pad
    w, h = np.ceil(xy.max((0, 1))).astype(int) + pad - (x0, y0)
    if x0 > canvas.image.width or y0 > canvas.image.height or x0 + w < 0 or y0 + h < 0:
        return
    number = Image.new('I', (int(w), int(h)))
    d = ImageDraw.Draw(number)
    for k, corners in enumerate(xy - (x0, y0)):
        d.polygon(list(map(tuple, corners.tolist())), fill=k + 1)
    number = np.asarray(number)
    hit, which = number > 0, np.maximum(number - 1, 0)
    light = normal @ np.array([-.42, .62, .66])
    face = np.clip(srgb(color) * .86 + .13, 0, 1) * np.where(light > .62, 1, np.where(light > .18, .87, .73))[:, None] * 255
    height, plane = np.where(hit, tri[..., 2].mean(1)[which], 0.), (np.round(normal * 12) @ (1, 40, 1600) + np.round(color.sum(1) * 30) * 1e5)[which]
    bold, thin = np.zeros_like(hit), np.zeros_like(hit)
    for axis in (0, 1):
        a, b = [slice(None)] * 2, [slice(None)] * 2
        a[axis], b[axis] = slice(1, None), slice(None, -1)
        a, b = tuple(a), tuple(b)
        bold[a] |= (hit[a] != hit[b]) | (np.abs(height[a] - height[b]) > 2.2)
        thin[a] |= (plane[a] != plane[b]) & hit[a] & hit[b]
    bold, shade = grow(bold, max(0, round(.25 * canvas.scale))), np.zeros_like(hit)
    for k in np.arange(1, 14, max(.6, 1.5 / canvas.scale)):  # the light comes from the upper left
        shade |= _shifted(hit & (height > k), round(.42 * k * .6 * canvas.scale), round(.62 * k * .6 * canvas.scale))
    box = (int(x0), int(y0), int(x0 + w), int(y0 + h))
    out = np.asarray(canvas.image.crop(box)).astype(float)
    out[shade] = out[shade] * .72 + np.array((60, 66, 60)) * .28
    out[hit] = face[which[hit]]
    out[thin & hit] = out[thin & hit] * .45 + np.array(INK) * .55
    out[bold] = INK
    canvas.image.paste(Image.fromarray(out.astype(np.uint8)), box[:2])


def draw_buildings(canvas, site):
    for ring in site.houses:                                 # no model yet: a pale outline with a broken edge
        canvas.fill([ring], (242, 235, 220))
        canvas.dashes([*ring, ring[0]], INK, .9, 5, 3)
    for k, m in enumerate(site.models):
        draw_model(canvas, site.model_uv(k), m.color)
