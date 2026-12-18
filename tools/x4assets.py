"""X4 asset access for the print pipeline (see README.md, sections 2 and 5).

- Index(root): find any file under the extracted game files (gamecache/, filled by
  tools/extract.py) by basename
- macro -> component resolution, component connections, loadouts
- load_dae(): DAE -> list of Mesh (vertices in the DAE/model space, named by part)
- keep_mesh(): the default rules for what is printable
- connection_matrix(): XML connection offset -> 4x4 in DAE space (X mirrored)
"""
import os, re, json, fnmatch
import xml.etree.ElementTree as ET
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_GAME = os.path.join(ROOT, 'gamecache')
NS = '{http://www.collada.org/2005/11/COLLADASchema}'
S = np.diag([-1.0, 1.0, 1.0, 1.0])   # game space <-> DAE space (the converter negates X)


# ---------------------------------------------------------------- file index
class Index:
    """Basename (lower-case) -> path(s) under the extracted game tree. Cached."""

    def __init__(self, root=DEFAULT_GAME):
        self.root = root
        self._scan(fresh=False)

    def _scan(self, fresh):
        root = self.root
        cache = os.path.join(ROOT, 'out', '.index-' + os.path.basename(root.rstrip('/')) + '.json')
        if not fresh and os.path.exists(cache) and os.path.getmtime(cache) >= os.path.getmtime(root):
            self.files = json.load(open(cache))
        else:
            self.files = {}
            for d, _, fs in os.walk(root):
                for f in fs:
                    if f.endswith('.sig'):
                        continue
                    if f.endswith(('.xml', '.dae')):
                        self.files.setdefault(f.lower(), []).append(os.path.relpath(os.path.join(d, f), root))
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            json.dump(self.files, open(cache, 'w'))

    def find(self, basename):
        hits = self.files.get(basename.lower(), [])
        if not hits:            # the cache may predate the last extract: look again
            self._scan(fresh=True)
            hits = self.files.get(basename.lower(), [])
        if not hits:
            raise FileNotFoundError(f'{basename} is not in {self.root}: run tools/extract.py on the ship config first')
        # several copies (base game + DLC patch): the DLC one is the newer, prefer it
        hits = sorted(hits, key=lambda p: (not p.startswith('extensions'), p))
        return os.path.join(self.root, hits[0])

    def all(self, basename):
        if basename.lower() not in self.files:
            self._scan(fresh=True)
        return [os.path.join(self.root, p) for p in self.files.get(basename.lower(), [])]

    # -- macros / components
    def component_of(self, name):
        """A macro name (…_macro) or a component name -> component name."""
        if not name.endswith('_macro'):
            return name
        m = ET.parse(self.find(name + '.xml')).getroot().find('.//macro/component')
        return m.get('ref')

    def component_files(self, comp):
        return self.find(comp + '.xml'), self.find(comp + '.dae')

    def loadout(self, loadout_id):
        for f in self.all('loadouts.xml'):
            for l in ET.parse(f).getroot().iter('loadout'):
                if l.get('id') == loadout_id:
                    return l
        raise KeyError(loadout_id)


# ---------------------------------------------------------------- connections
def quat_matrix(qx, qy, qz, qw):
    n = np.sqrt(qx * qx + qy * qy + qz * qz + qw * qw) or 1.0
    x, y, z, w = qx / n, qy / n, qz / n, qw / n
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _offset(el):
    """<offset> (position / quaternion) under el -> 4x4 in game space (identity if absent)."""
    T = np.eye(4)
    o = el.find('offset')
    if o is not None:
        p, q = o.find('position'), o.find('quaternion')
        if q is not None:
            T[:3, :3] = quat_matrix(*(float(q.get(k, 0)) for k in ('qx', 'qy', 'qz', 'qw')))
        if p is not None:
            T[:3, 3] = [float(p.get(k, 0)) for k in 'xyz']
    return T


