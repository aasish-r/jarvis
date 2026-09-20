"""Build the standard CRUD routes for an :class:`OwnerScopedResource`.

Every log domain exposed the same HTTP shape — list, create, fetch-or-404,
update-or-404, delete — and each router restated the same five handlers, so the
one line that actually differed (schema, collection path, effect) was buried in
copies of the same get/404/serialize dance. :func:`owned_resource_router` takes
the resource and that one line and returns an ``APIRouter`` whose handlers only
call the resource seam.

The request models are passed as annotation values rather than names, so this
module deliberately omits ``from __future__ import annotations``: FastAPI resolves
the body type from the real class at endpoint-definition time.
"""

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.core.owner_scoped import OwnerScopedResource

logger = logging.getLogger(__name__)


def owned_resource_router(
    resource: OwnerScopedResource[Any],
    *,
    prefix: str,
    tag: str,
    entity: str,
    response_model: type[BaseModel],
    collection_path: str = "",
    item_path: str = "/{row_id}",
    create_model: type[BaseModel] | None = None,
    update_model: type[BaseModel] | None = None,
    include_list: bool = True,
    deletable: bool = True,
) -> APIRouter:
    """Return an ``APIRouter`` exposing ``resource`` as a user-scoped CRUD API.

    ``entity`` is the human label used in the 404 detail and logs ("Sleep log
    not found"). ``item_path`` is appended to ``collection_path`` and must keep
    the ``{row_id}`` parameter name the generated handlers expect. Routes are
    registered only when their model or flag is present, so a read-only resource
    omits create/update/delete.
    """
    router = APIRouter(prefix=prefix, tags=[tag])
    item_path = f"{collection_path}{item_path}"

    async def fetch_or_404(db: AsyncSession, user_id: str, row_id: str) -> Any:
        row = await resource.get(db, user_id, row_id)
        if row is None:
            logger.info("%s not found id=%s user=%s", entity, row_id, user_id)
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{entity} not found")
        return row

    if include_list:

        @router.get(collection_path, response_model=list[response_model], name=f"{tag}-list")
        async def list_route(
            current_user: User = Depends(get_current_user),
            db: AsyncSession = Depends(get_db),
        ):
            return await resource.list(db, current_user.id)

    if create_model is not None:

        @router.post(collection_path, response_model=response_model, name=f"{tag}-create")
        async def create_route(
            req: create_model,
            current_user: User = Depends(get_current_user),
            db: AsyncSession = Depends(get_db),
        ):
            return await resource.create(db, current_user.id, req.model_dump(exclude_unset=True))

    @router.get(item_path, response_model=response_model, name=f"{tag}-get")
    async def get_route(
        row_id: str,
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ):
        return await fetch_or_404(db, current_user.id, row_id)

    if update_model is not None:

        @router.patch(item_path, response_model=response_model, name=f"{tag}-update")
        async def update_route(
            row_id: str,
            req: update_model,
            current_user: User = Depends(get_current_user),
            db: AsyncSession = Depends(get_db),
        ):
            row = await fetch_or_404(db, current_user.id, row_id)
            return await resource.update(db, row, req.model_dump(exclude_unset=True))

    if deletable:

        @router.delete(item_path, name=f"{tag}-delete")
        async def delete_route(
            row_id: str,
            current_user: User = Depends(get_current_user),
            db: AsyncSession = Depends(get_db),
        ):
            row = await fetch_or_404(db, current_user.id, row_id)
            await resource.delete(db, row)
            return {"ok": True}

    return router
