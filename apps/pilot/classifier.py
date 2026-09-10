"""The input classifier: which backend a chat line is for, decided by its
slash prefix and nothing else. No LLM in between, by design - the prefix
is the contract the UI and the users learned.

Renamed from router.py in September 2026: every domain module now carries
an APIRouter named `router` (ADR-031), and a module of the same name next
to them read as one of those.
"""


def starts_with_any(text: str, prefixes: list[str]) -> bool:
    t = text.strip().lower()
    return any(t.startswith(p) for p in prefixes)


def classify_input(user_input: str) -> dict:
    s = user_input.strip()
    if s.lower().startswith("/post"):
        return {"type": "post", "raw": s}
    if starts_with_any(s, ["/gif", "/typ", "/clip", "/stock"]):
        return {"type": "script", "raw": s}
    if starts_with_any(s, ["/img", "/vid", "/expand", "/upscale", "/up "]):
        return {"type": "comfyui", "raw": s}
    if starts_with_any(s, ["/music", "/voice"]):
        return {"type": "tool_widget", "raw": s}
    if s.lower().startswith("/pix"):
        return {"type": "pixeltext", "raw": s}
    if s.lower().startswith("/search"):
        return {"type": "search", "raw": s}
    if s.lower().startswith("/ctx"):
        return {"type": "ctx", "raw": s}
    if s.lower() in ["session done", "/done", "/end"]:
        return {"type": "session_done", "raw": s}
    return {"type": "dialog", "raw": s}
