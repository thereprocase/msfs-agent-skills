---
name: msfs-sim-automation-and-capture
description: Drive Microsoft Flight Simulator 2024's DevMode windows by script and take repeatable camera captures. Use when clicking menus from screenshots, automating builds, placing a camera through the simulator's API, recording clips or variables, or when a capture shows the wrong place, wrong height or unloaded scenery.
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
- With Developer Mode on, the simulator's own UI pages are served by a local debugger
  (`http://127.0.0.1:19999/pagelist.json` and the matching `ws://` address). Reading a menu from its page says when it is
  ready and what it holds; comparing pixels does not (seen repeatedly, 1.9.37). Confirmation dialogs are on a page of their
  own, `notifications.html?type=POPUP`: a script that watches only the main page waits for ever. DevMode panels are separate
  windows and are not covered.

## Camera placement

- Use the simulator's camera API with an exact world altitude. Measure ground height in the simulator and
  add the clearance. Observed: the above-ground option enabled a collision clamp and returned similar
  altitudes for 2.4 m and 55 m requests.
- Take ground height from a probe over open ground, never over a roof. Objects and projected meshes under
  the probe may change the returned value (not measured).
- Re-assert the pose every second while the frame settles, and fail the capture if the camera was not held
  at the shot. Read the last readback; earlier rows can describe the parking stand.
- Say which value you read. The simulation variable `CAMERA STATE` is 2 for the cockpit (documented, and seen repeatedly in
  1.9.37); the add-on camera API reports who owns the camera separately (`SIMCONNECT_RECV_CAMERA_STATUS`). Never take a
  number from one as the other.
- A valid readback can arrive while the view still shows bare imagery and placeholder objects. Take a second
  frame after scenery settles, and do not infer missing materials from an immediate capture after a reload.
- The camera's field of view value is the vertical one and applies to the 3D view area, not the whole
  window. Calibrate scale with two markers a known distance apart, or by moving the camera a known distance.
- Record the render scale; a changed scale invalidates comparisons of grain and sharpness.
- Observed once, in flight with an aircraft package: after a scripted camera was released, the simulator stopped answering
  SimConnect. Cause unknown. Where a saved camera will do, set `CAMERA STATE`, then
  `CAMERA VIEW TYPE AND INDEX:0` for the view type and `:1` for the view within that type, counted from 0. This worked without
  window focus (seen repeatedly). Read all three back, try once more on a mismatch, and look at the framing.
- Two field-of-view values exist. The camera API's is described above. `InitialZoom` in an aircraft's `cameras.cfg` sets the
  horizontal field of view (measured at 16:9). Check a new camera with one still before you record a clip.
- Wait at least 5 seconds after a camera change, and until the frame rate is steady, before a capture that judges detail.
  Record the graphics settings with the picture: lower settings can load smaller textures.

## Time and season

- Set date and time explicitly and confirm by readback, not by a blind send. Local noon is not the saved clock.
- The same sun across seasons: changing the UTC hour with the date matches the height of the sun or its direction, as a rule not
  both. Match the one that matters, read both back and note the difference.

## Aircraft state

- Check for nearby objects before teleporting. Automated traffic can occupy a stand, and a teleport can land inside one.
- Confirm a saved flight loaded parked. Observed: a flight file without saved coordinates fell back to latitude 0, longitude 0.
- A far teleport switches slew mode on; switch it off before using the camera API.

## Safety

- Tell the owner before taking control of the mouse or keyboard. Stop on any user input. Send keys only
  after confirming the foreground window title.
- Stop only processes you started, by process ID. Never kill by name pattern.
- Never click through a permission, update or error dialog you did not expect; report it.
- Bind any local helper page to 127.0.0.1 only: it has no authentication, and a LAN address is open to every machine there.

## Recording clips and data

- Record video in one process and read data in another. Reading ten variables one after the other inside the capture loop cut
  a clip from about 15 to 2.3 frames a second (observed). Ask for all variables in one data definition, once per simulator
  frame.
- Set limits first, for example 14 frames a second for video and 20 readings a second for data. A recording below them is "not
  tested", not "passed".
- Give each joint between two clips a short fade out and in, and operate switches on camera. A hard cut between two states looked
  like a jumping gauge needle to a viewer (observed). Compare moves in the picture with the logged values before you share a clip.
- Windows capture calls return blue-green-red order. A second swap exchanges red and blue in the whole clip (observed).
- A local variable without its scope (`L:NAME` where the aircraft writes `L:1:NAME`) can read 0.0 for ever with no error
  (observed). Switch the thing once and see the value change before you trust a log of zeros.
- Pause: after the pause event, `SIM DISABLED` stayed 0 (observed). Check that `SIMULATION TIME` stands still, and use the
  `Pause_EX1` system event. Judge a stalled clock by unpaused wall time, not by a few repeated frames.
- Note the free graphics memory at each load. Several aircraft liveries in one session used it up, a warning covered the
  picture and textures became coarse (observed). Restart the simulator then; do not lower the settings for a picture that
  judges detail.
