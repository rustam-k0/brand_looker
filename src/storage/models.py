"""SQLAlchemy models for brand monitoring."""

from datetime import datetime
from enum import Enum

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Base class for all models."""

    pass


class ThreatLevel(str, Enum):
    """Threat level classification."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class FindingStatus(str, Enum):
    """Status of a finding."""

    NEW = "new"
    REVIEWED = "reviewed"
    CONFIRMED = "confirmed"
    FALSE_POSITIVE = "false_positive"
    RESOLVED = "resolved"


class SourceType(str, Enum):
    """Data source types."""

    CERTIFICATE_TRANSPARENCY = "certificate_transparency"
    DOMAIN_TYPOSQUATTING = "domain_typosquatting"
    GOOGLE_SEARCH = "google_search"
    BRAVE_SEARCH = "brave_search"
    URLSCAN = "urlscan"
    GITHUB = "github"
    GOOGLE_PLAY = "google_play"
    APP_STORE = "app_store"
    TELEGRAM = "telegram"
    MANUAL = "manual"


class EntryStatus(str, Enum):
    """Case management status for a finding entry."""

    ACTIVE = "active"
    RESOLVED = "resolved"


class EscalationStatus(str, Enum):
    """Escalation stage of a finding."""

    NONE = "none"
    DIRECT = "direct"
    HOSTING = "hosting"
    REGISTRAR = "registrar"
    PLATFORM = "platform"
    RESOLVED = "resolved"


complaint_finding_link = Table(
    "complaint_finding_link",
    Base.metadata,
    Column("complaint_id", ForeignKey("complaints.id"), primary_key=True),
    Column("finding_id", ForeignKey("findings.id"), primary_key=True),
)


class TargetType(str, Enum):
    """Classification of what kind of target a finding points to."""

    WEBSITE = "website"
    PLATFORM_ACCOUNT = "platform_account"
    APP_LISTING = "app_listing"
    UNKNOWN = "unknown"


class Case(Base):
    """A case that groups one or more findings."""

    __tablename__ = "cases"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), default="Untitled Case")
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    findings: Mapped[list["Finding"]] = relationship(back_populates="case")

    def __repr__(self) -> str:
        return f"<Case(id={self.id}, name={self.name})>"


class Finding(Base):
    """Discovered violations or suspicious activity."""

    __tablename__ = "findings"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # Core identification
    url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    domain: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)

    # Source information
    source: Mapped[str] = mapped_column(Text, index=True)
    source_id: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Classification
    threat_level: Mapped[str] = mapped_column(String(20), default=ThreatLevel.MEDIUM.value)
    status: Mapped[str] = mapped_column(
        String(20), default=FindingStatus.NEW.value, index=True
    )
    entry_status: Mapped[str] = mapped_column(
        String(20), default=EntryStatus.ACTIVE.value, index=True
    )
    escalation_status: Mapped[str] = mapped_column(
        String(20), default=EscalationStatus.NONE.value, index=True
    )

    # Target classification
    target_type: Mapped[str | None] = mapped_column(String(30), nullable=True)

    # Content
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_data: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Case manager metadata
    target_urls: Mapped[str | None] = mapped_column(Text, nullable=True)
    whois_data: Mapped[str | None] = mapped_column(Text, nullable=True)
    domain_registrar: Mapped[str | None] = mapped_column(String(255), nullable=True)
    hosting_provider: Mapped[str | None] = mapped_column(String(255), nullable=True)
    entry_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"), nullable=True, index=True)

    # Matching information
    matched_keyword: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # Timestamps
    discovered_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), index=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    # Deduplication hash
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)

    case: Mapped[Case | None] = relationship(back_populates="findings")
    evaluation_runs: Mapped[list["TargetEvaluationRun"]] = relationship(
        back_populates="finding",
        cascade="all, delete-orphan",
    )
    metadata_versions: Mapped[list["TargetMetadataVersion"]] = relationship(
        back_populates="finding",
        cascade="all, delete-orphan",
    )
    target_urls_rel: Mapped[list["TargetUrl"]] = relationship(
        back_populates="finding",
        cascade="all, delete-orphan",
    )
    complaints: Mapped[list["Complaint"]] = relationship(
        secondary="complaint_finding_link", back_populates="findings"
    )

    __table_args__ = (
        Index("ix_findings_source_status", "source", "status"),
        Index("ix_findings_threat_status", "threat_level", "status"),
    )

    def __repr__(self) -> str:
        return f"<Finding(id={self.id}, domain={self.domain}, source={self.source})>"


class ScanRun(Base):
    """Audit log of scan executions."""

    __tablename__ = "scan_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # Run information
    source: Mapped[str] = mapped_column(String(255), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Results
    status: Mapped[str] = mapped_column(String(20), default="running")
    findings_count: Mapped[int] = mapped_column(default=0)
    new_findings_count: Mapped[int] = mapped_column(default=0)

    # Error tracking
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    def __repr__(self) -> str:
        return f"<ScanRun(id={self.id}, source={self.source}, status={self.status})>"


class WhitelistEntry(Base):
    """Persistent whitelist entries (supplements YAML config)."""

    __tablename__ = "whitelist"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)

    # Entry type and value
    entry_type: Mapped[str] = mapped_column(String(50), index=True)
    value: Mapped[str] = mapped_column(String(500))
    pattern: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Metadata
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    added_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    added_by: Mapped[str | None] = mapped_column(String(100), nullable=True)

    __table_args__ = (Index("ix_whitelist_type_value", "entry_type", "value"),)

    def __repr__(self) -> str:
        return f"<WhitelistEntry(id={self.id}, type={self.entry_type}, value={self.value})>"


