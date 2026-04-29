from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.auth.router import router as auth_router
from app.domains.events.router import router as events_router
from app.domains.goals.router import router as goals_router
from app.domains.mental.router import router as mental_router
from app.domains.sleep.router import router as sleep_router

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
app.include_router(sleep_router)
app.include_router(mental_router)
app.include_router(events_router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}