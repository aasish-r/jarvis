from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.auth.router import router as auth_router
from app.core.inputs.router import router as inputs_router
from app.core.review.router import router as review_router
from app.domains.audit.router import router as audit_router
from app.domains.events.router import router as events_router
from app.domains.fitness.router import router as fitness_router
from app.domains.goals.router import router as goals_router
from app.domains.journal.router import router as journal_router
from app.domains.mental.router import router as mental_router
from app.domains.nutrition.router import router as nutrition_router
from app.domains.settings.router import router as settings_router
from app.domains.sleep.router import router as sleep_router
from app.domains.suggestions.router import router as suggestions_router
from app.domains.tasks.router import router as tasks_router

app = FastAPI(title="Jarvis", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(goals_router)
app.include_router(tasks_router)
app.include_router(fitness_router)
app.include_router(nutrition_router)
app.include_router(sleep_router)
app.include_router(mental_router)
app.include_router(events_router)
app.include_router(inputs_router)
app.include_router(review_router)
app.include_router(audit_router)
app.include_router(suggestions_router)
app.include_router(settings_router)
app.include_router(journal_router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


static_dir = Path(__file__).parent.parent / "static"
if static_dir.exists():
    app.mount("/", StaticFiles(directory=str(static_dir), html=True), name="static")
