"""FastAPI REST endpoints for brand monitoring."""

import asyncio
import json
from datetime import UTC, datetime
from enum import Enum
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.collectors import (
    AppStoreCollector,
    BraveSearchCollector,
    CertificateTransparencyCollector,
    DomainTyposquattingCollector,
    GitHubCollector,
    GooglePlayCollector,
    GoogleSearchCollector,
    TelegramCollector,
    URLScanCollector,
)
from src.api.auth import require_api_key
from src.api.complaints import router as complaints_router
from src.api.templates import router as templates_router
from src.api.legal_entities import router as legal_entities_router
from src.config import settings
from src.evaluator import backfill_finding_metadata, evaluate_confirmed_targets
from src.evaluator.utils import normalize_url
from src.storage.database import async_session_factory
from src.storage.models import (
    Case,
    EntryStatus,
    Finding,
    ScanRun,
    TargetEvaluationRun,
    TargetMetadataVersion,
    TargetUrl,
    TargetUrlObservation,
    WhitelistEntry,
)

FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"
FRONTEND_INDEX_FILE = FRONTEND_DIST_DIR / "index.html"

app = FastAPI(
    title="Brand Looker API",
    description="API for brand monitoring and trademark violation detection",
    version="0.1.0",
)

api_router = APIRouter(prefix="/api", dependencies=[Depends(require_api_key)])


async def get_db() -> AsyncSession:
    """Dependency to get database session."""
    async with async_session_factory() as session:
        yield session


class FindingUpdate(BaseModel):
    """Request model for updating a finding."""

    status: str | None = None
    threat_level: str | None = None
    entry_status: str | None = None
    target_type: str | None = None
    case_id: int | None = None
    target_urls: list[str | dict[str, Any]] | None = None
    whois_data: str | None = None
    domain_registrar: str | None = None
    hosting_provider: str | None = None
    entry_comment: str | None = None
    escalation_status: str | None = None


class CaseCreateRequest(BaseModel):
    """Request model for creating a case."""

    name: str | None = None
    comment: str | None = None
    finding_ids: list[int] = Field(default_factory=list)


class CaseUpdateRequest(BaseModel):
    """Request model for updating a case."""

    name: str | None = None
    comment: str | None = None


class CaseAttachRequest(BaseModel):
    """Request model for attaching findings to a case."""

    finding_ids: list[int]


class CaseDetachRequest(BaseModel):
    """Request model for detaching findings from a case."""

    finding_ids: list[int] | None = None


class CaseMergeRequest(BaseModel):
    """Request model for merging cases."""

    source_case_ids: list[int]
    target_case_id: int | None = None
    target_name: str | None = None
    target_comment: str | None = None


class WhitelistRequest(BaseModel):
    """Request model for adding to whitelist."""

    domain: str
    finding_id: int | None = None
    reason: str | None = None
    entry_type: str | None = None


class ScanResponse(BaseModel):
    """Response model for scan results."""

    collector: str
    total_found: int
    new_findings: int
    error: str | None


class ManualFindingRequest(BaseModel):
    """Request model for manually adding a finding."""

    url: str
    comment: str | None = None


class TargetEvaluationRunRequest(BaseModel):
    """Request model for triggering background target evaluation."""

    finding_ids: list[int] | None = None
    limit: int | None = Field(default=None, ge=1, le=1000)


class MetadataBackfillRequest(BaseModel):
    """Request model for metadata backfill operation."""

    finding_ids: list[int] | None = None
    limit: int | None = Field(default=None, ge=1, le=100000)


class StatsResponse(BaseModel):
    """Response model for statistics."""

    total_findings: int
    by_status: dict[str, int]
    by_source: dict[str, int]
    by_threat_level: dict[str, int]


def _parse_json(value: str | None) -> Any | None:
    if value is None:
        return None
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return value


def _dump_json(value: Any | None) -> str | None:
    if value is None:
        return None
    return json.dumps(value)


def _coerce_target_urls(value: Any) -> tuple[list[str] | None, list[dict[str, Any]]]:
    """Normalize mixed target-url payloads for compatibility across front-end versions."""
    if value is None:
        return None, []

    if not isinstance(value, list):
        return None, []

    urls: list[str] = []
    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    for entry in value:
        if isinstance(entry, str):
            url = normalize_url(entry) or entry.strip()
            if not url or url in seen:
                continue
            seen.add(url)
            urls.append(url)
            items.append(
                {
                    "url": url,
                    "source_page_url": None,
                    "anchor_text": None,
                    "dom_selector": None,
                    "context_snippet": None,
                    "method": "api_manual",
                }
            )
            continue

        if isinstance(entry, dict):
            raw_url = entry.get("url")
            if not raw_url or not isinstance(raw_url, str):
                continue
            url = normalize_url(raw_url) or raw_url.strip()
            if not url or url in seen:
                continue
            seen.add(url)
            urls.append(url)
            items.append(
                {
                    "url": url,
                    "source_page_url": normalize_url(entry.get("source_page_url")),
                    "anchor_text": entry.get("anchor_text"),
                    "dom_selector": entry.get("dom_selector"),
                    "context_snippet": entry.get("context_snippet"),
                    "method": str(entry.get("method") or "api_manual"),
                }
            )

    return urls, items


def _target_url_fields_for_finding(value: Any) -> tuple[list[str] | None, list[dict[str, Any]] | None]:
    """Return normalized URL list plus optional detailed items for finding serializer."""
    urls, items = _coerce_target_urls(value)
    if urls is None:
        return None, None
    return urls, items


