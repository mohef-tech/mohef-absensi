from datetime import timedelta
import secrets
import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.email import send_email
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    hash_token,
    verify_and_update_password,
    verify_password,
)
from app.core.timezone import utc_now
from app.modules.auth.models import PasswordResetToken, UserSession
from app.modules.auth.schemas import (
    AuthTokenResponse,
    ChangePasswordRequest,
    ChangePasswordResponse,
    CompanySummary,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MeResponse,
    MessageResponse,
    RefreshRequest,
    ResetPasswordRequest,
    TeamSummary,
    UserSummary,
)
from app.modules.company.models import TeamSupervisor, User
from app.shared.audit import record_audit_log


def _assert_user_and_company_active(user: User) -> None:
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akun pengguna tidak aktif",
        )
    if not user.is_super_admin:
        if user.company is None or not user.company.is_active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Perusahaan tidak aktif",
            )


def _issue_session_tokens(db: AsyncSession, user: User) -> tuple[str, str]:
    access_token = create_access_token(
        user_id=user.id,
        company_id=user.company_id,
        roles=list(user.roles or []),
        is_super_admin=user.is_super_admin,
    )
    refresh_token, refresh_exp = create_refresh_token(
        user_id=user.id,
        company_id=user.company_id,
    )
    db.add(
        UserSession(
            user_id=user.id,
            refresh_token_hash=hash_token(refresh_token),
            expires_at=refresh_exp,
        )
    )
    return access_token, refresh_token


async def login_user(db: AsyncSession, payload: LoginRequest) -> AuthTokenResponse:
    email = payload.email.strip().lower()
    stmt = (
        select(User)
        .options(selectinload(User.company))
        .where(func.lower(User.email) == email)
    )
    if payload.company_id is not None:
        stmt = stmt.where(User.company_id == payload.company_id)

    candidates = list((await db.execute(stmt)).scalars().all())
    if not candidates:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email atau password salah",
        )

    matched: list[tuple[User, str | None]] = []
    for candidate in candidates:
        valid, updated_hash = verify_and_update_password(
            payload.password, candidate.password_hash
        )
        if valid:
            matched.append((candidate, updated_hash))

    if not matched:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email atau password salah",
        )

    if len(matched) > 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email terdaftar di lebih dari satu perusahaan, harap sertakan company_id",
        )

    user, updated_hash = matched[0]
    _assert_user_and_company_active(user)

    if updated_hash is not None:
        user.password_hash = updated_hash

    access_token, refresh_token = _issue_session_tokens(db, user)
    await db.commit()
    await db.refresh(user)

    return AuthTokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        must_change_password=user.must_change_password,
        user=UserSummary.model_validate(user),
    )


async def refresh_session(
    db: AsyncSession, payload: RefreshRequest
) -> AuthTokenResponse:
    decoded = decode_token(payload.refresh_token, expected_type="refresh")
    try:
        user_id = uuid.UUID(str(decoded["sub"]))
    except (ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token tidak valid",
        ) from exc

    now = utc_now()
    token_hash = hash_token(payload.refresh_token)
    session_stmt = select(UserSession).where(
        UserSession.refresh_token_hash == token_hash
    )
    session = (await db.execute(session_stmt)).scalar_one_or_none()
    if (
        session is None
        or session.user_id != user_id
        or session.revoked_at is not None
        or session.expires_at <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sesi tidak valid atau telah berakhir",
        )

    user_stmt = (
        select(User)
        .options(selectinload(User.company))
        .where(User.id == user_id)
    )
    user = (await db.execute(user_stmt)).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Pengguna tidak ditemukan",
        )

    _assert_user_and_company_active(user)

    session.revoked_at = now
    access_token, refresh_token = _issue_session_tokens(db, user)
    await db.commit()
    await db.refresh(user)

    return AuthTokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        must_change_password=user.must_change_password,
        user=UserSummary.model_validate(user),
    )


