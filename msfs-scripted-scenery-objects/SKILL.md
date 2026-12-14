---
name: msfs-scripted-scenery-objects
description: Make Microsoft Flight Simulator 2024 scenery react to time, schedule or weather with behaviour code, for example lights that switch by rule. Use when the night-only flag on lights is not enough, when a scenery part must show, hide or glow by rule, or when a scenery SimObject builds but does not draw.
---

# Scripted scenery objects

Evidence markers used below: *observed* = simulator behaviour seen once, with the symptom; *seen repeatedly*;
*inferred* = reasoned, not tested; *untested*; *cause unknown*. `<project>` is the folder that holds the
project XML. "The owner" is the person the work is for. Simulator version of the tests: 1.9.36.

## What the simulator offers without scripts

- Street lights (the cheap cone light meant for scenery) have one switch: night only, or always on. The
  simulator decides when night starts.
- Advanced lights (point, spot, disk) are not linked to day and night.
- Emissive materials have one switch: glow only at night, or always.
- There is no brightness threshold, clock schedule or weather trigger on any of these (SDK pages "Light
  Tools", "Light Objects", "FlightSim Materials").

## Where behaviour code runs

- Behaviour code in the model XML of an ordinary scenery model (a ModelLib model) does nothing (observed:
  seven test cubes with visibility and emissive rules, in three syntaxes, all stayed visible at every hour).
- The same model as a scenery SimObject obeys the rules (observed, same cubes). The SDK page "Scenery Model XML
  And CFG Setup" describes this object kind; its example is a windsock that reads the ambient wind.
- The rules ran with the project loaded in the Project Editor, and again from a built package in the
  Community folder after a restart with no project loaded (observed, same results). A forum report says they
  do not run in developer mode; that was not the case here.

## Scenery SimObject layout that drew

```
<project>\PackageSources\SimObjects\Landmarks\<title>\sim.cfg
<project>\PackageSources\SimObjects\Landmarks\<title>\model\model.cfg
<project>\PackageSources\SimObjects\Landmarks\<title>\model\<title>.xml
<project>\PackageSources\SimObjects\Landmarks\<title>\model\<title>_LOD00.gltf (+ .bin)
<project>\PackageSources\SimObjects\Landmarks\<title>\texture\texture.cfg
```

`sim.cfg`:

```
[Version]
Major=1
Minor=0

[fltsim.0]
title=<title>
model=
texture=

[General]
category=StaticObject
DistanceToNotAnimate=2000
```

`model.cfg`:

```
[models]
normal=<title>.xml

[General]
category=StaticObject
DistanceToNotAnimate=2000
```

`texture.cfg`:

```
[fltsim]
fallback.1=..\texture
```

Model XML: unlike a ModelLib model, every LOD names its file.

```xml
<ModelInfo version="1.1" guid="{...}">
  <LODS>
    <LOD MinSize="0" ModelFile="<title>_LOD00.gltf"/>
  </LODS>
  <Behaviors>
    ...
  </Behaviors>
</ModelInfo>
```

- The folder must be `SimObjects\Landmarks`. Use a company prefix in the title; titles must be unique.
- Package definition: one asset group per object, type `SimObject`, AssetDir
  `PackageSources\SimObjects\Landmarks\<title>\`, OutputDir `SimObjects\Landmarks\<title>\`.
- Place it in a scenery XML with `<SceneryObject ...><SimObject containerTitle="<title>" /></SceneryObject>`.
- `DistanceToNotAnimate` is the distance in metres beyond which behaviours stop running. What a ruled part
  looks like beyond it is untested: a small test rig was not visible at all from 3 km, so the check needs an
  object large enough to see from there.

## When a SimObject builds but does not draw

Observed: a new SimObject built with an empty error report, could be created through the API by its title
(an object id came back), and drew nothing, from its placement or from the API. After a simulator restart it
drew. Three things changed before that restart (a `texture.cfg` was added, `MinSize` was added to the LOD,
quoted empty `model=""` / `texture=""` became empty values), so which one mattered is not established.
Restart the simulator after adding a new SimObject before concluding anything.

Observed: on first opening the project, the Project Editor asked to upgrade the asset to a recent version. It
changed the asset group in the package definition to `<Type Version="1">SimObject</Type>` and left the
object's files unchanged. Back up the sources before accepting.

## Rules

A component names a node of the model; the code is reverse Polish notation and the node shows when the result
is not 0.

```xml
<Component ID="Floods" Node="Floods">
  <Visibility>
    <Parameter>
      <Code>(E:TIME OF DAY, Enum) 1 != (A:AMBIENT PRECIP STATE, Mask) 12 &amp; 0 != or</Code>
    </Parameter>
  </Visibility>
</Component>
```

Observed to work:

| Rule | Code |
|---|---|
| Not day (dawn, dusk, night) | `(E:TIME OF DAY, Enum) 1 !=` |
| Rain or snow | `(A:AMBIENT PRECIP STATE, Mask) 12 & 0 !=` (2 none, 4 rain, 8 snow) |
| Off between 02:00 and 04:00 local | `(E:LOCAL TIME, Seconds) 7200 < (E:LOCAL TIME, Seconds) 14400 >= or` |
| Even local hour (test rule) | `(E:LOCAL TIME, Seconds) 3600 / int 2 % 0 ==` |

- Escape `&`, `<` and `>` in the XML.
- Precipitation is measured at the user's aircraft, not at the object.
- `E:LOCAL TIME` follows the simulator's date and time zone; read it back before testing a schedule (in one
  test the date had reset after a restart and the expected hour was off by one).
- `E:ZULU SUNRISE TIME` and `E:ZULU SUNSET TIME` are documented (seconds) for sun-relative rules; untested.
- No sun-angle or ambient-light variable is documented, so a true photocell is not available; "not day or
  precipitation" is the nearest rule.

Visibility worked in all three forms tried: raw components under `<Behaviors Version="2">`, raw components
under `<Behaviors>` with no version, and the template `ASOBO_GT_Visibility_Code` (parameter `VISIBILITY_CODE`)
after `<Include ModelBehaviorFile="Asobo\Generic.xml"/>`.

Emissive by code (`<Material><EmissiveFactor><Parameter><Code>`, or the template
`ASOBO_GT_Material_Emissive_Code` with `EMISSIVE_CODE`) worked under `<Behaviors>` with no version and through
the template, and did not respond under `<Behaviors Version="2">` (observed).

## Lights

- A light written by hand into the glTF as a node with the `ASOBO_street_light` extension lit the ground at
  night, in a ModelLib model and in a SimObject (observed). The Blender exporter in the SDK writes this
  extension and treats `ASOBO_macro_light` as deprecated in 2024.
- A light on a child node of a ruled node goes out when the rule hides the node: its pool of light on the
  ground disappears with the lens (observed). So a rule controls real light, per fixture group.
- Set the light's own day-night flag off inside ruled groups so the rule is the only switch.
- Keep lights on every LOD, or they pop as LODs change (SDK page "Light Tools").

## Pattern for a building

1. Keep the building an ordinary ModelLib model with only always-on things.
2. Put switchable fixtures in one companion SimObject at the same origin and heading: one named parent node
   per rule group, each holding the lens meshes and the light nodes.
3. Write one rule per group, for example apron floods on when not day or in precipitation, half of the
   interior lights off from 02:00 to 04:00.
4. Test with a bench before the real object: a row of cubes with one rule each, including a cube whose rule is
   the constant `0`. If that cube is still there, rules are not running and nothing else in the test means
   anything.
5. Test at several hours and in set weather, and read the variables back through the API when a result
   surprises.
