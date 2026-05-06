"""Seed generic complaint templates for a configured brand profile."""

import asyncio
import json

from sqlalchemy import delete

from src.processors.template_placeholders import placeholder_schema_for_recipient
from src.storage.database import async_session_factory
from src.storage.models import ComplaintTemplate, RecipientType

STANDARD_BODY = """<p>Dear {recipient_name},</p>

<p>I am writing on behalf of the brand protection team for <strong>{brand_name}</strong>.</p>

<p>We have identified resources that appear to misuse protected brand assets, trademarks,
or user-facing service identity associated with <strong>{brand_name}</strong>.</p>

<p>Please review the attached notice and supporting URLs. We ask that your team investigate
and take appropriate action under your acceptable-use, abuse, trademark, and impersonation
policies.</p>

<p>Sincerely,<br>
Brand Protection Team<br>
{brand_name}</p>"""

PLATFORM_CLAIM = """<h3>Platform Abuse Notice: Trademark Use and Impersonation</h3>

<p><strong>Brand:</strong> {brand_name}</p>
<p><strong>Reported resources:</strong></p>
<div style="background:#f5f5f5;padding:10px;border-left:4px solid #4b5563;">{urls}</div>

<p>The listed accounts, pages, bots, listings, or repositories appear to use protected brand
identity in a way that may mislead users into believing they are official or authorized.</p>

<p>Requested action: review the resources, preserve relevant evidence, and remove or restrict
content that violates your platform policies.</p>"""

HOSTING_CLAIM = """<h3>Hosting / Infrastructure Abuse Notice</h3>

<p><strong>Brand:</strong> {brand_name}</p>
<p><strong>Domains:</strong> {domains}</p>
<p><strong>URLs:</strong> {urls}</p>
<p><strong>Hosting contact:</strong> {hosting_email}</p>

<p>The listed resources appear to impersonate or abuse brand assets associated with
<strong>{brand_name}</strong>. If you operate as a proxy or CDN, please forward this notice
to the origin provider or customer while preserving abuse-handling records.</p>"""

REGISTRAR_CLAIM = """<h3>Registrar / Registry Trademark Abuse Notice</h3>

<p><strong>Brand:</strong> {brand_name}</p>
<p><strong>Domains:</strong> {domains}</p>
<p><strong>Registrar contact:</strong> {registrar_email}</p>

<p>The listed domain names appear confusingly similar to the monitored brand and may be
registered or used in bad faith. Please investigate under your abuse and trademark policies.</p>"""

DIRECT_CLAIM = """<h3>Direct Operator Notice</h3>

<p><strong>Brand:</strong> {brand_name}</p>
<p><strong>Domains:</strong> {domains}</p>
<p><strong>URLs:</strong> {urls}</p>

<p>Please remove unauthorized brand use or contact the brand owner to resolve the matter.
If no response is received, the case may be escalated to hosting, registrar, or platform
abuse teams.</p>"""


async def run() -> None:
    async with async_session_factory() as session:
        await session.execute(delete(ComplaintTemplate))

        templates = [
            ComplaintTemplate(
                name="Platform: Impersonation and Brand Abuse",
                description=(
                    "Generic notice for social platforms, marketplaces, repositories, "
                    "and app stores."
                ),
                recipient_type=RecipientType.PLATFORM.value,
                subject_template="Brand Abuse Report: {brand_name} - {urls}",
                body_template=STANDARD_BODY,
                claim_template=PLATFORM_CLAIM,
                variables_schema=json.dumps(
                    placeholder_schema_for_recipient(RecipientType.PLATFORM.value)
                ),
            ),
            ComplaintTemplate(
                name="Hosting: Infrastructure Abuse Notice",
                description=(
                    "Generic notice for hosting providers, CDNs, "
                    "and infrastructure operators."
                ),
                recipient_type=RecipientType.HOSTING.value,
                subject_template="Trademark / Impersonation Notice: {brand_name} - {domains}",
                body_template=STANDARD_BODY,
                claim_template=HOSTING_CLAIM,
                variables_schema=json.dumps(
                    placeholder_schema_for_recipient(RecipientType.HOSTING.value)
                ),
            ),
            ComplaintTemplate(
                name="Registrar: Domain Abuse Notice",
                description="Generic notice for registrars and registry abuse teams.",
                recipient_type=RecipientType.REGISTRAR.value,
                subject_template="Domain Abuse Notice: {brand_name} - {domains}",
                body_template=STANDARD_BODY,
                claim_template=REGISTRAR_CLAIM,
                variables_schema=json.dumps(
                    placeholder_schema_for_recipient(RecipientType.REGISTRAR.value)
                ),
            ),
            ComplaintTemplate(
                name="Direct: Operator Warning",
                description=(
                    "First-contact notice for a directly reachable site "
                    "or service operator."
                ),
                recipient_type=RecipientType.DIRECT.value,
                subject_template="Unauthorized Brand Use: {brand_name} - {domains}",
                body_template=STANDARD_BODY,
                claim_template=DIRECT_CLAIM,
                variables_schema=json.dumps(
                    placeholder_schema_for_recipient(RecipientType.DIRECT.value)
                ),
            ),
        ]

        session.add_all(templates)
        await session.commit()
        print("Seeded generic, brand-configurable complaint templates.")


if __name__ == "__main__":
    asyncio.run(run())
