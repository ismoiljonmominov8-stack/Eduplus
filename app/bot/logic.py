"""Bot mantig'i — aiogram'dan mustaqil.

Har bir funksiya `Result` qaytaradi: foydalanuvchiga javob (`reply`) va boshqa odamlarga
yuboriladigan xabarlar (`notify`). Telegram'ga yuborishni handlerlar qatlami bajaradi.
Shu sabab butun oqimni Telegram'siz, haqiqiy bazada test qilish mumkin.

Callback ma'lumotlari (64 baytgacha):
    join              — sinf kodini so'rash
    pick:<kod>:<sid>  — ro'yxatdan o'quvchini tanlash
    kid:<sid>         — ulangan profil kartasi
    pend              — o'qituvchi: kutilayotgan so'rovlar
    ok:<rid> / no:<rid> — o'qituvchi: tasdiqlash / rad etish
    home              — bosh sahifa
"""
from dataclasses import dataclass, field

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import active_member, get_class_for_manager
from app.api.errors import AppError
from app.bot import texts as T
from app.bot.texts import esc
from app.db.enums import EnrollmentStatus, MemberRole, MemberStatus
from app.db.join_codes import normalize_join_code
from app.db.models import (
    ClassStudent, EnrollmentRequest, School, SchoolClass, SchoolMember, Student, StudentAccount,
    TeacherClass, User,
)
from app.services import enrollment
from app.services.names import mask_names

MAX_PENDING_SHOWN = 10


@dataclass
class Button:
    text: str
    data: str


@dataclass
class Screen:
    text: str
    buttons: list[list[Button]] = field(default_factory=list)


@dataclass
class Outgoing:
    chat_id: int
    screen: Screen


@dataclass
class Result:
    reply: Screen
    extra: list[Screen] = field(default_factory=list)      # foydalanuvchiga qo'shimcha xabarlar
    notify: list[Outgoing] = field(default_factory=list)   # boshqa foydalanuvchilarga
    # Hech bir `notify` yetib bormasa, foydalanuvchiga shu xabar yuboriladi
    if_undelivered: Screen | None = None


def _home_row() -> list[Button]:
    return [Button(T.BTN_HOME, "home")]


def requester_label(u: User) -> str:
    if u.username:
        return "@" + esc(u.username)
    name = " ".join(x for x in (u.first_name, u.last_name) if x)
    return esc(name) if name else f"ID {u.telegram_id}"


# ---------- Rollar bo'yicha yordamchi so'rovlar ----------

def _manageable_classes_query(user: User):
    """Foydalanuvchi so'rovlarini ko'rib chiqa oladigan sinflar: o'qituvchi sifatida yoki maktab admini."""
    as_teacher = (select(TeacherClass.class_id)
                  .join(SchoolMember, SchoolMember.id == TeacherClass.member_id)
                  .where(SchoolMember.user_id == user.id,
                         SchoolMember.status == MemberStatus.ACTIVE,
                         SchoolMember.role == MemberRole.TEACHER))
    admin_schools = (select(SchoolMember.school_id)
                     .where(SchoolMember.user_id == user.id,
                            SchoolMember.status == MemberStatus.ACTIVE,
                            SchoolMember.role == MemberRole.SCHOOL_ADMIN))
    return select(SchoolClass.id).where(
        SchoolClass.is_archived.is_(False),
        or_(SchoolClass.id.in_(as_teacher), SchoolClass.school_id.in_(admin_schools)),
    )


async def pending_count(session: AsyncSession, user: User) -> int:
    return await session.scalar(
        select(func.count()).select_from(EnrollmentRequest).where(
            EnrollmentRequest.status == EnrollmentStatus.PENDING,
            EnrollmentRequest.class_id.in_(_manageable_classes_query(user)),
        )
    )


async def approver_chat_ids(session: AsyncSession, class_id: int) -> list[int]:
    """So'rov kimga boradi: sinf o'qituvchilariga; o'qituvchi biriktirilmagan bo'lsa — maktab adminlariga."""
    teachers = list(await session.scalars(
        select(User.telegram_id)
        .join(SchoolMember, SchoolMember.user_id == User.id)
        .join(TeacherClass, TeacherClass.member_id == SchoolMember.id)
        .where(TeacherClass.class_id == class_id,
               SchoolMember.status == MemberStatus.ACTIVE,
               SchoolMember.role == MemberRole.TEACHER)
        .distinct()
    ))
    if teachers:
        return teachers
    school_id = select(SchoolClass.school_id).where(SchoolClass.id == class_id).scalar_subquery()
    return list(await session.scalars(
        select(User.telegram_id)
        .join(SchoolMember, SchoolMember.user_id == User.id)
        .where(SchoolMember.school_id == school_id,
               SchoolMember.status == MemberStatus.ACTIVE,
               SchoolMember.role == MemberRole.SCHOOL_ADMIN)
        .distinct()
    ))


