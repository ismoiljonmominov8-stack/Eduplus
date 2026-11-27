"""Telegram Mini App `initData` imzosini tekshirish.

Telegram hujjati: https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app

Qoida: mijoz (Mini App) yuborgan foydalanuvchi ma'lumotiga faqat shu tekshiruvdan keyin ishoniladi.
Imzo bot tokeni bilan hisoblanadi — tokenni bilmagan odam soxta initData yasay olmaydi.
"""
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl


class InitDataError(Exception):
    """initData yaroqsiz. `reason` — log uchun, foydalanuvchiga ko'rsatilmaydi."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class TelegramUser:
    id: int
    first_name: str | None
    last_name: str | None
    username: str | None
    language_code: str | None


@dataclass(frozen=True)
class InitData:
    user: TelegramUser
    auth_date: int
    query_id: str | None
    start_param: str | None


def _secret_key(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()


def sign_init_data(fields: dict[str, str], bot_token: str) -> str:
    """Testlar uchun: maydonlardan to'g'ri imzolangan initData satrini yasaydi."""
    from urllib.parse import urlencode

    check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    digest = hmac.new(_secret_key(bot_token), check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode({**fields, "hash": digest})


def validate_init_data(
    raw: str,
    bot_token: str,
    *,
    max_age_seconds: int,
    now: float | None = None,
) -> InitData:
    if not bot_token:
        raise InitDataError("bot_token sozlanmagan")
    if not raw or len(raw) > 4096:
        raise InitDataError("bo'sh yoki juda uzun")

    try:
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True)
    except ValueError as exc:
        raise InitDataError("satr formati noto'g'ri") from exc

    fields: dict[str, str] = {}
    for key, value in pairs:
        if key in fields:
            raise InitDataError(f"takroriy maydon: {key}")
        fields[key] = value

    received_hash = fields.pop("hash", None)
    if not received_hash:
        raise InitDataError("hash yo'q")

    # Telegram qoidasi: hash'dan boshqa barcha maydonlar, kalit bo'yicha tartiblangan, '\n' bilan
    check_string = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    expected = hmac.new(_secret_key(bot_token), check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received_hash.lower()):
        raise InitDataError("imzo mos emas")

    try:
        auth_date = int(fields["auth_date"])
    except (KeyError, ValueError) as exc:
        raise InitDataError("auth_date yo'q yoki noto'g'ri") from exc

    current = time.time() if now is None else now
    if auth_date > current + 60:
        raise InitDataError("auth_date kelajakda")
    if current - auth_date > max_age_seconds:
        raise InitDataError("initData muddati o'tgan")

    try:
        user_raw = json.loads(fields["user"])
        user = TelegramUser(
            id=int(user_raw["id"]),
            first_name=user_raw.get("first_name"),
            last_name=user_raw.get("last_name"),
            username=user_raw.get("username"),
            language_code=user_raw.get("language_code"),
        )
    except (KeyError, ValueError, TypeError) as exc:
        raise InitDataError("user maydoni noto'g'ri") from exc

    return InitData(
        user=user,
        auth_date=auth_date,
        query_id=fields.get("query_id"),
        start_param=fields.get("start_param"),
    )
