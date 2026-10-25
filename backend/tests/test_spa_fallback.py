"""Tests for the SPA index-fallback behavior in main.py.

The production build places a `static/` directory next to `app/` containing the
Vite bundle. React Router owns arbitrary client-side paths (`/tasks`,
`/goals/<id>`, etc.), so the backend must serve `index.html` for any non-API,
non-asset GET — otherwise a hard reload or deep link returns a JSON 404 and the
app never boots.
"""

import shutil
from importlib import reload
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
async def spa_client():
    # Build a minimal SPA bundle at the path main.py looks for it.
    static_dir = Path(__file__).parent.parent / "static"
    created = not static_dir.exists()
    (static_dir / "assets").mkdir(parents=True, exist_ok=True)
    (static_dir / "index.html").write_text("<!doctype html><html><body>SPA-INDEX</body></html>")
    (static_dir / "assets" / "index.js").write_text("console.log('asset')")
    (static_dir / "favicon.svg").write_text("<svg/>")

    import app.main as main_module

    # Everything else imports `app` from this module (conftest's client fixture
    # serves that instance). `reload` rebinds the module attribute, so restore it
    # afterwards — otherwise a later test that does `from app.main import app`
    # inside its body would override dependencies on an app nothing serves.
    original_app = main_module.app
    reload(main_module)
    try:
        transport = ASGITransport(app=main_module.app)
        async with AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
    finally:
        if created:
            shutil.rmtree(static_dir)
        reload(main_module)
        main_module.app = original_app


async def test_spa_fallback_serves_index_for_unknown_path(spa_client):
    response = await spa_client.get("/tasks")
    assert response.status_code == 200
    assert "SPA-INDEX" in response.text


async def test_spa_fallback_serves_index_for_query_string(spa_client):
    response = await spa_client.get("/tasks?view=board")
    assert response.status_code == 200
    assert "SPA-INDEX" in response.text


async def test_spa_fallback_serves_real_files(spa_client):
    response = await spa_client.get("/favicon.svg")
    assert response.status_code == 200
    assert "<svg" in response.text


async def test_spa_fallback_api_routes_return_json_404(spa_client):
    response = await spa_client.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")


async def test_spa_fallback_api_health_still_works(spa_client):
    response = await spa_client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
