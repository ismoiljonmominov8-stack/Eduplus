"""API testlari: autentifikatsiya, rollar, sinf kodi orqali qo'shilish va tasdiqlash."""
import time

from tests.conftest import SUPERADMIN_TG, TEST_BOT_TOKEN, tma

ADMIN_TG, TEACHER_TG, OTHER_TEACHER_TG, PARENT_TG, STRANGER_TG = 100, 200, 210, 300, 400


def err(resp) -> str:
    return resp.json()["error"]["code"]


async def setup_school(api, name="12-maktab"):
    """Platforma egasi maktab yaratadi, maktab admini o'qituvchi va 7-A sinfini qo'shadi."""
    r = await api.post("/api/schools", json={"name": name}, headers=tma(SUPERADMIN_TG))
    assert r.status_code == 201, r.text
    school_id = r.json()["id"]

    r = await api.post(f"/api/schools/{school_id}/members",
                       json={"telegram_id": ADMIN_TG, "full_name": "Direktor o'rinbosari",
                             "role": "school_admin"}, headers=tma(SUPERADMIN_TG))
    assert r.status_code == 201, r.text

    r = await api.post(f"/api/schools/{school_id}/members",
                       json={"telegram_id": TEACHER_TG, "full_name": "Dilnoza Karimova", "role": "teacher"},
                       headers=tma(ADMIN_TG))
    assert r.status_code == 201, r.text
    teacher_member = r.json()["id"]

    r = await api.post(f"/api/schools/{school_id}/classes",
                       json={"name": "7-A", "grade": 7, "academic_year": "2026-2027"}, headers=tma(ADMIN_TG))
    assert r.status_code == 201, r.text
    cls = r.json()

    r = await api.post(f"/api/classes/{cls['id']}/teachers", json={"member_id": teacher_member},
                       headers=tma(ADMIN_TG))
    assert r.status_code == 204, r.text

    r = await api.post(f"/api/classes/{cls['id']}/students",
                       json={"names": ["Ali Valiyev", "Vali Aliyev", "Zarina Tosheva"]},
                       headers=tma(TEACHER_TG))
    assert r.status_code == 201, r.text
    students = {s["full_name"]: s["id"] for s in r.json()["created"]}
    return dict(school_id=school_id, cls=cls, teacher_member=teacher_member, students=students)


# ---------- Autentifikatsiya ----------

async def test_requests_without_valid_init_data_are_rejected(api):
    assert (await api.get("/api/me")).status_code == 401
    assert (await api.get("/api/me", headers={"Authorization": "Bearer abc"})).status_code == 401
    forged = tma(1, token="999:SOXTA-TOKEN")
    r = await api.get("/api/me", headers=forged)
    assert r.status_code == 401 and err(r) == "unauthorized"
    stale = tma(1, auth_date=int(time.time()) - 2 * 86400)
    assert (await api.get("/api/me", headers=stale)).status_code == 401


async def test_first_login_creates_user_and_superadmin_comes_from_config(api):
    r = await api.get("/api/me", headers=tma(SUPERADMIN_TG, first_name="Ismoiljon"))
    assert r.status_code == 200
    assert r.json()["is_superadmin"] is True and r.json()["first_name"] == "Ismoiljon"
    r = await api.get("/api/me", headers=tma(STRANGER_TG))
    assert r.json()["is_superadmin"] is False
    assert r.json()["memberships"] == [] and r.json()["students"] == []


async def test_bot_token_is_test_value(api):
    # Himoya: testlar hech qachon haqiqiy token bilan ishlamasin
    assert TEST_BOT_TOKEN.startswith("123456:TEST")


# ---------- Rollar ----------

async def test_only_superadmin_creates_schools(api):
    r = await api.post("/api/schools", json={"name": "Maktab"}, headers=tma(STRANGER_TG))
    assert r.status_code == 403


