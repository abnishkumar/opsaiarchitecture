"""Prompt / embedding / answer caches.

Three separate TTL caches keyed by content hash. Any one of them can be hit
or missed independently — useful for the demo because you can clear one and
watch latency change.
"""
from __future__ import annotations

import hashlib
from typing import Any, Optional

from cachetools import TTLCache

from app.config import get_settings

_s = get_settings()

prompt_cache: TTLCache[str, Any] = TTLCache(maxsize=1024, ttl=_s.app_cache_ttl_seconds)
embed_cache: TTLCache[str, Any] = TTLCache(maxsize=4096, ttl=_s.app_cache_ttl_seconds)
answer_cache: TTLCache[str, Any] = TTLCache(maxsize=1024, ttl=_s.app_cache_ttl_seconds)


def key_of(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def get_answer(question: str) -> Optional[Any]:
    return answer_cache.get(key_of(question))


def put_answer(question: str, value: Any) -> None:
    answer_cache[key_of(question)] = value


def clear_all() -> None:
    prompt_cache.clear()
    embed_cache.clear()
    answer_cache.clear()


def stats() -> dict:
    return {
        "prompt": {"size": len(prompt_cache), "maxsize": prompt_cache.maxsize},
        "embed": {"size": len(embed_cache), "maxsize": embed_cache.maxsize},
        "answer": {"size": len(answer_cache), "maxsize": answer_cache.maxsize},
    }
