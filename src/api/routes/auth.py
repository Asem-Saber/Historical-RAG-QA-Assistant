from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from src.core.config import (
    ACCESS_TOKEN_MINUTES,
    REFRESH_COOKIE_NAME,
    REFRESH_COOKIE_SECURE,
    REFRESH_TOKEN_DAYS,
)
from src.core.schemas import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from src.core.security import (
    AuthError,
    WeakPassword,
    create_access_token,
    hash_password,
    verify_password,
)
from src.core.tokens import (
    Grant,
    StoreUnavailable,
    issue,
    retire,
    revoke_user,
    rotate,
)
from src.api.dependencies import CurrentUser, SessionDep, by_ip
from src.db.models import User

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE_PATH = "/api/v1/auth"

INVALID = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid email or password"
)

NO_SESSION = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="session has expired"
)


async def grant(response: Response, user_id: str) -> TokenResponse:
    try:
        held = await issue(user_id)
    except AuthError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "sessions are unavailable"
        ) from exc

    attach(response, held)
    return TokenResponse(
        access_token=create_access_token(user_id, held.family),
        expires_in=ACCESS_TOKEN_MINUTES * 60,
    )


def attach(response: Response, held: Grant) -> None:
    response.set_cookie(
        REFRESH_COOKIE_NAME,
        held.token,
        max_age=REFRESH_TOKEN_DAYS * 24 * 60 * 60,
        path=COOKIE_PATH,
        httponly=True,
        secure=REFRESH_COOKIE_SECURE,
        samesite="lax",
    )


def detach(response: Response) -> None:
    response.delete_cookie(
        REFRESH_COOKIE_NAME,
        path=COOKIE_PATH,
        httponly=True,
        secure=REFRESH_COOKIE_SECURE,
        samesite="lax",
    )


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(by_ip("register"))],
)
async def register(
    payload: RegisterRequest, session: SessionDep, response: Response
) -> TokenResponse:
    try:
        hashed = hash_password(payload.password)
    except WeakPassword as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    email = payload.email.lower()
    taken = (
        await session.execute(
            select(User.email).where(
                or_(
                    User.email == email,
                    func.lower(User.username) == payload.username.lower(),
                )
            )
        )
    ).first()
    if taken is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "email already registered" if taken.email == email else "username already taken",
        )

    user = User(
        email=email,
        username=payload.username,
        first_name=payload.first_name,
        last_name=payload.last_name,
        hashed_password=hashed,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "email or username already registered"
        ) from exc

    return await grant(response, user.id)


@router.post(
    "/login", response_model=TokenResponse, dependencies=[Depends(by_ip("login"))]
)
async def login(
    payload: LoginRequest, session: SessionDep, response: Response
) -> TokenResponse:
    found = await session.execute(select(User).where(User.email == payload.email.lower()))
    user = found.scalar_one_or_none()

    if user is None:
        verify_password(payload.password, "$2b$12$" + "x" * 53)
        raise INVALID
    if not verify_password(payload.password, user.hashed_password):
        raise INVALID

    return await grant(response, user.id)


@router.post(
    "/refresh", response_model=TokenResponse, dependencies=[Depends(by_ip("refresh"))]
)
async def refresh(
    response: Response,
    quire_refresh: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> TokenResponse:
    if not quire_refresh:
        raise NO_SESSION

    try:
        held = await rotate(quire_refresh)
    except StoreUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "sessions are unavailable"
        ) from exc
    except AuthError:
        detach(response)
        raise NO_SESSION from None

    attach(response, held)
    return TokenResponse(
        access_token=create_access_token(held.user_id, held.family),
        expires_in=ACCESS_TOKEN_MINUTES * 60,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    response: Response,
    quire_refresh: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> None:
    if quire_refresh:
        await retire(quire_refresh)
    detach(response)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(user: CurrentUser, response: Response) -> None:
    await revoke_user(user.id)
    detach(response)


@router.get("/me", response_model=UserResponse)
async def me(user: CurrentUser) -> User:
    return user