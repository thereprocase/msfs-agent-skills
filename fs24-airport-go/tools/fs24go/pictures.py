"""Pictures of the whole project: map draws the planning map, scene renders the airport in Blender by day and by night.

Both draw the ground with the same code (draw_ground), so what is wrong on the map is wrong in the scene too. Both work with very little: a workspace with one
runway gives a map and a scene. All drawing is in the u, v frame of core.Frame, in meters; sizes of text and frames are in points, 900 to the width of a map.
"""
import math
from collections import Counter
from datetime import date
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .core import Frame, Workspace, WorkspaceError, polygons, read_json, write_json
from .lamps import load_catalog, load_models, toward
from .project import LAYERS, SPRINTS, next_sprint

Image.MAX_IMAGE_PIXELS = None
PAPER, INK, TEXT, SOFT = (243, 239, 230), (29, 27, 24), (36, 60, 67), (76, 96, 101)
TEAL, AMBER, CREAM, PEACH = (15, 107, 120), (232, 150, 70), (255, 253, 248), (255, 217, 171)
GRASS, WHITE, YELLOW = (207, 214, 172), (250, 248, 240), (222, 160, 40)
FILLS = {'runway': (150, 149, 143), 'taxiway': (190, 186, 175), 'apron': (221, 214, 199), 'road': (250, 246, 236), 'other': (228, 221, 205), 'grass': GRASS}
SOFT_RUNWAYS = {'grass': (176, 194, 134), 'turf': (176, 194, 134), 'gravel': (200, 186, 158), 'dirt': (196, 174, 140), 'sand': (222, 204, 160),
                'snow': (240, 244, 246), 'ice': (222, 236, 242), 'water': (132, 186, 205)}
LIGHTS = {'blue': (38, 92, 190), 'white': (255, 250, 225), 'yellow': (244, 196, 48), 'red': (206, 52, 40), 'green': (40, 150, 80)}
STEP_WORDS = ('Not started', 'Information in', 'Roughed in', 'In the simulator', 'Finished')
STEP_FILLS = (CREAM, (250, 232, 176), (205, 230, 222), (150, 208, 202), (168, 214, 150))
SUN = (-.62, .34, .72)                                       # right, toward the camera, up, as the camera of the day picture sees it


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
        if grid.ndim != 2 or min(grid.shape) < 2 or not np.isfinite(grid).any() or not self.step > 0:
            raise WorkspaceError(f'terrain {file}: not a grid of heights')
        self.middle = float(np.nanmedian(grid[np.isfinite(grid)]))
        self.grid = np.where(np.isfinite(grid), grid, self.middle)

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
        self.lines = []
        for p, kind, c in ws.features('lines'):
            for part in {'LineString': [c], 'MultiLineString': c}.get(kind, []):
                self.lines.append((p.get('kind') or 'other', str(p.get('name') or ''), self.uv(part)))
        self.runways = [r for r in map(self._runway, ws.rows('layout', 'runways.csv')) if r]
        self.lights = [(*ws.frame.uv(r['lat'], r['lon']), _light_color(r)) for r in ws.rows('layout', 'lights.csv')]
        self.models = load_models(ws)
        self.places = {m.key: self._place(m) for m in self.models}
        plan = ws.path('lamps', 'plan.json')
        self.plan = read_json(plan) if plan.is_file() else dict(attached=[], poles=[])
        file = ws.airport.get('terrain')
        self.terrain = Terrain(ws.path(file['file'] if isinstance(file, dict) else file)) if file else None
        self.houses = self._footprints()

    def uv(self, points):
        return np.array([self.frame.uv(p[1], p[0]) for p in points]).reshape(-1, 2)

    def _runway(self, row):
        try:
            a, b = (np.array(self.frame.uv(row[f'lat{k}'], row[f'lon{k}'])) for k in (1, 2))
            return dict(name=str(row.get('name') or ''), a=a, b=b, width=float(row.get('width_m') or 30), surface=str(row.get('surface') or '').lower(),
                        shift=[float(row.get(f'displaced{k}_m') or 0) for k in (1, 2)])
        except (TypeError, ValueError, KeyError):
            raise WorkspaceError(f'layout/runways.csv: runway "{row.get("name", "")}" has a cell that is not a number') from None

    def _place(self, model):
        """Where a model stands, and how far north at that place is turned clockwise from north of the drawing frame. That is nothing near the equator and
        shows in the far north."""
        e, n = self.frame.en(model.lat, model.lon)
        e2, n2 = self.frame.en(*Frame(model.lat, model.lon).latlon(0, 100))
        return np.array([e, n]), math.degrees(math.atan2(e2 - e, n2 - n))

    def turned(self, key, east, north):
        """Meters of a model's own axes as e, n of the airport."""
        at, spin = self.places[key]
        c, s = math.cos(math.radians(spin)), math.sin(math.radians(spin))
        return at[0] + east * c + north * s, at[1] + north * c - east * s

    def model_uv(self, model):
        """Triangles of a model as u, v, z."""
        u, v = self.frame.turn(*self.turned(model.key, model.tri[..., 0], model.tri[..., 1]))
        return np.stack([u, v, model.tri[..., 2]], -1)

    def model_boxes(self):
        boxes = {}
        for m in self.models:
            t = self.model_uv(m)
            boxes[m.key] = (*t[..., 0:2].min((0, 1)), *t[..., 0:2].max((0, 1)))
        return boxes

    def _footprints(self):
        """Outlines of buildings that have no model yet."""
        rings = [r[0] for k, _, r in self.pavement if k == 'building' and len(r[0]) > 2]
        for file in sorted(self.ws.path('official').glob('*building*.geojson')):
            for f in read_json(file).get('features', []):
                g = f.get('geometry') or {}
                rings += [self.uv(r[0]) for r in polygons(g.get('type'), g.get('coordinates')) if r and len(r[0]) > 2]
        shapes = [shapely.Polygon(r).buffer(0) for r in rings]
        models = [shapely.box(*b) for b in self.model_boxes().values()]
        tree, kept = shapely.STRtree(models), []
        for s in shapes:
            if s.area < 12 or any(models[i].intersection(s).area > .3 * s.area for i in tree.query(s)) or any(k.intersects(s.centroid) for k in kept):
                continue
            kept.append(s)
        return [np.array(p.exterior.coords) for s in kept for p in getattr(s, 'geoms', [s])]

    def box(self, far=2500.):
        """Extent of what is there: u0, v0, u1, v1. Single things very far away, as an approach light with a typing error, do not count."""
        points = [r for k, _, rings in self.pavement if k not in ('road', 'grass') for r in rings]
        points += [np.array([r['a'], r['b']]) + d for r in self.runways for d in (-r['width'] / 2, r['width'] / 2)]
        points += [np.reshape(b, (2, 2)) for b in self.model_boxes().values()]
        core = np.concatenate(points) if points else np.array([[-400., -300.], [400., 300.]])
        low, high = core.min(0), core.max(0)
        rest = [p for p in [(u, v) for u, v, _ in self.lights] + [(a['u'], a['v']) for a in areas_of(load_progress(self.ws))]
                if np.all(np.array(p) > low - far) and np.all(np.array(p) < high + far)]
        if rest:
            low, high = np.minimum(low, np.min(rest, 0)), np.maximum(high, np.max(rest, 0))
        return (*map(float, low), *map(float, high))

    def ground(self, u, v):
        """Terrain height at a place, 0 without terrain."""
        return self.terrain.at(u, v) if self.terrain else np.zeros(np.shape(u))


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
    return [a for a in state['areas'] if isinstance(a.get('u'), (int, float)) and isinstance(a.get('v'), (int, float))]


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
        for a, b in zip(points[:-1], points[1:]):
            a, b = np.array(a), np.array(b)
            length = float(np.hypot(*(b - a)))
            for start in np.arange(0, length, on + off) if length else ():
                self.line([a + (b - a) * start / length, a + (b - a) * min(start + on, length) / length], color, meters, least)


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


