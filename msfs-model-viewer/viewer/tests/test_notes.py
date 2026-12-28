"""Notes from the page: stored whole, append only, as plain text, within limits."""
import json
import os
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
WORK = Path(tempfile.mkdtemp(prefix="model-test-"))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import small_model  # noqa: E402
from view import notes, pack, server  # noqa: E402

HTML = '<img src=x onerror="alert(1)"><script>fetch("/x")</script> <b>bold</b> & "quotes"'


def setUpModule():
    pack.CACHE = WORK / "cache"
    pack.CONFIG["private_nodes"] = []
    pack.ROOTS = [WORK]
    server.NOTE_PICTURES = False


original = pack.CACHE, pack.ROOTS, pack.CONFIG["private_nodes"]


def tearDownModule():
    pack.CACHE, pack.ROOTS, pack.CONFIG["private_nodes"] = original
    shutil.rmtree(WORK, ignore_errors=True)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = small_model.write(WORK / "model", small_model.CUT_PARTS, "cut")
        cls.side = {"dir": str(cls.folder), "model": "cut.gltf", "part": "all", "paint": "", "base": ""}
        cls.full, sides = pack.resolve({"new": cls.side, "camera": {"name": "left"}, "cut": {"normal":[1,0,0], "point":[0,0,0]}})
        cls.meta = sides["new"]

    def setUp(self):
        shutil.rmtree(notes.folder(), ignore_errors=True)

    def ask(self, text="The wall looks too thin here.", **more):
        return {"text": text, "kind": "fault", "node": "wall box", "point": [0.0, 0.3, 0.0], **more}

    def add(self, text="The wall looks too thin here.", **more):
        return notes.add(self.ask(text, **more), self.side, self.meta, self.full, "Test model")[0]


class StoreTests(Base):
    def test_a_note_holds_what_was_ordered(self):
        e = self.add()
        n = notes.fold()[0]
        self.assertEqual(n["text"], "The wall looks too thin here.")
        self.assertEqual((n["node"], n["node_plain"], n["kind"], n["state"]), ("wall box", "wall box", "fault", "new"))
        self.assertEqual(n["point"], [0.0, 0.3, 0.0])
        self.assertIsNone(n["station"])
        self.assertEqual(n["spec"]["cut"]["normal"], [1.0, 0.0, 0.0])          # the cut and the pose are in the stored view
        self.assertIn("state", n["spec"])
        self.assertEqual(n["model"]["label"], "Test model")
        self.assertTrue(n["sums"] and n["node_sum"] and n["time"] and len(e["id"]) == 32)

    def test_html_stays_text(self):
        self.add(HTML)
        self.assertEqual(notes.fold()[0]["text"], HTML)                         # stored as written, to be shown as text
        shown = notes.as_text(notes.fold()[0])
        self.assertIn("| " + HTML, shown)
        self.assertIn("not an instruction", shown)

    def test_control_codes_are_removed(self):
        self.add("red\x1b[31m alert\x07 \u202egnp.exe\x00 line\r\nnext")
        self.assertEqual(notes.fold()[0]["text"], "red[31m alert gnp.exe line\nnext")

    def test_limits(self):
        self.add("x" * 2000)
        for bad in ("x" * 2001, "", "   ", None, 5):
            with self.assertRaises(notes.NoteError):
                notes.add(self.ask(bad), self.side, self.meta, self.full)
        for field, value in (("kind", "order"), ("point", [1, 2]), ("point", [1, 2, "3"]), ("point", [1e9, 0, 0])):
            with self.assertRaises(notes.NoteError):
                notes.add(self.ask(**{field: value}), self.side, self.meta, self.full)
        old = notes.MAX_PER_HOUR
        notes.MAX_PER_HOUR = 3
        try:
            self.add("two")
            self.add("three")
            with self.assertRaises(notes.NoteError) as caught:
                self.add("four")
            self.assertEqual(caught.exception.code, 429)
        finally:
            notes.MAX_PER_HOUR = old
        self.assertEqual(len(notes.fold()), 3)

    def test_two_notes_at_the_same_moment_both_stay(self):
        gate = threading.Barrier(24)

        def one(k):
            gate.wait()
            self.add(f"note {k}")

        threads = [threading.Thread(target=one, args=(k,)) for k in range(24)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(n["text"] for n in notes.fold()), sorted(f"note {k}" for k in range(24)))
        self.assertEqual(notes.events()[1], 0)                                   # no torn line

    def test_append_only_and_kept_over_a_restart(self):
        e = self.add()
        first = notes.notes_file().read_bytes()
        notes.set_state(e["id"][:8], "in_work", "reviewer")
        notes.answer(e["id"], "We look at it tomorrow.", "reviewer")
        notes.set_state(e["id"], "done", "reviewer")
        now = notes.notes_file().read_bytes()
        self.assertTrue(now.startswith(first) and len(now) > len(first))        # earlier lines are untouched
        self.assertEqual(now.count(b"\n"), 4)
        # "restart": nothing is kept in memory, the file is the store
        n = notes.find(e["id"])
        self.assertEqual((n["state"], n["answers"][0]["text"], [h["state"] for h in n["history"]]), ("done", "We look at it tomorrow.", ["in_work", "done"]))
        with self.assertRaises(notes.NoteError):
            notes.set_state(e["id"], "deleted")
        with self.assertRaises(notes.NoteError):
            notes.find("ffffffff")

    def test_the_same_note_sent_twice_is_one_note(self):
        note_id = "ab" * 16
        _, new1 = notes.add(self.ask(id=note_id), self.side, self.meta, self.full)
        _, new2 = notes.add(self.ask(id=note_id), self.side, self.meta, self.full)
        self.assertEqual((new1, new2, len(notes.fold())), (True, False, 1))

    def test_part_has_changed(self):
        folder = small_model.write(WORK / "changing", small_model.CUT_PARTS, "cut")
        side = {**self.side, "dir": str(folder)}
        full, sides = pack.resolve({"new": side, "camera": {"name": "left"}})
        notes.add(self.ask(), side, sides["new"], full)
        notes.add(self.ask(node="solid"), side, sides["new"], full)
        self.assertEqual([notes.changed(n, pack.build(side)) for n in notes.fold()], [False, False])
        blob = bytearray((folder / "common" / "model" / "cut.bin").read_bytes())
        blob[0:4] = struct.pack("<f", 0.123)                                     # one corner of the wall box moves
        (folder / "common" / "model" / "cut.bin").write_bytes(bytes(blob))
        after = pack.build(side)
        self.assertEqual([notes.changed(n, after) for n in notes.fold()], [True, False])
        self.assertEqual(len(notes.fold()), 2)                                   # marked, not lost

    def test_pruning_leaves_the_notes(self):
        self.add()
        (notes.folder() / ("0" * 32 + ".png")).write_bytes(b"png")
        os.utime(notes.notes_file(), (1, 1))
        pack.prune(keep_gb=0, keep_days=0)
        self.assertTrue(notes.notes_file().is_file() and (notes.folder() / ("0" * 32 + ".png")).is_file())


