import logging

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.widgets import registered_widgets
from app.widgets.registry import WidgetDef

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/widgets", tags=["widgets"])


def _route_for(widget: WidgetDef):
    async def route(
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ):
        return await widget.fetch(db, current_user.id)

    route.__name__ = f"{widget.id}_route"
    return route


for _widget in registered_widgets():
    router.add_api_route(
        f"/{_widget.path}",
        _route_for(_widget),
        methods=["GET"],
        name=_widget.id,
    )