async def logout_session(
    db: AsyncSession, payload: LogoutRequest, bearer_token: str | None
) -> MessageResponse:
    now = utc_now()
    if payload.refresh_token:
        token_hash = hash_token(payload.refresh_token)
        await db.execute(
            update(UserSession)
            .where(
                UserSession.refresh_token_hash == token_hash,
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await db.commit()
        return MessageResponse(message="Logout berhasil")

    if bearer_token:
        decoded = decode_token(bearer_token, expected_type="access")
        try:
            user_id = uuid.UUID(str(decoded["sub"]))
        except (ValueError, KeyError) as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token tidak valid",
            ) from exc
        await db.execute(
            update(UserSession)
            .where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        await db.commit()
        return MessageResponse(message="Logout berhasil")

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Refresh token atau access token diperlukan untuk logout",
    )


async def get_me_profile(db: AsyncSession, current_user: User) -> MeResponse:
    stmt = (
        select(User)
        .options(
            selectinload(User.company),
            selectinload(User.team),
            selectinload(User.supervised_team_links).selectinload(
                TeamSupervisor.team
            ),
        )
        .where(User.id == current_user.id)
    )
    user = (await db.execute(stmt)).scalar_one()

    supervised_teams: list[TeamSummary] = []
    if "supervisor" in (user.roles or []):
        teams = [
            link.team
            for link in user.supervised_team_links
            if link.team is not None
        ]
        teams.sort(key=lambda item: item.name.lower())
        supervised_teams = [TeamSummary.model_validate(t) for t in teams]

    return MeResponse(
        user=UserSummary.model_validate(user),
        company=CompanySummary.model_validate(user.company)
        if user.company is not None
        else None,
        team=TeamSummary.model_validate(user.team)
        if user.team is not None
        else None,
        supervised_teams=supervised_teams,
    )


async def change_password(
    db: AsyncSession, current_user: User, payload: ChangePasswordRequest
) -> ChangePasswordResponse:
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password saat ini salah",
        )
    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password baru harus berbeda dari password saat ini",
        )

    now = utc_now()
    current_user.password_hash = hash_password(payload.new_password)
    current_user.must_change_password = False

    await db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == current_user.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )

    access_token, refresh_token = _issue_session_tokens(db, current_user)
    await record_audit_log(
        db,
        company_id=current_user.company_id,
        actor_id=current_user.id,
        action="auth.password_changed",
        entity_type="user",
        entity_id=current_user.id,
    )
    await db.commit()

    return ChangePasswordResponse(
        message="Password berhasil diubah",
        must_change_password=False,
        access_token=access_token,
        refresh_token=refresh_token,
    )


async def forgot_password(
    db: AsyncSession, payload: ForgotPasswordRequest
) -> MessageResponse:
    email = payload.email.strip().lower()
    stmt = (
        select(User)
        .options(selectinload(User.company))
        .where(func.lower(User.email) == email)
    )
    if payload.company_id is not None:
        stmt = stmt.where(User.company_id == payload.company_id)

    candidates = list((await db.execute(stmt)).scalars().all())
    active_users = [
        u
        for u in candidates
        if u.is_active
        and (u.is_super_admin or (u.company is not None and u.company.is_active))
    ]

    if len(active_users) == 1:
        user = active_users[0]
        now = utc_now()
        await db.execute(
            update(PasswordResetToken)
            .where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        raw_token = secrets.token_urlsafe(32)
        expires_at = now + timedelta(hours=1)
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=expires_at,
            )
        )
        await db.commit()

        reset_url = (
            f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={raw_token}"
        )
        body = (
            f"Halo {user.full_name},\n\n"
            f"Kami menerima permintaan reset password untuk akun Anda.\n"
            f"Gunakan tautan berikut untuk mengatur password baru (berlaku 1 jam):\n"
            f"{reset_url}\n\n"
            f"Jika Anda tidak meminta reset password, abaikan email ini."
        )
        await send_email(user.email, "Reset Password - Mohef Absensi", body)

    return MessageResponse(
        message="Jika email terdaftar, tautan reset password telah dikirim"
    )


async def reset_password(
    db: AsyncSession, payload: ResetPasswordRequest
) -> MessageResponse:
    now = utc_now()
    token_hash = hash_token(payload.token)
    token_stmt = select(PasswordResetToken).where(
        PasswordResetToken.token_hash == token_hash
    )
    reset_token = (await db.execute(token_stmt)).scalar_one_or_none()
    if (
        reset_token is None
        or reset_token.used_at is not None
        or reset_token.expires_at <= now
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Token reset password tidak valid atau telah kedaluwarsa",
        )

    user_stmt = (
        select(User)
        .options(selectinload(User.company))
        .where(User.id == reset_token.user_id)
    )
    user = (await db.execute(user_stmt)).scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pengguna tidak ditemukan",
        )
    _assert_user_and_company_active(user)

    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    reset_token.used_at = now

    await db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    await record_audit_log(
        db,
        company_id=user.company_id,
        actor_id=user.id,
        action="auth.password_reset",
        entity_type="user",
        entity_id=user.id,
    )
    await db.commit()

    return MessageResponse(message="Password berhasil diperbarui")
