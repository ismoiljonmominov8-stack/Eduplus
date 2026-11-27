from datetime import datetime, timezone

from fastapi import APIRouter, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.api.deps import (
    CurrentUser, Session, active_member, conflict, is_school_staff, require_school_admin,
    require_superadmin,
)
from app.api.errors import AppError, forbidden, not_found
from app.api.schemas import ClassIn, ClassOut, MemberIn, MemberOut, SchoolIn, SchoolOut
from app.db.enums import MemberRole, MemberStatus
from app.db.join_codes import generate_join_code
from app.db.models import School, SchoolClass, SchoolMember, TeacherClass, User

router = APIRouter(tags=["schools"])


# ---------- Maktablar ----------

@router.post("/schools", response_model=SchoolOut, status_code=status.HTTP_201_CREATED)
async def create_school(body: SchoolIn, user: CurrentUser, session: Session):
    require_superadmin(user)
    school = School(name=body.name, region=body.region)
    session.add(school)
    await session.commit()
    return school


@router.get("/schools", response_model=list[SchoolOut])
async def list_schools(user: CurrentUser, session: Session):
    """Platforma egasi — barcha maktablar; xodim — faqat o'zi ishlaydigan maktablar."""
    query = select(School).order_by(School.name)
    if not user.is_superadmin:
        query = query.where(School.id.in_(
            select(SchoolMember.school_id).where(
                SchoolMember.user_id == user.id, SchoolMember.status == MemberStatus.ACTIVE
            )
        ))
    return list(await session.scalars(query))


# ---------- Xodimlar ----------

def _member_out(m: SchoolMember, telegram_id: int) -> MemberOut:
    return MemberOut(id=m.id, user_id=m.user_id, telegram_id=telegram_id, full_name=m.full_name,
                     role=m.role, status=m.status)


@router.post("/schools/{school_id}/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
async def add_member(school_id: int, body: MemberIn, user: CurrentUser, session: Session):
    """Xodim qo'shish. Maktab admini faqat o'qituvchi qo'sha oladi; maktab adminini platforma egasi qo'shadi."""
    if await session.get(School, school_id) is None:
        raise not_found("Maktab")
    await require_school_admin(session, user, school_id)
    if body.role == MemberRole.SCHOOL_ADMIN and not user.is_superadmin:
        raise forbidden()

    # Xodim botni hali ochmagan bo'lishi mumkin — Telegram ID bo'yicha bo'sh akkaunt yaratamiz,
    # birinchi kirishida ismi to'ldiriladi
    target_id = (await session.execute(
        insert(User).values(telegram_id=body.telegram_id)
        .on_conflict_do_update(index_elements=[User.telegram_id], set_={"telegram_id": body.telegram_id})
        .returning(User.id)
    )).scalar_one()

    existing = await session.scalar(select(SchoolMember).where(
        SchoolMember.school_id == school_id, SchoolMember.user_id == target_id,
        SchoolMember.role == body.role,
    ))
    if existing and existing.status == MemberStatus.ACTIVE:
        raise conflict("member_exists", "Bu xodim allaqachon shu rolda.")

    member = existing or SchoolMember(school_id=school_id, user_id=target_id, role=body.role)
    member.full_name = body.full_name
    member.status = MemberStatus.ACTIVE
    member.approved_by_user_id = user.id
    member.approved_at = datetime.now(timezone.utc)
    session.add(member)
    await session.commit()
    return _member_out(member, body.telegram_id)


@router.get("/schools/{school_id}/members", response_model=list[MemberOut])
async def list_members(school_id: int, user: CurrentUser, session: Session):
    await require_school_admin(session, user, school_id)
    rows = await session.execute(
        select(SchoolMember, User.telegram_id)
        .join(User, User.id == SchoolMember.user_id)
        .where(SchoolMember.school_id == school_id)
        .order_by(SchoolMember.full_name)
    )
    return [_member_out(m, tg) for m, tg in rows]


@router.post("/members/{member_id}/revoke", response_model=MemberOut)
async def revoke_member(member_id: int, user: CurrentUser, session: Session):
    member = await session.get(SchoolMember, member_id)
    if member is None:
        raise not_found("Xodim")
    await require_school_admin(session, user, member.school_id)
    if member.role == MemberRole.SCHOOL_ADMIN and not user.is_superadmin:
        raise forbidden()
    if member.user_id == user.id:
        raise AppError(409, "cannot_revoke_self", "O'zingizni o'chira olmaysiz.")
    member.status = MemberStatus.REVOKED
    await session.commit()
    tg = await session.scalar(select(User.telegram_id).where(User.id == member.user_id))
    return _member_out(member, tg)


# ---------- Sinflar ----------

@router.post("/schools/{school_id}/classes", response_model=ClassOut, status_code=status.HTTP_201_CREATED)
async def create_class(school_id: int, body: ClassIn, user: CurrentUser, session: Session):
    if await session.get(School, school_id) is None:
        raise not_found("Maktab")
    await require_school_admin(session, user, school_id)

    for _ in range(5):  # kod to'qnashuvi juda kam, lekin bo'lishi mumkin
        cls = SchoolClass(school_id=school_id, name=body.name, grade=body.grade,
                          academic_year=body.academic_year, join_code=generate_join_code(),
                          join_code_rotated_at=datetime.now(timezone.utc))
        session.add(cls)
        try:
            await session.commit()
            return cls
        except IntegrityError as exc:
            await session.rollback()
            if "uq_classes_school_id" in str(exc.orig):
                raise conflict("class_exists", "Bu o'quv yilida shu nomli sinf allaqachon bor.") from exc
            if "uq_classes_join_code" not in str(exc.orig):
                raise
    raise AppError(500, "join_code_collision", "Sinf kodini yaratib bo'lmadi, qayta urinib ko'ring.")


@router.get("/schools/{school_id}/classes", response_model=list[ClassOut])
async def list_classes(school_id: int, user: CurrentUser, session: Session):
    """Admin — maktabning barcha sinflari; o'qituvchi — faqat o'zi dars beradigan sinflar."""
    if not await is_school_staff(session, user, school_id):
        raise forbidden()
    query = (select(SchoolClass)
             .where(SchoolClass.school_id == school_id, SchoolClass.is_archived.is_(False))
             .order_by(SchoolClass.academic_year.desc(), SchoolClass.grade, SchoolClass.name))
    is_admin = user.is_superadmin or await active_member(
        session, user, school_id, (MemberRole.SCHOOL_ADMIN,))
    if not is_admin:
        query = query.where(SchoolClass.id.in_(
            select(TeacherClass.class_id)
            .join(SchoolMember, SchoolMember.id == TeacherClass.member_id)
            .where(SchoolMember.user_id == user.id, SchoolMember.status == MemberStatus.ACTIVE)
        ))
    return list(await session.scalars(query))
