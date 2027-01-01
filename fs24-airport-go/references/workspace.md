# The workspace: every file and its format

All places are WGS84. GeoJSON and CSV keep `lon, lat` and `lat, lon` in their usual order: GeoJSON is lon first, CSV columns are named. Text is UTF-8 with LF.

```text
airport.json          what and where; pictures with coordinates
state.json            areas, layers, sprints, progress
decisions.json        the person's decisions, in their words
NEXT.md               plan of the current sprint
WALK.md               log of the ground walk: change, reason, evidence
sources.csv           register: id,what,date,from,rights,used_for,file
layout/               the ground: runways.csv, pavement.geojson, lines.geojson, lights.csv
layout/walk-grid.json keeps the names of the squares the same from one day to the next
official/             outlines of others for comparison, same GeoJSON form
buildings/GROUP/      placements.json and one .glb for each building
lamps/                lamps.csv, catalog.csv, plan.json, left-out.csv; styles.json and rows.json if you need them
out/                  everything the tools draw; can be made again
local/                private notes, never published (git-ignored)
references/           pictures and documents, never published (git-ignored)
```

## airport.json

```json
{
 "ident": "XXXX", "name": "Example Field", "lat": 50.0, "lon": 8.0,
 "up": 250.0,
 "pictures": {
  "sim": {"file": "references/sim.jpg", "crs": "EPSG:4326", "shift_e": 0.65, "shift_n": -0.93, "date": "", "source": "", "rights": "alignment only"}
 },
 "base": "sim",
 "private_words": []
}
```

- `lat`, `lon`: the reference point, near the middle. Everything local is measured from it.
- `up`: true heading that points up in drawings. Usually a runway heading, so that the long runway stands upright. Default 0.
- `pictures`: each needs a world file beside it, or `"world": [6 numbers]` in world file order. `shift_e` and `shift_n` are the meters to ADD to a place read from the
  picture to reach the survey. `base` names the simulator's image.
- **The layout lives on the base picture, without a shift.** The simulator prints that picture at its own coordinates, and your pavement has to cover it. The tools line the other pictures up
  with it by the difference of the shifts. Only runway ends come from the survey; an offset under 1 m hides under the runway's own edge.
- `light_presets` (optional): which LightPreset each color or kind uses, for example `{"blue": "MY_BLUE", "guard light": "MY_GUARD"}`.
- `lit_rooms` (optional): `["GROUP" or "GROUP/building"]`, buildings with light behind the glass at night.
- `terrain` (optional): `{"file": "x.npy"}`, a grid of heights in meters, rows along `v`, columns along `u`, with `x.json` beside it: `u0`, `v0`, `step`.
- `private_words`: names and words that `scan` must find. Better in `local/private.txt`, one on each line.

## state.json

```json
{
 "areas": [{"id": "terminal", "name": "Terminal", "u": -120, "v": 40, "layers": {"buildings": 2}}],
 "layers": [{"id": "pavement", "name": "Pavement", "step": 1}],
 "sprints": {"0": "done", "1": "open"}
}
```

Steps: 0 nothing, 1 information, 2 rough-in, 3 in the simulator, 4 finished. An area's `layers` override the airport-wide step. `u`, `v` are meters in the drawing frame: `v` along `up`,
`u` to its right.

## decisions.json

A list of `{"sprint": 5, "when": "2026-12-31T19:40", "words": "...", "means": "..."}`. `words` is what the person wrote, unchanged. `means` is your reading of it in one line.

## layout/runways.csv

`name,lat1,lon1,lat2,lon2,width_m,displaced1_m,displaced2_m,surface,source`. End 1 is where the first number of the name is painted (09 of 09/27): the heading from end 1 to
end 2 is about 10 times that number, plus the magnetic variation.

## layout/pavement.geojson, official/*.geojson

Polygons. Properties: `ref` (unique), `kind` (runway, taxiway, apron, road, grass, building, other), `name`, `surface`, `how`.

## layout/lines.geojson

LineStrings. `ref`, `kind` (center, hold, edge, stand, taxi, other), `name` (taxiway), `how`.

## layout/lights.csv

`row,order,lat,lon,kind,color,how,confidence,heading,note`. One line for each airfield light. `order` runs along the row; a light belongs to one row only. `kind`: taxiway edge, apron
edge, runway edge, threshold, end, approach, guard light, papi, other. `how`: seen, plan, rule, assumed. `heading` only for lights that look one way.

## buildings/GROUP/placements.json

```json
[{"file": "hangar-1.glb", "lat": 50.0001, "lon": 8.0002, "heading_true": 0, "grade_m": 101.2}]
```

glTF axes: x east, y up, z south at `heading_true` 0; origin on the ground. Name parts so that tools can find doors and glass: nodes with `door` in the name, materials with `glass`.

## lamps/lamps.csv

`id,group,building,kind,fixture,lat,lon,height_m,heading,tilt,cone,lumens,candela,kelvin,how,confidence,evidence,note`

- `building`: file name without `.glb`; empty for a lamp on its own pole. `height_m` above the ground there.
- `kind`: wall, flood, ceiling, pole, mast, obstruction. `heading` true, where it shines. `tilt` below horizontal, 90 is straight down. `kelvin` may be `red`.
- Empty numbers are filled from the catalog. Numbers in the row win over the catalog.

## lamps/catalog.csv

`id,name,family,shape,width_m,depth_m,height_m,lumens,kelvin,beams,mounting_m,era,place,checked,product,source`. `beams` is one or two cones as share/cone/tilt, separated by `;`.

## lamps/plan.json

Written by `lamps-plan`, read by `scene` and by your package step: `{"attached": [...], "poles": [...]}`. Each lamp has `id, fixture, candela, cone, kelvin, heading, tilt, how`. Attached ones have `model`
("GROUP/building"), `placement` (which entry of that group's placements.json, from 0), `mount` (wall, ceiling, deck, top), `at` [east, north, up] in meters from the model origin and, on walls, `out` [east, north]. Poles have `lat, lon, height, heads`.

**Before you put lamps into a model:** `at` and `out` are true east and north at the model's own place, after `heading_true`. Turn them back by `heading_true` first, because the simulator
turns the whole model again. Other keys: `more` (further beams of the same lamp), `base` (height of the deck a pole stands on), `moved` and `lowered` (how far the tool shifted it), `note`.

`lamps/styles.json` chooses the likely lamps of each group; `lamps/rows.json` adds rows along chosen walls. Their formats are in the docstrings of `load_styles` and `load_line_rows` in
`tools/fs24go/lamps.py`. Every row of `lamps.csv` ends in `plan.json` or, with a reason, in `left-out.csv`.
