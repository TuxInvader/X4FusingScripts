#!/usr/bin/env python3
"""Print an X4 DAE's node tree with triangle counts, plus the component XML's connections.
usage: dae_tree.py <file.dae> [--all]   (--all also lists lod1-3 / collision nodes)"""
import sys, os, xml.etree.ElementTree as ET
NS = {'c': 'http://www.collada.org/2005/11/COLLADASchema'}
path = sys.argv[1]; show_all = '--all' in sys.argv
r = ET.parse(path).getroot()
geo = {g.get('id'): g for g in r.iterfind('.//c:library_geometries/c:geometry', NS)}
def tris(node):
    n = 0
    for i in node.findall('c:instance_geometry', NS):
        g = geo.get(i.get('url')[1:])
        if g is not None:
            for p in g.iter():
                if p.tag.endswith(('triangles', 'polylist')): n += int(p.get('count'))
    return n
def walk(n, d=0):
    for c in n.findall('c:node', NS):
        name = c.get('name', '')
        if not show_all and ('Xcollision' in name or any(f'Xlod{k}' in name for k in (1, 2, 3))): continue
        t = tris(c); print('  ' * d + name + (f'  tris={t}' if t else ''))
        walk(c, d + 1)
for vs in r.iterfind('.//c:visual_scene', NS): walk(vs)
x = path[:-4] + '.xml'
if os.path.exists(x):
    print('-- connections in', os.path.basename(x))
    for c in ET.parse(x).getroot().iter('connection'):
        o = c.find('offset'); s = ''
        if o is not None:
            p = o.find('position'); q = o.find('quaternion')
            if p is not None: s += ' pos=' + str(tuple(round(float(p.get(k, 0)), 3) for k in 'xyz'))
            if q is not None: s += ' quat=' + str(tuple(round(float(q.get(k, 0)), 3) for k in ('qx', 'qy', 'qz', 'qw')))
        print(f"   {c.get('name')} | {c.get('tags','').strip()} |{s} | parent={c.get('parent')}")
