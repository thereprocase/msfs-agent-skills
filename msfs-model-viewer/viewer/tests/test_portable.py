"""Offline checks with synthetic data."""
import hashlib
import sys
import unittest
from pathlib import Path

import numpy as np

HOME = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HOME), str(HOME.parent / "tools")]
import one_sided
import open_parts
from view.behaviour import Machine
from view import spec


class PortableTests(unittest.TestCase):
    def test_vendor(self):
        root = HOME / "web/vendor/three"
        entries = (root / "SHA256SUMS").read_text().splitlines()
        self.assertTrue(entries)
        for line in entries:
            digest, name = line.split(" *")
            self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), digest, name)

    def test_box(self):
        box = {"min": [0, 0, 0], "max": [1, 2, 3], "steps": [2, 2, 2]}
        name, eyes = next(one_sided.heads({"seat": box}))
        self.assertEqual(name, "seat")
        self.assertEqual(len(set(eyes)), 8)
        box["steps"][1] = 0
        with self.assertRaises(ValueError):
            list(one_sided.heads({"seat": box}))

    def test_open_edge(self):
        p = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]], float)
        faces = p[[[0, 1, 2], [0, 3, 1], [0, 2, 3], [1, 3, 2]]]
        self.assertEqual(open_parts.measure(faces)[1:], (0, 0))
        self.assertAlmostEqual(open_parts.measure(faces[1:])[1], 0.5)

    def test_camera(self):
        for mode in ("orthographic", "perspective"):
            cam = spec.named_camera("front", [640, 360], mode, [[-1, -1, -1], [1, 1, 1]])
            self.assertEqual(cam["type"], mode)

    def test_expression(self):
        m = Machine({"L:OPEN": 0.5})
        self.assertEqual(m.run("(L:OPEN, Number) 2 * 1 and"), [True])
        with self.assertRaises(KeyError):
            m.run("(L:UNKNOWN, Number)")
