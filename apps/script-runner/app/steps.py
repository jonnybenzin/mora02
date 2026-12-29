"""The pipeline step vocabulary: one handler per verb, and the endpoint a
compiled flow curls.

Split out of main.py in September 2026 — it was 1800 of that file's 3400 lines
and shares nothing with the media service above it but the module they sat in.
The dispatch table at the bottom is the contract: a name in the vocabulary must
have a handler here, and the drift check in tests/pipeline holds the two
against each other.

Same shape as agents.py, mcp_tools.py and speech.py: a router main.py includes.
"""

from __future__ import annotations

import asyncio
import logging
import hashlib
import json
import subprocess
import mimetypes
import os
import re
import time
import uuid
import httpx
from pathlib import Path
from datetime import datetime, timezone
from contextlib import nullcontext
from typing import List, Optional
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse

from mora02_core import assets as asset_refs
from mora02_core import costs, pricing
from mora02_core.llm import models as llm_models
from mora02_core.db import api as db_api
from mora02_core.comfyui import (
    generate_images,
    generate_music,
    generate_video,
    upscale_image,
    expand_image,
    upload_image_url_to_comfyui,
    edit_image,
    render_sketch,
    cutout_image,
    erase_image,
    facefix_image,
)
from mora02_core.comfyui.style_injection import prepare_style_images_via_api
from mora02_core._common import segment_problem
from mora02_core.llm import (
    LLMSwitchError,
    complete_claude_usage,
    complete_qwen,
    complete_qwen_usage,
    profile_names as llm_valid_profile_names,
    switch_profile_blocking as llm_switch_blocking,
)
from mora02_core.media import tts as tts_lib
from mora02_core.media import MediaError, create_clip, create_gif, create_text_frame, extract_frame, mux_audio
from mora02_core.notify import notify, NotifyError
from mora02_core.pipeline import spec as pipeline_spec, vocab as pipeline_vocab, runlog as pipeline_runlog, runbucket as pipeline_runbucket
from mora02_core.pipeline import cancel as pipeline_cancel
from mora02_core.publish import post_to_linkedin, LinkedInError
from mora02_core import web


from runtime import (
    PEXELS_API_KEY, PIXABAY_API_KEY, _checked_run_id, _log, step_out_path,
    step_segment,
)

router = APIRouter()

# ============================================================================
# ENDPOINTS - PIPELINE STEP VOCABULARY (Nordstern)
# ============================================================================
# The step *verbs* a pipeline is built from (run/resume above are the HITL
# *orchestration*). A Lobster `run:` step shells `curl` here; the heavy work
# (mora02_core: media/comfyui/llm) runs in this container — the executor
# (ADR-020).
#
# Contract (derived from the vertical slices, kept deliberately small):
#   - Inputs arrive newline-separated on the REQUEST BODY, because Lobster only
#     passes a prior step's output via `stdin: $step.stdout` — it does NOT
#     interpolate `$step.*` inside a `run:` string. So the previous step's stdout
#     becomes this step's stdin. An input line is an asset ref (media step) or a
#     plain text value (a value produced by an LLM step) — same transport.
#   - Step parameters arrive as QUERY params (resolution, pick, subject, …).
#   - Every result carries `out`: the single stdout string this step emits — an
#     asset ref for media steps, a text value for value steps. `?fmt=ref|out`
#     returns `out` bare as text/plain so it chains cleanly as the next step's
#     `$step.stdout`; otherwise a JSON envelope {ok, op, out, type, …} for
#     debugging / direct callers.
#
# Each handler is async: value/comfyui steps await httpx; the blocking ffmpeg
# clipper is pushed to a thread inside its handler so it can't stall the loop.

_STEP_IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
_STEP_VIDEO_EXTS = (".mp4", ".mov", ".webm")
_STEP_AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".flac", ".ogg")

# llm.image_prompt — turns a short subject into one rich text-to-image prompt.
# Plain local qwen completion (NOT the openclaw llm-task plugin, which breaks on
# llama.cpp's constrained tool-calling — Phase-0 finding; NOT cloud — the
# control-plane guardrail keeps orchestration local).
_IMAGE_PROMPT_SYSTEM = (
    "You are an expert text-to-image prompt engineer. Expand the user's subject "
    "into ONE vivid, concrete image prompt covering subject, setting, lighting, "
    "mood, composition and style. Output ONLY the prompt text — a single line, "
    "no preamble, no quotes, no markdown."
)


async def _step_source_file(inputs: List[str], params: dict) -> dict:
    """source.file — bring a file from a store into the pipeline as a ref.

    Params: store (default "comfyui"), name (exact filename) or pick
    ("latest"|"oldest", default "latest" over the store's image files).
    """
    store = params.get("store", "comfyui")
    root = asset_refs.store_root(store)
    name = params.get("name")
    if name:
        # A relative path inside the store is allowed -- stores have folders --
        # but it has to STAY inside. Its sibling source.find checks the same
        # thing and says why in its own comment; this one did not, so
        # `name=/etc/hostname` passed is_file() and ref_for_path then fell back
        # to the bare basename, yielding a ref pointing at a different file
        # (review 3, 2026-09-04).
        target = root / name
        try:
            target.resolve().relative_to(root.resolve())
        except (ValueError, OSError):
            raise ValueError(f"{name!r} points outside store {store!r}")
        if not target.is_file():
            raise ValueError(f"{name!r} not found in store {store!r}")
    else:
        # In a thread: this walks a whole asset store, which holds months of
        # generated media, and it runs as an ordinary step of any flow that
        # starts "take the newest file" (review 3, 2026-09-04).
        def _newest() -> list:
            return sorted(
                (p for p in root.glob("**/*")
                 if p.is_file() and p.suffix.lower() in _STEP_IMAGE_EXTS),
                key=lambda p: p.stat().st_mtime,
            )

        candidates = await asyncio.to_thread(_newest)
        if not candidates:
            raise ValueError(f"no image files in store {store!r} ({root})")
        target = candidates[-1] if params.get("pick", "latest") != "oldest" else candidates[0]
    ref = asset_refs.ref_for_path(target, store)
    # a file named outright can be a video or a sound (the uploads store takes both);
    # the newest one picked is always an image
    kind = "video" if target.suffix.lower() in _STEP_VIDEO_EXTS else "audio" if target.suffix.lower() in _STEP_AUDIO_EXTS else "image"
    return {"ok": True, "op": "source.file", "out": ref, "type": kind}


async def _step_source_find(inputs: List[str], params: dict) -> dict:
    """source.find — pick a named file out of a store, by path or pattern.

    The counterpart to source.file, which picks by modification date: that
    answers "the newest thing ComfyUI made" and cannot answer "the product
    photo for SKU 4711". This one names what it wants.

    Params: store (default "library"), and exactly one of path (an exact path
    inside the store) or match (a glob). pick decides what happens when a glob
    matches several files:

      one    (default) refuse, and list the candidates
      first  alphabetically first by path
      last   alphabetically last
      all    every match, one ref per line

    Sorting is by path, never by mtime — a lookup that silently changes its
    answer when a file is touched is the thing this op exists to replace.
    """
    store = params.get("store", "library")
    root = asset_refs.store_root(store)
    if not root.is_dir():
        raise ValueError(f"store {store!r} is not mounted here ({root})")

    path, match = params.get("path"), params.get("match")
    if bool(path) == bool(match):
        raise ValueError("source.find needs exactly one of ?path= or ?match=")

    # A pattern that walks upwards is refused by name rather than by outcome.
    # pathlib.glob simply finds nothing for "../../x", so without this the
    # caller would be told "nothing matches" — true, but it reads as "the
    # pattern was fine and the store is empty of it", which is a different
    # sentence from "you may not look there".
    if match and (".." in Path(match).parts or match.startswith("/")):
        raise ValueError(
            f"{match!r} points outside store {store!r} — a pattern stays inside "
            f"its store root"
        )

    # Containment is checked here rather than left to ref_for_path, which
    # falls back to the bare filename for a path outside the root instead of
    # refusing — safe, but silent, and silence is what we are avoiding.
    def _inside(candidate: Path) -> Path:
        resolved = candidate.resolve()
        try:
            resolved.relative_to(root.resolve())
        except ValueError:
            raise ValueError(
                f"{str(candidate)!r} leaves store {store!r} — a lookup may not "
                f"reach outside its store root"
            )
        return resolved

    if path:
        target = _inside(root / path)
        if not target.is_file():
            raise ValueError(f"{path!r} not found in store {store!r} ({root})")
        found = [target]
    else:
        # Out-of-scope hits are dropped, not refused: a pattern that happens
        # to span two customers must not answer customer A with customer B's
        # file name in an error message (T3 of the material plan -- not
        # visible, rather than refused). An exact path is a different case and
        # is still refused above, because the caller named it themselves.
        def _matches() -> list:
            return sorted(
                hit for hit in (_inside(p) for p in root.glob(match) if p.is_file())
                if asset_refs.in_scope(store, str(hit.relative_to(root.resolve())))
            )

        found = await asyncio.to_thread(_matches)

    if not found:
        # Say what was looked for and where, and how much is there at all: an
        # empty result with no context sends the reader hunting for a typo in
        # the wrong half of the problem.
        # Counted within the scope in force. The file names are already hidden
        # from a foreign project; a total that includes them would still say
        # "there is more here than you can see", which is the same leak one
        # size smaller.
        # A SECOND walk of the same store, only to put a number in the error.
        # Worth keeping -- an empty result with no context sends the reader
        # hunting in the wrong half of the problem -- but not worth blocking
        # the loop for.
        def _count() -> int:
            return sum(
                1 for f in root.rglob("*")
                if f.is_file()
                and asset_refs.in_scope(store, str(f.relative_to(root.resolve())))
            )

        total = await asyncio.to_thread(_count)
        raise ValueError(
            f"nothing matches {match!r} in store {store!r} ({root}); "
            f"the store holds {total} files"
        )

    pick = params.get("pick", "one")
    if pick == "one" and len(found) > 1:
        shown = ", ".join(str(p.relative_to(root)) for p in found[:8])
        more = f" (+{len(found) - 8} more)" if len(found) > 8 else ""
        raise ValueError(
            f"{match!r} matches {len(found)} files in store {store!r}: {shown}{more}. "
            f"Narrow the pattern, or say pick=first|last|all."
        )

    chosen = found if pick == "all" else [found[-1] if pick == "last" else found[0]]
    refs = [asset_refs.ref_for_path(p, store) for p in chosen]
    kind = _step_kind_for_suffix(chosen[0].suffix) if len(chosen) == 1 else "any"
    return {
        "ok": True, "op": "source.find", "out": "\n".join(refs), "type": kind,
        "log": {"store": store, "matched": len(found), "picked": len(chosen)},
    }


# The classifier lives in mora02_core.assets, beside the store and ref logic it
# belongs to. Kept as a name here because two call sites read it.
_step_kind_for_suffix = asset_refs.wire_type


async def _step_llm_image_prompt(inputs: List[str], params: dict) -> dict:
    """llm.image_prompt — subject -> one rich image-prompt TEXT value (local qwen).

    Subject from `?subject=` or, failing that, from stdin (a value piped from a
    prior step). The produced value flows on stdout exactly like a ref does.
    """
    subject = params.get("subject") or "\n".join(inputs).strip()
    if not subject:
        raise ValueError("llm.image_prompt needs a subject (?subject= or on stdin)")
    prompt = (await complete_qwen(
        [{"role": "user", "content": subject}],
        _IMAGE_PROMPT_SYSTEM,
    )).strip()
    if not prompt:
        raise ValueError("llm.image_prompt got an empty completion from qwen")
    return {"ok": True, "op": "llm.image_prompt", "out": prompt, "type": "text"}


def _flag_truncation(usage: dict, op: str) -> None:
    """Mark a completion the model did NOT finish on its own.

    The server reports finish_reason="length" when it stopped counting rather
    than stopping at the end of the answer — the text then breaks off
    mid-sentence and nothing else says so. Only happens when a ceiling was set
    explicitly or the context filled up; either way the reader must be told.
    """
    if usage.get("finish_reason") == "length":
        usage["truncated"] = True
        usage["hint"] = (
            f"Output cut off after {usage.get('tokens_out')} tokens — "
            f"raise max_tokens or drop it entirely."
        )
        _log.warning("%s: output truncated (finish_reason=length)", op)


# Text-LLM ops (Welle 2). All local qwen via complete_qwen_usage; each returns
# the produced text as the stdout value (so it chains like any other value) plus
# a "log" dict with token usage for the run log. Control-plane stays local — none
# of these touch the cloud (ADR-022 / control-plane-local guardrail).
async def _step_llm_complete(inputs: List[str], params: dict) -> dict:
    """llm.complete — free-form completion. Prompt from ?prompt= or stdin."""
    # ?prompt= is the instruction, stdin the material: with both present they
    # travel together. Before, a filled prompt silently dropped the input, and a
    # step meant to "write an image prompt based on the input" invented one.
    instruction = (params.get("prompt") or "").strip()
    material = "\n".join(inputs).strip()
    prompt = f"{instruction}\n\n{material}" if instruction and material else (instruction or material)
    if not prompt:
        raise ValueError("llm.complete needs a prompt (?prompt= or on stdin)")
    system = params.get("system", "You are a helpful assistant.")
    temperature = float(params["temperature"]) if params.get("temperature") else 0.7
    # No default ceiling: "500 words" must produce 500 words, not 512 tokens.
    max_tokens = int(params["max_tokens"]) if params.get("max_tokens") else None
    text, usage = await complete_qwen_usage(
        [{"role": "user", "content": prompt}], system,
        temperature=temperature, max_tokens=max_tokens,
        think=_on(params.get("think")),
    )
    if not text:
        raise ValueError("llm.complete got an empty completion from qwen")
    _flag_truncation(usage, "llm.complete")
    return {"ok": True, "op": "llm.complete", "out": text, "type": "text", "log": usage}


