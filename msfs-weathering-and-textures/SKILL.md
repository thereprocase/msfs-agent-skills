---
name: msfs-weathering-and-textures
description: Texture and weather scenery models for Microsoft Flight Simulator 2024 without visible repetition and within a memory budget. Use when a surface looks too clean, too dirty, tiled or soft, and when choosing texture resolution.
---

# Weathering and textures

Terms: `<project>` is the scenery project folder and `<package>` the package name. "The owner" is the person
the scenery is made for; decisions marked as the owner's are not the agent's to make.

## Break repetition with offsets, not more textures

- One tiling base texture per material.
- Give every separate part (each roof plane, wall run, rooftop unit) its own UV offset from a hash of its
  name, so a rebuild repeats it. Whole-number offsets leave a tiling base unchanged and move what is layered on
  it, unless offset times `UVScale` is whole too: 1000 x 0.173 = 173 moves nothing. Check the fraction.
- Layer one shared low-frequency mottle over every material as a detail map:
  `"extensions": {"ASOBO_material_detail_map": {"UVScale": n, "detailColorTexture": {"index": i}}}`.
  The detail image needs a slot file naming `MTL_BITMAP_ADD_DECAL0`, and cannot be reused in another slot.
- Pick a `UVScale` per material that is not a simple ratio of the base tiling (0.173, 0.081, 0.293, 1.557).
- One 512 px mottle serves every material for well under 1 MB.
- Where a shared detail map is too weak (pale, low-contrast surfaces such as plastic film), bake the mottle into that part's own texture.

## Neutral value of a detail map

Neutral value of a detail map: measured only on a ground-projected mesh, where a detail image with mean 0.5
halved the brightness and 0.735 (0.5 in linear light) was neutral. Building detail mottles centred on 0.5
looked right in the simulator and their neutral value was not measured. Lay a flat test on the material
type you use.

## Make the mottle from band-limited noise

- Filter white noise in the frequency domain or with wrapped Gaussian filters; it is seamless by construction.
- No stamped shapes. A ring or blob is recognised the second time it appears.
- Two terms work better than one: a faint lightening term and a stronger darkening term with a warm bias.
- Stains with edges (ponding, spills, patches): normalise fractal noise and clip it,
  `mask = clip((f - mean) / std * 0.7, 0, 1)`. That gives irregular blotches with clean areas between. An
  unclipped overlay only tints everything.

## Strength

- Judge from the distance the surface is seen at: 12 to 15 m for walls, the traffic pattern for roofs. A
  stain that looks right at 2 m is far too strong at 15 m.
- Start near 10 percent blend towards the dirt colour. In one project the owner asked for about
  70 percent less (strength 0.34 down to 0.10) after seeing a first pass in the simulator.
- White surfaces show dirt first and worst. Keep them clean off-white.

## Cause and effect

- Water streaks start at a source (unit, vent, cap joint, scupper) and run down the fall to a drain. Ponding
  sits at low points.
- Walls: splash band at the base, streaks under sills and flashing joints, clean rectangles under canopies.
- Flat roofs: darker along parapets and round curbs, lighter where patched.
- Shaded faces are greener and darker; sunny faces bleached.

## Resolution and memory

- State texel density in cm per pixel on the main walls. Raise resolution where it is seen close: the
  apron-side facade and the entrance.
- Author at the target resolution; do not upscale.
- If one set is not dense enough, split into more sets rather than stretching.
- Compressed size with mips depends on the format the compiler chose. Read from compiled files: a 4096 px sheet is about
  11 MB as BC1 and about 22 MB as BC3 or BC7; a normal map is BC5, about 22 MB. A 2048 px sheet is a quarter of that. A
  colour sheet can therefore cost twice a BC1 estimate: read the format from the compiled file before budgeting. With BC1
  colour, a building on two 2K sets plus emissive is about 24 MB, on three 4K sets about 140 MB. Compare with a reference
  building of the same class before deciding.
- Model normal maps: keep a 16 bit PNG through to the export. Measured on model test panels: for slopes below 0.03 the
  compiled BC5 map differed from its 16 bit source by 0.0004 to 0.0005 RMS; rounding the source to 8 bits first gives about
  0.0028. An 8 bit source also showed contour lines in reflections on polished metal (observed). At equal size and mips the
  compiled file is no bigger. Aerial tiles have their own rules.
- Lowest LOD uses 1K copies.

## Compute wear from the surface, not from the sheet

- Work out wear from position, smooth normal, distance to a real edge and cause, then carry it to the texture. Do not read
  texture coordinates or a finished picture: a texture cut then shows as a false worn edge (observed).
- Test it: bake the same part on two different layouts and compare on the surface. They must agree.

## Checks

- Tile the texture 4 by 4 and look for anything countable.
- Put two parts that share a material side by side; they must not show the same marks in the same place.
- Report memory before and after.
