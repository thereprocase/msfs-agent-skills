---
name: msfs-aircraft-lights-and-glowing-parts
description: Make lamps, dials and lit lettering glow in a Microsoft Flight Simulator 2024 aircraft, and make lamps light their surroundings. Use when something does not glow, never goes dark, or is invisible by day.
---

# Lights and glowing parts

Markers: "observed" is simulator behaviour seen once, given with its symptom; "seen repeatedly" is behaviour seen in several sessions; "inferred" is reasoned, not tested; "untested" has not been tried; "cause unknown" means the effect was seen and not explained. Verify before relying on any of them.

Evidence: one aircraft package and the installed SDK documentation. For scenery lights switched by rule see
`msfs-scripted-scenery-objects`.

## Two jobs, two mechanisms

| | It glows | It lights up other things |
|---|---|---|
| Examples | jewel, dial marks, lens, lit lettering | landing beam, dome light, panel flood |
| Where | emission of the part's material | a light definition in `systems.cfg` with an effect |
| Lights its neighbours | no | yes, but the lamp itself stays dark |

A warning jewel needs only the first. A landing light or dome light needs both. Decide which one is missing before you change
anything.

## A part that glows

1. Lamp, jewel, bulb or lens: a separate Standard material, not a decal (documented, "Cockpit And Cabin Lights"). Opaque jewels
   worked (observed).
2. Lettering on a decal: an emission map and `emissiveBlendFactor` 1. At 0 the emission of the surface behind is used.
3. Give the part its own mesh, and one switch in the behaviour code (`ASOBO_GT_Emissive_Code_Template`): the code gives 0 to
   1, the material holds the full brightness.
4. Panel and interior lamps driven by behaviour code: set `#EmMesh:""` in the light definition. A named mesh there conflicts
   with the code (documented, "Implementing Lights").
5. Exterior lamps: `EmMesh` alone did not switch off an emission baked into the material; six lenses glowed with every switch
   off (observed). Add the switch of point 3.

## Brightness

- 12 cd/m2 was right at night and looked unlit in sunlight (observed). Choose the value by day, then check it at night.
- A dial light and a warning lamp are different cases: the warning lamp must be seen in the sun.

## It does not glow

Look in this order, cheap causes first:

1. No power: bus, circuit, breaker. Read the circuit in the simulator, by its number if the name gives nothing.
2. Decal with `emissiveBlendFactor` 0.
3. `EmMesh` named for a cockpit light that behaviour code also drives.
4. Material not found (pink checker).
5. Too weak for daylight: compare the same lamp by day and by night.
6. Part bent by a skin (bones): it may not follow its switch (inferred).

## It never goes dark

No switch in the behaviour code, or the emission is baked in and only the light definition is switched.

## A lamp that lights things

- Attach the light to a node that moves with the lamp, so that the beam follows a retracting light.
- Tie it to the same circuit and dimmer as the glowing lens, and to the contact that keeps a stowed lamp dark.
- When a lamp is replaced, move the light definition, glow, click area and tooltip with it, and take the old lamp out. An old
  duplicate stayed in one model unnoticed beside the new one (observed).

## Done means

Seen in the simulator:

1. Off, on by day (sun high), on by night, and off with all power gone: battery, generators and external power. Read the time
   back; low sun and automatic exposure hide a weak lamp or flatter it.
2. A retracting lamp also with the switch on while it is stowed: no light may leak out.
3. From two angles by day: the housing, its arm and the labels beside it sit on something and do not float.

The value of a circuit is no proof that a lamp shows.
