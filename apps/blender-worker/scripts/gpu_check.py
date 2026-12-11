"""Say which devices Cycles would render on in this container, and time one small frame.

    docker exec blender-worker blender --background --python /scripts/gpu_check.py

Why: on 2026-12-11 a PixelText render kept twenty CPU threads busy for minutes while the
GPU stood at 1-5 % and under 80 W. pixeltext_blender.py asks for OPTIX, falls back to
CUDA and sets scene.cycles.device = 'GPU' - but Cycles does not fail when no GPU device
can be used, it renders on the CPU and says so only in its log. This prints what the
render script would get, with the same choice of device, so the question "is the GPU
used" has an answer that does not depend on reading load figures.
"""
import time

import bpy

prefs = bpy.context.preferences.addons["cycles"].preferences
for kind in ("OPTIX", "CUDA"):
    try:
        prefs.compute_device_type = kind
    except TypeError as e:   # this build of Blender does not know the backend at all
        print(f"[gpu-check] {kind}: not offered by this Blender ({e})")
        continue
    prefs.get_devices()
    found = [(d.name, d.type) for d in prefs.devices]
    print(f"[gpu-check] {kind}: {found or 'no devices'}")

# the same choice pixeltext_blender.py makes (setup_render)
prefs.compute_device_type = "OPTIX"
prefs.get_devices()
if not any(d.type != "CPU" for d in prefs.devices):
    prefs.compute_device_type = "CUDA"
    prefs.get_devices()
for dev in prefs.devices:
    dev.use = dev.type != "CPU"
used = [(d.name, d.type) for d in prefs.devices if d.use]
print(f"[gpu-check] backend chosen: {prefs.compute_device_type}; devices switched on: {used or 'NONE - Cycles will render on the CPU'}")

scene = bpy.context.scene
scene.render.engine = "CYCLES"
scene.cycles.device = "GPU"
scene.cycles.samples = 64
scene.cycles.use_denoising = True
scene.render.resolution_x = scene.render.resolution_y = 1080
scene.render.resolution_percentage = 100
scene.render.filepath = "/tmp/gpu_check.png"
print(f"[gpu-check] denoiser: {scene.cycles.denoiser}, on the GPU: {getattr(scene.cycles, 'denoising_use_gpu', 'n/a')}")

# two frames: the first one pays for loading the render kernels, the second one is the pace
for n in (1, 2):
    start = time.time()
    bpy.ops.render.render(write_still=True)
    print(f"[gpu-check] frame {n}: {time.time() - start:.1f} s (default scene, 1080x1080, 64 samples, denoised)")
print("[gpu-check] watch `nvidia-smi` while this runs: a GPU render shows in load and watts")