def _runway_outline(r):
    d = (r['b'] - r['a']) / max(np.hypot(*(r['b'] - r['a'])), 1e-6)
    s = np.array([-d[1], d[0]]) * r['width'] / 2
    return np.array([r['a'] + s, r['b'] + s, r['b'] - s, r['a'] - s])


def _soft(surface):
    return next((color for word, color in SOFT_RUNWAYS.items() if word in surface), None)


def _draw_pavement(canvas, site, ink):
    order = {k: n for n, k in enumerate(('other', 'road', 'apron', 'taxiway', 'grass', 'runway'))}
    shapes = sorted(((k if k in order else 'other', rings) for k, _, rings in site.pavement if k != 'building'), key=lambda x: order[x[0]])
    shapes += [('runway', [_runway_outline(r)]) for r in site.runways if not _soft(r['surface'])]
    for r in site.runways:
        if _soft(r['surface']):
            canvas.fill([_runway_outline(r)], _soft(r['surface']))
            ring = _runway_outline(r)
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
    if _soft(r['surface']) or length < 100:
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
        canvas.fill([ring], CREAM)
        canvas.dashes([*ring, ring[0]], INK, .9, 5, 3)
    for m in site.models:
        draw_model(canvas, site.model_uv(m), m.color)


# ---------------------------------------------------------------- the planning map

def layer_progress(state):
    """(name, full steps, one more begun, remark) for each layer. Where areas have their own step, the lowest counts and the remark says how many are further."""
    out = []
    for layer in state['layers']:
        wide = int(layer.get('step') or 0)
        own = [int((a.get('layers') or {}).get(layer['id'], wide)) for a in state['areas']]
        low, high = (min(own), max(own)) if own else (wide, wide)
        remark = f'{sum(s > low for s in own)} of {len(own)} areas ahead' if high > low else ''
        out.append((layer.get('name') or layer['id'], low, high > low, remark))
    return out


def area_progress(area, state):
    """Full steps and whether a next one is begun. Only the layers that an area lists count; without any, the airport-wide steps do."""
    steps = [int(s or 0) for s in (area.get('layers') or {}).values()] or [int(x.get('step') or 0) for x in state['layers']] or [0]
    return min(4, max(0, min(steps))), max(steps) > min(steps)


def pips(pen, x, y, full, begun, w, gap, h):
    for k in range(4):
        a = x + k * (w + gap)
        pen.box(a, y, a + w, y + h, TEAL if k < full else CREAM, INK, .7, h * .2)
        if begun and k == full:
            pen.box(a, y, a + w * .5, y + h, AMBER, INK, .7, h * .2)


class Page:
    """Sizes of the map page in points, 900 wide. Upright airports keep room for the cards beside them, wide ones above and below."""

    def __init__(self, site, state):
        u0, v0, u1, v1 = site.box()
        wide, high = max(u1 - u0, 60), max(v1 - v0, 60)
        cards = len(areas_of(state))
        side, end = ((165, 40) if high > wide else (60, 95)) if cards else (60, 50)
        if 0 < cards < 3 and high > wide:
            side = 110
        self.scale = min((900 - 2 * side) / wide, (1450 if cards else 1000) / high)                          # points for each meter
        self.map_h = float(np.clip(high * self.scale + 2 * end, 430, 1740))
        self.u0, self.v1 = (u0 + u1) / 2 - 450 / self.scale, (v0 + v1) / 2 + self.map_h / 2 / self.scale
        self.head = 118
        self.layers = layer_progress(state)
        self.rows = math.ceil(len(self.layers) / 2) if len(self.layers) > 7 else len(self.layers)
        self.foot = 62 + self.rows * 30 + 74
        self.height = self.head + self.map_h + self.foot

    def pt(self, place):
        """Point on the page, counted from the top of the map."""
        return (place[0] - self.u0) * self.scale, (self.v1 - place[1]) * self.scale


def _crossing(a, b, c, d):
    """Do the lines a to b and c to d cross? Each point is x, y; one of them may be many places at once."""
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return (side(a, b, c) * side(a, b, d) < 0) & (side(c, d, a) * side(c, d, b) < 0)


def _hits(box, a, b):
    """Does the line a to b run through a box?"""
    return sum((box[0] < a[0] + (b[0] - a[0]) * t) & (a[0] + (b[0] - a[0]) * t < box[2]) & (box[1] < a[1] + (b[1] - a[1]) * t) &
               (a[1] + (b[1] - a[1]) * t < box[3]) for t in np.linspace(0, 1, 30)) > 0