async def _step_llm_summarize(inputs: List[str], params: dict) -> dict:
    """llm.summarize — condense the stdin text. Params: length + unit (how short, in
    words or characters), max_tokens (hard ceiling of the answer)."""
    text_in = "\n".join(inputs).strip()
    if not text_in:
        raise ValueError("llm.summarize needs text on stdin")
    max_tokens = int(params["max_tokens"]) if params.get("max_tokens") else None
    system = ("Summarize the user's text concisely and faithfully. "
              "Output only the summary — no preamble, no commentary.")
    if params.get("length"):
        length = int(params["length"])
        if length < 1:
            raise ValueError("llm.summarize: length must be 1 or more")
        unit = params.get("unit") or "words"
        if unit not in ("words", "characters"):
            raise ValueError(f"llm.summarize: unit must be words or characters, not {unit!r}")
        # a model counts roughly, characters worse than words: the limit is said as a limit
        system += f" The summary must not be longer than {length} {unit}."
    text, usage = await complete_qwen_usage(
        [{"role": "user", "content": text_in}], system, max_tokens=max_tokens,
    )
    if not text:
        raise ValueError("llm.summarize got an empty completion from qwen")
    _flag_truncation(usage, "llm.summarize")
    return {"ok": True, "op": "llm.summarize", "out": text, "type": "text", "log": usage}


def _label_from(text: str, labels: List[str]) -> str | None:
    """The label a completion settles on, or None.

    Read from the END. A model that thinks out loud names several labels on the
    way ("is this ALPHA or BETA? ..."), and the first one in the text is the
    one it was considering, not the one it chose. The conclusion is last.

    Tried in order: the whole answer is exactly a label; the last non-empty line
    is; otherwise the label whose last mention sits furthest into the text.
    A `<think>...</think>` wrapper, which some builds emit, is dropped first.
    """
    body = text.split("</think>", 1)[-1].strip()
    low = body.lower()
    exact = next((lab for lab in labels if lab.lower() == low), None)
    if exact:
        return exact
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    if lines:
        last = lines[-1].lower().strip(" .*`\"'")
        hit = next((lab for lab in labels if lab.lower() == last), None)
        if hit:
            return hit
    best, best_at = None, -1
    for lab in labels:
        at = low.rfind(lab.lower())
        if at > best_at:
            best, best_at = lab, at
    return best if best_at >= 0 else None


async def _step_llm_classify(inputs: List[str], params: dict) -> dict:
    """llm.classify — pick exactly one label for the stdin text. Param: labels."""
    text_in = "\n".join(inputs).strip()
    if not text_in:
        raise ValueError("llm.classify needs text on stdin")
    labels = params.get("labels")
    if not labels:
        raise ValueError("llm.classify needs ?labels= (comma-separated)")
    label_list = [lab.strip() for lab in labels.split(",") if lab.strip()]
    if not label_list:
        raise ValueError("llm.classify got no usable labels")
    system = ("Classify the user's text into exactly one of these labels: "
              f"{', '.join(label_list)}. Output ONLY the chosen label, nothing else.")
    # The answer is one label, so 256 tokens is a generous ceiling, not a
    # budget to think in: the library switches reasoning off for this call.
    # Raising the ceiling alone was the first fix (2026-09-04, from 32) and
    # held for a day -- qwen36-27b ignored the prompt-suffix switch, spent all
    # 256 on its train of thought and was cut off mid-label (2026-09-05).
    text, usage = await complete_qwen_usage(
        [{"role": "user", "content": text_in}], system, max_tokens=256,
    )
    chosen = _label_from(text, label_list)
    if not text.strip():
        raise ValueError("llm.classify got an empty completion from qwen")
    if chosen is None and usage.get("truncated"):
        # Say which of the two it was. "None of the labels" reads as a model
        # that misunderstood; a cut answer is a budget that was too small.
        raise ValueError(
            f"llm.classify: the answer was cut off after {usage.get('tokens_out')} "
            f"tokens before naming a label — raise max_tokens for this op"
        )
    snapped = chosen
    if snapped is None:
        chosen = text.strip()
        # The op promises exactly one of the labels, and a later step branches on
        # the answer. Passing an unrecognised value on would decide a branch by
        # accident and say nothing; llm.complete is the op for free-form text.
        raise ValueError(
            f"llm.classify: the model answered {chosen[:80]!r}, which is none of "
            f"the labels ({', '.join(label_list)})"
        )
    out = snapped
    _flag_truncation(usage, "llm.classify")
    return {"ok": True, "op": "llm.classify", "out": out, "type": "text", "log": usage}


async def _step_llm_extract(inputs: List[str], params: dict) -> dict:
    """llm.extract — pull fields from the stdin text as JSON. Param: fields."""
    text_in = "\n".join(inputs).strip()
    if not text_in:
        raise ValueError("llm.extract needs text on stdin")
    fields = params.get("fields")
    if not fields:
        raise ValueError("llm.extract needs ?fields= (comma-separated)")
    field_list = [f.strip() for f in fields.split(",") if f.strip()]
    if not field_list:
        raise ValueError("llm.extract got no usable fields")
    system = ("Extract information from the user's text and return ONLY a JSON object "
              f"with exactly these keys: {', '.join(field_list)}. Use null for any "
              "field not present. No markdown fences, no commentary.")
    text, usage = await complete_qwen_usage(
        [{"role": "user", "content": text_in}], system,
    )
    if not text:
        raise ValueError("llm.extract got an empty completion from qwen")
    _flag_truncation(usage, "llm.extract")
    return {"ok": True, "op": "llm.extract", "out": text, "type": "text", "log": usage}


async def _step_llm_translate(inputs: List[str], params: dict) -> dict:
    """llm.translate — translate the stdin text. Param: to (required). The source language
    is the model's to find out (a `from` parameter went 2026-12-12: nobody set it)."""
    text_in = "\n".join(inputs).strip()
    if not text_in:
        raise ValueError("llm.translate needs text on stdin")
    to = params.get("to")
    if not to:
        raise ValueError("llm.translate needs ?to= (target language)")
    system = (f"Translate the user's text into {to}. "
              "Output only the translation — no preamble, no quotes, no commentary.")
    text, usage = await complete_qwen_usage(
        [{"role": "user", "content": text_in}], system,
    )
    if not text:
        raise ValueError("llm.translate got an empty completion from qwen")
    _flag_truncation(usage, "llm.translate")
    return {"ok": True, "op": "llm.translate", "out": text, "type": "text", "log": usage}


# Cloud LLM ops (Claude) — PERIPHERAL content tasks only. Control-plane
# orchestration stays local (qwen); these are opt-in per-step cloud calls.
# Each logs tokens AND cost_usd (from the MODELS pricing) via result["log"].
async def _step_cloud_complete(inputs: List[str], params: dict) -> dict:
    """cloud.complete — free-form completion via Claude. Prompt from ?prompt= or stdin."""
    prompt = params.get("prompt") or "\n".join(inputs).strip()
    if not prompt:
        raise ValueError("cloud.complete needs a prompt (?prompt= or on stdin)")
    text, usage = await complete_claude_usage(
        [{"role": "user", "content": prompt}],
        params.get("system", "You are a helpful assistant."),
        model_key=params.get("model", "sonnet"),
        # Unset unless the step asks for it: the current models no longer take a
        # sampling parameter, and sending 0.7 by default made every cloud step
        # fail outright.
        temperature=float(params["temperature"]) if params.get("temperature") else None,
        # 16000, not 1024: the Anthropic guidance for non-streaming requests, and
        # a ceiling rather than a spend - a shorter answer costs exactly what it
        # generates. The old 1024 (~750 words) cut prose mid-sentence, the same
        # trap the local path had at 512.
        max_tokens=int(params["max_tokens"]) if params.get("max_tokens") else 16000,
    )
    if not text:
        raise ValueError("cloud.complete got an empty completion from Claude")
    _flag_truncation(usage, "cloud.complete")
    return {"ok": True, "op": "cloud.complete", "out": text, "type": "text", "log": usage}


async def _step_cloud_vision(inputs: List[str], params: dict) -> dict:
    """cloud.vision — ask Claude about an image ref (stdin) -> text answer."""
    import base64
    if not inputs:
        raise ValueError("cloud.vision needs an image ref on stdin")
    path = asset_refs.resolve_ref(inputs[0])
    if not path.is_file():
        raise ValueError(f"image not found for ref {inputs[0]!r} ({path})")
    media_type = mimetypes.guess_type(str(path))[0] or "image/png"
    data = base64.standard_b64encode(path.read_bytes()).decode("ascii")
    query = params.get("query") or "Describe this image in detail."
    text, usage = await complete_claude_usage(
        [{"role": "user", "content": query}],
        "You are a precise vision assistant.",
        model_key=params.get("model", "haiku"),
        image_data={"media_type": media_type, "data": data},
        max_tokens=int(params["max_tokens"]) if params.get("max_tokens") else 1024,
    )
    if not text:
        raise ValueError("cloud.vision got an empty answer from Claude")
    _flag_truncation(usage, "cloud.vision")
    return {"ok": True, "op": "cloud.vision", "out": text, "type": "text", "log": usage}


