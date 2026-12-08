import os
from collections.abc import AsyncIterator
from datetime import date
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import text

from obligation_graph.application.accounts import ensure_tenant
from obligation_graph.core.clock import FrozenClock
from obligation_graph.core.config import Settings
from obligation_graph.core.security import hash_password
from obligation_graph.domain.lifecycle import Role
from obligation_graph.infrastructure.db.models import Base, User
from obligation_graph.infrastructure.db.session import make_engine
from obligation_graph.main import create_app

DB_URL = os.environ.get("ROG_TEST_DATABASE_URL")
REDIS_URL = os.environ.get("ROG_TEST_REDIS_URL")
TODAY = date(2026, 10, 16)
PASSWORD = "demo-password-1"
SECRET = "test-secret-" + "z" * 32
ROLES = {
    "admin": Role.ADMIN,
    "officer": Role.COMPLIANCE_OFFICER,
    "counsel": Role.LEGAL_COUNSEL,
    "owner": Role.CONTROL_OWNER,
    "auditor": Role.AUDITOR,
    "viewer": Role.VIEWER,
}

os.environ.setdefault("ROG_PASETO_SECRET", SECRET)
PASSWORD_HASH = hash_password(PASSWORD)


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    skip = pytest.mark.skip(reason="задайте ROG_TEST_DATABASE_URL и ROG_TEST_REDIS_URL")
    for item in items:
        if "integration" in item.keywords and not (DB_URL and REDIS_URL):
            item.add_marker(skip)


@pytest.fixture(scope="session")
def settings() -> Settings:
    assert DB_URL
    assert REDIS_URL
    return Settings(database_url=DB_URL, redis_url=REDIS_URL, paseto_secret=SECRET, due_soon_days=30)


@pytest.fixture(scope="session")
def migrated(settings: Settings) -> str:
    cfg = Config("alembic.ini")
    cfg.cmd_opts = type("Opts", (), {"x": [f"url={settings.database_url}"]})()
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    return settings.database_url


@pytest.fixture
async def clean(migrated: str, settings: Settings) -> None:
    engine = make_engine(migrated)
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    await engine.dispose()
    redis = Redis.from_url(settings.redis_url)
    await redis.flushdb()
    await redis.aclose()


class Api:
    def __init__(self, app: FastAPI, client: AsyncClient, tenant_id: UUID, users: dict[str, UUID]) -> None:
        self.app = app
        self.client = client
        self.tenant_id = tenant_id
        self.users = users
        self.tokens: dict[str, str] = {}

    async def login(self, who: str, tenant: str = "t1") -> str:
        key = f"{tenant}:{who}"
        if key not in self.tokens:
            r = await self.client.post(
                "/api/v1/auth/login", json={"email": f"{who}@{tenant}.example", "password": PASSWORD}
            )
            assert r.status_code == 200, r.text
            self.tokens[key] = r.json()["access_token"]
        return self.tokens[key]

    async def call(self, method: str, url: str, who: str = "officer", tenant: str = "t1", **kw: Any) -> Any:
        token = await self.login(who, tenant)
        return await self.client.request(method, f"/api/v1{url}", headers={"Authorization": f"Bearer {token}"}, **kw)

    async def ok(self, method: str, url: str, expected: int = 200, **kw: Any) -> Any:
        r = await self.call(method, url, **kw)
        assert r.status_code == expected, r.text
        return r.json()


@pytest.fixture
async def api(clean: None, settings: Settings) -> AsyncIterator[Api]:
    app = create_app(settings, FrozenClock(settings.timezone, TODAY))
    async with app.router.lifespan_context(app):
        users: dict[str, UUID] = {}
        async with app.state.sessionmaker() as session:
            for tenant in ("t1", "t2"):
                t = await ensure_tenant(session, uuid4(), f"Тестовая организация {tenant}")
                for who, role in ROLES.items():
                    u = User(
                        tenant_id=t.id,
                        email=f"{who}@{tenant}.example",
                        full_name=who,
                        role=role.value,
                        password_hash=PASSWORD_HASH,
                    )
                    session.add(u)
                    await session.flush()
                    users[f"{tenant}:{who}"] = u.id
                if tenant == "t1":
                    tenant_id = t.id
            await session.commit()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            yield Api(app, client, tenant_id, users)