# ---------- /start ----------

async def start(session: AsyncSession, user: User, start_param: str | None = None) -> Result:
    # t.me/bot?start=K7Q2XM havolasi orqali kelgan bo'lsa — darhol kodni tekshiramiz
    if start_param and normalize_join_code(start_param) == start_param.upper():
        return await handle_code(session, user, start_param)
    return Result(reply=await home_screen(session, user))


async def home_screen(session: AsyncSession, user: User) -> Screen:
    rows = await session.execute(
        select(Student.id, Student.full_name, SchoolClass.name)
        .join(StudentAccount, StudentAccount.student_id == Student.id)
        .outerjoin(ClassStudent, (ClassStudent.student_id == Student.id) & ClassStudent.left_at.is_(None))
        .outerjoin(SchoolClass, SchoolClass.id == ClassStudent.class_id)
        .where(StudentAccount.user_id == user.id, Student.is_archived.is_(False))
        .order_by(Student.full_name, SchoolClass.academic_year.desc())
    )
    kids: dict[int, tuple[str, list[str]]] = {}
    for sid, name, cls_name in rows:
        kids.setdefault(sid, (name, []))[1].extend([cls_name] if cls_name else [])

    is_staff = await session.scalar(
        select(func.count()).select_from(SchoolMember).where(
            SchoolMember.user_id == user.id, SchoolMember.status == MemberStatus.ACTIVE)
    )
    pend = await pending_count(session, user) if is_staff else 0

    if not kids and not is_staff:
        return Screen(T.WELCOME_NEW, [[Button(T.BTN_JOIN, "join")]])

    lines = [T.WELCOME_BACK.format(name=esc(user.first_name or ""))]
    buttons: list[list[Button]] = []
    if is_staff:
        lines.append(f"\nKutilayotgan so'rovlar: <b>{pend}</b>")
        if pend:
            buttons.append([Button(T.BTN_PENDING.format(n=pend), "pend")])
    if kids:
        lines.append("\nUlangan profillar:")
        for sid, (name, classes) in kids.items():
            suffix = f" — {esc(', '.join(classes))}" if classes else ""
            lines.append(f"• {esc(name)}{suffix}")
            buttons.append([Button(f"👤 {name}", f"kid:{sid}")])
    buttons.append([Button(T.BTN_JOIN, "join")])
    return Screen("\n".join(lines), buttons)


def ask_code() -> Result:
    return Result(reply=Screen(T.ASK_CODE, [_home_row()]))


# ---------- Sinf kodi va ro'yxat ----------

async def handle_code(session: AsyncSession, user: User, raw_code: str) -> Result:
    try:
        cls = await enrollment.find_class_by_code(session, user, raw_code)
    except AppError as exc:
        return Result(reply=Screen(esc(exc.message), [[Button(T.BTN_JOIN, "join")], _home_row()]))

    code = normalize_join_code(raw_code)
    school = await session.get(School, cls.school_id)
    students = await enrollment.class_roster(session, cls.id)
    if not students:
        return Result(reply=Screen(T.ROSTER_EMPTY, [_home_row()]))

    ids = [s.id for s in students]
    mine = set(await session.scalars(select(StudentAccount.student_id).where(
        StudentAccount.user_id == user.id, StudentAccount.student_id.in_(ids))))
    pending = set(await session.scalars(select(EnrollmentRequest.student_id).where(
        EnrollmentRequest.user_id == user.id, EnrollmentRequest.status == EnrollmentStatus.PENDING,
        EnrollmentRequest.student_id.in_(ids))))

    buttons = []
    for s, shown in zip(students, mask_names([s.full_name for s in students])):
        if s.id in mine:
            continue
        label = f"⏳ {shown}" if s.id in pending else shown
        buttons.append([Button(label, f"pick:{code}:{s.id}")])

    header = T.ROSTER_HEADER.format(school=esc(school.name), cls=esc(cls.name), year=cls.academic_year)
    if not buttons:
        return Result(reply=Screen(f"{header}\n\n{T.ROSTER_ALL_LINKED}", [_home_row()]))
    buttons.append(_home_row())
    return Result(reply=Screen(f"{header}\n\n{T.NOT_IN_LIST_HINT}", buttons))


