"""Confirmed target evaluator service (Celery-ready async entrypoint)."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import settings
from src.evaluator.browser import BrowserUnavailableError, ChromePageRenderer, ChromeSiteCrawler
from src.evaluator.classifier import classify_finding_ai, should_crawl_metadata, should_deep_crawl
from src.evaluator.claude_adapter import ClaudeHeadlessExtractor, TargetUrlCandidate
from src.evaluator.meaningfulness import MeaningfulnessClassifier
from src.evaluator.metadata import ContactInfo, MetadataCollector, MetadataSnapshot
from src.evaluator.url_discovery import deterministic_target_urls, merge_target_url_candidates
from src.evaluator.utils import canonical_target_candidates, rendered_text_hash
from src.storage.database import async_session_factory
from src.storage.models import (
    EntryStatus,
    Finding,
    FindingStatus,
    TargetEvaluationRun,
    TargetMetadataVersion,
    TargetUrl,
    TargetUrlObservation,
)


@dataclass
class EvaluationSummary:
    """High-level metrics for an evaluator execution."""

    total: int = 0
    succeeded: int = 0
    failed: int = 0
    available: int = 0
    unavailable: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "total": self.total,
            "succeeded": self.succeeded,
            "failed": self.failed,
            "available": self.available,
            "unavailable": self.unavailable,
        }


@dataclass
class MetadataBackfillSummary:
    """Backfill metrics for metadata refresh runs."""

    total: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0

    def as_dict(self) -> dict[str, int]:
        return {
            "total": self.total,
            "updated": self.updated,
            "skipped": self.skipped,
            "failed": self.failed,
        }


class ConfirmedTargetEvaluator:
    """Evaluate confirmed findings and persist website and metadata history."""

    def __init__(
        self,
        session: AsyncSession,
        *,
        renderer: ChromePageRenderer | None = None,
        crawler: ChromeSiteCrawler | None = None,
        classifier: MeaningfulnessClassifier | None = None,
        metadata_collector: MetadataCollector | None = None,
        claude_extractor: ClaudeHeadlessExtractor | None = None,
    ) -> None:
        self.session = session
        self.renderer = renderer or ChromePageRenderer(
            user_agent=settings.target_chrome_user_agent,
            timeout_seconds=settings.target_eval_timeout_seconds,
        )
        self.crawler = crawler or ChromeSiteCrawler(
            user_agent=settings.target_chrome_user_agent,
            timeout_seconds=settings.target_eval_timeout_seconds,
        )
        self.classifier = classifier or MeaningfulnessClassifier()
        self.metadata_collector = metadata_collector or MetadataCollector()
        self.claude_extractor = claude_extractor or ClaudeHeadlessExtractor()

    async def run(
        self,
        finding_ids: list[int] | None = None,
        limit: int | None = None,
    ) -> EvaluationSummary:
        """Run evaluation for confirmed findings."""
        summary = EvaluationSummary()

        if finding_ids:
            # When specific IDs are given, evaluate regardless of status.
            query = select(Finding).where(Finding.id.in_(finding_ids))
        else:
            query = select(Finding).where(Finding.status == FindingStatus.CONFIRMED.value)
        query = query.order_by(Finding.updated_at.desc())
        if limit is not None:
            query = query.limit(limit)

        findings = (await self.session.execute(query)).scalars().all()
        summary.total = len(findings)

        for finding in findings:
            finding_id = finding.id  # capture before potential detach
            try:
                run = await self._evaluate_finding(finding)
                summary.succeeded += 1
                if run.is_available:
                    summary.available += 1
                else:
                    summary.unavailable += 1
                await self.session.commit()
            except Exception as exc:
                summary.failed += 1
                await self.session.rollback()
                await self._record_failed_run(finding_id=finding_id, error_message=str(exc))
                await self.session.commit()

        return summary

    async def _evaluate_finding(self, finding: Finding) -> TargetEvaluationRun:
        # Auto-classify if not already classified.
        if not finding.target_type:
            finding.target_type = await classify_finding_ai(finding)

        candidates = canonical_target_candidates(finding)
        has_prior_runs = await self._has_prior_runs(finding.id)

        if not candidates:
            run = TargetEvaluationRun(
                finding_id=finding.id,
                target_url=None,
                final_url=None,
                is_available=False,
                availability_reason="no_target_url",
                http_status=None,
                rendered_text_hash=None,
                main_page_changed=False,
                screenshot_path=None,
                error_message="No URL or domain available for evaluation",
            )
            self.session.add(run)
            return run

        page_snapshot = None
        last_error: str | None = None
        chosen_candidate: str | None = None

        for candidate in candidates:
            chosen_candidate = candidate
            try:
                page_snapshot = await self.renderer.render(candidate)
                break
            except BrowserUnavailableError as exc:
                last_error = str(exc)
                break  # No point trying other candidates if the browser itself is missing
            except Exception as exc:
                last_error = str(exc)

        if page_snapshot is None:
            run = TargetEvaluationRun(
                finding_id=finding.id,
                target_url=chosen_candidate,
                final_url=None,
                is_available=False,
                availability_reason="network_error",
                http_status=None,
                rendered_text_hash=None,
                main_page_changed=False,
                screenshot_path=None,
                error_message=last_error or "All target URL candidates failed",
            )
            self.session.add(run)
            return run

        meaning = await self.classifier.classify(
            page_url=page_snapshot.final_url,
            title=page_snapshot.title,
            text=page_snapshot.text,
            http_status=page_snapshot.http_status,
        )

        availability_reason = "ok"
        is_available = True
        if page_snapshot.http_status is not None and page_snapshot.http_status >= 400:
            is_available = False
            availability_reason = f"http_error_{page_snapshot.http_status}"
        elif not meaning.is_meaningful:
            is_available = False
            availability_reason = meaning.reason

        current_hash = rendered_text_hash(page_snapshot.text)
        previous_hash = await self._latest_available_hash(finding.id)
        main_page_changed = bool(
            is_available
            and current_hash
            and (previous_hash is None or previous_hash != current_hash)
        )

        screenshot_path: str | None = None
        is_active = finding.entry_status != EntryStatus.RESOLVED.value
        if is_active and is_available and main_page_changed:
            screenshot_path = await self._capture_screenshot(
                finding_id=finding.id,
                url=page_snapshot.final_url or (chosen_candidate or ""),
            )

        run = TargetEvaluationRun(
            finding_id=finding.id,
            target_url=chosen_candidate,
            final_url=page_snapshot.final_url,
            is_available=is_available,
            availability_reason=availability_reason,
            http_status=page_snapshot.http_status,
            rendered_text_hash=current_hash,
            main_page_changed=main_page_changed,
            screenshot_path=screenshot_path,
            error_message=None,
        )
        self.session.add(run)
        await self.session.flush()

        # Resolved entries are evaluated for availability/hash only.
        if not is_active:
            return run

        # Full metadata + target URL refresh for active entries when site is available.
        if is_available:
            if should_crawl_metadata(finding.target_type):
                metadata = await self.metadata_collector.collect(finding.domain)
                if metadata is not None:
                    await self._upsert_metadata_version(finding, metadata)

            if should_deep_crawl(finding.target_type):
                do_crawl = (not has_prior_runs) or main_page_changed
                if do_crawl:
                    await self._refresh_target_urls(finding, page_snapshot.final_url)
                else:
                    await self._sync_legacy_target_urls_field(finding)

        return run

    async def _refresh_target_urls(self, finding: Finding, start_url: str) -> None:
        pages = await self.crawler.crawl(
            start_url,
            max_pages=settings.claude_crawl_max_pages,
            max_seconds=settings.claude_crawl_max_seconds,
        )

        deterministic_candidates = deterministic_target_urls(pages)
        claude_candidates = await self.claude_extractor.extract_target_urls(pages)
        candidates = merge_target_url_candidates(deterministic_candidates, claude_candidates)

        await self._upsert_target_urls(finding=finding, candidates=candidates)

    async def _upsert_metadata_version(self, finding: Finding, metadata: MetadataSnapshot) -> None:
        snapshot_hash = metadata.snapshot_hash()

        current = (
            await self.session.execute(
                select(TargetMetadataVersion)
                .where(
                    TargetMetadataVersion.finding_id == finding.id,
                    TargetMetadataVersion.is_current.is_(True),
                )
                .limit(1)
            )
        ).scalar_one_or_none()

        if current and current.snapshot_hash == snapshot_hash:
            # Keep legacy fields refreshed even when version is unchanged.
            finding.whois_data = metadata.whois_json_text()
            finding.domain_registrar = metadata.domain_registrar
            finding.hosting_provider = metadata.hosting_provider
            return

        now = datetime.now(UTC).replace(tzinfo=None)
        if current:
            current.is_current = False
            current.valid_to = now

        new_version = TargetMetadataVersion(
            finding_id=finding.id,
            whois_json=metadata.whois_json_text(),
            domain_registrar=metadata.domain_registrar,
            hosting_provider=metadata.hosting_provider,
            resolved_ip=metadata.resolved_ip,
            asn=metadata.asn,
            as_org=metadata.as_org,
            registrar_contacts=json.dumps([c.as_dict() for c in (metadata.registrar_contacts or [])]) or None,
            hosting_contacts=json.dumps([c.as_dict() for c in (metadata.hosting_contacts or [])]) or None,
            snapshot_hash=snapshot_hash,
            valid_from=now,
            valid_to=None,
            is_current=True,
        )
        self.session.add(new_version)

        # Keep backward-compatible fields populated with latest snapshot.
        finding.whois_data = metadata.whois_json_text()
        finding.domain_registrar = metadata.domain_registrar
        finding.hosting_provider = metadata.hosting_provider

    async def _upsert_target_urls(
        self,
        *,
        finding: Finding,
        candidates: list[TargetUrlCandidate],
    ) -> None:
        existing_urls = (
            await self.session.execute(select(TargetUrl).where(TargetUrl.finding_id == finding.id))
        ).scalars().all()
        by_normalized = {item.normalized_url: item for item in existing_urls}

        now = datetime.now(UTC).replace(tzinfo=None)
        active_now: set[str] = set()

        for candidate in candidates:
            normalized = candidate.url
            active_now.add(normalized)

            target_url = by_normalized.get(normalized)
            if target_url is None:
                target_url = TargetUrl(
                    finding_id=finding.id,
                    url=candidate.url,
                    normalized_url=normalized,
                    first_seen_at=now,
                    last_seen_at=now,
                    is_active=True,
                )
                self.session.add(target_url)
                await self.session.flush()
                by_normalized[normalized] = target_url
            else:
                target_url.url = candidate.url
                target_url.last_seen_at = now
                target_url.is_active = True

            observation = TargetUrlObservation(
                target_url_id=target_url.id,
                source_page_url=candidate.source_page_url,
                anchor_text=candidate.anchor_text,
                dom_selector=candidate.dom_selector,
                context_snippet=candidate.context_snippet,
                method=candidate.method,
                observed_at=now,
            )
            self.session.add(observation)

        for normalized_url, row in by_normalized.items():
            if normalized_url not in active_now:
                row.is_active = False

        await self._sync_legacy_target_urls_field(finding)

    async def _sync_legacy_target_urls_field(self, finding: Finding) -> None:
        active_rows = (
            await self.session.execute(
                select(TargetUrl)
                .where(TargetUrl.finding_id == finding.id, TargetUrl.is_active.is_(True))
                .order_by(TargetUrl.last_seen_at.desc())
            )
        ).scalars().all()
        finding.target_urls = json.dumps([row.url for row in active_rows])

    async def _capture_screenshot(self, *, finding_id: int, url: str) -> str | None:
        if not url:
            return None

        screenshot_dir = settings.target_screenshot_dir

        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        path = screenshot_dir / f"finding_{finding_id}_{timestamp}.png"

        try:
            await self.renderer.render(url, screenshot_path=path)
            return str(path)
        except Exception:
            return None

    async def _has_prior_runs(self, finding_id: int) -> bool:
        row = (
            await self.session.execute(
                select(TargetEvaluationRun.id)
                .where(TargetEvaluationRun.finding_id == finding_id)
                .limit(1)
            )
        ).first()
        return row is not None

    async def _latest_available_hash(self, finding_id: int) -> str | None:
        latest = (
            await self.session.execute(
                select(TargetEvaluationRun.rendered_text_hash)
                .where(
                    TargetEvaluationRun.finding_id == finding_id,
                    TargetEvaluationRun.is_available.is_(True),
                    TargetEvaluationRun.rendered_text_hash.is_not(None),
                )
                .order_by(desc(TargetEvaluationRun.created_at), desc(TargetEvaluationRun.id))
                .limit(1)
            )
        ).scalar_one_or_none()
        return latest

    async def _record_failed_run(self, *, finding_id: int, error_message: str) -> None:
        run = TargetEvaluationRun(
            finding_id=finding_id,
            target_url=None,
            final_url=None,
            is_available=False,
            availability_reason="exception",
            http_status=None,
            rendered_text_hash=None,
            main_page_changed=False,
            screenshot_path=None,
            error_message=error_message,
        )
        self.session.add(run)


async def evaluate_confirmed_targets(
    finding_ids: list[int] | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Evaluate confirmed targets and return execution summary."""
    async with async_session_factory() as session:
        evaluator = ConfirmedTargetEvaluator(session)
        summary = await evaluator.run(finding_ids=finding_ids, limit=limit)
        return summary.as_dict()


