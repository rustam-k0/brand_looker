"""Utility helpers for confirmed target evaluation."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any
from urllib.parse import urlparse, urlunparse

from src.storage.models import Finding

_WHITESPACE_RE = re.compile(r"\s+")


def canonical_target_candidates(finding: Finding) -> list[str]:
    """Build candidate URLs in preferred order for evaluating a finding."""
    candidates: list[str] = []

    if finding.url:
        normalized = normalize_url(finding.url)
        if normalized:
            candidates.append(normalized)

    if finding.domain:
        domain = finding.domain.strip().lower()
        if domain:
            candidates.extend([f"https://{domain}", f"http://{domain}"])

    # Preserve order while deduplicating.
    return list(dict.fromkeys(candidates))


def normalize_url(url: str | None) -> str | None:
    """Normalize URL for stable deduplication and comparisons."""
    if not url:
        return None

    raw = url.strip()
    if not raw:
        return None

    parsed = urlparse(raw)
    if not parsed.scheme:
        # Assume https when URL is missing scheme.
        parsed = urlparse(f"https://{raw}")

    if parsed.scheme not in {"http", "https"}:
        return None

    if not parsed.netloc:
        return None

    normalized = parsed._replace(
        scheme=parsed.scheme.lower(),
        netloc=parsed.netloc.lower(),
        fragment="",
    )
    return urlunparse(normalized)


def normalize_rendered_text(text: str | None) -> str:
    """Normalize rendered text to reduce noisy diff churn."""
    if not text:
        return ""

    text = text.replace("\x00", "")
    text = _WHITESPACE_RE.sub(" ", text)
    return text.strip().lower()


def rendered_text_hash(text: str | None) -> str | None:
    """Compute deterministic SHA-256 hash for normalized rendered text."""
    normalized = normalize_rendered_text(text)
    if not normalized:
        return None
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def stable_json_hash(value: dict[str, Any]) -> str:
    """Compute a deterministic hash for a JSON-serializable dictionary."""
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
