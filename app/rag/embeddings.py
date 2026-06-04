"""Gemini embeddings wrapper.

Kept intentionally thin — a single `embed` function that returns a list[float]
for a single text or list[list[float]] for a batch. Offline mode returns a
deterministic hash-based pseudo-embedding so tests never need network.
"""
from __future__ import annotations

import hashlib
from typing import List

from app.config import get_settings

_DIM = 768  # matches gemini-embedding-001 default slice


def _fake_embed(text: str) -> List[float]:
    h = hashlib.sha256(text.encode()).digest()
    vec = [(b - 128) / 128.0 for b in h]
    # stretch to _DIM deterministically
    out: List[float] = []
    i = 0
    while len(out) < _DIM:
        out.append(vec[i % len(vec)])
        i += 1
    return out


def embed(text: str) -> List[float]:
    s = get_settings()
    if s.offline_mode or s.gemini_api_key == "dev":
        return _fake_embed(text)
    from google import genai

    from google.genai.types import EmbedContentConfig

    client = genai.Client(api_key=s.gemini_api_key)
    resp = client.models.embed_content(
        model=s.gemini_embed_model,
        contents=text,
        config=EmbedContentConfig(output_dimensionality=_DIM),
    )
    embs = getattr(resp, "embeddings", None) or []
    if not embs:
        return _fake_embed(text)
    values = getattr(embs[0], "values", None) or []
    return list(values) or _fake_embed(text)


def embed_batch(texts: List[str]) -> List[List[float]]:
    return [embed(t) for t in texts]
