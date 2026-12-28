"""The view spec: one JSON object that says which models, which camera, which state and which picture.

The page link, the command line and the Python functions all use this object. `resolve()` takes a
short spec (named camera, missing keys) and returns the full one with numbers only; `validate()`
accepts only a full one. A full spec and the same files give the same picture.

Frame: +x left, +y up, +z ahead, metres. A drawing frame is optional.
"""
import copy
import math

VERSION = 1
INCH = 0.0254
from .settings import CONFIG
FRAME = CONFIG['frame']
if FRAME:
    STA_ZERO_Z = float(FRAME['sta_zero_z'])
    WL_ZERO_Y = float(FRAME['wl_zero_y'])

MODES = ("material", "clay", "zebra", "wire")
LAYOUTS = ("new", "old", "wipe", "pair", "diff")
STATE_KEYS = {k: (0., 1.) for k in CONFIG['states']}
STATE_DEFAULT = {k: v['default'] for k, v in CONFIG['states'].items()}
FULL_KEYS = {"v", "new", "old", "camera", "state", "mode", "layout", "split", "hide", "isolate", "size", "pixel_ratio",
             "light", "background", "texture_edge", "neighbours", "cut"}
MODEL_KEYS = {"dir", "model", "part", "paint", "base"}
PERSPECTIVE_KEYS = {"type", "eye", "target", "up", "vfov", "near", "far"}
ORTHO_KEYS = {"type", "centre", "direction", "up", "mm_per_px", "near", "far"}


class SpecError(ValueError):
    """The spec is wrong. The text names the key."""


def from_station(sta, bl, wl):
    """Drawing inches to the frame of the model, metres."""
    if not FRAME:
        raise SpecError("Set frame in viewer.config.json to use drawing coordinates.")
    return [INCH * bl, WL_ZERO_Y + INCH * wl, STA_ZERO_Z - INCH * sta]


def to_station(point):
    """Frame of the model, metres, to STA, BL, WL in inches."""
    if not FRAME:
        return None
    x, y, z = point
    return [(STA_ZERO_Z - z) / INCH, x / INCH, (y - WL_ZERO_Y) / INCH]


def _unit(v):
    n = math.sqrt(sum(c * c for c in v))
    if n < 1e-12:
        raise SpecError("a direction has no length")
    return [c / n for c in v]


def _up_for(direction):
    return [0.0, 0.0, 1.0] if abs(_unit(direction)[1]) > 0.99 else [0.0, 1.0, 0.0]


