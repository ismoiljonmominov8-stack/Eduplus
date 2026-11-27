"""Testlar, savollar, urinishlar va javoblar."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger,
    String, Text, UniqueConstraint, func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IdMixin, TimestampMixin
from app.db.enums import AttemptStatus, ShowAnswers, TestStatus, pg_enum

OPTION_CHECK = "IN ('A','B','C','D')"


class Test(IdMixin, TimestampMixin, Base):
    __test__ = False  # pytest buni test klassi deb o'ylamasin
    __tablename__ = "tests"
    __table_args__ = (
        CheckConstraint("duration_minutes BETWEEN 1 AND 300", name="duration_range"),
        CheckConstraint("max_attempts BETWEEN 1 AND 10", name="max_attempts_range"),
        CheckConstraint("ends_at IS NULL OR starts_at IS NULL OR ends_at > starts_at", name="window_order"),
        # E'lon qilingan test albatta vaqt oralig'iga ega bo'lishi kerak
        CheckConstraint(
            "status = 'draft' OR (starts_at IS NOT NULL AND ends_at IS NOT NULL AND published_at IS NOT NULL)",
            name="published_has_window",
        ),
        Index("ix_tests_class_status", "class_id", "status"),
    )

    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id", ondelete="CASCADE"), nullable=False)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    author_member_id: Mapped[int] = mapped_column(ForeignKey("school_members.id", ondelete="RESTRICT"), nullable=False)
    subject_id: Mapped[int | None] = mapped_column(ForeignKey("subjects.id", ondelete="SET NULL"))

    title: Mapped[str] = mapped_column(String(200), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    max_attempts: Mapped[int] = mapped_column(SmallInteger, server_default=sql_text("1"), nullable=False)
    shuffle_questions: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"), nullable=False)
    shuffle_options: Mapped[bool] = mapped_column(Boolean, server_default=sql_text("false"), nullable=False)
    show_answers: Mapped[ShowAnswers] = mapped_column(
        pg_enum(ShowAnswers, "show_answers"),
        server_default=ShowAnswers.AFTER_DEADLINE.value, nullable=False,
    )
    status: Mapped[TestStatus] = mapped_column(
        pg_enum(TestStatus, "test_status"), server_default=TestStatus.DRAFT.value, nullable=False
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Excel orqali yuklangan bo'lsa — asl fayl saqlangan joy
    source_file_path: Mapped[str | None] = mapped_column(String(500))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    questions: Mapped[list["Question"]] = relationship(
        back_populates="test", order_by="Question.position", cascade="all, delete-orphan"
    )


class Question(IdMixin, Base):
    """Savol. Test `draft` holatidan chiqqach — bazadagi trigger tahrirlashni bloklaydi."""
    __tablename__ = "questions"
    __table_args__ = (
        UniqueConstraint("test_id", "position", deferrable=True, initially="DEFERRED"),
        CheckConstraint(f"correct_option IS NULL OR correct_option {OPTION_CHECK}", name="correct_option_valid"),
        CheckConstraint("points > 0 AND points <= 1000", name="points_range"),
        CheckConstraint("length(trim(text)) > 0", name="text_not_blank"),
        CheckConstraint(
            "length(trim(option_a)) > 0 AND length(trim(option_b)) > 0 "
            "AND length(trim(option_c)) > 0 AND length(trim(option_d)) > 0",
            name="options_not_blank",
        ),
    )

    test_id: Mapped[int] = mapped_column(ForeignKey("tests.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    option_a: Mapped[str] = mapped_column(Text, nullable=False)
    option_b: Mapped[str] = mapped_column(Text, nullable=False)
    option_c: Mapped[str] = mapped_column(Text, nullable=False)
    option_d: Mapped[str] = mapped_column(Text, nullable=False)
    # Qoralamada NULL bo'lishi mumkin (standart tanlov yo'q). E'lon qilishda trigger NULL ni rad etadi.
    correct_option: Mapped[str | None] = mapped_column(String(1))
    points: Mapped[Decimal] = mapped_column(Numeric(6, 2), server_default=sql_text("1"), nullable=False)

    test: Mapped[Test] = relationship(back_populates="questions")


class TestAttempt(IdMixin, Base):
    """O'quvchining bitta urinishi. `deadline_at` ni bazadagi trigger hisoblaydi."""
    __test__ = False
    __tablename__ = "test_attempts"
    __table_args__ = (
        UniqueConstraint("test_id", "student_id", "attempt_no"),
        # Bir vaqtda bitta ochiq urinish
        Index(
            "uq_test_attempts_one_open",
            "test_id", "student_id",
            unique=True,
            postgresql_where=sql_text("status = 'in_progress'"),
        ),
        CheckConstraint("attempt_no >= 1", name="attempt_no_positive"),
        CheckConstraint(
            "(status = 'in_progress') = (finished_at IS NULL)", name="finished_matches_status"
        ),
    )

    test_id: Mapped[int] = mapped_column(ForeignKey("tests.id", ondelete="CASCADE"), nullable=False)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    # Qaysi Telegram akkauntdan topshirildi (ota-ona telefoni va h.k.)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    attempt_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    status: Mapped[AttemptStatus] = mapped_column(
        pg_enum(AttemptStatus, "attempt_status"),
        server_default=AttemptStatus.IN_PROGRESS.value, nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Baholash natijasi (urinish yopilganda yoziladi)
    score: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    max_score: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    correct_count: Mapped[int | None] = mapped_column(SmallInteger)
    wrong_count: Mapped[int | None] = mapped_column(SmallInteger)
    unanswered_count: Mapped[int | None] = mapped_column(SmallInteger)


class StudentAnswer(IdMixin, Base):
    """Bitta savolga javob. (attempt_id, question_id) yagona → UPSERT bilan yoziladi."""
    __tablename__ = "student_answers"
    __table_args__ = (
        UniqueConstraint("attempt_id", "question_id"),
        CheckConstraint(f"selected_option {OPTION_CHECK}", name="selected_option_valid"),
    )

    attempt_id: Mapped[int] = mapped_column(ForeignKey("test_attempts.id", ondelete="CASCADE"), nullable=False)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"), nullable=False, index=True)
    selected_option: Mapped[str] = mapped_column(String(1), nullable=False)
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # Urinish yopilganda baholash vaqtida to'ldiriladi
    is_correct: Mapped[bool | None] = mapped_column(Boolean)
