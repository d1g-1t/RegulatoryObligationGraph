import asyncio
from typing import Any

from celery import Celery
from celery.schedules import crontab

from obligation_graph.application.insights import scan
from obligation_graph.core.clock import Clock
from obligation_graph.core.config import Settings, get_settings
from obligation_graph.infrastructure.db.session import make_engine, make_sessionmaker


def create_celery(settings: Settings) -> Celery:
    app = Celery("obligation_graph", broker=settings.redis_url, backend=settings.redis_url)
    app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        timezone=settings.timezone,
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        beat_schedule={
            "scan-deadlines": {"task": "obligation_graph.scan_deadlines", "schedule": crontab(hour=7, minute=0)},
        },
    )
    return app


async def run_scan(settings: Settings, clock: Clock) -> dict[str, int]:
    engine = make_engine(settings.database_url)
    try:
        factory = make_sessionmaker(engine)
        async with factory() as session:
            result = await scan(session, clock.today(), settings.due_soon_days)
            await session.commit()
            return result
    finally:
        await engine.dispose()


celery_app = create_celery(get_settings())


@celery_app.task(name="obligation_graph.scan_deadlines", autoretry_for=(OSError,), retry_backoff=True, max_retries=5)
def scan_deadlines() -> dict[str, Any]:
    settings = get_settings()
    return asyncio.run(run_scan(settings, Clock(settings.timezone)))
