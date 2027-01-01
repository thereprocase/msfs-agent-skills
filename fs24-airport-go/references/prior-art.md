# When an older scenery exists

Read this in sprint 0, before any file of it is opened or copied. "Older scenery" is any earlier work on the airport, yours or someone else's.

## Who made it, and what consent covers

Find the author from the package, the readme and the page it came from. Being free to download is not permission to reuse.

Ask about each part separately. One yes does not cover the others.

| Part | Typical answers |
|---|---|
| Layout: pavement, paint, routes, signs | use, use with credit, look only |
| Lights and their places | use, use with credit, look only |
| 3D models | often look only; models may be bought or borrowed from a third party |
| Textures | often look only; they may hold photographs that belong to others |

Write each answer down with the date, who said it and their words. Put it in `sources.csv` and `decisions.json`. No answer means look only. Keep credit lines in the release.
Licences and permission are for the person to judge.

## Recover the layout

If the source project is gone, a compiled package can often be read back. Do this only with a package you have the right to open. See `msfs-compiled-package-verification`.

Compare the result element by element: counts of pavement parts, lines, lights, signs, stands and routes, then places. Check a sample in the simulator.
A reader that silently drops one record type looks like success.

## Check the frame before moving anything

Lay the old layout over the simulator's image of today. Measure the shift at points spread over the whole airport, with `go.py offset`.

If it was drawn by hand over the same image, the best shift is usually near zero. Then do not move it. A shift that a survey suggests is a difference between the survey
and the print, and the print rules the ground. Look for one shift, turn or scale only if many points agree on it. A few outliers are local changes.

## Base file and script

Keep the recovered layout as a base file that nobody edits. Make the new layout with a script that reads the base and applies logged changes. Each change has a reason and
evidence in `WALK.md`. Then you can run it again after a mistake, and the author's work stays visible.

Keep good data. A difference from another source is a question, not an error.

## What ages

Check these first. They are the usual changes.

- Jet bridges: replaced, moved, added.
- Gates and stands: renumbered, moved.
- Paint: new hold lines, removed lines, new lead-in lines.
- Distance remaining signs and other signs: moved or changed with runway work.
- Magnetic variation: runway numbers and compass headings change over years. Use true headings in the data.
- Lights: lamps changed to LED, fixtures added.
- Buildings: demolished, extended, new.

## MSFS 2020 work

Materials and models built for MSFS 2020 do not all carry over to 2024. Check ground materials, decals, glass, night lighting, model behaviors and jet bridge definitions
one by one in the simulator. Plan to remake surfaces rather than convert them. Untested items stay marked untested.

## Keep the old package out of the way

Two sceneries of one airport in the Community folder fight: double buildings, flickering pavement, wrong parking. Move the old package to a parking folder outside
Community. Do not delete it. It may be the only copy. Change the Community folder only when the person allows it and the simulator is closed.

## No prior art at all

1. Runways: the FAA or national survey. Ends, lengths, widths and headings come from there.
2. Pavement: draw it on the simulator's image. Use the official chart and outlines to find missing pieces, not to place edges.
3. Paint: trace it from the sharpest current aerial, then fit it to the simulator's image.
4. Taxi routes: follow the painted lines. Names come from the chart.
5. Load early. A package with runways only proves the chain before much depends on it.