async def _step_llm_vision(inputs: List[str], params: dict) -> dict:
    """llm.vision — ask the local model about an image ref (stdin) -> text answer.

    The drop-in twin of cloud.vision: same input, same `query`, same output,
    but the picture never leaves the machine. llama-server takes the image as
    an OpenAI-style image_url data URL once it runs with a vision projector
    (LLAMA_ARG_MMPROJ). Thinking is off on purpose: the model would spend the
    whole budget reasoning about the picture and hand back an empty answer.
    """
    import base64
    if not inputs:
        raise ValueError("llm.vision needs an image ref on stdin")
    path = asset_refs.resolve_ref(inputs[0])
    if not path.is_file():
        raise ValueError(f"image not found for ref {inputs[0]!r} ({path})")
    media_type = mimetypes.guess_type(str(path))[0] or "image/png"
    data = base64.standard_b64encode(path.read_bytes()).decode("ascii")
    query = params.get("query") or "Describe this image in detail."
    text, usage = await complete_qwen_usage(
        [{"role": "user", "content": [
            {"type": "text", "text": query},
            {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{data}"}},
        ]}],
        "You are a precise vision assistant.",
        max_tokens=int(params["max_tokens"]) if params.get("max_tokens") else None,
        temperature=float(params["temperature"]) if params.get("temperature") else 0.7,
        think=False,
    )
    if not text:
        raise ValueError("llm.vision got an empty answer - is llama-server running with "
                         "a vision projector (LLAMA_ARG_MMPROJ)?")
    _flag_truncation(usage, "llm.vision")
    return {"ok": True, "op": "llm.vision", "out": text, "type": "text", "log": usage}


def _on(value) -> bool:
    """A switch parameter as a form or a flow file writes it: true/1/yes/on."""
    return str(value).strip().lower() in ("1", "true", "yes", "on")


async def _style_pack(op: str, style: str | None) -> list[str] | None:
    """The reference images of a style pack (volumes/styles/<name>), uploaded for the IPAdapter."""
    style = (style or "").strip()
    if not style:
        return None
    problem = segment_problem(style)
    if problem:
        raise ValueError(f"{op}: style pack name {problem}")
    pack = Path(_STYLES_DIR) / style
    if not pack.is_dir():
        raise ValueError(f"{op}: style pack {style!r} not found under {_STYLES_DIR} "
                         "(is volumes/styles mounted into script-runner?)")
    images = await prepare_style_images_via_api(str(pack), count=4)
    if not images:
        raise ValueError(f"{op}: style pack {style!r} holds no images")
    return images


async def _step_image_generate(inputs: List[str], params: dict) -> dict:
    """image.generate — prompt TEXT -> a generated image ref (ComfyUI).

    Prompt from stdin (an llm step's value) or `?prompt=`. Params: model (the
    registry's default where empty), ratio, size_preset, size, batch_size, testrun=1, seed, steps, cfg,
    negative, style (+ style_weight, style_type), upscale, facedetail.
    """
    prompt = params.get("prompt") or "\n".join(inputs).strip()
    if not prompt:
        raise ValueError("image.generate needs a prompt (on stdin or ?prompt=)")

    def _num(key: str, kind, low=None, high=None):
        # empty = not set: the flow keeps its own value. Out of range is an error
        # rather than a silent clamp: a run that quietly used other settings than
        # the ones written down cannot be repeated.
        if params.get(key) in (None, ""):
            return None
        try:
            value = kind(str(params[key]).replace(",", "."))
        except ValueError:
            raise ValueError(f"image.generate: {key}={params[key]!r} is not a number") from None
        if (low is not None and value < low) or (high is not None and value > high):
            raise ValueError(f"image.generate: {key}={value:g} is outside {low:g}..{high:g}")
        return value

    style_weight = _num("style_weight", float, 0, 1)
    # the model, what it sizes by and its size tier - refused here where the model cannot make it
    model, fmt, tier = pipeline_vocab.image_format(params)
    result = await generate_images(
        prompt,
        flow=model,
        format=fmt,
        image_size=tier,
        batch_size=int(params["batch_size"]) if params.get("batch_size") else None,
        testrun=params.get("testrun") == "1",
        seed=_num("seed", int),
        steps=_num("steps", int, 1, 50),
        cfg=_num("cfg", float, 1, 15),
        negative=params.get("negative") or None,
        style_images=await _style_pack("image.generate", params.get("style")),
        style_weight=style_weight if style_weight is not None else 0.7,
        style_type=params.get("style_type") or "style transfer",
        upscale=_on(params.get("upscale")),
        facedetail=_on(params.get("facedetail")),
    )
    assets = result.get("assets") or []
    if not assets:
        raise ValueError(result.get("error") or "image.generate produced no image")
    ref = asset_refs.ref_for_path(assets[0].path, "comfyui")
    return {"ok": True, "op": "image.generate", "out": ref, "type": "image",
            "prompt": prompt, "count": len(assets),
            "log": {"flow": result.get("flow"), "model": result.get("flow_name"),
                    "seed": result.get("seed"), "count": len(assets),
                    "cost_usd": result.get("cost_usd")}}


async def _step_image_edit(inputs: List[str], params: dict) -> dict:
    """image.edit — an image ref + an instruction -> an edited image ref (ComfyUI).

    The revision primitive: keep the picture, change one thing about it. Distinct
    from re-running image.generate with a richer prompt, which re-rolls the whole
    image — a related rabbit, not the same rabbit in a hat.
    """
    if not inputs:
        raise ValueError("image.edit needs an image ref on stdin")
    src = asset_refs.path_for_ref(inputs[0])
    if not src:
        raise ValueError(f"image.edit: no nginx path for ref {inputs[0]!r}")
    prompt = params.get("prompt")
    if not prompt:
        raise ValueError("image.edit needs a prompt (?prompt=) saying what to change")
    result = await edit_image(
        src,
        prompt,
        flow=params.get("model", "nanban"),
        image_format=params.get("ratio"),
        temperature=float(params["temperature"]) if params.get("temperature") else None,
    )
    assets = result.get("assets") or []
    if not assets:
        raise ValueError(result.get("error") or "image.edit produced no image")
    ref = asset_refs.ref_for_path(assets[0].path, "comfyui")
    return {"ok": True, "op": "image.edit", "out": ref, "type": "image",
            "prompt": prompt, "source": inputs[0],
            "log": {"flow": result.get("flow"), "model": result.get("flow_name"),
                    "source_ref": inputs[0], "cost_usd": result.get("cost_usd")}}


# Style packs live in Pilot's styles volume; script-runner sees them only when
# compose mounts that volume here (read-only is enough).
_STYLES_DIR = os.environ.get("MORA02_STYLES_DIR", "/data/styles")


async def _step_image_render(inputs: List[str], params: dict) -> dict:
    """image.render — a sketch ref + a prompt -> a finished image ref (ComfyUI, local SDXL).

    The lines stay, the prompt decides the look: the sketch goes in as a
    ControlNet constraint, the picture is drawn from scratch against it. Not
    image.edit (keep the picture, change one thing) and not img2img (which
    would keep the pencil grey). Optional style pack = up to four reference
    images through the IPAdapter, the same mechanism the chat's /img uses.
    """
    if not inputs:
        raise ValueError("image.render needs a sketch ref on stdin")
    src = asset_refs.path_for_ref(inputs[0])
    if not src:
        raise ValueError(f"image.render: no nginx path for ref {inputs[0]!r}")
    prompt = params.get("prompt")
    if not prompt:
        raise ValueError("image.render needs a prompt (?prompt=) - the look the sketch should get")

    style = (params.get("style") or "").strip()
    style_images = await _style_pack("image.render", style)

    def _num(key: str, default: float) -> float:
        raw = params.get(key)
        try:
            return float(raw) if raw not in (None, "") else default
        except (TypeError, ValueError):
            raise ValueError(f"image.render: {key} must be a number, got {raw!r}")

    result = await render_sketch(
        src, prompt,
        flow=params.get("model", "concept"),
        strength=_num("strength", 0.7),
        end_percent=_num("end_percent", 0.7),
        control=params.get("control") or "scribble",
        prepare=str(params.get("prepare", "true")).lower() not in ("false", "0", "no", "off"),
        image_format=params.get("ratio") or None,
        seed=int(params["seed"]) if params.get("seed") else None,
        steps=int(params["steps"]) if params.get("steps") else None,
        cfg=float(params["cfg"]) if params.get("cfg") else None,
        style_images=style_images,
        style_weight=_num("style_weight", 0.7),
    )
    assets = result.get("assets") or []
    if not assets:
        raise ValueError(result.get("error") or "image.render produced no image")
    ref = asset_refs.ref_for_path(assets[0].path, "comfyui")
    return {"ok": True, "op": "image.render", "out": ref, "type": "image",
            "prompt": prompt, "source": inputs[0],
            "log": {"flow": result.get("flow"), "model": result.get("flow_name"),
                    "strength": result.get("strength"), "end_percent": result.get("end_percent"),
                    "control": result.get("control"),
                    "format": result.get("format"), "style": style or None,
                    "style_images": len(style_images or ()), "source_ref": inputs[0]}}


async def _step_image_cutout(inputs: List[str], params: dict) -> dict:
    """image.cutout — an image ref -> the subject on a transparent background.

    The mechanical counterpart to image.edit: no model reinterprets the picture,
    a matting model decides per pixel how much of it belongs to the subject. The
    result is a layer, not a new image — usable as an overlay, in a composite, or
    as the foreground plane of a parallax animation.
    """
    if not inputs:
        raise ValueError("image.cutout needs an image ref on stdin")
    src = asset_refs.path_for_ref(inputs[0])
    if not src:
        raise ValueError(f"image.cutout: no nginx path for ref {inputs[0]!r}")
    result = await cutout_image(
        src,
        model=params.get("model", "isnet"),
        device=params.get("device", "CUDA"),
    )
    assets = result.get("assets") or []
    if not assets:
        raise ValueError(result.get("error") or "image.cutout produced no image")
    ref = asset_refs.ref_for_path(assets[0].path, "comfyui")
    return {"ok": True, "op": "image.cutout", "out": ref, "type": "image",
            "source": inputs[0],
            "log": {"flow": result.get("flow"), "model": result.get("model"),
                    "source_ref": inputs[0]}}


async def _step_image_erase(inputs: List[str], params: dict) -> dict:
    """image.erase — an image ref -> the same scene with the subject painted out.

    The counterpart to image.cutout. Run both on one picture and it falls apart
    into two layers: the subject with alpha, and a complete background — the pair
    a parallax animation is built from.
    """
    if not inputs:
        raise ValueError("image.erase needs an image ref on stdin")
    src = asset_refs.path_for_ref(inputs[0])
    if not src:
        raise ValueError(f"image.erase: no nginx path for ref {inputs[0]!r}")
    result = await erase_image(
        src,
        prompt=params.get("prompt", ""),
        model=params.get("model", "isnet"),
        grow=int(params.get("grow", 90)),
        seed=int(params["seed"]) if params.get("seed") else None,
        steps=int(params["steps"]) if params.get("steps") else None,
    )
    assets = result.get("assets") or []
    if not assets:
        raise ValueError(result.get("error") or "image.erase produced no image")
    ref = asset_refs.ref_for_path(assets[0].path, "comfyui")
    return {"ok": True, "op": "image.erase", "out": ref, "type": "image",
            "source": inputs[0],
            "log": {"flow": result.get("flow"), "seed": result.get("seed"),
                    "grow": result.get("grow"), "source_ref": inputs[0]}}


async def _step_image_facefix(inputs: List[str], params: dict) -> dict:
    """image.facefix — an image ref -> the same image with the faces refined."""
    if not inputs:
        raise ValueError("image.facefix needs an image ref on stdin")
    src = asset_refs.path_for_ref(inputs[0])
    if not src:
        raise ValueError(f"image.facefix: no nginx path for ref {inputs[0]!r}")
    result = await facefix_image(
        src,
        prompt=params.get("prompt", ""),
        denoise=float(params["denoise"]) if params.get("denoise") else None,
        seed=int(params["seed"]) if params.get("seed") else None,
        steps=int(params["steps"]) if params.get("steps") else None,
    )
    assets = result.get("assets") or []
    if not assets:
        raise ValueError(result.get("error") or "image.facefix produced no image")
    ref = asset_refs.ref_for_path(assets[0].path, "comfyui")
    return {"ok": True, "op": "image.facefix", "out": ref, "type": "image",
            "source": inputs[0],
            "log": {"flow": result.get("flow"), "seed": result.get("seed"),
                    "source_ref": inputs[0]}}


# Visual-extend ops (Welle 4) — ComfyUI-backed. An input image ref is fed back
# into ComfyUI as a host-less nginx path (path_for_ref), which the uploader
# fetches from the internal nginx-images service. Outputs land in the comfyui
# store (ref_for_path falls back to the bare filename, like image.generate).
# Each logs its seed (+ flow for video) via the generic result["log"] channel.
async def _step_image_upscale(inputs: List[str], params: dict) -> dict:
    """image.upscale — enlarge an image ref (SDXL-Tile + UltraSharp) -> image ref."""
    if not inputs:
        raise ValueError("image.upscale needs an image ref on stdin")
    src = asset_refs.path_for_ref(inputs[0])
    if not src:
        raise ValueError(f"image.upscale: no nginx path for ref {inputs[0]!r}")
    result = await upscale_image(
        src,
        factor=float(params.get("factor", 2)),
        prompt=params.get("prompt", ""),
        denoise=float(params["denoise"]) if params.get("denoise") else None,
        seed=int(params["seed"]) if params.get("seed") else None,
        steps=int(params["steps"]) if params.get("steps") else None,
        cfg=float(params["cfg"]) if params.get("cfg") else None,
    )
    assets = result.get("assets") or []
    if not assets:
        raise ValueError(result.get("error") or "image.upscale produced no image")
    out_ref = asset_refs.ref_for_path(assets[0].path, "comfyui")
    return {"ok": True, "op": "image.upscale", "out": out_ref, "type": "image",
            "url": asset_refs.url_for_ref(out_ref), "log": {"seed": result.get("seed")}}


async def _step_image_expand(inputs: List[str], params: dict) -> dict:
    """image.expand — outpaint an image ref to a larger canvas (FLUX) -> image ref."""
    if not inputs:
        raise ValueError("image.expand needs an image ref on stdin")
    src = asset_refs.path_for_ref(inputs[0])
    if not src:
        raise ValueError(f"image.expand: no nginx path for ref {inputs[0]!r}")
    result = await expand_image(
        src,
        prompt=params.get("prompt", ""),
        target_size=int(params.get("target_size", 1920)),
        feathering=int(params["feathering"]) if params.get("feathering") else None,
        seed=int(params["seed"]) if params.get("seed") else None,
        steps=int(params["steps"]) if params.get("steps") else None,
    )
    assets = result.get("assets") or []
    if not assets:
        raise ValueError(result.get("error") or "image.expand produced no image")
    out_ref = asset_refs.ref_for_path(assets[0].path, "comfyui")
    return {"ok": True, "op": "image.expand", "out": out_ref, "type": "image",
            "url": asset_refs.url_for_ref(out_ref), "log": {"seed": result.get("seed")}}


async def _step_video_generate(inputs: List[str], params: dict) -> dict:
    """video.generate — WAN 2.2 text/image-to-video -> video ref.

    mode: t2v (prompt only), i2v (start image), i2i2v (start+end frames). For
    i2v/i2i2v the start image comes from ?start_image= or, failing that, stdin;
    end image from ?end_image=. Image refs are uploaded to ComfyUI first.
    """
    mode = params.get("mode", "t2v")
    # motion=faithful swaps in the graph whose high-noise pass runs without the
    # 4-step distillation at cfg 3.5: that pass decides camera and movement, and
    # at cfg 1 a prompt has no weight there (a portrait always ended up talking).
    motion = params.get("motion", "fast")
    if motion == "faithful":
        if mode != "i2v":
            raise ValueError("video.generate motion=faithful exists for mode i2v only")
    elif motion != "fast":
        raise ValueError(f"video.generate motion must be fast or faithful, not {motion!r}")
    # t2v -> wan-t2v, i2v -> wan-i2v (faithful: wan-i2v-motion), i2i2v -> wan-i2i2v; the
    # vocabulary names the flow, since its form shows what that flow is built with
    flow = pipeline_vocab.video_flow(mode, motion)
    start_ref = params.get("start_image")
    if mode in ("i2v", "i2i2v") and not start_ref and inputs:
        start_ref = inputs[0]
    end_ref = params.get("end_image")
    prompt = params.get("prompt") or (("\n".join(inputs).strip()) if mode == "t2v" else "")
    if mode == "t2v" and not prompt:
        raise ValueError("video.generate t2v needs a prompt (?prompt= or on stdin)")
    if mode in ("i2v", "i2i2v") and not start_ref:
        raise ValueError(f"video.generate {mode} needs a start_image (?start_image= or on stdin)")
    if mode == "i2i2v" and not end_ref:
        raise ValueError("video.generate i2i2v needs an end_image (?end_image=)")
    start_fn = await upload_image_url_to_comfyui(asset_refs.path_for_ref(start_ref)) if start_ref else None
    end_fn = await upload_image_url_to_comfyui(asset_refs.path_for_ref(end_ref)) if end_ref else None
    # length counts FRAMES (17-201), not seconds: a "4" meant as seconds gave
    # a one-frame clip. Wan keeps 4n+1 frames, so snap down to that grid.
    length = None
    if params.get("length"):
        length = int(params["length"])
        if not 17 <= length <= 201:
            raise ValueError(f"video.generate length={length}: frames, not seconds - "
                             "17 to 201 (30 fps: 121 frames = 4 s)")
        length = 4 * ((length - 1) // 4) + 1
    fmt = (params.get("size") or "").strip().lower()
    if fmt and not re.fullmatch(r"\d{3,4}x\d{3,4}", fmt):
        # the named formats are image sizes (landscape = 1152x768), far beyond
        # what the video flows are built for; a video names its size outright
        raise ValueError(f"video.generate size={fmt!r}: write WIDTHxHEIGHT, e.g. 832x480")
    if not fmt and params.get("ratio"):
        # a ratio names one of the sizes the flows are built for, the size preset says
        # which; exact pixels (size) win. Without a ratio the flow keeps its own size: the
        # preset alone must not decide, it always arrives (the runner fills in the
        # vocabulary's default), and a flow saved before ratios existed has to run as it did
        try:
            fmt = pipeline_vocab.video_size(params.get("ratio"), params.get("size_preset"))
        except KeyError as e:
            raise ValueError(f"video.generate: no size for ratio={params.get('ratio')!r}, "
                             f"size_preset={params.get('size_preset')!r}") from e
    result = await generate_video(
        prompt or "",
        flow=flow,
        length=length,
        fps=int(params["fps"]) if params.get("fps") else None,
        seed=int(params["seed"]) if params.get("seed") else None,
        start_image=start_fn,
        end_image=end_fn,
        format=fmt or None,
        steps=int(params["steps"]) if params.get("steps") else None,
        negative=params.get("negative") or None,
    )
    assets = result.get("assets") or []
    if not assets:
        raise ValueError(result.get("error") or "video.generate produced no video")
    # ComfyUI writes videos into a "video/" subfolder; asset.id carries the
    # store-relative path *including* that subfolder, so build the ref from it.
    # (ref_for_path's basename fallback would drop the subfolder, leaving a ref
    # that resolves nowhere — videos differ from images, which have no subfolder.)
    out_ref = asset_refs.make_ref("comfyui", assets[0].id)
    return {"ok": True, "op": "video.generate", "out": out_ref, "type": "video",
            "url": asset_refs.url_for_ref(out_ref),
            "log": {"seed": result.get("seed"), "flow": result.get("flow"), "length": length}}


async def _step_video_last_frame(inputs: List[str], params: dict) -> dict:
    """video.last_frame — extract a video's last (or first) frame as an image ref.

    Chains i2v videos: each new video starts from the prior video's final frame, so a
    continuous motion sequence grows one clip at a time. Input: one video ref on stdin.
    Param: position (last|first). The frame lands in the clipper store (writable and
    nginx-served, so it can feed video.generate's start_image). ffmpeg runs off the
    event loop.
    """
    if not inputs:
        raise ValueError("video.last_frame needs a video ref on stdin")
    in_ref = inputs[0]
    video_path = asset_refs.resolve_ref(in_ref)
    if not video_path.is_file():
        raise ValueError(f"video.last_frame: video not found for ref {in_ref!r}")
    position = params.get("position", "last")
    out_name = f"frame_{uuid.uuid4().hex[:8]}.png"
    out_path = asset_refs.store_root("clipper") / out_name
    await asyncio.to_thread(extract_frame, str(video_path), str(out_path), position)
    out_ref = asset_refs.make_ref("clipper", out_name)
    return {"ok": True, "op": "video.last_frame", "out": out_ref, "type": "image",
            "url": asset_refs.url_for_ref(out_ref)}


async def _step_music_generate(inputs: List[str], params: dict) -> dict:
    """music.generate — ACE-Step 1.5 tags(+optional lyrics)-to-music -> audio ref.

    Tags come from ?prompt= or stdin; lyrics from ?lyrics= (empty = instrumental).
    All ACE-Step controls are exposed as params (duration, bpm, key, time_signature,
    language, steps, seed, cfg_scale, temperature, top_p, top_k, min_p). An optional
    ref_audio (asset ref) is uploaded to ComfyUI first for reference-timbre transfer.
    Output lands in the "comfyui" store under the "music/" subfolder — the ref is
    built from asset.id (which includes that subfolder), like video.generate.
    """
    tags = params.get("prompt") or ("\n".join(inputs).strip() if inputs else "")
    lyrics = params.get("lyrics", "")
    if not tags and not lyrics:
        raise ValueError("music.generate needs tags (?prompt= or on stdin) or ?lyrics=")

    ref_audio = params.get("ref_audio")
    ref_fn = None
    if ref_audio:
        ref_fn = (await upload_image_url_to_comfyui(asset_refs.path_for_ref(ref_audio))
                  if ref_audio.startswith("asset://") else ref_audio)

    def _i(k):
        return int(params[k]) if params.get(k) else None

    def _f(k):
        return float(params[k]) if params.get(k) else None

    result = await generate_music(
        tags,
        lyrics=lyrics,
        duration=_i("duration"),
        bpm=_i("bpm"),
        steps=_i("steps"),
        seed=_i("seed"),
        top_k=_i("top_k"),
        key=params.get("key"),
        # written as a person writes it ("4/4"), handed on as the beats per bar
        time_signature=pipeline_vocab.MUSIC_TIME_SIGNATURES.get(ts, ts) if (ts := params.get("time_signature")) else None,
        language=params.get("language"),
        cfg_scale=_f("cfg_scale"),
        temperature=_f("temperature"),
        top_p=_f("top_p"),
        min_p=_f("min_p"),
        ref_audio=ref_fn,
    )
    assets = result.get("assets") or []
    if not assets:
        raise ValueError(result.get("error") or "music.generate produced no audio")
    out_ref = asset_refs.make_ref("comfyui", assets[0].id)
    return {"ok": True, "op": "music.generate", "out": out_ref, "type": "audio",
            "url": asset_refs.url_for_ref(out_ref),
            "log": {"seed": result.get("seed"), "flow": result.get("flow")}}


async def _step_notify_image(inputs: List[str], params: dict) -> dict:
    """notify.image — push an image ref to a chat (Signal) for human review, then
    pass the SAME ref through unchanged so the chain continues.

    Input: one image ref on stdin. Params: target (E.164; or env
    MORA02_SIGNAL_TARGET), channel (default "signal"), message (optional caption).
    The media file is sent by `openclaw message send --media` from *inside* the
    gateway container, so the resolved path must exist there too — mount the store
    identically in mora02-openclaw (same path this container resolves to).
    """
    if not inputs:
        raise ValueError("notify.image needs an image ref on stdin")
    ref = inputs[0]
    path = asset_refs.resolve_ref(ref)
    if not path.is_file():
        raise ValueError(f"image not found for ref {ref!r} ({path})")
    target = params.get("target") or os.environ.get("MORA02_SIGNAL_TARGET")
    if not target:
        raise ValueError("notify.image needs a target (?target= or MORA02_SIGNAL_TARGET)")
    try:
        await notify(
            params.get("channel", "signal"),
            target,
            params.get("message", ""),
            media=str(path),
        )
    except NotifyError as e:
        raise ValueError(f"signal send failed: {e}")
    return {"ok": True, "op": "notify.image", "out": ref, "type": "image"}


# Extension → wire type, for tagging a passed-through media ref in notify.


async def _step_notify(inputs: List[str], params: dict) -> dict:
    """notify — send the previous step's output (type-aware) to a chat, no pause;
    pass the input through unchanged so the chain continues.

    Generalizes notify.image: an ``asset://`` ref on stdin is resolved to a file
    and sent as ``media`` (image/video/audio — whatever it is); any other stdin
    value is sent as the message text. Params: channel (default "signal";
    "email" goes over SMTP instead of the gateway), target (E.164 number or
    mail address; falls back to env MORA02_<CHANNEL>_TARGET, e.g.
    MORA02_SIGNAL_TARGET, MORA02_EMAIL_TARGET), message (caption / extra text),
    title, link. A media file for a chat channel is sent by the gateway
    container, so its store must be mounted there at the same resolved path;
    for mail it is attached from here.
    """
    channel = params.get("channel", "signal")
    target_env = f"MORA02_{channel.upper()}_TARGET"
    target = params.get("target") or os.environ.get(target_env)
    if not target:
        raise ValueError(f"notify needs a target (?target= or {target_env})")

    # stdin reaches a step split into LINES (see the step endpoint). An asset ref
    # is a single line, so inputs[0] identifies it — but a text value must be
    # rejoined, or only its first paragraph would travel on.
    incoming = inputs[0] if inputs else ""
    media, more = None, []
    wire = "text"
    if incoming.startswith("asset://"):
        files = []
        for ref in [x for x in inputs if x.startswith("asset://")]:   # a step before may have made several
            path = asset_refs.resolve_ref(ref)
            if not path.is_file():
                raise ValueError(f"file not found for ref {ref!r} ({path})")
            files.append(path)
        media, *more = [str(p) for p in files]
        wire = asset_refs.wire_type(files[0].suffix)
        message = params.get("message", "")
        passthrough = "\n".join(inputs).strip()
    else:
        # A text value (or nothing) on stdin: send as the message body, optionally
        # prefixed by ?message=.
        passthrough = "\n".join(inputs).strip()
        message = "\n".join(p for p in (params.get("message"), passthrough) if p)
        if not message:
            raise ValueError("notify needs media on stdin or a message")

    try:
        await notify(
            params.get("channel", "signal"),
            target,
            message,
            title=params.get("title"),
            link=params.get("link"),
            media=media,
        )
        for extra in more:   # the words went with the first
            await notify(params.get("channel", "signal"), target, "", title=params.get("title"), media=extra)
    except NotifyError as e:
        raise ValueError(f"notify send failed: {e}")
    # Passthrough: emit exactly what came in so the chain continues.
    return {"ok": True, "op": "notify", "out": passthrough, "type": wire}


async def _step_clip_generate(inputs: List[str], params: dict) -> dict:
    """clip.generate — assemble input image/video refs into one MP4 (Ken-Burns).

    Inputs: one or more asset refs on stdin (newline-separated). Params:
    ratio, size_preset, size, durations, animation (passed to media.create_clip). Output lands
    in the "clipper" store. The blocking ffmpeg work runs in a worker thread.
    """
    if not inputs:
        raise ValueError("clip.generate needs at least one input ref on stdin")
    input_paths = [asset_refs.resolve_ref(r) for r in inputs if r.strip()]
    # `size` wins; without it ratio and preset make the pixels. A former one-word
    # resolution (story, 4k) can still arrive in `size`, from a run-time value.
    size = (params.get("size") or "").strip().lower()
    if size in pipeline_vocab.CLIP_PRESETS:
        size = pipeline_vocab.clip_size(params.get("ratio"), size)
    elif size in ("square", "story", "reels", "landscape", "portrait"):
        size = pipeline_vocab.clip_size({"story": "portrait", "reels": "portrait"}.get(size, size), params.get("size_preset"))
    elif size and not re.fullmatch(r"\d{2,4}x\d{2,4}", size):
        # the clipper falls back to 1920x1080 on anything it cannot read, without a word
        raise ValueError(f"clip.generate size={size!r}: write WIDTHxHEIGHT, e.g. 1280x720")
    resolution = size or pipeline_vocab.clip_size(params.get("ratio"), params.get("size_preset"))
    out_store = "clipper"
    out_path = step_out_path(out_store, params.get("name"), f"pipe_{uuid.uuid4().hex[:8]}.mp4")
    out_name = out_path.name
    clip = await asyncio.to_thread(
        create_clip,
        input_paths,
        out_path,
        resolution=resolution,
        durations=params.get("durations", "4"),
        animation=params.get("animation", "pan"),
        in_order=True,   # the refs come in the order the flow wires them
    )
    # Optional soundtrack: lay a resolved audio ref (e.g. a music.generate output)
    # over the assembled clip as its music track, cut to the clip length.
    soundtrack = params.get("soundtrack")
    if soundtrack and str(soundtrack).startswith("asset://"):
        audio_path = asset_refs.resolve_ref(soundtrack)
        if not audio_path.is_file():
            raise ValueError(f"clip.generate: soundtrack not found for ref {soundtrack!r}")
        muxed = step_out_path(out_store, None, f"snd_{out_name}")
        await asyncio.to_thread(mux_audio, clip.path, audio_path, muxed)
        out_ref = asset_refs.ref_for_path(muxed, out_store)
    else:
        out_ref = asset_refs.ref_for_path(clip.path, out_store)
    return {"ok": True, "op": "clip.generate",
            "out": out_ref, "type": "video", "url": asset_refs.url_for_ref(out_ref)}


# Media-finish ops (Welle 3). Each produces a finished media asset ref in its
# own store; blocking encode/render work runs in a worker thread (asyncio.to_thread).
async def _step_text_overlay(inputs: List[str], params: dict) -> dict:
    """text.overlay — render text onto a flat-color background -> image ref.

    Text from ?text= or stdin (an llm step's value). Output lands in the "typer"
    store. Params: size, template, font, fontsize, layout (see media.create_text_frame).
    """
    text = params.get("text") or "\n".join(inputs).strip()
    if not text:
        raise ValueError("text.overlay needs text (?text= or on stdin)")
    out_store = "typer"
    out_path = step_out_path(out_store, params.get("name"), f"txt_{uuid.uuid4().hex[:8]}.png")
    asset = await asyncio.to_thread(
        create_text_frame, text, out_path,
        size=params.get("size", "1080x1080"),
        template=params.get("template", "dark"),
        font=params.get("font", "bold"),
        fontsize=params.get("fontsize", "medium"),
        layout=params.get("layout", "left"),
    )
    out_ref = asset_refs.ref_for_path(asset.path, out_store)
    return {"ok": True, "op": "text.overlay",
            "out": out_ref, "type": "image", "url": asset_refs.url_for_ref(out_ref)}


async def _step_gif_create(inputs: List[str], params: dict) -> dict:
    """gif.create — animate one or more image refs into an animated GIF -> ref.

    Inputs: image refs on stdin (newline-separated). Output lands in the "gifer"
    store. Params: durations (per-frame seconds), quality, size.
    """
    if not inputs:
        raise ValueError("gif.create needs at least one image ref on stdin")
    input_paths = [asset_refs.resolve_ref(r) for r in inputs if r.strip()]
    out_store = "gifer"
    out_path = step_out_path(out_store, params.get("name"), f"gif_{uuid.uuid4().hex[:8]}.gif")
    asset = await asyncio.to_thread(
        create_gif, input_paths, out_path,
        params.get("durations", "1"),
        quality=params.get("quality", "medium"),
        size=params.get("size"),
        in_order=True,   # the refs come in the order the flow wires them
    )
    out_ref = asset_refs.ref_for_path(asset.path, out_store)
    return {"ok": True, "op": "gif.create",
            "out": out_ref, "type": "video", "url": asset_refs.url_for_ref(out_ref)}


async def _step_tts_speak(inputs: List[str], params: dict) -> dict:
    """tts.speak — synthesize speech from text -> audio ref.

    Text from ?text= or stdin. The TTS library writes into its own output dir
    (the "tts" store). Params: language, voice, format, engine (->engine_pref), speed.
    """
    text = params.get("text") or "\n".join(inputs).strip()
    if not text:
        raise ValueError("tts.speak needs text (?text= or on stdin)")
    asset = await asyncio.to_thread(
        tts_lib.generate, text,
        language=params.get("language", "en"),
        voice=params.get("voice") or None,  # empty enum choice -> auto by language
        format=params.get("format", "wav"),
        engine_pref=params.get("engine", "auto"),
        speed=float(params["speed"]) if params.get("speed") else 1.0,
    )
    out_ref = asset_refs.ref_for_path(asset.path, "tts")
    return {"ok": True, "op": "tts.speak",
            "out": out_ref, "type": "audio", "url": asset_refs.url_for_ref(out_ref)}


def _walk_path(data, path: str):
    """Follow a dotted path into parsed JSON. Raises ValueError naming where it stopped."""
    current = data
    walked: list[str] = []
    for part in path.split("."):
        where = ".".join(walked) or "the top level"
        walked.append(part)
        if isinstance(current, list):
            try:
                index = int(part)
            except ValueError:
                raise ValueError(
                    f"{where} is a list of {len(current)}, so {part!r} has to be a "
                    "number (0 is the first, -1 the last)"
                )
            try:
                current = current[index]
            except IndexError:
                raise ValueError(
                    f"{where} has {len(current)} entries, so there is no {part!r}"
                )
        elif isinstance(current, dict):
            if part not in current:
                have = ", ".join(list(current)[:8]) or "nothing"
                raise ValueError(f"{where} has no {part!r} — it has: {have}")
            current = current[part]
        else:
            raise ValueError(
                f"{where} is a plain value, so {part!r} cannot be looked up inside it"
            )
    return current


async def _step_data_pick(inputs: List[str], params: dict) -> dict:
    """data.pick — take one value out of an earlier step's JSON.

    The missing joint between ops that EMIT a structure and ops that want single
    values: stock.search returns a list of hits while stock.download wants a
    source and a url, db.insert returns a row while db.get wants its id. Without
    this, those pairs could not be wired at all - the values had to be copied out
    by hand.

    Params: path (dotted, list indices as numbers: ``results.0.url``, ``-1`` for
    the last entry), default (what to emit when the path is not there; without
    it a missing path is an error, because a silently empty value is how a later
    step ends up working on nothing).
    """
    raw = "\n".join(inputs).strip()
    if not raw:
        raise ValueError("data.pick needs JSON on stdin (an earlier step's output)")
    path = params.get("path")
    if not path:
        raise ValueError("data.pick needs ?path= (e.g. results.0.url)")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"data.pick: stdin is not JSON ({e}); got {raw[:80]!r}")

    try:
        value = _walk_path(data, path)
    except ValueError as e:
        if "default" in params:
            return {"ok": True, "op": "data.pick", "out": params["default"], "type": "text",
                    "log": {"path": path, "used_default": True, "why": str(e)}}
        raise ValueError(f"data.pick: {e}")

    # A scalar travels as itself; a branch travels as JSON, so it can be handed on
    # to another data.pick or into db.insert.
    out = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return {"ok": True, "op": "data.pick", "out": out, "type": "text",
            "log": {"path": path, "picked_type": type(value).__name__}}


# Generic table CRUD ops (Welle 5) — thin pipeline wrappers over mora02_core.db.
# Each returns a JSON string on stdout so results chain as values; reads take
# params, writes take their row data from ?data= or stdin (a prior step's JSON).
def _json_from(params: dict, inputs: List[str], key: str = "data"):
    raw = params.get(key) or "\n".join(inputs).strip()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"invalid JSON for {key!r}: {e}")


