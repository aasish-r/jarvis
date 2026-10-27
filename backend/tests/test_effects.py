"""Tests for request-scoped data effects and the publishing middleware."""

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from httpx import ASGITransport, AsyncClient

from app.core.effects import (
    EffectResource,
    begin_effects,
    current_effects,
    drain_effects,
    emit_effect,
    write_effect,
)
from app.core.effects_middleware import EFFECTS_HEADER, EffectsMiddleware


def test_collector_dedupes_and_drains():
    begin_effects()
    write_effect(EffectResource.day_plan, "2026-09-16")
    write_effect(EffectResource.day_plan, "2026-09-16")
    write_effect(EffectResource.tasks)
    assert current_effects() == ["dayPlan:2026-09-16", "tasks"]
    assert drain_effects() == ["dayPlan:2026-09-16", "tasks"]
    assert current_effects() == []


def test_emit_without_begin_is_safe():
    drain_effects()
    write_effect(EffectResource.goals)
    assert current_effects() == ["goals"]


def test_unknown_token_cannot_be_constructed():
    with pytest.raises(ValueError):
        EffectResource("bogus")


def test_emit_effect_accepts_the_typed_resource():
    drain_effects()
    emit_effect(EffectResource.tasks)
    assert current_effects() == ["tasks"]


def _test_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(EffectsMiddleware)

    @app.get("/write")
    async def write():
        write_effect(EffectResource.day_plan, "2026-09-16")
        write_effect(EffectResource.tasks)
        return {"ok": True}

    @app.get("/boom")
    async def boom():
        write_effect(EffectResource.day_plan)
        raise HTTPException(status_code=500, detail="nope")

    @app.get("/stream")
    async def stream():
        write_effect(EffectResource.day_plan)

        async def gen():
            yield b"data: hi\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    return app


@pytest.mark.asyncio
async def test_header_present_on_success():
    transport = ASGITransport(app=_test_app())
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        res = await c.get("/write")
    assert res.status_code == 200
    assert res.headers[EFFECTS_HEADER] == "dayPlan:2026-09-16,tasks"


@pytest.mark.asyncio
async def test_no_header_on_error():
    transport = ASGITransport(app=_test_app())
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        res = await c.get("/boom")
    assert res.status_code == 500
    assert EFFECTS_HEADER not in res.headers


@pytest.mark.asyncio
async def test_streaming_is_left_to_the_generator():
    transport = ASGITransport(app=_test_app())
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        res = await c.get("/stream")
    assert res.status_code == 200
    assert EFFECTS_HEADER not in res.headers
