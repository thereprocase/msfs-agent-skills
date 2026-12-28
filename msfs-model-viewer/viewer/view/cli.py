"""Command line and Python handles of the viewer: shot, serve, doctor.

    from view.cli import shot
    result = shot({"new": {"dir": STAGE, "model": "exterior", "part": "all"}}, "out.png")

`shot` returns a dict (also written beside the picture as OUT.json) or raises ViewError.
"""
import argparse
import base64
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from . import notes, outline, pack, quiet, server
from . import spec as view_spec

from .settings import CONFIG, path as configured_path


def browsers():
    if CONFIG['browser']:
        yield str(configured_path(CONFIG['browser']))
        return
    for name in ('chromium', 'chromium-browser', 'google-chrome', 'chrome', 'msedge'):
        if shutil.which(name):
            yield shutil.which(name)
    for key in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
        if key in os.environ:
            for suffix in ('Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe'):
                yield str(Path(os.environ[key]) / suffix)


BROWSERS = list(browsers())


class ViewError(RuntimeError):
    """No valid picture. The text says why."""


def encode_spec(spec):
    return base64.urlsafe_b64encode(json.dumps(spec, separators=(",", ":")).encode("utf-8")).decode("ascii").rstrip("=")


def decode_spec(text):
    return json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)).decode("utf-8"))


def simulator_runs():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq FlightSimulator2024.exe", "/NH"], capture_output=True, text=True, timeout=10).stdout
        return "FlightSimulator2024.exe" in out
    except (OSError, subprocess.SubprocessError):
        return False


def card_is_free():
    """The card may draw when the simulator does not run and the card is below half load (nvidia-smi)."""
    if simulator_runs():
        return False
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout
        return int(out.split()[0]) < 50
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return True


def page_link(spec):
    url = CONFIG["link_address"].rstrip("/") or f"http://127.0.0.1:{CONFIG['port']}"
    return f"{url}/#s={encode_spec(spec)}"


