# Hyperion: `ship_par_l_expeditionary_01` (`ego_dlc_mini_01`)

Configs: `hyperion.json`. The process and tools are in [`../README.md`](../README.md); this file
keeps what is particular to this ship: its fit-out, quirks, and which revisions in
`out/hyperion/` are current.

## Notes

- Game default loadout: `story_hyperion_reward_special`
  (`extensions/ego_dlc_mini_01/libraries/loadouts.xml`): engine
  `engine_par_l_allround_01_mk1`, 6× main battery `weapon_par_l_expeditionary_01_mk1`
  (`con_weapon_01-06`), large shield `shield_par_l_standard_01_mk2`, 7× medium shield
  `shield_par_m_standard_02_mk2`, 8× turret `turret_par_m_beam_02_mk1`.
- `ships/hyperion.json`: the same, except the medium shields are **Argon
  `shield_arg_m_standard_01_mk2` on all 7 slots** (from assembly v3). The large engine is fitted **without its fins**: `detail_xl_flap01/02`, the two animated look-at flaps at x = ±19.5.
- The dock area (`dockarea_par_l_expeditionary_01`, fixed by the macro) is the hangar
  interior behind an opening in the top of the hull. Its bay doors,
  `anim_dockbay_wingB/F/L/R`, close that opening: from assembly v4 the dock area is
  fitted with `only_parts` = those four (its other 60+ parts are interior).
- Assembly v4 (`out/hyperion/hyperion-assembly-v4.glb`) = v3 + dock bay doors:
  447k tris, 110 part nodes.
- **Current print files (2026-12-17)**, from assembly v4, 0.8 mm min wall (FDM):
  - `out/hyperion/hyperion-solid-v5-1to2100.stl`: one piece, 102 × 42 × 257 mm,
    120 cm³, watertight, 1 body. Previews `…-v5-1to2100-*.png`.
    **With stand socket: `…-v5-1to2100-socket.stl`** (hex 6 mm × 10 mm deep at
    z = −13 mm, 9 mm behind the centre of mass, 30 mm of material above) +
    `…-v5-1to2100-stand.stl` (Ø90 base, Ø10 rod, belly 60 mm above the base top,
    90 × 90 × 75 mm). Preview: `…-v5-1to2100-on-stand-*.png`.
    **Tilted 15° nose-up: `…-v5-1to2100-socket-tilt15.stl` + `…-stand-tilt15.stl`**
    (same stand dimensions; centre of mass 9 mm off the rod axis, tail 46 mm above
    the base). Preview: `…-v5-1to2100-on-stand-tilt15-*.png`.
  - **Cut in two for printing upright: `…-v5-1to2100-halved-A.stl`** (gun ring + blades,
    51 × 31 × 32 mm) **+ `…-halved-B.stl`** (the rest with the shield rings whole,
    102 × 43 × 226 mm tall). Cut at z = −63.13. Both are in print pose, cut face down,
    watertight with 1 body, one solid cut face each. 2 pins Ø4 × 15 mm (`…-halved-pins.stl`).
    Support 4.5 cm² in total. Preview: `…-halved-preview-*.png`, `…-halved-A-*.png`. Made
    from the plain v5.
  - **The same with the stand socket: `…-v5-1to2100-socket-halved-v2-{A,B,pins}.stl`**
    (from `…-socket.stl`, flat stand). Same cut z = −63.13; the socket is in B, the 6 mm
    hex prints sideways (it bridges). Support 4.7 cm². Use it with `…-stand.stl`.
  - `out/hyperion/hyperion-solid-v6-1to700-part{1L,1R,2L,2R,3L,3R}.stl`: 1:700,
    772 mm long, 3 sections (263.7 / 245.3 / 263.2 mm) × halves on the X = 0
    plane, each watertight with 1 body, each fits the 270 × 270 × 256 bed lying on
    its flat half face. Plus `part3L-loose1` / `part3R-loose1` (a 66 mm strut each
    side that joins the hull only across cut 2: glue onto 2L / 2R) and
    `…-pins.stl` (14 pins, Ø4 × 15 mm; holes Ø4.3 × 8 mm deep each side).
    Cut plan + per-part numbers in `…-v6-1to700-split.json`.
  - Older revisions (solid v1–v4, 1:700 v5) are kept. v2 is terraced, v3/v4 have
    edge lips: don't print them.
- Hull lod0 is ~114k tris (`part_main`) + ~15k (`detail_s_main`).
- Assembly v3 (`out/hyperion/hyperion-assembly-v3.glb`) = v2 + the two shields: 445k tris,
  106 part nodes. v2 notes:
- Assembly v2 (`out/hyperion/hyperion-assembly-v2.glb`): 438k tris in 100 part nodes,
  214 × 88 × 540 m (x × y × z). Engine without fins: 11.6k tris. Each main battery gun: 37k tris.
  It's heavy for its size, with fine barrel detail that will matter at print scale.

## Cutting it in two (`tools/halve.py`)

Solid v5 at 1:2100: there are clean windows at z = −63.4…−63.1 (12–13 %) and
−3.1…3.9 (36–38 %). The cut is at **z = −63.13 mm (13 %)**: behind the blades of the gun ring (they join the hull at −64) and in front of
the shield rings (they start at −61.75). Support is 4.5 cm², against 55.7 cm² for the
best uncut pose that fits (lying on its side). The first version, which didn't check
for cut features, cut at 16 % through all four rings (4.3 cm²): that's why the
check exists. About 70 s, 8.5 GB RAM (the exact section scan is 30 s on z).
