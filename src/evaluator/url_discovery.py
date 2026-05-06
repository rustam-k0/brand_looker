"""Deterministic URL discovery helpers for crawled target websites."""

from __future__ import annotations

from src.evaluator.browser import CrawlPage
from src.evaluator.claude_adapter import TargetUrlCandidate
from src.evaluator.utils import normalize_url

_CTA_TERMS = [
    "download",
    "signup",
    "sign-up",
    "register",
    "login",
    "log-in",
    "subscribe",
    "pricing",
    "checkout",
    "buy",
    "purchase",
    "install",
    "telegram",
    "t.me",
    "bot",
    "invite",
    "trial",
    "premium",
    "apk",
    "key",
]


def deterministic_target_urls(pages: list[CrawlPage]) -> list[TargetUrlCandidate]:
    """Extract likely CTA/target URLs from crawl pages without AI."""
    found: list[TargetUrlCandidate] = []
    seen: set[str] = set()

    for page in pages:
        for link in page.links:
            normalized = normalize_url(link.url)
            if not normalized or normalized in seen:
                continue

            text = " ".join(
                [
                    normalized.lower(),
                    (link.anchor_text or "").lower(),
                    (link.context_snippet or "").lower(),
                ]
            )
            if not any(term in text for term in _CTA_TERMS):
                continue

            seen.add(normalized)
            found.append(
                TargetUrlCandidate(
                    url=normalized,
                    source_page_url=normalize_url(link.source_page_url),
                    anchor_text=link.anchor_text,
                    dom_selector=link.dom_selector,
                    context_snippet=link.context_snippet,
                    method="deterministic",
                )
            )

    return found


def merge_target_url_candidates(
    first: list[TargetUrlCandidate],
    second: list[TargetUrlCandidate],
) -> list[TargetUrlCandidate]:
    """Merge candidate lists while preserving first-seen order."""
    merged: list[TargetUrlCandidate] = []
    seen: set[str] = set()

    for candidate in first + second:
        normalized = normalize_url(candidate.url)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        candidate.url = normalized
        merged.append(candidate)

    return merged
