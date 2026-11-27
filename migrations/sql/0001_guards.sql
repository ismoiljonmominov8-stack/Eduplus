-- EduPlus: bazadagi himoya qoidalari (triggerlar).
-- Ilova kodida xato bo'lsa ham, bu qoidalar buzilmaydi.
-- Xato xabarlari 'eduplus:<kod>' bilan boshlanadi — backend ularni foydalanuvchi tiliga o'giradi.

-- 1) E'lon qilingan testning savollari va javob kaliti o'zgarmaydi
CREATE FUNCTION eduplus_guard_questions() RETURNS trigger AS $$
DECLARE
    t_status test_status;
    t_id bigint := COALESCE(NEW.test_id, OLD.test_id);
BEGIN
    SELECT status INTO t_status FROM tests WHERE id = t_id;
    -- Test o'chirilayotgan bo'lsa (CASCADE), qator topilmaydi — ruxsat
    IF t_status IS NOT NULL AND t_status <> 'draft' THEN
        RAISE EXCEPTION 'eduplus:test_locked'
            USING DETAIL = format('Test %s holati "%s": savollarni o''zgartirib bo''lmaydi', t_id, t_status);
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.test_id <> OLD.test_id THEN
        RAISE EXCEPTION 'eduplus:question_move_forbidden';
    END IF;
    RETURN COALESCE(NEW, OLD);
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_questions_guard
    BEFORE INSERT OR UPDATE OR DELETE ON questions
    FOR EACH ROW EXECUTE FUNCTION eduplus_guard_questions();


-- 2) Test holati: qoralamaga qaytib bo'lmaydi; e'lon qilishdan oldin tekshiruv
CREATE FUNCTION eduplus_guard_tests() RETURNS trigger AS $$
DECLARE
    q_count int;
    q_missing int;
BEGIN
    IF OLD.status <> 'draft' AND NEW.status = 'draft' THEN
        RAISE EXCEPTION 'eduplus:test_cannot_return_to_draft';
    END IF;

    IF OLD.status = 'draft' AND NEW.status = 'published' THEN
        SELECT count(*), count(*) FILTER (WHERE correct_option IS NULL)
          INTO q_count, q_missing
          FROM questions WHERE test_id = NEW.id;
        IF q_count = 0 THEN
            RAISE EXCEPTION 'eduplus:test_has_no_questions';
        END IF;
        IF q_missing > 0 THEN
            RAISE EXCEPTION 'eduplus:correct_option_missing'
                USING DETAIL = format('%s ta savolda to''g''ri javob tanlanmagan', q_missing);
        END IF;
    END IF;

    -- E'lon qilingandan keyin natijaga ta'sir qiladigan sozlamalar qotadi
    IF OLD.status <> 'draft' AND (
           NEW.class_id IS DISTINCT FROM OLD.class_id
        OR NEW.duration_minutes IS DISTINCT FROM OLD.duration_minutes
        OR NEW.shuffle_questions IS DISTINCT FROM OLD.shuffle_questions
        OR NEW.shuffle_options IS DISTINCT FROM OLD.shuffle_options
        OR NEW.starts_at IS DISTINCT FROM OLD.starts_at
    ) THEN
        RAISE EXCEPTION 'eduplus:test_settings_locked';
    END IF;

    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_tests_guard
    BEFORE UPDATE ON tests
    FOR EACH ROW EXECUTE FUNCTION eduplus_guard_tests();


-- 3) Urinish boshlash: test ochiq, o'quvchi shu sinfda, urinishlar soni oshmagan.
--    deadline_at ni server o'zi hisoblaydi — mijoz yuborgan qiymatga ishonilmaydi.
CREATE FUNCTION eduplus_start_attempt() RETURNS trigger AS $$
DECLARE
    t tests%ROWTYPE;
BEGIN
    SELECT * INTO t FROM tests WHERE id = NEW.test_id;
    IF t.status <> 'published' THEN
        RAISE EXCEPTION 'eduplus:test_not_open';
    END IF;
    IF now() < t.starts_at THEN
        RAISE EXCEPTION 'eduplus:test_not_started';
    END IF;
    IF now() >= t.ends_at THEN
        RAISE EXCEPTION 'eduplus:test_deadline_passed';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM class_students cs
         WHERE cs.class_id = t.class_id AND cs.student_id = NEW.student_id AND cs.left_at IS NULL
    ) THEN
        RAISE EXCEPTION 'eduplus:student_not_in_class';
    END IF;
    IF NEW.attempt_no > t.max_attempts THEN
        RAISE EXCEPTION 'eduplus:no_attempts_left';
    END IF;

    NEW.status := 'in_progress';
    NEW.started_at := now();
    NEW.finished_at := NULL;
    NEW.deadline_at := LEAST(now() + make_interval(mins => t.duration_minutes), t.ends_at);
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_attempts_start
    BEFORE INSERT ON test_attempts
    FOR EACH ROW EXECUTE FUNCTION eduplus_start_attempt();


