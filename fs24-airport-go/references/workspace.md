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
layout/taxi.json      taxi routes and stands, if you have them
layout/walk-grid.json keeps the names of the squares the same from one day to the next
official/             outlines of others for comparison, same GeoJSON form
buildings/GROUP/      placements.json and one .glb for each building
buildings/GROUP/msfs/ the same buildings as models for the simulator, if you have them
lamps/                lamps.csv, catalog.csv, plan.json, left-out.csv; styles.json and rows.json if you need them
project/              the MSFS 2024 project that `package` writes; can be made again
out/                  everything the tools draw; can be made again
local/                private notes, never published (git-ignored)
references/           pictures and documents, never published (git-ignored)
```

## airport.json

```json
{
 "ident": "XXXX", "name": "Example Field", "lat": 50.0, "lon": 8.0,
 "up": 250.0, "elevation_m": 110.5,
 "pictures": {
  "sim": {"file": "references/sim.jpg", "crs": "EPSG:4326", "shift_e": 0.65, "shift_n": -0.93, "date": "", "source": "", "rights": "alignment only"}
 },
 "base": "sim",
 "private_words": []
}
```

- `lat`, `lon`: the reference point, near the middle. Everything local is measured from it.
- `up`: true heading that points up in drawings. Usually a runway heading, so that the long runway stands upright. Default 0.
- `elevation_m`: field elevation in meters above mean sea level. `package` needs it.
- `pictures`: each needs a world file beside it, or `"world": [6 numbers]` in world file order. `shift_e` and `shift_n` are the meters to ADD to a place read from the
  picture to reach the survey. `base` names the simulator's image.
- **The layout lives on the base picture, without a shift.** The simulator prints that picture at its own coordinates, and your pavement has to cover it. The tools line the other pictures up
  with it by the difference of the shifts. Only runway ends come from the survey; an offset under 1 m hides under the runway's own edge.
- `light_presets` (optional): which LightPreset each color or kind uses, for example `{"blue": "MY_BLUE", "guard light": "MY_GUARD"}`. `package` defines each of them in the airport file, except
  names that begin with `DEFAULT_`: those have to be known to the simulator. `DEFAULT_TAXI_EDGE` was seen to work (blue edge lights).
- For `package` (all optional): `package` `{"name": "fs24-xxxx", "creator": "..."}`; `paint_style` `faa` or `icao`; `surfaces`, the GUID of a material for a surface, such as
  `{"asphalt": "{...}"}`; `model_turn`, degrees added to `heading_true` of every model (default 180, see sprint 3); `magvar`, written as it is. The SDK page says west is positive; the airport
  that we have read holds 345 for a variation of about 15 degrees west. Check it on the compass.
- `lit_rooms` (optional): `["GROUP" or "GROUP/building"]`, buildings with light behind the glass at night.
- `terrain` (optional): `{"file": "x.npy"}`, a grid of heights in meters, rows along `v`, columns along `u`, with `x.json` beside it: `u0`, `v0`, `step`.
  For `runway-profile` it has to be bare ground above mean sea level (geoid).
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

An entry with `because` records a closed gate that was passed; its `words` are empty and it is no decision.

A list of `{"sprint": 5, "when": "2026-12-31T19:40", "words": "...", "means": "..."}`. `words` is what the person wrote, unchanged. `means` is your reading of it in one line.

## layout/runways.csv

`name,lat1,lon1,lat2,lon2,width_m,displaced1_m,displaced2_m,surface,source`. End 1 is where the first number of the name is painted (09 of 09/27): the heading from end 1 to
end 2 is about 10 times that number, plus the magnetic variation.

Two more columns are optional and used by `package`: `markings` (none, basic, precision; default basic on hard surfaces) and `edge_lights` (NONE, LOW, MEDIUM, HIGH; default NONE).

## layout/runway-profile.csv

`runway,ratio,height_m`. `runway` is the name in `runways.csv`, with the same end first. `ratio` runs from 0 at end 1 to 1 at end 2; both must be there. `height_m` is above mean sea level
(geoid). `go.py runway-profile` writes it from `terrain`; without lidar, write at least the published threshold elevations by hand. `package` turns it into RunwayDeformation points.
Without it the simulator flattens the runway and the ground around it to one height: at a real airport one end stood 9.3 m too high.

## layout/pavement.geojson, official/*.geojson

Polygons. Properties: `ref` (unique), `kind` (runway, taxiway, apron, road, grass, building, other), `name`, `surface`, `how`. `package` leaves out runway and building. Optional `priority`: a
higher one is drawn over a lower one (default 0, grass -1).

## layout/lines.geojson

LineStrings. `ref`, `kind` (center, hold, edge, stand, taxi, other), `name` (taxiway), `how`. Optional `paint`: a PaintedLine type of the SDK, such as
`SERVICE_DASHED` or `HOLD_SHORT_BACKWARD`. Without it, `package` paints center, taxi and stand lines as DEFAULT, hold as HOLD_SHORT_FORWARD, edge as EDGE_LINE_SOLID, and leaves out other.

## layout/taxi.json

```json
{
 "points": [{"id": "A1", "lat": 50.0008, "lon": 8.0}, {"id": "A-hold", "lat": 50.0005, "lon": 8.0, "hold": true},
            {"id": "R1", "lat": 50.0, "lon": 8.0}, {"id": "R2", "lat": 50.0, "lon": 8.004}],
 "stands": [{"id": "S1", "lat": 50.001, "lon": 8.0, "heading": 180, "radius_m": 12, "type": "RAMP_GA_MEDIUM", "name": "PARKING", "number": 1}],
 "paths": [{"from": "A1", "to": "A-hold", "name": "A", "width_m": 15}, {"from": "A1", "to": "S1"},
           {"from": "R1", "to": "A-hold", "name": "A"}, {"from": "R1", "to": "R2", "runway": "09/27", "width_m": 30}]
}
```

- Every `id` is used once, across points and stands. Paths name them. Every place where paths meet needs a point.
- `hold`: a hold short point; its paint comes from `lines.geojson`. `reverse: true` turns it round. `heading` is true. `type` and `name` of a stand are words of the SDK page "Taxiway XML Properties".
- A path to a stand becomes a parking path. One with `runway` lies on that runway. Names have up to 8 letters. Without this file the package has no taxi routes and no parking, and the command says so.

## layout/lights.csv

`row,order,lat,lon,kind,color,how,confidence,heading,note`. One line for each airfield light. `order` runs along the row; a light belongs to one row only. `kind`: taxiway edge, apron
edge, runway edge, threshold, end, approach, guard light, papi, other. `how`: seen, plan, rule, assumed. `heading` only for lights that look one way.

## buildings/GROUP/placements.json

```json
[{"file": "hangar-1.glb", "lat": 50.0001, "lon": 8.0002, "heading_true": 0, "grade_m": 101.2}]
```

glTF axes: x east, y up, z south at `heading_true` 0; origin on the ground. Name parts so that tools can find doors and glass: nodes with `door` in the name, materials with `glass`.

## buildings/GROUP/msfs/

Models that the simulator can build: for `hangar-1.glb` a definition `hangar-1.xml` (`<ModelInfo guid="{...}">` with its LODs) with the `.gltf`, `.bin` and textures that it names, in folders as you
like. `package` copies them and places each model by `placements.json`. A `.glb` alone is not enough; it is named in the output and left out. See `msfs-model-export-and-packaging`.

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
turns the whole model again. Other keys: `more` (further beams of the same lamp), `base` (height of the deck a pole stands on), `moved` and `lowered` (how far the tool shifted it), `note` (also says when another fixture or building was used than the row names).

`lamps/styles.json` chooses the likely lamps of each group; `lamps/rows.json` adds rows along chosen walls. Their formats are in the docstrings of `load_styles` and `load_line_rows` in
`tools/fs24go/lamps.py`. Every row of `lamps.csv` ends in `plan.json` or, with a reason, in `left-out.csv`.
