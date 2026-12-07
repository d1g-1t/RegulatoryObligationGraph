from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select

from obligation_graph.application.acts import latest_version
from obligation_graph.application.context import Context
from obligation_graph.application.dto import (
    AttestationIn,
    EvidenceIn,
    EvidenceReviewIn,
    ImpactAssessmentIn,
    MappingIn,
    ObligationIn,
    ObligationLinkIn,
    TaskIn,
    TransitionIn,
)
from obligation_graph.application.graph import effective_dates, graph, obligation_due
from obligation_graph.domain.acts import ActKind, can_establish_obligations
from obligation_graph.domain.deadlines import DueKind, DueRule, occurrences
from obligation_graph.domain.diff import extract_term
from obligation_graph.domain.errors import Conflict, DomainError, InvalidTransition
from obligation_graph.domain.graph import Relation
from obligation_graph.domain.lifecycle import (
    EDITORS,
    EXECUTORS,
    REVIEWERS,
    Action,
    AttestationResult,
    EvidenceStatus,
    ObligationStatus,
    TaskStatus,
    transition,
)
from obligation_graph.infrastructure.db.models import (
    Act,
    Asset,
    Attestation,
    Evidence,
    ImpactAssessment,
    Mapping,
    Obligation,
    ObligationLink,
    Provision,
    Task,
    User,
)


async def _with_due(ctx: Context, items: list[Obligation]) -> list[tuple[Obligation, date | None]]:
    eff = await effective_dates(ctx)
    today = ctx.clock.today()
    return [(o, obligation_due(o, eff.get(o.act_id), today)) for o in items]


async def create(ctx: Context, data: ObligationIn) -> dict[str, Any]:
    ctx.require(EDITORS)
    act = await ctx.get(Act, data.act_id, "акт")
    if not can_establish_obligations(ActKind(act.kind)):
        raise DomainError(
            "разъяснения и руководства не устанавливают новых обязательных требований (ч. 1 ст. 14 247-ФЗ)"
        )
    if act.repealed_on is not None:
        raise Conflict("акт утратил силу")
    provision = (
        await ctx.session.execute(
            select(Provision).where(Provision.act_id == act.id, Provision.key == data.provision_key)
        )
    ).scalar_one_or_none()
    if provision is None:
        raise DomainError(f"в действующей редакции нет положения «{data.provision_key}»")
    if data.owner_id is not None:
        await ctx.get(User, data.owner_id, "пользователь")
    suggested = extract_term(provision.text)
    if data.due_rule is not None:
        rule = data.due_rule.to_rule()
    elif suggested is not None:
        rule = DueRule(DueKind.AFTER_EFFECTIVE, term=suggested)
    else:
        rule = DueRule(DueKind.ON_EFFECTIVE)
    ob = Obligation(
        tenant_id=ctx.tenant_id,
        act_id=act.id,
        provision_key=data.provision_key,
        title=data.title,
        addressee=data.addressee,
        required_action=data.required_action,
        is_mandatory_requirement=data.is_mandatory_requirement,
        due_rule=rule.to_dict(),
        lead_time_days=data.lead_time_days,
        owner_id=data.owner_id,
    )
    ctx.session.add(ob)
    await ctx.session.flush()
    await ctx.audit("obligation", ob.id, "OBLIGATION_CREATED", act=str(act.id), provision=data.provision_key)
    await ctx.touch_graph()
    (pair,) = await _with_due(ctx, [ob])
    source = "explicit" if data.due_rule else "provision_text" if suggested else "on_effective_default"
    return {"obligation": ob, "next_due": pair[1], "rule_source": source}


async def list_obligations(
    ctx: Context, status: str | None, act_id: UUID | None, due_before: date | None, limit: int, offset: int
) -> list[tuple[Obligation, date | None]]:
    query = select(Obligation).where(Obligation.tenant_id == ctx.tenant_id)
    if status:
        query = query.where(Obligation.status == status)
    if act_id:
        query = query.where(Obligation.act_id == act_id)
    rows = list((await ctx.session.execute(query.order_by(Obligation.created_at))).scalars())
    pairs = await _with_due(ctx, rows)
    if due_before:
        pairs = [(o, d) for o, d in pairs if d is not None and d <= due_before]
    return pairs[offset : offset + limit]


