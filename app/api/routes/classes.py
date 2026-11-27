from datetime import datetime, timezone

from fastapi import APIRouter, status
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from app.api.deps import (
    CurrentUser, Session, active_member, get_class_for_manager, require_school_admin,
)
from app.api.errors import AppError, not_found
from app.api.schemas import (
    ClassOut, EnrollmentRequestOut, RosterStudentOut, StudentsBulkIn, StudentsBulkOut,
    TeacherAssignIn,
)
from app.db.enums import EnrollmentStatus, MemberRole, MemberStatus
from app.db.join_codes import generate_join_code
from app.db.models import (
    ClassStudent, EnrollmentRequest, SchoolMember, Student, StudentAccount, TeacherClass, User,
)
from app.services import enrollment

router = APIRouter(tags=["classes"])


async def _decider_member_id(session, user, school_id: int) -> int | None:
    """Kim tasdiqladi — tarix uchun. Platforma egasining maktabda a'zoligi bo'lmasligi mumkin."""
    m = await active_member(session, user, school_id, (MemberRole.TEACHER, MemberRole.SCHOOL_ADMIN))
    return m.id if m else None


# ---------- O'qituvchini biriktirish ----------

@router.post("/classes/{class_id}/teachers", status_code=status.HTTP_204_NO_CONTENT)
async def assign_teacher(class_id: int, body: TeacherAssignIn, user: CurrentUser, session: Session):
    cls = await get_class_for_manager(session, user, class_id)
    await require_school_admin(session, user, cls.school_id)
    member = await session.get(SchoolMember, body.member_id)
    # Boshqa maktab o'qituvchisini biriktirib bo'lmaydi
    if (member is None or member.school_id != cls.school_id
            or member.role != MemberRole.TEACHER or member.status != MemberStatus.ACTIVE):
        raise not_found("O'qituvchi")
    await session.execute(
        insert(TeacherClass).values(class_id=class_id, member_id=member.id).on_conflict_do_nothing()
    )
    await session.commit()


