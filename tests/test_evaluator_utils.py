"""Unit tests for evaluator utility helpers."""

from __future__ import annotations

from src.evaluator.utils import (
    canonical_target_candidates,
    normalize_rendered_text,
    normalize_url,
    rendered_text_hash,
)
from src.storage.models import Finding


def _finding(*, url: str | None, domain: str | None) -> Finding:
    return Finding(source="manual", content_hash="hash", url=url, domain=domain)


def test_canonical_target_candidates_prefers_url_then_domain_fallbacks() -> None:
    finding = _finding(url="Example.com/path", domain="Example.com")

    candidates = canonical_target_candidates(finding)

    assert candidates == [
        "https://example.com/path",
        "https://example.com",
        "http://example.com",
    ]


def test_normalize_url_rejects_non_http_schemes() -> None:
    assert normalize_url("javascript:alert(1)") is None
    assert normalize_url("mailto:test@example.com") is None


def test_rendered_text_hash_is_stable_after_whitespace_normalization() -> None:
    left = normalize_rendered_text("Hello   world\nfrom\tTarget")
    right = normalize_rendered_text("  hello world from target  ")

    assert left == right
    assert rendered_text_hash(left) == rendered_text_hash(right)
