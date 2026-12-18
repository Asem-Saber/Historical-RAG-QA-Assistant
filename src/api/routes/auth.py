from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from src.core.config import ACCESS_TOKEN_MINUTES
from src.core.schemas import LoginRequest, RegisterRequest, TokenResponse, UserResponse
from src.core.security import (
    WeakPassword,
    create_access_token,
    hash_password,
    verify_password,
)
from src.api.dependencies import CurrentUser, SessionDep
from src.db.models import User

router = APIRouter(prefix="/auth", tags=["auth"])

INVALID = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid email or password"
)


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, session: SessionDep) -> TokenResponse:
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

    return TokenResponse(
        access_token=create_access_token(user.id),
        expires_in=ACCESS_TOKEN_MINUTES * 60,
    )


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, session: SessionDep) -> TokenResponse:
    found = await session.execute(select(User).where(User.email == payload.email.lower()))
    user = found.scalar_one_or_none()

    if user is None:
        verify_password(payload.password, "$2b$12$" + "x" * 53)
        raise INVALID
    if not verify_password(payload.password, user.hashed_password):
        raise INVALID

    return TokenResponse(
        access_token=create_access_token(user.id),
        expires_in=ACCESS_TOKEN_MINUTES * 60,
    )


@router.get("/me", response_model=UserResponse)
async def me(user: CurrentUser) -> User:
    return user