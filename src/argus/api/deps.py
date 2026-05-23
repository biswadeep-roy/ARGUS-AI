"""FastAPI dependencies."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from argus.core.exceptions import AuthenticationError
from argus.core.security import decode_token
from argus.db import get_db
from argus.db.models import User
from argus.db.repositories import UserRepository

DBSession = Annotated[
    AsyncSession,
    Depends(get_db),
]


async def get_current_user(
    db: DBSession,
    authorization: str | None = Header(default=None),
) -> User:
    if (
        not authorization
        or not authorization.lower().startswith("bearer ")
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or malformed Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = authorization.split(" ", 1)[1]

    try:
        claims = decode_token(token)

    except AuthenticationError as exc:
        raise HTTPException(
            status_code=401,
            detail=str(exc),
        ) from exc

    sub = claims.get("sub")

    if not sub:
        raise HTTPException(
            status_code=401,
            detail="Invalid token: missing subject",
        )

    try:
        user_id = UUID(sub)

    except ValueError as exc:
        raise HTTPException(
            status_code=401,
            detail="Invalid subject",
        ) from exc

    repo = UserRepository(db)

    user = await repo.get_by_id(user_id)

    if user is None or not user.is_active:
        raise HTTPException(
            status_code=401,
            detail="User not found or inactive",
        )

    return user


CurrentUser = Annotated[
    User,
    Depends(get_current_user),
]