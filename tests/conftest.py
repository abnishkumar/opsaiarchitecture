"""Shared pytest fixtures.

Every test runs in offline mode so the suite never needs real Gemini or
Pinecone credentials. That means CI can run on vanilla GitHub runners.
"""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("OFFLINE_MODE", "true")
os.environ.setdefault("APP_API_KEY", "test-user")
os.environ.setdefault("ADMIN_API_KEY", "test-admin")
os.environ.setdefault("APP_RATE_LIMIT_PER_MIN", "10000")   # loosen for tests

# Force the cached settings object to pick up our env before anything else.
from app.config import get_settings                        # noqa: E402
get_settings.cache_clear()
_settings = get_settings()
_settings.offline_mode = True

from app.main import app                                   # noqa: E402
from app.rag import vectorstore                            # noqa: E402


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def user_headers():
    return {"x-api-key": "test-user"}


@pytest.fixture
def admin_headers():
    return {"x-api-key": "test-admin"}


@pytest.fixture(autouse=True)
def _reset_store():
    vectorstore.reset_local()
    yield
    vectorstore.reset_local()
