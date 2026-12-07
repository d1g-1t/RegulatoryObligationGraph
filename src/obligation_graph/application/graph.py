from dataclasses import asdict
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from obligation_graph.application.context import Context
from obligation_graph.domain.acts import ActKind
from obligation_graph.domain.deadlines import DueRule, next_due
from obligation_graph.domain.graph import (
    ActNode,
    AssetKind,
    AssetNode,
    ObligationGraph,
    ObligationNode,
    ProvisionNode,
    Relation,
    Snapshot,
)
from obligation_graph.infrastructure.db.models import (
    Act,
    ActLink,
    ActVersion,
    Asset,
    AssetLink,
    Evidence,
    Mapping,
    Obligation,
    ObligationLink,
    Provision,
)


async def effective_dates(ctx: Context) -> dict[UUID, date | None]:
    latest = (
        select(ActVersion.act_id, func.max(ActVersion.number).label("n"))
        .join(Act, Act.id == ActVersion.act_id)
        .where(Act.tenant_id == ctx.tenant_id)
        .group_by(ActVersion.act_id)
        .subquery()
    )
    rows = await ctx.session.execute(
        select(ActVersion.act_id, ActVersion.effective_date, ActVersion.applicable).join(
            latest, (latest.c.act_id == ActVersion.act_id) & (latest.c.n == ActVersion.number)
        )
    )
    return {act_id: eff if applicable else None for act_id, eff, applicable in rows}


def obligation_due(ob: Obligation, effective: date | None, today: date) -> date | None:
    occurrence = next_due(DueRule.from_dict(ob.due_rule), effective, today)
    return occurrence.due if occurrence else None


async def build_snapshot(ctx: Context) -> Snapshot:
    t = ctx.tenant_id
    s = ctx.session
    today = ctx.clock.today()
    eff = await effective_dates(ctx)
    acts = (await s.execute(select(Act).where(Act.tenant_id == t))).scalars().all()
    act_ids = [a.id for a in acts]
    provisions = (
        (await s.execute(select(Provision.act_id, Provision.key).where(Provision.act_id.in_(act_ids)))).all()
        if act_ids
        else []
    )
    obligations = (await s.execute(select(Obligation).where(Obligation.tenant_id == t))).scalars().all()
    accepted = dict(
        (
            await s.execute(
                select(Evidence.asset_id, func.count())
                .where(Evidence.tenant_id == t, Evidence.status == "ACCEPTED", Evidence.asset_id.is_not(None))
                .group_by(Evidence.asset_id)
            )
        ).all()
    )
    assets = (await s.execute(select(Asset).where(Asset.tenant_id == t))).scalars().all()
    act_links = (await s.execute(select(ActLink).where(ActLink.tenant_id == t))).scalars().all()
    ob_links = (await s.execute(select(ObligationLink).where(ObligationLink.tenant_id == t))).scalars().all()
    mappings = (await s.execute(select(Mapping).where(Mapping.tenant_id == t))).scalars().all()
    asset_links = (await s.execute(select(AssetLink).where(AssetLink.tenant_id == t))).scalars().all()
    return Snapshot(
        acts=[ActNode(a.id, ActKind(a.kind), a.title, a.repealed_on) for a in acts],
        provisions=[ProvisionNode(a, k) for a, k in provisions],
        obligations=[
            ObligationNode(
                o.id,
                o.act_id,
                o.provision_key,
                o.title,
                o.status,
                obligation_due(o, eff.get(o.act_id), today),
                o.lead_time_days,
            )
            for o in obligations
        ],
        assets=[AssetNode(a.id, AssetKind(a.kind), a.name, accepted.get(a.id, 0)) for a in assets],
        act_links=[(link.source_id, link.target_id, Relation(link.relation)) for link in act_links],
        obligation_links=[(link.source_id, link.target_id, Relation(link.relation)) for link in ob_links],
        mappings=[(m.obligation_id, m.asset_id) for m in mappings],
        asset_links=[(link.source_id, link.target_id, Relation(link.relation)) for link in asset_links],
    )


def dump(snapshot: Snapshot) -> dict[str, Any]:
    return asdict(snapshot)


def load(data: dict[str, Any]) -> Snapshot:
    def uid(v: str) -> UUID:
        return UUID(str(v))

    def day(v: str | None) -> date | None:
        return date.fromisoformat(v) if v else None

    return Snapshot(
        acts=[ActNode(uid(a["id"]), ActKind(a["kind"]), a["title"], day(a["repealed_on"])) for a in data["acts"]],
        provisions=[ProvisionNode(uid(p["act_id"]), p["key"]) for p in data["provisions"]],
        obligations=[
            ObligationNode(
                uid(o["id"]),
                uid(o["act_id"]),
                o["provision_key"],
                o["title"],
                o["status"],
                day(o["due"]),
                o["lead_time_days"],
            )
            for o in data["obligations"]
        ],
        assets=[
            AssetNode(uid(a["id"]), AssetKind(a["kind"]), a["name"], a["accepted_evidence"]) for a in data["assets"]
        ],
        act_links=[(uid(a), uid(b), Relation(r)) for a, b, r in data["act_links"]],
        obligation_links=[(uid(a), uid(b), Relation(r)) for a, b, r in data["obligation_links"]],
        mappings=[(uid(a), uid(b)) for a, b in data["mappings"]],
        asset_links=[(uid(a), uid(b), Relation(r)) for a, b, r in data["asset_links"]],
    )


async def graph(ctx: Context) -> ObligationGraph:
    revision = await ctx.graph_revision()
    key = f"rog:{ctx.tenant_id}:graph:{revision}:{ctx.clock.today().isoformat()}"
    cached = await ctx.cache.get_json(key)
    if cached is not None:
        return ObligationGraph(load(cached))
    snapshot = await build_snapshot(ctx)
    await ctx.cache.set_json(key, dump(snapshot), ctx.settings.graph_cache_ttl_seconds)
    return ObligationGraph(snapshot)
