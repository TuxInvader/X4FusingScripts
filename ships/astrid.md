# Astrid: `ship_gen_m_yacht_01` (`ego_dlc_pirate`)

Configs: `astrid.json`, `astrid-turrets-up.json`, `astrid-landed.json`, `astrid-landed-stowed.json`. The process and tools are in [`../README.md`](../README.md); this file
keeps what is particular to this ship: its fit-out, quirks, and which revisions in
`out/scratch/astrid/` (builds) are current. Nothing is published to `out/astrid/` (print files) yet.

## Notes

- Northriver's yacht (faction id `loanshark`), 150 × 45 × 31 m (z × x × y). 341k tris.
- The fit-out is the `default` loadout **inside the ship macro** (`ship_gen_m_yacht_01_a_macro`),
  not in `loadouts.xml`, so `ships/astrid.json` lists it under `fit`. The yacht engine
  and shield components have **no geometry**: they're built into the hull (the engine
  manifold is part of `anim_main`, the same whatever engine is fitted in the game). Their `*_video`
  DAEs are for ship videos, so don't fit them. The yacht gun is a 12-tri stub.
- The 6 turrets are pop-ups: at rest they sit inside the hull under closed hatches
  (`anim_hatch_turret_*`), and the mounting check reports them at 90° (normal).
  - `ships/astrid.json`: flight pose, **`out/scratch/astrid/astrid-assembly-v2.glb`**.
  - `ships/astrid-turrets-up.json`: hatches `turrethatch_active` + turrets
    `turret_active` (socket raised 3 m, cylinder tilted 30°) from the `.ani` files,
    **`out/scratch/astrid/astrid-turrets-up-assembly-v4.glb`**. Don't use v1 or v2: they had ANI rotations
    the wrong way round, so the hatches swung *into* the hull (renders hide that: a buried
    hatch just looks like an open bay). v3 lacks the XML part rotations (back hatches slightly off).
  - `ships/astrid-landed.json`: turrets up + `landinggears_active` (legs down, gear
    hatches open), **`out/scratch/astrid/astrid-landed-assembly-v3.glb`**. All three feet are at y = −11.00,
    the ship's `con_dockpos` height, so it stands level on its gear. v1 (rear legs 9 m
    too low) is wrong; v2 lacks the XML part rotations.
  - `ships/astrid-landed-stowed.json`: the game-accurate landed pose (gear down, turrets
    stowed under closed hatches; in the game they retract when landing),
    **`out/scratch/astrid/astrid-landed-stowed-assembly-v2.glb`**. Feet at y = −11.00 / −10.99.
    (v1 lacks the XML part rotations.)
  - The older revisions named here were deleted on 2026-12-18; only the current ones are in
    `out/scratch/astrid/` (without preview renders: make new ones with `render_preview.py`).
- The full walkable interior (pool, bar, atrium, …) is in the hull DAE. It's sealed, so fuse.py
  fills it.
- Landing gear is retracted at rest. Other animation states in the ship ANI: `cockpit_*`,
  `dockingbay_*`, interior doors/lights (`active`).
