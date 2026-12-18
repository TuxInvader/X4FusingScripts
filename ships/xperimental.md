# Xperimental Shuttle: `ship_ter_s_xperimental_01` (`ego_dlc_timelines`)

Configs: `xperimental.json`. The process and tools are in [`../README.md`](../README.md); this file
keeps what is particular to this ship: its fit-out, quirks, and which revisions in
`out/scratch/xperimental/` (builds) are current. Nothing is published to `out/xperimental/` (print files) yet.

## Notes

- Kaori's replica of Kyle Brennan's ship ("Xperimental Shuttle" in the text files),
  30.3 × 30.1 × 5.5 m (z × x × y), 194k tris. `ships/xperimental.json`.
- No loadout in the macro or `loadouts.xml`. The fit-out comes from the Timelines game
  start (`libraries/gamestarts.xml`): 6× `weapon_ter_s_plasma_01_mk1` (made for this ship,
  15.5k tris each). Engines (`engine_ter_s_virtual_01`) and shield have no geometry.
- It has a headlight beam mesh (`anim_lightcone_01`, material `fx_p2_lightcones`, 40 m long).
  `*lightcone*` is now a dropped overlay material.
- It is the ship that showed the converter dropping part rotations (README section 2):
  **`out/scratch/xperimental/xperimental-assembly-v3.glb`** is the first correct one. v1/v2 have the
  hull detail turned 90° (v1 also has the light beam); both were deleted on 2026-12-18.
- Animation states in its ANI: `landinggears_*`, `dockingbay_*` (side hatches),
  `cockpit_*` (elevator hatch + nose gear doors + light cone), `doors_*`.
