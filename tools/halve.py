#!/usr/bin/env python3
"""Stage 6 (part): cut a one-piece solid in two where it prints with the least support,
each piece standing on its flat cut face, with pin holes for assembly.

usage: venv/bin/python tools/halve.py <solid.stl> [-o out_stem]
           [--axes xyz] [--at-mm P --axis z]          (force a cut instead of searching)
           [--overhang-deg 30] [--bed 270 270 256] [--margin-mm 5]
           [--min-piece 0.05] [--candidates 8] [--min-island-mm2 0.5] [--allow-cut-features]
           [--pins 2] [--pin-mm 4] [--pin-depth-mm 8] [--min-pin-depth-mm 5] [--clearance-mm 0.15]

How it chooses the cut (both pieces printed standing on the cut; on the Hyperion this
takes the nose ring off):
- For every axis and every plane position (0.25 mm steps, pieces >= --min-piece of the
  length), each piece is printed cut face down: the upper piece with +axis up, the
  lower piece with -axis up. Its support need = area of faces facing down more steeply
  than --overhang-deg from horizontal (the slicer's "threshold angle"; QIDI/Orca: 30),
  ignoring faces resting on the bed. Summed over both pieces, from per-axis prefix sums.
- The cut must not sever separate features. The exact cross-section at the plane must be
  ONE region: every extra region (island) >= --min-island-mm2 is a ring, strut, fin or
  barrel cut through. Its two stubs would stand on the bed on a tiny footprint, which
  can shift without a raft, and the glued joint would be flimsy. Cuts with the fewest
  islands win, then the least support. Inside a clean window the cut stays off its
  ends, and always on a sampled position that measured clean. --allow-cut-features ranks by support only.
- A cut is allowed only if both pieces fit the bed in that pose (height <= bed Z - margin,
  footprint <= bed XY - margin, rotated 0 or 45 deg about vertical).
- The best --candidates cuts (spread out) are then really cut (manifold3d, exact):
  a cut that leaves loose bodies (struts severed from their piece) or a section too thin
  for --pins pins is ranked below one that doesn't.
- Pin room is checked along the WHOLE hole, not just in the cut face: every section
  from the cut to depth + 1.2 mm into each piece must hold the hole with >= 1.2 mm of
  wall. If --pins don't fit, the holes are shortened (1 mm steps, down to
  --min-pin-depth-mm) before the cut is ranked as lacking pins. (The first version
  checked only the cut face; one Hyperion hole broke out of B 7.9 mm down.)

Writes, next to <out_stem>:
  -A.stl / -B.stl         the two pieces in PRINT pose (cut face on Z = 0, centred on X/Y 0)
  -A-loose1.stl ...       bodies that lost their connection to a piece (glue on)
  -pins.stl               matching pins (Ø pin-mm, 2 x hole depth - 1 mm long; depth in the JSON)
  -preview-A.stl / -B     the pieces in model pose, 10 mm apart along the cut (previews only)
  -halve.json             the cut, scores of the alternatives, per-piece checks
"""
import os, sys, json, argparse
import numpy as np
import trimesh
import manifold3d as mf
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from split import to_manifold, to_trimesh, section_raster, inscribed, pin_spots, cylinder  # noqa: E402


def up_rotation(axis, sign):
    """4x4 rotation taking direction sign*e_axis to +Z (proper rotation)."""
    v = np.zeros(3); v[axis] = sign
    if np.allclose(v, [0, 0, 1]):
        return np.eye(4)
    if np.allclose(v, [0, 0, -1]):
        return trimesh.transformations.rotation_matrix(np.pi, [1, 0, 0])
    return trimesh.geometry.align_vectors(v, [0, 0, 1])


def fits_bed(w, d, bx, by):
    """Footprint w x d inside bx x by, straight or at 45 deg."""
    if (w <= bx and d <= by) or (d <= bx and w <= by):
        return True
    s = (w + d) / np.sqrt(2)
    return s <= bx and s <= by