async def get(ctx: Context, obligation_id: UUID) -> dict[str, Any]:
    ob = await ctx.get(Obligation, obligation_id, "обязанность")
    (pair,) = await _with_due(ctx, [ob])
    g = await graph(ctx)
    version = await latest_version(ctx, ob.act_id)
    return {
        "obligation": ob,
        "next_due": pair[1],
        "effective_date": version.effective_date if version else None,
        "act_applicable": bool(version and version.applicable),
        "safe_harbor_acts": g.safe_harbor(ob.id),
    }


async def deadlines(ctx: Context, obligation_id: UUID, count: int, event: date | None) -> dict[str, Any]:
    ob = await ctx.get(Obligation, obligation_id, "обязанность")
    eff = (await effective_dates(ctx)).get(ob.act_id)
    rule = DueRule.from_dict(ob.due_rule)
    found = occurrences(rule, eff, ctx.clock.today(), count, event)
    return {
        "obligation_id": ob.id,
        "rule": rule.to_dict(),
        "effective_date": eff,
        "occurrences": found,
        "basis": ["GK_190", "GK_191", "GK_192", "GK_193", "TK_112"],
    }


async def apply_transition(ctx: Context, obligation_id: UUID, data: TransitionIn) -> Obligation:
    ob = await ctx.get(Obligation, obligation_id, "обязанность")
    if data.action is Action.ATTEST:
        raise InvalidTransition("аттестация выполняется через отдельный эндпоинт с доказательствами")
    ctx.require(EXECUTORS if data.action in (Action.START, Action.IMPLEMENT) else EDITORS)
    before = ob.status
    ob.status = transition(ObligationStatus(ob.status), data.action, data.reason).value
    ob.status_reason = data.reason
    ob.updated_at = datetime.now(UTC)
    await ctx.audit("obligation", ob.id, f"STATUS_{data.action}", before=before, after=ob.status, reason=data.reason)
    await ctx.touch_graph()
    return ob


async def _link(ctx: Context, obligation_id: UUID, data: ObligationLinkIn, relation: Relation) -> ObligationLink:
    ctx.require(EDITORS)
    a = await ctx.get(Obligation, obligation_id, "обязанность")
    b = await ctx.get(Obligation, data.other_id, "обязанность")
    if relation is Relation.PRECEDES:
        (await graph(ctx)).assert_can_precede(a.id, b.id)
    elif a.id == b.id:
        raise DomainError("обязанность не может противоречить самой себе")
    pairs = [(a.id, b.id)] if relation is Relation.PRECEDES else [(a.id, b.id), (b.id, a.id)]
    for src, dst in pairs:
        dup = await ctx.session.execute(
            select(ObligationLink.id).where(
                ObligationLink.source_id == src,
                ObligationLink.target_id == dst,
                ObligationLink.relation == relation.value,
            )
        )
        if dup.scalar_one_or_none():
            raise Conflict("такая связь уже есть")
    link = ObligationLink(
        tenant_id=ctx.tenant_id, source_id=a.id, target_id=b.id, relation=relation.value, note=data.note
    )
    ctx.session.add(link)
    await ctx.session.flush()
    await ctx.audit("obligation", a.id, f"LINK_{relation.value}", other=str(b.id))
    await ctx.touch_graph()
    return link


async def add_prerequisite(ctx: Context, obligation_id: UUID, data: ObligationLinkIn) -> ObligationLink:
    return await _link(ctx, obligation_id, data, Relation.PRECEDES)


async def add_conflict(ctx: Context, obligation_id: UUID, data: ObligationLinkIn) -> ObligationLink:
    return await _link(ctx, obligation_id, data, Relation.CONFLICTS)


