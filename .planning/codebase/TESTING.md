# Testing Patterns

**Analysis Date:** 2026-05-19

## Test Framework

**Backend Runner:**
- pytest 8.x with pytest-asyncio
- Config: `backend/pyproject.toml` `[tool.pytest.ini_options]`
- `asyncio_mode = "auto"` — all async test functions auto-detected
- Test paths: `tests/`
- Custom marker: `live_api` for opt-in real LLM tests

**Backend HTTP Testing:**
- httpx `AsyncClient` via `ASGITransport` (no server process needed)
- pytest-httpx for external HTTP mocking

**Frontend Runner:**
- Vitest 4.x
- Config: `frontend/vite.config.ts` (inline `test` block)
- Environment: jsdom
- Globals: true (no need to import `describe`, `it`, `expect`)
- Setup file: `frontend/src/test-setup.ts`

**Frontend Assertion Library:**
- `@testing-library/jest-dom` (DOM matchers like `toBeInTheDocument()`)
- Vitest built-in matchers

**Run Commands:**
```bash
make test               # Run all backend + frontend tests
make test-backend       # cd backend && pytest -v
make test-frontend      # cd frontend && npm test -- --run

# Backend only:
cd backend && pytest                    # all tests
cd backend && pytest tests/test_auth.py # specific file
cd backend && pytest -x                 # stop on first failure
cd backend && pytest -m live_api        # live LLM integration tests

# Frontend only:
cd frontend && npm test                 # watch mode
cd frontend && npm test -- --run        # single run (CI)
```

## Test File Organization

**Backend Location:**
- Top-level tests: `backend/tests/test_*.py` (cross-cutting: auth, extraction, LLM, widgets)
- Domain tests: `backend/tests/domains/test_*.py` (domain-specific behavior)
- AI tests: `backend/tests/ai/test_*.py` (extractors, schemas, unit conversion)

**Backend Naming:**
- `test_<feature>.py` — e.g., `test_auth.py`, `test_extraction.py`, `test_llm.py`
- `test_<domain>.py` — e.g., `test_tasks.py`, `test_fitness.py`, `test_telegram.py`
- `test_<domain>_<aspect>.py` — e.g., `test_fitness_capture.py`, `test_fitness_calories.py`

**Frontend Location:**
- Centralized: `frontend/src/__tests__/`
- Organized by type:
  - `__tests__/*.test.tsx` — top-level component/hook tests
  - `__tests__/components/*.test.tsx` — component unit tests
  - `__tests__/hooks/*.test.tsx` — hook unit tests
  - `__tests__/lib/*.test.ts` — utility/pure function tests
  - `__tests__/pages/*.test.tsx` — page-level tests
  - `__tests__/widgets/*.test.tsx` — widget component tests

**Frontend Naming:**
- `<ComponentName>.test.tsx` — e.g., `TaskBoard.test.tsx`
- `use<Hook>.test.tsx` — e.g., `useJournal.test.tsx`, `useCapture.test.tsx`
- `<utilName>.test.ts` — e.g., `amount.test.ts`, `mealSections.test.ts`

## Test Structure

### Backend Suite Organization

```python
# No class wrapping — flat async functions at module level
# Tests are implicitly grouped by file

async def test_register(client):
    response = await client.post("/api/auth/register", json={...})
    assert response.status_code == 200
    data = response.json()
    assert "token" in data

async def test_register_duplicate_email(client):
    # Setup: create first user
    await client.post("/api/auth/register", json={...})
    # Act: register same email
    response = await client.post("/api/auth/register", json={...})
    # Assert: rejected
    assert response.status_code == 400
```

**Patterns:**
- No `class` wrappers — flat functions only
- Arrange-Act-Assert implicit (no comments marking sections)
- Test names describe behavior: `test_capture_validates_empty_text`, `test_triage_all_false_skips_extraction`
- Each test is self-contained; fixtures handle setup/teardown

### Frontend Suite Organization

```typescript
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

describe("TaskBoard", () => {
  it("renders six column labels", () => {
    renderBoard(emptyBoard);
    expect(screen.getByText("Pending review")).toBeInTheDocument();
  });

  it("shows overdue count in Scheduled column header", () => {
    // ...
  });
});
```

**Patterns:**
- `describe` block per component/hook
- `it` with descriptive behavior strings
- Helper `render*` functions for repeated setup
- Factory functions for test data (`makeTask()`)

## Fixtures and Setup

### Backend Fixtures (`backend/tests/conftest.py`)