def scan_axis(mesh, axis, cos_thr, bed, margin, min_piece, step=0.25):
    """Support area of the two pieces for every plane position along one axis."""
    c = mesh.triangles_center[:, axis]
    n = mesh.face_normals[:, axis]
    area = mesh.area_faces
    lo, hi = mesh.bounds[0][axis], mesh.bounds[1][axis]
    L = hi - lo
    ps = np.arange(lo + min_piece * L, hi - min_piece * L, step)
    rest = 0.3                                                  # mm: faces this close to the cut rest on the bed
    # upper piece (+axis up): faces with n < -cos above p. lower piece (-axis up): n > +cos below p.
    order = np.argsort(c); cs = c[order]
    a_up = np.where(n[order] < -cos_thr, area[order], 0.0)
    a_dn = np.where(n[order] > cos_thr, area[order], 0.0)
    h_up = a_up * cs; h_dn = a_dn * cs                          # for support-height-weighted proxy
    cum = lambda x: np.concatenate([[0.0], np.cumsum(x)])
    A_up, A_dn, H_up, H_dn = cum(a_up), cum(a_dn), cum(h_up), cum(h_dn)
    i_above = np.searchsorted(cs, ps + rest)                     # faces with c > p + rest
    i_below = np.searchsorted(cs, ps - rest)                     # faces with c < p - rest
    sup_up = A_up[-1] - A_up[i_above]
    sup_dn = A_dn[i_below]
    vol_up = (H_up[-1] - H_up[i_above]) - ps * sup_up             # sum area * (c - p)
    vol_dn = ps * sup_dn - H_dn[i_below]

    # footprints: bounds of vertices on each side (suffix / prefix min-max over sorted vertices)
    V = mesh.vertices
    vo = np.argsort(V[:, axis]); vs = V[vo]
    other = [i for i in range(3) if i != axis]
    pre_min = np.minimum.accumulate(vs[:, other], axis=0); pre_max = np.maximum.accumulate(vs[:, other], axis=0)
    suf_min = np.minimum.accumulate(vs[::-1, other], axis=0)[::-1]; suf_max = np.maximum.accumulate(vs[::-1, other], axis=0)[::-1]
    j = np.clip(np.searchsorted(vs[:, axis], ps), 1, len(vs) - 1)
    ext_lo = pre_max[j - 1] - pre_min[j - 1]
    ext_hi = suf_max[j] - suf_min[j]
    bx, by, bz = bed[0] - margin, bed[1] - margin, bed[2] - margin
    ok = np.array([(p - lo) <= bz and (hi - p) <= bz and fits_bed(*e1, bx, by) and fits_bed(*e2, bx, by)
                   for p, e1, e2 in zip(ps, ext_lo, ext_hi)])
    return dict(axis=axis, ps=ps, support=sup_up + sup_dn, sup_hi=sup_up, sup_lo=sup_dn,
                vol=vol_up + vol_dn, ok=ok, lo=lo, hi=hi)


def section_islands(mesh, axis, ps, min_area, batch=200):
    """Exact cross-sections at mesh[axis] == ps: (number of extra regions >= min_area,
    their total area mm2, main region area mm2) per position."""
    n_isl = np.full(len(ps), 10 ** 6); a_isl = np.zeros(len(ps)); a_main = np.zeros(len(ps))
    nrm = np.eye(3)[axis]
    for k in range(0, len(ps), batch):
        hs = ps[k:k + batch]
        secs = mesh.section_multiplane(plane_origin=np.zeros(3), plane_normal=nrm, heights=hs)
        for i, sec in enumerate(secs):
            if sec is None:
                continue
            try:
                areas = sorted((pl.area for pl in sec.polygons_full), reverse=True)
            except Exception:
                continue
            if not areas:
                continue
            minor = [x for x in areas[1:] if x >= min_area]
            n_isl[k + i], a_isl[k + i], a_main[k + i] = len(minor), sum(minor), areas[0]
    return n_isl, a_isl, a_main


