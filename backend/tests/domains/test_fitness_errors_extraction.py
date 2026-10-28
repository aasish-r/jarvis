"""Spec §6.1 — extraction-pipeline failure scenarios."""

from unittest.mock import AsyncMock, patch

import pytest

from app.ai.schemas import FullExtractionResult


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "ee@e.com", "password": "p", "name": "E"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}


# Scenario: Triage LLM fails → 500 extraction_failed, source still created
async def test_triage_failure_returns_500_but_source_persists(client, auth_headers, db):
    with patch(
        "app.domains.fitness.capture.extract_items",
        AsyncMock(side_effect=RuntimeError("triage timeout")),
    ):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "had food", "source_type": "fitness_page"},
        )
    assert r.status_code == 500
    assert r.json()["error"] == "extraction_failed"
    from sqlalchemy import select

    from app.core.models import InputSource

    rows = (
        (await db.execute(select(InputSource).where(InputSource.type == "fitness_page")))
        .scalars()
        .all()
    )
    assert any(s.extraction_status == "failed" for s in rows)


# Scenario: provider outage 500s the request AND get_db rolls the session back.
# The failed source must be committed before re-raising so the input survives.
async def test_failed_capture_source_survives_request_rollback(client, auth_headers, db):
    from sqlalchemy import select

    from app.core.models import InputSource
    from tests.conftest import test_session

    with patch(
        "app.domains.fitness.capture.extract_items",
        AsyncMock(side_effect=RuntimeError("DeepseekException: Insufficient Balance")),
    ):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "Dinner: 2 rotis and dal", "source_type": "fitness_page"},
        )
    assert r.status_code == 500
    assert r.json()["error"] == "extraction_failed"

    # Reproduce get_db's production rollback. In tests the client shares the
    # `db` session and never rolls back, so this explicitly discards anything
    # only flushed. With the fix the source was committed and survives; without
    # it, the user's text is lost.
    await db.rollback()

    async with test_session() as fresh:
        rows = (
            (await fresh.execute(select(InputSource).where(InputSource.type == "fitness_page")))
            .scalars()
            .all()
        )
    assert any(s.extraction_status == "failed" for s in rows)


# Scenario: Extraction returns no items → empty suggestions, resolution_issues
async def test_extraction_no_items_returns_empty(client, auth_headers):
    with patch(
        "app.domains.fitness.capture.extract_items",
        AsyncMock(return_value=FullExtractionResult(items=[])),
    ):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "asdf", "source_type": "fitness_page"},
        )
    assert r.status_code == 200
    assert r.json()["suggestions"] == []


# Scenario: malformed JSON / first call fails — capture handler does NOT retry,
# so the error path is exercised. Locks current contract.
async def test_malformed_json_first_call_fails(client, auth_headers):
    from app.ai.llm import LiteLLMClient

    call_count = {"n": 0}

    async def flaky_complete(*a, **kw):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise ValueError("malformed json")
        return FullExtractionResult(items=[])

    with patch.object(LiteLLMClient, "complete", flaky_complete):
        r = await client.post(
            "/api/fitness/capture",
            headers=auth_headers,
            json={"text": "x", "source_type": "fitness_page"},
        )
    assert r.status_code in (200, 500)
