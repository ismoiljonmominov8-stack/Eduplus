"""initData imzosi tekshiruvi — bazasiz, sof funksiya."""
import json
import time
from urllib.parse import parse_qsl, urlencode

import pytest

from app.auth.telegram_init_data import InitDataError, sign_init_data, validate_init_data

TOKEN = "123456:ABC"
DAY = 86400


def fields(**over):
    base = {
        "query_id": "AAH",
        "user": json.dumps({"id": 42, "first_name": "Ali", "username": "ali"}),
        "auth_date": str(int(time.time())),
    }
    base.update(over)
    return base


def test_valid_init_data_returns_user():
    data = validate_init_data(sign_init_data(fields(), TOKEN), TOKEN, max_age_seconds=DAY)
    assert data.user.id == 42 and data.user.username == "ali"


def test_tampered_user_rejected():
    raw = sign_init_data(fields(), TOKEN)
    pairs = dict(parse_qsl(raw))
    pairs["user"] = json.dumps({"id": 1, "first_name": "Admin"})  # boshqa odam bo'lib ko'rinish
    with pytest.raises(InitDataError, match="imzo"):
        validate_init_data(urlencode(pairs), TOKEN, max_age_seconds=DAY)


def test_other_bot_token_rejected():
    raw = sign_init_data(fields(), "999:OTHER")
    with pytest.raises(InitDataError, match="imzo"):
        validate_init_data(raw, TOKEN, max_age_seconds=DAY)


def test_expired_rejected():
    raw = sign_init_data(fields(auth_date=str(int(time.time()) - DAY - 10)), TOKEN)
    with pytest.raises(InitDataError, match="muddati"):
        validate_init_data(raw, TOKEN, max_age_seconds=DAY)


def test_future_auth_date_rejected():
    raw = sign_init_data(fields(auth_date=str(int(time.time()) + 3600)), TOKEN)
    with pytest.raises(InitDataError, match="kelajakda"):
        validate_init_data(raw, TOKEN, max_age_seconds=DAY)


def test_missing_hash_rejected():
    with pytest.raises(InitDataError, match="hash"):
        validate_init_data(urlencode(fields()), TOKEN, max_age_seconds=DAY)


def test_duplicate_field_rejected():
    raw = sign_init_data(fields(), TOKEN) + "&user=%7B%22id%22%3A1%7D"
    with pytest.raises(InitDataError, match="takroriy"):
        validate_init_data(raw, TOKEN, max_age_seconds=DAY)


def test_empty_bot_token_rejects_everything():
    raw = sign_init_data(fields(), "")
    with pytest.raises(InitDataError, match="bot_token"):
        validate_init_data(raw, "", max_age_seconds=DAY)


def test_extra_fields_like_signature_are_part_of_check():
    # Telegram yangi maydon qo'shsa (masalan, signature), u ham imzoga kiradi
    raw = sign_init_data(fields(signature="abc", chat_type="private"), TOKEN)
    assert validate_init_data(raw, TOKEN, max_age_seconds=DAY).user.id == 42
