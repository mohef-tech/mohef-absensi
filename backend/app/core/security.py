from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
import hashlib
from typing import Annotated, Any
import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.exceptions import HashVerificationError, UnknownHashError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.database import get_db
from app.modules.company.models import User

password_hasher = PasswordHash.recommended()
bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return password_hasher.verify(plain_password, hashed_password)
    except (HashVerificationError, UnknownHashError):
        return False


def verify_and_update_password(
    plain_password: str, hashed_password: str
) -> tuple[bool, str | None]:
    try:
        return password_hasher.verify_and_update(plain_password, hashed_password)
    except (HashVerificationError, UnknownHashError):
        return False, None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token(
    *,
    user_id: uuid.UUID,
    company_id: uuid.UUID | None,
    roles: list[str],
    is_super_admin: bool,
    expires_delta: timedelta | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "company_id": str(company_id) if company_id is not None else None,
        "roles": roles,
        "is_super_admin": is_super_admin,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": expire,
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(
    *,
    user_id: uuid.UUID,
    company_id: uuid.UUID | None,
    expires_delta: timedelta | None = None,
) -> tuple[str, datetime]:
    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    )
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "company_id": str(company_id) if company_id is not None else None,
        "type": "refresh",
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": expire,
    }
    token = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return token, expire


def decode_token(token: str, expected_type: str | None = None) -> dict[str, Any]:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token tidak valid atau telah kedaluwarsa",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except InvalidTokenError as exc:
        raise credentials_exception from exc

    if not payload.get("sub"):
        raise credentials_exception
    if expected_type is not None and payload.get("type") != expected_type:
        raise credentials_exception
    return payload


async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Kredensial tidak valid",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise credentials_exception

    payload = decode_token(credentials.credentials, expected_type="access")
    try:
        user_id = uuid.UUID(str(payload["sub"]))
        token_company_raw = payload.get("company_id")
        token_company_id = (
            uuid.UUID(str(token_company_raw))
            if token_company_raw is not None
            else None
        )
    except (ValueError, KeyError) as exc:
        raise credentials_exception from exc

    stmt = (
        select(User)
        .options(selectinload(User.company))
        .where(User.id == user_id)
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None:
        raise credentials_exception

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akun pengguna tidak aktif",
        )

    if user.is_super_admin:
        if user.company_id is not None or token_company_id is not None:
            raise credentials_exception
        return user

    if user.company_id is None or token_company_id != user.company_id:
        raise credentials_exception

    if user.company is None or not user.company.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Perusahaan tidak aktif",
        )

    return user


async def require_super_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    if not current_user.is_super_admin or current_user.company_id is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Hanya Super Admin yang dapat mengakses sumber daya ini",
        )
    return current_user


def require_roles(*allowed_roles: str) -> Callable[..., Awaitable[User]]:
    allowed = set(allowed_roles)

    async def dependency(
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        if current_user.is_super_admin or current_user.company_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Akses hanya untuk pengguna perusahaan",
            )
        user_roles = set(current_user.roles or [])
        if allowed and not user_roles.intersection(allowed):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Anda tidak memiliki izin untuk mengakses sumber daya ini",
            )
        return current_user

    return dependency


async def get_current_company_id(
    current_user: Annotated[User, Depends(get_current_user)],
) -> uuid.UUID:
    if current_user.company_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Konteks perusahaan tidak tersedia",
        )
    return current_user.company_id
