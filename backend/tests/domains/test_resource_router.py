from datetime import date

from app.core.effects import EffectResource, begin_effects, current_effects
from app.core.owner_scoped import OwnerScopedResource
from app.core.resource_router import owned_resource_router
from app.domains.events.models import GenericEvent
from app.domains.events.schemas import (
    GenericEventCreate,
    GenericEventResponse,
    GenericEventUpdate,
)


def _endpoints(router) -> set[tuple[str, str]]:
    return {(method, route.path) for route in router.routes for method in route.methods}


def test_factory_registers_owned_crud_routes():
    router = owned_resource_router(
        OwnerScopedResource(GenericEvent, label="Event"),
        prefix="/api/widgets",
        tag="widgets",
        entity="Widget",
        response_model=GenericEventResponse,
        collection_path="/items",
        create_model=GenericEventCreate,
        update_model=GenericEventUpdate,
    )

    assert _endpoints(router) == {
        ("GET", "/api/widgets/items"),
        ("POST", "/api/widgets/items"),
        ("GET", "/api/widgets/items/{row_id}"),
        ("PATCH", "/api/widgets/items/{row_id}"),
        ("DELETE", "/api/widgets/items/{row_id}"),
    }


def test_factory_omits_write_routes_for_read_only_resource():
    router = owned_resource_router(
        OwnerScopedResource(GenericEvent, label="Event"),
        prefix="/api/widgets",
        tag="widgets",
        entity="Widget",
        response_model=GenericEventResponse,
        include_list=False,
        deletable=False,
    )

    assert _endpoints(router) == {("GET", "/api/widgets/{row_id}")}


async def test_owner_scoped_resource_declares_its_effect(db, sample_user):
    events = OwnerScopedResource(GenericEvent, label="Event", effect=EffectResource.events)
    begin_effects()

    row = await events.create(
        db,
        sample_user.id,
        {"date": date(2026, 1, 1), "event_type": "note", "title": "T"},
    )
    assert "events" in current_effects()

    await events.update(db, row, {"title": "T2"})
    await events.delete(db, row)
    assert "events" in current_effects()


async def test_generated_router_returns_entity_404(client):
    res = await client.post(
        "/api/auth/register", json={"email": "u@e.com", "password": "p", "name": "U"}
    )
    headers = {"Authorization": f"Bearer {res.json()['token']}"}

    missing = await client.get("/api/audit/does-not-exist", headers=headers)

    assert missing.status_code == 404
    assert missing.json()["detail"] == "Audit log not found"
