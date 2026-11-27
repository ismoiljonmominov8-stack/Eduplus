"""aiogram qatlami: Telegram update → logic → Telegram xabarlari. Mantiq bu yerda emas, logic.py da."""
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, TelegramObject,
)
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.bot import logic
from app.bot.logic import Outgoing, Result, Screen
from app.services.users import upsert_telegram_user

log = logging.getLogger("eduplus.bot")


class DbUserMiddleware(BaseMiddleware):
    """Har bir update uchun: bazaga sessiya ochadi va Telegram foydalanuvchisini yaratadi/yangilaydi.

    Botga kelgan update'ni Telegram o'zi yuboradi (bot tokeni orqali), shuning uchun
    `from_user` ga ishonish mumkin — Mini App'dagi kabi alohida imzo tekshiruvi kerak emas.
    """

    def __init__(self, sessionmaker: async_sessionmaker):
        self.sessionmaker = sessionmaker

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg = data.get("event_from_user")
        if tg is None or tg.is_bot:
            return None
        async with self.sessionmaker() as session:
            data["session"] = session
            data["user"] = await upsert_telegram_user(
                session, telegram_id=tg.id, first_name=tg.first_name, last_name=tg.last_name,
                username=tg.username, language_code=tg.language_code,
            )
            return await handler(event, data)


def keyboard(screen: Screen) -> InlineKeyboardMarkup | None:
    if not screen.buttons:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=b.text, callback_data=b.data) for b in row] for row in screen.buttons
    ])


async def deliver(bot: Bot, items: list[Outgoing]) -> int:
    """Boshqa foydalanuvchilarga xabar. Nechtasi yetib borganini qaytaradi.

    Telegram bot foydalanuvchiga u botni /start qilmaguncha yoza olmaydi (403) —
    bu xato emas, kutilgan holat: so'rov bazada saqlangan, o'qituvchi botni ochganda ko'radi.
    """
    delivered = 0
    for item in items:
        try:
            await bot.send_message(item.chat_id, item.screen.text, reply_markup=keyboard(item.screen))
            delivered += 1
        except TelegramForbiddenError:
            log.info("Xabar yetmadi: %s botni ishga tushirmagan yoki bloklagan", item.chat_id)
        except TelegramBadRequest as exc:
            log.warning("Xabar yetmadi: %s — %s", item.chat_id, exc.message)
    return delivered


async def send_result(bot: Bot, chat_id: int, result: Result) -> None:
    for screen in result.extra:
        await bot.send_message(chat_id, screen.text, reply_markup=keyboard(screen))
    if result.notify or result.if_undelivered:
        delivered = await deliver(bot, result.notify)
        if delivered == 0 and result.if_undelivered:
            await bot.send_message(chat_id, result.if_undelivered.text,
                                   reply_markup=keyboard(result.if_undelivered))


async def answer(message: Message, bot: Bot, result: Result) -> None:
    await message.answer(result.reply.text, reply_markup=keyboard(result.reply))
    await send_result(bot, message.chat.id, result)


async def answer_callback(call: CallbackQuery, bot: Bot, result: Result, *, edit: bool) -> None:
    """Tugma bosilganda: xabarni tahrirlaymiz (tugmalar qayta bosilmasin) yoki yangisini yuboramiz."""
    await call.answer()
    reply = result.reply
    if edit and call.message is not None:
        try:
            await call.message.edit_text(reply.text, reply_markup=keyboard(reply))
        except TelegramBadRequest:
            await bot.send_message(call.from_user.id, reply.text, reply_markup=keyboard(reply))
    else:
        await bot.send_message(call.from_user.id, reply.text, reply_markup=keyboard(reply))
    await send_result(bot, call.from_user.id, result)


def _int(part: str) -> int | None:
    return int(part) if part.isdigit() else None


def build_router(sessionmaker: async_sessionmaker) -> Router:
    router = Router(name="eduplus")
    middleware = DbUserMiddleware(sessionmaker)
    router.message.outer_middleware(middleware)
    router.callback_query.outer_middleware(middleware)

    @router.message(CommandStart())
    async def on_start(message: Message, command: CommandObject, bot: Bot, session, user):
        await answer(message, bot, await logic.start(session, user, command.args))

    @router.message(F.text & ~F.text.startswith("/"))
    async def on_text(message: Message, bot: Bot, session, user):
        # Botda boshqa matnli buyruq yo'q: har qanday matn sinf kodi sifatida tekshiriladi
        await answer(message, bot, await logic.handle_code(session, user, message.text))

    @router.callback_query(F.data == "home")
    async def on_home(call: CallbackQuery, bot: Bot, session, user):
        await answer_callback(call, bot, Result(reply=await logic.home_screen(session, user)), edit=True)

    @router.callback_query(F.data == "join")
    async def on_join(call: CallbackQuery, bot: Bot, session, user):
        await answer_callback(call, bot, logic.ask_code(), edit=True)

    @router.callback_query(F.data.startswith("pick:"))
    async def on_pick(call: CallbackQuery, bot: Bot, session, user):
        _, code, sid = (call.data.split(":") + ["", ""])[:3]
        student_id = _int(sid)
        if student_id is None:
            return await call.answer()
        await answer_callback(call, bot, await logic.handle_pick(session, user, code, student_id), edit=True)

    @router.callback_query(F.data == "pend")
    async def on_pending(call: CallbackQuery, bot: Bot, session, user):
        await answer_callback(call, bot, await logic.pending_list(session, user), edit=False)

    @router.callback_query(F.data.startswith("ok:") | F.data.startswith("no:"))
    async def on_decide(call: CallbackQuery, bot: Bot, session, user):
        rid = _int(call.data[3:])
        if rid is None:
            return await call.answer()
        result = await logic.decide(session, user, rid, approve=call.data.startswith("ok:"))
        await answer_callback(call, bot, result, edit=True)

    @router.callback_query(F.data.startswith("kid:"))
    async def on_kid(call: CallbackQuery, bot: Bot, session, user):
        sid = _int(call.data[4:])
        if sid is None:
            return await call.answer()
        await answer_callback(call, bot, await logic.kid_card(session, user, sid), edit=True)

    @router.callback_query()
    async def on_unknown(call: CallbackQuery):
        await call.answer()

    return router