async def test_school_admin_can_add_teachers_but_not_admins(api):
    w = await setup_school(api)
    r = await api.post(f"/api/schools/{w['school_id']}/members",
                       json={"telegram_id": 555, "full_name": "Yangi admin", "role": "school_admin"},
                       headers=tma(ADMIN_TG))
    assert r.status_code == 403


async def test_teacher_cannot_manage_staff_or_create_classes(api):
    w = await setup_school(api)
    r = await api.post(f"/api/schools/{w['school_id']}/members",
                       json={"telegram_id": 555, "full_name": "Kimdir", "role": "teacher"},
                       headers=tma(TEACHER_TG))
    assert r.status_code == 403
    r = await api.post(f"/api/schools/{w['school_id']}/classes",
                       json={"name": "7-B", "grade": 7, "academic_year": "2026-2027"},
                       headers=tma(TEACHER_TG))
    assert r.status_code == 403


async def test_teacher_sees_only_assigned_classes(api):
    w = await setup_school(api)
    await api.post(f"/api/schools/{w['school_id']}/classes",
                   json={"name": "8-B", "grade": 8, "academic_year": "2026-2027"}, headers=tma(ADMIN_TG))
    admin_view = await api.get(f"/api/schools/{w['school_id']}/classes", headers=tma(ADMIN_TG))
    teacher_view = await api.get(f"/api/schools/{w['school_id']}/classes", headers=tma(TEACHER_TG))
    assert len(admin_view.json()) == 2
    assert [c["name"] for c in teacher_view.json()] == ["7-A"]


async def test_unassigned_teacher_gets_404_not_403(api):
    """Begona sinf mavjudligi ham oshkor qilinmaydi."""
    w = await setup_school(api)
    await api.post(f"/api/schools/{w['school_id']}/members",
                   json={"telegram_id": OTHER_TEACHER_TG, "full_name": "Boshqa o'qituvchi",
                         "role": "teacher"}, headers=tma(ADMIN_TG))
    r = await api.get(f"/api/classes/{w['cls']['id']}/students", headers=tma(OTHER_TEACHER_TG))
    assert r.status_code == 404


async def test_teacher_from_other_school_cannot_be_assigned(api):
    w = await setup_school(api)
    r = await api.post("/api/schools", json={"name": "5-maktab"}, headers=tma(SUPERADMIN_TG))
    other_school = r.json()["id"]
    r = await api.post(f"/api/schools/{other_school}/members",
                       json={"telegram_id": OTHER_TEACHER_TG, "full_name": "Begona", "role": "teacher"},
                       headers=tma(SUPERADMIN_TG))
    r = await api.post(f"/api/classes/{w['cls']['id']}/teachers", json={"member_id": r.json()["id"]},
                       headers=tma(ADMIN_TG))
    assert r.status_code == 404


async def test_revoked_teacher_loses_access(api):
    w = await setup_school(api)
    r = await api.post(f"/api/members/{w['teacher_member']}/revoke", headers=tma(ADMIN_TG))
    assert r.json()["status"] == "revoked"
    r = await api.get(f"/api/classes/{w['cls']['id']}/students", headers=tma(TEACHER_TG))
    assert r.status_code == 404


# ---------- Sinflar ----------

async def test_class_gets_random_join_code(api):
    w = await setup_school(api)
    code = w["cls"]["join_code"]
    assert len(code) == 6 and code.isalnum() and code.isupper() and "7A" not in code


async def test_duplicate_class_and_bad_year_rejected(api):
    w = await setup_school(api)
    r = await api.post(f"/api/schools/{w['school_id']}/classes",
                       json={"name": "7-A", "grade": 7, "academic_year": "2026-2027"}, headers=tma(ADMIN_TG))
    assert r.status_code == 409 and err(r) == "class_exists"
    r = await api.post(f"/api/schools/{w['school_id']}/classes",
                       json={"name": "7-C", "grade": 7, "academic_year": "2026-2030"}, headers=tma(ADMIN_TG))
    assert r.status_code == 422


