"""
PixelText Worker v2 — Flask API
Receives render config, runs Blender headless, returns output.
"""

import os
import json
import subprocess
import uuid
import time
from datetime import datetime
from flask import Flask, request, jsonify
from flask_cors import CORS

import gpu

app = Flask(__name__)
# Allow cross-origin requests from the pilot UI (served by nginx-images on :8092)
# and any other Mora02 host. Worker is local-only, so wildcard is acceptable.
CORS(app)

OUTPUT_BASE = "/output"
BLENDER_BIN = "/usr/local/bin/blender"
SCRIPT_PATH = "/scripts/pixeltext_blender.py"
TEMPLATE_DIR = "/templates"
UPLOAD_DIR = "/tmp/uploads"

# VRAM guard: minimum free VRAM (MB) required to start a render.
# Override via env VRAM_REQUIRED_MB. Default 8000 MB ≈ 8 GB.
VRAM_REQUIRED_MB = int(os.environ.get("VRAM_REQUIRED_MB", "8000"))

os.makedirs(OUTPUT_BASE, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)


def _get_vram_info():
    """Query nvidia-smi for free/total VRAM (MB). Returns dict or None on failure."""
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode != 0:
            return None
        line = result.stdout.strip().split("\n")[0]
        free_mb, total_mb = [int(x.strip()) for x in line.split(",")]
        return {"free_mb": free_mb, "total_mb": total_mb}
    except Exception:
        return None


def _check_vram():
    """Returns (None, None) if OK, or (response, status) tuple to return immediately."""
    info = _get_vram_info()
    if info is None:
        return None, None
    if info["free_mb"] < VRAM_REQUIRED_MB:
        return jsonify({
            "success": False,
            "error": (
                f"Insufficient VRAM: {info['free_mb']/1024:.1f} GB free, "
                f"need ~{VRAM_REQUIRED_MB/1024:.1f} GB. "
                f"Stop llama-server (e.g. via dashboard or 'docker stop llama-server') and retry."
            ),
            "vram_free_gb": round(info["free_mb"]/1024, 2),
            "vram_required_gb": round(VRAM_REQUIRED_MB/1024, 2),
            "vram_total_gb": round(info["total_mb"]/1024, 2),
        }), 503
    return None, None


def _build_blender_cmd(config, config_path):
    """Build the Blender CLI command, optionally loading a .blend template."""
    template = config.get("template", "")
    cmd = [BLENDER_BIN, "--background"]
    if template:
        blend_path = os.path.join(TEMPLATE_DIR, template)
        if os.path.isfile(blend_path):
            cmd.append(blend_path)
    cmd += ["--python", SCRIPT_PATH, "--", config_path]
    return cmd


@app.route("/health", methods=["GET"])
def health():
    try:
        result = subprocess.run(
            [BLENDER_BIN, "--version"],
            capture_output=True, text=True, timeout=10
        )
        version = result.stdout.strip().split("\n")[0]
    except Exception as e:
        version = f"error: {e}"
    vram = _get_vram_info()
    return jsonify({
        "status": "ok",
        "service": "blender-worker",
        "blender": version,
        "vram": vram,
        "vram_required_mb": VRAM_REQUIRED_MB,
    })


@app.route("/gpu", methods=["GET"])
def gpu_state():
    """Utilization, memory and processes of the card, for the dashboard."""
    try:
        return jsonify(gpu.read())
    except Exception as e:
        return jsonify({"error": f"{type(e).__name__}: {e}"}), 503


@app.route("/templates", methods=["GET"])
def list_templates():
    """List available .blend templates."""
    templates = []
    if os.path.isdir(TEMPLATE_DIR):
        for f in sorted(os.listdir(TEMPLATE_DIR)):
            if f.endswith(".blend") and not f.startswith("."):
                name = os.path.splitext(f)[0]
                templates.append({
                    "file": f,
                    "name": name.replace("_", " ").replace("-", " ").title(),
                })
    return jsonify({"templates": templates})


