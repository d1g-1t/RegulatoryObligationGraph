from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query

from obligation_graph.api.deps import Ctx
from obligation_graph.api.schemas import ChangeDetailOut, ChangeOut
from obligation_graph.application import changes
from obligation_graph.application.dto import TriageIn
from obligation_graph.domain.lifecycle import TriageStatus
from obligation_graph.infrastructure.db.models import ChangeEvent

router = APIRouter(prefix="/changes", tags=["changes"])


@router.get("", response_model=list[ChangeOut])
async def list_changes(
    ctx: Ctx,
    status: TriageStatus | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[ChangeEvent]:
    return await changes.list_changes(ctx, status, limit, offset)


@router.get("/{change_id}", response_model=ChangeDetailOut)
async def get_change(change_id: UUID, ctx: Ctx) -> dict[str, Any]:
    change, items = await changes.get_change(ctx, change_id)
    return {"change": change, "provisions": items}


@router.post("/{change_id}/triage", response_model=ChangeOut)
async def triage(change_id: UUID, data: TriageIn, ctx: Ctx) -> ChangeEvent:
    return await changes.triage_change(ctx, change_id, data)


@router.get("/{change_id}/impact")
async def impact(change_id: UUID, ctx: Ctx) -> dict[str, Any]:
    return await changes.impact(ctx, change_id)
