"""List parts whose near side has no face, so that a person looks through them.

    blender -b --factory-startup --python tools/one_sided.py -- MODEL.gltf OUT.csv [BOX]

The simulator draws a one-sided face only from its front. Sight lines leave many head positions; a line that meets the back
of a face before any front sees a hole. What lies behind does not matter: an invisible part is a fault with or without sky
behind it. Size is the largest hole of the part from one head position, in square metres of the insides that show and in degrees
across. Rest pose of one model. Glass and decals are skipped by material name.
Exit 1 on a hole above LIMIT_DEG. Read the CSV and inspect the location.
"""
import collections
import csv
from pathlib import Path
from itertools import product
import json
import os
import re
import sys

import numpy as np

LIMIT_DEG = .5          # half a degree: about the width of a pencil at arm's length
SKIP = .001             # a front face nearer than this behind the hole closes it for the eye
RAYS = 20000
CT = {5126: np.float32, 5123: np.uint16, 5125: np.uint32, 5121: np.uint8}
WIDE = {"SCALAR": 1, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def matrix(n):
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    m = np.eye(4)
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    m[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                          [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * np.array(n.get("scale", [1, 1, 1]))
    m[:3, 3] = n.get("translation", [0, 0, 0])
    return m


def load(path, hidden=(), root=np.eye(4)):
    """Triangles by node and material in the world, and the world place of each node. Skins stand in their rest pose."""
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
        t = np.dtype(CT[a["componentType"]])
        n = WIDE[a["type"]]
        return np.ndarray((a["count"], n), t, raw, v.get("byteOffset", 0) + a.get("byteOffset", 0), (v.get("byteStride", t.itemsize * n), t.itemsize))

    world, show = {}, []

    def walk(i, m):
        n = g["nodes"][i]
        if n.get("name") in hidden:
            return
        world[i] = m @ matrix(n)
        show.append(i)
        for c in n.get("children", []):
            walk(c, world[i])

    for r in g["scenes"][0]["nodes"]:
        walk(r, root)
    out = []
    for i in show:
        n = g["nodes"][i]
        if "mesh" not in n:
            continue
        for q in g["meshes"][n["mesh"]]["primitives"]:
            mat = g["materials"][q["material"]] if "material" in q else {}
            at = q["attributes"]
            v = np.c_[acc(at["POSITION"]).astype(float), np.ones(g["accessors"][at["POSITION"]]["count"])]
            if "skin" in n and "JOINTS_0" in at:
                s = g["skins"][n["skin"]]
                inv = acc(s["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1).astype(float)
                bone = np.array([world.get(j, np.eye(4)) @ b for j, b in zip(s["joints"], inv)])
                w = acc(at["WEIGHTS_0"]).astype(float)
                w /= w.sum(1)[:, None]
                v = np.einsum("nk,nkij,nj->ni", w, bone[acc(at["JOINTS_0"])], v)
            else:
                v = v @ world[i].T
            out.append((n.get("name", "?"), mat.get("name", "-"), bool(mat.get("doubleSided")), v[acc(q["indices"]).ravel(), :3].reshape(-1, 3, 3)))
    return out, {n.get("name"): world[i] for i, n in enumerate(g["nodes"]) if i in world}


def heads(boxes):
    for name, box in boxes.items():
        low, high, steps = box["min"], box["max"], box["steps"]
        if not len(low) == len(high) == len(steps) == 3 or any(
                not isinstance(k, int) or k < 1 or a > b or not np.isfinite([a, b]).all()
                for a, b, k in zip(low, high, steps)):
            raise ValueError("Expected three ordered metre ranges and positive sample counts")
        yield name, product(*(np.linspace(a, b, k) for a, b, k in zip(low, high, steps)))


def main(model, out, what=None):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "viewer"))
    from view.settings import CONFIG
    boxes = CONFIG["head_boxes"]
    if what:
        boxes = {what: boxes[what]}
    parts, _ = load(model)
    parts = [p for p in parts if not re.search("glass|plexi|decal|shadow", p[1], re.I)]
    if not parts:
        raise SystemExit("No solid parts to inspect")
    tri = np.concatenate([p[3] for p in parts])
    owner = np.concatenate([np.full(len(p[3]), i, np.int32) for i, p in enumerate(parts)])
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(normal, axis=1)
    keep = size > 1e-12
    tri, owner, normal = tri[keep], owner[keep], normal[keep] / size[keep][:, None]
    if not len(tri):
        raise SystemExit("No non-degenerate triangles")
    both = np.array([p[2] for p in parts])
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromPolygons(tri.reshape(-1, 3).tolist(), np.arange(len(tri) * 3).reshape(-1, 3).tolist(), all_triangles=True)
    i = np.arange(RAYS) + .5
    phi, theta = np.arccos(1 - 2 * i / RAYS), np.pi * (1 + 5 ** .5) * i
    rays = np.c_[np.cos(theta) * np.sin(phi), np.cos(phi), np.sin(theta) * np.sin(phi)]
    solid = 4 * np.pi / RAYS
    best, used = {}, collections.Counter()
    for room, points in heads(boxes):
        for e in points:
            holes, near = [], 0
            for d in rays:
                o, ray, first, seen, dist = Vector(e), Vector(d.tolist()), None, None, 0.
                for _ in range(16):
                    spot, _n, j, t = tree.ray_cast(o, ray)
                    if spot is None:
                        break
                    dist += t
                    near += first is None and t < .03
                    if both[owner[j]] or normal[j] @ d < 0:
                        seen = owner[j]
                        break
                    if first is None:
                        first = (owner[j], dist, max(-(normal[j] @ -d), .1), spot)
                    o = spot + ray * 2e-5
                    dist += 2e-5
                if first is not None and (seen is None or dist - first[1] > SKIP):
                    holes.append((first, seen))
            if len(holes) > .3 * RAYS or near > .08 * RAYS:     # the head is inside a solid part
                continue
            used[room] += 1
            sums = collections.defaultdict(lambda: [0, 0., collections.Counter(), []])
            for (p, t, c, spot), seen in holes:
                s = sums[parts[p][0]]
                s[0] += 1
                s[1] += solid * t * t / c
                s[2]["sky" if seen is None else parts[seen][0]] += 1
                s[3].append(spot)
            for name, (count, area, behind, spots) in sums.items():
                row = best.setdefault(name, {"heads": 0, "rays": 0, "rooms": collections.Counter()})
                row["heads"] += 1
                row["rooms"][room] += 1
                if count > row["rays"]:
                    m = np.median(np.array(spots), 0)
                    row.update(rays=count, area=area, deg=2 * np.degrees(np.sqrt(count * solid / np.pi)), eye=e, behind=behind.most_common(2), spot=m)
    station = lambda p: " ".join(f"{x:.5f}" for x in p)
    rows = sorted(best.items(), key=lambda r: -r[1]["rays"])
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["part", "largest_hole_degrees", "insides_seen_m2", "head_positions", "rooms", "hole_xyz_m", "eye_xyz_m", "shows_instead"])
        for name, r in rows:
            w.writerow([name, "%.2f" % r["deg"], "%.8f" % r["area"], r["heads"], " ".join(f"{k}:{v}" for k, v in r["rooms"].items()), station(r["spot"]),
                        station(r["eye"]), "; ".join(k for k, _ in r["behind"])])
    bad = [name for name, r in rows if r["deg"] > LIMIT_DEG]
    print("heads", dict(used), "triangles", len(tri), "| parts with a hole", len(rows), "| over", LIMIT_DEG, "degrees:", len(bad))
    if not used:
        raise SystemExit("no head position was free: nothing was checked")
    return 1 if bad else 0


if __name__ == "__main__":
    a = sys.argv[sys.argv.index("--") + 1:]
    sys.exit(main(a[0], a[1], a[2] if len(a) > 2 else None))
