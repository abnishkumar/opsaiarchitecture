"""Gemini LLM wrapper — `complete(prompt) -> str`.

Offline mode returns an echo so the rest of the pipeline stays testable.
Production calls retry once on transient 5xx / UNAVAILABLE responses,
because Gemini occasionally returns 503 during demand spikes.
"""
from __future__ import annotations

import time

from app.config import get_settings


def _is_transient(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(s in msg for s in ("503", "unavailable", "deadline", "exhausted"))


def complete(prompt: str, system: str | None = None) -> str:
    s = get_settings()
    if s.offline_mode or s.gemini_api_key == "dev":
        preview = prompt[:180].replace("\n", " ")
        return f"[offline-llm] {preview}"
    from google import genai

    client = genai.Client(api_key=s.gemini_api_key)
    contents = prompt if system is None else f"{system}\n\n{prompt}"

    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            resp = client.models.generate_content(model=s.gemini_llm_model, contents=contents)
            return resp.text or ""
        except Exception as exc:                       # noqa: BLE001
            last_exc = exc
            if not _is_transient(exc) or attempt == 2:
                raise
            time.sleep(0.4 * (attempt + 1))
    raise last_exc                                     # type: ignore[misc]