def fit_points(points, direction, size, projection="orthographic", vfov=40.0, fill=0.85, inset=(0, 0, 0, 0), up=None):
    """Camera that looks along `direction` and holds all `points` inside the free part of the picture.

    `inset` is top, right, bottom, left in pixels that bars cover; the points fill the share `fill` of what is left,
    and their middle stands in the middle of it. The numbers that come out are a plain camera: use them again for
    OLD, NEW and tomorrow, and the picture does not move.
    """
    if len(points) < 2:
        raise SpecError("a fit needs at least two points")
    if not 0.05 <= fill <= 1:
        raise SpecError("fill must be .05 to 1")
    top, right_in, bottom, left = inset
    free_w, free_h = size[0] - left - right_in, size[1] - top - bottom
    if free_w < 8 or free_h < 8:
        raise SpecError("the inset leaves no room in the picture")
    half_w, half_h = fill * free_w / 2, fill * free_h / 2
    cx, cy = (left - right_in) / 2, (bottom - top) / 2      # middle of the free part, pixels right and up of the middle
    d = _unit(direction)
    up = up or _up_for(d)
    right = _unit(_cross(d, up))
    true_up = _cross(right, d)
    r = [_dot(q, right) for q in points]
    u = [_dot(q, true_up) for q in points]
    f = [_dot(q, d) for q in points]
    deep = max(f) - min(f)
    if projection == "orthographic":
        scale = max((max(r) - min(r)) / (2 * half_w), (max(u) - min(u)) / (2 * half_h), 1e-7)   # metres per pixel
        mid_r, mid_u, mid_f = (max(r) + min(r)) / 2 - cx * scale, (max(u) + min(u)) / 2 - cy * scale, (max(f) + min(f)) / 2
        centre = [mid_r * right[i] + mid_u * true_up[i] + mid_f * d[i] for i in range(3)]
        return {"type": "orthographic", "centre": _round(centre), "direction": _round(d), "up": _round(true_up),
                "mm_per_px": round(scale * 1000, 5), "near": -round(deep / 2 + 5, 3), "far": round(deep / 2 + 5, 3)}
    if projection != "perspective":
        raise SpecError("projection must be perspective or orthographic")
    focal = size[1] / 2 / math.tan(math.radians(vfov) / 2)                                     # pixels

    def room(eye_f):
        """Span of the eye's sideways and upward place from which every point is inside, or None."""
        spans = []
        for values, c, half in ((r, cx, half_w), (u, cy, half_h)):
            low = max(v - (g - eye_f) * (c + half) / focal for v, g in zip(values, f))
            high = min(v - (g - eye_f) * (c - half) / focal for v, g in zip(values, f))
            if low > high:
                return None
            spans.append((low + high) / 2)
        return spans

    near_limit = min(f) - 0.02
    low_f, high_f = near_limit - 1000.0, near_limit
    if room(low_f) is None:
        raise SpecError("the points do not fit a perspective picture from this direction")
    for _ in range(48):
        mid = (low_f + high_f) / 2
        if room(mid) is None:
            high_f = mid
        else:
            low_f = mid
    eye_r, eye_u = room(low_f)
    eye = [eye_r * right[i] + eye_u * true_up[i] + low_f * d[i] for i in range(3)]
    reach = (max(f) + min(f)) / 2 - low_f
    target = [eye[i] + d[i] * reach for i in range(3)]
    return {"type": "perspective", "eye": _round(eye), "target": _round(target), "up": up, "vfov": vfov,
            "near": round(max(0.02, (min(f) - low_f) * 0.5), 3), "far": round(max(f) - low_f + 5, 3)}


def _box_points(box_min, box_max):
    return [[x, y, z] for x in (box_min[0], box_max[0]) for y in (box_min[1], box_max[1]) for z in (box_min[2], box_max[2])]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _round(v):
    return [round(float(c), 5) for c in v]


# Direction the camera LOOKS along, for each named view. "left" shows the left side of the aircraft.
NAMED_DIRECTIONS = {
    "front": (0, 0, -1), "rear": (0, 0, 1), "left": (-1, 0, 0), "right": (1, 0, 0), "top": (0, -1, 0), "bottom": (0, 1, 0),
    "front_left": (-1, -0.45, -1.3), "front_right": (1, -0.45, -1.3), "rear_left": (-1, -0.45, 1.3), "rear_right": (1, -0.45, 1.3),
    "below_front_left": (-1, 0.8, -1.3), "below_rear_right": (1, 0.8, 1.3),
}
def named_camera(name, size, projection="orthographic", points=None, fill=0.85, inset=(0, 0, 0, 0)):
    """Numbers of a named camera. `points` give the model outline for a view of one part."""
    if name not in NAMED_DIRECTIONS:
        raise SpecError(f"camera name {name!r} is not known; known: {', '.join(sorted(NAMED_DIRECTIONS))}. The pilot's eye and the other "
                        'saved cameras of the simulator are {"sim": TITLE}')
    if points is None:
        raise SpecError("A named camera needs model points")
    return fit_points(points, NAMED_DIRECTIONS[name], size, projection, fill=fill, inset=inset)


def _vector(value, key, n=3):
    if not (isinstance(value, (list, tuple)) and len(value) == n and all(isinstance(c, (int, float)) and math.isfinite(c) for c in value)):
        raise SpecError(f"{key} must be {n} finite numbers")
    return [float(c) for c in value]


