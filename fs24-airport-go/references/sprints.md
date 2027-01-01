# The sprints, one by one

Each has: the goal, the work, the tools, what you show, the questions, and the gate. A gate is a check you can fail. Read only the sprint you are in.

## 0. Charter

Goal: both of you mean the same airport. Write half a page: which airport, which date it shows, public or private, free or paid, license, what must be great and what may be
plain, prior art and consent, when the simulator is free, which folders and machines you may use.

- List 5 to 12 areas that a person would name while walking around: terminal, cargo, north hangars, military side, old tower. Put them into `state.json`.
- Military or other sensitive places: outside shapes from published material only. Describe no security equipment. Follow the law of the country on photographs.
- Show: the page and the first map. Gate: every area has a place on the map; `go.py scan` is clean.

## 1. Sources and frame

Goal: know what exists, and what each source is good for. Read `sources-world.md`.

- Runway ends, lengths, displaced thresholds from the official survey into `layout/runways.csv`. `go.py runways`.
- Outlines: `go.py bootstrap`. Newest clear aerials, lidar, charts, permit drawings, photographs with date and place. One register row each in `sources.csv`, with rights.
- Ask the person for photographs. They are worth more than any other source for paint, signs, lamps and walls. Dusk pictures show every lamp at once.
- Show: runway table, source table, the biggest unknowns. Ask: which sources to trust, what can they photograph? Gate: every runway end from an official source, with date.

## 2. Base image

Goal: the simulator's own ground picture, outside the simulator, with coordinates.

- Take pictures of the bare stock airport from straight above, in tiles with 30 percent overlap, no added scenery, clear noon, settled image. A narrow lens from high up leans less. Observed:
  the developer mode's Top Down Camera is not truly orthographic. Work out the camera from known points, do not assume it. 0.15 m for each pixel is enough for paint.
- Stitch by coordinates, not by matching alone. Measure the error at places you did not use for the fit.
- Measure the offset between this picture and the survey on long straight things: runway side stripes at many cuts, both runways. `go.py offset`. Write it as `shift_e`, `shift_n`.
- The picture belongs to the simulator's makers: for lining up on your own computer only. Show it to the person here; never put it in a repository, a package or a
  published page.
- Show: the picture with the surveyed runways drawn on it. Gate: runway stripes fit within 0.5 m along the whole length.

## 3. First light

Goal: prove the chain with the smallest possible package: runways on the surveyed ends, one test box with a different color on each side.

- Build, load, look, take it out again. Write down build time, the log, the start position.
- Answers you need now: which way models face, whether heights fit, whether the stock airport is removed, whether stock buildings come through, whether your lights and materials show.
- Show: pictures from the simulator. Gate: seen by someone, with the date. Nothing big is built before this.

## 4. Ground walk

Goal: pavement, paint, taxi routes and signs that match the printed ground and the chosen date.

- With prior art: it is the base file, untouched, and changes are applied by a script, each logged in `WALK.md`. Without: draw on the base image, biggest first: runways, taxiways,
  aprons, then paint.
- `go.py sheets`. Go square by square. In each, compare layout, base image, newer aerials. Something differs? Ask why: old, moved, or only another source. Follow the thread to its end
  even into other squares, finish it, come back.
- Where the real airport changed after the base image was taken, new ground has to cover the old print: grass where pavement went, pavement where grass was.
- `go.py missing` at the end. It finds forgotten pieces. Do not trace it.
- Taxi lines run on the paint, not beside it. Names from the chart. Parking with size and type. Distance signs from the published length, all faces.
- Show: map, the five largest changes as before and after, doubtful ones. Gate: every square visited, every change logged, schema check clean.

## 5. Building rough-in

Goal: every building in the right place, with the right walls and roof, in plain colors.

- One area first, alone. Show it and agree on the quality. Then the others in parallel.
- Heights and roof slopes from lidar, or from shadows and stories where there is none. Walls at the foot, not at the roof edge. Openings from photographs; mark assumed ones.
- One model for each building, origin on the ground, doors and glass named as such. Check roofs against lidar and say the error.
- Show: `go.py scene --view day` for each area. Ask on the first area: is this the quality you want? Gate: no holes, no faces in the same plane, footprints inside 1 m.

## 6. Lights

- Airfield: one point for each real light. See them in sharp aerials, take the rest from plans, fill with the spacing rule of the country (ICAO Annex 14 or FAA AC 150/5340-30).
  `lights-check`, `lights-sketch`, `lights-xml`. Keep runway, approach and slope lights built in, so that pilots can control them; correct their type and place.
- Buildings: drawings first, then every photograph, then the question "what lights this wall?" `lamps-plan` mounts them and adds likely ones, marked as such.
- Real values: candela, color temperature, cone. Old lamps are orange or greenish white, new ones white or warm white. An airport has both.
- Show: sketches of each junction, night renders of each area beside a dusk photograph. Ask: where is it too dark? Gate: no light on pavement, none hanging in the air, no lamp dropped without a reason.

## 7. Full load

- Everything in the simulator. Pictures from above, at eye level on each ramp, on both approaches, at noon and at night. Same camera places every time from now on.
- Write a punch list with a picture for each item. Order it with the person.
- Gate: built without errors, loads, runway usable, the punch list exists.

## 8. Terrain

- Test seams on a few made-up hills before the real mesh: equal and different cell sizes, stitched and blended edges, turned patches. Build one package with one question each.
- Dense cells only where the ground is sharp: banks, cuts, ramps at hangars. Smooth elsewhere. Clean buildings and trees out of the lidar. Watch the height reference: lidar is usually
  above sea level (geoid), the simulator needs to be compared at a few measured places.
- Show: test results, one bank before and after. Gate: no steps at edges, runway profile kept, load time noted.

## 9. Surfaces

- One area to the end first. Ground materials, paint with wear, then building textures. New textures only; do not reproduce a photograph you may not use.
- Judge in two seasons, wet and dry, in noon and low sun. Show the same views as in sprint 7.

## 10. Life

- Jet bridges (stock ones first), marshalling, vehicles, carts, trees, windsocks, beacon, people only if wanted. Enough to feel used, not a car park.

## 11. Speed and release

- Measure on the ramp and on approach against the stock airport, same weather, same aircraft. LODs, fewer materials, collision. Then seasons, a few complete flights, credits, license, version.
- Show: numbers, the checklist, known faults in plain words. Ask: release? Publishing is always the person's own yes.
