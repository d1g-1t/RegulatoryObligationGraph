from typing import Any
from uuid import UUID

from fastapi import APIRouter

from obligation_graph.api.deps import Ctx
from obligation_graph.api.schemas import (
    ActOut,
    LinkOut,
    NormOut,
    ProvisionOut,
    SunsetOut,
    VersionOut,
    VersionResultOut,
)
from obligation_graph.application import acts
from obligation_graph.application.dto import ActIn, ActLinkIn, ActPatch, RepealIn, VersionIn
from obligation_graph.domain.legal_basis import norm
from obligation_graph.domain.sunset import SunsetCheck
from obligation_graph.infrastructure.db.models import Act, ActLink, ActVersion, Provision

router = APIRouter(prefix="/acts", tags=["acts"])


@router.post("", response_model=ActOut, status_code=201)
async def create_act(data: ActIn, ctx: Ctx) -> Act:
    return await acts.create_act(ctx, data)


@router.get("", response_model=list[ActOut])
async def list_acts(ctx: Ctx) -> list[Act]:
    return await acts.list_acts(ctx)


@router.get("/{act_id}", response_model=ActOut)
async def get_act(act_id: UUID, ctx: Ctx) -> Act:
    return await ctx.get(Act, act_id, "акт")


@router.patch("/{act_id}", response_model=ActOut)
async def patch_act(act_id: UUID, data: ActPatch, ctx: Ctx) -> Act:
    return await acts.patch_act(ctx, act_id, data)


@router.post("/{act_id}/versions", response_model=VersionResultOut, status_code=201)
async def add_version(act_id: UUID, data: VersionIn, ctx: Ctx) -> dict[str, Any]:
    result = await acts.add_version(ctx, act_id, data)
    result["norms"] = [norm(code) for code in result["version"].eif_basis]
    return result


@router.get("/{act_id}/versions", response_model=list[VersionOut])
async def list_versions(act_id: UUID, ctx: Ctx) -> list[ActVersion]:
    return await acts.list_versions(ctx, act_id)


@router.get("/{act_id}/provisions", response_model=list[ProvisionOut])
async def list_provisions(act_id: UUID, ctx: Ctx) -> list[Provision]:
    return await acts.list_provisions(ctx, act_id)


@router.post("/{act_id}/links", response_model=LinkOut, status_code=201)
async def link_acts(act_id: UUID, data: ActLinkIn, ctx: Ctx) -> ActLink:
    return await acts.link_acts(ctx, act_id, data)


@router.post("/{act_id}/repeal")
async def repeal(act_id: UUID, data: RepealIn, ctx: Ctx) -> dict[str, Any]:
    result = await acts.repeal(ctx, act_id, data)
    result["norms"] = [NormOut.model_validate(norm(c)).model_dump() for c in result.pop("basis")]
    return result


@router.get("/{act_id}/sunset", response_model=SunsetOut)
async def sunset(act_id: UUID, ctx: Ctx) -> SunsetCheck:
    return await acts.sunset(ctx, act_id)
