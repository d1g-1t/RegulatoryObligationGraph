from dataclasses import asdict
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from obligation_graph.application.context import Context
from obligation_graph.application.graph import effective_dates, graph, obligation_due
from obligation_graph.domain.acts import ActKind
from obligation_graph.domain.sunset import check_sunset
from obligation_graph.infrastructure.db.models import (
    Act,
    ActVersion,
    Alert,
    AuditEvent,
    ChangeEvent,
    Evidence,
    Obligation,
    Task,
)

ACTIVE = ("OPEN", "IN_PROGRESS", "IMPLEMENTED", "ATTESTED")


async def gaps(ctx: Context) -> dict[str, Any]:
    return asdict((await graph(ctx)).gaps())


async def conflicts(ctx: Context) -> list[dict[str, Any]]:
    return [asdict(c) for c in (await graph(ctx)).conflicts()]


async def schedule(ctx: Context) -> list[dict[str, Any]]:
    today = ctx.clock.today()
    return [
        {**asdict(i), "late": i.latest_start is not None and i.latest_start < today}
        for i in (await graph(ctx)).schedule()
    ]


async def export(ctx: Context) -> dict[str, object]:
    return (await graph(ctx)).export()


async def readiness(ctx: Context) -> dict[str, Any]:
    key = f"rog:{ctx.tenant_id}:readiness:{await ctx.graph_revision()}:{ctx.clock.today().isoformat()}"
    cached = await ctx.cache.get_json(key)
    if cached is not None:
        return {**cached, "cached": True}
    t = ctx.tenant_id
    by_status = dict(
        (
            await ctx.session.execute(
                select(Obligation.status, func.count()).where(Obligation.tenant_id == t).group_by(Obligation.status)
            )
        ).all()
    )
    today = ctx.clock.today()
    eff = await effective_dates(ctx)
    active = (
        (await ctx.session.execute(select(Obligation).where(Obligation.tenant_id == t, Obligation.status.in_(ACTIVE))))
        .scalars()
        .all()
    )
    dues = [obligation_due(o, eff.get(o.act_id), today) for o in active if o.status != "ATTESTED"]
    soon = today + timedelta(days=ctx.settings.due_soon_days)
    evidence = dict(
        (
            await ctx.session.execute(
                select(Evidence.status, func.count()).where(Evidence.tenant_id == t).group_by(Evidence.status)
            )
        ).all()
    )
    total_evidence = sum(evidence.values())
    open_changes = (
        await ctx.session.execute(
            select(func.count()).where(ChangeEvent.tenant_id == t, ChangeEvent.triage_status.in_(("NEW", "IN_REVIEW")))
        )
    ).scalar_one()
    overdue_tasks = (
        await ctx.session.execute(
            select(func.count()).where(Task.tenant_id == t, Task.status == "OPEN", Task.due_on < today)
        )
    ).scalar_one()
    g = (await graph(ctx)).gaps()
    result = {
        "total_obligations": sum(by_status.values()),
        "by_status": by_status,
        "due_within_window": sum(1 for d in dues if d is not None and today <= d <= soon),
        "overdue_obligations": sum(1 for d in dues if d is not None and d < today),
        "overdue_tasks": overdue_tasks,
        "untriaged_changes": open_changes,
        "uncontrolled_obligations": len(g.uncontrolled_obligations),
        "evidence_acceptance_pct": round(100 * evidence.get("ACCEPTED", 0) / total_evidence, 1)
        if total_evidence
        else 0.0,
        "window_days": ctx.settings.due_soon_days,
    }
    await ctx.cache.set_json(key, result, ctx.settings.readiness_cache_ttl_seconds)
    return {**result, "cached": False}


async def timeline(ctx: Context, resource_type: str, resource_id: UUID) -> list[AuditEvent]:
    rows = await ctx.session.execute(
        select(AuditEvent)
        .where(
            AuditEvent.tenant_id == ctx.tenant_id,
            AuditEvent.resource_type == resource_type,
            AuditEvent.resource_id == resource_id,
        )
        .order_by(AuditEvent.created_at)
    )
    return list(rows.scalars())


async def list_alerts(ctx: Context, kind: str | None) -> list[Alert]:
    query = select(Alert).where(Alert.tenant_id == ctx.tenant_id)
    if kind:
        query = query.where(Alert.kind == kind)
    return list((await ctx.session.execute(query.order_by(Alert.due_on, Alert.created_at))).scalars())


async def scan(session: AsyncSession, today: date, window_days: int) -> dict[str, int]:
    latest = select(ActVersion.act_id, func.max(ActVersion.number).label("n")).group_by(ActVersion.act_id).subquery()
    versions = {
        v.act_id: v
        for v in (
            await session.execute(
                select(ActVersion).join(
                    latest, (latest.c.act_id == ActVersion.act_id) & (latest.c.n == ActVersion.number)
                )
            )
        ).scalars()
    }
    acts = {a.id: a for a in (await session.execute(select(Act))).scalars()}
    obligations = (await session.execute(select(Obligation).where(Obligation.status.in_(ACTIVE[:3])))).scalars().all()
    rows: list[dict[str, Any]] = []
    horizon = today + timedelta(days=window_days)
    for ob in obligations:
        version = versions.get(ob.act_id)
        eff = version.effective_date if version and version.applicable else None
        due = obligation_due(ob, eff, today)
        if due is not None and due <= horizon:
            rows.append(
                {
                    "tenant_id": ob.tenant_id,
                    "obligation_id": ob.id,
                    "kind": "OVERDUE" if due < today else "DUE_SOON",
                    "due_on": due,
                    "message": f"Срок исполнения «{ob.title}» — {due.isoformat()}",
                }
            )
        act = acts[ob.act_id]
        check = check_sunset(
            ActKind(act.kind),
            act.establishes_requirements,
            eff,
            act.expires_on,
            act.extended_until,
            act.sunset_exception,
        )
        if check.expires_on is not None and check.expires_on <= horizon:
            rows.append(
                {
                    "tenant_id": ob.tenant_id,
                    "obligation_id": ob.id,
                    "kind": "SUNSET",
                    "due_on": check.expires_on,
                    "message": f"Срок действия акта «{act.title}» истекает {check.expires_on.isoformat()} "
                    "(ч. 4 ст. 3 247-ФЗ)",
                }
            )
    created = 0
    if rows:
        stmt = insert(Alert).values(rows).on_conflict_do_nothing(index_elements=["obligation_id", "kind", "due_on"])
        created = len((await session.execute(stmt.returning(Alert.id))).all())
    return {"checked": len(obligations), "created": created}
