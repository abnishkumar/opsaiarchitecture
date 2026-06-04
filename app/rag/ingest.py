"""Document ingestion: split -> embed -> upsert.

Uses a dumb-but-sufficient character chunker. For a classroom MVP this is the
right level of complexity — swap for a semantic splitter when it matters.
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import List

from app.rag import embeddings, vectorstore


def chunk(text: str, size: int = 800, overlap: int = 100) -> List[str]:
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    out: List[str] = []
    start = 0
    while start < len(text):
        out.append(text[start : start + size])
        start += size - overlap
    return out


def ingest_text(source: str, text: str) -> int:
    """Ingest one document. Returns number of chunks stored."""
    chunks = chunk(text)
    for i, c in enumerate(chunks):
        vec = embeddings.embed(c)
        vectorstore.upsert(
            doc_id=f"{source}:{i}:{uuid.uuid4().hex[:8]}",
            vector=vec,
            metadata={"source": source, "chunk": i, "text": c},
        )
    return len(chunks)


def ingest_directory(path: str | Path) -> int:
    p = Path(path)
    total = 0
    for f in p.glob("**/*"):
        if f.is_file() and f.suffix.lower() in {".txt", ".md"}:
            total += ingest_text(source=str(f.name), text=f.read_text(encoding="utf-8"))
    return total
