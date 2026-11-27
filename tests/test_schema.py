"""Ma'lumotlar bazasi qoidalarini tekshiradi: cheklovlar, triggerlar va baholash."""
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.enums import AttemptStatus, EnrollmentStatus, TestStatus
from app.db.join_codes import ALPHABET, generate_join_code, normalize_join_code
from app.db.models import (
    EnrollmentRequest, Question, SchoolClass, StudentAccount, Test, TestAttempt,
)
from tests.conftest import now, publish, sql


@contextmanager
def rejected(db, code: str):
    """Buyruq bazada rad etilishini va xato kodi mosligini tekshiradi."""
    with pytest.raises(DBAPIError) as exc:
        with db.begin_nested():
            yield
            db.flush()
    assert code in str(exc.value), str(exc.value)


def start_attempt(db, w, student=None, attempt_no=1) -> TestAttempt:
    a = TestAttempt(test_id=w["test"].id, student_id=(student or w["ali"]).id,
                    user_id=w["parent_user"].id, attempt_no=attempt_no,
                    deadline_at=now() + timedelta(days=365))  # mijoz qiymati — trigger almashtiradi
    db.add(a)
    db.flush()
    db.refresh(a)
    return a


def answer(db, attempt_id: int, question_id: int, option: str) -> None:
    sql(db, """
        INSERT INTO student_answers (attempt_id, question_id, selected_option)
        VALUES (:a, :q, :o)
        ON CONFLICT (attempt_id, question_id)
        DO UPDATE SET selected_option = EXCLUDED.selected_option
    """, a=attempt_id, q=question_id, o=option)


def push_deadline_into_past(db, attempt_id: int) -> None:
    """Vaqtni kutmaslik uchun: triggerlarni vaqtincha o'chirib, muddatni o'tmishga suramiz."""
    sql(db, "SET LOCAL session_replication_role = replica")
    sql(db, "UPDATE test_attempts SET deadline_at = now() - interval '1 minute' WHERE id = :i", i=attempt_id)
    sql(db, "SET LOCAL session_replication_role = origin")


# ---------- Akkauntlar va sinfga qo'shilish ----------

def test_one_parent_account_links_two_children(db, world):
    w = world
    db.add_all([StudentAccount(student_id=w["ali"].id, user_id=w["parent_user"].id),
                StudentAccount(student_id=w["vali"].id, user_id=w["parent_user"].id)])
    db.flush()
    n = sql(db, "SELECT count(*) FROM student_accounts WHERE user_id = :u", u=w["parent_user"].id).scalar()
    assert n == 2


def test_only_one_pending_enrollment_request(db, world):
    w = world
    db.add(EnrollmentRequest(class_id=w["cls"].id, student_id=w["ali"].id, user_id=w["parent_user"].id))
    db.flush()
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(EnrollmentRequest(class_id=w["cls"].id, student_id=w["ali"].id,
                                     user_id=w["parent_user"].id))
            db.flush()


def test_rejected_request_allows_a_new_one(db, world):
    w = world
    r = EnrollmentRequest(class_id=w["cls"].id, student_id=w["ali"].id, user_id=w["parent_user"].id)
    db.add(r)
    db.flush()
    r.status = EnrollmentStatus.REJECTED
    r.decided_at = now()
    db.flush()
    db.add(EnrollmentRequest(class_id=w["cls"].id, student_id=w["ali"].id, user_id=w["parent_user"].id))
    db.flush()


def test_class_name_unique_per_year_but_reusable_next_year(db, world):
    w = world
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(SchoolClass(school_id=w["school"].id, name="7-A", grade=7, academic_year="2026-2027"))
            db.flush()
    db.add(SchoolClass(school_id=w["school"].id, name="7-A", grade=7, academic_year="2027-2028"))
    db.flush()


def test_guessable_join_code_format_is_rejected(db, world):
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            db.add(SchoolClass(school_id=world["school"].id, name="7-B", grade=7,
                               academic_year="2026-2027", join_code="EDU-7A-26"))
            db.flush()


