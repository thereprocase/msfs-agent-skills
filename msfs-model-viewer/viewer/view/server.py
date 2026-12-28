"""The viewer's server. Read only. It listens on 127.0.0.1 and serves three things: the page, packs from
the cache, and small copies of the textures a pack names. It serves no other file.
"""
import functools
import hashlib
import http.server
import json
import queue
import os
import re
import sys
import threading
import time
import urllib.parse
from pathlib import Path

from . import pack
from . import notes
from . import quiet
from . import spec as view_spec

WEB = pack.TOOL / "web"
TYPES = {".webp": "image/webp", ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".png": "image/png", ".gltf": "model/gltf+json", ".bin": "application/octet-stream", ".json": "application/json",
         ".txt": "text/plain; charset=utf-8"}
from .settings import CONFIG


class Shots:
    """Pictures that pages send back, by token. Each caller waits for its own token only."""

    def __init__(self):
        self.lock = threading.Condition()
        self.items = {}

    def expect(self, token):
        """Name a token that a page will answer. Only expected tokens are kept."""
        with self.lock:
            self.items.setdefault(token, {})

    def put(self, token, key, value):
        with self.lock:
            if token not in self.items:
                return False          # nobody waits for it: a stray or a stranger
            self.items[token][key] = value
            self.lock.notify_all()
            return True

    def wait(self, token, timeout):
        end = time.time() + timeout
        with self.lock:
            self.items.setdefault(token, {})
            while True:
                item = self.items.get(token, {})
                if "fault" in item or ("png" in item and "meta" in item):
                    return self.items.pop(token)
                left = end - time.time()
                if left <= 0:
                    return self.items.pop(token, {})
                self.lock.wait(left)


SHOTS = Shots()


def known_models():
    return CONFIG["models"]


LOCAL_MODELS = []      # (dir, base) named by a program on this PC (the shot command), besides the chooser list


def _same_path(a, b):
    return os.path.normcase(os.path.normpath(str(a or "."))) == os.path.normcase(os.path.normpath(str(b or ".")))


def listed_side(side):
    """The side of a request with its folders taken from our own list. A request never gives a path to the file
    access: its dir and base only choose an entry of the chooser list (or one that this PC named)."""
    if not isinstance(side, dict):
        raise view_spec.SpecError("a model is {dir, model, part}")
    entries = [(m["dir"], m.get("base", "")) for m in known_models()] + LOCAL_MODELS
    for folder, base in entries:
        if isinstance(side.get("dir"), str) and _same_path(side["dir"], folder) and _same_path(side.get("base") or "", base or ""):
            return {**side, "dir": folder, "base": base or ""}
    raise view_spec.SpecError("this model is not in the chooser list. Models are added on this PC only (viewer.config.json)")


def listed_spec(short):
    if not isinstance(short, dict) or not isinstance(short.get("new"), dict):
        raise view_spec.SpecError("the spec needs new: {dir, model}")
    return {**short, "new": listed_side(short["new"]), **({"old": listed_side(short["old"])} if short.get("old") else {})}


def from_this_pc(headers):
    """False for a request that came through the private network proxy (it adds its headers to every request)."""
    return not any(h.lower().startswith(("x-forwarded", "via")) for h in headers.keys())


def code_version():
    """Short sum of the page files and the server code as they are on disk now, with the commit of VERSION.txt."""
    files = sorted([*WEB.glob("*.js"), WEB / "index.html", *Path(__file__).parent.glob("*.py")])
    h = hashlib.sha1()
    for f in files:
        h.update(f.name.encode() + f.read_bytes())
    return h.hexdigest()[:12]


START_VERSION = code_version()
NOTE_PICTURES = False       # tests switch the pictures off
_PICTURE_QUEUE = queue.Queue()


def _picture_worker():
    """Makes the picture of each new note, one after the other, with the shot command (on the CPU, tamed, while
    the simulator runs). A failure is written into the notes file; the note itself is never lost for it."""
    from . import cli
    while True:
        event = _PICTURE_QUEUE.get()
        try:
            spec = json.loads(json.dumps(event["spec"]))
            scale = min(1.0, 1200 / max(spec["size"]))
            spec["size"] = [max(64, int(spec["size"][0] * scale)), max(64, int(spec["size"][1] * scale))]
            spec["pixel_ratio"] = 1
            if spec["camera"]["type"] == "orthographic":
                spec["camera"]["mm_per_px"] = spec["camera"]["mm_per_px"] / scale
            name = f"{event['id']}.png"
            cli.shot(spec, notes.folder() / name, gpu="auto", timeout=600, allow_empty=True)
            notes.picture_done(event["id"], file_name=name)
        except Exception as error:      # whatever goes wrong with a picture, say it in the file and go on
            try:
                notes.picture_done(event["id"], why=f"{type(error).__name__}: {error}")
            except Exception:
                pass


