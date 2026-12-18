#!/usr/bin/env python3
"""Stage 6 (part): cut a watertight solid into printable pieces, with pin holes.

usage: venv/bin/python tools/split.py <reference.stl> --parts 3 [--halve]
           [--rescale F] [--max-part-mm 265] [--plan-only]
           [--pieces slab1.stl slab2.stl slab3.stl] [-o out_stem]
           [--pin-mm 4] [--pin-depth-mm 8] [--clearance-mm 0.15] [--pins 2]

- Sections: --parts cuts across the long axis. Cut positions are searched around the
  even split (every section <= --max-part-mm), picking the plane whose cross-section
  holds pins best (largest inscribed circle; with --halve, of the weaker half).
- --halve: also cut along the symmetry plane (the widest remaining axis, at the
  bbox centre). Halves print lying on that flat face, which is also the glue face.
- Every joint gets --pins blind holes, matching in both faces (each half of a
  lengthwise joint gets its own pins), where the section is thickest and as far
  apart as possible. Print pins.stl or use rod / filament of --pin-mm diameter.
- --rescale scales the reference first (plan a 1:700 split from a 1:2000 solid:
  2000/700). --plan-only prints the plan incl. the fuse.py --clip-mm range per
  section, so each section can be fused separately (big prints don't fit in RAM at once).
- --pieces: section i is cut from pieces[i] (its separately fused slab) instead of
  from the reference. All booleans are exact (manifold3d): parts stay watertight.
"""
import os, sys, json, argparse
import numpy as np
import trimesh
import manifold3d as mf
from scipy import ndimage
from shapely import contains_xy

RES = 0.25   # mm, section raster


def to_manifold(t):
    return mf.Manifold(mf.Mesh(vert_properties=np.asarray(t.vertices, np.float32),
                               tri_verts=np.asarray(t.faces, np.uint32)))


def to_trimesh(m):
    g = m.to_mesh()
    return trimesh.Trimesh(np.asarray(g.vert_properties)[:, :3], np.asarray(g.tri_verts), process=True)


def section_raster(mesh, axis, pos):
    """Cross-section at mesh[axis] == pos as a mask over the two remaining axes.
    Returns (mask, origin(2), other_axes) or None."""
    normal = np.eye(3)[axis]
    sec = mesh.section(plane_origin=normal * pos, plane_normal=normal)
    if sec is None:
        return None
    other = [i for i in range(3) if i != axis]
    M = np.zeros((4, 4)); M[0, other[0]] = 1; M[1, other[1]] = 1; M[2, axis] = 1; M[2, 3] = -pos; M[3, 3] = 1
    try:
        planar, _ = sec.to_2D(to_2D=M)
        polys = planar.polygons_full
    except Exception:
        return None
    lo = mesh.bounds[0][other] - RES
    shape = np.ceil((mesh.bounds[1][other] - lo) / RES).astype(int) + 2
    gx, gy = np.meshgrid(lo[0] + np.arange(shape[0]) * RES, lo[1] + np.arange(shape[1]) * RES, indexing='ij')
    mask = np.zeros(shape, bool)
    for p in polys:
        mask |= contains_xy(p, gx, gy)
    return mask, lo, other


def inscribed(mask):
    return ndimage.distance_transform_edt(mask) * RES if mask.any() else np.zeros(mask.shape)


def pin_spots(mask, lo, n, need_r):
    """Up to n points (2D, in the mask's axes) with clearance >= need_r, spread apart."""
    d = inscribed(mask)
    spots, dd = [], d.copy()
    ii, jj = np.indices(d.shape)
    for _ in range(n):
        i = np.unravel_index(np.argmax(dd), dd.shape)
        if d[i] < need_r:
            break
        spots.append(lo + np.array(i) * RES)
        dist = np.hypot(ii - i[0], jj - i[1]) * RES
        far = dist / (dist.max() + 1e-9)
        dd = np.where(dist < 3 * need_r, 0, np.minimum(d, 3 * need_r) * (0.3 + far))   # thick enough, then far away
    return spots, float(d.max())


def half_masks(mask, lo, other, half_axis, centre, gap):
    """Split a section mask at half_axis == centre (if half_axis is one of its axes)."""
    k = other.index(half_axis)
    coord = lo[k] + np.arange(mask.shape[k]) * RES
    sel = coord < centre - gap, coord > centre + gap
    out = []
    for s in sel:
        m = mask.copy()
        idx = [slice(None)] * 2; idx[k] = ~s
        m[tuple(idx)] = False
        out.append(m)
    return out


