"""App store scrapers for Google Play and Apple App Store."""

import httpx
from google_play_scraper import search as gplay_search
from google_play_scraper.exceptions import NotFoundError

from src.storage.models import SourceType

from .base import BaseCollector, CollectorResult


class GooglePlayCollector(BaseCollector):
    """Collect apps from Google Play Store."""

    source_type = SourceType.GOOGLE_PLAY

    async def collect(self) -> list[CollectorResult]:
        """Search Google Play for apps matching the brand."""
        results: list[CollectorResult] = []

        for keyword in [self.brand_name, f"{self.brand_name} vpn"]:
            try:
                # Run synchronous scraper in a separate thread to avoid blocking the event loop
                apps = await asyncio.to_thread(self._search_apps, keyword)
                results.extend(apps)
            except Exception as e:
                print(f"Error searching Google Play for '{keyword}': {e}")

        return results

    def _search_apps(self, query: str) -> list[CollectorResult]:
        """Search Google Play for apps."""
        results: list[CollectorResult] = []

        try:
            apps = gplay_search(query, n_hits=20, lang="en", country="us")

            for app in apps:
                app_id = app.get("appId") or ""
                title = app.get("title") or ""
                developer = app.get("developer") or ""
                description = app.get("description") or ""

                # Skip apps without valid ID
                if not app_id:
                    continue

                if not self._is_relevant(title, description, app_id):
                    continue

                if self.whitelist.is_google_play_whitelisted(
                    package_name=app_id, developer_id=developer
                ):
                    continue

                threat_level = self._assess_threat_level(title, description)

                results.append(
                    CollectorResult(
                        domain=None,
                        url=f"https://play.google.com/store/apps/details?id={app_id}",
                        source_id=app_id,
                        title=title,
                        description=f"Developer: {developer}\n{description[:300]}...",
                        threat_level=threat_level,
                        matched_keyword=query,
                        raw_data={
                            "app_id": app_id,
                            "developer": developer,
                            "score": app.get("score"),
                            "installs": app.get("installs"),
                            "icon": app.get("icon"),
                            "price": app.get("price"),
                            "free": app.get("free"),
                        },
                    )
                )

        except NotFoundError:
            pass
        except Exception as e:
            print(f"Google Play search error: {e}")

        return results

    def _is_relevant(self, title: str, description: str, app_id: str) -> bool:
        """Check if app is relevant to brand monitoring."""
        text = f"{title} {description} {app_id}".lower()
        return self.brand_name.lower() in text

    def _assess_threat_level(self, title: str, description: str) -> str:
        """Assess threat level based on app content."""
        text = f"{title} {description}".lower()

        high_risk = ["free premium", "mod", "crack", "hack", "unlimited"]
        if any(term in text for term in high_risk):
            return "high"

        if self.brand_name.lower() in title.lower():
            return "medium"

        return "low"


class AppStoreCollector(BaseCollector):
    """Collect apps from Apple App Store using iTunes Search API."""

    source_type = SourceType.APP_STORE
    ITUNES_API_URL = "https://itunes.apple.com/search"

    async def collect(self) -> list[CollectorResult]:
        """Search App Store for apps matching the brand."""
        results: list[CollectorResult] = []

        async with httpx.AsyncClient(timeout=30.0) as client:
            for keyword in [self.brand_name, f"{self.brand_name} vpn"]:
                try:
                    apps = await self._search_apps(client, keyword)
                    results.extend(apps)
                except Exception as e:
                    print(f"Error searching App Store for '{keyword}': {e}")

        return results

    async def _search_apps(
        self, client: httpx.AsyncClient, query: str
    ) -> list[CollectorResult]:
        """Search App Store using iTunes API."""
        results: list[CollectorResult] = []

        params = {
            "term": query,
            "country": "us",
            "media": "software",
            "limit": 25,
        }

        response = await client.get(self.ITUNES_API_URL, params=params)

        if response.status_code != 200:
            return results

        data = response.json()
        apps = data.get("results", [])

        for app in apps:
            bundle_id = app.get("bundleId", "")
            title = app.get("trackName", "")
            developer = app.get("artistName", "")
            description = app.get("description", "") or ""

            if not self._is_relevant(title, description, bundle_id):
                continue

            if self.whitelist.is_apple_store_whitelisted(
                bundle_id=bundle_id, developer_id=developer
            ):
                continue

            threat_level = self._assess_threat_level(title, description)
            track_id = app.get("trackId", "")

            results.append(
                CollectorResult(
                    domain=None,
                    url=app.get("trackViewUrl", f"https://apps.apple.com/app/id{track_id}"),
                    source_id=bundle_id,
                    title=title,
                    description=f"Developer: {developer}\n{description[:300]}...",
                    threat_level=threat_level,
                    matched_keyword=query,
                    raw_data={
                        "bundle_id": bundle_id,
                        "track_id": track_id,
                        "developer": developer,
                        "rating": app.get("averageUserRating"),
                        "rating_count": app.get("userRatingCount"),
                        "price": app.get("price"),
                        "icon": app.get("artworkUrl100"),
                    },
                )
            )

        return results

    def _is_relevant(self, title: str, description: str, bundle_id: str) -> bool:
        """Check if app is relevant to brand monitoring."""
        text = f"{title} {description} {bundle_id}".lower()
        return self.brand_name.lower() in text

    def _assess_threat_level(self, title: str, description: str) -> str:
        """Assess threat level based on app content."""
        text = f"{title} {description}".lower()

        if self.brand_name.lower() in title.lower():
            return "medium"

        return "low"
