from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import text

from obligation_graph.api.routers import acts, assets, auth, changes, insights, legal, obligations
from obligation_graph.core.clock import Clock
from obligation_graph.core.config import Settings, get_settings
from obligation_graph.core.logging import configure_logging, get_logger
from obligation_graph.core.security import TokenService
from obligation_graph.domain.errors import DomainError
from obligation_graph.infrastructure.cache import Cache
from obligation_graph.infrastructure.db.session import make_engine, make_sessionmaker

log = get_logger("obligation_graph")


def create_app(settings: Settings | None = None, clock: Clock | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.database_url)
        app.state.engine = engine
        app.state.sessionmaker = make_sessionmaker(engine)
        app.state.cache = Cache(Redis.from_url(settings.redis_url, decode_responses=True))
        app.state.settings = settings
        app.state.clock = clock or Clock(settings.timezone)
        app.state.tokens = TokenService(settings.paseto_secret, settings.access_ttl_minutes, settings.refresh_ttl_days)
        try:
            yield
        finally:
            await app.state.cache.close()
            await engine.dispose()

    app = FastAPI(
        title="Regulatory Obligation Graph",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.docs_enabled else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.docs_enabled else None,
    )

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse({"error": exc.code, "detail": str(exc)}, status_code=exc.status)

    @app.get("/health/live", tags=["health"])
    async def live() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    async def ready(request: Request) -> JSONResponse:
        checks: dict[str, Any] = {}
        try:
            async with request.app.state.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            checks["postgres"] = "ok"
        except Exception as exc:  # noqa: BLE001
            log.warning("postgres_unavailable", error=str(exc))
            checks["postgres"] = "fail"
        try:
            await request.app.state.cache.ping()
            checks["redis"] = "ok"
        except Exception as exc:  # noqa: BLE001
            log.warning("redis_unavailable", error=str(exc))
            checks["redis"] = "fail"
        healthy = all(v == "ok" for v in checks.values())
        return JSONResponse({"status": "ok" if healthy else "degraded", **checks}, status_code=200 if healthy else 503)

    for module in (auth, acts, changes, obligations, assets, insights, legal):
        app.include_router(module.router, prefix="/api/v1")
    return app
