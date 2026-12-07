from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from obligation_graph.core.clock import Clock
from obligation_graph.core.config import Settings
from obligation_graph.core.security import Principal
from obligation_graph.domain.errors import Forbidden, NotFound
from obligation_graph.domain.lifecycle import Role
from obligation_graph.infrastructure.cache import Cache
from obligation_graph.infrastructure.db.models import AuditEvent, Base, Tenant


@dataclass(slots=True)
class Context:
    session: AsyncSession
    cache: Cache
    clock: Clock
    settings: Settings
    principal: Principal

    @property
    def tenant_id(self) -> UUID:
        return self.principal.tenant_id

    def require(self, roles: frozenset[Role]) -> None:
        if self.principal.role not in roles:
            raise Forbidden(f"роль {self.principal.role} не может выполнить это действие")

    async def get[T: Base](self, model: type[T], ident: UUID, label: str) -> T:
        row = await self.session.get(model, ident)
        if row is None or getattr(row, "tenant_id", self.tenant_id) != self.tenant_id:
            raise NotFound(f"{label} {ident} не найден")
        return row

    async def audit(self, resource_type: str, resource_id: UUID, action: str, **payload: Any) -> None:
        self.session.add(
            AuditEvent(
                tenant_id=self.tenant_id,
                actor_id=self.principal.user_id,
                resource_type=resource_type,
                resource_id=resource_id,
                action=action,
                payload=payload,
            )
        )

    async def touch_graph(self) -> None:
        await self.session.execute(
            update(Tenant).where(Tenant.id == self.tenant_id).values(graph_revision=Tenant.graph_revision + 1)
        )

    async def graph_revision(self) -> int:
        return (
            await self.session.execute(select(Tenant.graph_revision).where(Tenant.id == self.tenant_id))
        ).scalar_one()
