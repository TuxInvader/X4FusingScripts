# Xenon CPU ship (mothership): `ship_xen_xl_mothership_01` (`ego_dlc_timelines`)

Configs: none yet. The process and tools are in [`../README.md`](../README.md); this file
keeps what is particular to this ship (nothing in `out/` yet).

## Notes

- Not assembled yet. Its main component has no geometry: the macro places 9 part
  components (`…_part_01`–`05` stacked along z, 4× `…_part_06` in a cross), each with its own
  DAE. `assemble.py` only fits *connections*, so it would need these as `macro_connections`.
  Measured: **9684 × 2931 × 2931 m, 563k tris**.