async def _step_db_query(inputs: List[str], params: dict) -> dict:
    """db.query — list rows of a table (optional filter/order/size) as JSON."""
    table = params.get("table")
    if not table:
        raise ValueError("db.query needs ?table=")
    filt = None
    if params.get("filter"):   # a flow written before the three filter parameters: a line of JSON
        try:
            filt = json.loads(params["filter"])
        except json.JSONDecodeError as e:
            raise ValueError(f"invalid filter JSON: {e}")
    field = params.get("filter_field")
    if field:
        op = params.get("filter_op") or "equal"
        value = params.get("filter_value")
        if op in ("empty", "not_empty"):
            value = ""   # these two ask about the field alone
        elif value in (None, ""):
            raise ValueError(f"db.query: the filter on {field!r} ({op}) needs a value")
        elif op == "equal" and str(value).strip().lower() in ("true", "false"):
            value = str(value).strip().lower() == "true"   # a yes/no field: db_api compares it as a boolean
        key = field if isinstance(value, bool) else f"{field}__{op}"
        filt = {**(filt or {}), key: value}
    rows = await db_api.query(
        table, filter=filt, order_by=params.get("order_by"),
        size=int(params.get("size", 50)),
        all_pages=_on(params.get("all_pages")),
    )
    return {"ok": True, "op": "db.query", "type": "text",
            "out": json.dumps(rows, ensure_ascii=False), "log": {"rows": len(rows)}}