def _card_cost(i, x, y, sizes, anchors, spots, total, keep):
    """How bad each place x, y is for card i: what it covers, how far it is, and its quarrels with the other cards and their lines."""
    w, h = sizes[i]
    box = (x - w / 2 - 6, y - h / 2 - 6, x + w / 2 + 6, y + h / 2 + 6)
    a, b, c, d = (np.clip(np.round(t / 5), 0, n - 1).astype(int) for t, n in zip(box, total.shape[::-1] * 2))
    cost = (total[d, c] - total[b, c] - total[d, a] + total[b, a]) / np.maximum((c - a) * (d - b), 1) * 6 + np.hypot(x - anchors[i][0], y - anchors[i][1]) / 130
    for j, p in enumerate(anchors):
        if j != i:                                           # a line through another area would seem to belong to it
            cost += 5 * _hits((p[0] - 9, p[1] - 9, p[0] + 9, p[1] + 9), (x, y), anchors[i])
        cost += 8 * ((box[0] < p[0]) & (p[0] < box[2]) & (box[1] < p[1]) & (p[1] < box[3]))
    for k in keep:
        cost += 20 * ((box[0] < k[2]) & (box[2] > k[0]) & (box[1] < k[3]) & (box[3] > k[1]))
    for j, other in enumerate(spots):
        if j != i and other:
            (ow, oh), (ox, oy) = sizes[j], other
            cost += 30 * ((np.abs(x - ox) < (w + ow) / 2 + 8) & (np.abs(y - oy) < (h + oh) / 2 + 8))
            cost += 3 * _crossing((x, y), anchors[i], other, anchors[j])
            cost += 4 * _hits((ox - ow / 2, oy - oh / 2, ox + ow / 2, oy + oh / 2), (x, y), anchors[i]) + 4 * _hits(box, other, anchors[j])
    return cost


def place_cards(sizes, anchors, busy, width, height, keep=()):
    """Middle of each card: on free ground, near its area, without covering other cards, areas or lines. `busy` has one cell for each 5 points."""
    total = np.pad(busy.astype(float), ((1, 0), (1, 0))).cumsum(0).cumsum(1)
    spots = [None] * len(sizes)
    for _ in range(3):                                       # the later rounds let early cards make room for late ones
        for i, (w, h) in enumerate(sizes):
            x, y = (g.ravel() for g in np.meshgrid(np.arange(w / 2 + 10, width - w / 2 - 9, 10), np.arange(h / 2 + 10, height - h / 2 - 9, 10)))
            best = int(np.argmin(_card_cost(i, x, y, sizes, anchors, spots, total, keep)))
            spots[i] = (float(x[best]), float(y[best]))
    return spots


def _busy(page, site):
    """Where a card would hide something: pavement counts, runways and buildings count more."""
    k = page.scale / 5
    mask = Canvas(page.u0, page.v1, k, (181, math.ceil(page.map_h / 5) + 1), (0, 0, 0))
    for kind, _, rings in site.pavement:
        if kind != 'grass':
            mask.draw.polygon(mask.px(rings[0]), fill=(60 if kind in ('road', 'other') else 130,) * 3) if len(rings[0]) > 2 else None
    for r in site.runways:
        ring = _runway_outline(r)
        mask.draw.polygon(mask.px(ring), fill=(255,) * 3)
        mask.line([*ring, ring[0]], (255,) * 3, 0)
    for u0, v0, u1, v1 in site.model_boxes().values():
        mask.draw.polygon(mask.px([(u0, v0), (u1, v0), (u1, v1), (u0, v1)]), fill=(200,) * 3)
    return np.asarray(mask.image)[..., 0] / 255


def _draw_dots(canvas, page, site, k):
    """Airfield lights and lamps, never smaller than can be seen."""
    d = canvas.draw
    for a in site.plan['attached']:
        if a['model'] in site.places:
            (x, y), = canvas.px([site.frame.turn(*site.turned(a['model'], *a['at'][:2]))])
            r = max(.9 * canvas.scale, .45 * k)
            d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 214, 90), outline=INK)
    for p in site.plan['poles']:
        (x, y), = canvas.px([site.frame.uv(p['lat'], p['lon'])])
        r = max(1.1 * canvas.scale, .6 * k)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 226, 130), outline=INK)
    for u, v, color in site.lights:
        (x, y), = canvas.px([(u, v)])
        r = max(1.3 * canvas.scale, .6 * k)
        d.ellipse((x - r, y - r, x + r, y + r), fill=LIGHTS[color], outline=INK, width=max(1, round(r * .3)))


