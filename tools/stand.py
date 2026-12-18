#!/usr/bin/env python3
"""Stage 6 (part): a display-stand socket in a solid's belly + the matching stand.

usage: venv/bin/python tools/stand.py <solid.stl> [--tilt-deg 15] [--hex-mm 6] [--depth-mm 10]
           [--clearance-mm 0.2] [--rod-mm 10] [--height-mm 60] [--min-gap-mm 15]
           [--base-mm 90] [--base-thick-mm 5] [--window 0.15]

- Up is +Y (the model's up; DAE/GLB/STL here are all Y-up). The belly is the -Y side.
- The socket is a hexagonal blind hole (stops the ship turning on the peg) going into
  the belly at X = centre of mass X. --tilt-deg pitches the ship nose-up on a straight,
  upright stand: the socket axis is the world vertical seen from the ship,
  (0, cos t, sin t), i.e. the hole leans forward as it goes up. The spot (within
  +-window*length of the centre of mass) is where the rod axis passes closest under
  the centre of mass (balance) with enough material along the slanted hole (all of
  its outline plus a wall stays inside solid for the whole depth) and a flat belly.
- The rod is lengthened if needed so the lowest point of the (tilted) ship stays
  --min-gap-mm above the base.
- The stand: round base, a rod with a cone fillet at its foot, a hex peg on top
  (across-flats = hex - 2*clearance, slightly shorter than the socket).
Writes <solid>-socket.stl (the ship with the hole), <solid>-stand.stl, <solid>-stand-placed.stl
(the stand in the ship's frame, for previews only) and a JSON report.
"""
import sys, json, argparse
import numpy as np
import trimesh
import manifold3d as mf


def to_manifold(t):
    return mf.Manifold(mf.Mesh(vert_properties=np.asarray(t.vertices, np.float32),
                               tri_verts=np.asarray(t.faces, np.uint32)))


def to_trimesh(m):
    g = m.to_mesh()
    return trimesh.Trimesh(np.asarray(g.vert_properties)[:, :3], np.asarray(g.tri_verts), process=True)


def hex_prism(across_flats, height, rot_deg=30.0):
    """Hexagonal prism along +Z from z=0, flats facing +-X (after rot)."""
    r = across_flats / np.sqrt(3)                      # circumradius
    return mf.Manifold.cylinder(height, r, r, 6).rotate([0, 0, rot_deg])


def along(m, tilt):
    """Prisms are built along +Z from the origin; turn +Z onto the socket axis
    d = (0, cos t, sin t) (t = 0: straight up, +Y)."""
    return m.rotate([tilt - 90.0, 0, 0])


def axis_of(tilt):
    t = np.radians(tilt)
    return np.array([0.0, np.cos(t), np.sin(t)])