async def _step_db_get(inputs: List[str], params: dict) -> dict:
    """db.get — fetch one row by id as JSON."""
    table, rid = params.get("table"), params.get("row_id")
    if not table or not rid:
        raise ValueError("db.get needs ?table= and ?row_id=")
    row = await db_api.get(table, int(rid))
    # A row that is not there is not a green step: the next step would read
    # "null" and fail on it, blaming itself. The library raises DbError when the
    # database could not answer at all, which the step funnel records as a
    # failed step with the reason (review 3, 2026-09-04).
    if row is None:
        raise ValueError(f"db.get: no row {rid} in {table!r}")
    return {"ok": True, "op": "db.get", "type": "text",
            "out": json.dumps(row, ensure_ascii=False)}


async def _step_db_insert(inputs: List[str], params: dict) -> dict:
    """db.insert — create a row from ?data= or stdin JSON; returns the row."""
    table = params.get("table")
    if not table:
        raise ValueError("db.insert needs ?table=")
    data = _json_from(params, inputs)
    if not isinstance(data, dict):
        raise ValueError("db.insert needs JSON field values (?data= or on stdin)")
    row = await db_api.insert(table, data)
    return {"ok": True, "op": "db.insert", "type": "text",
            "out": json.dumps(row, ensure_ascii=False)}


async def _step_db_update(inputs: List[str], params: dict) -> dict:
    """db.update — patch a row by id from ?data= or stdin JSON."""
    table, rid = params.get("table"), params.get("row_id")
    if not table or not rid:
        raise ValueError("db.update needs ?table= and ?row_id=")
    data = _json_from(params, inputs)
    if not isinstance(data, dict):
        raise ValueError("db.update needs JSON field values (?data= or on stdin)")
    row = await db_api.update(table, int(rid), data)
    if row is None:
        raise ValueError(f"db.update: no row {rid} in {table!r}")
    return {"ok": True, "op": "db.update", "type": "text",
            "out": json.dumps(row, ensure_ascii=False)}


async def _step_db_delete(inputs: List[str], params: dict) -> dict:
    """db.delete — delete a row by id."""
    table, rid = params.get("table"), params.get("row_id")
    if not table or not rid:
        raise ValueError("db.delete needs ?table= and ?row_id=")
    if not await db_api.delete(table, int(rid)):
        raise ValueError(f"db.delete: no row {rid} in {table!r}")
    return {"ok": True, "op": "db.delete", "type": "text",
            "out": json.dumps({"deleted": True})}


async def _step_db_list_fields(inputs: List[str], params: dict) -> dict:
    """db.list_fields — the table's field schema as JSON."""
    table = params.get("table")
    if not table:
        raise ValueError("db.list_fields needs ?table=")
    fields = await db_api.list_fields(table)
    return {"ok": True, "op": "db.list_fields", "type": "text",
            "out": json.dumps(fields, ensure_ascii=False)}


# Web + stock ops (Welle 6). The searching and reading themselves live in
# mora02_core.web -- the agent layer's MCP surface needs the same two calls, and
# that module is imported BY this one, so it cannot import back. Logic once
# (ADR-011); what stays here is the step contract around it.


async def _step_web_search(inputs: List[str], params: dict) -> dict:
    """web.search — query the local SearXNG; returns top results as JSON text."""
    query = params.get("query") or "\n".join(inputs).strip()
    if not query:
        raise ValueError("web.search needs a query (?query= or on stdin)")
    try:
        found = await web.search(query, categories=",".join(c.strip() for c in params.get("categories", "general").split(",") if c.strip()),
                                 limit=int(params["limit"]) if params.get("limit") else 8)
    except web.WebError as e:
        raise ValueError(str(e)) from e
    return {"ok": True, "op": "web.search", "type": "text",
            "out": json.dumps(found, ensure_ascii=False),
            "log": {"results": len(found["results"])}}


async def _step_web_fetch(inputs: List[str], params: dict) -> dict:
    """web.fetch — fetch a URL and return its readable text (HTML stripped, capped)."""
    url = params.get("url") or "\n".join(inputs).strip()
    if not url:
        raise ValueError("web.fetch needs a url (?url= or on stdin)")
    try:
        page = await web.fetch(url, max_chars=int(params.get("max_chars") or 20000))
    except web.WebError as e:
        raise ValueError(str(e)) from e
    # The step's log keeps the shape the run log and the Runs view already read,
    # truncation flag and hint included.
    text = page.pop("text")
    return {"ok": True, "op": "web.fetch", "type": "text", "out": text, "log": page}