def read_connections(component_xml):
    """name -> dict(tags, group, parent, T_game local 4x4, parts=[part names],
    part_T={part: its own <part><offset> 4x4, game space})"""
    out = {}
    for c in ET.parse(component_xml).getroot().iter('connection'):
        parts = list(c.iterfind('parts/part'))
        out[c.get('name')] = dict(tags=c.get('tags', '').split(), group=(c.get('group') or '').strip(),
                                  parent=c.get('parent'), T=_offset(c),
                                  parts=[p.get('name') for p in parts],
                                  part_T={p.get('name'): _offset(p) for p in parts})
    return out


def connection_matrix(conns, name):
    """World (component-root) transform of a connection, game space -> DAE space."""
    part_conn = {p: n for n, c in conns.items() for p in c['parts']}
    T = conns[name]['T']
    parent = conns[name]['parent']
    while parent:
        pc = conns[part_conn[parent]]
        T = pc['T'] @ T
        parent = pc['parent']
    return S @ T @ S


# ---------------------------------------------------------------- DAE loading
class Mesh:
    def __init__(self, part, kind, material, node, vertices, faces):
        self.part, self.kind, self.material, self.node = part, kind, material, node
        self.vertices, self.faces = vertices, faces

    def __repr__(self):
        return f'Mesh({self.node}, {len(self.faces)} tris)'


NAME_RE = re.compile(r'^(?P<part>.*?)X(?P<kind>lod\d|collision\d*)(?:X(?P<mat>.*))?$')


def _floats(el):
    return np.array(el.text.split(), dtype=np.float64) if el is not None and el.text else np.zeros(0)


