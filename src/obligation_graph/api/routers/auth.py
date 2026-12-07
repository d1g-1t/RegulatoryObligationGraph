from fastapi import APIRouter, Request

from obligation_graph.api.deps import Ctx, Session
from obligation_graph.api.schemas import MeOut, TokenOut
from obligation_graph.application import accounts
from obligation_graph.application.dto import LoginIn, RefreshIn
from obligation_graph.infrastructure.db.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
async def login(data: LoginIn, session: Session, request: Request) -> dict[str, str]:
    return await accounts.login(session, request.app.state.tokens, data.email, data.password)


@router.post("/refresh", response_model=TokenOut)
async def refresh(data: RefreshIn, session: Session, request: Request) -> dict[str, str]:
    return await accounts.refresh(session, request.app.state.tokens, data.refresh_token)


@router.get("/me", response_model=MeOut)
async def me(ctx: Ctx) -> User:
    return await ctx.get(User, ctx.principal.user_id, "пользователь")
