from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query

from obligation_graph.api.deps import Ctx
from obligation_graph.api.schemas import (
    AssessmentOut,
    AttestationOut,
    CreatedObligation,
    DeadlinesOut,
    EvidenceOut,
    LinkOut,
    MappingOut,
    ObligationDetail,
    ObligationOut,
    ObligationView,
    TaskOut,
)
from obligation_graph.application import obligations as svc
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
from obligation_graph.domain.lifecycle import ObligationStatus
from obligation_graph.infrastructure.db.models import (
    Attestation,
    Evidence,
    ImpactAssessment,
    Mapping,
    Obligation,
    ObligationLink,
    Task,
)

router = APIRouter(tags=["obligations"])


@router.post("/obligations", response_model=CreatedObligation, status_code=201)
async def create(data: ObligationIn, ctx: Ctx) -> dict[str, Any]:
    return await svc.create(ctx, data)


@router.get("/obligations", response_model=list[ObligationView])
async def list_obligations(
    ctx: Ctx,
    status: ObligationStatus | None = None,
    act_id: UUID | None = None,
    due_before: date | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    pairs = await svc.list_obligations(ctx, status.value if status else None, act_id, due_before, limit, offset)
    return [{"obligation": o, "next_due": d} for o, d in pairs]


@router.get("/obligations/{obligation_id}", response_model=ObligationDetail)
async def get(obligation_id: UUID, ctx: Ctx) -> dict[str, Any]:
    return await svc.get(ctx, obligation_id)


@router.get("/obligations/{obligation_id}/deadlines", response_model=DeadlinesOut)
async def deadlines(
    obligation_id: UUID, ctx: Ctx, count: int = Query(default=4, ge=1, le=24), event_date: date | None = None
) -> dict[str, Any]:
    return await svc.deadlines(ctx, obligation_id, count, event_date)


@router.post("/obligations/{obligation_id}/transitions", response_model=ObligationOut)
async def transition(obligation_id: UUID, data: TransitionIn, ctx: Ctx) -> Obligation:
    return await svc.apply_transition(ctx, obligation_id, data)


@router.post("/obligations/{obligation_id}/prerequisites", response_model=LinkOut, status_code=201)
async def add_prerequisite(obligation_id: UUID, data: ObligationLinkIn, ctx: Ctx) -> ObligationLink:
    return await svc.add_prerequisite(ctx, obligation_id, data)


@router.post("/obligations/{obligation_id}/conflicts", response_model=LinkOut, status_code=201)
async def add_conflict(obligation_id: UUID, data: ObligationLinkIn, ctx: Ctx) -> ObligationLink:
    return await svc.add_conflict(ctx, obligation_id, data)


@router.post("/obligations/{obligation_id}/mappings", response_model=MappingOut, status_code=201)
async def map_asset(obligation_id: UUID, data: MappingIn, ctx: Ctx) -> Mapping:
    return await svc.map_asset(ctx, obligation_id, data)


@router.get("/obligations/{obligation_id}/mappings", response_model=list[MappingOut])
async def list_mappings(obligation_id: UUID, ctx: Ctx) -> list[Mapping]:
    return await svc.list_mappings(ctx, obligation_id)


@router.post("/obligations/{obligation_id}/impact-assessments", response_model=AssessmentOut, status_code=201)
async def assess(obligation_id: UUID, data: ImpactAssessmentIn, ctx: Ctx) -> ImpactAssessment:
    return await svc.assess(ctx, obligation_id, data)


@router.post("/obligations/{obligation_id}/tasks", response_model=TaskOut, status_code=201)
async def create_task(obligation_id: UUID, data: TaskIn, ctx: Ctx) -> Task:
    return await svc.create_task(ctx, obligation_id, data)


@router.get("/obligations/{obligation_id}/tasks", response_model=list[TaskOut])
async def list_tasks(obligation_id: UUID, ctx: Ctx) -> list[Task]:
    return await svc.list_tasks(ctx, obligation_id)


@router.post("/tasks/{task_id}/complete", response_model=TaskOut)
async def complete_task(task_id: UUID, ctx: Ctx) -> Task:
    return await svc.complete_task(ctx, task_id)


@router.post("/obligations/{obligation_id}/evidence", response_model=EvidenceOut, status_code=201)
async def add_evidence(obligation_id: UUID, data: EvidenceIn, ctx: Ctx) -> Evidence:
    return await svc.add_evidence(ctx, obligation_id, data)


@router.get("/obligations/{obligation_id}/evidence", response_model=list[EvidenceOut])
async def list_evidence(obligation_id: UUID, ctx: Ctx) -> list[Evidence]:
    return await svc.list_evidence(ctx, obligation_id)


@router.post("/evidence/{evidence_id}/review", response_model=EvidenceOut)
async def review(evidence_id: UUID, data: EvidenceReviewIn, ctx: Ctx) -> Evidence:
    return await svc.review_evidence(ctx, evidence_id, data)


@router.post("/obligations/{obligation_id}/attestations", response_model=AttestationOut, status_code=201)
async def attest(obligation_id: UUID, data: AttestationIn, ctx: Ctx) -> Attestation:
    return await svc.attest(ctx, obligation_id, data)


@router.get("/obligations/{obligation_id}/attestations", response_model=list[AttestationOut])
async def list_attestations(obligation_id: UUID, ctx: Ctx) -> list[Attestation]:
    return await svc.list_attestations(ctx, obligation_id)


@router.get("/obligations/{obligation_id}/graph")
async def ego(obligation_id: UUID, ctx: Ctx, radius: int = Query(default=2, ge=1, le=5)) -> dict[str, object]:
    return await svc.ego(ctx, obligation_id, radius)