def test_join_code_generator():
    codes = {generate_join_code() for _ in range(2000)}
    assert len(codes) == 2000
    assert all(len(c) == 6 and set(c) <= set(ALPHABET) for c in codes)
    assert normalize_join_code(" k7q-2xm ") == "K7Q2XM"


# ---------- Test yaratish va e'lon qilish ----------

def test_publish_requires_correct_answer_on_every_question(db, world):
    w = world
    sql(db, "UPDATE questions SET correct_option = NULL WHERE id = :q", q=w["q2"].id)
    with rejected(db, "eduplus:correct_option_missing"):
        publish(db, w["test"])


def test_publish_requires_questions(db, world):
    w = world
    empty = Test(school_id=w["school"].id, class_id=w["cls"].id, author_member_id=w["teacher"].id,
                 title="Bo'sh", duration_minutes=10)
    db.add(empty)
    db.flush()
    with rejected(db, "eduplus:test_has_no_questions"):
        publish(db, empty)


def test_questions_locked_after_publish(db, world):
    w = world
    publish(db, w["test"])
    with rejected(db, "eduplus:test_locked"):
        sql(db, "UPDATE questions SET correct_option = 'A' WHERE id = :q", q=w["q1"].id)
    with rejected(db, "eduplus:test_locked"):
        sql(db, "DELETE FROM questions WHERE id = :q", q=w["q1"].id)
    with rejected(db, "eduplus:test_locked"):
        db.add(Question(test_id=w["test"].id, position=3, text="?", option_a="1", option_b="2",
                        option_c="3", option_d="4", correct_option="A"))


def test_published_test_cannot_return_to_draft(db, world):
    w = world
    publish(db, w["test"])
    with rejected(db, "eduplus:test_cannot_return_to_draft"):
        sql(db, "UPDATE tests SET status = 'draft' WHERE id = :t", t=w["test"].id)


def test_duration_locked_after_publish_but_deadline_can_be_extended(db, world):
    w = world
    publish(db, w["test"])
    with rejected(db, "eduplus:test_settings_locked"):
        sql(db, "UPDATE tests SET duration_minutes = 60 WHERE id = :t", t=w["test"].id)
    sql(db, "UPDATE tests SET ends_at = ends_at + interval '1 day' WHERE id = :t", t=w["test"].id)


def test_draft_questions_can_be_reordered(db, world):
    w = world
    # Pozitsiyalarni almashtirish: UNIQUE tranzaksiya oxirida tekshiriladi (DEFERRABLE)
    sql(db, "UPDATE questions SET position = 3 - position WHERE test_id = :t", t=w["test"].id)


# ---------- Test topshirish ----------

def test_attempt_rejected_when_test_not_published(db, world):
    with rejected(db, "eduplus:test_not_open"):
        start_attempt(db, world)


def test_attempt_rejected_for_student_outside_class(db, world):
    w = world
    publish(db, w["test"])
    with rejected(db, "eduplus:student_not_in_class"):
        start_attempt(db, w, student=w["outsider"])


def test_server_computes_deadline_ignoring_client_value(db, world):
    w = world
    publish(db, w["test"])
    a = start_attempt(db, w)
    assert a.deadline_at - a.started_at == timedelta(minutes=20)


def test_deadline_capped_by_test_end(db, world):
    w = world
    publish(db, w["test"], ends_in_minutes=5)
    a = start_attempt(db, w)
    assert a.deadline_at == w["test"].ends_at


def test_attempt_limit_and_single_open_attempt(db, world):
    w = world
    publish(db, w["test"])
    start_attempt(db, w)
    with pytest.raises(IntegrityError):
        with db.begin_nested():
            start_attempt(db, w, attempt_no=1)
    with rejected(db, "eduplus:no_attempts_left"):
        start_attempt(db, w, attempt_no=2)


