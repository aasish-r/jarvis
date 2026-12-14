import os

# litellm downloads its model-cost map from raw.githubusercontent.com when it is first
# imported. Tests must make no outbound requests, so point it at the bundled copy. This
# has to run before anything below imports litellm (via app.ai.llm).
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"

# Import all domain models first so Base.metadata includes their tables when create_all runs.
# Keep these imports ABOVE `from app.main import app` — otherwise `import app.core.models`
# shadows the rebound `app` FastAPI instance used in the client fixture.
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.core.models  # noqa: F401
import app.domains.assistant_actions.models  # noqa: F401
import app.domains.audit.models  # noqa: F401
import app.domains.coaching.delivery_models  # noqa: F401
import app.domains.coaching.digest_models  # noqa: F401
import app.domains.coaching.models  # noqa: F401
import app.domains.coaching.review_models  # noqa: F401
import app.domains.comments.models  # noqa: F401
import app.domains.conversation.models  # noqa: F401
import app.domains.daily_reflections.models  # noqa: F401
import app.domains.events.models  # noqa: F401
import app.domains.finance.capture.models  # noqa: F401
import app.domains.finance.models  # noqa: F401
import app.domains.fitness.models  # noqa: F401
import app.domains.fitness.weight_models  # noqa: F401
import app.domains.foods.models  # noqa: F401
import app.domains.gcal.models  # noqa: F401
import app.domains.goals.models  # noqa: F401
import app.domains.health.models  # noqa: F401
import app.domains.health_connect.models  # noqa: F401
import app.domains.journal.models  # noqa: F401
import app.domains.limitations.models  # noqa: F401
import app.domains.memory.models  # noqa: F401
import app.domains.mental.models  # noqa: F401
import app.domains.monthly_reflections.models  # noqa: F401
import app.domains.notifications.models  # noqa: F401
import app.domains.nutrition.models  # noqa: F401
import app.domains.planner.models  # noqa: F401
import app.domains.profiles.models  # noqa: F401
import app.domains.settings.models  # noqa: F401
import app.domains.sleep.models  # noqa: F401
import app.domains.suggestions.models  # noqa: F401
import app.domains.tasks.events_models  # noqa: F401
import app.domains.tasks.models  # noqa: F401
import app.domains.timetable.models  # noqa: F401
import app.domains.weekly_summaries.models  # noqa: F401
import app.domains.wellbeing.models  # noqa: F401
from app.core.db import JarvisSession, get_db
from app.core.models import Base
from app.main import app

TEST_DATABASE_URL = "sqlite+aiosqlite://"

engine = create_async_engine(TEST_DATABASE_URL, echo=False)
test_session = async_sessionmaker(engine, class_=JarvisSession, expire_on_commit=False)

# The schema is created once per worker process instead of once per test; recreating 60
# tables for every test dominated the suite runtime. Between tests we delete rows in
# FK-safe order, which is ~4x cheaper while keeping each test's data isolated.
_schema_ready = False


async def _ensure_schema():
    global _schema_ready
    if not _schema_ready:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        _schema_ready = True


async def _clear_rows():
    async with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(table.delete())


@pytest.fixture(autouse=True)
async def setup_db():
    await _ensure_schema()
    yield
    await _clear_rows()


class FakeMoneyValueLLM:
    """The structured LLM behind purchase-comment extraction, faked for every test.

    Default: nothing is a durable value. A test that wants one monkeypatches
    ``app.domains.finance.money_values.get_llm_client`` with its own answer.
    """

    def __init__(self, durable: bool = False, value: str = ""):
        self.durable = durable
        self.value = value
        self.calls: list[str] = []

    async def complete(self, prompt, response_model=None, system_prompt=None, **_):
        from app.ai.money_value_extractor import MoneyValueDraft

        self.calls.append(prompt)
        return MoneyValueDraft(durable=self.durable, value=self.value)


@pytest.fixture(autouse=True)
def fake_money_value_llm(monkeypatch):
    llm = FakeMoneyValueLLM()
    monkeypatch.setattr(
        "app.domains.finance.money_values.get_llm_client", lambda *args, **kwargs: llm
    )
    return llm


