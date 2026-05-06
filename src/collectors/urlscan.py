"""URLScan.io collector for finding pages mentioning the brand."""

import asyncio

import httpx

from src.config import settings
from src.storage.models import SourceType

from .base import BaseCollector, CollectorResult


class URLScanCollector(BaseCollector):
    """Search URLScan.io for pages mentioning the brand."""

    source_type = SourceType.URLSCAN

    API_URL = "https://urlscan.io/api/v1/search/"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.brand_terms = settings.effective_brand_terms
        self.key_leak_indicators = settings.key_leak_indicators

    def _wildcard_terms(self) -> list[str]:
        """Terms safe for URLScan wildcard searches."""
        terms: list[str] = []
        for term in [*self.brand_terms, *self.key_leak_indicators]:
            normalized = term.lower().strip()
            if not normalized:
                continue
            terms.append(normalized)
            compact = normalized.replace(" ", "").replace("-", "").replace("_", "")
            if compact and compact != normalized:
                terms.append(compact)
        return list(dict.fromkeys(terms))

    def _build_search_patterns(self) -> tuple[list[str], list[str]]:
        """Build URLScan queries from the configured brand profile."""
        wildcard_terms = self._wildcard_terms()
        body_terms = list(dict.fromkeys([*self.brand_terms, *self.keywords]))

        patterns: list[str] = []
        for term in wildcard_terms:
            if " " in term:
                patterns.append(f'page.title:"{term}"')
                continue
            patterns.extend(
                [
                    f"page.domain:*{term}*",
                    f"page.url:*{term}*",
                    f"page.domain:t.me AND page.url:*{term}*",
                    f'page.title:"{term}"',
                ]
            )

        return patterns, body_terms

    async def collect(self) -> list[CollectorResult]:
        """Search URLScan.io for brand mentions."""
        results: list[CollectorResult] = []
        seen_urls: set[str] = set()

        all_patterns, body_searches = self._build_search_patterns()

        async with httpx.AsyncClient(timeout=45.0) as client:
            # Run main pattern searches in parallel
            tasks = [self._search(client, pattern) for pattern in all_patterns]
            # Run body searches in parallel
            tasks.extend([self._search(client, f'page.body:"{term}"') for term in body_searches])
            
            batch_results = await asyncio.gather(*tasks, return_exceptions=True)
            
            for i, matches in enumerate(batch_results):
                if isinstance(matches, Exception):
                    # We don't print full pattern to keep logs clean
                    print(f"URLScan search error in one of the patterns: {matches}")
                    continue
                    
                for result in matches:
                    if result.url not in seen_urls:
                        seen_urls.add(result.url)
                        results.append(result)

        return results

    async def _search(self, client: httpx.AsyncClient, query: str) -> list[CollectorResult]:
        """Execute a URLScan.io search query."""
        results: list[CollectorResult] = []

        params = {
            "q": query,
            "size": 100,
        }

        headers = {}
        if settings.urlscan_api_key:
            headers["API-Key"] = settings.urlscan_api_key

        response = await client.get(self.API_URL, params=params, headers=headers)

        if response.status_code == 429:
            print("URLScan rate limit exceeded")
            return results

        if response.status_code != 200:
            return results

        data = response.json()

        for item in data.get("results", []):
            page = item.get("page", {})
            task = item.get("task", {})

            url = page.get("url", "")
            domain = page.get("domain", "")
            title = page.get("title", "") or ""

            if not url:
                continue

            # Must contain brand variant to be relevant
            if not self._is_relevant(url, domain, title):
                continue

            # Skip whitelisted
            if self.whitelist.is_domain_whitelisted(domain):
                continue
            if self.whitelist.is_url_whitelisted(url):
                continue

            threat_level = self._assess_threat_level(url, domain, title)

            results.append(
                CollectorResult(
                    domain=domain,
                    url=url,
                    source_id=item.get("_id", url),
                    title=title or f"Page on {domain}",
                    description=f"Found via URLScan.io. IP: {page.get('ip', 'unknown')}",
                    threat_level=threat_level,
                    matched_keyword=query,
                    raw_data={
                        "urlscan_id": item.get("_id"),
                        "ip": page.get("ip"),
                        "country": page.get("country"),
                        "server": page.get("server"),
                        "scan_time": task.get("time"),
                        "screenshot": f"https://urlscan.io/screenshots/{item.get('_id')}.png",
                    },
                )
            )

        return results

    def _is_relevant(self, url: str, domain: str, title: str) -> bool:
        """Check if result contains brand variant."""
        url_lower = url.lower()
        domain_lower = domain.lower()

        brand_variants = self._wildcard_terms()
        key_leak_patterns = [indicator.lower() for indicator in self.key_leak_indicators]

        # For Telegram: only match if brand is in the URL/path itself
        # (not just mentioned in page content)
        if "t.me" in domain_lower or "telegram" in domain_lower:
            return any(variant in url_lower for variant in brand_variants)

        # Check for key leak patterns in domain
        if any(pattern in domain_lower for pattern in key_leak_patterns):
            return True

        # For other sites: check URL, domain, and title
        text = f"{url_lower} {domain_lower} {title.lower()}"
        return any(variant in text for variant in brand_variants)

    def _assess_threat_level(self, url: str, domain: str, title: str) -> str:
        """Assess threat level based on URL patterns."""
        url_lower = url.lower()
        domain_lower = domain.lower()
        text = f"{domain} {title}".lower()

        # Configured key leak domains - critical risk
        key_leak_patterns = [indicator.lower() for indicator in self.key_leak_indicators]
        if any(pattern in domain_lower for pattern in key_leak_patterns):
            return "critical"

        # Telegram bots - high risk
        if "t.me" in domain_lower and "bot" in url_lower:
            return "high"

        # Known abuse indicators
        high_risk_terms = ["apk", "mod", "crack", "keygen", "serial", "patch", "hack"]
        if any(term in url_lower for term in high_risk_terms):
            return "high"

        # Suspicious TLDs
        suspicious_tlds = [".tk", ".ml", ".ga", ".cf", ".gq", ".ru", ".su", ".cn"]
        if any(domain_lower.endswith(tld) for tld in suspicious_tlds):
            return "high"

        # Bot-related domains
        if "bot" in domain_lower:
            return "high"

        # Download sites
        if "download" in domain_lower or "download" in url_lower:
            return "high"

        # Free/premium mentions
        if any(term in text for term in ["free", "premium", "pro", "vip"]):
            return "medium"

        return "medium"
