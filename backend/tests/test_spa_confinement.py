"""The SPA fallback must only ever serve files inside the static root.

HTTP clients normalise dot segments and encoded slashes before sending, so
these tests call the ASGI app with a hand-built scope: `path` is what the server
hands Starlette after percent-decoding, exactly as uvicorn does.
"""

import sys
from pathlib import Path
from urllib.parse import unquote

import pytest
from fastapi import FastAPI

from app.spa import REVALIDATE_CACHE, mount_spa

INDEX_HTML = "<!doctype html><html><body>SPA-INDEX</body></html>"
SECRET = "OUTSIDE-SECRET"


@pytest.fixture
def layout(tmp_path: Path) -> tuple[Path, Path]:
    build = tmp_path / "srv" / "static"
    (build / "assets" / "nested").mkdir(parents=True)
    (build / "index.html").write_text(INDEX_HTML)
    (build / "assets" / "nested" / "chunk-abc.js").write_text("console.log('nested')")
    (build / "icons").mkdir()
    (build / "icons" / "app.svg").write_text("<svg/>")
    secret = tmp_path / "secret.txt"
    secret.write_text(SECRET)
    return build, secret


@pytest.fixture
def app(layout: tuple[Path, Path]) -> FastAPI:
    app = FastAPI()
    mount_spa(app, layout[0])
    return app


async def _get(app: FastAPI, raw: str) -> tuple[int, dict[str, str], str]:
    """Send a GET whose raw path reaches the app without client normalisation."""
    raw_path = raw.encode("latin-1")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": unquote(raw),
        "raw_path": raw_path,
        "root_path": "",
        "query_string": b"",
        "headers": [(b"host", b"test")],
        "client": ("127.0.0.1", 1234),
        "server": ("test", 80),
    }
    status = 0
    headers: dict[str, str] = {}
    body = b""

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        nonlocal status, headers, body
        if message["type"] == "http.response.start":
            status = message["status"]
            headers = {k.decode().lower(): v.decode() for k, v in message["headers"]}
        elif message["type"] == "http.response.body":
            body += message.get("body", b"")

    await app(scope, receive, send)
    return status, headers, body.decode("utf-8", errors="replace")


# The secret sits two levels above the static root. `{abs}` is its absolute
# path minus the filesystem anchor (`/` on POSIX, `C:\` on Windows), so the
# leading `/` the template adds makes it absolute again on either OS.
_TRAVERSAL_PATHS = [
    "/../../secret.txt",
    "/%2e%2e/%2e%2e/secret.txt",
    "/..%2f..%2fsecret.txt",
    "/%2e%2e%2f%2e%2e%2fsecret.txt",
    "/icons/%2e%2e/%2e%2e/%2e%2e/secret.txt",
    "/%252e%252e/%252e%252e/secret.txt",
    "/..%5c..%5csecret.txt",
    "/%2e%2e%5c%2e%2e%5csecret.txt",
    "//{abs}",
    "/%2f{abs}",
]


@pytest.mark.parametrize("template", _TRAVERSAL_PATHS)
async def test_traversal_never_serves_files_outside_the_static_root(app, layout, template):
    _, secret = layout
    raw = template.format(abs=secret.relative_to(secret.anchor).as_posix())

    status, _, text = await _get(app, raw)

    assert SECRET not in text
    # Outside paths fall through to the app shell like any unknown route.
    assert status == 200
    assert "SPA-INDEX" in text


@pytest.mark.skipif(sys.platform != "win32", reason="drive letters exist only on Windows")
async def test_drive_letter_path_never_escapes_the_static_root(app, layout):
    _, secret = layout

    status, _, text = await _get(app, f"/{secret.as_posix()}")

    assert SECRET not in text
    assert "SPA-INDEX" in text


async def test_symlink_out_of_the_static_root_is_not_followed(app, layout):
    build, secret = layout
    link = build / "leak.txt"
    try:
        link.symlink_to(secret)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks unavailable on this host")

    _, _, text = await _get(app, "/leak.txt")

    assert SECRET not in text
    assert "SPA-INDEX" in text


async def test_nul_byte_falls_back_to_index(app):
    status, _, text = await _get(app, "/index.html%00.js")

    assert status == 200
    assert "SPA-INDEX" in text


async def test_nested_root_file_still_serves(app):
    status, headers, text = await _get(app, "/icons/app.svg")

    assert status == 200
    assert text == "<svg/>"
    assert headers["content-type"].startswith("image/svg")


async def test_nested_hashed_asset_still_serves(app):
    status, _, text = await _get(app, "/assets/nested/chunk-abc.js")

    assert status == 200
    assert text == "console.log('nested')"


async def test_unknown_app_route_still_serves_index(app):
    status, headers, text = await _get(app, "/goals/42")

    assert status == 200
    assert "SPA-INDEX" in text
    assert headers["cache-control"] == REVALIDATE_CACHE
