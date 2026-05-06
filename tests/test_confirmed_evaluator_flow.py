"""Integration-style tests for confirmed target evaluator behavior."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import select

from src.config import settings
from src.evaluator.browser import CrawlPage, ExtractedLink, PageSnapshot
from src.evaluator.claude_adapter import TargetUrlCandidate
from src.evaluator.meaningfulness import MeaningfulnessResult
from src.evaluator.metadata import MetadataSnapshot
from src.evaluator.service import ConfirmedTargetEvaluator
from src.storage.models import (
    EntryStatus,
    Finding,
    FindingStatus,
    TargetEvaluationRun,
    TargetMetadataVersion,
    TargetUrl,
)


class StubRenderer:
    def __init__(self, snapshot: PageSnapshot) -> None:
        self.snapshot = snapshot
        self.calls: list[tuple[str, Path | None]] = []

    async def render(self, url: str, screenshot_path: Path | None = None) -> PageSnapshot:
        self.calls.append((url, screenshot_path))
        if screenshot_path is not None:
            screenshot_path.parent.mkdir(parents=True, exist_ok=True)
            screenshot_path.write_bytes(b"png")
        return self.snapshot


class StubClassifier:
    def __init__(self, result: MeaningfulnessResult) -> None:
        self.result = result

    async def classify(self, **_: object) -> MeaningfulnessResult:
        return self.result


class StubMetadataCollector:
    def __init__(self, snapshot: MetadataSnapshot | None) -> None:
        self.snapshot = snapshot
        self.calls = 0

    async def collect(self, domain: str | None) -> MetadataSnapshot | None:
        assert domain is None or isinstance(domain, str)
        self.calls += 1
        return self.snapshot


class StubCrawler:
    def __init__(self, pages: list[CrawlPage]) -> None:
        self.pages = pages
        self.calls = 0

    async def crawl(self, *_: object, **__: object) -> list[CrawlPage]:
        self.calls += 1
        return self.pages


class StubClaudeExtractor:
    def __init__(self, candidates: list[TargetUrlCandidate]) -> None:
        self.candidates = candidates
        self.calls = 0

    async def extract_target_urls(self, pages: list[CrawlPage]) -> list[TargetUrlCandidate]:
        assert isinstance(pages, list)
        self.calls += 1
        return self.candidates


@pytest.mark.asyncio
async def test_active_confirmed_entry_gets_full_evaluation(
    db_session_factory,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    # Pydantic Settings @property cannot be patched via monkeypatch.setattr;
    # patch the underlying data_dir so target_screenshot_dir resolves correctly.
    shots_root = tmp_path / "brand_looker_test"
    shots_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "data_dir", shots_root, raising=False)

    async with db_session_factory() as session:
        finding = Finding(
            source="manual",
            content_hash="finding-active",
            status=FindingStatus.CONFIRMED.value,
            entry_status=EntryStatus.ACTIVE.value,
            url="https://example.com",
            domain="example.com",
        )
        session.add(finding)
        await session.flush()

        prior = TargetEvaluationRun(
            finding_id=finding.id,
            target_url="https://example.com",
            final_url="https://example.com",
            is_available=True,
            availability_reason="ok",
            rendered_text_hash="old_hash",
            main_page_changed=False,
        )
        session.add(prior)
        await session.commit()

        renderer = StubRenderer(
            PageSnapshot(
                requested_url="https://example.com",
                final_url="https://example.com",
                http_status=200,
                title="Example",
                text="This is meaningful updated page content with download links.",
            )
        )
        classifier = StubClassifier(MeaningfulnessResult(True, "ok"))
        metadata_collector = StubMetadataCollector(
            MetadataSnapshot(
                whois_json={"registrar": "Demo Registrar"},
                domain_registrar="Demo Registrar",
                hosting_provider="Demo Hosting",
                resolved_ip="1.2.3.4",
                asn="AS123",
                as_org="Demo ASN Org",
            )
        )
        crawler = StubCrawler(
            [
                CrawlPage(
                    url="https://example.com",
                    title="Home",
                    text="Download now",
                    http_status=200,
                    links=[
                        ExtractedLink(
                            url="https://example.com/download",
                            source_page_url="https://example.com",
                            anchor_text="Download",
                            dom_selector="a.btn-download",
                            context_snippet="Download now",
                        )
                    ],
                )
            ]
        )
        claude = StubClaudeExtractor(
            [
                TargetUrlCandidate(
                    url="https://example.com/signup",
                    source_page_url="https://example.com",
                    anchor_text="Sign up",
                    method="claude_headless",
                )
            ]
        )

        evaluator = ConfirmedTargetEvaluator(
            session,
            renderer=renderer,
            crawler=crawler,
            classifier=classifier,
            metadata_collector=metadata_collector,
            claude_extractor=claude,
        )
        summary = await evaluator.run(finding_ids=[finding.id])
        await session.commit()

        assert summary.succeeded == 1
        assert summary.available == 1
        assert metadata_collector.calls == 1
        assert crawler.calls == 1
        assert claude.calls == 1

        latest_run = (
            await session.execute(
                select(TargetEvaluationRun)
                .where(TargetEvaluationRun.finding_id == finding.id)
                .order_by(TargetEvaluationRun.id.desc())
                .limit(1)
            )
        ).scalar_one()

        assert latest_run.main_page_changed is True
        assert latest_run.is_available is True
        assert latest_run.screenshot_path is not None
        assert Path(latest_run.screenshot_path).exists()

        metadata_versions = (
            await session.execute(
                select(TargetMetadataVersion).where(TargetMetadataVersion.finding_id == finding.id)
            )
        ).scalars().all()
        assert len(metadata_versions) == 1
        assert metadata_versions[0].is_current is True

        urls = (
            await session.execute(select(TargetUrl).where(TargetUrl.finding_id == finding.id))
        ).scalars().all()
        assert {url.normalized_url for url in urls} == {
            "https://example.com/download",
            "https://example.com/signup",
        }

        refreshed_finding = (
            await session.execute(select(Finding).where(Finding.id == finding.id))
        ).scalar_one()
        assert refreshed_finding.domain_registrar == "Demo Registrar"
        assert refreshed_finding.hosting_provider == "Demo Hosting"
        assert set(json.loads(refreshed_finding.target_urls or "[]")) == {
            "https://example.com/signup",
            "https://example.com/download",
        }


@pytest.mark.asyncio
async def test_resolved_confirmed_entry_only_runs_availability_hash_checks(
    db_session_factory,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    shots_root = tmp_path / "brand_looker_test"
    shots_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "data_dir", shots_root, raising=False)

    async with db_session_factory() as session:
        finding = Finding(
            source="manual",
            content_hash="finding-resolved",
            status=FindingStatus.CONFIRMED.value,
            entry_status=EntryStatus.RESOLVED.value,
            url="https://resolved.example.com",
            domain="resolved.example.com",
        )
        session.add(finding)
        await session.commit()

        renderer = StubRenderer(
            PageSnapshot(
                requested_url="https://resolved.example.com",
                final_url="https://resolved.example.com",
                http_status=200,
                title="Resolved",
                text="Still online with meaningful text content",
            )
        )
        classifier = StubClassifier(MeaningfulnessResult(True, "ok"))
        metadata_collector = StubMetadataCollector(
            MetadataSnapshot(
                whois_json={"ignored": True},
                domain_registrar="Ignored",
                hosting_provider="Ignored",
                resolved_ip="8.8.8.8",
                asn="AS1",
                as_org="Ignored",
            )
        )
        crawler = StubCrawler([])
        claude = StubClaudeExtractor([])

        evaluator = ConfirmedTargetEvaluator(
            session,
            renderer=renderer,
            crawler=crawler,
            classifier=classifier,
            metadata_collector=metadata_collector,
            claude_extractor=claude,
        )
        summary = await evaluator.run(finding_ids=[finding.id])
        await session.commit()

        assert summary.succeeded == 1
        assert summary.available == 1
        assert metadata_collector.calls == 0
        assert crawler.calls == 0
        assert claude.calls == 0

        latest_run = (
            await session.execute(
                select(TargetEvaluationRun)
                .where(TargetEvaluationRun.finding_id == finding.id)
                .order_by(TargetEvaluationRun.id.desc())
                .limit(1)
            )
        ).scalar_one()
        assert latest_run.main_page_changed is True
        assert latest_run.screenshot_path is None

        versions = (
            await session.execute(
                select(TargetMetadataVersion).where(TargetMetadataVersion.finding_id == finding.id)
            )
        ).scalars().all()
        assert versions == []

        urls = (
            await session.execute(select(TargetUrl).where(TargetUrl.finding_id == finding.id))
        ).scalars().all()
        assert urls == []

        refreshed_finding = (
            await session.execute(select(Finding).where(Finding.id == finding.id))
        ).scalar_one()
        assert refreshed_finding.entry_status == EntryStatus.RESOLVED.value


@pytest.mark.asyncio
async def test_unmeaningful_content_marks_target_unavailable(db_session_factory) -> None:
    async with db_session_factory() as session:
        finding = Finding(
            source="manual",
            content_hash="finding-unmeaningful",
            status=FindingStatus.CONFIRMED.value,
            entry_status=EntryStatus.ACTIVE.value,
            url="https://bad.example.com",
            domain="bad.example.com",
        )
        session.add(finding)
        await session.commit()

        renderer = StubRenderer(
            PageSnapshot(
                requested_url="https://bad.example.com",
                final_url="https://bad.example.com",
                http_status=200,
                title="Oops",
                text="short",
            )
        )
        classifier = StubClassifier(MeaningfulnessResult(False, "not_meaningful"))
        metadata_collector = StubMetadataCollector(None)
        crawler = StubCrawler([])
        claude = StubClaudeExtractor([])

        evaluator = ConfirmedTargetEvaluator(
            session,
            renderer=renderer,
            crawler=crawler,
            classifier=classifier,
            metadata_collector=metadata_collector,
            claude_extractor=claude,
        )
        summary = await evaluator.run(finding_ids=[finding.id])
        await session.commit()

        assert summary.succeeded == 1
        assert summary.unavailable == 1
        assert metadata_collector.calls == 0
        assert crawler.calls == 0

        run = (
            await session.execute(
                select(TargetEvaluationRun)
                .where(TargetEvaluationRun.finding_id == finding.id)
                .order_by(TargetEvaluationRun.id.desc())
                .limit(1)
            )
        ).scalar_one()
        assert run.is_available is False
        assert run.availability_reason == "not_meaningful"
