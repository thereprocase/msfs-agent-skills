---
name: fs24-airport-go
description: Make a Microsoft Flight Simulator 2024 airport for any real airport in the world, from scratch or from an older scenery, as a series of short sprints with pictures and a decision by the person at the end of each. Use when someone names an airport (ICAO code, name or place) and wants scenery for it, wants to restart or modernize an old airport scenery, or asks what to do next in such a project. Brings tools for the earth geometry, grid walk sheets, light spacing sketches, lamp placement, a planning map, day and night renders in Blender, and a checkpoint page.
---

# Airport, go

You run the project; the person owns it. Work in sprints. Each sprint ends with something to look at and one decision by the person. The deep craft is in the
sibling skills of this collection; this one says what to do in which order, and what not to get wrong.

Markers: "observed" was seen once in a real project, "inferred" is reasoned, "untested" has not been tried in the simulator.

## Five rules that decide the result

1. **The simulator's own aerial image rules the ground.** What you paint has to cover what is printed there. Surveys and charts say what exists and what it is
   called; they do not say where the print is. Exception: runway ends, lengths and headings come from the official survey.
2. **One source of meters.** All tools take their meters from `tools/fs24go/core.py`. Never type a "meters per degree" number. Observed: a value 0.06 percent off made
   features look up to 2 m out of place, and a day of false findings followed.
3. **Keep what is good, change what needs it.** Prior art drawn by hand over the same image is probably right. A difference from another source is a question, not an
   error. Log every change with its reason.
4. **Rough in everything before you finish anything.** Walls, roofs, heights and places for the whole airport first. Detail and textures after the first full load.
5. **Say how you know.** Every item is `seen`, `plan`, `rule` or `assumed`. A marked guess is useful, a hidden one is poison. Nothing "works in the simulator" until someone saw it there.

## Start

**Open with the map.** From a name or a code to a planning map takes minutes, and it needs no answers from the person. It shows them their airport at once, and it makes the
questions easy to answer.

