"""Template placeholder catalogs, migration helpers, and coverage checks."""

from __future__ import annotations

import json
import re
from typing import Any

from src.storage.models import ComplaintTemplate, RecipientType

PLACEHOLDER_DESCRIPTIONS: dict[str, str] = {
    "recipient_name": "Recipient name",
    "recipient_email": "Recipient email",
    "brand_name": "Brand name",
    "domains": "Domains",
    "urls": "URLs",
    "registrar": "Registrar",
    "hosting_provider": "Hosting provider",
    "registrar_email": "Registrar email",
    "hosting_email": "Hosting email",
}

DEFAULT_VARIABLES_BY_RECIPIENT: dict[str, dict[str, str]] = {
    RecipientType.HOSTING.value: {
        "recipient_name": "recipient_name",
        "domains": "domains",
        "urls": "urls",
        "brand_name": "brand_name",
        "hosting_provider": "hosting_provider",
        "hosting_email": "hosting_email",
    },
    RecipientType.REGISTRAR.value: {
        "recipient_name": "recipient_name",
        "domains": "domains",
        "urls": "urls",
        "brand_name": "brand_name",
        "registrar": "registrar",
        "registrar_email": "registrar_email",
    },
    RecipientType.PLATFORM.value: {
        "recipient_name": "recipient_name",
        "urls": "urls",
        "brand_name": "brand_name",
    },
    RecipientType.DIRECT.value: {
        "recipient_name": "recipient_name",
        "domains": "domains",
        "urls": "urls",
        "brand_name": "brand_name",
    },
    RecipientType.CUSTOM.value: {
        "recipient_name": "recipient_name",
        "domains": "domains",
        "urls": "urls",
        "brand_name": "brand_name",
    },
}

REQUIRED_PLACEHOLDERS_BY_RECIPIENT: dict[str, set[str]] = {
    RecipientType.HOSTING.value: {
        "{recipient_name}",
        "{domains}",
        "{hosting_email}",
    },
    RecipientType.REGISTRAR.value: {
        "{recipient_name}",
        "{domains}",
        "{registrar_email}",
    },
    RecipientType.PLATFORM.value: {
        "{recipient_name}",
        "{urls}",
    },
    RecipientType.DIRECT.value: {
        "{recipient_name}",
        "{domains}",
    },
    RecipientType.CUSTOM.value: {
        "{recipient_name}",
        "{domains}",
        "{urls}",
    },
}

_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z0-9_]+\}")
_TECH_PLACEHOLDERS = {
    "{threat_level}",
    "{source}",
    "{matched_keyword}",
    "{escalation_level}",
    "{ip_address}",
    "{asn}",
    "{as_org}",
    "{finding_description}",
    "{registrar_contacts}",
    "{hosting_contacts}",
    "{registrar_contact_role}",
    "{registrar_contact_name}",
    "{registrar_contact_email}",
    "{registrar_contact_phone}",
    "{registrar_contact_url}",
    "{registrar_contact_address}",
    "{hosting_contact_role}",
    "{hosting_contact_name}",
    "{hosting_contact_email}",
    "{hosting_contact_phone}",
    "{hosting_contact_url}",
    "{hosting_contact_address}",
}


def all_supported_placeholders() -> list[str]:
    return [f"{{{name}}}" for name in PLACEHOLDER_DESCRIPTIONS.keys()]


def placeholder_schema_for_recipient(recipient_type: str | None) -> dict[str, str]:
    recipient_key = recipient_type or RecipientType.CUSTOM.value
    return dict(
        DEFAULT_VARIABLES_BY_RECIPIENT.get(
            recipient_key,
            DEFAULT_VARIABLES_BY_RECIPIENT[RecipientType.CUSTOM.value],
        )
    )


def parse_template_variables_schema(value: str | None, recipient_type: str | None) -> dict[str, str]:
    if value:
        try:
            loaded = json.loads(value)
            if isinstance(loaded, dict):
                allowed = set(PLACEHOLDER_DESCRIPTIONS.keys())
                filtered = {str(k): str(v) for k, v in loaded.items() if str(k) in allowed}
                if filtered:
                    return filtered
        except Exception:
            pass
    return placeholder_schema_for_recipient(recipient_type)


