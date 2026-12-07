from uuid import UUID

from sqlalchemy import select

from obligation_graph.application.context import Context
from obligation_graph.application.dto import AssetIn, AssetLinkIn
from obligation_graph.domain.errors import Conflict, DomainError
from obligation_graph.domain.lifecycle import EXECUTORS
from obligation_graph.infrastructure.db.models import Asset, AssetLink


async def create_asset(ctx: Context, data: AssetIn) -> Asset:
    ctx.require(EXECUTORS)
    asset = Asset(tenant_id=ctx.tenant_id, **data.model_dump(mode="json"))
    ctx.session.add(asset)
    await ctx.session.flush()
    await ctx.audit("asset", asset.id, "ASSET_CREATED", kind=asset.kind, name=asset.name)
    await ctx.touch_graph()
    return asset


async def list_assets(ctx: Context, kind: str | None) -> list[Asset]:
    query = select(Asset).where(Asset.tenant_id == ctx.tenant_id)
    if kind:
        query = query.where(Asset.kind == kind)
    return list((await ctx.session.execute(query.order_by(Asset.created_at))).scalars())


async def link_assets(ctx: Context, source_id: UUID, data: AssetLinkIn) -> AssetLink:
    ctx.require(EXECUTORS)
    source = await ctx.get(Asset, source_id, "объект")
    target = await ctx.get(Asset, data.target_asset_id, "объект")
    if source.id == target.id:
        raise DomainError("объект не может ссылаться сам на себя")
    exists = await ctx.session.execute(
        select(AssetLink.id).where(
            AssetLink.source_id == source.id,
            AssetLink.target_id == target.id,
            AssetLink.relation == data.relation.value,
        )
    )
    if exists.scalar_one_or_none():
        raise Conflict("такая связь уже есть")
    link = AssetLink(tenant_id=ctx.tenant_id, source_id=source.id, target_id=target.id, relation=data.relation.value)
    ctx.session.add(link)
    await ctx.session.flush()
    await ctx.audit("asset", source.id, "ASSET_LINKED", target=str(target.id), relation=data.relation.value)
    await ctx.touch_graph()
    return link
