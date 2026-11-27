"""Bot testlari: haqiqiy aiogram dispatcher + haqiqiy PostgreSQL, Telegram o'rniga soxta sessiya.

Qabul mezonlari:
  1. O'quvchi /start orqali kiradi              → test_new_user_start_shows_join, test_deep_link_*
  2. Noto'g'ri sinf kodi rad etiladi             → test_wrong_code_rejected_and_rate_limited
  3. Bir akkauntga bir nechta profil ulanadi     → test_parent_links_two_children
  4. Takroriy so'rov yaratilmaydi                → test_duplicate_pick_does_not_create_second_request
  5. Boshqa maktab o'qituvchisi tasdiqlay olmaydi → test_teacher_from_other_school_cannot_approve
  6. Tasdiqlangan o'quvchi ro'yxatda ko'rinadi   → test_parent_links_two_children (roster tekshiruvi)
  7. O'qituvchi botni ochmagan holat            → test_teacher_who_never_started_bot
"""
import itertools
from datetime import datetime, timezone

import pytest
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramForbiddenError
from aiogram.methods import AnswerCallbackQuery, EditMessageText, SendMessage, TelegramMethod
from aiogram.types import Chat, Message
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.bot import texts as T
from app.bot.handlers import build_router
from app.config import settings
from app.db.enums import EnrollmentStatus, MemberRole, MemberStatus
from app.db.models import (
    ClassStudent, EnrollmentRequest, School, SchoolClass, SchoolMember, Student, StudentAccount,
    TeacherClass, User,
)
from app.services.rate_limit import join_code_failures
from tests.conftest import SYNC_URL, TEST_BOT_TOKEN, _truncate

TEACHER, OTHER_SCHOOL_TEACHER, PARENT, KID, STRANGER = 200, 250, 300, 310, 400
CODE = "K7Q2XM"


class FakeTelegram(BaseSession):
    """Telegram serveri o'rnida: yuborilgan xabarlarni yozadi, `blocked` foydalanuvchilarga 403 qaytaradi."""

    def __init__(self):
        super().__init__()
        self.sent: list[tuple[int, str, list[list[str]]]] = []   # (chat_id, text, tugma callback'lari)
        self.edited: list[tuple[int, str, list[list[str]]]] = []
        self.blocked: set[int] = set()
        self._ids = itertools.count(1000)

    @staticmethod
    def _buttons(markup) -> list[list[str]]:
        if markup is None:
            return []
        return [[b.callback_data for b in row] for row in markup.inline_keyboard]

    async def make_request(self, bot, method: TelegramMethod, timeout=None):
        if isinstance(method, SendMessage):
            if method.chat_id in self.blocked:
                raise TelegramForbiddenError(method=method,
                                             message="Forbidden: bot can't initiate conversation with a user")
            self.sent.append((method.chat_id, method.text, self._buttons(method.reply_markup)))
            return Message(message_id=next(self._ids), date=datetime.now(timezone.utc),
                           chat=Chat(id=method.chat_id, type="private"), text=method.text)
        if isinstance(method, EditMessageText):
            self.edited.append((method.chat_id, method.text, self._buttons(method.reply_markup)))
            return Message(message_id=method.message_id, date=datetime.now(timezone.utc),
                           chat=Chat(id=method.chat_id, type="private"), text=method.text)
        if isinstance(method, AnswerCallbackQuery):
            return True
        return True

    async def close(self):
        pass

    async def stream_content(self, *args, **kwargs):  # pragma: no cover
        raise NotImplementedError

    def to(self, chat_id: int) -> list[tuple[str, list[list[str]]]]:
        return [(t, b) for c, t, b in self.sent if c == chat_id]

    def last_to(self, chat_id: int) -> tuple[str, list[list[str]]]:
        msgs = self.to(chat_id)
        assert msgs, f"{chat_id} ga xabar yuborilmagan"
        return msgs[-1]


