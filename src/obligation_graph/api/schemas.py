from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class TokenOut(Out):
    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"


class MeOut(Out):
    id: UUID
    tenant_id: UUID
    email: str
    full_name: str
    role: str


class ActOut(Out):
    id: UUID
    kind: str
    sphere: str
    title: str
    number: str | None
    signed_on: date | None
    issuer: str
    official_url: str | None
    establishes_requirements: bool
    sunset_exception: bool
    expires_on: date | None
    extended_until: date | None
    repealed_on: date | None
    created_at: datetime


class NormOut(Out):
    code: str
    citation: str
    quote: str


class VersionOut(Out):
    id: UUID
    act_id: UUID
    number: int
    label: str
    checksum: str
    published_on: date | None
    publication_source: str | None
    stated_effective_date: date | None
    registered_by_minjust: bool | None
    exception_247: str
    effective_date: date | None
    applicable: bool
    eif_rule: str
    eif_basis: list[str]
    eif_warnings: list[str]
    earliest_compliant_247: date | None
    created_at: datetime


class ChangeOut(Out):
    id: UUID
    act_id: UUID
    from_version_id: UUID
    to_version_id: UUID
    severity: str
    triage_status: str
    triage_reason: str | None
    effective_date: date | None
    created_at: datetime


class OrphanOut(Out):
    obligation_id: UUID
    provision_key: str


class VersionResultOut(Out):
    version: VersionOut
    change: ChangeOut | None
    orphaned_obligations: list[OrphanOut]
    provisions: int
    norms: list[NormOut]


class ProvisionOut(Out):
    key: str
    text: str
    ordinal: int


class ProvisionChangeOut(Out):
    key: str
    kind: str
    old_text: str | None
    new_text: str | None
    similarity: float
    severity: str
    details: dict[str, Any]


class ChangeDetailOut(Out):
    change: ChangeOut
    provisions: list[ProvisionChangeOut]


class LinkOut(Out):
    id: UUID
    source_id: UUID
    target_id: UUID
    relation: str


class ObligationOut(Out):
    id: UUID
    act_id: UUID
    provision_key: str
    title: str
    addressee: str
    required_action: str
    is_mandatory_requirement: bool
    status: str
    impact_level: str
    due_rule: dict[str, Any]
    lead_time_days: int
    owner_id: UUID | None
    status_reason: str | None
    created_at: datetime
    updated_at: datetime


class ObligationView(Out):
    obligation: ObligationOut
    next_due: date | None


class ObligationDetail(ObligationView):
    effective_date: date | None
    act_applicable: bool
    safe_harbor_acts: list[UUID]


class CreatedObligation(ObligationView):
    rule_source: str


class OccurrenceOut(Out):
    raw_due: date
    due: date
    shifted: bool
    period_start: date | None
    period_end: date | None


class DeadlinesOut(Out):
    obligation_id: UUID | None = None
    rule: dict[str, Any]
    effective_date: date | None
    occurrences: list[OccurrenceOut]
    basis: list[str]


class AssetOut(Out):
    id: UUID
    kind: str
    name: str
    description: str | None
    owner: str | None
    created_at: datetime


class MappingOut(Out):
    id: UUID
    obligation_id: UUID
    asset_id: UUID
    rationale: str
    created_by: UUID
    created_at: datetime


class AssessmentOut(Out):
    id: UUID
    obligation_id: UUID
    level: str
    rationale: str
    assessed_by: UUID
    created_at: datetime


class TaskOut(Out):
    id: UUID
    obligation_id: UUID
    title: str
    description: str
    status: str
    assignee_id: UUID | None
    due_on: date | None
    completed_at: datetime | None
    created_at: datetime


class EvidenceOut(Out):
    id: UUID
    obligation_id: UUID
    asset_id: UUID | None
    title: str
    uri: str
    sha256: str | None
    status: str
    submitted_by: UUID
    reviewed_by: UUID | None
    review_note: str | None
    created_at: datetime


class AttestationOut(Out):
    id: UUID
    obligation_id: UUID
    attestor_id: UUID
    result: str
    note: str | None
    relied_on_act_id: UUID | None
    safe_harbor_basis: str | None
    evidence_ids: list[str]
    created_at: datetime


class SunsetOut(Out):
    required: bool
    limit: date | None
    expires_on: date | None
    basis: list[str]
    warnings: list[str]


class EntryIntoForceOut(Out):
    effective_date: date | None
    applicable: bool
    rule: str
    basis: list[NormOut]
    warnings: list[str]
    earliest_compliant_247: date | None


class AlertOut(Out):
    id: UUID
    obligation_id: UUID
    kind: str
    due_on: date
    message: str
    created_at: datetime


class AuditOut(Out):
    id: UUID
    actor_id: UUID | None
    action: str
    payload: dict[str, Any]
    created_at: datetime


class CalendarOut(Out):
    year: int
    decree: str | None
    non_working_days: list[date]
    working_days: int