def _serialize_finding(finding: Finding, include_case: bool = True) -> dict[str, Any]:
    target_urls, target_url_items = _target_url_fields_for_finding(_parse_json(finding.target_urls))

    data = {
        "id": finding.id,
        "domain": finding.domain,
        "url": finding.url,
        "source": finding.source,
        "source_id": finding.source_id,
        "threat_level": finding.threat_level,
        "status": finding.status,
        "entry_status": finding.entry_status,
        "escalation_status": finding.escalation_status,
        "target_type": finding.target_type,
        "title": finding.title,
        "description": finding.description,
        "matched_keyword": finding.matched_keyword,
        "target_urls": target_urls,
        "target_url_items": target_url_items,
        "whois_data": finding.whois_data,
        "domain_registrar": finding.domain_registrar,
        "hosting_provider": finding.hosting_provider,
        "entry_comment": finding.entry_comment,
        "case_id": finding.case_id,
        "discovered_at": finding.discovered_at.isoformat(),
        "updated_at": finding.updated_at.isoformat(),
        "raw_data": _parse_json(finding.raw_data),
    }

    if include_case:
        data["case"] = (
            {"id": finding.case.id, "name": finding.case.name}
            if finding.case is not None
            else None
        )

    return data


def _serialize_case(case: Case, include_entries: bool = False) -> dict[str, Any]:
    findings = list(case.findings)
    data: dict[str, Any] = {
        "id": case.id,
        "name": case.name,
        "comment": case.comment,
        "created_at": case.created_at.isoformat(),
        "updated_at": case.updated_at.isoformat(),
        "entry_count": len(findings),
        "active_entries": sum(1 for f in findings if f.entry_status == EntryStatus.ACTIVE.value),
        "resolved_entries": sum(
            1 for f in findings if f.entry_status == EntryStatus.RESOLVED.value
        ),
        "finding_ids": [f.id for f in findings],
    }

    if include_entries:
        data["entries"] = [_serialize_finding(f, include_case=False) for f in findings]

    return data


def _serialize_target_evaluation_run(run: TargetEvaluationRun) -> dict[str, Any]:
    created_at = run.created_at.isoformat()
    return {
        "id": run.id,
        "finding_id": run.finding_id,
        "target_url": run.target_url,
        "final_url": run.final_url,
        "is_available": run.is_available,
        "availability_reason": run.availability_reason,
        "http_status": run.http_status,
        "rendered_text_hash": run.rendered_text_hash,
        "main_page_changed": run.main_page_changed,
        "changed": run.main_page_changed,
        "screenshot_path": run.screenshot_path,
        "error_message": run.error_message,
        "created_at": created_at,
        "discovered_at": created_at,
    }


def _serialize_target_metadata_version(version: TargetMetadataVersion) -> dict[str, Any]:
    whois_json = _parse_json(version.whois_json)
    return {
        "id": version.id,
        "finding_id": version.finding_id,
        "whois_json": whois_json,
        "whois_data": whois_json,
        "domain_registrar": version.domain_registrar,
        "hosting_provider": version.hosting_provider,
        "resolved_ip": version.resolved_ip,
        "asn": version.asn,
        "as_org": version.as_org,
        "registrar_contacts": _parse_json(version.registrar_contacts) or [],
        "hosting_contacts": _parse_json(version.hosting_contacts) or [],
        "snapshot_hash": version.snapshot_hash,
        "valid_from": version.valid_from.isoformat(),
        "valid_to": version.valid_to.isoformat() if version.valid_to else None,
        "is_current": version.is_current,
    }


def _serialize_target_url(
    row: TargetUrl,
    observations: list[TargetUrlObservation] | None = None,
) -> dict[str, Any]:
    serialized_observations = [
        {
            "id": obs.id,
            "source_page_url": obs.source_page_url,
            "anchor_text": obs.anchor_text,
            "dom_selector": obs.dom_selector,
            "context_snippet": obs.context_snippet,
            "method": obs.method,
            "observed_at": obs.observed_at.isoformat(),
        }
        for obs in (observations or [])
    ]
    return {
        "id": row.id,
        "finding_id": row.finding_id,
        "url": row.url,
        "normalized_url": row.normalized_url,
        "first_seen_at": row.first_seen_at.isoformat(),
        "last_seen_at": row.last_seen_at.isoformat(),
        "is_active": row.is_active,
        "observations": serialized_observations,
        "provenance": serialized_observations,
    }


async def _sync_target_url_entities_from_payload(
    db: AsyncSession,
    *,
    finding_id: int,
    items: list[dict[str, Any]],
) -> None:
    """Persist target URL entities when the finding is manually edited via API/UI."""
    existing = (
        await db.execute(select(TargetUrl).where(TargetUrl.finding_id == finding_id))
    ).scalars().all()
    by_normalized = {row.normalized_url: row for row in existing}

    now = datetime.now(UTC).replace(tzinfo=None)
    active_now: set[str] = set()

    for item in items:
        normalized_url = item["url"]
        active_now.add(normalized_url)

        row = by_normalized.get(normalized_url)
        if row is None:
            row = TargetUrl(
                finding_id=finding_id,
                url=normalized_url,
                normalized_url=normalized_url,
                first_seen_at=now,
                last_seen_at=now,
                is_active=True,
            )
            db.add(row)
            await db.flush()
            by_normalized[normalized_url] = row
        else:
            row.url = normalized_url
            row.last_seen_at = now
            row.is_active = True

        if any(
            [
                item.get("source_page_url"),
                item.get("anchor_text"),
                item.get("dom_selector"),
                item.get("context_snippet"),
            ]
        ):
            db.add(
                TargetUrlObservation(
                    target_url_id=row.id,
                    source_page_url=item.get("source_page_url"),
                    anchor_text=item.get("anchor_text"),
                    dom_selector=item.get("dom_selector"),
                    context_snippet=item.get("context_snippet"),
                    method=item.get("method") or "api_manual",
                    observed_at=now,
                )
            )

    for normalized_url, row in by_normalized.items():
        if normalized_url not in active_now:
            row.is_active = False


