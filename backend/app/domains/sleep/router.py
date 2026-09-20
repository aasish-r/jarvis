"""HTTP surface for sleep logs, mounted at ``/api/sleep``.

The CRUD shape comes from :func:`app.core.resource_router.owned_resource_router`;
the sleep service owns the resource (and its `sleep` Effect), while this module
only names the schemas and paths.
"""

from app.core.resource_router import owned_resource_router
from app.domains.sleep.schemas import SleepLogCreate, SleepLogResponse, SleepLogUpdate
from app.domains.sleep.service import sleep_logs

router = owned_resource_router(
    sleep_logs,
    prefix="/api/sleep",
    tag="sleep",
    entity="Sleep log",
    response_model=SleepLogResponse,
    collection_path="/logs",
    create_model=SleepLogCreate,
    update_model=SleepLogUpdate,
)
