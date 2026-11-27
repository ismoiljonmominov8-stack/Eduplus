"""Sinf kodi orqali qo'shilish oqimi. Bot ham, Mini App API ham shu funksiyalardan foydalanadi.

1. O'quvchi (yoki ota-ona) sinf kodini kiritadi → find_class_by_code
2. Ro'yxatdan o'z ismini tanlaydi              → create_request (pending)
3. O'qituvchi tasdiqlaydi                       → approve_request → student_accounts ga yozuv
"""
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.errors import AppError, not_found
from app.db.enums import EnrollmentStatus
from app.db.join_codes import normalize_join_code
from app.db.models import (
    ClassStudent, EnrollmentRequest, School, SchoolClass, Student, StudentAccount, User,
)
from app.services.rate_limit import join_code_failures

MAX_PENDING_PER_ACCOUNT = 5


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def find_class_by_code(session: AsyncSession, user: User, raw_code: str) -> SchoolClass:
    if join_code_failures.is_blocked(user.id):
        raise AppError(429, "too_many_attempts",
                       "Juda ko'p noto'g'ri urinish. 10 daqiqadan keyin qayta urinib ko'ring.")
    code = normalize_join_code(raw_code)
    cls = await session.scalar(
        select(SchoolClass)
        .join(School, School.id == SchoolClass.school_id)
        .where(SchoolClass.join_code == code,
               SchoolClass.is_archived.is_(False),
               School.is_active.is_(True))
    )
    if cls is None:
        join_code_failures.record(user.id)
        raise AppError(404, "invalid_join_code", "Sinf kodi noto'g'ri yoki eskirgan. O'qituvchidan so'rang.")
    return cls


async def class_roster(session: AsyncSession, class_id: int) -> list[Student]:
    rows = await session.scalars(
        select(Student)
        .join(ClassStudent, ClassStudent.student_id == Student.id)
        .where(ClassStudent.class_id == class_id,
               ClassStudent.left_at.is_(None),
               Student.is_archived.is_(False))
        .order_by(Student.full_name)
    )
    return list(rows)


async def create_request(
    session: AsyncSession, user: User, raw_code: str, student_id: int
) -> EnrollmentRequest:
    cls = await find_class_by_code(session, user, raw_code)

    in_class = await session.scalar(
        select(func.count()).select_from(ClassStudent).where(
            ClassStudent.class_id == cls.id,
            ClassStudent.student_id == student_id,
            ClassStudent.left_at.is_(None),
        )
    )
    if not in_class:
        raise not_found("O'quvchi")

    already_linked = await session.get(StudentAccount, (student_id, user.id))
    if already_linked:
        raise AppError(409, "already_linked", "Bu o'quvchi akkauntingizga allaqachon bog'langan.")

    pending_total = await session.scalar(
        select(func.count()).select_from(EnrollmentRequest).where(
            EnrollmentRequest.user_id == user.id,
            EnrollmentRequest.status == EnrollmentStatus.PENDING,
        )
    )
    if pending_total >= MAX_PENDING_PER_ACCOUNT:
        raise AppError(409, "too_many_pending",
                       "Tasdiq kutayotgan so'rovlaringiz ko'p. O'qituvchi javobini kuting.")

    stmt = (
        insert(EnrollmentRequest)
        .values(class_id=cls.id, student_id=student_id, user_id=user.id)
        .on_conflict_do_nothing(
            index_elements=[EnrollmentRequest.student_id, EnrollmentRequest.user_id],
            index_where=EnrollmentRequest.status == EnrollmentStatus.PENDING,
        )
        .returning(EnrollmentRequest.id)
    )
    req_id = (await session.execute(stmt)).scalar_one_or_none()
    if req_id is None:
        raise AppError(409, "request_already_pending", "So'rov allaqachon yuborilgan, tasdiqni kuting.")
    await session.commit()
    return await session.get(EnrollmentRequest, req_id)


async def _lock_pending(session: AsyncSession, request_id: int) -> EnrollmentRequest:
    req = await session.scalar(
        select(EnrollmentRequest).where(EnrollmentRequest.id == request_id).with_for_update()
    )
    if req is None:
        raise not_found("So'rov")
    if req.status != EnrollmentStatus.PENDING:
        raise AppError(409, "request_not_pending", "Bu so'rov allaqachon ko'rib chiqilgan.")
    return req


async def approve_request(session: AsyncSession, request_id: int, decided_by_member_id: int | None) -> EnrollmentRequest:
    req = await _lock_pending(session, request_id)
    await session.execute(
        insert(StudentAccount)
        .values(student_id=req.student_id, user_id=req.user_id, approved_by_member_id=decided_by_member_id)
        .on_conflict_do_nothing()
    )
    req.status = EnrollmentStatus.APPROVED
    req.decided_at = _now()
    req.decided_by_member_id = decided_by_member_id
    await session.commit()
    return req


async def reject_request(session: AsyncSession, request_id: int, decided_by_member_id: int | None) -> EnrollmentRequest:
    req = await _lock_pending(session, request_id)
    req.status = EnrollmentStatus.REJECTED
    req.decided_at = _now()
    req.decided_by_member_id = decided_by_member_id
    await session.commit()
    return req


async def cancel_own_request(session: AsyncSession, user: User, request_id: int) -> EnrollmentRequest:
    owner = await session.scalar(select(EnrollmentRequest.user_id).where(EnrollmentRequest.id == request_id))
    if owner != user.id:
        raise not_found("So'rov")
    req = await _lock_pending(session, request_id)
    req.status = EnrollmentStatus.CANCELLED
    req.decided_at = _now()
    await session.commit()
    return req
