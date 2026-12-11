"""
PixelText Generator v2 — Blender Headless Script
==================================================
Multi-Word Transitions + Animation Effects.

Modes:
  - single: One word/phrase, looping effects (pulse, float, shuffle)
  - multi:  Multiple words cycling with transitions (shuffle, fade, wave)

Usage:
  blender --background --python pixeltext_blender.py -- config.json
  blender --background --python pixeltext_blender.py -- text="HELLO" mode=single
"""

import bpy
import math
import hashlib
import json
import sys
import os
import random
import time


# ============================================================
# PIXEL ALPHABET (5x5, '#'=cube, '.'=empty, top→bottom)
# ============================================================

PIXEL_ALPHABET = {
    "A": ["#####","#...#","#####","#...#","#...#"],
    "B": ["#####","#...#","####.","#...#","#####"],
    "C": ["#####","#....","#....","#....","#####"],
    "D": ["####.","#...#","#...#","#...#","####."],
    "E": ["#####","#....","#####","#....","#####"],
    "F": ["#####","#....","#####","#....","#...."],
    "G": ["#####","#....","#..##","#...#","#####"],
    "H": ["#...#","#...#","#####","#...#","#...#"],
    "I": ["#","#","#","#","#"],
    "J": ["....#","....#","....#","#...#","#####"],
    "K": ["#...#","#..#.","###..","#..#.","#...#"],
    "L": ["#....","#....","#....","#....","#####"],
    "M": ["#####","#.#.#","#.#.#","#.#.#","#.#.#"],
    "N": ["#####","#...#","#...#","#...#","#...#"],
    "O": ["#####","#...#","#...#","#...#","#####"],
    "P": ["#####","#...#","#####","#....","#...."],
    "Q": ["#####","#...#","#...#","#.#.#","#####"],
    "R": ["#####","#...#","####.","#...#","#...#"],
    "S": ["#####","#....","#####","....#","#####"],
    "T": ["#####","..#..","..#..","..#..","..#.."],
    "U": ["#...#","#...#","#...#","#...#","#####"],
    "V": ["#...#","#...#","#...#","#...#","####."],
    "W": ["#.#.#","#.#.#","#.#.#","#.#.#","#####"],
    "X": ["#...#","#...#",".###.","#...#","#...#"],
    "Y": ["#...#","#...#","#####","..#..","..#.."],
    "Z": ["#####","....#",".###.","#....","#####"],
    "0": [".###.","#...#","#...#","#...#",".###."],
    "1": ["#####","....#","....#","....#","....#"],
    "2": ["#####","....#","#####","#....","#####"],
    "3": ["#####","....#","#####","....#","#####"],
    "4": ["#...#","#...#","#####","....#","....#"],
    "5": ["#####","#....","####.","....#","####."],
    "6": ["#....","#....","#####","#...#","#####"],
    "7": ["#####","....#","..###","....#","....#"],
    "8": ["#####","#...#","#####","#...#","#####"],
    "9": ["#####","#...#","#####","....#","....#"],
    " ": [".....",".....",".....",".....",".....",],
    ".": [".....",".....",".....",".....","..#.."],
    "!": ["..#..","..#..","..#..",".....","..#.."],
    "-": [".....",".....",".####",".....",".....",],
    "+": [".....","..#..","#####","..#..",".....",],
}

GRID_H = 5
GRID_W = 5
LETTER_GAP = 1
WORD_GAP = 5
CUBE_SIZE = 1.0


# ============================================================
# DEFAULT CONFIG
# ============================================================

DEFAULT_CONFIG = {
    # Mode
    "mode": "multi",               # "single" or "multi"
    "words": ["MORA02"],           # list of words (multi mode)
    "text": "",                    # single mode fallback

    # Template (.blend file name, empty = no template)
    "template": "",

    # Appearance (ignored when template is active)
    "cube_color": "#FFFFFF",
    "bg_color": "#000000",
    "emission_strength": 0.0,
    "gap": 0.0,                  # 0.0–1.0; 1.0 = one full cube width apart

    # Camera
    "camera_type": "PERSP",
    "camera_distance": 0.0,

    # Render
    "render_width": 1080,
    "render_height": 1080,
    "fps": 30,
    "render_format": "MP4",
    "motion_blur": False,
    "motion_blur_shutter": 0.5,
    "loop": False,
    "output_dir": "/output",
    "output_name": "pixeltext",

    # Timing (multi mode)
    "transition_style": "shuffle",  # shuffle, fade, wave
    "hold_sec": 2.0,               # how long each word stays visible
    "transition_sec": 1.0,         # duration of in/out transition
    "duration_sec": 0,             # 0 = auto-calculate from words

    # Timing (single mode)
    "single_duration_sec": 5,

    # Effects (applied during hold phase, or always in single mode)
    "effect_pulse": False,
    "effect_float": False,
    "effect_shuffle": False,       # single mode: random blink in/out loop
    "pulse_min": 0.7,
    "pulse_max": 1.3,
    "float_amplitude": 0.3,

    # Shuffle spread: multiplier for explode/shuffle distances (1.0 = default)
    "spread": 1.0,
}


# ============================================================
# HELPERS
# ============================================================

def parse_args():
    config = DEFAULT_CONFIG.copy()
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    else:
        return config

    if len(argv) >= 1 and argv[0].endswith(".json"):
        with open(argv[0], "r") as f:
            overrides = json.load(f)
        config.update(overrides)
        return config

    for arg in argv:
        if "=" not in arg:
            continue
        key, val = arg.split("=", 1)
        if key in config:
            orig = config[key]
            if isinstance(orig, bool):
                config[key] = val.lower() in ("true", "1", "yes")
            elif isinstance(orig, int):
                config[key] = int(val)
            elif isinstance(orig, float):
                config[key] = float(val)
            elif isinstance(orig, list):
                config[key] = val.split(",")
            else:
                config[key] = val
    return config


def render_note(cfg, text):
    """One line into render.log beside the result (and on stdout).

    Blender's own output only reaches the container log, and only once the job has
    ended. Which device rendered and how long a frame took has to be readable from
    the job's folder while the job runs: on 2026-12-11 a render kept twenty CPU
    threads busy for minutes with the GPU at 1-5 %, and nothing said why.
    """
    line = f"{time.strftime('%H:%M:%S')} {text}"
    print(f"[render] {line}", flush=True)
    try:
        with open(os.path.join(cfg["output_dir"], "render.log"), "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except (OSError, KeyError):
        pass   # a log that cannot be written must not stop a render


def note_devices(cfg, scene):
    """Say what Cycles will render on, and time every frame from here on."""
    prefs = bpy.context.preferences.addons['cycles'].preferences
    on = [f"{d.name} ({d.type})" for d in prefs.devices if d.use]
    render_note(cfg, f"blender {bpy.app.version_string}, engine {scene.render.engine}, backend {prefs.compute_device_type}, "
                     f"devices on: {', '.join(on) or 'NONE - Cycles renders on the CPU'}")
    render_note(cfg, f"{scene.render.resolution_x}x{scene.render.resolution_y}, {scene.cycles.samples} samples, "
                     f"denoising {scene.cycles.use_denoising} ({scene.cycles.denoiser}, on the GPU: "
                     f"{getattr(scene.cycles, 'denoising_use_gpu', 'n/a')}), persistent data {scene.render.use_persistent_data}, "
                     f"frames {scene.frame_start}-{scene.frame_end}")
    began = {}

    def before(sc, *_):
        began["t"] = time.time()

    def after(sc, *_):
        render_note(cfg, f"frame {sc.frame_current}: {time.time() - began.get('t', time.time()):.2f} s")

    bpy.app.handlers.render_pre.append(before)
    bpy.app.handlers.render_post.append(after)


def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4))


