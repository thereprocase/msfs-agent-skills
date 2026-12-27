---
name: msfs-aerial-tiles
description: Replace part of the simulator's aerial image with custom tiles in Microsoft Flight Simulator 2024, and decide when not to. Use when the stock image is wrong under an airfield, when custom tiles render bleached, speckled or not at all, or when choosing between tiles and patches.
---

# Replacement aerial tiles

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Terms: "the owner" is the person the scenery is made for. The Community folder is where the simulator loads
add-on packages from. A "print" is an object or mark printed in the aerial image.

Replacement tiles are the last resort. Ship a custom aerial only where the stock image is bad; elsewhere
use patches (apron or polygon materials) and projected pictures over the stock image. Observed: 124 generated
tiles added 17 MB of compiled output and did not draw; cause unknown.

## Format

- 8-bit RGBA PNG. Observed: 16-bit tiles rendered bleached, or pink-speckled with a rectangular tint after a
  cold load, although the SDK text asks for 16-bit.
- Write sRGB values through a measured exponent (about 2.2 in one project). Measure it with a strip of known values.
- The compiler looks for its configuration file by a fixed name in the asset group's source folder; copy the
  name and layout from the SDK's aerial sample.
- Saturated test colours are not reproduced faithfully; test with realistic colours.

## Seeing a change

- Judge a tile only after a cold start with one copy of the package installed, in a separate test Community
  folder; never delete or move the owner's packages. Observed: a tile mounted by a live build into a running
  session showed almost no change while the defect appeared on a cold load.
- Observed: rebuilt aerial tiles appeared only after DevMode > Tools > Teleport Window was used to go to a
  distant airport and back. A camera move, or a 90 km aircraft move through the API held for 45 s, did not
  refresh them. In a later session, tiles added during the session never drew; cause unknown.
- Untested explanation: the simulator lists tile files when it starts, so a live build may replace a listed
  file's content but cannot add a file. Observed: tiles drew after a live build only when a package with the
  same tile path was installed at start-up.
- Anything that must be seen in the same session is an apron, polygon material or projected mesh, not a tile.

## Side effects

- Observed with 16-bit tiles on a cold load: native ground in a ring 2 to 7 m outside the painted area, but
  still inside the tile, rose a median 12 levels while the target rose 72. Ground outside the tiles did not
  change. Measure a ring inside the tile as well as one outside it.
- No pixel of third-party or reference imagery goes into a texture, tile or package. Generate or paint the content.

## Telling the image from add-on drawing

- Options > Ground Display has Draw Airports and, separately, Draw Surface Layer with switches for apron,
  taxiway, runway, marking, patches, runway marking, grooving, cracks and sealed cracks. Test one layer, then
  restore it from the same pose.
- A print belongs to the aerial image only when it stays with Draw Airports off, every Draw Surface Layer switch off and your own
  package removed.
- A baked shadow stays fixed when the sun moves; a live one rotates.
- Projected covers or soft polygons over a bright print left a pale patch in green turf (observed); a
  matched grass apron hid it.
