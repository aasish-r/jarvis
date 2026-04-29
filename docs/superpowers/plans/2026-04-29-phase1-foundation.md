# Phase 1: Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the complete project skeleton — backend (FastAPI), frontend (React), auth, all 11 DB tables, LLM abstraction, Makefile, CLAUDE.md files, and Docker production build.

**Architecture:** Domain-based monorepo. Backend uses FastAPI with domain modules (goals, tasks, fitness, nutrition, sleep, mental, events, audit) each owning models/service/router/schemas. Shared infra in `core/`. AI layer sits above domains. Frontend is React/Vite/Tailwind/Shadcn with 3-panel layout. SQLite via SQLAlchemy, Alembic migrations, LiteLLM for LLM abstraction.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic, LiteLLM, bcrypt, PyJWT, Pydantic v2, React 18, TypeScript, Vite, Tailwind CSS, Shadcn/ui, Vitest, pytest, ruff

---

## File Map

### Root
- `CLAUDE.md` — root AI onboarding doc
- `Makefile` — command interface (setup, dev, test, lint, format, db-migrate, db-reset)
- `.env.example` — env vars template
- `.gitignore` — Python, Node, SQLite, IDE files

### Backend
- `backend/CLAUDE.md` — backend conventions
- `backend/pyproject.toml` — deps + ruff config
- `backend/alembic.ini` — Alembic config
- `backend/alembic/env.py` — Alembic migration env
- `backend/alembic/versions/` — migration files
- `backend/app/__init__.py`
- `backend/app/main.py` — FastAPI app, CORS, router registration
- `backend/app/config.py` — pydantic-settings config
- `backend/app/core/__init__.py`
- `backend/app/core/db.py` — engine, session factory, Base
- `backend/app/core/models.py` — User, InputSource models
- `backend/app/core/auth/__init__.py`
- `backend/app/core/auth/router.py` — /api/auth/* routes
- `backend/app/core/auth/service.py` — bcrypt + JWT logic
- `backend/app/core/auth/dependencies.py` — get_current_user
- `backend/app/core/auth/schemas.py` — auth request/response Pydantic models
- `backend/app/domains/__init__.py`
- `backend/app/domains/goals/` — models, schemas, service, router
- `backend/app/domains/tasks/` — models, schemas, service, router
- `backend/app/domains/fitness/` — models, schemas, service, router
- `backend/app/domains/nutrition/` — models, schemas, service, router
- `backend/app/domains/sleep/` — models, schemas, service, router
- `backend/app/domains/mental/` — models, schemas, service, router
- `backend/app/domains/events/` — models, schemas, service, router
- `backend/app/domains/audit/` — models, schemas, service, router
- `backend/app/ai/__init__.py`
- `backend/app/ai/llm.py` — LiteLLM abstraction
- `backend/app/ai/schemas.py` — LLM output Pydantic models (stub)
- `backend/app/ai/extraction.py` — extraction engine (stub)
- `backend/tests/conftest.py` — fixtures
- `backend/tests/test_auth.py` — auth tests
- `backend/tests/domains/` — domain tests

### Frontend
- `frontend/CLAUDE.md` — frontend conventions
- `frontend/package.json`
- `frontend/tsconfig.json`
- `frontend/vite.config.ts`
- `frontend/tailwind.config.js`
- `frontend/postcss.config.js`
- `frontend/eslint.config.js`
- `frontend/.prettierrc`
- `frontend/index.html`
- `frontend/src/main.tsx`
- `frontend/src/App.tsx`
- `frontend/src/api/client.ts` — axios client with JWT
- `frontend/src/hooks/useAuth.ts`
- `frontend/src/layouts/AppLayout.tsx` — 3-panel layout
- `frontend/src/pages/Login.tsx`
- `frontend/src/pages/Register.tsx`
- `frontend/src/pages/Dashboard.tsx` — placeholder
- `frontend/src/pages/Journal.tsx` — placeholder
- `frontend/src/pages/Goals.tsx` — placeholder
- `frontend/src/components/ProtectedRoute.tsx`
- `frontend/src/__tests__/App.test.tsx`

### Docker (prod)
- `Dockerfile`
- `docker-compose.yml`

---

## Task 1: Project Scaffolding & Root Files

**Files:**
- Create: `CLAUDE.md`, `Makefile`, `.env.example`, `.gitignore`

- [ ] **Step 1: Create .gitignore**

```gitignore
# Python
__pycache__/
*.py[cod]
*.egg-info/
dist/
build/
venv/
.venv/
*.egg

# Node
node_modules/
frontend/dist/

# IDE
.idea/
.vscode/
*.swp
*.swo

# Environment
.env
.env.local

# Database
data/
*.db

# OS
.DS_Store
Thumbs.db

# Alembic
alembic/versions/__pycache__/
```

- [ ] **Step 2: Create .env.example**

```
# Copy to .env and fill in values
DATABASE_URL=sqlite:///data/jarvis.db
LLM_MODEL=deepseek/deepseek-chat
LLM_API_KEY=
JWT_SECRET=change-me-to-a-random-string
```

- [ ] **Step 3: Create Makefile**

```makefile
.PHONY: setup dev dev-backend dev-frontend test test-backend test-frontend lint format db-migrate db-reset docker-build docker-run

setup:
	cd backend && python3 -m venv venv && . venv/bin/activate && pip install -e ".[dev]"
	cd frontend && npm install

dev:
	$(MAKE) dev-backend & $(MAKE) dev-frontend & wait

dev-backend:
	cd backend && . venv/bin/activate && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	cd frontend && npm run dev

test:
	$(MAKE) test-backend
	$(MAKE) test-frontend

test-backend:
	cd backend && . venv/bin/activate && pytest -v

test-frontend:
	cd frontend && npm test -- --run

lint:
	cd backend && . venv/bin/activate && ruff check . && ruff format --check .
	cd frontend && npm run lint

format:
	cd backend && . venv/bin/activate && ruff check --fix . && ruff format .
	cd frontend && npm run format

db-migrate:
	cd backend && . venv/bin/activate && alembic upgrade head

db-reset:
	rm -f data/jarvis.db
	mkdir -p data
	$(MAKE) db-migrate
```

- [ ] **Step 4: Create root CLAUDE.md**

Write the CLAUDE.md content exactly as specified in spec section 9 (jarvis/CLAUDE.md).

- [ ] **Step 5: Commit**

```bash
git add .gitignore .env.example Makefile CLAUDE.md
git commit -m "feat: add project scaffolding — Makefile, env, gitignore, CLAUDE.md"
```

---

## Task 2: Backend Project Setup

**Files:**
- Create: `backend/pyproject.toml`, `backend/app/__init__.py`, `backend/app/main.py`, `backend/app/config.py`, `backend/CLAUDE.md`

- [ ] **Step 1: Create backend/pyproject.toml**

```toml
[project]
name = "jarvis-backend"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "fastapi>=0.115.0",
    "uvicorn[standard]>=0.30.0",
    "sqlalchemy[asyncio]>=2.0.0",
    "aiosqlite>=0.20.0",
    "alembic>=1.13.0",
    "pydantic>=2.0.0",
    "pydantic-settings>=2.0.0",
    "bcrypt>=4.0.0",
    "pyjwt>=2.8.0",
    "litellm>=1.40.0",
    "python-multipart>=0.0.9",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0.0",
    "pytest-asyncio>=0.24.0",
    "httpx>=0.27.0",
    "ruff>=0.5.0",
]

[tool.ruff]
target-version = "py312"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "N", "UP", "B", "SIM"]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

- [ ] **Step 2: Create backend/app/__init__.py**

```python
```

(Empty file)

- [ ] **Step 3: Create backend/app/config.py**

```python
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "sqlite+aiosqlite:///data/jarvis.db"
    jwt_secret: str = "change-me-to-a-random-string"
    jwt_expiry_days: int = 30
    llm_model: str = "deepseek/deepseek-chat"
    llm_extraction_model: str | None = None
    llm_planning_model: str | None = None
    llm_simple_model: str | None = None
    llm_api_key: str = ""

    @property
    def extraction_model(self) -> str:
        return self.llm_extraction_model or self.llm_model

    @property
    def planning_model(self) -> str:
        return self.llm_planning_model or self.llm_model

    @property
    def simple_model(self) -> str:
        return self.llm_simple_model or self.llm_model

    model_config = {"env_file": "../.env", "env_file_encoding": "utf-8"}


settings = Settings()
```

- [ ] **Step 4: Create backend/app/main.py**

```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Jarvis", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health():
    return {"status": "ok"}
```

- [ ] **Step 5: Create backend/CLAUDE.md**

Write the CLAUDE.md content exactly as specified in spec section 9 (backend/CLAUDE.md).

- [ ] **Step 6: Install dependencies and verify**

```bash
cd backend && python3 -m venv venv && . venv/bin/activate && pip install -e ".[dev]"
```

Run: `cd backend && . venv/bin/activate && uvicorn app.main:app --host 0.0.0.0 --port 8000 &`
Then: `curl http://localhost:8000/api/health`
Expected: `{"status":"ok"}`
Kill: `kill %1`

- [ ] **Step 7: Commit**

```bash
git add backend/
git commit -m "feat: add backend project setup — FastAPI, config, pyproject.toml"
```

---

## Task 3: Database Engine & Base Models

**Files:**
- Create: `backend/app/core/__init__.py`, `backend/app/core/db.py`, `backend/app/core/models.py`
- Create: `backend/tests/__init__.py`, `backend/tests/conftest.py`

- [ ] **Step 1: Create backend/app/core/__init__.py**

```python
```

(Empty file)

- [ ] **Step 2: Create backend/app/core/db.py**

```python
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

engine = create_async_engine(settings.database_url, echo=False)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncSession:
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
```

- [ ] **Step 3: Create backend/app/core/models.py**

```python
import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(nullable=True)
    gender: Mapped[str | None] = mapped_column(String(50), nullable=True)
    height_cm: Mapped[float | None] = mapped_column(nullable=True)
    profile: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    preferences: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )


class InputSource(Base):
    __tablename__ = "input_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    type: Mapped[str] = mapped_column(String(50), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    date: Mapped[date] = mapped_column(nullable=False)
    extraction_status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSON, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 4: Create test fixtures in backend/tests/conftest.py**

```python
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.db import get_db
from app.core.models import Base
from app.main import app

TEST_DATABASE_URL = "sqlite+aiosqlite://"

engine = create_async_engine(TEST_DATABASE_URL, echo=False)
test_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@pytest.fixture(autouse=True)
async def setup_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest.fixture
async def db():
    async with test_session() as session:
        yield session


@pytest.fixture
async def client(db):
    async def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
```

Also create `backend/tests/__init__.py` (empty file).

- [ ] **Step 5: Write test for health endpoint**

Create `backend/tests/test_health.py`:

```python
async def test_health(client):
    response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
```

- [ ] **Step 6: Run tests to verify setup**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: 1 test PASS

- [ ] **Step 7: Commit**

```bash
git add backend/app/core/ backend/tests/
git commit -m "feat: add database engine, base models (users, input_sources), test fixtures"
```

---

## Task 4: Auth System

**Files:**
- Create: `backend/app/core/auth/__init__.py`, `backend/app/core/auth/schemas.py`, `backend/app/core/auth/service.py`, `backend/app/core/auth/dependencies.py`, `backend/app/core/auth/router.py`
- Modify: `backend/app/main.py` — register auth router
- Create: `backend/tests/test_auth.py`

- [ ] **Step 1: Write auth tests**

Create `backend/tests/test_auth.py`:

```python
async def test_register(client):
    response = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "token" in data
    assert data["user"]["email"] == "test@example.com"
    assert data["user"]["name"] == "Test User"
    assert "password_hash" not in data["user"]


async def test_register_duplicate_email(client):
    await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    response = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "other", "name": "Other User"},
    )
    assert response.status_code == 400


async def test_login(client):
    await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    response = await client.post(
        "/api/auth/login",
        json={"email": "test@example.com", "password": "secret123"},
    )
    assert response.status_code == 200
    assert "token" in response.json()


async def test_login_wrong_password(client):
    await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    response = await client.post(
        "/api/auth/login",
        json={"email": "test@example.com", "password": "wrong"},
    )
    assert response.status_code == 401


async def test_me(client):
    reg = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    token = reg.json()["token"]
    response = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["email"] == "test@example.com"


async def test_me_no_token(client):
    response = await client.get("/api/auth/me")
    assert response.status_code == 401


async def test_update_profile(client):
    reg = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test User"},
    )
    token = reg.json()["token"]
    response = await client.patch(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Updated Name", "preferences": {"push_level": 4}},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Updated Name"
    assert response.json()["preferences"]["push_level"] == 4
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && . venv/bin/activate && pytest tests/test_auth.py -v`
Expected: FAIL (routes don't exist yet)

- [ ] **Step 3: Create auth schemas**

Create `backend/app/core/auth/__init__.py` (empty) and `backend/app/core/auth/schemas.py`:

```python
from pydantic import BaseModel, EmailStr


class RegisterRequest(BaseModel):
    email: str
    password: str
    name: str


class LoginRequest(BaseModel):
    email: str
    password: str


class UpdateProfileRequest(BaseModel):
    name: str | None = None
    date_of_birth: str | None = None
    gender: str | None = None
    height_cm: float | None = None
    profile: dict | None = None
    preferences: dict | None = None


class UserResponse(BaseModel):
    id: str
    email: str
    name: str
    date_of_birth: str | None = None
    gender: str | None = None
    height_cm: float | None = None
    profile: dict | None = None
    preferences: dict = {}

    model_config = {"from_attributes": True}


class AuthResponse(BaseModel):
    token: str
    user: UserResponse
```

- [ ] **Step 4: Create auth service**

Create `backend/app/core/auth/service.py`:

```python
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.models import User


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode(), password_hash.encode())


def create_token(user_id: str) -> str:
    payload = {
        "sub": user_id,
        "exp": datetime.now(timezone.utc) + timedelta(days=settings.jwt_expiry_days),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> str | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        return payload.get("sub")
    except jwt.PyJWTError:
        return None


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


async def get_user_by_id(db: AsyncSession, user_id: str) -> User | None:
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def create_user(db: AsyncSession, email: str, password: str, name: str) -> User:
    user = User(
        email=email,
        password_hash=hash_password(password),
        name=name,
    )
    db.add(user)
    await db.flush()
    return user
```

- [ ] **Step 5: Create auth dependencies**

Create `backend/app/core/auth/dependencies.py`:

```python
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.service import decode_token, get_user_by_id
from app.core.db import get_db
from app.core.models import User

security = HTTPBearer()


async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: AsyncSession = Depends(get_db),
) -> User:
    user_id = decode_token(credentials.credentials)
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    user = await get_user_by_id(db, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    return user
```

- [ ] **Step 6: Create auth router**

Create `backend/app/core/auth/router.py`:

```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.auth.schemas import (
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    UpdateProfileRequest,
    UserResponse,
)
from app.core.auth.service import (
    create_token,
    create_user,
    get_user_by_email,
    verify_password,
)
from app.core.db import get_db
from app.core.models import User

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=AuthResponse)
async def register(req: RegisterRequest, db: AsyncSession = Depends(get_db)):
    existing = await get_user_by_email(db, req.email)
    if existing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already registered")
    user = await create_user(db, req.email, req.password, req.name)
    token = create_token(user.id)
    return AuthResponse(token=token, user=UserResponse.model_validate(user))


@router.post("/login", response_model=AuthResponse)
async def login(req: LoginRequest, db: AsyncSession = Depends(get_db)):
    user = await get_user_by_email(db, req.email)
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    token = create_token(user.id)
    return AuthResponse(token=token, user=UserResponse.model_validate(user))


@router.get("/me", response_model=UserResponse)
async def me(current_user: User = Depends(get_current_user)):
    return UserResponse.model_validate(current_user)


@router.patch("/me", response_model=UserResponse)
async def update_me(
    req: UpdateProfileRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    update_data = req.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        if key == "preferences" and value is not None:
            merged = {**(current_user.preferences or {}), **value}
            setattr(current_user, key, merged)
        else:
            setattr(current_user, key, value)
    await db.flush()
    return UserResponse.model_validate(current_user)
```

- [ ] **Step 7: Register auth router in main.py**

Update `backend/app/main.py`:

```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.auth.router import router as auth_router

app = FastAPI(title="Jarvis", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}
```

- [ ] **Step 8: Run all tests**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: All tests PASS (test_health + 7 auth tests)

- [ ] **Step 9: Commit**

```bash
git add backend/
git commit -m "feat: add auth system — register, login, JWT, profile update"
```

---

## Task 5: Domain Models (All 8 Domains)

**Files:**
- Create: `backend/app/domains/__init__.py`
- Create: `backend/app/domains/goals/__init__.py`, `backend/app/domains/goals/models.py`
- Create: `backend/app/domains/tasks/__init__.py`, `backend/app/domains/tasks/models.py`
- Create: `backend/app/domains/fitness/__init__.py`, `backend/app/domains/fitness/models.py`
- Create: `backend/app/domains/nutrition/__init__.py`, `backend/app/domains/nutrition/models.py`
- Create: `backend/app/domains/sleep/__init__.py`, `backend/app/domains/sleep/models.py`
- Create: `backend/app/domains/mental/__init__.py`, `backend/app/domains/mental/models.py`
- Create: `backend/app/domains/events/__init__.py`, `backend/app/domains/events/models.py`
- Create: `backend/app/domains/audit/__init__.py`, `backend/app/domains/audit/models.py`

- [ ] **Step 1: Create domains/__init__.py**

```python
```

(Empty file)

- [ ] **Step 2: Create goals/models.py**

Create `backend/app/domains/goals/__init__.py` (empty) and `backend/app/domains/goals/models.py`:

```python
import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class Goal(Base):
    __tablename__ = "goals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    target_value: Mapped[float | None] = mapped_column(nullable=True)
    target_unit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    current_value: Mapped[float] = mapped_column(nullable=False, default=0.0)
    deadline: Mapped[date | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="active")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 3: Create tasks/models.py**

Create `backend/app/domains/tasks/__init__.py` (empty) and `backend/app/domains/tasks/models.py`:

```python
import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    goal_id: Mapped[str | None] = mapped_column(ForeignKey("goals.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    due_date: Mapped[date | None] = mapped_column(nullable=True)
    ai_reasoning: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 4: Create fitness/models.py**

Create `backend/app/domains/fitness/__init__.py` (empty) and `backend/app/domains/fitness/models.py`:

```python
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class PhysicalFitnessLog(Base):
    __tablename__ = "physical_fitness_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    date: Mapped[date] = mapped_column(nullable=False)
    log_type: Mapped[str] = mapped_column(String(50), nullable=False)
    exercise_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_pr: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    body_weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 5: Create nutrition/models.py**

Create `backend/app/domains/nutrition/__init__.py` (empty) and `backend/app/domains/nutrition/models.py`:

```python
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class NutritionLog(Base):
    __tablename__ = "nutrition_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    date: Mapped[date] = mapped_column(nullable=False)
    meal_type: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    calories: Mapped[int | None] = mapped_column(Integer, nullable=True)
    water_ml: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_cheat_meal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 6: Create sleep/models.py**

Create `backend/app/domains/sleep/__init__.py` (empty) and `backend/app/domains/sleep/models.py`:

```python
import uuid
from datetime import date, datetime, time

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Time, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class SleepLog(Base):
    __tablename__ = "sleep_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    date: Mapped[date] = mapped_column(nullable=False)
    bed_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    wake_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    quality_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    nap_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 7: Create mental/models.py**

Create `backend/app/domains/mental/__init__.py` (empty) and `backend/app/domains/mental/models.py`:

```python
import uuid
from datetime import date, datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class MentalFitnessLog(Base):
    __tablename__ = "mental_fitness_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    date: Mapped[date] = mapped_column(nullable=False)
    session_type: Mapped[str] = mapped_column(String(50), nullable=False)
    duration_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mood_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    energy_level: Mapped[int | None] = mapped_column(Integer, nullable=True)
    distraction_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    flow_state: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    emotional_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 8: Create events/models.py**

Create `backend/app/domains/events/__init__.py` (empty) and `backend/app/domains/events/models.py`:

```python
import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class GenericEvent(Base):
    __tablename__ = "generic_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    date: Mapped[date] = mapped_column(nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    data: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending_review")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 9: Create audit/models.py**

Create `backend/app/domains/audit/__init__.py` (empty) and `backend/app/domains/audit/models.py`:

```python
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.sqlite import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base


class AiAuditLog(Base):
    __tablename__ = "ai_audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), nullable=False)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("input_sources.id"), nullable=True)
    action_type: Mapped[str] = mapped_column(String(50), nullable=False)
    input_summary: Mapped[str] = mapped_column(Text, nullable=False)
    output_data: Mapped[dict] = mapped_column(JSON, nullable=False)
    user_decision: Mapped[str | None] = mapped_column(String(50), nullable=True)
    user_edits: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    model_used: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
```

- [ ] **Step 10: Write test to verify all models can create tables**

Create `backend/tests/test_models.py`:

```python
from sqlalchemy import inspect

from app.core.models import Base


async def test_all_tables_created(db):
    """Verify all 11 tables exist (10 app tables + alembic_version is separate)."""
    bind = db.get_bind()
    async with bind.connect() as conn:
        table_names = await conn.run_sync(lambda c: inspect(c).get_table_names())

    expected = {
        "users",
        "input_sources",
        "goals",
        "tasks",
        "physical_fitness_logs",
        "nutrition_logs",
        "sleep_logs",
        "mental_fitness_logs",
        "generic_events",
        "ai_audit_logs",
    }
    assert expected.issubset(set(table_names))
```

- [ ] **Step 11: Import all models in conftest so Base.metadata sees them**

Update `backend/tests/conftest.py` — add these imports at the top (after existing imports):

```python
import app.core.models  # noqa: F401
import app.domains.goals.models  # noqa: F401
import app.domains.tasks.models  # noqa: F401
import app.domains.fitness.models  # noqa: F401
import app.domains.nutrition.models  # noqa: F401
import app.domains.sleep.models  # noqa: F401
import app.domains.mental.models  # noqa: F401
import app.domains.events.models  # noqa: F401
import app.domains.audit.models  # noqa: F401
```

- [ ] **Step 12: Run all tests**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: All tests PASS

- [ ] **Step 13: Commit**

```bash
git add backend/app/domains/ backend/tests/
git commit -m "feat: add all 8 domain models — goals, tasks, fitness, nutrition, sleep, mental, events, audit"
```

---

## Task 6: Alembic Migrations

**Files:**
- Create: `backend/alembic.ini`, `backend/alembic/env.py`, `backend/alembic/script.py.mako`, `backend/alembic/versions/`

- [ ] **Step 1: Initialize Alembic**

```bash
cd backend && . venv/bin/activate && alembic init alembic
```

- [ ] **Step 2: Update alembic.ini**

In `backend/alembic.ini`, set:

```ini
sqlalchemy.url = sqlite:///data/jarvis.db
```

- [ ] **Step 3: Update alembic/env.py to import all models**

Replace `backend/alembic/env.py` with:

```python
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.models import Base

import app.core.models  # noqa: F401
import app.domains.goals.models  # noqa: F401
import app.domains.tasks.models  # noqa: F401
import app.domains.fitness.models  # noqa: F401
import app.domains.nutrition.models  # noqa: F401
import app.domains.sleep.models  # noqa: F401
import app.domains.mental.models  # noqa: F401
import app.domains.events.models  # noqa: F401
import app.domains.audit.models  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline():
    url = config.get_main_option("sqlalchemy.url")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

- [ ] **Step 4: Generate initial migration**

```bash
cd backend && . venv/bin/activate && mkdir -p ../data && alembic revision --autogenerate -m "initial schema — all 10 tables"
```

- [ ] **Step 5: Run migration**

```bash
cd backend && . venv/bin/activate && alembic upgrade head
```

Verify: `sqlite3 ../data/jarvis.db ".tables"`
Expected: All 10 tables listed + alembic_version

- [ ] **Step 6: Commit**

```bash
git add backend/alembic.ini backend/alembic/
git commit -m "feat: add Alembic migrations — initial schema with all 10 tables"
```

---

## Task 7: LLM Abstraction Layer

**Files:**
- Create: `backend/app/ai/__init__.py`, `backend/app/ai/llm.py`, `backend/app/ai/schemas.py`, `backend/app/ai/extraction.py`
- Create: `backend/tests/test_llm.py`

- [ ] **Step 1: Write test for LLM client**

Create `backend/tests/test_llm.py`:

```python
from unittest.mock import AsyncMock, patch

from app.ai.llm import LiteLLMClient


async def test_complete_returns_string():
    client = LiteLLMClient(model="test-model", api_key="test-key")
    mock_response = AsyncMock()
    mock_response.choices = [AsyncMock()]
    mock_response.choices[0].message.content = "Hello world"

    with patch("app.ai.llm.acompletion", return_value=mock_response):
        result = await client.complete("Say hello")
        assert result == "Hello world"


async def test_complete_with_response_model():
    from pydantic import BaseModel

    class TestModel(BaseModel):
        greeting: str

    client = LiteLLMClient(model="test-model", api_key="test-key")
    mock_response = AsyncMock()
    mock_response.choices = [AsyncMock()]
    mock_response.choices[0].message.content = '{"greeting": "hello"}'

    with patch("app.ai.llm.acompletion", return_value=mock_response):
        result = await client.complete("Say hello", response_model=TestModel)
        assert isinstance(result, TestModel)
        assert result.greeting == "hello"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && . venv/bin/activate && pytest tests/test_llm.py -v`
Expected: FAIL (module doesn't exist)

- [ ] **Step 3: Create LLM client**

Create `backend/app/ai/__init__.py` (empty) and `backend/app/ai/llm.py`:

```python
import json
from typing import AsyncIterator, TypeVar

from litellm import acompletion
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LiteLLMClient:
    def __init__(self, model: str, api_key: str = ""):
        self.model = model
        self.api_key = api_key

    async def complete(
        self,
        prompt: str,
        response_model: type[T] | None = None,
        system_prompt: str | None = None,
    ) -> str | T:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = await acompletion(
            model=self.model,
            messages=messages,
            api_key=self.api_key if self.api_key else None,
        )
        content = response.choices[0].message.content

        if response_model is not None:
            parsed = json.loads(content)
            return response_model.model_validate(parsed)

        return content

    async def stream(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> AsyncIterator[str]:
        messages = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        response = await acompletion(
            model=self.model,
            messages=messages,
            api_key=self.api_key if self.api_key else None,
            stream=True,
        )
        async for chunk in response:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta
```

- [ ] **Step 4: Create AI schemas (stub for Phase 2)**

Create `backend/app/ai/schemas.py`:

```python
from pydantic import BaseModel


class ExtractedTask(BaseModel):
    title: str
    description: str | None = None
    priority: int = 3
    due_date: str | None = None
    ai_reasoning: str | None = None


class ExtractedFitness(BaseModel):
    log_type: str
    exercise_name: str | None = None
    duration_minutes: int | None = None
    value: float | None = None
    unit: str | None = None
    is_pr: bool = False
    body_weight_kg: float | None = None
    notes: str | None = None


class ExtractedNutrition(BaseModel):
    meal_type: str
    description: str
    calories: int | None = None
    water_ml: int | None = None
    is_cheat_meal: bool = False
    notes: str | None = None


class ExtractedSleep(BaseModel):
    bed_time: str | None = None
    wake_time: str | None = None
    quality_score: int | None = None
    nap_minutes: int | None = None
    notes: str | None = None


class ExtractedMental(BaseModel):
    session_type: str
    duration_minutes: int | None = None
    mood_score: int | None = None
    energy_level: int | None = None
    distraction_count: int | None = None
    flow_state: bool | None = None
    emotional_notes: str | None = None


class ExtractedEvent(BaseModel):
    event_type: str
    category: str | None = None
    title: str
    data: dict = {}


class ExtractionResult(BaseModel):
    tasks: list[ExtractedTask] = []
    physical_fitness: list[ExtractedFitness] = []
    nutrition: list[ExtractedNutrition] = []
    sleep: list[ExtractedSleep] = []
    mental_fitness: list[ExtractedMental] = []
    generic_events: list[ExtractedEvent] = []
    goal_updates: list[dict] = []
```

- [ ] **Step 5: Create extraction engine stub**

Create `backend/app/ai/extraction.py`:

```python
from app.ai.llm import LiteLLMClient
from app.ai.schemas import ExtractionResult


class ExtractionEngine:
    def __init__(self, llm: LiteLLMClient):
        self.llm = llm

    async def extract(self, text: str, user_goals: list[dict] | None = None) -> ExtractionResult:
        """Extract structured data from unstructured text. Full implementation in Phase 2."""
        raise NotImplementedError("Extraction engine will be implemented in Phase 2")
```

- [ ] **Step 6: Run tests**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: All tests PASS

- [ ] **Step 7: Commit**

```bash
git add backend/app/ai/ backend/tests/test_llm.py
git commit -m "feat: add LLM abstraction layer — LiteLLM client, extraction schemas, engine stub"
```

---

## Task 8: Domain CRUD — Goals (template for all domains)

**Files:**
- Create: `backend/app/domains/goals/schemas.py`, `backend/app/domains/goals/service.py`, `backend/app/domains/goals/router.py`
- Modify: `backend/app/main.py` — register goals router
- Create: `backend/tests/domains/__init__.py`, `backend/tests/domains/test_goals.py`

- [ ] **Step 1: Write tests for goals CRUD**

Create `backend/tests/domains/__init__.py` (empty) and `backend/tests/domains/test_goals.py`:

```python
import pytest


@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register",
        json={"email": "test@example.com", "password": "secret123", "name": "Test"},
    )
    token = res.json()["token"]
    return {"Authorization": f"Bearer {token}"}


async def test_create_goal(client, auth_headers):
    response = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Run a marathon", "category": "fitness", "target_value": 42.2, "target_unit": "km"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "Run a marathon"
    assert data["status"] == "active"
    assert data["current_value"] == 0.0


async def test_list_goals(client, auth_headers):
    await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 1", "category": "fitness"},
    )
    await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 2", "category": "career"},
    )
    response = await client.get("/api/goals", headers=auth_headers)
    assert response.status_code == 200
    assert len(response.json()) == 2


async def test_get_goal(client, auth_headers):
    created = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 1", "category": "fitness"},
    )
    goal_id = created.json()["id"]
    response = await client.get(f"/api/goals/{goal_id}", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["name"] == "Goal 1"


async def test_update_goal(client, auth_headers):
    created = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 1", "category": "fitness"},
    )
    goal_id = created.json()["id"]
    response = await client.patch(
        f"/api/goals/{goal_id}",
        headers=auth_headers,
        json={"name": "Updated Goal", "current_value": 10.0},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Updated Goal"
    assert response.json()["current_value"] == 10.0


async def test_delete_goal(client, auth_headers):
    created = await client.post(
        "/api/goals",
        headers=auth_headers,
        json={"name": "Goal 1", "category": "fitness"},
    )
    goal_id = created.json()["id"]
    response = await client.delete(f"/api/goals/{goal_id}", headers=auth_headers)
    assert response.status_code == 200
    listing = await client.get("/api/goals", headers=auth_headers)
    assert len(listing.json()) == 0


async def test_goals_are_user_scoped(client):
    res1 = await client.post(
        "/api/auth/register",
        json={"email": "user1@example.com", "password": "secret", "name": "User 1"},
    )
    res2 = await client.post(
        "/api/auth/register",
        json={"email": "user2@example.com", "password": "secret", "name": "User 2"},
    )
    h1 = {"Authorization": f"Bearer {res1.json()['token']}"}
    h2 = {"Authorization": f"Bearer {res2.json()['token']}"}

    await client.post("/api/goals", headers=h1, json={"name": "User1 Goal", "category": "fitness"})
    await client.post("/api/goals", headers=h2, json={"name": "User2 Goal", "category": "career"})

    goals1 = await client.get("/api/goals", headers=h1)
    goals2 = await client.get("/api/goals", headers=h2)
    assert len(goals1.json()) == 1
    assert goals1.json()[0]["name"] == "User1 Goal"
    assert len(goals2.json()) == 1
    assert goals2.json()[0]["name"] == "User2 Goal"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && . venv/bin/activate && pytest tests/domains/test_goals.py -v`
Expected: FAIL

- [ ] **Step 3: Create goals/schemas.py**

```python
from pydantic import BaseModel


class GoalCreate(BaseModel):
    name: str
    description: str = ""
    category: str
    target_value: float | None = None
    target_unit: str | None = None
    deadline: str | None = None


class GoalUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    target_value: float | None = None
    target_unit: str | None = None
    current_value: float | None = None
    deadline: str | None = None
    status: str | None = None


class GoalResponse(BaseModel):
    id: str
    name: str
    description: str
    category: str
    target_value: float | None = None
    target_unit: str | None = None
    current_value: float
    deadline: str | None = None
    status: str
    finished_at: str | None = None
    created_at: str
    updated_at: str

    model_config = {"from_attributes": True}
```

- [ ] **Step 4: Create goals/service.py**

```python
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.goals.models import Goal


async def list_goals(db: AsyncSession, user_id: str) -> list[Goal]:
    result = await db.execute(select(Goal).where(Goal.user_id == user_id))
    return list(result.scalars().all())


async def get_goal(db: AsyncSession, user_id: str, goal_id: str) -> Goal | None:
    result = await db.execute(
        select(Goal).where(Goal.id == goal_id, Goal.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def create_goal(db: AsyncSession, user_id: str, data: dict) -> Goal:
    goal = Goal(user_id=user_id, **data)
    db.add(goal)
    await db.flush()
    return goal


async def update_goal(db: AsyncSession, goal: Goal, data: dict) -> Goal:
    for key, value in data.items():
        if key == "status" and value == "completed" and goal.status != "completed":
            goal.finished_at = datetime.now(timezone.utc)
        setattr(goal, key, value)
    await db.flush()
    return goal


async def delete_goal(db: AsyncSession, goal: Goal) -> None:
    await db.delete(goal)
    await db.flush()
```

- [ ] **Step 5: Create goals/router.py**

```python
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.goals.schemas import GoalCreate, GoalResponse, GoalUpdate
from app.domains.goals.service import create_goal, delete_goal, get_goal, list_goals, update_goal

router = APIRouter(prefix="/api/goals", tags=["goals"])


@router.get("", response_model=list[GoalResponse])
async def list_goals_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goals = await list_goals(db, current_user.id)
    return [GoalResponse.model_validate(g) for g in goals]


@router.post("", response_model=GoalResponse)
async def create_goal_route(
    req: GoalCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await create_goal(db, current_user.id, req.model_dump(exclude_unset=True))
    return GoalResponse.model_validate(goal)


@router.get("/{goal_id}", response_model=GoalResponse)
async def get_goal_route(
    goal_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    return GoalResponse.model_validate(goal)


@router.patch("/{goal_id}", response_model=GoalResponse)
async def update_goal_route(
    goal_id: str,
    req: GoalUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    updated = await update_goal(db, goal, req.model_dump(exclude_unset=True))
    return GoalResponse.model_validate(updated)


@router.delete("/{goal_id}")
async def delete_goal_route(
    goal_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    goal = await get_goal(db, current_user.id, goal_id)
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Goal not found")
    await delete_goal(db, goal)
    return {"ok": True}
```

- [ ] **Step 6: Register goals router in main.py**

Add to `backend/app/main.py`:

```python
from app.domains.goals.router import router as goals_router

app.include_router(goals_router)
```

- [ ] **Step 7: Run all tests**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: All tests PASS

- [ ] **Step 8: Commit**

```bash
git add backend/
git commit -m "feat: add goals domain — CRUD routes, service, schemas, user-scoped"
```

---

## Task 9: Remaining Domain CRUD (tasks, fitness, nutrition, sleep, mental, events, audit)

Each domain follows the exact same pattern as goals. For each domain, create schemas.py, service.py, router.py, register the router in main.py, and write tests.

**This task is large — the implementing agent should create one domain at a time, test it, and commit before moving to the next.**

- [ ] **Step 1: Tasks domain**

Create `backend/app/domains/tasks/schemas.py`, `service.py`, `router.py`. Routes: GET/POST /api/tasks, GET/PATCH/DELETE /api/tasks/{id}. Filterable by status and priority on the list endpoint. Register router in main.py.

Test file: `backend/tests/domains/test_tasks.py` — test create, list, get, update, delete, user scoping, filter by status, filter by priority.

Commit: `git commit -m "feat: add tasks domain — CRUD, priority filtering, user-scoped"`

- [ ] **Step 2: Fitness domain**

Create `backend/app/domains/fitness/schemas.py`, `service.py`, `router.py`. Routes: GET /api/fitness/logs, POST /api/fitness/logs, PATCH /api/fitness/{id}. Register router.

Test file: `backend/tests/domains/test_fitness.py` — test create workout log, create weight log, create PR, list logs, update/confirm, user scoping.

Commit: `git commit -m "feat: add fitness domain — workout logs, weight, PRs, user-scoped"`

- [ ] **Step 3: Nutrition domain**

Create `backend/app/domains/nutrition/schemas.py`, `service.py`, `router.py`. Routes: GET /api/nutrition/logs, POST /api/nutrition/logs, PATCH /api/nutrition/{id}. Register router.

Test file: `backend/tests/domains/test_nutrition.py` — test create meal log, cheat meal flag, list, update/confirm, user scoping.

Commit: `git commit -m "feat: add nutrition domain — meal logs, cheat tracking, user-scoped"`

- [ ] **Step 4: Sleep domain**

Create `backend/app/domains/sleep/schemas.py`, `service.py`, `router.py`. Routes: GET /api/sleep/logs, POST /api/sleep/logs, PATCH /api/sleep/{id}. Register router.

Test file: `backend/tests/domains/test_sleep.py` — test create sleep log, quality score, list, update/confirm, user scoping.

Commit: `git commit -m "feat: add sleep domain — sleep logs, quality tracking, user-scoped"`

- [ ] **Step 5: Mental fitness domain**

Create `backend/app/domains/mental/schemas.py`, `service.py`, `router.py`. Routes: GET /api/mental/logs, POST /api/mental/logs, PATCH /api/mental/{id}. Register router.

Test file: `backend/tests/domains/test_mental.py` — test create focus session, meditation, mood entry, list, update/confirm, user scoping.

Commit: `git commit -m "feat: add mental fitness domain — focus, mood, meditation, user-scoped"`

- [ ] **Step 6: Generic events domain**

Create `backend/app/domains/events/schemas.py`, `service.py`, `router.py`. Routes: GET/POST /api/events, PATCH/DELETE /api/events/{id}. Register router.

Test file: `backend/tests/domains/test_events.py` — test create event with JSON data, list, update/confirm, delete, user scoping.

Commit: `git commit -m "feat: add events domain — generic events with JSON payload, user-scoped"`

- [ ] **Step 7: Audit domain (read-only)**

Create `backend/app/domains/audit/schemas.py`, `service.py`, `router.py`. Routes: GET /api/audit (list, filterable by action_type). This is read-only — no create/update/delete routes (entries created by AI layer). Register router.

Test file: `backend/tests/domains/test_audit.py` — test list audit logs, filter by action_type, user scoping. Create test entries directly via db fixture.

Commit: `git commit -m "feat: add audit domain — read-only AI audit log, filterable, user-scoped"`

- [ ] **Step 8: Input sources routes**

Add to `backend/app/core/` (since input_sources is a core model): create `backend/app/core/inputs/__init__.py`, `schemas.py`, `service.py`, `router.py`. Routes: GET /api/inputs (filterable by type, date), POST /api/inputs (creates input — extraction not wired yet, just saves), GET /api/inputs/{id}. Register router.

Test file: `backend/tests/test_inputs.py` — test create input, list, get, filter by type, user scoping.

Commit: `git commit -m "feat: add input sources routes — create, list, filter by type"`

- [ ] **Step 9: Review endpoints**

Create `backend/app/core/review/__init__.py`, `router.py`, `service.py`. Routes:
- GET /api/review/pending — query all domain tables for status=pending_review, return grouped by domain
- PATCH /api/review/bulk — accept list of {table, id, action: confirm|reject|edit, edits: {}}

Register router. Test file: `backend/tests/test_review.py` — test pending aggregation across domains, bulk confirm, bulk reject, user scoping.

Commit: `git commit -m "feat: add review endpoints — pending aggregation, bulk confirm/reject"`

- [ ] **Step 10: Run full test suite**

Run: `cd backend && . venv/bin/activate && pytest -v`
Expected: All tests PASS

---

## Task 10: Frontend Setup

**Files:**
- Create: All frontend files listed in the file map

- [ ] **Step 1: Initialize Vite + React + TypeScript project**

```bash
cd /Users/arampalli/code/misc/jarvis
npm create vite@latest frontend -- --template react-ts
cd frontend && npm install
```

- [ ] **Step 2: Install dependencies**

```bash
cd frontend
npm install react-router-dom axios
npm install -D tailwindcss @tailwindcss/vite prettier eslint @eslint/js typescript-eslint vitest @testing-library/react @testing-library/jest-dom jsdom
```

- [ ] **Step 3: Configure Tailwind**

Update `frontend/vite.config.ts`:

```typescript
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: "./src/test-setup.ts",
  },
});
```

Replace `frontend/src/index.css` with:

```css
@import "tailwindcss";
```

Create `frontend/src/test-setup.ts`:

```typescript
import "@testing-library/jest-dom";
```

- [ ] **Step 4: Create API client**

Create `frontend/src/api/client.ts`:

```typescript
import axios from "axios";

const api = axios.create({
  baseURL: "/api",
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("jarvis_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem("jarvis_token");
      window.location.href = "/login";
    }
    return Promise.reject(error);
  }
);

export default api;
```

- [ ] **Step 5: Create useAuth hook**

Create `frontend/src/hooks/useAuth.ts`:

```typescript
import { useCallback, useEffect, useState } from "react";
import api from "../api/client";

interface User {
  id: string;
  email: string;
  name: string;
  preferences: Record<string, unknown>;
}

export function useAuth() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const token = localStorage.getItem("jarvis_token");
    if (!token) {
      setLoading(false);
      return;
    }
    api
      .get("/auth/me")
      .then((res) => setUser(res.data))
      .catch(() => localStorage.removeItem("jarvis_token"))
      .finally(() => setLoading(false));
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.post("/auth/login", { email, password });
    localStorage.setItem("jarvis_token", res.data.token);
    setUser(res.data.user);
  }, []);

  const register = useCallback(async (email: string, password: string, name: string) => {
    const res = await api.post("/auth/register", { email, password, name });
    localStorage.setItem("jarvis_token", res.data.token);
    setUser(res.data.user);
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem("jarvis_token");
    setUser(null);
  }, []);

  return { user, loading, login, register, logout };
}
```

- [ ] **Step 6: Create ProtectedRoute component**

Create `frontend/src/components/ProtectedRoute.tsx`:

```typescript
import { Navigate } from "react-router-dom";

interface Props {
  user: unknown;
  loading: boolean;
  children: React.ReactNode;
}

export function ProtectedRoute({ user, loading, children }: Props) {
  if (loading) return <div className="flex items-center justify-center min-h-screen">Loading...</div>;
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}
```

- [ ] **Step 7: Create AppLayout**

Create `frontend/src/layouts/AppLayout.tsx`:

```typescript
import { Link, Outlet, useLocation } from "react-router-dom";

interface Props {
  userName: string;
  onLogout: () => void;
}

const navItems = [
  { path: "/", label: "Dashboard" },
  { path: "/journal", label: "Journal" },
  { path: "/goals", label: "Goals" },
];

export function AppLayout({ userName, onLogout }: Props) {
  const location = useLocation();

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="bg-white border-b border-gray-200 px-6 py-3 flex items-center justify-between">
        <h1 className="text-xl font-bold text-gray-900">Jarvis</h1>
        <div className="flex items-center gap-4">
          <span className="text-sm text-gray-600">{userName}</span>
          <button onClick={onLogout} className="text-sm text-gray-500 hover:text-gray-700">
            Logout
          </button>
        </div>
      </header>
      <div className="flex">
        <nav className="w-48 bg-white border-r border-gray-200 min-h-[calc(100vh-52px)] p-4">
          {navItems.map((item) => (
            <Link
              key={item.path}
              to={item.path}
              className={`block px-3 py-2 rounded text-sm ${
                location.pathname === item.path
                  ? "bg-blue-50 text-blue-700 font-medium"
                  : "text-gray-600 hover:bg-gray-50"
              }`}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <main className="flex-1 p-6">
          <Outlet />
        </main>
        <aside className="w-72 bg-white border-l border-gray-200 min-h-[calc(100vh-52px)] p-4">
          <h2 className="text-sm font-semibold text-gray-500 uppercase tracking-wide mb-4">
            Review
          </h2>
          <p className="text-sm text-gray-400">No pending items</p>
        </aside>
      </div>
    </div>
  );
}
```

- [ ] **Step 8: Create pages**

Create `frontend/src/pages/Login.tsx`:

```typescript
import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";

interface Props {
  onLogin: (email: string, password: string) => Promise<void>;
}

export function Login({ onLogin }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await onLogin(email, password);
    } catch {
      setError("Invalid credentials");
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50">
      <form onSubmit={handleSubmit} className="bg-white p-8 rounded-lg shadow-sm w-96 space-y-4">
        <h1 className="text-2xl font-bold text-center">Jarvis</h1>
        <p className="text-sm text-gray-500 text-center">Sign in to your account</p>
        {error && <p className="text-red-500 text-sm text-center">{error}</p>}
        <input
          type="email"
          placeholder="Email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="w-full px-3 py-2 border border-gray-300 rounded text-sm"
          required
        />
        <input
          type="password"
          placeholder="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className="w-full px-3 py-2 border border-gray-300 rounded text-sm"
          required
        />
        <button type="submit" className="w-full py-2 bg-blue-600 text-white rounded text-sm hover:bg-blue-700">
          Sign in
        </button>
        <p className="text-sm text-center text-gray-500">
          No account? <Link to="/register" className="text-blue-600 hover:underline">Register</Link>
        </p>
      </form>
    </div>
  );
}
```

Create `frontend/src/pages/Register.tsx`:

```typescript
import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";

interface Props {
  onRegister: (email: string, password: string, name: string) => Promise<void>;
}

export function Register({ onRegister }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await onRegister(email, password, name);
    } catch {
      setError("Registration failed");
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50">
      <form onSubmit={handleSubmit} className="bg-white p-8 rounded-lg shadow-sm w-96 space-y-4">
        <h1 className="text-2xl font-bold text-center">Jarvis</h1>
        <p className="text-sm text-gray-500 text-center">Create your account</p>
        {error && <p className="text-red-500 text-sm text-center">{error}</p>}
        <input
          type="text"
          placeholder="Name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="w-full px-3 py-2 border border-gray-300 rounded text-sm"
          required
        />
        <input
          type="email"
          placeholder="Email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="w-full px-3 py-2 border border-gray-300 rounded text-sm"
          required
        />
        <input
          type="password"
          placeholder="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className="w-full px-3 py-2 border border-gray-300 rounded text-sm"
          required
        />
        <button type="submit" className="w-full py-2 bg-blue-600 text-white rounded text-sm hover:bg-blue-700">
          Create account
        </button>
        <p className="text-sm text-center text-gray-500">
          Have an account? <Link to="/login" className="text-blue-600 hover:underline">Sign in</Link>
        </p>
      </form>
    </div>
  );
}
```

Create `frontend/src/pages/Dashboard.tsx`:

```typescript
export function Dashboard() {
  return (
    <div>
      <h2 className="text-lg font-semibold text-gray-900 mb-4">Dashboard</h2>
      <p className="text-gray-500">Progress metrics coming in Phase 2.</p>
    </div>
  );
}
```

Create `frontend/src/pages/Journal.tsx`:

```typescript
export function Journal() {
  return (
    <div>
      <h2 className="text-lg font-semibold text-gray-900 mb-4">Journal</h2>
      <p className="text-gray-500">Evening journaling coming in Phase 2.</p>
    </div>
  );
}
```

Create `frontend/src/pages/Goals.tsx`:

```typescript
export function Goals() {
  return (
    <div>
      <h2 className="text-lg font-semibold text-gray-900 mb-4">Goals</h2>
      <p className="text-gray-500">Goal management coming in Phase 2.</p>
    </div>
  );
}
```

- [ ] **Step 9: Create App.tsx with routing**

Replace `frontend/src/App.tsx`:

```typescript
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "./components/ProtectedRoute";
import { useAuth } from "./hooks/useAuth";
import { AppLayout } from "./layouts/AppLayout";
import { Dashboard } from "./pages/Dashboard";
import { Goals } from "./pages/Goals";
import { Journal } from "./pages/Journal";
import { Login } from "./pages/Login";
import { Register } from "./pages/Register";

function App() {
  const { user, loading, login, register, logout } = useAuth();

  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/login"
          element={user ? <Navigate to="/" replace /> : <Login onLogin={login} />}
        />
        <Route
          path="/register"
          element={user ? <Navigate to="/" replace /> : <Register onRegister={register} />}
        />
        <Route
          element={
            <ProtectedRoute user={user} loading={loading}>
              <AppLayout userName={user?.name ?? ""} onLogout={logout} />
            </ProtectedRoute>
          }
        >
          <Route path="/" element={<Dashboard />} />
          <Route path="/journal" element={<Journal />} />
          <Route path="/goals" element={<Goals />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
}

export default App;
```

- [ ] **Step 10: Write a basic frontend test**

Create `frontend/src/__tests__/App.test.tsx`:

```typescript
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "../App";

describe("App", () => {
  it("renders login page when not authenticated", () => {
    render(<App />);
    expect(screen.getByText("Sign in to your account")).toBeInTheDocument();
  });
});
```

- [ ] **Step 11: Add scripts to package.json**

Ensure `frontend/package.json` scripts include:

```json
{
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "preview": "vite preview",
    "test": "vitest",
    "lint": "eslint src/",
    "format": "prettier --write src/"
  }
}
```

- [ ] **Step 12: Create frontend/CLAUDE.md**

Write the CLAUDE.md content exactly as specified in spec section 9 (frontend/CLAUDE.md).

- [ ] **Step 13: Run frontend tests**

Run: `cd frontend && npm test -- --run`
Expected: 1 test PASS

- [ ] **Step 14: Verify full stack works**

Run: `make dev` (or run backend and frontend separately)
Open: http://localhost:5173
Expected: Login page renders, can register, redirects to dashboard with 3-panel layout.

- [ ] **Step 15: Commit**

```bash
git add frontend/
git commit -m "feat: add React frontend — auth pages, 3-panel layout, routing, Tailwind"
```

---

## Task 11: Docker Production Build

**Files:**
- Create: `Dockerfile`, `docker-compose.yml`

- [ ] **Step 1: Create Dockerfile**

```dockerfile
FROM node:20-slim AS frontend-build
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
COPY backend/pyproject.toml ./
RUN pip install --no-cache-dir .
COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
COPY --from=frontend-build /app/frontend/dist ./static

ENV DATABASE_URL=sqlite:///data/jarvis.db
EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
```

- [ ] **Step 2: Update main.py to serve static files in production**

Add to `backend/app/main.py` (after router registrations):

```python
import os
from pathlib import Path

from fastapi.staticfiles import StaticFiles

static_dir = Path(__file__).parent.parent / "static"
if static_dir.exists():
    app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")
```

- [ ] **Step 3: Create docker-compose.yml**

```yaml
services:
  jarvis:
    build: .
    ports:
      - "8000:8000"
    volumes:
      - jarvis-data:/data
    environment:
      - DATABASE_URL=sqlite:///data/jarvis.db
      - JWT_SECRET=${JWT_SECRET}
      - LLM_MODEL=${LLM_MODEL:-deepseek/deepseek-chat}
      - LLM_API_KEY=${LLM_API_KEY}

volumes:
  jarvis-data:
```

- [ ] **Step 4: Build and test Docker image**

```bash
docker build -t jarvis .
docker run --rm -p 8000:8000 -e JWT_SECRET=test-secret jarvis
```

Open: http://localhost:8000
Expected: Login page served from FastAPI static files. API at /api/health returns ok.

- [ ] **Step 5: Commit**

```bash
git add Dockerfile docker-compose.yml backend/app/main.py
git commit -m "feat: add Docker production build — single container serving API + frontend"
```

---

## Task 12: Linting & Final Verification

- [ ] **Step 1: Configure eslint for frontend**

Create `frontend/eslint.config.js`:

```javascript
import js from "@eslint/js";
import tseslint from "typescript-eslint";

export default tseslint.config(js.configs.recommended, ...tseslint.configs.recommended);
```

Create `frontend/.prettierrc`:

```json
{
  "semi": true,
  "singleQuote": false,
  "trailingComma": "es5",
  "printWidth": 100
}
```

- [ ] **Step 2: Run full lint**

```bash
make lint
```

Fix any issues found.

- [ ] **Step 3: Run full test suite**

```bash
make test
```

Expected: All backend + frontend tests PASS.

- [ ] **Step 4: Run format**

```bash
make format
```

- [ ] **Step 5: Commit any fixes**

```bash
git add -A
git commit -m "chore: fix lint/format issues, finalize Phase 1 foundation"
```

- [ ] **Step 6: Verify make setup works from clean state**

```bash
git stash  # save any uncommitted
rm -rf backend/venv frontend/node_modules
make setup
make test
git stash pop
```

Expected: Setup completes, all tests pass.

---

## Summary

| Task | What it builds | Tests |
|------|---------------|-------|
| 1 | Root files (Makefile, .env, .gitignore, CLAUDE.md) | — |
| 2 | Backend project (FastAPI, config, pyproject.toml) | health endpoint |
| 3 | Database engine, base models (users, input_sources), fixtures | table creation |
| 4 | Auth system (register, login, JWT, profile) | 7 auth tests |
| 5 | All 8 domain models | table existence |
| 6 | Alembic migrations | migration runs |
| 7 | LLM abstraction (LiteLLM client, schemas, extraction stub) | mock LLM calls |
| 8 | Goals CRUD (template for all domains) | 6 goals tests |
| 9 | All remaining domain CRUD + review endpoints | ~40 domain tests |
| 10 | React frontend (auth, layout, routing, Tailwind) | 1 render test |
| 11 | Docker production build | container runs |
| 12 | Linting, formatting, final verification | full suite |
