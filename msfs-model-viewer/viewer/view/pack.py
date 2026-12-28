"""Packs: a part of a model, cut out and cached, with the facts the viewer and the camera need.

A pack never changes a model or texture file. It reads the glTF, keeps every node (so that
animations and visibility rules still find their targets), removes the mesh of each node outside
the part and of each private node, and writes a small glTF with its own buffer into the cache.
"""
import fnmatch
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
from pathlib import Path

import numpy as np

from . import fast
from . import simcams
from . import spec as view_spec

TOOL = Path(__file__).resolve().parents[1]
from .settings import CONFIG, path as configured_path
CACHE = configured_path(CONFIG['cache']) / hashlib.sha256(json.dumps([str(configured_path('.')), CONFIG], sort_keys=True).encode()).hexdigest()[:16]
ROOTS = [configured_path(r) for r in CONFIG['roots']]
PACK_FORMAT = 15
PARTS = {'all': None, **CONFIG['parts']}


_TEXTURE_SLOTS = threading.BoundedSemaphore(6)
_BUILD_LOCKS, _BUILD_LOCKS_GUARD = {}, threading.Lock()


class PackError(RuntimeError):
    """The pack cannot be made. The text says which file, node or texture."""


def allowed(path):
    path = configured_path(path)
    if not any(path.is_relative_to(root) for root in ROOTS):
        raise PackError("Model input is outside the configured roots.")
    return path


def private_patterns():
    return [p.strip().lower() for p in CONFIG['private_nodes']]


def is_private(text, patterns):
    text = str(text).lower()
    return any(fnmatch.fnmatchcase(text, p) for p in patterns)


def _anywhere(pattern):
    """A list pattern as a regular expression that matches anywhere in a text. fnmatch ends its expression with
    \\Z (\\z from Python 3.14 on); both go."""
    expression = fnmatch.translate(pattern.strip("*"))
    for tail in (r"\Z", r"\z"):
        expression = expression.replace(tail, "")
    return expression.replace("(?s:", "(?:")


def private_in_text(text, patterns):
    """How often a private pattern is found anywhere inside a text (a pack file, a reply). 0 is clean."""
    text = text.lower()
    return sum(len(re.findall(_anywhere(p), text)) for p in patterns if p.strip("*"))


def _scrub(obj, patterns):
    """Replace every text in the document that holds a private name (names, ids, extras)."""
    items = obj.items() if isinstance(obj, dict) else enumerate(obj)
    for key, value in list(items):
        if isinstance(value, (dict, list)):
            _scrub(value, patterns)
        elif isinstance(value, str) and private_in_text(value, patterns):
            obj[key] = "removed"


