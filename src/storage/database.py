"""Database connection and session management."""

from collections.abc import AsyncGenerator

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.config import settings

from .models import Base

engine = create_async_engine(
    settings.get_database_url,
    echo=False,
    connect_args={"timeout": 30} if "sqlite" in settings.get_database_url else {},
    pool_pre_ping=True,
)

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def init_db() -> None:
    """Initialize database and create tables."""
    async with engine.begin() as conn:
        # Enable WAL mode for concurrent reads/writes on SQLite.
        if "sqlite" in settings.get_database_url:
            await conn.execute(text("PRAGMA journal_mode=WAL"))
            await conn.execute(text("PRAGMA busy_timeout=5000"))
        
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_run_schema_migrations)


def _run_schema_migrations(sync_conn) -> None:
    """Run lightweight, idempotent schema migrations for local development."""
    inspector = inspect(sync_conn)
    table_names = set(inspector.get_table_names())

    def _ensure_columns(
        table_name: str,
        required_columns: dict[str, str],
    ) -> None:
        if table_name not in table_names:
            return

        existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
        for column_name, column_type in required_columns.items():
            if column_name not in existing_cols:
                sync_conn.execute(
                    text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")
                )

    if "findings" in table_names:
        _ensure_columns(
            "findings",
            {
            "entry_status": "VARCHAR(20) DEFAULT 'active'",
            "escalation_status": "VARCHAR(20) DEFAULT 'none'",
            "target_type": "VARCHAR(30)",
            "target_urls": "TEXT",
            "whois_data": "TEXT",
            "domain_registrar": "VARCHAR(255)",
            "hosting_provider": "VARCHAR(255)",
            "entry_comment": "TEXT",
            "case_id": "INTEGER",
            },
        )

    if "target_evaluation_runs" in table_names:
        _ensure_columns(
            "target_evaluation_runs",
            {
                "target_url": "VARCHAR(2048)",
                "final_url": "VARCHAR(2048)",
                "is_available": "BOOLEAN DEFAULT 0",
                "availability_reason": "VARCHAR(100)",
                "http_status": "INTEGER",
                "rendered_text_hash": "VARCHAR(64)",
                "main_page_changed": "BOOLEAN DEFAULT 0",
                "screenshot_path": "VARCHAR(2048)",
                "error_message": "TEXT",
                "created_at": "DATETIME DEFAULT CURRENT_TIMESTAMP",
            },
        )

    if "target_metadata_versions" in table_names:
        _ensure_columns(
            "target_metadata_versions",
            {
                "whois_json": "TEXT",
                "domain_registrar": "VARCHAR(255)",
                "hosting_provider": "VARCHAR(255)",
                "resolved_ip": "VARCHAR(64)",
                "asn": "VARCHAR(64)",
                "as_org": "VARCHAR(255)",
                "registrar_contacts": "TEXT",
                "hosting_contacts": "TEXT",
                "snapshot_hash": "VARCHAR(64)",
                "valid_from": "DATETIME DEFAULT CURRENT_TIMESTAMP",
                "valid_to": "DATETIME",
                "is_current": "BOOLEAN DEFAULT 1",
            },
        )

    if "target_urls" in table_names:
        _ensure_columns(
            "target_urls",
            {
                "url": "VARCHAR(2048)",
                "normalized_url": "VARCHAR(2048)",
                "first_seen_at": "DATETIME DEFAULT CURRENT_TIMESTAMP",
                "last_seen_at": "DATETIME DEFAULT CURRENT_TIMESTAMP",
                "is_active": "BOOLEAN DEFAULT 1",
            },
        )

    if "target_url_observations" in table_names:
        _ensure_columns(
            "target_url_observations",
            {
                "source_page_url": "VARCHAR(2048)",
                "anchor_text": "VARCHAR(1000)",
                "dom_selector": "VARCHAR(1000)",
                "context_snippet": "TEXT",
                "method": "VARCHAR(50) DEFAULT 'unknown'",
                "observed_at": "DATETIME DEFAULT CURRENT_TIMESTAMP",
            },
        )

    if "complaint_templates" in table_names:
        _ensure_columns(
            "complaint_templates",
            {
                "recipient_type": "VARCHAR(50) DEFAULT 'any'",
                "variables_schema": "TEXT",
            },
        )

    if "complaints" in table_names:
        _ensure_columns(
            "complaints",
            {
                "escalation_level": "VARCHAR(50) DEFAULT 'none'",
            },
        )

    index_statements = [
        (
            "target_evaluation_runs",
            "CREATE INDEX IF NOT EXISTS ix_target_eval_finding_created ON target_evaluation_runs (finding_id, created_at)",
        ),
        (
            "target_metadata_versions",
            "CREATE INDEX IF NOT EXISTS ix_target_meta_finding_current ON target_metadata_versions (finding_id, is_current)",
        ),
        (
            "target_urls",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_target_urls_finding_normalized ON target_urls (finding_id, normalized_url)",
        ),
        (
            "target_urls",
            "CREATE INDEX IF NOT EXISTS ix_target_urls_finding_active ON target_urls (finding_id, is_active)",
        ),
    ]
    for table_name, statement in index_statements:
        if table_name in table_names:
            sync_conn.execute(text(statement))


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Get database session."""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
