"""Serve the built single-page app from the FastAPI backend.

The production image copies the Vite build to `backend/static`. Cache policy is
the whole point of this module:

- `/assets/*` filenames are content-hashed by Vite, so a URL's bytes never
  change and may be cached for a year.
- `index.html` names the current hashed bundle (and `sw.js` controls client
  updates), so both must revalidate on every load — that is what makes a deploy
  visible immediately.
- Fonts and other root files have stable, unhashed URLs: cache them, but for
  less time than the hashed assets.

Client-side routes (`/tasks`, `/goals/<id>`, …) don't exist on disk, so any
unknown non-API GET falls back to `index.html` for React Router to resolve.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

IMMUTABLE_CACHE = "public, max-age=31536000, immutable"
REVALIDATE_CACHE = "no-cache"
FONT_CACHE = "public, max-age=604800"
STATIC_FILE_CACHE = "public, max-age=86400"

# Entry points that must never be served from a stale cache.
_REVALIDATED_FILES = frozenset({"index.html", "sw.js"})

# StaticFiles guesses MIME types from the host's mime database, which does not
# know every font type (production served .woff2 as text/plain).
_FONT_CONTENT_TYPES = {
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
}


class _CachedStaticFiles(StaticFiles):
    """StaticFiles that stamps an explicit cache policy (and optional MIME type)."""

    def __init__(
        self,
        *,
        directory: str | Path,
        cache_control: str,
        content_types: dict[str, str] | None = None,
    ) -> None:
        super().__init__(directory=directory)
        self.cache_control = cache_control
        self.content_types = content_types or {}

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        # 304 carries no body but should still reassert the policy.
        if response.status_code in (200, 304):
            response.headers["Cache-Control"] = self.cache_control
            content_type = self.content_types.get(Path(path).suffix.lower())
            if content_type:
                response.headers["Content-Type"] = content_type
        return response


def mount_spa(app: FastAPI, static_dir: str | Path) -> None:
    """Mount the SPA build and its index.html fallback onto `app`.

    Call this after the API routers so the catch-all fallback is matched last.
    """
    static_dir = Path(static_dir)
    index_html = static_dir / "index.html"
    if not index_html.is_file():
        # Serving every route a JSON 404 is worse than failing the deploy's
        # health check; a static dir without a build is a broken image.
        raise RuntimeError(f"SPA build is missing {index_html}")
    static_root = static_dir.resolve()

    app.mount(
        "/assets",
        _CachedStaticFiles(
            directory=static_dir / "assets",
            cache_control=IMMUTABLE_CACHE,
        ),
        name="spa-assets",
    )

    fonts_dir = static_dir / "fonts"
    if fonts_dir.is_dir():
        app.mount(
            "/fonts",
            _CachedStaticFiles(
                directory=fonts_dir,
                cache_control=FONT_CACHE,
                content_types=_FONT_CONTENT_TYPES,
            ),
            name="spa-fonts",
        )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str) -> Response:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        # Mounted above when present; a request reaching here for one means the
        # build is incomplete. Never answer a static URL with index.html.
        if full_path.startswith(("assets/", "fonts/")):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = _file_inside(static_root, full_path)
        if candidate is not None:
            cache_control = (
                REVALIDATE_CACHE if full_path in _REVALIDATED_FILES else STATIC_FILE_CACHE
            )
            return FileResponse(candidate, headers={"Cache-Control": cache_control})
        return FileResponse(index_html, headers={"Cache-Control": REVALIDATE_CACHE})


def _file_inside(root: Path, request_path: str) -> Path | None:
    """Return the regular file `request_path` names under `root`, else None.

    `request_path` is the percent-decoded URL path, so it may hold dot segments,
    an absolute path, a drive letter or backslashes. Only a path that resolves
    (symlinks included) to a regular file inside `root` is served; anything
    else falls through to the app shell like any other unknown route.
    """
    if not request_path or "\x00" in request_path or "\\" in request_path:
        return None
    try:
        candidate = (root / request_path).resolve()
    except (OSError, ValueError):
        return None
    if candidate == root or not candidate.is_relative_to(root):
        return None
    return candidate if candidate.is_file() else None
