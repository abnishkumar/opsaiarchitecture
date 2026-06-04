"""Ingest data/sample_docs into the (local or remote) vector store."""
from pathlib import Path

from app.rag import ingest

if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "data" / "sample_docs"
    n = ingest.ingest_directory(path)
    print(f"ingested {n} chunks from {path}")
