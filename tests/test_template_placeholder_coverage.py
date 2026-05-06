"""Tests for template placeholder coverage and migration helpers."""

from __future__ import annotations

import json

from src.processors.template_placeholders import (
    ensure_template_has_required_placeholders,
    missing_required_placeholders,
    placeholder_schema_for_recipient,
)
from src.storage.models import ComplaintTemplate, RecipientType


def test_missing_required_placeholders_detects_gaps() -> None:
    template = ComplaintTemplate(
        name="t1",
        recipient_type=RecipientType.HOSTING.value,
        subject_template="Notice {domains}",
        body_template="Dear {recipient_name}",
        claim_template="",
    )

    missing = missing_required_placeholders(template)
    assert "{hosting_email}" in missing
    assert "{domains}" not in missing


def test_template_migration_adds_missing_placeholders_to_body_and_schema() -> None:
    template = ComplaintTemplate(
        name="t2",
        recipient_type=RecipientType.REGISTRAR.value,
        subject_template="Notice {domains}",
        body_template="Dear {recipient_name}",
        claim_template="",
    )

    changed, added = ensure_template_has_required_placeholders(template)

    assert changed is True
    assert "{registrar_email}" in added
    assert template.body_template is not None
    assert "{registrar_email}" in template.body_template

    schema = json.loads(template.variables_schema or "{}")
    expected = placeholder_schema_for_recipient(RecipientType.REGISTRAR.value)
    assert set(expected.keys()).issubset(set(schema.keys()))