async def test_duplicate_names_skipped_in_roster(api):
    w = await setup_school(api)
    r = await api.post(f"/api/classes/{w['cls']['id']}/students",
                       json={"names": ["ali   valiyev", "Sardor Karimov", "Sardor Karimov"]},
                       headers=tma(TEACHER_TG))
    body = r.json()
    assert [s["full_name"] for s in body["created"]] == ["Sardor Karimov"]
    assert body["skipped_duplicates"] == ["ali valiyev", "Sardor Karimov"]


# ---------- Sinf kodi orqali qo'shilish ----------

async def test_full_join_flow_parent_with_two_children(api):
    w = await setup_school(api)
    code = w["cls"]["join_code"]
    ali, vali = w["students"]["Ali Valiyev"], w["students"]["Vali Aliyev"]
    parent = tma(PARENT_TG, first_name="Ota-ona", username="valiyev_ota")

    # Ota-ona kodni kichik harf va chiziqcha bilan yozdi — baribir topiladi
    messy = code[:3].lower() + "-" + code[3:].lower()
    r = await api.post("/api/join/lookup", json={"code": messy}, headers=tma(PARENT_TG))
    assert r.status_code == 200, r.text
    assert r.json()["class_name"] == "7-A" and len(r.json()["students"]) == 3
    # Kodni bilgan odam to'liq familiyani ko'rmaydi
    assert sorted(s["display_name"] for s in r.json()["students"]) == ["Ali V.", "Vali A.", "Zarina T."]

    for sid in (ali, vali):
        r = await api.post("/api/join/requests", json={"code": code, "student_id": sid},
                           headers=tma(PARENT_TG, first_name="Ota-ona", username="valiyev_ota"))
        assert r.status_code == 201, r.text

    r = await api.post("/api/join/requests", json={"code": code, "student_id": ali}, headers=parent)
    assert r.status_code == 409 and err(r) == "request_already_pending"

    # O'qituvchi kim so'rov yuborganini ko'radi
    r = await api.get(f"/api/classes/{w['cls']['id']}/enrollment-requests", headers=tma(TEACHER_TG))
    pending = r.json()
    assert len(pending) == 2 and pending[0]["requester_username"] == "valiyev_ota"

    for req in pending:
        r = await api.post(f"/api/enrollment-requests/{req['id']}/approve", headers=tma(TEACHER_TG))
        assert r.status_code == 200 and r.json()["status"] == "approved"

    r = await api.post(f"/api/enrollment-requests/{pending[0]['id']}/approve", headers=tma(TEACHER_TG))
    assert r.status_code == 409 and err(r) == "request_not_pending"

    me = (await api.get("/api/me", headers=tma(PARENT_TG))).json()
    assert sorted(s["full_name"] for s in me["students"]) == ["Ali Valiyev", "Vali Aliyev"]
    assert me["students"][0]["classes"][0]["name"] == "7-A"

    r = await api.post("/api/join/requests", json={"code": code, "student_id": ali}, headers=tma(PARENT_TG))
    assert r.status_code == 409 and err(r) == "already_linked"

    roster = (await api.get(f"/api/classes/{w['cls']['id']}/students", headers=tma(TEACHER_TG))).json()
    linked = {s["full_name"]: s["linked_accounts"] for s in roster}
    assert linked == {"Ali Valiyev": 1, "Vali Aliyev": 1, "Zarina Tosheva": 0}


async def test_rejected_request_does_not_link(api):
    w = await setup_school(api)
    r = await api.post("/api/join/requests",
                       json={"code": w["cls"]["join_code"], "student_id": w["students"]["Zarina Tosheva"]},
                       headers=tma(STRANGER_TG))
    r = await api.post(f"/api/enrollment-requests/{r.json()['id']}/reject", headers=tma(TEACHER_TG))
    assert r.json()["status"] == "rejected"
    assert (await api.get("/api/me", headers=tma(STRANGER_TG))).json()["students"] == []


