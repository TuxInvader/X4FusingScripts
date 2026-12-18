#!/usr/bin/env python3
"""Stage 3: ship + fit-out -> assembled GLB (every part a named node) + JSON report.

usage: venv/bin/python tools/assemble.py ships/<name>.json [-o out.glb] [--game gamecache]

Run tools/extract.py on the same config first: it fills gamecache/.

Writes out/scratch/<name>/<name>-assembly-vN.glb (+ .json), N = next free revision. Build
files live in out/scratch/<ship>/; only tools/publish.py puts print files in out/<ship>/.
See README.md section 3 for the config format and what the report's checks mean.
"""
import os, sys, json, argparse, glob, re
from collections import defaultdict
import numpy as np
import trimesh

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x4assets as xa

COLORS = {'ship': (150, 150, 155), 'weapon': (200, 60, 50), 'turret': (230, 140, 40),
          'shield': (60, 110, 220), 'engine': (60, 180, 90), 'other': (170, 120, 200)}
GROUP_TAG = {'shields': 'shield', 'turrets': 'turret', 'weapons': 'weapon', 'engines': 'engine'}


def kind_of(comp):
    for k in ('weapon', 'turret', 'shield', 'engine'):
        if comp.startswith(k):
            return k
    return 'other'


def resolve_fit(idx, cfg, conns):
    """connection -> component/macro name, from loadout + overrides."""
    fit = {}
    if cfg.get('loadout'):
        lo = idx.loadout(cfg['loadout'])
        for e in lo.iterfind('macros/*'):
            fit[e.get('path').split('/')[-1]] = e.get('macro')
        for e in lo.iterfind('groups/*'):
            tag = GROUP_TAG.get(e.tag, e.tag.rstrip('s'))
            cands = sorted(n for n, c in conns.items() if c['group'] == e.get('group') and tag in c['tags'])
            n = int(e.get('exact', len(cands)))
            for c in cands[:n]:
                fit[c] = e.get('macro')
    fit.update(cfg.get('fit', {}))
    for c in cfg.get('empty', []):
        fit.pop(c, None)
    return fit


def attach_inverse(conns, wanted=None):
    """Inverse transform of the component's own attach connection (usually identity)."""
    name = wanted if wanted in conns else next((n for n, c in conns.items() if 'component' in c['tags']), None)
    if name is None:
        return np.eye(4), None
    return np.linalg.inv(xa.connection_matrix(conns, name)), name


def next_rev(d, stem):
    os.makedirs(d, exist_ok=True)
    revs = [int(m.group(1)) for f in glob.glob(os.path.join(d, stem + '-v*.glb'))
            if (m := re.search(r'-v(\d+)\.glb$', f))]
    return os.path.join(d, f'{stem}-v{max(revs, default=0) + 1}.glb')