async def _stock_search(source: str, query: str, count: int, orientation: str) -> list:
    """Search Pexels/Pixabay; returns [{id, thumbnail, url, photographer, ...}]."""
    import urllib.parse
    q = urllib.parse.quote(query)
    async with httpx.AsyncClient(timeout=15.0) as client:
        if source == "pexels":
            if not PEXELS_API_KEY:
                raise ValueError("stock.search pexels: PEXELS_API_KEY not set")
            url = f"https://api.pexels.com/v1/search?query={q}&per_page={count}&orientation={orientation}"
            resp = await client.get(url, headers={"Authorization": PEXELS_API_KEY})
            resp.raise_for_status()
            return [
                {"id": str(p["id"]),
                 "thumbnail": p["src"].get("medium", p["src"].get("small")),
                 "url": p["src"].get("original", p["src"].get("large2x")),
                 "photographer": p.get("photographer", "Unknown"),
                 "width": p.get("width"), "height": p.get("height")}
                for p in resp.json().get("photos", [])
            ]
        if source == "pixabay":
            if not PIXABAY_API_KEY:
                raise ValueError("stock.search pixabay: PIXABAY_API_KEY not set")
            omap = {"landscape": "horizontal", "portrait": "vertical", "square": "all"}
            o = omap.get(orientation, "horizontal")
            url = (f"https://pixabay.com/api/?key={PIXABAY_API_KEY}&q={q}&per_page={max(3, count)}"   # fewer than 3 is refused
                   f"&orientation={o}&image_type=photo&safesearch=true")
            resp = await client.get(url)
            resp.raise_for_status()
            return [
                {"id": str(h["id"]),
                 "thumbnail": h.get("webformatURL", h.get("previewURL")),
                 "url": h.get("fullHDURL") or h.get("largeImageURL") or h.get("webformatURL"),
                 "photographer": h.get("user", "Unknown"),
                 "width": h.get("imageWidth"), "height": h.get("imageHeight")}
                for h in resp.json().get("hits", [])[:count]
            ]
    raise ValueError(f"unknown stock source {source!r}")


async def _save_stock(client: httpx.AsyncClient, source: str, image_url: str, image_id: str) -> tuple[str, int]:
    """Fetch one stock photo into the 'stock' store; returns (ref, bytes)."""
    resp = await client.get(image_url, headers={"User-Agent": "Mozilla/5.0 (mora02 pipeline)"})
    resp.raise_for_status()
    ctype = resp.headers.get("content-type", "")
    ext = ".png" if "png" in ctype else (".webp" if "webp" in ctype else ".jpg")
    out_name = f"stock_{step_segment(source, 'source')}_{step_segment(image_id, 'image_id')}{ext}"
    out_path = step_out_path("stock", out_name, out_name)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    await asyncio.to_thread(out_path.write_bytes, resp.content)
    return asset_refs.make_ref("stock", out_name), len(resp.content)


async def _step_stock_search(inputs: List[str], params: dict) -> dict:
    """stock.search — search Pexels/Pixabay and bring the photos: one image ref per line.

    It used to hand on the list of hits as JSON, so a flow that searched for
    pictures ended with their addresses. Who took them and where they came from
    stands in the step's log (`photos`).
    """
    query = params.get("query") or "\n".join(inputs).strip()
    if not query:
        raise ValueError("stock.search needs a query (?query= or on stdin)")
    source = params.get("source", "pexels")
    count = int(params.get("count") or 5)
    if not 1 <= count <= 20:
        raise ValueError(f"stock.search: count={count} is outside 1..20")
    hits = await _stock_search(source, query, count, params.get("orientation", "landscape"))
    if not hits:
        raise ValueError(f"stock.search: {source} has no photo for {query!r}")
    async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
        got = await asyncio.gather(*(_save_stock(client, source, h["url"], h["id"]) for h in hits),
                                   return_exceptions=True)
    # One photo that does not come is no reason to lose the others; it is named in the log.
    kept = [(h, g) for h, g in zip(hits, got) if not isinstance(g, BaseException)]
    missed = [f"{h['id']}: {type(g).__name__}" for h, g in zip(hits, got) if isinstance(g, BaseException)]
    if not kept:
        raise ValueError(f"stock.search: none of {len(hits)} photos could be downloaded ({missed[0]})")
    refs = [ref for _, (ref, _) in kept]
    log = {"source": source, "results": len(refs), "bytes": sum(n for _, (_, n) in kept),
           "photos": [{"ref": ref, "id": h["id"], "url": h["url"], "photographer": h["photographer"]}
                      for h, (ref, _) in kept]}
    if missed:
        log["missed"] = missed
    return {"ok": True, "op": "stock.search", "out": "\n".join(refs), "type": "image",
            "url": asset_refs.url_for_ref(refs[0]), "log": log}


async def _step_stock_download(inputs: List[str], params: dict) -> dict:
    """stock.download — download a stock image into the 'stock' store -> image ref."""
    source = params.get("source")
    image_url = params.get("image_url")
    if not source or not image_url:
        raise ValueError("stock.download needs ?source= and ?image_url=")
    async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
        out_ref, size = await _save_stock(client, source, image_url, params.get("image_id") or uuid.uuid4().hex[:8])
    return {"ok": True, "op": "stock.download", "out": out_ref, "type": "image",
            "url": asset_refs.url_for_ref(out_ref), "log": {"source": source, "bytes": size}}


# Step registry. Every handler is async (see section header). New ops land here.
async def _step_llm_switch(inputs: List[str], params: dict) -> dict:
    """llm.switch — swap the active local LLM (llama.cpp profile), like the Pilot
    model switcher, then pass stdin through unchanged so the chain continues.

    Reuses the file-mailbox switcher (the same path the Pilot button and
    POST /llm/switch use): a request file is written, a root host unit performs
    the docker profile swap, and we block until it reports done (~10-20s). The
    switch is GLOBAL and persistent — it changes the model for the whole box, not
    just this pipeline; there is no auto switch-back (place a second llm.switch to
    restore). Param: profile (required; validated against the catalog here and
    against the vocab enum at compile time).
    """
    profile = params.get("profile")
    if not profile:
        raise ValueError("llm.switch needs a profile (?profile=)")
    if profile not in llm_valid_profile_names():
        raise ValueError(
            f"llm.switch: unknown profile {profile!r}; "
            f"valid: {sorted(llm_valid_profile_names())}"
        )
    # switch_profile_blocking polls with time.sleep — run it off the event loop.
    # The host answers with {ok, message}; a refusal (VRAM pre-flight) came back
    # as a normal response and this step said ok - a flow ended on the small
    # model with the run log claiming the big one was restored. Read the verdict.
    # The usual refusal is ComfyUI still holding a video model, so on
    # "insufficient VRAM" release ComfyUI's cache once and ask again.
    result = await _llm_switch_verdict(profile)
    if not result.get("ok") and "insufficient VRAM" in str(result.get("message", "")):
        await _comfyui_free_vram()
        result = await _llm_switch_verdict(profile)
    if not result.get("ok"):
        raise ValueError(f"llm.switch refused: {str(result.get('message', result))[:300]}")
    # Passthrough: emit exactly what came in so the chain continues. stdin
    # arrives split into lines, so rejoin — a ref survives either way, a text
    # value would otherwise lose everything after its first paragraph.
    incoming = "\n".join(inputs).strip()
    return {"ok": True, "op": "llm.switch", "out": incoming, "type": "any"}


async def _llm_switch_verdict(profile: str) -> dict:
    """Submit a profile switch and return the host's response dict (ok, message)."""
    try:
        return await asyncio.to_thread(llm_switch_blocking, profile, 120.0)
    except LLMSwitchError as e:
        raise ValueError(f"llm.switch failed: {e}")


async def _comfyui_free_vram() -> None:
    """Ask ComfyUI to unload its cached models (the dashboard's FREE GPU MEMORY).

    Best effort: a failure here only means the switch is asked again with the
    same VRAM, and its own refusal is the error that reaches the run log.
    """
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            await client.post("http://comfyui:8188/free",
                              json={"unload_models": True, "free_memory": True})
        await asyncio.sleep(2)  # the driver needs a moment to hand the memory back
    except Exception as e:  # noqa: BLE001 - see docstring
        logging.getLogger(__name__).warning("llm.switch: could not free ComfyUI VRAM: %s", e)


_LINKEDIN_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                  ".gif": "image/gif", ".webp": "image/webp"}


async def _step_publish_linkedin(inputs: List[str], params: dict) -> dict:
    """publish.linkedin — post an image (from a stdin ref) or text to LinkedIn.

    An asset:// ref on stdin is resolved to its file and posted as an image share;
    without a ref it is a text-only post. Caption from ?text= (often a
    {"from": <llm step>} ref). Token + default author come from the environment
    (MORA02_LINKEDIN_TOKEN / MORA02_LINKEDIN_AUTHOR). Returns the post URL. This has
    a REAL side effect: it publishes publicly. The AP-flow's gate/Baserow-writeback
    are composed in the pipeline (review + db.update), not baked into this op.
    """
    # An asset ref is one line; post text is not. Keep the first line for the
    # ref check, but use the whole input as the text body.
    incoming = inputs[0] if inputs else ""
    body_text = "\n".join(inputs).strip()
    # A run started by the scheduler has no earlier step to put the picture on
    # stdin; it hands the ref in through ?media= (from the run's args). stdin
    # keeps precedence, so a wired chain behaves as before.
    if not incoming.startswith("asset://") and str(params.get("media", "")).startswith("asset://"):
        incoming = params["media"]
        body_text = ""
    image_bytes = None
    image_mime = "image/png"
    if incoming.startswith("asset://"):
        path = asset_refs.resolve_ref(incoming)
        if not path.is_file():
            raise ValueError(f"publish.linkedin: image not found for ref {incoming!r}")
        image_bytes = path.read_bytes()
        image_mime = _LINKEDIN_MIME.get(path.suffix.lower(), "image/png")

    text = params.get("text") or ("" if incoming.startswith("asset://") else body_text)
    author = params.get("author") or os.environ.get("MORA02_LINKEDIN_AUTHOR")
    token = os.environ.get("MORA02_LINKEDIN_TOKEN")
    if not token:
        raise ValueError("publish.linkedin needs MORA02_LINKEDIN_TOKEN in the environment")
    if not author:
        raise ValueError("publish.linkedin needs an author (?author= or MORA02_LINKEDIN_AUTHOR)")
    if not text and image_bytes is None:
        raise ValueError("publish.linkedin needs ?text= or an image ref on stdin")

    try:
        result = await post_to_linkedin(
            token=token, author=author, text=text or "",
            image_bytes=image_bytes, image_mime=image_mime,
            visibility=params.get("visibility", "PUBLIC"),
        )
    except LinkedInError as e:
        raise ValueError(f"publish.linkedin failed: {e}")
    return {"ok": True, "op": "publish.linkedin", "out": result["post_url"],
            "type": "text", "log": {"post_id": result["post_id"]}}


# PixelText 3D typography. Unlike the other media ops (which call a mora02_core
# lib), this one POSTs to the standalone blender-worker service (GPU render),
# mirroring the reference caller apps/pilot/bot_bridge.py::call_pixeltext.
BLENDER_WORKER_URL = "http://blender-worker:8097"


async def _step_pixeltext_render(inputs: List[str], params: dict) -> dict:
    """pixeltext.render — 3D pixel-cube text animation via the Blender worker.

    Text from ?text= or stdin. In multi mode the text is split on '/' into a word
    sequence. The params are the knobs of the Pilot's PixelText page (timing,
    colours, material, camera, render, effects); what is not given falls back to
    the worker's defaults. Returns an MP4 (or PNG)
    ref in the 'pixeltext' store (files land under <job_id>/<file>).
    """
    text = (params.get("text") or "\n".join(inputs)).strip()
    if not text:
        raise ValueError("pixeltext.render needs text (?text= or on stdin)")
    mode = params.get("mode", "single")
    if mode == "multi":
        words = [w.strip().upper() for w in text.split("/") if w.strip()]
    else:
        words = [text.upper()]
    if not words:
        raise ValueError("pixeltext.render got no renderable words")

    config = {
        "mode": mode,
        "words": words,
        "text": words[0] if mode == "single" else "",
        "render_format": params.get("render_format", "MP4"),
    }
    if params.get("template"):
        config["template"] = params["template"]
    if params.get("cube_color"):
        config["cube_color"] = params["cube_color"]
    if params.get("bg_color"):
        config["bg_color"] = params["bg_color"]
    if params.get("duration"):
        config["single_duration_sec"] = int(params["duration"])
    # The look and timing knobs of the Pilot's PixelText page, under the worker's own names.
    # A value that is not given is not sent: the worker's defaults (and a template's own
    # settings) stay in charge.
    def _number(key: str, kind=float):
        try:
            return kind(str(params[key]).replace(",", "."))
        except ValueError:
            raise ValueError(f"pixeltext.render: {key}={params[key]!r} is not a number") from None
    for key, name, kind in (("transition", "transition_style", str), ("hold_time", "hold_sec", float),
                            ("transition_time", "transition_sec", float), ("fps", "fps", int),
                            ("quality", "quality", str), ("emission", "emission_strength", float),
                            ("gap", "gap", float), ("camera", "camera_type", str),
                            ("camera_distance", "camera_distance", float), ("spread", "spread", float),
                            ("motion_blur_shutter", "motion_blur_shutter", float), ("pulse_min", "pulse_min", float),
                            ("pulse_max", "pulse_max", float), ("float_amplitude", "float_amplitude", float)):
        if params.get(key) not in (None, ""):
            config[name] = params[key] if kind is str else _number(key, kind)
    size = (params.get("size") or "").strip().lower()
    if size:
        m = re.fullmatch(r"(\d{3,4})x(\d{3,4})", size)
        if not m or not (320 <= int(m[1]) <= 3840 and 240 <= int(m[2]) <= 2160):
            raise ValueError(f"pixeltext.render size={size!r}: write WIDTHxHEIGHT, 320-3840 wide and 240-2160 high")
        config["render_width"], config["render_height"] = int(m[1]), int(m[2])
    # Single-mode motion toggles (bool params arrive as strings). Without one of
    # these a single word renders motionless; multi mode animates on its own.
    for eff in ("effect_pulse", "effect_float", "effect_shuffle", "motion_blur", "loop"):
        if params.get(eff) is not None:
            config[eff] = str(params[eff]).strip().lower() in ("1", "true", "on", "yes")

    async with httpx.AsyncClient(timeout=900.0) as client:
        resp = await client.post(
            f"{BLENDER_WORKER_URL}/render",
            files={"config": (None, json.dumps(config))},
        )
    data = resp.json()
    if not data.get("success"):
        # VRAM guard (503) and Blender render errors both arrive as success=false.
        raise ValueError(f"pixeltext render failed: {str(data.get('error', 'unknown'))[:500]}")
    files_out = data.get("files") or []
    if not files_out:
        raise ValueError("pixeltext render produced no output files")

    job_id = data["job_id"]
    out_ref = asset_refs.make_ref("pixeltext", f"{job_id}/{files_out[0]}")
    out_type = "image" if files_out[0].lower().endswith(".png") else "video"
    return {"ok": True, "op": "pixeltext.render", "out": out_ref, "type": out_type,
            "url": asset_refs.url_for_ref(out_ref),
            "log": {"job_id": job_id, "mode": mode, "words": words,
                    "render_time_sec": data.get("render_time_sec")}}