async def map_asset(ctx: Context, obligation_id: UUID, data: MappingIn) -> Mapping:
    ctx.require(EDITORS)
    ob = await ctx.get(Obligation, obligation_id, "обязанность")
    asset = await ctx.get(Asset, data.asset_id, "объект")
    dup = await ctx.session.execute(
        select(Mapping.id).where(Mapping.obligation_id == ob.id, Mapping.asset_id == asset.id)
    )
    if dup.scalar_one_or_none():
        raise Conflict("обязанность уже связана с этим объектом")
    mapping = Mapping(
        tenant_id=ctx.tenant_id,
        obligation_id=ob.id,
        asset_id=asset.id,
        rationale=data.rationale,
        created_by=ctx.principal.user_id,
    )
    ctx.session.add(mapping)
    await ctx.session.flush()
    await ctx.audit("obligation", ob.id, "MAPPED", asset=str(asset.id), kind=asset.kind)
    await ctx.touch_graph()
    return mapping


async def list_mappings(ctx: Context, obligation_id: UUID) -> list[Mapping]:
    await ctx.get(Obligation, obligation_id, "обязанность")
    rows = await ctx.session.execute(select(Mapping).where(Mapping.obligation_id == obligation_id))
    return list(rows.scalars())


async def assess(ctx: Context, obligation_id: UUID, data: ImpactAssessmentIn) -> ImpactAssessment:
    ctx.require(EDITORS)
    ob = await ctx.get(Obligation, obligation_id, "обязанность")
    row = ImpactAssessment(
        tenant_id=ctx.tenant_id,
        obligation_id=ob.id,
        level=data.level,
        rationale=data.rationale,
        assessed_by=ctx.principal.user_id,
    )
    ob.impact_level = data.level
    ctx.session.add(row)
    await ctx.session.flush()
    await ctx.audit("obligation", ob.id, "IMPACT_ASSESSED", level=data.level)
    return row


async def create_task(ctx: Context, obligation_id: UUID, data: TaskIn) -> Task:
    ctx.require(EXECUTORS)
    ob = await ctx.get(Obligation, obligation_id, "обязанность")
    if ob.status in (ObligationStatus.CLOSED, ObligationStatus.NOT_APPLICABLE):
        raise Conflict("по закрытой обязанности задачи не создаются")
    if data.assignee_id is not None:
        await ctx.get(User, data.assignee_id, "пользователь")
    task = Task(tenant_id=ctx.tenant_id, obligation_id=ob.id, **data.model_dump())
    ctx.session.add(task)
    if ob.status == ObligationStatus.OPEN:
        ob.status = ObligationStatus.IN_PROGRESS.value
        await ctx.touch_graph()
    await ctx.session.flush()
    await ctx.audit("task", task.id, "TASK_CREATED", obligation=str(ob.id))
    return task


async def list_tasks(ctx: Context, obligation_id: UUID) -> list[Task]:
    await ctx.get(Obligation, obligation_id, "обязанность")
    rows = await ctx.session.execute(select(Task).where(Task.obligation_id == obligation_id).order_by(Task.created_at))
    return list(rows.scalars())


async def complete_task(ctx: Context, task_id: UUID) -> Task:
    ctx.require(EXECUTORS)
    task = await ctx.get(Task, task_id, "задача")
    if task.status != TaskStatus.OPEN:
        raise Conflict("задача уже закрыта")
    task.status = TaskStatus.DONE.value
    task.completed_at = datetime.now(UTC)
    await ctx.audit("task", task.id, "TASK_DONE")
    return task


async def add_evidence(ctx: Context, obligation_id: UUID, data: EvidenceIn) -> Evidence:
    ctx.require(EXECUTORS)
    ob = await ctx.get(Obligation, obligation_id, "обязанность")
    if data.asset_id is not None:
        await ctx.get(Asset, data.asset_id, "объект")
        mapped = await ctx.session.execute(
            select(Mapping.id).where(Mapping.obligation_id == ob.id, Mapping.asset_id == data.asset_id)
        )
        if mapped.scalar_one_or_none() is None:
            raise DomainError("доказательство относится к объекту, не связанному с обязанностью")
    item = Evidence(
        tenant_id=ctx.tenant_id, obligation_id=ob.id, submitted_by=ctx.principal.user_id, **data.model_dump()
    )
    ctx.session.add(item)
    await ctx.session.flush()
    await ctx.audit("evidence", item.id, "EVIDENCE_SUBMITTED", obligation=str(ob.id))
    return item


