# Raptor: `ship_spl_xl_carrier_01` (`ego_dlc_split`)

Configs: `raptor.json`. The process and tools are in [`../README.md`](../README.md); this file
keeps what is particular to this ship: its fit-out, quirks, and which revisions in
`out/scratch/raptor/` (builds) are current. Nothing is published to `out/raptor/` (print files) yet.

## Notes

- Split carrier, 3190 × 616 × 288 m (z × x × y). `ships/raptor.json`, loadout
  `build_split_raptor`: 152 components (89 medium + 8 large turrets, 49 medium shields,
  XL shield, engine), 550k+ tris.
- Mounting check: the 8 large turrets sit 1.1–2.3 m off the hull (pedestals?), the XL shield
  1.8 m.
- **The long gap low on each side is styling, not a hangar**: the
  lower side hull is tied to the upper by a row of cables. There are no doors for it. Keep
  it open and the cables whole: fuse.py grows them to the minimum wall as free-standing thin
  features. The real hangar is the main one down the middle, the full length of the ship.
  It is modelled in the hull itself: both dock areas (`dockarea_spl_xl_carrier_01`,
  `dockarea_arg_m_ship_01`) are only 12-tri placeholder boxes + a trigger zone, so nothing to
  fit.
- **Upright plates on the hull = alpha-texture cards, not hull.** `detail_xs_main` has 7,418
  tris in `generic_p1_alphatexture`: flat cards whose texture is mostly transparent, so in
  the game only railings / gratings / antennas painted on them show. As solids they stood
  as plates all over the deck and the spine, lined the trench and the side gaps, and fused
  into beads on the hull (seen in Blender against in-game shots, `ships/raptor/*.png`).
  They are dropped by default since 2026-12-18 (on every ship): the hull's 7,418 tris plus
  the turrets', engine's and XL shield's.
  **Assembly v2 (`out/scratch/raptor/raptor-assembly-v2.glb`) is current** (v1, with the cards, was deleted).
  Close-ups with the cards in red: `out/scratch/raptor/check-alpha-cards/`.
- **Trial fuse of v2: `out/scratch/raptor/raptor-solid-v2-1to12500.stl`** (same settings as v1):
  48 × 24 × 250 mm, 34.7 cm³ (v1 36.3), 2.0M faces, watertight, 1 body, 9 min. The deck
  plating comes out flat with its seams in relief; v1's lumps where the cards were grown
  to the minimum wall are gone (`check-alpha-cards/raptor-solid-v{1,2}-1to12500-closeup-*.png`).
  Not cut / not printed yet: scale still to be decided.
- At 1:700 it's 4.6 m long; about 1:12,000 fits one bed.
- First trial fuse (2026-12-18, from assembly v1 with the cards; deleted, superseded by v2
  above), 1:12,500, 0.1 mm voxels, 0.8 mm min wall: 250 × 49 × 24 mm, 36 cm³, 2.0M faces, watertight, 1 body, ~20 specks
  dropped (largest 0.84 mm³). The side gap stays open with its cables and braces as solid
  rods; the hull panel seams show as relief. 12 min, **peak 31 GB** for ~290M voxels
  (~105 bytes/voxel, about twice the Hyperion figure in README section 4).
