import hashlib
from dataclasses import asdict
from typing import Any
from uuid import UUID

from sqlalchemy import delete, func, select

from obligation_graph.application.context import Context
from obligation_graph.application.dto import ActIn, ActLinkIn, ActPatch, RepealIn, VersionIn
from obligation_graph.application.graph import graph
from obligation_graph.domain import diff as diffing
from obligation_graph.domain.acts import NON_NORMATIVE, ActKind, Sphere, legal_force
from obligation_graph.domain.entry_into_force import PublicationFacts, compute
from obligation_graph.domain.errors import Conflict, DomainError
from obligation_graph.domain.graph import Relation
from obligation_graph.domain.lifecycle import EDITORS
from obligation_graph.domain.provisions import Provision as ParsedProvision
from obligation_graph.domain.provisions import normalize, parse
from obligation_graph.domain.sunset import SunsetCheck, check_sunset
from obligation_graph.infrastructure.db.models import (
    Act,
    ActLink,
    ActVersion,
    Alert,
    ChangeEvent,
    Obligation,
    Provision,
    ProvisionChange,
)


async def create_act(ctx: Context, data: ActIn) -> Act:
    ctx.require(EDITORS)
    act = Act(
        tenant_id=ctx.tenant_id,
        **data.model_dump(exclude={"official_url"}),
        official_url=str(data.official_url) if data.official_url else None,
    )
    ctx.session.add(act)
    await ctx.session.flush()
    await ctx.audit("act", act.id, "ACT_CREATED", title=act.title, kind=act.kind)
    await ctx.touch_graph()
    return act


async def list_acts(ctx: Context) -> list[Act]:
    rows = await ctx.session.execute(select(Act).where(Act.tenant_id == ctx.tenant_id).order_by(Act.created_at))
    return list(rows.scalars())


async def patch_act(ctx: Context, act_id: UUID, data: ActPatch) -> Act:
    ctx.require(EDITORS)
    act = await ctx.get(Act, act_id, "акт")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(act, field, value)
    await ctx.audit("act", act.id, "ACT_UPDATED", **data.model_dump(mode="json", exclude_unset=True))
    return act


async def latest_version(ctx: Context, act_id: UUID) -> ActVersion | None:
    row = await ctx.session.execute(
        select(ActVersion).where(ActVersion.act_id == act_id).order_by(ActVersion.number.desc()).limit(1)
    )
    return row.scalar_one_or_none()


async def current_provisions(ctx: Context, act_id: UUID) -> list[Provision]:
    rows = await ctx.session.execute(select(Provision).where(Provision.act_id == act_id).order_by(Provision.ordinal))
    return list(rows.scalars())


def checksum(text: str) -> str:
    return hashlib.sha256(normalize(text).encode()).hexdigest()


async def add_version(ctx: Context, act_id: UUID, data: VersionIn) -> dict[str, Any]:
    ctx.require(EDITORS)
    act = await ctx.get(Act, act_id, "акт")
    if act.repealed_on is not None:
        raise Conflict("акт утратил силу: новые редакции не принимаются")
    parsed = parse(data.text)
    if not parsed:
        raise DomainError("в тексте не найдено ни одного положения")
    previous = await latest_version(ctx, act_id)
    digest = checksum(data.text)
    if previous is not None and previous.checksum == digest:
        raise Conflict("текст совпадает с действующей редакцией")
    facts = PublicationFacts(
        kind=ActKind(act.kind),
        sphere=Sphere(act.sphere),
        published_on=data.published_on,
        establishes_mandatory_requirements=act.establishes_requirements,
        stated_effective_date=data.stated_effective_date,
        registered_by_minjust=data.registered_by_minjust,
        exception_247=data.exception_247,
        next_tax_period_start=data.next_tax_period_start,
    )
    eif = compute(facts)
    version = ActVersion(
        act_id=act_id,
        number=(previous.number + 1) if previous else 1,
        label=data.label,
        text=data.text,
        checksum=digest,
        published_on=data.published_on,
        publication_source=data.publication_source,
        stated_effective_date=data.stated_effective_date,
        registered_by_minjust=data.registered_by_minjust,
        exception_247=data.exception_247.value,
        next_tax_period_start=data.next_tax_period_start,
        effective_date=eif.effective_date,
        applicable=eif.applicable,
        eif_rule=eif.rule,
        eif_basis=eif.basis,
        eif_warnings=eif.warnings,
        earliest_compliant_247=eif.earliest_compliant_247,
    )
    ctx.session.add(version)
    await ctx.session.flush()
    change: ChangeEvent | None = None
    old = await current_provisions(ctx, act_id)
    if previous is not None:
        result = diffing.diff([ParsedProvision(p.key, p.text, p.ordinal) for p in old], parsed)
        if result.changes:
            change = ChangeEvent(
                tenant_id=ctx.tenant_id,
                act_id=act_id,
                from_version_id=previous.id,
                to_version_id=version.id,
                severity=result.severity.name,
                effective_date=eif.effective_date,
            )
            ctx.session.add(change)
            await ctx.session.flush()
            for c in result.changes:
                ctx.session.add(
                    ProvisionChange(
                        change_id=change.id,
                        key=c.key,
                        kind=c.kind.value,
                        old_text=c.old_text,
                        new_text=c.new_text,
                        similarity=c.similarity,
                        severity=c.severity.name,
                        details={
                            "modalities_added": list(c.modalities_added),
                            "modalities_removed": list(c.modalities_removed),
                            "old_term": asdict(c.old_term) if c.old_term else None,
                            "new_term": asdict(c.new_term) if c.new_term else None,
                            "notes": list(c.notes),
                        },
                    )
                )
    await ctx.session.execute(delete(Provision).where(Provision.act_id == act_id))
    ctx.session.add_all(
        Provision(act_id=act_id, version_id=version.id, key=p.key, text=p.text, ordinal=p.ordinal) for p in parsed
    )
    keys = {p.key for p in parsed}
    stale = (
        await ctx.session.execute(
            select(Obligation.id, Obligation.provision_key).where(
                Obligation.act_id == act_id, Obligation.status.not_in(("CLOSED", "NOT_APPLICABLE"))
            )
        )
    ).all()
    orphaned = [{"obligation_id": oid, "provision_key": key} for oid, key in stale if key not in keys]
    await ctx.audit(
        "act",
        act_id,
        "VERSION_ADDED",
        version=version.number,
        checksum=digest,
        change_id=str(change.id) if change else None,
    )
    await ctx.touch_graph()
    return {"version": version, "change": change, "orphaned_obligations": orphaned, "provisions": len(parsed)}