def strip_technical_template_artifacts(text: str | None) -> str:
    if not text:
        return ""

    cleaned = text
    # Remove common migration heading.
    cleaned = cleaned.replace("<p><strong>Context Data</strong></p>", "")

    # Remove common context rows used in previous migrations.
    common_rows = [
        "<p><strong>Threat:</strong> {threat_level}</p>",
        "<p><strong>Source:</strong> {source}</p>",
        "<p><strong>Primary URL:</strong> {url}</p>",
        "<p><strong>Details:</strong> {finding_description}</p>",
    ]
    for row in common_rows:
        cleaned = cleaned.replace(row, "")

    # Remove placeholder-only paragraph rows for technical placeholders.
    for placeholder in _TECH_PLACEHOLDERS:
        escaped = re.escape(placeholder)
        patterns = [
            rf"<p>\s*{escaped}\s*</p>",
            rf"<p>\s*<strong>\s*{escaped}\s*:\s*</strong>\s*{escaped}\s*</p>",
            rf"<p>\s*<strong>[^<]*</strong>\s*{escaped}\s*</p>",
        ]
        for pattern in patterns:
            cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE)

    # Normalize excessive blank lines.
    while "\n\n\n" in cleaned:
        cleaned = cleaned.replace("\n\n\n", "\n\n")
    return cleaned.strip()


def placeholders_in_text(value: str | None) -> set[str]:
    if not value:
        return set()
    return set(_PLACEHOLDER_RE.findall(value))


def template_placeholders(template: ComplaintTemplate | dict[str, Any]) -> set[str]:
    if isinstance(template, dict):
        subject = template.get("subject_template")
        body = template.get("body_template")
        claim = template.get("claim_template")
        cta = template.get("cta_template")
    else:
        subject = template.subject_template
        body = template.body_template
        claim = template.claim_template
        cta = template.cta_template

    found: set[str] = set()
    for part in [subject, body, claim, cta]:
        found.update(placeholders_in_text(part))
    return found


def missing_required_placeholders(
    template: ComplaintTemplate | dict[str, Any],
    recipient_type: str | None = None,
) -> list[str]:
    if isinstance(template, dict):
        template_type = template.get("recipient_type") or recipient_type or RecipientType.CUSTOM.value
    else:
        template_type = template.recipient_type or recipient_type or RecipientType.CUSTOM.value

    required = REQUIRED_PLACEHOLDERS_BY_RECIPIENT.get(
        template_type,
        REQUIRED_PLACEHOLDERS_BY_RECIPIENT[RecipientType.CUSTOM.value],
    )
    return sorted(required - template_placeholders(template))


def migration_line_for_placeholder(placeholder: str) -> str:
    return f"<p>{placeholder}</p>"


def ensure_template_has_required_placeholders(template: ComplaintTemplate) -> tuple[bool, list[str]]:
    changed = False

    body_before = template.body_template or ""
    claim_before = template.claim_template or ""
    body_after = strip_technical_template_artifacts(body_before)
    claim_after = strip_technical_template_artifacts(claim_before)
    if body_after != body_before:
        template.body_template = body_after
        changed = True
    if claim_after != claim_before:
        template.claim_template = claim_after
        changed = True

    missing = list(missing_required_placeholders(template))
    if not missing:
        if not template.variables_schema:
            template.variables_schema = json.dumps(placeholder_schema_for_recipient(template.recipient_type))
            return True, []
        normalized_schema = json.dumps(placeholder_schema_for_recipient(template.recipient_type))
        if template.variables_schema != normalized_schema:
            template.variables_schema = normalized_schema
            changed = True
        return changed, []

    body = template.body_template or ""
    if body and not body.endswith("\n"):
        body += "\n"
    body += "\n".join(migration_line_for_placeholder(ph) for ph in missing)

    template.body_template = body
    template.variables_schema = json.dumps(placeholder_schema_for_recipient(template.recipient_type))
    return True, missing
