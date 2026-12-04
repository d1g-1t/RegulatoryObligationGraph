from datetime import UTC, date, datetime
from typing import Any, ClassVar
from uuid import UUID, uuid4

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JsonType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {dict[str, Any]: JsonType, list[Any]: JsonType}


def pk() -> Mapped[UUID]:
    return mapped_column(primary_key=True, default=uuid4)


def utcnow() -> datetime:
    return datetime.now(UTC)


def created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), default=utcnow)


def tenant_fk() -> Mapped[UUID]:
    return mapped_column(ForeignKey("tenants.id", ondelete="CASCADE"), index=True)


class Tenant(Base):
    __tablename__ = "tenants"
    id: Mapped[UUID] = pk()
    name: Mapped[str] = mapped_column(String(200))
    graph_revision: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = created()


class User(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    email: Mapped[str] = mapped_column(String(320), unique=True)
    full_name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(32))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = created()


class Act(Base):
    __tablename__ = "acts"
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    kind: Mapped[str] = mapped_column(String(40))
    sphere: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(500))
    number: Mapped[str | None] = mapped_column(String(100))
    signed_on: Mapped[date | None] = mapped_column(Date)
    issuer: Mapped[str] = mapped_column(String(300))
    official_url: Mapped[str | None] = mapped_column(String(1000))
    establishes_requirements: Mapped[bool] = mapped_column(Boolean, default=True)
    sunset_exception: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_on: Mapped[date | None] = mapped_column(Date)
    extended_until: Mapped[date | None] = mapped_column(Date)
    repealed_on: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = created()


