"""机构内容治理所需的展馆、展区和版本目录接口。"""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.platform.db import get_session
from app.platform.dependencies import require_roles
from app.platform.models import AuditLog, ContentVersion, Exhibit, Exhibition, Zone
from app.platform.qr_codes import build_exhibit_url, build_qr_svg


router = APIRouter(prefix="/api/staff/orgs/{slug}", tags=["staff-catalog"])

Slug = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
EDIT_ROLES = ("owner", "editor")
READ_ROLES = ("owner", "editor", "reviewer")


class ExhibitionCreate(BaseModel):
    slug: Slug
    title: Title


class ExhibitionCatalogOut(BaseModel):
    id: str
    slug: str
    title: str
    status: str
    created_at: str


class ZoneCreate(BaseModel):
    slug: Slug
    title: Title


class ZoneOut(BaseModel):
    id: str
    slug: str
    title: str
    exhibition_id: str


class ExhibitOut(BaseModel):
    id: str
    slug: str
    title: str
    zone_id: str
    published_version_id: str | None
    latest_version_id: str | None


class VersionOut(BaseModel):
    id: str
    exhibit_id: str
    version_number: int
    state: str
    body_json: dict
    contains_ai_draft: bool


def _exhibition_out(exhibition: Exhibition) -> ExhibitionCatalogOut:
    return ExhibitionCatalogOut(
        id=exhibition.id,
        slug=exhibition.slug,
        title=exhibition.title,
        status=exhibition.status,
        created_at=exhibition.created_at.isoformat(),
    )


def _zone_out(zone: Zone) -> ZoneOut:
    return ZoneOut(
        id=zone.id,
        slug=zone.slug,
        title=zone.title,
        exhibition_id=zone.exhibition_id,
    )


def _exhibit_out(exhibit: Exhibit) -> ExhibitOut:
    return ExhibitOut(
        id=exhibit.id,
        slug=exhibit.slug,
        title=exhibit.title,
        zone_id=exhibit.zone_id,
        published_version_id=exhibit.published_version_id,
        latest_version_id=exhibit.latest_version_id,
    )


def _version_out(version: ContentVersion) -> VersionOut:
    return VersionOut(
        id=version.id,
        exhibit_id=version.exhibit_id,
        version_number=version.version_number,
        state=version.state,
        body_json=version.body_json or {},
        contains_ai_draft=version.contains_ai_draft,
    )


def _get_exhibition(db: Session, organization_id: str, exhibition_id: str) -> Exhibition:
    exhibition = db.scalar(
        select(Exhibition).where(
            Exhibition.id == exhibition_id,
            Exhibition.organization_id == organization_id,
        )
    )
    if exhibition is None:
        raise HTTPException(status_code=404, detail="展馆不存在")
    return exhibition


def _get_zone(db: Session, organization_id: str, zone_id: str) -> Zone:
    zone = db.scalar(
        select(Zone).where(Zone.id == zone_id, Zone.organization_id == organization_id)
    )
    if zone is None:
        raise HTTPException(status_code=404, detail="展区不存在")
    return zone


def _get_exhibit(db: Session, organization_id: str, exhibit_id: str) -> Exhibit:
    exhibit = db.scalar(
        select(Exhibit).where(
            Exhibit.id == exhibit_id,
            Exhibit.organization_id == organization_id,
        )
    )
    if exhibit is None:
        raise HTTPException(status_code=404, detail="展项不存在")
    return exhibit


@router.post("/exhibitions", response_model=ExhibitionCatalogOut)
def create_exhibition(
    payload: ExhibitionCreate,
    context=Depends(require_roles(*EDIT_ROLES)),
    db: Session = Depends(get_session),
):
    exhibition = Exhibition(
        organization_id=context.organization.id,
        slug=payload.slug,
        title=payload.title,
    )
    db.add(exhibition)
    db.flush()
    db.add(
        AuditLog(
            organization_id=context.organization.id,
            actor_id=context.user.id,
            entity_type="exhibition",
            entity_id=exhibition.id,
            action="create",
            metadata_json={"slug": exhibition.slug, "title": exhibition.title},
        )
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="展馆标识已存在") from exc
    db.refresh(exhibition)
    return _exhibition_out(exhibition)


