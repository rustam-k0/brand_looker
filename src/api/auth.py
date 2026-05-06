"""Minimal API key authentication helpers."""

import secrets

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader, APIKeyQuery

from src.config import settings

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
api_key_query = APIKeyQuery(name="api_key", auto_error=False)


def require_api_key(
    api_key_header_value: str | None = Security(api_key_header),
    api_key_query_value: str | None = Security(api_key_query),
) -> None:
    """Protect API routes with a single shared key from env."""
    # Keep local/dev flow frictionless if API_KEY is not configured.
    if not settings.api_key:
        return

    api_key = api_key_header_value or api_key_query_value
    if not api_key or not secrets.compare_digest(api_key, settings.api_key):
        raise HTTPException(status_code=401, detail="Unauthorized")
