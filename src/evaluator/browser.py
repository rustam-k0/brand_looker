"""Headless browser helpers for target evaluation and crawling."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from src.evaluator.utils import normalize_url


class BrowserUnavailableError(RuntimeError):
    """Raised when the browser backend is unavailable."""


@dataclass
class ExtractedLink:
    """A link extracted from a crawled page."""

    url: str
    source_page_url: str
    anchor_text: str | None = None
    dom_selector: str | None = None
    context_snippet: str | None = None


@dataclass
class PageSnapshot:
    """Rendered page snapshot."""

    requested_url: str
    final_url: str
    http_status: int | None
    title: str
    text: str


@dataclass
class CrawlPage:
    """Crawled page content and links."""

    url: str
    title: str
    text: str
    http_status: int | None
    links: list[ExtractedLink] = field(default_factory=list)


async def _load_playwright() -> Any:
    try:
        from playwright.async_api import async_playwright
    except Exception as exc:  # pragma: no cover - environment dependent
        raise BrowserUnavailableError(
            "Playwright is not available. Install playwright and browser binaries before running target evaluation."
        ) from exc

    return async_playwright


class ChromePageRenderer:
    """Render individual pages with a forced Chrome user-agent."""

    def __init__(self, user_agent: str, timeout_seconds: int) -> None:
        self.user_agent = user_agent
        self.timeout_ms = max(1, timeout_seconds) * 1000

    async def render(self, url: str, screenshot_path: Path | None = None) -> PageSnapshot:
        """Render a page and optionally capture a full-page screenshot."""
        async_playwright = await _load_playwright()

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                context = await browser.new_context(user_agent=self.user_agent)
                page = await context.new_page()
                response = await page.goto(url, wait_until="networkidle", timeout=self.timeout_ms)
                await page.wait_for_timeout(200)

                text = await page.evaluate(
                    """() => {
                        if (!document.body) return "";
                        return document.body.innerText || "";
                    }"""
                )
                title = await page.title()

                if screenshot_path is not None:
                    screenshot_path.parent.mkdir(parents=True, exist_ok=True)
                    await page.screenshot(path=str(screenshot_path), full_page=True)

                return PageSnapshot(
                    requested_url=url,
                    final_url=page.url,
                    http_status=response.status if response is not None else None,
                    title=title,
                    text=text,
                )
            finally:
                await browser.close()


class ChromeSiteCrawler:
    """Crawl same-host pages using a Chrome user-agent and extract links."""

    def __init__(self, user_agent: str, timeout_seconds: int) -> None:
        self.user_agent = user_agent
        self.timeout_ms = max(1, timeout_seconds) * 1000

    async def crawl(
        self,
        start_url: str,
        *,
        max_pages: int,
        max_seconds: int,
    ) -> list[CrawlPage]:
        """Crawl same-host pages with hard limits."""
        normalized_start = normalize_url(start_url)
        if not normalized_start:
            return []

        async_playwright = await _load_playwright()

        queue: deque[str] = deque([normalized_start])
        seen: set[str] = set()
        queued: set[str] = {normalized_start}
        pages: list[CrawlPage] = []
        deadline = time.monotonic() + max(1, max_seconds)

        start_host = urlparse(normalized_start).netloc.lower()
        allowed_hosts = {start_host}

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                context = await browser.new_context(user_agent=self.user_agent)

                while queue and len(pages) < max_pages and time.monotonic() < deadline:
                    candidate = queue.popleft()
                    queued.discard(candidate)

                    if candidate in seen:
                        continue
                    seen.add(candidate)

                    page = await context.new_page()
                    try:
                        response = await page.goto(
                            candidate,
                            wait_until="domcontentloaded",
                            timeout=self.timeout_ms,
                        )
                        await page.wait_for_timeout(150)

                        current_url = normalize_url(page.url) or candidate
                        current_host = urlparse(current_url).netloc.lower()

                        # Keep redirects on the first page in-scope.
                        if len(pages) == 0 and current_host:
                            allowed_hosts.add(current_host)

                        title = await page.title()
                        text = await page.evaluate(
                            """() => {
                                if (!document.body) return "";
                                return document.body.innerText || "";
                            }"""
                        )

                        raw_links = await page.evaluate(
                            """() => {
                                const rows = [];
                                const anchors = document.querySelectorAll('a[href]');
                                for (const a of anchors) {
                                    const href = a.href || '';
                                    if (!href) continue;
                                    const text = (a.innerText || a.textContent || '').trim().slice(0, 300);
                                    const className = (a.className || '').toString().trim().split(/\\s+/).filter(Boolean).slice(0, 2).join('.');
                                    const selector = a.id ? `a#${a.id}` : (className ? `a.${className}` : 'a');
                                    const context = (a.closest('section,article,main,div')?.innerText || '').trim().slice(0, 500);
                                    rows.push({ href, text, selector, context });
                                }
                                return rows;
                            }"""
                        )

                        extracted_links: list[ExtractedLink] = []
                        for row in raw_links:
                            href = normalize_url(row.get("href"))
                            if not href:
                                continue

                            host = urlparse(href).netloc.lower()
                            if host not in allowed_hosts:
                                continue

                            extracted_links.append(
                                ExtractedLink(
                                    url=href,
                                    source_page_url=current_url,
                                    anchor_text=row.get("text") or None,
                                    dom_selector=row.get("selector") or None,
                                    context_snippet=row.get("context") or None,
                                )
                            )

                            if href not in seen and href not in queued:
                                queue.append(href)
                                queued.add(href)

                        pages.append(
                            CrawlPage(
                                url=current_url,
                                title=title,
                                text=text,
                                http_status=response.status if response is not None else None,
                                links=extracted_links,
                            )
                        )
                    except Exception:
                        # Individual page failures should not abort the full crawl.
                        continue
                    finally:
                        await page.close()
            finally:
                await browser.close()

        return pages
