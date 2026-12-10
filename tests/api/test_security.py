import pytest

from tests.api.test_flow import _law
from tests.conftest import PASSWORD, Api

pytestmark = pytest.mark.integration


async def test_auth_flow(api: Api) -> None:
    c = api.client
    r = await c.post("/api/v1/auth/login", json={"email": "officer@t1.example", "password": "wrong"})
    assert r.status_code == 401
    r = await c.post("/api/v1/auth/login", json={"email": "ghost@t1.example", "password": PASSWORD})
    assert r.status_code == 401
    tokens = (await c.post("/api/v1/auth/login", json={"email": "Officer@T1.example", "password": PASSWORD})).json()
    me = await c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.json()["role"] == "COMPLIANCE_OFFICER"
    assert me.json()["tenant_id"] == str(api.tenant_id)
    fresh = await c.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert fresh.status_code == 200
    assert "refresh_token" not in fresh.json() or fresh.json()["refresh_token"] is None
    r = await c.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert r.status_code == 401
    r = await c.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tokens['refresh_token']}"})
    assert r.status_code == 401
    assert (await c.get("/api/v1/acts")).status_code == 401
    r = await c.get("/api/v1/acts", headers={"Authorization": "Bearer v4.local.forged"})
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


async def test_tenant_isolation(api: Api) -> None:
    law_id, _ = await _law(api)
    ob = await api.ok(
        "POST",
        "/obligations",
        201,
        json={
            "act_id": law_id,
            "provision_key": "ст. 5 ч. 2",
            "title": "Назначить ответственное лицо",
            "addressee": "Организация",
            "required_action": "Издать приказ",
        },
    )
    oid = ob["obligation"]["id"]
    assert (await api.call("GET", f"/obligations/{oid}", tenant="t2")).status_code == 404
    assert (await api.call("GET", f"/acts/{law_id}", tenant="t2")).status_code == 404
    assert (await api.call("GET", f"/audit/obligation/{oid}", tenant="t2")).json() == []
    assert (await api.call("GET", "/obligations", tenant="t2")).json() == []
    r = await api.call(
        "POST",
        "/obligations",
        tenant="t2",
        json={
            "act_id": law_id,
            "provision_key": "ст. 5 ч. 2",
            "title": "Чужое",
            "addressee": "Все",
            "required_action": "Нет",
        },
    )
    assert r.status_code == 404
    asset = (await api.call("POST", "/assets", tenant="t2", json={"kind": "CONTROL", "name": "Чужой контроль"})).json()
    r = await api.call("POST", f"/obligations/{oid}/mappings", json={"asset_id": asset["id"], "rationale": "попытка"})
    assert r.status_code == 404
    readiness = (await api.call("GET", "/analytics/readiness", tenant="t2")).json()
    assert readiness["total_obligations"] == 0


@pytest.mark.parametrize(
    ("who", "status"), [("viewer", 403), ("owner", 403), ("auditor", 403), ("counsel", 201), ("admin", 201)]
)
async def test_roles_for_act_creation(api: Api, who: str, status: int) -> None:
    r = await api.call(
        "POST", "/acts", who=who, json={"kind": "INTERNAL_POLICY", "title": "Политика", "issuer": "Совет"}
    )
    assert r.status_code == status


async def test_validation_errors(api: Api) -> None:
    r = await api.call("POST", "/acts", json={"kind": "FEDERAL_LAW", "title": "Закон", "issuer": "ФС", "extra": 1})
    assert r.status_code == 422
    r = await api.call("POST", "/acts", json={"kind": "UNKNOWN", "title": "Закон", "issuer": "ФС"})
    assert r.status_code == 422
    r = await api.call("GET", "/obligations/not-a-uuid")
    assert r.status_code == 422
    r = await api.call(
        "POST",
        "/legal/deadlines",
        json={"rule": {"kind": "AFTER_EFFECTIVE"}, "effective_date": "2026-09-01"},
    )
    assert r.status_code == 422


async def test_health(api: Api) -> None:
    assert (await api.client.get("/health/live")).json() == {"status": "ok"}
    ready = await api.client.get("/health/ready")
    assert ready.json() == {"status": "ok", "postgres": "ok", "redis": "ok"}


async def test_readiness_degraded_when_redis_down(api: Api) -> None:
    app = api.app
    original = app.state.cache.ping

    async def broken() -> bool:
        raise ConnectionError("redis down")

    app.state.cache.ping = broken
    try:
        r = await api.client.get("/health/ready")
    finally:
        app.state.cache.ping = original
    assert r.status_code == 503
    assert r.json()["redis"] == "fail"