def column(mesh, origin, d, depth, wall, hexr):
    """Check a socket whose axis is origin + s*d: rays along d through the hole centre
    and a ring at hexr + wall. Returns (s_mouth, min_material_mm, unevenness) or None."""
    u = np.array([1.0, 0.0, 0.0]); v = np.cross(d, u)
    ring = [(0.0, 0.0)] + [((hexr + wall) * np.cos(t), (hexr + wall) * np.sin(t))
                           for t in np.linspace(0, 2 * np.pi, 12, endpoint=False)]
    origins = np.array([origin + a_ * u + b_ * v for a_, b_ in ring])
    locs, ri, _ = mesh.ray.intersects_location(origins, np.tile(d, (len(origins), 1)), multiple_hits=True)
    entry, exit_ = [], []
    for k in range(len(origins)):
        ss = np.sort((locs[ri == k] - origins[k]) @ d)
        if len(ss) < 2:
            return None
        entry.append(ss[0]); exit_.append(ss[1])            # first solid span along the axis
    entry, exit_ = np.array(entry), np.array(exit_)
    mouth = entry.max()                                     # every ray is inside from here
    mat = exit_ - mouth
    if mat.min() < depth + wall or entry.max() - entry.min() > depth * 0.5:
        return None
    return float(mouth), float(mat.min()), float(entry.max() - entry.min())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stl')
    ap.add_argument('--tilt-deg', type=float, default=0.0, help='nose-up pitch on the stand')
    ap.add_argument('--hex-mm', type=float, default=6.0, help='socket across-flats')
    ap.add_argument('--depth-mm', type=float, default=10.0)
    ap.add_argument('--clearance-mm', type=float, default=0.2)
    ap.add_argument('--wall-mm', type=float, default=1.5)
    ap.add_argument('--rod-mm', type=float, default=10.0)
    ap.add_argument('--height-mm', type=float, default=60.0, help='minimum: base top to the socket mouth')
    ap.add_argument('--min-gap-mm', type=float, default=15.0, help='lowest point of the ship above the base top')
    ap.add_argument('--base-mm', type=float, default=90.0)
    ap.add_argument('--base-thick-mm', type=float, default=5.0)
    ap.add_argument('--window', type=float, default=0.15)
    a = ap.parse_args()

    mesh = trimesh.load(a.stl)
    com = mesh.center_mass
    L = mesh.extents[2]
    d = axis_of(a.tilt_deg)
    hexr = a.hex_mm / np.sqrt(3)
    x = float(com[0])
    # rays start below the whole ship, on the line through (x, y0, z) along d
    y0 = mesh.bounds[0][1] - 5
    best = None
    for z in np.linspace(com[2] - a.window * L, com[2] + a.window * L, 61):
        o = np.array([x, y0, z]) - d * (L * abs(np.sin(np.radians(a.tilt_deg))) + 5)
        r = column(mesh, o, d, a.depth_mm, a.wall_mm, hexr)
        if r is None:
            continue
        mouth, mat, spread = r
        P = o + mouth * d
        off = np.linalg.norm(np.cross(com - P, d))          # horizontal offset of the COM from the rod
        score = (min(mat, 25.0) - spread) - 0.5 * off
        if best is None or score > best[0]:
            best = (score, o, mouth, mat, spread, off)
    if best is None:
        sys.exit('no spot near the centre of mass has enough material for the socket; '
                 'try a smaller --hex-mm / --depth-mm or a wider --window')
    _, o, mouth, mat, spread, off = best
    P = o + mouth * d                                       # socket mouth

    # hex socket from the mouth inward + a round counterbore (rod + clearance) from
    # outside up to the mouth: bellies are uneven, without it the rod shoulder hits a
    # bump before the peg seats
    below = 3.0
    hole = along(hex_prism(a.hex_mm, a.depth_mm + below), a.tilt_deg).translate((P - below * d).tolist())
    cb_r = a.rod_mm / 2 + a.clearance_mm + 0.3
    bore = along(mf.Manifold.cylinder(mouth, cb_r, cb_r, 64), a.tilt_deg).translate(o.tolist())
    ship = to_manifold(mesh) - hole - bore
    out = to_trimesh(ship)
    tag = f'-tilt{a.tilt_deg:g}' if a.tilt_deg else ''
    sock = a.stl[:-4] + f'-socket{tag}.stl'
    out.export(sock)

    # rod length: mouth >= height above the base top, lowest ship point >= min gap
    s_low = float(((np.asarray(out.vertices) - P) @ d).min())   # most negative: below the mouth
    rod_len = max(a.height_mm, a.min_gap_mm - s_low)

    peg_af = a.hex_mm - 2 * a.clearance_mm
    peg_len = a.depth_mm - 1.0
    base = mf.Manifold.cylinder(a.base_thick_mm, a.base_mm / 2, a.base_mm / 2 - 1.5, 96)
    rod = mf.Manifold.cylinder(rod_len, a.rod_mm / 2, a.rod_mm / 2, 64).translate([0, 0, a.base_thick_mm])
    foot = mf.Manifold.cylinder(12, a.rod_mm * 1.2, a.rod_mm / 2, 64).translate([0, 0, a.base_thick_mm])
    peg = hex_prism(peg_af, peg_len).translate([0, 0, a.base_thick_mm + rod_len])
    tip = mf.Manifold.cylinder(0.8, peg_af / np.sqrt(3), peg_af / np.sqrt(3) - 0.5, 6).rotate([0, 0, 30]) \
        .translate([0, 0, a.base_thick_mm + rod_len + peg_len])    # chamfered tip: finds the hole
    stand = base + rod + foot + peg + tip
    st = to_trimesh(stand)
    stp = a.stl[:-4] + f'-stand{tag}.stl'
    st.export(stp)

    # preview in the display pose: everything turned so the rod is vertical (+Y)
    R = trimesh.transformations.rotation_matrix(np.radians(-a.tilt_deg), [1, 0, 0])
    disp = out.copy(); disp.apply_transform(R)
    Pw = (R[:3, :3] @ P)
    placed = to_trimesh(stand.rotate([-90, 0, 0]).translate([Pw[0], Pw[1] - (a.base_thick_mm + rod_len), Pw[2]]))
    disp.export(a.stl[:-4] + f'-display{tag}-ship.stl')
    placed.export(a.stl[:-4] + f'-display{tag}-stand.stl')

    rep = dict(input=a.stl, tilt_deg=a.tilt_deg, socket_file=sock, stand_file=stp,
               display_preview=[a.stl[:-4] + f'-display{tag}-ship.stl', a.stl[:-4] + f'-display{tag}-stand.stl'],
               socket=dict(mouth_mm=np.round(P, 2).tolist(), axis=np.round(d, 4).tolist(), hex_across_flats_mm=a.hex_mm,
                           depth_mm=a.depth_mm, min_material_beyond_mouth_mm=round(mat, 2),
                           belly_unevenness_mm=round(spread, 2),
                           centre_of_mass_off_rod_axis_mm=round(off, 2)),
               ship=dict(watertight=bool(out.is_watertight), bodies=len(out.split(only_watertight=False)),
                         volume_cm3=round(out.volume / 1000, 2),
                         lowest_point_above_base_top_mm=round(rod_len + s_low, 1)),
               stand=dict(watertight=bool(st.is_watertight), extents_mm=st.extents.round(1).tolist(),
                          rod_length_mm=round(rod_len, 1), peg_across_flats_mm=round(peg_af, 2),
                          peg_length_mm=peg_len, volume_cm3=round(st.volume / 1000, 2)))
    json.dump(rep, open(a.stl[:-4] + f'-stand{tag}.json', 'w'), indent=1)
    print(json.dumps(rep, indent=1))


if __name__ == '__main__':
    main()
