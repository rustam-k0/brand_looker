"""Claude headless adapter for extracting CTA/target URLs from crawl corpora."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

from src.config import settings
from src.evaluator.browser import CrawlPage
from src.evaluator.utils import normalize_url


@dataclass
class TargetUrlCandidate:
    """A discovered target URL and its provenance."""

    url: str
    source_page_url: str | None = None
    anchor_text: str | None = None
    dom_selector: str | None = None
    context_snippet: str | None = None
    method: str = "claude_headless"


class ClaudeHeadlessExtractor:
    """Call Claude Code in headless mode and parse structured CTA URL output."""

    def __init__(self, command: str | None = None) -> None:
        self.command = command or settings.claude_headless_cmd

    async def extract_target_urls(self, pages: list[CrawlPage]) -> list[TargetUrlCandidate]:
        """Extract CTA URLs from crawl pages with Claude headless."""
        if not pages:
            return []

        prompt = self._build_prompt(pages)
        schema = self._response_schema()

        cmd = [
            self.command,
            "--bare",
            "-p",
            prompt,
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(schema, separators=(",", ":"), ensure_ascii=True),
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError:
            return []

        stdout, _stderr = await process.communicate()
        if process.returncode != 0:
            return []

        try:
            payload = json.loads(stdout.decode("utf-8"))
        except Exception:
            return []

        raw_items = self._extract_structured_urls(payload)
        return self._normalize_candidates(raw_items)

    def _build_prompt(self, pages: list[CrawlPage]) -> str:
        compact_pages = []
        for page in pages:
            compact_pages.append(
                {
                    "url": page.url,
                    "title": page.title[:200],
                    "text_excerpt": (page.text or "")[:2500],
                    "links": [
                        {
                            "url": link.url,
                            "anchor_text": (link.anchor_text or "")[:300],
                            "dom_selector": link.dom_selector,
                            "context_snippet": (link.context_snippet or "")[:400],
                        }
                        for link in page.links[:200]
                    ],
                }
            )

        corpus = json.dumps(compact_pages, ensure_ascii=True)
        return (
            "You are analyzing crawled website pages to identify CTA or target URLs used by a suspicious site. "
            "Return only URLs that are actionable destinations such as download, signup, login, pricing, "
            "checkout/payment, bot links, invite links, app installs, key distribution, or outbound targets. "
            "Do not include generic navigation URLs unless they are clearly CTA paths. "
            "Use the provided links and context to fill provenance fields.\n\n"
            f"CRAWL_CORPUS_JSON:\n{corpus}\n"
        )

    def _response_schema(self) -> dict[str, Any]:
        return {
            "type": "object",
            "properties": {
                "target_urls": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "url": {"type": "string"},
                            "source_page_url": {"type": "string"},
                            "anchor_text": {"type": "string"},
                            "dom_selector": {"type": "string"},
                            "context_snippet": {"type": "string"},
                        },
                        "required": ["url"],
                    },
                }
            },
            "required": ["target_urls"],
        }

    def _extract_structured_urls(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        if "structured_output" in payload and isinstance(payload["structured_output"], dict):
            return payload["structured_output"].get("target_urls") or []

        # Some compatible providers may place the content in result.
        result = payload.get("result")
        if isinstance(result, str):
            try:
                result_json = json.loads(result)
                if isinstance(result_json, dict):
                    return result_json.get("target_urls") or []
            except Exception:
                return []

        return []

    def _normalize_candidates(self, items: list[dict[str, Any]]) -> list[TargetUrlCandidate]:
        candidates: list[TargetUrlCandidate] = []
        seen: set[str] = set()

        for item in items:
            if not isinstance(item, dict):
                continue
            normalized = normalize_url(item.get("url"))
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)

            candidates.append(
                TargetUrlCandidate(
                    url=normalized,
                    source_page_url=normalize_url(item.get("source_page_url")),
                    anchor_text=(item.get("anchor_text") or None),
                    dom_selector=(item.get("dom_selector") or None),
                    context_snippet=(item.get("context_snippet") or None),
                    method="claude_headless",
                )
            )

        return candidates
