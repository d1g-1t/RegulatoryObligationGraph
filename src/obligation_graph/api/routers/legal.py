from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from obligation_graph.api.deps import get_principal
from obligation_graph.api.schemas import CalendarOut, DeadlinesOut, EntryIntoForceOut, NormOut
from obligation_graph.application.dto import DeadlineIn, EntryIntoForceIn
from obligation_graph.domain.calendar import DECREES, non_working_days
from obligation_graph.domain.deadlines import occurrences
from obligation_graph.domain.entry_into_force import PublicationFacts, compute
from obligation_graph.domain.legal_basis import NORMS, Norm, norm

router = APIRouter(prefix="/legal", tags=["legal"], dependencies=[Depends(get_principal)])


@router.get("/norms", response_model=list[NormOut])
async def norms() -> list[Norm]:
    return list(NORMS.values())


@router.post("/entry-into-force", response_model=EntryIntoForceOut)
async def entry_into_force(data: EntryIntoForceIn) -> dict[str, Any]:
    result = compute(PublicationFacts(**data.model_dump()))
    return {
        "effective_date": result.effective_date,
        "applicable": result.applicable,
        "rule": result.rule,
        "basis": [norm(c) for c in result.basis],
        "warnings": result.warnings,
        "earliest_compliant_247": result.earliest_compliant_247,
    }


@router.post("/deadlines", response_model=DeadlinesOut)
async def deadlines(data: DeadlineIn) -> dict[str, Any]:
    rule = data.rule.to_rule()
    after = data.after or data.effective_date or data.event_date or date.today()
    return {
        "rule": rule.to_dict(),
        "effective_date": data.effective_date,
        "occurrences": occurrences(rule, data.effective_date, after, data.count, data.event_date),
        "basis": ["GK_190", "GK_191", "GK_192", "GK_193", "TK_112"],
    }


@router.get("/calendar/{year}", response_model=CalendarOut)
async def calendar(year: int) -> dict[str, Any]:
    if not 2000 <= year <= 2100:
        raise HTTPException(422, "год вне допустимого диапазона")
    off = sorted(non_working_days(year))
    total = (date(year + 1, 1, 1) - date(year, 1, 1)).days
    decree = DECREES.get(year)
    return {
        "year": year,
        "decree": decree.act if decree else None,
        "non_working_days": off,
        "working_days": total - len(off),
    }
