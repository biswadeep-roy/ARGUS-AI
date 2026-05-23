"""Auth routes for the internal dashboard."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm

from argus.api.deps import DBSession
from argus.api.rate_limit import limiter
from argus.core.config import get_settings
from argus.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from argus.db.repositories import UserRepository
from argus.schemas.user import Token, UserCreate, UserRead

router = APIRouter()


@router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a dashboard user",
)
@limiter.limit("5/minute")
async def register(
    request: Request,
    payload: UserCreate,
    db: DBSession,
) -> UserRead:
    repo = UserRepository(db)

    if await repo.get_by_email(payload.email):
        raise HTTPException(
            status_code=400,
            detail="Email already registered",
        )

    user = await repo.create(
        payload,
        hashed_password=hash_password(payload.password),
    )

    return UserRead.model_validate(user)


@router.post(
    "/token",
    response_model=Token,
    summary="Exchange credentials for a bearer token",
)
@limiter.limit("10/minute")
async def login(
    request: Request,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: DBSession,
) -> Token:
    repo = UserRepository(db)

    user = await repo.get_by_email(form_data.username)

    if user is None or not verify_password(
        form_data.password,
        user.hashed_password,
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=403,
            detail="Inactive user",
        )

    settings = get_settings()

    token = create_access_token(user.id)

    return Token(
        access_token=token,
        expires_in=settings.access_token_expire_minutes * 60,
    )