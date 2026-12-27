---
name: msfs-model-export-and-packaging
description: Take a building model from glTF to a buildable Microsoft Flight Simulator 2024 scenery project. Use when exporting LODs, writing the model definition, placing the model, excluding stock buildings, and listing what still needs checking in the simulator.
---

# Model export and packaging

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Terms: `<project>` is the scenery project folder and `<package>` the package name. "The owner" is the person
the scenery is made for; decisions marked as the owner's are not the agent's to make.

## glTF

- glTF 2.0, metres, +Y up, triangles only, external `.bin`, 16-bit indices where they fit.
- No sparse accessors, no non-uniform scale in a hierarchy; bake transforms.
- Image URIs are bare file names; textures live in one folder shared by the model library.
- Normal maps use the DirectX convention. Declare it in the glTF `asset` block,
  `"extensions": {"ASOBO_normal_map_convention": {"tangent_space_convention": "DirectX"}}` (SDK page
  "glTF Schemas"), and make the maps match.
- Structural checks before building: indexed triangles; `POSITION` min and max present; no embedded or
  `data:` buffers; every extension used is declared and none is required; mirrored transforms have their
  winding flipped; model names use only letters, digits, `-` and `_`.
- Textures compile only from the model library's texture folder.
- The package tool recomputes tangents.
- Do not close a disc, cap or dome with a fan of triangles that all meet in one point. Give it a hub facet: a small polygon in
  the middle with a ring of quads round it. In one aircraft build a fan of 288 faces compiled to a broken face list with no
  error; one of 146 survived (observed, limit and trigger unknown). List the largest fans before building and mend them.
- A Standard material that reads vertex colour is darkened by dark values; one part rendered near black (observed). Where no
  tint is wanted, check for white RGB and the alpha you mean. Keep authored tints and fade masks.
- Check that every texture's `texCoord` names a UV set that exists in the mesh: one exporter version wrote a missing set
  (observed).
- Each texture side must be at least 8 px and a multiple of 4 (documented, "Texturing Technical Information"); rectangles are
  fine. In one build with wrong sides the textures and `layout.json` were missing (observed).

## LODs

- Each LOD a separate file: `<model>_LOD00.gltf`, `_LOD01`, `_LOD02`.
- Budgets that worked for a regional terminal: top LOD up to about 150,000 triangles when the owner allows,
  middle LOD about a quarter of the top, lowest under 2,000 with one or two materials.
- Interiors and figures in the top LOD only; blocks in the middle; flat lit glazing in the lowest.
- The simulator raises the switch size for heavy LODs by vertex count; aim to halve vertices per LOD.
- Start with the larger of `minSize` and the size that belongs to the vertex count (documented, "LOD Selection System"), then
  apply the special cases: the last LOD counts as 0.1 percent (write no `minSize` on it), the one before it at least 1 percent except on the user's aircraft,
  which itself stays at LOD0 while its attached parts can switch. Count vertices in the compiled model: points split at UV
  seams, hard edges and material borders. Three compiled models had 6, 9 and 17 percent more than their sources, so do not use
  a fixed factor. Check the real switch at the graphics settings you care about.

## Model definition

```xml
<ModelInfo version="1.1" guid="{stable guid}">
  <LODS>
    <LOD ModelFile="<model>_LOD00.gltf" minSize="22" />
    <LOD ModelFile="<model>_LOD01.gltf" minSize="5" />
    <LOD ModelFile="<model>_LOD02.gltf" />
  </LODS>
</ModelInfo>
```

- `minSize` is the size on screen, in percent of screen height, above which that LOD is used. Values are
  positive, at least 1 and strictly descending; the last LOD has none.
- Derive GUIDs from a fixed namespace and the model name (UUIDv5) so a rebuild keeps placements valid.
  Renaming a model changes its GUID.

## Texture slot files

Each texture has `<file>.png.xml` beside it: `<BitmapConfiguration><BitmapSlot>SLOT</BitmapSlot></BitmapConfiguration>`

| Texture | Slot |
|---|---|
| Base colour | `MTL_BITMAP_DECAL0` |
| Normal | `MTL_BITMAP_NORMAL` |
| Occlusion, roughness, metallic | `MTL_BITMAP_METAL_ROUGH_AO` |
| Emissive | `MTL_BITMAP_EMISSIVE` |
| Detail colour | `MTL_BITMAP_ADD_DECAL0` |