1. Find the reference point, the field elevation and the runways in the two OurAirports tables (public domain):
   [airports.csv](https://davidmegginson.github.io/ourairports-data/airports.csv) and [runways.csv](https://davidmegginson.github.io/ourairports-data/runways.csv).
   Then `python tools/go.py new IDENT FOLDER --name "..." --lat .. --lon .. --up RUNWAY_HEADING`.
   `references/workspace.md` defines every file; read it once.
2. `go.py bootstrap --query --lat .. --lon .. --ident IDENT` prints what to download, also before there is a workspace. Run `bootstrap` with the files: runway, pavement outlines and buildings from public data.
3. Group the buildings into 5 to 12 areas, each one sitting of work, with working names: `go.py set --add-area`. `bootstrap` suggests areas as commands to copy; `set --move` and `set --remove` correct them. Then `go.py map`, look at it, and **send the picture**.
4. With the map, say in a few lines: how large the job is, what is known, what is missing, and what could stop it. The usual one is a blurry or cloudy simulator image there.
5. Then ask **one card of questions**, all at once, or none if the person says "just go": which date it should show (default: today); prior art and who made it; photos or drawings
   they have; free or paid, public or private; areas they care about most; when the simulator may be used.
6. Read `references/sprints.md` for the sprint you are in. Read `references/prior-art.md` if anything older exists.

If the person shares an album, look at every picture. Albums mix places: say which ones show this airport and how you know, and ask about the doubtful ones.

Needs Python 3.11 with numpy, Pillow, shapely and trimesh, pyproj for projected pictures, Blender 4.2 or later for renders, the MSFS 2024 SDK and the simulator for the
loads. Sprints 0 and 1 work without the simulator. Sprint 2 takes its pictures in it, and sprint 3 builds and loads there. Drawing, planning and writing the package need
no simulator. Only `scene` and `lamps-sheet` start Blender.

## The sprints

| # | Sprint | You show | The person decides |
|---|---|---|---|
| 0 | **Charter**: scope, date, rights, quality | one page, empty planning map | go, scope, what is off limits |
| 1 | **Sources and frame**: survey, charts, outlines, aerials, lidar, photos, register | source table, runway table, what is missing | what to trust, what they can photograph |
| 2 | **Base image**: the simulator's aerial as one picture with coordinates, and its offset from the survey | the picture with runway lines on it | offset accepted |
| 3 | **First light**: package with runways only, built and loaded | pictures from the simulator | the chain works |
| 4 | **Ground walk**: pavement, paint, taxi routes, signs, sector by sector | walk sheets, change log, map | each doubtful change |
| 5 | **Building rough-in**: all areas, walls and roofs | render of each area on its ground | quality bar on the first area, then the rest |
| 6 | **Lights**: airfield lights one by one, lamps on buildings and poles | spacing sketches, night renders | dark spots, lamp types |
| 7 | **Full load**: everything so far in the simulator, day and night | pictures from above and at eye level, punch list | order of the punch list |
| 8 | **Terrain**: mesh from lidar, seams tested first | test results, before and after | mesh density and its cost |
| 9 | **Surfaces**: ground materials, paint, building textures | material sheet, same views as sprint 7 | look, one area first |
| 10 | **Life**: jet bridges, vehicles, clutter, trees, working parts | walk-around | what is enough |
| 11 | **Speed and release**: LODs, collision, frame rates, seasons, license | measurements against a budget, checklist | release |

Order may change for a reason the person agrees with. **Two things do not move: sprint 3 comes before much work is built on guesses, and sprint 7 before detail.**
Small airfields: merge 5 and 6, skip 8 if the stock ground is good.

## The loop inside a sprint

1. **Plan**: three to seven lines in `NEXT.md`. What will be shown at the end?
2. **Work**, in parallel where parts do not touch. See "Helpers" below.
3. **Check yourself**: run the tools' checks, look at every picture at full size, compare with the photographs side by side. Fix before showing.
4. **Show**: `go.py page N` makes one page with the pictures, numbers, doubts and one to three questions. Send the pictures, do not only name them.
5. **Decide**: write the answer in the person's own words with `go.py decide N --words "..."`. Only the person's own message counts. Without it `go.py sprint N done` refuses.
   It also refuses to close sprint 4 or later while 3 is open, and 8 or later while 7 is open. `--because "TEXT"` goes past that and is recorded; use it only when the person wants it.
6. **Record**: log, register, planning map, README, commit. Then start the next sprint without waiting, if the answer allows it.

Between checkpoints go on without asking. Ask in between only if something costs money, cannot be undone, touches rights or the person's simulator, or if two sources
contradict each other on something large.

## Tools

`python tools/go.py COMMAND --ws FOLDER`; `go.py COMMAND --help` for options.

| Command | What you get |
|---|---|
| `new`, `status`, `set`, `sprint`, `decide` | the workspace, its progress and the decisions |
| `page` | one self-contained HTML page for a checkpoint |
| `scan` | private words, paths and addresses that must not be published |
| `bootstrap` | runways, pavement outlines, buildings from OurAirports and OpenStreetMap files, and a suggestion for the areas |
| `runways` | length and true heading from surveyed ends, against the layout |
| `runway-profile` | heights along each runway from lidar ground. Without them the simulator flattens the land around the runway |
| `offset` | shift between two sets of points, and whether it is worth anything |
| `sheets` | grid walk sheets: base image, layout and other aerials of each sector side by side |
| `missing` | official pavement that the layout does not have |
| `lights-check`, `lights-sketch`, `lights-xml` | gaps, doubles and lights on pavement; spacing sketches; rows for the airport file |
| `lamps-plan`, `lamps-sheet` | lamps mounted on walls, ceilings and poles, likely ones for dark walls; the fixture catalog as a picture (`lamps-sheet` starts Blender) |
| `map` | the planning map: areas, layers and progress |
| `scene` | day and night renders of the airport or one area (starts Blender) |
| `package` | the MSFS 2024 project folder, ready to build: runways, pavement, paint, lights, taxi routes, placed models. `--only runways` for sprint 3 |

## Helpers

If you can start other agents, use them for work that is wide and checkable: reading hundreds of photographs, searching permit drawings, one building group each, checking
catalog data. Two to six at a time. Give each its own output folder, the file format, the shared rules in one file, and what "done" means. Ask for `how` and
`confidence` on every row. **Then check their result yourself against something independent**, for example the distance of each lamp to the nearest wall. Their reports are
claims. Keep for yourself: the frame, the alignment, the ground walk decisions, everything the person sees.

## What went wrong before, so that it does not again

- Fitting the layout to official outlines instead of the printed image. The outlines are a checklist for missing pieces.
- Judging building positions by roofs in an aerial: high things lean, 7 m for a control tower. Use lidar, or the foot of the walls.
- Even light spacing. Real rows are tight in curves and wide on straights, divided evenly between tangent points.
- Lamps only where a drawing exists: the older, unpermitted walls stay black. Ask of every wall: what lights it? Dusk photographs answer it.
- A beam or brightness taken from a catalog although the drawing gave one.
- Trusting a picture made before the last change. Look at the file time.
- Deleting a temporary folder that held the only copy of a source.

## Siblings

Standards `msfs-scenery-standards` · sources `msfs-data-sourcing` · base image `msfs-imagery-georeferencing`, `msfs-sim-automation-and-capture`, `msfs-aerial-tiles` · ground
`msfs-ground-materials-and-patches`, `msfs-projected-mesh-decals` · airport file `msfs-airport-data-and-taxi-graph` · terrain `msfs-terraforming` · buildings
`blender-procedural-buildings`, `msfs-model-viewer`, `msfs-weathering-and-textures`, `msfs-model-decals-and-layers` · package `msfs-model-export-and-packaging`,
`msfs-devmode-live-build`, `msfs-compiled-package-verification` · moving parts `msfs-scripted-scenery-objects` · helpers `agent-collaboration-for-scenery` · release `msfs-release-checklist`.
They are beside this folder in the same collection; `references/local.md`, if it exists, says where they are on this computer and which Python and Blender to use. Without them, use the SDK documentation and say so.
