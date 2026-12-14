---
name: msfs-aerial-tiles
description: Replace part of the simulator's aerial image with custom tiles in Microsoft Flight Simulator 2024, and decide when not to. Use when the stock image is wrong under an airfield, when custom tiles render bleached, speckled or not at all, or when choosing between tiles and patches.
---

# Replacement aerial tiles

Replacement tiles are the last resort. Vendor a custom aerial only where the stock image is bad; elsewhere
use patches (apron or polygon materials) and projected pictures over the stock image. Observed: a bulk set
of generated tiles added 17 MB to a package with no visible change.

## Format

- 8-bit RGBA PNG. Observed: 16-bit tiles rendered bleached, or pink-speckled with a rectangular tint after a
  cold load, although the SDK text asks for 16-bit.
- Write sRGB values through a measured exponent (about 2.2 here). Measure it with a strip of known values.
- The compiler looks for its configuration file by a fixed name in the asset group's source folder; copy the
  name and layout from the SDK's aerial sample.
- Saturated test colours are not reproduced faithfully; test with realistic colours.

## Seeing a change

- Judge a tile only after a cold start with one copy of the package installed. Observed: a hot-mounted tile
  showed almost no change while the defect appeared on a cold load.
- Observed: rebuilt aerial tiles appeared only after DevMode > Tools > Teleport Window was used to go to a
  distant airport and back. A camera move, or a 90 km aircraft move through the API held for 45 s, did not
  refresh them. In a later session, tiles added during the session never drew; cause untested.
- A live build could replace the content of a tile file already listed in the package but not add a new one (observed).
- In a development session started with an empty Community folder, rebuilt or added tiles did not draw at all (observed).
- Anything that must be seen in the same session is an apron, polygon material or projected mesh, not a tile.

## Side effects

- A secondary tile also changes the brightness of native ground next to it. Observed: a control ring outside
  the tile rose 12 levels while the target rose 72.
- Imagery pixels from third parties do not go into tiles; generate or paint the content.

## Telling the image from add-on drawing

- Options > Ground Display > Draw Surface Layer has separate switches (airport drawing, apron, taxiway,
  runway, marking, patches, grooving, cracks, sealed cracks). Test one layer, then restore it from the same pose.
- A print that persists with airport drawing off belongs to the aerial image.
- A baked shadow stays fixed when the sun moves; a live one rotates.
- Projected covers or soft polygons over a bright print left a pale patch in green turf (observed); a
  matched grass apron hid it.