```python
@pytest.fixture(autouse=True)
async def setup_db():
    """Create all tables before each test, drop after."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

@pytest.fixture
async def db():
    """Provide a fresh async session."""
    async with test_session() as session:
        yield session

@pytest.fixture
async def sample_user(db):
    """Create a minimal user record."""
    user = User(email="s@e.com", password_hash="x", name="S")
    db.add(user)
    await db.flush()
    return user

@pytest.fixture
async def client(db):
    """HTTP client with DB dependency override."""
    async def override_get_db():
        yield db
    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
```

**Key Design:**
- In-memory SQLite: `sqlite+aiosqlite://` (no file)
- `setup_db` is autouse — every test starts with clean tables
- `client` overrides FastAPI's DB dependency so HTTP tests share the test session
- Domain model imports at conftest top ensure `Base.metadata.create_all` knows all tables

### Per-File Auth Fixture Pattern

```python
@pytest.fixture
async def auth_headers(client):
    res = await client.post(
        "/api/auth/register", json={"email": "c@e.com", "password": "p", "name": "C"}
    )
    return {"Authorization": f"Bearer {res.json()['token']}"}
```

This pattern is repeated in almost every test file that tests authenticated endpoints.

### Frontend Test Setup (`frontend/src/test-setup.ts`)

```typescript
import "@testing-library/jest-dom";
import { vi } from "vitest";

vi.spyOn(window, "confirm").mockImplementation(() => true);
```

### Frontend QueryClient Wrapper

```typescript
function wrap(qc: QueryClient) {
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={qc}>{children}</QueryClientProvider>
  );
}
```

Used in hook tests to provide React Query context.

## Mocking

### Backend Mocking

**Framework:** `unittest.mock` (stdlib) — `AsyncMock`, `patch`, `MagicMock`

**LLM Call Mocking (most common pattern):**
```python
from unittest.mock import AsyncMock, patch

def _mock_llm_response(content: str) -> AsyncMock:
    mock = AsyncMock()
    mock.choices = [AsyncMock()]
    mock.choices[0].message.content = content
    return mock

with patch("app.ai.llm.acompletion", return_value=_mock_llm_response(json_str)):
    result = await engine.triage("text")
```

**Extraction Engine Mocking (integration tests):**
```python
with patch("app.ai.extraction.ExtractionEngine.run", AsyncMock(return_value=fake)):
    r = await client.post("/api/fitness/capture", headers=auth_headers, json={...})
```

**HTTP Client Mocking (Telegram):**
```python
mock_response = httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
with patch.object(tg_client._http, "post", new_callable=AsyncMock, return_value=mock_response):
    result = await tg_client.send_message(chat_id="123", text="Hello")
```

**GCS Storage Mocking (`backend/tests/conftest_storage.py`):**
```python
@pytest.fixture
def fake_gcs(monkeypatch):
    store = _FakeStore()
    monkeypatch.setattr(storage, "sign_upload_url", sign_upload_url)
    monkeypatch.setattr(storage, "sign_view_url", sign_view_url)
    # ... replaces all storage functions with in-memory fakes
    return store
```

**What to Mock:**
- External LLM calls (`litellm.acompletion`)
- External HTTP requests (Telegram API, USDA API)
- GCS storage operations
- Time-sensitive operations when testing scheduling logic

**What NOT to Mock:**
- Database operations (use real in-memory SQLite)
- FastAPI routing/middleware (use real ASGI transport)
- Pydantic validation
- Internal service functions (test through HTTP layer)

### Frontend Mocking

**Framework:** `vitest` built-in `vi.mock`, `vi.fn`, `vi.spyOn`

**API Module Mocking:**
```typescript
vi.mock("../api/journal", () => ({
  getEntry: vi.fn(async () => ({
    date: "2026-05-11",
    text: "Going for a run tomorrow.",
    extraction_status: "pending",
  })),
  saveEntry: vi.fn(async () => ({ input_source_id: "src-1", saved_at: "..." })),
}));
```

**Component Props Mocking:**
```typescript
<TaskBoard
  board={board}
  setBoard={vi.fn()}
  loading={false}
  refresh={vi.fn().mockResolvedValue(undefined)}
  onOpenDetail={vi.fn()}
/>
```

**Timer/Date Mocking:**
```typescript
beforeAll(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-05-11T12:00:00Z"));
});
afterAll(() => vi.useRealTimers());
```

**What to Mock (Frontend):**
- API modules entirely (`vi.mock("../api/tasks", ...)`)
- Window APIs (`vi.spyOn(window, "confirm")`)
- Time when date-dependent

**What NOT to Mock (Frontend):**
- React rendering (use real JSDOM)
- React Query (provide real QueryClient)
- Component logic (test through rendered output)

## Fixtures and Factories

### Backend Test Data

