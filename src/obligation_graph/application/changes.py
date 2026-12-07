from typing import Any
from uuid import UUID

from sqlalchemy import select

from obligation_graph.application.context import Context
from obligation_graph.application.dto import TriageIn
from obligation_graph.application.graph import graph
from obligation_graph.domain.lifecycle import EDITORS, TriageStatus, triage
from obligation_graph.infrastructure.db.models import ChangeEvent, ProvisionChange


async def list_changes(ctx: Context, status: TriageStatus | None, limit: int, offset: int) -> list[ChangeEvent]:
    query = select(ChangeEvent).where(ChangeEvent.tenant_id == ctx.tenant_id)
    if status is not None:
        query = query.where(ChangeEvent.triage_status == status.value)
    rows = await ctx.session.execute(query.order_by(ChangeEvent.created_at.desc()).limit(limit).offset(offset))
    return list(rows.scalars())


async def provision_changes(ctx: Context, change_id: UUID) -> list[ProvisionChange]:
    rows = await ctx.session.execute(select(ProvisionChange).where(ProvisionChange.change_id == change_id))
    return list(rows.scalars())


async def get_change(ctx: Context, change_id: UUID) -> tuple[ChangeEvent, list[ProvisionChange]]:
    change = await ctx.get(ChangeEvent, change_id, "изменение")
    return change, await provision_changes(ctx, change_id)


async def triage_change(ctx: Context, change_id: UUID, data: TriageIn) -> ChangeEvent:
    ctx.require(EDITORS)
    change = await ctx.get(ChangeEvent, change_id, "изменение")
    change.triage_status = triage(TriageStatus(change.triage_status), data.action).value
    change.triage_reason = data.reason
    await ctx.audit("change", change.id, f"TRIAGE_{data.action}", reason=data.reason)
    return change


async def impact(ctx: Context, change_id: UUID) -> dict[str, Any]:
    change, items = await get_change(ctx, change_id)
    g = await graph(ctx)
    hits = g.impact_of_provisions(change.act_id, [c.key for c in items])
    return {
        "change_id": change.id,
        "severity": change.severity,
        "effective_date": change.effective_date,
        "affected": [
            {
                "node": h.node,
                "type": h.node_type.value,
                "label": h.label,
                "distance": h.distance,
                "path": list(h.path),
                "via": [r.value for r in h.via],
            }
            for h in hits
        ],
        "counts": {
            t: sum(1 for h in hits if h.node_type.value == t) for t in ("PROVISION", "OBLIGATION", "ASSET", "ACT")
        },
    }