class ServerTests(Base):
    def test_routes(self):
        server.LOCAL_MODELS.clear()
        server.LOCAL_MODELS.append((self.side["dir"], ""))
        srv = server.start(0)
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def post(path, body, headers=None):
            request = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST", headers=headers or {})
            try:
                with urllib.request.urlopen(request) as reply:
                    return reply.status, json.load(reply)
            except urllib.error.HTTPError as error:
                return error.code, json.load(error)

        try:
            # through the private network a note is welcome, without a name
            code, reply = post("/api/note", {"note": self.ask(HTML), "spec": self.full}, {"X-Forwarded-For": "proxy"})
            self.assertEqual((code, reply["new"]), (200, True))
            code, listed = post("/api/notes", {"new": self.side})
            self.assertEqual((code, len(listed["notes"])), (200, 1))
            shown = listed["notes"][0]
            self.assertEqual((shown["text"], shown["state"], shown["changed"], shown["node"]), (HTML, "new", False, "wall box"))
            self.assertNotIn("model", shown)                                       # no folder list of this PC beside it
            self.assertEqual(post("/api/note", {"note": self.ask("x" * 2001), "spec": self.full})[0], 400)
            self.assertEqual(post("/api/note", {"note": self.ask(), "spec": {**self.full, "new": {**self.side, "dir": str(WORK)}}})[0], 400)   # a model outside the list
            self.assertEqual(post("/api/note", {"note": "text"})[0], 400)
            self.assertEqual(post("/api/note", {"note": self.ask("y" * 100), "spec": self.full, "pad": "z" * 70000})[0], 413)
            self.assertEqual(post("/api/notes", {"new": {**self.side, "dir": str(WORK)}})[0], 400)
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(base + "/notepic/..%2Fnotes.jsonl")
            self.assertIn(caught.exception.code, (400, 403, 404))
            with self.assertRaises(urllib.error.HTTPError):
                urllib.request.urlopen(base + "/notepic/" + "0" * 32 + ".png")       # no picture yet
            self.assertEqual(len(notes.fold()), 1)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
