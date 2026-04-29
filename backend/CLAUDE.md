# Jarvis Backend

## Running
    cd backend && source venv/bin/activate
    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
    # or from root: make dev-backend

## Architecture
    app/
      core/           Shared infra: auth, DB, base models
      domains/        Each domain owns models, service, router, schemas
        goals/
        tasks/
        fitness/
        nutrition/
        sleep/
        mental/
        events/
        audit/
      ai/             AI layer — sits above all domains

## Adding a New Domain
1. Create folder in app/domains/<name>/
2. Add models.py (SQLAlchemy), schemas.py (Pydantic), service.py, router.py
3. Register router in app/main.py
4. Generate migration: alembic revision --autogenerate -m "add <name> domain"
5. Run migration: alembic upgrade head (or: make db-migrate)
6. Add tests in tests/domains/test_<name>.py

## Domain Rules
- Each domain owns its models, service, router, schemas
- Domains CAN READ each other's data (for insights)
- Domains NEVER WRITE to each other — all writes through own service
- AI layer (app/ai/) reads/writes across domains via their services

## Conventions
- Models: SQLAlchemy declarative, UUID primary keys, always include user_id
- Routers: thin — validate input, call service, return response
- Services: all business logic lives here
- Pydantic schemas for request/response (not SQLAlchemy models directly)
- Async everywhere — use async def for routes and services
- Config via pydantic-settings (app/config.py reads .env)

## AI Services
- All LLM calls through app/ai/llm.py (LiteLLMClient)
- Extraction schemas in app/ai/schemas.py (Pydantic models)
- Never import litellm directly — use the abstraction

## Testing
    pytest                    # run all
    pytest tests/test_auth.py # run specific
    pytest -x                 # stop on first failure
- Use fixtures for DB session, test user, auth token
- Tests use in-memory SQLite (sqlite:///:memory:)

## Style
- Formatter/linter: ruff
- Config in pyproject.toml
- Run: ruff check . && ruff format .