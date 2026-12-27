---
name: msfs-model-decals-and-layers
description: Put markings and dirt layers on a Microsoft Flight Simulator 2024 model as thin decal meshes. Use when a decal flickers, floats, draws in the wrong order or does not draw at all, or when planning dirt that builds up and washes off.
---

# Decals and layers on models

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Evidence: one aircraft package and the installed SDK documentation. "Documented" means printed there; page names are given.
For pictures on the ground see `msfs-projected-mesh-decals`.

## First choose: paint or layer

- Bake fixed detail into the paint when the sheet has enough resolution. It costs no extra mesh, material or drawing.
- Decals are worth it for fine detail that repeats, for a marking sharper than the sheet, and for variants.
- Use a layer for what must appear, grow or wash off.
- Every see-through layer over a pixel draws that pixel again. Two or three layers in one place is a planning figure, not a
  measured limit: measure texture and draw cost.

## The mesh

- Keep the layer at most 1 mm over the surface (documented, "Airframe Details"). The smallest height that does not flicker is
  not measured yet.
- For dirt, the SDK describes one mesh for each kind, made from LOD2, trimmed to the places that get dirty and pushed outwards
  so that it does not clip ("Dirt And Grime").
- Observed: layers cut from coarser models did not follow the near skin, so the skin came through or the layer had to be
  pushed out by several millimetres. Measure the gap on whole triangles, not only at corners. Where a coarse layer cannot
  hold the limit, cut that part from the near skin and thin it out.
- Split a layer where the model moves: a flap or door carries its own piece.
- Cut each LOD's layer from the skin of that LOD, or bake the marks into the far textures and leave the layer out there. Never
  both: a baked mark under a decal shows twice.

## The material

- Use the Decal type. It is drawn only over Standard, ClearCoat, Anisotropic, FakeTerrain and SSS (documented, "FlightSim
  Materials").
- With the normal and occlusion blend factors at 0 the rivets and seams of the skin stay visible through the layer (seen
  repeatedly).
- Check the channel masks (scenery, terrain, SimObject). Observed: a scenery test object whose decals had only the SimObject
  channel on showed none of them. That the mask was the cause is inferred, not tested.

## Order

Documented:

- "Draw Order": a higher number is drawn above a lower one.
- "Decal": decals on top of each other should be in the same sub-mesh, or artifacts appear.
- "Airframe Details": overlapping decals with the same material flicker; duplicate the material.

These do not fit together easily: one mesh with two materials can be exported as two primitives. Which rule wins is untested
here. Test your own case: two overlapping layers in strong colours, first with the draw values reversed, then with the export
order reversed, camera moving. Look at order and flicker, inspect the exported primitives, and repeat with separate nodes if
the layers need separate levels.

## Layers that change

- A node shows one level from 0 to 1. Several materials on that node share it. Partial visibility needs version 2 of the
  model behaviours.
- Observed on two liveries: a fixed level handed to the dirt template (`GET_DIRT_LEVEL`) showed nothing at 0, half strength at
  0.5 and full at 1.
- Untested here: a level that changes while the simulator runs, and one that is still right after a restart.
- A level for the whole node and a soft edge are two things. Vertex alpha is documented for the edge ("Dirt And Grime");
  untested here.

## Checks

1. Smallest and largest gap to the skin, with the place of each.
2. Every spot that should be covered is covered; count the misses.
3. Most layers over one spot.
4. In the simulator at 5, 30 and 150 ft, camera moving slowly: no flicker, no floating edge at a flat angle.
