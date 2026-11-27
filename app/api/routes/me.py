from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, Session
from app.api.schemas import ClassBrief, LinkedStudentOut, MembershipOut, MeOut
from app.db.models import ClassStudent, School, SchoolClass, SchoolMember, Student, StudentAccount

router = APIRouter(tags=["me"])


@router.get("/me", response_model=MeOut)
async def me(user: CurrentUser, session: Session) -> MeOut:
    """Mini App ochilganda birinchi chaqiriladi: kim ekanligim va qaysi rollarim bor."""
    member_rows = await session.execute(
        select(SchoolMember, School.name)
        .join(School, School.id == SchoolMember.school_id)
        .where(SchoolMember.user_id == user.id)
        .order_by(School.name)
    )
    memberships = [
        MembershipOut(id=m.id, school_id=m.school_id, school_name=name, role=m.role,
                      status=m.status, full_name=m.full_name)
        for m, name in member_rows
    ]

    students = list(await session.scalars(
        select(Student)
        .join(StudentAccount, StudentAccount.student_id == Student.id)
        .where(StudentAccount.user_id == user.id, Student.is_archived.is_(False))
        .order_by(Student.full_name)
    ))
    class_rows = await session.execute(
        select(ClassStudent.student_id, SchoolClass)
        .join(SchoolClass, SchoolClass.id == ClassStudent.class_id)
        .where(ClassStudent.student_id.in_([s.id for s in students]),
               ClassStudent.left_at.is_(None))
        .order_by(SchoolClass.academic_year.desc())
    ) if students else []
    classes_by_student: dict[int, list[ClassBrief]] = {}
    for student_id, cls in class_rows:
        classes_by_student.setdefault(student_id, []).append(
            ClassBrief(id=cls.id, name=cls.name, academic_year=cls.academic_year)
        )

    return MeOut(
        id=user.id,
        telegram_id=user.telegram_id,
        first_name=user.first_name,
        last_name=user.last_name,
        username=user.username,
        is_superadmin=user.is_superadmin,
        memberships=memberships,
        students=[
            LinkedStudentOut(student_id=s.id, full_name=s.full_name, school_id=s.school_id,
                             classes=classes_by_student.get(s.id, []))
            for s in students
        ],
    )