@router.get("/exhibitions/{exhibition_id}/zones", response_model=list[ZoneOut])
def list_zones(
    exhibition_id: str,
    context=Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_session),
):
    exhibition = _get_exhibition(db, context.organization.id, exhibition_id)
    zones = db.scalars(
        select(Zone)
        .where(
            Zone.organization_id == context.organization.id,
            Zone.exhibition_id == exhibition.id,
        )
        .order_by(Zone.slug)
    ).all()
    return [_zone_out(zone) for zone in zones]


@router.post("/exhibitions/{exhibition_id}/zones", response_model=ZoneOut)
def create_zone(
    exhibition_id: str,
    payload: ZoneCreate,
    context=Depends(require_roles(*EDIT_ROLES)),
    db: Session = Depends(get_session),
):
    exhibition = _get_exhibition(db, context.organization.id, exhibition_id)
    zone = Zone(
        organization_id=context.organization.id,
        exhibition_id=exhibition.id,
        slug=payload.slug,
        title=payload.title,
    )
    db.add(zone)
    db.flush()
    db.add(
        AuditLog(
            organization_id=context.organization.id,
            actor_id=context.user.id,
            entity_type="zone",
            entity_id=zone.id,
            action="create",
            metadata_json={
                "slug": zone.slug,
                "title": zone.title,
                "exhibition_id": exhibition.id,
            },
        )
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="展区标识已存在") from exc
    db.refresh(zone)
    return _zone_out(zone)


@router.get("/zones/{zone_id}/exhibits", response_model=list[ExhibitOut])
def list_exhibits(
    zone_id: str,
    context=Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_session),
):
    zone = _get_zone(db, context.organization.id, zone_id)
    exhibits = db.scalars(
        select(Exhibit)
        .where(
            Exhibit.organization_id == context.organization.id,
            Exhibit.zone_id == zone.id,
        )
        .order_by(Exhibit.slug)
    ).all()
    return [_exhibit_out(exhibit) for exhibit in exhibits]


@router.get("/exhibits/{exhibit_id}/versions", response_model=list[VersionOut])
def list_exhibit_versions(
    exhibit_id: str,
    context=Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_session),
):
    exhibit = _get_exhibit(db, context.organization.id, exhibit_id)
    versions = db.scalars(
        select(ContentVersion)
        .where(
            ContentVersion.organization_id == context.organization.id,
            ContentVersion.exhibit_id == exhibit.id,
        )
        .order_by(ContentVersion.version_number.desc())
    ).all()
    return [_version_out(version) for version in versions]


@router.get("/exhibits/{exhibit_id}/qr.svg")
def exhibit_qr_code(
    exhibit_id: str,
    request: Request,
    context=Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_session),
) -> Response:
    exhibit = db.get(Exhibit, exhibit_id)
    if exhibit is None or exhibit.organization_id != context.organization.id:
        raise HTTPException(status_code=404, detail="展项不存在")
    if exhibit.published_version_id is None:
        raise HTTPException(status_code=409, detail="展项发布后才能生成二维码")

    base_url = os.getenv("PUBLIC_BASE_URL") or str(request.base_url)
    target_url = build_exhibit_url(
        base_url, context.organization.slug, exhibit.slug
    )
    headers = {
        "Content-Disposition": f'attachment; filename="{exhibit.slug}-qr.svg"',
        "Cache-Control": "private, no-store",
    }
    return Response(
        content=build_qr_svg(target_url),
        media_type="image/svg+xml",
        headers=headers,
    )


@router.get("/versions/{version_id}", response_model=VersionOut)
def get_version_detail(
    version_id: str,
    context=Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_session),
):
    version = db.scalar(
        select(ContentVersion).where(
            ContentVersion.id == version_id,
            ContentVersion.organization_id == context.organization.id,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="内容版本不存在")
    return _version_out(version)
