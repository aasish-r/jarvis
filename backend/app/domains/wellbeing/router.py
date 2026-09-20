"""HTTP endpoints for the wellbeing domain.

JWT-authed surfaces (Settings UI):
  POST   /api/wellbeing/link
  GET    /api/wellbeing/devices
  DELETE /api/wellbeing/devices/{device_id}
  GET    /api/wellbeing/domains
  POST   /api/wellbeing/domains
  DELETE /api/wellbeing/domains/{domain}
  GET    /api/wellbeing/summary

No-auth (the code itself authorizes):
  POST /api/wellbeing/exchange

Device-token authed (extension data plane):
  POST /api/wellbeing/events
  GET  /api/wellbeing/config

All ORM access lives in ``service.py``; this module only validates HTTP input,
maps domain errors to status codes, and commits.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.models import User
from app.domains.wellbeing import linking
from app.domains.wellbeing.auth import get_device_from_token
from app.domains.wellbeing.ingest import ingest_events
from app.domains.wellbeing.models import WellbeingDevice
from app.domains.wellbeing.rollups import recompute_rollups_for_dates
from app.domains.wellbeing.schemas import (
    ConfigResponse,
    DeviceResponse,
    ExchangeRequest,
    ExchangeResponse,
    IngestBatch,
    IngestResponse,
    LinkCodeResponse,
    SummaryResponse,
    TrackedDomainResponse,
    TrackedDomainUpsert,
)
from app.domains.wellbeing.service import delete_tracked_domain as delete_tracked_domain_service
from app.domains.wellbeing.service import list_devices as list_devices_service
from app.domains.wellbeing.service import list_tracked_domains as list_tracked_domains_service
from app.domains.wellbeing.service import revoke_device as revoke_device_service
from app.domains.wellbeing.service import summary as compute_summary
from app.domains.wellbeing.service import tracked_web_domains as tracked_web_domains_service
from app.domains.wellbeing.service import upsert_tracked_domain as upsert_tracked_domain_service
from app.domains.wellbeing.service import wipe_user_data

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/wellbeing", tags=["wellbeing"])


# --- Linking (JWT) ---


@router.post("/link", response_model=LinkCodeResponse)
async def create_link_code_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    link = await linking.generate_link_code(db, current_user.id)
    await db.commit()
    return LinkCodeResponse(code=link.code, expires_at=link.expires_at)


# --- Exchange (code-only) ---


@router.post("/exchange", response_model=ExchangeResponse)
async def exchange_code_route(
    req: ExchangeRequest,
    db: AsyncSession = Depends(get_db),
):
    result = await linking.exchange_code(db, req.code, req.device_name)
    if result is None:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Code expired or invalid")
    device, raw_token = result
    await db.commit()
    return ExchangeResponse(device_id=device.id, token=raw_token)


# --- Devices CRUD (JWT) ---


@router.get("/devices", response_model=list[DeviceResponse])
async def list_devices_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await list_devices_service(db, current_user.id)


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_device_route(
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await revoke_device_service(db, current_user.id, device_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    await db.commit()
    return None


# --- Tracked domains CRUD (JWT) ---


@router.get("/domains", response_model=list[TrackedDomainResponse])
async def list_domains_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    kind: str | None = Query(default=None, description="Filter by kind: 'web' or 'android'"),
):
    return await list_tracked_domains_service(db, current_user.id, kind)


@router.post("/domains", response_model=TrackedDomainResponse)
async def upsert_domain_route(
    payload: TrackedDomainUpsert,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        row = await upsert_tracked_domain_service(db, current_user.id, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    await db.commit()
    return row


@router.delete("/domains/{domain}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_domain_route(
    domain: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not await delete_tracked_domain_service(db, current_user.id, domain):
        raise HTTPException(status_code=404, detail="Domain not tracked")
    await db.commit()
    return None


# --- Extension data plane (device-token) ---


@router.post("/events", response_model=IngestResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_events_route(
    batch: IngestBatch,
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    counts, dates_touched = await ingest_events(db, device, batch.events, platform=batch.platform)
    if dates_touched:
        await recompute_rollups_for_dates(db, device.user_id, dates_touched)
    await db.commit()
    return IngestResponse(**counts)


@router.get("/config", response_model=ConfigResponse)
async def get_config_route(
    device: WellbeingDevice = Depends(get_device_from_token),
    db: AsyncSession = Depends(get_db),
):
    return ConfigResponse(
        tracked_domains=await tracked_web_domains_service(db, device.user_id),
        flush_interval_seconds=900,
        capture_titles=True,
        capture_incognito=False,
    )


# --- Summary (JWT) ---


@router.get("/summary", response_model=SummaryResponse)
async def get_summary_route(
    start_date: date = Query(...),
    end_date: date = Query(...),
    group_by: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if end_date < start_date:
        raise HTTPException(status_code=400, detail="end_date must be >= start_date")
    if (end_date - start_date) > timedelta(days=366):
        raise HTTPException(status_code=400, detail="range too large")
    result = await compute_summary(db, current_user.id, start_date, end_date, group_by=group_by)
    return SummaryResponse.model_validate(result)


# --- Wipe (JWT) ---


@router.post("/wipe")
async def wipe_data_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    counts = await wipe_user_data(db, current_user.id)
    await db.commit()
    return {"deleted": counts}
