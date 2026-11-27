"""O'quvchi / ota-ona tomoni: sinf kodi orqali qo'shilish."""
from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.deps import CurrentUser, Session
from app.api.schemas import (
    EnrollmentRequestOut, JoinCodeIn, JoinLookupOut, JoinRequestIn, JoinRosterItem,
)
from app.db.enums import EnrollmentStatus
from app.db.models import EnrollmentRequest, School, Student, StudentAccount
from app.services import enrollment
from app.services.names import mask_names

router = APIRouter(prefix="/join", tags=["join"])


def _requester_view(req: EnrollmentRequest, full_name: str) -> EnrollmentRequestOut:
    """So'rovchi tasdiqlanmaguncha to'liq ismni ko'rmaydi (aks holda so'rov orqali ismlarni bilib olish mumkin)."""
    shown = full_name if req.status == EnrollmentStatus.APPROVED else mask_names([full_name])[0]
    return EnrollmentRequestOut(id=req.id, class_id=req.class_id, student_id=req.student_id,
                                student_name=shown, status=req.status, created_at=req.created_at)


@router.post("/lookup", response_model=JoinLookupOut)
async def lookup(body: JoinCodeIn, user: CurrentUser, session: Session):
    """Kod to'g'ri bo'lsa — sinf va ro'yxat (ismlar qisman yashirilgan). O'quvchi o'zini tanlaydi."""
    cls = await enrollment.find_class_by_code(session, user, body.code)
    school_name = await session.scalar(select(School.name).where(School.id == cls.school_id))
    students = await enrollment.class_roster(session, cls.id)
    ids = [s.id for s in students]
    mine = set(await session.scalars(
        select(StudentAccount.student_id).where(StudentAccount.user_id == user.id,
                                                StudentAccount.student_id.in_(ids))
    )) if ids else set()
    pending = set(await session.scalars(
        select(EnrollmentRequest.student_id).where(
            EnrollmentRequest.user_id == user.id,
            EnrollmentRequest.status == EnrollmentStatus.PENDING,
            EnrollmentRequest.student_id.in_(ids))
    )) if ids else set()
    masked = mask_names([s.full_name for s in students])
    return JoinLookupOut(
        class_id=cls.id, class_name=cls.name, academic_year=cls.academic_year,
        school_name=school_name,
        students=[JoinRosterItem(id=s.id,
                                 display_name=s.full_name if s.id in mine else shown,
                                 linked_to_me=s.id in mine, pending_from_me=s.id in pending)
                  for s, shown in zip(students, masked)],
    )


@router.post("/requests", response_model=EnrollmentRequestOut, status_code=status.HTTP_201_CREATED)
async def create_request(body: JoinRequestIn, user: CurrentUser, session: Session):
    req = await enrollment.create_request(session, user, body.code, body.student_id)
    name = await session.scalar(select(Student.full_name).where(Student.id == req.student_id))
    return _requester_view(req, name)


@router.get("/requests", response_model=list[EnrollmentRequestOut])
async def my_requests(user: CurrentUser, session: Session):
    rows = await session.execute(
        select(EnrollmentRequest, Student.full_name)
        .join(Student, Student.id == EnrollmentRequest.student_id)
        .where(EnrollmentRequest.user_id == user.id)
        .order_by(EnrollmentRequest.created_at.desc())
        .limit(50)
    )
    return [_requester_view(r, n) for r, n in rows]


@router.post("/requests/{request_id}/cancel", response_model=EnrollmentRequestOut)
async def cancel(request_id: int, user: CurrentUser, session: Session):
    req = await enrollment.cancel_own_request(session, user, request_id)
    name = await session.scalar(select(Student.full_name).where(Student.id == req.student_id))
    return _requester_view(req, name)
