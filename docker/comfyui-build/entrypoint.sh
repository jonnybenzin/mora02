#!/usr/bin/env bash

set -e

# Create user dirs - don't fail if we can't change ownership (mounted volumes)
mkdir -p /app/ComfyUI/user /app/ComfyUI/user/default 2>/dev/null || true

# Try to fix permissions, but don't fail
chown -R "$(id -u)":"$(id -g)" /app/ComfyUI/user 2>/dev/null || true
chmod -R u+rwX /app/ComfyUI/user 2>/dev/null || true

# ComfyUI-Manager config
# ComfyUI creates config.ini automatically

# Prepare custom nodes
CN_DIR=/app/ComfyUI/custom_nodes
INIT_MARKER="$CN_DIR/.custom_nodes_initialized"

declare -A REPOS=(
  ["ComfyUI-Manager"]="https://github.com/ltdrdata/ComfyUI-Manager.git"
  ["ComfyUI_essentials"]="https://github.com/cubiq/ComfyUI_essentials.git"
  ["ComfyUI-Crystools"]="https://github.com/crystian/ComfyUI-Crystools.git"
  ["rgthree-comfy"]="https://github.com/rgthree/rgthree-comfy.git"
  ["ComfyUI-KJNodes"]="https://github.com/kijai/ComfyUI-KJNodes.git"
  ["ComfyUI_UltimateSDUpscale"]="https://github.com/ssitu/ComfyUI_UltimateSDUpscale.git"
  # Added from what the volume actually holds: these arrived by hand or via the
  # ComfyUI Manager and were missing here, so a fresh clone came up with six of
  # twenty nodes. The pipeline flows depend on them - Nano Banana for image
  # generation and editing, WanVideo for the video modes, inpaint-nodes for
  # image.erase, IPAdapter for style injection.
  ["ComfyUI_Nano_Banana"]="https://github.com/ru4ls/ComfyUI_Nano_Banana.git"
  ["ComfyUI-WanVideoWrapper"]="https://github.com/kijai/ComfyUI-WanVideoWrapper.git"
  ["ComfyUI_IPAdapter_plus"]="https://github.com/cubiq/ComfyUI_IPAdapter_plus.git"
  ["comfyui-inpaint-nodes"]="https://github.com/Acly/comfyui-inpaint-nodes.git"
  ["ComfyUI-Impact-Pack"]="https://github.com/ltdrdata/ComfyUI-Impact-Pack.git"
  ["ComfyUI-VideoHelperSuite"]="https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git"
  ["ComfyUI-AnimateDiff-Evolved"]="https://github.com/Kosinkadink/ComfyUI-AnimateDiff-Evolved.git"
  ["ComfyUI_Comfyroll_CustomNodes"]="https://github.com/Suzie1/ComfyUI_Comfyroll_CustomNodes.git"
  ["ComfyUI-Image-Saver"]="https://github.com/alexopus/ComfyUI-Image-Saver.git"
  ["efficiency-nodes-comfyui"]="https://github.com/jags111/efficiency-nodes-comfyui.git"
  ["ComfyUI-fal-API"]="https://github.com/gokayfem/ComfyUI-fal-API.git"
  ["ComfyUI-apiimage"]="https://github.com/AyinMostima/ComfyUI-apiimage.git"
  ["comfyui-claude"]="https://github.com/tkreuziger/comfyui-claude.git"
  ["ComfyUI_ACE-Step"]="https://github.com/billwuhao/ComfyUI_ACE-Step.git"
  # Provides UltralyticsDetectorProvider, which the Impact Pack itself no longer
  # ships (its install.py deletes the legacy in-tree subpack). Without it
  # FaceDetailer cannot run on photo/concept/epic.
  ["ComfyUI-Impact-Subpack"]="https://github.com/ltdrdata/ComfyUI-Impact-Subpack.git"
)

if [ ! -f "$INIT_MARKER" ]; then
  echo "↳ First run: initializing custom_nodes…"
  mkdir -p "$CN_DIR"
  for name in "${!REPOS[@]}"; do
    url="${REPOS[$name]}"
    target="$CN_DIR/$name"
    if [ -d "$target" ]; then
      echo "  ↳ $name already exists, skipping"
    else
      echo "  ↳ Cloning $name"
      git clone --depth 1 "$url" "$target" 2>/dev/null || true
    fi
  done

  echo "↳ Installing dependencies…"
  for dir in "$CN_DIR"/*/; do
    req="$dir/requirements.txt"
    if [ -f "$req" ]; then
      python -m pip install --no-cache-dir --upgrade -r "$req" 2>/dev/null || true
    fi
  done

  touch "$INIT_MARKER"
else
  echo "↳ Custom nodes already initialized"
fi

echo "↳ Launching ComfyUI"
exec "$@"
