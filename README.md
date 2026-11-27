# EduPlus — ma'lumotlar bazasi (1-bosqich)

SQLAlchemy 2 modellari, birinchi Alembic migratsiyasi va bazadagi himoya qoidalari.
Bot, API va Mini App hali yo'q — ular shu poydevor ustiga quriladi.

## Ishga tushirish

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # DATABASE_URL ni o'zingizning PostgreSQL'ga moslang
alembic upgrade head        # jadvallar + triggerlar yaratiladi
```

Testlar (alohida, bo'sh baza kerak — har safar tozalab qayta yaratadi):

```bash
createdb eduplus_test
TEST_DATABASE_URL=postgresql+psycopg://USER:PAROL@localhost:5432/eduplus_test pytest -q
```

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

- Testni faqat bitta sinfga berish mumkin (alohida o'quvchilarga emas).
- Savol va variantlar tartibini aralashtirish — sozlama bor, lekin har bir urinish uchun tartib hali saqlanmaydi.
- Maktablararo moslik (masalan, test sinfi va muallif bir maktabdan ekani) — API qatlamida tekshiriladi.
- Rasm/formulali savollar.
