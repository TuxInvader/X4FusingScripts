#!/usr/bin/env python3
"""Find thin parts of a printable solid and (optionally) thicken them to a target.

usage: venv/bin/python tools/thin.py <solid.stl> --target-mm 1.2
           [--voxel-mm 0.15] [--box X0 X1 Y0 Y1 Z0 Z1] [--min-area-mm2 2]
           [--relief-gap 3] [--thicken [--regions 1,4,7] [--exclude-box ...]] [-o out_stem]

CAVEAT: the map and measurements are reliable. --thicken is fine on free-standing plates
(tail fins, rings) inside a --box, but on a whole hull it also catches overlay panels and
rails sitting just off the hull: on the Hyperion at 1.4 mm the rails round the dock
doors beaded and the tail overlay edges melted. For a thicker minimum wall everywhere,
re-fuse (fuse.py --min-thick-mm) instead, and check close-up renders either way.

Works on any watertight STL in mm: a whole solid from fuse.py, a halve.py piece, a
split.py part. Thickness is measured on the solid's MEDIAL SURFACE (the middle of
every plate, the axis of every rod):
 1. voxelise: surface voxels from dense samples of the triangles; every other
    connected region of voxels is inside or outside, decided by one generalised
    winding number per region (works inside a --box crop too).
 2. medial points = voxels where the distance to the outside is a local maximum.
    Thick bodies have them too, but far from any surface. A thin plate's medial
    points have distance = half its thickness. The edges of a thick body don't
    have them: there the distance keeps growing inwards. That's what stops this
    from beading every panel edge (fuse.py's v4 problem).
 3. exact thickness per medial point: exact signed distance D to the triangles at the
    point and one voxel either side, along the direction to the nearest surface. D is a
    tent across a plate (h - |x - m|), so the offset to the true middle m is
    (D+ - D-)/2 and the thickness is 2 (D0 + |offset|), good to a few hundredths of a mm.
 4. thin = medial points under --target-mm, grouped into regions (connected within
    max(2 voxels, target/4)). Regions smaller than --min-area-mm2 of medial surface are left out
    (specks).

Writes:
  <stem>-thin.json         regions: id, medial area mm2, min / median thickness, bbox mm
  <stem>-thin-map.glb      the solid coloured by thickness: free-standing parts red
                           (< 60 % of target) / orange (< target), relief on the hull
                           blue, grey thick enough. render_preview.py shows it
Relief = thin geometry with already-thick bulk right across it, within --relief-gap (3)
targets of its faces along its normal (strips, panel lips, overlays lying on the hull). Bulk
further along the part (a ring's own thicker joints, a fin's root) doesn't count. fuse.py leaves it as modelled, and --thicken skips it unless
--include-relief: thickening it beads every panel edge.
With --thicken (all free-standing regions, or only --regions): each face of a thin part
is offset outward by the missing half-thickness, (target - local thickness)/2, from the
exact distance to the mesh, then unioned (manifold3d, exact) with the solid. The local
thickness is the median of the medial points within target/2 (single points at edges
read ~0 and beaded the result), and only the thin part's OWN faces grow (the nearest
surface point must belong to it), not other surfaces within reach. --exclude-box skips
regions whose centre lies in a box. A plate
thinner than the target becomes the target, centred on its old middle, with its own
shape; its rim grows by the same small amount. Everything else stays exactly as it was.
  <stem>-thick<T>.stl / .json   (never overwrites: pass a new -o)
"""
import os, sys, json, time, argparse
import numpy as np
import trimesh, igl
import manifold3d as mf
from scipy import ndimage
from scipy.spatial import cKDTree
from skimage.measure import marching_cubes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fuse import surface_samples, edt, fwn  # noqa: E402

T0 = time.time()
def log(*a):
    print(f'[{time.time() - T0:6.1f}s]', *a, flush=True)


def mark_nearest(shape, origin, vox, V, F, step, chunk=200_000):
    """Grid points nearest to dense samples of the triangles (a closed surface gives a
    closed barrier of marked points)."""
    g = np.zeros(shape, bool)
    hi = origin + (np.array(shape) - 1) * vox
    tri = V[F]
    ok = np.all(tri.max(axis=1) >= origin - vox, axis=1) & np.all(tri.min(axis=1) <= hi + vox, axis=1)
    sel = np.nonzero(ok)[0]
    for i in range(0, len(sel), chunk):
        P = surface_samples(V, F[sel[i:i + chunk]], step)
        ijk = np.rint((P - origin) / vox).astype(np.int64)
        inb = np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)
        g[tuple(ijk[inb].T)] = True
    return g