async def _fetch_case_or_404(db: AsyncSession, case_id: int) -> Case:
    result = await db.execute(
        select(Case)
        .where(Case.id == case_id)
        .options(selectinload(Case.findings))
        .execution_options(populate_existing=True)
    )
    case = result.scalar_one_or_none()
    if case is None:
        raise HTTPException(status_code=404, detail="Case not found")
    return case


async def _ensure_finding_exists(db: AsyncSession, finding_id: int) -> None:
    exists = await db.scalar(select(Finding.id).where(Finding.id == finding_id).limit(1))
    if exists is None:
        raise HTTPException(status_code=404, detail="Finding not found")


async def _fetch_findings_or_404(db: AsyncSession, finding_ids: list[int]) -> list[Finding]:
    unique_ids = list(dict.fromkeys(finding_ids))
    if not unique_ids:
        return []

    result = await db.execute(
        select(Finding)
        .where(Finding.id.in_(unique_ids))
        .options(selectinload(Finding.case))
    )
    findings = result.scalars().all()
    found_ids = {f.id for f in findings}
    missing = sorted(set(unique_ids) - found_ids)
    if missing:
        raise HTTPException(status_code=404, detail=f"Findings not found: {missing}")
    return findings


@app.get("/")
async def root():
    """API root."""
    return {"status": "ok"}


