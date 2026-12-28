"""Tests for packing, private names and path handling."""
import json
import os
import pathlib
import shutil
import struct
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
TOOL = HERE.parent
WORK = Path(tempfile.mkdtemp(prefix="model-test-"))
sys.path.insert(0, str(TOOL))
from view import pack, server  # noqa: E402
from view import spec as vs  # noqa: E402


def write_model(folder, secret_name="plain box", texture=True, xml=None, cfg=None):
    """Small glTF: two triangles in 'panel' and two in a second node 4 m ahead."""
    from PIL import Image
    folder.mkdir(parents=True, exist_ok=True)
    positions = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    blob = b"".join(struct.pack("<3f", *p) for p in positions) + struct.pack("<6H", 0, 1, 2, 0, 2, 3)
    (folder / "m.bin").write_bytes(blob)
    doc = {
        "asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0, 1]}],
        "nodes": [{"name": "panel", "mesh": 0}, {"name": secret_name, "mesh": 0, "translation": [0, 0, 4]}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
        "materials": [{"name": "paint", "pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"source": 0}], "images": [{"uri": "T_ALBD.png"}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "count": 4, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]},
                      {"bufferView": 1, "componentType": 5123, "count": 6, "type": "SCALAR"}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 48}, {"buffer": 0, "byteOffset": 48, "byteLength": 12}],
        "buffers": [{"uri": "m.bin", "byteLength": 60}],
    }
    (folder / "m.gltf").write_text(json.dumps(doc), encoding="utf-8")
    (folder.parent / "texture").mkdir(exist_ok=True)
    if texture:
        Image.new("RGB", (64, 64), (200, 30, 30)).save(folder.parent / "texture" / "T_ALBD.png")
    if xml is not None:
        (folder / "m.xml").write_text(xml, encoding="utf-8")
    if cfg is not None:
        (folder / "model.cfg").write_text(cfg, encoding="utf-8")


original = pack.CACHE, pack.ROOTS, pack.CONFIG["private_nodes"]


def tearDownModule():
    pack.CACHE, pack.ROOTS, pack.CONFIG["private_nodes"] = original
    shutil.rmtree(WORK, ignore_errors=True)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pack.CACHE = WORK / "cache"
        pack.CONFIG["private_nodes"] = []
        pack.ROOTS = [WORK / "allowed"]
        cls.model = WORK / "allowed" / "good" / "common" / "model"
        write_model(cls.model)
        cls.side = {"dir": str(WORK / "allowed" / "good"), "model": "m.gltf", "part": "all", "paint": "", "base": ""}


class TraversalTest(Base):
    def test_model_name_outside_roots_is_refused(self):
        """A model name that points outside ROOTS must be refused with PackError."""
        outside = WORK / "outside" / "common" / "model"
        write_model(outside)
        side = {**self.side, "model": str((outside / "m.gltf").resolve())}
        with self.assertRaisesRegex(pack.PackError, "outside"):
            pack.build(side)


class BadRequestTest(Base):
    def test_bad_resolve_body_returns_400(self):
        """A POST body without 'new.dir' is a bad request: the server must answer 400, not drop."""
        srv = server.start(0)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            for body in (b'{"new": {}}', b'{"new": {"dir": "' + str(WORK / "allowed").encode() + b'"}}', b'null'):
                request = urllib.request.Request(base + "/api/resolve", data=body, method="POST")
                with self.subTest(body=body):
                    try:
                        urllib.request.urlopen(request, timeout=5)
                    except urllib.error.HTTPError as error:
                        self.assertEqual(error.code, 400)
        finally:
            srv.shutdown()
            srv.server_close()


class CacheRaceTest(Base):
    def test_concurrent_builds_of_same_pack(self):
        """Two requests that build the same pack at once must both return its meta data."""
        shutil.rmtree(pack.CACHE / "packs", ignore_errors=True)
        renamed = threading.Event()
        b_waiting = threading.Event()
        real_write = pathlib.Path.write_bytes
        real_replace = pack.os.replace
        results, errors = {}, {}

        def slow_write(self_path, data):
            if threading.current_thread().name == "slow":
                b_waiting.set()
                renamed.wait(5)
            return real_write(self_path, data)

        def replace(src, dst):
            result = real_replace(src, dst)
            if ".tmp" in Path(src).name:
                renamed.set()
            return result

        def run(name):
            try:
                results[name] = pack.build(self.side)
            except Exception as error:  # the fault shows here
                errors[name] = error

        pathlib.Path.write_bytes = slow_write
        pack.os.replace = replace
        try:
            slow = threading.Thread(target=run, args=("slow",), name="slow")
            fast = threading.Thread(target=run, args=("fast",), name="fast")
            slow.start()
            self.assertTrue(b_waiting.wait(5), "slow build did not reach the first write")
            fast.start()
            slow.join(10)
            fast.join(10)
        finally:
            pathlib.Path.write_bytes = real_write
            pack.os.replace = real_replace
        self.assertEqual(errors, {}, f"a build failed: {errors}")
        self.assertEqual(set(results), {"slow", "fast"})
        self.assertTrue((pack.CACHE / "packs" / results["fast"]["id"] / "meta.json").is_file())


class PrivateScrubTest(Base):
    def test_typo_even_when_another_pattern_matches(self):
        pack.CONFIG["private_nodes"] = ["panel", "missing"]
        with self.assertRaisesRegex(pack.PackError, "matches no geometry"):
            pack.build(self.side)

    def test_metre_cut(self):
        self.assertEqual(vs.resolve_cut({"z": -1.5})["point"], [0, 0, -1.5])

    def test_private_name_inside_text_is_removed(self):
        """A private pattern inside a longer text must be found anywhere in the text."""
        self.assertGreater(pack.private_in_text("The Secret Thing", ["*secret*"]), 0)
        folder = WORK / "allowed" / "priv" / "common" / "model"
        pack.CONFIG["private_nodes"] = ["*secret*"]
        write_model(folder, secret_name="The Secret Thing")
        meta = pack.build({**self.side, "dir": str(WORK / "allowed" / "priv")})
        text = (Path(meta["dir"]) / "dynamic.gltf").read_text(encoding="utf-8").lower()
        self.assertNotIn("secret", text)


class MissingModelFileTest(Base):
    def test_missing_xml_and_lod_are_reported_as_pack_error(self):
        """A model.cfg that names a missing XML, or an XML with no LOD, is a PackError, not a crash."""
        folder = WORK / "allowed" / "badcfg" / "common" / "model"
        write_model(folder, cfg="[models]\nnormal = missing.xml\n")
        with self.subTest(case="missing xml"):
            with self.assertRaisesRegex(pack.PackError, "missing.xml|not there"):
                pack.build({**self.side, "dir": str(WORK / "allowed" / "badcfg"), "model": "exterior"})
        folder2 = WORK / "allowed" / "badlod" / "common" / "model"
        write_model(folder2, xml="<ModelInfo><LODS></LODS></ModelInfo>", cfg="[models]\nnormal = m.xml\n")
        with self.subTest(case="no LOD"):
            with self.assertRaisesRegex(pack.PackError, "LOD|ModelFile"):
                pack.build({**self.side, "dir": str(WORK / "allowed" / "badlod"), "model": "exterior"})


if __name__ == "__main__":
    unittest.main()