def voxelise(V, F, origin, shape, vox):
    surf = mark_nearest(shape, origin, vox, V, F, vox * 0.4)
    lab, n = ndimage.label(~surf)
    # one representative grid point per region -> winding number decides the region
    flat = lab.ravel()
    first = np.full(n + 1, -1, np.int64)
    for s in range(len(flat) - 1, -1, -(50 << 20)):          # backwards: the first occurrence wins
        a = max(0, s - (50 << 20) + 1)
        seg = flat[a:s + 1]
        first[seg[::-1]] = np.arange(s, a - 1, -1)
    reps = first[1:]
    P = origin + np.stack(np.unravel_index(reps, shape), 1) * vox
    inside_region = np.concatenate([[False], fwn(V, F, P) > 0.5])
    solid = inside_region[lab]
    del lab, flat
    idx = np.nonzero(surf)
    for i in range(0, len(idx[0]), 4_000_000):
        sub = tuple(x[i:i + 4_000_000] for x in idx)
        solid[sub] = fwn(V, F, origin + np.stack(sub, 1) * vox) > 0.5
    return solid, n


def signed_dist(V, F, P):
    d2, _, C = igl.point_mesh_squared_distance(P, V, F)
    s = np.where(fwn(V, F, P) > 0.5, 1.0, -1.0)
    return s * np.sqrt(d2), C


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stl')
    ap.add_argument('--target-mm', type=float, required=True, help='minimum thickness wanted')
    ap.add_argument('--voxel-mm', type=float, default=0.15)
    ap.add_argument('--box', type=float, nargs=6, metavar=('X0', 'X1', 'Y0', 'Y1', 'Z0', 'Z1'),
                    help='only look inside this box (mm, the STL frame); allows a finer --voxel-mm')
    ap.add_argument('--min-area-mm2', type=float, default=2.0)
    ap.add_argument('--max-voxels', type=float, default=450e6)
    ap.add_argument('--thicken', action='store_true')
    ap.add_argument('--regions', help='with --thicken: only these region ids (comma-separated)')
    ap.add_argument('--include-relief', action='store_true', help='with --thicken: also thicken thin relief lying on the hull')
    ap.add_argument('--relief-gap', type=float, default=3.0,
                    help='thin plates with thick bulk within this many targets across them are relief (default 3)')
    ap.add_argument('--exclude-box', type=float, nargs=6, action='append', metavar=('X0', 'X1', 'Y0', 'Y1', 'Z0', 'Z1'),
                    help='with --thicken: skip regions whose centre is in this box (repeatable)')
    ap.add_argument('-o', '--out-stem')
    a = ap.parse_args()

    stem = a.out_stem or a.stl[:-4]
    outs = [f'{stem}-thin.json'] + ([f'{stem}-thick{a.target_mm:g}.stl'] if a.thicken else [])
    for p in outs:
        if os.path.exists(p):
            sys.exit(f'{p} exists: outputs are never overwritten, pass a new -o')

    mesh = trimesh.load(a.stl)
    V = np.ascontiguousarray(mesh.vertices, np.float64); F = np.ascontiguousarray(mesh.faces, np.int64)
    vox, T = a.voxel_mm, a.target_mm
    R = T / 2 / vox                                            # target half thickness, voxels
    pad = int(np.ceil(R)) + 4
    lo, hi = mesh.bounds[0].copy(), mesh.bounds[1].copy()
    if a.box:
        b = np.array(a.box).reshape(3, 2)
        lo, hi = np.maximum(lo, b[:, 0]), np.minimum(hi, b[:, 1])
        if np.any(hi <= lo):
            sys.exit('--box misses the solid')
    origin = lo - pad * vox
    shape = np.ceil((hi - lo) / vox).astype(int) + 2 * pad + 1
    nvox = float(np.prod(shape))
    log(f'{len(F)} faces, extents {mesh.extents.round(1).tolist()} mm; grid {shape.tolist()} = {nvox / 1e6:.0f}M voxels of {vox} mm')
    if nvox > a.max_voxels:
        sys.exit(f'grid too big ({nvox / 1e6:.0f}M voxels): raise --voxel-mm or use --box')

    solid, nreg = voxelise(V, F, origin, shape, vox)
    vol = solid.sum() * vox ** 3 / 1000
    log(f'voxelised: {nreg} regions, solid {vol:.1f} cm3' + ('' if a.box else f' (mesh {mesh.volume / 1000:.1f} cm3)'))

    cap = R + 3
    d = np.minimum(edt(solid, cap), np.float32(cap))
    medial = solid & (d >= ndimage.maximum_filter(d, size=3)) & (d < cap - 0.5)
    del solid
    # bulk = what is already >= target thick (opening of radius R); thin geometry lying
    # within one target of it is relief on the hull (strips, panel lips, overlays), not a
    # free-standing part. fuse.py leaves relief as modelled; so does --thicken by default
    bulk = edt(~(d > R), R + 1) <= R
    idx = np.argwhere(medial)
    del medial
    # candidates by voxel estimate (2d - 1 voxels), with a voxel of slack
    est = (2 * d[tuple(idx.T)] - 1) * vox
    del d
    idx = idx[est < T + 2 * vox]
    P = origin + idx * vox
    log(f'medial points under ~{T + 2 * vox:.2f} mm: {len(P)}')
    if not len(P):
        print('nothing thinner than the target'); json.dump(dict(input=a.stl, target_mm=T, regions=[]), open(outs[0], 'w')); return

    # exact thickness: tent fit of the signed distance across the plate / rod
    D0, C = signed_dist(V, F, P)
    u = P - C
    u /= np.linalg.norm(u, axis=1, keepdims=True) + 1e-12
    u *= np.where(D0 > 0, -1.0, 1.0)[:, None]                 # point from the near surface into the part
    Dp, _ = signed_dist(V, F, P + u * vox)
    Dm, _ = signed_dist(V, F, P - u * vox)
    off = np.clip((Dp - Dm) / 2, -vox, vox)
    thick = 2 * (D0 + np.abs(off))
    mid = P + u * off[:, None]
    keep = (thick < T) & (D0 > -vox)
    idx, mid, thick, u = idx[keep], mid[keep], thick[keep], u[keep]
    # relief = bulk right ACROSS the plate (along its normal u, within --relief-gap
    # targets of its faces; 3: overlay panels sit over the hull with a small gap): a strip lying on the hull. Bulk further ALONG the part (a ring's own
    # thicker joints, a fin's root) does not make it relief
    free = np.ones(len(mid), bool)
    for sgn in (1, -1):
        for k in np.arange(0.0, a.relief_gap * T / vox + 1, 0.5):
            q = mid + sgn * u * (thick / 2 + k * vox)[:, None]
            qi = np.rint((q - origin) / vox).astype(np.int64)
            inb = np.all((qi >= 0) & (qi < shape), axis=1)
            hit = np.zeros(len(mid), bool)
            hit[inb] = bulk[tuple(qi[inb].T)]
            free &= ~hit
    del bulk
    log(f'thin medial points (< {T} mm): {len(mid)}, free-standing {free.sum()}, relief on the hull {(~free).sum()}')

    # regions
    g = np.zeros(shape, bool); g[tuple(idx.T)] = True
    # group: medial points of one plate come out scattered (ties and slants of the
    # distance ridge), more so with fine voxels: connect points within target/4
    gr = max(2.0, R / 2)
    lab, n = ndimage.label(edt(~g, gr + 1) <= gr)
    del g
    rid = lab[tuple(idx.T)]
    del lab
    regions = []
    for r in range(1, n + 1):
        sel = rid == r
        area = sel.sum() * vox ** 2
        if area < a.min_area_mm2:
            continue
        m = mid[sel]; t = thick[sel]
        ff = float(free[sel].mean())
        regions.append(dict(id=0, kind='free-standing' if ff >= 0.5 else 'relief', free_fraction=round(ff, 2),
                            area_mm2=round(float(area), 1), min_mm=round(float(t.min()), 2),
                            median_mm=round(float(np.median(t)), 2), p10_mm=round(float(np.percentile(t, 10)), 2),
                            bbox_mm=[m.min(0).round(1).tolist(), m.max(0).round(1).tolist()],
                            centre_mm=m.mean(0).round(1).tolist(), _sel=sel))
    regions.sort(key=lambda r: (r['kind'] != 'free-standing', -r['area_mm2']))
    for i, r in enumerate(regions, 1):
        r['id'] = i
    nf = sum(r['kind'] == 'free-standing' for r in regions)
    log(f'{len(regions)} thin regions >= {a.min_area_mm2} mm2 (of {n}): {nf} free-standing, {len(regions) - nf} relief')
    for r in regions[:25]:
        print(f"  #{r['id']:3d} {r['kind']:13s} area {r['area_mm2']:8.1f} mm2  thickness min {r['min_mm']:.2f} p10 {r['p10_mm']:.2f} "
              f"median {r['median_mm']:.2f} mm  centre {r['centre_mm']}  bbox {r['bbox_mm'][0]} .. {r['bbox_mm'][1]}")

    # thickness map on the mesh: each vertex takes the thickness of the nearest thin
    # medial point if it lies on that point's plate (within its half thickness + a voxel)
    shown = np.zeros(len(mid), bool)
    for r in regions:
        shown |= r['_sel']
    vt = np.full(len(V), np.inf); vfree = np.zeros(len(V), bool)
    if shown.any():
        tree = cKDTree(mid[shown]); ts = thick[shown]; fs = free[shown]
        dist, j = tree.query(V, distance_upper_bound=T / 2 + 2 * vox)
        ok = np.isfinite(dist)
        ok[ok] &= dist[ok] <= ts[j[ok]] / 2 + 2 * vox
        vt[ok] = ts[j[ok]]; vfree[ok] = fs[j[ok]]
    col = np.tile(np.array([170, 170, 175, 255], np.uint8), (len(V), 1))
    col[(vt < T) & ~vfree] = [90, 140, 230, 255]               # relief on the hull: blue
    col[(vt < T) & vfree] = [255, 150, 0, 255]
    col[(vt < 0.6 * T) & vfree] = [230, 30, 30, 255]
    cm = trimesh.Trimesh(V, F, vertex_colors=col, process=False)
    # no normals: trimesh writes smoothed vertex normals, which smear the shading across
    # sharp edges (the flat cut face looked crumpled in Blender); viewers shade flat without them
    cm.export(f'{stem}-thin-map.glb')

    rep = dict(input=a.stl, target_mm=T, voxel_mm=vox, box=a.box, min_area_mm2=a.min_area_mm2,
               thin_area_mm2=round(float(sum(r['area_mm2'] for r in regions)), 1),
               regions=[{k: v for k, v in r.items() if k != '_sel'} for r in regions])

    if a.thicken:
        want = set(int(x) for x in a.regions.split(',')) if a.regions else \
            {r['id'] for r in regions if r['kind'] == 'free-standing' or a.include_relief}
        for bx in a.exclude_box or []:
            b = np.array(bx).reshape(3, 2)
            out_ids = {r['id'] for r in regions if np.all((np.array(r['centre_mm']) >= b[:, 0]) & (np.array(r['centre_mm']) <= b[:, 1]))}
            if out_ids & want:
                log(f'excluded by box {bx}: regions {sorted(out_ids & want)}')
            want -= out_ids
        sel = np.zeros(len(mid), bool)
        for r in regions:
            if r['id'] in want:
                sel |= r['_sel']
        if not a.include_relief:
            sel &= free                                         # the roots of a fin stay as they are
        M = mid[sel]; Mt = thick[sel]
        # robust local thickness: the median of the medial points within target/2. Single
        # points at edges and junctions measure near 0 mm; used as they are, each one
        # pulled in almost the full offset at its spot and the rails around the
        # Hyperion's dock doors came out beaded
        tree0 = cKDTree(mid)
        dn, jn = tree0.query(M, k=48, distance_upper_bound=T / 2)
        okn = np.isfinite(dn)
        tn = np.where(okn, thick[np.where(okn, jn, 0)], np.nan)
        Mt = np.nanmedian(tn, axis=1)
        log(f'thickening regions {sorted(want)}: {len(M)} medial points, local thickness median-smoothed over {T / 2:.2f} mm')
        # OFFSET, not balls: every point within reach of a thin part's middle gets the
        # field (T - t)/2 + D, D = exact signed distance to the solid (> 0 inside) and t =
        # the local thickness (inverse-distance mean of the nearest medial points). Its
        # zero level is the part's own surface moved out by the missing half-thickness:
        # smooth, keeps the shape. (Balls swept along the scattered medial points came
        # out beaded: blobs and sausages on the Hyperion's tail plates.)
        Mi = np.clip(np.rint((M - origin) / vox).astype(np.int64), 0, shape - 1)
        lo_i = np.maximum(Mi.min(0) - pad, 0); hi_i = np.minimum(Mi.max(0) + pad + 1, shape)
        sub = tuple(hi_i - lo_i)
        g = np.zeros(sub, bool); g[tuple((Mi - lo_i).T)] = True
        reach = R + 2
        near = edt(~g, reach + 1) <= reach
        del g
        q = np.argwhere(near)
        del near
        Q = origin + (q + lo_i) * vox
        tree = cKDTree(M)
        dk, jk = tree.query(Q, k=8, distance_upper_bound=reach * vox)
        ok = np.isfinite(dk)
        w = np.where(ok, 1.0 / (dk + 0.5 * vox), 0.0)
        jk = np.where(ok, jk, 0)
        t = (w * Mt[jk]).sum(1) / np.maximum(w.sum(1), 1e-12)
        has = ok.any(1)
        Q, q, t = Q[has], q[has], t[has]
        D, C = signed_dist(V, F, Q)
        # grow only the thin part's OWN faces: the nearest surface point C must lie on it
        # (within its half thickness of one of its medial points). Without this, any other
        # surface within reach (the rails beside the Hyperion's dock-door shell) grew in
        # round patches clipped by the reach spheres: beads
        dC, jC = tree.query(C)
        own = dC <= Mt[jC] / 2 + 1.5 * vox
        f = np.full(sub, -2.0, np.float32)
        f[tuple(q.T)] = np.clip((np.where(own, (T - t) / 2, 0.0) + D) / vox, -2, 2)
        f = np.pad(f, 1, constant_values=-2.0)
        vv, ff, _, _ = marching_cubes(f, level=0.0)
        vv = origin + (vv - 1 + lo_i) * vox
        add = trimesh.Trimesh(vv, ff, process=True)
        if add.volume < 0:
            add.invert()
        log(f'added shell: {len(add.faces)} faces, {add.volume / 1000:.2f} cm3 (incl. the part itself) before union')
        A = mf.Manifold(mf.Mesh(vert_properties=np.asarray(add.vertices, np.float32), tri_verts=np.asarray(add.faces, np.uint32)))
        S = mf.Manifold(mf.Mesh(vert_properties=np.asarray(V, np.float32), tri_verts=np.asarray(F, np.uint32)))
        U = (S + A).to_mesh()
        out = trimesh.Trimesh(np.asarray(U.vert_properties)[:, :3], np.asarray(U.tri_verts), process=True)
        # the union can trap specks of air where a ball nearly touches the surface: those
        # come out as inner shells (negative volume) -> drop = fill them. Tiny loose bits
        # (< 1 mm3) are dropped too; anything bigger is kept and reported
        parts = out.split(only_watertight=False)
        voids = [b for b in parts if b.volume < 0]
        specks = [b for b in parts if 0 <= b.volume < 1.0]
        kept = [b for b in parts if b.volume >= 1.0]
        if voids or specks:
            log(f'filled {len(voids)} trapped voids ({-sum(b.volume for b in voids):.4f} mm3), dropped {len(specks)} specks')
            out = trimesh.util.concatenate(kept)
        path = outs[1]
        out.export(path)
        bodies = len(out.split(only_watertight=False))
        tr = dict(file=os.path.basename(path), regions=sorted(want), filled_voids=len(voids), dropped_specks=len(specks), watertight=bool(out.is_watertight), bodies=bodies,
                  volume_cm3=round(out.volume / 1000, 3), added_cm3=round((out.volume - mesh.volume) / 1000, 3),
                  faces=len(out.faces), extents_mm=out.extents.round(2).tolist())
        json.dump(dict(input=a.stl, target_mm=T, voxel_mm=vox, **tr), open(path[:-4] + '.json', 'w'), indent=1)
        rep['thickened'] = tr
        log(f"wrote {path}: watertight={tr['watertight']} bodies={bodies} +{tr['added_cm3']} cm3")

    json.dump(rep, open(outs[0], 'w'), indent=1)
    log(f'wrote {outs[0]}, {stem}-thin-map.glb')


if __name__ == '__main__':
    main()