def plan(idx, cfg):
    """Resolve a ship config: -> ship component, its xml, its dae, its connections, fit
    (connection -> macro/component), [(instance label, component, kind, 4x4 into ship space)].
    tools/extract.py runs this with a catalog-backed index to pull exactly these files."""
    ship = idx.component_of(cfg['ship_macro'])
    ship_xml, ship_dae = idx.component_files(ship)
    conns = xa.read_connections(ship_xml)

    fit = resolve_fit(idx, cfg, conns)
    # fixed parts named by the ship macro (dock area, bridge, ...): only those switched on
    import xml.etree.ElementTree as ET
    mroot = ET.parse(idx.find(cfg['ship_macro'] + '.xml')).getroot()
    macro_attach = {}
    for c in mroot.iterfind('.//macro/connections/connection'):
        if cfg.get('macro_connections', {}).get(c.get('ref')):
            m = c.find('macro')
            fit[c.get('ref')] = m.get('ref')
            macro_attach[c.get('ref')] = m.get('connection')
    unknown = [c for c in fit if c not in conns]
    if unknown:
        sys.exit(f'connections not on {ship}: {unknown}')

    instances = [('ship', ship, 'ship', np.eye(4))]
    for con in sorted(fit):
        comp = idx.component_of(fit[con])
        cconns = xa.read_connections(idx.component_files(comp)[0])
        inv, att = attach_inverse(cconns, macro_attach.get(con))
        instances.append((con, comp, kind_of(comp), xa.connection_matrix(conns, con) @ inv))
    return ship, ship_xml, ship_dae, conns, fit, instances


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('config')
    ap.add_argument('-o', '--out')
    ap.add_argument('--game', default=xa.DEFAULT_GAME)
    a = ap.parse_args()
    cfg = json.load(open(a.config))
    idx = xa.Index(a.game)
    ship, ship_xml, ship_dae, conns, fit, instances = plan(idx, cfg)
    scene = trimesh.Scene()
    report = {'config': os.path.abspath(a.config), 'ship': ship, 'ship_dae': ship_dae,
              'fit': {c: idx.component_of(m) for c, m in fit.items()}, 'components': {}, 'placement': {}}
    dae_cache = {}
    hull_parts = []
    for label, comp, kind, M in instances:
        if comp not in dae_cache:
            dae = idx.component_files(comp)[1]
            pose = {}
            anims = cfg.get('animations', {}).get('ship' if kind == 'ship' else comp, [])
            for an in [anims] if isinstance(anims, str) else anims:
                ani = xa.find_ani(dae)
                if not ani:
                    sys.exit(f'animation {an} asked for {comp}, but it has no _data.ani')
                p = xa.ani_pose(xa.read_ani(ani), an)
                if not p:
                    sys.exit(f'animation {an} moves nothing in {ani}')
                pose.update(p)
                report.setdefault('animations', {}).setdefault(comp, {})[an] = sorted(p)
            dae_cache[comp] = xa.load_dae(dae, pose, xa.part_locals(xa.read_connections(idx.component_files(comp)[0])))
        kept, dropped = defaultdict(int), defaultdict(int)
        byparts = defaultdict(list)
        # parts the game never draws: their connection carries the 'geometryinvisible' tag
        invisible = {p for c in xa.read_connections(idx.component_files(comp)[0]).values()
                     if 'geometryinvisible' in c['tags'] for p in c['parts']}
        # exclude_/include_materials: component glob ('*' = all) -> material globs
        mats = lambda key: [g for k, gs in cfg.get(key, {}).items() if xa._any(comp, [k]) for g in gs]
        excl_mats, incl_mats = mats('exclude_materials'), mats('include_materials')
        for m in dae_cache[comp]:
            ok, why = xa.keep_mesh(m, cfg.get('exclude_parts', {}).get(comp, ()),
                                   cfg.get('include_parts', {}).get(comp, ()), excl_mats, incl_mats)
            if ok and m.part in invisible:
                ok, why = False, 'geometryinvisible'
            only = cfg.get('only_parts', {}).get(comp)
            if ok and only and not xa._any(m.part, only):
                ok, why = False, 'not in only_parts'
            if ok:
                kept[m.part] += len(m.faces)
                byparts[m.part].append(m)
            else:
                dropped[f'{m.part} ({why})'] += len(m.faces)
        for part, ms in byparts.items():
            V = np.concatenate([m.vertices for m in ms])
            off = np.cumsum([0] + [len(m.vertices) for m in ms[:-1]])
            F = np.concatenate([m.faces + o for m, o in zip(ms, off)])
            V = V @ M[:3, :3].T + M[:3, 3]
            tm = trimesh.Trimesh(V, F, process=False)
            tm.visual.face_colors = COLORS[kind] + (255,)
            name = f'{label}|{comp}|{part}'
            scene.add_geometry(tm, node_name=name, geom_name=name)
            if kind == 'ship':
                hull_parts.append(tm)
        if comp not in report['components']:
            report['components'][comp] = {'kept_tris': dict(kept), 'dropped_tris': dict(dropped),
                                          'kept_total': sum(kept.values()), 'dropped_total': sum(dropped.values())}
        if label != 'ship':
            report['placement'][label] = {'component': comp, 'position': M[:3, 3].round(3).tolist(),
                                          'up': M[:3, 1].round(3).tolist()}

    # mounting check: component origin vs hull surface, component up vs hull normal
    hull = trimesh.util.concatenate(hull_parts)
    pq = trimesh.proximity.ProximityQuery(hull)
    labels = list(report['placement'])
    if labels:
        P = np.array([report['placement'][l]['position'] for l in labels])
        cp, dist, tri = pq.on_surface(P)
        for l, d, t, c in zip(labels, dist, tri, cp):
            up = np.array(report['placement'][l]['up'])
            n = hull.face_normals[t]
            report['placement'][l].update(dist_to_hull=round(float(d), 3),
                                          up_vs_hull_normal_deg=round(float(np.degrees(np.arccos(np.clip(abs(up @ n), -1, 1)))), 1))

    out = a.out or next_rev(os.path.join(xa.ROOT, 'out', 'scratch', cfg['name']), f"{cfg['name']}-assembly")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    scene.export(out)
    rep = out[:-4] + '.json'
    report['output'] = out
    report['total_tris'] = int(sum(g.faces.shape[0] for g in scene.geometry.values()))
    report['bounds'] = scene.bounds.round(2).tolist()
    json.dump(report, open(rep, 'w'), indent=1)
    print(f'wrote {out}\n      {rep}\n{report["total_tris"]} tris, {len(scene.geometry)} part nodes, bounds {report["bounds"]}')
    for l in labels:
        p = report['placement'][l]
        print(f"  {l:22s} {p['component']:36s} dist={p['dist_to_hull']:7.2f}  up/normal={p['up_vs_hull_normal_deg']:5.1f}°")


if __name__ == '__main__':
    main()
