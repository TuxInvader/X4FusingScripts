#!/usr/bin/env python3
"""Stage 4+5: assembled GLB -> one watertight, printable solid at print scale (STL, mm).

usage: venv/bin/python tools/fuse.py out/<ship>/<ship>-assembly-vN.glb
           [--scale 2000 | --length-mm 270] [--voxel-mm 0.15] [--min-thick-mm 0.5]
           [--faces 2000000] [-o out.stl]

How it works (README.md, section 4):
 1. inside/outside = generalised winding number |w| > 0.5 of the whole triangle soup
    (robust to overlaps, small holes, inverted parts). Evaluated exactly on fine voxels
    near the surface; elsewhere trilinear from a 4x coarser grid.
 2. 'sheets' = triangles with outside on both sides (single-layer panels, fins) that
    the winding number cannot see; they are rasterised and grown into slabs.
 3. thin solids = what a morphological opening with radius min_thick/2 removes;
    grown by min_thick/2 so every wall reaches min_thick.
 4. union of 1-3 as one scalar field -> keep the largest connected piece -> marching
    cubes -> decimate -> STL in millimetres + JSON report.
"""
import os, sys, json, time, argparse, glob, re
import numpy as np
import trimesh, igl
from scipy import ndimage
from skimage.measure import marching_cubes
import fast_simplification

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x4assets as xa

T0 = time.time()
def log(*a):
    print(f'[{time.time() - T0:6.1f}s]', *a, flush=True)


def fwn(V, F, Q, chunk=4_000_000):
    out = np.empty(len(Q), np.float32)
    for i in range(0, len(Q), chunk):
        out[i:i + chunk] = igl.fast_winding_number(V, F, np.ascontiguousarray(Q[i:i + chunk], dtype=np.float64))
    return out


