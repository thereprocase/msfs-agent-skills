# msfs-agent-skills

Skills for coding agents that build for Microsoft Flight Simulator 2024: airports, ground work, buildings, the
tooling round them, and first lessons from an aircraft.

Status: field notes from one airport project, one terminal model and one aircraft package. Each rule records what was
seen to work or fail there. Check the installed SDK documentation before relying on a rule.

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Current version: **0.7.0** (see `CHANGELOG.md`). Versions follow semantic versioning; each is a git tag and a
release, so an installed copy can be compared by its `VERSION` file.

## Skills

| Folder | Use it when |
|---|---|
| `fs24-airport-go` | **Start here for a whole airport:** any real airport, from a code to a package, in sprints with a decision by the person after each. Brings its own tools. |
| `msfs-scenery-standards` | Accepting or reviewing any scenery work: the rules a zone must pass. |
| `msfs-devmode-live-build` | Building and looking at scenery in a running simulator through DevMode. |
| `msfs-ground-materials-and-patches` | Authoring ground materials, aprons and patches over the aerial image. |
| `msfs-projected-mesh-decals` | Laying a unique, non-repeating picture or marking on the ground. |
| `msfs-terraforming` | Changing terrain height: mounds, cuts, trenches, flattening. |
| `msfs-scripted-scenery-objects` | Scenery that reacts to time, schedule or weather through behaviour code; lights switched by rule. |
| `msfs-imagery-georeferencing` | Registering outside imagery to the simulator's own aerial image. |
| `msfs-data-sourcing` | Finding and recording the sources a model or airfield is built from. |
| `blender-procedural-buildings` | Modelling a building with a headless Blender script. |
| `msfs-weathering-and-textures` | Texturing, breaking repetition, weathering and memory budgets. |
| `msfs-model-export-and-packaging` | Taking a model from glTF to a buildable scenery project. |
| `msfs-sim-automation-and-capture` | Driving DevMode windows by script and taking repeatable camera captures. |
| `msfs-aerial-tiles` | Replacing part of the aerial image with custom tiles, or deciding not to. |
| `msfs-airport-data-and-taxi-graph` | Auditing an airport file and verifying taxi graph, parking, lights and paint. |
| `msfs-compiled-package-verification` | Proving what the package tool wrote; finding parts or textures that vanished without an error. |
| `msfs-model-decals-and-layers` | Markings and dirt layers on a model: flicker, order, height, layers that change. |
| `msfs-aircraft-lights-and-glowing-parts` | Lamps, dials and lit lettering that must glow, go dark or light their surroundings. |
| `msfs-model-viewer` | Inspecting source models offline, comparing views and measuring sections. |
| `msfs-release-checklist` | Turning a project into a release bundle and recording what it contains. |
| `agent-collaboration-for-scenery` | Briefing another agent, reporting to the owner, publishing a repository. |

## Install

Each folder is one skill: a `SKILL.md` with `name` and `description` in its front matter, then plain
Markdown. Each skill can be used alone and defines its own terms; some name a sibling skill as further reading.
None depends on a particular agent's tools; each names
capabilities (run a shell command, take a screenshot, start a background task) and leaves the means to the
agent. They are meant to work with any coding agent, for example Claude Code, Google Antigravity or OpenAI
Codex.

- **Agent with a skills directory:** copy the skill folders you want into that directory (see your agent's
  documentation for its name) and restart the agent. The front matter tells it when to load each one.
- **Agent that reads `AGENTS.md`:** keep this repository's `AGENTS.md` and skill folders in the workspace,
  or link to them from the workspace's own `AGENTS.md`. It indexes every skill and tells the agent to read
  the matching `SKILL.md` before starting that kind of work.
- **Any other agent:** paste or attach the relevant `SKILL.md` at the start of the task.

## Conventions used in the skills

- `<project>` is the scenery project folder; `<package>` is the package name.
- "The owner" is the person the scenery is made for. Decisions marked as the owner's are not the agent's to make.
- Runway frame: `s` metres along the runway from its pavement end, `c` metres to the right of the centreline.
  Reading positions in this frame keeps notes comparable between images.

Author: Repro (thereprocase)

## Licence

MIT; see `LICENSE`. Use, change and share the skills for any purpose; keep the copyright notice with copies.
The model viewer includes three.js under its own MIT licence, `msfs-model-viewer/viewer/web/vendor/three/LICENSE`.
