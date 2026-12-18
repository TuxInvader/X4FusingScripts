"""Read files straight out of the game's .cat/.dat catalogs (see README.md, section 2).

Each `.cat` line is `<path> <size> <timestamp> <md5>`; the path itself may contain spaces,
so split from the right. A file's offset in the matching `.dat` is the running sum of the
sizes before it. `*_sig.cat` catalogs hold signatures only: skipped.

Virtual paths: base-game catalogs (`NN.cat`) give paths as written; an extension's
catalogs (`extensions/<ext>/*.cat`) give `extensions/<ext>/<path>`, the layout the game
(and Egosoft's extractor) use. A later catalog overrides an earlier one at the same path:
base catalogs load in numeric order, then each extension's in name order.
"""
import os, re, glob

STEAM_GUESSES = [
    '~/.steam/steam/steamapps/common/X4 Foundations',
    '~/.local/share/Steam/steamapps/common/X4 Foundations',
    '~/SteamLibrary/steamapps/common/X4 Foundations',
    '~/.var/app/com.valvesoftware.Steam/data/Steam/steamapps/common/X4 Foundations',
]


def find_game(explicit=None):
    """The X4 install folder: --x4 argument, else $X4_GAME_DIR, else common Steam spots."""
    ok = lambda p: glob.glob(os.path.join(os.path.expanduser(p), '[0-9][0-9].cat'))
    for given, src in ((explicit, '--x4'), (os.environ.get('X4_GAME_DIR'), '$X4_GAME_DIR')):
        if given:                       # named explicitly: use it or stop, never guess past it
            if not ok(given):
                raise SystemExit(f'{src} = {given}: no 01.cat there, not an X4 install folder')
            return os.path.expanduser(given)
    for p in STEAM_GUESSES:
        if ok(p):
            return os.path.expanduser(p)
    raise SystemExit('X4 install not found: pass --x4 <folder> or set X4_GAME_DIR '
                     '(the folder holding 01.cat, 02.cat, ...)')


def local_path(dest_root, vpath):
    """dest_root/<vpath>, matching folders and files already there case-insensitively.
    The catalogs spell one folder several ways (assets/props/WeaponSystems/x.xml next to
    assets/props/weaponsystems/x_data/): on Windows these are one folder, and the
    pipeline expects a component's data beside its XML, so merge them here too."""
    cur = dest_root
    for name in vpath.replace('\\', '/').split('/'):
        nxt = os.path.join(cur, name)
        if not os.path.exists(nxt) and os.path.isdir(cur):
            hit = [e for e in os.listdir(cur) if e.lower() == name.lower()]
            if hit:
                nxt = os.path.join(cur, hit[0])
        cur = nxt
    return cur


def _natural(s):
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', s)]


class Catalogs:
    """path (lower-case virtual path) -> (dat file, offset, size), last catalog wins."""

    def __init__(self, game):
        self.game = game
        self.entries = {}
        cats = sorted((c for c in glob.glob(os.path.join(game, '*.cat')) if not c.endswith('_sig.cat')),
                      key=lambda c: _natural(os.path.basename(c)))
        for ext in sorted(glob.glob(os.path.join(game, 'extensions', '*'))):
            cats += sorted((c for c in glob.glob(os.path.join(ext, '*.cat')) if not c.endswith('_sig.cat')),
                           key=lambda c: _natural(os.path.basename(c)))
        self.catalogs = cats
        for cat in cats:
            rel = os.path.relpath(os.path.dirname(cat), game)
            prefix = '' if rel == '.' else rel.replace(os.sep, '/') + '/'
            dat = cat[:-4] + '.dat'
            off = 0
            with open(cat, encoding='utf-8', errors='replace') as f:
                for line in f:
                    parts = line.rstrip('\n').rsplit(' ', 3)
                    if len(parts) < 4:
                        continue
                    size = int(parts[1])
                    self.entries[(prefix + parts[0]).lower()] = (dat, off, size, prefix + parts[0])
                    off += size
        self._by_base = None

    def __contains__(self, path):
        return path.replace('\\', '/').lower() in self.entries

    def read(self, path):
        dat, off, size, _ = self.entries[path.replace('\\', '/').lower()]
        with open(dat, 'rb') as f:
            f.seek(off)
            return f.read(size)

    def real_path(self, path):
        """The path with the catalog's own letter case."""
        return self.entries[path.replace('\\', '/').lower()][3]

    def by_basename(self, basename):
        """All virtual paths with this file name (case ignored)."""
        if self._by_base is None:
            self._by_base = {}
            for p in self.entries:
                self._by_base.setdefault(p.rsplit('/', 1)[-1], []).append(p)
        return self._by_base.get(basename.lower(), [])

    def listdir(self, folder):
        """Virtual paths directly inside `folder` (case ignored)."""
        pre = folder.replace('\\', '/').lower().rstrip('/') + '/'
        return [p for p in self.entries if p.startswith(pre) and '/' not in p[len(pre):]]

    def extract(self, path, dest_root):
        """Copy one file into dest_root/<virtual path>. -> (path, status), status one of
        'new', 'same', or 'differs': a different copy is already there (the game was
        updated since). That copy is kept, never overwritten: use a fresh cache folder."""
        out = local_path(dest_root, self.real_path(path))
        data = self.read(path)
        if os.path.exists(out):
            with open(out, 'rb') as f:
                return out, 'same' if f.read() == data else 'differs'
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, 'wb') as f:
            f.write(data)
        return out, 'new'