def _geometry(g):
    mesh = g.find(NS + 'mesh')
    if mesh is None:
        return None
    srcs = {s.get('id'): s for s in mesh.findall(NS + 'source')}
    vel = mesh.find(NS + 'vertices')
    pos_id = [i.get('source')[1:] for i in vel.findall(NS + 'input') if i.get('semantic') == 'POSITION'][0]
    src = srcs[pos_id]
    stride = int(src.find(NS + 'technique_common/' + NS + 'accessor').get('stride', 3))
    V = _floats(src.find(NS + 'float_array')).reshape(-1, stride)[:, :3]
    faces = []
    for prim in mesh:
        tag = prim.tag[len(NS):]
        if tag not in ('triangles', 'polylist', 'polygons'):
            continue
        inputs = prim.findall(NS + 'input')
        width = max(int(i.get('offset', 0)) for i in inputs) + 1
        voff = [int(i.get('offset', 0)) for i in inputs if i.get('semantic') == 'VERTEX'][0]
        if tag == 'polygons':
            plist = [np.array(p.text.split(), dtype=np.int64) for p in prim.findall(NS + 'p')]
            idx = [p.reshape(-1, width)[:, voff] for p in plist]
            counts = [len(i) for i in idx]
            idx = np.concatenate(idx) if idx else np.zeros(0, np.int64)
        else:
            p = prim.find(NS + 'p')
            if p is None or not p.text:
                continue
            idx = np.array(p.text.split(), dtype=np.int64).reshape(-1, width)[:, voff]
            counts = [3] * (len(idx) // 3) if tag == 'triangles' else [int(c) for c in prim.find(NS + 'vcount').text.split()]
        if tag == 'triangles':
            faces.append(idx.reshape(-1, 3))
        else:  # fan-triangulate polygons
            k, tri = 0, []
            for n in counts:
                for j in range(1, n - 1):
                    tri.append((idx[k], idx[k + j], idx[k + j + 1]))
                k += n
            faces.append(np.array(tri, dtype=np.int64).reshape(-1, 3))
    F = np.concatenate(faces) if faces else np.zeros((0, 3), np.int64)
    return V, F


def _matrix(node):
    M = np.eye(4)
    for t in node:
        tag = t.tag[len(NS):]
        if tag == 'matrix':
            M = M @ _floats(t).reshape(4, 4)
        elif tag == 'translate':
            T = np.eye(4); T[:3, 3] = _floats(t); M = M @ T
        elif tag == 'scale':
            M = M @ np.diag(list(_floats(t)) + [1.0])
        elif tag == 'rotate':
            ax, ang = _floats(t)[:3], np.radians(_floats(t)[3])
            ax = ax / (np.linalg.norm(ax) or 1)
            K = np.array([[0, -ax[2], ax[1]], [ax[2], 0, -ax[0]], [-ax[1], ax[0], 0]])
            R = np.eye(4); R[:3, :3] = np.eye(3) + np.sin(ang) * K + (1 - np.cos(ang)) * K @ K
            M = M @ R
    return M


def part_locals(conns):
    """{part: its local 4x4 in DAE space} from the component XML.

    A part's local transform is its connection's <offset> times the part's own
    <part><offset>. The converter writes only the connection's POSITION into the DAE node
    and drops every rotation. Often the two rotations cancel (Astrid's mid turret-hatch
    mounts: +140 / -140 deg about Z), so the DAE is right by luck; where they don't, the part
    comes out turned (Xperimental Shuttle detail_m_main: 90 deg about Y missing, its hull
    detail floating off the hull). Use as load_dae(local=...)."""
    return {p: S @ c['T'] @ c['part_T'][p] @ S for c in conns.values() for p in c['parts']}


def load_dae(path, pose=None, local=None):
    """All meshes of a DAE, vertices transformed into the file's root space.

    pose: {part node name: 4x4 local delta in DAE space} (see ani_pose), applied
    after the node's own matrix, i.e. about the part's pivot in its rest frame.
    local: {part node name: 4x4} replacing that node's own matrix (see part_locals)."""
    pose = pose or {}
    local = local or {}
    root = ET.parse(path).getroot()
    geoms = {g.get('id'): g for g in root.iter(NS + 'geometry')}
    cache, out = {}, []

    def walk(node, M):
        name = node.get('name') or node.get('id') or ''
        M = M @ (local[name] if name in local else _matrix(node))
        if name in pose:
            M = M @ pose[name]
        for ig in node.findall(NS + 'instance_geometry'):
            gid = ig.get('url')[1:]
            if gid not in cache:
                cache[gid] = _geometry(geoms[gid]) if gid in geoms else None
            if cache[gid] is None:
                continue
            V, F = cache[gid]
            if len(F) == 0:
                continue
            Vw = V @ M[:3, :3].T + M[:3, 3]
            if np.linalg.det(M[:3, :3]) < 0:
                F = F[:, ::-1]
            m = NAME_RE.match(name)
            part, kind, mat = (m.group('part'), m.group('kind'), m.group('mat') or '') if m else (name, 'lod0', '')
            out.append(Mesh(part, kind, mat, name, Vw, F))
        for c in node.findall(NS + 'node'):
            walk(c, M)

    for vs in root.iter(NS + 'visual_scene'):
        for n in vs.findall(NS + 'node'):
            walk(n, np.eye(4))
    return out


# ---------------------------------------------------------------- animations (.ani)
# <component>_data.ani beside the DAE. Header: int n_entries, int key_offset, int version,
# int pad. n entries of 160 bytes: part name [64], animation name [64] (both zero-padded,
# junk after the zero), int pos/rot/scale/prescale/postscale key counts, float duration,
# 2 ints. From key_offset: 128-byte keys, per entry in that order (pos, rot, scale, ...),
# each starting float x, y, z, int interp x/y/z, float time. Values are game-space local
# offsets from the part's rest pose: pos in metres, rot Euler radians, scale factors.
# Rotation: R = Rotation.from_euler('XYZ', rot), applied INVERTED (R transposed), then
# mirrored into DAE space like everything else. Checked on the Astrid:
#  - landing gear (landinggears_active): only this puts all three feet at y = -11.00,
#    the height of the ship's con_dockpos; un-inverted the rear legs swing 9 m too low
#  - turret hatches (turrethatch_active): un-inverted, 68-77 % of the back/mid hatches end
#    up inside the hull; inverted 9-22 % (the hinge edge). Other Euler orders are worse.
# (Hatch-to-hull distance alone can't tell these apart: a hatch swung into the hull is
# as close to the surface as one folded onto it.)
def find_ani(dae_path):
    d, stem = os.path.split(dae_path)
    want = (os.path.splitext(stem)[0] + '_data.ani').lower()
    for f in os.listdir(d):
        if f.lower() == want:
            return os.path.join(d, f)
    return None


def read_ani(path):
    """-> {(part, animation): {'pos': [(t, xyz)], 'rot': [...], 'scl': [...]}}"""
    import struct
    d = open(path, 'rb').read()
    n, ko, _, _ = struct.unpack_from('<4i', d, 0)
    out, o = {}, ko
    for i in range(n):
        e = 16 + i * 160
        part = d[e:e + 64].split(b'\0')[0].decode()
        anim = d[e + 64:e + 128].split(b'\0')[0].decode()
        counts = struct.unpack_from('<5i', d, e + 128)
        ent = {}
        for kind, c in zip(('pos', 'rot', 'scl', 'pre', 'post'), counts):
            keys = []
            for _ in range(c):
                v = struct.unpack_from('<3f3if', d, o)
                keys.append((v[6], v[:3]))
                o += 128
            ent[kind] = keys
        out[(part, anim)] = ent
    return out


def ani_pose(ani, animation):
    """Final pose of `animation` -> {part: 4x4 delta in DAE space} (S · D_game · S)."""
    from scipy.spatial.transform import Rotation
    pose = {}
    for (part, anim), ent in ani.items():
        if anim != animation:
            continue
        D = np.eye(4)
        last = lambda k: max(ent[k], key=lambda kv: kv[0])[1] if ent.get(k) else None
        if (r := last('rot')) is not None:
            D[:3, :3] = Rotation.from_euler('XYZ', r).as_matrix().T
        if (sc := last('scl')) is not None:
            D[:3, :3] = D[:3, :3] @ np.diag(sc)
        if (p := last('pos')) is not None:
            D[:3, 3] = p
        if not np.allclose(D, np.eye(4)):
            pose[part] = S @ D @ S
    return pose


# ---------------------------------------------------------------- what is printable
DROP_PART = ['fx_*', 'anim_poslights*', 'anim_lights*', 'anim_flame*', 'damagearea*',
             '*lookat_target*', 'collisiononly*', '*dockingpos*']
KEEP_PART = ['fx_cockpitglass*']               # closes the window opening
DROP_MAT = ['*decal*', '*logo*', '*tailnumber*', '*billboard*', '*gradient_colour*',
            '*gradientcolour*', '*engine_fx*', '*cockpitglassinside*',
            '*lightcone*',                          # headlight beams (Xperimental Shuttle)
            '*alphatexture*']   # cut-out cards: the game draws only the texture's opaque pixels.
                                # Raptor: plates standing on the hull that bead when fused;
                                # Hyperion: tiny trim, likely unprintable. Keep them per ship
                                # with the config's include_materials.


def _any(name, pats):
    return any(fnmatch.fnmatch(name.lower(), p.lower()) for p in pats)


def keep_mesh(m, exclude_parts=(), include_parts=(), exclude_materials=(), include_materials=()):
    """-> (keep: bool, reason: str)."""
    if m.kind != 'lod0':
        return False, 'lod/collision'
    if _any(m.part, include_parts):
        return True, 'include'
    if _any(m.part, exclude_parts):
        return False, 'config exclude'
    if _any(m.material, exclude_materials):
        return False, 'config exclude material'
    if _any(m.part, DROP_PART) and not _any(m.part, KEEP_PART):
        return False, 'fx/non-physical part'
    if _any(m.material, DROP_MAT) and not _any(m.material, include_materials):
        return False, 'overlay material'
    return True, 'keep'
