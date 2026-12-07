from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from obligation_graph.core.security import AuthError, Principal, TokenService, hash_password, verify_password
from obligation_graph.domain.lifecycle import Role
from obligation_graph.infrastructure.db.models import Tenant, User

DUMMY_HASH = hash_password("timing-equalizer")


async def login(session: AsyncSession, tokens: TokenService, email: str, password: str) -> dict[str, str]:
    user = (await session.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
    if user is None:
        verify_password(password, DUMMY_HASH)
        raise AuthError("неверный email или пароль")
    if not verify_password(password, user.password_hash) or not user.is_active:
        raise AuthError("неверный email или пароль")
    principal = Principal(user.id, user.tenant_id, Role(user.role))
    return {
        "access_token": tokens.issue(principal, "access"),
        "refresh_token": tokens.issue(principal, "refresh"),
        "token_type": "bearer",
    }


async def refresh(session: AsyncSession, tokens: TokenService, token: str) -> dict[str, str]:
    principal = tokens.verify(token, "refresh")
    user = await session.get(User, principal.user_id)
    if user is None or not user.is_active:
        raise AuthError("пользователь недоступен")
    current = Principal(user.id, user.tenant_id, Role(user.role))
    return {"access_token": tokens.issue(current, "access"), "token_type": "bearer"}


async def ensure_tenant(session: AsyncSession, tenant_id: UUID, name: str) -> Tenant:
    tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        tenant = Tenant(id=tenant_id, name=name)
        session.add(tenant)
        await session.flush()
    return tenant


async def ensure_user(
    session: AsyncSession, tenant_id: UUID, email: str, full_name: str, role: Role, password: str
) -> User:
    user = (await session.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()
    if user is None:
        user = User(
            tenant_id=tenant_id,
            email=email.lower(),
            full_name=full_name,
            role=role.value,
            password_hash=hash_password(password),
        )
        session.add(user)
        await session.flush()
    return user