def note_reply(ask, headers):
    """Store a note that a page sent. The model comes from the chooser list, the view is resolved by us."""
    if not isinstance(ask, dict) or not isinstance(ask.get("note"), dict):
        raise notes.NoteError("a note needs note and spec")
    full, sides = pack.resolve(listed_spec(ask.get("spec")))
    side = full["new"]
    label = next((m.get("label", "") for m in known_models() if _same_path(m["dir"], side["dir"]) and _same_path(m.get("base", ""), side.get("base", ""))), "")
    event, new = notes.add(ask["note"], side, sides["new"], full, label, "this PC" if from_this_pc(headers) else "private network")
    if new and NOTE_PICTURES:
        if not getattr(_picture_worker, "started", False):
            _picture_worker.started = True
            threading.Thread(target=_picture_worker, daemon=True).start()
        _PICTURE_QUEUE.put(event)
    return {"ok": True, "id": event["id"], "new": new}


def notes_reply(ask):
    """The notes of the model that a page shows, each marked when its part has changed since."""
    side = {"part": "all", "paint": "", **listed_side((ask or {}).get("new"))}
    meta = pack.build(side)
    return {"notes": [notes.for_page(n, meta) for n in notes.fold() if notes.same_model(n, side)]}


def resolve_reply(short):
    full, sides = pack.resolve(listed_spec(short))
    reply = {"spec": full, "packs": {}, "state": {}}
    reply["sim_cameras"] = [{"title": c["title"], "inside": c["inside"]} for c in pack.sim_cameras(sides["new"], full["new"])]
    for key, meta in sides.items():
        reply["packs"][key] = {k: meta[k] for k in ("id", "part", "box_min", "box_max", "meshes", "triangles", "materials",
                                                      "clips", "bytes", "sums", "missing_textures", "gltf")}
        reply["packs"][key]["gltf"] = Path(meta["gltf"]).name
        reply["packs"][key]["textures"] = len(meta["textures"])
        reply["packs"][key]["fast"] = meta["fast"]
        pack.warm(meta["id"], (min(full["texture_edge"], 512), full["texture_edge"]))
        reply["state"][key] = pack.evaluate_state(meta, full["state"])
    return reply


