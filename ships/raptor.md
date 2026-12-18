# Raptor: `ship_spl_xl_carrier_01` (`ego_dlc_split`)

Configs: `raptor.json`. The process and tools are in [`../README.md`](../README.md); this file
keeps what is particular to this ship: its fit-out, quirks, and which revisions in
`out/raptor/` are current.

## Notes

- Split carrier, 3190 × 616 × 288 m (z × x × y). `ships/raptor.json`, loadout
  `build_split_raptor`: 152 components (89 medium + 8 large turrets, 49 medium shields,
  XL shield, engine), 550k+ tris. `out/raptor/raptor-assembly-v1.glb`.
- Mounting check: the 8 large turrets sit 1.1–2.3 m off the hull (pedestals?), the XL shield
  1.8 m.
- **The long gap low on each side is styling, not a hangar**: the
  lower side hull is tied to the upper by a row of cables. There are no doors for it. Keep
  it open and the cables whole: fuse.py grows them to the minimum wall as free-standing thin
  features. The real hangar is the main one down the middle, the full length of the ship.
  It is modelled in the hull itself: both dock areas (`dockarea_spl_xl_carrier_01`,
  `dockarea_arg_m_ship_01`) are only 12-tri placeholder boxes + a trigger zone, so nothing to
  fit. Assembly v1 is complete as it stands.
- At 1:700 it's 4.6 m long; about 1:12,000 fits one bed.
- **Trial fuse 2026-12-18: `out/raptor/raptor-solid-v1-1to12500.stl`**, 1:12,500, 0.1 mm voxels,
  0.8 mm min wall: 250 × 49 × 24 mm, 36 cm³, 2.0M faces, watertight, 1 body, ~20 specks
  dropped (largest 0.84 mm³). The side gap stays open with its cables and braces as solid
  rods; the hull panel seams show as relief. 12 min, **peak 31 GB** for ~290M voxels
  (~105 bytes/voxel, about twice the Hyperion figure in README section 4). Previews
  `…-1to12500-*.png`. Not cut / not printed yet: scale still to be decided.
