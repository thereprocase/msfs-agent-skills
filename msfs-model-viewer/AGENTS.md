# Set up a local model viewer

Ask the owner before installing any software, including Python packages, or giving anyone network access.
Use a trusted source model and a private working folder. The browser can read model data, paths and notes.
Do not put a live installation, settings, cache, pictures or links in a public repository.

## First run

1. Unpack the complete skill into a new empty folder. Change into `msfs-model-viewer/viewer`. Check that
   `serve.py`, `viewer.config.example.json`, `tests/small_model.py` and `web/vendor/three/SHA256SUMS` exist.
   The adjacent `tools` folder must travel with it. Three.js is included under its own LICENSE.
2. Check `python --version` and `python -c "import numpy, PIL; print(numpy.__version__, PIL.__version__)"`.
   Use Python 3.12 as tested. If needed and approved, create an isolated environment with
   `python -m venv .venv`, activate it, run `python -m pip install numpy Pillow`, then repeat the check.
   The optional psutil package helps limit browser CPU use. Shots need an installed Chromium browser with WebGL 2.
3. In the new folder run these commands once. The first must stop with a settings prompt.
   The copy command refuses to overwrite existing settings.

   ```sh
   python -B shot.py doctor
   python -c "from pathlib import Path; Path('viewer.config.json').open('xb').write(Path('viewer.config.example.json').read_bytes())"
   python -B tests/small_model.py sample
   python -B -m unittest discover -s tests
   python -B shot.py doctor
   ```

   Check for OK, including the vendor digest test. Doctor must report Boxes, 72 triangles and one private node removed.
   If necessary set `browser` to the executable file in your local JSON and repeat doctor.
4. Run `python -B serve.py` in the foreground. Check the printed local address. Open
   `http://127.0.0.1:8765/` on this computer with the example settings. Check that Boxes loads,
   that you can orbit it and that the box named box 6 is absent. A blank page or a texture warning needs investigation.
5. In a second terminal in the same folder, with the same Python, run

   ```sh
   python -B shot.py --new sample --model small.gltf --size 360x240 --gpu off --out .viewer-cache/check.png
   python -B ../tools/open_parts.py sample/common/model/small.gltf --out .viewer-cache/open.csv
   ```

   Inspect the PNG and its .json sidecar. Expect a floor and five boxes. The independent open-edge check reads the original
   seven boxes and reports zero open parts. It does not apply the viewer's private list.
6. Stop the foreground process with Ctrl+C. Check that a fresh request to the local address fails.
   Never stop another person's server to free a port. Choose a free port and repeat the checks.

## Configure a real copy

Edit only `viewer.config.json`, or set `MSFS_VIEW_CONFIG` to a separate settings file.
Paths start beside that file. Check with doctor and restart after each change.

- Allow only dedicated model folders in `roots`. Keep `cache` separate. Use a new empty cache for each audience.
  Back up notes first. A change of settings selects a new cache namespace.
- Each model needs a short label, dir and model (a glTF filename, exterior or interior).
  Use base for a separate package and paint for a livery folder. Check the actual textures and node list.
- Review all `private_nodes` patterns against every model. Each must match geometry. Test a misspelling and
  expect refusal. Use [] only after checking that everything is safe to show. Inspect the result, including
  shared textures and metadata. Filtering geometry cannot remove confidential pixels from a shared sheet.
- Set parts, states, optional datum, default livery, behaviour folder and head boxes as described in SKILL.md.
  Try one named part and both endpoints of a state before relying on them.
- Leave link_address empty for local use. Only with explicit approval, front the loopback listener with an
  authenticated private HTTPS proxy over a private network or VPN. Set link_address to its HTTPS origin.
  Keep the bind at 127.0.0.1. Never forward an open port. Verify an unauthorised client is denied and
  an approved client can load the model. Only give access to people trusted with the whole source and notes.

## Updating and removing

Run the live page from a finished copy.
Test the next copy separately with the sample and a different port.
Switch only after checking the settings and notes, keeping the previous copy for rollback.

To remove, stop the server, withdraw any private proxy route, and verify neither address responds.
Archive the notes and settings privately. With owner approval remove only this installation, its dedicated cache
and its own environment. Check that the original model folder remains intact.
