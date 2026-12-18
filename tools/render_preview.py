"""Render a GLB from several angles (Blender, workbench engine, object colours).

From the repo root (tested with Blender 5.3):

blender --background --factory-startup \
    --python "$PWD/tools/render_preview.py" -- "$PWD/in.glb"|"$PWD/a.stl[,$PWD/b.stl...]" "$PWD/out_prefix" [size]

With the Flatpak, use `flatpak run org.blender.Blender` in place of `blender`.

Writes <out_prefix>-<view>.png for views: front34, rear34, top, side, below.
Pass ABSOLUTE paths ("$PWD/..." does it): the Flatpak does not start in your cwd.
"""
import sys, math, bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:]
src, prefix = argv[0], argv[1]
size = int(argv[2]) if len(argv) > 2 else 1200

bpy.ops.wm.read_factory_settings(use_empty=True)
if src.lower().endswith('.stl'):
    for f in src.split(','):                  # several STLs: comma-separated
        bpy.ops.wm.stl_import(filepath=f, up_axis='Y', forward_axis='Z')   # our STLs are Y-up like the GLBs
else:
    bpy.ops.import_scene.gltf(filepath=src)
objs = [o for o in bpy.context.scene.objects if o.type == 'MESH']
lo = Vector((min(min((o.matrix_world @ Vector(c)).x for c in o.bound_box) for o in objs),
             min(min((o.matrix_world @ Vector(c)).y for c in o.bound_box) for o in objs),
             min(min((o.matrix_world @ Vector(c)).z for c in o.bound_box) for o in objs)))
hi = Vector((max(max((o.matrix_world @ Vector(c)).x for c in o.bound_box) for o in objs),
             max(max((o.matrix_world @ Vector(c)).y for c in o.bound_box) for o in objs),
             max(max((o.matrix_world @ Vector(c)).z for c in o.bound_box) for o in objs)))
center, radius = (lo + hi) / 2, (hi - lo).length / 2

sc = bpy.context.scene
sc.render.engine = 'BLENDER_WORKBENCH'
sc.display.shading.light = 'STUDIO'
sc.display.shading.color_type = 'VERTEX' if not src.lower().endswith('.stl') else 'RANDOM'  # GLB: face colours; STL parts: one colour each
sc.display.shading.show_cavity = True
sc.display.shading.show_object_outline = False
sc.render.resolution_x = sc.render.resolution_y = size
sc.render.film_transparent = False
sc.world = bpy.data.worlds.new('w'); sc.world.color = (0.08, 0.08, 0.1)

cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
sc.collection.objects.link(cam); sc.camera = cam
cam.data.type = 'ORTHO'; cam.data.ortho_scale = radius * 2.1
cam.data.clip_end = radius * 20

# glTF import: model +Y up -> Blender +Z up, model +Z (nose) -> Blender -Y
views = {'front34': (-1, -1.2, 0.7), 'rear34': (1, 1.2, 0.7), 'top': (0, 0.001, 1),
         'side': (1, 0, 0), 'below': (0.3, -0.4, -1)}
for name, d in views.items():
    d = Vector(d).normalized()
    cam.location = center + d * radius * 4
    cam.rotation_euler = (center - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = f'{prefix}-{name}.png'
    bpy.ops.render.render(write_still=True)
    print('wrote', sc.render.filepath)
