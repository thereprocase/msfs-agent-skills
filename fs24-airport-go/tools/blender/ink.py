"""The cartoon look: flat colors in three bands of light, dark outlines and folds. Plain numpy, runs outside Blender on the layers that scene.py renders."""
import numpy as np

INK, PAPER = np.array((29, 27, 24.)), np.array((243, 239, 230.))
BUILDING, GROUND, SMALL, SIDE, GLOWING, TREE = range(6)    # GLOWING has no outline, SMALL and TREE a soft one. Kinds; an object's number is its count * 8 + kind, 0 is empty


def grow(mask, steps):
    for k in range(steps):
        m = mask.copy()
        for axis in (0, 1):
            a, b = [slice(None)] * 2, [slice(None)] * 2
            a[axis], b[axis] = slice(1, None), slice(None, -1)
            m[tuple(a)] |= mask[tuple(b)]
            m[tuple(b)] |= mask[tuple(a)]
        if k % 2:                                            # every second step also corners, so that it grows nearly round
            m[1:, 1:] |= mask[:-1, :-1]
            m[:-1, :-1] |= mask[1:, 1:]
            m[1:, :-1] |= mask[:-1, 1:]
            m[:-1, 1:] |= mask[1:, :-1]
        mask = m
    return mask


def mean_around(values, size):
    """Mean over a square window, the same size as the input."""
    r = size // 2
    s = np.pad(values.astype(np.float64), ((r + 1, r), (r + 1, r)), mode='edge').cumsum(0).cumsum(1)
    n = 2 * r + 1
    return (s[n:, n:] - s[:-n, n:] - s[n:, :-n] + s[:-n, :-n]) / n ** 2


def srgb(linear):
    return np.where(linear <= .0031308, linear * 12.92, 1.055 * np.maximum(linear, 1e-9) ** (1 / 2.4) - .055)


def light(layers, sun):
    """Brightness of each pixel in bands."""
    kind, normal = layers['kind'], layers['normal']
    facing = normal @ sun
    band = np.where(facing > .62, 1., np.where(facing > .18, .87, .73))
    slope = facing - sun[2]
    ground = np.where(slope > .055, 1.035, np.where(slope < -.16, .8, np.where(slope < -.055, .9, 1.)))
    band = np.where(kind == GROUND, ground, band)
    shadow = (facing > .02) & (layers['shade'] < .35 * facing) & (kind != SIDE)
    band = np.where(kind == GLOWING, 1.1, band)
    return np.where(shadow & (kind != GLOWING), np.minimum(band * .76, .73), band)


def _edges(layers):
    """Outlines between things, soft outlines of small things, and folds inside one building."""
    number, kind, depth, normal = (layers[k] for k in ('number', 'kind', 'depth', 'normal'))
    tint = np.round(layers['color'].sum(-1) * 24)
    bold, soft, fold = (np.zeros(number.shape, bool) for _ in range(3))
    for axis in (0, 1):
        a, b = [slice(None)] * 2, [slice(None)] * 2
        a[axis], b[axis] = slice(1, None), slice(None, -1)
        a, b = tuple(a), tuple(b)
        other, small = number[a] != number[b], np.isin(kind[a], (SMALL, TREE)) | np.isin(kind[b], (SMALL, TREE))
        other &= (kind[a] != GLOWING) & (kind[b] != GLOWING)
        near = np.minimum(depth[a], depth[b])
        jump = np.abs(depth[a] - depth[b]) > near * .0035 + .5
        house = (kind[a] == BUILDING) & (kind[b] == BUILDING) & ~other
        bold[a] |= (other & ~small) | (house & jump)
        soft[a] |= other & small
        bend = (normal[a] * normal[b]).sum(-1) < .985
        fold[a] |= house & (bend | (tint[a] != tint[b]))
    return bold, soft, fold


def draw(layers, sun, width, fine=False):
    """RGB picture, 0 to 255, at the size of the layers. `width` is the width of the finished picture, for the weight of the lines; `fine` is for a far
    view, where full lines would bury the small buildings."""
    color, kind, empty = srgb(np.clip(layers['color'], 0, 1)), layers['kind'], layers['number'] == 0
    empty &= mean_around(empty, 5) > .3                      # single rays slip through between the ground and its cut side
    color = np.where((kind == BUILDING)[..., None], color * .88 + .12, color)
    image = np.minimum(color * light(layers, sun)[..., None] * 255, 255)
    image[empty] = PAPER
    bold, soft, fold = _edges(layers)
    window = max(5, round(width / 65) | 1)
    wall = mean_around(kind == BUILDING, window)
    crowded = mean_around(fold, window) / np.maximum(wall, .25) > .27      # far buildings would turn black with every fold drawn
    fold &= ~crowded & ~empty
    weight = width / 1300
    bold = grow(bold, max(0 if fine else 1, round(weight) - 1))
    rim = grow(empty, max(3, round(weight * 3))) & ~empty
    thin = .25 if fine else .45                              # far trees would turn into dark dots
    image[soft] = image[soft] * (1 - thin) + INK * thin
    image[fold] = image[fold] * .45 + INK * .55
    image[(bold & ~empty) | rim] = INK
    return image.astype(np.uint8)