def test_answer_upsert_keeps_one_row(db, world):
    w = world
    publish(db, w["test"])
    a = start_attempt(db, w)
    answer(db, a.id, w["q1"].id, "A")
    answer(db, a.id, w["q1"].id, "C")  # o'quvchi fikrini o'zgartirdi
    rows = sql(db, "SELECT selected_option FROM student_answers WHERE attempt_id = :a", a=a.id).all()
    assert rows == [("C",)]


def test_answer_to_question_from_other_test_rejected(db, world):
    w = world
    other = Test(school_id=w["school"].id, class_id=w["cls"].id, author_member_id=w["teacher"].id,
                 title="Boshqa test", duration_minutes=10)
    db.add(other)
    db.flush()
    foreign_q = Question(test_id=other.id, position=1, text="?", option_a="1", option_b="2",
                         option_c="3", option_d="4", correct_option="A")
    db.add(foreign_q)
    db.flush()
    publish(db, w["test"])
    a = start_attempt(db, w)
    with rejected(db, "eduplus:question_not_in_test"):
        answer(db, a.id, foreign_q.id, "A")


def test_late_answer_rejected(db, world):
    w = world
    publish(db, w["test"])
    a = start_attempt(db, w)
    push_deadline_into_past(db, a.id)
    with rejected(db, "eduplus:attempt_time_over"):
        answer(db, a.id, w["q1"].id, "C")


# ---------- Baholash ----------

def test_finish_scores_attempt(db, world):
    w = world
    publish(db, w["test"])
    a = start_attempt(db, w)
    answer(db, a.id, w["q1"].id, "C")   # to'g'ri, 5 ball
    sql(db, "SELECT eduplus_finish_attempt(:a, 'submitted')", a=a.id)
    db.refresh(a)
    assert a.status == AttemptStatus.SUBMITTED
    assert (a.score, a.max_score) == (Decimal("5.00"), Decimal("15.00"))
    assert (a.correct_count, a.wrong_count, a.unanswered_count) == (1, 0, 1)


def test_finished_attempt_is_frozen(db, world):
    w = world
    publish(db, w["test"])
    a = start_attempt(db, w)
    answer(db, a.id, w["q1"].id, "A")
    sql(db, "SELECT eduplus_finish_attempt(:a, 'submitted')", a=a.id)
    with rejected(db, "eduplus:attempt_closed"):
        answer(db, a.id, w["q1"].id, "C")
    with rejected(db, "eduplus:attempt_cannot_reopen"):
        sql(db, "UPDATE test_attempts SET status = 'in_progress', finished_at = NULL WHERE id = :a", a=a.id)
    # Ikkinchi marta yopish — xavfsiz, natija o'zgarmaydi
    sql(db, "SELECT eduplus_finish_attempt(:a, 'expired')", a=a.id)
    db.refresh(a)
    assert a.status == AttemptStatus.SUBMITTED and a.wrong_count == 1


def test_background_job_expires_overdue_attempts(db, world):
    w = world
    publish(db, w["test"])
    late = start_attempt(db, w)
    on_time = start_attempt(db, w, student=w["vali"])
    answer(db, late.id, w["q2"].id, "D")
    push_deadline_into_past(db, late.id)

    closed = sql(db, "SELECT eduplus_expire_overdue_attempts()").scalar()
    assert closed == 1
    db.refresh(late)
    db.refresh(on_time)
    assert late.status == AttemptStatus.EXPIRED and late.score == Decimal("10.00")
    assert on_time.status == AttemptStatus.IN_PROGRESS


def test_late_submit_marked_expired(db, world):
    w = world
    publish(db, w["test"])
    a = start_attempt(db, w)
    push_deadline_into_past(db, a.id)
    sql(db, "SELECT eduplus_finish_attempt(:a, 'submitted')", a=a.id)
    db.refresh(a)
    assert a.status == AttemptStatus.EXPIRED


def test_draft_status_enum_roundtrip(db, world):
    assert world["test"].status == TestStatus.DRAFT