_PIPELINE_STEPS = {
    "image.edit": _step_image_edit,
    "image.render": _step_image_render,
    "image.cutout": _step_image_cutout,
    "image.erase": _step_image_erase,
    "image.facefix": _step_image_facefix,
    "source.file": _step_source_file,
    "source.find": _step_source_find,
    "llm.image_prompt": _step_llm_image_prompt,
    "llm.complete": _step_llm_complete,
    "llm.summarize": _step_llm_summarize,
    "llm.classify": _step_llm_classify,
    "llm.extract": _step_llm_extract,
    "llm.translate": _step_llm_translate,
    "llm.switch": _step_llm_switch,
    "image.generate": _step_image_generate,
    "image.upscale": _step_image_upscale,
    "image.expand": _step_image_expand,
    "video.generate": _step_video_generate,
    "video.last_frame": _step_video_last_frame,
    "notify.image": _step_notify_image,
    "notify": _step_notify,
    "publish.linkedin": _step_publish_linkedin,
    "clip.generate": _step_clip_generate,
    "text.overlay": _step_text_overlay,
    "gif.create": _step_gif_create,
    "tts.speak": _step_tts_speak,
    "music.generate": _step_music_generate,
    "pixeltext.render": _step_pixeltext_render,
    "data.pick": _step_data_pick,
    "db.query": _step_db_query,
    "db.get": _step_db_get,
    "db.insert": _step_db_insert,
    "db.update": _step_db_update,
    "db.delete": _step_db_delete,
    "db.list_fields": _step_db_list_fields,
    "web.search": _step_web_search,
    "web.fetch": _step_web_fetch,
    "stock.search": _step_stock_search,
    "stock.download": _step_stock_download,
    "cloud.complete": _step_cloud_complete,
    "cloud.vision": _step_cloud_vision,
    "llm.vision": _step_llm_vision,
}

# Drift guard: the implemented handlers here and the structural vocabulary in
# mora02_core.pipeline.vocab must describe the SAME ops. If they diverge, a spec
# would compile (validated against vocab) but fail at runtime (no handler), or an
# op would be runnable but invisible to the authoring front-ends. Warn loudly at
# import so the mismatch surfaces on the next deploy, not in a broken pipeline.
# Only "wired" vocab ops must have a handler here; "planned" ops are catalogued
# in the vocabulary on purpose and intentionally have none yet.
_wired_names = pipeline_vocab.wired_op_names()
_handler_names = set(_PIPELINE_STEPS)
if _wired_names != _handler_names:
    _log.warning(
        "pipeline vocab/handler drift — handler-only: %s | wired-vocab-only: %s",
        sorted(_handler_names - _wired_names),
        sorted(_wired_names - _handler_names),
    )


# ---------------------------------------------------------------------------
# What the vocabulary COSTS in practice - measured, not declared.
#
# vocab.py states what cannot be measured: where an op runs, whether money moves,
# whether it can be undone. Everything else a human wants before putting an op in
# a loop - how long it really takes, when it last worked, what it has actually
# cost - is in the run log, and a number typed into a table by hand ages into a
# lie. So it is read back out of what really happened.
# ---------------------------------------------------------------------------

_VOCAB_STATS_CACHE: dict = {"signature": None, "payload": None}


def _spec_op_usage() -> dict:
    """op name -> [flow names that use it], read from the saved library."""
    usage: dict[str, list] = {}
    for path, data in pipeline_spec.list_specs():
        for raw in data.get("steps") or []:
            if isinstance(raw, dict) and len(raw) == 1:
                op = next(iter(raw))
                if op not in ("gate", "review"):
                    usage.setdefault(op, []).append(path.stem)
    return usage


def _median(values: list) -> Optional[int]:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return int(ordered[middle])
    return int((ordered[middle - 1] + ordered[middle]) / 2)


@router.get("/pipeline/vocab-stats")
async def pipeline_vocab_stats(window_days: int = 30):
    """Per-op reality: how often, how long, how much, when last, where it lands.

    Read from the run logs on every call (cached against the directory's state),
    so it cannot drift from what the machine actually did.
    """
    log_dir = Path(pipeline_runlog.log_dir())
    files = sorted(log_dir.glob("*.jsonl")) if log_dir.is_dir() else []
    signature = (len(files), max((f.stat().st_mtime for f in files), default=0), window_days)
    if _VOCAB_STATS_CACHE["signature"] == signature:
        return _VOCAB_STATS_CACHE["payload"]

    cutoff = time.time() - window_days * 86400
    cutoff_iso = datetime.fromtimestamp(cutoff, timezone.utc).isoformat()

    def _scan_logs() -> tuple[dict, int]:
        # In a thread, and it is the whole history: this reads and parses EVERY
        # run log ever written on a cache miss, and a cache miss follows every
        # new run. On the loop that cost grew without bound and was paid inline,
        # blocking the GPU steps it reports on (review 3, 2026-09-04).
        stats: dict = {}
        scanned = 0
        for path in files:
            scanned += 1
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for line in lines:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue  # a half-written line must not cost the whole answer
                if event.get("kind") != "step":
                    continue
                op = event.get("op")
                if not op:
                    continue
                # The window applies to EVERYTHING reported under it. It used to
                # filter the spend alone, so a `?window_days=1` answer put three
                # months of runs and failures next to one day of cost — and the
                # question this endpoint exists to answer is "should I put this op
                # in a loop", which is exactly the judgement that gets wrong
                # (review 3, 2026-09-04). Same cheap comparison as before: the log
                # stamps are ISO, so a string compare needs no parsing.
                stamp = event.get("ts") or ""
                if stamp and stamp < cutoff_iso:
                    continue
                entry = stats.setdefault(op, {"runs": 0, "ok": 0, "failed": 0, "last_ok": None,
                                              "durations": [], "spend_usd": 0.0, "stores": []})
                entry["runs"] += 1
                status = event.get("status")
                if status == "ok":
                    entry["ok"] += 1
                    ts = event.get("ts")
                    if ts and (entry["last_ok"] is None or ts > entry["last_ok"]):
                        entry["last_ok"] = ts
                    if isinstance(event.get("duration_ms"), (int, float)):
                        entry["durations"].append(event["duration_ms"])
                    out = event.get("out")
                    if isinstance(out, str) and out.startswith("asset://"):
                        store = out[len("asset://"):].split("/", 1)[0]
                        if store and store not in entry["stores"]:
                            entry["stores"].append(store)
                elif status == "failed":
                    entry["failed"] += 1
                cost = event.get("cost_usd")
                if isinstance(cost, (int, float)):
                    entry["spend_usd"] += float(cost)
        return stats, scanned

    stats, scanned = await asyncio.to_thread(_scan_logs)

    usage = _spec_op_usage()
    ops_out = {}
    for op, entry in stats.items():
        ops_out[op] = {
            "runs": entry["runs"],
            "ok": entry["ok"],
            "failed": entry["failed"],
            "last_ok": entry["last_ok"],
            "median_ms": _median(entry["durations"]),
            "spend_eur": pricing.to_eur(entry["spend_usd"]) if entry["spend_usd"] else 0.0,
            "stores": entry["stores"],
            "used_by": usage.get(op, []),
        }
    for op, flows in usage.items():
        ops_out.setdefault(op, {"runs": 0, "ok": 0, "failed": 0, "last_ok": None,
                                "median_ms": None, "spend_eur": 0.0, "stores": [],
                                "used_by": flows})

    payload = {
        "window_days": window_days,
        "scanned_runs": scanned,
        "rate": {"usd_eur": pricing.usd_eur(), "date": pricing.rate_date(),
                 "note": pricing.rate_note()},
        "models": [
            {"key": key,
             "name": cfg.get("name"),
             "in_eur_per_1m": pricing.to_eur(cfg.get("cost_input_per_1m")),
             "out_eur_per_1m": pricing.to_eur(cfg.get("cost_output_per_1m"))}
            for key, cfg in llm_models.MODELS.items()
            if cfg.get("cost_input_per_1m")
        ],
        "ops": ops_out,
    }
    _VOCAB_STATS_CACHE.update(signature=signature, payload=payload)
    return payload


@router.get("/pipeline/ops")
async def pipeline_ops():
    """The pipeline step vocabulary — ops with their params, types, and defaults.

    Single source of truth from mora02_core.pipeline.vocab. Consumed by the
    authoring front-ends (visual builder / recording / LLM dialog) to enumerate
    and validate available steps; the compiler validates specs against the same.
    """
    return pipeline_vocab.to_dict()


@router.get("/pipeline/choices")
async def pipeline_choices(source: str, table: str = ""):
    """The values a parameter may take when they exist only at run time (Param.choices_from).

    A form asks here instead of offering a text field: the tables of the database,
    the fields of one table (for `order_by`; with a minus in front for downwards), the
    asset stores, the style packs on the disk. Read-only; an unknown source is a 400,
    a source that cannot be reached a 502 with the reason - an empty list would look
    like "there is nothing to choose".
    """
    if source == "tables":
        from mora02_core.db import schema as db_schema
        return {"source": source, "choices": sorted(db_schema.TABLE_IDS)}
    if source == "stores":
        return {"source": source, "choices": asset_refs.stores()}
    if source == "styles":
        root = Path(_STYLES_DIR)
        return {"source": source, "choices": sorted(d.name for d in root.iterdir() if d.is_dir() and not d.name.startswith("."))
                if root.is_dir() else []}
    if source == "fields":
        if not table:
            return {"source": source, "choices": []}   # no table chosen yet: nothing to sort by
        try:
            fields = await db_api.list_fields(table)
        except KeyError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e
        except Exception as e:  # noqa: BLE001 - the database's own failure, told as it is
            raise HTTPException(status_code=502, detail=f"fields of {table!r}: {e}") from e
        names = [f["name"] for f in fields]
        return {"source": source, "table": table, "choices": names + ["-" + n for n in names]}
    raise HTTPException(status_code=400, detail=f"unknown source {source!r}; one of {list(pipeline_vocab.CHOICE_SOURCES)}")


def _ref_name(value):
    """Filename tail of an asset ref (asset://store/name) — None for non-refs."""
    refs = asset_refs.split_refs(value)
    if refs:
        return refs[0].rsplit("/", 1)[-1]
    return None


_LOG_VALUE_MAX = 200  # per-input value budget in the run log

# Above this a file is not hashed: the run log is written while the run waits,
# and a checksum over gigabytes is a pause nobody asked for. Recorded as null,
# not omitted, so a reader can tell "not computed" from "not a file".
_HASH_MAX_BYTES = 512 * 1024 * 1024


def _file_facts(ref) -> dict | None:
    """What an output FILE is, for the run log: size, checksum, dimensions.

    The run log named the file an op produced but said nothing about it, so
    "did this run make the same picture as that one" and "why is the clip
    twelve seconds" were questions for the file system. Runs in a thread (it
    reads the whole file); never raises - a fact that cannot be read is left
    out, the step is not touched by it.
    """
    if not _ref_name(ref):
        return None
    ref = asset_refs.split_refs(ref)[0]   # of several files the first is described
    try:
        path = asset_refs.resolve_ref(ref)
        st = path.stat()
    except Exception:
        return None
    facts: dict = {"bytes": st.st_size, "sha256": None}
    if st.st_size <= _HASH_MAX_BYTES:
        h = hashlib.sha256()
        try:
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(chunk)
            facts["sha256"] = h.hexdigest()
        except OSError:
            pass
    kind = asset_refs.wire_type(path.suffix)
    if kind == "image":
        try:
            from PIL import Image
            with Image.open(path) as im:
                facts["width"], facts["height"] = im.size
        except Exception:
            pass
    elif kind in ("video", "audio"):
        # ffprobe ships with ffmpeg, which the media ops need anyway.
        try:
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries",
                 "format=duration:stream=width,height", "-of", "json", str(path)],
                capture_output=True, text=True, timeout=15,
            )
            info = json.loads(probe.stdout or "{}")
            dur = (info.get("format") or {}).get("duration")
            if dur is not None:
                facts["duration_s"] = round(float(dur), 3)
            for stream in info.get("streams") or []:
                if stream.get("width") and stream.get("height"):
                    facts["width"], facts["height"] = stream["width"], stream["height"]
                    break
        except Exception:
            pass
    return facts


