import enum

from sqlalchemy import Enum as SAEnum


class MemberRole(str, enum.Enum):
    SCHOOL_ADMIN = "school_admin"
    TEACHER = "teacher"


class MemberStatus(str, enum.Enum):
    PENDING = "pending"   # taklif qilingan / tasdiq kutmoqda
    ACTIVE = "active"
    REVOKED = "revoked"


class EnrollmentStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class TestStatus(str, enum.Enum):
    __test__ = False
    DRAFT = "draft"           # savollarni tahrirlash mumkin
    PUBLISHED = "published"   # savollar va javob kaliti o'zgarmaydi
    CLOSED = "closed"
    ARCHIVED = "archived"


class ShowAnswers(str, enum.Enum):
    IMMEDIATELY = "immediately"
    AFTER_DEADLINE = "after_deadline"
    NEVER = "never"


class AttemptStatus(str, enum.Enum):
    IN_PROGRESS = "in_progress"
    SUBMITTED = "submitted"   # o'quvchi o'zi topshirdi
    EXPIRED = "expired"       # vaqt tugadi, server avtomatik yopdi


def pg_enum(enum_cls: type[enum.Enum], name: str) -> SAEnum:
    """PostgreSQL native ENUM, bazada qiymatlar (kichik harfda) saqlanadi."""
    return SAEnum(
        enum_cls,
        name=name,
        values_callable=lambda e: [m.value for m in e],
        validate_strings=True,
    )
