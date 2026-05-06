"""Classify findings by target type to determine evaluation strategy.

Uses an LLM when available, with a deterministic heuristic fallback.
"""

from __future__ import annotations

import json
import re

import httpx

from src.config import settings
from src.storage.models import Finding, TargetType

# Sources that always indicate app store listings (no AI needed).
APP_LISTING_SOURCES: set[str] = {"google_play", "app_store"}


def _deterministic_classify(finding: Finding) -> str | None:
    """Fast deterministic classification for obvious cases. Returns None if uncertain."""
    source = finding.source or ""

    if source in APP_LISTING_SOURCES:
        return TargetType.APP_LISTING.value

    return None


async def classify_finding_ai(finding: Finding) -> str:
    """Classify a finding using an LLM, falling back to heuristics.

    Returns one of: website, platform_account, app_listing, unknown.
    """
    # Short-circuit obvious cases.
    deterministic = _deterministic_classify(finding)
    if deterministic:
        return deterministic

    base_url = (settings.openai_compat_base_url or "").rstrip("/")
    api_key = settings.openai_compat_api_key

    if not base_url or not api_key:
        return _heuristic_classify(finding)

    try:
        return await _llm_classify(finding, base_url=base_url, api_key=api_key)
    except Exception:
        return _heuristic_classify(finding)


def classify_finding(finding: Finding) -> str:
    """Synchronous deterministic-only classifier (used in sync contexts)."""
    deterministic = _deterministic_classify(finding)
    if deterministic:
        return deterministic
    return _heuristic_classify(finding)


# ---------------------------------------------------------------------------
# Heuristic fallback
# ---------------------------------------------------------------------------

PLATFORM_DOMAINS: set[str] = {
    "facebook.com", "fb.com", "instagram.com", "twitter.com", "x.com",
    "tiktok.com", "linkedin.com", "pinterest.com", "reddit.com",
    "threads.net", "bsky.app",
    "telegram.org", "t.me", "web.telegram.org",
    "discord.com", "discord.gg", "whatsapp.com", "signal.group",
    "youtube.com", "youtu.be", "twitch.tv", "vimeo.com", "dailymotion.com",
    "amazon.com", "ebay.com", "etsy.com", "aliexpress.com", "alibaba.com",
    "github.com", "gitlab.com", "bitbucket.org",
    "medium.com", "substack.com", "wordpress.com", "blogspot.com",
    "tumblr.com", "wix.com", "weebly.com",
    "pastebin.com", "mega.nz", "drive.google.com", "dropbox.com",
    "quora.com", "stackexchange.com", "stackoverflow.com",
}

PLATFORM_SOURCES: set[str] = {"telegram", "github"}


def _extract_root_domain(domain: str) -> str:
    parts = domain.lower().strip().split(".")
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return domain.lower().strip()


def _heuristic_classify(finding: Finding) -> str:
    source = finding.source or ""

    if source in PLATFORM_SOURCES:
        return TargetType.PLATFORM_ACCOUNT.value

    domain = finding.domain or ""
    if domain:
        root = _extract_root_domain(domain)
        if root in PLATFORM_DOMAINS:
            return TargetType.PLATFORM_ACCOUNT.value

    url = finding.url or ""
    if url:
        try:
            from urllib.parse import urlparse
            host = urlparse(url).hostname or ""
            if host and _extract_root_domain(host) in PLATFORM_DOMAINS:
                return TargetType.PLATFORM_ACCOUNT.value
        except Exception:
            pass

    if source in ("certificate_transparency", "domain_typosquatting", "urlscan"):
        return TargetType.WEBSITE.value

    if source == "google_search" and domain:
        return TargetType.WEBSITE.value

    return TargetType.UNKNOWN.value


# ---------------------------------------------------------------------------
# LLM-powered classifier
# ---------------------------------------------------------------------------

_SYSTEM_PROMPT = """\
You classify brand-violation findings by their target type.

Given the finding's source, domain, URL, title, and description, classify it as ONE of:
- "website" — a standalone website/domain operated by the violator (phishing site,
  fake storefront, typosquatting domain)
- "platform_account" — an account/page/channel on a UGC platform where the violator
  is a user, not the site operator (Telegram channel, GitHub repo, Facebook page,
  Reddit post, YouTube video, social media profile, marketplace listing on Amazon/eBay,
  forum post)
- "app_listing" — a mobile app listing on Google Play or Apple App Store
- "unknown" — cannot determine

Return strict JSON: {"target_type": "...", "reason": "brief explanation"}\
"""


async def _llm_classify(
    finding: Finding,
    *,
    base_url: str,
    api_key: str,
) -> str:
    model = settings.openai_compat_model
    timeout = settings.target_eval_timeout_seconds

    info_parts = []
    if finding.source:
        info_parts.append(f"Source: {finding.source}")
    if finding.domain:
        info_parts.append(f"Domain: {finding.domain}")
    if finding.url:
        info_parts.append(f"URL: {finding.url}")
    if finding.title:
        info_parts.append(f"Title: {finding.title}")
    if finding.description:
        desc = finding.description[:500]
        info_parts.append(f"Description: {desc}")

    user_msg = "\n".join(info_parts) or f"Finding ID {finding.id}, no details available"

    payload = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
    }

    headers = {"Authorization": f"Bearer {api_key}"}
    endpoint = f"{base_url}/chat/completions"

    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(endpoint, json=payload, headers=headers)
        response.raise_for_status()
        data = response.json()

    content = _extract_content(data)
    parsed = _parse_json(content)
    target_type = parsed.get("target_type", "unknown")

    valid_types = {t.value for t in TargetType}
    if target_type not in valid_types:
        return TargetType.UNKNOWN.value

    return target_type


def _extract_content(payload: dict) -> str:
    choices = payload.get("choices") or []
    if not choices:
        raise ValueError("No choices in model response")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [p.get("text", "") for p in content if isinstance(p, dict)]
        return "\n".join(p for p in parts if p)
    raise ValueError("Unsupported content format")


def _parse_json(content: str) -> dict:
    try:
        parsed = json.loads(content)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    return {}


def should_crawl_metadata(target_type: str | None) -> bool:
    """Whether to run WHOIS/metadata collection for this target type."""
    return target_type in (TargetType.WEBSITE.value, TargetType.UNKNOWN.value, None)


def should_deep_crawl(target_type: str | None) -> bool:
    """Whether to run deep site crawl + target URL discovery."""
    return target_type in (TargetType.WEBSITE.value, TargetType.UNKNOWN.value, None)
