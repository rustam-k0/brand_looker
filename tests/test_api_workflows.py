"""End-to-end style API workflow coverage for core product flows."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from src.api import routes
from src.api.routes import app, get_db
from src.collectors.base import BaseCollector, CollectorResult
from src.processors.complaint_generator import ComplaintGenerator
from src.storage.database import get_session
from src.storage.models import (
    Case,
    Complaint,
    ComplaintTemplate,
    Finding,
    LegalEntity,
    LegalEntityType,
    RecipientType,
    ScanRun,
    SourceType,
    TargetType,
    WhitelistEntry,
)


@asynccontextmanager
async def api_client(db_session_factory):
    async def override_session():
        async with db_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_session
    app.dependency_overrides[get_session] = override_session

    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


async def wait_for_scan_idle(client: AsyncClient, attempts: int = 50) -> dict:
    """Poll scan status until the background task settles."""
    status_payload: dict = {}
    for _ in range(attempts):
        response = await client.get("/api/scan/status")
        assert response.status_code == 200
        status_payload = response.json()
        if status_payload["status"] == "idle":
            return status_payload
        await asyncio.sleep(0.01)
    raise AssertionError("scan did not return to idle state in time")


class FakeGoogleCollector(BaseCollector):
    """Collector stub that exercises the real collector persistence path."""

    source_type = SourceType.GOOGLE_SEARCH

    async def collect(self) -> list[CollectorResult]:
        return [
            CollectorResult(
                domain="bad.example",
                url="https://bad.example/download",
                source_id="g-1",
                title="Bad download mirror",
                description="ExampleBrand premium free download",
                threat_level="high",
                matched_keyword="examplebrand premium",
                raw_data={"source": "fake-google"},
            )
        ]


class FakeResendResponse:
    def __init__(self, status_code: int = 200, text: str = "ok") -> None:
        self.status_code = status_code
        self.text = text


class FakeResendClient:
    """Minimal async HTTP client stub for complaint sending tests."""

    def __init__(self, recorder: dict[str, object]) -> None:
        self.recorder = recorder

    async def __aenter__(self) -> FakeResendClient:
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        return None

    async def post(self, url: str, *, headers=None, json=None):
        self.recorder["url"] = url
        self.recorder["headers"] = headers
        self.recorder["json"] = json
        return FakeResendResponse()


@pytest.mark.asyncio
async def test_scan_endpoint_persists_findings_and_deduplicates_across_runs(
    db_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.scheduler.jobs.async_session_factory", db_session_factory)
    monkeypatch.setitem(
        routes.COLLECTOR_MAP,
        routes.CollectorEnum.google,
        ("Fake Google", FakeGoogleCollector),
    )
    routes.SCAN_STATUS.update(
        {"status": "idle", "last_run": None, "last_total": 0, "last_new": 0, "error": None}
    )
    routes.CURRENT_SCAN_TASK = None

    async with api_client(db_session_factory) as client:
        response = await client.post("/api/scan", params={"collector": "google"})
        assert response.status_code == 200
        assert response.json()["status"] == "started"

        status_payload = await wait_for_scan_idle(client)
        assert status_payload["last_total"] == 1
        assert status_payload["last_new"] == 1
        assert status_payload["error"] is None

        second_response = await client.post("/api/scan", params={"collector": "google"})
        assert second_response.status_code == 200
        assert second_response.json()["status"] == "started"

        second_status = await wait_for_scan_idle(client)
        assert second_status["last_total"] == 1
        assert second_status["last_new"] == 0

    async with db_session_factory() as session:
        findings = (
            await session.execute(select(Finding).order_by(Finding.id))
        ).scalars().all()
        assert len(findings) == 1
        assert findings[0].domain == "bad.example"
        assert findings[0].status == "new"

        scan_runs = (
            await session.execute(select(ScanRun).order_by(ScanRun.id))
        ).scalars().all()
        assert len(scan_runs) == 2
        assert scan_runs[0].findings_count == 1
        assert scan_runs[0].new_findings_count == 1
        assert scan_runs[1].new_findings_count == 0


@pytest.mark.asyncio
async def test_findings_update_persists_status_case_assignment_and_stats(
    db_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_background_evaluate(_: int) -> None:
        return None

    monkeypatch.setattr("src.api.routes._background_evaluate", fake_background_evaluate)

    async with api_client(db_session_factory) as client:
        create_response = await client.post(
            "/api/findings",
            json={"url": "portal.example", "comment": "Manually added"},
        )
        assert create_response.status_code == 200
        finding_id = create_response.json()["id"]

        case_response = await client.post(
            "/api/cases",
            json={"name": "Portal Case", "comment": "Investigate manually added target"},
        )
        assert case_response.status_code == 200
        case_id = case_response.json()["id"]

        update_response = await client.patch(
            f"/api/findings/{finding_id}",
            json={
                "status": "confirmed",
                "threat_level": "critical",
                "entry_status": "resolved",
                "target_type": "website",
                "case_id": case_id,
                "target_urls": [
                    {
                        "url": "https://portal.example/download",
                        "source_page_url": "https://portal.example",
                        "anchor_text": "Download",
                        "dom_selector": "a.download",
                        "context_snippet": "Download the client",
                        "method": "ui_manual",
                    }
                ],
                "whois_data": "registrar@example.test",
                "domain_registrar": "Registrar Test",
                "hosting_provider": "Host Test",
                "entry_comment": "Escalated to legal",
                "escalation_status": "hosting",
            },
        )
        assert update_response.status_code == 200
        updated = update_response.json()
        assert updated["status"] == "confirmed"
        assert updated["threat_level"] == "critical"
        assert updated["entry_status"] == "resolved"
        assert updated["case"]["id"] == case_id
        assert updated["target_urls"] == ["https://portal.example/download"]

        urls_response = await client.get(f"/api/findings/{finding_id}/target-urls")
        assert urls_response.status_code == 200
        urls_payload = urls_response.json()
        assert len(urls_payload) == 1
        assert urls_payload[0]["observations"][0]["method"] == "ui_manual"

        stats_response = await client.get("/api/stats")
        assert stats_response.status_code == 200
        stats_payload = stats_response.json()
        assert stats_payload["total_findings"] == 1
        assert stats_payload["by_status"]["confirmed"] == 1
        assert stats_payload["by_threat_level"]["critical"] == 1

    async with db_session_factory() as session:
        finding = (
            await session.execute(select(Finding).where(Finding.id == finding_id))
        ).scalar_one()
        assert finding.case_id == case_id
        assert finding.escalation_status == "hosting"
        assert finding.entry_comment == "Escalated to legal"


@pytest.mark.asyncio
async def test_case_lifecycle_attach_detach_merge_and_delete(db_session_factory) -> None:
    async with db_session_factory() as session:
        findings = [
            Finding(source="manual", content_hash="case-flow-1", domain="a.example"),
            Finding(source="manual", content_hash="case-flow-2", domain="b.example"),
            Finding(source="manual", content_hash="case-flow-3", domain="c.example"),
        ]
        session.add_all(findings)
        await session.commit()
        finding_ids = [finding.id for finding in findings]

    async with api_client(db_session_factory) as client:
        case_one_res = await client.post(
            "/api/cases",
            json={"name": "Case One", "finding_ids": finding_ids[:2]},
        )
        assert case_one_res.status_code == 200
        case_one = case_one_res.json()

        case_two_res = await client.post("/api/cases", json={"name": "Case Two"})
        assert case_two_res.status_code == 200
        case_two_id = case_two_res.json()["id"]

        attach_res = await client.post(
            f"/api/cases/{case_two_id}/attach",
            json={"finding_ids": [finding_ids[2]]},
        )
        assert attach_res.status_code == 200
        assert attach_res.json()["case"]["entry_count"] == 1

        detach_res = await client.post(
            f"/api/cases/{case_one['id']}/detach",
            json={"finding_ids": [finding_ids[0]]},
        )
        assert detach_res.status_code == 200
        assert detach_res.json()["case"]["entry_count"] == 1

        merge_res = await client.post(
            "/api/cases/merge",
            json={
                "source_case_ids": [case_two_id],
                "target_case_id": case_one["id"],
                "target_comment": "Merged for a single escalation thread",
            },
        )
        assert merge_res.status_code == 200
        merged_case = merge_res.json()
        assert merged_case["entry_count"] == 2
        assert set(merged_case["finding_ids"]) == {finding_ids[1], finding_ids[2]}

        delete_res = await client.delete(f"/api/cases/{case_one['id']}")
        assert delete_res.status_code == 200
        assert delete_res.json()["detached_findings"] == 2

    async with db_session_factory() as session:
        all_findings = (
            await session.execute(select(Finding).order_by(Finding.id))
        ).scalars().all()
        assert [finding.case_id for finding in all_findings] == [None, None, None]

        cases = (await session.execute(select(Case))).scalars().all()
        assert cases == []


@pytest.mark.asyncio
async def test_whitelist_lifecycle_marks_false_positive_and_restores_finding(
    db_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_background_evaluate(_: int) -> None:
        return None

    monkeypatch.setattr("src.api.routes._background_evaluate", fake_background_evaluate)

    async with db_session_factory() as session:
        finding = Finding(
            source="google_search",
            content_hash="whitelist-flow-1",
            url="https://phish.example/login",
            domain="phish.example",
            status="new",
        )
        session.add(finding)
        await session.commit()
        finding_id = finding.id

    async with api_client(db_session_factory) as client:
        add_res = await client.post(
            "/api/whitelist",
            json={"domain": "phish.example", "finding_id": finding_id, "reason": "Benign partner"},
        )
        assert add_res.status_code == 200
        whitelist_id = add_res.json()["id"]

        duplicate_res = await client.post(
            "/api/whitelist",
            json={"domain": "phish.example"},
        )
        assert duplicate_res.status_code == 200
        assert duplicate_res.json()["status"] == "exists"

        list_res = await client.get("/api/whitelist")
        assert list_res.status_code == 200
        assert len(list_res.json()) == 1
        assert list_res.json()[0]["value"] == "phish.example"

        remove_res = await client.delete(f"/api/whitelist/{whitelist_id}")
        assert remove_res.status_code == 200
        assert "re-added as finding" in remove_res.json()["message"]

    async with db_session_factory() as session:
        original = (
            await session.execute(select(Finding).where(Finding.id == finding_id))
        ).scalar_one()
        assert original.status == "false_positive"

        whitelist_entries = (await session.execute(select(WhitelistEntry))).scalars().all()
        assert whitelist_entries == []

        findings = (
            await session.execute(select(Finding).order_by(Finding.id))
        ).scalars().all()
        assert len(findings) == 2
        restored = findings[1]
        assert restored.source == "manual"
        assert restored.domain == "phish.example"
        assert restored.status == "new"


@pytest.mark.asyncio
async def test_complaint_generator_escalation_progression(db_session_factory) -> None:
    async with db_session_factory() as session:
        findings = [
            Finding(
                source="manual",
                content_hash="esc-direct",
                domain="direct.example",
                target_type=TargetType.WEBSITE.value,
                escalation_status="none",
            ),
            Finding(
                source="manual",
                content_hash="esc-hosting",
                domain="hosted.example",
                target_type=TargetType.WEBSITE.value,
                escalation_status="direct",
            ),
            Finding(
                source="manual",
                content_hash="esc-registrar",
                domain="registered.example",
                target_type=TargetType.WEBSITE.value,
                escalation_status="hosting",
            ),
            Finding(
                source="github",
                content_hash="esc-platform",
                url="https://github.com/bad/repo",
                target_type=TargetType.PLATFORM_ACCOUNT.value,
            ),
        ]
        session.add_all(findings)
        await session.commit()

        generator = ComplaintGenerator(session)
        levels = [generator._determine_escalation_level(finding) for finding in findings]

        assert levels == ["direct", "hosting", "registrar", "platform"]


@pytest.mark.asyncio
async def test_complaint_draft_edit_send_and_history_flow(
    db_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorder: dict[str, object] = {}
    monkeypatch.setattr(
        "src.api.complaints.httpx.AsyncClient",
        lambda *args, **kwargs: FakeResendClient(recorder),
    )
    monkeypatch.setattr("src.api.complaints.settings.resend_api_key", "resend_test_key")

    async with db_session_factory() as session:
        finding = Finding(
            source="google_search",
            content_hash="complaint-flow-1",
            url="https://mirror.example/download",
            domain="mirror.example",
            status="confirmed",
            hosting_provider="Cloud Host",
        )
        entity = LegalEntity(
            name="Cloud Host",
            entity_type=LegalEntityType.HOSTING.value,
            email="abuse@cloudhost.test",
        )
        template = ComplaintTemplate(
            name="Hosting Notice",
            recipient_type=RecipientType.HOSTING.value,
            subject_template="Notice for {domains}",
            body_template="Dear {recipient_name}, please review {hosting_email}",
            claim_template="Claim {urls}",
        )
        session.add_all([finding, entity, template])
        await session.commit()
        finding_id = finding.id

    async with api_client(db_session_factory) as client:
        preview_res = await client.post(
            "/api/complaints/preview",
            json={"finding_ids": [finding_id]},
        )
        assert preview_res.status_code == 200
        preview = preview_res.json()
        assert preview["recipient_email"] == "abuse@cloudhost.test"
        assert preview["template_name"] == "Hosting Notice"

        draft_res = await client.post(
            "/api/complaints/draft",
            json={
                "finding_ids": [finding_id],
                "recipient_email": "edited@cloudhost.test",
                "customized_subject": "Edited subject",
                "customized_email_body": "<p>Edited body</p>",
                "customized_claim_text": "Edited claim",
            },
        )
        assert draft_res.status_code == 200
        draft = draft_res.json()
        assert draft["status"] == "draft"
        complaint_id = draft["id"]

        update_res = await client.patch(
            f"/api/complaints/{complaint_id}",
            json={
                "customized_email_body": "<p>Final body</p>",
                "customized_subject": "Final subject",
            },
        )
        assert update_res.status_code == 200
        assert update_res.json()["customized_subject"] == "Final subject"

        send_res = await client.post(f"/api/complaints/{complaint_id}/send")
        assert send_res.status_code == 200
        assert send_res.json()["message"] == "Complaint sent successfully"

        stored_res = await client.get(f"/api/complaints/{complaint_id}")
        assert stored_res.status_code == 200
        stored = stored_res.json()
        assert stored["status"] == "sent"
        assert stored["sent_at"] is not None

        history_res = await client.get(f"/api/findings/{finding_id}/complaints")
        assert history_res.status_code == 200
        history = history_res.json()
        assert len(history) == 1
        assert history[0]["status"] == "sent"

        sent_list_res = await client.get("/api/complaints", params={"finding_id": finding_id, "status": "sent"})
        assert sent_list_res.status_code == 200
        assert len(sent_list_res.json()) == 1

    assert recorder["url"] == "https://api.resend.com/emails"
    assert recorder["headers"]["Authorization"] == "Bearer resend_test_key"
    assert recorder["json"]["to"] == ["edited@cloudhost.test"]
    assert recorder["json"]["subject"] == "Final subject"
    assert recorder["json"]["html"] == "<p>Final body</p>"

    async with db_session_factory() as session:
        complaint = (
            await session.execute(select(Complaint).where(Complaint.id == complaint_id))
        ).scalar_one()
        assert complaint.status == "sent"
        assert complaint.sent_at is not None


@pytest.mark.asyncio
async def test_auto_draft_endpoints_create_only_missing_drafts(
    db_session_factory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("src.scheduler.jobs.async_session_factory", db_session_factory)

    async with db_session_factory() as session:
        template = ComplaintTemplate(
            name="Auto Draft Hosting",
            recipient_type=RecipientType.HOSTING.value,
            subject_template="Notice {domains}",
            body_template="Dear {recipient_name}",
            claim_template="Claim {urls}",
        )
        new_high = Finding(
            source="google_search",
            content_hash="auto-draft-1",
            domain="fresh.example",
            status="new",
            threat_level="high",
        )
        already_linked = Finding(
            source="google_search",
            content_hash="auto-draft-2",
            domain="existing.example",
            status="new",
            threat_level="critical",
        )
        single = Finding(
            source="google_search",
            content_hash="auto-draft-3",
            domain="single.example",
            status="confirmed",
            threat_level="high",
        )
        session.add_all([template, new_high, already_linked, single])
        await session.flush()

        existing_complaint = Complaint(
            status="draft",
            escalation_level="hosting",
            customized_subject="Existing",
        )
        existing_complaint.findings.append(already_linked)
        session.add(existing_complaint)
        await session.commit()
        single_id = single.id

    async with api_client(db_session_factory) as client:
        single_res = await client.post(f"/api/findings/{single_id}/auto-draft")
        assert single_res.status_code == 200
        assert single_res.json()["status"] == "draft"

        batch_res = await client.post("/api/auto-draft")
        assert batch_res.status_code == 200
        assert batch_res.json()["status"] == "ok"

    async with db_session_factory() as session:
        complaints = (
            await session.execute(
                select(Complaint).options(selectinload(Complaint.findings)).order_by(Complaint.id)
            )
        ).scalars().all()
        assert len(complaints) == 3

        linked_finding_ids = {
            complaint.id: sorted(finding.id for finding in complaint.findings)
            for complaint in complaints
        }
        all_linked = sorted(ids[0] for ids in linked_finding_ids.values())
        assert len(all_linked) == 3


@pytest.mark.asyncio
async def test_templates_and_legal_entities_endpoints_cover_crud_and_migration(
    db_session_factory,
) -> None:
    async with api_client(db_session_factory) as client:
        create_res = await client.post(
            "/api/templates",
            json={
                "name": "Registrar Template",
                "recipient_type": "registrar",
                "subject_template": "Notice {domains}",
                "body_template": "Dear {recipient_name}",
                "claim_template": "Claim body",
            },
        )
        assert create_res.status_code == 200
        created = create_res.json()
        template_id = created["id"]
        assert "registrar" in created["variables_schema"]

        duplicate_res = await client.post(
            "/api/templates",
            json={"name": "Registrar Template"},
        )
        assert duplicate_res.status_code == 400

        list_res = await client.get("/api/templates", params={"recipient_type": "registrar"})
        assert list_res.status_code == 200
        assert len(list_res.json()) == 1

        suggest_res = await client.get("/api/templates/suggest", params={"source": "google_search"})
        assert suggest_res.status_code == 200
        assert suggest_res.json()["suggested_recipient_type"] == "hosting"
        assert suggest_res.json()["template"] is None

        update_res = await client.put(
            f"/api/templates/{template_id}",
            json={"body_template": "Dear {recipient_name} {registrar_email}"},
        )
        assert update_res.status_code == 200

        migrate_res = await client.post("/api/templates/migrate-placeholders", params={"apply": True})
        assert migrate_res.status_code == 200
        assert migrate_res.json()["status"] == "ok"

        delete_res = await client.delete(f"/api/templates/{template_id}")
        assert delete_res.status_code == 200

    async with db_session_factory() as session:
        entities = [
            LegalEntity(
                name="Alpha Host",
                entity_type=LegalEntityType.HOSTING.value,
                email="abuse@alpha.test",
            ),
            LegalEntity(
                name="Beta Registrar",
                entity_type=LegalEntityType.REGISTRAR.value,
                email="abuse@beta.test",
            ),
        ]
        session.add_all(entities)
        await session.commit()

    async with api_client(db_session_factory) as client:
        legal_res = await client.get("/api/legal-entities", params={"entity_type": "hosting"})
        assert legal_res.status_code == 200
        payload = legal_res.json()
        assert len(payload) == 1
        assert payload[0]["name"] == "Alpha Host"