Inline construction — no separate factory files:
```python
fake = FullExtractionResult(
    items=[
        ExtractedItem(
            type="meal",
            body_text="200g paneer",
            parsed_data={"meal_type": "lunch", "meal_name": "paneer", ...},
        ),
    ]
)
```

### Frontend Test Data

Factory helpers defined inline:
```typescript
function makeTask(overrides: Partial<Task>): Task {
  return {
    id: "t-" + Math.random().toString(36).slice(2),
    user_id: "u1",
    title: "Task",
    priority: 3,
    status: "confirmed",
    // ... all required fields with defaults
    ...overrides,
  };
}
```

**Location:** Factories are defined per-test-file, not in shared fixtures.

### Golden Set Pattern (AI Tests)

```python
GOLDEN = [
    {
        "text": "had paneer bhurji with 200g paneer, 1 onion, 1 tbsp oil for lunch",
        "expected_meal": {
            "meal_type": "lunch",
            "meal_name": "paneer bhurji",
            "ingredient_names": ["paneer", "onion", "oil"],
        },
    },
    # ... more cases
]
```

## Coverage

**Requirements:** Not enforced — no coverage thresholds configured.

**View Coverage:**
```bash
cd backend && pytest --cov=app --cov-report=term
cd frontend && npx vitest --coverage
```

## Test Types

**Unit Tests:**
- Pure function tests (e.g., `test_unit_conversion.py`, `amount.test.ts`)
- Schema validation tests (e.g., `test_extraction_schemas.py`)
- Prompt construction tests (e.g., `test_meal_rules_in_prompt`)
- Component rendering tests (e.g., `FitnessCaptureBox.test.tsx`)

**Integration Tests:**
- HTTP endpoint tests via AsyncClient (majority of backend tests)
- Full request→service→DB flow tested together
- Tests in `test_fitness_capture.py`, `test_auth.py`, `test_widgets.py`
- Hook tests with real QueryClient + mocked API (`useCapture.test.tsx`)

**E2E Tests:**
- Not used — no browser automation framework

**Parametrized Tests:**
```python
@pytest.mark.parametrize("qty,unit,hint,expected", [
    (200, "g", None, 200),
    (1, "tbsp", "oil", 14),
    # ...
])
def test_known_conversions(qty, unit, hint, expected):
    assert to_grams(qty, unit, hint, fallback_serving_g=None) == expected
```

```typescript
it.each([
    ["200g", { qty: 200, unit: "g" }],
    ["1.5 cup", { qty: 1.5, unit: "cup" }],
])("parses %s", (input, expected) => {
    expect(parseAmount(input)).toEqual(expected);
});
```

## Common Patterns

### Async Testing (Backend)

All test functions are plain `async def` — no decorators needed thanks to `asyncio_mode = "auto"`:
```python
async def test_register(client):
    response = await client.post("/api/auth/register", json={...})
    assert response.status_code == 200
```

### Error Testing (Backend)

```python
async def test_capture_extraction_failure_returns_500(client, auth_headers):
    with patch(
        "app.ai.extraction.ExtractionEngine.run",
        AsyncMock(side_effect=RuntimeError("LLM down")),
    ):
        r = await client.post("/api/fitness/capture", headers=auth_headers, json={...})
    assert r.status_code == 500
    assert r.json()["error"] == "extraction_failed"
```

### React Query Invalidation Testing

```typescript
const invalidateSpy = vi.spyOn(queryClient, "invalidateQueries");
// ... trigger action
const invalidatedKeys = invalidateSpy.mock.calls.map(
  ([arg]) => (arg as { queryKey: unknown[] }).queryKey,
);
expect(invalidatedKeys).toEqual(
  expect.arrayContaining([["suggestions"], ["suggestionsCount"]]),
);
```

### Live API Tests (Opt-in)

```python
@pytest.mark.live_api
async def test_real_extraction():
    # Only runs with: pytest -m live_api
    ...
```

### Testing Authenticated Endpoints

Register + extract token inline per test file:
```python
@pytest.fixture
async def auth_headers(client):
    res = await client.post("/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"})
    return {"Authorization": f"Bearer {res.json()['token']}"}

async def test_some_endpoint(client, auth_headers):
    res = await client.get("/api/some/path", headers=auth_headers)
    assert res.status_code == 200
```

## Test Database Strategy

- **Backend tests use in-memory SQLite** (`sqlite+aiosqlite://`)
- Tables created fresh before each test (`autouse` fixture)
- All domain model imports in `conftest.py` ensure `metadata.create_all` creates all tables
- No migration running in tests — schema derived directly from SQLAlchemy models
- Test session shared between `client` fixture and direct `db` fixture (same transaction)

---

*Testing analysis: 2026-05-19*
