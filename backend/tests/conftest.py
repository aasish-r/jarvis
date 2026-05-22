# Import all domain models first so Base.metadata includes their tables when create_all runs.
# Keep these imports ABOVE `from app.main import app` — otherwise `import app.core.models`
# shadows the rebound `app` FastAPI instance used in the client fixture.
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.core.models  # noqa: F401
import app.domains.audit.models  # noqa: F401
import app.domains.comments.models  # noqa: F401
import app.domains.events.models  # noqa: F401
import app.domains.fitness.models  # noqa: F401
import app.domains.fitness.weight_models  # noqa: F401
import app.domains.foods.models  # noqa: F401
import app.domains.gcal.models  # noqa: F401
import app.domains.goals.models  # noqa: F401
import app.domains.guidelines.models  # noqa: F401
import app.domains.mental.models  # noqa: F401
import app.domains.nutrition.models  # noqa: F401
import app.domains.profiles.models  # noqa: F401
import app.domains.settings.models  # noqa: F401
import app.domains.sleep.models  # noqa: F401
import app.domains.suggestions.models  # noqa: F401
import app.domains.tasks.events_models  # noqa: F401
import app.domains.tasks.models  # noqa: F401
import app.domains.telegram.models  # noqa: F401
import app.domains.telegram.outbound_models  # noqa: F401
import app.domains.telegram.pending_actions_models  # noqa: F401
import app.domains.weekly_summaries.models  # noqa: F401
import app.domains.wellbeing.models  # noqa: F401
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


from tests.conftest_storage import fake_gcs  # noqa: E402,F401