class Harness:
    def __init__(self, maker):
        self.maker = maker
        self.tg = FakeTelegram()
        self.bot = Bot(TEST_BOT_TOKEN, session=self.tg,
                       default=DefaultBotProperties(parse_mode=ParseMode.HTML))
        self.dp = Dispatcher()
        self.dp.include_router(build_router(maker))
        self._update = itertools.count(1)
        self._msg = itertools.count(1)

    @staticmethod
    def _user(uid: int, first_name: str, username: str | None):
        u = {"id": uid, "is_bot": False, "first_name": first_name}
        if username:
            u["username"] = username
        return u

    async def text(self, uid: int, text: str, first_name: str = "Test", username: str | None = None):
        await self.dp.feed_raw_update(self.bot, {
            "update_id": next(self._update),
            "message": {
                "message_id": next(self._msg), "date": int(datetime.now().timestamp()),
                "chat": {"id": uid, "type": "private"},
                "from": self._user(uid, first_name, username), "text": text,
                **({"entities": [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]}
                   if text.startswith("/") else {}),
            },
        })

    async def press(self, uid: int, data: str, first_name: str = "Test", username: str | None = None):
        await self.dp.feed_raw_update(self.bot, {
            "update_id": next(self._update),
            "callback_query": {
                "id": str(next(self._update)), "chat_instance": "ci", "data": data,
                "from": self._user(uid, first_name, username),
                "message": {"message_id": next(self._msg), "date": int(datetime.now().timestamp()),
                            "chat": {"id": uid, "type": "private"}, "text": "...",
                            "from": {"id": 123456, "is_bot": True, "first_name": "EduPlus"}},
            },
        })

    async def scalar(self, query):
        async with self.maker() as s:
            return await s.scalar(query)


@pytest.fixture()
async def h(engine):
    _truncate(engine)
    settings.bot_token = TEST_BOT_TOKEN
    settings.superadmin_telegram_ids = ""
    join_code_failures.reset()
    aengine = create_async_engine(SYNC_URL.replace("+psycopg", "+asyncpg"), poolclass=NullPool)
    maker = async_sessionmaker(aengine, expire_on_commit=False)

    async with maker() as s:
        school = School(name="12-maktab")
        other_school = School(name="5-maktab")
        s.add_all([school, other_school])
        await s.flush()
        teacher_user = User(telegram_id=TEACHER, first_name="Dilnoza")
        other_user = User(telegram_id=OTHER_SCHOOL_TEACHER, first_name="Begona")
        s.add_all([teacher_user, other_user])
        await s.flush()
        teacher = SchoolMember(school_id=school.id, user_id=teacher_user.id, role=MemberRole.TEACHER,
                               status=MemberStatus.ACTIVE, full_name="Dilnoza Karimova")
        other = SchoolMember(school_id=other_school.id, user_id=other_user.id, role=MemberRole.TEACHER,
                             status=MemberStatus.ACTIVE, full_name="Begona O'qituvchi")
        cls = SchoolClass(school_id=school.id, name="7-A", grade=7, academic_year="2026-2027", join_code=CODE)
        s.add_all([teacher, other, cls])
        await s.flush()
        s.add(TeacherClass(class_id=cls.id, member_id=teacher.id))
        students = {}
        for name in ["Ali Valiyev", "Vali Valiyev", "Zarina Tosheva"]:
            st = Student(school_id=school.id, full_name=name)
            s.add(st)
            await s.flush()
            s.add(ClassStudent(class_id=cls.id, student_id=st.id))
            students[name] = st.id
        await s.commit()

    harness = Harness(maker)
    harness.students = students
    harness.class_id = cls.id
    yield harness
    await harness.bot.session.close()
    await aengine.dispose()
    _truncate(engine)


def flat(buttons: list[list[str]]) -> list[str]:
    return [b for row in buttons for b in row]


async def pick(h, uid: int, name: str, **who):
    await h.press(uid, f"pick:{CODE}:{h.students[name]}", **who)


def last_request_id(h) -> int:
    text, buttons = h.tg.last_to(TEACHER)
    return int(next(b for b in flat(buttons) if b.startswith("ok:"))[3:])


# ---------- 1. /start ----------

