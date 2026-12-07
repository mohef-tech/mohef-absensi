import asyncio

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_factory, engine
from app.core.security import hash_password
from app.modules.company.models import (
    DEFAULT_COMPANY_SETTINGS,
    Company,
    Location,
    Team,
    TeamSupervisor,
    User,
)


async def _get_or_create_super_admin(db: AsyncSession) -> User:
    email = "superadmin@moheftech.com"
    legacy_email = "superadmin@mohef-absensi.local"
    stmt = select(User).where(
        User.company_id.is_(None),
        func.lower(User.email) == email,
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None:
        legacy_stmt = select(User).where(
            User.company_id.is_(None),
            func.lower(User.email) == legacy_email,
        )
        user = (await db.execute(legacy_stmt)).scalar_one_or_none()
        if user is not None:
            user.email = email
            await db.flush()
            return user

        user = User(
            company_id=None,
            employee_code=None,
            email=email,
            password_hash=hash_password("SuperAdmin123!"),
            full_name="Super Admin",
            roles=[],
            is_super_admin=True,
            must_change_password=False,
            is_active=True,
        )
        db.add(user)
        await db.flush()
    return user


async def _get_or_create_demo_company(db: AsyncSession) -> Company:
    name = "PT Mohef Demo Indonesia"
    stmt = select(Company).where(Company.name == name)
    company = (await db.execute(stmt)).scalar_one_or_none()
    if company is None:
        company = Company(
            name=name,
            is_active=True,
            settings=dict(DEFAULT_COMPANY_SETTINGS),
        )
        db.add(company)
        await db.flush()
    return company


async def _get_or_create_demo_location(
    db: AsyncSession, company: Company
) -> Location:
    name = "Kantor Pusat Jakarta"
    stmt = select(Location).where(
        Location.company_id == company.id,
        Location.name == name,
    )
    location = (await db.execute(stmt)).scalar_one_or_none()
    if location is None:
        location = Location(
            company_id=company.id,
            name=name,
            latitude=-6.2088,
            longitude=106.8456,
            radius_meters=150,
            max_gps_accuracy_meters=100,
            timezone="Asia/Jakarta",
        )
        db.add(location)
        await db.flush()
    return location


async def _get_or_create_demo_team(db: AsyncSession, company: Company) -> Team:
    name = "Tim Operasional Pusat"
    stmt = select(Team).where(
        Team.company_id == company.id,
        Team.name == name,
    )
    team = (await db.execute(stmt)).scalar_one_or_none()
    if team is None:
        team = Team(
            company_id=company.id,
            name=name,
        )
        db.add(team)
        await db.flush()
    return team


async def _get_or_create_company_user(
    db: AsyncSession,
    *,
    company: Company,
    email: str,
    legacy_email: str,
    password: str,
    full_name: str,
    employee_code: str,
    roles: list[str],
    team: Team,
    location: Location,
) -> User:
    normalized_email = email.strip().lower()
    stmt = select(User).where(
        User.company_id == company.id,
        func.lower(User.email) == normalized_email,
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None:
        legacy_stmt = select(User).where(
            User.company_id == company.id,
            func.lower(User.email) == legacy_email.strip().lower(),
        )
        user = (await db.execute(legacy_stmt)).scalar_one_or_none()
        if user is not None:
            user.email = normalized_email
            await db.flush()
            return user

        user = User(
            company_id=company.id,
            employee_code=employee_code,
            email=normalized_email,
            password_hash=hash_password(password),
            full_name=full_name,
            team_id=team.id,
            default_location_id=location.id,
            roles=roles,
            is_super_admin=False,
            must_change_password=False,
            is_active=True,
        )
        db.add(user)
        await db.flush()
    return user


async def _ensure_team_supervisor(
    db: AsyncSession, team: Team, user: User
) -> None:
    stmt = select(TeamSupervisor).where(
        TeamSupervisor.team_id == team.id,
        TeamSupervisor.user_id == user.id,
    )
    link = (await db.execute(stmt)).scalar_one_or_none()
    if link is None:
        db.add(TeamSupervisor(team_id=team.id, user_id=user.id))
        await db.flush()


async def seed() -> None:
    try:
        async with async_session_factory() as db:
            await _get_or_create_super_admin(db)
            company = await _get_or_create_demo_company(db)
            location = await _get_or_create_demo_location(db, company)
            team = await _get_or_create_demo_team(db, company)

            await _get_or_create_company_user(
                db,
                company=company,
                email="admin@moheftech.com",
                legacy_email="admin@demo.mohef-absensi.local",
                password="Admin123!",
                full_name="Admin HR Demo",
                employee_code="ADM001",
                roles=["admin"],
                team=team,
                location=location,
            )
            supervisor = await _get_or_create_company_user(
                db,
                company=company,
                email="spv@moheftech.com",
                legacy_email="spv@demo.mohef-absensi.local",
                password="Supervisor123!",
                full_name="Supervisor Demo",
                employee_code="SPV001",
                roles=["supervisor", "employee"],
                team=team,
                location=location,
            )
            await _ensure_team_supervisor(db, team, supervisor)
            await _get_or_create_company_user(
                db,
                company=company,
                email="karyawan@moheftech.com",
                legacy_email="karyawan@demo.mohef-absensi.local",
                password="Karyawan123!",
                full_name="Karyawan Demo",
                employee_code="EMP001",
                roles=["employee"],
                team=team,
                location=location,
            )
            await db.commit()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())
