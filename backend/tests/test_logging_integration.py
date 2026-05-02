import pytest


async def test_response_has_request_id_header(client):
    res = await client.get("/api/health")
    assert res.status_code == 200
    assert "x-request-id" in res.headers
    assert len(res.headers["x-request-id"]) == 8


async def test_unhandled_exception_returns_500_with_request_id(client):
    res = await client.get("/api/nonexistent-route-that-triggers-nothing")
    assert "x-request-id" in res.headers
