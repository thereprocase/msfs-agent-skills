"""The saved cameras of the simulator, read from the package's cameras.cfg and turned into cameras of the view spec.

Approximate conventions:
  eyepoint of [VIEWS] is longitudinal, lateral, vertical in feet from the model centre;
  InitialXyz is right, up, forward in metres from the eyepoint (Origin "Virtual Cockpit") or the model centre ("Center");
  InitialPbh is pitch (up positive), bank, heading (right positive) in degrees;
  the full vertical field of view is atan(3.3125 * InitialZoom).
Frame of the view spec: +x left, +y up, +z ahead, metres.
"""
import math
import re
from pathlib import Path

FOOT = 0.3048

class CameraError(ValueError):
    pass


def find_cfg(model_gltf, base=None):
    """cameras.cfg of the package a model belongs to, or of its base."""
    from .pack import ROOTS
    for start in filter(None, (Path(model_gltf).parent, base)):
        for folder in (start, *start.parents[:3]):
            if not any(folder.resolve().is_relative_to(root) for root in ROOTS):
                break
            for f in (folder / "config/cameras.cfg", folder / "common/config/cameras.cfg"):
                if f.is_file():
                    return f
    return None


def read(cfg_path):
    """All cameras of a cameras.cfg, in file order: title, category, sub, eye, target, up, vfov, origin."""
    text = Path(cfg_path).read_text(encoding="utf-8", errors="replace")
    eye_match = re.search(r"^\s*eyepoint\s*=\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)", text, re.M | re.I)
    if not eye_match:
        raise CameraError(f"{cfg_path}: no eyepoint in [VIEWS]")
    along, lateral, vertical = (float(v) * FOOT for v in eye_match.groups())
    eyepoint = [-lateral, vertical, along]
    cameras = []
    for block in re.split(r"(?=\[CAMERADEFINITION\.)", text, flags=re.I)[1:]:
        values = {a.strip().lower(): c.split(";")[0].strip().strip('"') for a, c in re.findall(r"^([^=\n;\[]+)=(.*)$", block, re.M)}
        if "title" not in values:
            continue
        right, up, forward = (float(q) for q in values.get("initialxyz", "0,0,0").split(","))
        pitch, bank, heading = (float(q) for q in values.get("initialpbh", "0,0,0").split(","))
        origin = eyepoint if values.get("origin", "").lower() == "virtual cockpit" else [0.0, 0.0, 0.0]
        eye = [origin[0] - right, origin[1] + up, origin[2] + forward]
        p, h = math.radians(pitch), math.radians(heading)
        look = [-math.sin(h) * math.cos(p), math.sin(p), math.cos(h) * math.cos(p)]
        cameras.append({
            "title": values["title"], "category": values.get("category", ""), "sub": values.get("subcategory", ""),
            "inside": values.get("origin", "").lower() == "virtual cockpit",
            "eye": [round(v, 5) for v in eye], "target": [round(eye[i] + look[i], 5) for i in range(3)], "up": [0.0, 1.0, 0.0],
            "vfov": round(math.degrees(math.atan(3.3125 * float(values.get("initialzoom", "0.3")))), 4), "bank": bank,
        })
    return cameras


def find(cameras, name):
    """One camera by its title, the start of its title, `pilot` (camera 0)."""
    wanted = {"pilot": cameras[0]["title"] if cameras else "", "pilot_eye": cameras[0]["title"] if cameras else ""}.get(name.lower(), name)
    exact = [c for c in cameras if c["title"].lower() == wanted.lower()]
    starts = exact or [c for c in cameras if c["title"].lower().startswith(wanted.lower() + " ")] or [c for c in cameras if c["title"].lower().startswith(wanted.lower())]
    if len(starts) != 1:
        raise CameraError(f"simulator camera {name!r}: {len(starts)} matches. Titles: {', '.join(c['title'] for c in cameras)}")
    return starts[0]


def as_spec_camera(camera):
    return {"type": "perspective", "eye": camera["eye"], "target": camera["target"], "up": camera["up"], "vfov": camera["vfov"],
            "near": 0.02, "far": 400.0}
