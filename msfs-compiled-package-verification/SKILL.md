---
name: msfs-compiled-package-verification
description: Prove what the Microsoft Flight Simulator 2024 package tool actually wrote. Use after a build, when a part, texture or layer is missing with no error, or before calling a package releasable.
---

# Checking the compiled package

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Evidence: one aircraft package and several scenery packages, built with the SDK's command line package tool. "Documented"
means printed in the installed SDK documentation.

## When a build counts as compiled

All three, read from files written by this run:

1. `layout.json` exists in the package.
2. The XML error report in the temporary build folder is empty.
3. Your own check of the package passes.

A running process, an exit code of 0 or an empty error report alone proves nothing. Observed: a scenery build with an empty
report contained no textures at all, because the pictures lay in a folder inside the model and not in the shared
`ModelLib/texture`.

## Where the real error text is

- The XML report can name only the missing outputs. `BuilderLogError.txt` under the simulator's application data folder names
  the file, the node and the cause.
- That log is never cleared. Note its length or the time before you start, and read only what follows.

## Quiet failures seen

| Symptom | Cause | Check before the build |
|---|---|---|
| Model not written | A node without an id in a file that uses `ASOBO_unique_id` | Every node has an id, no id twice in a model |
| Model not written | A mesh that no node uses | List unused meshes |
| No `layout.json`, some textures missing | Texture sides not a multiple of 4 | Every side a multiple of 4 and at least 8 |
| Faces missing or torn in one part | A disc closed by a fan: 288 faces met in one point | Give discs a hub facet; list the largest fans |
| Textures missing, report empty | Textures outside the shared model texture folder | Paths in the build's input list |

## Compare with the source

1. Part names: every named part of the source model is in the compiled model.
2. Points and faces per LOD, counted in the compiled file. The tool splits points: 6 and 9 percent more on two models.
3. Textures: number, size, format and mips, read from the header of the compiled file.
4. Normal maps: a 16 bit source stays precise in the compiled file (measured); an 8 bit source does not become better.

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
