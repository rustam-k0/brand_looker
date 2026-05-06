"""Base collector class for all data sources."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.processors.deduplication import Deduplicator, compute_content_hash
from src.processors.whitelist_filter import WhitelistChecker
from src.storage.models import Finding, ScanRun, SourceType


@dataclass
class CollectorResult:
    """Result from a single collector finding."""

    domain: str | None = None
    url: str | None = None
    source_id: str | None = None
    title: str | None = None
    description: str | None = None
    threat_level: str = "medium"
    matched_keyword: str | None = None
    raw_data: dict = field(default_factory=dict)
    is_whitelisted: bool = False


class BaseCollector(ABC):
    """Abstract base class for all collectors."""

    source_type: SourceType

    def __init__(
        self,
        session: AsyncSession,
        whitelist_checker: WhitelistChecker | None = None,
    ):
        self.session = session
        self.whitelist = whitelist_checker or WhitelistChecker()
        self.deduplicator = Deduplicator(session)
        self.brand_name = settings.brand_name
        self.brand_domain = settings.brand_domain
        # Normalize keywords to lowercase and remove duplicates for broad coverage
        self.keywords = settings.effective_search_keywords

    @abstractmethod
    async def collect(self) -> list[CollectorResult]:
        """Collect findings from the data source.

        Returns:
            List of collector results (before deduplication/filtering)
        """
        pass

    def is_whitelisted(self, result: CollectorResult) -> bool:
        """Check if a result should be filtered by whitelist."""
        if result.domain and self.whitelist.is_domain_whitelisted(result.domain):
            return True
        if result.url and self.whitelist.is_url_whitelisted(result.url):
            return True
        return False

    async def run(self) -> tuple[list[Finding], ScanRun | None]:
        """Execute the collector and store findings.

        Returns:
            Tuple of (new_findings, scan_run)
        """
        new_findings: list[Finding] = []
        scan_run: ScanRun | None = None

        try:
            # Collect results first (can take a long time, e.g., network timeouts)
            # We do this BEFORE starting a DB transaction to avoid locking SQLite
            results = await self.collect()

            # Now start the transaction to store results
            scan_run = ScanRun(source=self.source_type.value)
            self.session.add(scan_run)

            for result in results:
                if self.is_whitelisted(result):
                    result.is_whitelisted = True
                    continue

                content_hash = compute_content_hash(
                    source=self.source_type.value,
                    domain=result.domain,
                    url=result.url,
                    source_id=result.source_id,
                )

                finding, is_new = await self.deduplicator.create_or_update(
                    source=self.source_type.value,
                    content_hash=content_hash,
                    domain=result.domain,
                    url=result.url,
                    source_id=result.source_id,
                    title=result.title,
                    description=result.description,
                    threat_level=result.threat_level,
                    matched_keyword=result.matched_keyword,
                    raw_data=result.raw_data,
                )

                if is_new:
                    new_findings.append(finding)

            scan_run.status = "completed"
            scan_run.findings_count = len(results)
            scan_run.new_findings_count = len(new_findings)
            scan_run.completed_at = datetime.utcnow()

        except Exception as e:
            if scan_run:
                scan_run.status = "failed"
                scan_run.error_message = str(e)
                scan_run.completed_at = datetime.utcnow()
            raise

        return new_findings, scan_run

    def extract_domain(self, url: str) -> str | None:
        """Extract domain from URL."""
        from urllib.parse import urlparse

        try:
            parsed = urlparse(url)
            return parsed.netloc or None
        except Exception:
            return None

    def determine_threat_level(
        self,
        domain: str | None = None,
        title: str | None = None,
        description: str | None = None,
    ) -> str:
        """Determine threat level based on content analysis."""
        text = " ".join(filter(None, [domain, title, description])).lower()

        high_risk_keywords = [
            "crack",
            "keygen",
            "premium free",
            "download apk",
            "mod apk",
            "hack",
            "serial",
            "patch",
            "cracked",
        ]

        medium_risk_keywords = [
            "download",
            "free",
            "apk",
            "alternative",
        ]

        if any(kw in text for kw in high_risk_keywords):
            return "high"
        if any(kw in text for kw in medium_risk_keywords):
            return "medium"

        return "low"
