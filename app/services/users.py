"""Telegram akkauntini bazada yaratish yoki yangilash (Mini App va bot uchun umumiy)."""
from datetime import datetime, timezone

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db.models import User


async def upsert_telegram_user(
    session: AsyncSession,
    *,
    telegram_id: int,
    first_name: str | None,
    last_name: str | None,
    username: str | None,
    language_code: str | None,
) -> User:
    """Ma'lumot har kirishda Telegram'dagi oxirgi holatga yangilanadi.

    Chaqiruvchi ma'lumotni ishonchli manbadan olgan bo'lishi shart:
    Mini App'da — tekshirilgan initData, botda — Telegram yuborgan update.
    """
    values = dict(
        telegram_id=telegram_id,
        first_name=first_name,
        last_name=last_name,
        username=username,
        language_code=language_code,
        is_superadmin=telegram_id in settings.superadmin_ids,
        last_seen_at=datetime.now(timezone.utc),
    )
    stmt = (
        insert(User)
        .values(**values)
        .on_conflict_do_update(index_elements=[User.telegram_id], set_=values)
        .returning(User.id)
    )
    user_id = (await session.execute(stmt)).scalar_one()
    await session.commit()
    return await session.get(User, user_id, populate_existing=True)
