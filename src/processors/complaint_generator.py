"""Complaint Generation Service.

Pipeline (each stage has a fallback so nothing breaks if a stage fails):
  1. Load finding(s) from DB
  2. Determine escalation level (rule-based, unchanged)
  3. Resolve recipient email:
       a. LegalEntity directory match (existing logic)
       b. Structured contacts from TargetMetadataVersion (new: registrar_contacts / hosting_contacts)
       c. Raw WHOIS regex scan (legacy fallback)
  4. Select template (existing auto-select logic, unchanged)
  5. Fill placeholders – extended set that includes finding-specific fields
  6. Optional LLM enrichment pass: if openai_compat configured, ask LLM to personalise the
     body using finding context. Falls back to rule-based output silently.
  7. Return / persist Complaint (callers unchanged)
"""

from __future__ import annotations

import json
import re
import logging
from typing import List, Optional, Tuple

import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from src.storage.models import (
    Complaint,
    ComplaintStatus,
    ComplaintTemplate,
    EscalationStatus,
    Finding,
    LegalEntity,
    LegalEntityType,
    RecipientType,
    TargetMetadataVersion,
    TargetType,
)
from src.config import settings
from src.processors.template_placeholders import all_supported_placeholders

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Source → default recipient type mapping (unchanged from original)
# ---------------------------------------------------------------------------

SOURCE_TO_RECIPIENT_TYPE: dict[str, str] = {
    "certificate_transparency": RecipientType.REGISTRAR.value,
    "domain_typosquatting": RecipientType.REGISTRAR.value,
    "google_search": RecipientType.HOSTING.value,
    "brave_search": RecipientType.HOSTING.value,
    "urlscan": RecipientType.HOSTING.value,
    "github": RecipientType.PLATFORM.value,
    "google_play": RecipientType.PLATFORM.value,
    "app_store": RecipientType.PLATFORM.value,
    "telegram": RecipientType.PLATFORM.value,
    "manual": RecipientType.HOSTING.value,
}

# Priority order when scanning structured contact lists
_CONTACT_ROLE_PRIORITY = ["abuse", "tech", "admin", "registrant", "contact"]


