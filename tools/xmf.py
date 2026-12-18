"""Egosoft .xmf meshes -> DAE, without Egosoft's converter (see README.md, section 2).

XMF ("XUMF" v3), little-endian, worked out from the game files and checked against the
DAEs XRConvertersMain wrote (vertex for vertex, see README):

  header, 64 bytes
    0  char[4] 'XUMF'      4 u8 version (3)    5 u8 big-endian (0)   6 u8 data-block offset (64)
    8  u8 buffer count     9 u8 buffer-desc size (188)   10 u8 material count   11 u8 material size (136)
    14 u32 vertex count   18 u32 index count   22 u32 primitive type (4 = triangle list)
  buffer descriptors, 188 bytes each, from the data-block offset
    0 u32 type (0 = vertices, 30 = indices)   8 u32 data offset   12 u32 zlib-compressed
    20 u32 format (index buffers: 30 = u16, 31 = u32; vertex buffers: 2 = float3 only,
       32 = declared by the elements below)   24 u32 stored size   28 u32 item count
    32 u32 item size   56 u32 element count   60 up to 16 elements of 8 bytes:
       u32 D3DDECLTYPE, u8 D3DDECLUSAGE, u8 usage index, u16 pad
  materials, 136 bytes each: u32 first index, u32 index count, char[128] name ('lib.material')
  data block: each buffer at its data offset, zlib'd if flagged.

Files live in the component's `<source geometry=...>` folder as `<part>-lod0.xmf`,
`-lod1..3.xmf`, `-collision.xmf`, `-collision1.xmf` (part name lower-cased). The catalogs
also hold 455 empty (0-byte) .xmf files, mostly effects: skipped, like a missing mesh.
Only version 3 is accepted (all 64,385 real ones in the game, 2026-12-18).

The DAE follows the converter's conventions, so the rest of the pipeline is unchanged:
X negated, index order kept; node `<component>` > part nodes nested by their connection's
parent part > `<part>X<lodN>` > `<part>X<lodN>X<lib>X<material>` (one geometry per
material), and `<part>X<collisionN>` (or a LOD without materials) holding its geometry directly. Unlike the converter,
the part node's matrix is the full connection offset times the part's own offset,
rotations included (the same thing x4assets.part_locals rebuilds). Positions only: no
normals or UVs, which the pipeline never reads. Parts that borrow another component's
geometry (`<part ref="comp.part">`, mostly interior props) are empty nodes, as before.
"""
import os, re, struct, zlib
import xml.etree.ElementTree as ET
import numpy as np
from x4assets import _offset

# D3DDECLTYPE -> byte size
DECL_SIZE = {0: 4, 1: 8, 2: 12, 3: 16, 4: 4, 5: 4, 6: 4, 7: 8, 8: 4, 9: 4, 10: 8, 11: 4, 12: 8,
             13: 4, 14: 4, 15: 4, 16: 8}
POSITION = 0
S = np.diag([-1.0, 1.0, 1.0, 1.0])
LOD_RE = re.compile(r'^(?P<part>.+)-(?P<kind>lod\d|collision\d*)\.xmf$', re.I)