async def test_new_user_start_shows_join(h):
    await h.text(STRANGER, "/start")
    text, buttons = h.tg.last_to(STRANGER)
    assert "xush kelibsiz" in text and flat(buttons) == ["join"]
    assert await h.scalar(select(func.count()).select_from(User).where(User.telegram_id == STRANGER)) == 1


async def test_deep_link_opens_roster_with_masked_names(h):
    await h.text(PARENT, f"/start {CODE}")
    text, buttons = h.tg.last_to(PARENT)
    assert "7-A" in text and "12-maktab" in text
    assert f"pick:{CODE}:{h.students['Ali Valiyev']}" in flat(buttons)
    # To'liq familiya ro'yxatda ko'rinmaydi
    assert "Valiyev" not in text


async def test_join_button_then_code_as_text(h):
    await h.press(PARENT, "join")
    assert h.tg.edited[-1][1] == T.ASK_CODE
    await h.text(PARENT, " k7q-2xm ")   # kichik harf, bo'shliq, chiziqcha
    assert any(b.startswith("pick:") for b in flat(h.tg.last_to(PARENT)[1]))


# ---------- 2. Noto'g'ri kod ----------

async def test_wrong_code_rejected_and_rate_limited(h):
    for _ in range(10):
        await h.text(STRANGER, "ZZZZZZ")
        assert "noto'g'ri" in h.tg.last_to(STRANGER)[0]
    await h.text(STRANGER, CODE)   # to'g'ri kod ham endi vaqtincha bloklangan
    assert "Juda ko'p" in h.tg.last_to(STRANGER)[0]


# ---------- 3, 4, 6. So'rov, tasdiqlash, bir nechta profil ----------

async def test_parent_links_two_children(h):
    await h.text(PARENT, f"/start {CODE}")
    await pick(h, PARENT, "Ali Valiyev", first_name="Ota", username="valiyev_ota")

    # Ota-onaga: ism yashirilgan; o'qituvchiga: to'liq ism, kim so'ragani va tugmalar
    assert "Ali V." in h.tg.edited[-1][1] and "Valiyev" not in h.tg.edited[-1][1]
    teacher_text, teacher_buttons = h.tg.last_to(TEACHER)
    assert "Ali Valiyev" in teacher_text and "@valiyev_ota" in teacher_text and "7-A" in teacher_text
    rid_ali = last_request_id(h)

    await pick(h, PARENT, "Vali Valiyev", first_name="Ota", username="valiyev_ota")
    rid_vali = last_request_id(h)

    await h.press(TEACHER, f"ok:{rid_ali}")
    assert "Tasdiqlandi" in h.tg.edited[-1][1]
    assert "Ali Valiyev" in h.tg.last_to(PARENT)[0]   # tasdiqdan keyin to'liq ism
    await h.press(TEACHER, f"ok:{rid_vali}")

    await h.text(PARENT, "/start")
    text, buttons = h.tg.last_to(PARENT)
    assert "Ali Valiyev — 7-A" in text and "Vali Valiyev — 7-A" in text
    assert f"kid:{h.students['Ali Valiyev']}" in flat(buttons)

    linked = await h.scalar(select(func.count()).select_from(StudentAccount)
                            .join(User, User.id == StudentAccount.user_id).where(User.telegram_id == PARENT))
    assert linked == 2

    # Ulangan profillar ro'yxatda qayta tanlash uchun chiqmaydi
    await h.text(PARENT, CODE)
    remaining = [b for b in flat(h.tg.last_to(PARENT)[1]) if b.startswith("pick:")]
    assert remaining == [f"pick:{CODE}:{h.students['Zarina Tosheva']}"]


async def test_duplicate_pick_does_not_create_second_request(h):
    await pick(h, PARENT, "Ali Valiyev")
    await pick(h, PARENT, "Ali Valiyev")
    assert "allaqachon yuborilgan" in h.tg.edited[-1][1]
    n = await h.scalar(select(func.count()).select_from(EnrollmentRequest))
    assert n == 1
    assert len(h.tg.to(TEACHER)) == 1   # o'qituvchi ikki marta bezovta qilinmaydi


