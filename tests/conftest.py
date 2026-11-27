"""Testlar haqiqiy PostgreSQL bazasida ishlaydi (triggerlar SQLite'da ishlamaydi).

TEST_DATABASE_URL — bo'sh test bazasi, masalan:
    postgresql+psycopg://postgres:postgres@localhost:5432/eduplus_test
Har bir test o'z tranzaksiyasida ishlaydi va oxirida bekor qilinadi.
"""
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.db.enums import MemberRole, MemberStatus, TestStatus
from app.db.models import (
    ClassStudent, Question, School, SchoolClass, SchoolMember, Student, Test, User,
)

ROOT = Path(__file__).resolve().parent.parent
SYNC_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost:5432/eduplus_test"
)


@pytest.fixture(scope="session")
def engine():
    # Migratsiyani asinxron drayver bilan, ilovadagidek qo'llaymiz
    async_url = SYNC_URL.replace("+psycopg", "+asyncpg")
    env = {**os.environ, "DATABASE_URL": async_url}
    for args in (["downgrade", "base"], ["upgrade", "head"]):
        subprocess.run([sys.executable, "-m", "alembic", *args], cwd=ROOT, env=env, check=True,
                       capture_output=True)
    eng = create_engine(SYNC_URL)
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    conn = engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    trans.rollback()
    conn.close()


def now() -> datetime:
    return datetime.now(timezone.utc)


@pytest.fixture()
def world(db):
    """Bitta maktab, 7-A sinf, o'qituvchi, 2 o'quvchi va bitta qoralama test (2 savol)."""
    school = School(name="12-maktab")
    db.add(school)
    db.flush()

    teacher_user = User(telegram_id=1001, first_name="Dilnoza")
    parent_user = User(telegram_id=2001, first_name="Ota-ona")
    db.add_all([teacher_user, parent_user])
    db.flush()

    teacher = SchoolMember(school_id=school.id, user_id=teacher_user.id, role=MemberRole.TEACHER,
                           status=MemberStatus.ACTIVE, full_name="Dilnoza Karimova")
    cls = SchoolClass(school_id=school.id, name="7-A", grade=7, academic_year="2026-2027",
                      join_code="K7Q2XM")
    db.add_all([teacher, cls])
    db.flush()

    ali = Student(school_id=school.id, full_name="Ali Valiyev")
    vali = Student(school_id=school.id, full_name="Vali Valiyev")
    outsider = Student(school_id=school.id, full_name="Boshqa sinf o'quvchisi")
    db.add_all([ali, vali, outsider])
    db.flush()
    db.add_all([ClassStudent(class_id=cls.id, student_id=ali.id),
                ClassStudent(class_id=cls.id, student_id=vali.id)])

    test = Test(school_id=school.id, class_id=cls.id, author_member_id=teacher.id,
                title="Matematika — 1-test", duration_minutes=20, max_attempts=1)
    db.add(test)
    db.flush()
    q1 = Question(test_id=test.id, position=1, text="25 × 4 = ?", option_a="50", option_b="75",
                  option_c="100", option_d="125", correct_option="C", points=5)
    q2 = Question(test_id=test.id, position=2, text="Fransiya poytaxti?", option_a="Nyu-York",
                  option_b="Pekin", option_c="Tokio", option_d="Parij", correct_option="D", points=10)
    db.add_all([q1, q2])
    db.flush()

    return dict(school=school, cls=cls, teacher=teacher, teacher_user=teacher_user,
                parent_user=parent_user, ali=ali, vali=vali, outsider=outsider,
                test=test, q1=q1, q2=q2)


def publish(db, test: Test, *, ends_in_minutes: int = 60) -> None:
    test.starts_at = now() - timedelta(minutes=1)
    test.ends_at = now() + timedelta(minutes=ends_in_minutes)
    test.published_at = now()
    test.status = TestStatus.PUBLISHED
    db.flush()


def sql(db, query: str, **params):
    return db.execute(text(query), params)


# ---------- API testlari uchun ----------

TEST_BOT_TOKEN = "123456:TEST-TOKEN-faqat-testlar-uchun"
SUPERADMIN_TG = 9000


def _truncate(engine) -> None:
    from app.db.base import Base

    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


def tma(telegram_id: int, first_name: str = "Test", username: str | None = None,
        auth_date: int | None = None, token: str = TEST_BOT_TOKEN) -> dict[str, str]:
    """To'g'ri imzolangan Mini App sarlavhasi."""
    import json
    import time

    from app.auth.telegram_init_data import sign_init_data

    user = {"id": telegram_id, "first_name": first_name, "language_code": "uz"}
    if username:
        user["username"] = username
    fields = {
        "query_id": "AAH-test",
        "user": json.dumps(user, separators=(",", ":")),
        "auth_date": str(auth_date if auth_date is not None else int(time.time())),
    }
    return {"Authorization": "tma " + sign_init_data(fields, token)}


@pytest.fixture()
async def api(engine):
    from httpx import ASGITransport, AsyncClient
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from app.config import settings
    from app.db.session import get_session
    from app.main import create_app
    from app.services.rate_limit import join_lookup_limiter

    _truncate(engine)
    settings.bot_token = TEST_BOT_TOKEN
    settings.superadmin_telegram_ids = str(SUPERADMIN_TG)
    join_lookup_limiter.reset()

    aengine = create_async_engine(SYNC_URL.replace("+psycopg", "+asyncpg"), poolclass=NullPool)
    maker = async_sessionmaker(aengine, expire_on_commit=False)

    async def _session():
        async with maker() as s:
            yield s

    app = create_app()
    app.dependency_overrides[get_session] = _session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    await aengine.dispose()
    _truncate(engine)
