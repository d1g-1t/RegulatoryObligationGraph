from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, HttpUrl, model_validator

from obligation_graph.domain.acts import ActKind, Sphere
from obligation_graph.domain.deadlines import DueKind, DueRule, Period
from obligation_graph.domain.entry_into_force import Exception247
from obligation_graph.domain.graph import AssetKind, Relation
from obligation_graph.domain.lifecycle import Action, AttestationResult
from obligation_graph.domain.terms import Term, Unit


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginIn(Strict):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class RefreshIn(Strict):
    refresh_token: str = Field(min_length=10)


class ActIn(Strict):
    kind: ActKind
    sphere: Sphere = Sphere.GENERAL
    title: str = Field(min_length=3, max_length=500)
    number: str | None = Field(default=None, max_length=100)
    signed_on: date | None = None
    issuer: str = Field(min_length=2, max_length=300)
    official_url: HttpUrl | None = None
    establishes_requirements: bool = True
    sunset_exception: bool = False
    expires_on: date | None = None


class ActPatch(Strict):
    expires_on: date | None = None
    extended_until: date | None = None


class VersionIn(Strict):
    label: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=10, max_length=2_000_000)
    published_on: date | None = None
    publication_source: str | None = Field(default=None, max_length=300)
    stated_effective_date: date | None = None
    registered_by_minjust: bool | None = None
    exception_247: Exception247 = Exception247.NONE
    next_tax_period_start: date | None = None


class ActLinkIn(Strict):
    target_act_id: UUID
    relation: Literal[Relation.EMPOWERS, Relation.CLARIFIES]


class RepealIn(Strict):
    repealed_on: date


class TriageIn(Strict):
    action: Literal["START_REVIEW", "ACCEPT", "REJECT"]
    reason: str | None = Field(default=None, max_length=2000)


class TermIn(Strict):
    amount: int = Field(ge=1, le=3650)
    unit: Unit


class DueRuleIn(Strict):
    kind: DueKind
    fixed_date: date | None = None
    term: TermIn | None = None
    period: Period | None = None
    day_of_following_month: int | None = Field(default=None, ge=1, le=31)
    months_after_period: int = Field(default=1, ge=1, le=12)

    @model_validator(mode="after")
    def _valid(self) -> "DueRuleIn":
        self.to_rule()
        return self

    def to_rule(self) -> DueRule:
        return DueRule(
            kind=self.kind,
            fixed_date=self.fixed_date,
            term=Term(self.term.amount, self.term.unit) if self.term else None,
            period=self.period,
            day_of_following_month=self.day_of_following_month,
            months_after_period=self.months_after_period,
        )


class ObligationIn(Strict):
    act_id: UUID
    provision_key: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=3, max_length=500)
    addressee: str = Field(min_length=2, max_length=300)
    required_action: str = Field(min_length=3)
    is_mandatory_requirement: bool = True
    due_rule: DueRuleIn | None = None
    lead_time_days: int = Field(default=0, ge=0, le=3650)
    owner_id: UUID | None = None


class TransitionIn(Strict):
    action: Action
    reason: str | None = Field(default=None, max_length=2000)


class ObligationLinkIn(Strict):
    other_id: UUID
    note: str | None = Field(default=None, max_length=2000)


class AssetIn(Strict):
    kind: AssetKind
    name: str = Field(min_length=2, max_length=300)
    description: str | None = None
    owner: str | None = Field(default=None, max_length=200)


class AssetLinkIn(Strict):
    target_asset_id: UUID
    relation: Literal[Relation.DOCUMENTED_IN, Relation.PERFORMED_IN, Relation.RUNS_ON, Relation.OWNED_BY]


class MappingIn(Strict):
    asset_id: UUID
    rationale: str = Field(min_length=3, max_length=2000)


class ImpactAssessmentIn(Strict):
    level: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    rationale: str = Field(min_length=3, max_length=4000)


class TaskIn(Strict):
    title: str = Field(min_length=3, max_length=300)
    description: str = ""
    assignee_id: UUID | None = None
    due_on: date | None = None


class EvidenceIn(Strict):
    title: str = Field(min_length=3, max_length=300)
    uri: str = Field(min_length=3, max_length=1000)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    asset_id: UUID | None = None


class EvidenceReviewIn(Strict):
    decision: Literal["ACCEPTED", "REJECTED"]
    note: str | None = Field(default=None, max_length=2000)


class AttestationIn(Strict):
    result: AttestationResult
    note: str | None = Field(default=None, max_length=4000)
    relied_on_act_id: UUID | None = None


class EntryIntoForceIn(Strict):
    kind: ActKind
    sphere: Sphere = Sphere.GENERAL
    published_on: date | None
    establishes_mandatory_requirements: bool = True
    stated_effective_date: date | None = None
    registered_by_minjust: bool | None = None
    exception_247: Exception247 = Exception247.NONE
    next_tax_period_start: date | None = None


class DeadlineIn(Strict):
    rule: DueRuleIn
    effective_date: date | None = None
    event_date: date | None = None
    after: date | None = None
    count: int = Field(default=3, ge=1, le=24)