async def test_double_approve_is_harmless(h):
    await pick(h, PARENT, "Ali Valiyev")
    rid = last_request_id(h)
    await h.press(TEACHER, f"ok:{rid}")
    await h.press(TEACHER, f"no:{rid}")
    assert "allaqachon ko'rib chiqilgan" in h.tg.edited[-1][1]
    status = await h.scalar(select(EnrollmentRequest.status).where(EnrollmentRequest.id == rid))
    assert status == EnrollmentStatus.APPROVED


async def test_reject_notifies_requester_without_full_name(h):
    await pick(h, STRANGER, "Zarina Tosheva")
    await h.press(TEACHER, f"no:{last_request_id(h)}")
    text = h.tg.last_to(STRANGER)[0]
    assert "rad etildi" in text and "Zarina T." in text and "Tosheva" not in text


# ---------- 5. Boshqa maktab o'qituvchisi ----------

async def test_teacher_from_other_school_cannot_approve(h):
    await pick(h, PARENT, "Ali Valiyev")
    rid = last_request_id(h)
    await h.press(OTHER_SCHOOL_TEACHER, f"ok:{rid}")   # callback'ni qo'lda yasab yuborgan
    assert h.tg.edited[-1][1] == T.NO_PERMISSION
    status = await h.scalar(select(EnrollmentRequest.status).where(EnrollmentRequest.id == rid))
    assert status == EnrollmentStatus.PENDING
    assert await h.scalar(select(func.count()).select_from(StudentAccount)) == 0


async def test_parent_cannot_approve_own_request(h):
    await pick(h, PARENT, "Ali Valiyev")
    await h.press(PARENT, f"ok:{last_request_id(h)}")
    assert h.tg.edited[-1][1] == T.NO_PERMISSION


# ---------- 7. O'qituvchi botni ochmagan ----------

async def test_teacher_who_never_started_bot(h):
    h.tg.blocked.add(TEACHER)
    await pick(h, PARENT, "Ali Valiyev")

    # So'rov saqlangan, ota-onaga holat tushuntirilgan
    assert h.tg.last_to(PARENT)[0] == T.REQUEST_NOT_DELIVERED
    assert await h.scalar(select(func.count()).select_from(EnrollmentRequest)) == 1

    # O'qituvchi keyinroq botni ochadi va so'rovni ko'radi
    h.tg.blocked.clear()
    await h.text(TEACHER, "/start")
    text, buttons = h.tg.last_to(TEACHER)
    assert "Kutilayotgan so'rovlar: <b>1</b>" in text and "pend" in flat(buttons)

    await h.press(TEACHER, "pend")
    text, buttons = h.tg.last_to(TEACHER)
    assert "Ali Valiyev" in text
    rid = int(next(b for b in flat(buttons) if b.startswith("ok:"))[3:])
    await h.press(TEACHER, f"ok:{rid}")
    assert "Tasdiqlandi" in h.tg.edited[-1][1]


async def test_requester_who_blocked_bot_does_not_break_approval(h):
    await pick(h, PARENT, "Ali Valiyev")
    rid = last_request_id(h)
    h.tg.blocked.add(PARENT)
    await h.press(TEACHER, f"ok:{rid}")
    assert "Tasdiqlandi" in h.tg.edited[-1][1]


# ---------- Xavfsizlik ----------

async def test_user_supplied_text_is_html_escaped(h):
    await pick(h, PARENT, "Ali Valiyev", first_name="<b>Hack</b>")
    teacher_text = h.tg.last_to(TEACHER)[0]
    assert "&lt;b&gt;Hack&lt;/b&gt;" in teacher_text and "<b>Hack</b>" not in teacher_text


async def test_profile_card_only_for_linked_account(h):
    await h.press(STRANGER, f"kid:{h.students['Ali Valiyev']}")
    assert h.tg.edited[-1][1] == T.PROFILE_NOT_LINKED


async def test_garbage_callback_data_is_ignored(h):
    for data in ("ok:abc", "pick:XX", "kid:", "unknown"):
        await h.press(STRANGER, data)
    assert h.tg.sent == [] and h.tg.edited == []
