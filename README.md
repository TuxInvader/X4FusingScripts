# 3D-print pipeline for X4: Foundations ships (unofficial fan project)

> **This is an unofficial fan project.** It is not affiliated with, endorsed, or supported by Egosoft. Egosoft assumes no technical support or liability (e.g., for corrupted save games). Use at your own risk. All names, trademarks, and content related to X4: Foundations are the property of Egosoft or their respective owners.

**What you need, and the terms of use** (they follow Egosoft's
[fan policy](https://www.egosoft.com/community/fanpolicy_en.php)):

- **Your own, legally bought copy of [X4: Foundations](https://www.egosoft.com/games/x4/info_en.php)**
  ([Steam](https://store.steampowered.com/app/392160/X4_Foundations/),
  [GOG](https://www.gog.com/game/x4_foundations)), plus the expansion or DLC for any ship
  that comes from one. The tools read the game files from your own install and build
  everything on your own machine.
- **This repository holds no Egosoft content**: no game files, models, textures or
  images, only scripts and documentation. `gamecache/` (extracted game files) and `out/`
  (assemblies, solids, STLs) are git-ignored. Never commit them.
- **What the tools make is for your personal, non-commercial use.** It is derived from
  Egosoft's models: don't upload or share the files (GLB, STL, 3MF, ...) and don't sell
  prints, models or print services. Don't use Egosoft or X logos.
- **Egosoft's answer** ([Egosoft forum thread](https://forum.egosoft.com/viewtopic.php?t=477783), December 2026), when asked about this project:
  sharing the scripts is fine as long as they contain no original Egosoft assets and
  users get the assets from their own legitimately acquired copy of X4; using the tools
  for personal, non-commercial 3D printing is fine; **redistributing model files obtained
  from the original game assets, and commercialising them, is not permitted.** Their
  fan content policy applies.
- **Free of charge**, now and always. Egosoft may change or revoke permission for fan
  projects at any time; if this project ever conflicts with their policy, the policy wins.
- Official sites: [Egosoft](https://www.egosoft.com), [X4: Foundations](https://www.egosoft.com/games/x4/info_en.php),
  [Egosoft forum](https://forum.egosoft.com/viewforum.php?f=152&language=en),
  [Egosoft wiki](https://wiki.egosoft.com), [fan policy](https://www.egosoft.com/community/fanpolicy_en.php).

---

A repeatable pipeline that turns any ship from *X4: Foundations* into a model you can
print: one watertight solid at print scale. The Hyperion
(`ship_par_l_expeditionary_01`) is the first ship through it. Any other ship goes
through the same steps, with only a small per-ship config file.

This file is the process: read it before working on a ship. It records
what the game data looks like, the conventions that are easy to get wrong, the
tools, and which stages are built.

---

## 0. Status

| stage | what | state |
| --- | --- | --- |
| 1 | extract a ship's files from the game catalogs, meshes → DAE | built (`tools/extract.py`, with `tools/x4cat.py` and `tools/xmf.py`); no Egosoft tools needed |
| 2 | load DAEs, keep only printable geometry | built (`tools/x4assets.py`) |
| 3 | fit components on hardpoints → assembled GLB | built (`tools/assemble.py`, `tools/render_preview.py`): **checkpoint, a human reviews it** |
| 4 | fuse into one watertight solid at print scale | built (`tools/fuse.py`) |
| 5 | print-scale fixes (thin features, specks) | built, inside `tools/fuse.py` (minimum wall, sheets → slabs, floaters dropped, sealed cavities filled) |
| 6 | print prep: split + pins, cut in two for least support + pins, stand socket + stand; publish to `out/<ship>/` | built (`tools/split.py`, `tools/halve.py`, `tools/stand.py`, `tools/publish.py`). Hollowing and drain holes: not built |
| 7 | validation report | every STL gets a JSON beside it (watertight, manifold, bodies, volume); thin-part map + thickening: `tools/thin.py` |

Update this table when a stage lands.

---

## 1. Layout

```
X4/
  README.md            this file
  venv/                python 3.12 venv, packages from requirements.txt (see below)
  requirements.txt     pinned python packages
  gamecache/           game files the ships need, pulled from the catalogs by tools/extract.py
                       (meshes as DAE); a cache, git-ignored: Egosoft's content, never share it
  tools/               pipeline scripts (see section 5)
  ships/<name>.json    per-ship config: fit-out, what to leave off
  out/<name>/          printable results only: STLs + their JSON reports, copied there by
                       tools/publish.py (checked watertight, 1 body; never overwritten)
  out/scratch/<name>/  the build area: assemblies, solids, slabs, previews, renders, maps,
                       experiments. Every revision is a new file (-v1, -v2, ...). Tools never
                       overwrite and never delete; the owner clears scratch by hand
```

Run everything with `venv/bin/python` from `X4/`. Set the venv up once:

```sh
python3.12 -m venv venv && venv/bin/pip install -r requirements.txt
```

Packages: numpy, scipy, trimesh (+ its extras lxml, networkx, rtree, pillow);
libigl, scikit-image, fast-simplification, pymeshfix (`fuse.py`); manifold3d, shapely
(`split.py`, `halve.py`, `stand.py`). Blender is only needed for `render_preview.py`.

### Where the source data comes from

- Game install (Steam): `steamapps/common/X4 Foundations/`. `tools/extract.py` finds it
  in the usual Steam library spots, or takes `--x4 <folder>` / `$X4_GAME_DIR`. Files live in
  `NN.cat` / `NN.dat` pairs (DLCs: `extensions/<dlc>/ext_NN.cat`, whose paths get an
  `extensions/<dlc>/` prefix). Each `.cat` line is `name size timestamp md5` (split from
  the right: names can hold spaces), and a file's offset in the `.dat` is the running sum
  of the sizes before it. **Later catalogs override earlier ones** (`05.cat` over
  `01.cat`). `_sig` catalogs are signatures: ignore them. `index/macros.xml` and
  `index/components.xml` (base game and each DLC) map every macro and component name to
  its path. Reader: `tools/x4cat.py` (indexes all ~514k files in about a second).
- Meshes in the catalogs are Egosoft's binary `.xmf` (`XUMF` v3): one file per part and
  LOD (`<part>-lod0.xmf`, `-collision.xmf`, ...) in the component's
  `<source geometry=...>` folder. `tools/xmf.py` reads them and writes the component's DAE;
  the format is described at the top of that file. Checked against the DAEs Egosoft's
  converter (`XRConvertersMain.exe`, run under Wine) wrote: identical geometry on ~550
  components (to the converter's 6 significant digits), and assemblies of all seven ship
  configs match the old ones to 0.1 mm (9 mm on the 3 km Raptor: the same rounding).
- `tools/extract.py ships/<name>.json` copies only what that config needs into
  `gamecache/` (the Hyperion: 151 files, 26 MB, about 1 s), mirroring the catalog paths.
  It never overwrites: after a game update it lists the cached files that changed and
  keeps them. Use a fresh `--cache` folder to take the new versions.
- Until 2026-12-18 the pipeline used a full extraction made with Egosoft's tools (58 GB,
  since deleted). Watch out for that route: about 0.6 % of its files (18 of a 3,000-file
  sample) were an **older** copy than the game uses, the `01.cat` version where `05.cat`
  overrides it (e.g. `ship_par_s_fighter_02.xml`, whose lights changed). `gamecache/`
  follows the catalog order, so it has the current ones.
- Why not shrink-wrap the model instead? Alpha wrapping was tried first and loses
  detail: wrapping only from the outside fills every recess, and at alpha 0.1 % it's
  very slow.

---

## 2. How an X4 ship is put together

Four kinds of file, found by name anywhere under `gamecache/` (paths vary in
case: `WeaponSystems/` vs `weaponsystems/`, so index by basename, case-insensitive;
`extract.py` merges such folders on disk, as Windows does):

| file | what it is |
| --- | --- |
| `macros/<ship>_macro.xml` | the buildable ship. `<component ref="<ship>">` names the geometry. Its `<connections>` fix a few parts (dock area, bridge, storage) |
| `<ship>.xml` | the component: every **connection** (hardpoint) with `tags`, `group`, `offset/position` and `offset/quaternion` |
| `<ship>.dae` | the geometry (written by `tools/xmf.py` from the `.xmf` meshes) |
| `libraries/loadouts.xml` (per DLC too) | default fit-outs: `<loadout macro="<ship macro>">` → `<macros>` (exact connection → component macro) and `<groups>` (fill every connection in a `group` with a macro) |

A component macro (`<comp>_macro.xml`) points to its component in the same way.
Weapons, turrets, shields and engines all attach at their **own origin**: their
attach connection (`con_beam_turret_01`, `EngineConnection01`, …) has no offset.
If one ever has an offset, apply its inverse.

Connection tags say what fits: e.g. `con_turret_m_01` = `medium turret …`,
`con_weapon_01` = `large weapon ship_par_l_expeditionary_01` (only that ship's main
battery fits). Connections that hold no printable component: `position`,
`space`, `shiptrader`, `dockingbay`, `dynamicmasstraffic`, `countermeasures`,
`aimtarget`, `dock_xs`, `storage`, `cockpit` (bridge interior).

**Components with no geometry are normal on newer ships.** Egosoft is moving to ships that
keep a fixed look however the player equips them, so some components have an XML but no
mesh: the hull already shows them. So far that's **engines and shields** (the Astrid, the
Xperimental Shuttle). Weapons and turrets are normally real geometry (the shuttle's
plasma cannons are 15.5k tris each), with the odd stub (the Astrid's guns are 12 tris).
`extract.py` writes an empty DAE for these (0 tris; with Egosoft's converter there was no
DAE and `assemble.py` failed), so leave them out of `fit`. A `<comp>_video` component is
for the ship videos, not the ship: don't fit it.

### The converter drops part rotations: `assemble.py` takes them from the XML

(`tools/xmf.py` writes the full transform, rotations included, so its DAEs are right as
they are. `assemble.py` still rebuilds every part's matrix from the XML: same result.)

A part's local transform is its connection `<offset>` **times the part's own
`<part><offset>`** (both in the component XML). The converter writes only the connection's
*position* into the DAE node and drops both rotations. Often they cancel (the Astrid's
mid turret-hatch mounts: +140° / −140° about Z), so the DAE happens to be right; on the
Hyperion nothing is rotated. Where they don't cancel, the part comes out turned: the
Xperimental Shuttle's `detail_m_main` (all its hull detail, 34k tris) was missing 90° about Y,
so the detail floated off the hull, mirrored front to back, and 4 of its 6 guns hung in the
air; its nose gear hung 1 m below the hull. `x4assets.part_locals()` builds every part's
local matrix from the XML and `assemble.py` uses it instead of the DAE node matrices.
Checked by fit: with it, every part that moves sits closer to the hull (shuttle detail
median gap 0.38 → 0.10 m, nose gear ~1 → 0.1 m, Astrid back hatches 0.4 → 0.03–0.14 m, closed
mid hatches still 0.00).
Hyperion assembly v4 (made before this fix) rebuilt with it: only the 7 Argon shields'
spinning discs (`part_anim_01/02`, `loop`) turn ~61° about their own axis (same shape) and the
front bay door moves 1.3 cm, so its print files stay valid.
**A new ship whose assembly shows floating detail, asymmetric bits or misplaced parts:
compare its XML and DAE part transforms first.**

### DAE node naming

`<part>X<lod0|lod1|lod2|lod3|collision>X<material path, '/' replaced by X>`, e.g.
`part_mainXlod0Xp2genericXgen_p2_hulltexture_02_e`. Part nodes nest the way
the XML `parent=` attributes do, and the node matrices already hold the parts'
offsets. A LOD with no material table holds its mesh directly (`<part>Xlod0`), as
collision meshes do. `tools/xmf.py` writes these same names. Parts that borrow another
component's mesh (`<part ref="comp.part">`, mostly interior props) are empty nodes.

What to keep for printing (defaults in `tools/x4assets.py`, overridable per ship):

- keep **only `Xlod0`** meshes. Drop `Xlod1-3` (lower-detail copies) and
  `Xcollision` (hidden collision hulls, huge: 114k tris on the Hyperion hull)
- drop parts that are effects or not physical: `fx_*` (except cockpit glass,
  which closes the window opening), `anim_poslights`/`anim_lights` (the lights
  floating in space), `anim_flame*`, `damagearea`, `*lookat_target`,
  `collisiononly*`, `*dockingpos*`
- drop overlay materials: `decal`, `logo`, `tailnumber`, `billboard`,
  `gradient_colour`/`gradientcolour` (light glows), `engine_fx`,
  `cockpitglassinside`, `lightcone`, and **`alphatexture`**: cut-out cards, of which the
  game draws only the texture's opaque pixels (railings, gratings, antennas). On the Raptor
  they stand as large plates on the hull that the game never shows, and fusing turns them
  into beads. On the Hyperion they're tiny trim (rims, edge strips), likely too small to
  print. To keep them on a ship: `"include_materials": {"*": ["*alphatexture*"]}`
- drop parts whose connection in the component XML is tagged `geometryinvisible`
  (pivots and placeholders the game never draws, e.g. the Hyperion's `anim_hatch`).
  `assemble.py` reads this from the XML

### Coordinates: the converter mirrors X

The XML offsets are in game space. The DAE is the same, **except X is negated**
(engine fin `detail_xl_flap01`: XML x = −19.518, DAE x = +19.518). Same units
(metres) and Y-up, Z forward (the converter's DAEs said `unit=centimeter` regardless).
`tools/xmf.py` mirrors X the same way and keeps the index order, exactly as the converter did.
So a connection transform from the XML becomes `S · T_game · S` in DAE space, with
`S = diag(−1, 1, 1)`: position `(−x, y, z)` and quaternion `(qx, −qy, −qz, qw)`.
The assembled model is in DAE space (right-handed, Y up, nose towards +Z).

**Verified on the Hyperion (assembly v2):** all 14 shields and turrets land on the hull
surface (0.00–0.23 m away) with their up axis within 0.0° of the hull normal, pointing
outward. With the conjugate quaternion `(−qx, −qy, −qz, qw)` instead, the tilted mounts
are 21–30° off. So the quaternion is a standard `(x, y, z, w)` rotation and only
the X mirror is needed. If a new ship's report shows large distances or angles,
suspect the connection's `parent=` chain first.

---

## 3. The process, per ship

1. **Find the ship.** Its macro name is in `libraries/loadouts.xml` / `wares.xml`;
   the in-game name comes from the `t/` language files.
   `tools/extract.py <ship macro>` pulls just the ship, then
   `tools/dae_tree.py gamecache/<path>/<ship>.dae` prints its parts and connections.
   Once the config is written, `tools/extract.py ships/<name>.json` pulls its fit-out.
2. **Write `ships/<name>.json`** (copy `ships/hyperion.json`): the ship component,
   the fit-out (start from a `loadout` id and override connections, or list them),
   connections to leave empty, and per-component node exclusions. Start a
   `ships/<name>.md` beside it for the ship's notes (section 6).
3. **Assemble:** `tools/assemble.py ships/<name>.json`, which writes
   `out/scratch/<name>/<name>-assembly-vN.glb` (every part a separate, named node:
   `<connection>|<component>|<part>`) and a `.json` report: triangles kept and
   dropped per rule, and for every fitted component its distance from the hull and
   the angle between its up axis and the hull normal (a mounting sanity check: a
   component floating off the hull or sunk into it means a transform convention is
   wrong).
   - **Dock area:** if the ship macro fixes one, check whether its bay doors close an
     opening in the hull; if so fit only those parts (`only_parts`), as on the Hyperion.
   - **Animated poses** (`animations`): a ship's `con_dockpos` y is where landing feet
     should end; for hatches, measure how much of each lies inside the hull (winding
     number), not its distance from it.
4. **Preview + checkpoint:** render it (`tools/render_preview.py`, below) and
   review the GLB before anything is fused. Blender 5.3 imports GLB; its
   COLLADA importer was removed in 5.0, so DAEs cannot be opened there directly.
   Colours: hull grey, main weapons red, turrets orange, shields blue,
   engines green, other purple.
5. **Fuse** at the chosen scale (section 4) into `out/scratch/<name>/`, **split** if the
   print is bigger than the bed, render the parts, and check each part's JSON:
   `watertight: true`, `bodies: 1`, `nonmanifold_edges: 0`.
6. **Print prep** (section 4):
   - **To slice a ship for printing** (the usual way): `tools/halve.py` on
     the one-piece solid (or on its `-socket` version when a stand is wanted). It makes
     one cut, both pieces stand on the cut face, with pins, and no ring or strut is cut
     through. Render the `-preview-A/B.stl` and `-A.stl`
     (`render_preview.py`) and check in `-halve.json` that `cut_features` is 0 and both
     pieces are watertight with 1 body. If the tool warns that no clean cut exists, look
     at the alternatives in the JSON and choose one (`--axis`/`--at-mm`) before printing.
   - **Bigger than one bed** even as two pieces: `tools/split.py` (sections + halves).
   - **Stand:** `tools/stand.py`, run *before* halve.py so the socket goes into a piece.
   - **Pins:** check in the JSON that every joint got its pins and how deep the holes are
     (`depth_each_side_mm`; both tools shorten holes to fit, down to 5 mm). Holes keep
     ≥ 1.2 mm of wall along their whole depth.
   - **Thin parts:** `tools/thin.py` maps what is under a target thickness. Use its
     `--thicken` only on boxed areas of free-standing plates, and check close-ups.
   - Every run writes new file names (`-v2`, …). Never delete or overwrite anything.
7. **Publish.** Everything above happens in `out/scratch/<ship>/`: `assemble.py` writes
   there, and every other tool writes beside its input, so always run them on files in
   scratch (never on `out/<ship>/`, or the outputs land among the print files). When the
   pieces are checked, copy them to `out/<ship>/`:
   ```sh
   S=out/scratch/<ship>/<stem>
   venv/bin/python tools/publish.py $S-A.stl $S-B.stl $S-pins.stl $S-halve.json            # halve.py
   venv/bin/python tools/publish.py $S-part*.stl $S-pins.stl $S-split.json                  # split.py
   ```
   It refuses an STL that isn't watertight with one body (a `-pins.stl` may hold several
   pins) and anything already in `out/<ship>/`. `out/<ship>/` then holds only what is to
   be printed: no previews, renders, slabs or experiments. Superseded print files go
   back to scratch (moved, not deleted), and `ships/<name>.md` says which are current.

---

## 4. Fusing, print scale and splitting (stages 4–7)

### Scale

Game units are **metres** (the DAE header's `centimeter` is wrong: XML offsets and DAE
coordinates match 1:1). So pick a true scale `1:N` (`--scale N`, mm per metre = 1000/N)
and every ship printed at the same N matches the others. Hyperion: 540 × 214 × 88 m.

The defaults assume an FDM printer with a **270 × 270 × 256 mm build volume** (change
`--bed` / `--max-part-mm` for yours) and a 0.8 mm minimum wall (`--min-thick-mm 0.8`). Leave ~5 mm margin: parts ≤ 265 mm.

### `tools/fuse.py`: assembled GLB → one watertight solid (STL in mm)

1. **Inside/outside** = generalised winding number `|w| > 0.5` of the whole triangle
   soup (libigl `fast_winding_number`, ~1.7M queries/s on 16 cores). It copes with
   overlapping parts, small holes, open shells and inverted parts. Alpha wrap
   (the old ComfyUI attempt) can't, because it only wraps from outside. It's evaluated
   exactly on voxels within 2 of a surface (and in coarse cells that straddle 0.5),
   trilinear from a 4× coarser grid elsewhere: ~5% of voxels are evaluated exactly.
   The field itself is a **signed distance**: the sign comes from the winding number,
   the magnitude is the exact distance to the triangles (libigl
   `point_mesh_squared_distance`, ~1.5M/s). **Don't march on `|w| − 0.5`**: w is a
   step function at the surface, so marching cubes snaps every surface to the
   half-voxel and the hull comes out terraced. Hyperion solid v2 had exactly that
   (visible ridges on every hull panel); v3+ is signed-distance.
2. **Sheets**: triangles with *outside on both sides* (single-layer panels, fins,
   antenna plates) are invisible to the winding number. On the Hyperion that's 55k of
   438k triangles.
3. **Thin solids**: what a morphological opening of radius min_wall/2 removes.
   **Only free-standing thin geometry is grown** to the minimum wall (field =
   max(field, min_wall/2 − exact distance to those triangles)):
   - *bulk* = the solid after that opening; distance to it is measured per triangle
   - thin-solid triangles are grown only if they stand **more than 2 walls off the
     bulk** (antennas, rails, barrels, lattice). Relief on the hull (strips, panel
     edges) is left as modelled
   - sheet triangles are skipped when they are **within 2 walls of the bulk AND
     roughly parallel to its surface** (|n·∇field| > 0.7: overlays, inner plating);
     grown otherwise, so fins keep their roots

   Why: growing everything thin (solid v4: 326k of 447k triangles at 1:2100, where a
   0.8 mm wall is 1.7 m in the model) put a beaded lip on every panel edge and pushed
   overlays out through the hull skin (raised blobs). v5: 153k grown, lips and blobs gone, 120 cm³ instead of 131.
4. Union of 1–3 as one scalar field → keep the largest connected piece (game
   models have hundreds of tiny floaters: 322 on the Hyperion, the largest 415
   voxels) → **fill sealed cavities** (else they become inner shells) → marching
   cubes (sub-voxel surface from the field, no stair steps) → decimate to
   `--faces` (fast-simplification) → clean-up: bodies under 50 faces are slivers;
   every other body is repaired **on its own** with MeshFix. MeshFix keeps only the
   largest component it is given, so one call on everything silently deleted, in a
   slab, the pieces that join the hull only in the next slab. Whole ship: the
   largest body is kept and any other body is logged as a WARNING.
   The field is set to "outside" on the grid boundary before marching, so slabs
   come out closed at their clipped ends (`split.py` cuts them exactly later).
   Hyperion 1:2100 v4: marching cubes gives one closed 8.3M-face body + six 2-face
   slivers; after decimation 3 fragments of 64–248 faces are dropped.

Measured on Hyperion 1:2000, 0.15 mm voxels (0.3 m in the model), 409M voxels:
3 min 14 s, **peak RAM 23.5 GB** (the machine has ~24 GB free), marching cubes
9.2M tris, watertight with 1 body *before* decimation; decimation to 2M leaves a few
zero-area 2-triangle slivers + 9 non-manifold edges, which the clean-up removes →
watertight, 0 open / 0 non-manifold edges, 1 body, 138 cm³.

**Memory is the limit.** Roughly 55 bytes per voxel (Hyperion); the Raptor needed ~105
(31 GB for 290M voxels), so budget for 100. Keep the grid ≲ 400M voxels
(`grid` is logged first). For prints too big for one grid, fuse **one section at
a time** with `--clip-mm LO HI` (a slab along the long axis + margin; pieces that
touch the slab ends are kept) and let `split.py --pieces` cut each slab exactly.
An early version sampled the *whole* model's surface even for one slab: 237M
points, out-of-memory killed at 21.9 GB. Sampling is now chunked and limited to the slab.

### `tools/split.py`: pieces that fit the bed, with pin holes

- `--parts N` cuts across the long axis, each section ≤ `--max-part-mm`; cut planes
  are searched near the even split for the section that best holds pins (largest
  inscribed circle). This automatically avoids thin necks.
- `--halve` also cuts on the symmetry plane (X = bbox centre). Use it when the
  model is wider than the bed. The halves print **lying on the flat cut face**
  (no supports under it, and it's the glue face).
- Pins: `--pins` per joint (per half on cross joints), blind holes
  `--pin-mm + 2×clearance` wide and `--pin-depth-mm` deep in both faces; `pins.stl`
  has the matching pins (or use rod / filament). Booleans are exact (manifold3d).
  - Pin room is checked **along the whole hole depth** (every section to depth + 1.2 mm
    into each piece must hold the hole with ≥ 1.2 mm of wall), in the `--pieces` slabs
    that are really cut. If the pins don't fit, holes shorten (to `--min-pin-depth-mm`,
    5) first. Each joint's depth is in `-split.json`; each pin is 1 mm shorter than its
    two holes.
  - The first version checked only the cut face: on the Hyperion 1:700 v8 one halving
    pin broke out through the side of part 3. `--plan-only` still checks only the face.
- Plan big prints from a small reference solid: `--rescale` + `--plan-only` gives the
  `--clip-mm` ranges for `fuse.py`; then run again with `--pieces`.

```sh
cd X4    # the repo root
G=out/scratch/hyperion/hyperion-assembly-v6.glb
# one piece, fits the bed
venv/bin/python tools/fuse.py $G --scale 2100 --voxel-mm 0.15 --min-thick-mm 0.8 -o out/scratch/hyperion/hyperion-solid-v7-1to2100.stl
# big: plan, fuse each section, cut + halve + pins
venv/bin/python tools/split.py out/scratch/hyperion/hyperion-solid-v7-1to2100.stl --rescale 3 --parts 3 --halve --plan-only
venv/bin/python tools/fuse.py $G --scale 700 --voxel-mm 0.33 --min-thick-mm 0.8 --clip-mm 0 264.44 -o <stem>-slab1.stl   # ... per clip range
venv/bin/python tools/split.py out/scratch/hyperion/hyperion-solid-v7-1to2100.stl --rescale 3 --parts 3 --halve \
    --pieces <stem>-slab1.stl <stem>-slab2.stl <stem>-slab3.stl -o <stem>-v2   # new stem each run
venv/bin/python tools/publish.py <stem>-v2-part*.stl <stem>-v2-pins.stl <stem>-v2-split.json
```

### `tools/halve.py`: cut in two where it prints with the least support

A ship prints well in two pieces: one cut across the long axis (on the Hyperion, it takes
off the main-battery ring), and both pieces stand on the cut face.
Standing a ship on end leaves the hull nearly vertical, so it needs little support.
`halve.py` does that automatically for any one-piece solid:

- Every plane along x, y and z (0.25 mm steps, smaller piece ≥ `--min-piece` = 5 % of
  the length) is scored. Each piece is printed cut face down, and its support need is
  the area of faces pointing down more steeply than `--overhang-deg` from horizontal
  (default 30, a common slicer threshold). Faces resting on the bed don't count. The
  scores come from per-axis prefix sums.
- **No cut through separate features.** The exact cross-section at the plane must be one
  region. Every extra region (island ≥ `--min-island-mm2` = 0.5) is a ring, strut, fin
  or barrel cut through. Its stubs would stand on the bed on tiny footprints, which can
  shift without a raft, and the glued joint would be flimsy. Clean windows
  come first, then the least support; then (fallback, with a warning) the fewest cut
  features. Inside a window the cut stays off its ends, on a sampled position that
  measured clean. A feature that only just touches the hull flickers between "island"
  and "joined" from one 0.125 mm step to the next, so never cut between samples.
  `--allow-cut-features` ranks by support only.
- A cut is only allowed if both pieces fit `--bed` (270 270 256) minus `--margin-mm` in
  that pose. The footprint may be turned 45°.
- The best `--candidates` cuts are really cut (manifold3d). Loose bodies (struts cut
  free) rank last, then cut features, then cuts with too little room for `--pins` pins.
  Pins go only in the main region. `--axis z --at-mm P` forces a cut.
- Outputs: `<stem>-A.stl` / `-B.stl` are **already in print pose**: cut face on Z = 0,
  with blind pin holes in it (same as split.py: Ø pin + 2×clearance, `--pin-depth-mm`
  each side, room checked along the whole depth, shortened down to
  `--min-pin-depth-mm` 5 before the cut is ranked as lacking pins; the Hyperion's
  holes are 6 mm). There's also `-pins.stl`, `-preview-A/B.stl` (model pose, pulled 10 mm
  apart; previews only) and `-halve.json`, which holds the cut, its clean window, the
  uncut support area for each pose, the alternatives and the per-piece checks. **The
  tool refuses to overwrite an existing stem: pass a new `-o …-v2`.**

Worked example (where the Hyperion was cut, and why the feature check exists):
`ships/hyperion.md`.

### `tools/thin.py`: find thin parts, thicken them

Use it on any print STL (a whole solid, a halve.py piece, a split.py part). fuse.py only
grows free-standing parts to `--min-thick-mm` (0.8 mm), which can still be fragile.
The Hyperion's tail plates ("rear petals") came out about 0.85 mm at 1:2100.

- **Measure:** thickness is taken on the medial surface (the middle of each plate,
  the axis of each rod). Exact distance to the mesh plus a tent fit across the plate
  makes it accurate to a few hundredths of a mm. Thin points are grouped into regions,
  each listed with its area, min/p10/median thickness and bbox (`-thin.json`), plus a
  map `-thin-map.glb` (render it with `render_preview.py`; Blender can't read `/tmp`).
  Colours: free-standing red (< 60 % of target) / orange (< target), relief blue, grey OK.
- **Free-standing vs relief:** relief = thick bulk directly *across* the plate, within
  `--relief-gap` (3) targets of its faces along its normal (strips, lips, overlays lying
  on the hull or just off it).
  An earlier version also counted bulk further *along* the part, and called the shield
  rings relief because of their own thicker joints.
- **Thicken** (`--thicken`, free-standing regions only unless `--regions` / `--include-relief`):
  each face of a thin part is **offset** outward by (target − local thickness)/2, from the
  exact signed distance, then unioned exactly (manifold3d). Trapped air specks are filled
  and floating specks < 1 mm³ dropped. **Don't use balls swept along the medial points**:
  the medial points are scattered, and v1 came out covered in blobs and sausages.
- `--box X0 X1 Y0 Y1 Z0 Z1` (mm, the STL's frame) limits it to one area and allows a
  finer `--voxel-mm` (0.1). Whole piece at 0.15 mm: ~1 min, 4–7 GB. Group distance is
  max(2 voxels, target/4): at 2 voxels, fine grids split every plate into specks.
- Local thickness for the offset is the median of medial points within target/2, and
  only the thin part's own faces grow (not other surfaces within reach); without these
  the result beaded. `--exclude-box` (repeatable) skips regions centred in a box.
- Never overwrites: pass a new `-o`.

**Limits (read before using `--thicken`).** It works on boxed free-standing plates:
Hyperion v7 tilt15 piece B, rear (box z 140–230 in print pose), 1.2 mm: 19 regions,
+0.3 cm³, watertight, 1 body, re-measured 1.19–1.20 mm, clean close-ups
(`out/scratch/hyperion/…-B-rear-v3-thick1.2.stl`). On the **whole hull** at 1.4 mm it
failed: the rails round the dock doors beaded, and the overlay panels on the tail
(a small gap over the hull, so not seen as relief) came out with melted edges, even
after the median / own-faces / relief-gap fixes (`…-socket-tilt15-v3-tailcrop-*.png`
against `…-orig-tailcrop-*.png`, in scratch). For a thicker minimum wall on a whole
ship, re-fuse with a higher `fuse.py --min-thick-mm`, which knows the original parts.

### `tools/stand.py`: display stand

Hexagonal blind socket (the hex stops the model turning) into the belly at the
centre of mass's X. `--tilt-deg T` displays the ship pitched nose-up on a straight,
upright stand: the socket axis is tilted instead, (0, cos T, sin T) in the model,
leaning forward as it goes up, so the stand stays simple and strong to print. The
spot (Z within ±15% of the length of the centre of mass) is where the rod axis passes
closest under the centre of mass and the belly has the most material (rays along the axis through the hole outline and a
1.5 mm wall ring must all stay in solid for depth + wall). The rod is lengthened
if the lowest point of the (tilted) ship would come within `--min-gap-mm` of the base. A round **counterbore**
(rod Ø + clearance) is cut up to the socket mouth: game bellies are uneven (Hyperion:
4 mm within the rod's footprint), and without it the rod shoulder hits a bump before
the peg seats. The stand: Ø`--base-mm` disc, rod with a cone foot, hex peg
(`--hex-mm − 2×clearance`, 1 mm shorter than the socket, chamfered tip). Writes
`<solid>-socket[-tiltT].stl`, `<solid>-stand[-tiltT].stl`, a display-pose preview pair
`<solid>-display[-tiltT]-{ship,stand}.stl` (previews only, don't print) and
`<solid>-stand[-tiltT].json`. Print the stand base-down. `render_preview.py` imports
STLs as Y-up, so previews come out upright.

Not built yet: hollowing + drain holes (resin), choosing the print orientation (halve.py
chooses it for its two pieces). The thin-wall map is `thin.py`.

---

## 5. Tools

| script | what it does |
| --- | --- |
| `tools/extract.py ships/<name>.json \| <macro> [--all-meshes] [--x4 dir] [--cache dir]` | stage 1: copy what a config (or one macro/component) needs from the catalogs into `gamecache/`, write each component's DAE |
| `tools/x4cat.py` | library: read the `.cat`/`.dat` catalogs, find the X4 install |
| `tools/xmf.py` | library: read `.xmf` meshes, write a component's DAE (format notes at the top) |
| `tools/dae_tree.py <file.dae> [--all]` | node tree with triangle counts (lod0 only unless `--all`; LOD1-3 and collision are only in DAEs extracted with `--all-meshes`) and the component XML's connections |
| `tools/x4assets.py` | library: index `gamecache/` by basename, resolve macro → component → `.xml`/`.dae`, read loadouts, load a DAE into named meshes with the filter rules, connection transforms in DAE space |
| `tools/assemble.py ships/<name>.json [-o out.glb]` | stage 3: ship + fit-out → assembled GLB + report |
| `tools/render_preview.py` (Blender) | five orthographic views of a GLB, or of STLs (comma-separated, one colour per part), as PNGs (`front34 rear34 top side below`) |
| `tools/fuse.py <assembly.glb> --scale N` | stages 4–5: one watertight solid at 1:N, STL in mm + JSON report (section 4) |
| `tools/split.py <solid.stl> --parts N [--halve] [--pieces …]` | stage 6: bed-sized parts with pin holes (room checked along their depth) + `pins.stl` (section 4) |
| `tools/halve.py <solid.stl> [-o stem] [--pin-depth-mm 8 --min-pin-depth-mm 5]` | stage 6: best single cut for printing with the least support, both pieces standing on the cut, pins with room checked along their depth (section 4) |
| `tools/thin.py <solid.stl> --target-mm T [--box …] [--relief-gap 3] [--thicken [--regions …] [--exclude-box …]]` | stage 7: map of thin parts (free-standing vs relief), and thickening of the free-standing ones to T (section 4) |
| `tools/publish.py <file> … [--ship NAME] [--dry-run]` | last step: copy finished print files from `out/scratch/<ship>/` to `out/<ship>/`; STLs must be watertight, 1 body (`-pins.stl`: each pin); never overwrites |
| `tools/stand.py <solid.stl> [--tilt-deg 15 --hex-mm 6 --depth-mm 10 --height-mm 60 --base-mm 90]` | stage 6: hex socket in the belly + matching stand (section 4) |

```sh
cd X4    # the repo root
venv/bin/python tools/extract.py ships/hyperion.json                     # game files -> gamecache/ (meshes as DAE)
venv/bin/python tools/dae_tree.py gamecache/<path>/<component>.dae      # what parts / connections exist
venv/bin/python tools/assemble.py ships/hyperion.json                    # -> out/scratch/hyperion/hyperion-assembly-vN.glb + .json
blender --background --factory-startup \
    --python "$PWD/tools/render_preview.py" -- \
    "$PWD/out/scratch/hyperion/hyperion-assembly-vN.glb" "$PWD/out/scratch/hyperion/hyperion-assembly-vN" 1000
# Flatpak Blender: `flatpak run org.blender.Blender` in place of `blender`
```

`ships/<name>.json` keys: `name`, `ship_macro`, `loadout` (id in any
`libraries/loadouts.xml`, optional), `fit` (connection → component or macro name;
overrides the loadout), `empty` (connections left bare), `macro_connections`
(connection → true to include a part the ship macro fixes, e.g. the dock area),
`exclude_parts` / `include_parts` (component → part-name globs, overriding the
default rules), `exclude_materials` / `include_materials` (component glob, `"*"` for
all → material globs to drop, or to keep despite the default rules, e.g.
`{"*": ["*alphatexture*"]}`), `only_parts` (component → globs: keep nothing else of it), `animations` (`"ship"` or a
component name → an animation state name, or a list of them: each part that animation moves is
posed at its last keyframe, read from the component's `<component>_data.ani`; e.g.
`turrethatch_active`, `turret_active`. The state names are in the component XML's
`<animations>`, and the format is described in `tools/x4assets.py` above `read_ani`). For loadout `<groups>` with `exact=n`, the first n connections of
that group (sorted by name) are filled. The game picks at random, so pin them in
`fit`/`empty` when it matters.

---

## 6. Ship notes

Each ship has its own notes beside its config: fit-out decisions, quirks found while
assembling it, and which revisions in `out/<name>/` are current (and what in
`out/scratch/<name>/` they came from).

| ship | notes | state |
| --- | --- | --- |
| Hyperion (`ship_par_l_expeditionary_01`) | [`ships/hyperion.md`](ships/hyperion.md) | print files made |
| Astrid (`ship_gen_m_yacht_01`) | [`ships/astrid.md`](ships/astrid.md) | assembled, 4 poses |
| Xperimental Shuttle (`ship_ter_s_xperimental_01`) | [`ships/xperimental.md`](ships/xperimental.md) | print file made (1:200, one piece) |
| Raptor (`ship_spl_xl_carrier_01`) | [`ships/raptor.md`](ships/raptor.md) | assembled, trial fuse |
| Xenon CPU ship (`ship_xen_xl_mothership_01`) | [`ships/xenon-cpu.md`](ships/xenon-cpu.md) | measured only |

Add a `ships/<name>.md` for each new ship.
