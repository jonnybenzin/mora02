"""What every Pilot router shares: the logger, the two boot-time drift
checks, the upload ceiling and the raw Baserow header helper.

Split out of app.py in September 2026 (ADR-031). Nothing in here is a
route: app.py runs the checks from its lifespan, the routers import the
helpers. This module imports no router, so it can never close a cycle.
"""

from datetime import datetime, timezone

from fastapi import UploadFile
from fastapi.responses import JSONResponse

from config import settings, MODELS
from mora02_core._common import get_logger
from mora02_core.db import api as db_api
from mora02_core.db import headers as _baserow_headers
from mora02_core.llm import LOCAL_PROFILE_LABELS

log = get_logger("pilot")


# The raw-httpx call sites below still build their own headers; they will move
# to db_api eventually. Evaluated per call, not at import: a missing or rotated
# BASEROW_TOKEN must fail the one request, not keep the whole service from
# starting (review 5, A8; auth.require says the same).
def _bh() -> dict:
    return _baserow_headers()


async def _check_schema_drift() -> None:
    """Boot-check: every MODELS entry needs a `cost_<key>` column in bot_costs.

    Missing columns get reported as `bot_feedback` rows the user sees via
    `/feedback`, with step-by-step instructions. Existing reminders for
    columns that have since been added are auto-resolved.
    """
    try:
        live_fields = await db_api.list_fields("bot_costs")
    except Exception as e:
        log.warning(f"[schema-drift] skipped (Baserow unreachable): {e}")
        return
    live_names = {f["name"] for f in live_fields}

    expected = {f"cost_{k}": k for k in MODELS.keys()}
    missing = {col: k for col, k in expected.items() if col not in live_names}

    try:
        existing = await db_api.query(
            "bot_feedback",
            filter={"Type": "missing-schema-column", "Status": "new"},
            all_pages=True,
        )
    except Exception as e:
        log.warning(f"[schema-drift] couldn't list existing feedback: {e}")
        existing = []

    existing_by_col: dict[str, int] = {}
    for row in existing:
        desc = row.get("Description") or ""
        for col in expected.keys():
            if col in desc:
                existing_by_col[col] = row["id"]
                break

    for col, model_key in missing.items():
        if col in existing_by_col:
            continue
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
        desc = (
            f"Baserow table 574 (bot_costs) lacks column {col}.\n"
            f"The model '{model_key}' was added to lib/.../llm/models.py, "
            f"but the cost column does not exist in Baserow.\n"
            f"\n"
            f"→ What to do:\n"
            f"  1. Open http://mora02.local:8085/database/113/table/574\n"
            f"  2. '+' at the right edge of the table → create a 'Number' field\n"
            f"  3. Name: {col}\n"
            f"  4. Decimal places: 6\n"
            f"  5. Save\n"
            f"\n"
            f"Once the column exists, this reminder disappears automatically\n"
            f"at the next Pilot boot."
        )
        await db_api.insert("bot_feedback", {
            "Name": f"[schema] {col} missing — {ts}",
            "Type": "missing-schema-column",
            "Severity": "medium",
            "Description": desc,
            "Page": "boot-check",
            "Status": "new",
        })
        log.info(f"[schema-drift] reminder created: {col}")

    for col, row_id in existing_by_col.items():
        if col not in missing:
            await db_api.update("bot_feedback", row_id, {"Status": "resolved"})
            log.info(f"[schema-drift] auto-resolved: {col}")