@api_router.post("/findings")
async def create_manual_finding(
    request: ManualFindingRequest,
    db: AsyncSession = Depends(get_db),
):
    """Manually add a finding by URL and trigger evaluation."""
    import hashlib
    from urllib.parse import urlparse

    url = request.url.strip()
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"

    parsed = urlparse(url)
    domain = parsed.hostname or url

    content_hash = hashlib.sha256(f"manual:{url}".encode()).hexdigest()

    # Check for duplicates.
    existing = await db.execute(
        select(Finding).where(Finding.content_hash == content_hash)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Finding with this URL already exists")

    finding = Finding(
        url=url,
        domain=domain,
        source="manual",
        source_id=None,
        threat_level="medium",
        status="new",
        entry_status="active",
        title=f"Manual: {domain}",
        description=request.comment,
        entry_comment=request.comment,
        content_hash=content_hash,
    )
    db.add(finding)
    await db.commit()

    # Refresh to get the generated ID and case relation.
    refreshed = await db.execute(
        select(Finding)
        .where(Finding.id == finding.id)
        .options(selectinload(Finding.case))
    )
    serialized = _serialize_finding(refreshed.scalar_one())

    # Trigger evaluation in background (fire-and-forget best effort).
    import asyncio

    asyncio.create_task(_background_evaluate(finding.id))

    return serialized


async def _background_evaluate(finding_id: int) -> None:
    """Run evaluation in background, swallowing errors."""
    try:
        await evaluate_confirmed_targets(finding_ids=[finding_id])
    except Exception:
        pass


@api_router.get("/findings")
async def list_findings(
    status: str | None = Query(None, description="Filter by status"),
    source: str | None = Query(None, description="Filter by source"),
    threat_level: str | None = Query(None, description="Filter by threat level"),
    entry_status: str | None = Query(None, description="Filter by case-entry status"),
    case_id: int | None = Query(None, description="Filter by case ID"),
    q: str | None = Query(None, description="Search query"),
    limit: int = Query(500, le=1000, description="Maximum number of results"),
    offset: int = Query(0, ge=0, description="Offset for pagination"),
    db: AsyncSession = Depends(get_db),
):
    """List findings with optional filters."""
    query = (
        select(Finding)
        .options(selectinload(Finding.case))
        .order_by(Finding.updated_at.desc())
    )

    if status:
        query = query.where(Finding.status == status)
    if source:
        query = query.where(Finding.source == source)
    if threat_level:
        query = query.where(Finding.threat_level == threat_level)
    if entry_status:
        query = query.where(Finding.entry_status == entry_status)
    if case_id is not None:
        query = query.where(Finding.case_id == case_id)
    if q:
        search_filter = (
            Finding.domain.ilike(f"%{q}%")
            | Finding.url.ilike(f"%{q}%")
            | Finding.title.ilike(f"%{q}%")
            | Finding.description.ilike(f"%{q}%")
        )
        query = query.where(search_filter)

    query = query.offset(offset).limit(limit)

    result = await db.execute(query)
    findings = result.scalars().all()
    return [_serialize_finding(f) for f in findings]


@api_router.get("/findings/{finding_id}")
async def get_finding(finding_id: int, db: AsyncSession = Depends(get_db)):
    """Get a specific finding by ID."""
    result = await db.execute(
        select(Finding)
        .where(Finding.id == finding_id)
        .options(selectinload(Finding.case))
    )
    finding = result.scalar_one_or_none()

    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    return _serialize_finding(finding)


@api_router.get("/findings/{finding_id}/target-evaluations")
async def list_target_evaluations(
    finding_id: int,
    limit: int = Query(50, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    """List evaluator runs for a finding."""
    await _ensure_finding_exists(db, finding_id)

    runs = (
        await db.execute(
            select(TargetEvaluationRun)
            .where(TargetEvaluationRun.finding_id == finding_id)
            .order_by(TargetEvaluationRun.created_at.desc(), TargetEvaluationRun.id.desc())
            .limit(limit)
        )
    ).scalars().all()

    return [_serialize_target_evaluation_run(run) for run in runs]


@api_router.get("/findings/{finding_id}/target-metadata-history")
async def list_target_metadata_history(
    finding_id: int,
    limit: int = Query(50, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    """List historical metadata versions for a finding."""
    await _ensure_finding_exists(db, finding_id)

    versions = (
        await db.execute(
            select(TargetMetadataVersion)
            .where(TargetMetadataVersion.finding_id == finding_id)
            .order_by(TargetMetadataVersion.valid_from.desc(), TargetMetadataVersion.id.desc())
            .limit(limit)
        )
    ).scalars().all()

    return [_serialize_target_metadata_version(version) for version in versions]


class TargetMetadataUpdate(BaseModel):
    registrar_contacts: list[dict[str, Any]] | None = None
    hosting_contacts: list[dict[str, Any]] | None = None

@api_router.patch("/findings/{finding_id}/target-metadata/{metadata_id}")
async def update_target_metadata(
    finding_id: int,
    metadata_id: int,
    update: TargetMetadataUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update contact information for a specific metadata version."""
    await _ensure_finding_exists(db, finding_id)

    version = await db.get(TargetMetadataVersion, metadata_id)
    if not version or version.finding_id != finding_id:
        raise HTTPException(status_code=404, detail="Target metadata version not found")

    if update.registrar_contacts is not None:
        version.registrar_contacts = _dump_json(update.registrar_contacts)
    if update.hosting_contacts is not None:
        version.hosting_contacts = _dump_json(update.hosting_contacts)

    await db.commit()
    return _serialize_target_metadata_version(version)




@api_router.get("/findings/{finding_id}/target-urls")
async def list_target_urls(
    finding_id: int,
    include_observations: bool = Query(True),
    observations_per_url: int = Query(20, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """List target URLs and optionally include provenance observations."""
    await _ensure_finding_exists(db, finding_id)

    urls = (
        await db.execute(
            select(TargetUrl)
            .where(TargetUrl.finding_id == finding_id)
            .order_by(TargetUrl.is_active.desc(), TargetUrl.last_seen_at.desc())
        )
    ).scalars().all()

    if not include_observations:
        return [_serialize_target_url(row) for row in urls]

    response = []
    for row in urls:
        observations = (
            await db.execute(
                select(TargetUrlObservation)
                .where(TargetUrlObservation.target_url_id == row.id)
                .order_by(TargetUrlObservation.observed_at.desc(), TargetUrlObservation.id.desc())
                .limit(observations_per_url)
            )
        ).scalars().all()
        response.append(_serialize_target_url(row, observations=observations))

    return response


@api_router.get("/findings/{finding_id}/target-screenshots/{run_id}")
async def get_target_screenshot(
    finding_id: int,
    run_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Fetch screenshot artifact for a specific evaluator run."""
    run = (
        await db.execute(
            select(TargetEvaluationRun).where(
                TargetEvaluationRun.id == run_id,
                TargetEvaluationRun.finding_id == finding_id,
            )
        )
    ).scalar_one_or_none()

    if run is None:
        raise HTTPException(status_code=404, detail="Target evaluation run not found")

    if not run.screenshot_path:
        raise HTTPException(status_code=404, detail="No screenshot for this run")

    screenshot_path = Path(run.screenshot_path)
    
    # If it's a relative path (old style), resolve it against the NEW screenshots directory
    if not screenshot_path.is_absolute():
        # Get just the filename if it's a nested path like 'data/target_screenshots/file.png'
        filename = screenshot_path.name
        screenshot_path = settings.target_screenshot_dir / filename

    if not screenshot_path.exists() or not screenshot_path.is_file():
        raise HTTPException(status_code=404, detail=f"Screenshot file not found at {screenshot_path}")

    return FileResponse(screenshot_path)


@api_router.get("/findings/{finding_id}/complaints")
async def list_finding_complaints(finding_id: int, db: AsyncSession = Depends(get_db)):
    """List all complaints associated with a specific finding."""
    from src.storage.models import Complaint, ComplaintTemplate, complaint_finding_link
    from sqlalchemy.orm import selectinload

    await _ensure_finding_exists(db, finding_id)

    result = await db.execute(
        select(Complaint)
        .join(complaint_finding_link, Complaint.id == complaint_finding_link.c.complaint_id)
        .where(complaint_finding_link.c.finding_id == finding_id)
        .options(selectinload(Complaint.findings))
        .order_by(Complaint.created_at.desc())
    )
    complaints = result.scalars().all()

    serialized = []
    for c in complaints:
        template_name = None
        if c.template_id:
            t = await db.get(ComplaintTemplate, c.template_id)
            template_name = t.name if t else None
        serialized.append({
            "id": c.id,
            "status": c.status,
            "escalation_level": c.escalation_level or "none",
            "recipient_email": c.recipient_email,
            "customized_subject": c.customized_subject,
            "template_id": c.template_id,
            "template_name": template_name,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "sent_at": c.sent_at.isoformat() if c.sent_at else None,
        })
    return serialized


@api_router.patch("/findings/{finding_id}")
async def update_finding(
    finding_id: int,
    update: FindingUpdate,
    db: AsyncSession = Depends(get_db),
):
    """Update finding fields used in review and case management."""
    result = await db.execute(
        select(Finding)
        .where(Finding.id == finding_id)
        .options(selectinload(Finding.case))
    )
    finding = result.scalar_one_or_none()

    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    updates = update.model_dump(exclude_unset=True)

    if "case_id" in updates and updates["case_id"] is not None:
        case_result = await db.execute(select(Case).where(Case.id == updates["case_id"]))
        case = case_result.scalar_one_or_none()
        if case is None:
            raise HTTPException(status_code=404, detail="Case not found")

    if "status" in updates:
        finding.status = updates["status"]
    if "threat_level" in updates:
        finding.threat_level = updates["threat_level"]
    if "entry_status" in updates:
        finding.entry_status = updates["entry_status"]
    if "target_type" in updates:
        finding.target_type = updates["target_type"]
    if "case_id" in updates:
        finding.case_id = updates["case_id"]
    if "target_urls" in updates:
        normalized_urls, target_url_items = _coerce_target_urls(updates["target_urls"])
        finding.target_urls = _dump_json(normalized_urls)
        await _sync_target_url_entities_from_payload(
            db,
            finding_id=finding.id,
            items=target_url_items,
        )
    if "whois_data" in updates:
        finding.whois_data = updates["whois_data"]
    if "domain_registrar" in updates:
        finding.domain_registrar = updates["domain_registrar"]
    if "hosting_provider" in updates:
        finding.hosting_provider = updates["hosting_provider"]
    if "entry_comment" in updates:
        finding.entry_comment = updates["entry_comment"]
    if "escalation_status" in updates:
        finding.escalation_status = updates["escalation_status"]

    await db.commit()

    refreshed = await db.execute(
        select(Finding)
        .where(Finding.id == finding_id)
        .options(selectinload(Finding.case))
        .execution_options(populate_existing=True)
    )
    return _serialize_finding(refreshed.scalar_one())


@api_router.delete("/findings/{finding_id}")
async def delete_finding(finding_id: int, db: AsyncSession = Depends(get_db)):
    """Delete a finding."""
    result = await db.execute(select(Finding).where(Finding.id == finding_id))
    finding = result.scalar_one_or_none()

    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    await db.delete(finding)
    await db.commit()

    return {"message": f"Finding {finding_id} deleted"}


@api_router.get("/cases")
async def list_cases(
    include_entries: bool = Query(False, description="Include full entries per case"),
    db: AsyncSession = Depends(get_db),
):
    """List all cases."""
    result = await db.execute(
        select(Case)
        .options(selectinload(Case.findings))
        .order_by(Case.updated_at.desc())
    )
    cases = result.scalars().all()
    return [_serialize_case(case, include_entries=include_entries) for case in cases]


@api_router.post("/cases")
async def create_case(
    request: CaseCreateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Create a case and optionally attach findings."""
    case_name = (request.name or "").strip() or "Untitled Case"
    case_comment = request.comment.strip() if request.comment else None

    case = Case(name=case_name, comment=case_comment)
    db.add(case)
    await db.flush()

    if request.finding_ids:
        findings = await _fetch_findings_or_404(db, request.finding_ids)
        for finding in findings:
            finding.case_id = case.id

    await db.commit()

    created_case = await _fetch_case_or_404(db, case.id)
    return _serialize_case(created_case, include_entries=True)


@api_router.post("/cases/merge")
async def merge_cases(
    request: CaseMergeRequest,
    db: AsyncSession = Depends(get_db),
):
    """Merge source cases into a target case."""
    source_ids = list(dict.fromkeys(request.source_case_ids))
    if not source_ids:
        raise HTTPException(status_code=400, detail="source_case_ids must not be empty")

    target_case: Case
    if request.target_case_id is not None:
        target_case = await _fetch_case_or_404(db, request.target_case_id)
        source_ids = [case_id for case_id in source_ids if case_id != target_case.id]
        if not source_ids:
            raise HTTPException(
                status_code=400,
                detail="No source cases left to merge after excluding target_case_id",
            )
    else:
        target_name = (request.target_name or "").strip() or "Merged Case"
        target_comment = request.target_comment.strip() if request.target_comment else None
        target_case = Case(name=target_name, comment=target_comment)
        db.add(target_case)
        await db.flush()

    result = await db.execute(select(Case.id).where(Case.id.in_(source_ids)))
    found_source_ids = {case_id for (case_id,) in result.fetchall()}
    missing_sources = sorted(set(source_ids) - found_source_ids)
    if missing_sources:
        raise HTTPException(status_code=404, detail=f"Cases not found: {missing_sources}")

    await db.execute(
        update(Finding).where(Finding.case_id.in_(source_ids)).values(case_id=target_case.id)
    )
    await db.execute(delete(Case).where(Case.id.in_(source_ids)))

    if request.target_name and request.target_case_id is not None:
        target_case.name = request.target_name.strip() or target_case.name
    if request.target_comment is not None and request.target_case_id is not None:
        target_case.comment = request.target_comment.strip() or None

    await db.commit()

    merged_case = await _fetch_case_or_404(db, target_case.id)
    return _serialize_case(merged_case, include_entries=True)


@api_router.get("/cases/{case_id}")
async def get_case(case_id: int, db: AsyncSession = Depends(get_db)):
    """Get a specific case with entries."""
    case = await _fetch_case_or_404(db, case_id)
    return _serialize_case(case, include_entries=True)


@api_router.patch("/cases/{case_id}")
async def update_case(
    case_id: int,
    request: CaseUpdateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Update a case."""
    case = await _fetch_case_or_404(db, case_id)
    updates = request.model_dump(exclude_unset=True)

    if "name" in updates:
        case.name = (updates["name"] or "").strip() or "Untitled Case"
    if "comment" in updates:
        case.comment = updates["comment"].strip() if updates["comment"] else None

    await db.commit()

    updated_case = await _fetch_case_or_404(db, case_id)
    return _serialize_case(updated_case, include_entries=True)


@api_router.delete("/cases/{case_id}")
async def delete_case(case_id: int, db: AsyncSession = Depends(get_db)):
    """Delete a case and detach its findings."""
    case = await _fetch_case_or_404(db, case_id)

    detached_count = 0
    for finding in case.findings:
        if finding.case_id == case.id:
            finding.case_id = None
            detached_count += 1

    await db.delete(case)
    await db.commit()

    return {"message": f"Case {case_id} deleted", "detached_findings": detached_count}


@api_router.post("/cases/{case_id}/attach")
async def attach_findings_to_case(
    case_id: int,
    request: CaseAttachRequest,
    db: AsyncSession = Depends(get_db),
):
    """Attach one or more findings to a case."""
    await _fetch_case_or_404(db, case_id)

    if not request.finding_ids:
        raise HTTPException(status_code=400, detail="finding_ids must not be empty")

    findings = await _fetch_findings_or_404(db, request.finding_ids)
    for finding in findings:
        finding.case_id = case_id

    await db.commit()

    case = await _fetch_case_or_404(db, case_id)
    return {
        "message": f"Attached {len(findings)} findings to case {case_id}",
        "case": _serialize_case(case, include_entries=True),
    }


@api_router.post("/cases/{case_id}/detach")
async def detach_findings_from_case(
    case_id: int,
    request: CaseDetachRequest,
    db: AsyncSession = Depends(get_db),
):
    """Detach one, many, or all findings from a case."""
    await _fetch_case_or_404(db, case_id)

    if request.finding_ids:
        findings = await _fetch_findings_or_404(db, request.finding_ids)
        findings = [f for f in findings if f.case_id == case_id]
    else:
        result = await db.execute(select(Finding).where(Finding.case_id == case_id))
        findings = result.scalars().all()

    for finding in findings:
        finding.case_id = None

    await db.commit()

    case = await _fetch_case_or_404(db, case_id)
    return {
        "message": f"Detached {len(findings)} findings from case {case_id}",
        "case": _serialize_case(case, include_entries=True),
    }


@api_router.get("/stats", response_model=StatsResponse)
async def get_stats(db: AsyncSession = Depends(get_db)):
    """Get statistics about findings."""
    total = await db.scalar(select(func.count(Finding.id)))

    by_status_result = await db.execute(
        select(Finding.status, func.count(Finding.id)).group_by(Finding.status)
    )
    by_status = {row[0]: row[1] for row in by_status_result}

    by_source_result = await db.execute(
        select(Finding.source, func.count(Finding.id)).group_by(Finding.source)
    )
    by_source = {row[0]: row[1] for row in by_source_result}

    by_threat_result = await db.execute(
        select(Finding.threat_level, func.count(Finding.id)).group_by(Finding.threat_level)
    )
    by_threat = {row[0]: row[1] for row in by_threat_result}

    return StatsResponse(
        total_findings=total or 0,
        by_status=by_status,
        by_source=by_source,
        by_threat_level=by_threat,
    )


@api_router.post("/whitelist")
async def add_to_whitelist(
    request: WhitelistRequest,
    db: AsyncSession = Depends(get_db),
):
    """Add a domain to the whitelist."""
    # Use provided type or default to 'domain'
    entry_type = request.entry_type or "domain"

    # Check for existing entry with same value to avoid duplicates
    existing = await db.execute(
        select(WhitelistEntry).where(WhitelistEntry.value == request.domain)
    )
    if existing.scalar_one_or_none():
        return {"message": f"{request.domain} is already in whitelist", "status": "exists"}

    entry = WhitelistEntry(
        entry_type=entry_type,
        value=request.domain,
        pattern=f"*.{request.domain}" if not request.domain.startswith("*.") else request.domain,
        reason=request.reason or (f"Added via UI (finding #{request.finding_id})" if request.finding_id else None),
    )
    db.add(entry)

    if request.finding_id:
        result = await db.execute(select(Finding).where(Finding.id == request.finding_id))
        finding = result.scalar_one_or_none()
        if finding:
            finding.status = "false_positive"

    await db.commit()

    return {"message": f"Added {request.domain} to whitelist", "id": entry.id}


@api_router.get("/whitelist")
async def list_whitelist(db: AsyncSession = Depends(get_db)):
    """List whitelist entries."""
    result = await db.execute(select(WhitelistEntry).order_by(WhitelistEntry.added_at.desc()))
    entries = result.scalars().all()

    return [
        {
            "id": e.id,
            "type": e.entry_type,
            "value": e.value,
            "pattern": e.pattern,
            "reason": e.reason,
            "added_at": e.added_at.isoformat(),
        }
        for e in entries
    ]


@api_router.delete("/whitelist/{entry_id}")
async def remove_from_whitelist(entry_id: int, db: AsyncSession = Depends(get_db)):
    """Remove an entry from the whitelist."""
    result = await db.execute(select(WhitelistEntry).where(WhitelistEntry.id == entry_id))
    entry = result.scalar_one_or_none()

    if not entry:
        raise HTTPException(status_code=404, detail="Whitelist entry not found")

    await db.delete(entry)
    
    # Re-create as finding so it appears in triage
    import hashlib
    from urllib.parse import urlparse
    import asyncio
    
    val = entry.value.strip()
    url = val if val.startswith(("http://", "https://")) else f"https://{val}"
    parsed = urlparse(url)
    domain = parsed.hostname or val
    content_hash = hashlib.sha256(f"manual:{url}".encode()).hexdigest()
    
    # Check if finding already exists to avoid conflict
    existing_finding = await db.execute(
        select(Finding).where(Finding.content_hash == content_hash)
    )
    if not existing_finding.scalar_one_or_none():
        new_finding = Finding(
            url=url,
            domain=domain,
            source="manual",
            threat_level="medium",
            status="new",
            entry_status="active",
            title=f"Manual: {domain}",
            description=f"Re-added after removal from whitelist (Reason was: {entry.reason or 'None'})",
            content_hash=content_hash,
        )
        db.add(new_finding)
        await db.commit()
        
        # Trigger evaluation
        asyncio.create_task(_background_evaluate(new_finding.id))
    else:
        await db.commit()

    return {"message": "Entry removed from whitelist and re-added as finding"}



class CollectorEnum(str, Enum):
    """Available collectors."""

    certificates = "certificates"
    domains = "domains"
    google = "google"
    brave = "brave"
    urlscan = "urlscan"
    github = "github"
    google_play = "google_play"
    app_store = "app_store"
    telegram = "telegram"
    all = "all"


COLLECTOR_MAP = {
    CollectorEnum.certificates: ("Certificate Transparency", CertificateTransparencyCollector),
    CollectorEnum.domains: ("Domain Typosquatting", DomainTyposquattingCollector),
    CollectorEnum.google: ("Google Search", GoogleSearchCollector),
    CollectorEnum.brave: ("Brave Search", BraveSearchCollector),
    CollectorEnum.urlscan: ("URLScan.io", URLScanCollector),
    CollectorEnum.github: ("GitHub", GitHubCollector),
    CollectorEnum.google_play: ("Google Play", GooglePlayCollector),
    CollectorEnum.app_store: ("App Store", AppStoreCollector),
    CollectorEnum.telegram: ("Telegram", TelegramCollector),
}

# Global state to track background scan status
SCAN_STATUS = {
    "status": "idle", 
    "last_run": None,
    "last_total": 0,
    "last_new": 0,
}

CURRENT_SCAN_TASK: asyncio.Task | None = None


@api_router.get("/scan/status")
async def get_scan_status():
    """Check the current status of the background scan."""
    return SCAN_STATUS


@api_router.post("/scan/stop")
async def stop_scan():
    """Cancel the current background scan task."""
    global CURRENT_SCAN_TASK
    if CURRENT_SCAN_TASK and not CURRENT_SCAN_TASK.done():
        CURRENT_SCAN_TASK.cancel()
        return {"status": "stopping"}
    return {"status": "not_running"}


@api_router.post("/scan")
async def run_scan(
    collector: CollectorEnum = Query(CollectorEnum.all, description="Collector to run"),
):
    """Trigger a scan with specified collectors (background task)."""
    import asyncio
    from src.scheduler.jobs import run_all_collectors
    from datetime import datetime

    if SCAN_STATUS["status"] == "running":
        return {"status": "already_running"}

    if collector == CollectorEnum.all:
        collectors_to_run = list(COLLECTOR_MAP.values())
    else:
        collectors_to_run = [COLLECTOR_MAP[collector]]

    # Helper to run and track status
    async def _run_and_track():
        global CURRENT_SCAN_TASK
        try:
            SCAN_STATUS["status"] = "running"
            SCAN_STATUS["error"] = None
            results = await run_all_collectors(collectors_to_run)
            SCAN_STATUS["last_total"] = results.get("total_found", 0)
            SCAN_STATUS["last_new"] = results.get("new_findings", 0)
        except asyncio.CancelledError:
            import logging
            logging.info("Background scan cancelled by user")
            SCAN_STATUS["error"] = "Cancelled by user"
        except Exception as e:
            import logging
            logging.error(f"Background scan error: {e}")
            SCAN_STATUS["error"] = str(e)
        finally:
            SCAN_STATUS["status"] = "idle"
            SCAN_STATUS["last_run"] = datetime.now().isoformat()
            CURRENT_SCAN_TASK = None

    # Fire and forget background task
    global CURRENT_SCAN_TASK
    CURRENT_SCAN_TASK = asyncio.create_task(_run_and_track())

    return {"status": "started", "collector": collector}


@api_router.post("/target-evaluations/run")
async def run_target_evaluations(request: TargetEvaluationRunRequest):
    """Manually trigger confirmed-target evaluator (Celery-ready async flow)."""
    summary = await evaluate_confirmed_targets(
        finding_ids=request.finding_ids,
        limit=request.limit,
    )
    return {"status": "ok", "summary": summary}


@api_router.post("/target-metadata/backfill")
async def run_metadata_backfill(request: MetadataBackfillRequest):
    """Backfill metadata + registrar/hosting contacts for existing findings."""
    summary = await backfill_finding_metadata(
        finding_ids=request.finding_ids,
        limit=request.limit,
    )
    return {"status": "ok", "summary": summary}


@api_router.post("/findings/{finding_id}/classify")
async def classify_finding_endpoint(
    finding_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Classify a finding's target type (website, platform_account, app_listing)."""
    from src.evaluator.classifier import classify_finding_ai

    result = await db.execute(
        select(Finding)
        .where(Finding.id == finding_id)
        .options(selectinload(Finding.case))
    )
    finding = result.scalar_one_or_none()
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    # Run AI classification (may make external HTTP calls)
    target_type = await classify_finding_ai(finding)
    finding.target_type = target_type

    refreshed = await db.execute(
        select(Finding)
        .where(Finding.id == finding_id)
        .options(selectinload(Finding.case))
    )
    return _serialize_finding(refreshed.scalar_one())


@api_router.post("/findings/{finding_id}/evaluate")
async def evaluate_single_finding(finding_id: int):
    """Trigger evaluation for a single finding (does not require confirmed status)."""
    # No dependency-injected session here — evaluate_confirmed_targets opens its own
    # to avoid SQLite locking conflicts.
    summary = await evaluate_confirmed_targets(finding_ids=[finding_id])
    if summary["total"] == 0:
        raise HTTPException(status_code=404, detail="Finding not found")
    return {"status": "ok", "finding_id": finding_id, "summary": summary}


@api_router.post("/findings/{finding_id}/auto-draft")
async def auto_draft_finding(finding_id: int, db: AsyncSession = Depends(get_db)):
    """Create a draft Complaint for a specific finding using auto-selection logic.

    Uses structured contacts from TargetMetadataVersion, expanded placeholders,
    and optional LLM enrichment if configured. Always falls back to rule-based output.
    Returns the created Complaint.
    """
    from src.processors.complaint_generator import ComplaintGenerator

    result = await db.execute(
        select(Finding).where(Finding.id == finding_id)
    )
    finding = result.scalar_one_or_none()
    if finding is None:
        raise HTTPException(status_code=404, detail="Finding not found")

    try:
        generator = ComplaintGenerator(db)
        complaint, template = await generator.generate_content(finding_ids=[finding_id])
        complaint.status = "draft"
        db.add(complaint)
        await db.commit()
        await db.refresh(complaint)
        return {
            "id": complaint.id,
            "status": complaint.status,
            "escalation_level": complaint.escalation_level,
            "recipient_email": complaint.recipient_email,
            "customized_subject": complaint.customized_subject,
            "template_id": complaint.template_id,
            "template_name": template.name if template else None,
            "created_at": complaint.created_at.isoformat() if complaint.created_at else None,
        }
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Auto-draft failed: {exc}") from exc


@api_router.post("/auto-draft")
async def run_auto_draft_batch():
    """Trigger batch auto-draft for all new high/critical findings without existing complaints.

    Runs the same logic as the post-scan automation, but on demand.
    Returns the count of drafts created.
    """
    from src.scheduler.jobs import auto_draft_high_risk_findings
    await auto_draft_high_risk_findings()
    return {"status": "ok", "message": "Auto-draft pass completed — check complaints for new drafts"}



@api_router.get("/scan-runs")
async def list_scan_runs(
    limit: int = Query(20, le=100),
    db: AsyncSession = Depends(get_db),
):
    """List recent scan runs."""
    result = await db.execute(select(ScanRun).order_by(ScanRun.started_at.desc()).limit(limit))
    runs = result.scalars().all()

    return [
        {
            "id": run.id,
            "source": run.source,
            "status": run.status,
            "started_at": run.started_at.isoformat(),
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "findings_count": run.findings_count,
            "new_findings_count": run.new_findings_count,
            "error_message": run.error_message,
        }
        for run in runs
    ]


@api_router.get("/export")
async def export_findings(
    format: str = Query("json", enum=["json", "csv"]),
    status: str | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """Export findings as JSON or CSV."""
    query = select(Finding).order_by(Finding.discovered_at.desc())
    if status:
        query = query.where(Finding.status == status)

    result = await db.execute(query)
    findings = result.scalars().all()

    if format == "json":
        data = [_serialize_finding(finding) for finding in findings]
        return JSONResponse(content=data)

    if format == "csv":
        import csv
        import io

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(
            [
                "id",
                "domain",
                "url",
                "source",
                "threat_level",
                "status",
                "entry_status",
                "case_id",
                "domain_registrar",
                "hosting_provider",
                "title",
                "discovered_at",
            ]
        )
        for finding in findings:
            writer.writerow(
                [
                    finding.id,
                    finding.domain,
                    finding.url,
                    finding.source,
                    finding.threat_level,
                    finding.status,
                    finding.entry_status,
                    finding.case_id,
                    finding.domain_registrar,
                    finding.hosting_provider,
                    finding.title,
                    finding.discovered_at.isoformat(),
                ]
            )

        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=findings.csv"},
        )

    raise HTTPException(status_code=400, detail="Unsupported format")


@api_router.get("/config")
async def get_config():
    """Get current configuration (non-sensitive)."""
    return {
        "brand_name": settings.brand_name,
        "brand_domain": settings.brand_domain,
        "search_keywords": settings.search_keywords,
        "scan_interval_hours": settings.scan_interval_hours,
        "google_api_configured": bool(settings.google_api_key),
        "brave_api_configured": bool(settings.brave_api_key),
        "github_token_configured": bool(settings.github_token),
    }


# Include API router
app.include_router(api_router)
app.include_router(complaints_router, dependencies=[Depends(require_api_key)])
app.include_router(templates_router, dependencies=[Depends(require_api_key)])
app.include_router(legal_entities_router, dependencies=[Depends(require_api_key)])

if FRONTEND_DIST_DIR.exists():
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_fallback(full_path: str):
    """
    Serve frontend app for deep links in production deployments.
    Keeps /api and docs routes untouched while allowing browser refresh
    on client-side routes like /triage/123.
    """
    if full_path.startswith(("api/", "docs", "redoc", "openapi")):
        raise HTTPException(status_code=404, detail="Not found")

    requested = FRONTEND_DIST_DIR / full_path if full_path else FRONTEND_INDEX_FILE
    if requested.exists() and requested.is_file():
        return FileResponse(requested)

    if FRONTEND_INDEX_FILE.exists():
        return FileResponse(FRONTEND_INDEX_FILE)

    raise HTTPException(status_code=404, detail="Frontend build not found")