def validate_camera(camera):
    if not isinstance(camera, dict) or camera.get("type") not in ("perspective", "orthographic"):
        raise SpecError("camera.type must be perspective or orthographic")
    keys = PERSPECTIVE_KEYS if camera["type"] == "perspective" else ORTHO_KEYS
    if set(camera) != keys:
        raise SpecError(f"camera keys wrong: missing {sorted(keys - set(camera))}, unknown {sorted(set(camera) - keys)}")
    _vector(camera["up"], "camera.up")
    if camera["type"] == "perspective":
        eye, target = _vector(camera["eye"], "camera.eye"), _vector(camera["target"], "camera.target")
        if math.dist(eye, target) < 1e-6:
            raise SpecError("camera.eye and camera.target are the same point")
        if not 1 <= camera["vfov"] <= 150:
            raise SpecError("camera.vfov must be 1 to 150 degrees")
        if not 0 < camera["near"] < camera["far"]:
            raise SpecError("camera needs 0 < near < far")
    else:
        _vector(camera["centre"], "camera.centre")
        _unit(_vector(camera["direction"], "camera.direction"))
        if not camera["mm_per_px"] > 0:
            raise SpecError("camera.mm_per_px must be above 0")
        if not camera["near"] < camera["far"]:
            raise SpecError("camera needs near < far")


def validate(spec):
    """Accept only a full spec. Unknown or missing keys are an error."""
    if not isinstance(spec, dict):
        raise SpecError("the spec must be an object")
    if set(spec) != FULL_KEYS:
        raise SpecError(f"spec keys wrong: missing {sorted(FULL_KEYS - set(spec))}, unknown {sorted(set(spec) - FULL_KEYS)}")
    if spec["v"] != VERSION:
        raise SpecError(f"spec version {spec['v']!r}; this tool reads version {VERSION}")
    for side in ("new", "old"):
        model = spec[side]
        if model is None and side == "old":
            continue
        if not isinstance(model, dict) or set(model) != MODEL_KEYS:
            raise SpecError(f"{side} must have the keys {sorted(MODEL_KEYS)}")
        for key in ("dir", "model", "part"):
            if not isinstance(model[key], str) or not model[key]:
                raise SpecError(f"{side}.{key} must be text")
    if spec["layout"] not in LAYOUTS:
        raise SpecError(f"layout must be one of {LAYOUTS}")
    if spec["layout"] != "new" and spec["old"] is None:
        raise SpecError(f"layout {spec['layout']} needs an old model")
    if spec["mode"] not in MODES:
        raise SpecError(f"mode must be one of {MODES}")
    validate_camera(spec["camera"])
    if set(spec["state"]) != set(STATE_KEYS):
        raise SpecError(f"state keys wrong: missing {sorted(set(STATE_KEYS) - set(spec['state']))}, "
                        f"unknown {sorted(set(spec['state']) - set(STATE_KEYS))}")
    for key, (lo, hi) in STATE_KEYS.items():
        if not isinstance(spec["state"][key], (int, float)) or not lo <= spec["state"][key] <= hi:
            raise SpecError(f"state.{key} must be {lo} to {hi}")
    size = spec["size"]
    if not (isinstance(size, list) and len(size) == 2 and all(isinstance(c, int) and 16 <= c <= 8192 for c in size)):
        raise SpecError("size must be two whole numbers, 16 to 8192")
    if spec["pixel_ratio"] != 1:
        raise SpecError("pixel_ratio must be 1 in a spec")
    if not 0 <= spec["split"] <= 1:
        raise SpecError("split must be 0 to 1")
    for key in ("hide", "isolate"):
        if not (isinstance(spec[key], list) and all(isinstance(n, str) for n in spec[key])):
            raise SpecError(f"{key} must be a list of node names; * stands for any text")
    if spec["light"] not in ("studio",):
        raise SpecError("light must be studio")
    if not (isinstance(spec["background"], str) and len(spec["background"]) == 7 and spec["background"][0] == "#"):
        raise SpecError("background must be a colour such as #cfd6de")
    if spec["neighbours"] not in ("shown", "pale", "hidden"):
        raise SpecError("neighbours must be shown, pale or hidden")
    if spec["texture_edge"] not in (256, 512, 1024, 2048, 4096):
        raise SpecError("texture_edge must be 256, 512, 1024, 2048 or 4096")
    validate_cut(spec["cut"])
    return spec


