"""Deduplication logic for findings."""

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.storage.models import Finding


def normalize_domain(domain: str | None) -> str | None:
    """Normalize domain by removing common prefixes (www, api, etc)."""
    if not domain:
        return None
    domain = domain.lower().strip()
    prefixes = ["www.", "api.", "app.", "m.", "mobile.", "cdn.", "static.", "web."]
    for prefix in prefixes:
        if domain.startswith(prefix):
            domain = domain[len(prefix):]
    return domain


def compute_content_hash(
    source: str,
    domain: str | None = None,
    url: str | None = None,
    source_id: str | None = None,
    **extra: Any,
) -> str:
    """Compute a unique hash for deduplication.

    Hash is based on normalized domain to merge subdomains and sources.
    """
    # Primary key is the normalized domain
    if domain:
        key = normalize_domain(domain) or domain.lower().strip()
    elif url:
        # Extract domain from URL for deduplication
        from urllib.parse import urlparse
        try:
            parsed = urlparse(url)
            if parsed.netloc:
                key = normalize_domain(parsed.netloc) or parsed.netloc.lower()
            else:
                key = url.lower().strip()
        except Exception:
            key = url.lower().strip()
    elif source_id:
        key = f"{source}:{source_id}"
    else:
        key = source

    return hashlib.sha256(key.encode()).hexdigest()


class Deduplicator:
    """Handle deduplication of findings."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def is_duplicate(self, content_hash: str) -> bool:
        """Check if a finding with this hash already exists."""
        result = await self.session.execute(
            select(Finding.id).where(Finding.content_hash == content_hash).limit(1)
        )
        return result.scalar_one_or_none() is not None

    async def get_existing(self, content_hash: str) -> Finding | None:
        """Get existing finding by hash."""
        result = await self.session.execute(
            select(Finding).where(Finding.content_hash == content_hash)
        )
        return result.scalar_one_or_none()

    async def get_by_domain(self, domain: str) -> Finding | None:
        """Get existing finding by domain."""
        result = await self.session.execute(
            select(Finding).where(Finding.domain == domain.lower())
        )
        return result.scalar_one_or_none()

    async def create_or_update(
        self,
        source: str,
        content_hash: str,
        domain: str | None = None,
        url: str | None = None,
        source_id: str | None = None,
        title: str | None = None,
        description: str | None = None,
        threat_level: str = "medium",
        matched_keyword: str | None = None,
        raw_data: dict | None = None,
    ) -> tuple[Finding, bool]:
        """Create a new finding or merge with existing one.

        If a finding with the same domain exists, merge the sources.

        Returns:
            Tuple of (finding, is_new)
        """
        existing = await self.get_existing(content_hash)

        if existing:
            # Merge source info into existing finding
            self._merge_source(existing, source, raw_data, matched_keyword)

            # Upgrade threat level if new one is higher
            threat_priority = {"low": 1, "medium": 2, "high": 3, "critical": 4}
            if threat_priority.get(threat_level, 0) > threat_priority.get(existing.threat_level, 0):
                existing.threat_level = threat_level

            return existing, False

        # Create new finding with sources list
        source_entry = {
            "source": source,
            "source_id": source_id,
            "matched_keyword": matched_keyword,
        }
        # Copy relevant fields from raw_data (avoid circular ref)
        if raw_data:
            for key in ["screenshot", "ip", "country", "urlscan_id", "scan_time"]:
                if key in raw_data:
                    source_entry[key] = raw_data[key]

        finding_raw_data = dict(raw_data) if raw_data else {}
        finding_raw_data["sources"] = [source_entry]

        finding = Finding(
            source=source,  # Primary source
            content_hash=content_hash,
            domain=domain.lower() if domain else None,
            url=url,
            source_id=source_id,
            title=title,
            description=description,
            threat_level=threat_level,
            matched_keyword=matched_keyword,
            raw_data=json.dumps(finding_raw_data),
        )

        self.session.add(finding)
        return finding, True

    def _merge_source(
        self,
        finding: Finding,
        source: str,
        raw_data: dict | None,
        matched_keyword: str | None,
    ) -> None:
        """Merge a new source into an existing finding."""
        try:
            existing_data = json.loads(finding.raw_data) if finding.raw_data else {}
        except (json.JSONDecodeError, TypeError):
            existing_data = {}

        sources = existing_data.get("sources", [])

        # Check if this source is already recorded
        source_exists = any(s.get("source") == source for s in sources)
        if not source_exists:
            source_entry = {
                "source": source,
                "matched_keyword": matched_keyword,
            }
            if raw_data:
                for key in ["screenshot", "ip", "country", "urlscan_id", "scan_time"]:
                    if key in raw_data:
                        source_entry[key] = raw_data[key]
            sources.append(source_entry)
            existing_data["sources"] = sources
            finding.raw_data = json.dumps(existing_data)

            # Update the source field to show multiple sources
            all_sources = list(set(s.get("source") for s in sources))
            finding.source = ", ".join(sorted(all_sources))
