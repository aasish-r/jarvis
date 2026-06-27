# syntax=docker/dockerfile:1.7
FROM node:20-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci --prefer-offline --no-audit --fund=false
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY backend/pyproject.toml ./
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install .
COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
COPY --from=frontend-build /app/frontend/dist ./static
COPY mobile ./static/mobile

RUN mkdir -p /data
ENV DATABASE_URL=sqlite+aiosqlite:///data/jarvis.db
EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
