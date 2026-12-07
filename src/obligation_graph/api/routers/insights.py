from typing import Any
from uuid import UUID

from fastapi import APIRouter

from obligation_graph.api.deps import Ctx
from obligation_graph.api.schemas import AlertOut, AuditOut
from obligation_graph.application import insights
from obligation_graph.domain.legal_basis import norm
from obligation_graph.infrastructure.db.models import Alert, AuditEvent

router = APIRouter(tags=["graph"])


@router.get("/graph/gaps")
async def gaps(ctx: Ctx) -> dict[str, Any]:
    return await insights.gaps(ctx)


@router.get("/graph/conflicts")
async def conflicts(ctx: Ctx) -> list[dict[str, Any]]:
    items = await insights.conflicts(ctx)
    return [{**c, "norms": [norm(code).citation for code in c["basis"]]} for c in items]


@router.get("/graph/schedule")
async def schedule(ctx: Ctx) -> list[dict[str, Any]]:
    return await insights.schedule(ctx)


@router.get("/graph/export")
async def export(ctx: Ctx) -> dict[str, object]:
    return await insights.export(ctx)


@router.get("/analytics/readiness", tags=["analytics"])
async def readiness(ctx: Ctx) -> dict[str, Any]:
    return await insights.readiness(ctx)


@router.get("/alerts", response_model=list[AlertOut], tags=["analytics"])
async def alerts(ctx: Ctx, kind: str | None = None) -> list[Alert]:
    return await insights.list_alerts(ctx, kind)


@router.get("/audit/{resource_type}/{resource_id}", response_model=list[AuditOut], tags=["audit"])
async def timeline(resource_type: str, resource_id: UUID, ctx: Ctx) -> list[AuditEvent]:
    return await insights.timeline(ctx, resource_type, resource_id)