class XMF:
    def __init__(self, path):
        d = open(path, 'rb').read()
        if d[:4] != b'XUMF':
            raise ValueError(f'{path}: not an XMF file')
        ver, big, doff, _, nbuf, bsz, nmat, msz = struct.unpack_from('<8B', d, 4)
        # Every XMF in the game (64,385 files, checked 2026-12-18) is version 3, little-endian,
        # with these sizes. Anything else is a format change: stop rather than misread it.
        if (ver, big, doff, bsz, msz) != (3, 0, 64, 188, 136):
            raise ValueError(f'{path}: XMF version {ver} (big-endian={big}, header {doff}, '
                             f'buffer desc {bsz}, material {msz}); only version 3 '
                             f'(0, 64, 188, 136) is understood: see the notes at the top of xmf.py')
        self.version = ver
        self.n_vertices, self.n_indices, self.primitive = struct.unpack_from('<3I', d, 14)
        if self.primitive != 4:
            raise ValueError(f'{path}: primitive type {self.primitive}, only triangle lists (4) supported')
        bufs = []
        for i in range(nbuf):
            o = doff + i * bsz
            btype, _, off, comp, _, fmt, stored, count, isz = struct.unpack_from('<9I', d, o)
            nel = struct.unpack_from('<I', d, o + 56)[0]
            els = [struct.unpack_from('<IBBH', d, o + 60 + 8 * k)[:3] for k in range(nel)]
            bufs.append(dict(type=btype, off=off, comp=comp, fmt=fmt, stored=stored, count=count, isz=isz, els=els))
        mo = doff + nbuf * bsz
        self.materials = []
        for i in range(nmat):
            first, n = struct.unpack_from('<2I', d, mo + i * msz)
            name = d[mo + i * msz + 8:mo + (i + 1) * msz].split(b'\0')[0].decode('ascii', 'replace')
            self.materials.append((first, n, name))
        data = mo + nmat * msz
        self.vertices = self.indices = None
        for b in bufs:
            raw = d[data + b['off']:data + b['off'] + b['stored']]
            if b['comp']:
                raw = zlib.decompress(raw)
            if b['type'] == 30:
                self.indices = np.frombuffer(raw, np.uint16 if b['isz'] == 2 else np.uint32).astype(np.int64)
            elif self.vertices is None:
                self.vertices = self._positions(raw, b, path)
        if self.vertices is None or self.indices is None:
            raise ValueError(f'{path}: no vertex or index buffer')

    @staticmethod
    def _positions(raw, b, path):
        rows = np.frombuffer(raw, np.uint8).reshape(b['count'], b['isz'])
        if not b['els']:                       # format 2: bare float3 positions
            start, typ = 0, 2
        else:
            start = 0
            for typ, usage, _ in b['els']:
                if usage == POSITION:
                    break
                start += DECL_SIZE[typ]
            else:
                raise ValueError(f'{path}: vertex buffer has no POSITION element')
        if typ in (2, 3):                      # float3 / float4
            return rows[:, start:start + 12].copy().view(np.float32).reshape(-1, 3).astype(np.float64)
        if typ == 16:                          # float16 x4
            return rows[:, start:start + 6].copy().view(np.float16).reshape(-1, 3).astype(np.float64)
        raise ValueError(f'{path}: POSITION stored as D3DDECLTYPE {typ}, not supported')

    def triangles(self):
        return self.indices[:len(self.indices) // 3 * 3].reshape(-1, 3)

    def groups(self):
        """[(material name or '', V (DAE space), F)] with each group's vertices compacted."""
        V = self.vertices * [-1.0, 1.0, 1.0]
        mats = self.materials or [(0, len(self.indices), '')]
        out = []
        for first, n, name in mats:
            idx = self.indices[first:first + n // 3 * 3]
            if len(idx) == 0:
                continue
            used, F = np.unique(idx, return_inverse=True)
            out.append((name, V[used], F.reshape(-1, 3)))
        return out


# ---------------------------------------------------------------- component XML

def read_parts(component_xml):
    """-> component name, geometry folder (as written, backslashes), [(part, parent part, T game, ref)]"""
    root = ET.parse(component_xml).getroot()
    comp = root.find('.//component')
    src = comp.find('source')
    geom = src.get('geometry') if src is not None else None
    parts = []
    for c in comp.iter('connection'):
        Tc = _offset(c)
        for p in c.iterfind('parts/part'):
            parts.append((p.get('name'), c.get('parent'), Tc @ _offset(p), p.get('ref')))
    return comp.get('name'), geom, parts


# ---------------------------------------------------------------- DAE writing
def _fmt(a):
    return ' '.join('%.9g' % v for v in np.asarray(a).ravel())   # 9 digits: float32 round-trips


def _mat_id(name):
    return name.replace('.', 'X') if name else 'nomaterial'


def write_dae(component_xml, xmf_dir, out_path, kinds=('lod0',)):
    """Build `out_path` (DAE) from the component XML and the .xmf files in xmf_dir.
    kinds: which meshes to include ('lod0', 'lod1', ..., 'collision', 'collision1', ...).
    -> dict(parts=..., meshes=..., tris=..., missing=[parts with no geometry file])"""
    comp, _, parts = read_parts(component_xml)
    files = {}
    for f in os.listdir(xmf_dir) if os.path.isdir(xmf_dir) else []:
        m = LOD_RE.match(f)
        if m and m.group('kind').lower() in kinds and os.path.getsize(os.path.join(xmf_dir, f)):
            files.setdefault(m.group('part').lower(), []).append((m.group('kind').lower(), os.path.join(xmf_dir, f)))

    # unique node names, as the converter does (a repeat becomes name001, name002, ...)
    seen, names = {}, []
    for name, *_ in parts:
        k = seen.get(name, 0)
        names.append(name if k == 0 else f'{name}{k:03d}')
        seen[name] = k + 1
    children = {}
    first_of = {}
    for i, (name, parent, T, ref) in enumerate(parts):
        first_of.setdefault(name, i)
    for i, (name, parent, T, ref) in enumerate(parts):
        children.setdefault(first_of.get(parent) if parent else None, []).append(i)   # unknown parent: root

    geoms, stats, missing = [], dict(parts=len(parts), meshes=0, tris=0), []

    def mesh_nodes(i, ind):
        name, _, _, ref = parts[i]
        node = names[i]
        got = sorted(files.get(name.lower(), []), key=lambda kf: (not kf[0].startswith('lod'), kf[0]))
        if not got and not ref:
            missing.append(node)
        xml = []
        for kind, path in got:
            x = XMF(path)
            grp = x.groups()
            kname = f'{node}X{kind}'
            if kind.startswith('lod') and x.materials:
                xml.append(f'{ind}<node id="{kname}" name="{kname}" type="NODE">')
                for mat, V, F in grp:
                    gname = f'{kname}X{_mat_id(mat)}'
                    gid = f'meshId{len(geoms)}'
                    geoms.append((gid, gname, V, F))
                    xml.append(f'{ind}  <node id="{gname}" name="{gname}" type="NODE">'
                               f'<instance_geometry url="#{gid}"/></node>')
                xml.append(f'{ind}</node>')
            else:
                xml.append(f'{ind}<node id="{kname}" name="{kname}" type="NODE">')
                for mat, V, F in grp:
                    gid = f'meshId{len(geoms)}'
                    geoms.append((gid, kname, V, F))
                    xml.append(f'{ind}  <instance_geometry url="#{gid}"/>')
                xml.append(f'{ind}</node>')
            stats['meshes'] += len(grp)
            stats['tris'] += sum(len(F) for _, _, F in grp)
        return xml

    def part_node(i, ind):
        M = S @ parts[i][2] @ S
        xml = [f'{ind}<node id="{names[i]}" name="{names[i]}" type="NODE">',
               f'{ind}  <matrix>{_fmt(M)}</matrix>']
        xml += mesh_nodes(i, ind + '  ')
        for c in children.get(i, []):
            xml += part_node(c, ind + '  ')
        xml.append(f'{ind}</node>')
        return xml

    scene = [f'      <node id="{comp}" name="{comp}" type="NODE">']
    for i in children.get(None, []):
        scene += part_node(i, '        ')
    scene.append('      </node>')

    with open(out_path, 'w') as f:
        f.write('<?xml version="1.0"?>\n<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">\n'
                '  <asset><contributor><authoring_tool>X4 print pipeline tools/xmf.py</authoring_tool></contributor>'
                '<unit name="meter" meter="1"/><up_axis>Y_UP</up_axis></asset>\n  <library_geometries>\n')
        for gid, gname, V, F in geoms:
            f.write(f'    <geometry id="{gid}" name="{gname}"><mesh>\n'
                    f'      <source id="{gid}-pos"><float_array id="{gid}-pos-array" count="{V.size}">{_fmt(V)}</float_array>'
                    f'<technique_common><accessor source="#{gid}-pos-array" count="{len(V)}" stride="3">'
                    '<param name="X" type="float"/><param name="Y" type="float"/><param name="Z" type="float"/>'
                    '</accessor></technique_common></source>\n'
                    f'      <vertices id="{gid}-vtx"><input semantic="POSITION" source="#{gid}-pos"/></vertices>\n'
                    f'      <triangles count="{len(F)}"><input semantic="VERTEX" source="#{gid}-vtx" offset="0"/>'
                    f'<p>{" ".join(map(str, F.ravel().tolist()))}</p></triangles>\n'
                    '    </mesh></geometry>\n')
        f.write('  </library_geometries>\n  <library_visual_scenes>\n    <visual_scene id="Scene" name="Scene">\n')
        f.write('\n'.join(scene))
        f.write('\n    </visual_scene>\n  </library_visual_scenes>\n'
                '  <scene><instance_visual_scene url="#Scene"/></scene>\n</COLLADA>\n')
    stats['missing'] = missing
    return stats
