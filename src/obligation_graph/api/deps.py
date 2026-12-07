from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from obligation_graph.application.context import Context
from obligation_graph.core.security import AuthError, Principal
from obligation_graph.infrastructure.db.session import session_scope

bearer = HTTPBearer(auto_error=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async for session in session_scope(request.app.state.sessionmaker):
        yield session


def get_principal(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
) -> Principal:
    if credentials is None:
        raise AuthError("нужен токен доступа")
    return request.app.state.tokens.verify(credentials.credentials, "access")


async def get_context(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    principal: Annotated[Principal, Depends(get_principal)],
) -> Context:
    state = request.app.state
    return Context(session, state.cache, state.clock, state.settings, principal)


Ctx = Annotated[Context, Depends(get_context)]
Session = Annotated[AsyncSession, Depends(get_session)]
