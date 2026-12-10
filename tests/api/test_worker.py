import pytest
from sqlalchemy import func, select

from obligation_graph.core.clock import FrozenClock
from obligation_graph.core.config import Settings, get_settings
from obligation_graph.infrastructure.db.models import Alert
from obligation_graph.infrastructure.db.session import make_engine
from obligation_graph.infrastructure.worker import celery_app, create_celery, run_scan, scan_deadlines
from tests.api.fixtures import RESOLUTION
from tests.api.test_flow import _law
from tests.conftest import TODAY, Api

pytestmark = pytest.mark.integration


async def test_scan_creates_due_and_sunset_alerts_idempotently(api: Api, settings: Settings) -> None:
    law_id, _ = await _law(api)
    res = await api.ok(
        "POST",
        "/acts",
        201,
        json={
            "kind": "GOVERNMENT_RESOLUTION",
            "title": "Временное постановление (вымышленное)",
            "issuer": "Правительство РФ",
            "expires_on": "2026-11-01",
        },
    )
    await api.ok(
        "POST",
        f"/acts/{res['id']}/versions",
        201,
        json={"label": "исходная", "text": RESOLUTION, "published_on": "2026-08-20"},
    )
    for act_id, key, title in ((law_id, "ст. 5 ч. 1", "Политика рисков"), (res["id"], "п. 1", "Отчёт")):
        await api.ok(
            "POST",
            "/obligations",
            201,
            json={
                "act_id": act_id,
                "provision_key": key,
                "title": title,
                "addressee": "Организация",
                "required_action": "Исполнить",
            },
        )
    clock = FrozenClock(settings.timezone, TODAY)
    first = await run_scan(settings, clock)
    assert first == {"checked": 2, "created": 3}
    assert await run_scan(settings, clock) == {"checked": 2, "created": 0}
    alerts = await api.ok("GET", "/alerts")
    kinds = sorted(a["kind"] for a in alerts)
    assert kinds == ["OVERDUE", "OVERDUE", "SUNSET"]
    sunset = next(a for a in alerts if a["kind"] == "SUNSET")
    assert sunset["due_on"] == "2026-11-01"
    engine = make_engine(settings.database_url)
    async with engine.connect() as conn:
        assert (await conn.execute(select(func.count()).select_from(Alert))).scalar_one() == 3
    await engine.dispose()


def test_celery_configuration(settings: Settings) -> None:
    app = create_celery(settings)
    assert app.conf.beat_schedule["scan-deadlines"]["task"] == "obligation_graph.scan_deadlines"
    assert "obligation_graph.scan_deadlines" in celery_app.tasks


def test_celery_task_runs_against_database(settings: Settings, migrated: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ROG_DATABASE_URL", settings.database_url)
    monkeypatch.setenv("ROG_REDIS_URL", settings.redis_url)
    get_settings.cache_clear()
    try:
        result = scan_deadlines.apply().get()
    finally:
        get_settings.cache_clear()
    assert set(result) == {"checked", "created"}