def evaluate_confirmed_targets_sync(
    finding_ids: list[int] | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Synchronous wrapper for Celery workers."""
    return asyncio.run(evaluate_confirmed_targets(finding_ids=finding_ids, limit=limit))


def _json_to_contact_dicts(value: str | None) -> list[dict[str, str]]:
    if not value:
        return []
    try:
        loaded = json.loads(value)
        if isinstance(loaded, list):
            return [item for item in loaded if isinstance(item, dict)]
    except Exception:
        return []
    return []


def _contact_key(contact: ContactInfo) -> str:
    return "|".join(
        [
            (contact.email or "").strip().lower(),
            (contact.phone or "").strip().lower(),
            (contact.url or "").strip().lower(),
            (contact.name or "").strip().lower(),
            (contact.role or "").strip().lower(),
        ]
    )


def _merge_contacts(*groups: list[ContactInfo]) -> list[ContactInfo]:
    merged: list[ContactInfo] = []
    seen: set[str] = set()
    for group in groups:
        for item in group:
            key = _contact_key(item)
            if key in seen:
                continue
            seen.add(key)
            merged.append(item)
    return merged


def _finding_domain(finding: Finding) -> str | None:
    if finding.domain:
        candidate = finding.domain.strip().lower()
        if candidate:
            return candidate
    if finding.url:
        parsed = urlparse(finding.url)
        if parsed.hostname:
            return parsed.hostname.lower()
    return None


async def backfill_finding_metadata(
    finding_ids: list[int] | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Backfill metadata for existing findings without running full webpage evaluation."""
    summary = MetadataBackfillSummary()
    collector = MetadataCollector()

    async with async_session_factory() as session:
        query = select(Finding).order_by(Finding.id.asc())
        if finding_ids:
            query = query.where(Finding.id.in_(finding_ids))
        if limit is not None:
            query = query.limit(limit)

        findings = (await session.execute(query)).scalars().all()
        summary.total = len(findings)

        evaluator = ConfirmedTargetEvaluator(session, metadata_collector=collector)

        for finding in findings:
            try:
                domain = _finding_domain(finding)
                if not domain:
                    summary.skipped += 1
                    continue

                current = (
                    await session.execute(
                        select(TargetMetadataVersion)
                        .where(
                            TargetMetadataVersion.finding_id == finding.id,
                            TargetMetadataVersion.is_current.is_(True),
                        )
                        .limit(1)
                    )
                ).scalar_one_or_none()

                snapshot = await collector.collect(domain)
                if snapshot is None:
                    if current is None:
                        summary.skipped += 1
                        continue
                    snapshot = MetadataSnapshot(
                        whois_json=json.loads(current.whois_json) if current.whois_json else None,
                        domain_registrar=current.domain_registrar or finding.domain_registrar,
                        hosting_provider=current.hosting_provider or finding.hosting_provider,
                        resolved_ip=current.resolved_ip,
                        asn=current.asn,
                        as_org=current.as_org,
                        registrar_contacts=[],
                        hosting_contacts=[],
                    )

                existing_registrar = [
                    ContactInfo(**item) for item in _json_to_contact_dicts(current.registrar_contacts if current else None)
                ]
                existing_hosting = [
                    ContactInfo(**item) for item in _json_to_contact_dicts(current.hosting_contacts if current else None)
                ]

                whois_contacts = collector._extract_contacts(snapshot.whois_json, finding.whois_data)

                snapshot.registrar_contacts = _merge_contacts(
                    snapshot.registrar_contacts or [],
                    existing_registrar,
                    whois_contacts,
                )
                snapshot.hosting_contacts = _merge_contacts(
                    snapshot.hosting_contacts or [],
                    existing_hosting,
                )

                await evaluator._upsert_metadata_version(finding, snapshot)
                await session.commit()
                summary.updated += 1
            except Exception:
                await session.rollback()
                summary.failed += 1

    return summary.as_dict()


def backfill_finding_metadata_sync(
    finding_ids: list[int] | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    """Sync wrapper for metadata backfill."""
    return asyncio.run(backfill_finding_metadata(finding_ids=finding_ids, limit=limit))