CUT_AXES = {"sta": ([0.0, 0.0, 1.0], "along the fuselage"), "bl": ([1.0, 0.0, 0.0], "left to right"), "wl": ([0.0, 1.0, 0.0], "top to bottom")}


def validate_cut(cut):
    """A full cut: {"normal": [x, y, z], "point": [x, y, z], "flip": bool, "thickness": metres}. Kept is the side
    the normal points to (the other side with flip); thickness above 0 keeps only a slice of that thickness."""
    if cut is None:
        return None
    if not isinstance(cut, dict) or set(cut) != {"normal", "point", "flip", "thickness"}:
        raise SpecError("cut must be null or {normal, point, flip, thickness}")
    normal = _vector(cut["normal"], "cut normal", 3)
    _vector(cut["point"], "cut point", 3)
    if abs(math.sqrt(sum(v * v for v in normal)) - 1) > 1e-6:
        raise SpecError("cut normal must have length 1")
    if not isinstance(cut["flip"], bool):
        raise SpecError("cut flip must be true or false")
    if not isinstance(cut["thickness"], (int, float)) or isinstance(cut["thickness"], bool) or not 0 <= cut["thickness"] <= 50:
        raise SpecError("cut thickness is metres, 0 (no slice) to 50")
    return cut


def resolve_cut(cut):
    """Full cut from a short one. Short forms: {"sta": inches}, {"bl": inches}, {"wl": inches}, each with optional
    "flip" and "thickness_mm"; or {"normal", "point"} (any length of normal) or {"normal", "point_station"}."""
    if cut is None:
        return None
    if not isinstance(cut, dict):
        raise SpecError("cut must be an object")
    cut = dict(cut)
    thickness = cut.pop("thickness", None)
    if "thickness_mm" in cut:
        thickness = _number(cut.pop("thickness_mm"), "cut thickness_mm") / 1000
    flip = cut.pop("flip", False)
    for i, key in enumerate("xyz"):
        if set(cut) == {key}:
            normal = [float(j == i) for j in range(3)]
            point = [v * _number(cut[key], key) for v in normal]
            cut = {"normal": normal, "point": point}
    axis = [k for k in CUT_AXES if k in cut]
    if len(axis) == 1 and set(cut) == set(axis):
        value = _number(cut[axis[0]], f"cut {axis[0]}")
        normal = list(CUT_AXES[axis[0]][0])
        point = from_station(value if axis[0] == "sta" else 0.0, value if axis[0] == "bl" else 0.0, value if axis[0] == "wl" else 0.0)
        point = [point[i] if normal[i] else 0.0 for i in range(3)]
    elif set(cut) in ({"normal", "point"}, {"normal", "point_station"}):
        normal = _vector(cut["normal"], "cut normal", 3)
        length = math.sqrt(sum(v * v for v in normal))
        if length < 1e-9:
            raise SpecError("cut normal has no length")
        normal = [v / length for v in normal]
        point = _vector(cut["point"], "cut point", 3) if "point" in cut else from_station(*_vector(cut["point_station"], "cut point_station", 3))
    else:
        raise SpecError('cut is {"sta": inches}, {"bl": inches}, {"wl": inches} or {"normal", "point"}, with optional flip and thickness_mm')
    return validate_cut({"normal": [round(v, 9) for v in normal], "point": [round(v, 6) for v in point], "flip": flip,
                         "thickness": round(float(thickness or 0), 6)})


def _number(value, what):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value != value:
        raise SpecError(f"{what} must be a number")
    return float(value)


