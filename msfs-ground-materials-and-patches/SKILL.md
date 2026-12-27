---
name: msfs-ground-materials-and-patches
description: Author ground materials, aprons and feathered patches over the simulator's aerial image in Microsoft Flight Simulator 2024. Use when hiding prints in the image, laying grass, earth or gravel, or debugging ground that renders too dark, too bright or with a visible repeat.
---

# Ground materials and patches

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Terms: `<project>` is the scenery project folder and `<package>` the package name. "The owner" is the person
the scenery is made for; decisions marked as the owner's are not the agent's to make. A "print" is an object or mark printed in the aerial image.

## Materials

- Copy the file layout the simulator's Material Editor saves for a ground surface. The blend mode must be
  `Alpha Blend` or `Destination Alpha Blend`. Observed: with a hand-written `Opaque`, partial opacity added
  to the ground instead of blending and every falloff drew a bright rim.
- Albedo only. With a normal map bound, a polygon drew as an outline with no fill (observed; not retested
  under `Alpha Blend`).
- Observed: the material's Diffuse colour was not applied to ground. Three materials on one texture with
  different Diffuse values rendered alike (range tested only 0.89 to 1.0). Give each colour its own texture file.
- Brightness transfer is not one curve. Grass and gravel materials rendered about twice as bright as their
  texture value with a shoulder; two dirt-surface materials rendered at the texture value. Measure it: lay a
  swatch with fiducial squares, capture top-down at a fixed time, read the colour, then write the texture to
  hit the target. Transfer also depended on blend mode: `Alpha Blend` rendered about 0.9 times the opaque value (observed).
- The material's own de-tiling bends straight features into swirls and smears small clumps into streaks at
  eye level. Use it only on textures without stripes, lines or distinct clumps.
- Grass ground materials follow the simulator's seasonal tint. Observed: a textured grass material matched in
  summer stayed close in winter, while an untextured fixed-colour patch stayed tan against green.
- There is no per-apron tint. Each differently coloured neighbourhood needs its own material and texture.

## Draw order

- An Apron is a ground polygon that belongs to the airport element and takes a material; `priority` orders
  aprons among themselves. Polygons of a scenery group draw above all airport pavement, and their layer value
  orders them only among polygons of the same package: no value puts a polygon under airport surfaces.
  Observed: turf polygons covered a runway edge line. A patch that must end cleanly at a pavement edge is an
  Apron of the airport with a low priority, so runway and paved aprons draw over it; otherwise cut the polygon
  back to the pavement edge with a small margin.
- Stock apron turf: switch its surface drawing off rather than covering it.
- Apron falloff is in metres. Ground merging blends terrain colour into the apron. Tiling and stretch-UV are alternatives, not a pair.
- Aprons stack by priority. A later, higher apron can temporarily cover an outline that has not been cut back
  yet; record that it does.

## Patches over the aerial image

- Read the target colour from the image beside the patch, in the season of the capture.
- Ragged edge: resample the outline every few metres and move each point outward by a smoothed random
  amount, then fillet. A straight edge is what the eye follows.
- Falloff of 1.5 to 3 m feathers the edge.
- Because the edge fades, an outline built exactly on the read pavement edge showed a pale strip 0.6 to 0.9 m
  wide on every side; moving the finished outline outward by about 0.7 m removed it (observed).
- A patch sharper than its surroundings reads as a band from low height. Keep fine detail faint where the
  image beside it has none.
- Mowing stripes, if the image has them: measure period and contrast from the image.

## Hiding repetition

- Use large tiles (tens of metres) for mottled surfaces. A 12 m mottled tile read as a pattern from 150 m;
  48 m did not. Observed: a 48 m tile showed a straight seam although the texture wrapped (cause
  unknown; the simulator may restart ground UVs), so check for one and carry variation across large open
  areas with soft-edged patches rather than ever larger tiles.
- Generate textures from band-limited noise: filter white noise, scale each octave to unit spread before
  weighting (an unscaled sum is dominated by its finest octave). No stamped shapes: a blob that appears once
  per tile is counted by the eye across a long area.
- Leave large-scale variation out of a tile. Carry it with separate patches, a projected picture or objects.
- Check a 4 by 4 tiled preview before building.

## Checks

- Capture top-down and from eye level.
- Measure the rendered colour against the target; record both.
- Accept a patch from three captures at least: plan view in two seasons and one low view. They judge colour and season; the
  distances of `msfs-scenery-standards` come on top.

## Pavement joins and sheen

- Tell pavement from grass by colour, not brightness, so shadow on pavement stays pavement. Fit each straight
  edge to many samples with outliers dropped, then intersect the fitted lines. Read points from full-resolution
  gridded crops; a one-fifth-scale image put points metres off. Where the image cannot answer (trees,
  buildings, newer pavement) keep the existing outline. Every apron sharing a surface takes the same outline.
- Where two pavement materials meet on a hard edge, a step in tone or scale reads as a texture seam, not a
  paving joint. Match tone and tiling, or use one material, then draw the joint (sealant line, edge wear).
- Pavement that reads flat or shiny needs diagnosis: on models (for ground polygons see "Albedo only" above) normal strength, roughness variation (one uniform value
  gives one even sheen), edge shoulder, wear paths, paint thickness. Test sheen in clear weather to separate
  residual wetness from the material.
- Wear follows traffic: rubber at touchdown zones, aligned with the centreline.

## 3D grass and vegetation polygons

- The simulator's 3D grass grows on any grass, dirt, forest or turf surface type, at the same length for each
  (observed). A gravel surface type removes it.
- A material sets the surface type under it only at opacity 0.5 or more, unless its "Surface Type On
  Transparent Surface" flag is set (SDK page "The Material Inspector").
- Vegetation polygons plant the biome's trees and bushes, not grass. Density runs 0 to 62 with 31 as 100
  percent; scale runs 0 to 255. Out-of-range values were used silently in tests. A biome name on a polygon
  hides the polygon's material.
- Grass length belongs to the biome. Do not build custom biomes unless the owner requires them.

## Remove before release

Test fixtures (swatches, marker tiles). They also caused build failures in a live session (observed).
