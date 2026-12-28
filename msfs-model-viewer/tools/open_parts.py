"""List every part of a model that is not a closed body: a side is missing, so the part is invisible from there.

    python -X utf8 tools/open_parts.py MODEL.gltf [MODEL.gltf ...] --out OUT.csv

A closed body has no open edge, and its faces, added as arrows of their size, cancel. What is left over is the size of the
missing side (a lower bound: two missing sides that face each other cancel too, their open edges still show).
Double-sided materials and glass are named, not counted.
"""
import argparse
import csv
import json
import os
import re
import sys

import numpy as np

CT = {5126: np.float32, 5123: np.uint16, 5125: np.uint32, 5121: np.uint8}
WIDE = {"SCALAR": 1, "VEC3": 3}
WELD = 2e-5         # metres


def measure(tri):
    """(surface, missing side, open edge length in square metres and metres) of triangles (n, 3, 3) in metres."""
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]) / 2
    _, spot = np.unique(np.round(tri.reshape(-1, 3) / WELD).astype(np.int64), axis=0, return_inverse=True)
    t = spot.reshape(-1, 3)
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    long = np.linalg.norm(np.concatenate([tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 1], tri[:, 0] - tri[:, 2]]), axis=1)
    use = e[:, 0] != e[:, 1]
    e, long = e[use], long[use]
    top = int(spot.max()) + 1
    way, first, back = np.unique(np.minimum(e[:, 0], e[:, 1]).astype(np.int64) * top + np.maximum(e[:, 0], e[:, 1]), return_index=True, return_inverse=True)
    net = np.zeros(len(way))
    np.add.at(net, back.ravel(), np.where(e[:, 0] < e[:, 1], 1, -1))
    return np.linalg.norm(cross, axis=1).sum(), np.linalg.norm(cross.sum(0)), long[first][net != 0].sum()


def parts(path):
    g = json.load(open(path, encoding="utf-8"))
    from pathlib import Path
    directory = Path(path).resolve().parent
    buf = (directory / g["buffers"][0]["uri"]).resolve()
    if len(g["buffers"]) != 1 or buf.parent != directory:
        raise ValueError("Expected one external buffer beside the model")
    raw = np.memmap(buf, np.uint8, "r")

    def acc(i):
        a = g["accessors"][i]
        v = g["bufferViews"][a["bufferView"]]
        t, n = np.dtype(CT[a["componentType"]]), WIDE[a["type"]]
        return np.ndarray((a["count"], n), t, raw, v.get("byteOffset", 0) + a.get("byteOffset", 0), (v.get("byteStride", t.itemsize * n), t.itemsize))

    for n in g["nodes"]:
        if "mesh" not in n:
            continue
        tri, note = [], set()
        for q in g["meshes"][n["mesh"]]["primitives"]:
            m = g["materials"][q["material"]] if "material" in q else {}
            if m.get("doubleSided"):
                note.add("double-sided")
            elif re.search("glass|plexi|decal", m.get("name", ""), re.I):
                note.add("glass or decal")
            else:
                tri.append(acc(q["attributes"]["POSITION"])[acc(q["indices"]).ravel()].astype(float).reshape(-1, 3, 3))
        yield n.get("name", "?"), np.concatenate(tri) if tri else np.zeros((0, 3, 3)), " ".join(sorted(note))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("models", nargs="+")
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    rows, count = [], 0
    for path in a.models:
        for name, tri, note in parts(path):
            if not len(tri):
                continue
            count += 1
            full, gone, edge = measure(tri)
            if edge > .00127:
                rows.append([os.path.basename(path), name, len(tri), round(full, 8), round(gone, 8), round(100 * gone / max(full, 1e-9)), round(edge, 6), note])
    rows.sort(key=lambda r: -r[4])
    with open(a.out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["model", "part", "triangles", "surface_sq_m", "missing_side_sq_m", "missing_percent", "open_edge_m", "note"])
        w.writerows(rows)
    print(count, "parts,", len(rows), "not closed,", sum(r[4] > .001 for r in rows), "with more than 0.001 sq m missing")
    return 0 if count else 2


if __name__ == "__main__":
    sys.exit(main())