def cylinder(axis, centre3, r, depth):
    c = mf.Manifold.cylinder(2 * depth, r, r, 48, True)     # along Z, centred
    if axis == 0:
        c = c.rotate([0, 90, 0])
    elif axis == 1:
        c = c.rotate([90, 0, 0])
    return c.translate([float(v) for v in centre3])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stl')
    ap.add_argument('--parts', type=int, default=3)
    ap.add_argument('--halve', action='store_true')
    ap.add_argument('--max-part-mm', type=float, default=265)
    ap.add_argument('--pin-mm', type=float, default=4.0)
    ap.add_argument('--pin-depth-mm', type=float, default=8.0)
    ap.add_argument('--clearance-mm', type=float, default=0.15)
    ap.add_argument('--pins', type=int, default=2)
    ap.add_argument('--window', type=float, default=0.15)
    ap.add_argument('--rescale', type=float, default=1.0)
    ap.add_argument('--plan-only', action='store_true')
    ap.add_argument('--pieces', nargs='+')
    ap.add_argument('-o', '--out-stem')
    a = ap.parse_args()

    mesh = trimesh.load(a.stl)
    if a.rescale != 1.0:
        mesh.apply_scale(a.rescale)
    axis = int(np.argmax(mesh.extents))
    rest_axes = [i for i in range(3) if i != axis]
    half_axis = rest_axes[int(np.argmax(mesh.extents[rest_axes]))]
    centre = float(mesh.bounds.mean(axis=0)[half_axis])
    lo, hi = mesh.bounds[0][axis], mesh.bounds[1][axis]
    L = hi - lo
    r_hole = a.pin_mm / 2 + a.clearance_mm
    need_r = r_hole + 1.2                                     # wall around a hole
    gap = need_r                                              # keep lengthwise pins off the halving plane

    # ---- plan the cross cuts
    cuts, prev = [], lo
    for k in range(1, a.parts):
        ideal = lo + L * k / a.parts
        z0 = max(ideal - a.window * L, prev + 10, hi - (a.parts - k) * a.max_part_mm)
        z1 = min(ideal + a.window * L, prev + a.max_part_mm)
        if z0 > z1:
            sys.exit(f'cannot fit {a.parts} sections of <= {a.max_part_mm} mm into {L:.1f} mm')
        best = None
        for z in np.linspace(z0, z1, 41):
            s = section_raster(mesh, axis, z)
            if s is None:
                continue
            mask, mlo, other = s
            masks = half_masks(mask, mlo, other, half_axis, centre, gap) if a.halve else [mask]
            r = min(inscribed(m).max() for m in masks)
            score = (min(r, 2 * need_r), sum(m.sum() for m in masks) * RES ** 2 - abs(z - ideal))
            if best is None or score > best[0]:
                best = (score, z)
        if best is None:
            sys.exit(f'no usable section for cut {k}')
        cuts.append(best[1]); prev = best[1]
    zs = [lo] + cuts + [hi]
    for i in range(len(zs) - 1):
        if zs[i + 1] - zs[i] > a.max_part_mm + 1e-6:
            sys.exit(f'section {i + 1} is {zs[i + 1] - zs[i]:.1f} mm > {a.max_part_mm}')

    # ---- pins: cross joints (per half) and halving joints (per section)
    joints = []
    for k, z in enumerate(cuts):
        mask, mlo, other = section_raster(mesh, axis, z)
        masks = half_masks(mask, mlo, other, half_axis, centre, gap) if a.halve else [mask]
        for side, m in enumerate(masks):
            spots, r = pin_spots(m, mlo, a.pins, need_r)
            for p in spots:
                c3 = np.zeros(3); c3[axis] = z; c3[other[0]], c3[other[1]] = p
                joints.append(dict(kind='cross', cut=k + 1, side='LR'[side] if a.halve else '', axis=axis, at=c3.tolist()))
            if len(spots) < a.pins:
                print(f'warning: cross cut {k + 1}{"LR"[side] if a.halve else ""}: only {len(spots)} pin(s) fit (max r {r:.1f} mm)')
    if a.halve:
        mask, mlo, other = section_raster(mesh, half_axis, centre)
        ka = other.index(axis)
        coord = mlo[ka] + np.arange(mask.shape[ka]) * RES
        for i in range(len(zs) - 1):
            m = mask.copy()
            keep = (coord > zs[i] + a.pin_depth_mm + 2) & (coord < zs[i + 1] - a.pin_depth_mm - 2)
            idx = [slice(None)] * 2; idx[ka] = ~keep; m[tuple(idx)] = False
            spots, r = pin_spots(m, mlo, a.pins, need_r)
            for p in spots:
                c3 = np.zeros(3); c3[half_axis] = centre; c3[other[0]], c3[other[1]] = p
                joints.append(dict(kind='halves', section=i + 1, axis=half_axis, at=c3.tolist()))
            if len(spots) < a.pins:
                print(f'warning: halves of section {i + 1}: only {len(spots)} pin(s) fit (max r {r:.1f} mm)')

    plan = dict(axis='xyz'[axis], halve_axis='xyz'[half_axis] if a.halve else None, halve_at_mm=round(centre, 3),
                lo_mm=round(lo, 3), hi_mm=round(hi, 3), cuts_abs_mm=[round(z, 3) for z in cuts],
                section_lengths_mm=[round(zs[i + 1] - zs[i], 1) for i in range(len(zs) - 1)],
                clip_mm=[[round(zs[i] - lo, 2), round(zs[i + 1] - lo, 2)] for i in range(len(zs) - 1)],
                pins=joints)
    if a.plan_only:
        print(json.dumps({k: v for k, v in plan.items() if k != 'pins'}, indent=1))
        print(f'{len(joints)} pins')
        return

    # ---- cut
    srcs = [trimesh.load(p) for p in a.pieces] if a.pieces else None
    if srcs and len(srcs) != len(zs) - 1:
        sys.exit('--pieces needs one file per section')
    n = np.eye(3)[axis].tolist()
    parts = []                                   # (name, manifold)
    whole = None if srcs else to_manifold(mesh)
    for i in range(len(zs) - 1):
        m = to_manifold(srcs[i]) if srcs else whole
        if i > 0:
            m = m.split_by_plane(n, float(zs[i]))[0]          # keep the side above the lower cut
        if i < len(zs) - 2:
            m = m.split_by_plane(n, float(zs[i + 1]))[1]      # ... and below the upper cut
        if a.halve:
            hn = np.eye(3)[half_axis].tolist()
            above, below = m.split_by_plane(hn, centre)
            parts += [(f'{i + 1}L', below), (f'{i + 1}R', above)]
        else:
            parts.append((f'{i + 1}', m))
    holes = [cylinder(j['axis'], j['at'], r_hole, a.pin_depth_mm) for j in joints]
    if holes:
        H = mf.Manifold.batch_boolean(holes, mf.OpType.Add) if hasattr(mf.Manifold, 'batch_boolean') else sum(holes[1:], holes[0])
        parts = [(nm, p - H) for nm, p in parts]

    stem = a.out_stem or a.stl[:-4]
    out = []
    for nm, p in parts:
        # bodies of a part: zero-volume boolean debris (< 1 mm3) is dropped; a real
        # second body is a piece that joins the model only across a cut (e.g. a strut
        # reaching into the next section): written as its own file, glue it on.
        bodies = sorted(to_trimesh(p).split(only_watertight=False), key=lambda b: -abs(b.volume))
        debris = [b for b in bodies if abs(b.volume) < 1.0]
        bodies = [b for b in bodies if abs(b.volume) >= 1.0]
        for j, t in enumerate(bodies):
            tag = nm if j == 0 else f'{nm}-loose{j}'
            path = f'{stem}-part{tag}.stl'
            t.export(path)
            out.append(dict(part=tag, file=os.path.basename(path), extents_mm=t.extents.round(1).tolist(),
                            watertight=bool(t.is_watertight), bodies=len(t.split(only_watertight=False)),
                            volume_cm3=round(t.volume / 1000, 3), dropped_debris=len(debris) if j == 0 else 0,
                            bounds_mm=t.bounds.round(1).tolist()))
            print(f"{tag:10s} {out[-1]['extents_mm']} watertight={out[-1]['watertight']} bodies={out[-1]['bodies']} "
                  f"{out[-1]['volume_cm3']} cm3" + (f'  (dropped {len(debris)} debris bodies)' if j == 0 and debris else ''))
    pin_len = 2 * a.pin_depth_mm - 1.0
    pin = trimesh.creation.cylinder(radius=a.pin_mm / 2, height=pin_len, sections=48)
    pins = trimesh.util.concatenate([pin.copy().apply_translation([i % 10 * (a.pin_mm + 3), i // 10 * (a.pin_mm + 3), pin_len / 2])
                                     for i in range(len(joints))])
    pins.export(f'{stem}-pins.stl')
    plan.update(parts=out, pin=dict(diameter_mm=a.pin_mm, hole_diameter_mm=round(2 * r_hole, 2),
                                    depth_each_side_mm=a.pin_depth_mm, length_mm=pin_len, count=len(joints)),
                reference=a.stl, rescale=a.rescale, pieces_from=a.pieces)
    json.dump(plan, open(f'{stem}-split.json', 'w'), indent=1)
    print(f'{len(joints)} pins -> {stem}-pins.stl')


if __name__ == '__main__':
    main()
