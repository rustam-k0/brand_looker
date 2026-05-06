"""Main entry point for brand-looker CLI."""

import asyncio
from enum import Enum

import typer
from rich.console import Console
from rich.table import Table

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
from src.evaluator import backfill_finding_metadata_sync
from src.scheduler.jobs import COLLECTORS, run_all_collectors, start_scheduler
from src.storage.database import async_session_factory, init_db
from src.storage.models import Finding, FindingStatus, ScanRun, ThreatLevel

app = typer.Typer(
    name="brand-looker",
    help="Brand monitoring tool for detecting trademark/copyright violations",
)
console = Console()


class CollectorChoice(str, Enum):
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
    CollectorChoice.certificates: ("Certificate Transparency", CertificateTransparencyCollector),
    CollectorChoice.domains: ("Domain Typosquatting", DomainTyposquattingCollector),
    CollectorChoice.google: ("Google Search", GoogleSearchCollector),
    CollectorChoice.brave: ("Brave Search", BraveSearchCollector),
    CollectorChoice.urlscan: ("URLScan.io", URLScanCollector),
    CollectorChoice.github: ("GitHub", GitHubCollector),
    CollectorChoice.google_play: ("Google Play", GooglePlayCollector),
    CollectorChoice.app_store: ("App Store", AppStoreCollector),
    CollectorChoice.telegram: ("Telegram", TelegramCollector),
}


@app.command("backfill-metadata")
def backfill_metadata(
    limit: int = typer.Option(0, "--limit", "-l", help="Max findings to process (0 = all)"),
    finding_ids: str = typer.Option(
        "",
        "--finding-ids",
        help="Comma-separated finding IDs (optional)",
    ),
):
    """Backfill metadata and enrich registrar/hosting contacts for existing findings."""

    parsed_ids: list[int] | None = None
    if finding_ids.strip():
        parsed_ids = [int(part.strip()) for part in finding_ids.split(",") if part.strip()]

    summary = backfill_finding_metadata_sync(
        finding_ids=parsed_ids,
        limit=(limit or None),
    )
    console.print(f"[green]Metadata backfill finished:[/green] {summary}")


@app.command()
def init():
    """Initialize the database."""

    async def _init():
        await init_db()
        console.print("[green]Database initialized successfully.[/green]")

    asyncio.run(_init())


@app.command()
def scan(
    collector: CollectorChoice = typer.Option(
        CollectorChoice.all, "--collector", "-c", help="Specific collector to run"
    ),
):
    """Run a single scan of all or specific collectors."""

    async def _scan():
        await init_db()

        if collector == CollectorChoice.all:
            collectors_to_run = COLLECTORS
        else:
            collectors_to_run = [COLLECTOR_MAP[collector]]

        console.print(f"[bold blue]Starting scan for brand: {settings.brand_name}[/bold blue]")
        console.print(f"Keywords: {', '.join(settings.search_keywords[:3])}...\n")

        results = await run_all_collectors(collectors_to_run)

        console.print("\n[bold]Scan Summary:[/bold]")
        table = Table()
        table.add_column("Collector")
        table.add_column("Total Found")
        table.add_column("New Findings")
        table.add_column("Status")

        for name, total, new, error in results:
            status = "[red]Error[/red]" if error else "[green]OK[/green]"
            table.add_row(name, str(total), str(new), status)

        console.print(table)

    asyncio.run(_scan())


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", "-h", help="Host to bind to"),
    port: int = typer.Option(8000, "--port", "-p", help="Port to bind to"),
    schedule: bool = typer.Option(False, "--schedule", "-s", help="Enable scheduled scans"),
):
    """Start the API server with optional scheduled scanning."""
    import uvicorn

    from src.api.routes import app as fastapi_app

    async def _init():
        await init_db()

    # Move initialization and scheduler start to FastAPI startup events
    # This ensures they run within the loop managed by uvicorn
    @fastapi_app.on_event("startup")
    async def startup_event():
        await _init()
        if schedule:
            start_scheduler()

    console.print(f"[green]Starting API server at http://{host}:{port}[/green]")
    uvicorn.run(fastapi_app, host=host, port=port)