@app.route("/render", methods=["POST"])
def render():
    try:
        err_resp, err_status = _check_vram()
        if err_resp is not None:
            return err_resp, err_status

        config_str = request.form.get("config", "{}")
        config = json.loads(config_str)

        timestamp = datetime.now().strftime("%y%m%d%H%M")
        job_id = f"{timestamp}_{uuid.uuid4().hex[:6]}"
        output_dir = os.path.join(OUTPUT_BASE, job_id)
        os.makedirs(output_dir, exist_ok=True)

        config["output_dir"] = output_dir
        config["output_name"] = f"{timestamp}_pixeltext"

        # Write config
        config_path = os.path.join(output_dir, "config.json")
        with open(config_path, "w") as f:
            json.dump(config, f, indent=2)

        cmd = _build_blender_cmd(config, config_path)

        start_time = time.time()
        print(f"[RENDER] job={job_id} cmd={' '.join(cmd)}", flush=True)
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
        elapsed = time.time() - start_time

        # Always log Blender output
        if result.stdout:
            print(f"[RENDER] job={job_id} STDOUT:\n{result.stdout[-2000:]}", flush=True)
        if result.stderr:
            print(f"[RENDER] job={job_id} STDERR:\n{result.stderr[-1000:]}", flush=True)

        if result.returncode != 0:
            err_msg = result.stderr[-2000:] if result.stderr else ""
            out_msg = result.stdout[-3000:] if result.stdout else ""
            combined = (err_msg + "\n" + out_msg).strip() or "Blender exited with no output"
            print(f"[RENDER FAIL] job={job_id} rc={result.returncode}", flush=True)
            print(f"[STDERR] {err_msg[:1000]}", flush=True)
            print(f"[STDOUT] {out_msg[:1000]}", flush=True)
            return jsonify({
                "success": False,
                "error": combined,
                "job_id": job_id,
            }), 500

        output_files = sorted([
            f for f in os.listdir(output_dir)
            if f.endswith((".mp4", ".png")) and f != "config.json"
        ])

        return jsonify({
            "success": True,
            "job_id": job_id,
            "files": output_files,
            "render_time_sec": round(elapsed, 1),
            "words": config.get("words", []),
            "mode": config.get("mode", "single"),
        })

    except subprocess.TimeoutExpired:
        print("[RENDER FAIL] Timeout after 15 min", flush=True)
        return jsonify({"success": False, "error": "Render timeout (15 min)"}), 504
    except Exception as e:
        print(f"[RENDER FAIL] Exception: {e}", flush=True)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/preview", methods=["POST"])
def preview():
    """Render single-frame previews for each word. Returns PNG paths."""
    try:
        err_resp, err_status = _check_vram()
        if err_resp is not None:
            return err_resp, err_status

        config_str = request.form.get("config", "{}")
        config = json.loads(config_str)

        preview_id = f"preview_{uuid.uuid4().hex[:8]}"
        preview_dir = os.path.join("/tmp/previews", preview_id)
        os.makedirs(preview_dir, exist_ok=True)

        # Force preview mode
        config["_preview_mode"] = True
        config["output_dir"] = preview_dir
        config["render_format"] = "PNG"
        config["render_width"] = 640
        config["render_height"] = 360
        config["_preview_samples"] = 16

        config_path = os.path.join(preview_dir, "config.json")
        with open(config_path, "w") as f:
            json.dump(config, f, indent=2)

        cmd = _build_blender_cmd(config, config_path)

        start_time = time.time()
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
        elapsed = time.time() - start_time

        if result.returncode != 0:
            err_msg = result.stderr[-2000:] if result.stderr else ""
            out_msg = result.stdout[-3000:] if result.stdout else ""
            combined = (err_msg + "\n" + out_msg).strip() or "Blender exited with no output"
            print(f"[PREVIEW FAIL] rc={result.returncode}", flush=True)
            print(f"[STDERR] {err_msg[:1000]}", flush=True)
            print(f"[STDOUT] {out_msg[:1000]}", flush=True)
            return jsonify({
                "success": False,
                "error": combined,
            }), 500

        import base64
        previews = []
        for f in sorted(os.listdir(preview_dir)):
            if f.endswith(".png") and f.startswith("preview_"):
                fpath = os.path.join(preview_dir, f)
                with open(fpath, "rb") as img:
                    b64 = base64.b64encode(img.read()).decode("utf-8")
                previews.append({
                    "filename": f,
                    "data": f"data:image/png;base64,{b64}",
                })

        return jsonify({
            "success": True,
            "previews": previews,
            "render_time_sec": round(elapsed, 1),
        })

    except subprocess.TimeoutExpired:
        print("[PREVIEW FAIL] Timeout after 4 min", flush=True)
        return jsonify({"success": False, "error": "Preview timeout (4 min)"}), 504
    except Exception as e:
        print(f"[PREVIEW FAIL] Exception: {e}", flush=True)
        return jsonify({"success": False, "error": str(e)}), 500


@app.route("/jobs", methods=["GET"])
def list_jobs():
    jobs = []
    if os.path.exists(OUTPUT_BASE):
        for d in sorted(os.listdir(OUTPUT_BASE), reverse=True)[:20]:
            job_dir = os.path.join(OUTPUT_BASE, d)
            if os.path.isdir(job_dir):
                files = [f for f in os.listdir(job_dir) if not f.endswith(".json")]
                config = {}
                cp = os.path.join(job_dir, "config.json")
                if os.path.exists(cp):
                    with open(cp) as f:
                        config = json.load(f)
                jobs.append({
                    "job_id": d,
                    "files": files,
                    "words": config.get("words", []),
                    "mode": config.get("mode", "single"),
                })
    return jsonify({"jobs": jobs})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8097, debug=False)