@router.delete("/classes/{class_id}/teachers/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unassign_teacher(class_id: int, member_id: int, user: CurrentUser, session: Session):
    cls = await get_class_for_manager(session, user, class_id)
    await require_school_admin(session, user, cls.school_id)
    link = await session.get(TeacherClass, (class_id, member_id))
    if link:
        await session.delete(link)
        await session.commit()


# ---------- Sinf kodi ----------

@router.post("/classes/{class_id}/join-code/rotate", response_model=ClassOut)
async def rotate_join_code(class_id: int, user: CurrentUser, session: Session):
    """Yangi kod. Eski kod darhol ishlamay qoladi (kutilayotgan so'rovlar saqlanadi)."""
    cls = await get_class_for_manager(session, user, class_id)
    for _ in range(5):
        cls.join_code = generate_join_code()
        cls.join_code_rotated_at = datetime.now(timezone.utc)
        try:
            await session.commit()
            return cls
        except IntegrityError:
            await session.rollback()
            cls = await get_class_for_manager(session, user, class_id)
    raise AppError(500, "join_code_collision", "Sinf kodini yaratib bo'lmadi, qayta urinib ko'ring.")


@router.post("/classes/{class_id}/join-code/disable", response_model=ClassOut)
async def disable_join_code(class_id: int, user: CurrentUser, session: Session):
    """Hamma qo'shilib bo'lgach, kodni o'chirib qo'yish mumkin."""
    cls = await get_class_for_manager(session, user, class_id)
    cls.join_code = None
    cls.join_code_rotated_at = datetime.now(timezone.utc)
    await session.commit()
    return cls


# ---------- O'quvchilar ro'yxati ----------

def _key(name: str) -> str:
    return " ".join(name.lower().split())


@router.post("/classes/{class_id}/students", response_model=StudentsBulkOut,
             status_code=status.HTTP_201_CREATED)
async def add_students(class_id: int, body: StudentsBulkIn, user: CurrentUser, session: Session):
    """Ro'yxat qo'shish (60 tagacha). Sinfda bor ism qayta qo'shilmaydi."""
    cls = await get_class_for_manager(session, user, class_id)
    existing = {_key(s.full_name) for s in await enrollment.class_roster(session, class_id)}

    created, skipped = [], []
    for raw in body.names:
        name = " ".join(raw.split())
        if _key(name) in existing:
            skipped.append(name)
            continue
        existing.add(_key(name))
        student = Student(school_id=cls.school_id, full_name=name)
        session.add(student)
        await session.flush()
        session.add(ClassStudent(class_id=class_id, student_id=student.id))
        created.append(RosterStudentOut(id=student.id, full_name=name))
    await session.commit()
    return StudentsBulkOut(created=created, skipped_duplicates=skipped)


@router.get("/classes/{class_id}/students", response_model=list[RosterStudentOut])
async def roster(class_id: int, user: CurrentUser, session: Session):
    """O'qituvchi uchun: kim ulangan, kimdan so'rov kutilmoqda."""
    await get_class_for_manager(session, user, class_id)
    linked = (select(func.count()).select_from(StudentAccount)
              .where(StudentAccount.student_id == Student.id).scalar_subquery())
    pending = (select(func.count()).select_from(EnrollmentRequest)
               .where(EnrollmentRequest.student_id == Student.id,
                      EnrollmentRequest.class_id == class_id,
                      EnrollmentRequest.status == EnrollmentStatus.PENDING).scalar_subquery())
    rows = await session.execute(
        select(Student.id, Student.full_name, linked, pending)
        .join(ClassStudent, ClassStudent.student_id == Student.id)
        .where(ClassStudent.class_id == class_id, ClassStudent.left_at.is_(None),
               Student.is_archived.is_(False))
        .order_by(Student.full_name)
    )
    return [RosterStudentOut(id=i, full_name=n, linked_accounts=lc, pending_requests=pc)
            for i, n, lc, pc in rows]


# ---------- Qo'shilish so'rovlari ----------

@router.get("/classes/{class_id}/enrollment-requests", response_model=list[EnrollmentRequestOut])
async def list_requests(class_id: int, user: CurrentUser, session: Session,
                        status: EnrollmentStatus = EnrollmentStatus.PENDING):
    await get_class_for_manager(session, user, class_id)
    rows = await session.execute(
        select(EnrollmentRequest, Student.full_name, User)
        .join(Student, Student.id == EnrollmentRequest.student_id)
        .join(User, User.id == EnrollmentRequest.user_id)
        .where(EnrollmentRequest.class_id == class_id, EnrollmentRequest.status == status)
        .order_by(EnrollmentRequest.created_at)
    )
    return [
        EnrollmentRequestOut(
            id=r.id, class_id=r.class_id, student_id=r.student_id, student_name=name,
            status=r.status, created_at=r.created_at,
            requester_name=" ".join(x for x in (u.first_name, u.last_name) if x) or None,
            requester_username=u.username,
        )
        for r, name, u in rows
    ]


async def _request_for_manager(session, user, request_id: int) -> EnrollmentRequest:
    req = await session.get(EnrollmentRequest, request_id)
    if req is None:
        raise not_found("So'rov")
    await get_class_for_manager(session, user, req.class_id)
    return req


def _out(req: EnrollmentRequest, student_name: str) -> EnrollmentRequestOut:
    return EnrollmentRequestOut(id=req.id, class_id=req.class_id, student_id=req.student_id,
                                student_name=student_name, status=req.status, created_at=req.created_at)


@router.post("/enrollment-requests/{request_id}/approve", response_model=EnrollmentRequestOut)
async def approve(request_id: int, user: CurrentUser, session: Session):
    req = await _request_for_manager(session, user, request_id)
    cls_school = (await get_class_for_manager(session, user, req.class_id)).school_id
    req = await enrollment.approve_request(session, request_id, await _decider_member_id(session, user, cls_school))
    name = await session.scalar(select(Student.full_name).where(Student.id == req.student_id))
    return _out(req, name)


@router.post("/enrollment-requests/{request_id}/reject", response_model=EnrollmentRequestOut)
async def reject(request_id: int, user: CurrentUser, session: Session):
    req = await _request_for_manager(session, user, request_id)
    cls_school = (await get_class_for_manager(session, user, req.class_id)).school_id
    req = await enrollment.reject_request(session, request_id, await _decider_member_id(session, user, cls_school))
    name = await session.scalar(select(Student.full_name).where(Student.id == req.student_id))
    return _out(req, name)