def resolve(short, box=None, points=None):
    """Full spec from a short one. `box` is the (min, max) of the part, used by a camera given as {"fit": ...}.

    Camera forms in a short spec:
      a full perspective or orthographic camera;
      {"name": "left", "projection": "orthographic"|"perspective", "scope": "aircraft"|"part", "fill": .85, "inset": [t, r, b, l]};
      {"fit": {"direction": [x, y, z], "projection": ..., "vfov": 40, "fill": .85, "inset": [t, r, b, l]}} on the points of the part;
      a full camera with "eye_station", "target_station" or "centre_station" in inches (STA, BL, WL).
    """
    if not isinstance(short, dict):
        raise SpecError("the spec must be an object")
    unknown = set(short) - FULL_KEYS
    if unknown:
        raise SpecError(f"unknown keys {sorted(unknown)}")
    if "new" not in short:
        raise SpecError("the spec needs the key new")
    spec = {"v": short.get("v", VERSION), "old": None, "mode": "material", "split": 0.5, "hide": [], "isolate": [],
            "size": [1600, 900], "pixel_ratio": 1, "light": "studio", "background": "#cfd6de", "texture_edge": 1024,
            "neighbours": "shown", "cut": None}
    spec.update(copy.deepcopy({k: v for k, v in short.items() if k not in ("camera", "state")}))
    spec["cut"] = resolve_cut(spec["cut"])
    for side in ("new", "old"):
        if spec[side] is not None:
            if not isinstance(spec[side], dict):
                raise SpecError(f"{side} must be an object")
            spec[side] = {"part": "all", "paint": "", "base": "", **spec[side]}
    spec.setdefault("layout", "pair" if spec["old"] else "new")
    if "background" not in short and spec["mode"] in ("clay", "wire"):
        spec["background"] = "#4b5059"          # shapes without paint read better on a darker ground
    state = dict(STATE_DEFAULT)
    state.update(short.get("state", {}))
    spec["state"] = state
    size = spec["size"]
    if not (isinstance(size, list) and len(size) == 2):
        raise SpecError("size must be two whole numbers")
    half = [size[0] // 2, size[1]] if spec["layout"] == "pair" else size
    camera = copy.deepcopy(short.get("camera", {"name": "front_left", "projection": "perspective", "scope": "part"}))
    if points is None and box is not None:
        points = _box_points(box[0], box[1])
    if "name" in camera or "fit" in camera:
        form = camera if "name" in camera else camera["fit"]
        allowed_keys = {"name", "projection", "scope", "fill", "inset"} if "name" in camera else {"direction", "projection", "vfov", "fill", "inset"}
        if set(form) - allowed_keys:
            raise SpecError(f"camera has unknown keys {sorted(set(form) - allowed_keys)}; known: {sorted(allowed_keys)}")
        inset = _vector(form.get("inset", [0, 0, 0, 0]), "camera inset (top, right, bottom, left)", 4)
        if spec["layout"] == "pair":
            inset = [inset[0], inset[1] / 2, inset[2], inset[3] / 2]
        fill = form.get("fill", 0.85)
        if "name" in camera:
            scope = camera.get("scope", "aircraft")
            if scope not in ("aircraft", "part"):
                raise SpecError("camera.scope must be aircraft or part")
            if scope == "part" and points is None:
                raise SpecError("a named camera with scope part needs the points of the part")
            camera = named_camera(camera["name"], half, camera.get("projection", "orthographic"), points, fill, inset)
        else:
            if "direction" not in form:
                raise SpecError("camera.fit needs direction")
            if points is None:
                raise SpecError("camera.fit needs the points of the part")
            camera = fit_points(points, _vector(form["direction"], "camera.fit.direction"), half, form.get("projection", "orthographic"),
                                form.get("vfov", 40.0), fill, inset)
    else:
        for key in ("eye", "target", "centre"):
            if key + "_station" in camera:
                camera[key] = from_station(*_vector(camera.pop(key + "_station"), f"camera.{key}_station"))
    spec["camera"] = camera
    return validate(spec)


def metres_per_pixel(spec):
    """Size of one pixel on the model, for an orthographic camera; None for a perspective one."""
    camera = spec["camera"]
    return camera["mm_per_px"] / 1000 if camera["type"] == "orthographic" else None
