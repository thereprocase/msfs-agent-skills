---
name: msfs-terraforming
description: Change terrain height in Microsoft Flight Simulator 2024 scenery with flattening polygons and heightmap rectangles. Use for mounds, cuts, trenches and pads, and when a terraforming change compiles but does not appear.
---

# Terraforming

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Terms: `<project>` is the scenery project folder and `<package>` the package name. "The owner" is the person
the scenery is made for; decisions marked as the owner's are not the agent's to make. Falloff is the distance over which a flattening polygon blends back to the surrounding terrain.

## What worked

A flattening Polygon in its own scenery file, set above or below the ground, with a falloff distance that
makes the sloped sides:

```xml
<Polygon displayName="site mound" altitude="100.00">
  <Attribute name="UniqueGUID" guid="{359C73E8-06BE-4FB2-ABCB-EC942F7761D0}" type="GUID" value="{...}"/>
  <Attribute name="FlattenMode" guid="{065e9d4d-6984-4d2a-91fd-3c33c4f53b22}" type="UINT8" value="1"/>
  <Attribute name="FlattenFalloff" guid="{5548fdb5-2267-4328-8e6f-fd0a45adec8f}" type="FLOAT32" value="6.00"/>
  <Vertex lat="..." lon="..."/>
</Polygon>
```

- Observed: of two otherwise identical raised polygons, only the one with `FlattenMode` 1 drew, the
  opposite of the SDK table (page "Scenery XML Properties", Polygon: 0 enabled, 1 disabled). If that holds,
  every polygon given `FlattenMode` 1 (material, exclusion, vegetation) flattens terrain to its altitude; on
  flat ground at the right altitude this goes unnoticed. Set `FlattenMode` explicitly on every polygon and
  test on sloping ground.
- Observed: polygon altitude and the project heightmap value differed by a constant at the test site,
  an offset of tens of metres, close to the geoid separation there (orthometric height H = ellipsoidal
  height h minus geoid separation N). The sign and size are
  site-specific: measure the offset, do not assume it. The SDK states that Rectangle altitude is ellipsoidal
  and gives no reference for Polygon altitude.
- It applies under aprons and projected meshes.
- No editor stall when the file changes.

## Limits of the terrain mesh

- It cannot hold a small top. The records disagree on the smallest plateau that holds. Observed in one test:
  tops from 1 m to 4.6 m radius all came out as cones. Observed in another: a 1 m radius top drew flat and a
  2.6 m radius top drew as a mound. Expect cones, not rounded heaps, below roughly 10 m across.
- Observed: overlapping flattening polygons (a crown on a shoulder) drew nothing at all. One polygon per feature.
- Observed: a trench 1 to 3 m wide showed little depth.

## What did not work

- A second heightmap Rectangle stacked over the project's base heightmap rectangle, with a higher priority
  and its border matched to the base heights: compiled, never drew. Not resolved.
- Seen repeatedly: each edit of a large heightmap source file made the editor unresponsive for three to four
  minutes, then it recovered. Keep such files out of the live loop.

## Pattern for natural heaps

Terrain gives mass and shadow; a model gives the shape.

1. A low swell (about 0.35 m, wide falloff) under each heap, so the foot sits on a rise. The point the mesh
   makes stays inside the model.
2. A low-poly heap model on top: bell profile `z = h/2 (1 + cos(pi t))` with `t` from centre to edge, which
   gives a rounded top and a foot that flares flat. The slope half way is atan(pi h / 2R): 30 degrees at h = 0.37 R. A plain dome meets the
   ground at a hard edge and reads as a boulder.
3. Lopsided footprint, lobes on the outline, random heading, different seed per heap. About 400 triangles each.
4. Paint a matching apron on the ground under the foot. In our scenery test the attempted fades of a model edge (vertex-colour alpha, texture alpha with `BLEND`) drew solid; the material type was not recorded. Further reading: `msfs-projected-mesh-decals`, and `msfs-model-decals-and-layers` for materials that did fade.

## Keep it reversible

- Terraforming for a temporary state goes in its own file, written by a script with a `--remove` option that
  empties the file.
- Never edit the base heightmap for a temporary state. Keep any height change as a difference raster with a
  small record: extent, grid step, minimum and maximum, the date of the state, the decision it belongs to,
  the undo command.

## Before concluding it failed

Capture close and low, at the feature, in more than one direction. Test with an oversized feature first
(plateau of 6 m radius, 5 m high) to separate "not applied" from "too small to see".
