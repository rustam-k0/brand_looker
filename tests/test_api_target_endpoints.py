"""API contract tests for target evaluation endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from src.api.routes import app, get_db
from src.storage.models import (
    Finding,
    TargetEvaluationRun,
    TargetMetadataVersion,
    TargetUrl,
    TargetUrlObservation,
)


@pytest.mark.asyncio
async def test_target_history_endpoints_return_expected_shapes(
    db_session_factory,
    tmp_path: Path,
) -> None:
    screenshot = tmp_path / "sample.png"
    screenshot.write_bytes(b"png")

    async with db_session_factory() as session:
        finding = Finding(
            source="manual",
            content_hash="api-target-1",
            status="confirmed",
            url="https://example.com",
            domain="example.com",
        )
        session.add(finding)
        await session.flush()

        run = TargetEvaluationRun(
            finding_id=finding.id,
            target_url="https://example.com",
            final_url="https://example.com",
            is_available=True,
            availability_reason="ok",
            http_status=200,
            rendered_text_hash="abc",
            main_page_changed=True,
            screenshot_path=str(screenshot),
        )
        session.add(run)
        await session.flush()

        version = TargetMetadataVersion(
            finding_id=finding.id,
            whois_json='{"registrar":"Demo"}',
            domain_registrar="Demo",
            hosting_provider="Hosting",
            resolved_ip="1.1.1.1",
            asn="AS13335",
            as_org="Cloudflare",
            snapshot_hash="snap",
            is_current=True,
        )
        session.add(version)
        await session.flush()

        target_url = TargetUrl(
            finding_id=finding.id,
            url="https://example.com/download",
            normalized_url="https://example.com/download",
            is_active=True,
        )
        session.add(target_url)
        await session.flush()

        observation = TargetUrlObservation(
            target_url_id=target_url.id,
            source_page_url="https://example.com",
            anchor_text="Download",
            dom_selector="a.download",
            context_snippet="Download now",
            method="deterministic",
        )
        session.add(observation)
        await session.commit()

    async def override_get_db():
        async with db_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            runs_res = await client.get(f"/api/findings/{finding.id}/target-evaluations")
            assert runs_res.status_code == 200
            runs_payload = runs_res.json()
            assert len(runs_payload) == 1
            assert runs_payload[0]["is_available"] is True
            assert runs_payload[0]["screenshot_path"] == str(screenshot)

            meta_res = await client.get(f"/api/findings/{finding.id}/target-metadata-history")
            assert meta_res.status_code == 200
            meta_payload = meta_res.json()
            assert len(meta_payload) == 1
            assert meta_payload[0]["domain_registrar"] == "Demo"
            assert meta_payload[0]["whois_json"]["registrar"] == "Demo"

            urls_res = await client.get(f"/api/findings/{finding.id}/target-urls")
            assert urls_res.status_code == 200
            urls_payload = urls_res.json()
            assert len(urls_payload) == 1
            assert urls_payload[0]["url"] == "https://example.com/download"
            assert len(urls_payload[0]["observations"]) == 1
            assert urls_payload[0]["observations"][0]["method"] == "deterministic"

            screenshot_res = await client.get(
                f"/api/findings/{finding.id}/target-screenshots/{run.id}"
            )
            assert screenshot_res.status_code == 200
            assert screenshot_res.content == b"png"
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_manual_target_evaluation_trigger_endpoint(db_session_factory, monkeypatch) -> None:
    async def override_get_db():
        async with db_session_factory() as session:
            yield session

    async def fake_run(*, finding_ids=None, limit=None):
        assert finding_ids == [1, 2]
        assert limit == 10
        return {
            "total": 2,
            "succeeded": 2,
            "failed": 0,
            "available": 1,
            "unavailable": 1,
        }

    monkeypatch.setattr("src.api.routes.evaluate_confirmed_targets", fake_run)
    app.dependency_overrides[get_db] = override_get_db

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/target-evaluations/run",
                json={"finding_ids": [1, 2], "limit": 10},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["status"] == "ok"
            assert payload["summary"]["succeeded"] == 2
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_metadata_backfill_endpoint(db_session_factory, monkeypatch) -> None:
    async def override_get_db():
        async with db_session_factory() as session:
            yield session

    async def fake_backfill(*, finding_ids=None, limit=None):
        assert finding_ids == [11, 12]
        assert limit == 50
        return {
            "total": 2,
            "updated": 2,
            "skipped": 0,
            "failed": 0,
        }

    monkeypatch.setattr("src.api.routes.backfill_finding_metadata", fake_backfill)
    app.dependency_overrides[get_db] = override_get_db

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post(
                "/api/target-metadata/backfill",
                json={"finding_ids": [11, 12], "limit": 50},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["status"] == "ok"
            assert payload["summary"]["updated"] == 2
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_update_finding_accepts_structured_target_urls_payload(db_session_factory) -> None:
    async with db_session_factory() as session:
        finding = Finding(
            source="manual",
            content_hash="api-target-structured",
            status="confirmed",
            url="https://example.com",
            domain="example.com",
        )
        session.add(finding)
        await session.commit()
        finding_id = finding.id

    async def override_get_db():
        async with db_session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            payload = {
                "target_urls": [
                    {
                        "url": "https://example.com/download",
                        "source_page_url": "https://example.com",
                        "anchor_text": "Download",
                        "dom_selector": "a.download",
                        "context_snippet": "Download now",
                        "method": "ui_manual",
                    }
                ]
            }
            update_res = await client.patch(f"/api/findings/{finding_id}", json=payload)
            assert update_res.status_code == 200
            updated = update_res.json()
            assert updated["target_urls"] == ["https://example.com/download"]
            assert updated["target_url_items"][0]["url"] == "https://example.com/download"

            urls_res = await client.get(f"/api/findings/{finding_id}/target-urls")
            assert urls_res.status_code == 200
            urls_payload = urls_res.json()
            assert len(urls_payload) == 1
            assert urls_payload[0]["normalized_url"] == "https://example.com/download"
            assert urls_payload[0]["observations"][0]["source_page_url"] == "https://example.com"
            assert urls_payload[0]["observations"][0]["method"] == "ui_manual"
    finally:
        app.dependency_overrides.clear()