@app.command()
def findings(
    status: str = typer.Option(None, "--status", "-s", help="Filter by status"),
    source: str = typer.Option(None, "--source", help="Filter by source"),
    limit: int = typer.Option(20, "--limit", "-l", help="Number of findings to show"),
    threat: str = typer.Option(None, "--threat", "-t", help="Filter by threat level"),
):
    """List findings from the database."""
    from sqlalchemy import select

    async def _list():
        await init_db()

        async with async_session_factory() as session:
            query = select(Finding).order_by(Finding.discovered_at.desc())

            if status:
                query = query.where(Finding.status == status)
            if source:
                query = query.where(Finding.source == source)
            if threat:
                query = query.where(Finding.threat_level == threat)

            query = query.limit(limit)

            result = await session.execute(query)
            findings_list = result.scalars().all()

            if not findings_list:
                console.print("[yellow]No findings found.[/yellow]")
                return

            table = Table(title=f"Findings ({len(findings_list)} shown)")
            table.add_column("ID", style="cyan")
            table.add_column("Source")
            table.add_column("Domain/URL")
            table.add_column("Threat")
            table.add_column("Status")
            table.add_column("Discovered")

            for f in findings_list:
                threat_style = {
                    "critical": "bold red",
                    "high": "red",
                    "medium": "yellow",
                    "low": "green",
                }.get(f.threat_level, "white")

                domain_or_url = f.domain or (f.url[:50] + "..." if f.url and len(f.url) > 50 else f.url) or "-"

                table.add_row(
                    str(f.id),
                    f.source,
                    domain_or_url,
                    f"[{threat_style}]{f.threat_level}[/{threat_style}]",
                    f.status,
                    f.discovered_at.strftime("%Y-%m-%d %H:%M"),
                )

            console.print(table)

    asyncio.run(_list())


@app.command()
def update(
    finding_id: int = typer.Argument(..., help="Finding ID to update"),
    status: str = typer.Option(None, "--status", "-s", help="New status"),
    threat: str = typer.Option(None, "--threat", "-t", help="New threat level"),
):
    """Update a finding's status or threat level."""
    from sqlalchemy import select

    async def _update():
        await init_db()

        async with async_session_factory() as session:
            result = await session.execute(
                select(Finding).where(Finding.id == finding_id)
            )
            finding = result.scalar_one_or_none()

            if not finding:
                console.print(f"[red]Finding {finding_id} not found.[/red]")
                return

            if status:
                finding.status = status
            if threat:
                finding.threat_level = threat

            await session.commit()
            console.print(f"[green]Finding {finding_id} updated successfully.[/green]")

    asyncio.run(_update())


@app.command()
def stats():
    """Show statistics about findings."""
    from sqlalchemy import func, select

    async def _stats():
        await init_db()

        async with async_session_factory() as session:
            total = await session.scalar(select(func.count(Finding.id)))

            by_status = await session.execute(
                select(Finding.status, func.count(Finding.id))
                .group_by(Finding.status)
            )

            by_source = await session.execute(
                select(Finding.source, func.count(Finding.id))
                .group_by(Finding.source)
            )

            by_threat = await session.execute(
                select(Finding.threat_level, func.count(Finding.id))
                .group_by(Finding.threat_level)
            )

            console.print(f"\n[bold]Total Findings:[/bold] {total}\n")

            table = Table(title="By Status")
            table.add_column("Status")
            table.add_column("Count")
            for row in by_status:
                table.add_row(row[0], str(row[1]))
            console.print(table)

            table = Table(title="By Source")
            table.add_column("Source")
            table.add_column("Count")
            for row in by_source:
                table.add_row(row[0], str(row[1]))
            console.print(table)

            table = Table(title="By Threat Level")
            table.add_column("Threat Level")
            table.add_column("Count")
            for row in by_threat:
                table.add_row(row[0], str(row[1]))
            console.print(table)

    asyncio.run(_stats())


@app.command()
def export(
    format: str = typer.Option("json", "--format", "-f", help="Export format (json, csv)"),
    output: str = typer.Option("findings_export", "--output", "-o", help="Output file name"),
    status: str = typer.Option(None, "--status", "-s", help="Filter by status"),
):
    """Export findings to JSON or CSV."""
    import csv
    import json
    from datetime import datetime

    from sqlalchemy import select

    async def _export():
        await init_db()

        async with async_session_factory() as session:
            query = select(Finding).order_by(Finding.discovered_at.desc())
            if status:
                query = query.where(Finding.status == status)

            result = await session.execute(query)
            findings_list = result.scalars().all()

            if format == "json":
                output_file = f"{output}.json"
                data = []
                for f in findings_list:
                    data.append({
                        "id": f.id,
                        "domain": f.domain,
                        "url": f.url,
                        "source": f.source,
                        "threat_level": f.threat_level,
                        "status": f.status,
                        "title": f.title,
                        "description": f.description,
                        "matched_keyword": f.matched_keyword,
                        "discovered_at": f.discovered_at.isoformat(),
                    })

                with open(output_file, "w") as fh:
                    json.dump(data, fh, indent=2)

            elif format == "csv":
                output_file = f"{output}.csv"
                with open(output_file, "w", newline="") as fh:
                    writer = csv.writer(fh)
                    writer.writerow([
                        "id", "domain", "url", "source", "threat_level",
                        "status", "title", "discovered_at"
                    ])
                    for f in findings_list:
                        writer.writerow([
                            f.id, f.domain, f.url, f.source, f.threat_level,
                            f.status, f.title, f.discovered_at.isoformat()
                        ])

            console.print(f"[green]Exported {len(findings_list)} findings to {output_file}[/green]")

    asyncio.run(_export())


if __name__ == "__main__":
    app()
