"""O'quvchi profillari, sinfga biriktirish, Telegram akkauntga bog'lash va qo'shilish so'rovlari."""
from datetime import datetime

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, String, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TimestampMixin
from app.db.enums import EnrollmentStatus, pg_enum


class Student(IdMixin, TimestampMixin, Base):
    """O'quvchi profili. O'qituvchi ro'yxat sifatida oldindan kiritadi.

    Telegram akkauntsiz ham mavjud bo'la oladi (hali ulanmagan o'quvchi).
    """
    __tablename__ = "students"

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    is_archived: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), nullable=False)


class ClassStudent(Base):
    """O'quvchining sinfga biriktirilishi (o'quv yili sinf orqali aniqlanadi)."""
    __tablename__ = "class_students"
    __table_args__ = (
        CheckConstraint("left_at IS NULL OR left_at >= enrolled_at", name="left_after_enrolled"),
    )

    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), primary_key=True)
    student_id: Mapped[int] = mapped_column(
        ForeignKey("students.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    enrolled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StudentAccount(Base):
    """O'quvchi profili ↔ Telegram akkaunt (ko'pga-ko'p).

    Bitta ota-ona akkaunti → bir nechta farzand.
    Bitta o'quvchi → o'z telefoni va ota-onasining telefoni.
    """
    __tablename__ = "student_accounts"

    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    approved_by_member_id: Mapped[int | None] = mapped_column(ForeignKey("school_members.id", ondelete="SET NULL"))


class EnrollmentRequest(IdMixin, TimestampMixin, Base):
    """'Men ro'yxatdagi shu o'quvchiman' so'rovi.

    Oqim: sinf kodi → ro'yxatdan ismni tanlash → shu qator (pending) → o'qituvchi tasdiqlaydi
    → student_accounts ga yozuv qo'shiladi.
    """
    __tablename__ = "enrollment_requests"
    __table_args__ = (
        # Bitta akkaunt bitta o'quvchi uchun bir vaqtda faqat bitta kutilayotgan so'rov yubora oladi
        Index(
            "uq_enrollment_requests_pending",
            "student_id", "user_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
        CheckConstraint(
            "(status = 'pending') = (decided_at IS NULL)", name="decided_at_matches_status"
        ),
    )

    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[EnrollmentStatus] = mapped_column(
        pg_enum(EnrollmentStatus, "enrollment_status"),
        server_default=EnrollmentStatus.PENDING.value, nullable=False,
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by_member_id: Mapped[int | None] = mapped_column(ForeignKey("school_members.id", ondelete="SET NULL"))