@pytest.fixture
async def db():
    async with test_session() as session:
        yield session


@pytest.fixture
async def sample_user(db):
    from app.core.models import User

    user = User(email="s@e.com", password_hash="x", name="S")
    db.add(user)
    await db.flush()
    return user


@pytest.fixture
async def client(db):
    # The override yields the same session the `db` fixture provides, so writes made through
    # the HTTP client are visible via `db.flush()` without a commit. Assertions that reopen
    # a new session after the request will NOT see uncommitted writes — use `db` directly.
    async def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


from tests.conftest_storage import fake_gcs  # noqa: E402, F401, I001


# --- GCal mock fixture (RESEARCH.md "Test Mock Strategy") -------------------


@pytest.fixture
def mock_gcal_client(monkeypatch):
    """Patch the Google API boundary so service tests stay hermetic.

    Yields a SimpleNamespace whose attributes are the mocks; tests configure
    return values / side effects per case.
    """
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    handle = SimpleNamespace(
        exchange_code=MagicMock(),
        build_calendar_service=MagicMock(),
        list_calendars_raw=MagicMock(return_value=[]),
        list_events_in_range=MagicMock(return_value=[]),
    )
    from app.domains.gcal import client as real_client

    monkeypatch.setattr(real_client, "exchange_code", handle.exchange_code)
    monkeypatch.setattr(real_client, "build_calendar_service", handle.build_calendar_service)
    monkeypatch.setattr(real_client, "list_calendars_raw", handle.list_calendars_raw)
    monkeypatch.setattr(real_client, "list_events_in_range", handle.list_events_in_range)
    yield handle


# --- Semantic duplicate check: hermetic by default --------------------------


@pytest.fixture(autouse=True)
def _no_network_task_similarity(monkeypatch):
    """Keep the task-create duplicate check off the network in tests.

    The check calls an LLM when the user has candidate tasks. The judge client is
    built by the one creation service (``find_similar_tasks`` never constructs
    one), so this stubs that single factory. Tests that exercise duplicates stub
    the seam they care about (``app.domains.tasks.creation``); everything else
    gets a clean no-match so ordinary task-creation tests stay fast and hermetic.
    """
    from app.domains.tasks import creation

    class _NoMatchJudge:
        async def complete(
            self,
            prompt,
            response_model=None,
            system_prompt=None,
            temperature=None,
        ):
            assert response_model is not None
            return response_model()

    monkeypatch.setattr(creation, "get_llm_client", lambda *args, **kwargs: _NoMatchJudge())


# --- No real LLM calls: a guard at the litellm boundary ---------------------


class LiveLLMCallBlockedError(RuntimeError):
    """Raised in place of a real litellm call from a test not marked ``live_api``."""


def _live_api_selected(config) -> bool:
    markexpr = config.getoption("markexpr", default="") or ""
    return "live_api" in markexpr and "not live_api" not in markexpr


