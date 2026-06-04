"""API key auth — static keys for demo, swap for JWT/OIDC in prod.

Two roles:
    - user  : can call /rag, /ingest
    - admin : can call /governance/*, /admin/*

The API key is read from the `x-api-key` header. Settings hold both the
user and admin keys (independently rotatable).
"""
from __future__ import annotations

from fastapi import Header, HTTPException, status

from app.config import get_settings


def require_user(x_api_key: str = Header(default="")) -> str:
    s = get_settings()
    if x_api_key and x_api_key in {s.app_api_key, s.admin_api_key}:
        return "admin" if x_api_key == s.admin_api_key else "user"
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid api key")


def require_admin(x_api_key: str = Header(default="")) -> str:
    s = get_settings()
    if x_api_key and x_api_key == s.admin_api_key:
        return "admin"
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="admin only")
