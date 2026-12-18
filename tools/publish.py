#!/usr/bin/env python3
"""Copy finished print files from the build area (out/scratch/<ship>/) to out/<ship>/.

usage: venv/bin/python tools/publish.py <file> [<file> ...] [--ship NAME] [--dry-run]

out/<ship>/ holds only printable results (STLs) and the small JSON reports that
describe them (halve/split cut + pins, stand, fuse report). Everything the tools write
along the way (assemblies, slabs, previews, renders, maps, experiments) stays in
out/scratch/<ship>/. Each STL is checked first: watertight and one body, else refused.
Nothing in out/<ship>/ is ever overwritten: publish a new revision name instead.
"""
import os, sys, shutil, argparse
import trimesh

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('files', nargs='+')
    ap.add_argument('--ship', help='default: the folder name under out/scratch/')
    ap.add_argument('--dry-run', action='store_true', help='check and report only, copy nothing')
    a = ap.parse_args()
    bad = 0
    for f in a.files:
        p = os.path.abspath(f)
        ship = a.ship
        if not ship:
            parts = os.path.relpath(p, os.path.join(ROOT, 'out', 'scratch')).split(os.sep)
            if parts[0] == '..' or len(parts) < 2:
                sys.exit(f'{f}: not under out/scratch/<ship>/; pass --ship')
            ship = parts[0]
        dst = os.path.join(ROOT, 'out', ship, os.path.basename(p))
        if os.path.exists(dst):
            print(f'SKIP {f}: {dst} exists (never overwritten)'); bad += 1; continue
        if p.lower().endswith('.stl'):
            m = trimesh.load(p)
            bodies = m.split(only_watertight=False)
            pins = os.path.basename(p).lower().endswith('-pins.stl')     # one file, many pins
            ok = all(b.is_watertight for b in bodies) and (pins or len(bodies) == 1)
            if not ok:
                print(f'REFUSED {f}: watertight={m.is_watertight} bodies={len(bodies)}'); bad += 1; continue
            note = (f'{len(bodies)} pins, each watertight' if pins else 'watertight, 1 body') + f', {m.extents.round(1).tolist()} mm'
        else:
            note = ''
        if a.dry_run:
            print(f'would publish {os.path.relpath(dst, ROOT)}  {note}'); continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(p, dst)
        print(f'published {os.path.relpath(dst, ROOT)}  {note}')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
