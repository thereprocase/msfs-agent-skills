---
name: msfs-airport-data-and-taxi-graph
description: Audit a hand-written Microsoft Flight Simulator 2024 airport file against published data and verify its taxi graph, parking, lights and paint in the simulator. Use before releasing an airport, when the compiler rejects taxi records, or when painted marks or lights do not appear where expected.
---

# Airport data and taxi graph

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Terms: "the owner" is the person the scenery is made for. The taxi graph is the set of taxi points, paths,
parking spots, hold-short points and names that traffic and the map use. A "print" is an object or mark printed in the aerial image.

## Audit against published data

Check each against the current official publication and record the source and date:

1. Runway length, width, ends, true heading and magnetic variation; displaced thresholds.
2. Edge, approach and end-identifier lights; approach slope indicator type, side and position.
3. Reference point and elevation; beacon; windsock.
4. Parking count and types; fuel.
5. Frequencies. The delete-airport element (which removes parts of the stock airport) does not delete the stock
   frequencies unless told to.
6. Taxiway names.

Where a chart and current imagery disagree, record both before using either. Keep a paint register with one
row per marking on every pavement.

## Records the schema does not catch

- Schema validation accepts incomplete taxi records. Observed: the compiler required a weight limit on each
  path and a name index on non-runway paths. Read the compiler's errors.
- Painted polygon colour attributes are documented as 0 to 255, but the compiler schema types them as
  ratios. Values of 0 to 1 drew correctly (observed, simulator 1.9.36).
- Painted polygons have no display-name or group attributes in the schema, unlike painted lines and hatched
  areas. This may be why the Scenery Editor reports "Unknown Painted Element" for them (inferred, not tested
  by removing them).
- A native painted polygon used for small marks compiled but drew nothing; a projected mesh inside the airport element drew (observed).

## Verify in the simulator

1. Dump the live facility through the simulator's data API and reconcile points, paths, widths, parking and
   names with the source by geometry (residual of a few centimetres).
2. Spawn from the world map at every stand. A direct teleport can land inside an occupied stand.
3. Roll an aircraft across every pavement join and confirm it stays on the ground.
4. Test automated traffic and controller routing.
5. Check facility elevation against the published value.

## Lights and prints

- The aerial image shows pale prints of the real light bases and indicator pads. The simulator's generated
  edge lights and indicator units can stand metres off them. Hand-place lights onto the prints (edge lights
  snapped to vertices, with a preset and fixture model).
- Indicator bias and spacing attributes worked on a type the documentation does not list for spacing (observed).
- Check at night, and check light colours towards each runway end.

## Runway and pavement material notes (observed)

- Setting the sealed-joint opacity to 0 removed heavy black lines over painted runway arrows; crack opacity alone did not.
- Keep a runway material's original repeat counts; changing them gave a soft, mottled surface.
- Opaque aprons laid over a road erased its paint or left banded seams; projected ribbons did not.
- A scoped exclusion for one object class (a windsock) removed a stock pole without clearing its neighbours.
- Exclude terrain-mesh buildings and vegetation where needed, not only library buildings. Tree scale below a
  threshold made trees vanish.
