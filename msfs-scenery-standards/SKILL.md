---
name: msfs-scenery-standards
description: Acceptance rules for Microsoft Flight Simulator 2024 airport scenery. Use when planning, building or reviewing a zone, and before calling any scenery work done.
---

# Scenery standards

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Treat every rule as an acceptance criterion, checked in simulator captures from the air and from eye level.

Terms: `<project>` is the scenery project folder and `<package>` the package name. "The owner" is the person
the scenery is made for; decisions marked as the owner's are not the agent's to make. A "ghost print" is an
object printed in the aerial image that no longer exists or is now modelled in 3D. The Community folder is
where the simulator loads add-on packages from. To fillet is to round a corner with an arc.

## Rules

1. **Survey on a grid.** Walk the area cell by cell on the simulator's own aerial image. For each printed
   object decide: keep, hide, or replace with a 3D object. Keep a register with one row per cell: position,
   what it is, hide with, replace with, state. Find the sources yourself: lidar, orthoimagery of several
   years (including leaf-off), street-level imagery, public photographs. Public pages only, no logins or paywall
   workarounds, one request at a time at least 5 seconds apart, robots.txt honoured, at most 50 pages per
   task unless the owner raises it.
2. **Stock aerial plus patches.** The simulator's aerial image is the natural ground. Paint feathered patches
   only over ghost prints and over mismatches. Do not cover the area with tiled ground. Mowing stripes,
   tracks and dry strips in the image are not defects. Patch a baked shadow where the object casting it is
   gone or is now a 3D model.
3. **No ghost prints.** A printed aircraft, car, building shadow or old pavement under or beside a 3D object
   is a defect. Before blaming the add-on for an odd area, capture the stock scene: it may be in the image.
4. **Release-quality appearance.** A bare textured shell fails. Buildings need weathering, trim, doors,
   ground contact, clutter, vehicles, fences, LODs and collision.
5. **Use the simulator's own assets.** Vehicles, fences, vegetation and common props come from the
   simulator's library. Model only what is specific to the place. For repeated objects use one instanced
   model; state counts and triangles per LOD before building and measure after.
6. **No visible tiling.** If the eye can count a repeat on a roof, wall or the ground, fix it.
7. **No intersecting buildings, except where the real buildings join.** Check placed models against each
   other and against stock and generated buildings; exclude the stock ones. Build real joins as proper
   junctions, with roofs and walls meeting; check current imagery before calling an overlap a defect. Before a simulator build, draw
   the placed footprints (walls plus roof overhang) over lidar and fail on any pairwise overlap that is not a declared real join, each join listed
   with the imagery that shows it.
8. **Ground holds at every scale.** Judge open ground at kilometre, hundred-metre, ten-metre and foot scales
   with no gap, and from 1.7 m, not only from the air. Aim for: detail at every scale; no visible tile or
   seam; grass breaking the silhouette of pavement edges; visible use (tracks, mown strips); a response to
   season, light and wetness; one colour and large pattern from approach to touchdown. A photo layer gives
   colour from the air only; close-range detail on man-made surfaces comes from tiling PBR materials and on
   natural ground from the simulator's grass.
9. **Fillet corners.** Round the corners of drawn ground shapes unless the real thing has a sharp one, and be
   able to say why.
10. **Hand-place everything man-made on the airfield.** Runways, aprons, taxiways, paint, lights, signs. The
    taxi graph (points, paths, parking, hold-short points, names) must be complete and correct, and verified
    in the simulator, not only by schema. Further reading: `msfs-airport-data-and-taxi-graph`.
11. **Pavement outlines follow the real edges in the image.** The image carries a worn band in the grass
    beside real pavement; an outline on the real edge sits inside it. Classify each edge first: current (snap
    to the image) or changed since the image date (follow the newer source and repaint the old print).
    Set outlines out as a paver would: intersection points, straight edges, true arcs with stated radii.
    Do not follow an automatic pixel trace; it chases trees, shadows and parked cars.
12. **Develop with an empty Community folder.** One project over the stock airport, one copy of the add-on
    per test. Move other add-ons only with the owner's approval, into a dated folder, and write a restore
    note first.
13. **Read the documentation first.** Read the installed SDK page, tutorial and samples for a feature before
    inventing a workaround, then cross-check the developer support forum. Verify against the 2024 SDK, not
    habits from the earlier simulator.
14. **Native jet bridges by default.** Building models stop at the fixed link. Record door position, floor
    height and facade heading for each gate. A custom bridge is the owner's decision.
15. **Plausible and lived-in.** Every object needs a reason to be where it is. Authenticity over embellishment.
16. **Season check.** Look at ground patches in at least two seasons; the aerial image's colour changes.
17. **No custom biomes.** Do not build custom biomes unless the owner requires them.

## What "done" means

- A clean build is not a finished feature. A feature is done when a capture shows it and the capture has been looked at.
- Every claim of "verified" or "accepted" names the file that shows it. Separate verified from assumed.
- Never present incomplete work as finished. State what was not checked.
- Ask of every zone: what breaks the illusion, what looks procedural, what costs resources for nothing.
- Inspect the boundary between custom and stock scenery for colour mismatch, floating buildings and seams.
- Test by taxiing an aircraft, not only by a free camera.
- Prototype risky assumptions early. Treat every outside recommendation as a hypothesis to verify.
- Any tool that writes coordinates must refuse non-finite values. Observed: one grow step wrote `nan`
  vertices and the simulator drew garbage.
- A check counts only after it has found a fault planted on purpose. Count what should be there, not only what is there: one
  overlay check passed because it looked only where a layer already existed, and missing areas went uncounted (observed).

## Performance record

Keep in the repository: an asset register (triangles, textures, LODs per model), a decision log with dates,
and a performance budget with the evidence for each figure. Measure a baseline against the unmodified
simulator (DevMode scenery statistics) before optimising, and make no performance claim without evidence.
The SDK suggests four or more LODs for buildings and two to three for small props.
- One reading is not a measurement. With the simulator's object statistics, the same build gave two clusters of values far
  apart (observed, cause unknown). Restart, repeat at least four times, keep every reading and compare like with like.
