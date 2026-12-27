---
name: msfs-model-decals-and-layers
description: Put markings and dirt layers on a Microsoft Flight Simulator 2024 model as thin decal meshes. Use when a decal flickers, floats, draws in the wrong order or does not draw at all, or when planning dirt that builds up and washes off.
---

# Decals and layers on models

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Evidence: one aircraft package and the installed SDK documentation. "Documented" means printed there; page names are given.
For pictures on the ground see `msfs-projected-mesh-decals`.

## First choose: paint or layer

- Anything that never changes belongs in the paint. It costs no extra mesh, material or drawing.
- Use a layer only for what must appear, grow, wash off or differ without a new texture set.
- Every see-through layer over a pixel draws that pixel again. Plan at most two or three layers in one place (inferred).

## The mesh

- Keep the layer at most 1 mm over the surface (documented, "Airframe Details"). The smallest height that does not flicker is
  not measured yet.
- For dirt, the SDK describes one mesh for each kind, made from the second far model, trimmed to the places that get dirty and
  pushed outwards so that it does not clip ("Dirt And Grime").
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

The documentation gives two rules that do not fit together, so follow both until you have tested it:

- "Draw Order": the number strictly sets the order of decals, higher lies above.
- "Decal": decals on top of each other must be in the same sub-mesh.
- "Airframe Details": overlapping decals with the same material flicker; duplicate the material.

Safe reading: overlapping layers in one mesh, each with its own material and its own number. If each layer needs its own
level, it needs its own node; test that case for flicker.

## Layers that change

- A node shows one level from 0 to 1. Several materials on that node share it.
- Observed: a fixed level of one's own, handed to the dirt template, showed nothing at 0, half strength at .5 and full at 1.
- Untested here: a level that changes while the simulator runs, and one that is still right after a restart.
- Documented: vertex alpha fades the edge of a dirt mesh. Untested here.

## Checks

1. Smallest and largest gap to the skin, with the place of each.
2. Every spot that should be covered is covered; count the misses.
3. Most layers over one spot.
4. In the simulator at 5, 30 and 150 ft, camera moving slowly: no flicker, no floating edge at a flat angle.
