from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import Settings, get_settings
from app.models import TokenResponse, User

DEMO_USERS: dict[str, dict[str, Any]] = {
    "admin": {
        "password": "changeme",
        "full_name": "Pipeline Admin",
        "scopes": ["process:profiles"],
    }
}

PUBLIC_PATHS = {"/docs", "/openapi.json", "/redoc", "/token", "/health"}


def authenticate_user(username: str, password: str) -> User | None:
    record = DEMO_USERS.get(username)
    if not record or record["password"] != password:
        return None
    return User(
        username=username,
        full_name=record["full_name"],
        scopes=list(record["scopes"]),
    )


def create_access_token(user: User, settings: Settings) -> TokenResponse:
    expires_at = datetime.now(UTC) + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    payload = {
        "sub": user.username,
        "full_name": user.full_name,
        "scopes": user.scopes,
        "exp": expires_at,
    }
    token = jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return TokenResponse(
        access_token=token,
        expires_at=expires_at,
    )


def decode_access_token(token: str, settings: Settings) -> User:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        ) from exc

    subject = payload.get("sub")
    if not subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token subject missing.",
        )
    return User(
        username=subject,
        full_name=payload.get("full_name", subject),
        scopes=payload.get("scopes", []),
    )


class JWTAuthenticationMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.url.path in PUBLIC_PATHS or request.url.path.startswith(
            "/docs/oauth2"
        ):
            return await call_next(request)

        authorization = request.headers.get("Authorization", "")
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() != "bearer" or not token:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": "Missing bearer token."},
            )

        try:
            request.state.user = decode_access_token(token, get_settings())
        except HTTPException as exc:
            return JSONResponse(
                status_code=exc.status_code,
                content={"detail": exc.detail},
            )

        return await call_next(request)


def get_current_user(request: Request) -> User:
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user not found.",
        )
    return user


def require_processing_scope(user: User = Depends(get_current_user)) -> User:
    if "process:profiles" not in user.scopes:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is missing the process:profiles scope.",
        )
    return user
