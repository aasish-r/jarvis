"""Planner domain router — slot CRUD endpoints (D-28).

Mounts at /api/planner. All endpoints require JWT auth.
"""

from fastapi import APIRouter

router = APIRouter(prefix="/api/planner", tags=["planner"])