Slot names are from the SDK page "Texture XML Properties".

## Placement

- Origin: a ground point under the building, given as latitude and longitude.
- Heading: for a model with +X east and -Z north at heading 180, the placement heading is
  (true bearing of the model's -Z axis + 180) mod 360; for example -Z at 337.5 gives 157.5. Record the
  derivation beside the number.
- `alt="0" altitudeIsAgl="TRUE" snapToGround="TRUE"`.

## Excluding what is already there

```xml
<ExclusionRectangle latitudeMinimum=".." latitudeMaximum=".." longitudeMinimum=".." longitudeMaximum=".."
                    excludeGenericBuildingObjects="TRUE" excludeLibraryObjects="TRUE" />
<Polygon altitude="0">
  <Attribute name="ExcludeDetectedBuildings" guid="{5C1A2387-1F07-47DF-A569-962CF6258E55}" type="UINT8" value="1"/>
  <Attribute name="ExcludeMSBuildings" guid="{F78A3074-8AD5-4B8B-92C4-C1C948BB7AA5}" type="UINT8" value="1"/>
  <Attribute name="ExcludeOSMBuildings" guid="{F3C2635D-9F2F-458F-8663-90B3837BED09}" type="UINT8" value="1"/>
  <!-- Set FlattenMode explicitly. Which value disables flattening is disputed (the SDK table says 1; one
       test suggested the reverse): test on sloping ground before relying on it. -->
  <Attribute name="FlattenMode" guid="{065e9d4d-6984-4d2a-91fd-3c33c4f53b22}" type="UINT8" value="TESTED VALUE"/>
  <Vertex .../>
</Polygon>
```

1. Draw the rectangle round the footprint with a margin; it removes library and generic objects.
2. Draw the polygon over the same ground; its three attributes remove detected buildings, Microsoft-footprint
   buildings and OSM buildings. Set `FlattenMode` explicitly on it as well: one test suggested the value's
   meaning is the reverse of the SDK table, and a polygon that flattens goes unnoticed on level ground.
3. Where needed also exclude terrain-mesh buildings and vegetation.
4. Confirm in a capture that the stock building is gone and neighbours are not.

## Project

- `<project>/<package>.xml`: project file naming the package definition.
- `<project>/PackageDefinitions/<package>.xml`: one ModelLib asset group and one BGL asset group, both
  writing to `Scenery\<name>\scenery\`.
- Sources under `PackageSources/ModelLib/` and `PackageSources/Scenery/<name>/scenery/`.
- Generate the whole project from the exported glTF with one script, so it is never edited by hand.
- Observed: after a live build in a fresh session, the package's pavement materials drew magenta while a second material library in the same package drew normally. Whether two material-library groups play a part is untested. Test the release build loaded from the Community folder (where the simulator loads add-on packages from), not only in the Project Editor.
- Ignore build outputs (`Packages/`, `PackagesMetadata/`, `_PackageInt/`) in version control.

## Jetways

Write a gate sheet: for each gate the fixed end's position (local and geographic), door floor height, door
size, facade heading, the stand served, the stowed direction and reach, and the real bridge's type so a
native variant can be chosen. Note gates that have no bridge.

## Still to verify in the simulator

A structural check passing is not a test. State as untested until seen: the model's facing, LOD switch
distances, emissive turning on only at night, glass and reflections, detail map strength, normal map
direction, collision, the exclusion removing the stock building.

To look at a placed model, send the aircraft to the site, not only the camera. Observed: a new package's
objects were not drawn for a camera 100 km from the aircraft.

## Collision

Put one collision mesh in every LOD: a simple hull with a material carrying the `ASOBO_material_invisible`
extension (`enabled: true`) and an `ASOBO_tags` extension with the tag `Collision`. The SDK page "Scenery
Collision Meshes" warns above 4,096 collision triangles and sets a hard limit near 65,000. A bounding box is
wrong for a model with an apron slab: the box covers the slab.

## Package state

- Test one version of the package at a time.
- After install, compare with the build output: first the list of files, both ways, then every file's SHA-256.
- Further reading for bundles: `msfs-release-checklist`.
