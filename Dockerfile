# syntax=docker/dockerfile:1.7
FROM node:24-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci --prefer-offline --no-audit --fund=false
COPY frontend/ ./
RUN npm run build

# Dependencies come from backend/uv.lock — the exact set CI tests — instead of
# being re-resolved at build time. `pip install .` used to resolve every range
# fresh, so an image could ship a dependency CI never saw: on 2026-10-21 staging
# picked up litellm 1.106.1, whose tool path needs the optional `mcp` extra, and
# every assistant turn failed. `--locked` also fails the build when the lockfile
# drifts from pyproject.toml, so the image cannot silently diverge from CI.
FROM python:3.12-slim AS backend-deps
WORKDIR /app
# Pinned: the uv that writes uv.lock installs it. Bump together with the lock.
RUN pip install --no-cache-dir uv==0.9.18
# Ship bytecode, not just sources: the container is recreated on every deploy,
# so without .pyc files each boot byte-compiles every dependency twice
# (`alembic upgrade head`, then uvicorn) on a small VM before /api/health answers.
ENV UV_COMPILE_BYTECODE=1
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim
WORKDIR /app
COPY --from=backend-deps /app/.venv /app/.venv
COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
RUN /app/.venv/bin/python -m compileall -q -j 0 app alembic
COPY --from=frontend-build /app/frontend/dist ./static
COPY mobile ./static/mobile

RUN mkdir -p /data
# The project is not pip-installed: it runs from /app, and every dependency
# binary (alembic, uvicorn) comes from the lockfile venv.
# Four slashes = absolute /data/jarvis.db. Three slashes would make the app's
# path relative to /app, while alembic.ini migrates /data/jarvis.db — the app and
# its migrations would silently use different databases.
ENV PATH="/app/.venv/bin:$PATH" \
    DATABASE_URL=sqlite+aiosqlite:////data/jarvis.db
EXPOSE 8000

# The commit this image was built from, reported by /api/health. Declared last so
# a new sha only rebuilds this one layer; _deploy-env.yml passes it as a build arg.
ARG GIT_SHA=unknown
ENV GIT_SHA=$GIT_SHA

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
