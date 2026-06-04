"""End-to-end RAG test in offline mode."""
from app.rag import ingest, pipeline


def test_ingest_and_answer():
    ingest.ingest_text("faq.md", "Our refund window is 30 days from purchase. Contact support@example.com for help.")
    result = pipeline.answer("what is the refund window?")
    assert result.answer
    assert result.sources, "retrieval should return at least one hit"


def test_chunking_overlap():
    chunks = ingest.chunk("x" * 2500, size=800, overlap=100)
    assert len(chunks) >= 3
    assert all(len(c) <= 800 for c in chunks)