async def list_evidence(ctx: Context, obligation_id: UUID) -> list[Evidence]:
    await ctx.get(Obligation, obligation_id, "обязанность")
    rows = await ctx.session.execute(select(Evidence).where(Evidence.obligation_id == obligation_id))
    return list(rows.scalars())


async def review_evidence(ctx: Context, evidence_id: UUID, data: EvidenceReviewIn) -> Evidence:
    ctx.require(REVIEWERS)
    item = await ctx.get(Evidence, evidence_id, "доказательство")
    if item.status != EvidenceStatus.PENDING:
        raise Conflict("доказательство уже рассмотрено")
    if item.submitted_by == ctx.principal.user_id:
        raise DomainError("нельзя принимать собственное доказательство: нужен второй сотрудник")
    item.status = data.decision
    item.reviewed_by = ctx.principal.user_id
    item.review_note = data.note
    await ctx.audit("evidence", item.id, f"EVIDENCE_{data.decision}", note=data.note)
    await ctx.touch_graph()
    return item


async def attest(ctx: Context, obligation_id: UUID, data: AttestationIn) -> Attestation:
    ctx.require(REVIEWERS)
    ob = await ctx.get(Obligation, obligation_id, "обязанность")
    if ob.status != ObligationStatus.IMPLEMENTED:
        raise InvalidTransition("аттестовать можно только реализованную обязанность")
    accepted = list(
        (
            await ctx.session.execute(
                select(Evidence.id).where(Evidence.obligation_id == ob.id, Evidence.status == EvidenceStatus.ACCEPTED)
            )
        ).scalars()
    )
    basis: str | None = None
    if data.relied_on_act_id is not None:
        harbor = (await graph(ctx)).safe_harbor(ob.id)
        if data.relied_on_act_id not in harbor:
            raise DomainError("документ не является действующим разъяснением акта, из которого следует обязанность")
        relied = await ctx.get(Act, data.relied_on_act_id, "акт")
        basis = "247FZ_14_3" if relied.kind == ActKind.OFFICIAL_CLARIFICATION else "247FZ_14_9"
    if data.result is AttestationResult.COMPLIANT:
        if not accepted:
            raise DomainError("для подтверждения соответствия нужно хотя бы одно принятое доказательство")
        ob.status = transition(ObligationStatus(ob.status), Action.ATTEST).value
    elif data.result is AttestationResult.NON_COMPLIANT:
        ob.status = transition(ObligationStatus(ob.status), Action.REOPEN, "аттестация: несоответствие").value
    record = Attestation(
        tenant_id=ctx.tenant_id,
        obligation_id=ob.id,
        attestor_id=ctx.principal.user_id,
        result=data.result.value,
        note=data.note,
        relied_on_act_id=data.relied_on_act_id,
        safe_harbor_basis=basis,
        evidence_ids=[str(e) for e in accepted],
    )
    ctx.session.add(record)
    await ctx.session.flush()
    await ctx.audit("obligation", ob.id, "ATTESTED", result=data.result.value, safe_harbor=basis)
    await ctx.touch_graph()
    return record


async def list_attestations(ctx: Context, obligation_id: UUID) -> list[Attestation]:
    await ctx.get(Obligation, obligation_id, "обязанность")
    rows = await ctx.session.execute(
        select(Attestation).where(Attestation.obligation_id == obligation_id).order_by(Attestation.created_at)
    )
    return list(rows.scalars())


async def ego(ctx: Context, obligation_id: UUID, radius: int) -> dict[str, object]:
    await ctx.get(Obligation, obligation_id, "обязанность")
    return (await graph(ctx)).ego(obligation_id, radius)
