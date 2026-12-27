---
name: msfs-release-checklist
description: Checklist for turning a Microsoft Flight Simulator 2024 scenery project into a release bundle. Use before packaging, when installing a build for a final check, and when recording what a release contains.
---

# Release checklist

Terms: `<project>` is the scenery project folder and `<package>` the package name. "The owner" is the person
the scenery is made for. The Community folder is where the simulator loads add-on packages from.

## Before building

1. Plain material, texture and model names: no revision suffixes left from live iteration.
2. Test fixtures removed: swatches, marker tiles, diagnostic scenery files and their stale compiled output.
3. Asset register regenerated: triangles, textures and LODs per model.
4. Performance measured against the budget, with the evidence file named.
5. Temporary or dated states (for example works under construction) named in the release notes, with how they differ from the official diagram.

## Build

1. Close the simulator fully. If you did not start it, ask the owner to close it; stop only a
   process you started, by process ID.
2. Run the package tool on the project file by absolute path with its no-pause option.
3. Audit the output: error report empty, asset groups requested equal to those loaded, every size in
   `layout.json` equal to the file on disk, no leftover files from retired sources.
4. Call it compiled only when the process ended with success, the error report can be parsed and holds zero errors,
   `layout.json` matches the files and your own check of expected parts passes. Further reading:
   `msfs-compiled-package-verification`.
5. Compare parts, textures, animations and settings with the last released package. Every loss gets a written reason or is
   mended.

## Check the installed package

1. Install the bundle into a separate, empty test Community folder. One copy of the add-on only. Never
   delete or move the owner's packages; move other add-ons only with the owner's approval, into a dated
   folder, with a restore note written first.
2. Cold start. Compare the installed files with the build output. The two sides must hold the same list of files; then compare each file's SHA-256: a
   missing or a left-over file shows in no hash.
3. Review captures from the fixed poses, by day and at night, in two seasons.
4. Taxi and fly a circuit under a normal load, not only with a free camera.
5. Look at the boundary with stock scenery.

## Record

- The bundle's SHA-256 and the commit it was built from.
- The dated state of the previous package, kept so it can be restored; key rollback copies by a hash of the package state.
- What was not tested.
- The owner reviews captures before a bundle is called released.

## Do not

- Do not change the bytes of a bundle after its hash is recorded.
- No pixel of third-party or reference imagery goes into a texture, tile or package.
- Do not call the release done from a clean build alone.
