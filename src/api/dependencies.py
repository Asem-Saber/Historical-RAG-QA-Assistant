from typing import Annotated, Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import TRUSTED_PROXY
from src.core.limits import consume
from src.core.security import AuthError, decode_access_token
from src.core.tokens import is_revoked
from src.db.models import User
from src.db.session import get_db

bearer = HTTPBearer(auto_error=False)

SessionDep = Annotated[AsyncSession, Depends(get_db)]


async def get_current_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized

    try:
        claims = decode_access_token(credentials.credentials)
    except AuthError:
        raise unauthorized from None

    if await is_revoked(claims.user_id, claims.family, claims.issued_at):
        raise unauthorized

    user = await session.get(User, claims.user_id)
    if user is None:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def client_ip(request: Request) -> str:
    if TRUSTED_PROXY:
        forwarded = request.headers.get("x-real-ip") or request.headers.get(
            "x-forwarded-for"
        )
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def enforce(bucket: str, identity: str) -> None:
    verdict = await consume(bucket, identity)
    if verdict.allowed:
        return
    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="too many requests, try again shortly",
        headers={"Retry-After": str(verdict.retry_after)},
    )


def by_ip(bucket: str) -> Callable:
    async def guard(request: Request) -> None:
        await enforce(bucket, f"ip:{client_ip(request)}")

    return guard


def by_user(bucket: str) -> Callable:
    async def guard(user: CurrentUser) -> None:
        await enforce(bucket, f"user:{user.id}")

    return guard