def clean_runs(flags):
    """[start, end] index ranges where flags is True."""
    runs, st = [], None
    for i, f in enumerate(list(flags) + [False]):
        if f and st is None:
            st = i
        elif not f and st is not None:
            runs.append((st, i - 1)); st = None
    return runs


def whole_baseline(mesh, cos_thr, bed, margin):
    """Support area printing the solid uncut, in each of the 6 axis-up poses."""
    out = []
    for axis in range(3):
        n = mesh.face_normals[:, axis]; c = mesh.triangles_center[:, axis]
        for sign in (1, -1):
            base = mesh.bounds[0][axis] if sign > 0 else mesh.bounds[1][axis]
            down = (sign * n < -cos_thr) & (np.abs(c - base) > 0.3)
            e = mesh.extents[[i for i in range(3) if i != axis]]
            fit = mesh.extents[axis] <= bed[2] - margin and fits_bed(*e, bed[0] - margin, bed[1] - margin)
            out.append(dict(up=('+' if sign > 0 else '-') + 'xyz'[axis], support_cm2=round(mesh.area_faces[down].sum() / 100, 1),
                            fits_bed=bool(fit)))
    return out


def cut_pieces(M, axis, p):
    nrm = np.eye(3)[axis].tolist()
    hi_part, lo_part = M.split_by_plane(nrm, float(p))           # (+side, -side)
    return lo_part, hi_part


