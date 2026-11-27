# EduPlus — backend

- **1-bosqich:** SQLAlchemy 2 modellari, Alembic migratsiyasi, bazadagi himoya qoidalari.
- **2-bosqich:** FastAPI, Telegram `initData` tekshiruvi, rollar, sinf kodi orqali qo'shilish.
- **3-bosqich:** Telegram bot — `/start`, sinf kodi, profil tanlash, o'qituvchi tasdig'i.

Mini App hali ulanmagan — u shu API'dan foydalanadi.

## Ishga tushirish

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # DATABASE_URL ni o'zingizning PostgreSQL'ga moslang
alembic upgrade head        # jadvallar + triggerlar yaratiladi
uvicorn app.main:app --reload   # http://localhost:8000/docs
python -m app.bot               # bot (long polling), alohida terminalda
```

Testlar (alohida, bo'sh baza kerak — har safar tozalab qayta yaratadi):

```bash
createdb eduplus_test
TEST_DATABASE_URL=postgresql+psycopg://USER:PAROL@localhost:5432/eduplus_test pytest -q
```

## API (2-bosqich)

Har bir so'rov Mini App'dan `Authorization: tma <initData>` sarlavhasi bilan keladi.
Server imzoni bot tokeni bilan tekshiradi (`app/auth/telegram_init_data.py`), 24 soatdan eski initData rad etiladi.
Mijoz yuborgan "men o'qituvchiman" kabi da'volarga ishonilmaydi — rol faqat bazadan olinadi.

**Rollar**

| Rol | Qayerdan keladi | Nima qila oladi |
|---|---|---|
| `super_admin` | `.env` dagi `SUPERADMIN_TELEGRAM_IDS` | Maktab yaratish, maktab adminini qo'shish |
| `school_admin` | `school_members`, maktab doirasida | O'qituvchi qo'shish/o'chirish, sinf yaratish, o'qituvchini sinfga biriktirish |
| `teacher` | `school_members` + `teacher_classes` | Faqat o'z sinflari: ro'yxat, kod, so'rovlarni tasdiqlash |
| `student` | Saqlanadigan rol emas: `student_accounts` | O'ziga bog'langan o'quvchi profillari nomidan ishlaydi |

Begona sinfga murojaat 403 emas, 404 qaytaradi — sinf mavjudligi ham oshkor qilinmaydi.

**Endpointlar** (to'liq ro'yxat: `/docs`)

| | |
|---|---|
| `GET /api/me` | Kimman, rollarim, bog'langan o'quvchilar |
| `POST/GET /api/schools` | Maktab yaratish (super_admin) / ro'yxat |
| `POST/GET /api/schools/{id}/members`, `POST /api/members/{id}/revoke` | Xodimlar |
| `POST/GET /api/schools/{id}/classes` | Sinflar (o'qituvchi faqat o'zinikini ko'radi) |
| `POST/DELETE /api/classes/{id}/teachers` | O'qituvchini biriktirish |
| `POST /api/classes/{id}/join-code/rotate`, `.../disable` | Kodni yangilash / o'chirish |
| `POST/GET /api/classes/{id}/students` | Ro'yxat (60 tagacha birdan, takroriy ism o'tkazib yuboriladi) |
| `GET /api/classes/{id}/enrollment-requests` | Kutilayotgan so'rovlar, so'rovchining Telegram ismi bilan |
| `POST /api/enrollment-requests/{id}/approve`, `.../reject` | Tasdiqlash / rad etish |
| `POST /api/join/lookup` | Kod → sinf va ro'yxat |
| `POST/GET /api/join/requests`, `.../{id}/cancel` | "Men shu o'quvchiman" so'rovi |

**Xodim qanday qo'shiladi:** xodim Mini App'ni ochadi, o'z Telegram ID'sini ko'radi (`/api/me`),
uni adminga yuboradi, admin `POST /api/schools/{id}/members` bilan qo'shadi.

**Cheklovlar:** sinf kodini tekshirish — 10 daqiqada 10 marta (bir akkauntga);
bitta akkauntdan bir vaqtda 5 tagacha kutilayotgan so'rov.

## Telegram bot (3-bosqich)

Bot API bilan bir xil servislardan (`app/services/`) foydalanadi: qoidalar ikki joyda takrorlanmaydi.

**O'quvchi / ota-ona oqimi**
1. `/start` → "Sinfga qo'shilish" → sinf kodini yuboradi (yoki o'qituvchi bergan havola: `t.me/<bot>?start=K7Q2XM`).
2. Ro'yxat chiqadi, ismlar qisman yashirilgan: "Ali V.". O'zini tanlaydi.
3. O'qituvchiga xabar boradi: to'liq ism, so'rovchining Telegram ismi/@username, "Tasdiqlash / Rad etish".
4. Tasdiqlangach, so'rovchiga xabar keladi va `/start` da ulangan profillar ro'yxati ko'rinadi.

Bir akkauntga bir nechta farzand ulanadi — har biri uchun alohida so'rov.

**O'qituvchi botni hali ochmagan bo'lsa:** Telegram unga xabar yuborishga ruxsat bermaydi (403).
So'rov bazada saqlanadi, so'rovchiga bu tushuntiriladi. O'qituvchi `/start` bosganda
"Kutilayotgan so'rovlar (N)" tugmasini ko'radi.

**Xavfsizlik**
- Tasdiqlash tugmasi har safar serverda qayta tekshiriladi: shu sinf o'qituvchisi yoki shu maktab admini.
  Boshqa maktab xodimi yoki so'rovchining o'zi callback'ni qo'lda yuborsa ham o'ta olmaydi.
- Kodni bilgan odam to'liq familiyalarni ko'rmaydi; so'rovchi tasdiqlanmaguncha ham ko'rmaydi.
- Noto'g'ri kod: 10 daqiqada 10 ta xatodan keyin vaqtincha blok (faqat xatolar sanaladi).
- Foydalanuvchi kiritgan barcha matnlar HTML-escape qilinadi.

## Jadvallar

| Jadval | Vazifasi |
|---|---|
| `schools` | Maktablar |
| `users` | Telegram akkauntlari (kirish vositasi, o'quvchi emas) |
| `school_members` | Xodimning maktabdagi roli: `teacher` / `school_admin`, holati `pending` → `active` |
| `subjects` | Fanlar (maktab bo'yicha) |
| `classes` | Sinf + `academic_year` + tasodifiy `join_code` |
| `teacher_classes` | Qaysi o'qituvchi qaysi sinfda dars beradi |
| `students` | O'quvchi profillari (o'qituvchi ro'yxat sifatida kiritadi) |
| `class_students` | O'quvchi ↔ sinf |
| `student_accounts` | O'quvchi ↔ Telegram akkaunt (ko'pga-ko'p: bitta ota-ona, bir nechta bola) |
| `enrollment_requests` | "Men shu o'quvchiman" so'rovi, o'qituvchi tasdiqlaydi |
| `tests` | Test sozlamalari va holati: `draft` → `published` → `closed` |
| `questions` | Savollar, A–D variantlar, to'g'ri javob, ball |
| `test_attempts` | O'quvchi urinishi, server hisoblagan `deadline_at`, natija |
| `student_answers` | Javoblar, `(attempt_id, question_id)` yagona → UPSERT |

## Bazada majburlangan qoidalar

Bular ilova kodida xato bo'lsa ham buzilmaydi (`migrations/sql/0001_guards.sql`):

- E'lon qilingan testning savollari va javob kaliti o'zgarmaydi, qo'shilmaydi, o'chirilmaydi.
- Test qoralamaga qaytmaydi. E'lon qilingandan keyin sinf, davomiylik, boshlanish vaqti, aralashtirish sozlamalari qotadi (tugash muddatini uzaytirish mumkin).
- E'lon qilish uchun kamida 1 savol va har bir savolda to'g'ri javob bo'lishi shart.
- Urinish faqat: test ochiq, vaqt oralig'ida, o'quvchi shu sinfda, urinishlar soni oshmagan bo'lsa.
- `deadline_at` ni server hisoblaydi = min(boshlanish + davomiylik, test tugash vaqti). Mijoz yuborgan qiymat e'tiborga olinmaydi.
- Bir vaqtda bitta ochiq urinish.
- Javob faqat ochiq urinishda, muddatdan keyin 10 soniyagacha, va faqat shu testning savoliga.
- Yopilgan urinishni qayta ochib bo'lmaydi.
- Sinf kodi formati: 6–10 ta katta harf/raqam (`EDUPLUS-7A-2026` kabi kod rad etiladi).

Xato xabarlari `eduplus:<kod>` bilan boshlanadi (masalan `eduplus:test_locked`) — backend ularni o'zbekcha xabarga o'giradi.

## Baholash funksiyalari

```sql
SELECT eduplus_finish_attempt(:attempt_id, 'submitted');  -- o'quvchi "Yakunlash" bosdi
SELECT eduplus_expire_overdue_attempts();                 -- fon vazifasi, har daqiqada
```

Ikkalasi ham ikki marta chaqirilsa xavfsiz. Kech topshirilgan urinish avtomatik `expired` bo'ladi.

## Ataylab qoldirilganlar (keyingi bosqichlar)

- Cheklagich xotirada ishlaydi: bitta server jarayoni uchun. Bir nechta worker bo'lsa — Redis/PostgreSQL'ga o'tkazish kerak.
- Xodimni taklif havolasi orqali qo'shish (hozir Telegram ID bilan).
- Bot uchun FSM yo'q: botda yagona matnli kiritish — sinf kodi, shuning uchun server qayta ishga tushsa ham oqim buzilmaydi.
- Ikki o'quvchining ism-familiyasi to'liq bir xil bo'lsa, ro'yxatda ular farqlanmaydi — o'qituvchi tasdiqlashda farqlaydi.

- Testni faqat bitta sinfga berish mumkin (alohida o'quvchilarga emas).
- Savol va variantlar tartibini aralashtirish — sozlama bor, lekin har bir urinish uchun tartib hali saqlanmaydi.
- Maktablararo moslik (masalan, test sinfi va muallif bir maktabdan ekani) — API qatlamida tekshiriladi.
- Rasm/formulali savollar.
