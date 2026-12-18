# Hyperion: `ship_par_l_expeditionary_01` (`ego_dlc_mini_01`)

Configs: `hyperion.json`. The process and tools are in [`../README.md`](../README.md); this file
keeps what is particular to this ship: its fit-out, quirks, and which revisions in
`out/hyperion/` are current.

## Fit-out

- Game default loadout: `story_hyperion_reward_special`
  (`extensions/ego_dlc_mini_01/libraries/loadouts.xml`): engine
  `engine_par_l_allround_01_mk1`, 6× main battery `weapon_par_l_expeditionary_01_mk1`
  (`con_weapon_01-06`), large shield `shield_par_l_standard_01_mk2`, 7× medium shield
  `shield_par_m_standard_02_mk2`, 8× turret `turret_par_m_beam_02_mk1`.
- `ships/hyperion.json`: the same, except the medium shields are **Argon
  `shield_arg_m_standard_01_mk2` on all 7 slots**. The large engine is fitted **without its
  fins**: `detail_xl_flap01/02`, the two animated look-at flaps at x = ±19.5.
- The dock area (`dockarea_par_l_expeditionary_01`, fixed by the macro) is the hangar
  interior behind an opening in the top of the hull. Its bay doors,
  `anim_dockbay_wingB/F/L/R`, close that opening, so the dock area is fitted with
  `only_parts` = those four (its other 60+ parts are interior).
- Alpha-texture cards (dropped by default): 3,818 tris on the hull, 556 on the engine, 4 on
  the large shield. Here they're tiny trim (rims round the deck openings, edge strips on the
  spine and nose: `out/hyperion/check-alpha-cards/closeup-*.png`), likely unprintable; some
  hung 2.2 m below the belly. To bring them back, add
  `"include_materials": {"*": ["*alphatexture*"]}` to `hyperion.json`. At 1:2100 they make
  almost no visible difference (`check-alpha-cards/solid-v{5,7}-closeup-*.png`; solid v5
  had them).
- Hull lod0 is ~114k tris (`part_main`) + ~15k (`detail_s_main`). Each main battery gun:
  37k tris, with fine barrel detail that matters at print scale. 214 × 88 × 540 m
  (x × y × z).

## Current files (2026-12-18)

All in `out/hyperion/`. Older revisions were deleted on 2026-12-18.

- **Assembly v6 (`hyperion-assembly-v6.glb`)**: 442k tris, 110 part nodes, from
  `gamecache/`, without the alpha cards.
- **Solid v7 (`hyperion-solid-v7-1to2100.stl`)**, 1:2100, 0.15 mm voxels, 0.8 mm min wall
  (FDM): 102 × 42 × 258 mm, 119.4 cm³, 2.0M faces, watertight, 1 body, 4 min. Two slivers
  (76 and 60 faces) dropped.
  - **Cut in two for printing upright: `…-v7-1to2100-halved-A.stl`** (gun ring + blades,
    56 × 32 × 34 mm, 13.1 cm³) **+ `…-halved-B.stl`** (the rest, shield rings whole,
    102 × 42 × 224 mm tall, 105.8 cm³), defaults of `halve.py`. Cut at z = −61.88 (13 %):
    no cut features, no loose bodies, both watertight with 1 body, both in print pose (cut
    face down). 2 pins Ø4 × 15 mm (`…-halved-pins.stl`). Support 4.0 cm², against 54.6 cm²
    uncut. Previews `…-halved-preview-*.png`, `…-halved-A-*.png`. No stand socket.
  - **With the stand socket, halved: `…-v7-1to2100-socket-halved-{A,B,pins}.stl`** +
    `…-v7-1to2100-stand.stl`. `stand.py` defaults (flat): hex 6 mm × 10 mm deep at
    z = −8.04, 3.9 mm off the centre of mass, 31 mm of material above; stand Ø90 base,
    Ø10 rod, 90 × 90 × 75 mm, ship's lowest point 56 mm above the base. Same cut, socket in
    B (105.3 cm³), its hex printing sideways (bridged). Support 4.0 cm². Unhalved:
    `…-socket.stl`. Preview `…-v7-1to2100-on-stand-*.png`, `…-socket-halved-B-*.png`.
  - **Tilted 15° nose-up, halved: `…-v7-1to2100-socket-tilt15-halved-{A,B,pins}.stl`** +
    `…-v7-1to2100-stand-tilt15.stl` (same stand). Socket mouth at z = −18.27, axis leaning
    forward 15°, 9.4 mm off the centre of mass, 30 mm of material above; the ship's lowest
    point is 48 mm above the base. Same cut, socket in B (105.3 cm³). Support 4.1 cm².
    Unhalved: `…-socket-tilt15.stl`. Preview `…-v7-1to2100-on-stand-tilt15-*.png`.
  - `display-*` and `*-preview-*.stl` files are for renders only: don't print them.
- **Solid v8, 1:700: `hyperion-solid-v8-1to700-part{1L,1R,2L,2R,3L,3R}.stl`**, 774 mm long,
  3 sections (265.0 / 244.2 / 265.0 mm) × halves on the X = 0 plane, each watertight with
  1 body and fits the 270 × 270 × 256 bed lying on its flat half face. Plus
  `part3L-loose1` / `part3R-loose1` (the 67 mm strut each side that joins the hull only
  across cut 2: glue onto 2L / 2R) and `…-pins.stl` (14 pins, Ø4 × 15 mm; holes Ø4.3 × 8 mm
  deep each side). Slabs (`…-slab{1,2,3}.stl`, kept to re-cut) fused from assembly v6 at
  0.33 mm voxels, 0.8 mm min wall, ~10 min; cut plan from solid v7 (`…-v8-1to700-split.json`).
  Preview `…-v8-1to700-parts-*.png`.

## History

- Assembly v2: the first that put every shield and turret on the hull with the right
  orientation (README section 2). v3 added the two medium shields beside the engine. v4
  added the dock bay doors. v5 was v4 rebuilt from `gamecache/` (only the Argon shields'
  discs turned, README section 2). v6 dropped the alpha cards.
- Solid v2 was terraced (marching on the winding number), v3/v4 had beaded lips on panel
  edges (everything thin was grown): README section 4. v5 fixed both; v6 was its 1:700
  split; v7/v8 are the same from assembly v6.

## Cutting it in two (`tools/halve.py`)

Clean windows lie between the blades of the gun ring (they join the hull at about −64 mm
at 1:2100) and the shield rings (they start at about −61.75), and at −3…4 mm (36–38 %).
Solid v5 was cut at z = −63.13 (a 0.25 mm window); v7 at −61.88, where only a single sample
position cuts nothing. Support there is about 4 cm², against 55 cm² for the best uncut pose
that fits (lying on its side). The first version of `halve.py`, which didn't check for cut
features, cut at 16 % through all four rings: that's why the check exists. About 70 s,
8.5 GB RAM (the exact section scan is 30 s on z).
