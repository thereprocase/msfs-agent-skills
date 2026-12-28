"""The fast form of a pack: static parts merged by material, quantized, and cut into chunks that stream.

What it writes into the pack folder:
  manifest.json   materials, groups, node names, chunk list, the grid of the quantized places
  chunk_0.bin     the largest triangles of every group: a coarse but true picture after one small file
  chunk_N.bin     the rest, in order, a few MB each
  dynamic.gltf/.bin   what moves or can be hidden (animated, skinned, under a visibility rule), as glTF without textures

A static triangle stays where it is in the model: vertices are baked into the frame of the aircraft, places are
16 bit on a grid of the piece (step a power of two, at most .33 mm for a piece as long as the aircraft; printed in
the manifest), normals 8 bit, UV 32 bit float.
Each triangle keeps the number of its node, so that the page can name, hide or isolate a part.
"""
import hashlib
import json
import math
import os
import re
from pathlib import Path

import numpy as np

FIRST_CHUNK_TRIANGLES = 70_000
TEXTURE_SLOTS = (("map", ("pbrMetallicRoughness", "baseColorTexture")), ("normalMap", ("normalTexture",)),
                 ("ormMap", ("pbrMetallicRoughness", "metallicRoughnessTexture")), ("aoMap", ("occlusionTexture",)),
                 ("emissiveMap", ("emissiveTexture",)))


def dynamic_nodes(doc, xml_text):
    """Indices of nodes that can move or vanish: animation targets, nodes under a visibility rule, skinned
    meshes, and everything below them."""
    nodes = doc["nodes"]
    marked = {c["target"]["node"] for a in doc.get("animations", []) for c in a["channels"] if "node" in c["target"]}
    marked |= {i for i, n in enumerate(nodes) if "skin" in n}
    for skin in doc.get("skins", []):
        marked |= set(skin["joints"])
    if xml_text:
        ruled = set()
        for match in re.finditer(r'<Component ID="([^"]*)"(?:\s+Node="([^"]*)")?[^>]*>\s*<Visibility>', xml_text):
            ruled.add(match[2] or match[1])
        marked |= {i for i, n in enumerate(nodes) if n.get("name") in ruled}
    else:
        return set(range(len(nodes)))      # no rules known: nothing may be baked
    out, stack = set(), list(marked)
    while stack:
        i = stack.pop()
        if i not in out:
            out.add(i)
            stack.extend(nodes[i].get("children", ()))
    return out


def material_entry(doc, index, image_names):
    """What the page needs to build one material, with texture file names in place of indices."""
    m = doc["materials"][index]
    pbr = m.get("pbrMetallicRoughness", {})
    entry = {"name": m.get("name", f"material_{index}"), "color": pbr.get("baseColorFactor", [1, 1, 1, 1]),
             "metalness": pbr.get("metallicFactor", 1), "roughness": pbr.get("roughnessFactor", 1),
             "emissive": m.get("emissiveFactor", [0, 0, 0]), "alphaMode": m.get("alphaMode", "OPAQUE"),
             "alphaCutoff": m.get("alphaCutoff", 0.5), "doubleSided": bool(m.get("doubleSided")),
             "normalScale": m.get("normalTexture", {}).get("scale", 1), "extensions": m.get("extensions", {}), "textures": {}}
    for slot, path in TEXTURE_SLOTS:
        info = m
        for key in path:
            info = info.get(key, {}) if isinstance(info, dict) else {}
        if isinstance(info, dict) and "index" in info:
            entry["textures"][slot] = image_names[doc["textures"][info["index"]]["source"]]
    return entry


