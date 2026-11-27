"""Maktab, foydalanuvchi (Telegram akkaunt), xodim, fan va sinflar."""
from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, SmallInteger,
    String, UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IdMixin, TimestampMixin
from app.db.enums import MemberRole, MemberStatus, pg_enum


class School(IdMixin, TimestampMixin, Base):
    __tablename__ = "schools"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    region: Mapped[str | None] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), nullable=False)

    classes: Mapped[list["SchoolClass"]] = relationship(back_populates="school")
    members: Mapped[list["SchoolMember"]] = relationship(back_populates="school")


class User(IdMixin, TimestampMixin, Base):
    """Telegram akkaunti — tizimga kirish vositasi. O'quvchi profili emas.

    Bitta akkaunt: o'qituvchi, maktab admini, ota-ona yoki o'quvchining o'zi bo'lishi mumkin.
    Rollar `school_members` va `student_accounts` orqali beriladi, bu yerda emas.
    """
    __tablename__ = "users"

    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    first_name: Mapped[str | None] = mapped_column(String(128))
    last_name: Mapped[str | None] = mapped_column(String(128))
    username: Mapped[str | None] = mapped_column(String(64))
    language_code: Mapped[str | None] = mapped_column(String(10))
    # Platforma egasi (siz). Maktablar va maktab adminlarini yaratadi.
    is_superadmin: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    memberships: Mapped[list["SchoolMember"]] = relationship(
        back_populates="user", foreign_keys="SchoolMember.user_id"
    )


class SchoolMember(IdMixin, TimestampMixin, Base):
    """Xodimning maktabdagi roli (o'qituvchi yoki maktab admini).

    Rol foydalanuvchiga emas, maktabga bog'langan: bitta odam 2 ta maktabda ishlashi mumkin.
    O'qituvchi o'zini o'zi qo'sha olmaydi — status `active` bo'lishini admin tasdiqlaydi.
    """
    __tablename__ = "school_members"
    __table_args__ = (
        UniqueConstraint("school_id", "user_id", "role"),
    )

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[MemberRole] = mapped_column(pg_enum(MemberRole, "member_role"), nullable=False)
    status: Mapped[MemberStatus] = mapped_column(
        pg_enum(MemberStatus, "member_status"),
        server_default=MemberStatus.PENDING.value, nullable=False,
    )
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    approved_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    school: Mapped[School] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="memberships", foreign_keys=[user_id])


class Subject(IdMixin, Base):
    __tablename__ = "subjects"
    __table_args__ = (UniqueConstraint("school_id", "name"),)

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)


class SchoolClass(IdMixin, TimestampMixin, Base):
    """Sinf, masalan '7-A', aniq o'quv yili uchun.

    Keyingi yili 8-A — bu yangi qator. Eski yilning natijalari aralashmaydi.
    """
    __tablename__ = "classes"
    __table_args__ = (
        UniqueConstraint("school_id", "academic_year", "name"),
        CheckConstraint("grade BETWEEN 1 AND 11", name="grade_range"),
        CheckConstraint("academic_year ~ '^[0-9]{4}-[0-9]{4}$'", name="academic_year_format"),
        CheckConstraint("join_code IS NULL OR join_code ~ '^[A-Z2-9]{6,10}$'", name="join_code_format"),
    )

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(20), nullable=False)          # "7-A"
    grade: Mapped[int] = mapped_column(SmallInteger, nullable=False)        # 7
    academic_year: Mapped[str] = mapped_column(String(9), nullable=False)   # "2026-2027"
    # Tasodifiy kod. NULL = sinfga qo'shilish yopiq.
    join_code: Mapped[str | None] = mapped_column(String(10), unique=True)
    join_code_rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_archived: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), nullable=False)

    school: Mapped[School] = relationship(back_populates="classes")


class TeacherClass(Base):
    """Qaysi o'qituvchi qaysi sinfga dars beradi. O'qituvchi faqat shu sinflarni ko'radi."""
    __tablename__ = "teacher_classes"

    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), primary_key=True)
    member_id: Mapped[int] = mapped_column(
        ForeignKey("school_members.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