async def _check_profile_label_drift() -> None:
    """Boot-check: LOCAL_PROFILE_LABELS in lib must match script-runner's
    PROFILES (the canonical list). Cosmetic drift only — affects the
    identity-name shown in system prompt — but surfaces as a reminder so
    new profiles don't lose their human label silently.
    """
    import httpx as _httpx
    try:
        async with _httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{settings.script_runner_url}/llm/profiles")
        if resp.status_code != 200:
            log.warning(f"[profile-drift] skipped: script-runner returned {resp.status_code}")
            return
        canonical = resp.json().get("profiles", [])
    except Exception as e:
        log.warning(f"[profile-drift] skipped (script-runner unreachable): {e}")
        return

    canonical_by_name = {p["name"]: p.get("label", p["name"]) for p in canonical}
    missing_in_lib = {n: lbl for n, lbl in canonical_by_name.items() if n not in LOCAL_PROFILE_LABELS}
    stale_in_lib = [n for n in LOCAL_PROFILE_LABELS if n not in canonical_by_name]
    mismatched = {
        n: (LOCAL_PROFILE_LABELS[n], canonical_by_name[n])
        for n in LOCAL_PROFILE_LABELS
        if n in canonical_by_name and LOCAL_PROFILE_LABELS[n] != canonical_by_name[n]
    }

    try:
        existing = await db_api.query(
            "bot_feedback",
            filter={"Type": "profile-label-drift", "Status": "new"},
            all_pages=True,
        )
    except Exception as e:
        log.warning(f"[profile-drift] couldn't list existing feedback: {e}")
        existing = []

    existing_by_profile: dict[str, int] = {}
    for row in existing:
        desc = row.get("Description") or ""
        # Heuristic: profile name appears in description as `'<name>'`
        for name in set(list(canonical_by_name) + list(LOCAL_PROFILE_LABELS)):
            if f"'{name}'" in desc:
                existing_by_profile[name] = row["id"]
                break

    def _make_desc(kind: str, name: str, detail: str) -> str:
        return (
            f"LOCAL_PROFILE_LABELS in lib/.../llm/models.py {kind} '{name}'.\n"
            f"{detail}\n"
            f"\n"
            f"→ What to do:\n"
            f"  1. Open /opt/mora02/lib/mora02_core/src/mora02_core/llm/models.py\n"
            f"  2. Edit the LOCAL_PROFILE_LABELS dict (see detail above)\n"
            f"  3. Rebuild Pilot: docker compose --profile qwen3-14b up -d --build pilot\n"
            f"\n"
            f"Once lib and script-runner agree, this reminder disappears\n"
            f"automatically at the next Pilot boot."
        )

    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    seen: set[str] = set()

    for name, lbl in missing_in_lib.items():
        seen.add(name)
        if name in existing_by_profile:
            continue
        await db_api.insert("bot_feedback", {
            "Name": f"[profile] {name} missing label — {ts}",
            "Type": "profile-label-drift",
            "Severity": "low",
            "Description": _make_desc(
                "lacks", name,
                f"script-runner knows the profile with label '{lbl}', lib does not. "
                f"Add: '{name}': '{lbl}'",
            ),
            "Page": "boot-check",
            "Status": "new",
        })
        log.info(f"[profile-drift] reminder created (missing): {name}")

    for name in stale_in_lib:
        seen.add(name)
        if name in existing_by_profile:
            continue
        await db_api.insert("bot_feedback", {
            "Name": f"[profile] {name} stale — {ts}",
            "Type": "profile-label-drift",
            "Severity": "low",
            "Description": _make_desc(
                "is stale for", name,
                f"Profile '{name}' is in lib but script-runner does not know it (any more). "
                f"Either remove it from LOCAL_PROFILE_LABELS, or add it to script-runner PROFILES.",
            ),
            "Page": "boot-check",
            "Status": "new",
        })
        log.info(f"[profile-drift] reminder created (stale): {name}")

    for name, (lib_lbl, canon_lbl) in mismatched.items():
        seen.add(name)
        if name in existing_by_profile:
            continue
        await db_api.insert("bot_feedback", {
            "Name": f"[profile] {name} label mismatch — {ts}",
            "Type": "profile-label-drift",
            "Severity": "low",
            "Description": _make_desc(
                "has the wrong label for", name,
                f"lib says '{lib_lbl}', script-runner says '{canon_lbl}'. "
                f"script-runner is the source of truth — change to: '{name}': '{canon_lbl}'",
            ),
            "Page": "boot-check",
            "Status": "new",
        })
        log.info(f"[profile-drift] reminder created (mismatch): {name}")

    for name, row_id in existing_by_profile.items():
        if name not in seen:
            await db_api.update("bot_feedback", row_id, {"Status": "resolved"})
            log.info(f"[profile-drift] auto-resolved: {name}")


# ── Uploads ──────────────────────────────────────────────────────
# Every upload is read into memory in one go; without a ceiling a single
# request can take the container down (review 5, A7). 100 MB covers the
# largest reference video the tools accept.
MAX_UPLOAD_BYTES = 100 * 1024 * 1024


def _upload_too_large(f: UploadFile) -> JSONResponse | None:
    """413 if the multipart part declares more than the ceiling; None to proceed."""
    size = getattr(f, "size", None)
    if size is not None and size > MAX_UPLOAD_BYTES:
        return JSONResponse(status_code=413, content={"success": False, "error": "Upload too large"})
    return None