def _draw_names(pen, page, site):
    """Taxiway letters, and name and size of each runway along it."""
    placed = []
    named = [(n, r[0]) for k, n, r in site.pavement if k == 'taxiway' and 0 < len(n) <= 3]
    named = sorted(named, key=lambda x: -np.hypot(*np.ptp(x[1], 0))) or [(n, p) for k, n, p in site.lines if k in ('center', 'taxi') and 0 < len(n) <= 3]
    for name, ring in named:
        if len(ring) < 2:
            continue
        shape = shapely.Polygon(ring).buffer(0) if len(ring) > 3 else None
        c = shape.representative_point() if shape and not shape.is_empty else shapely.Point(ring[len(ring) // 2])
        x, y = page.pt((c.x, c.y))
        if all(math.hypot(x - a, y - b) > (150 if n == name else 20) for n, a, b in placed):
            placed.append((name, x, y))
            pen.chip(x, y, name, 8.5, INK, (250, 205, 60), (250, 205, 60))
    for r in site.runways:
        a, b = np.array(page.pt(r['a'])), np.array(page.pt(r['b']))
        angle = math.degrees(math.atan2(a[1] - b[1], b[0] - a[0]))
        angle = (angle + 90) % 180 - 90 if abs((angle + 90) % 180) > 1 else 90
        across, size = np.array([-(b - a)[1], (b - a)[0]]) / max(np.hypot(*(b - a)), 1), r['width'] * page.scale
        text = f"{r['name']}   {np.hypot(*(r['b'] - r['a'])):,.0f} x {r['width']:,.0f} m"
        inside = size > 9 and not _soft(r['surface'])
        at = a + (b - a) * .6 + (0 if inside else across * (size / 2 + 10))
        pen.chip(*at, text, min(size * .62, 11) if inside else 8.5, FILLS['runway'] if inside else CREAM, WHITE if inside else TEXT, None if inside else INK, angle)


def _draw_card(pen, x, y, w, h, area, step, begun):
    pen.box(x - w / 2 + 2, y - h / 2 + 2.5, x + w / 2 + 2, y + h / 2 + 2.5, INK, radius=6)
    pen.box(x - w / 2, y - h / 2, x + w / 2, y + h / 2, STEP_FILLS[step], INK, 1.5, 6)
    name, size = pen.fit(area.get('name') or area['id'], 15.5, w - 16)
    pen.text(x, y - h / 2 + 14, name, size, anchor='mm')
    pen.text(x, y - h / 2 + 30, STEP_WORDS[step], 11, SOFT, 'mm')
    pips(pen, x - 62, y + h / 2 - 18, step, begun, 29, 2.7, 10)


def _draw_cards(pen, page, site, state):
    areas = areas_of(state)
    sizes = [(min(190, max(138, pen.width(' '.join(str(a.get('name') or a['id']).split()), 15.5) + 20)), 62) for a in areas]
    anchors = [page.pt((a['u'], a['v'])) for a in areas]
    spots = place_cards(sizes, anchors, _busy(page, site), 900, page.map_h, [(0, page.map_h - 46, 210, page.map_h)])
    for a, at, p in zip(areas, spots, anchors):
        pen.line([at, p], INK, 1.5)
        pen.disc(*p, 3.6, STEP_FILLS[area_progress(a, state)[0]], INK, 1.3)
    for a, at, size in zip(areas, spots, sizes):
        _draw_card(pen, *at, *size, a, *area_progress(a, state))


def _draw_scale(pen, page):
    length = max((m for m in (20, 50, 100, 200, 500, 1000, 2000) if m * page.scale <= 150), default=10)
    y, w = page.map_h - 17, length * page.scale
    pen.box(10, y - 17, max(w + 34, 60), y + 9, CREAM, INK, 1, 5)
    for k in range(2):
        pen.box(22 + w * k / 2, y - 1, 22 + w * (k + 1) / 2, y + 3, INK if k == 0 else CREAM, INK, .7)
    pen.text(22 + w / 2, y - 8, f'{length:,} m', 9.5, anchor='mm')


def _draw_head(pen, site, state):
    pen.box(0, 0, 900, 118, PAPER)
    title, size = pen.fit(site.ws.airport['name'], 46, 740, .45)
    pen.text(28, 46, title, size)
    number = next_sprint(state)
    now = 'All sprints done' if number is None else f'Sprint {number}: {SPRINTS[number]}'
    today = f'{date.today().day} {date.today():%b %Y}'
    pen.text(29, 90, *pen.fit(f"{site.ws.airport['ident']} · {now} · {today}", 22, 730), SOFT)
    turn, x, y, r = math.radians(-site.frame.up), 846, 62, 31             # north, clockwise from the top of the page

    def at(angle, far):
        return x + math.sin(turn + angle) * far, y - math.cos(turn + angle) * far
    pen.disc(x, y, r, CREAM, INK, 1.8)
    pen.draw.polygon([(a * pen.k, b * pen.k) for a, b in (at(0, r * .84), at(2.6, r * .6), at(math.pi, r * .25), at(-2.6, r * .6))], fill=TEAL, outline=INK)
    pen.text(*at(0, r + 11), 'N', 17, anchor='mm')


def _draw_foot(pen, page, site):
    top = page.head + page.map_h
    pen.box(0, top, 900, page.height, PAPER)
    pen.text(28, top + 30, 'By layer', 21)
    columns = [page.layers[:page.rows], page.layers[page.rows:]] if len(page.layers) > page.rows else [page.layers]
    wide = 404 if len(columns) == 2 else 844
    for c, layers in enumerate(columns):
        x = 28 + c * 440
        right = x + wide
        for k, word in enumerate(('Info', 'Rough', 'In sim', 'Done')):
            pen.text(right - 179 + k * 46 + 20.5, top + 37, word, 10.5, SOFT, 'mm')
        for n, (name, step, begun, remark) in enumerate(layers):
            y = top + 62 + n * 30
            text, size = pen.fit(name, 16, right - 190 - x)
            pen.text(x, y, text, size)
            room = right - 196 - x - pen.width(text, size)
            if remark and room > 70:
                pen.text(x + pen.width(text, size) + 9, y + 1, *pen.fit(remark, 11.5, room - 9, .8), SOFT)
            pips(pen, right - 179, y - 8, step, begun, 41, 5, 16)
    pen.text(28, page.height - 50, *pen.fit(counts(site), 14, 844))
    pen.text(28, page.height - 25, *pen.fit('Dashed outlines have no model yet. Drawn from the project files, not for navigation.' if site.houses else
                                            'Drawn from the project files, not for navigation.', 11, 844), SOFT)


def counts(site):
    """What is in the workspace, in one line."""
    lamps = len(site.plan['attached']) + sum(len(p['heads']) for p in site.plan['poles'])
    found = ((len(site.runways), 'runway'), (len({n for k, n, _ in site.pavement if k == 'taxiway' and n}), 'named taxiway'), (len(site.models), 'building model'),
             (len(site.houses), 'building without a model'), (len(site.lights), 'airfield light'), (lamps, 'lamp'))
    words = [f'{n:,} {w}' if n == 1 else f'{n:,} {"buildings without a model" if "without" in w else w + "s"}' for n, w in found if n]
    return ', '.join(words) or 'Nothing in the layout yet'


def draw_map(ws, width=3600, font=None, sharp=2):
    """The planning map as a picture. Drawn larger by `sharp` and made smaller at the end, which gives clean edges."""
    site, state, fonts = Site(ws), load_progress(ws), Fonts(font)
    page, k = Page(site, state), width * sharp / 900
    canvas = Canvas(page.u0, page.v1, page.scale * k, (round(900 * k), round(page.map_h * k)))
    draw_ground(canvas, site, fonts, ink=max(1.3, .9 / page.scale))
    draw_buildings(canvas, site)
    _draw_dots(canvas, page, site, k)
    pen = Pen(canvas.image, k, fonts)
    _draw_names(pen, page, site)
    _draw_scale(pen, page)
    _draw_cards(pen, page, site, state)
    sheet = Image.new('RGB', (canvas.image.width, round(page.height * k)), PAPER)
    sheet.paste(canvas.image, (0, round(page.head * k)))
    del canvas, pen
    pen = Pen(sheet, k, fonts)
    _draw_head(pen, site, state)
    _draw_foot(pen, page, site)
    for y in (page.head, page.head + page.map_h):
        pen.line([(0, y), (900, y)], INK, 2)
    return sheet.resize((width, round(page.height * width / 900)), Image.Resampling.LANCZOS)


def add_font(p):
    p.add_argument('--font', metavar='FILE', help='font for all text; letters it does not have come from another one')


def add_map(p):
    add_font(p)
    p.add_argument('--width', type=int, default=3600, metavar='PIXELS', help='width of the full picture (default 3600); a second one is 900 wide')


def run_map(args):
    ws = Workspace(args.ws)
    if not 900 <= args.width <= 7200:
        raise WorkspaceError('--width must be 900 to 7200')
    picture = draw_map(ws, args.width, args.font)
    full, small = ws.out('map.png'), ws.out('map-small.png')
    picture.save(full)
    picture.resize((900, round(picture.height * 900 / picture.width)), Image.Resampling.LANCZOS).save(small)
    print(f'wrote {full} ({picture.width} x {picture.height}) and {small.name}')


# ---------------------------------------------------------------- the scene: everything Blender needs, worked out here

def _grow_box(box, by):
    return box[0] - by, box[1] - by, box[2] + by, box[3] + by


def area_box(site, name):
    """The buildings of an area: those of the group with its id, otherwise those near its place."""
    areas = {a['id']: a for a in load_progress(site.ws)['areas']}
    boxes = site.model_boxes()
    groups = {k.split('/')[0] for k in boxes}
    if name not in areas and name not in groups:
        raise WorkspaceError(f'there is no area or building group "{name}". There are: {", ".join(sorted({*areas, *groups})) or "none"}')
    mine = [b for k, b in boxes.items() if k.split('/')[0] == name]
    if not mine:
        u, v = float(areas[name].get('u') or 0), float(areas[name].get('v') or 0)
        mine = [b for b in boxes.values() if math.hypot((b[0] + b[2]) / 2 - u, (b[1] + b[3]) / 2 - v) < 200] or [(u - 80, v - 80, u + 80, v + 80)]
    low, high = np.min(mine, 0), np.max(mine, 0)
    return float(low[0]), float(low[1]), float(high[2]), float(high[3])


def ground_mesh(box, step, height, hole=None):
    """Points (u, v, z), faces and picture coordinates of a grid over a box. Cells inside the hole are left out, for a sharper piece to lie there."""
    def cuts(a, b, more):
        return np.unique(np.round(np.r_[np.linspace(a, b, max(2, int((b - a) / step) + 1)), [m for m in more if a < m < b]], 3))
    us, vs = cuts(box[0], box[2], hole[::2] if hole else ()), cuts(box[1], box[3], hole[1::2] if hole else ())
    u, v = np.meshgrid(us, vs)
    k = np.arange(u.size).reshape(u.shape)
    faces = np.stack([k[:-1, :-1], k[:-1, 1:], k[1:, 1:], k[1:, :-1]], -1)
    if hole:
        cu, cv = np.meshgrid((us[1:] + us[:-1]) / 2, (vs[1:] + vs[:-1]) / 2)
        faces = faces[~((cu > hole[0]) & (cu < hole[2]) & (cv > hole[1]) & (cv < hole[3]))]
    points = np.c_[u.ravel(), v.ravel(), np.ravel(height(u, v))]
    return points, faces.reshape(-1, 4), np.c_[(u.ravel() - box[0]) / (box[2] - box[0]), (v.ravel() - box[1]) / (box[3] - box[1])]


def cut_sides(box, step, height):
    """The cut edge of the block of ground: triangles in u, v, z and linear colors, in layers of soil. Also the height of its underside."""
    us, vs = (np.linspace(a, b, max(2, int((b - a) / step) + 1)) for a, b in ((box[0], box[2]), (box[1], box[3])))
    runs = [np.c_[us, np.full(len(us), box[1])], np.c_[np.full(len(vs), box[2]), vs], np.c_[us[::-1], np.full(len(us), box[3])], np.c_[np.full(len(vs), box[0]), vs[::-1]]]
    edge = np.concatenate(runs)
    z = np.ravel(height(edge[:, 0], edge[:, 1]))
    thick = max(box[2] - box[0], box[3] - box[1]) * .022
    base, triangles, colors = float(z.min() - thick), [], []
    layers = ((0, .12, (140, 166, 108)), (.12, .45, (150, 116, 84)), (.45, .75, (176, 140, 100)), (.75, 1., (160, 126, 92)))
    for start, stop, color in layers:
        for run in runs:
            top = np.ravel(height(run[:, 0], run[:, 1]))
            a, b = (np.c_[run, top + (base - top) * t] for t in (start, stop))
            quads = np.stack([a[:-1], b[:-1], b[1:], a[:-1], b[1:], a[1:]], 1).reshape(-1, 3, 3)
            triangles.append(quads)
            colors.append(np.tile((np.array(color) / 255) ** 2.2, (len(quads), 1)))
    return np.concatenate(triangles), np.concatenate(colors), base


def fit_camera(points, azimuth, rise, angle, aspect, fill=(.94, .84), shift=0.):
    """Eye and target of a camera that stands at a compass direction from the points and sees all of them. angle is its width of view in radians."""
    a, r = math.radians(azimuth), math.radians(rise)
    back = np.array([math.sin(a) * math.cos(r), math.cos(a) * math.cos(r), math.sin(r)])
    right = np.array([-math.cos(a), math.sin(a), 0.])
    up = np.cross(back, right)
    half = math.tan(angle / 2)
    middle = (points.min(0) + points.max(0)) / 2
    far = np.linalg.norm(np.ptp(points, 0)) / half
    for _ in range(80):
        rel = points - (middle + back * far)
        depth = np.maximum(-(rel @ back), 1e-3)
        x, y = (rel @ right) / depth / half, (rel @ up) / depth / (half / aspect)
        middle = middle + right * (x.max() + x.min()) / 2 * far * half * .7 + up * ((y.max() + y.min()) / 2 + shift) * far * half / aspect * .7
        far *= max(np.ptp(x) / 2 / fill[0], np.ptp(y) / 2 / fill[1]) ** .8
    return middle + back * far, middle, right


def _height_share(points, eye, target, angle, aspect):
    """How much of the height of the picture the points take."""
    back = (eye - target) / np.linalg.norm(eye - target)
    right = np.array([-back[1], back[0], 0.]) / np.hypot(*back[:2])
    rel = points - eye
    return float(np.ptp(rel @ np.cross(back, right) / -(rel @ back))) / 2 / (math.tan(angle / 2) / aspect)


class SceneJob:
    """Turns a site into the job file and the arrays for tools/blender/scene.py. There x is east, y north and z up."""

    def __init__(self, site, folder, size, fonts, area=None, azimuth=None, engine='auto'):
        self.site, self.folder, self.size, self.fonts, self.arrays = site, folder, size, fonts, {}
        self.rise, self.azimuth, self.area = self._ground_offset(), azimuth, area
        whole = site.box()
        self.whole = _grow_box(whole, max(120., .06 * max(whole[2] - whole[0], whole[3] - whole[1])))
        self.focus = area_box(site, area) if area else None
        self.near = _grow_box(self.focus, max(70., .3 * max(self.focus[2] - self.focus[0], self.focus[3] - self.focus[1]))) if area else self.whole
        for b in site.model_boxes().values():                # a building at the edge of the block comes onto it whole
            if area and b[0] < self.near[2] and b[2] > self.near[0] and b[1] < self.near[3] and b[3] > self.near[1]:
                self.near = (min(self.near[0], b[0] - 8), min(self.near[1], b[1] - 8), max(self.near[2], b[2] + 8), max(self.near[3], b[3] + 8))
        self.job = dict(buildings=[], grounds=[], lamps=[], poles=[], airfield=[], views={}, catalog=list(load_catalog(site.ws).values()), engine=engine,
                        grass=[(c / 255) ** 2.2 * .5 for c in GRASS])

    def height(self, u, v):
        return self.site.ground(u, v)

    def _views(self, e, n):
        """By day there is only the cut block, so what stands beside it is for the night."""
        u, v = self.site.frame.turn(e, n)
        return 'day night' if self.near[0] < u < self.near[2] and self.near[1] < v < self.near[3] else 'night'

    def _ground_offset(self):
        """Heights of placements and of the terrain may count from different zeros: the middle difference is the offset between them."""
        s = self.site
        if not s.terrain:
            return None
        pairs = [float(m.grade) - float(s.terrain.at(*s.frame.turn(*s.places[m.key][0]))) for m in s.models if m.grade is not None]
        return float(np.median(pairs)) if pairs else 0.

    def _xyz(self, points):
        """u, v, z to east, north, up."""
        points = np.asarray(points, float)
        return np.stack([*self.site.frame.unturn(points[..., 0], points[..., 1]), points[..., 2]], -1)

    def add_ground(self, views):
        wide = self.whole if not self.area else tuple(f(a, b) for f, a, b in zip((min, min, max, max), self.whole, _grow_box(self.near, 400)))
        pieces = [('near', self.near, None, 'day night')] + ([('wide', wide, self.near, 'night')] if self.area and 'night' in views else [])
        for name, box, hole, seen in pieces:
            size = max(box[2] - box[0], box[3] - box[1])
            scale = min(12., 8000 / size)
            canvas = Canvas(box[0], box[3], scale, (round((box[2] - box[0]) * scale), round((box[3] - box[1]) * scale)))
            draw_ground(canvas, self.site, self.fonts, ink=1.3 if name == 'wide' or not self.area else .5)
            for ring in self.site.houses:
                canvas.fill([ring], (236, 229, 214))
                canvas.line([*ring, *ring[:2]], (110, 104, 92), .5)
            picture = self.folder / f'{name}.jpg'
            canvas.image.save(picture, quality=92)
            step = max(self.site.terrain.step, size / 300) if self.site.terrain else 1e9
            points, faces, uv = ground_mesh(box, step, self.height, hole)
            self.arrays.update({name + '_points': self._xyz(points), name + '_faces': faces, name + '_uv': uv})
            self.job['grounds'].append(dict(name=name, picture=str(picture), views=seen))
        triangles, colors, base = cut_sides(self.near, max(self.site.terrain.step if self.site.terrain else 1e9, 5), self.height)
        self.arrays.update(side_points=self._xyz(triangles).reshape(-1, 9), side_colors=colors)
        self.base, self.job['far_land'] = base, float(min(self.arrays[n + '_points'][:, 2].min() for n, *_ in pieces) - .6)

    def add_buildings(self):
        lit, far = [str(x) for x in self.site.ws.airport.get('lit_rooms') or []], []
        for k, m in enumerate(self.site.models):
            (e, n), spin = self.site.places[m.key]
            ground = float(self.height(*self.site.frame.turn(e, n)))
            z = ground if self.rise is None or m.grade is None else float(m.grade) - self.rise
            far += [m.key] if abs(z - ground) > 4 else []
            self.arrays[f'building_{k}'] = np.c_[m.tri.reshape(-1, 9), m.color, m.glass].astype(np.float32)
            self.job['buildings'].append(dict(name=m.key, array=f'building_{k}', at=[e, n, z], spin=spin, views=self._views(e, n),
                                              lit=any(m.key == x or m.key.startswith(x.rstrip('/') + '/') for x in lit)))
        if far:
            print('more than 4 m above or below the terrain, check grade_m:', ', '.join(far[:10]))

    def _lamp(self, lamp, at, facing, spin, views):
        """One head. Its directions are true at its own place; spin brings them to the airport's axes."""
        beams = []
        for candela, cone, tilt in [(lamp['candela'], lamp['cone'], lamp['tilt']), *lamp.get('more', [])]:
            level, t = toward(lamp['heading'] + spin), math.radians(tilt)
            beams.append([candela, cone, [level[0] * math.cos(t), level[1] * math.cos(t), -math.sin(t)]])
        self.job['lamps'].append(dict(id=lamp['id'], fixture=lamp['fixture'], kelvin=lamp['kelvin'], tilt=lamp['tilt'], at=[float(x) for x in at], facing=(facing + spin) % 360, beams=beams,
                                     views=views))

    def add_lamps(self):
        floor = {b['name']: b for b in self.job['buildings']}
        shapes = {k['id']: k['shape'] for k in self.job['catalog']}
        lost = 0
        for a in self.site.plan['attached']:
            if a['model'] not in floor or a['fixture'] not in shapes:
                lost += 1
                continue
            house = floor[a['model']]
            e, n = self.site.turned(a['model'], *a['at'][:2])
            facing = math.degrees(math.atan2(*a['out'])) if a.get('out') else a['heading']
            self._lamp(a, (e, n, house['at'][2] + a['at'][2]), facing, house['spin'], house['views'])
            if a['mount'] == 'deck':
                self.job['poles'].append(dict(at=[e, n, house['at'][2]], low=a['base'], high=a['at'][2], foot=False, views=house['views']))
        for p in self.site.plan['poles']:
            e, n = self.site.frame.en(p['lat'], p['lon'])
            e2, n2 = self.site.frame.en(*Frame(p['lat'], p['lon']).latlon(0, 100))
            z, spin = float(self.height(*self.site.frame.turn(e, n))), math.degrees(math.atan2(e2 - e, n2 - n))
            low = shapes.get(p['heads'][0]['fixture']) == 'bollard'
            for head in p['heads']:
                if head['fixture'] in shapes:
                    self._lamp(head, (e, n, z + (0 if low else head.get('height', p['height']))), head['heading'], spin, self._views(e, n))
            if not low:
                self.job['poles'].append(dict(at=[e, n, z], low=0., high=p['height'], foot=True, views=self._views(e, n)))
        if lost:
            print(f'{lost} lamps of plan.json have no building or fixture any more; run lamps-plan again')

    def add_airfield(self):
        for color in LIGHTS:
            found = np.array([(u, v) for u, v, c in self.site.lights if c == color]).reshape(-1, 2)
            if len(found):
                z = np.ravel(self.height(found[:, 0], found[:, 1])) + .35
                places = self._xyz(np.c_[found, z])
                inside = np.array([self._views(*p[:2]) != 'night' for p in places])
                for views, mine in (('day night', places[inside]), ('night', places[~inside])):
                    if len(mine):
                        name = f'airfield {color} {views}'
                        self.arrays[name] = mine
                        self.job['airfield'].append(dict(array=name, color=color, views=views))

    def default_azimuth(self, view):
        """An area is seen from where most of its lamps shine, else from the pavement. The whole airport is seen with its long side across the picture."""
        s = self.site
        if not self.area:
            up = s.frame.up
            tall = self.near[3] - self.near[1] > self.near[2] - self.near[0]
            return up + (75 if tall else 165) - (30 if view == 'night' else 0)
        mine = [a for a in s.plan['attached'] if a.get('out') and self._inside(s.frame.turn(*s.turned(a['model'], *a['at'][:2])))] if s.plan['attached'] else []
        total = np.sum([np.array(a['out']) * math.sqrt(max(a['candela'], 1)) for a in mine], 0) if mine else np.zeros(2)
        if np.hypot(*total) < .15 * sum(math.sqrt(max(a['candela'], 1)) for a in mine) or not mine:
            total = np.array(s.frame.unturn(*self._to_pavement()))
        return math.degrees(math.atan2(*total)) + 28

    def _to_pavement(self):
        """From the middle of the area to the nearest apron, or else the nearest runway."""
        middle = shapely.Point((self.focus[0] + self.focus[2]) / 2, (self.focus[1] + self.focus[3]) / 2)
        for shapes in ([shapely.Polygon(r[0]).buffer(0) for k, _, r in self.site.pavement if k == 'apron' and len(r[0]) > 3],
                       [shapely.LineString([r['a'], r['b']]) for r in self.site.runways]):
            away = [s for s in shapes if s.distance(middle) > 1]
            if away:
                a, b = shapely.shortest_line(middle, min(away, key=middle.distance)).coords
                return np.subtract(b, a)
        return np.array([1., 0.])

    def _inside(self, p):
        return self.focus[0] - 5 < p[0] < self.focus[2] + 5 and self.focus[1] - 5 < p[1] < self.focus[3] + 5

    def _top(self):
        return max([b['at'][2] + float(m.high[2]) for b, m in zip(self.job['buildings'], self.site.models) if self.area is None or self._inside_model(m)], default=6.)

    def _inside_model(self, m):
        return self._inside(self.site.frame.turn(*self.site.places[m.key][0]))

    def add_view(self, view):
        azimuth = self.azimuth if self.azimuth is not None else self.default_azimuth(view)
        aspect, top = self.size[0] / self.size[1], self._top()
        if view == 'day':
            box, low, angle = self.near, self.base, .42
            corners = self._corners(box, low, top)
            for rise in (30, 35, 40, 45, 50):                # a long thin block is looked at from higher up, so that it fills the picture
                eye, target, right = fit_camera(corners, azimuth, rise, angle, aspect, (.93, .80), .09)
                if _height_share(corners, eye, target, angle, aspect) > .62:
                    break
            toward_eye = (eye - target) * (1, 1, 0)
            sun = right * SUN[0] + toward_eye / np.linalg.norm(toward_eye) * SUN[1] + np.array([0, 0, SUN[2]])
            more = dict(layers=str(self.folder / 'day.npz'), size=[self.size[0] * 2, self.size[1] * 2], sun=(sun / np.linalg.norm(sun)).tolist())
        else:
            box = self.focus or self._busiest()
            angle = .85
            eye, target, _ = fit_camera(self._corners(_grow_box(box, 12), 0., top), azimuth, 15 if self.area else 11, angle, aspect, (.92, .62), -.04)
            more = dict(picture=str(self.folder / 'night-raw.png'), size=list(self.size))
        self.job['views'][view] = dict(eye=eye.tolist(), target=target.tolist(), angle=angle, **more)
        pixel = float(np.linalg.norm(eye - target)) * 2 * math.tan(angle / 2) / self.size[0]
        self.job['light_size'] = max(self.job.get('light_size', 0), float(np.clip(pixel * .6, .2, 2.5)))

    def _busiest(self, reach=450.):
        """The night is where the buildings are: the box of those around the one with the most neighbors."""
        boxes = np.array(list(self.site.model_boxes().values()))
        if not len(boxes):
            return self.site.box()
        middle = (boxes[:, :2] + boxes[:, 2:]) / 2
        near = np.linalg.norm(middle[:, None] - middle[None], axis=2) < reach
        mine = boxes[near[near.sum(1).argmax()]]
        return (*mine[:, :2].min(0), *mine[:, 2:].max(0))

    def _corners(self, box, low, top):
        return self._xyz([(u, v, z) for u in (box[0], box[2]) for v in (box[1], box[3]) for z in (low, top)])

    def write(self, views, save=None):
        self.add_ground(views)
        self.add_buildings()
        self.add_lamps()
        self.add_airfield()
        for view in views:
            self.add_view(view)
        self.job.update(arrays=str(self.folder / 'scene.npz'), save=str(save) if save else None)
        np.savez(self.job['arrays'], **self.arrays)
        write_json(self.folder / 'job.json', self.job)
        return self.folder / 'job.json'


def finish_day(layers, sun, size, title, line, target, fonts, fine):
    """Draw the cartoon from the layers, with the name in the corner."""
    from blender import ink
    with np.load(layers) as found:
        picture = Image.fromarray(ink.draw({k: found[k] for k in found.files}, np.array(sun), size[0], fine)).resize(size, Image.Resampling.LANCZOS)
    pen = Pen(picture, size[0] / 900, fonts)
    text, big = pen.fit(title, 38, 620, .5)
    pen.text(32, 36, text, big)
    pen.text(33, 36 + big * .5 + 17, *pen.fit(line, 15, 600), SOFT)
    picture.save(target)


def finish_night(raw, target):
    """A little glow around bright lamps, as a camera sees it. The fast renderer of Blender has none of its own."""
    with Image.open(raw) as opened:
        image = opened.convert('RGB')
    bright = image.point(lambda x: max(0, x - 205) * 5)
    for radius, strength in ((.0022, .55), (.009, .30)):
        glow = bright.filter(ImageFilter.GaussianBlur(image.width * radius)).point(lambda x, s=strength: round(x * s))
        image = ImageChops.screen(image, glow)
    image.save(target)


def add_scene(p):
    from blender.launch import add_option
    p.add_argument('--view', choices=('day', 'night', 'both'), default='both')
    p.add_argument('--area', metavar='ID', help='one area or building group (default: the whole airport)')
    p.add_argument('--from', dest='azimuth', type=float, metavar='AZIMUTH', help='true direction in which the camera stands, 180 is south (default: the best side)')
    p.add_argument('--size', default='1920x1080', metavar='WxH', help='default 1920x1080')
    p.add_argument('--save', metavar='FILE.blend', help='also save the scene, to open and edit it')
    p.add_argument('--engine', choices=('auto', 'cycles'), default='auto', help='night: cycles works without a graphics card, but is slow')
    add_option(p)
    add_font(p)


def _size(text):
    try:
        w, h = (int(x) for x in text.lower().split('x'))
    except ValueError:
        raise WorkspaceError(f'--size {text}: write it as 1920x1080') from None
    if not (64 <= w <= 7680 and 64 <= h <= 7680):
        raise WorkspaceError('--size must be between 64 and 7680 pixels')
    return w, h


def _run_blender(args, job, folder):
    """One run, and a second one without the graphics card if the first one broke."""
    from blender.launch import run
    try:
        return run('scene.py', [job], args.blender, log=folder / 'blender.log')
    except WorkspaceError:
        if args.engine == 'cycles' or 'night' not in read_json(job)['views']:
            raise
        print('the fast renderer did not work, trying Cycles on the processor; this takes longer')
        write_json(job, dict(read_json(job), engine='cycles'))
        return run('scene.py', [job], args.blender, log=folder / 'blender.log')


def run_scene(args):
    from blender.launch import find_blender
    ws, size, fonts = Workspace(args.ws), _size(args.size), Fonts(args.font)
    args.blender = find_blender(args.blender)                # before the long work
    save = Path(args.save).resolve() if args.save else None
    if save and save.suffix != '.blend':
        raise WorkspaceError('--save needs a name that ends in .blend')
    if save:
        save.parent.mkdir(parents=True, exist_ok=True)
    views, folder = ['day', 'night'] if args.view == 'both' else [args.view], ws.out('scene/job.json').parent
    job = SceneJob(Site(ws), folder, size, fonts, args.area, args.azimuth, args.engine)
    said = _run_blender(args, job.write(views, save), folder)
    if 'night' in views and not any('EEVEE' in s for s in said):
        print('night was rendered with Cycles on the processor, because EEVEE is not available here' if args.engine == 'auto' else 'night was rendered with Cycles')
    name = f'scene-{args.area}' if args.area else 'scene'
    if 'day' in views:
        area = next((a.get('name') for a in load_progress(ws)['areas'] if a['id'] == args.area), args.area)
        line = f'{ws.airport["ident"]} · {date.today().day} {date.today():%b %Y}'
        finish_day(job.job['views']['day']['layers'], job.job['views']['day']['sun'], size, area or ws.airport['name'], f'{ws.airport["name"]} · {line}' if area else line,
                   ws.out(name + '-day.png'), fonts, fine=not area)
        Path(job.job['views']['day']['layers']).unlink()     # some hundred MB
        print('wrote', ws.out(name + '-day.png'))
    if 'night' in views:
        finish_night(job.job['views']['night']['picture'], ws.out(name + '-night.png'))
        print('wrote', ws.out(name + '-night.png'))
    if save:
        print('saved', save)


# ---------------------------------------------------------------- the fixture sheet

def label_sheet(raw, grid, catalog, target, font=None):
    """Put number, name and light of each fixture under its picture."""
    fonts, cell, row = Fonts(font), grid['cell'], grid['row']
    with Image.open(raw) as opened:
        body = opened.convert('RGBA')
    sheet = Image.new('RGB', (body.width + 40, body.height + 130), (214, 209, 198))
    sheet.paste(body, (20, 100), body)
    pen = Pen(sheet, 1, fonts)
    pen.text(34, 44, 'Lamp catalog', 40)
    eras = Counter(k.get('era') or 'any' for k in catalog.values())
    pen.text(36, 82, f'{len(catalog)} fixtures, each drawn to fill its field. {eras["old"]} are older types. Size in cm, light in lumens.', 18, SOFT)
    for n, kind in enumerate(catalog.values()):
        x, y = 20 + n % grid['across'] * cell, 100 + n // grid['across'] * row
        pen.draw.line((x + 10, y + row - 1, x + cell - 10, y + row - 1), fill=(190, 184, 170))
        size = ' x '.join(f'{float(kind[k]) * 100:.0f}' for k in ('width_m', 'depth_m', 'height_m'))
        color = 'red' if kind['kelvin'] == 'red' else f'{float(kind["kelvin"]):.0f} K'
        light = '' if kind['kelvin'] == 'red' else f'{float(kind["lumens"]):,.0f} lm  '
        pen.text(x + 14, y + row - 58, kind['id'], 17, TEAL)
        pen.text(x + cell - 14, y + row - 58, f'{light}{color}', 13, SOFT, 'rm')
        pen.text(x + 14, y + row - 37, *pen.fit(kind['name'], 15, cell - 28, .7), INK)
        pen.text(x + 14, y + row - 18, f'{size} cm   {grid["triangles"][kind["id"]]} triangles', 12, SOFT)
    sheet.save(target)


COMMANDS = {
    'map': ('draw the planning map: areas, layers and progress', add_map, run_map),
    'scene': ('render the airport or one area in Blender, by day and by night', add_scene, run_scene),
}
