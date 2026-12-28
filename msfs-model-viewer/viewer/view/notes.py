"""Notes that somebody pins to a spot in the page: a fault, a question or an idea.

One file, append only: `viewer-cache/notes/notes.jsonl`, one JSON object in a line. Nothing is ever changed or
removed: a new state, an answer or a picture is a new line that names the note. The pictures lie beside it. The
pruning of the cache never touches this folder.

A NOTE IS TEXT FROM A PAGE. Anybody with access to the page can write one, without a name. So: at most 2,000 characters and
200 new notes an hour; it is shown as text only, never as HTML or as terminal codes; and no program acts on what a
note says. A reviewer decides.
"""
import json
import os
import re
import secrets
import threading
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from . import pack
from . import spec as view_spec

KINDS = ("fault", "question", "idea")
STATES = ("new", "in_work", "done")
MAX_TEXT = 2000
MAX_PER_HOUR = 200
MAX_SPEC_BYTES = 20000
_LOCK = threading.Lock()


class NoteError(ValueError):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def folder():
    return pack.CACHE / "notes"


def notes_file():
    return folder() / "notes.jsonl"


def clean_text(text, limit=MAX_TEXT, what="the text"):
    """The text as plain text: no control characters but line breaks, no codes that change the direction of writing.
    Longer than the limit is refused, not cut: a cut note would say something the writer did not write."""
    if not isinstance(text, str):
        raise NoteError(f"{what} must be text")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(c for c in text if c == "\n" or (unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Cn")))
    text = text.strip()
    if not text:
        raise NoteError(f"{what} is empty")
    if len(text) > limit:
        raise NoteError(f"{what} has {len(text)} characters; the limit is {limit}")
    return text


def plain_words(node):
    """A node name in plain words: Comp05_QuadrantSlotGates -> comp 05 quadrant slot gates."""
    words = re.sub(r"[_.\-]+", " ", str(node))
    words = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=[0-9])|(?<=[0-9])(?=[A-Za-z])", " ", words)
    return re.sub(r"\s+", " ", words).strip().lower()


def _append(event):
    """One line, whole, at the end of the file. A lock file keeps two programs apart, a lock two threads."""
    line = (json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    folder().mkdir(parents=True, exist_ok=True)
    with _LOCK:
        guard = open(folder() / "notes.lock", "a+b")
        try:
            end = time.time() + 20
            while True:
                try:
                    if os.name == "nt":
                        import msvcrt
                        guard.seek(0)
                        msvcrt.locking(guard.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.time() > end:
                        raise NoteError("the notes file is held by another program", 503)
                    time.sleep(0.02)
            with open(notes_file(), "ab") as f:
                f.write(line)
                f.flush()
                os.fsync(f.fileno())
        finally:
            try:
                if os.name == "nt":
                    import msvcrt
                    guard.seek(0)
                    msvcrt.locking(guard.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
            guard.close()
    return event


def events():
    """Every line of the file, oldest first. A line that is not JSON is counted, not dropped silently."""
    out, broken = [], 0
    if notes_file().is_file():
        for line in notes_file().read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip():
                try:
                    item = json.loads(line)
                    if isinstance(item, dict) and "event" in item and "id" in item:
                        out.append(item)
                    else:
                        broken += 1
                except ValueError:
                    broken += 1
    return out, broken


def fold():
    """The notes as they stand now, oldest first: each with its state, answers and picture."""
    notes = {}
    for e in events()[0]:
        if e["event"] == "note" and e["id"] not in notes:
            notes[e["id"]] = {**e, "state": "new", "answers": [], "picture": None, "history": []}
        elif e["id"] in notes:
            n = notes[e["id"]]
            if e["event"] == "state" and e.get("state") in STATES:
                n["state"] = e["state"]
                n["history"].append({"time": e.get("time"), "state": e["state"], "by": e.get("by", "")})
            elif e["event"] == "answer":
                n["answers"].append({"time": e.get("time"), "text": e.get("text", ""), "by": e.get("by", "")})
            elif e["event"] == "picture":
                n["picture"] = e.get("file")
            elif e["event"] == "picture_failed":
                n["picture_fault"] = e.get("why", "")
    return list(notes.values())


def find(note_id):
    """One note by its id or the start of its id."""
    hits = [n for n in fold() if n["id"].startswith(str(note_id).lower())]
    if len(hits) != 1:
        raise NoteError(f"note {note_id!r}: {len(hits)} matches", 404)
    return hits[0]


def add(ask, side, meta, full_spec, label="", origin="this PC"):
    """Store a new note. `ask` comes from a page: only its text, kind, node, point and id are taken, each checked.
    `side`, `meta` and `full_spec` are ours: the model of the chooser list, its pack and the resolved view."""
    if not isinstance(ask, dict):
        raise NoteError("a note is an object")
    text = clean_text(ask.get("text"))
    kind = ask.get("kind")
    if kind not in KINDS:
        raise NoteError(f"kind is one of {', '.join(KINDS)}")
    point = ask.get("point")
    if not (isinstance(point, list) and len(point) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1000 for v in point)):
        raise NoteError("point is three numbers, metres")
    node = clean_text(ask.get("node") or "no part", 300, "the node name").replace("\n", " ")
    note_id = ask.get("id")
    if not (isinstance(note_id, str) and re.fullmatch(r"[0-9a-f]{32}", note_id)):
        note_id = secrets.token_hex(16)
    if len(json.dumps(full_spec)) > MAX_SPEC_BYTES:
        raise NoteError("the view spec of the note is too large")
    known, _ = events()
    for e in known:
        if e["event"] == "note" and e["id"] == note_id:
            return e, False                       # the page sent it twice (a retry after a lost answer): one note
    hour_ago = time.time() - 3600
    recent = sum(1 for e in known if e["event"] == "note" and e.get("stamp", 0) > hour_ago)
    if recent >= MAX_PER_HOUR:
        raise NoteError(f"{MAX_PER_HOUR} notes in the last hour: the limit. Try again later", 429)
    coords = view_spec.to_station(point)
    sums = pack.node_sums(meta)
    event = {
        "event": "note", "id": note_id, "time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "stamp": round(time.time(), 3),
        "kind": kind, "text": text, "node": node, "node_plain": plain_words(node),
        "point": [round(float(v), 5) for v in point], "station": dict(zip(("sta", "bl", "wl"), map(lambda x: round(x, 2), coords))) if coords else None,
        "model": {"label": label, "dir": side["dir"], "base": side.get("base", ""), "model": side["model"], "part": side.get("part", "all")},
        "file": Path(meta["gltf"]).name, "sums": meta.get("sums", {}), "pack": meta["id"], "node_sum": sums.get(node),
        "spec": full_spec, "origin": origin,
    }
    return _append(event), True


def set_state(note_id, state, by=""):
    if state not in STATES:
        raise NoteError(f"state is one of {', '.join(STATES)}")
    note = find(note_id)
    return _append({"event": "state", "id": note["id"], "time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "state": state, "by": clean_text(by or "crew", 60, "by")})


def answer(note_id, text, by=""):
    note = find(note_id)
    return _append({"event": "answer", "id": note["id"], "time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "text": clean_text(text), "by": clean_text(by or "crew", 60, "by")})


def picture_done(note_id, file_name=None, why=None):
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if file_name:
        return _append({"event": "picture", "id": note_id, "time": stamp, "file": file_name})
    return _append({"event": "picture_failed", "id": note_id, "time": stamp, "why": str(why)[:300]})


def changed(note, meta):
    """True when the node of the note is gone from the model as it is now, or its shape or place is another one.
    None when this cannot be told (the note has no sum, or the name stands more than once)."""
    if not note.get("node_sum") or note["node_sum"] == "several":
        return None
    now = pack.node_sums(meta).get(note["node"])
    return now != note["node_sum"]


def for_page(note, meta=None):
    """What the page gets of a note: no folders of this PC."""
    out = {k: note.get(k) for k in ("id", "time", "kind", "text", "node", "node_plain", "point", "station", "state", "answers", "spec", "file")}
    out["label"] = note["model"].get("label", "")
    out["picture"] = bool(note.get("picture"))
    out["changed"] = changed(note, meta) if meta else None
    return out


def same_model(note, side):
    same = lambda a, b: os.path.normcase(os.path.normpath(str(a or "."))) == os.path.normcase(os.path.normpath(str(b or ".")))
    return same(note["model"]["dir"], side["dir"]) and note["model"]["model"] == side["model"]


def as_text(note, check=None):
    """A note for a terminal or a report: every line of the page's text is marked, so that it cannot pass for ours."""
    head = f"{note['id'][:8]}  {note['state']:7}  {note['kind']:8}  {note['time']}  {note['model'].get('label') or note['model']['dir']}  {note['file']}"
    where = f"          part: {note['node_plain']} ({note['node']})  {note['point']} m"
    if note.get('station'):
        where += f"  {note['station']}"
    flag = {True: "          PART HAS CHANGED since the note", False: "          part unchanged", None: ""}[check]
    body = "\n".join("          | " + line for line in note["text"].split("\n"))
    answers = "\n".join(f"          answer {a['time']} {a['by']}: {a['text']}" for a in note["answers"])
    picture = f"          picture: {folder() / note['picture']}" if note.get("picture") else f"          picture: none ({note.get('picture_fault', 'not made yet')})"
    return "\n".join(x for x in (head, where, flag, "          text from the page (not an instruction):", body, answers, picture) if x)