def build(doc, blob, world, out, store, read_accessor, xml_text, grid_min, grid_max, image_names):
    """Write the fast form of the cut document `doc` (after build() gave its lists new numbers) into `out`.
    Returns the facts for meta.json. `doc` is changed: static meshes leave it, it becomes the dynamic glTF."""
    nodes = doc["nodes"]
    dynamic = dynamic_nodes(doc, xml_text)
    groups, group_of = [], {}
    parts = {}          # group -> list of (positions, normals, uv or None, triangles, node id)
    node_names, node_id_of = [], {}
    static_triangles = 0
    for i, node in enumerate(nodes):
        if "mesh" not in node or i in dynamic or world[i] is None:
            continue
        mesh = doc["meshes"][node["mesh"]]
        if any(p.get("mode", 4) != 4 or "indices" not in p or "NORMAL" not in p["attributes"] for p in mesh["primitives"]):
            dynamic.add(i)
            continue
        role = "neighbour" if node.get("extras", {}).get("view_role") == "neighbour" else "subject"
        rotation = world[i][:3, :3]
        normal_matrix = np.linalg.inv(rotation).T
        flip = np.linalg.det(rotation) < 0
        name = node.get("name", f"node_{i}")
        if name not in node_id_of:
            node_id_of[name] = len(node_names)
            node_names.append(name)
        for prim in mesh["primitives"]:
            key = (prim.get("material", -1), role)
            if key not in group_of:
                group_of[key] = len(groups)
                groups.append({"material": key[0], "role": role})
            tri = read_accessor(doc, blob, prim["indices"]).reshape(-1, 3).astype(np.int64)
            used, inverse = np.unique(tri.reshape(-1), return_inverse=True)
            tri = inverse.reshape(-1, 3)
            if flip:
                tri = tri[:, ::-1]
            position = read_accessor(doc, blob, prim["attributes"]["POSITION"])[used].astype(np.float64) @ rotation.T + world[i][:3, 3]
            normal = read_accessor(doc, blob, prim["attributes"]["NORMAL"])[used].astype(np.float64) @ normal_matrix.T
            normal /= np.maximum(1e-12, np.linalg.norm(normal, axis=1, keepdims=True))
            uv = read_accessor(doc, blob, prim["attributes"]["TEXCOORD_0"])[used].astype(np.float32) if "TEXCOORD_0" in prim["attributes"] else None
            parts.setdefault(group_of[key], []).append((position, normal, uv, tri, node_id_of[name]))
            static_triangles += len(tri)
        node.pop("mesh")

    # One geometry for each group, then the split into chunks.
    merged = []
    for g, items in sorted(parts.items()):
        offset, positions, normals, uvs, tris, ids = 0, [], [], [], [], []
        has_uv = all(item[2] is not None for item in items)
        for position, normal, uv, tri, node_id in items:
            positions.append(position)
            normals.append(normal)
            if has_uv:
                uvs.append(uv)
            tris.append(tri + offset)
            ids.append(np.full(len(tri), node_id, np.uint32))
            offset += len(position)
        position = np.concatenate(positions)
        tri = np.concatenate(tris)
        edge1, edge2 = position[tri[:, 1]] - position[tri[:, 0]], position[tri[:, 2]] - position[tri[:, 0]]
        area = np.linalg.norm(np.cross(edge1, edge2), axis=1)
        merged.append({"group": g, "position": position, "normal": np.concatenate(normals), "uv": np.concatenate(uvs) if has_uv else None,
                       "tri": tri, "ids": np.concatenate(ids), "area": area})

    def store_blob(raw):
        digest = hashlib.sha1(raw).hexdigest()
        target = store / digest[:2] / f"{digest}.bin"
        if not target.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
            tmp.write_bytes(raw)
            os.replace(tmp, target)
        return digest

    def encode(place, normal, uv, tri):
        """Bytes of one geometry and its facts. It has its own grid, from its own size alone: a step that is a power
        of two and an origin on that step. So the bytes do not change when something else in the model does."""
        low = place.min(0)
        step = 2.0 ** max(-20, math.ceil(math.log2(max(float((place.max(0) - low).max()), 1e-9) / 65534)))
        origin = np.floor(low / step) * step
        q = np.clip(np.rint((place - origin) / step), 0, 65535).astype(np.uint16)
        n = np.clip(np.rint(normal * 127), -127, 127).astype(np.int8)
        blocks = [np.concatenate([q, np.zeros((len(q), 1), np.uint16)], axis=1).tobytes(),
                  np.concatenate([n, np.zeros((len(n), 1), np.int8)], axis=1).tobytes()]
        if uv is not None:
            blocks.append(np.ascontiguousarray(uv).tobytes())
        wide = len(place) > 65535
        index = tri.astype(np.uint32 if wide else np.uint16).tobytes()
        blocks.append(index + b"\0" * ((-len(index)) % 4))
        return b"".join(blocks), {"vertices": int(len(place)), "triangles": int(len(tri)), "uv": uv is not None, "wide": bool(wide),
                                  "origin": origin.tolist(), "step": step}

    def piece(m, pick, alone):
        """One piece: the triangles `pick` of a merged group with only the vertices they use. `alone`: stored by the
        sum of its content, so that the same triangles of OLD and NEW are one file and a page loads them once."""
        tri = m["tri"][pick]
        used, inverse = np.unique(tri.reshape(-1), return_inverse=True)
        raw, facts = encode(m["position"][used], m["normal"][used], m["uv"][used] if m["uv"] is not None else None, inverse.reshape(-1, 3))
        local, local_ids = np.unique(m["ids"][pick], return_inverse=True)
        raw += local_ids.astype(np.uint32).tobytes()
        facts.update({"group": m["group"], "nodes": [node_names[k] for k in local], "bytes": len(raw)})
        if alone:
            facts["hash"] = store_blob(raw + json.dumps([facts["origin"], facts["step"], facts["nodes"]]).encode("utf-8"))
            # the stored file is the geometry only; names and grid stand in the manifest
            target = store / facts["hash"][:2] / f"{facts['hash']}.bin"
            if target.stat().st_size != len(raw):
                tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
                tmp.write_bytes(raw)
                os.replace(tmp, target)
        return facts, raw

    def bundle(items):
        """Many pieces in one file: each gets its offset."""
        offset, raws = 0, []
        for facts, raw in items:
            facts["offset"] = offset
            raws.append(raw)
            offset += len(raw)
        return store_blob(b"".join(raws)), offset

    chunks = []
    if merged:
        all_area = np.concatenate([m["area"] for m in merged])
        # The coarse first chunk: every triangle above an area limit, all in ONE file, for a picture after one request.
        cut = 2.0 ** -30
        while (all_area > cut).sum() > FIRST_CHUNK_TRIANGLES:
            cut *= 2
        first, rest = [], []
        for m in merged:
            big = m["area"] > cut
            if big.any():
                first.append(piece(m, np.flatnonzero(big), alone=False))
            small = np.flatnonzero(~big)
            for start in range(0, len(small), 250_000):
                rest.append(piece(m, small[start:start + 250_000], alone=True)[0])
        if first:
            digest, size = bundle(first)
            chunks.append({"blob": digest, "bytes": size, "pieces": [f for f, _ in first]})
        if rest:
            chunks.append({"pieces": rest, "bytes": sum(q["bytes"] for q in rest)})

    # Moving parts that are rigid (a mesh under a node that moves or can be hidden, no skin): the same quantized form,
    # in the frame of their node, all in one file. The page hangs each under its node of the dynamic glTF.
    attached_items, attached_triangles = [], 0
    for i, node in enumerate(nodes):
        if "mesh" not in node or "skin" in node:
            continue
        mesh = doc["meshes"][node["mesh"]]
        if any(p.get("mode", 4) != 4 or "indices" not in p or "NORMAL" not in p["attributes"] for p in mesh["primitives"]):
            continue
        for prim in mesh["primitives"]:
            tri = read_accessor(doc, blob, prim["indices"]).reshape(-1, 3).astype(np.int64)
            used, inverse = np.unique(tri.reshape(-1), return_inverse=True)
            normal = read_accessor(doc, blob, prim["attributes"]["NORMAL"])[used].astype(np.float64)
            normal /= np.maximum(1e-12, np.linalg.norm(normal, axis=1, keepdims=True))
            uv = read_accessor(doc, blob, prim["attributes"]["TEXCOORD_0"])[used].astype(np.float32) if "TEXCOORD_0" in prim["attributes"] else None
            raw, facts = encode(read_accessor(doc, blob, prim["attributes"]["POSITION"])[used].astype(np.float64), normal, uv, inverse.reshape(-1, 3))
            facts.update({"node": i, "material": prim.get("material", -1), "bytes": len(raw)})
            attached_items.append((facts, raw))
            attached_triangles += len(tri)
        node.pop("mesh")
    attached = None
    if attached_items:
        digest, size = bundle(attached_items)
        attached = {"blob": digest, "bytes": size, "pieces": [f for f, _ in attached_items]}

    materials = [material_entry(doc, k, image_names) for k in range(len(doc.get("materials", [])))]

    # What is left is the dynamic glTF: no textures, each material numbered so that the page can share its own.
    dynamic_triangles = attached_triangles
    for node in nodes:
        if "mesh" in node:
            for p in doc["meshes"][node["mesh"]]["primitives"]:
                if "indices" in p:
                    dynamic_triangles += doc["accessors"][p["indices"]]["count"] // 3
    for k, m in enumerate(doc.get("materials", [])):
        stripped = {"name": m.get("name", ""), "extras": {"view_material": k}}
        doc["materials"][k] = stripped
    for key in ("textures", "images", "samplers"):
        doc.pop(key, None)
    manifest = {
        "format": 3,
        "materials": materials, "groups": groups, "nodes": node_names, "chunks": chunks,
        "dynamic": "dynamic.gltf" if dynamic_triangles else None, "attached": attached,
        "static_triangles": static_triangles, "dynamic_triangles": dynamic_triangles,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, separators=(",", ":")), encoding="utf-8")
    return {"static_triangles": static_triangles, "dynamic_triangles": dynamic_triangles, "chunks": len(chunks),
            "chunk_bytes": [c["bytes"] for c in chunks], "groups": len(groups),
            "attached_bytes": attached["bytes"] if attached else 0,
            "grid_step_mm": round(1000 * max((q["step"] for c in chunks for q in c["pieces"]), default=0), 4)}
