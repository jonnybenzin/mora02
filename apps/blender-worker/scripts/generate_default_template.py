"""
Generate the default PixelText .blend template.
Run: blender --background --python generate_default_template.py

Creates /templates/default.blend with:
  - TEMPLATE_CUBE: 1x1 white PBR cube (Principled BSDF, Roughness 0.3, Metallic 0.1)
  - Key + Fill area lights
  - Black world background
  - Perspective camera at z=40
"""

import bpy
import os
import sys

OUTPUT_PATH = "/templates/default.blend"

# Allow override via CLI arg
argv = sys.argv
if "--" in argv:
    args = argv[argv.index("--") + 1:]
    if args:
        OUTPUT_PATH = args[0]


def main():
    # Clean scene
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    for d in [bpy.data.meshes, bpy.data.materials, bpy.data.images]:
        for item in d:
            d.remove(item)

    # ── TEMPLATE_CUBE ──────────────────────────────────
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0, 0, 0))
    cube = bpy.context.active_object
    cube.name = "TEMPLATE_CUBE"
    cube.data.name = "TemplateMesh"

    mat = bpy.data.materials.new("TemplateMaterial")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (1.0, 1.0, 1.0, 1.0)
        bsdf.inputs["Roughness"].default_value = 0.3
        bsdf.inputs["Metallic"].default_value = 0.1
    cube.data.materials.append(mat)

    # ── WORLD ──────────────────────────────────────────
    world = bpy.data.worlds.get("World") or bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.0, 0.0, 0.0, 1.0)

    # ── CAMERA ─────────────────────────────────────────
    cam_data = bpy.data.cameras.new("Cam")
    cam_data.type = 'PERSP'
    cam_data.lens = 50
    cam_obj = bpy.data.objects.new("Cam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    cam_obj.location = (0, 0, 40)
    cam_obj.rotation_euler = (0, 0, 0)
    bpy.context.scene.camera = cam_obj

    # ── LIGHTS ─────────────────────────────────────────
    key = bpy.data.lights.new("Key", 'AREA')
    key.energy = 500
    key.size = 30
    ko = bpy.data.objects.new("Key", key)
    bpy.context.collection.objects.link(ko)
    ko.location = (0, 0, 15)

    fill = bpy.data.lights.new("Fill", 'AREA')
    fill.energy = 100
    fill.size = 15
    fo = bpy.data.objects.new("Fill", fill)
    bpy.context.collection.objects.link(fo)
    fo.location = (0, 5, 8)

    # ── RENDER DEFAULTS ────────────────────────────────
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 32
    scene.cycles.use_denoising = True
    scene.render.resolution_x = 1080
    scene.render.resolution_y = 1080

    # ── SAVE ───────────────────────────────────────────
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=OUTPUT_PATH)
    print(f"=== Default template saved: {OUTPUT_PATH} ===")


if __name__ == "__main__":
    main()
