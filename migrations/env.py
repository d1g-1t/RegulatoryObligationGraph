import asyncio
import os

from alembic import context
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from obligation_graph.infrastructure.db.models import Base

DEFAULT_URL = "postgresql+asyncpg://rog:rog@localhost:5432/rog_dev"


def database_url() -> str:
    return context.get_x_argument(as_dictionary=True).get("url") or os.environ.get("ROG_DATABASE_URL", DEFAULT_URL)


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = create_async_engine(database_url())
    async with engine.connect() as connection:
        await connection.run_sync(run)
    await engine.dispose()


if context.is_offline_mode():
    context.configure(url=database_url(), target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(run_online())
