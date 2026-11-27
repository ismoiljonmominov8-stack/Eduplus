from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # postgresql+asyncpg://user:password@host:5432/eduplus
    database_url: str = "postgresql+asyncpg://postgres@localhost:5432/eduplus"
    bot_token: str = ""

    # Platforma egalari (super_admin) — Telegram ID'lar, vergul bilan: "12345,67890"
    superadmin_telegram_ids: str = ""

    # Mini App initData qancha vaqt amal qiladi (soniya). Telegram har ochilishda yangisini beradi.
    init_data_max_age_seconds: int = 24 * 60 * 60

    # Mini App joylashgan manzil(lar), vergul bilan. Bo'sh bo'lsa CORS yoqilmaydi.
    cors_origins: str = ""

    # Javob muddat tugagandan keyin ham shuncha soniya qabul qilinadi (tarmoq kechikishi uchun)
    answer_grace_seconds: int = 10

    @property
    def superadmin_ids(self) -> set[int]:
        return {int(x) for x in self.superadmin_telegram_ids.replace(" ", "").split(",") if x}

    @property
    def cors_origin_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]


settings = Settings()
