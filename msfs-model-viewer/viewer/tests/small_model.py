"""A small model for tests that need a page but not an aircraft: a floor and six boxes, 84 triangles, no textures.

    python -X utf8 -B small_model.py [FOLDER]      writes FOLDER/common/model/small.gltf and prints the folder

The touch tests use it, so that a browser without the card draws a frame in milliseconds and leaves the PC alone.
"""
import json
import struct
import sys
from pathlib import Path

BOXES = [  # centre, size (metres), colour
    ((0.0, -0.05, 0.0), (4.0, 0.1, 4.0), (0.45, 0.5, 0.42)),
    ((0.0, 0.5, 0.0), (1.0, 1.0, 1.0), (0.85, 0.7, 0.2)),
    ((1.3, 0.25, 0.6), (0.5, 0.5, 0.5), (0.7, 0.2, 0.2)),
    ((-1.2, 0.4, -0.5), (0.4, 0.8, 0.4), (0.2, 0.4, 0.7)),
    ((0.4, 0.15, 1.5), (0.3, 0.3, 0.3), (0.8, 0.8, 0.8)),
    ((-0.6, 0.1, 1.2), (0.6, 0.2, 0.2), (0.3, 0.6, 0.3)),
    ((0.9, 0.9, -1.2), (0.2, 1.8, 0.2), (0.6, 0.6, 0.65)),
]
FACES = [((1, 0, 0), (0, 1, 0), (0, 0, 1)), ((-1, 0, 0), (0, 0, 1), (0, 1, 0)), ((0, 1, 0), (0, 0, 1), (1, 0, 0)),
         ((0, -1, 0), (1, 0, 0), (0, 0, 1)), ((0, 0, 1), (1, 0, 0), (0, 1, 0)), ((0, 0, -1), (0, 1, 0), (1, 0, 0))]


# For the section cut: a box with a 2 mm wall (outer and inner skin in one part), a part inside it, a shell
# that is open on one side, and a plain solid. (name, centre, [(size, skipped face or None, offset)])
CUT_PARTS = [
    ("wall box", (0.0, 0.2, 0.0), [((0.2, 0.2, 0.2), None, (0, 0, 0)), ((0.196, 0.196, 0.196), None, (0, 0, 0))]),
    ("inner part", (0.0, 0.2, 0.0), [((0.05, 0.05, 0.05), None, (0, 0, 0))]),
    ("open shell", (0.0, 0.2, 0.4), [((0.1, 0.1, 0.1), 4, (0, 0, 0))]),          # the face toward +z is missing
    ("solid", (0.0, 0.2, -0.4), [((0.1, 0.1, 0.1), None, (0, 0, 0))]),
]


def _shell(size, skip=None, offset=(0, 0, 0)):
    positions, normals, indices = [], [], []
    for f, (normal, u, v) in enumerate(FACES):
        if f == skip:
            continue
        first = len(positions)
        for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            positions.append([(normal[i] + su * u[i] + sv * v[i]) * size[i] / 2 + offset[i] for i in range(3)])
            normals.append(normal)
        indices += [first, first + 1, first + 2, first, first + 2, first + 3]
    return positions, normals, indices


def write(folder, parts=None, name="small"):
    """parts: None for the floor and boxes, or a list such as CUT_PARTS."""
    model = Path(folder) / "common" / "model"
    model.mkdir(parents=True, exist_ok=True)
    blob, views, accessors, meshes, nodes, materials = b"", [], [], [], [], []
    if parts is None:
        parts = [("floor" if k == 0 else f"box {k}", centre, [(size, None, (0, 0, 0))]) for k, (centre, size, _) in enumerate(BOXES)]
    for k, (node_name, centre, shells) in enumerate(parts):
        colour = BOXES[k % len(BOXES)][2]
        positions, normals, indices = [], [], []
        for size, skip, offset in shells:
            p, n, i = _shell(size, skip, offset)
            indices += [v + len(positions) for v in i]
            positions += p
            normals += n
        first = len(accessors)
        for data in (positions, normals):
            raw = b"".join(struct.pack("<3f", *row) for row in data)
            views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw)})
            entry = {"bufferView": len(views) - 1, "componentType": 5126, "count": len(data), "type": "VEC3"}
            if data is positions:
                entry["min"] = [min(p[i] for p in data) for i in range(3)]
                entry["max"] = [max(p[i] for p in data) for i in range(3)]
            accessors.append(entry)
            blob += raw
        raw = struct.pack(f"<{len(indices)}H", *indices)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw)})
        accessors.append({"bufferView": len(views) - 1, "componentType": 5123, "count": len(indices), "type": "SCALAR"})
        blob += raw
        materials.append({"name": f"plain {k}", "pbrMetallicRoughness": {"baseColorFactor": [*colour, 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.7}})
        meshes.append({"name": f"box {k}", "primitives": [{"attributes": {"POSITION": first, "NORMAL": first + 1}, "indices": first + 2, "material": k}]})
        nodes.append({"name": node_name, "mesh": k, "translation": list(centre)})
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": list(range(len(nodes)))}], "nodes": nodes, "meshes": meshes,
           "materials": materials, "accessors": accessors, "bufferViews": views, "buffers": [{"uri": f"{name}.bin", "byteLength": len(blob)}]}
    (model / f"{name}.bin").write_bytes(blob)
    (model / f"{name}.gltf").write_text(json.dumps(doc), encoding="utf-8")
    return Path(folder)


if __name__ == "__main__":
    print(write(sys.argv[1] if len(sys.argv) > 1 else "sample"))
