from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.db.enums import EnrollmentStatus, MemberRole, MemberStatus

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Foydalanuvchi ----------

class MembershipOut(ORM):
    id: int
    school_id: int
    school_name: str
    role: MemberRole
    status: MemberStatus
    full_name: str


class LinkedStudentOut(BaseModel):
    student_id: int
    full_name: str
    school_id: int
    classes: list["ClassBrief"]


class ClassBrief(BaseModel):
    id: int
    name: str
    academic_year: str


class MeOut(BaseModel):
    id: int
    telegram_id: int
    first_name: str | None
    last_name: str | None
    username: str | None
    is_superadmin: bool
    memberships: list[MembershipOut]
    students: list[LinkedStudentOut]


# ---------- Maktab va xodimlar ----------

class SchoolIn(BaseModel):
    name: Name
    region: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None


class SchoolOut(ORM):
    id: int
    name: str
    region: str | None
    is_active: bool


class MemberIn(BaseModel):
    """Xodimni qo'shish. Telegram ID'ni xodim Mini App'dagi 'Mening ID'm' ekranidan oladi."""
    telegram_id: int = Field(gt=0)
    full_name: Name
    role: MemberRole


class MemberOut(ORM):
    id: int
    user_id: int
    telegram_id: int
    full_name: str
    role: MemberRole
    status: MemberStatus


# ---------- Sinflar ----------

class ClassIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
    grade: int = Field(ge=1, le=11)
    academic_year: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{4}$")]

    @field_validator("academic_year")
    @classmethod
    def consecutive_years(cls, v: str) -> str:
        a, b = (int(x) for x in v.split("-"))
        if b != a + 1:
            raise ValueError("o'quv yili ketma-ket ikki yil bo'lishi kerak, masalan 2026-2027")
        return v


class ClassOut(ORM):
    id: int
    school_id: int
    name: str
    grade: int
    academic_year: str
    join_code: str | None
    is_archived: bool


class TeacherAssignIn(BaseModel):
    member_id: int


class StudentsBulkIn(BaseModel):
    names: list[Name] = Field(min_length=1, max_length=60)


class StudentsBulkOut(BaseModel):
    created: list["RosterStudentOut"]
    skipped_duplicates: list[str]


class RosterStudentOut(BaseModel):
    id: int
    full_name: str
    linked_accounts: int = 0
    pending_requests: int = 0


# ---------- Sinfga qo'shilish ----------

class JoinCodeIn(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=20)]


class JoinRosterItem(BaseModel):
    id: int
    # Qisman yashirilgan ("Ali V."). To'liq ism faqat shu akkauntga bog'langan o'quvchida.
    display_name: str
    linked_to_me: bool
    pending_from_me: bool


class JoinLookupOut(BaseModel):
    class_id: int
    class_name: str
    academic_year: str
    school_name: str
    students: list[JoinRosterItem]


class JoinRequestIn(JoinCodeIn):
    student_id: int


class EnrollmentRequestOut(BaseModel):
    id: int
    class_id: int
    student_id: int
    student_name: str
    status: EnrollmentStatus
    created_at: datetime
    # O'qituvchi so'rovchini taniy olishi uchun
    requester_name: str | None = None
    requester_username: str | None = None


LinkedStudentOut.model_rebuild()
StudentsBulkOut.model_rebuild()
