# Changelog

Versions follow [Semantic Versioning](https://semver.org/): MAJOR.MINOR.PATCH. The current version is in
`VERSION`; each version is also a git tag and a release.

- PATCH: corrections and rewording that do not change what a skill tells an agent to do.
- MINOR: new skills, new lessons, or guidance that changes what an agent does.
- MAJOR: skills renamed, removed or restructured so that an installed copy must be replaced.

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