async def test_student_from_other_class_cannot_be_claimed_with_this_code(api):
    w = await setup_school(api)
    r = await api.post(f"/api/schools/{w['school_id']}/classes",
                       json={"name": "9-A", "grade": 9, "academic_year": "2026-2027"}, headers=tma(ADMIN_TG))
    other_cls = r.json()
    r = await api.post(f"/api/classes/{other_cls['id']}/students", json={"names": ["Begona O'quvchi"]},
                       headers=tma(ADMIN_TG))
    outsider = r.json()["created"][0]["id"]
    r = await api.post("/api/join/requests", json={"code": w["cls"]["join_code"], "student_id": outsider},
                       headers=tma(PARENT_TG))
    assert r.status_code == 404


async def test_rotated_code_invalidates_old_one(api):
    w = await setup_school(api)
    old = w["cls"]["join_code"]
    r = await api.post(f"/api/classes/{w['cls']['id']}/join-code/rotate", headers=tma(TEACHER_TG))
    new = r.json()["join_code"]
    assert new != old
    r = await api.post("/api/join/lookup", json={"code": old}, headers=tma(PARENT_TG))
    assert r.status_code == 404 and err(r) == "invalid_join_code"
    assert (await api.post("/api/join/lookup", json={"code": new}, headers=tma(PARENT_TG))).status_code == 200

    r = await api.post(f"/api/classes/{w['cls']['id']}/join-code/disable", headers=tma(TEACHER_TG))
    assert r.json()["join_code"] is None
    assert (await api.post("/api/join/lookup", json={"code": new}, headers=tma(PARENT_TG))).status_code == 404


async def test_code_guessing_is_rate_limited(api):
    await setup_school(api)
    statuses = [
        (await api.post("/api/join/lookup", json={"code": "ZZZZZZ"}, headers=tma(STRANGER_TG))).status_code
        for _ in range(11)
    ]
    assert statuses[:10] == [404] * 10 and statuses[10] == 429


async def test_only_owner_can_cancel_request(api):
    w = await setup_school(api)
    r = await api.post("/api/join/requests",
                       json={"code": w["cls"]["join_code"], "student_id": w["students"]["Ali Valiyev"]},
                       headers=tma(PARENT_TG))
    rid = r.json()["id"]
    assert (await api.post(f"/api/join/requests/{rid}/cancel", headers=tma(STRANGER_TG))).status_code == 404
    r = await api.post(f"/api/join/requests/{rid}/cancel", headers=tma(PARENT_TG))
    assert r.json()["status"] == "cancelled"


async def test_other_teacher_cannot_approve(api):
    w = await setup_school(api)
    await api.post(f"/api/schools/{w['school_id']}/members",
                   json={"telegram_id": OTHER_TEACHER_TG, "full_name": "Boshqa", "role": "teacher"},
                   headers=tma(ADMIN_TG))
    r = await api.post("/api/join/requests",
                       json={"code": w["cls"]["join_code"], "student_id": w["students"]["Ali Valiyev"]},
                       headers=tma(PARENT_TG))
    r = await api.post(f"/api/enrollment-requests/{r.json()['id']}/approve", headers=tma(OTHER_TEACHER_TG))
    assert r.status_code == 404


async def test_pending_requests_per_account_are_capped(api):
    w = await setup_school(api)
    r = await api.post(f"/api/classes/{w['cls']['id']}/students",
                       json={"names": [f"O'quvchi {i}" for i in range(6)]}, headers=tma(TEACHER_TG))
    ids = [s["id"] for s in r.json()["created"]]
    codes = []
    for sid in ids:
        r = await api.post("/api/join/requests", json={"code": w["cls"]["join_code"], "student_id": sid},
                           headers=tma(STRANGER_TG))
        codes.append(r.status_code)
    assert codes == [201] * 5 + [409]