def _log_inputs(inputs: List[str]) -> list:
    """Compact per-input record for the run log: ref+name, or a value.

    A shortened value SAYS SO. The run log is what a human reads when hunting a
    defect, and a line silently cut to 200 characters shows a different input
    than the one that ran - with nothing to tell the reader that the rest
    existed. The flag and the true length cost nothing and keep the record
    honest; the cut itself stays, because a run log is not an archive.
    """
    out = []
    for x in inputs:
        name = _ref_name(x)
        if name:
            out.append({"ref": x, "name": name})
        elif len(x) > _LOG_VALUE_MAX:
            out.append({"value": x[:_LOG_VALUE_MAX], "truncated": True, "len": len(x)})
        else:
            out.append({"value": x})
    return out


def _fail_wiring(run_id, step_id: str, op: str, params: dict, detail: str):
    """Refuse a step whose wiring points at a step that produced nothing.

    Logs before it raises. These two checks run BEFORE the handler, so they used
    to skip the run log entirely: the server answered 400 with a good reason,
    and the RUNS view showed nothing at all - the run simply stopped after its
    last successful step. A mis-wired reference is the likeliest mistake anyone
    makes in the flow builder, so it is the last failure that should be invisible.
    """
    pipeline_runlog.log_event(
        run_id, "step", step_id=step_id, op=op, params=params,
        status="failed", error=detail, duration_ms=0,
    )
    raise HTTPException(status_code=400, detail=detail)


async def _payer(run_id: str | None) -> dict:
    """Whose costs a step's are: the run, and what started it."""
    if not run_id:
        return {"origin": "other"}
    start = pipeline_runlog.start_of(await asyncio.to_thread(pipeline_runlog.read_events, run_id)) or {}
    trigger = start.get("trigger")
    return {"run_id": run_id, "origin": trigger if trigger in ("command", "agent") else "flow",
            "session_id": start.get("session_id")}


def _input_lines(body: str) -> list[str]:
    """A step's input as lines, without the outer padding."""
    lines = [ln.rstrip() for ln in body.splitlines()]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


@router.post("/pipeline/step/{op}")
async def pipeline_step(op: str, request: Request):
    """Execute one pipeline step. See the section header for the contract."""
    handler = _PIPELINE_STEPS.get(op)
    if handler is None:
        raise HTTPException(status_code=404, detail=f"unknown step op {op!r}")

    body = (await request.body()).decode("utf-8", "replace")
    # Keep BLANK lines: a ref is still the first line, but a text value carries
    # its paragraphs in them, and a handler that rejoins with "\n" would
    # otherwise hand on one dense block. Only the outer padding is dropped.
    inputs = _input_lines(body)
    params = dict(request.query_params)
    fmt = params.pop("fmt", None)
    # run_id/step_id are baked by the compiler for run-log correlation, not by
    # the handler — pop them so they don't reach the op as stray params.
    run_id = params.pop("run_id", None)
    step_id = params.pop("step_id", op)
    # Checked HERE, before any work: the run log and the run bucket both turn
    # this into a file name, and the bucket write happens AFTER the error
    # funnel below has closed — so an id it cannot use came back as a bare
    # HTTP 500 with no message, instead of a step that says what was wrong.
    if run_id:
        _checked_run_id(run_id)
        # A run someone stopped gets no further step, should its runner try one: the
        # call fails, and the runner ends the workflow on it (pipeline.cancel).
        if pipeline_cancel.is_cancelled(run_id):
            raise HTTPException(status_code=409, detail=f"step {op}: run {run_id} was cancelled")
    # The customer/project axis. Baked by the compiler like run_id, not a param
    # the op sees: it narrows which library paths this step may touch at all,
    # and it does that below the ops rather than inside each of them (see
    # mora02_core.assets.scope).
    project = params.pop("project", None)
    # Resolve step-output references: a compiled ref param arrives as
    # __ref_<param>=<source step id>; pull that earlier step's output from the run
    # bucket into the real param before the handler runs (non-linear fan-in, so a
    # step can take e.g. its prompt from one prior step and lyrics from another).
    for key in [k for k in params if k.startswith("__ref_")]:
        source_id = params.pop(key)
        pname = key[len("__ref_"):]
        try:
            params[pname] = pipeline_runbucket.get(run_id, source_id)
            # a parameter names one file: of a step that made several, the first
            params[pname] = (asset_refs.split_refs(params[pname]) or [params[pname]])[0]
        except KeyError:
            _fail_wiring(
                run_id, step_id, op, params,
                f"step {op}: param {pname!r} references step {source_id!r}, "
                "which has no output in the run bucket (did it run first?)",
            )
    # Input fan-in: __collect=a,b,c pulls several earlier step outputs from the run
    # bucket and hands them to a "many"-consuming op (e.g. clip.generate) as its inputs.
    collect = params.pop("__collect", None)
    if collect:
        try:
            values = [pipeline_runbucket.get(run_id, cid) for cid in collect.split(",") if cid]
            # a step that made several files counts as that many inputs
            inputs = [x for v in values for x in (asset_refs.split_refs(v) or [v])]
        except KeyError as e:
            _fail_wiring(
                run_id, step_id, op, params,
                f"step {op}: collect source {e} has no output in the run bucket",
            )
    # Behind a gate that reviewed a text, the input is what stands under that step now -
    # the text as it was made, or as a person corrected it there (spec.correctable).
    source = params.pop("__in", None)
    if source:
        try:
            inputs = _input_lines(str(pipeline_runbucket.get(run_id, source)))
        except KeyError:
            _fail_wiring(
                run_id, step_id, op, params,
                f"step {op}: its input {source!r} has no output in the run bucket",
            )
    # What the flow does not say, the vocabulary says: one default per param for
    # whoever wrote the flow (builder, batch, agent, slash command), including the
    # starts decided in the drawn forms (vocab_defaults.json). Before this each
    # handler fell back on a literal of its own, and the vocabulary's default was
    # only ever shown, never used. Filled after the references are resolved, so a
    # wired value is never replaced; the handlers' own fallbacks stay as a net.
    for pname, value in pipeline_vocab.defaults_for(op).items():
        params.setdefault(pname, value)
    started = time.monotonic()
    # The step's beginning is a fact of its own. Without it the log held only
    # ends, so a step that was WORKING for three minutes and a step whose worker
    # had died looked the same from outside - no event either way - and the Runs
    # view had to guess from the log file's mtime (review of the run view,
    # 2026-11-06). runstate.summarize() reads this to say "running since".
    pipeline_runlog.log_event(run_id, "step_start", step_id=step_id, op=op)

    # A border thirty verbs each have to remember is not a border, so it is
    # held here: inside this block a library ref outside the project's folder
    # cannot be produced or resolved, whichever op is running.
    step_scope = (asset_refs.scope({"library": f"{project}/"})
                  if project else nullcontext())

    # The handler runs as a task of its own, named to pipeline.cancel: that is the handle
    # a cancel of the run takes hold of. The scope is entered inside the task, so it is
    # the task's context that carries it.
    # Whatever pays inside books itself, and learns here for whom (mora02_core.costs).
    async def _work() -> dict:
        with step_scope, costs.context(op=op, step_id=step_id, project=project, **await _payer(run_id)):
            return await handler(inputs, params)

    work = asyncio.ensure_future(_work())
    pipeline_cancel.track(run_id, step_id, op, work)
    try:
        result = await work
    except asyncio.CancelledError:
        if pipeline_cancel.is_cancelled(run_id):
            pipeline_runlog.log_event(
                run_id, "step", step_id=step_id, op=op, params=params,
                inputs=_log_inputs(inputs), status="cancelled", error="the run was cancelled",
                duration_ms=round((time.monotonic() - started) * 1000),
            )
            # an error for the runner: it ends the workflow here
            raise HTTPException(status_code=409, detail=f"step {op}: run {run_id} was cancelled")
        work.cancel()   # the request itself went away (shutdown, a dropped call): the work goes with it, as before
        raise
    except (asset_refs.AssetRefError, MediaError, ValueError, FileNotFoundError) as e:
        pipeline_runlog.log_event(
            run_id, "step", step_id=step_id, op=op, params=params,
            inputs=_log_inputs(inputs), status="failed", error=str(e),
            duration_ms=round((time.monotonic() - started) * 1000),
        )
        raise HTTPException(status_code=400, detail=f"step {op} failed: {e}")
    except Exception as e:
        # Any other failure (upstream API/node error, timeout, unexpected response
        # shape) must not 500 the service — a step failing is a workflow event, not
        # a server fault. Log the full traceback for debugging, then return a clean
        # 400 so the runner aborts the workflow gracefully (as the validation path
        # above does). curl -fsS in the compiled step sees the non-2xx and stops.
        _log.exception("pipeline step %s raised an unexpected error", op)
        pipeline_runlog.log_event(
            run_id, "step", step_id=step_id, op=op, params=params,
            inputs=_log_inputs(inputs), status="failed",
            error=f"{type(e).__name__}: {e}",
            duration_ms=round((time.monotonic() - started) * 1000),
        )
        raise HTTPException(status_code=400, detail=f"step {op} failed: {type(e).__name__}: {e}")
    finally:
        pipeline_cancel.untrack(run_id, work)

    out = result.get("out")
    # Publish this step's output to the run bucket so later steps can pull it into
    # a specific param via a {"from": "<id>"} reference (non-linear fan-in).
    pipeline_runbucket.put(run_id, step_id, out)
    # A handler may attach a "log" dict of extra per-step fields (e.g. LLM token
    # usage); merge it into the step event so the run log captures it. Generic on
    # purpose — future ops (image seed/model, …) use the same channel.
    extra = result.get("log") or {}
    # A handler's own log fields must not be able to break the step. log_event's
    # signature already owns "kind", and the call below owns the rest; a colliding
    # key raises TypeError - AFTER the handler ran and outside its try block, so
    # the work is done, the value is in the bucket, and the caller gets a bare 500
    # with no reason. An op that names a field badly is a naming mistake; losing
    # the run over it is a design mistake. The op's key is dropped, and the drop
    # is recorded rather than hidden.
    _reserved = {"kind", "run_id", "step_id", "op", "params", "inputs", "out",
                 "out_name", "out_type", "out_file", "status", "duration_ms", "error"}
    clashes = sorted(set(extra) & _reserved)
    extra = {k: v for k, v in extra.items() if k not in _reserved}
    if clashes:
        extra["log_field_clash"] = clashes
        _log.warning("op %s attaches reserved log field(s) %s - dropped", op, clashes)
    # Off the loop, and only for a run: a direct step call has no log to feed.
    out_file = await asyncio.to_thread(_file_facts, out) if run_id else None
    pipeline_runlog.log_event(
        run_id, "step", step_id=step_id, op=op, params=params,
        inputs=_log_inputs(inputs), out=out, out_name=_ref_name(out),
        out_file=out_file,
        out_type=result.get("type"), status="ok",
        duration_ms=round((time.monotonic() - started) * 1000),
        **extra,
    )

    if fmt in ("ref", "out", "text"):
        return PlainTextResponse(result["out"])
    return result


@router.post("/pipeline/replay")
async def pipeline_replay(from_run: str, step: str, run_id: str = None,
                          step_id: str = None, fmt: str = "out"):
    """Re-emit a stored output of an earlier run instead of doing the work again.

    The cheap half of a partial re-run: a step whose inputs did not change keeps
    its result. The value is copied into THIS run's bucket under the same id, so
    everything downstream resolves exactly as if the step had really run — the
    difference is invisible to the rest of the pipeline, and visible in the run
    log, where the step is marked ``replayed``.
    """
    try:
        out = pipeline_runbucket.get(_checked_run_id(from_run, "from_run"), step)
    except KeyError:
        # Not a crash-worthy bug: the earlier run may have been pruned, or never
        # got that far. Say which run and which step -- curl surfaces the body.
        raise HTTPException(
            status_code=400,
            detail=f"replay: run {from_run!r} has no stored output for step {step!r}",
        )
    pipeline_runbucket.put(run_id, step_id or step, out)
    pipeline_runlog.log_event(
        run_id, "step", step_id=step_id or step, op="replay", params={"from_run": from_run},
        out=out, out_name=_ref_name(out), status="replayed", duration_ms=0,
    )
    if fmt in ("ref", "out", "text"):
        return PlainTextResponse(out if isinstance(out, str) else json.dumps(out))
    return {"ok": True, "out": out, "replayed_from": from_run}
