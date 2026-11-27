from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # postgresql+asyncpg://user:password@host:5432/eduplus
    database_url: str = "postgresql+asyncpg://postgres@localhost:5432/eduplus"
    bot_token: str = ""

    # Javob muddat tugagandan keyin ham shuncha soniya qabul qilinadi (tarmoq kechikishi uchun)
    answer_grace_seconds: int = 10


settings = Settings()
