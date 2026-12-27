---
name: msfs-devmode-live-build
description: Build and inspect scenery in a running Microsoft Flight Simulator 2024 through DevMode's Project Editor. Use when iterating on scenery without restarting the simulator, reading build results, dealing with caching, magenta materials, editor stalls or a hang.
---

# DevMode live build

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Terms: `<project>` is the scenery project folder and `<package>` the package name. "The owner" is the person
the scenery is made for. The Project Editor builds packages; the Scenery Editor is a separate DevMode panel
that shows and edits the contents of one asset group.

## Loop

1. Start the simulator, load a flight parked at the airport, set the date (season changes the aerial image's colour).
2. DevMode > File > Open project (once per session). File > Open recent lists earlier projects.
3. Edit source files on disk.
4. Project Editor > Build All in project. Repeat until the error report is empty; two passes are normal. A
   build that replaces or removes files leaves the package unmounted until the second pass: always run that one, also when
   the first report is empty, and check that the package is mounted.
5. Capture from fixed camera poses. Look at the capture.

Use the external package tool only for release builds; it starts its own simulator instance and cannot run beside one.

## Reading the build result

- `<project>/_PackageInt/_RPTErrors.xml` equal to `<RPTErrors/>` means no errors were reported.
- An empty report can accompany a failed layout. Also confirm the compiled files exist with new timestamps,
  compare the asset groups requested with those loaded, and compare every size in `layout.json` with the file on disk.
- A builder error log can persist from an older failure; check its timestamp.
- Large models may be stored compressed in the compiled model library, so a small library file is not by
  itself a sign of a failed compile.
- Adding an asset group to the package definition needs Project Editor > Project > Open Recent again, then Build All.
- After retiring a scenery source file, delete its stale compiled file before rebuilding: only that file,
  inside `<project>/_PackageInt/` or the package output folder, after listing its full path.
- When the XML report only names missing outputs, the reason is in `BuilderLogError.txt` under the simulator's application
  data folder. That log grew over several builds (observed): note its length and a hash of its content before you build. If that
  beginning is unchanged, read what follows it; otherwise the file was replaced, so read all of it.
- Observed in an aircraft package: a model using `ASOBO_unique_id` failed when any node had no id, and a mesh that no node
  uses failed the optimisation step. Check both before the build.

## Caching

- Observed for ground materials: a texture or material changed under the same name stayed cached for the session. Model textures reloaded in an earlier session. When in doubt, rename: give changed textures, and the models that use them, a revision suffix (`-r2`, `-r3`) so that names and GUIDs change, and write the new model GUID into every placement in the same step, else the object vanishes. Delete only the superseded texture and model files that you created, after listing them. Return to plain names before a release: that changes the GUIDs again, so write them into the placements again too.
- Model geometry reloaded on Build All in the cases tested.
- With live reload on, the simulator holds files open: write a shared texture once per export, not once per model.
- Closing a trial project leaves its assets visible. Restart the simulator for a clean baseline.
- Observed: rebuilt aerial tiles appeared only after DevMode > Tools > Teleport Window was used to go to a
  distant airport and back. A camera move, or a 90 km aircraft move through the API held for 45 s, did not
  refresh them. In a later session, tiles added during the session never drew; cause unknown. Judge tiles
  after a cold start. Further reading: `msfs-aerial-tiles`.
- Observed: a project replaced by another left its package mounted until a restart, and a second build with the same package
  id did not mount again. A new id for each test step mounts, but the package before it stays active beside it: restart, or make
  sure that only the version under test is mounted, before you compare.
- If the simulator crashes while you rebuild, turn live asset reloading off and stop writing into a package's sources while
  its project is open or building. Two crashes in one aircraft project ended that way (cause inferred).

## Reload an aircraft without a restart

Read from the SDK documentation (SimObject Editor, Project Editor, release notes); not yet timed or tested for stability by us.

| Change | Way | Restart |
|---|---|---|
| Cockpit cameras, lights, interactive points, contact point positions, position, angle and scale of attached objects | SimObject Editor with Live Edition: shown at once, also before saving | no |
| Other cfg values | Live Edition on, then save: the simulator resyncs the SimObject's cfg files. The SDK says that model and other files are not reloaded this way | no |
| Model, textures, XML, WASM, sound | Project Editor, Build and Mount on that one package | try it |
| Release test, performance figures | cold start: an edited package stays mounted until the simulator restarts | yes |

- A crash costs about as much as the restart it replaces, so trying is cheap. A reload that quietly does nothing costs more: you
  then judge the old version. After each reload read a version mark or a changed value back.
- Work on a copy of the sources: Live Edition writes into the files that it edits, and nothing else may write there during a build.
- The release notes list as fixed a crash when building the package of the aircraft in use, and one on WASM reload. Check that
  your SDK and simulator are newer than those entries.
- Set switches and other state again after a reload. Observed: a switch went back to its default.

## Magenta pavement (observed)

- After a live build in a fresh session, pavement drawn with the package's own materials rendered magenta.
  Loading the airport asset group once in the Scenery Editor (Project Inspector > Load in Editor) and closing
  it fixed it for the session. Cause unknown.
- Observed: after a live build in a fresh session, the package's pavement materials drew magenta while a second material library in the same package drew normally. Whether two material-library groups play a part is untested. Test the release build loaded from the Community folder (where the simulator loads add-on packages from), not only in the Project Editor.
- Never save from the Scenery Editor when the airport XML is hand-written: it reported unknown elements and
  a save rewrites the file from what the editor understood.
- Turn the developer camera off afterwards; captures through the camera API failed to acquire the camera while it was on.

## Files

- Observed: deleting a scenery source file the editor had loaded made every later build fail with
  "CompileMemory failed". Leave an empty valid file (`<FSData version="9.0"></FSData>`) in its place.
- "CompileMemory failed" also followed a build started while sources were still being written, a bulk
  re-export (which needs a second Build All) and a test swatch in the package (cause unknown). Do not take
  the message as proof of a deleted file. The log may say output files could not be opened for writing.
- Seen repeatedly: each edit of a large heightmap source file made the editor unresponsive for three to four
  minutes, then it recovered. Keep such files out of the live loop.
- Move superseded generator scripts that you created into `<project>/_archive/`, listing them first. Ask the owner before moving anything else. In one project a stale generator run overwrote hand-made output.

## Hangs

- "Not responding" is not a crash. Check CPU use and wait several minutes before acting.
- Stop only processes you started, by process ID. Never kill by name pattern. Confirm the process name and start time first.
- After stopping, wait until no simulator process exists before launching again. In one session a launch
  script mistook the dying process for the new one.
- After restart: load the flight, confirm the aircraft is parked and paused (not airborne), set the date,
  reopen the project. Slew mode left on by a teleport blocked camera captures until it was switched off.

## Captures

- Fixed poses (latitude, longitude, altitude, pitch, heading, field of view) make captures comparable.
- Before concluding that a change did nothing, capture close and low. In one session a 5 m mound was missed
  from 150 m away and reported as absent.
- Scenery objects of a new package were not drawn for a camera moved to a place 100 km from the aircraft;
  they drew once the aircraft itself was teleported there (observed).
- One capture per question. Name files for what they show.
- Evidence stays out of version control unless small; keep a hash manifest of untracked captures and cite
  the file in the commit message.

Driving the simulator's windows and the camera by script has its own traps. Further reading:
`msfs-sim-automation-and-capture`.