class ActVersion(Base):
    __tablename__ = "act_versions"
    __table_args__ = (UniqueConstraint("act_id", "number"),)
    id: Mapped[UUID] = pk()
    act_id: Mapped[UUID] = mapped_column(ForeignKey("acts.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    checksum: Mapped[str] = mapped_column(String(64))
    published_on: Mapped[date | None] = mapped_column(Date)
    publication_source: Mapped[str | None] = mapped_column(String(300))
    stated_effective_date: Mapped[date | None] = mapped_column(Date)
    registered_by_minjust: Mapped[bool | None] = mapped_column(Boolean)
    exception_247: Mapped[str] = mapped_column(String(40))
    next_tax_period_start: Mapped[date | None] = mapped_column(Date)
    effective_date: Mapped[date | None] = mapped_column(Date)
    applicable: Mapped[bool] = mapped_column(Boolean)
    eif_rule: Mapped[str] = mapped_column(String(300))
    eif_basis: Mapped[list[Any]] = mapped_column(default=list)
    eif_warnings: Mapped[list[Any]] = mapped_column(default=list)
    earliest_compliant_247: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = created()


class Provision(Base):
    __tablename__ = "provisions"
    __table_args__ = (UniqueConstraint("act_id", "key"),)
    id: Mapped[UUID] = pk()
    act_id: Mapped[UUID] = mapped_column(ForeignKey("acts.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[UUID] = mapped_column(ForeignKey("act_versions.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text)
    ordinal: Mapped[int] = mapped_column(Integer)


class ActLink(Base):
    __tablename__ = "act_links"
    __table_args__ = (UniqueConstraint("source_id", "target_id", "relation"),)
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    source_id: Mapped[UUID] = mapped_column(ForeignKey("acts.id", ondelete="CASCADE"))
    target_id: Mapped[UUID] = mapped_column(ForeignKey("acts.id", ondelete="CASCADE"))
    relation: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = created()


class ChangeEvent(Base):
    __tablename__ = "change_events"
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    act_id: Mapped[UUID] = mapped_column(ForeignKey("acts.id", ondelete="CASCADE"), index=True)
    from_version_id: Mapped[UUID] = mapped_column(ForeignKey("act_versions.id", ondelete="CASCADE"))
    to_version_id: Mapped[UUID] = mapped_column(ForeignKey("act_versions.id", ondelete="CASCADE"))
    severity: Mapped[str] = mapped_column(String(10))
    triage_status: Mapped[str] = mapped_column(String(20), default="NEW")
    triage_reason: Mapped[str | None] = mapped_column(Text)
    effective_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = created()


class ProvisionChange(Base):
    __tablename__ = "provision_changes"
    id: Mapped[UUID] = pk()
    change_id: Mapped[UUID] = mapped_column(ForeignKey("change_events.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10))
    old_text: Mapped[str | None] = mapped_column(Text)
    new_text: Mapped[str | None] = mapped_column(Text)
    similarity: Mapped[float] = mapped_column(Float)
    severity: Mapped[str] = mapped_column(String(10))
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Obligation(Base):
    __tablename__ = "obligations"
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    act_id: Mapped[UUID] = mapped_column(ForeignKey("acts.id", ondelete="RESTRICT"), index=True)
    provision_key: Mapped[str] = mapped_column(String(120))
    title: Mapped[str] = mapped_column(String(500))
    addressee: Mapped[str] = mapped_column(String(300))
    required_action: Mapped[str] = mapped_column(Text)
    is_mandatory_requirement: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="OPEN")
    impact_level: Mapped[str] = mapped_column(String(10), default="MEDIUM")
    due_rule: Mapped[dict[str, Any]] = mapped_column()
    lead_time_days: Mapped[int] = mapped_column(Integer, default=0)
    owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    status_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), default=utcnow)


class ObligationLink(Base):
    __tablename__ = "obligation_links"
    __table_args__ = (UniqueConstraint("source_id", "target_id", "relation"),)
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    source_id: Mapped[UUID] = mapped_column(ForeignKey("obligations.id", ondelete="CASCADE"))
    target_id: Mapped[UUID] = mapped_column(ForeignKey("obligations.id", ondelete="CASCADE"))
    relation: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created()


class Asset(Base):
    __tablename__ = "assets"
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    owner: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = created()


class AssetLink(Base):
    __tablename__ = "asset_links"
    __table_args__ = (UniqueConstraint("source_id", "target_id", "relation"),)
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    source_id: Mapped[UUID] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"))
    target_id: Mapped[UUID] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"))
    relation: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = created()


class Mapping(Base):
    __tablename__ = "mappings"
    __table_args__ = (UniqueConstraint("obligation_id", "asset_id"),)
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    obligation_id: Mapped[UUID] = mapped_column(ForeignKey("obligations.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[UUID] = mapped_column(ForeignKey("assets.id", ondelete="CASCADE"))
    rationale: Mapped[str] = mapped_column(Text)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created()


class ImpactAssessment(Base):
    __tablename__ = "impact_assessments"
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    obligation_id: Mapped[UUID] = mapped_column(ForeignKey("obligations.id", ondelete="CASCADE"), index=True)
    level: Mapped[str] = mapped_column(String(10))
    rationale: Mapped[str] = mapped_column(Text)
    assessed_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = created()


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    obligation_id: Mapped[UUID] = mapped_column(ForeignKey("obligations.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="OPEN")
    assignee_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    due_on: Mapped[date | None] = mapped_column(Date)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created()


class Evidence(Base):
    __tablename__ = "evidence"
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    obligation_id: Mapped[UUID] = mapped_column(ForeignKey("obligations.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[UUID | None] = mapped_column(ForeignKey("assets.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(300))
    uri: Mapped[str] = mapped_column(String(1000))
    sha256: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(10), default="PENDING")
    submitted_by: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    review_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created()


class Attestation(Base):
    __tablename__ = "attestations"
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    obligation_id: Mapped[UUID] = mapped_column(ForeignKey("obligations.id", ondelete="CASCADE"), index=True)
    attestor_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    result: Mapped[str] = mapped_column(String(30))
    note: Mapped[str | None] = mapped_column(Text)
    relied_on_act_id: Mapped[UUID | None] = mapped_column(ForeignKey("acts.id", ondelete="SET NULL"))
    safe_harbor_basis: Mapped[str | None] = mapped_column(String(40))
    evidence_ids: Mapped[list[Any]] = mapped_column(default=list)
    created_at: Mapped[datetime] = created()


class Alert(Base):
    __tablename__ = "alerts"
    __table_args__ = (UniqueConstraint("obligation_id", "kind", "due_on"),)
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    obligation_id: Mapped[UUID] = mapped_column(ForeignKey("obligations.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    due_on: Mapped[date] = mapped_column(Date)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created()


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[UUID] = pk()
    tenant_id: Mapped[UUID] = tenant_fk()
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resource_type: Mapped[str] = mapped_column(String(40))
    resource_id: Mapped[UUID] = mapped_column(index=True)
    action: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = created()
