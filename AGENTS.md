# Agent instructions: MSFS 2024 scenery and aircraft skills

This repository holds skills for scenery and aircraft work in Microsoft Flight Simulator 2024. Each skill is one folder
with a `SKILL.md`. Before starting a kind of work listed below, read the matching `SKILL.md` in full and
follow it. Read more than one when the work spans them.

| When the work is | Read |
|---|---|
| Making a whole airport, or asked what to do next in one | `fs24-airport-go/SKILL.md` |
| Planning, accepting or reviewing any scenery zone | `msfs-scenery-standards/SKILL.md` |
| Building and inspecting scenery in a running simulator, or recovering from a hang | `msfs-devmode-live-build/SKILL.md` |
| Ground materials, aprons, patches over the aerial image | `msfs-ground-materials-and-patches/SKILL.md` |
| A unique picture or marking laid on the ground | `msfs-projected-mesh-decals/SKILL.md` |
| Changing terrain height: mounds, cuts, trenches, pads | `msfs-terraforming/SKILL.md` |
| Making scenery react to time, schedule or weather; lights switched by rule; a scenery SimObject that builds but does not draw | `msfs-scripted-scenery-objects/SKILL.md` |
| Registering outside imagery to the simulator's aerial image | `msfs-imagery-georeferencing/SKILL.md` |
| Finding, ranking and recording sources; choosing the date a scene represents | `msfs-data-sourcing/SKILL.md` |
| Modelling a building with a headless Blender script | `blender-procedural-buildings/SKILL.md` |
| Texturing, weathering, breaking repetition, texture memory | `msfs-weathering-and-textures/SKILL.md` |
| Exporting a model and making a buildable scenery project | `msfs-model-export-and-packaging/SKILL.md` |
| Driving DevMode windows by script; camera captures that show the wrong place or unloaded scenery | `msfs-sim-automation-and-capture/SKILL.md` |
| Replacing part of the aerial image with custom tiles | `msfs-aerial-tiles/SKILL.md` |
| Auditing an airport file; taxi graph, parking, lights, paint | `msfs-airport-data-and-taxi-graph/SKILL.md` |
| Proving what a build wrote; a part or texture missing with no error | `msfs-compiled-package-verification/SKILL.md` |
| Decals, markings and dirt layers on a model | `msfs-model-decals-and-layers/SKILL.md` |
| Lamps, dials and lit lettering on an aircraft | `msfs-aircraft-lights-and-glowing-parts/SKILL.md` |
| Inspecting model geometry offline, section cuts and repeatable shots | `msfs-model-viewer/SKILL.md` |
| Packaging a release bundle | `msfs-release-checklist/SKILL.md` |
| Briefing another agent, reporting to the owner, publishing a repository | `agent-collaboration-for-scenery/SKILL.md` |

## How to read the skills

- They are field notes from one airport project, one terminal model and one aircraft package. Check the installed SDK
  documentation before relying on a rule.
- Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.
- They name capabilities, not tools: run a shell command, take a screenshot, send keys to a window, start a
  background task, fetch a public page. Use whatever your environment provides for each.
- "The owner" is the person the scenery is made for. Decisions marked as the owner's are not yours to make.
- `<project>` is the scenery project folder; `<package>` is the package name.
