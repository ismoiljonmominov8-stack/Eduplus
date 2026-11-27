"""EduPlus API. Ishga tushirish: uvicorn app.main:app --reload"""
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.errors import install_error_handlers
from app.api.routes import classes, join, me, schools
from app.config import settings
from app.db.session import SessionLocal

log = logging.getLogger("eduplus")


def create_app() -> FastAPI:
    if not settings.bot_token:
        log.warning("BOT_TOKEN sozlanmagan — Mini App'dan kelgan barcha so'rovlar rad etiladi")

    app = FastAPI(title="EduPlus API", version="0.2.0")
    install_error_handlers(app)

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Authorization", "Content-Type"],
        )

    for module in (me, schools, classes, join):
        app.include_router(module.router, prefix="/api")

    @app.get("/health", tags=["system"])
    async def health():
        async with SessionLocal() as session:
            await session.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


app = create_app()