def surface_samples(V, F, step):
    """Points on every triangle, spacing <= step (barycentric grid per triangle)."""
    tri = V[F]
    edge = np.max(np.linalg.norm(tri - np.roll(tri, 1, axis=1), axis=2), axis=1)
    n = np.maximum(1, np.ceil(edge / step)).astype(int)
    pts = [tri.mean(axis=1)]
    for k in np.unique(n):
        sel = tri[n == k]
        if k == 1:
            pts.append(sel.reshape(-1, 3)); continue
        i, j = np.meshgrid(np.arange(k + 1), np.arange(k + 1), indexing='ij')
        m = (i + j) <= k
        b = np.stack([i[m], j[m], k - i[m] - j[m]], 1) / k          # (nb, 3) barycentric
        for s in range(0, len(sel), max(1, 2_000_000 // len(b))):
            pts.append(np.einsum('bk,tkd->tbd', b, sel[s:s + 2_000_000 // len(b) + 1]).reshape(-1, 3))
    return np.concatenate(pts)


def mark_surface(shape, origin, vox, V, F, step, chunk=200_000):
    """Voxels touched by the triangles (sampled at <= step), built chunk by chunk so
    memory stays bounded; triangles outside the grid are skipped."""
    g = np.zeros(shape, bool)
    hi = origin + (np.array(shape) - 1) * vox
    tri = V[F]
    ok = np.all(tri.max(axis=1) >= origin, axis=1) & np.all(tri.min(axis=1) <= hi, axis=1)
    sel = np.nonzero(ok)[0]
    n = 0
    for i in range(0, len(sel), chunk):
        P = surface_samples(V, F[sel[i:i + chunk]], step)
        n += len(P)
        ijk = np.floor((P - origin) / vox).astype(np.int64)
        inb = np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)
        g[tuple(ijk[inb].T)] = True
    return g, n


def mark(shape, origin, vox, P):
    g = np.zeros(shape, bool)
    ijk = np.floor((P - origin) / vox).astype(np.int64)
    ok = np.all((ijk >= 0) & (ijk < np.array(shape)), axis=1)
    g[tuple(ijk[ok].T)] = True
    return g


def edt(mask, cap, chunk=96):
    """Euclidean distance (voxels) to the nearest False voxel, float32, exact up to
    `cap`, computed in slabs along the last axis to bound memory."""
    out = np.empty(mask.shape, np.float32)
    ov = int(np.ceil(cap)) + 2
    n = mask.shape[2]
    for z0 in range(0, n, chunk):
        a, b = max(0, z0 - ov), min(n, z0 + chunk + ov)
        d = ndimage.distance_transform_edt(mask[:, :, a:b])
        out[:, :, z0:min(n, z0 + chunk)] = d[:, :, z0 - a:z0 - a + min(chunk, n - z0)]
    return out


def next_rev(d, stem, ext):
    revs = [int(m.group(1)) for f in glob.glob(os.path.join(d, stem + '-v*' + ext))
            if (m := re.search(r'-v(\d+)', os.path.basename(f)[len(stem):]))]
    return os.path.join(d, f'{stem}-v{max(revs, default=0) + 1}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('glb')
    ap.add_argument('--scale', type=float, default=2000, help='1:N (game units are metres)')
    ap.add_argument('--length-mm', type=float, help='overrides --scale: longest side in mm')
    ap.add_argument('--voxel-mm', type=float, default=0.15)
    ap.add_argument('--min-thick-mm', type=float, default=0.5)
    ap.add_argument('--faces', type=int, default=2_000_000, help='decimate to this many triangles (0 = off)')
    ap.add_argument('--coarse', type=int, default=4)
    ap.add_argument('--clip-mm', type=float, nargs=2, metavar=('LO', 'HI'),
                    help='only build the slab LO..HI mm along the long axis (+ a margin), for parts too '
                         'big to fuse at once; cut it exactly afterwards (split.py --pieces)')
    ap.add_argument('-o', '--out')
    a = ap.parse_args()

    sc = trimesh.load(a.glb)
    m = sc.to_geometry() if hasattr(sc, 'to_geometry') else sc
    V = np.ascontiguousarray(m.vertices, np.float64); F = np.ascontiguousarray(m.faces, np.int64)
    ext = m.bounds[1] - m.bounds[0]
    mm_per_m = a.length_mm / ext.max() if a.length_mm else 1000.0 / a.scale
    vox = a.voxel_mm / mm_per_m                       # voxel edge in model metres
    h = a.min_thick_mm / 2 / mm_per_m                 # half min thickness, metres
    hv = h / vox                                      # ... in voxels
    log(f'{len(F)} tris, extent {ext.round(1)} m -> {(ext * mm_per_m).round(1)} mm (1:{1000 / mm_per_m:.0f}); '
        f'voxel {vox:.3f} m, min wall {a.min_thick_mm} mm = {2 * hv:.1f} voxels')

    pad = int(np.ceil(hv)) + 4
    c = a.coarse
    lo_b, hi_b = m.bounds[0].copy(), m.bounds[1].copy()
    ax = int(np.argmax(ext))
    if a.clip_mm:
        margin = (pad + 8) * vox
        lo_b[ax] = max(lo_b[ax], m.bounds[0][ax] + a.clip_mm[0] / mm_per_m - margin)
        hi_b[ax] = min(hi_b[ax], m.bounds[0][ax] + a.clip_mm[1] / mm_per_m + margin)
    shape = (np.ceil((hi_b - lo_b) / vox).astype(int) + 2 * pad + c - 1) // c * c + 1
    origin = lo_b - pad * vox
    log(f'grid {shape.tolist()} = {np.prod(shape) / 1e6:.0f}M voxels')

    # Field W, in voxel units, > 0 inside: a signed distance. The winding number
    # gives the sign (inside/outside), the exact distance to the triangles the
    # magnitude. (|w| - 0.5 alone is a step function: marching cubes would snap
    # every surface to half-voxel positions -> terraces.) Clamped to +-B away
    # from surfaces.
    B = 3.0

    # 1. sign: coarse winding number everywhere, exact near surfaces
    cs = (shape - 1) // c + 1
    axes = [origin[i] + np.arange(cs[i]) * vox * c for i in range(3)]
    Q = np.stack(np.meshgrid(*axes, indexing='ij'), -1).reshape(-1, 3)
    wc = np.abs(fwn(V, F, Q)).reshape(cs)
    log(f'coarse winding number: {Q.shape[0] / 1e6:.1f}M points')
    W = ndimage.zoom(wc, c, order=1, grid_mode=False)[:shape[0], :shape[1], :shape[2]].astype(np.float32)
    W = np.pad(W, [(0, shape[i] - W.shape[i]) for i in range(3)], mode='edge')
    W = np.where(W > 0.5, np.float32(B), np.float32(-B))
    inside_c = wc > 0.5                                # coarse cells straddling 0.5: evaluate finely
    mixed_c = ndimage.binary_dilation(inside_c) & ~ndimage.binary_erosion(inside_c)
    del wc, Q

    surf, nsamp = mark_surface(shape, origin, vox, V, F, vox * 0.5)
    log(f'{nsamp / 1e6:.1f}M surface samples')
    band = ndimage.binary_dilation(surf, iterations=int(B))
    del surf
    mixed = np.repeat(np.repeat(np.repeat(mixed_c, c, 0), c, 1), c, 2)[:shape[0], :shape[1], :shape[2]]
    band |= np.pad(mixed, [(0, shape[i] - mixed.shape[i]) for i in range(3)])
    del mixed, mixed_c
    idx = np.nonzero(band)
    del band
    log(f'exact winding number + distance on {len(idx[0]) / 1e6:.1f}M voxels')
    for i in range(0, len(idx[0]), 4_000_000):
        sub = tuple(x[i:i + 4_000_000] for x in idx)
        Qs = origin + np.stack(sub, 1) * vox
        w = np.abs(fwn(V, F, Qs))
        d = np.minimum(np.sqrt(igl.point_mesh_squared_distance(Qs, V, F)[0]) / vox, B)
        W[sub] = np.where(w > 0.5, d, -d)
    del idx
    solid = W > 0

    # 2./3. what gets grown to the minimum wall. Only FREE-STANDING thin geometry:
    # growing everything that is thin (v4: 326k of 447k triangles at 1:2100) puts
    # beaded lips on every panel edge and pushes overlays out through the hull.
    #  - bulk = the solid after an opening of radius hv (the part that is already
    #    thick enough); dist_bulk = distance to it, in voxels
    #  - thin solids: grown only where they stand off the bulk by more than 2 walls
    #    (antennas, rails, barrels, lattice). Relief on the hull is left as modelled.
    #  - sheets (outside on both sides): skipped when they lie on/just under the bulk
    #    surface (within 2 walls AND roughly parallel to it: overlays, inner plating);
    #    grown otherwise, roots included (fins stay attached)
    n = m.face_normals; cen = V[F].mean(axis=1)
    eps = vox * 0.25
    wp = np.abs(fwn(V, F, cen + n * eps)); wm = np.abs(fwn(V, F, cen - n * eps))
    sheet = (wp < 0.5) & (wm < 0.5)
    ijk = np.clip(np.floor((cen - origin) / vox + 0.5).astype(np.int64), 0, np.array(shape) - 1)
    grow = np.zeros(len(F), bool)
    if hv >= 0.5:
        er = edt(solid, hv) > hv
        bulk = edt(~er, hv) <= hv
        del er
        thin = ndimage.binary_dilation(solid & ~bulk)
        cap = 2 * hv + 2
        dist_bulk = edt(~bulk, cap)
        del bulk
        db = dist_bulk[tuple(ijk.T)]
        thin_t = thin[tuple(ijk.T)]
        del thin
        # outward normal of the (unthickened) solid at each centroid, from the field
        gc = (cen - origin) / vox
        g = np.zeros_like(cen)
        for k in range(3):
            dp = gc.copy(); dp[:, k] += 1; dm = gc.copy(); dm[:, k] -= 1
            g[:, k] = (ndimage.map_coordinates(W, dp.T, order=1, mode='nearest')
                       - ndimage.map_coordinates(W, dm.T, order=1, mode='nearest'))
        g /= np.linalg.norm(g, axis=1, keepdims=True) + 1e-9
        parallel = np.abs(np.einsum('ij,ij->i', n, g)) > 0.7
        near = db < 2 * hv
        grow |= thin_t & ~near
        overlay = sheet & near & parallel
        grow |= sheet & ~overlay
        del dist_bulk
        log(f'sheet triangles: {sheet.sum()} (lying on the hull, not grown: {overlay.sum()}); '
            f'thin-solid triangles: {thin_t.sum()} (free-standing, grown: {(thin_t & ~near).sum()})')
    else:
        grow |= sheet
    del solid

    # grow those triangles to the minimum wall: W = max(W, hv - exact distance)
    log(f'triangles grown to the minimum wall: {grow.sum()}')
    if grow.any():
        Fg = np.ascontiguousarray(F[grow])
        near = ndimage.binary_dilation(mark_surface(shape, origin, vox, V, Fg, vox * 0.5)[0],
                                       iterations=int(np.ceil(hv)) + 1)
        idx = np.nonzero(near)
        del near
        for i in range(0, len(idx[0]), 4_000_000):
            sub = tuple(x[i:i + 4_000_000] for x in idx)
            Qs = origin + np.stack(sub, 1) * vox
            d = np.sqrt(igl.point_mesh_squared_distance(Qs, V, Fg)[0]) / vox
            W[sub] = np.maximum(W[sub], np.clip(hv - d, -B, B))
        del idx

    # 4. keep the largest connected piece
    lab, nlab = ndimage.label(W > 0)
    sizes = np.bincount(lab.ravel())[1:]
    keep = {int(np.argmax(sizes)) + 1}
    if a.clip_mm:   # a piece touching a slab end may join the ship beyond it: keep it
        sl = [slice(None)] * 3
        for end in (0, -1):
            sl[ax] = end
            keep |= set(np.unique(lab[tuple(sl)]).tolist()) - {0}
    dropped = sorted((int(s) for i, s in enumerate(sizes, 1) if i not in keep), reverse=True)
    W[~np.isin(lab, list(keep)) & (lab != 0)] = -B
    del lab
    # sealed cavities (empty space not connected to the outside) become solid:
    # they would otherwise be separate inner shells (trapped resin / extra walls)
    lab, _ = ndimage.label(W <= 0)
    outside = lab == lab[0, 0, 0]
    del lab
    cav = (W <= 0) & ~outside
    log(f'filled sealed cavities: {cav.sum() / 1e6:.2f}M voxels')
    W[cav] = B
    del cav, outside
    log(f'{nlab} pieces; kept largest ({sizes.max() / 1e6:.2f}M voxels), dropped {len(dropped)} '
        f'(largest dropped {dropped[0] if dropped else 0} voxels)')

    # close the field at the grid boundary (a clipped slab is solid at its ends):
    # otherwise marching cubes leaves the ends open
    for axis_ in range(3):
        sl = [slice(None)] * 3
        for end in (0, -1):
            sl[axis_] = end
            W[tuple(sl)] = -B
    verts, faces, _, _ = marching_cubes(W, level=0.0, allow_degenerate=False)
    del W
    verts = (origin + verts * vox) * mm_per_m
    log(f'marching cubes: {len(faces) / 1e6:.2f}M tris')
    _mc = trimesh.Trimesh(verts, faces, process=True)
    _b = _mc.split(only_watertight=False)
    log(f'  before decimation: watertight={_mc.is_watertight} bodies={len(_b)} '
        f'(faces: {sorted((len(x.faces) for x in _b), reverse=True)[:8]}, open bodies: {sum(not x.is_watertight for x in _b)})')
    del _mc, _b
    if a.faces and len(faces) > a.faces:
        verts, faces = fast_simplification.simplify(verts.astype(np.float32), faces.astype(np.int64),
                                                    target_reduction=1 - a.faces / len(faces))
        log(f'decimated to {len(faces) / 1e6:.2f}M tris')
    out = trimesh.Trimesh(verts, faces, process=True)
    # decimation leaves a few zero-area 2-triangle slivers and non-manifold edges:
    # keep the main body, then let MeshFix make it manifold again
    # Each body is repaired on its own: MeshFix keeps only the largest component it
    # is given, which would silently delete legitimate pieces (in a slab, a part that
    # joins the hull only in the next slab). Bodies under 50 faces are slivers.
    import pymeshfix
    bodies = [b for b in out.split(only_watertight=False) if len(b.faces) > 50]
    fixed = []
    for b in bodies:
        if not b.is_watertight:
            mfx = pymeshfix.MeshFix(np.asarray(b.vertices, np.float64), np.asarray(b.faces, np.int32))
            mfx.repair()
            b = trimesh.Trimesh(mfx.points, mfx.faces, process=True)
        fixed.append(b)
    if not a.clip_mm:   # a whole ship must be one piece: report what else there was
        extra = sorted((len(b.faces) for b in fixed), reverse=True)[1:]
        if extra:
            log(f'WARNING: {len(extra)} extra bodies after meshing (faces: {extra[:10]}); keeping the largest')
        fixed = [max(fixed, key=lambda b: len(b.faces))]
    out = trimesh.util.concatenate(fixed)
    log(f'after clean-up: {len(fixed)} bodies, watertight={out.is_watertight}, {len(out.faces)} tris')
    if out.volume < 0:
        out.invert()

    edges = np.sort(out.edges, axis=1)
    _, cnt = np.unique(edges, axis=0, return_counts=True)
    rep = dict(input=a.glb, clip_mm=a.clip_mm, scale=f'1:{1000 / mm_per_m:.0f}', mm_per_m=mm_per_m, voxel_mm=a.voxel_mm,
               min_thick_mm=a.min_thick_mm, extents_mm=out.extents.round(2).tolist(), faces=len(out.faces),
               watertight=bool(out.is_watertight), winding_consistent=bool(out.is_winding_consistent),
               open_edges=int((cnt == 1).sum()), nonmanifold_edges=int((cnt > 2).sum()),
               bodies=len(out.split(only_watertight=False)), volume_cm3=round(out.volume / 1000, 2),
               sheet_triangles=int(sheet.sum()), dropped_pieces_voxels=dropped[:20], seconds=round(time.time() - T0))
    stem = os.path.basename(a.glb).replace('-assembly', '-solid')
    stem = re.sub(r'-v\d+\.glb$', '', stem)
    path = a.out or next_rev(os.path.dirname(os.path.abspath(a.glb)), stem, '.stl') + f'-1to{1000 / mm_per_m:.0f}.stl'
    out.export(path)
    json.dump(rep, open(path[:-4] + '.json', 'w'), indent=1)
    log('wrote', path)
    print(json.dumps(rep, indent=1))


if __name__ == '__main__':
    main()
