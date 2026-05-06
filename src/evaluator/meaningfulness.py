"""Meaningful-content classification for website availability decisions."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx

from src.config import settings
from src.evaluator.utils import normalize_rendered_text


_ERROR_MARKERS = [
    "404",
    "page not found",
    "not found",
    "access denied",
    "forbidden",
    "service unavailable",
    "bad gateway",
    "gateway timeout",
    "domain parked",
    "this site can’t be reached",
    "this site can't be reached",
    "error",
]


@dataclass
class MeaningfulnessResult:
    """Classification result for rendered page content."""

    is_meaningful: bool
    reason: str


class MeaningfulnessClassifier:
    """Classify whether fetched content is meaningful for availability checks."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout_seconds: int | None = None,
    ) -> None:
        self.base_url = (base_url or settings.openai_compat_base_url or "").rstrip("/")
        self.api_key = api_key or settings.openai_compat_api_key
        self.model = model or settings.openai_compat_model
        self.timeout_seconds = timeout_seconds or settings.target_eval_timeout_seconds

    async def classify(
        self,
        *,
        page_url: str,
        title: str,
        text: str,
        http_status: int | None,
    ) -> MeaningfulnessResult:
        """Classify a rendered page as meaningful or not."""
        heuristic = self._heuristic_classification(title=title, text=text, http_status=http_status)
        if not self.base_url or not self.api_key:
            return heuristic

        try:
            ai_result = await self._classify_via_llm(
                page_url=page_url,
                title=title,
                text=text,
                http_status=http_status,
            )
            return ai_result
        except Exception:
            # Fail closed to deterministic behavior if the AI endpoint is unavailable.
            return heuristic

    def _heuristic_classification(
        self,
        *,
        title: str,
        text: str,
        http_status: int | None,
    ) -> MeaningfulnessResult:
        normalized = normalize_rendered_text(text)
        if http_status is not None and http_status >= 400:
            return MeaningfulnessResult(False, f"http_error_{http_status}")

        if not normalized:
            return MeaningfulnessResult(False, "empty_content")

        if len(normalized) < 120:
            return MeaningfulnessResult(False, "insufficient_content")

        combined = f"{title} {normalized}".lower()
        for marker in _ERROR_MARKERS:
            if marker in combined:
                return MeaningfulnessResult(False, f"error_marker:{marker}")

        return MeaningfulnessResult(True, "heuristic_ok")

    async def _classify_via_llm(
        self,
        *,
        page_url: str,
        title: str,
        text: str,
        http_status: int | None,
    ) -> MeaningfulnessResult:
        excerpt = text.strip()
        if len(excerpt) > 5000:
            excerpt = excerpt[:5000]

        payload = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You classify whether a fetched webpage has meaningful content. "
                        "Return strict JSON with keys: meaningful (boolean), reason (string)."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        "Decide if this page is meaningful and available.\n"
                        f"URL: {page_url}\n"
                        f"HTTP status: {http_status}\n"
                        f"Title: {title}\n"
                        f"Rendered text excerpt:\n{excerpt}\n"
                    ),
                },
            ],
        }

        headers = {"Authorization": f"Bearer {self.api_key}"}
        endpoint = f"{self.base_url}/chat/completions"

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.post(endpoint, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()

        content = self._extract_message_content(data)
        parsed = self._parse_model_json(content)
        meaningful = bool(parsed.get("meaningful", False))
        reason = str(parsed.get("reason", "model_unknown"))
        return MeaningfulnessResult(is_meaningful=meaningful, reason=reason)

    def _extract_message_content(self, payload: dict[str, Any]) -> str:
        choices = payload.get("choices") or []
        if not choices:
            raise ValueError("No choices in model response")

        message = choices[0].get("message") or {}
        content = message.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            # Some providers return OpenAI-style content parts.
            parts = [part.get("text", "") for part in content if isinstance(part, dict)]
            return "\n".join(p for p in parts if p)
        raise ValueError("Unsupported message content format")

    def _parse_model_json(self, content: str) -> dict[str, Any]:
        try:
            parsed = json.loads(content)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        match = re.search(r"\{.*\}", content, re.DOTALL)
        if match:
            parsed = json.loads(match.group(0))
            if isinstance(parsed, dict):
                return parsed

        raise ValueError("Model response is not valid JSON")
