FROM nvidia/cuda:12.6.3-runtime-ubuntu24.04

ENV DEBIAN_FRONTEND=noninteractive
ENV NVIDIA_VISIBLE_DEVICES=all
ENV NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics

RUN apt-get update && apt-get install -y \
    wget xz-utils curl \
    libx11-6 libxxf86vm1 libxfixes3 libxi6 libxrender1 \
    libgl1 libsm6 libxkbcommon0 \
    libegl1 libgles2 libglu1-mesa \
    && rm -rf /var/lib/apt/lists/*

# Blender 5.1
RUN wget -q https://mirror.clarkson.edu/blender/release/Blender5.1/blender-5.1.0-linux-x64.tar.xz \
    && tar xf blender-5.1.0-linux-x64.tar.xz \
    && mv blender-5.1.0-linux-x64 /opt/blender \
    && rm blender-5.1.0-linux-x64.tar.xz \
    && ln -s /opt/blender/blender /usr/local/bin/blender

# Flask + CORS for API
RUN apt-get update && apt-get install -y python3 python3-pip \
    && pip3 install --break-system-packages flask flask-cors \
    && rm -rf /var/lib/apt/lists/*

COPY server.py /app/server.py
COPY scripts/ /scripts/

WORKDIR /app
EXPOSE 8097

# On start: generate default.blend if missing, then run server
CMD bash -c '\
  if [ ! -f /templates/default.blend ]; then \
    echo "Generating default.blend template..."; \
    blender --background --python /scripts/generate_default_template.py 2>/dev/null; \
  fi && \
  python3 server.py'
