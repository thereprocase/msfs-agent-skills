---
name: msfs-compiled-package-verification
description: Prove what the Microsoft Flight Simulator 2024 package tool actually wrote. Use after a build, when a part, texture or layer is missing with no error, or before calling a package releasable.
---

# Checking the compiled package

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Evidence: one aircraft package and several scenery packages, built with the SDK's command line package tool. "Documented"
means printed in the installed SDK documentation.

## When a build counts as compiled

Use fresh output and temporary folders. All of these, from this run:

1. The process ended by itself and reports success.
2. The XML error report exists, can be parsed and holds zero errors. A missing, empty (0 bytes) or broken report is a fail.
3. `layout.json` exists and matches the files on disk.
4. Your own check against the list of expected parts and textures passes.

None of them is enough alone. Observed: a scenery build with an empty error list contained no textures at all, because the
pictures lay in a folder inside the model and not in the shared `ModelLib/texture`.

## Where the real error text is

- The XML report can name only the missing outputs. `BuilderLogError.txt` under the simulator's application data folder names
  the file, the node and the cause.
- That log grew over several runs (observed on Windows). Note its length and a hash of its content before you start.
  If that beginning is unchanged, read what follows it; otherwise the file was replaced, so read all of it. A new log can be
  longer than the old one.

## Quiet failures seen

| Symptom | Cause | Check before the build |
|---|---|---|
| Model not written | A node without an id in a file that uses `ASOBO_unique_id` | Every node has an id, no id twice in a model |
| Model not written | A mesh that no node uses | List unused meshes |
| No `layout.json`, some textures missing | A texture side under 8 px or not a multiple of 4 (documented limits, "Texturing Technical Information") | Each side for itself; rectangles are fine: 8x12 passes, 4x8 and 1023x1024 fail |
| Faces missing or torn in one part | A disc closed by a fan: 288 faces met in one point; a fan of 146 survived, the limit is unknown | Give discs a hub facet; compare the compiled triangles with the intended surface, names and counts do not show it |
| Textures missing, report empty | Textures outside the shared model texture folder | Paths in the build's input list |

## Compare with the source

1. Part names: every named part of the source model is in the compiled model.
2. Points and faces per LOD, counted in the compiled file. The tool splits points: 6 and 9 percent more on two models.
3. Textures: number, size, format and mips, read from the header of the compiled file.
4. Normal maps: compare decoded slopes with the 16 bit source, and look at reflections separately.

## Compare with the last release

- List parts, textures, layers, animations and settings of the last released package beside the new one.
- Everything that is gone needs a written reason, or it is mended. Changes nobody wanted are found here, not in the
  simulator.

## Test the check

- Plant one fault for each check (a renamed part, a missing id, a texture of 1023 px) and see it fail.
- A check that looked at zero items fails.
- Build into fresh output and temporary folders. Never patch a finished build: mend the source and build again.

## Still open

- Whether a build from DevMode and one from the command line tool give the same files (untested).
