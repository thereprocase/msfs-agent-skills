---
name: msfs-imagery-georeferencing
description: Register outside aerial imagery to the simulator's own aerial image so positions can be read from it. Use when a newer image shows pavement, paint or construction the simulator's image does not, or when two image sources disagree by metres.
---

# Imagery georeferencing

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Terms: `<project>` is the scenery project folder and `<package>` the package name. "The owner" is the person
the scenery is made for; decisions marked as the owner's are not the agent's to make.

Imagery is reference only: read positions, counts and colours from it. No pixel of third-party or reference imagery goes into a texture, tile or package.
It stays out of version control. Add the ignore rule before the first fetch.

## 1. Reference: the simulator's bare image

- The reference must show only the simulator's aerial image. Hide everything the add-on draws: runway surface
  (transparent), markings, lights, aprons, painted elements, projected meshes, road ribbons, taxi graph.
  Hiding aprons alone is not enough: each of the others was at some point mistaken for the aerial image. Keep
  the airport element and make the runway transparent, or the stock runway returns. The Scenery Editor's
  visibility toggles should do this without a rebuild (untested); a strip-and-restore script worked. To
  strip sources by script, copy the sources first, edit the
  copy or restore from the backup afterwards, and never commit the stripped state.
- Cost of skipping this in one project: half a day of control points matched against add-on paint.
- Survey: nadir captures on a grid at fixed altitude, fixed field of view, 20 percent overlap, poses saved.
- The camera's field of view value is the vertical one and applies to the 3D view area, not the whole
  window. Calibrate scale with two markers a known distance apart, or by moving the camera a known distance.
- Frames are not exposure-matched; brightness steps at seams are capture artefacts. Scale each frame's gain
  so overlaps agree. Objects lean away from each frame centre. Positions read from an uncorrected mosaic are
  good to about 5 m.

## 2. Orthorectify the survey

Frames from a fixed altitude are not orthographic: ground height varies, so features shift by
`r * dh / H` and neighbouring frames disagree at seams.

- Reproject each frame through the project heightmap: for each output pixel take the ground height, scale
  the offset from the frame centre by `focal / (camera altitude - ground height)`.
- The heightmap may be in ellipsoidal heights while camera altitudes are not. Find the datum offset and the
  grid's row and column orientation from stereo: seam offsets between overlapping frames give relative
  heights; correlate them with the heightmap in each orientation. That settles the orientation only: a constant offset does
  not change a correlation. Take the offset from a point of known height in both systems.
- Blend with steep weights. Where all weights of a pixel underflow to zero, use the nearest valid frame (underflow at seams
  drew a black band; a floor on the sum alone still gives black).
- Flying higher with a narrow lens does not avoid this: ground texture resolution drops with altitude.

## 3. Control points

- Ground plane only: pavement corners, paint ends (as a check, see below), light bases, pole bases, joint crossings. Never roofs,
  tree crowns, shadows or vehicles; they lean in imagery that is not orthorectified.
- Spread over the whole area; a fit is valid only inside its points.
- Paint may have been repainted. Keep paint points out of the fit and use them as an independent check.
- Manual picks are the baseline. A split-screen page (two panes, linked pan and zoom, click the same feature
  in each) gets a person through a dozen pairs in minutes. Pre-shift one pane by the current fit so misfit is visible.
  Bind any local helper page to 127.0.0.1 only: it has no authentication, and a LAN address is open to every machine there.
- Automatic matches seeded from manual pairs must each be looked at on a contact sheet before use. Match on
  edge strength to reduce season and exposure effects. Repeating paint (centreline stripes at a fixed pitch)
  yields false matches one period off, so anchor on unique features first.
- Offsets smaller than the registration uncertainty stay unresolved; say so instead of correcting for them.

## 4. Fit

- Report leave-one-out error per point, not fit residual. A spline's residual is near zero by construction.
- If leave-one-out errors are large at isolated points, look for structure before adding flexibility.
  Observed: a "raw" state image was separate frames butted along straight joins about 470 m apart with steps
  up to 10 m. One smooth warp gave 2.2 m; one affine fit per frame gave 0.3 to 0.4 m on held-out points.
- Find joins as rows or columns where the picture changes abruptly across its full width. Where frames
  butt, ground is repeated or missing at the join; count filled pixels after warping.
- A frame with only four points is barely checked; say so.

## 5. Output and use

- Resample onto the reference grid; write a GeoTIFF with a world file and a report of per-frame errors.
- Check with a checkerboard of the two images at joins and at features.
- Read positions in a runway frame (`s` metres along the runway from the pavement end you name, looking down the runway from there, `c` metres right of the
  centreline) and note which frame of the source each came from.
- Choose the reference among several sources by testing each against known runway edges.
- Record the imagery date with every reading.
- Check periodically for an official orthorectified release. It replaces the rectifying, not the check of its position against
  the simulator's own points.