async def list_versions(ctx: Context, act_id: UUID) -> list[ActVersion]:
    await ctx.get(Act, act_id, "акт")
    rows = await ctx.session.execute(select(ActVersion).where(ActVersion.act_id == act_id).order_by(ActVersion.number))
    return list(rows.scalars())


async def list_provisions(ctx: Context, act_id: UUID) -> list[Provision]:
    await ctx.get(Act, act_id, "акт")
    return await current_provisions(ctx, act_id)


async def link_acts(ctx: Context, source_id: UUID, data: ActLinkIn) -> ActLink:
    ctx.require(EDITORS)
    source = await ctx.get(Act, source_id, "акт")
    target = await ctx.get(Act, data.target_act_id, "акт")
    src_kind, dst_kind = ActKind(source.kind), ActKind(target.kind)
    if data.relation is Relation.CLARIFIES:
        if src_kind not in (ActKind.OFFICIAL_CLARIFICATION, ActKind.COMPLIANCE_GUIDE):
            raise DomainError("разъяснять может только официальное разъяснение или руководство (ст. 14 247-ФЗ)")
        if dst_kind in NON_NORMATIVE:
            raise DomainError("разъясняется нормативный правовой акт, а не другой ненормативный документ")
    else:
        if src_kind in NON_NORMATIVE or dst_kind in NON_NORMATIVE:
            raise DomainError("делегирование полномочий возможно только между нормативными актами")
        if legal_force(src_kind) <= legal_force(dst_kind):
            raise DomainError("полномочие устанавливается актом большей юридической силы (ч. 2–3 ст. 2 247-ФЗ)")
        (await graph(ctx)).assert_can_empower(source.id, target.id)
    exists = await ctx.session.execute(
        select(ActLink.id).where(
            ActLink.source_id == source.id, ActLink.target_id == target.id, ActLink.relation == data.relation.value
        )
    )
    if exists.scalar_one_or_none():
        raise Conflict("такая связь уже есть")
    link = ActLink(tenant_id=ctx.tenant_id, source_id=source.id, target_id=target.id, relation=data.relation.value)
    ctx.session.add(link)
    await ctx.session.flush()
    await ctx.audit("act", source.id, "ACT_LINKED", target=str(target.id), relation=data.relation.value)
    await ctx.touch_graph()
    return link


async def repeal(ctx: Context, act_id: UUID, data: RepealIn) -> dict[str, Any]:
    ctx.require(EDITORS)
    act = await ctx.get(Act, act_id, "акт")
    if act.repealed_on is not None:
        raise Conflict("акт уже утратил силу")
    derogations = (await graph(ctx)).derogations(act.id)
    act.repealed_on = data.repealed_on
    titles = dict(
        (await ctx.session.execute(select(Act.id, Act.title).where(Act.id.in_([d.act for d in derogations])))).all()
    )
    alerts = 0
    for d in derogations:
        for ob in d.obligations:
            ctx.session.add(
                Alert(
                    tenant_id=ctx.tenant_id,
                    obligation_id=ob,
                    kind="DEROGATION",
                    due_on=data.repealed_on,
                    message=f"Акт «{titles[d.act]}» не подлежит применению: отменён акт-основание (ч. 8 ст. 3 247-ФЗ)",
                )
            )
            alerts += 1
    own = (
        await ctx.session.execute(
            select(func.count()).where(
                Obligation.act_id == act.id, Obligation.status.not_in(("CLOSED", "NOT_APPLICABLE"))
            )
        )
    ).scalar_one()
    await ctx.audit("act", act.id, "ACT_REPEALED", repealed_on=data.repealed_on.isoformat(), derogated=len(derogations))
    await ctx.touch_graph()
    return {
        "act_id": act.id,
        "repealed_on": data.repealed_on,
        "own_open_obligations": own,
        "derogated_acts": [
            {
                "act_id": d.act,
                "title": titles[d.act],
                "caused_by": d.caused_by,
                "depth": d.depth,
                "obligations": list(d.obligations),
                "needs_review": d.depth > 1,
            }
            for d in derogations
        ],
        "alerts_created": alerts,
        "basis": ["247FZ_3_8"],
    }


async def sunset(ctx: Context, act_id: UUID) -> SunsetCheck:
    act = await ctx.get(Act, act_id, "акт")
    version = await latest_version(ctx, act_id)
    return check_sunset(
        ActKind(act.kind),
        act.establishes_requirements,
        version.effective_date if version else None,
        act.expires_on,
        act.extended_until,
        act.sunset_exception,
    )
