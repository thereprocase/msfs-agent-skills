---
name: msfs-projected-mesh-decals
description: Lay a unique, non-repeating picture or marking on the ground in Microsoft Flight Simulator 2024 with a ProjectedMesh. Use for worn paint, site ground with tracks and stains, or any ground detail a tiling material cannot carry.
---

# Projected mesh decals

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Terms: `<project>` is the scenery project folder and `<package>` the package name. "The owner" is the person
the scenery is made for; decisions marked as the owner's are not the agent's to make.

## When

A tiling material cannot carry features that belong to one place: haul lanes, wheel tracks, a trench, spread
gravel, worn lettering. Paint them once over the whole area and project the picture onto the ground. Keep a
tiling apron underneath for the surface type and the feathered outer edge.

## Mesh

- A flat lattice (about 10 m cells) in glTF, one material, `alphaMode: BLEND`, base colour texture with
  alpha for the ragged edge. UV (0,0) at the picture's top-left.
- Axis convention used: local `x` = east offset, `y` = 0,
  `z` = minus north offset, placed with `heading="180"`. Check triangle winding faces up.
- Texture sampler clamped, not repeating.

## Placement

```xml
<ProjectedMesh displayName="..." drawOrder="MARKING" priority="2" surface="DIRT" groundMerging="FALSE">
  <SceneryObject lat="..." lon="..." heading="180" alt="0" altitudeIsAgl="TRUE" pitch="0" bank="0"
                 imageComplexity="NORMAL" snapToGround="TRUE" snapToNormal="FALSE" instanceId="{...}">
    <LibraryObject name="{model guid}" scale="1"/>
  </SceneryObject>
</ProjectedMesh>
```

- Put it inside `<Airport>` in the airport's scenery file. Observed: the same element in its own scenery
  file compiled but did not draw over the airport's aprons.
- `drawOrder` takes one of `APRON`, `TAXIWAY`, `RUNWAY`, `MARKING`, `RUNWAY_MARKING`, `MARKING_TEXT`, listed
  in render order (SDK page "Scenery XML Properties", ProjectedMesh). The page contradicts itself: it says that the mesh draws after
  the named element and before the next, but its example puts `MARKING` over aprons, taxiways and runways and under markings,
  runway markings and marking text. Not tested here which holds: try your value with a test mark over a painted line.
  Overlapping projected meshes need different priorities.
- Generate the block between two marker comments so a script can replace it without touching the rest.

## Painting the picture

- Read positions from registered imagery; generate the pixels. No pixel of third-party or reference imagery goes into a texture, tile or package.
- Compose from distance fields: distance to a polyline for lanes and trenches, inside tests for areas,
  two offset ridges for wheel ruts.
- Features need more contrast than looks right in a flat preview; tracks at a few percent vanish in the simulator.
- Avoid neat geometry: a polygonal loop or a clean slot reads as drawn. Wobble outlines with noise.
- About 5 cm per pixel is soft at eye level. Do not enlarge the picture; add a detail map.

## Detail map on a projected mesh

- `ASOBO_material_detail_map` works on a projected mesh (observed), with the detail image's slot file set to
  `MTL_BITMAP_ADD_DECAL0`.
- Neutral value of a detail map: measured only on a ground-projected mesh, where a detail image with mean 0.5
  halved the brightness and 0.735 (0.5 in linear light) was neutral. Building detail mottles centred on 0.5
  looked right in the simulator and their neutral value was not measured. Lay a flat test on the material
  type you use.
- Start with low contrast. At full strength a grain layer turned the ground blotchy and hid the painted features.
- The detail UV is UV0 times `UVScale`. On a non-square picture one repeat is not square on the ground;
  generate the grain stretched the other way.

## Limits seen

- Projected meshes render at their authored colour. Ground materials may not: grass and gravel materials
  rendered about twice as bright as their texture value, so measure before matching one to the other.
  Further reading: `msfs-ground-materials-and-patches`.
- On ordinary models, neither vertex-colour alpha nor texture alpha with `BLEND` faded an edge in testing; the surface drew solid. Paint the feather into the ground picture instead.
  The material type of that test was not recorded. On an aircraft a whole Decal-type layer did follow a level; a soft edge on
  that material is untested. See `msfs-model-decals-and-layers`.
- Observed for ground materials: a texture or material changed under the same name stayed cached for the session. Model textures reloaded in an earlier session. When in doubt, rename: give changed textures, and the models that use them, a revision suffix (`-r2`, `-r3`) so that names and GUIDs change. Delete only the superseded texture and model files that you created, after listing them. Return to plain names before a release.
- A native painted polygon used for small marks compiled but drew nothing; a projected mesh inside the airport element drew (observed). A standalone decal also drew nothing (observed).
- Opaque aprons laid over a road erased its paint or left banded seams; projected ribbons did not (observed).
- For a road picture built from several image dates, a per-pixel median over the dates removes vehicles before
  positions are read from it, except one that stands in the same place on most dates: look for those.
