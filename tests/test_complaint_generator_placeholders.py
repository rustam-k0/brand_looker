"""Tests for placeholder rendering behavior in complaint previews/drafts."""

from __future__ import annotations

import logging

import pytest
from sqlalchemy import select

from src.processors.complaint_generator import ComplaintGenerator
from src.storage.models import ComplaintTemplate, Finding, RecipientType


@pytest.mark.asyncio
async def test_generate_content_logs_empty_placeholders(db_session_factory, caplog: pytest.LogCaptureFixture) -> None:
    async with db_session_factory() as session:
        finding = Finding(
            source="manual",
            content_hash="placeholder-log-1",
            url="https://example.com",
            domain="example.com",
            status="confirmed",
            threat_level="high",
        )
        template = ComplaintTemplate(
            name="placeholder-log-template",
            recipient_type=RecipientType.HOSTING.value,
            subject_template="Subject {domains}",
            body_template="Email {hosting_email} {hosting_contact_phone}",
            claim_template="Claim {ip_address}",
        )
        session.add(finding)
        session.add(template)
        await session.commit()

        # Ensure template is persisted and can be selected.
        _ = (await session.execute(select(ComplaintTemplate).where(ComplaintTemplate.id == template.id))).scalar_one()

        generator = ComplaintGenerator(session)

        with caplog.at_level(logging.INFO, logger="src.processors.complaint_generator"):
            complaint, _ = await generator.generate_content([finding.id], template_id=template.id)

        assert complaint.customized_email_body is not None
        assert "{hosting_email}" not in complaint.customized_email_body
        assert any("Placeholder resolved as empty" in r.message for r in caplog.records)