async def handle_pick(session: AsyncSession, user: User, code: str, student_id: int) -> Result:
    try:
        req = await enrollment.create_request(session, user, code, student_id)
    except AppError as exc:
        return Result(reply=Screen(esc(exc.message), [_home_row()]))

    student = await session.get(Student, req.student_id)
    cls = await session.get(SchoolClass, req.class_id)
    shown = mask_names([student.full_name])[0]

    teacher_screen = Screen(
        T.TEACHER_NEW_REQUEST.format(cls=esc(cls.name), student=esc(student.full_name),
                                     requester=requester_label(user)),
        [[Button(T.BTN_APPROVE, f"ok:{req.id}"), Button(T.BTN_REJECT, f"no:{req.id}")]],
    )
    return Result(
        reply=Screen(T.REQUEST_SENT.format(student=esc(shown), cls=esc(cls.name)), [_home_row()]),
        notify=[Outgoing(chat_id, teacher_screen) for chat_id in await approver_chat_ids(session, cls.id)],
        if_undelivered=Screen(T.REQUEST_NOT_DELIVERED),
    )


# ---------- O'qituvchi: so'rovlar ----------

async def pending_list(session: AsyncSession, user: User) -> Result:
    total = await pending_count(session, user)
    if not total:
        return Result(reply=Screen(T.TEACHER_NO_PENDING, [_home_row()]))
    rows = await session.execute(
        select(EnrollmentRequest, Student.full_name, SchoolClass.name, User)
        .join(Student, Student.id == EnrollmentRequest.student_id)
        .join(SchoolClass, SchoolClass.id == EnrollmentRequest.class_id)
        .join(User, User.id == EnrollmentRequest.user_id)
        .where(EnrollmentRequest.status == EnrollmentStatus.PENDING,
               EnrollmentRequest.class_id.in_(_manageable_classes_query(user)))
        .order_by(EnrollmentRequest.created_at)
        .limit(MAX_PENDING_SHOWN)
    )
    screens = [
        Screen(T.TEACHER_NEW_REQUEST.format(cls=esc(cls_name), student=esc(name),
                                            requester=requester_label(requester)),
               [[Button(T.BTN_APPROVE, f"ok:{req.id}"), Button(T.BTN_REJECT, f"no:{req.id}")]])
        for req, name, cls_name, requester in rows
    ]
    if total > MAX_PENDING_SHOWN:
        screens.append(Screen(T.TEACHER_MORE_PENDING.format(n=total - MAX_PENDING_SHOWN), [_home_row()]))
    return Result(reply=screens[0], extra=screens[1:])


async def decide(session: AsyncSession, user: User, request_id: int, approve: bool) -> Result:
    req = await session.get(EnrollmentRequest, request_id)
    if req is None:
        return Result(reply=Screen(T.NO_PERMISSION))
    try:
        # Ruxsat: shu sinf o'qituvchisi yoki shu maktab admini. Boshqa maktab xodimi o'ta olmaydi.
        cls = await get_class_for_manager(session, user, req.class_id)
    except AppError:
        return Result(reply=Screen(T.NO_PERMISSION))

    member = await active_member(session, user, cls.school_id, (MemberRole.TEACHER, MemberRole.SCHOOL_ADMIN))
    member_id = member.id if member else None
    by = esc(member.full_name if member else (user.first_name or "admin"))
    student = await session.get(Student, req.student_id)
    requester = await session.get(User, req.user_id)

    try:
        if approve:
            req = await enrollment.approve_request(session, request_id, member_id)
        else:
            req = await enrollment.reject_request(session, request_id, member_id)
    except AppError:
        await session.refresh(req)
        status = T.STATUS_UZ.get(req.status.value, req.status.value)
        return Result(reply=Screen(T.TEACHER_ALREADY_DECIDED.format(status=status)))

    icon, verdict = ("✅", "Tasdiqlandi") if approve else ("❌", "Rad etildi")
    reply = Screen(T.TEACHER_DECIDED.format(icon=icon, verdict=verdict, student=esc(student.full_name),
                                            cls=esc(cls.name), requester=requester_label(requester), by=by))
    template = T.STUDENT_APPROVED if approve else T.STUDENT_REJECTED
    shown = student.full_name if approve else mask_names([student.full_name])[0]
    to_student = Screen(template.format(student=esc(shown), cls=esc(cls.name)))
    return Result(reply=reply, notify=[Outgoing(requester.telegram_id, to_student)])


# ---------- Profil ----------

async def kid_card(session: AsyncSession, user: User, student_id: int) -> Result:
    if await session.get(StudentAccount, (student_id, user.id)) is None:
        return Result(reply=Screen(T.PROFILE_NOT_LINKED, [_home_row()]))
    student = await session.get(Student, student_id)
    school = await session.get(School, student.school_id)
    classes = list(await session.scalars(
        select(SchoolClass.name).join(ClassStudent, ClassStudent.class_id == SchoolClass.id)
        .where(ClassStudent.student_id == student_id, ClassStudent.left_at.is_(None))
        .order_by(SchoolClass.academic_year.desc())
    ))
    return Result(reply=Screen(
        T.PROFILE_CARD.format(student=esc(student.full_name), school=esc(school.name),
                              classes=esc(", ".join(classes) or "—")),
        [_home_row()],
    ))