def file_sum(path):
    """SHA-256 of a file, kept by size and time so that a big buffer is read once."""
    path = Path(path)
    st = path.stat()
    note = CACHE / "sums" / (hashlib.sha1(f"{path}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest() + ".txt")
    if note.is_file():
        known = note.read_text()
        if len(known) == 64:
            return known
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    note.parent.mkdir(parents=True, exist_ok=True)
    part = note.with_name(f"{note.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    part.write_text(h.hexdigest())      # whole or not at all: another thread may read the note at this moment
    os.replace(part, note)
    return h.hexdigest()


def _model_dir(folder, good):
    """The folder itself, its common/model, or the first common/model below it."""
    for d in (folder, folder / "common" / "model", folder / "model"):
        if d.is_dir() and good(d):
            return d
    return next((d for d in folder.glob("**/common/model") if d.is_dir() and good(d)), None)


def _bare_name(name, what):
    """A file name with no folder in it. A model is named inside its own folder only, never by a path."""
    name = str(name)
    if not name or name in (".", "..") or Path(name).name != name or "/" in name or "\\" in name or ":" in name:
        raise PackError(f"{what} must be a plain file name inside the model folder; a path is outside what this tool may read: {name!r}")
    return name


def find_model(side):
    """Paths for one side of a spec: glTF, model folder, texture folders, behaviour XML."""
    if not isinstance(side, dict) or not isinstance(side.get("dir"), str) or not side["dir"]:
        raise PackError("the spec needs dir: the folder of the model")
    folder = allowed(side["dir"])
    base = allowed(side["base"]) if side.get("base") else None
    model_dir = _model_dir(folder, lambda d: any(d.glob("*.gltf")))
    if model_dir is None:
        raise PackError(f"no .gltf under {folder}")
    base_model = None
    if base:
        base_model = _model_dir(base, lambda d: (d / "model.cfg").is_file())
        if base_model is None:
            raise PackError(f"no model.cfg under the base {base}")
    model_dir = allowed(model_dir)
    name = side.get("model")
    if not isinstance(name, str):
        raise PackError("the spec needs model: exterior, interior or a file name")
    if name in ("exterior", "interior"):
        cfg_dir = model_dir if (model_dir / "model.cfg").is_file() else base_model
        if cfg_dir is None:
            raise PackError(f"{model_dir} has no model.cfg; give the file name of the model or a base")
        cfg = (allowed(cfg_dir / "model.cfg")).read_text(encoding="utf-8", errors="replace")
        xml_name = re.search(rf"^\s*{'normal' if name == 'exterior' else 'interior'}\s*=\s*(\S+)", cfg, re.M)
        if not xml_name:
            raise PackError(f"model.cfg in {cfg_dir} has no entry for {name}")
        xml_path = cfg_dir / _bare_name(xml_name[1], "the XML named in model.cfg")
        xml_path = allowed(xml_path)
        if not xml_path.is_file():
            raise PackError(f"model.cfg in {cfg_dir} names {xml_name[1]}, which is not there")
        lod = re.search(r'<LOD[^>]*ModelFile="([^"]+)"', xml_path.read_text(encoding="utf-8", errors="replace"))
        if not lod:
            raise PackError(f"{xml_path.name} has no LOD with a ModelFile")
        name = lod[1]
    gltf = model_dir / _bare_name(name, "the model")
    if not gltf.is_file() and base_model is not None and (base_model / name).is_file():
        gltf = base_model / name            # an overlay holds only what it changed: the rest is the base's
    if not gltf.is_file():
        raise PackError(f"model {gltf} is not there; models here: {', '.join(sorted(p.name for p in model_dir.glob('*.gltf'))[:12])}")
    gltf = allowed(gltf)
    xml = None
    extra = CONFIG['behaviour_folder']
    for d in filter(None, (allowed(extra) if extra else None, model_dir, base_model)):
        for candidate in sorted(d.glob("*.xml")):
            if f'ModelFile="{gltf.name}"' in allowed(candidate).read_text(encoding="utf-8", errors="replace")[:4000]:
                xml = candidate
                break
        if xml:
            break
    textures = []
    paint = side.get("paint") or CONFIG['default_livery']
    if paint:
        _bare_name(paint, "livery")
        for package in filter(None, (folder, base)):
            lib = package / "liveries"
            if lib.is_dir():
                textures.extend(allowed(t) for t in sorted(allowed(lib).glob("*/*/texture.*"))
                                if t.is_dir() and t.parent.name == paint)
        if not textures:
            raise PackError("No such livery in the allowed package")
    for d in filter(None, (model_dir, base_model)):
        textures.extend([d / "texture", d.parent / "texture", d])
    return {"gltf": gltf, "xml": xml, "textures": [t for t in textures if t.is_dir()]}


def _local_matrix(node):
    if "matrix" in node:
        return np.array(node["matrix"], float).reshape(4, 4).T
    m = np.eye(4)
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    m[:3, :3] = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]) * np.array(node.get("scale", (1, 1, 1)), float)
    m[:3, 3] = node.get("translation", (0, 0, 0))
    return m


def world_matrices(doc):
    world = [None] * len(doc["nodes"])
    stack = [(i, np.eye(4)) for i in doc["scenes"][doc.get("scene", 0)]["nodes"]]
    while stack:
        i, parent = stack.pop()
        world[i] = parent @ _local_matrix(doc["nodes"][i])
        stack.extend((c, world[i]) for c in doc["nodes"][i].get("children", ()))
    return world


def node_boxes(doc, world, blob=None):
    boxes = {}
    for i, node in enumerate(doc["nodes"]):
        if "mesh" not in node or world[i] is None:
            continue
        lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
        for prim in doc["meshes"][node["mesh"]]["primitives"]:
            acc = doc["accessors"][prim["attributes"]["POSITION"]]
            a, b = acc["min"], acc["max"]
            corners = np.array([[x, y, z, 1] for x in (a[0], b[0]) for y in (a[1], b[1]) for z in (a[2], b[2])])
            p = (world[i] @ corners.T).T[:, :3]
            lo, hi = np.minimum(lo, p.min(0)), np.maximum(hi, p.max(0))
        if "skin" in node and blob is not None:
            # A skinned mesh stands where its joints put it, not where its node is.
            points = np.concatenate(world_points(doc, blob, i, world))
            lo, hi = points.min(0), points.max(0)
        boxes[i] = (lo, hi)
    return boxes


def _family(nodes, seeds):
    family, stack = set(), list(seeds)
    while stack:
        i = stack.pop()
        if i not in family:
            family.add(i)
            stack.extend(nodes[i].get("children", ()))
    return family


def _texture_infos(obj):
    if isinstance(obj, dict):
        for key, value in obj.items():
            if isinstance(value, dict) and "index" in value and key.lower().endswith("texture"):
                yield value
            yield from _texture_infos(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _texture_infos(value)


_DTYPES = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_COUNTS = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def read_accessor(doc, blob, index):
    """Values of an accessor as an array (count, components). Handles a stride; refuses sparse data."""
    acc = doc["accessors"][index]
    if "_data" in acc:      # made by clip_mesh, not yet in a buffer
        return np.frombuffer(acc["_data"], dtype=_DTYPES[acc["componentType"]]).reshape(acc["count"], _COUNTS[acc["type"]])
    if "sparse" in acc or "bufferView" not in acc:
        raise PackError("this tool does not read sparse accessors")
    view = doc["bufferViews"][acc["bufferView"]]
    dtype, n = np.dtype(_DTYPES[acc["componentType"]]), _COUNTS[acc["type"]]
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = view.get("byteStride", dtype.itemsize * n)
    raw = np.frombuffer(blob, dtype=np.uint8, count=stride * (acc["count"] - 1) + dtype.itemsize * n, offset=start)
    if stride == dtype.itemsize * n:
        return raw.view(dtype).reshape(acc["count"], n)
    rows = np.lib.stride_tricks.as_strided(raw, shape=(acc["count"], dtype.itemsize * n), strides=(stride, 1))
    return np.ascontiguousarray(rows).view(dtype).reshape(acc["count"], n)


def world_points(doc, blob, node_index, world):
    """All vertex places of a node's mesh in the frame of the model (rest pose, no skinning)."""
    node = doc["nodes"][node_index]
    out = []
    for prim in doc["meshes"][node["mesh"]]["primitives"]:
        p = read_accessor(doc, blob, prim["attributes"]["POSITION"]).astype(np.float64)
        if "skin" in node and "JOINTS_0" in prim["attributes"]:
            # A skinned vertex stands where its joints put it: sum of weight * joint * inverse bind * vertex.
            skin = doc["skins"][node["skin"]]
            bind = read_accessor(doc, blob, skin["inverseBindMatrices"]).astype(np.float64).reshape(-1, 4, 4).transpose(0, 2, 1)
            joint = np.array([world[j] if world[j] is not None else np.eye(4) for j in skin["joints"]]) @ bind
            ids = read_accessor(doc, blob, prim["attributes"]["JOINTS_0"]).astype(np.int64)
            weights = read_accessor(doc, blob, prim["attributes"]["WEIGHTS_0"]).astype(np.float64)
            if doc["accessors"][prim["attributes"]["WEIGHTS_0"]].get("normalized"):
                weights = weights / np.iinfo(_DTYPES[doc["accessors"][prim["attributes"]["WEIGHTS_0"]]["componentType"]]).max
            total = weights.sum(1, keepdims=True)
            weights = np.where(total > 0, weights / np.where(total > 0, total, 1), 0)
            homogeneous = np.concatenate([p, np.ones((len(p), 1))], axis=1)
            placed = np.einsum("vk,vkij,vj->vi", weights, joint[ids], homogeneous)[:, :3]
            out.append(placed)
        else:
            out.append(p @ world[node_index][:3, :3].T + world[node_index][:3, 3])
    return out


def clip_mesh(doc, blob, node_index, world, lo, hi):
    """A copy of the node's mesh that keeps only the triangles whose box reaches into lo..hi. None if no one does.
    New index data is put on new accessors under the key _data; build() writes it into the buffer."""
    node = doc["nodes"][node_index]
    primitives, kept_any = [], False
    for prim, points in zip(doc["meshes"][node["mesh"]]["primitives"], world_points(doc, blob, node_index, world)):
        prim = {**prim, "attributes": dict(prim["attributes"])}  # a copy: build() gives each list new numbers once
        if prim.get("mode", 4) != 4 or "indices" not in prim:
            primitives.append(prim)
            kept_any = True
            continue
        tri = read_accessor(doc, blob, prim["indices"]).reshape(-1, 3).astype(np.int64)
        corners = points[tri]
        keep = ((corners.min(1) <= hi) & (corners.max(1) >= lo)).all(1)
        if not keep.any():
            continue
        kept_any = True
        if keep.all():
            primitives.append(prim)
            continue
        # Only the vertices these triangles use go into the pack.
        used, data = np.unique(tri[keep].reshape(-1), return_inverse=True)
        for name, index in list(prim["attributes"].items()):
            source = doc["accessors"][index]
            values = np.ascontiguousarray(read_accessor(doc, blob, index)[used])
            fresh = {k: source[k] for k in ("componentType", "type", "normalized") if k in source}
            fresh.update({"count": int(len(used)), "_data": values.tobytes(), "_target": 34962})
            if name == "POSITION":
                fresh["min"], fresh["max"] = values.min(0).tolist(), values.max(0).tolist()
            doc["accessors"].append(fresh)
            prim["attributes"][name] = len(doc["accessors"]) - 1
        small = used.size <= 65535
        data = data.astype(np.uint16 if small else np.uint32)
        doc["accessors"].append({"componentType": 5123 if small else 5125, "count": int(data.size), "type": "SCALAR",
                                 "_data": data.tobytes(), "_target": 34963})
        primitives.append({**prim, "indices": len(doc["accessors"]) - 1})
    if not kept_any or not primitives:
        return None
    doc["meshes"].append({**doc["meshes"][node["mesh"]], "primitives": primitives})
    return len(doc["meshes"]) - 1


def outline_points(doc, blob, world, boxes, node_ids, limit=6000):
    """A fixed sample of vertex places of the given nodes, for cameras that fit the true outline."""
    rng = np.random.default_rng(1)
    node_ids = [i for i in node_ids if i in boxes]
    total = sum(doc["accessors"][p["attributes"]["POSITION"]]["count"] for i in node_ids for p in doc["meshes"][doc["nodes"][i]["mesh"]]["primitives"])
    out = []
    for i in node_ids:
        for points in world_points(doc, blob, i, world):
            take = max(6, int(limit * len(points) / max(1, total)))
            # the extremes along the axes always, then a random share
            ends = np.concatenate([points.argmin(0), points.argmax(0)])
            pick = rng.choice(len(points), size=min(take, len(points)), replace=False)
            out.append(points[np.concatenate([ends, pick])])
    if not out:
        return np.zeros((0, 3))
    points = np.concatenate(out)
    if len(points) > 2 * limit:
        ends = np.concatenate([points.argmin(0), points.argmax(0)])
        points = points[np.concatenate([ends, rng.choice(len(points), size=2 * limit, replace=False)])]
    return np.round(points, 4)


def _prune_meshes(doc):
    """Drop meshes that no node uses and give the rest new numbers."""
    nodes = doc["nodes"]
    mesh_ids = sorted({n["mesh"] for n in nodes if "mesh" in n})
    mesh_map = {m: k for k, m in enumerate(mesh_ids)}
    for n in nodes:
        if "mesh" in n:
            n["mesh"] = mesh_map[n["mesh"]]
    doc["meshes"] = [doc["meshes"][m] for m in mesh_ids]


def part_rule(part):
    """Seeds and margin of a part name. `node:NAME` is one node (with * for any text) and its children."""
    if part in PARTS:
        return PARTS[part]
    if part.startswith("node:") and len(part) > 5:
        return {"seeds": [part[5:]], "margin": 0.1}
    raise PackError(f"part {part!r} is not known; parts: {', '.join(PARTS)}, or node:NAME")


_BUFFER_NAMES = {}


def _file_stamp(path):
    if path is None or not Path(path).is_file():
        return None
    st = Path(path).stat()
    return [str(path), st.st_size, st.st_mtime_ns]


def _buffer_files(gltf):
    """The buffer files of a glTF. The names are read once for each state of the .gltf file."""
    st = gltf.stat()
    key = (str(gltf), st.st_size, st.st_mtime_ns)
    if key not in _BUFFER_NAMES:
        try:
            buffers = json.loads(gltf.read_text(encoding="utf-8")).get("buffers", [])
        except (ValueError, OSError) as error:
            raise PackError(f"{gltf.name} is not readable as glTF: {error}")
        _BUFFER_NAMES.clear() if len(_BUFFER_NAMES) > 64 else None
        _BUFFER_NAMES[key] = [b["uri"] for b in buffers if isinstance(b, dict) and isinstance(b.get("uri"), str) and not b["uri"].startswith("data:")]
    return [allowed(gltf.with_name(_bare_name(name, "the buffer of the model"))) for name in _BUFFER_NAMES[key]]


def build(side, allow_missing_textures=False):
    """Make (or find) the pack of one side of a spec. Returns its meta data; meta['dir'] is the pack folder."""
    files = find_model(side)
    gltf = files["gltf"]
    bin_path = None
    private = private_patterns()
    rule = part_rule(side["part"])
    # Every file the shapes and their poses come from is in the stamp: a changed buffer or behaviour XML is a new
    # pack, also when the .gltf itself did not change. Textures have their own stamp (texture_keys).
    stamp = [PACK_FORMAT, str(gltf), gltf.stat().st_size, gltf.stat().st_mtime_ns, side["part"], side.get("paint", ""),
             [str(t) for t in files["textures"]], private, rule, allow_missing_textures,
             [_file_stamp(f) for f in (*_buffer_files(gltf), files.get("xml"))]]
    pack_id = hashlib.sha1(json.dumps(stamp, sort_keys=True).encode()).hexdigest()[:16]
    out = CACHE / "packs" / pack_id
    with _BUILD_LOCKS_GUARD:
        lock = _BUILD_LOCKS.setdefault(pack_id, threading.Lock())
    with lock:      # a page asks again while the pack is made: the second asker waits and finds it
        return _build_locked(side, files, gltf, private, rule, pack_id, out, allow_missing_textures)


def _build_locked(side, files, gltf, private, rule, pack_id, out, allow_missing_textures):
    if (out / "meta.json").is_file():
        meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
        meta["dir"], meta["cached"] = str(out), True
        return meta

    t0 = time.time()
    doc = json.loads(gltf.read_text(encoding="utf-8"))
    nodes = doc["nodes"]
    if len(doc.get("buffers", [])) != 1 or "uri" not in doc["buffers"][0]:
        raise PackError(f"{gltf.name}: this tool reads models with one outside buffer")
    bin_path = allowed(gltf.with_name(doc["buffers"][0]["uri"]))
    if not bin_path.is_file():
        raise PackError(f"buffer {bin_path} is not there")
    world = world_matrices(doc)
    blob = np.memmap(bin_path, dtype=np.uint8, mode="r")
    boxes = node_boxes(doc, world, blob)

    # Private things go out before anything else: nodes by name with their children, and every node that
    # wears a private material. Then no name in the file may still match the list.
    hidden = set()
    for pattern in private:
        def matches(item):
            return is_private(item.get("name", ""), [pattern])
        materials = {k for k, m in enumerate(doc.get("materials", [])) if matches(m)}
        meshes = {k for k, m in enumerate(doc.get("meshes", []))
                  if matches(m) or any(q.get("material") in materials for q in m["primitives"])}
        hits = [i for i, n in enumerate(nodes) if matches(n) or n.get("mesh") in meshes]
        if not any("mesh" in nodes[i] for i in _family(nodes, hits)):
            raise PackError("A private pattern matches no geometry. Check private_nodes before viewing.")
        hidden.update(hits)
    for i in _family(nodes, hidden):
        nodes[i].pop("mesh", None)
        nodes[i].pop("skin", None)
        boxes.pop(i, None)
    _scrub(doc, private)

    # A short sum of the shape of each named node (places of its points and where it stands), for notes: a note
    # pinned to a node can tell later that the part has changed. Made after the private nodes are gone.
    node_sums = {}
    for i, n in enumerate(nodes):
        if "mesh" not in n or not n.get("name"):
            continue
        h = hashlib.sha1(np.round(np.asarray(world[i], dtype=np.float64), 6).tobytes())
        for prim in doc["meshes"][n["mesh"]]["primitives"]:
            if "POSITION" in prim.get("attributes", {}):
                h.update(np.ascontiguousarray(read_accessor(doc, blob, prim["attributes"]["POSITION"])).tobytes())
        node_sums[n["name"]] = h.hexdigest()[:12] if n["name"] not in node_sums else "several"     # two nodes of one name: no single sum

    if rule is None:
        if not boxes:
            raise PackError(f"{gltf.name} has no mesh")
        lo = np.min([b[0] for b in boxes.values()], axis=0)
        hi = np.max([b[1] for b in boxes.values()], axis=0)
        subject = list(boxes)
    else:
        seeds = [i for i, n in enumerate(nodes) if any(fnmatch.fnmatchcase(n.get("name", ""), s) for s in rule["seeds"])]
        family = [i for i in _family(nodes, seeds) if i in boxes]
        if not family:
            raise PackError(f"part {side['part']!r}: no node with a mesh matches {rule['seeds']} in {gltf.name}")
        lo = np.min([boxes[i][0] for i in family], axis=0)
        hi = np.max([boxes[i][1] for i in family], axis=0)
        grow_lo, grow_hi = lo - rule["margin"], hi + rule["margin"]
        subject, family_set = family, set(family)
        for i, node in enumerate(nodes):
            if "mesh" not in node or i in family_set:
                continue
            clipped = None
            if i in boxes and (boxes[i][0] <= grow_hi).all() and (boxes[i][1] >= grow_lo).all():
                # A neighbour keeps only the triangles that reach into the part, so that a wing or a cowl does not come along.
                clipped = node["mesh"] if "skin" in node else clip_mesh(doc, blob, i, world, grow_lo, grow_hi)
            if clipped is None:
                node.pop("mesh")
                node.pop("skin", None)
            else:
                node["mesh"] = clipped
                node.setdefault("extras", {})["view_role"] = "neighbour"
    outline = outline_points(doc, blob, world, boxes, subject)
    clip_box = None
    if rule is not None:
        # What is drawn is the subject and its neighbours up to the grown box: a camera that fits holds all of it.
        clip_box = [grow_lo.tolist(), grow_hi.tolist()]
        near = [i for i, n in enumerate(nodes) if "mesh" in n and i not in family_set and "skin" not in n and i in boxes]
        around = outline_points(doc, blob, world, boxes, near, limit=3000)
        if len(around):
            around = around[((around >= grow_lo) & (around <= grow_hi)).all(1)]
            outline = np.concatenate([outline, around])

    # Keep only what the remaining nodes use, and give each list new numbers.
    _prune_meshes(doc)
    prims = [p for m in doc["meshes"] for p in m["primitives"]]
    mat_ids = sorted({p["material"] for p in prims if "material" in p})
    mat_map = {m: k for k, m in enumerate(mat_ids)}
    for p in prims:
        if "material" in p:
            p["material"] = mat_map[p["material"]]
    doc["materials"] = [doc["materials"][m] for m in mat_ids]
    infos = [info for m in doc["materials"] for info in _texture_infos(m)]
    tex_ids = sorted({info["index"] for info in infos})
    tex_map = {t: k for k, t in enumerate(tex_ids)}
    for info in infos:
        info["index"] = tex_map[info["index"]]
    doc["textures"] = [doc.get("textures", [])[t] for t in tex_ids]
    img_ids = sorted({t["source"] for t in doc["textures"]})
    img_map = {s: k for k, s in enumerate(img_ids)}
    for t in doc["textures"]:
        t["source"] = img_map[t["source"]]
    doc["images"] = [doc.get("images", [])[s] for s in img_ids]

    textures, missing, image_names = {}, [], []
    for image in doc["images"]:
        name = Path(image.get("uri", "")).name
        image_names.append(name)
        source = next((d / name for d in files["textures"] if (d / name).is_file()), None)
        if source is None:
            missing.append(name)
        else:
            textures[name] = str(allowed(source))
    if missing and not allow_missing_textures:
        raise PackError(f"{len(missing)} textures of {gltf.name} are in none of {[str(t) for t in files['textures']]}: "
                        f"{', '.join(missing[:8])}{' ...' if len(missing) > 8 else ''}")
    per_mesh = [sum(doc["accessors"][p["indices"]]["count"] // 3 for p in m["primitives"] if "indices" in p) for m in doc["meshes"]]
    triangles = sum(per_mesh[n["mesh"]] for n in nodes if "mesh" in n)
    if not triangles:
        raise PackError(f"part {side['part']!r} of {gltf.name} holds no triangle")
    mesh_count, material_count = len(doc["meshes"]), len(doc["materials"])

    tmp = out.with_name(f"{pack_id}.tmp{os.getpid()}-{threading.get_ident()}")
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        (tmp / "node_sums.json").write_text(json.dumps(node_sums), encoding="utf-8")
        # The fast form takes the static meshes out of the document; what stays is the dynamic glTF.
        xml_text = files["xml"].read_text(encoding="utf-8") if files["xml"] else ""
        fast_facts = fast.build(doc, blob, world, tmp, CACHE / "blobs", read_accessor, xml_text, lo if rule is None else grow_lo,
                                hi if rule is None else grow_hi, image_names)
        _prune_meshes(doc)
        prims = [p for m in doc["meshes"] for p in m["primitives"]]
        used = set()
        for p in prims:
            used.update(p["attributes"].values())
            if "indices" in p:
                used.add(p["indices"])
        for a in doc.get("animations", []):
            for s in a["samplers"]:
                used.update((s["input"], s["output"]))
        skin_ids = sorted({n["skin"] for n in nodes if "skin" in n})
        skin_map = {s: k for k, s in enumerate(skin_ids)}
        for n in nodes:
            if "skin" in n:
                n["skin"] = skin_map[n["skin"]]
        doc["skins"] = [doc.get("skins", [])[s] for s in skin_ids]
        for s in doc["skins"]:
            if "inverseBindMatrices" in s:
                used.add(s["inverseBindMatrices"])
        if not doc["skins"]:
            doc.pop("skins")
        acc_ids = sorted(used)
        acc_map = {a: k for k, a in enumerate(acc_ids)}
        chunks, views, offset, view_map = [], [], 0, {}
        accessors = []
        for a in acc_ids:
            acc = dict(doc["accessors"][a])
            if "_data" in acc:
                data = acc.pop("_data")
                view, key = {"byteLength": len(data), "target": acc.pop("_target")}, ("new", a)
            else:
                key = acc["bufferView"]
                view = dict(doc["bufferViews"][key])
                start = view.get("byteOffset", 0)
                data = None if key in view_map else bytes(blob[start:start + view["byteLength"]])
            if key not in view_map:
                pad = (-len(data)) % 4
                view["byteOffset"], view["buffer"] = offset, 0
                view_map[key] = len(views)
                views.append(view)
                chunks.append(data + b"\0" * pad)
                offset += len(data) + pad
            acc["bufferView"] = view_map[key]
            accessors.append(acc)
        doc["accessors"], doc["bufferViews"] = accessors, views
        for p in prims:
            p["attributes"] = {k: acc_map[v] for k, v in p["attributes"].items()}
            if "indices" in p:
                p["indices"] = acc_map[p["indices"]]
        for a in doc.get("animations", []):
            for s in a["samplers"]:
                s["input"], s["output"] = acc_map[s["input"]], acc_map[s["output"]]
        for s in doc.get("skins", []):
            if "inverseBindMatrices" in s:
                s["inverseBindMatrices"] = acc_map[s["inverseBindMatrices"]]
        dynamic_bytes = b"".join(chunks)
        dynamic_sum = hashlib.sha1(dynamic_bytes).hexdigest()
        doc["buffers"] = [{"uri": f"/blob/{dynamic_sum}", "byteLength": offset}]
        text = json.dumps(doc, separators=(",", ":"))
        manifest = json.loads((tmp / "manifest.json").read_text(encoding="utf-8"))
        manifest["clip_box"] = clip_box
        manifest_text = json.dumps(manifest, separators=(",", ":"))
        (tmp / "manifest.json").write_text(manifest_text, encoding="utf-8")
        leak = private_in_text(text, private) + private_in_text(manifest_text, private)
        if leak:
            raise PackError(f"a private name is still in the pack of {gltf.name} ({leak} places). Nothing is written.")
        meta = {
            "id": pack_id, "format": PACK_FORMAT, "gltf": str(gltf), "bin": str(bin_path), "xml": str(files["xml"]) if files["xml"] else None,
            "part": side["part"], "box_min": [round(float(v), 4) for v in lo], "box_max": [round(float(v), 4) for v in hi],
            "meshes": mesh_count, "triangles": triangles, "materials": material_count,
            "textures": textures, "missing_textures": missing, "private_nodes_removed": len(hidden),
            "outline": outline.tolist(), "clips": [a.get("name", "") for a in doc.get("animations", [])],
            "bytes": offset + sum(fast_facts["chunk_bytes"]) + fast_facts["attached_bytes"], "fast": fast_facts,
            "sums": {gltf.name: file_sum(gltf), bin_path.name: file_sum(bin_path)},
            "seconds": None,
        }
        blob_path = CACHE / "blobs" / dynamic_sum[:2] / f"{dynamic_sum}.bin"
        if not blob_path.is_file():
            blob_path.parent.mkdir(parents=True, exist_ok=True)
            blob_tmp = blob_path.with_name(f"{blob_path.name}.{os.getpid()}.tmp")
            blob_tmp.write_bytes(dynamic_bytes)
            os.replace(blob_tmp, blob_path)
        (tmp / "dynamic.gltf").write_text(text, encoding="utf-8")
        meta["seconds"] = round(time.time() - t0, 2)
        (tmp / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    try:
        os.replace(tmp, out)
    except OSError:
        shutil.rmtree(tmp, ignore_errors=True)  # another member made the same pack in the same second
        if not (out / "meta.json").is_file():
            raise
    meta["dir"], meta["cached"] = str(out), False
    return meta


_PACK_TEXTURES = {}


def _pack_textures(pack_id):
    """Texture names and source files of a pack. Kept in memory: a page asks for hundreds in a second."""
    if pack_id not in _PACK_TEXTURES:
        meta_path = CACHE / "packs" / pack_id / "meta.json"
        if not re.fullmatch(r"[0-9a-f]{16}", pack_id) or not meta_path.is_file():
            raise PackError("pack not known")
        _PACK_TEXTURES[pack_id] = json.loads(meta_path.read_text(encoding="utf-8"))["textures"]
    return _PACK_TEXTURES[pack_id]


def _source_key(source):
    st = source.stat()
    return f"{source.stem}.{hashlib.sha1(f'{source}|{st.st_size}|{st.st_mtime_ns}'.encode()).hexdigest()[:12]}"


def small_texture(pack_id, name, edge, kind="png"):
    """Path of a copy of a texture, at most `edge` pixels long, as PNG (exact) or WebP (small, for the page).
    Made once, kept by size and time of the source. A normal map keeps more quality than a colour map."""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    if kind not in ("png", "webp"):
        raise PackError("kind must be png or webp")
    source = _pack_textures(pack_id).get(name)
    if source is None:
        raise PackError(f"texture {name} is not part of this pack")
    source = Path(source)
    target = CACHE / "tex" / str(edge) / f"{_source_key(source)}.{kind}"
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        with _TEXTURE_SLOTS:  # a page asks for hundreds at once; a few at a time keeps memory and the disk calm
            if not target.is_file():
                with Image.open(source) as im:
                    im.load()
                    if max(im.size) > edge:
                        scale = edge / max(im.size)
                        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.BOX)
                    tmp = target.with_name(f"{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
                    if kind == "png":
                        im.save(tmp, format="PNG", compress_level=1)
                    else:
                        im.save(tmp, format="WEBP", quality=92 if "_NORM" in source.stem.upper() else 85, method=2)
                os.replace(tmp, target)
    return target


_GZIP_LOCK = threading.Lock()


def gzipped(path):
    """Path of the gzip copy of a file, made once in the cache."""
    import gzip
    path = Path(path)
    st = path.stat()
    target = CACHE / "gz" / f"{hashlib.sha1(f'{path}|{st.st_size}|{st.st_mtime_ns}'.encode()).hexdigest()[:20]}.gz"
    if not target.is_file():
        with _GZIP_LOCK:
            if not target.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
                tmp.write_bytes(gzip.compress(path.read_bytes(), 6))
                os.replace(tmp, target)
    return target


def node_sums(meta):
    """Name -> short sum of the shape of each node of a pack ("several" where a name stands more than once)."""
    path = Path(meta["dir"]) / "node_sums.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def prune(keep_gb=1.5, keep_days=2.0):
    """Delete this tool's own old cache files, only inside the cache folder: packs not used for some days or the
    oldest above the size limit, then every piece that no remaining pack names, then old gzip copies and shots.
    Texture copies and sums stay (small, costly to make). Returns the number of packs removed."""
    def size_of(folder):
        return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())

    def pieces_of(folder):
        text = (folder / "manifest.json").read_text(encoding="utf-8") + (folder / "dynamic.gltf").read_text(encoding="utf-8")
        return set(re.findall(r"[0-9a-f]{40}", text))

    blob_size = lambda digest: (CACHE / "blobs" / digest[:2] / f"{digest}.bin").stat().st_size if (CACHE / "blobs" / digest[:2] / f"{digest}.bin").is_file() else 0
    packs = []
    for folder in (CACHE / "packs").glob("*"):
        if re.fullmatch(r"[0-9a-f]{16}", folder.name) and folder.is_dir():
            good = (folder / "manifest.json").is_file() and (folder / "dynamic.gltf").is_file() and '"format":3' in (folder / "manifest.json").read_text(encoding="utf-8")[:4000]
            used = max((f.stat().st_atime for f in folder.iterdir()), default=0)
            packs.append((used if good else 0, folder, pieces_of(folder) if good else set()))
    packs.sort(key=lambda item: item[0], reverse=True)
    kept, total, removed, now = set(), 0, 0, time.time()
    for used, folder, pieces in packs:
        extra = sum(blob_size(d) for d in pieces - kept) + size_of(folder)
        if not used or now - used > keep_days * 86400 or total + extra > keep_gb * 1e9:
            shutil.rmtree(folder, ignore_errors=True)
            _PACK_TEXTURES.pop(folder.name, None)
            removed += 1
        else:
            total += extra
            kept |= pieces
    for blob in (CACHE / "blobs").glob("*/*.bin"):
        if blob.stem not in kept and now - blob.stat().st_mtime > 600:
            blob.unlink(missing_ok=True)
    for copy in (CACHE / "gz").glob("*.gz"):
        if now - max(copy.stat().st_atime, copy.stat().st_mtime) > 86400:
            copy.unlink(missing_ok=True)
    return removed


def texture_keys(pack_id):
    """A key for each texture of a pack that changes when the source file changes. The page loads by key, so the
    same file serves OLD and NEW, and a saved texture is seen as new."""
    return {name: _source_key(Path(source)) for name, source in _pack_textures(pack_id).items()}


def texture_bundle(pack_id, names, edge):
    """Many WebP copies in one answer: count, then length and bytes of each, in the order asked."""
    if len(names) > 64:
        raise PackError("at most 64 textures in one bundle")
    blobs = [small_texture(pack_id, name, edge, "webp").read_bytes() for name in names]
    return len(blobs).to_bytes(4, "little") + b"".join(len(b).to_bytes(4, "little") + b for b in blobs)


def texture_colors(pack_id, wait=False):
    """Mean colour of each texture of a pack, 0 to 1, for the coarse first picture. Only the ones that are
    known already unless `wait`; the rest are worked out by warm()."""
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    out = {}
    for name, source in _pack_textures(pack_id).items():
        source = Path(source)
        note = CACHE / "avg" / f"{_source_key(source)}.json"
        if note.is_file():
            out[name] = json.loads(note.read_text())
        elif wait:
            with _TEXTURE_SLOTS, Image.open(source) as im:
                im.draft("RGB", (64, 64))
                pixel = im.convert("RGBA").resize((1, 1), Image.BOX).getpixel((0, 0))
            out[name] = [round(c / 255, 4) for c in pixel]
            note.parent.mkdir(parents=True, exist_ok=True)
            tmp = note.with_name(f"{note.name}.{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(out[name]))
            os.replace(tmp, note)
    return out


_WARMING = set()


def warm(pack_id, edges=(512,)):
    """In the background: mean colours, then the WebP copies a page will ask for. Once for each pack."""
    if (pack_id, edges) in _WARMING:
        return
    _WARMING.add((pack_id, edges))

    def work():
        try:
            texture_colors(pack_id, wait=True)
            for edge in edges:
                for name in _pack_textures(pack_id):
                    small_texture(pack_id, name, edge, "webp")
        except Exception:      # a missing source shows up when the page asks for it
            pass
    threading.Thread(target=work, daemon=True).start()


# ---------------------------------------------------------------- state: visibility rules and poses

def _machine(state):
    from .behaviour import Machine
    values = {}
    for key, entry in CONFIG['states'].items():
        for name, scale in entry['variables'].items():
            values[name.upper()] = state[key] * float(scale)
    return Machine(values)


def evaluate_state(meta, state):
    """Hidden nodes and pose of each animation for a state, from the behaviour XML of the model.

    Returns {"hidden": [node names], "poses": {clip: 0..1}, "warnings": [...], "rules": n}. A rule that this
    tool cannot run is named in the warnings; its node stays shown and its clip stays at rest.
    """
    if not meta.get("xml"):
        return {"hidden": [], "poses": {}, "rules": 0, "not_drawn": [],
                "warnings": ["no behaviour XML found for this model: every state is drawn at once"]}
    text = Path(meta["xml"]).read_text(encoding="utf-8")
    machine = _machine(state)
    hidden, poses, warnings, rules = [], {}, [], 0
    unescape = lambda s: s.replace("&gt;", ">").replace("&lt;", "<").replace("&amp;", "&")
    for match in re.finditer(r'<Component ID="([^"]*)"(?:\s+Node="([^"]*)")?[^>]*>\s*<Visibility>\s*<Parameter>\s*<Code>(.*?)</Code>', text, re.S):
        rules += 1
        node = match[2] or match[1]
        try:
            stack = machine.run(unescape(match[3]))
            if not stack[-1]:
                hidden.append(node)
        except Exception as error:  # the RPN tool refuses what it does not know; say so, do not guess
            warnings.append(f"visibility of {node}: {type(error).__name__} {error}")
    for match in re.finditer(r"<ANIM_NAME>([^<]+)</ANIM_NAME>\s*<ANIM_LENGTH>([^<]+)</ANIM_LENGTH>\s*<ANIM_CODE>(.*?)</ANIM_CODE>", text, re.S):
        rules += 1
        try:
            value = float(machine.run(unescape(match[3]))[-1])
            poses[match[1]] = round(min(1.0, max(0.0, value / float(match[2]))), 5)
        except Exception as error:
            warnings.append(f"pose of {match[1]}: {type(error).__name__} {error}")
    # Models that the simulator attaches to a node (seats, lamps, gates) are separate files. This tool does not
    # draw them yet: say it first and loud, a part that is silently absent reads as a fault of the model.
    attached = re.findall(r'<ModelAttachment\s+id="([^"]+)"', text)
    private_now = private_patterns()
    not_drawn = sorted(a if not private_in_text(a, private_now) else "one more" for a in set(attached))
    if not_drawn:
        warnings.insert(0, f"NOT DRAWN: {len(not_drawn)} attached models of {Path(meta['xml']).name}: {', '.join(not_drawn)}")
    if not rules:
        warnings.append(f"{Path(meta['xml']).name} holds no rule this tool can read")
    private = private_patterns()
    clean = lambda s: not private_in_text(s, private)
    return {"hidden": sorted(n for n in set(hidden) if clean(n)), "poses": {k: v for k, v in poses.items() if clean(k)},
            "warnings": [w for w in warnings if clean(w)], "rules": rules, "not_drawn": not_drawn}


def part_box(meta):
    return meta["box_min"], meta["box_max"]


def resolve(short):
    """Full spec and the packs of both sides, from a short spec. A camera {"sim": TITLE} is a saved camera of the
    simulator, read from the cameras.cfg of the new model's package."""
    if "new" not in short or not isinstance(short["new"], dict):
        raise view_spec.SpecError("the spec needs new: {dir, model}")
    sides = {}
    for key in ("new", "old"):
        if short.get(key):
            side = {"part": "all", "paint": "", "base": "", **short[key]}
            sides[key] = build(side)
    camera = short.get("camera")
    if isinstance(camera, dict) and "sim" in camera:
        if set(camera) != {"sim"}:
            raise view_spec.SpecError('a simulator camera is {"sim": TITLE} and nothing else')
        try:
            short = {**short, "camera": simcams.as_spec_camera(simcams.find(sim_cameras(sides["new"], short["new"]), str(camera["sim"])))}
        except simcams.CameraError as error:
            raise view_spec.SpecError(str(error))
    full = view_spec.resolve(short, box=part_box(sides["new"]), points=sides["new"].get("outline"))
    return full, sides


def sim_cameras(meta, side):
    """The saved simulator cameras that belong to a pack's model (its package, or its base)."""
    cfg = simcams.find_cfg(meta["gltf"], allowed(side["base"]) if side.get("base") else None)
    return simcams.read(allowed(cfg)) if cfg else []
