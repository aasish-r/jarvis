"""HTTP surface for generic events, mounted at ``/api/events``.

The CRUD shape comes from :func:`app.core.resource_router.owned_resource_router`;
the events service owns the resource (and its `events` Effect), while this module
only names the schemas and paths.
"""

from app.core.resource_router import owned_resource_router
from app.domains.events.schemas import (
    GenericEventCreate,
    GenericEventResponse,
    GenericEventUpdate,
)
from app.domains.events.service import events

router = owned_resource_router(
    events,
    prefix="/api/events",
    tag="events",
    entity="Event",
    response_model=GenericEventResponse,
    create_model=GenericEventCreate,
    update_model=GenericEventUpdate,
)
