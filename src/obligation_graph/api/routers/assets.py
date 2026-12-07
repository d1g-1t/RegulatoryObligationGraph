from uuid import UUID

from fastapi import APIRouter

from obligation_graph.api.deps import Ctx
from obligation_graph.api.schemas import AssetOut, LinkOut
from obligation_graph.application import assets
from obligation_graph.application.dto import AssetIn, AssetLinkIn
from obligation_graph.domain.graph import AssetKind
from obligation_graph.infrastructure.db.models import Asset, AssetLink

router = APIRouter(prefix="/assets", tags=["assets"])


@router.post("", response_model=AssetOut, status_code=201)
async def create_asset(data: AssetIn, ctx: Ctx) -> Asset:
    return await assets.create_asset(ctx, data)


@router.get("", response_model=list[AssetOut])
async def list_assets(ctx: Ctx, kind: AssetKind | None = None) -> list[Asset]:
    return await assets.list_assets(ctx, kind.value if kind else None)


@router.get("/{asset_id}", response_model=AssetOut)
async def get_asset(asset_id: UUID, ctx: Ctx) -> Asset:
    return await ctx.get(Asset, asset_id, "объект")


@router.post("/{asset_id}/links", response_model=LinkOut, status_code=201)
async def link_assets(asset_id: UUID, data: AssetLinkIn, ctx: Ctx) -> AssetLink:
    return await assets.link_assets(ctx, asset_id, data)