-- 4) Yopilgan urinishni qayta ochib bo'lmaydi, vaqt va test o'zgarmaydi
CREATE FUNCTION eduplus_guard_attempt_update() RETURNS trigger AS $$
BEGIN
    IF OLD.status <> 'in_progress' AND NEW.status = 'in_progress' THEN
        RAISE EXCEPTION 'eduplus:attempt_cannot_reopen';
    END IF;
    IF NEW.deadline_at <> OLD.deadline_at OR NEW.started_at <> OLD.started_at
       OR NEW.test_id <> OLD.test_id OR NEW.student_id <> OLD.student_id THEN
        RAISE EXCEPTION 'eduplus:attempt_fields_locked';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_attempts_update
    BEFORE UPDATE ON test_attempts
    FOR EACH ROW EXECUTE FUNCTION eduplus_guard_attempt_update();


-- 5) Javob: faqat ochiq urinishda, muddat ichida (+10 soniya tarmoq uchun), va savol shu testdan bo'lsin
CREATE FUNCTION eduplus_guard_answers() RETURNS trigger AS $$
DECLARE
    a test_attempts%ROWTYPE;
    q_test bigint;
BEGIN
    SELECT * INTO a FROM test_attempts WHERE id = COALESCE(NEW.attempt_id, OLD.attempt_id);

    -- Urinish yopilayotganda baholash (is_correct) yoziladi — bu ruxsat etiladi
    IF TG_OP = 'UPDATE' AND NEW.selected_option = OLD.selected_option
       AND NEW.question_id = OLD.question_id AND NEW.attempt_id = OLD.attempt_id THEN
        RETURN NEW;
    END IF;

    IF a.status <> 'in_progress' THEN
        RAISE EXCEPTION 'eduplus:attempt_closed';
    END IF;
    IF now() > a.deadline_at + interval '10 seconds' THEN
        RAISE EXCEPTION 'eduplus:attempt_time_over';
    END IF;

    SELECT test_id INTO q_test FROM questions WHERE id = NEW.question_id;
    IF q_test IS DISTINCT FROM a.test_id THEN
        RAISE EXCEPTION 'eduplus:question_not_in_test';
    END IF;

    NEW.answered_at := now();
    NEW.is_correct := NULL;  -- baholash faqat urinish yopilganda
    RETURN NEW;
END $$ LANGUAGE plpgsql;

CREATE TRIGGER trg_answers_guard
    BEFORE INSERT OR UPDATE ON student_answers
    FOR EACH ROW EXECUTE FUNCTION eduplus_guard_answers();


-- 6) Urinishni yopish va baholash — bitta joyda, atomar.
--    Ikki marta chaqirilsa ham xavfsiz (ikkinchisi hech narsa qilmaydi).
CREATE FUNCTION eduplus_finish_attempt(p_attempt_id bigint, p_status attempt_status)
RETURNS void AS $$
DECLARE
    a test_attempts%ROWTYPE;
    final_status attempt_status := p_status;
BEGIN
    IF p_status = 'in_progress' THEN
        RAISE EXCEPTION 'eduplus:invalid_finish_status';
    END IF;

    SELECT * INTO a FROM test_attempts WHERE id = p_attempt_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'eduplus:attempt_not_found';
    END IF;
    IF a.status <> 'in_progress' THEN
        RETURN;  -- allaqachon yopilgan
    END IF;
    -- Kech topshirilgan urinish "muddati o'tgan" deb belgilanadi
    IF p_status = 'submitted' AND now() > a.deadline_at + interval '10 seconds' THEN
        final_status := 'expired';
    END IF;

    UPDATE test_attempts
       SET status = final_status,
           finished_at = LEAST(now(), a.deadline_at + interval '10 seconds')
     WHERE id = p_attempt_id;

    UPDATE student_answers sa
       SET is_correct = (sa.selected_option = q.correct_option)
      FROM questions q
     WHERE q.id = sa.question_id AND sa.attempt_id = p_attempt_id;

    UPDATE test_attempts ta
       SET score            = s.score,
           max_score        = s.max_score,
           correct_count    = s.correct,
           wrong_count      = s.wrong,
           unanswered_count = s.total - s.correct - s.wrong
      FROM (
        SELECT count(*)                                                        AS total,
               count(*) FILTER (WHERE sa.is_correct)                           AS correct,
               count(*) FILTER (WHERE sa.is_correct = false)                   AS wrong,
               COALESCE(sum(q.points) FILTER (WHERE sa.is_correct), 0)         AS score,
               sum(q.points)                                                   AS max_score
          FROM questions q
          LEFT JOIN student_answers sa
                 ON sa.question_id = q.id AND sa.attempt_id = p_attempt_id
         WHERE q.test_id = a.test_id
      ) s
     WHERE ta.id = p_attempt_id;
END $$ LANGUAGE plpgsql;


-- 7) Fon vazifasi har daqiqada chaqiradi: muddati o'tgan ochiq urinishlarni yopadi.
--    Qaytaradi: nechta urinish yopilgani.
CREATE FUNCTION eduplus_expire_overdue_attempts() RETURNS integer AS $$
DECLARE
    r record;
    n integer := 0;
BEGIN
    FOR r IN
        SELECT id FROM test_attempts
         WHERE status = 'in_progress' AND now() > deadline_at + interval '10 seconds'
         FOR UPDATE SKIP LOCKED
    LOOP
        PERFORM eduplus_finish_attempt(r.id, 'expired');
        n := n + 1;
    END LOOP;
    RETURN n;
END $$ LANGUAGE plpgsql;