class TargetEvaluationRun(Base):
    """A single evaluator execution against a confirmed target."""

    __tablename__ = "target_evaluation_runs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), index=True)

    target_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    final_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    is_available: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    availability_reason: Mapped[str | None] = mapped_column(String(100), nullable=True)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rendered_text_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    main_page_changed: Mapped[bool] = mapped_column(Boolean, default=False)
    screenshot_path: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    finding: Mapped[Finding] = relationship(back_populates="evaluation_runs")

    __table_args__ = (
        Index("ix_target_eval_finding_created", "finding_id", "created_at"),
    )


class TargetMetadataVersion(Base):
    """Historical metadata snapshots for a target finding."""

    __tablename__ = "target_metadata_versions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), index=True)

    whois_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    domain_registrar: Mapped[str | None] = mapped_column(String(255), nullable=True)
    hosting_provider: Mapped[str | None] = mapped_column(String(255), nullable=True)
    resolved_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    asn: Mapped[str | None] = mapped_column(String(64), nullable=True)
    as_org: Mapped[str | None] = mapped_column(String(255), nullable=True)
    registrar_contacts: Mapped[str | None] = mapped_column(Text, nullable=True)
    hosting_contacts: Mapped[str | None] = mapped_column(Text, nullable=True)
    snapshot_hash: Mapped[str] = mapped_column(String(64), index=True)
    valid_from: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    valid_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)

    finding: Mapped[Finding] = relationship(back_populates="metadata_versions")

    __table_args__ = (
        Index("ix_target_meta_finding_current", "finding_id", "is_current"),
    )


class TargetUrl(Base):
    """URL entities discovered on a target website."""

    __tablename__ = "target_urls"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    finding_id: Mapped[int] = mapped_column(ForeignKey("findings.id"), index=True)
    url: Mapped[str] = mapped_column(String(2048))
    normalized_url: Mapped[str] = mapped_column(String(2048))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)

    finding: Mapped[Finding] = relationship(back_populates="target_urls_rel")
    observations: Mapped[list["TargetUrlObservation"]] = relationship(
        back_populates="target_url",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        UniqueConstraint("finding_id", "normalized_url", name="uq_target_urls_finding_normalized"),
        Index("ix_target_urls_finding_active", "finding_id", "is_active"),
    )


class TargetUrlObservation(Base):
    """Observed evidence describing where a target URL was found."""

    __tablename__ = "target_url_observations"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    target_url_id: Mapped[int] = mapped_column(ForeignKey("target_urls.id"), index=True)
    source_page_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    anchor_text: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    dom_selector: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    context_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    method: Mapped[str] = mapped_column(String(50), default="unknown", index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)

    target_url: Mapped[TargetUrl] = relationship(back_populates="observations")


class LegalEntityType(str, Enum):
    REGISTRAR = "registrar"
    HOSTING = "hosting"
    PLATFORM = "platform"
    VIOLATOR = "violator"


class LegalEntity(Base):
    """A directory of legal entities (registrars, hosts, platforms, violators) for complaints."""

    __tablename__ = "legal_entities"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), index=True)
    entity_type: Mapped[str] = mapped_column(String(50), index=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    abuse_form_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    def __repr__(self) -> str:
        return f"<LegalEntity(id={self.id}, name={self.name}, type={self.entity_type})>"


class RecipientType(str, Enum):
    """Who the complaint is addressed to."""

    REGISTRAR = "registrar"      # Domain registrar (e.g. GoDaddy abuse)
    HOSTING = "hosting"          # Hosting/CDN provider (e.g. Cloudflare abuse)
    PLATFORM = "platform"        # Online platform (Telegram, GitHub, App Store)
    DIRECT = "direct"            # The violator directly
    CUSTOM = "custom"            # Generic / not specific


class ComplaintTemplate(Base):
    """Templates for complaint generation."""

    __tablename__ = "complaint_templates"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Who this template is addressed to — used for smart auto-selection
    recipient_type: Mapped[str] = mapped_column(
        String(50), default=RecipientType.CUSTOM.value, index=True
    )

    # Template blocks (support {variable} placeholders)
    subject_template: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_template: Mapped[str | None] = mapped_column(Text, nullable=True)
    claim_template: Mapped[str | None] = mapped_column(Text, nullable=True)
    cta_template: Mapped[str | None] = mapped_column(Text, nullable=True)

    # JSON: {"variable_name": "Human-readable description"}
    # Describes placeholders available in this template so UI can render input fields
    variables_schema: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    def __repr__(self) -> str:
        return f"<ComplaintTemplate(id={self.id}, name={self.name}, type={self.recipient_type})>"


class ComplaintStatus(str, Enum):
    PENDING = "pending"
    DRAFT = "draft"
    SENT = "sent"
    RESOLVED = "resolved"
    FAILED = "failed"


class Complaint(Base):
    """A legal complaint document generated and/or sent."""

    __tablename__ = "complaints"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("cases.id"), nullable=True, index=True)
    template_id: Mapped[int | None] = mapped_column(ForeignKey("complaint_templates.id"), nullable=True)
    recipient_entity_id: Mapped[int | None] = mapped_column(ForeignKey("legal_entities.id"), nullable=True)

    # State and Escalation
    status: Mapped[str] = mapped_column(String(50), default=ComplaintStatus.DRAFT.value, index=True)
    escalation_level: Mapped[str] = mapped_column(String(50), default=EscalationStatus.NONE.value)
    
    # Rendered and potentially user-edited text
    customized_subject: Mapped[str | None] = mapped_column(String(500), nullable=True)
    customized_email_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    customized_claim_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    
    recipient_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # Relationships
    findings: Mapped[list["Finding"]] = relationship(
        secondary="complaint_finding_link", back_populates="complaints"
    )
    
    def __repr__(self) -> str:
        return f"<Complaint(id={self.id}, status={self.status})>"
