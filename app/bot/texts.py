"""Bot matnlari. Foydalanuvchi kiritgan har qanday matn `esc()` orqali o'tadi (HTML rejimi)."""
from html import escape


def esc(value: object) -> str:
    return escape(str(value), quote=False)


WELCOME_NEW = (
    "Assalomu alaykum! <b>EduPlus</b> botiga xush kelibsiz.\n\n"
    "Sinfga qo'shilish uchun o'qituvchingizdan <b>sinf kodini</b> oling "
    "va quyidagi tugmani bosing."
)
WELCOME_BACK = "Assalomu alaykum, {name}!"
ASK_CODE = (
    "Sinf kodini yuboring.\n"
    "Kodni o'qituvchingiz beradi, masalan: <code>K7Q2XM</code>"
)
ROSTER_HEADER = (
    "<b>{school}</b>, {cls} sinf ({year}).\n\n"
    "Ro'yxatdan <b>o'zingizni</b> (yoki farzandingizni) tanlang.\n"
    "Ismlar qisman yashirilgan — to'liq ism o'qituvchi tasdiqlagandan keyin ko'rinadi."
)
ROSTER_EMPTY = "Bu sinf ro'yxati hali kiritilmagan. O'qituvchingizga murojaat qiling."
ROSTER_ALL_LINKED = "Bu sinfdagi profillaringiz allaqachon ulangan."
NOT_IN_LIST_HINT = "Ismingiz ro'yxatda yo'q bo'lsa, o'qituvchingizga ayting."

REQUEST_SENT = (
    "So'rov yuborildi: <b>{student}</b>, {cls} sinf.\n"
    "O'qituvchi tasdiqlagach, sizga xabar keladi."
)
REQUEST_NOT_DELIVERED = (
    "O'qituvchiga xabar hozircha yetib bormadi (u botni hali ishga tushirmagan bo'lishi mumkin).\n"
    "So'rovingiz saqlandi: o'qituvchi botni ochganda uni ko'radi."
)

TEACHER_NEW_REQUEST = (
    "<b>EduPlus — yangi so'rov</b>\n\n"
    "{cls} sinfga qo'shilish so'rovi\n"
    "O'quvchi: <b>{student}</b>\n"
    "Telegram: {requester}\n\n"
    "Bu shu o'quvchi yoki uning ota-onasi ekaniga ishonchingiz komil bo'lsa, tasdiqlang."
)
TEACHER_DECIDED = "{icon} {verdict}: <b>{student}</b>, {cls} sinf\nTelegram: {requester}\n— {by}"
TEACHER_ALREADY_DECIDED = "Bu so'rov allaqachon ko'rib chiqilgan: {status}."
TEACHER_NO_PENDING = "Kutilayotgan so'rovlar yo'q."
TEACHER_MORE_PENDING = "Yana {n} ta so'rov bor. Ularni ko'rib chiqqach, ro'yxatni qayta oching."

STUDENT_APPROVED = "Tasdiqlandi! Siz <b>{student}</b> profiliga ulandingiz ({cls} sinf)."
STUDENT_REJECTED = (
    "<b>{student}</b> profiliga ulanish so'rovi rad etildi ({cls} sinf).\n"
    "Xato bo'lsa, o'qituvchingizga murojaat qiling."
)

PROFILE_CARD = "<b>{student}</b>\n{school}\nSinf: {classes}"
PROFILE_NOT_LINKED = "Bu profil akkauntingizga ulanmagan."
NO_PERMISSION = "Bu amal uchun ruxsatingiz yo'q."

BTN_JOIN = "➕ Sinfga qo'shilish"
BTN_PENDING = "📥 Kutilayotgan so'rovlar ({n})"
BTN_APPROVE = "✅ Tasdiqlash"
BTN_REJECT = "❌ Rad etish"
BTN_HOME = "🏠 Bosh sahifa"

STATUS_UZ = {
    "pending": "kutilmoqda",
    "approved": "tasdiqlangan",
    "rejected": "rad etilgan",
    "cancelled": "bekor qilingan",
}