class Handler(http.server.BaseHTTPRequestHandler):
    # One request a connection. With kept connections the private network proxy sent requests into ones that were closing.
    protocol_version = "HTTP/1.0"
    quiet = True

    def log_message(self, fmt, *args):
        if not self.quiet:
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    def _send(self, code, body, content_type="application/json", cache="no-store"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-View-Version", START_VERSION)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _file(self, path, cache="no-store", squeeze=False):
        path = Path(path)
        if not path.is_file():
            return self._send(404, {"error": "not found"})
        kind = TYPES.get(path.suffix.lower(), "application/octet-stream")
        # Over the private network a pack file goes out gzipped (about 40 % of its size); on this PC it goes as it is.
        far = any(h.lower().startswith(("x-forwarded", "via")) for h in self.headers.keys())
        if squeeze and far and "gzip" in self.headers.get("Accept-Encoding", ""):
            path = pack.gzipped(path)
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", kind)
        if path.suffix == ".gz":
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        with open(path, "rb") as f:
            while True:
                block = f.read(1 << 20)
                if not block:
                    break
                self.wfile.write(block)

    def allowed_host(self):
        local = {f"{host}:{self.server.server_port}" for host in ("127.0.0.1", "localhost")}
        if CONFIG["link_address"]:
            local.add(urllib.parse.urlsplit(CONFIG["link_address"]).netloc.lower())
        return self.headers.get("Host", "").lower() in local

    def do_GET(self):
        if not self.allowed_host():
            return self._send(403, {"error": "unknown host"})
        url = urllib.parse.urlsplit(self.path)
        parts = [urllib.parse.unquote(p) for p in url.path.split("/") if p]
        try:
            if not parts:
                # The page carries the version of the files as they are now; each answer carries the version this
                # process started with. Where they differ the page asks for a reload in place of an error.
                return self._send(200, (WEB / "index.html").read_text(encoding="utf-8").replace("__VIEW_VERSION__", code_version()), "text/html; charset=utf-8")
            if parts[0] == "web" and len(parts) > 1:
                target = (WEB / "/".join(parts[1:])).resolve()
                if WEB.resolve() not in target.parents:
                    return self._send(403, {"error": "refused"})
                return self._file(target, "max-age=3600" if "vendor" in parts else "no-store", squeeze=target.suffix == ".js")
            if (parts[0] == "pack" and len(parts) == 3 and re.fullmatch(r"[0-9a-f]{16}", parts[1])
                    and re.fullmatch(r"manifest\.json|dynamic\.gltf", parts[2])):
                return self._file(pack.CACHE / "packs" / parts[1] / parts[2], "max-age=31536000, immutable", squeeze=True)
            if parts[0] == "notepic" and len(parts) == 2 and re.fullmatch(r"[0-9a-f]{32}\.png", parts[1]):
                return self._file(notes.folder() / parts[1], "max-age=3600")
            if parts[0] == "blob" and len(parts) == 2 and re.fullmatch(r"[0-9a-f]{40}", parts[1]):
                return self._file(pack.CACHE / "blobs" / parts[1][:2] / f"{parts[1]}.bin", "max-age=31536000, immutable", squeeze=True)
            if parts[0] == "tex" and len(parts) == 3:
                args = urllib.parse.parse_qs(url.query)
                edge = int(args.get("e", ["1024"])[0])
                if edge not in (64, 128, 256, 512, 1024, 2048, 4096):
                    return self._send(400, {"error": "edge must be 64, 128, 256, 512, 1024, 2048 or 4096"})
                return self._file(pack.small_texture(parts[1], parts[2], edge, args.get("f", ["png"])[0]), "max-age=31536000, immutable")
            if parts[0] == "texkeys" and len(parts) == 2:
                return self._send(200, pack.texture_keys(parts[1]))
            if parts[0] == "colors" and len(parts) == 2:
                return self._send(200, pack.texture_colors(parts[1]))
            if parts == ["api", "models"]:
                return self._send(200, {"models": known_models(), "parts": list(pack.PARTS), "state": view_spec.STATE_DEFAULT, "frame": view_spec.FRAME, "paint": CONFIG["default_livery"],
                                        "cameras": sorted(view_spec.NAMED_DIRECTIONS)})
            if parts == ["api", "health"]:
                return self._send(200, {"ok": True, "tool": "msfs-model-viewer", "spec_version": view_spec.VERSION, "version": START_VERSION, "files": code_version()})
            return self._send(404, {"error": "not found"})
        except (pack.PackError, view_spec.SpecError, ValueError) as error:
            return self._send(400, {"error": str(error)})
        except (BrokenPipeError, ConnectionError):
            return None
        except Exception as error:  # say it, do not drop the connection
            return self._send(500, {"error": f"{type(error).__name__}: {error}"})

    do_HEAD = do_GET

    def do_POST(self):
        if not self.allowed_host():
            return self._send(403, {"error": "unknown host"})
        origin = self.headers.get("Origin")
        if origin and urllib.parse.urlsplit(origin).netloc != self.headers.get("Host"):
            return self._send(403, {"error":"origin differs from host"})
        url = urllib.parse.urlsplit(self.path)
        parts = [p for p in url.path.split("/") if p]
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._send(400, {"error": "Content-Length is not a number"})
        if length < 0 or length > 64 * 1024 * 1024:
            return self._send(413, {"error": "too large"})
        body = self.rfile.read(length)
        try:
            return self._post(parts, body)
        except (pack.PackError, view_spec.SpecError) as error:
            return self._send(400, {"error": str(error)})
        except json.JSONDecodeError as error:
            return self._send(400, {"error": f"not JSON: {error}"})
        except (KeyError, TypeError, AttributeError, ValueError, IndexError) as error:
            # A request of the wrong shape must get an answer, not a dropped line.
            return self._send(400, {"error": f"bad request: {type(error).__name__}: {error}"})

    def _post(self, parts, body):
        if True:
            if parts == ["api", "resolve"]:
                return self._send(200, resolve_reply(json.loads(body)))
            if parts == ["api", "note"]:
                if len(body) > 64 * 1024:
                    return self._send(413, {"error": "a note is small"})
                try:
                    return self._send(200, note_reply(json.loads(body), self.headers))
                except notes.NoteError as error:
                    return self._send(error.code, {"error": str(error)})
            if parts == ["api", "notes"]:
                return self._send(200, notes_reply(json.loads(body)))
            if parts == ["api", "packs"]:
                # For file watching: the pack ids of a spec as the files stand now. Cheap when nothing changed.
                reply = {}
                for key, side in json.loads(body).items():
                    if side:
                        pack_id = pack.build({"part": "all", "paint": "", **listed_side(side)})["id"]
                        stamp = hashlib.sha1(json.dumps(pack.texture_keys(pack_id), sort_keys=True).encode()).hexdigest()[:12]
                        reply[key] = {"id": pack_id, "textures": stamp}
                return self._send(200, reply)
            if parts == ["api", "texbundle"]:
                ask = json.loads(body)
                if ask.get("edge") not in (64, 128, 256, 512, 1024, 2048, 4096) or not isinstance(ask.get("names"), list):
                    return self._send(400, {"error": "texbundle needs pack, edge and names"})
                return self._send(200, pack.texture_bundle(str(ask.get("pack")), [str(n) for n in ask["names"]], ask["edge"]),
                                  "application/octet-stream")
            if len(parts) == 4 and parts[:2] == ["api", "shot"] and re.fullmatch(r"[0-9a-f]{8,32}", parts[2]) and parts[3] in ("png", "meta", "fault"):
                if not SHOTS.put(parts[2], parts[3], body):
                    return self._send(404, {"error": "no shot waits for this token"})
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    # The private network proxy opens one connection for each file of a page at once; the default queue of 5 drops them.
    request_queue_size = 512


def start(port=0, quiet=True):
    """Start the server on 127.0.0.1 in a thread. Returns it; server.server_address[1] is the port."""
    Handler.quiet = quiet
    server = Server(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
