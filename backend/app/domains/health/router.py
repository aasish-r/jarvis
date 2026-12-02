from fastapi import APIRouter

from app.domains.health.access_router import router as access_router
from app.domains.health.brief_router import router as brief_router
from app.domains.health.merge_router import router as merge_router
from app.domains.health.occurrence_router import router as occurrence_router
from app.domains.health.page_router import router as page_router
from app.domains.health.suggestion_router import router as suggestion_router

router = APIRouter()
for subrouter in (
    access_router,
    occurrence_router,
    merge_router,
    suggestion_router,
    brief_router,
    page_router,
):
    router.include_router(subrouter)
