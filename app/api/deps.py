"""Autentifikatsiya va ruxsatlar.

Rollar qayerdan keladi:
- super_admin   — users.is_superadmin (SUPERADMIN_TELEGRAM_IDS dan sinxronlanadi)
- school_admin  — school_members (role=school_admin, status=active), maktab doirasida
- teacher       — school_members (role=teacher, status=active) + teacher_classes, sinf doirasida
- student       — saqlanadigan rol EMAS: akkaunt student_accounts orqali o'quvchi profiliga
                  bog'langan bo'lsa, shu profil nomidan ishlay oladi
"""
import logging
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, Header
from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import AppError, forbidden, not_found, unauthorized
from app.auth.telegram_init_data import InitDataError, validate_init_data
from app.config import settings
from app.db.enums import MemberRole, MemberStatus
from app.db.models import SchoolClass, SchoolMember, StudentAccount, TeacherClass, User
from app.db.session import get_session

log = logging.getLogger("eduplus.auth")

Session = Annotated[AsyncSession, Depends(get_session)]


async def current_user(
    session: Session,
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    """`Authorization: tma <initData>` sarlavhasini tekshiradi va foydalanuvchini qaytaradi."""
    if not authorization or not authorization.startswith("tma "):
        raise unauthorized()
    try:
        data = validate_init_data(
            authorization[4:],
            settings.bot_token,
            max_age_seconds=settings.init_data_max_age_seconds,
        )
    except InitDataError as exc:
        log.info("initData rad etildi: %s", exc.reason)
        raise unauthorized() from exc

    tg = data.user
    values = dict(
        telegram_id=tg.id,
        first_name=tg.first_name,
        last_name=tg.last_name,
        username=tg.username,
        language_code=tg.language_code,
        is_superadmin=tg.id in settings.superadmin_ids,
        last_seen_at=datetime.now(timezone.utc),
    )
    stmt = (
        insert(User)
        .values(**values)
        .on_conflict_do_update(index_elements=[User.telegram_id], set_=values)
        .returning(User.id)
    )
    user_id = (await session.execute(stmt)).scalar_one()
    await session.commit()
    return await session.get(User, user_id, populate_existing=True)


CurrentUser = Annotated[User, Depends(current_user)]


# ---------- Ruxsat tekshiruvlari ----------

def require_superadmin(user: User) -> None:
    if not user.is_superadmin:
        raise forbidden()


async def active_member(
    session: AsyncSession, user: User, school_id: int, roles: tuple[MemberRole, ...]
) -> SchoolMember | None:
    return await session.scalar(
        select(SchoolMember).where(
            SchoolMember.user_id == user.id,
            SchoolMember.school_id == school_id,
            SchoolMember.status == MemberStatus.ACTIVE,
            SchoolMember.role.in_(roles),
        ).limit(1)
    )


async def require_school_admin(session: AsyncSession, user: User, school_id: int) -> None:
    """Maktab admini yoki platforma egasi."""
    if user.is_superadmin:
        return
    if not await active_member(session, user, school_id, (MemberRole.SCHOOL_ADMIN,)):
        raise forbidden()


async def is_school_staff(session: AsyncSession, user: User, school_id: int) -> bool:
    if user.is_superadmin:
        return True
    return await active_member(
        session, user, school_id, (MemberRole.SCHOOL_ADMIN, MemberRole.TEACHER)
    ) is not None


async def teaches_class(session: AsyncSession, user: User, class_id: int) -> bool:
    return bool(await session.scalar(
        select(exists().where(
            TeacherClass.class_id == class_id,
            TeacherClass.member_id == SchoolMember.id,
            SchoolMember.user_id == user.id,
            SchoolMember.status == MemberStatus.ACTIVE,
            SchoolMember.role == MemberRole.TEACHER,
        ))
    ))


async def get_class_for_manager(session: AsyncSession, user: User, class_id: int) -> SchoolClass:
    """Sinfni boshqarish huquqi: shu sinf o'qituvchisi, maktab admini yoki platforma egasi.

    Ruxsat yo'q bo'lsa 404 qaytadi — begona sinf mavjudligini oshkor qilmaslik uchun.
    """
    cls = await session.get(SchoolClass, class_id)
    if cls is None:
        raise not_found("Sinf")
    if user.is_superadmin:
        return cls
    if await active_member(session, user, cls.school_id, (MemberRole.SCHOOL_ADMIN,)):
        return cls
    if await teaches_class(session, user, class_id):
        return cls
    raise not_found("Sinf")


async def linked_student_ids(session: AsyncSession, user: User) -> list[int]:
    """Shu akkauntga bog'langan o'quvchi profillari (o'quvchi roli shundan kelib chiqadi)."""
    rows = await session.scalars(
        select(StudentAccount.student_id).where(StudentAccount.user_id == user.id)
    )
    return list(rows)


def conflict(code: str, message: str) -> AppError:
    return AppError(409, code, message)