def pytest_collection_modifyitems(config, items):
    """Skip ``live_api`` tests unless the run opts in with ``-m live_api``.

    Without this, a developer whose ``.env`` holds ``LLM_API_KEY`` would make paid
    calls from a plain ``make test-backend``: those tests used to skip only when the
    key was missing.
    """
    _keep_this_shard(config, items)
    if _live_api_selected(config):
        return
    skip = pytest.mark.skip(reason="live_api: opt in with `pytest -m live_api`")
    for item in items:
        if item.get_closest_marker("live_api"):
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _block_live_llm(request, monkeypatch):
    """Fail any test that reaches litellm for real, unless it is marked ``live_api``.

    The call itself raises so nothing leaves the process, but production code often
    swallows LLM errors (extraction failure is not a user-facing error), so the test
    is also failed at teardown — a swallowed call would otherwise pass silently.

    Fix a failure by faking the seam the code under test uses: monkeypatch that
    module's ``get_llm_client`` (or pass ``llm=``), or patch ``app.ai.llm.acompletion``.
    A ``patch`` inside the test body overrides this guard for its own scope.
    """
    if request.node.get_closest_marker("live_api"):
        yield
        return

    calls: list[str] = []

    def _block(name, kwargs):
        calls.append(f"{name}(model={kwargs.get('model')!r})")
        raise LiveLLMCallBlockedError(f"test reached real {name}; mock the LLM seam")

    # Keep the stand-ins' sync/async shape: `patch()` inside a test inspects the object it
    # replaces and only builds an awaitable AsyncMock when that object is a coroutine function.
    async def _blocked_acompletion(*args, **kwargs):
        _block("litellm.acompletion", kwargs)

    def _blocked_completion(*args, **kwargs):
        _block("litellm.completion", kwargs)

    import litellm

    import app.ai.llm

    monkeypatch.setattr(litellm, "acompletion", _blocked_acompletion)
    monkeypatch.setattr(litellm, "completion", _blocked_completion)
    # app.ai.llm binds `from litellm import acompletion`, so patch that name too.
    monkeypatch.setattr(app.ai.llm, "acompletion", _blocked_acompletion)
    yield
    if calls:
        pytest.fail(
            "Test reached a real LLM call: "
            + ", ".join(calls)
            + ". Mock the LLM (monkeypatch the module's get_llm_client, pass llm=, or patch "
            "app.ai.llm.acompletion), or mark the test @pytest.mark.live_api.",
            pytrace=False,
        )


@pytest.fixture(autouse=True)
def _pinned_clock():
    """Opt-in: ``JARVIS_TEST_NOW=2026-12-13T18:40:00Z`` runs the test under a pinned
    wall clock (time keeps ticking from there). Use it to replay the
    owner's-evening window, when UTC and the owner's day disagree."""
    pinned = os.environ.get("JARVIS_TEST_NOW")
    if not pinned:
        yield
        return
    import time_machine

    with time_machine.travel(pinned, tick=True):
        yield


# ── CI sharding (called from pytest_collection_modifyitems above) ──────────────
# CI runs the suite as a matrix of TEST_SHARD_TOTAL jobs; each keeps the files
# assigned to its TEST_SHARD_INDEX (1-based) and deselects the rest. Unset, the
# whole suite runs. Whole files stay together (as `--dist loadscope` expects),
# and the split is a pure function of the collected node ids, so every xdist
# worker and every shard computes the same assignment and the shards cover the
# suite exactly once.
#
# Files that run Alembic (`command.upgrade`) cost a few seconds each even with
# tests/migration_db.py's prepared databases, so they weigh more than ordinary
# files: longest-first onto the least-loaded shard spreads them evenly.
_MIGRATION_FILE_WEIGHT = 40.0  # ≈ 4s, in units of a ~0.1s ordinary test


def _shard_weight(path: str, tests: int) -> float:
    try:
        with open(path, encoding="utf-8") as fh:
            replays_migrations = "command.upgrade" in fh.read()
    except OSError:
        replays_migrations = False
    return tests + (_MIGRATION_FILE_WEIGHT if replays_migrations else 0.0)


def _keep_this_shard(config, items) -> None:
    total = int(os.environ.get("TEST_SHARD_TOTAL", "1") or "1")
    if total <= 1:
        return
    index = int(os.environ["TEST_SHARD_INDEX"])
    if not 1 <= index <= total:
        raise pytest.UsageError(f"TEST_SHARD_INDEX={index} is outside 1..{total}")

    by_file: dict[str, list] = {}
    for item in items:
        by_file.setdefault(str(item.path), []).append(item)

    weight = {f: _shard_weight(f, len(tests)) for f, tests in by_file.items()}
    loads = [0.0] * total
    shard_of: dict[str, int] = {}
    for f in sorted(by_file, key=lambda f: (-weight[f], f)):
        target = min(range(total), key=lambda s: (loads[s], s))
        shard_of[f] = target + 1
        loads[target] += weight[f]

    keep = [i for i in items if shard_of[str(i.path)] == index]
    drop = [i for i in items if shard_of[str(i.path)] != index]
    if drop:
        config.hook.pytest_deselected(items=drop)
    items[:] = keep