def bodies_of(man):
    bodies = sorted(to_trimesh(man).split(only_watertight=False), key=lambda b: -abs(b.volume))
    return [b for b in bodies if abs(b.volume) >= 1.0], [b for b in bodies if abs(b.volume) < 1.0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('stl')
    ap.add_argument('-o', '--out-stem')
    ap.add_argument('--axes', default='xyz', help='axes to search for the cut plane normal')
    ap.add_argument('--axis', help='force: cut normal axis (with --at-mm)')
    ap.add_argument('--at-mm', type=float, help='force: cut at this coordinate (mm, model frame)')
    ap.add_argument('--overhang-deg', type=float, default=30.0)
    ap.add_argument('--bed', type=float, nargs=3, default=[270, 270, 256])
    ap.add_argument('--margin-mm', type=float, default=5.0)
    ap.add_argument('--min-piece', type=float, default=0.05, help='smallest piece, fraction of the length along the cut axis')
    ap.add_argument('--candidates', type=int, default=8)
    ap.add_argument('--min-island-mm2', type=float, default=0.5, help='smaller section regions are slivers, not features')
    ap.add_argument('--allow-cut-features', action='store_true', help='rank by support only (may cut rings, struts, fins)')
    ap.add_argument('--pins', type=int, default=2)
    ap.add_argument('--pin-mm', type=float, default=4.0)
    ap.add_argument('--pin-depth-mm', type=float, default=8.0)
    ap.add_argument('--min-pin-depth-mm', type=float, default=5.0,
                    help='shorten the holes down to this before a cut is ranked as lacking pins')
    ap.add_argument('--clearance-mm', type=float, default=0.15)
    a = ap.parse_args()

    mesh = trimesh.load(a.stl)
    stem = a.out_stem or a.stl[:-4] + '-halved'
    if os.path.exists(f'{stem}-halve.json') or os.path.exists(f'{stem}-A.stl'):
        sys.exit(f'{stem}-* exists: outputs are never overwritten, pass a new -o (e.g. {os.path.basename(stem)}-v2)')
    cos_thr = np.cos(np.radians(a.overhang_deg))
    r_hole = a.pin_mm / 2 + a.clearance_mm
    need_r = r_hole + 1.2
    print(f'{a.stl}: extents {mesh.extents.round(1).tolist()} mm, {len(mesh.faces)} faces')

    baseline = whole_baseline(mesh, cos_thr, a.bed, a.margin_mm)
    best_whole = min((b for b in baseline if b['fits_bed']), key=lambda b: b['support_cm2'], default=None)
    print('uncut:', ', '.join(f"{b['up']} up {b['support_cm2']} cm2{'' if b['fits_bed'] else ' (does not fit)'}" for b in baseline))

    # ---- candidate planes
    if a.at_mm is not None:
        if not a.axis:
            sys.exit('--at-mm needs --axis')
        cands = [('xyz'.index(a.axis), a.at_mm)]
        scans = {}
    if a.at_mm is None:
        scans = {ax: scan_axis(mesh, ax, cos_thr, a.bed, a.margin_mm, a.min_piece) for ax in ['xyz'.index(c) for c in a.axes]}
        pool = []
        for ax, s in scans.items():
            ok = np.flatnonzero(s['ok'])
            s['islands'] = np.full(len(s['ps']), 10 ** 6); s['island_area'] = np.zeros(len(s['ps']))
            if len(ok) and not a.allow_cut_features:
                n_isl, a_isl, _ = section_islands(mesh, ax, s['ps'][ok], a.min_island_mm2)
                s['islands'][ok], s['island_area'][ok] = n_isl, a_isl
            elif len(ok):                                        # support only: every position is a candidate
                s['islands'][ok] = 0
                pool += [((0, s['support'][i]), ax, s['ps'][i], None) for i in ok]
                continue
            # clean windows: one candidate each (least support, off the window's ends)
            for i0, i1 in clean_runs(s['ok'] & (s['islands'] == 0)):
                # stay on a measured clean sample: between samples a feature that only just
                # touches the hull can show as an island (Hyperion keel block at z = -63.25)
                idx = np.arange(i0 + 1, i1) if i1 - i0 >= 2 else np.arange(i0, i1 + 1)
                i = idx[np.argmin(s['support'][idx])]
                pool.append(((0, s['support'][i]), ax, s['ps'][i], (s['ps'][i0], s['ps'][i1])))
            for i in ok:                                         # fallbacks: fewest cut features
                if s['islands'][i] > 0:
                    pool.append(((s['islands'][i], s['support'][i]), ax, s['ps'][i], None))
            print(f"axis {'xyz'[ax]}: {len(ok)} positions fit the bed, "
                  f"{int((s['islands'][ok] == 0).sum())} cut no separate feature "
                  f"({len(clean_runs(s['ok'] & (s['islands'] == 0)))} windows)")
        if not pool:
            sys.exit('no single cut makes both pieces fit the bed: use split.py (more parts)')
        pool.sort(key=lambda x: x[0])
        cands, windows = [], {}
        for key, ax, p, win in pool:                             # spread: >= 3% of the axis length apart
            L = scans[ax]['hi'] - scans[ax]['lo']
            if all(cax != ax or abs(cp - p) > 0.03 * L for cax, cp in cands):
                cands.append((ax, p)); windows[(ax, p)] = win
            if len(cands) >= a.candidates:
                break

    else:
        windows = {}
    # ---- really cut the candidates: loose bodies, cut features, pin room
    M = to_manifold(mesh)
    results = []
    for ax, p in cands:
        lo_m, hi_m = cut_pieces(M, ax, p)
        lo_b, lo_d = bodies_of(lo_m); hi_b, hi_d = bodies_of(hi_m)
        sec = section_raster(mesh, ax, p)
        if sec is None:
            continue
        mask, mlo, other = sec
        lab, nlab = ndimage.label(mask)                          # pins only in the main region
        if nlab > 1:
            mask = lab == 1 + int(np.argmax(np.bincount(lab.ravel())[1:]))
        n_isl, a_isl, a_main = section_islands(mesh, ax, np.array([p]), a.min_island_mm2)
        # a pin hole runs pin-depth into BOTH pieces: it needs room all along its length, not
        # just in the cut face (the Hyperion's second hole broke out 7.9 mm down into B)
        # If they don't all fit, try shorter holes (down to --min-pin-depth-mm) before
        # giving the cut up
        reach = a.pin_depth_mm + 1.2
        secs = {}
        for q in np.arange(-reach, reach + 0.01, 0.5):
            if abs(q) >= 0.25:
                sq = section_raster(mesh, ax, p + q)
                secs[q] = sq[0] if sq is not None and sq[0].shape == mask.shape else np.zeros_like(mask)
        best = None
        for depth in np.arange(a.pin_depth_mm, a.min_pin_depth_mm - 0.01, -1.0):
            mk = mask.copy()
            for q, sq in secs.items():
                if abs(q) <= depth + 1.2:
                    mk &= sq
            sp, rm = pin_spots(mk, mlo, a.pins, need_r)
            if best is None or len(sp) > len(best[0]):
                best = (sp, rm, float(depth))
            if len(sp) >= a.pins:
                break
        spots, rmax, pdepth = best
        # support of the real pieces (after the cut) in print pose
        def sup(t, sign):
            n = t.face_normals[:, ax] * sign
            c = t.triangles_center[:, ax]
            down = (n < -cos_thr) & (np.abs(c - p) > 0.3)
            return float(t.area_faces[down].sum())
        s_lo = sum(sup(b, -1) for b in lo_b[:1]); s_hi = sum(sup(b, 1) for b in hi_b[:1])
        loose = len(lo_b) - 1 + len(hi_b) - 1
        r = dict(axis='xyz'[ax], at_mm=round(float(p), 2),
                 at_fraction=round(float((p - mesh.bounds[0][ax]) / mesh.extents[ax]), 3),
                 support_cm2=round((s_lo + s_hi) / 100, 1), support_lo_cm2=round(s_lo / 100, 1), support_hi_cm2=round(s_hi / 100, 1),
                 loose_bodies=loose, cut_features=int(n_isl[0]), cut_feature_area_mm2=round(float(a_isl[0]), 1),
                 clean_window_mm=[round(float(w), 2) for w in windows[(ax, p)]] if windows.get((ax, p)) else None,
                 section_cm2=round(float(a_main[0]) / 100, 2),
                 pins_fit=len(spots), max_pin_radius_mm=round(rmax, 2), pin_depth_mm=pdepth)
        results.append((r, ax, p, lo_b, hi_b, spots, mlo, other, len(lo_d) + len(hi_d)))
        print(f"  cut {r['axis']}={r['at_mm']:8.2f} ({r['at_fraction']:.2f}): support {r['support_cm2']:7.1f} cm2 "
              f"(lo {r['support_lo_cm2']}, hi {r['support_hi_cm2']}), loose {loose}, cut features {r['cut_features']}, section {r['section_cm2']} cm2, "
              f"pins {len(spots)}/{a.pins} ({pdepth:g} mm deep)")
    if not results:
        sys.exit('no usable cut')
    rank = lambda x: (x[0]['loose_bodies'] > 0, 0 if a.allow_cut_features else x[0]['cut_features'], x[0]['pins_fit'] < min(a.pins, 1), x[0]['pins_fit'] < a.pins, x[0]['support_cm2'])
    results.sort(key=rank)
    r, ax, p, lo_b, hi_b, spots, mlo, other, ndebris = results[0]
    if r['cut_features']:
        print(f"warning: no clean cut found; this one cuts {r['cut_features']} separate feature(s) "
              f"({r['cut_feature_area_mm2']} mm2): weak joints, small footprints (consider a raft or split.py)")
    print(f"chosen: cut {r['axis']} = {r['at_mm']} mm ({r['at_fraction']:.0%} along), support {r['support_cm2']} cm2"
          + (f" vs {best_whole['support_cm2']} cm2 uncut ({best_whole['up']} up)" if best_whole else ' (uncut does not fit the bed)'))

    # ---- pin holes (blind, both faces), then print pose
    joints = []
    for q in spots:
        c3 = np.zeros(3); c3[ax] = p; c3[other[0]], c3[other[1]] = q
        joints.append(c3)
    if len(spots) < a.pins:
        print(f'warning: only {len(spots)} pin(s) fit (max hole-centre clearance {r["max_pin_radius_mm"]} mm, need {need_r:.2f})')
    H = None
    if joints:
        holes = [cylinder(ax, j, r_hole, r['pin_depth_mm']) for j in joints]
        H = mf.Manifold.batch_boolean(holes, mf.OpType.Add) if hasattr(mf.Manifold, 'batch_boolean') else sum(holes[1:], holes[0])

    pieces = []      # (tag, trimesh, sign)
    for tag, bl, sign in (('A', lo_b, -1), ('B', hi_b, 1)):
        for j, b in enumerate(bl):
            t = to_trimesh(to_manifold(b) - H) if (H is not None and j == 0) else b
            pieces.append((tag if j == 0 else f'{tag}-loose{j}', t, sign))

    out = []
    assembled = []
    for tag, t, sign in pieces:
        assembled.append((tag, t.copy().apply_translation(np.eye(3)[ax] * sign * 5.0)))
        R = up_rotation(ax, sign)
        tp = t.copy(); tp.apply_transform(R)
        if '-loose' not in tag:                      # cut face exactly on the bed
            ctr = R[:3, :3] @ (np.eye(3)[ax] * p)
            tp.apply_translation([0, 0, -ctr[2]])
        else:
            tp.apply_translation([0, 0, -tp.bounds[0][2]])
        cxy = tp.bounds.mean(axis=0); tp.apply_translation([-cxy[0], -cxy[1], 0])
        path = f'{stem}-{tag}.stl'
        tp.export(path)
        nb = len(tp.split(only_watertight=False))
        out.append(dict(piece=tag, file=os.path.basename(path), print_extents_mm=tp.extents.round(1).tolist(),
                        up=('+' if sign > 0 else '-') + 'xyz'[ax], watertight=bool(tp.is_watertight), bodies=nb,
                        volume_cm3=round(tp.volume / 1000, 3), min_z_mm=round(float(tp.bounds[0][2]), 3)))
        print(f"{tag:10s} print {out[-1]['print_extents_mm']} watertight={out[-1]['watertight']} bodies={nb} {out[-1]['volume_cm3']} cm3")
    for tag in ('A', 'B'):
        trimesh.util.concatenate([t for g, t in assembled if g.split('-')[0] == tag]).export(f'{stem}-preview-{tag}.stl')

    pin_len = 2 * r['pin_depth_mm'] - 1.0
    if joints:
        pin = trimesh.creation.cylinder(radius=a.pin_mm / 2, height=pin_len, sections=48)
        trimesh.util.concatenate([pin.copy().apply_translation([i * (a.pin_mm + 3), 0, pin_len / 2])
                                  for i in range(len(joints))]).export(f'{stem}-pins.stl')

    report = dict(input=a.stl, cut=r, overhang_deg=a.overhang_deg, bed_mm=a.bed, margin_mm=a.margin_mm,
                  uncut=baseline, pieces=out, dropped_debris=ndebris,
                  pins=dict(count=len(joints), diameter_mm=a.pin_mm, hole_diameter_mm=round(2 * r_hole, 2),
                            depth_each_side_mm=r['pin_depth_mm'], min_wall_mm=1.2, length_mm=pin_len,
                            at_mm=[np.round(j, 2).tolist() for j in joints]),
                  alternatives=[x[0] for x in results[1:]],
                  scan={('xyz'[k]): dict(best_support_cm2=round(float(s['support'][s['ok']].min()) / 100, 1) if s['ok'].any() else None,
                                         positions_fitting=int(s['ok'].sum()))
                        for k, s in scans.items()})
    json.dump(report, open(f'{stem}-halve.json', 'w'), indent=1)
    print(f'{len(joints)} pins -> {stem}-pins.stl; report {stem}-halve.json')


if __name__ == '__main__':
    main()
