---
name: msfs-sim-automation-and-capture
description: Drive Microsoft Flight Simulator 2024's DevMode windows by script and take repeatable camera captures. Use when clicking menus from screenshots, automating builds, placing a camera through the simulator's API, or when a capture shows the wrong place, wrong height or unloaded scenery.
---

# Simulator automation and capture

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Terms: "the owner" is the person the scenery is made for; the simulator usually runs on their desktop.

## Driving the UI

- Make the controlling process DPI-aware so window, cursor and capture coordinates are all physical pixels.
- Menu positions scale with the window size. Positions measured at one size are wrong at another. Take a
  screenshot after opening a menu and read the entry positions before clicking.
- Before every click confirm that exactly one window matches and that the window under the cursor is the
  target. A modal error box becomes the main window: stop unless a dialog is expected. In one session two
  stray clicks landed in another application.
- Observed: menu positions measured at another window size opened the Air Traffic Editor in place of the
  Project Editor.
- Find buttons by colour, layout or reading the caption in the screenshot, not by fixed position. A script
  with stored positions that reports success has not proved the click landed: check the result on screen.
- The Project Editor entry in the Editors menu toggles the panel. Check whether the panel is visible before toggling.
- After a restart, the Project Editor, inspector, teleport and console panels may open as separate
  operating-system windows outside the simulator window.
- Drags fail while the simulator is busy; pause before moving.
- In text fields select all first; fields keep their previous text.
- Native file dialogs take keyboard input: confirm the foreground window title before sending keys.
- Keep the cursor away from the top edge during captures, or leave it there deliberately: it controls
  whether the toolbar shows.

## Camera placement

- Use the simulator's camera API with an exact world altitude. Measure ground height in the simulator and
  add the clearance. Observed: the above-ground option enabled a collision clamp and returned similar
  altitudes for 2.4 m and 55 m requests.
- Take ground height from a probe over open ground, never over a roof. Objects and projected meshes under
  the probe may change the returned value (not measured).
- Re-assert the pose every second while the frame settles, and fail the capture if the camera was not held
  at the shot. Read the last readback; earlier rows can describe the parking stand.
- Camera state 2 means the script owns the camera. State 16 still shows the aircraft and accepts telemetry,
  but the simulator owns the camera.
- A valid readback can arrive while the view still shows bare imagery and placeholder objects. Take a second
  frame after scenery settles, and do not infer missing materials from an immediate capture after a reload.
- The camera's field of view value is the vertical one and applies to the 3D view area, not the whole
  window. Calibrate scale with two markers a known distance apart, or by moving the camera a known distance.
- Record the render scale; a changed scale invalidates comparisons of grain and sharpness.

## Time and season

- Set date and time explicitly and confirm by readback, not by a blind send. Local noon is not the saved clock.
- To hold the same sun across seasons, change the UTC hour with the date.

## Aircraft state

- Check for nearby objects before teleporting. Automated traffic can occupy a stand, and a teleport can land inside one.
- Confirm a saved flight loaded parked. Observed: a flight file without saved coordinates fell back to latitude 0, longitude 0.
- A far teleport switches slew mode on; switch it off before using the camera API.

## Safety

- Tell the owner before taking control of the mouse or keyboard. Stop on any user input. Send keys only
  after confirming the foreground window title.
- Stop only processes you started, by process ID. Never kill by name pattern.
- Never click through a permission, update or error dialog you did not expect; report it.
- Bind any local helper page to 127.0.0.1 or another private interface only; it has no authentication.