def cube_hash(word_idx, cube_idx):
    """Deterministic 0-1 float for a cube."""
    h = hashlib.md5(f"w{word_idx}_c{cube_idx}".encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF


def word_to_positions(word, gap):
    """Returns list of (col, row) grid positions for a word."""
    positions = []
    cursor_col = 0

    for ch in word.upper():
        if ch == " ":
            cursor_col += WORD_GAP
            continue
        grid = PIXEL_ALPHABET.get(ch)
        if grid is None:
            cursor_col += GRID_W + LETTER_GAP
            continue
        char_w = len(grid[0]) if grid else GRID_W
        for row_idx, row in enumerate(reversed(grid)):
            for col_idx, cell in enumerate(row):
                if cell == "#":
                    positions.append((cursor_col + col_idx, row_idx))
        cursor_col += char_w + LETTER_GAP

    total_cols = cursor_col - LETTER_GAP if cursor_col > 0 else 0
    return positions, total_cols


def center_positions(positions, total_cols, step):
    """Center positions around origin. Returns list of (x, y)."""
    cx = (total_cols * step) / 2.0
    cy = (GRID_H * step) / 2.0
    return [(col * step - cx, row * step - cy) for col, row in positions]


# ============================================================
# SCENE SETUP
# ============================================================

def cleanup(template_mode=False):
    """Clean scene. In template mode: only remove TEMPLATE_CUBE copies, keep everything else.
    Uses bpy.data API only (no bpy.ops) — safe in --background / headless mode."""
    bpy.app.handlers.frame_change_post[:] = [
        h for h in bpy.app.handlers.frame_change_post
        if getattr(h, '__name__', '') != 'pixeltext_handler'
    ]
    if template_mode:
        # Remove only objects that start with TEMPLATE_CUBE (the original placeholder)
        for obj in list(bpy.data.objects):
            if obj.name.startswith("TEMPLATE_CUBE"):
                bpy.data.objects.remove(obj, do_unlink=True)
    else:
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        for d in [bpy.data.meshes, bpy.data.materials, bpy.data.images]:
            for item in list(d):
                d.remove(item)


def detect_template():
    """Check if a .blend template was loaded. Returns (mesh, material) or (None, None)."""
    tmpl = bpy.data.objects.get("TEMPLATE_CUBE")
    if tmpl is None:
        return None, None
    mesh = tmpl.data
    if mesh is None:
        print("  TEMPLATE_CUBE has no mesh data — ignoring template, "
              "using procedural build")
        return None, None
    mat = mesh.materials[0] if mesh.materials else None
    print(f"  Template detected: mesh='{mesh.name}', material='{mat.name if mat else 'none'}'")
    return mesh, mat


def make_material(cfg):
    mat = bpy.data.materials.new("PxCube")
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (400, 0)
    rgb = hex_to_rgb(cfg["cube_color"])

    if cfg["emission_strength"] > 0:
        emit = nodes.new("ShaderNodeEmission")
        emit.inputs["Color"].default_value = (*rgb, 1)
        emit.inputs["Strength"].default_value = cfg["emission_strength"]
        emit.location = (0, 100)
        diff = nodes.new("ShaderNodeBsdfDiffuse")
        diff.inputs["Color"].default_value = (*rgb, 1)
        diff.location = (0, -100)
        mix = nodes.new("ShaderNodeMixShader")
        mix.inputs["Fac"].default_value = 0.5
        mix.location = (200, 0)
        links.new(emit.outputs[0], mix.inputs[1])
        links.new(diff.outputs[0], mix.inputs[2])
        links.new(mix.outputs[0], out.inputs[0])
    else:
        diff = nodes.new("ShaderNodeBsdfDiffuse")
        diff.inputs["Color"].default_value = (*rgb, 1)
        diff.location = (0, 0)
        links.new(diff.outputs[0], out.inputs[0])
    return mat


def setup_world(cfg):
    world = bpy.data.worlds.get("World") or bpy.data.worlds.new("World")
    bpy.context.scene.world = world
    world.use_nodes = True
    nodes = world.node_tree.nodes
    links = world.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputWorld")
    out.location = (400, 0)

    bg = nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (*hex_to_rgb(cfg["bg_color"]), 1)
    bg.location = (200, 0)
    links.new(bg.outputs[0], out.inputs[0])


def setup_camera(cfg, max_width, max_height):
    cam_data = bpy.data.cameras.new("Cam")
    cam_obj = bpy.data.objects.new("Cam", cam_data)
    bpy.context.collection.objects.link(cam_obj)
    bpy.context.scene.camera = cam_obj

    if cfg["camera_type"] == "ORTHO":
        cam_data.type = 'ORTHO'
        aspect = cfg["render_width"] / cfg["render_height"]
        ow = max_width * 1.3
        oh = max_height * 1.3
        cam_data.ortho_scale = max(ow, oh * aspect) * 1.1
        dist = cfg["camera_distance"] or 20
    else:
        cam_data.type = 'PERSP'
        cam_data.lens = 50
        dist = cfg["camera_distance"] or max_width * 1.5

    cam_obj.location = (0, 0, dist)
    cam_obj.rotation_euler = (0, 0, 0)
    return cam_obj


def setup_lights(max_w, max_h):
    key = bpy.data.lights.new("Key", 'AREA')
    key.energy = 500
    key.size = max(max_w, max_h) * 2
    ko = bpy.data.objects.new("Key", key)
    bpy.context.collection.objects.link(ko)
    ko.location = (0, 0, 15)

    fill = bpy.data.lights.new("Fill", 'AREA')
    fill.energy = 100
    fill.size = max(max_w, max_h)
    fo = bpy.data.objects.new("Fill", fill)
    bpy.context.collection.objects.link(fo)
    fo.location = (0, max_h, 8)



# ============================================================
# CUBE CREATION
# ============================================================

# Template mesh/material — set by main() when a template is loaded
_tmpl_mesh = None
_tmpl_mat = None


def _spawn_cube(name, location, material):
    """Create one cube: linked duplicate from template mesh, or primitive."""
    if _tmpl_mesh is not None:
        # Linked duplicate — shares mesh data (shape) and material from template
        obj = bpy.data.objects.new(name, _tmpl_mesh)
        obj.location = location
        bpy.context.collection.objects.link(obj)
    else:
        bpy.ops.mesh.primitive_cube_add(size=CUBE_SIZE, location=location)
        obj = bpy.context.active_object
        obj.name = name
        obj.data.materials.append(material)
    return obj


def create_cubes_for_word(word_idx, centered_positions, material, cfg):
    """Create cubes for one word. All start at scale 0 (invisible)."""
    cubes = []
    for i, (x, y) in enumerate(centered_positions):
        obj = _spawn_cube(f"W{word_idx}_C{i:04d}", (x, y, 0), material)
        obj.scale = (0, 0, 0)  # hidden initially
        obj["home_x"] = x
        obj["home_y"] = y
        obj["home_z"] = 0.0
        obj["word_idx"] = word_idx
        obj["cube_idx"] = i
        obj["hash"] = cube_hash(word_idx, i)
        cubes.append(obj)
    return cubes


# ============================================================
# TRANSITION FUNCTIONS
# ============================================================
# Each returns a scale factor (0-1) for a cube given:
#   t_norm: 0→1 progress through the transition
#   cube_hash: 0-1 deterministic random per cube
#   cube_pos: (x, y) position
#   total_cubes: number of cubes in word
#   cfg: config dict
#   is_in: True = appearing, False = disappearing

def transition_shuffle(t_norm, h, pos, total, cfg, is_in):
    """Each cube has a random trigger point. Sharp on/off."""
    trigger = h  # 0-1 random
    if is_in:
        return 1.0 if t_norm >= trigger else 0.0
    else:
        return 0.0 if t_norm >= trigger else 1.0


def transition_fade(t_norm, h, pos, total, cfg, is_in):
    """Each cube fades in/out at a random time based on its hash."""
    # Each cube gets a trigger window: starts at h*0.6, fades over 0.4 of the transition
    trigger = h * 0.6
    fade_len = 0.4
    if is_in:
        local = (t_norm - trigger) / fade_len
        return max(0.0, min(1.0, local))
    else:
        local = (t_norm - trigger) / fade_len
        return max(0.0, min(1.0, 1.0 - local))


def transition_wave(t_norm, h, pos, total, cfg, is_in):
    """Left to right sweep."""
    x = pos[0]
    # Normalize x to 0-1 across the word
    # pos is already centered, so shift
    x_norm = (x + 50) / 100.0  # rough normalization
    x_norm = max(0, min(1, x_norm))
    wave_pos = t_norm * 1.5  # wave front
    if is_in:
        return 1.0 if wave_pos >= x_norm else 0.0
    else:
        return 0.0 if wave_pos >= x_norm else 1.0


TRANSITION_FNS = {
    "shuffle": transition_shuffle,
    "fade": transition_fade,
    "wave": transition_wave,
}


# ============================================================
# FACTORY-STYLE SHUFFLE SYSTEM
# ============================================================
# Ported from _mora02_animator.txt — collision-aware movement
# with axis-aligned moves, 90° cube tipping, and 3-phase
# sequence: Explode → Shuffle → Reassemble.

MOVE_DIRS = [(1,0,0),(-1,0,0),(0,1,0),(0,-1,0),(0,0,1),(0,0,-1)]
ROT_ANGLE = math.radians(90)
ROT_FRAMES = 6


def _lerp(a, b, t):
    return a + (b - a) * t


def _smoothstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _round3(pos):
    return (int(round(pos[0])), int(round(pos[1])), int(round(pos[2])))


def _direction_to_rotation(dx, dy, dz):
    """Movement direction → 90-degree tipping rotation."""
    if abs(dx) > 0.01:
        return (0, ROT_ANGLE if dx > 0 else -ROT_ANGLE, 0)
    elif abs(dy) > 0.01:
        return (-ROT_ANGLE if dy > 0 else ROT_ANGLE, 0, 0)
    elif abs(dz) > 0.01:
        return (ROT_ANGLE if dz > 0 else -ROT_ANGLE, 0, 0)
    return (0, 0, 0)


class CollisionGrid:
    """Spatial-temporal collision avoidance for cube moves."""
    def __init__(self):
        self.occupied = {}

    def reserve_path(self, name, start, end, f_start, f_end):
        cells = self._cells(start, end)
        for f in range(f_start, f_end + 1):
            for c in cells:
                k = (*c, f)
                if k in self.occupied and self.occupied[k] != name:
                    return False
        for f in range(f_start, f_end + 1):
            for c in cells:
                self.occupied[(*c, f)] = name
        return True

    def reserve_static(self, name, pos, f_start, f_end):
        c = _round3(pos)
        for f in range(f_start, f_end + 1):
            self.occupied[(*c, f)] = name

    def _cells(self, start, end):
        sx, sy, sz = start
        ex, ey, ez = end
        cells = set()
        for i, (s, e) in enumerate([(sx, ex), (sy, ey), (sz, ez)]):
            if s != e:
                step = 1 if e > s else -1
                for v in range(s, e + step, step):
                    p = [sx, sy, sz]
                    p[i] = v
                    cells.add(tuple(p))
                break  # one axis per move
        else:
            cells.add((sx, sy, sz))
        return cells


def compute_factory_paths(homes, targets, total_frames, seed=42, spread=1.0):
    """
    Pre-compute factory paths: explode → shuffle → reassemble.
    homes/targets: equal-length lists of (x,y,z).
    spread: multiplier for all flight distances (1.0 = default).
    Returns: (paths_dict, shuffle_end_frame)
    """
    rng = random.Random(seed)
    n = len(homes)
    if n == 0:
        return {}, 0

    p_exp, p_shuf = 0.25, 0.30
    f_exp_end = int(total_frames * p_exp)
    f_shuf_end = int(total_frames * (p_exp + p_shuf))
    exp_min = int(5 * spread)
    exp_max = int(15 * spread)
    shuf_dist_min = max(2, int(2 * spread))
    shuf_dist_max = max(3, int(8 * spread))
    n_shuffle_moves = 3

    coll = CollisionGrid()
    paths = {i: [] for i in range(n)}
    indices = list(range(n))
    rng.shuffle(indices)

    # Phase 1: Explode — leave start positions
    explode_pos = {}
    for i, idx in enumerate(indices):
        home = homes[idx]
        name = f"c{idx}"
        stagger = int((i / n) * f_exp_end * 0.6)
        dur = int((f_exp_end - stagger) * (0.5 + rng.random() * 0.5))
        m_end = min(stagger + max(dur, 5), f_exp_end - 2)

        if stagger > 0:
            coll.reserve_static(name, _round3(home), 0, stagger)

        placed = False
        for _ in range(20):
            d = rng.choice(MOVE_DIRS)
            dist = rng.randint(exp_min, exp_max)
            tgt = (home[0]+d[0]*dist, home[1]+d[1]*dist, home[2]+d[2]*dist)
            if coll.reserve_path(name, _round3(home), _round3(tgt), stagger, m_end):
                explode_pos[idx] = tgt
                paths[idx].append((stagger, m_end, home, tgt))
                coll.reserve_static(name, _round3(tgt), m_end, f_exp_end)
                placed = True
                break
        if not placed:
            tgt = (home[0], home[1], home[2] + exp_max + idx)
            explode_pos[idx] = tgt
            paths[idx].append((stagger, m_end, home, tgt))

    # Phase 2: Shuffle — random axis-aligned moves with rotation
    coll2 = CollisionGrid()
    for idx in range(n):
        coll2.reserve_static(f"c{idx}",
            _round3(explode_pos.get(idx, homes[idx])), f_exp_end, f_exp_end + 1)

    shuffle_pos = {}
    budget = f_shuf_end - f_exp_end

    for i, idx in enumerate(indices):
        pos = explode_pos.get(idx, homes[idx])
        name = f"c{idx}"
        fc = f_exp_end + int((i / n) * budget * 0.3)

        for _ in range(n_shuffle_moves):
            if fc >= f_shuf_end - 5:
                break
            m_dur = int(8 + rng.random() * 20)
            m_end = min(fc + m_dur, f_shuf_end - 2)

            for _ in range(15):
                d = rng.choice(MOVE_DIRS)
                dist = rng.randint(shuf_dist_min, shuf_dist_max)
                nxt = (pos[0]+d[0]*dist, pos[1]+d[1]*dist, pos[2]+d[2]*dist)
                if coll2.reserve_path(name, _round3(pos), _round3(nxt), fc, m_end):
                    paths[idx].append((fc, m_end, pos, nxt))
                    coll2.reserve_static(name, _round3(nxt), m_end, m_end + 2)
                    pos = nxt
                    fc = m_end + 2
                    break
        shuffle_pos[idx] = pos

    # Phase 3: Reassemble — fly to target positions axis by axis
    coll3 = CollisionGrid()
    for idx in range(n):
        coll3.reserve_static(f"c{idx}",
            _round3(shuffle_pos.get(idx, homes[idx])), f_shuf_end, f_shuf_end + 1)

    r_budget = total_frames - f_shuf_end
    r_order = list(range(n))
    rng.shuffle(r_order)

    for i, idx in enumerate(r_order):
        pos = shuffle_pos.get(idx, homes[idx])
        tgt = targets[idx]
        name = f"c{idx}"
        stagger = int((i / n) * r_budget * 0.3)
        fc = f_shuf_end + stagger

        remaining = [tgt[a] - pos[a] for a in range(3)]
        axes = [a for a in range(3) if abs(remaining[a]) > 0.01]
        rng.shuffle(axes)
        fpm = max(5, (total_frames - fc - 2 * len(axes)) // max(len(axes), 1))

        for ax in axes:
            if fc + 3 >= total_frames:
                break
            m_end = min(fc + fpm, total_frames - 1)
            nxt = list(pos)
            nxt[ax] = tgt[ax]
            nxt = tuple(nxt)
            if coll3.reserve_path(name, _round3(pos), _round3(nxt), fc, m_end):
                paths[idx].append((fc, m_end, pos, nxt))
                pos = nxt
                fc = m_end + 2

        if sum((pos[a] - tgt[a]) ** 2 for a in range(3)) > 0.01:
            paths[idx].append((min(fc, total_frames - 3), total_frames - 1, pos, tgt))

    return paths, f_shuf_end


def _cube_pos_at_frame(moves, frame, total_frames, home, target, shuf_end):
    """
    Interpolate position + rotation for one cube at a given frame.
    Returns: ((x,y,z), (rx,ry,rz))
    """
    if not moves:
        return home, (0, 0, 0)
    if frame <= 0:
        return home, (0, 0, 0)
    if frame >= total_frames:
        return target, (0, 0, 0)

    current_rot = [0.0, 0.0, 0.0]

    for i, (sf, ef, sp, ep) in enumerate(moves):
        # Shuffle moves get rotation; explode (i==0) and reassemble (sf>=shuf_end) don't
        is_shuffle = (i > 0) and (sf < shuf_end)

        if frame < sf:
            # Waiting before this move
            if sf >= shuf_end:
                return sp, (0, 0, 0)
            return sp, tuple(current_rot)

        elif frame <= ef:
            # During this move
            dur = ef - sf
            if dur <= 0:
                return ep, (0, 0, 0)
            t = _smoothstep((frame - sf) / dur)
            pos = (_lerp(sp[0], ep[0], t), _lerp(sp[1], ep[1], t), _lerp(sp[2], ep[2], t))

            if not is_shuffle:
                return pos, (0, 0, 0)

            # Shuffle: tipping rotation
            dx, dy, dz = ep[0] - sp[0], ep[1] - sp[1], ep[2] - sp[2]
            rot_add = _direction_to_rotation(dx, dy, dz)
            frames_into = frame - sf
            rot_f = min(ROT_FRAMES, dur // 2)

            if rot_f > 0 and frames_into < rot_f:
                kt = _smoothstep(frames_into / rot_f)
                return pos, (
                    current_rot[0] + rot_add[0] * kt,
                    current_rot[1] + rot_add[1] * kt,
                    current_rot[2] + rot_add[2] * kt,
                )
            return pos, (
                current_rot[0] + rot_add[0],
                current_rot[1] + rot_add[1],
                current_rot[2] + rot_add[2],
            )

        else:
            # Move finished — accumulate rotation
            if is_shuffle:
                dx, dy, dz = ep[0] - sp[0], ep[1] - sp[1], ep[2] - sp[2]
                rot_add = _direction_to_rotation(dx, dy, dz)
                current_rot[0] += rot_add[0]
                current_rot[1] += rot_add[1]
                current_rot[2] += rot_add[2]

    return target, (0, 0, 0)


def create_cube_pool(n_cubes, material):
    """Create a shared pool of cubes (all start hidden)."""
    cubes = []
    for i in range(n_cubes):
        obj = _spawn_cube(f"Pool_{i:04d}", (0, 0, 0), material)
        obj.scale = (0, 0, 0)
        obj["cube_idx"] = i
        obj["hash"] = cube_hash(0, i)
        cubes.append(obj)
    return cubes


# ============================================================
# ANIMATION HANDLER — MULTI SHUFFLE (FACTORY)
# ============================================================

def setup_shuffle_multi_animation(pool_cubes, word_positions_3d, cfg):
    """
    Multi-word with factory-style transitions.
    pool_cubes: shared Blender cube objects
    word_positions_3d: list of lists of (x,y) centered positions per word
    """
    fps = cfg["fps"]
    hold_frames = int(cfg["hold_sec"] * fps)
    trans_frames = int(cfg["transition_sec"] * fps)
    n_words = len(word_positions_3d)
    n_pool = len(pool_cubes)

    # Build timeline segments
    do_loop = cfg.get("loop", False)
    segments = []
    f = 0

    if do_loop:
        # Loop: [hold_0 | factory_0→1 | hold_1 | ... | factory_(n-1)→0]
        # First frame = last frame = word 0 fully visible
        for wi in range(n_words):
            segments.append(("hold", f, f + hold_frames, wi, wi))
            f += hold_frames
            next_wi = (wi + 1) % n_words
            segments.append(("factory", f, f + trans_frames, wi, next_wi))
            f += trans_frames
    else:
        # Normal: [factory_in | hold_0 | factory_0→1 | ... | factory_out]
        segments.append(("factory", f, f + trans_frames, -1, 0))
        f += trans_frames
        for wi in range(n_words):
            segments.append(("hold", f, f + hold_frames, wi, wi))
            f += hold_frames
            if wi < n_words - 1:
                segments.append(("factory", f, f + trans_frames, wi, wi + 1))
                f += trans_frames
        segments.append(("factory", f, f + trans_frames, n_words - 1, -1))
        f += trans_frames

    total_frames = f
    cfg["_total_frames"] = total_frames

    # Pre-compute factory paths for each transition segment
    all_paths = {}
    seed_counter = 42

    for si, seg in enumerate(segments):
        if seg[0] != "factory":
            continue
        _, sf, ef, src_wi, dst_wi = seg
        dur = ef - sf

        rng_pad = random.Random(seed_counter + 999)
        sp = cfg.get("spread", 1.0)

        # Source positions
        if src_wi >= 0:
            src_pos = [(x, y, 0) for x, y in word_positions_3d[src_wi]]
        else:
            rng_tmp = random.Random(seed_counter)
            src_pos = [(rng_tmp.uniform(-20*sp, 20*sp), rng_tmp.uniform(-15*sp, 15*sp),
                        rng_tmp.uniform(-10*sp, 10*sp)) for _ in range(n_pool)]

        # Target positions
        if dst_wi >= 0:
            dst_pos = [(x, y, 0) for x, y in word_positions_3d[dst_wi]]
        else:
            rng_tmp = random.Random(seed_counter + 500)
            dst_pos = [(rng_tmp.uniform(-20*sp, 20*sp), rng_tmp.uniform(-15*sp, 15*sp),
                        rng_tmp.uniform(-10*sp, 10*sp)) for _ in range(n_pool)]

        # Pad both to n_pool with random parking positions
        while len(src_pos) < n_pool:
            src_pos.append((rng_pad.uniform(-25*sp, 25*sp), rng_pad.uniform(-20*sp, 20*sp),
                            rng_pad.uniform(-10*sp, 10*sp)))
        while len(dst_pos) < n_pool:
            dst_pos.append((rng_pad.uniform(-25*sp, 25*sp), rng_pad.uniform(-20*sp, 20*sp),
                            rng_pad.uniform(-10*sp, 10*sp)))

        paths, shuf_end = compute_factory_paths(
            src_pos[:n_pool], dst_pos[:n_pool], dur, seed=seed_counter,
            spread=cfg.get("spread", 1.0))

        # Store actual source/target counts for scale logic
        n_src = len(word_positions_3d[src_wi]) if src_wi >= 0 else 0
        n_dst = len(word_positions_3d[dst_wi]) if dst_wi >= 0 else 0

        all_paths[si] = (paths, shuf_end, src_pos, dst_pos, n_src, n_dst)
        seed_counter += 7

    print(f"  Shuffle: {len([s for s in segments if s[0]=='factory'])} factory transitions pre-computed")

    def pixeltext_handler(scene):
        frame = scene.frame_current
        if frame < 1 or frame > total_frames:
            return

        # Find current segment
        cur_seg = None
        cur_si = 0
        local_f = 0
        for si, seg in enumerate(segments):
            if frame - 1 < seg[2]:  # frame-1 because frames are 1-based
                cur_seg = seg
                cur_si = si
                local_f = (frame - 1) - seg[1]
                break
        if cur_seg is None:
            cur_seg = segments[-1]
            cur_si = len(segments) - 1
            local_f = cur_seg[2] - cur_seg[1] - 1

        if cur_seg[0] == "hold":
            _, sf, ef, wi, _ = cur_seg
            positions = word_positions_3d[wi]
            t = frame / fps

            for ci, obj in enumerate(pool_cubes):
                if ci < len(positions):
                    x, y = positions[ci]
                    h = obj["hash"]
                    sx, sy, sz = 1.0, 1.0, 1.0
                    dx, dy, dz = 0, 0, 0

                    if cfg["effect_pulse"]:
                        freq = 0.4 + h * 0.8
                        pv = math.sin(t * freq * 2 * math.pi)
                        r = cfg["pulse_max"] - cfg["pulse_min"]
                        s = cfg["pulse_min"] + (pv * 0.5 + 0.5) * r
                        sx = sy = sz = s

                    if cfg["effect_float"]:
                        amp = cfg["float_amplitude"]
                        dx = math.sin(t * (0.2 + h * 0.6) * 2 * math.pi + h * 10) * amp
                        dy = math.cos(t * (0.3 + (1 - h) * 0.5) * 2 * math.pi + h * 7) * amp
                        dz = math.sin(t * (0.15 + h * 0.65) * 2 * math.pi + h * 3) * amp * 1.5

                    obj.scale = (sx, sy, sz)
                    obj.location = (x + dx, y + dy, dz)
                    obj.rotation_euler = (0, 0, 0)
                else:
                    obj.scale = (0, 0, 0)

        elif cur_seg[0] == "factory":
            _, sf, ef, src_wi, dst_wi = cur_seg
            dur = ef - sf
            paths, shuf_end, src_pos, dst_pos, n_src, n_dst = all_paths[cur_si]

            for ci, obj in enumerate(pool_cubes):
                moves = paths.get(ci, [])
                home = src_pos[ci]
                target = dst_pos[ci]

                pos, rot = _cube_pos_at_frame(moves, local_f, dur, home, target, shuf_end)
                obj.location = pos
                obj.rotation_euler = rot

                # Scale logic: handle appearing/disappearing cubes
                real_count = max(n_src, n_dst)
                if ci >= real_count:
                    obj.scale = (0, 0, 0)
                elif src_wi < 0:
                    # Intro: all cubes scale up
                    prog = min(1.0, local_f / max(1, dur * 0.3))
                    s = _smoothstep(prog)
                    obj.scale = (s, s, s)
                elif dst_wi < 0:
                    # Outro: all cubes scale down
                    prog = max(0, (local_f - dur * 0.65) / max(1, dur * 0.35))
                    s = 1.0 - _smoothstep(min(1.0, prog))
                    obj.scale = (s, s, s)
                elif ci >= n_src:
                    # New cube (not in source word): scale up during reassemble
                    if local_f <= shuf_end:
                        obj.scale = (0, 0, 0)
                    else:
                        prog = (local_f - shuf_end) / max(1, dur - shuf_end)
                        s = _smoothstep(min(1.0, prog))
                        obj.scale = (s, s, s)
                elif ci >= n_dst:
                    # Vanishing cube (not in target word): scale down during explode
                    if local_f >= shuf_end:
                        obj.scale = (0, 0, 0)
                    else:
                        prog = local_f / max(1, shuf_end)
                        s = 1.0 - _smoothstep(min(1.0, prog * 1.5))
                        obj.scale = (s, s, s)
                else:
                    obj.scale = (1, 1, 1)

    pixeltext_handler.__name__ = 'pixeltext_handler'
    bpy.app.handlers.frame_change_post.append(pixeltext_handler)
    return total_frames


# ============================================================
# ANIMATION HANDLER — SINGLE SHUFFLE (FACTORY)
# ============================================================

def setup_shuffle_single_animation(cubes, positions, cfg):
    """Single word: factory cycle (explode → shuffle → reassemble back to home)."""
    fps = cfg["fps"]
    total_frames = int(cfg["single_duration_sec"] * fps)
    cfg["_total_frames"] = total_frames

    # Positions as 3D
    homes_3d = [(x, y, 0) for x, y in positions]
    # Reassemble back to same positions
    paths, shuf_end = compute_factory_paths(homes_3d, homes_3d, total_frames, seed=42,
                                              spread=cfg.get("spread", 1.0))

    print(f"  Single shuffle: {len(cubes)} cubes, {sum(len(v) for v in paths.values())} moves")

    def pixeltext_handler(scene):
        frame = scene.frame_current
        if frame < 1 or frame > total_frames:
            return

        t = frame / fps

        for ci, obj in enumerate(cubes):
            moves = paths.get(ci, [])
            home = homes_3d[ci]
            pos, rot = _cube_pos_at_frame(moves, frame - 1, total_frames, home, home, shuf_end)
            obj.location = pos
            obj.rotation_euler = rot

            h = obj["hash"]
            sx, sy, sz = 1.0, 1.0, 1.0

            if cfg["effect_pulse"]:
                freq = 0.4 + h * 0.8
                pv = math.sin(t * freq * 2 * math.pi)
                r = cfg["pulse_max"] - cfg["pulse_min"]
                s = cfg["pulse_min"] + (pv * 0.5 + 0.5) * r
                sx = sy = sz = s

            obj.scale = (sx, sy, sz)

    pixeltext_handler.__name__ = 'pixeltext_handler'
    bpy.app.handlers.frame_change_post.append(pixeltext_handler)
    return total_frames


# ============================================================
# ANIMATION HANDLER — MULTI MODE
# ============================================================

def setup_multi_animation(word_cubes_list, cfg):
    """
    word_cubes_list: list of (cubes_list, centered_positions) per word

    Timeline per word:
      [transition_in] [hold] [transition_out]
    Words play sequentially. Loop adds word 0 replay at end.
    """
    fps = cfg["fps"]
    hold_frames = int(cfg["hold_sec"] * fps)
    trans_frames = int(cfg["transition_sec"] * fps)
    n_words = len(word_cubes_list)
    do_loop = cfg.get("loop", False)

    frames_per_word = trans_frames + hold_frames + trans_frames
    # Loop: add one extra cycle that replays word 0 (trans_in only)
    n_cycles = n_words + 1 if do_loop else n_words
    total_frames = frames_per_word * n_words + (trans_frames if do_loop else 0)

    cfg["_total_frames"] = total_frames

    style = cfg["transition_style"]
    trans_fn = TRANSITION_FNS.get(style, transition_shuffle)

    def pixeltext_handler(scene):
        frame = scene.frame_current
        if frame < 1 or frame > total_frames:
            return

        # Which word phase are we in?
        word_idx = min((frame - 1) // frames_per_word, n_cycles - 1)
        local_frame = (frame - 1) - word_idx * frames_per_word

        # Loop: wrap word index back to 0 for the extra cycle
        actual_wi = word_idx % n_words

        # Phase within word
        if local_frame < trans_frames:
            phase = "in"
            phase_progress = local_frame / max(1, trans_frames - 1)
        elif local_frame < trans_frames + hold_frames:
            phase = "hold"
            phase_progress = (local_frame - trans_frames) / max(1, hold_frames - 1)
        else:
            phase = "out"
            phase_progress = (local_frame - trans_frames - hold_frames) / max(1, trans_frames - 1)

        t = frame / fps

        for wi, (cubes, positions) in enumerate(word_cubes_list):
            for ci, obj in enumerate(cubes):
                h = obj["hash"]

                if wi == actual_wi:
                    if phase == "in":
                        s = trans_fn(phase_progress, h, positions[ci], len(cubes), cfg, True)
                        obj.scale = (s, s, s)
                        obj.location = (obj["home_x"], obj["home_y"], obj["home_z"])

                    elif phase == "hold":
                        sx, sy, sz = 1.0, 1.0, 1.0
                        dx, dy, dz = 0, 0, 0

                        if cfg["effect_pulse"]:
                            freq = 0.4 + h * 0.8
                            pv = math.sin(t * freq * 2 * math.pi)
                            rng = cfg["pulse_max"] - cfg["pulse_min"]
                            s = cfg["pulse_min"] + (pv * 0.5 + 0.5) * rng
                            sx = sy = sz = s

                        if cfg["effect_float"]:
                            amp = cfg["float_amplitude"]
                            dx = math.sin(t * (0.2+h*0.6) * 2*math.pi + h*10) * amp
                            dy = math.cos(t * (0.3+(1-h)*0.5) * 2*math.pi + h*7) * amp
                            dz = math.sin(t * (0.15+h*0.65) * 2*math.pi + h*3) * amp*1.5

                        obj.scale = (sx, sy, sz)
                        obj.location = (obj["home_x"]+dx, obj["home_y"]+dy, obj["home_z"]+dz)

                    elif phase == "out":
                        s = trans_fn(phase_progress, h, positions[ci], len(cubes), cfg, False)
                        obj.scale = (s, s, s)
                        obj.location = (obj["home_x"], obj["home_y"], obj["home_z"])
                else:
                    obj.scale = (0, 0, 0)
                    obj.location = (obj["home_x"], obj["home_y"], obj["home_z"])

    pixeltext_handler.__name__ = 'pixeltext_handler'
    bpy.app.handlers.frame_change_post.append(pixeltext_handler)
    return total_frames


# ============================================================
# ANIMATION HANDLER — SINGLE MODE
# ============================================================

def setup_single_animation(cubes, positions, cfg):
    """Single word with looping effects."""
    fps = cfg["fps"]
    total_frames = cfg["single_duration_sec"] * fps
    cfg["_total_frames"] = total_frames

    # For shuffle effect: each cube gets a random blink cycle
    do_shuffle = cfg.get("effect_shuffle", False)

    def pixeltext_handler(scene):
        frame = scene.frame_current
        if frame < 1 or frame > total_frames:
            return

        t = frame / fps

        # Ease in/out
        ease_frames = int(total_frames * 0.1)
        if frame <= ease_frames:
            ease = frame / ease_frames
        elif frame >= total_frames - ease_frames:
            ease = (total_frames - frame) / ease_frames
        else:
            ease = 1.0

        for ci, obj in enumerate(cubes):
            h = obj["hash"]
            dx, dy, dz = 0, 0, 0
            sx, sy, sz = 1, 1, 1

            if do_shuffle:
                # Periodic random visibility: each cube blinks at its own rate
                cycle = 2.0 + h * 3.0  # 2-5 second cycle
                phase_in_cycle = (t + h * cycle) % cycle
                visible = phase_in_cycle > (cycle * 0.3)  # 30% off, 70% on
                if not visible:
                    obj.scale = (0, 0, 0)
                    obj.location = (obj["home_x"], obj["home_y"], obj["home_z"])
                    continue

            if cfg["effect_pulse"]:
                freq = 0.4 + h * 0.8
                pv = math.sin(t * freq * 2 * math.pi)
                rng = cfg["pulse_max"] - cfg["pulse_min"]
                s = cfg["pulse_min"] + (pv * 0.5 + 0.5) * rng
                s = 1.0 + (s - 1.0) * ease
                sx = sy = sz = s

            if cfg["effect_float"]:
                amp = cfg["float_amplitude"]
                dx = math.sin(t*(0.2+h*0.6)*2*math.pi + h*10) * amp * ease
                dy = math.cos(t*(0.3+(1-h)*0.5)*2*math.pi + h*7) * amp * ease
                dz = math.sin(t*(0.15+h*0.65)*2*math.pi + h*3) * amp*1.5 * ease

            obj.scale = (sx, sy, sz)
            obj.location = (obj["home_x"]+dx, obj["home_y"]+dy, obj["home_z"]+dz)

    pixeltext_handler.__name__ = 'pixeltext_handler'
    bpy.app.handlers.frame_change_post.append(pixeltext_handler)
    return total_frames


# ============================================================
# RENDER SETUP
# ============================================================

def setup_render(cfg, total_frames, use_template=False):
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = total_frames
    scene.render.fps = cfg["fps"]
    scene.render.resolution_x = cfg["render_width"]
    scene.render.resolution_y = cfg["render_height"]
    scene.render.resolution_percentage = 100

    if bpy.context.preferences.addons.get("cycles"):
        scene.render.engine = 'CYCLES'
        prefs = bpy.context.preferences.addons['cycles'].preferences
        # Prefer OPTIX (RT cores on the RTX 5090 — much faster for Cycles),
        # fall back to CUDA if no OPTIX GPU enumerates. GPU devices only;
        # keep the CPU out of the render pool (adds heat, can bottleneck).
        prefs.compute_device_type = 'OPTIX'
        prefs.get_devices()
        if not any(d.type != 'CPU' for d in prefs.devices):
            prefs.compute_device_type = 'CUDA'
            prefs.get_devices()
        for dev in prefs.devices:
            dev.use = (dev.type != 'CPU')
        scene.cycles.device = 'GPU'
        if not use_template:
            quality = cfg.get("quality", "mid")
            if quality == "high":
                scene.cycles.samples = 128
                scene.cycles.use_denoising = True
            elif quality == "mid":
                scene.cycles.samples = 64
                scene.cycles.use_denoising = True
            else:
                scene.cycles.samples = 16
                scene.cycles.use_denoising = False
        # Where the time of a frame goes. Measured on 2026-12-11 (gpu_check.py): the GPU is
        # found and used, yet a 1080x1080 frame of a few cubes took seconds, with twenty CPU
        # threads busy and the GPU at 1-5 %. Two defaults of Blender cause that for a scene
        # this light: the denoiser (OpenImageDenoise) runs on the CPU, and the whole scene is
        # built and sent to the GPU again for every frame. Both can be switched back per
        # job ("denoise_on_gpu": false, "persistent_data": false) to compare.
        if scene.cycles.use_denoising and hasattr(scene.cycles, "denoising_use_gpu"):
            scene.cycles.denoising_use_gpu = bool(cfg.get("denoise_on_gpu", True))
        scene.render.use_persistent_data = bool(cfg.get("persistent_data", True))
        # Motion blur (Cycles only — uses sub-frame sampling on actual object movement)
        if cfg.get("motion_blur", False):
            scene.render.use_motion_blur = True
            scene.cycles.motion_blur_position = 'CENTER'
            scene.render.motion_blur_shutter = cfg.get("motion_blur_shutter", 0.5)
        else:
            scene.render.use_motion_blur = False
        note_devices(cfg, scene)
    else:
        scene.render.engine = 'BLENDER_EEVEE_NEXT'

    out_dir = cfg["output_dir"]
    os.makedirs(out_dir, exist_ok=True)

    if cfg["render_format"] == "MP4":
        # Blender 5.x: must set media_type to VIDEO before FFMPEG is available
        if hasattr(scene.render.image_settings, 'media_type'):
            scene.render.image_settings.media_type = 'VIDEO'
        scene.render.image_settings.file_format = 'FFMPEG'
        scene.render.ffmpeg.format = 'MPEG4'
        scene.render.ffmpeg.codec = 'H264'
        scene.render.ffmpeg.constant_rate_factor = 'MEDIUM'
        scene.render.filepath = os.path.join(out_dir, cfg["output_name"] + ".mp4")
    else:
        if hasattr(scene.render.image_settings, 'media_type'):
            scene.render.image_settings.media_type = 'IMAGE'
        scene.render.image_settings.file_format = 'PNG'
        scene.render.image_settings.color_mode = 'RGBA'
        scene.render.filepath = os.path.join(out_dir, cfg["output_name"] + "_")
        scene.render.film_transparent = True


# ============================================================
# MAIN
# ============================================================

def main():
    cfg = parse_args()

    # Normalize: if text is set but words isn't customized, use text
    if cfg["text"] and cfg["words"] == ["MORA02"]:
        cfg["words"] = [cfg["text"]]
    if len(cfg["words"]) == 1:
        cfg["mode"] = "single"

    words = cfg["words"]
    step = CUBE_SIZE + cfg["gap"]

    # Detect template mode: if Blender loaded a .blend, TEMPLATE_CUBE may exist
    global _tmpl_mesh, _tmpl_mat
    tmpl_mesh, tmpl_mat = detect_template()
    use_template = tmpl_mesh is not None

    print(f"=== PixelText v2 {'(template)' if use_template else ''} ===")
    print(f"Mode: {cfg['mode']}")
    print(f"Words: {words}")
    print(f"Transition: {cfg['transition_style']}")
    print(f"Resolution: {cfg['render_width']}x{cfg['render_height']}")

    if use_template:
        # Template mode: keep scene (lights, camera, world), remove only template cubes
        _tmpl_mesh = tmpl_mesh
        _tmpl_mat = tmpl_mat
        cleanup(template_mode=True)
        material = None  # not used — _spawn_cube uses _tmpl_mesh
    else:
        cleanup(template_mode=False)
        material = make_material(cfg)
        setup_world(cfg)

    # Calculate positions for all words
    word_data = []
    max_width = 0
    for w in words:
        pos, total_cols = word_to_positions(w, cfg["gap"])
        centered = center_positions(pos, total_cols, step)
        word_data.append((pos, total_cols, centered))
        width = total_cols * step
        if width > max_width:
            max_width = width

    max_height = GRID_H * step

    print(f"Max grid: {max_width:.1f} x {max_height:.1f}")

    if not use_template:
        setup_camera(cfg, max_width, max_height)
        setup_lights(max_width, max_height)
    elif cfg.get("camera_distance", 0) > 0:
        # Template mode but user wants to override camera distance
        cam = bpy.context.scene.camera
        if cam:
            cam.location.z = cfg["camera_distance"]

    # Create cubes + setup animation
    is_shuffle = cfg["transition_style"] == "shuffle"

    if cfg["mode"] == "single":
        pos, total_cols, centered = word_data[0]

        if cfg.get("effect_shuffle", False):
            # Factory-style shuffle: explode → shuffle → reassemble
            cubes = create_cubes_for_word(0, centered, material, cfg)
            for obj in cubes:
                obj.scale = (1, 1, 1)
            total_frames = setup_shuffle_single_animation(cubes, centered, cfg)
            print(f"Single mode (shuffle): {len(cubes)} cubes, {total_frames} frames")
        else:
            cubes = create_cubes_for_word(0, centered, material, cfg)
            for obj in cubes:
                obj.scale = (1, 1, 1)
            total_frames = setup_single_animation(cubes, centered, cfg)
            print(f"Single mode: {len(cubes)} cubes, {total_frames} frames")

    elif is_shuffle:
        # Multi mode + shuffle: shared cube pool with factory transitions
        word_centered = [wd[2] for wd in word_data]
        n_pool = max(len(c) for c in word_centered)
        pool_cubes = create_cube_pool(n_pool, material)
        for wi, c in enumerate(word_centered):
            print(f"  Word '{words[wi]}': {len(c)} cubes")
        total_frames = setup_shuffle_multi_animation(pool_cubes, word_centered, cfg)
        print(f"Multi shuffle: {n_pool} pool cubes, {total_frames} frames")

    else:
        # Multi mode + fade/wave: per-word cubes
        word_cubes_list = []
        total_cubes = 0
        for wi, (pos, total_cols, centered) in enumerate(word_data):
            cubes = create_cubes_for_word(wi, centered, material, cfg)
            word_cubes_list.append((cubes, centered))
            total_cubes += len(cubes)
            print(f"  Word '{words[wi]}': {len(cubes)} cubes")
        total_frames = setup_multi_animation(word_cubes_list, cfg)
        print(f"Multi mode: {total_cubes} total cubes, {total_frames} frames")

    # ── PREVIEW MODE ──────────────────────────────────
    if cfg.get("_preview_mode", False):
        print("=== PREVIEW MODE (Cycles low-res) ===")
        scene = bpy.context.scene
        scene.render.resolution_x = cfg["render_width"]
        scene.render.resolution_y = cfg["render_height"]
        scene.render.resolution_percentage = 100

        # Cycles GPU at low res + low samples — Eevee has headless issues
        # in GPU containers (black frames without full EGL framebuffer).
        if bpy.context.preferences.addons.get("cycles"):
            scene.render.engine = 'CYCLES'
            prefs = bpy.context.preferences.addons['cycles'].preferences
            # Prefer OPTIX, fall back to CUDA; GPU devices only (no CPU).
            prefs.compute_device_type = 'OPTIX'
            prefs.get_devices()
            if not any(d.type != 'CPU' for d in prefs.devices):
                prefs.compute_device_type = 'CUDA'
                prefs.get_devices()
            for dev in prefs.devices:
                dev.use = (dev.type != 'CPU')
            scene.cycles.device = 'GPU'
            scene.cycles.samples = cfg.get("_preview_samples", 16)
            scene.cycles.use_denoising = False
            note_devices(cfg, scene)
        else:
            scene.render.engine = 'BLENDER_EEVEE_NEXT'

        scene.render.image_settings.file_format = 'PNG'
        scene.render.image_settings.color_mode = 'RGBA'

        # Remove animation handler — it overrides cube scales during render
        bpy.app.handlers.frame_change_post[:] = [
            h for h in bpy.app.handlers.frame_change_post
            if getattr(h, '__name__', '') != 'pixeltext_handler'
        ]

        if cfg["mode"] == "single":
            # Single word: one preview — show all cubes at home
            for obj in bpy.data.objects:
                if obj.name.startswith("W0_") or obj.name.startswith("Pool_"):
                    obj.scale = (1, 1, 1)
            scene.render.filepath = os.path.join(cfg["output_dir"], "preview_0.png")
            bpy.ops.render.render(write_still=True)
            print("Preview 0 rendered.")
        elif is_shuffle:
            # Multi shuffle: pool cubes — position them per word for preview
            word_centered = [wd[2] for wd in word_data]
            pool_objs = [o for o in bpy.data.objects if o.name.startswith("Pool_")]
            pool_objs.sort(key=lambda o: o.name)
            for wi in range(len(words)):
                positions = word_centered[wi]
                for ci, obj in enumerate(pool_objs):
                    if ci < len(positions):
                        x, y = positions[ci]
                        obj.location = (x, y, 0)
                        obj.scale = (1, 1, 1)
                        obj.rotation_euler = (0, 0, 0)
                    else:
                        obj.scale = (0, 0, 0)
                scene.render.filepath = os.path.join(cfg["output_dir"], f"preview_{wi}.png")
                bpy.ops.render.render(write_still=True)
                print(f"Preview {wi} rendered: '{words[wi]}'")
        else:
            # Multi fade/wave: per-word cubes
            for wi in range(len(words)):
                for obj in bpy.data.objects:
                    if not obj.name.startswith("W"):
                        continue
                    obj_word = int(obj.name.split("_")[0][1:])
                    if obj_word == wi:
                        obj.scale = (1, 1, 1)
                    else:
                        obj.scale = (0, 0, 0)
                scene.render.filepath = os.path.join(cfg["output_dir"], f"preview_{wi}.png")
                bpy.ops.render.render(write_still=True)
                print(f"Preview {wi} rendered: '{words[wi]}'")

        print(f"=== Preview done! {cfg['output_dir']} ===")
        return

    # ── FULL RENDER ───────────────────────────────────
    setup_render(cfg, total_frames, use_template=use_template)

    # frame_change_post handler sets positions/scales live per frame —
    # no need to pre-bake keyframes (saves ~2-3 min on 300+ cubes).
    print("Rendering...")
    bpy.ops.render.render(animation=True)
    print(f"=== Done! Output: {cfg['output_dir']} ===")


if __name__ == "__main__":
    main()
