# Changelog

Versions follow [Semantic Versioning](https://semver.org/): MAJOR.MINOR.PATCH. The current version is in
`VERSION`; each version is also a git tag and a release.

- PATCH: corrections and rewording that do not change what a skill tells an agent to do.
- MINOR: new skills, new lessons, or guidance that changes what an agent does.
- MAJOR: skills renamed, removed or restructured so that an installed copy must be replaced.

## 0.7.0 - 2027-01-01

Added fs24-airport-go: a workflow in twelve sprints for a whole airport anywhere on earth, with or without an older scenery, and its tools: workspace and decisions, planning map, grid walk sheets,
runway and offset checks, airfield light checks and sketches, lamp placement, day and night renders, checkpoint pages, a privacy scan and a package writer. The package writer's output passes the SDK
schema; it has not been built or loaded in the simulator yet. Two lessons from a hand-made airport that was: runways get a height profile (`runway-profile`), because a runway without one
flattens the land around it, and light presets are written in the number format that the package tool accepts.

## 0.6.1 - 2026-12-30

Licence changed from CC BY-NC-SA 4.0 to MIT, so that anybody can use the skills. No skill changed.

## 0.6.0 - 2026-12-27

Added msfs-model-viewer with a local setup guide, a synthetic model, comparison shots and geometry checks.

## 0.5.0 - 2026-12-27

Corrections after a review by models of other makers; each finding was checked in the text, some against the SDK page or by calculation.

- File comparison after install now starts with the list of files; replaced logs are recognised by content, not by length.
- Second build pass is required after replaced or removed files; a new package id leaves the old package mounted.
- Aerial image: what proves that a print belongs to it, datum offset apart from orientation, black seams, runway frame.
- Projected meshes: the SDK page contradicts itself on `drawOrder`, now said so.
- Weathering offsets that move nothing, slope of heaps, sun across seasons, real roof junctions, helper pages on loopback only.
- Added to `msfs-devmode-live-build`: what an aircraft can reload without a restart, by the SDK documentation, and how to notice a
  reload that did nothing. Added to `msfs-sim-automation-and-capture`: fades between clips.
- Exclusion polygon example no longer shows a `FlattenMode` value that may flatten.

## 0.4.0 - 2026-12-27

First lessons from an aircraft package, compared with the existing skills.

- New skills `msfs-compiled-package-verification`, `msfs-model-decals-and-layers` and
  `msfs-aircraft-lights-and-glowing-parts`.
- Corrected: the camera state numbers named no source field and disagreed with the documented `CAMERA STATE` variable;
  4096 px colour sheets were given at the BC1 size only.
- Added: a warning about releasing a scripted camera, saved cameras, reading menus from the simulator's UI debugger, where the
  builder's real error text is, live reload during crashes, 16 bit normal maps, wear computed from the surface, hub facets
  for discs, texture sides, vertex counts of compiled LODs, planted faults for every check.
- Added to `msfs-sim-automation-and-capture`: recording clips and data (separate processes, rate limits, colour order, scope of
  local variables, pause check, graphics memory), confirmation dialogs, the two field-of-view values.
- Narrowed: "`BLEND` alpha does not fade" now says that the material type was not recorded.
- Reviewed by three agents with different work: a build and judging agent, a simulator operator and the author's lead agent.
  Open questions are marked as untested, first of all which rule sets the order of overlapping decals.

## 0.3.0 - 2026-12-14

- New skill `msfs-scripted-scenery-objects`: behaviour code on scenery SimObjects (visibility and glow by
  time of day, clock and precipitation), lights that follow a ruled node, the file layout that drew, and a
  test-bench method. Tested in simulator 1.9.36 in the Project Editor and from an installed package.

## 0.2.0 - 2026-12-14

Second review pass over all fifteen skills.

- Corrected two statements that presented untested explanations as observations (magenta package materials;
  live builds and aerial tile files), and several measurements and menu paths.
- Safer wording for steps an agent could follow too literally: test installs use a separate empty Community
  folder, deletes and moves are limited to files the agent created, the owner is told before the agent takes
  the mouse and keyboard, a simulator the agent did not start is not closed without asking.
- Evidence markers (observed, seen repeatedly, inferred, untested, cause unknown) are defined once and used
  the same way in every skill; facts repeated across skills now use identical wording.
- Fetch limits stated in every skill that sends an agent looking for sources.

## 0.1.0 - 2026-12-14

First release: fifteen skills, `AGENTS.md` index, install notes.
