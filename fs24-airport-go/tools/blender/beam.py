"""Color, brightness and edge of a beam. Plain arithmetic, used inside Blender and by the tests."""
import math

# Linear Rec. 709 colors by kelvin.
COLORS = {2100: (1, .36, .05), 3000: (1, .62, .32), 3500: (1, .70, .43), 4000: (1, .78, .55), 5000: (1, .89, .79), 5700: (1, .95, .91)}
RED = (1, .02, .01)


def watts(candela, color):
    """Power of a Blender spot for a brightness. Blender wants watts of a light that shines all around, and multiplies them by the color; a warm color
    would take away half of the light, so its luminance is divided out."""
    return candela * 4 * math.pi / 683 / (.2126 * color[0] + .7152 * color[1] + .0722 * color[2])


def soft_spot(cone):
    """(angle in degrees, blend) of a Blender spot for a lamp with this cone.

    Real floods fade out; their cone is the angle at which half of the middle brightness is left. Blender fades from the middle to its own edge along a
    smooth step of the cosine, so the spot is made wider, until half is left at the cone. The middle keeps its candela and the sum its lumens.
    """
    middle = max(0., math.cos(math.radians(min(cone, 180) / 2)))
    edge = max(0., 2 * middle - 1)                           # a spot cannot be wider than 180 degrees
    return 2 * math.degrees(math.acos(edge)), max(.15, min(1., 2 * (1 - middle) / (1 - edge) if edge else 2 * middle))


def share_at(cone, angle):
    """Brightness at an angle from the middle, as a share of the middle, by the formula of Blender."""
    wide, blend = soft_spot(cone)
    edge = math.cos(math.radians(wide / 2))
    t = min(1., max(0., (math.cos(math.radians(angle)) - edge) / ((1 - edge) * blend)))
    return t * t * (3 - 2 * t)
