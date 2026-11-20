import logging
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.coaching import router as coaching_api_router
from app.config import settings
from app.core.auth.router import router as auth_router
from app.core.effects_middleware import EffectsMiddleware
from app.core.inputs.router import router as inputs_router
from app.core.logging import RequestIDMiddleware, configure_logging, get_request_id
from app.core.scheduler import lifespan as scheduler_lifespan
from app.domains.audit.router import router as audit_router
from app.domains.coaching.digest_router import router as coaching_digest_router
from app.domains.comments.router import router as comments_router
from app.domains.conversation.router import router as conversation_router
from app.domains.daily_reflections.router import router as daily_reflections_router
from app.domains.events.router import router as events_router
from app.domains.finance.capture.router import oauth_callback_router as finance_capture_oauth_router
from app.domains.finance.capture.router import router as finance_capture_router
from app.domains.finance.router import router as finance_router
from app.domains.fitness.router import router as fitness_router
from app.domains.foods.router import router as foods_router
from app.domains.gcal.router import oauth_callback_router as gcal_oauth_router
from app.domains.gcal.router import router as gcal_router
from app.domains.goals.router import router as goals_router
from app.domains.guidelines.router import router as guidelines_router
from app.domains.health.router import router as health_router
from app.domains.health_connect.router import router as health_connect_router
from app.domains.journal.router import router as journal_router
from app.domains.learnings.router import router as learnings_router
from app.domains.limitations.router import router as limitations_router
from app.domains.memory.router import router as memory_router
from app.domains.mental.router import router as mental_router
from app.domains.monthly_reflections.router import router as monthly_reflections_router
from app.domains.notes.router import router as notes_router
from app.domains.notifications.router import router as notifications_router
from app.domains.nutrition.router import router as nutrition_router
from app.domains.planner.router import router as planner_router
from app.domains.profiles.router import router as profile_router
from app.domains.progress.router import router as progress_router
from app.domains.settings.router import router as settings_router
from app.domains.sleep.router import router as sleep_router
from app.domains.suggestions.router import router as suggestions_router
from app.domains.tasks.router import router as tasks_router
from app.domains.timetable.router import router as timetable_router
from app.domains.weekly_summaries.router import router as weekly_summary_router
from app.domains.wellbeing.router import router as wellbeing_router
from app.spa import mount_spa
from app.widgets.router import router as widgets_router

app = FastAPI(title="Jarvis", version="0.1.0", lifespan=scheduler_lifespan)

configure_logging(settings.log_level)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_origin_regex=r"chrome-extension://[a-z]+",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Data-Effects", "X-Total-Count"],
)

app.add_middleware(EffectsMiddleware)

app.add_middleware(RequestIDMiddleware)

app.include_router(auth_router)
app.include_router(goals_router)
app.include_router(guidelines_router)
app.include_router(notes_router)
app.include_router(health_router)
app.include_router(health_connect_router)
app.include_router(tasks_router)
app.include_router(comments_router)
app.include_router(conversation_router)
app.include_router(daily_reflections_router)
app.include_router(monthly_reflections_router)
app.include_router(fitness_router)
app.include_router(foods_router)
app.include_router(nutrition_router)
app.include_router(profile_router)
app.include_router(sleep_router)
app.include_router(mental_router)
app.include_router(notifications_router)
app.include_router(events_router)
app.include_router(inputs_router)
app.include_router(finance_router)
app.include_router(finance_capture_router)
app.include_router(finance_capture_oauth_router)
app.include_router(audit_router)
app.include_router(suggestions_router)
app.include_router(settings_router)
app.include_router(journal_router)
app.include_router(learnings_router)
app.include_router(limitations_router)
app.include_router(memory_router)
app.include_router(weekly_summary_router)
app.include_router(widgets_router)
app.include_router(planner_router)
app.include_router(progress_router)
app.include_router(timetable_router)
app.include_router(coaching_digest_router)
app.include_router(coaching_api_router)
app.include_router(wellbeing_router)
app.include_router(gcal_router)
app.include_router(gcal_oauth_router)

logger = logging.getLogger(__name__)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict) and "error" in exc.detail:
        return JSONResponse(status_code=exc.status_code, content=exc.detail)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    rid = get_request_id()
    logger.exception(
        "Unhandled exception on %s %s (request_id=%s)", request.method, request.url.path, rid
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": rid},
        headers={"X-Request-ID": rid},
    )


@app.get("/api/health")
async def health():
    # GIT_SHA is baked into the image at build time (Dockerfile ARG). The
    # staging deploy compares it with main to decide whether the VM is stale,
    # and the smoke test waits until it matches the commit it just deployed.
    return {"status": "ok", "sha": os.environ.get("GIT_SHA") or "unknown"}


static_dir = Path(__file__).parent.parent / "static"
if static_dir.exists():
    # The built SPA (present only in the production image) brings its own cache
    # policy: immutable hashed assets, revalidated index.html/sw.js, and the
    # index.html fallback that lets React Router own client-side routes.
    mount_spa(app, static_dir)