class ComplaintGenerator:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Public API (unchanged signatures – callers are not affected)
    # ------------------------------------------------------------------

    async def generate_content(
        self,
        finding_ids: List[int],
        case_id: int = None,
        template_id: int = None,
    ) -> Tuple[Complaint, Optional[ComplaintTemplate]]:
        result = await self.db.execute(
            select(Finding).where(Finding.id.in_(finding_ids))
        )
        findings = result.scalars().all()

        if not findings:
            raise ValueError("No findings provided or found.")

        primary_finding = findings[0]

        escalation_level = self._determine_escalation_level(primary_finding)

        # Resolve recipient using the enhanced multi-source logic
        recipient_entity, recipient_email = await self._determine_recipient(
            primary_finding, escalation_level
        )

        # Template selection (unchanged)
        template: Optional[ComplaintTemplate] = None
        if template_id:
            template_result = await self.db.execute(
                select(ComplaintTemplate).where(ComplaintTemplate.id == template_id)
            )
            template = template_result.scalar_one_or_none()

        if template is None:
            template = await self._auto_select_template(primary_finding)

        # Load current metadata version for placeholder data
        metadata_version = await self._get_current_metadata_version(primary_finding.id)

        # Generate draft text with expanded placeholders
        subject, email_body, claim_text = self._generate_draft_text(
            findings=findings,
            escalation_level=escalation_level,
            recipient=recipient_entity,
            template=template,
            metadata_version=metadata_version,
            recipient_email=recipient_email,
        )

        # Optional LLM enrichment (new layer – does not touch subject/claim_text)
        email_body = await self._llm_enrich_body(
            finding=primary_finding,
            template=template,
            current_body=email_body,
            recipient_email=recipient_email,
            escalation_level=escalation_level,
        )

        complaint = Complaint(
            case_id=case_id or primary_finding.case_id,
            status=ComplaintStatus.PENDING.value,
            escalation_level=escalation_level,
            template_id=template.id if template else None,
            recipient_entity_id=recipient_entity.id if recipient_entity else None,
            recipient_email=recipient_email,
            customized_subject=subject,
            customized_email_body=email_body,
            customized_claim_text=claim_text,
        )
        complaint.findings.extend(findings)

        return complaint, template

    async def create_draft(
        self,
        finding_ids: List[int],
        case_id: int = None,
        template_id: int = None,
    ) -> Complaint:
        complaint, _ = await self.generate_content(finding_ids, case_id, template_id)

        self.db.add(complaint)
        await self.db.commit()
        await self.db.refresh(complaint)

        return complaint

    # ------------------------------------------------------------------
    # Escalation logic (unchanged)
    # ------------------------------------------------------------------

    def _determine_escalation_level(self, finding: Finding) -> str:
        current = finding.escalation_status

        if finding.target_type == TargetType.WEBSITE.value:
            if current == EscalationStatus.NONE.value:
                return EscalationStatus.DIRECT.value
            elif current == EscalationStatus.DIRECT.value:
                return EscalationStatus.HOSTING.value
            elif current == EscalationStatus.HOSTING.value:
                return EscalationStatus.REGISTRAR.value

        elif finding.target_type in [
            TargetType.PLATFORM_ACCOUNT.value,
            TargetType.APP_LISTING.value,
        ]:
            return EscalationStatus.PLATFORM.value

        source = finding.source or ""
        presumed = SOURCE_TO_RECIPIENT_TYPE.get(source, RecipientType.HOSTING.value)
        if presumed == RecipientType.REGISTRAR.value:
            return EscalationStatus.REGISTRAR.value
        if presumed == RecipientType.PLATFORM.value:
            return EscalationStatus.PLATFORM.value
        return EscalationStatus.HOSTING.value

    # ------------------------------------------------------------------
    # Recipient resolution — extended with structured-contact lookup
    # ------------------------------------------------------------------

    async def _determine_recipient(
        self, finding: Finding, escalation_level: str
    ) -> Tuple[Optional[LegalEntity], Optional[str]]:
        entity: Optional[LegalEntity] = None
        email: Optional[str] = None

        # Stage 1: LegalEntity directory (original logic)
        if escalation_level == EscalationStatus.HOSTING.value and finding.hosting_provider:
            entity = await self._find_entity(
                finding.hosting_provider, LegalEntityType.HOSTING.value
            )
        elif escalation_level == EscalationStatus.REGISTRAR.value and finding.domain_registrar:
            entity = await self._find_entity(
                finding.domain_registrar, LegalEntityType.REGISTRAR.value
            )
        elif escalation_level == EscalationStatus.PLATFORM.value:
            entity = await self._find_entity(
                finding.source, LegalEntityType.PLATFORM.value
            )

        if entity and entity.email:
            email = entity.email

        # Stage 2: Structured contacts from TargetMetadataVersion (new)
        if not email:
            email = await self._email_from_metadata_contacts(finding, escalation_level)

        # Stage 3: Raw WHOIS string fallback (legacy)
        if not email and finding.whois_data:
            email = self._email_from_whois_string(finding.whois_data)

        return entity, email

    async def _email_from_metadata_contacts(
        self, finding: Finding, escalation_level: str
    ) -> Optional[str]:
        """Extract best-match email from TargetMetadataVersion structured contacts."""
        try:
            meta = await self._get_current_metadata_version(finding.id)
            if meta is None:
                return None

            # Choose which contact list to prioritise based on escalation
            if escalation_level == EscalationStatus.REGISTRAR.value:
                primary_json = meta.registrar_contacts
                secondary_json = meta.hosting_contacts
            else:
                primary_json = meta.hosting_contacts
                secondary_json = meta.registrar_contacts

            for contacts_json in [primary_json, secondary_json]:
                email = self._pick_best_email(contacts_json)
                if email:
                    return email

        except Exception as exc:
            logger.debug("Failed to resolve email from metadata contacts: %s", exc)

        return None

    def _pick_best_email(self, contacts_json: Optional[str]) -> Optional[str]:
        """Return the highest-priority email from a JSON contact list."""
        if not contacts_json:
            return None
        try:
            contacts: list[dict] = json.loads(contacts_json)
        except (json.JSONDecodeError, TypeError):
            return None

        # Build role → email mapping
        by_role: dict[str, str] = {}
        for c in contacts:
            role = (c.get("role") or "").lower()
            em = c.get("email")
            if em and "@" in em and role not in by_role:
                by_role[role] = em

        # Return first match by priority
        for role in _CONTACT_ROLE_PRIORITY:
            if role in by_role:
                return by_role[role]

        # Any email as last resort
        for c in contacts:
            em = c.get("email")
            if em and "@" in em:
                return em

        return None

    def _email_from_whois_string(self, whois_text: str) -> Optional[str]:
        """Legacy: find any email address in a raw WHOIS/JSON string."""
        emails = re.findall(
            r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}", whois_text
        )
        return emails[0] if emails else None

    async def _get_current_metadata_version(
        self, finding_id: int
    ) -> Optional[TargetMetadataVersion]:
        """Return the current (latest) TargetMetadataVersion for a finding."""
        try:
            result = await self.db.execute(
                select(TargetMetadataVersion)
                .where(
                    TargetMetadataVersion.finding_id == finding_id,
                    TargetMetadataVersion.is_current.is_(True),
                )
                .limit(1)
            )
            return result.scalar_one_or_none()
        except Exception:
            return None

    async def _find_entity(
        self, name: str, entity_type: str
    ) -> Optional[LegalEntity]:
        result = await self.db.execute(
            select(LegalEntity).where(
                LegalEntity.name == name,
                LegalEntity.entity_type == entity_type,
            )
        )
        return result.scalar_one_or_none()

    async def _auto_select_template(
        self, finding: Finding
    ) -> Optional[ComplaintTemplate]:
        """Pick the best template for a finding based on source → recipient_type mapping."""
        source = finding.source or ""
        preferred_type = SOURCE_TO_RECIPIENT_TYPE.get(source, RecipientType.HOSTING.value)

        result = await self.db.execute(
            select(ComplaintTemplate)
            .where(ComplaintTemplate.recipient_type == preferred_type)
            .order_by(ComplaintTemplate.name)
            .limit(1)
        )
        template = result.scalar_one_or_none()

        if template is None:
            result = await self.db.execute(
                select(ComplaintTemplate).order_by(ComplaintTemplate.name).limit(1)
            )
            template = result.scalar_one_or_none()

        return template

    # ------------------------------------------------------------------
    # Placeholder building — extended set
    # ------------------------------------------------------------------

    def _build_replacements(
        self,
        findings: List[Finding],
        escalation_level: str,
        recipient: Optional[LegalEntity],
        metadata_version: Optional[TargetMetadataVersion],
        recipient_email: Optional[str] = None,
    ) -> dict[str, str]:
        """Return all substitution pairs for template rendering."""
        primary = findings[0]

        domains = ", ".join(sorted(set(f.domain for f in findings if f.domain))) or "Multiple Targets"
        urls_list = "\n".join(
            [f"- {f.url or f.domain} (Source: {f.source})" for f in findings]
        )

        recipient_name = recipient.name if recipient else "[Recipient Name]"

        # Contact emails from metadata version
        registrar_email = ""
        hosting_email = ""

        if metadata_version:
            registrar_email = self._pick_best_email(metadata_version.registrar_contacts) or ""
            hosting_email = self._pick_best_email(metadata_version.hosting_contacts) or ""

        return {
            "{domains}": domains,
            "{recipient_name}": recipient_name,
            "{recipient_email}": recipient_email or "",
            "{urls}": urls_list,
            "{brand_name}": settings.brand_name,
            "{registrar}": primary.domain_registrar or "",
            "{hosting_provider}": primary.hosting_provider or "",
            "{registrar_email}": registrar_email,
            "{hosting_email}": hosting_email,
        }

    def _apply_replacements(
        self,
        *,
        text: str,
        replacements: dict[str, str],
        section: str,
        finding_id: int,
        template_id: int | None,
    ) -> str:
        rendered = text
        for placeholder in all_supported_placeholders():
            if placeholder not in rendered:
                continue
            value = replacements.get(placeholder, "")
            if not value:
                logger.info(
                    "Placeholder resolved as empty",
                    extra={
                        "finding_id": finding_id,
                        "template_id": template_id,
                        "section": section,
                        "placeholder": placeholder,
                    },
                )
            rendered = rendered.replace(placeholder, value)
        return rendered

    # ------------------------------------------------------------------
    # Draft text generation (extended placeholders, same built-in fallback)
    # ------------------------------------------------------------------

    def _generate_draft_text(
        self,
        findings: List[Finding],
        escalation_level: str,
        recipient: Optional[LegalEntity],
        template: Optional[ComplaintTemplate],
        metadata_version: Optional[TargetMetadataVersion] = None,
        recipient_email: Optional[str] = None,
    ) -> Tuple[str, str, str]:
        """Generate complaint text using a template or built-in fallback."""

        replacements = self._build_replacements(
            findings, escalation_level, recipient, metadata_version, recipient_email
        )

        domains = replacements["{domains}"]
        recipient_name = replacements["{recipient_name}"]
        urls_list = replacements["{urls}"]

        if template:
            subject = template.subject_template or ""
            email_body = template.body_template or ""
            claim_text = template.claim_template or ""
            finding_id = findings[0].id
            template_id = template.id

            subject = self._apply_replacements(
                text=subject,
                replacements=replacements,
                section="subject_template",
                finding_id=finding_id,
                template_id=template_id,
            )
            email_body = self._apply_replacements(
                text=email_body,
                replacements=replacements,
                section="body_template",
                finding_id=finding_id,
                template_id=template_id,
            )
            claim_text = self._apply_replacements(
                text=claim_text,
                replacements=replacements,
                section="claim_template",
                finding_id=finding_id,
                template_id=template_id,
            )

            if template.cta_template:
                cta = self._apply_replacements(
                    text=template.cta_template,
                    replacements=replacements,
                    section="cta_template",
                    finding_id=finding_id,
                    template_id=template_id,
                )
                claim_text += f"\n\n{cta}"

            return subject, email_body, claim_text

        # --- Built-in fallback templates (unchanged from original) ---
        subject = f"Notice of Trademark Infringement — {settings.brand_name} — {domains}"

        email_body = f"""Dear {recipient_name},

I am writing on behalf of the legal department of {settings.brand_name}.

We have identified that services provided by your organisation are being used to host or register domains that infringe upon our registered trademark rights for «{settings.brand_name}».

Please review the attached formal complaint for further details and evidence.

We request that you take immediate action to suspend the infringing resources listed in the attached document, in accordance with your Terms of Service and applicable law.

Thank you for your prompt attention to this matter.

Sincerely,
Legal Department, {settings.brand_name}"""

        claim_text = f"""FORMAL NOTICE OF TRADEMARK INFRINGEMENT

Date: [Current Date]
To: {recipient_name}
From: Legal Department, {settings.brand_name}

Subject: Trademark Infringement — {settings.brand_name}

This document serves as formal notice that the following resources are infringing upon the «{settings.brand_name}» trademark:

{urls_list}

The above resources are using our brand name, logo, or substantially similar identifiers without authorisation, causing consumer confusion and dilution of our trademark.

We hereby request the IMMEDIATE SUSPENSION of the listed resources pursuant to your Terms of Service and applicable intellectual property law.

Failure to act within 48 hours may result in further legal action.

Evidence is available upon request.

Regards,
Legal Department
{settings.brand_name}"""

        return subject, email_body, claim_text

    # ------------------------------------------------------------------
    # Optional LLM enrichment pass (new — transparent, non-breaking)
    # ------------------------------------------------------------------

    async def _llm_enrich_body(
        self,
        *,
        finding: Finding,
        template: Optional[ComplaintTemplate],
        current_body: str,
        recipient_email: Optional[str],
        escalation_level: str,
    ) -> str:
        """Ask the configured LLM to personalise the email body with finding-specific context.

        Returns the enriched body on success, or the original body as fallback.
        Never raises — all errors are logged and swallowed.
        """
        base_url = (settings.openai_compat_base_url or "").rstrip("/")
        api_key = settings.openai_compat_api_key

        if not base_url or not api_key:
            return current_body  # LLM not configured — keep rule-based output

        try:
            finding_context = (
                f"Source: {finding.source}\n"
                f"Domain: {finding.domain or 'N/A'}\n"
                f"URL: {finding.url or 'N/A'}\n"
                f"Threat level: {finding.threat_level}\n"
                f"Matched keyword: {finding.matched_keyword or 'N/A'}\n"
                f"Registrar: {finding.domain_registrar or 'N/A'}\n"
                f"Hosting: {finding.hosting_provider or 'N/A'}\n"
                f"Description: {(finding.description or '')[:600]}\n"
            )

            system_prompt = (
                "You are a legal assistant specialising in trademark enforcement. "
                "Your task is to personalise an already-drafted complaint email by injecting "
                "specific facts about the violation. Keep the formal tone and structure. "
                "Do NOT invent facts — only use the details provided. "
                "Return ONLY the improved email body text, no explanations."
            )

            user_prompt = (
                f"Here is the current draft email body:\n---\n{current_body}\n---\n\n"
                f"Personalise it using these specific finding details:\n{finding_context}\n\n"
                f"Escalation level: {escalation_level}\n"
                f"Recipient email: {recipient_email or 'unknown'}\n"
            )

            payload = {
                "model": settings.openai_compat_model,
                "temperature": 0.3,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            }

            headers = {"Authorization": f"Bearer {api_key}"}
            endpoint = f"{base_url}/chat/completions"

            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(endpoint, json=payload, headers=headers)
                response.raise_for_status()
                data = response.json()

            choices = data.get("choices") or []
            if not choices:
                return current_body

            message = choices[0].get("message") or {}
            content = message.get("content")
            if isinstance(content, list):
                content = "\n".join(
                    p.get("text", "") for p in content if isinstance(p, dict)
                )

            if content and isinstance(content, str) and len(content.strip()) > 50:
                logger.debug("LLM enrichment applied to complaint body for finding %s", finding.id)
                return content.strip()

        except Exception as exc:
            logger.debug("LLM enrichment failed for finding %s (fallback used): %s", finding.id, exc)

        return current_body
