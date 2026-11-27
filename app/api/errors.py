"""Xatolar: barcha javoblar bir xil shaklda — {"error": {"code": ..., "message": ...}}.

`code` — Mini App dasturi uchun (o'zgarmaydi), `message` — foydalanuvchiga ko'rsatiladigan o'zbekcha matn.
"""
import logging
import re

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError

log = logging.getLogger("eduplus")


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


def unauthorized() -> AppError:
    return AppError(401, "unauthorized", "Kirish tasdiqlanmadi. Mini App'ni Telegram ichidan qayta oching.")


def forbidden() -> AppError:
    return AppError(403, "forbidden", "Bu amal uchun ruxsatingiz yo'q.")


def not_found(what: str = "Ma'lumot") -> AppError:
    return AppError(404, "not_found", f"{what} topilmadi.")


# Bazadagi triggerlar qaytaradigan kodlar (migrations/sql/0001_guards.sql)
DB_ERROR_MESSAGES: dict[str, str] = {
    "test_locked": "Test e'lon qilingan: savollarni o'zgartirib bo'lmaydi.",
    "question_move_forbidden": "Savolni boshqa testga ko'chirib bo'lmaydi.",
    "test_cannot_return_to_draft": "E'lon qilingan testni qoralamaga qaytarib bo'lmaydi.",
    "test_has_no_questions": "Testda kamida bitta savol bo'lishi kerak.",
    "correct_option_missing": "Ba'zi savollarda to'g'ri javob tanlanmagan.",
    "test_settings_locked": "E'lon qilingan testning bu sozlamasini o'zgartirib bo'lmaydi.",
    "test_not_open": "Test hozir ochiq emas.",
    "test_not_started": "Test hali boshlanmagan.",
    "test_deadline_passed": "Test muddati tugagan.",
    "student_not_in_class": "O'quvchi bu sinfda emas.",
    "no_attempts_left": "Urinishlar soni tugagan.",
    "attempt_cannot_reopen": "Yakunlangan urinishni qayta ochib bo'lmaydi.",
    "attempt_fields_locked": "Urinish ma'lumotlarini o'zgartirib bo'lmaydi.",
    "attempt_closed": "Urinish yakunlangan.",
    "attempt_time_over": "Vaqt tugadi.",
    "question_not_in_test": "Savol bu testga tegishli emas.",
}
_DB_CODE_RE = re.compile(r"eduplus:([a-z_]+)")


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return _error(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        field = ".".join(str(p) for p in first.get("loc", [])[1:]) or "so'rov"
        return _error(422, "validation_error", f"Ma'lumot noto'g'ri: {field}.")

    @app.exception_handler(DBAPIError)
    async def _db_error(_: Request, exc: DBAPIError):
        match = _DB_CODE_RE.search(str(exc.orig))
        if match and match.group(1) in DB_ERROR_MESSAGES:
            code = match.group(1)
            return _error(409, code, DB_ERROR_MESSAGES[code])
        log.exception("Kutilmagan baza xatosi", exc_info=exc)
        return _error(500, "internal_error", "Serverda xatolik. Birozdan keyin qayta urinib ko'ring.")
