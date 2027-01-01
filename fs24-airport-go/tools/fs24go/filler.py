"""Plain things that fill the day scene: low blocks for buildings without a model, and trees.

The blocks stand on real outlines, but their heights are guesses. The trees are invented, and the picture says so. Both are the same in every run.
"""
import math

import numpy as np
import shapely

from .ground import runway_outline

BLOCK, SOIL = (236, 229, 214), (112, 88, 66)
GREENS = ((136, 166, 120), (150, 178, 126), (122, 154, 112), (163, 190, 138))
STRIP = 150.                                                 # no trees this close to the middle of a runway; less beside small ones
TREES = 2600
GROUPS = 6                                                   # neighbors are in different objects, so that each gets its own outline


def _linear(color):
    return (np.array(color) / 255.) ** 2.2


def _flat(shape):
    """Triangles that cover a polygon."""
    if hasattr(shapely, 'constrained_delaunay_triangles'):
        found = shapely.get_parts(shapely.constrained_delaunay_triangles(shape))
    else:                                                    # shapely before 2.1: good enough for the roofs of plain blocks
        found = [t for t in shapely.get_parts(shapely.delaunay_triangles(shape)) if shape.contains(t.representative_point())]
    return np.array([np.array(t.exterior.coords)[:3] for t in found]).reshape(-1, 3, 2)


def block_height(area):
    """A guess from the size: 3 m for a hut, 11 m for a large hall."""
    return float(np.clip(2.6 + .09 * math.sqrt(area), 3., 11.))


def blocks(houses, box, height):
    """Triangles in u, v, z and their colors for the outlines that lie inside a box."""
    triangles = [np.empty((0, 3, 3))]
    for ring in houses:
        shape = shapely.Polygon(ring).buffer(0)
        if shape.geom_type != 'Polygon' or shape.area < 12 or not shapely.box(*box).contains(shape):
            continue
        ring = np.array(shape.exterior.coords)
        z = np.ravel(height(ring[:, 0], ring[:, 1]))
        low, top = float(z.min()) - .5, float(z.max()) + block_height(shape.area)
        roof = _flat(shapely.Polygon(ring))
        triangles.append(np.concatenate([roof, np.full((*roof.shape[:2], 1), top)], 2))
        a, b = np.c_[ring, np.full(len(ring), low)], np.c_[ring, np.full(len(ring), top)]
        triangles.append(np.stack([a[:-1], a[1:], b[1:], a[:-1], b[1:], b[:-1]], 1).reshape(-1, 3, 3))
    found = np.concatenate(triangles)
    return found, np.tile(_linear(BLOCK), (len(found), 1))


def open_ground(site):
    """Everything that trees keep away from, as one shape."""
    kept = [shapely.Polygon(rings[0]).buffer(0).buffer(18) for kind, _, rings in site.pavement + site.outlines if kind != 'grass' and len(rings[0]) > 3]
    kept += [shapely.Polygon(ring).buffer(0).buffer(7) for ring in site.houses]
    kept += [shapely.box(*b).buffer(12) for b in site.model_boxes()]
    kept += [shapely.Point(u, v).buffer(12) for u, v, _ in site.lights]
    kept += [shapely.Point(site.frame.uv(p['lat'], p['lon'])).buffer(8) for p in site.plan['poles']]
    kept += [shapely.LineString(points).buffer(12) for _, _, points in site.lines if len(points) > 1]
    for r in site.runways:
        d = (r['b'] - r['a']) / max(np.hypot(*(r['b'] - r['a'])), 1e-6)
        wide = STRIP if r['width'] >= 25 else STRIP / 2
        kept += [shapely.LineString([r['a'] - d * 2 * wide, r['b'] + d * 2 * wide]).buffer(wide, cap_style='flat'), shapely.Polygon(runway_outline(r))]
    return shapely.union_all(kept)


def scatter(site, box, count=TREES):
    """Places of trees, u, v and height: in loose groups with clearings between, a few single ones, none on open ground."""
    rng = np.random.default_rng(2024)
    wide, high = box[2] - box[0], box[3] - box[1]
    tries = min(40000, int(wide * high / 90))                # a small area needs no more than one for each 90 square meters
    p = np.array(box[:2]) + 6 + rng.random((tries, 2)) * (np.array([wide, high]) - 12)
    waves = rng.uniform(-math.pi, math.pi, (7, 2)) / 130, rng.uniform(0, 2 * math.pi, 7)
    woods = np.cos(p @ waves[0].T + waves[1]).sum(1) / math.sqrt(3.5)
    p = p[(woods > .75) | (rng.random(tries) < .035)]
    closed = open_ground(site)
    shapely.prepare(closed)
    p = p[~shapely.contains_xy(closed, p[:, 0], p[:, 1])]
    cells = np.floor(p / 7).astype(int)                      # at most one in each 7 m cell, so that crowns do not pile up
    p = p[np.sort(np.unique(cells, axis=0, return_index=True)[1])][:count]
    return np.c_[p, rng.uniform(6, 14, len(p))]


def _crown():
    """A round crown of 20 triangles."""
    g = (1 + math.sqrt(5)) / 2
    points = np.array([(-1, g, 0), (1, g, 0), (-1, -g, 0), (1, -g, 0), (0, -1, g), (0, 1, g), (0, -1, -g), (0, 1, -g), (g, 0, -1), (g, 0, 1), (-g, 0, -1), (-g, 0, 1)])
    faces = np.array([(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
                      (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)])
    return (points / math.hypot(1, g))[faces]


def trees(places, height):
    """Triangles in u, v, z and colors of all trees, in a few groups: a crown of 20 triangles and a trunk of 6."""
    crown, groups = _crown(), [([], []) for _ in range(GROUPS)]
    turn = np.array([(math.cos(a), math.sin(a)) for a in np.radians((0, 120, 240, 360))]) * .3
    ground = np.ravel(height(places[:, 0], places[:, 1])) if len(places) else []
    for n, ((u, v, tall), z) in enumerate(zip(places, ground)):
        triangles, colors = groups[n % GROUPS]
        r, a = .2 * tall + 1.2, n * 2.4
        spin = np.array([[math.cos(a), math.sin(a), 0], [-math.sin(a), math.cos(a), 0], [0, 0, 1]])
        triangles.append(crown @ spin * (r, r, r * 1.2) + (u, v, z + tall - r * 1.2))
        foot = np.c_[turn + (u, v), np.full(4, z - .3)]
        top = foot + (0, 0, tall - r + .3)
        triangles.append(np.stack([foot[:-1], foot[1:], top[1:], foot[:-1], top[1:], top[:-1]], 1).reshape(-1, 3, 3))
        colors += [np.tile(_linear(GREENS[n * 7 % 4]), (20, 1)), np.tile(_linear(SOIL), (6, 1))]
    return [(np.concatenate(t), np.concatenate(c)) for t, c in groups if t]
