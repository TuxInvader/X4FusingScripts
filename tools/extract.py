#!/usr/bin/env python3
"""Stage 1: pull what a ship needs out of the game catalogs into gamecache/, meshes as DAE.

usage: venv/bin/python tools/extract.py ships/<name>.json [more.json ...] [<macro or component> ...]
           [--x4 "<X4 install folder>"] [--cache gamecache] [--all-meshes]

Each argument is a ship config (resolved exactly as tools/assemble.py does: the ship, its
loadout and fit, the macro connections switched on) or a bare macro/component name (e.g.
ship_par_l_expeditionary_01_a_macro, to look at a ship before writing its config).

For every component: its macro XML, component XML, `_data.ani` and the .xmf meshes of its
geometry folder are copied out at their catalog paths, and `<component>.dae` is written
beside the XML by tools/xmf.py. All `libraries/loadouts.xml` are copied too.

Only lod0 meshes by default (all the pipeline uses); --all-meshes adds lod1-3 and the
collision meshes to the DAE. Nothing in the cache is overwritten: a file that is already
there is kept, and one that now differs from the game's copy (a game update) is reported.
Start a fresh cache (--cache gamecache-<date>) to pick such changes up.

The X4 folder: --x4, else $X4_GAME_DIR, else the usual Steam library spots. It must be your
own, legally bought copy; what is extracted stays on your machine (gamecache/ is
git-ignored) and is for personal, non-commercial use only: never share it.

This is an unofficial fan project. It is not affiliated with, endorsed, or supported by Egosoft. Egosoft assumes no technical support or liability (e.g., for corrupted save games). Use at your own risk. All names, trademarks, and content related to X4: Foundations are the property of Egosoft or their respective owners.
Fan policy: https://www.egosoft.com/community/fanpolicy_en.php
"""
import os, sys, json, argparse
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x4assets as xa  # noqa: E402

DISCLAIMER = ('This is an unofficial fan project. It is not affiliated with, endorsed, or supported by Egosoft. Egosoft assumes no technical support or liability (e.g., for corrupted save games). Use at your own risk. All names, trademarks, and content related to X4: Foundations are the property of Egosoft or their respective owners.')
import x4cat
import xmf
import assemble


class GameIndex(xa.Index):
    """x4assets.Index that copies each file it is asked for from the catalogs first."""

    def __init__(self, cats, root, kinds):
        self.cats, self.root, self.kinds = cats, root, kinds
        self.log = {'new': set(), 'same': set(), 'differs': set()}
        self.daes = {}
        self.names = {}                    # macro/component name -> catalog path, from index/*.xml
        for p in sorted(p for p in cats.entries if p.endswith(('index/macros.xml', 'index/components.xml'))):
            for e in ET.fromstring(cats.read(p)).iter('entry'):
                self.names[e.get('name').lower()] = e.get('value').replace('\\', '/') + '.xml'

    def _get(self, vpath):
        vpath = self.cats.real_path(vpath)
        out, status = self.cats.extract(vpath, self.root)
        if status == 'same' and vpath in self.log['new']:
            return out
        self.log[status].add(vpath)
        return out

    def _catalog_path(self, basename):
        stem = basename[:-4] if basename.lower().endswith('.xml') else None
        if stem and stem.lower() in self.names and self.names[stem.lower()] in self.cats:
            return self.names[stem.lower()]
        hits = self.cats.by_basename(basename)
        if not hits:
            raise FileNotFoundError(f'{basename}: not in the game catalogs')
        # same preference as x4assets.Index: an extension's copy over the base game's
        return sorted(hits, key=lambda p: (not p.startswith('extensions'), p))[0]

    def find(self, basename):
        return self._get(self._catalog_path(basename))

    def all(self, basename):
        return [self._get(p) for p in self.cats.by_basename(basename)]

    def component_files(self, comp):
        xml_path = self.find(comp + '.xml')
        dae = os.path.splitext(xml_path)[0] + '.dae'
        if comp in self.daes:
            return xml_path, dae
        _, geom, _ = xmf.read_parts(xml_path)
        local_geom = None
        if geom:
            gdir = geom.replace('\\', '/').lower()
            for p in self.cats.listdir(gdir):
                m = xmf.LOD_RE.match(p.rsplit('/', 1)[-1])
                if m and m.group('kind').lower() in self.kinds:
                    local_geom = os.path.dirname(self._get(p))
            if gdir + '.ani' in self.cats:                    # <component>_data.ani
                self._get(gdir + '.ani')
        if os.path.exists(dae):
            self.daes[comp] = 'kept (already in the cache)'
        else:
            tmp = dae + '.part'
            st = xmf.write_dae(xml_path, local_geom or '', tmp, self.kinds)
            os.replace(tmp, dae)
            note = f", {len(st['missing'])} parts without a mesh file" if st['missing'] else ''
            self.daes[comp] = f"written: {st['tris']} tris in {st['meshes']} meshes{note}"
        return xml_path, dae


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0],
                                 epilog=DISCLAIMER + ' Fan policy: https://www.egosoft.com/community/fanpolicy_en.php')
    ap.add_argument('what', nargs='+', help='ship config .json, or a macro/component name')
    ap.add_argument('--x4', help='X4 install folder (holds 01.cat ...)')
    ap.add_argument('--cache', default=xa.DEFAULT_GAME, help='where to put the files (default gamecache/)')
    ap.add_argument('--all-meshes', action='store_true', help='also lod1-3 and collision meshes')
    a = ap.parse_args()

    game = x4cat.find_game(a.x4)
    print(f'game:  {game}\ncache: {a.cache}')
    cats = x4cat.Catalogs(game)
    kinds = ('lod0',) if not a.all_meshes else ('lod0', 'lod1', 'lod2', 'lod3', 'collision',
                                                  *(f'collision{i}' for i in range(1, 10)))
    os.makedirs(a.cache, exist_ok=True)
    idx = GameIndex(cats, a.cache, kinds)
    idx.all('loadouts.xml')

    for w in a.what:
        if w.endswith('.json'):
            cfg = json.load(open(w))
            ship, _, _, _, fit, inst = assemble.plan(idx, cfg)
            print(f'{w}: {ship} + {len(inst) - 1} fitted components')
        else:
            comp = idx.component_of(w)
            idx.component_files(comp)
            print(f'{w}: {comp}')

    print(f"\nfiles: {len(idx.log['new'])} new, {len(idx.log['same'])} already there")
    for comp, what in sorted(idx.daes.items()):
        print(f'  {comp + ".dae":48s} {what}')
    if idx.log['differs']:
        print(f"\nWARNING: {len(idx.log['differs'])} cached files differ from the game's copy now "
              f"(game updated?). The cached copies were kept:")
        for p in sorted(idx.log['differs']):
            print('  ' + p)
        print('Use a fresh --cache folder to extract the current versions.')


if __name__ == '__main__':
    main()
