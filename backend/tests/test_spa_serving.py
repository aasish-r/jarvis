"""Tests for the SPA static-serving helper (`app/spa.py`).

The production SPA lives in `backend/static`, which only exists in the built
image, so these tests mount the helper against a temporary fake build instead
of importing `app.main`.
"""

from pathlib import Path

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.spa import (
    FONT_CACHE,
    IMMUTABLE_CACHE,
    REVALIDATE_CACHE,
    STATIC_FILE_CACHE,
    mount_spa,
)

INDEX_HTML = "<!doctype html><html><body>SPA-INDEX</body></html>"


@pytest.fixture
def static_dir(tmp_path: Path) -> Path:
    build = tmp_path / "static"
    (build / "assets").mkdir(parents=True)
    (build / "fonts").mkdir()
    (build / "index.html").write_text(INDEX_HTML)
    (build / "assets" / "index-abc123.js").write_text("console.log('asset')")
    (build / "fonts" / "Inter.woff2").write_bytes(b"wOF2")
    (build / "favicon.svg").write_text("<svg/>")
    (build / "sw.js").write_text("self.addEventListener('install', () => {})")
    return build


@pytest.fixture
async def spa_client(static_dir: Path):
    app = FastAPI()
    mount_spa(app, static_dir)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


async def test_hashed_assets_are_immutable(spa_client: AsyncClient):
    response = await spa_client.get("/assets/index-abc123.js")

    assert response.status_code == 200
    assert response.text == "console.log('asset')"
    assert response.headers["cache-control"] == IMMUTABLE_CACHE


async def test_missing_asset_is_404_not_index_fallback(spa_client: AsyncClient):
    response = await spa_client.get("/assets/missing-xyz.js")

    assert response.status_code == 404
    assert "SPA-INDEX" not in response.text


async def test_root_serves_revalidated_index(spa_client: AsyncClient):
    response = await spa_client.get("/")

    assert response.status_code == 200
    assert "SPA-INDEX" in response.text
    assert response.headers["cache-control"] == REVALIDATE_CACHE
    assert response.headers["content-type"].startswith("text/html")
    # Revalidation relies on the ETag that FileResponse derives from the file.
    assert "etag" in response.headers


async def test_client_route_falls_back_to_revalidated_index(spa_client: AsyncClient):
    response = await spa_client.get("/tasks?view=board")

    assert response.status_code == 200
    assert "SPA-INDEX" in response.text
    assert response.headers["cache-control"] == REVALIDATE_CACHE


async def test_explicit_index_html_is_revalidated(spa_client: AsyncClient):
    response = await spa_client.get("/index.html")

    assert response.status_code == 200
    assert response.headers["cache-control"] == REVALIDATE_CACHE


async def test_service_worker_is_revalidated(spa_client: AsyncClient):
    response = await spa_client.get("/sw.js")

    assert response.status_code == 200
    assert response.headers["cache-control"] == REVALIDATE_CACHE
    assert "javascript" in response.headers["content-type"]


async def test_root_files_get_a_short_cache(spa_client: AsyncClient):
    response = await spa_client.get("/favicon.svg")

    assert response.status_code == 200
    assert response.headers["cache-control"] == STATIC_FILE_CACHE
    assert response.headers["content-type"].startswith("image/svg")


async def test_fonts_get_font_mime_and_cache(spa_client: AsyncClient):
    response = await spa_client.get("/fonts/Inter.woff2")

    assert response.status_code == 200
    assert response.headers["content-type"] == "font/woff2"
    assert response.headers["cache-control"] == FONT_CACHE


async def test_missing_font_is_404_not_index_fallback(spa_client: AsyncClient):
    response = await spa_client.get("/fonts/missing.woff2")

    assert response.status_code == 404
    assert "SPA-INDEX" not in response.text


async def test_api_routes_are_not_swallowed_by_the_fallback(spa_client: AsyncClient):
    response = await spa_client.get("/api/does-not-exist")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")


def test_mount_requires_an_index(tmp_path: Path):
    # A static dir without a build should fail at startup, not serve JSON 404s
    # for every client route.
    (tmp_path / "assets").mkdir()

    with pytest.raises(RuntimeError, match="index.html"):
        mount_spa(FastAPI(), tmp_path)