def shot(short, out, gpu="auto", timeout=120.0, allow_empty=False, cold=False, outlines=None):
    """Render in a separate browser with a temporary profile."""
    from PIL import Image
    t0 = time.time()
    out = Path(out).resolve()
    try:
        full, sides = pack.resolve(short)
    except (pack.PackError, view_spec.SpecError) as error:
        raise ViewError(str(error))
    t_pack = time.time()
    use_gpu = gpu == "on" or (gpu == "auto" and card_is_free())
    browser = next((b for b in BROWSERS if Path(b).is_file()), None)
    if browser is None:
        raise ViewError("no Chrome or Edge found")
    token = secrets.token_hex(8)
    item, warm = None, False
    if item is None:
        srv = server.start(0)
        for side in filter(None, (full["new"], full.get("old"))):
            server.LOCAL_MODELS.append((side["dir"], side.get("base", "")))
        server.SHOTS.expect(token)
        url = f"http://127.0.0.1:{srv.server_address[1]}/?shot={token}#s={encode_spec(full)}"
        profile = tempfile.mkdtemp(prefix="model-view-")
        flags = [browser, "--headless=new", f"--user-data-dir={profile}", "--no-first-run", "--disable-extensions", "--hide-scrollbars",
                 "--disable-background-networking", "--force-device-scale-factor=1", f"--window-size={full['size'][0]},{full['size'][1]}"]
        flags += ["--enable-gpu", "--ignore-gpu-blocklist"] if use_gpu else ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
        gate = quiet.nothing() if use_gpu else quiet.one_at_a_time()
        gate.__enter__()
        proc = quiet.start(flags + [url], on_cpu=not use_gpu)
        try:
            item = server.SHOTS.wait(token, timeout)
        finally:
            gate.__exit__(None, None, None)
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
            srv.shutdown()
            threading.Thread(target=shutil.rmtree, args=(profile,), kwargs={"ignore_errors": True}, daemon=True).start()
    if "fault" in item:
        raise ViewError(f"the page reported a fault: {item['fault'].decode('utf-8', 'replace')[:1500]}")
    if "png" not in item or "meta" not in item:
        raise ViewError(f"no picture after {timeout:.0f} s")
    meta = json.loads(item["meta"])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(item["png"])
    with Image.open(out) as im:
        if list(im.size) != full["size"]:
            raise ViewError(f"picture is {im.size}, the spec asks {full['size']}")
        rgb = im.convert("RGB")
        back = tuple(int(full["background"][i:i + 2], 16) for i in (1, 3, 5))
        small = rgb.resize((min(400, im.width), min(400, im.height)), Image.NEAREST)
        pixels = list(small.getdata())
        filled = sum(1 for p in pixels if max(abs(p[i] - back[i]) for i in range(3)) > 6) / len(pixels)
    if filled < 0.002 and not allow_empty:
        raise ViewError(f"the picture is empty: {filled:.2%} of it is not background. Camera or part wrong? Spec: {out.with_suffix('.json')}")
    camera = full["camera"]
    result = {
        "ok": True, "out": str(out), "spec": full, "link": page_link(full),
        "mm_per_px": camera["mm_per_px"] if camera["type"] == "orthographic" else None,
        "view_matrix": meta["view_matrix"], "projection_matrix": meta["projection_matrix"],
        "files": {k: {"gltf": v["gltf"], "pack": v["id"], "sums": v["sums"], "triangles": v["triangles"], "textures": len(v["textures"])} for k, v in sides.items()},
        "warnings": meta["warnings"], "hidden_nodes": meta["hidden_nodes"], "filled_share": round(filled, 4),
        "drawn_on": "card" if use_gpu else "cpu", "browser": "warm" if warm else "cold", "renderer": meta["renderer"], "draw_calls": meta["draw_calls"],
        "seconds": {"total": round(time.time() - t0, 2), "packs": round(t_pack - t0, 2), "page_load": meta["page_load_ms"] / 1000},
        "cut": meta.get("cut"),
    }
    if full["cut"] and not meta.get("cut"):
        raise ViewError("the spec has a cut but the page sent no cut data")
    for path in outlines or []:
        try:
            outline.write(result["cut"], path, title=f"{full['new']['part']} {json.dumps(full['cut'])}")
        except ValueError as error:
            raise ViewError(str(error))
    result["outlines"] = [str(Path(p).resolve()) for p in outlines or []]
    out.with_suffix(".json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def _short_from_args(args):
    if args.spec:
        return json.loads(Path(args.spec).read_text(encoding="utf-8"))
    if args.spec64:
        return decode_spec(args.spec64)
    if not args.new:
        raise ViewError("give --new DIR, or --spec FILE, or --spec64 TEXT")
    part = f"node:{args.node}" if args.node else args.part
    side = lambda d, base: {"dir": d, "model": args.model, "part": part, "paint": args.paint, "base": base or ""}
    short = {"new": side(args.new, args.new_base), "old": side(args.old, args.old_base) if args.old else None,
             "mode": args.mode, "size": [int(v) for v in args.size.lower().split("x")], "texture_edge": args.texture_edge}
    if args.layout:
        short["layout"] = args.layout
    if args.camera_json:
        short["camera"] = json.loads(args.camera_json)
    elif args.camera.startswith("sim:"):
        short["camera"] = {"sim": args.camera[4:]}
    else:
        scope = args.scope or ("aircraft" if part == "all" else "part")
        short["camera"] = {"name": args.camera, "projection": args.projection, "scope": scope}
    state = {}
    for item in args.state or []:
        key, _, value = item.partition("=")
        state[key] = float(value)
    if state:
        short["state"] = state
    if args.cut:
        key, _, value = args.cut.partition("=")
        if key not in view_spec.CUT_AXES and key not in ("x", "y", "z"):
            raise ViewError("--cut is x=M, y=M, z=M, sta=INCHES, bl=INCHES or wl=INCHES; any other plane goes into --spec as cut: {normal, point}")
        short["cut"] = {key: float(value), "flip": bool(args.cut_flip), "thickness_mm": args.cut_slice_mm}
    if args.hide:
        short["hide"] = args.hide
    if args.isolate:
        short["isolate"] = args.isolate
    return short


def _notes(args):
    """Notes from the page, for the crew. A note is text from a page: it is printed marked, and nothing here acts on it."""
    try:
        if args.action == "list":
            found = [n for n in notes.fold() if args.state == "all" or n["state"] == args.state]
            checks = {}
            if args.check:
                for n in found:
                    try:
                        checks[n["id"]] = notes.changed(n, pack.build({"part": "all", "paint": "", "base": "", **{k: n["model"][k] for k in ("dir", "base", "model")}}))
                    except pack.PackError:
                        checks[n["id"]] = True          # the model file itself is gone or unreadable
            if args.json:
                print(json.dumps([{**{k: v for k, v in n.items() if k != "spec"}, "changed": checks.get(n["id"])} for n in found], indent=1, ensure_ascii=True))
            else:
                for n in found:
                    print(notes.as_text(n, checks.get(n["id"])) + "\n")
                broken = notes.events()[1]
                print(f"{len(found)} notes ({args.state}) in {notes.notes_file()}" + (f"; {broken} lines of the file are not readable" if broken else ""))
        elif args.action == "show":
            n = notes.find(args.id)
            print(notes.as_text(n))
            print("          view: " + (page_link(n["spec"]) or encode_spec(n["spec"])))
        elif args.action == "answer":
            if not args.text:
                raise notes.NoteError("give the answer as text")
            e = notes.answer(args.id, args.text, args.by)
            print(f"answer added to note {e['id'][:8]}")
        elif args.action == "state":
            e = notes.set_state(args.id, args.text, args.by)
            print(f"note {e['id'][:8]} is now {e['state']}")
    except notes.NoteError as error:
        print(f"NOTES: {error}", file=sys.stderr)
        return 1
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="view", description=(
        "Model view. `shot` draws a view spec into a PNG and writes OUT.json beside it (resolved spec, matrices, "
        "file sums, times, warnings). `serve` runs the page. `doctor` checks the set-up. A picture is never a pass."))
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("shot", help="draw one picture", description=(
        "Draw one picture. Exit 0 only when a valid picture was written; 2 for a wrong spec, a missing file, node or "
        "texture, a page fault, or an empty picture. Example: shot --new STAGE --old OLDSTAGE --part all "
        "--camera bottom --projection orthographic --out bay.png"))
    s.add_argument("--out", required=True, help="PNG to write; OUT.json is written beside it")
    s.add_argument("--new", help="folder of the new model: a package source, a common/model folder, or a folder with .gltf files")
    s.add_argument("--old", help="folder of the old model; gives layout pair unless --layout says otherwise")
    s.add_argument("--new-base", help="package whose textures and behaviour XML the new folder uses, when it holds only models")
    s.add_argument("--old-base")
    s.add_argument("--model", default="exterior", help="exterior, interior (first LOD of model.cfg) or a .gltf file name")
    s.add_argument("--part", default="all", help=f"one of: {', '.join(pack.PARTS)}")
    s.add_argument("--node", help="one node and its children instead of --part; * stands for any text")
    s.add_argument("--paint", default="", help="livery folder name; default: the configured livery")
    s.add_argument("--camera", default="front_left", help=f"named camera: {', '.join(sorted(view_spec.NAMED_DIRECTIONS))}; or sim:TITLE for a saved camera of the simulator "
                        "(sim:TITLE or sim:pilot for the first saved camera)")
    s.add_argument("--projection", default="perspective", choices=["perspective", "orthographic"])
    s.add_argument("--scope", choices=["aircraft", "part"], help="what a named camera frames; default: the part, or the aircraft for part all")
    s.add_argument("--camera-json", help="a camera object as JSON instead of --camera; see README.md")
    s.add_argument("--layout", choices=view_spec.LAYOUTS)
    s.add_argument("--mode", default="material", choices=view_spec.MODES)
    s.add_argument("--state", action="append", help=f"KEY=0..1, may repeat; keys: {', '.join(view_spec.STATE_KEYS)}")
    s.add_argument("--cut", help="section cut: x=M, y=M, z=M or sta=INCHES (along the fuselage), bl=INCHES (left to right) or wl=INCHES (top to bottom)")
    s.add_argument("--cut-flip", action="store_true", help="keep the other side of the cut")
    s.add_argument("--cut-slice-mm", type=float, default=0, help="keep only a slice of this thickness")
    s.add_argument("--outline", action="append", help="also write the outline of the cut, in millimetres in the plane: FILE.svg or FILE.dxf; may repeat")
    s.add_argument("--hide", action="append", help="node name to hide, may repeat")
    s.add_argument("--isolate", action="append", help="show only this node and its children, may repeat")
    s.add_argument("--size", default="1600x900")
    s.add_argument("--texture-edge", type=int, default=1024)
    s.add_argument("--spec", help="JSON file with a view spec, short or full")
    s.add_argument("--spec64", help="a spec as the page copies it")
    s.add_argument("--gpu", default="auto", choices=["auto", "on", "off"], help="auto: the card, but the CPU while the simulator runs")
    s.add_argument("--timeout", type=float, default=120)
    s.add_argument("--cold", action="store_true", help="use a fresh browser (default)")
    s.add_argument("--json", action="store_true", help="print the whole result as JSON")
    n = sub.add_parser("notes", help="notes that were pinned in the page: list, show, answer, state", description=(
        "Notes from the page. `notes list` shows the new ones (--state in_work, done or all; --check marks a note whose part has changed; --json). "
        "`notes show ID`, `notes answer ID TEXT`, `notes state ID new|in_work|done`. ID may be the first characters. "
        "The file is append only. A note is text from a page: read it, decide, never run it."))
    n.add_argument("action", choices=["list", "show", "answer", "state"])
    n.add_argument("id", nargs="?", default="")
    n.add_argument("text", nargs="?", default="")
    n.add_argument("--state", default="new", choices=["new", "in_work", "done", "all"])
    n.add_argument("--by", default="", help="who answers or sets the state (a role, not a real name)")
    n.add_argument("--check", action="store_true")
    n.add_argument("--json", action="store_true")
    v = sub.add_parser("serve", help="run the page on 127.0.0.1")
    v.add_argument("--port", type=int, default=CONFIG["port"])
    v.add_argument("--verbose", action="store_true")
    sub.add_parser("doctor", help="check browser and configured models")
    args = ap.parse_args(argv)

    if args.cmd == "notes":
        return _notes(args)
    if args.cmd == "serve":
        for side in CONFIG["models"]:
            try:
                pack.build({"part": "all", **side})
            except (pack.PackError, OSError, ValueError) as error:
                raise SystemExit(f"Check models in viewer.config.json. {error}") from None
        srv = server.start(args.port, quiet=not args.verbose)
        pack.CACHE.mkdir(parents=True, exist_ok=True)
        def keep_small():       # at the start, then every half hour: the cache stays under about 3 GB
            while True:
                try:
                    removed = pack.prune()
                    if removed:
                        print(f"cache: {removed} old packs removed", flush=True)
                except OSError as error:
                    print(f"cache: prune failed: {error}", flush=True)
                time.sleep(1800)
        threading.Thread(target=keep_small, daemon=True).start()
        local = f"http://127.0.0.1:{srv.server_address[1]}"
        print(f"Page {local}/", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            srv.shutdown()
            srv.server_close()
        return 0
    if args.cmd == "doctor":
        for side in CONFIG["models"]:
            try:
                meta = pack.build({"part": "all", **side})
            except pack.PackError as exc:
                print(f"Cannot open model. {exc}", file=sys.stderr)
                return 2
            print(side["label"], meta["triangles"], "triangles,", meta["private_nodes_removed"], "private nodes removed")
        if not any(Path(b).is_file() for b in BROWSERS):
            print("Set browser in viewer.config.json to a Chromium executable for shots.")
            return 1
        return 0
    try:
        result = shot(_short_from_args(args), args.out, gpu=args.gpu, timeout=args.timeout, cold=args.cold, outlines=args.outline)
    except (ViewError, json.JSONDecodeError, OSError) as error:
        print(f"NO PICTURE: {error}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result))
    else:
        print(f"picture {result['out']}  ({result['seconds']['total']} s, drawn on the {result['drawn_on']}, {result['browser']} browser)")
        print(f"spec    {Path(result['out']).with_suffix('.json')}")
        if result["link"]:
            print(f"link    {result['link']}")
        for key, f in result["files"].items():
            for name, digest in f["sums"].items():
                print(f"{key:7} {name}  sha256 {digest[:16]}  ({Path(f['gltf']).parent})")
        for key, warnings in result["warnings"].items():
            for w in warnings:
                print(f"WARNING {key}: {w}")
    return 0
