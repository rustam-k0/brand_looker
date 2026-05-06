import asyncio
import httpx


from src.config import settings
from src.storage.models import SourceType

from .base import BaseCollector, CollectorResult


class GoogleSearchCollector(BaseCollector):
    """Collect search results from Google Custom Search API."""

    source_type = SourceType.GOOGLE_SEARCH

    # High-risk domains/patterns
    HIGH_RISK_DOMAINS = [
        "apkpure", "apkmirror", "apkcombo", "apk", "mod",
        "crack", "keygen", "serial", "patch",
    ]

    # Sites commonly used for phishing/abuse
    SUSPICIOUS_SITES = [
        "t.me",  # Telegram (need to verify each)
    ]

    async def collect(self) -> list[CollectorResult]:
        """Search Google for brand-related content."""
        if not settings.google_api_key or not settings.google_cse_id:
            print("Google API credentials not configured, skipping Google Search collector")
            return []

        results: list[CollectorResult] = []

        # Use httpx for async calls with reasonable timeouts
        async with httpx.AsyncClient(timeout=10.0) as client:
            for keyword in self.keywords:
                try:
                    # Get first 20 results (2 pages)
                    search_results = await self._search_with_pagination(client, keyword, max_results=20)
                    results.extend(search_results)
                except Exception as e:
                    print(f"Error searching Google for '{keyword}': {e}")

        return results

    async def _search_with_pagination(
        self, client: httpx.AsyncClient, query: str, max_results: int = 20
    ) -> list[CollectorResult]:
        """Execute a Google Custom Search query with pagination."""
        results: list[CollectorResult] = []
        
        start = 1
        while start <= max_results:
            try:
                response = await client.get(
                    "https://www.googleapis.com/customsearch/v1",
                    params={
                        "key": settings.google_api_key,
                        "cx": settings.google_cse_id,
                        "q": query,
                        "num": 10,
                        "start": start,
                    }
                )

                if response.status_code == 403:
                    print("Google API error: 403 (Permission Denied). "
                          "Please ensure 'Custom Search API' is enabled in your Google Cloud Console "
                          "for this API key and that your CSE ID (cx) is correct.")
                    break

                if response.status_code == 429:
                    print("Google API rate limit exceeded")
                    break
                
                if response.status_code != 200:
                    print(f"Google API error: {response.status_code} {response.text}")
                    break

                data = response.json()
                items = data.get("items", [])
                if not items:
                    break

                for item in items:
                    url = item.get("link", "")
                    title = item.get("title", "")
                    snippet = item.get("snippet", "")
                    domain = self.extract_domain(url)

                    if not self._is_relevant(url, title, snippet):
                        continue

                    threat_level = self._assess_threat_level(url, domain, title, snippet)

                    results.append(
                        CollectorResult(
                            domain=domain,
                            url=url,
                            source_id=url,
                            title=title,
                            description=snippet,
                            threat_level=threat_level,
                            matched_keyword=query,
                            raw_data={
                                "display_link": item.get("displayLink"),
                                "formatted_url": item.get("formattedUrl"),
                                "html_snippet": item.get("htmlSnippet"),
                            },
                        )
                    )

                start += 10

            except Exception as e:
                print(f"Error in Google Search pagination for '{query}': {e}")
                break

        return results

    def _is_relevant(self, url: str, title: str, snippet: str) -> bool:
        """Check if search result is relevant to brand monitoring."""
        text = f"{url} {title} {snippet}".lower()

        # Match any configured keyword (already normalized to lowercase in __init__)
        for variant in self.keywords:
            if variant in text:
                return True

        return False

    def _assess_threat_level(
        self, url: str, domain: str | None, title: str, snippet: str
    ) -> str:
        """Assess threat level with special handling for known patterns."""
        url_lower = url.lower()
        text = f"{domain or ''} {title} {snippet}".lower()

        # Telegram bots are high risk unless whitelisted
        if "t.me" in url_lower and "bot" in url_lower:
            return "high"

        # APK/mod sites are high risk
        if any(term in url_lower for term in self.HIGH_RISK_DOMAINS):
            return "high"

        # Crack/keygen mentions
        if any(term in text for term in ["crack", "keygen", "serial", "patch", "mod apk"]):
            return "high"

        # Free download mentions
        if "free" in text and "download" in text:
            return "medium"

        # Use base threat assessment
        return self.determine_threat_level(domain=domain, title=title, description=snippet)


class BraveSearchCollector(BaseCollector):
    """Collect search results from Brave Search API."""

    source_type = SourceType.BRAVE_SEARCH

    # High-risk domains/patterns
    HIGH_RISK_DOMAINS = [
        "apkpure", "apkmirror", "apkcombo", "apk", "mod",
        "crack", "keygen", "serial", "patch",
    ]

    async def collect(self) -> list[CollectorResult]:
        """Search Brave for brand-related content."""
        if not settings.brave_api_key:
            print("Brave API key not configured, skipping Brave Search collector")
            return []

        results: list[CollectorResult] = []

        async with httpx.AsyncClient() as client:
            for i, keyword in enumerate(self.keywords):
                if i > 0:
                    await asyncio.sleep(1)  # Respect free tier rate limit (1 req/sec)
                try:
                    response = await client.get(
                        "https://api.search.brave.com/res/v1/web/search",
                        headers={
                            "X-Subscription-Token": settings.brave_api_key,
                            "Accept": "application/json",
                        },
                        params={
                            "q": keyword,
                            "count": 20,
                        },
                    )

                    if response.status_code != 200:
                        print(f"Error searching Brave for '{keyword}': {response.status_code} {response.text}")
                        continue

                    data = response.json()
                    web_results = data.get("web", {}).get("results", [])

                    for item in web_results:
                        url = item.get("url", "")
                        title = item.get("title", "")
                        snippet = item.get("description", "")
                        domain = self.extract_domain(url)

                        if not self._is_relevant(url, title, snippet):
                            continue

                        threat_level = self._assess_threat_level(url, domain, title, snippet)

                        results.append(
                            CollectorResult(
                                domain=domain,
                                url=url,
                                source_id=url,
                                title=title,
                                description=snippet,
                                threat_level=threat_level,
                                matched_keyword=keyword,
                                raw_data=item,
                            )
                        )
                except Exception as e:
                    print(f"Error searching Brave for '{keyword}': {e}")

        return results

    def _is_relevant(self, url: str, title: str, snippet: str) -> bool:
        """Check if search result is relevant to brand monitoring."""
        text = f"{url} {title} {snippet}".lower()

        # Match any configured keyword (already normalized to lowercase in __init__)
        for variant in self.keywords:
            if variant in text:
                return True

        return False

    def _assess_threat_level(
        self, url: str, domain: str | None, title: str, snippet: str
    ) -> str:
        """Assess threat level with special handling for known patterns."""
        url_lower = url.lower()
        text = f"{domain or ''} {title} {snippet}".lower()

        # Telegram bots are high risk unless whitelisted
        if "t.me" in url_lower and "bot" in url_lower:
            return "high"

        # APK/mod sites are high risk
        if any(term in url_lower for term in self.HIGH_RISK_DOMAINS):
            return "high"

        # Crack/keygen mentions
        if any(term in text for term in ["crack", "keygen", "serial", "patch", "mod apk"]):
            return "high"

        # Free download mentions
        if "free" in text and "download" in text:
            return "medium"

        # Use base threat assessment
        return self.determine_threat_level(domain=domain, title=title, description=snippet)
