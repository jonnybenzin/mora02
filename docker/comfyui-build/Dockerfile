# ComfyUI image for mora02.
#
# Based on the ComfyUI Docker Build File v1.0.1 by John Aldred
# (https://www.johnaldred.com, https://github.com/kaouthia), extended with
# the dependencies the custom nodes in the volume need.
#
# Why this directory: the file used to live inside docker/ComfyUI/, a plain
# checkout of upstream ComfyUI that git tracked only as a pointer. The
# Dockerfile and entrypoint.sh were untracked there for ten months - a fresh
# clone of mora02 could not build this service. The checkout itself is not
# what runs: the image clones ComfyUI on its own (below, pinned). The old
# folder stays on disk only because compose mounts its workflows/ and
# custom_nodes/ into the container; it is ignored by git now.

# Use a minimal Python base image (adjust version as needed)
FROM python:3.12-slim-bookworm

# Allow passing in your host UID/GID (defaults 1000:1000)
ARG UID=1000
ARG GID=1000

# Install OS deps and create the non-root user
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && groupadd --gid ${GID} appuser \
 && useradd --uid ${UID} --gid ${GID} --create-home --shell /bin/bash appuser \
 && rm -rf /var/lib/apt/lists/*

# Install Mesa/GL and GLib so OpenCV can load libGL.so.1 for ComfyUI-VideoHelperSuite
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libgl1 \
      libglx-mesa0 \
      libglib2.0-0 \
      fonts-dejavu-core \
      fontconfig \
 && rm -rf /var/lib/apt/lists/*

# Copy and enable the startup script
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

# Switch to non-root user
USER $UID:$GID

# make ~/.local/bin available on the PATH so scripts like tqdm, torchrun, etc. are found
ENV PATH=/home/appuser/.local/bin:$PATH

# Set the working directory
WORKDIR /app

# Clone ComfyUI at a pinned tag. Unpinned, every `--build comfyui` fetched
# whatever master was that day; the container audit pinned every pulled
# image, this is the same rule for the one image built here. v0.44.0 since
# 2026-12-30 (before: v0.34.0) for Qwen-Image 2.1, which needs v0.37.0 or later.
# Not newer on purpose: v0.49.0 gave wrong pictures and crashed with an illegal
# memory access in Qwen's text encoder. Suspected cause is CombinedLinear, in
# ComfyUI since v0.45.0 and still in v0.50.0 (upstream PR 17617, open). Before
# going past v0.44.0, test Qwen with prompts of many different lengths.
# To move: `scripts/comfyui-check.py snapshot`, change the default, rebuild,
# `scripts/comfyui-check.py compare`.
ARG COMFYUI_REF=v0.44.0
RUN git clone https://github.com/comfyanonymous/ComfyUI.git \
 && git -C ComfyUI checkout --quiet "${COMFYUI_REF}"

# Change directory to the ComfyUI folder
WORKDIR /app/ComfyUI

# Every pip package below is pinned to the version that ran on 2026-09-10
# (pip freeze in the container), same rule as the ComfyUI tag above. Upstream's
# own requirements.txt still uses >= and is the one floating part left. To
# update: change the version, rebuild, note the outcome.
# PyTorch built for CUDA 13.0, which ComfyUI asks for on Nvidia 20 series and
# newer. Needs host driver 580 or later (nvidia-smi shows the CUDA version).
RUN pip install --no-cache-dir torch==2.11.0 torchvision==0.26.0 torchaudio==2.11.0 --index-url https://download.pytorch.org/whl/cu130

# Install ComfyUI dependencies (torch already satisfied from above)
RUN pip install --no-cache-dir -r requirements.txt

# Install Claude-Node dependencies (ADDED)
RUN pip install --no-cache-dir \
    comfyui_types==1.4.1 \
    pillow==12.3.0 \
    anthropic==1.4.0 \
    pyyaml==6.0.3
	
# Install Nano Banana (Google Gemini image generation) dependencies
RUN pip install --no-cache-dir \
    google-genai==2.22.0 \
    python-dotenv==1.2.3

# Install custom node dependencies (volume-mounted nodes need these pre-installed)
RUN pip install --no-cache-dir \
    transparent-background==1.3.4 \
    rembg[gpu]==2.0.84 \
    ultralytics==8.4.146 \
    fal-client==1.0.1 \
    opencv-python-headless==5.0.0.93 \
    segment-anything==1.0 \
    scikit-image==0.26.0 \
    piexif==1.1.3 \
    transformers==5.17.0 \
    scipy==1.18.1 \
    numpy==2.5.2 \
    dill==0.4.1 \
    matplotlib==3.11.1 \
    ftfy==6.3.1 \
    accelerate==1.15.0 \
    einops==0.8.2 \
    diffusers==0.40.0 \
    peft==0.20.0 \
    sentencepiece==0.2.2 \
    protobuf==6.33.6 \
    pyloudnorm==0.2.0 \
    gguf==0.19.0 \
    deepdiff==9.1.0 \
    pynvml==13.0.1 \
    py-cpuinfo==9.0.0 \
    color-matcher==0.6.0 \
    huggingface_hub==1.30.0 \
    mss==10.2.0 \
    imageio-ffmpeg==0.6.0

# (Optional) Clean up pip cache to reduce image size
RUN pip cache purge

# Expose the port that ComfyUI will use (change if needed)
EXPOSE 8188

# Run entrypoint first, then start ComfyUI
ENTRYPOINT ["/entrypoint.sh"]
CMD ["python","/app/ComfyUI/main.py","--listen","0.0.0.0"]
