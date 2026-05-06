"""APScheduler jobs for periodic scanning.

Scan pipeline:
  1. run_all_collectors()  — unchanged, finds new violations
  2. auto_draft_high_risk_findings() — NEW: creates draft Complaints for high/critical
     new findings so the user can review them immediately in the UI.
     Wrapped in a try/except so any failure is logged but never breaks the scan.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from rich.console import Console
from sqlalchemy import select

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
from src.config import settings
from src.storage.database import async_session_factory
from src.storage.models import (
    Complaint,
    Finding,
    FindingStatus,
    ThreatLevel,
    complaint_finding_link,
)

console = Console()
logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()

COLLECTORS = [
    ("Certificate Transparency", CertificateTransparencyCollector),
    ("Domain Typosquatting", DomainTyposquattingCollector),
    ("Google Search", GoogleSearchCollector),
    ("Brave Search", BraveSearchCollector),
    ("URLScan.io", URLScanCollector),
    ("GitHub", GitHubCollector),
    ("Google Play", GooglePlayCollector),
    ("App Store", AppStoreCollector),
    ("Telegram", TelegramCollector),
]

# Threat levels that trigger automatic draft generation
_AUTO_DRAFT_THREAT_LEVELS = {ThreatLevel.HIGH.value, ThreatLevel.CRITICAL.value}


async def run_collector(name: str, collector_class: type) -> tuple[str, int, int, str | None]:
    """Run a single collector and return results."""
    async with async_session_factory() as session:
        try:
            collector = collector_class(session)
            new_findings, scan_run = await collector.run()
            await session.commit()

            return (
                name,
                scan_run.findings_count,
                len(new_findings),
                None,
            )
        except Exception as e:
            return (name, 0, 0, str(e))


async def run_all_collectors(
    collectors: list[tuple[str, type]] | None = None,
) -> dict[str, int]:
    """Run all collectors and return aggregated results."""
    if collectors is None:
        collectors = COLLECTORS

    results = []
    total_found = 0
    total_new = 0

    for name, collector_class in collectors:
        console.print(f"[blue]Running {name} collector...[/blue]")
        result = await run_collector(name, collector_class)
        results.append(result)

        name, total, new, error = result
        if error:
            console.print(f"[red]  Error: {error}[/red]")
        else:
            console.print(f"[green]  Found {total} items, {new} new[/green]")
            total_found += total
            total_new += new

    console.print(f"\n[bold green]Scan completed. Total found: {total_found}, New: {total_new}[/bold green]\n")
    return {"total_found": total_found, "new_findings": total_new}


# ---------------------------------------------------------------------------
# Auto-draft: new layer that runs AFTER collectors, never breaks the scan
# ---------------------------------------------------------------------------

async def auto_draft_high_risk_findings() -> None:
    """Create draft Complaints for newly-discovered high/critical findings.

    Design principles:
    - Runs after every scan pass, silently — never raises.
    - Only creates a draft if the finding does NOT already have any Complaint linked.
    - Skips findings that already have at least one complaint (avoid duplicates).
    - Falls back gracefully if ComplaintGenerator fails for any individual finding.
    - Drafts are created with status='draft' so users see them in the UI but nothing
      is sent automatically.
    """
    try:
        from src.processors.complaint_generator import ComplaintGenerator

        async with async_session_factory() as session:
            # Find new high/critical findings that have no complaints yet
            result = await session.execute(
                select(Finding).where(
                    Finding.status == FindingStatus.NEW.value,
                    Finding.threat_level.in_(_AUTO_DRAFT_THREAT_LEVELS),
                )
            )
            candidates: list[Finding] = result.scalars().all()

            if not candidates:
                return

            # Filter out findings that already have at least one complaint
            # Use the association table directly to avoid ORM join complexity
            candidate_ids = [f.id for f in candidates]
            linked_result = await session.execute(
                select(complaint_finding_link.c.finding_id).where(
                    complaint_finding_link.c.finding_id.in_(candidate_ids)
                )
            )
            already_linked: set[int] = {row[0] for row in linked_result.fetchall()}

            findings_to_draft: list[Finding] = [
                f for f in candidates if f.id not in already_linked
            ]

            if not findings_to_draft:
                return

            logger.info(
                "Auto-draft: creating draft complaints for %d high/critical finding(s)",
                len(findings_to_draft),
            )

            generator = ComplaintGenerator(session)
            drafted = 0
            for finding in findings_to_draft:
                try:
                    complaint, _ = await generator.generate_content(
                        finding_ids=[finding.id],
                    )
                    # Force status = draft (generate_content uses pending by default)
                    complaint.status = "draft"
                    session.add(complaint)
                    drafted += 1
                except Exception as exc:
                    logger.warning(
                        "Auto-draft failed for finding %s: %s (skipping)", finding.id, exc
                    )

            if drafted:
                await session.commit()
                console.print(
                    f"[bold yellow]Auto-draft: created {drafted} draft complaint(s) "
                    f"for high/critical findings.[/bold yellow]"
                )

    except Exception as exc:
        # Never propagate — this is a best-effort enrichment step
        logger.error("auto_draft_high_risk_findings failed entirely: %s", exc)


# ---------------------------------------------------------------------------
# Scheduled job entry points
# ---------------------------------------------------------------------------

async def scheduled_scan() -> None:
    """Scheduled scan job — collectors + auto-draft."""
    console.print(f"\n[bold blue]Starting scheduled scan at {datetime.now()}[/bold blue]")
    await run_all_collectors()
    # Run auto-draft as a best-effort post-scan step
    await auto_draft_high_risk_findings()


def start_scheduler() -> None:
    """Start the scheduler with configured interval."""
    scheduler.add_job(
        scheduled_scan,
        trigger=IntervalTrigger(hours=settings.scan_interval_hours),
        id="brand_monitoring_scan",
        name="Brand Monitoring Scan",
        replace_existing=True,
    )

    scheduler.start()
    console.print(
        f"[green]Scheduler started. Scans will run every {settings.scan_interval_hours} hours.[/green]"
    )
