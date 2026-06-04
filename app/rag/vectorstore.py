"""Pinecone vector store wrapper.

In offline mode we use a tiny in-memory store so tests run with no network.
Keeps the interface dead simple: upsert(id, vector, metadata), query(vector, k).
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

from app.config import get_settings

# ---------- in-memory fallback ----------
_LOCAL: Dict[str, Tuple[List[float], Dict[str, Any]]] = {}


def _cosine(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(x * x for x in b)) or 1.0
    return dot / (na * nb)


# ---------- Pinecone client (lazy) ----------
_pc_index = None


def _get_index():
    global _pc_index
    if _pc_index is not None:
        return _pc_index
    s = get_settings()
    from pinecone import Pinecone, ServerlessSpec

    pc = Pinecone(api_key=s.pinecone_api_key)
    existing = {ix["name"] for ix in pc.list_indexes()}
    if s.pinecone_index not in existing:
        pc.create_index(
            name=s.pinecone_index,
            dimension=768,
            metric="cosine",
            spec=ServerlessSpec(cloud=s.pinecone_cloud, region=s.pinecone_region),
        )
    _pc_index = pc.Index(s.pinecone_index)
    return _pc_index


# ---------- public API ----------
def upsert(doc_id: str, vector: List[float], metadata: Dict[str, Any]) -> None:
    s = get_settings()
    if s.offline_mode or s.pinecone_api_key == "dev":
        _LOCAL[doc_id] = (vector, metadata)
        return
    _get_index().upsert(vectors=[{"id": doc_id, "values": vector, "metadata": metadata}])


def query(vector: List[float], k: int = 4) -> List[Dict[str, Any]]:
    s = get_settings()
    if s.offline_mode or s.pinecone_api_key == "dev":
        scored = [
            {"id": i, "score": _cosine(vector, v), "metadata": m}
            for i, (v, m) in _LOCAL.items()
        ]
        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:k]
    res = _get_index().query(vector=vector, top_k=k, include_metadata=True)
    return [
        {"id": m["id"], "score": m["score"], "metadata": m.get("metadata", {})}
        for m in res["matches"]
    ]


def reset_local() -> None:
    """Only used by tests."""
    _LOCAL.clear()
