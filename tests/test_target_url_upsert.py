"""Unit tests for target URL upsert and active/inactive transitions."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from src.evaluator.claude_adapter import TargetUrlCandidate
from src.evaluator.service import ConfirmedTargetEvaluator
from src.storage.models import Finding, TargetUrl, TargetUrlObservation


class NoopRenderer:
    async def render(self, *_: object, **__: object):  # pragma: no cover - not used
        raise AssertionError("render should not be called")


class NoopCrawler:
    async def crawl(self, *_: object, **__: object):  # pragma: no cover - not used
        return []


class NoopClassifier:
    async def classify(self, *_: object, **__: object):  # pragma: no cover - not used
        raise AssertionError("classify should not be called")


class NoopMetadata:
    async def collect(self, *_: object, **__: object):  # pragma: no cover - not used
        return None


class NoopClaude:
    async def extract_target_urls(self, *_: object, **__: object):  # pragma: no cover - not used
        return []


@pytest.mark.asyncio
async def test_target_url_upsert_marks_missing_urls_inactive(db_session_factory) -> None:
    async with db_session_factory() as session:
        finding = Finding(source="manual", content_hash="url-upsert", url="https://example.com")
        session.add(finding)
        await session.flush()

        evaluator = ConfirmedTargetEvaluator(
            session,
            renderer=NoopRenderer(),
            crawler=NoopCrawler(),
            classifier=NoopClassifier(),
            metadata_collector=NoopMetadata(),
            claude_extractor=NoopClaude(),
        )

        await evaluator._upsert_target_urls(
            finding=finding,
            candidates=[
                TargetUrlCandidate(url="https://example.com/a", source_page_url="https://example.com"),
                TargetUrlCandidate(url="https://example.com/b", source_page_url="https://example.com"),
            ],
        )
        await session.commit()

        await evaluator._upsert_target_urls(
            finding=finding,
            candidates=[
                TargetUrlCandidate(url="https://example.com/b", source_page_url="https://example.com"),
                TargetUrlCandidate(url="https://example.com/c", source_page_url="https://example.com"),
            ],
        )
        await session.commit()

        urls = (
            await session.execute(
                select(TargetUrl)
                .where(TargetUrl.finding_id == finding.id)
                .order_by(TargetUrl.normalized_url)
            )
        ).scalars().all()

        state = {row.normalized_url: row.is_active for row in urls}
        assert state == {
            "https://example.com/a": False,
            "https://example.com/b": True,
            "https://example.com/c": True,
        }

        observations = (
            await session.execute(
                select(TargetUrlObservation).join(TargetUrl).where(TargetUrl.finding_id == finding.id)
            )
        ).scalars().all()
        assert len(observations) == 4
