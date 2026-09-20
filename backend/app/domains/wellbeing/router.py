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
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import get_current_user
from app.core.db import get_db
from app.core.effects import EffectResource, write_effect
from app.core.models import User
from app.domains.wellbeing import linking
from app.domains.wellbeing.auth import get_device_from_token
from app.domains.wellbeing.classifier import categorize, classify
from app.domains.wellbeing.ingest import ingest_events
from app.domains.wellbeing.models import (
    WellbeingDevice,
    WellbeingTrackedDomain,
)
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
from app.domains.wellbeing.service import summary as compute_summary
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
    result = await db.execute(
        select(WellbeingDevice)
        .where(WellbeingDevice.user_id == current_user.id)
        .order_by(WellbeingDevice.created_at.desc())
    )
    return [DeviceResponse.model_validate(d) for d in result.scalars().all()]


@router.delete("/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_device_route(
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(WellbeingDevice).where(
            WellbeingDevice.id == device_id, WellbeingDevice.user_id == current_user.id
        )
    )
    device = result.scalar_one_or_none()
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    if device.revoked_at is None:
        device.revoked_at = datetime.now(UTC)
        await db.flush()
    write_effect(EffectResource.wellbeing)
    await db.commit()
    return None


# --- Tracked domains CRUD (JWT) ---


@router.get("/domains", response_model=list[TrackedDomainResponse])
async def list_domains_route(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    kind: str | None = Query(default=None, description="Filter by kind: 'web' or 'android'"),
):
    stmt = select(WellbeingTrackedDomain).where(WellbeingTrackedDomain.user_id == current_user.id)
    if kind is not None:
        stmt = stmt.where(WellbeingTrackedDomain.kind == kind)
    stmt = stmt.order_by(WellbeingTrackedDomain.domain.asc())
    result = await db.execute(stmt)
    return [TrackedDomainResponse.model_validate(d) for d in result.scalars().all()]


@router.post("/domains", response_model=TrackedDomainResponse)
async def upsert_domain_route(
    payload: TrackedDomainUpsert,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if payload.app_package is not None:
        # Android package upsert: lookup by (user_id, kind='android', app_package)
        app_pkg = payload.app_package.strip().lower()
        if not app_pkg:
            raise HTTPException(status_code=400, detail="app_package required")
        result = await db.execute(
            select(WellbeingTrackedDomain).where(
                WellbeingTrackedDomain.user_id == current_user.id,
                WellbeingTrackedDomain.kind == "android",
                WellbeingTrackedDomain.app_package == app_pkg,
            )
        )
        row = result.scalar_one_or_none()
        if row is None:
            row = WellbeingTrackedDomain(
                user_id=current_user.id,
                kind="android",
                app_package=app_pkg,
                category=payload.category or classify(app_package=app_pkg),
                enabled=payload.enabled if payload.enabled is not None else True,
                capture_titles=(
                    payload.capture_titles if payload.capture_titles is not None else False
                ),
            )
            db.add(row)
        else:
            if payload.category is not None:
                row.category = payload.category
            if payload.enabled is not None:
                row.enabled = payload.enabled
            if payload.capture_titles is not None:
                row.capture_titles = payload.capture_titles
    else:
        # Web domain upsert: lookup by (user_id, kind='web', domain)
        domain = payload.domain.strip().lower()
        if not domain:
            raise HTTPException(status_code=400, detail="domain required")
        result = await db.execute(
            select(WellbeingTrackedDomain).where(
                WellbeingTrackedDomain.user_id == current_user.id,
                WellbeingTrackedDomain.kind == "web",
                WellbeingTrackedDomain.domain == domain,
            )
        )
        row = result.scalar_one_or_none()
        if row is None:
            row = WellbeingTrackedDomain(
                user_id=current_user.id,
                kind="web",
                domain=domain,
                category=payload.category or categorize(domain),
                enabled=payload.enabled if payload.enabled is not None else True,
                capture_titles=(
                    payload.capture_titles if payload.capture_titles is not None else True
                ),
            )
            db.add(row)
        else:
            if payload.category is not None:
                row.category = payload.category
            if payload.enabled is not None:
                row.enabled = payload.enabled
            if payload.capture_titles is not None:
                row.capture_titles = payload.capture_titles
    await db.flush()
    await db.refresh(row)
    write_effect(EffectResource.wellbeing)
    await db.commit()
    return TrackedDomainResponse.model_validate(row)


@router.delete("/domains/{domain}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_domain_route(
    domain: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    domain_norm = domain.strip().lower()
    result = await db.execute(
        select(WellbeingTrackedDomain).where(
            WellbeingTrackedDomain.user_id == current_user.id,
            or_(
                WellbeingTrackedDomain.domain == domain_norm,
                WellbeingTrackedDomain.app_package == domain_norm,
            ),
        )
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Domain not tracked")
    await db.delete(row)
    await db.flush()
    write_effect(EffectResource.wellbeing)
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
    result = await db.execute(
        select(WellbeingTrackedDomain).where(
            WellbeingTrackedDomain.user_id == device.user_id,
            WellbeingTrackedDomain.enabled.is_(True),
            WellbeingTrackedDomain.kind == "web",
        )
    )
    domains = [r.domain for r in result.scalars().all() if r.domain]
    return ConfigResponse(
        tracked_domains=domains,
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
