"""
Regression tests for training integrity (audit findings H4, H5).

H4: every exam submission returned the full answer key - correct option and
explanation for every question - whether or not the employee passed, with no
limit on retries. Submit once, read the answers, resubmit, pass. Failed
attempts now return only the score; the review comes with a pass; three
failures in a row send the employee back to re-study the lesson.

H5: each heartbeat added up to 30 s of lesson time with no check on how much
real time had passed, so a script could clear an hour-long "non-skippable"
lesson in about a second. The server now credits only time that actually
elapsed between heartbeats.
"""
import app.db as dbm
from app import models as m
from app.tests.conftest import (
    CLOCK,
    auth,
    correct_answers_for,
    dwell,
    wrong_answers_for,
)


def _start(client, email="bob@acme.test"):
    r = client.post("/api/portal/auth/register", json={
        "email": email, "full_name": "Bob B", "password": "secret1",
        "department": "Finance", "job_title": "Analyst"})
    assert r.status_code == 200, r.text
    tok = r.json()["access_token"]
    rows = client.get("/api/portal/assignments", headers=auth(tok)).json()
    return tok, next(a for a in rows if a["module"]["kind"] == "onboarding")


def _beat(client, tok, a, seconds):
    r = client.post(f"/api/portal/assignments/{a['id']}/heartbeat",
                    json={"seconds": seconds}, headers=auth(tok))
    assert r.status_code == 200, r.text
    return r.json()["watched_seconds"]


def _exam(client, tok, a, answers):
    return client.post(f"/api/portal/assignments/{a['id']}/exam",
                       json={"answers": answers}, headers=auth(tok))


def _right(a):
    return correct_answers_for(a["module"]["key"], a["id"])


def _wrong(a):
    return wrong_answers_for(a["module"]["key"], a["id"])


def _ready(client):
    tok, a = _start(client)
    dwell(client, tok, a["id"], a["module"]["min_seconds"])
    return tok, a


# --- H5: lesson time is real elapsed time --------------------------------
def test_rapid_heartbeats_earn_no_lesson_time(client, fake_pa):
    tok, a = _start(client)
    for _ in range(100):
        watched = _beat(client, tok, a, 30)
    assert watched == 0


def test_paced_heartbeats_earn_real_elapsed_time(client, fake_pa):
    tok, a = _start(client)
    _beat(client, tok, a, 0)                 # opening the lesson starts the clock
    for _ in range(5):
        CLOCK.advance(3)
        watched = _beat(client, tok, a, 3)
    assert watched == 15


def test_credit_never_exceeds_the_claim_or_banks_idle_time(client, fake_pa):
    tok, a = _start(client)
    _beat(client, tok, a, 0)
    CLOCK.advance(20)
    assert _beat(client, tok, a, 3) == 3     # 20 s passed, only 3 claimed
    assert _beat(client, tok, a, 3) == 3     # nothing banked to spend now


def test_slightly_early_heartbeats_keep_honest_time(client, fake_pa):
    # Real browsers jitter: a beat that lands a few ms early must not cost the
    # employee a whole second each time (the sub-second remainder carries).
    tok, a = _start(client)
    _beat(client, tok, a, 0)
    for _ in range(10):
        CLOCK.advance(2.95)
        watched = _beat(client, tok, a, 3)
    assert 28 <= watched <= 29               # 29.5 s of wall time elapsed


def test_long_silence_restarts_the_clock(client, fake_pa):
    tok, a = _start(client)
    _beat(client, tok, a, 0)
    CLOCK.advance(3)
    assert _beat(client, tok, a, 3) == 3
    CLOCK.advance(600)                       # away from the lesson for 10 min
    assert _beat(client, tok, a, 30) == 3
    CLOCK.advance(3)
    assert _beat(client, tok, a, 3) == 6


def test_interleaved_beats_from_two_tabs_cannot_double_count(client, fake_pa):
    # Two tabs beating out of phase share one anchor, so together they earn
    # no more than wall time. (Truly simultaneous requests can at worst lose
    # an update - each credit is capped by time since the committed anchor.)
    tok, a = _start(client)
    _beat(client, tok, a, 0)
    for _ in range(10):                      # two tabs, each every 3 s, 1.5 s apart
        CLOCK.advance(1.5)
        _beat(client, tok, a, 3)
        CLOCK.advance(1.5)
        watched = _beat(client, tok, a, 3)
    assert watched <= 30


# --- H4: the answer key is earned by passing -----------------------------
def test_failed_exam_reveals_no_answer_key(client, fake_pa):
    tok, a = _ready(client)
    r = _exam(client, tok, a, _wrong(a))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["passed"] is False
    assert "results" not in body
    assert "correct_index" not in r.text
    assert "explanation" not in r.text
    assert body["attempts_left"] == 2


def test_passed_exam_returns_the_answer_review(client, fake_pa):
    tok, a = _ready(client)
    body = _exam(client, tok, a, _right(a)).json()
    assert body["passed"] is True
    assert body["results"]
    assert all("correct_index" in q and "explanation" in q for q in body["results"])
    # the review points at the positions the employee actually saw
    assert [q["correct_index"] for q in body["results"]] == _right(a)


def test_three_failures_require_restudying_the_lesson(client, fake_pa):
    tok, a = _ready(client)
    fails = [_exam(client, tok, a, _wrong(a)).json() for _ in range(3)]
    assert [f["attempts_left"] for f in fails[:2]] == [2, 1]
    assert fails[2]["restudy_required"] is True
    assert "correct_index" not in str(fails)

    # the lesson must be watched again before the next attempt
    assert _exam(client, tok, a, _right(a)).status_code == 409
    dwell(client, tok, a["id"], a["module"]["min_seconds"])
    assert _exam(client, tok, a, _right(a)).json()["passed"] is True


# --- H4: choices are shuffled per assignment -----------------------------
# 14 of the 17 seeded correct answers sit in position B, so without a shuffle
# "always pick B" passed most exams without reading a word, and a colleague's
# answer list ("B, B, A, B") worked for everyone.
def test_choice_order_spreads_the_correct_answer_across_positions():
    from collections import Counter

    from app.routes_employee import _choice_order

    assert _choice_order("asg-1", "q-1", 4) == _choice_order("asg-1", "q-1", 4)
    assert sorted(_choice_order("asg-1", "q-1", 4)) == [0, 1, 2, 3]
    # where original option B lands, over 400 different assignments
    spread = Counter(_choice_order(f"asg-{i}", "q-1", 4).index(1) for i in range(400))
    assert set(spread) == {0, 1, 2, 3}
    assert all(60 <= count <= 140 for count in spread.values())


def test_choice_order_is_keyed_with_the_server_secret(monkeypatch):
    # Knowing the algorithm and the ids must not be enough to compute the order.
    from app.config import settings
    from app.routes_employee import _choice_order

    ids = [f"asg-{i}" for i in range(20)]
    monkeypatch.setattr(settings, "SECRET_KEY", "secret-one")
    first = [_choice_order(i, "q-1", 4) for i in ids]
    monkeypatch.setattr(settings, "SECRET_KEY", "secret-two")
    assert [_choice_order(i, "q-1", 4) for i in ids] != first


def test_lesson_shows_choices_in_the_assignments_own_order(client, fake_pa):
    from app.routes_employee import _choice_order

    tok, a = _start(client)
    detail = client.get(f"/api/portal/assignments/{a['id']}", headers=auth(tok)).json()
    db = dbm.SessionLocal()
    try:
        mod = db.query(m.Module).filter_by(key=a["module"]["key"]).first()
        originals = {q.id: q.choices for q in mod.questions}
    finally:
        db.close()
    for q in detail["questions"]:
        order = _choice_order(a["id"], q["id"], len(originals[q["id"]]))
        assert q["choices"] == [originals[q["id"]][i] for i in order]


# --- bad question data must not break grading -----------------------------
def test_module_with_out_of_range_answer_is_rejected(client, fake_pa):
    atok = client.post("/api/portal/admin/auth/login",
                       json={"email": "op@acme.test", "password": "x"}).json()["access_token"]
    r = client.post("/api/portal/admin/modules", headers=auth(atok), json={
        "key": "bad-answer", "title": "Bad answer",
        "questions": [{"text": "?", "choices": ["A", "B"], "correct_index": 5}]})
    assert r.status_code == 422


def test_bad_stored_answer_index_does_not_break_grading(client, fake_pa):
    # A question saved before that validation existed must not turn every
    # attempt at the module into a 500 - it simply can't be answered right.
    tok, a = _ready(client)
    db = dbm.SessionLocal()
    try:
        mod = db.query(m.Module).filter_by(key=a["module"]["key"]).first()
        mod.questions[0].correct_index = 9
        db.commit()
        n = len(mod.questions)
    finally:
        db.close()
    r = _exam(client, tok, a, [0] * n)
    assert r.status_code == 200, r.text


# --- upgrade path ---------------------------------------------------------
def test_existing_portal_db_gains_the_new_assignment_columns(tmp_path, monkeypatch):
    """An existing portal.db must pick up the dwell-clock and failed-attempt
    columns in place (db._patch_schema) - nobody should have to delete their
    database - and existing assignments start with zero failed attempts."""
    from sqlalchemy import create_engine

    import app.db as dbm
    from app.config import settings as cfg

    url = f"sqlite:///{tmp_path / 'old_portal.db'}"
    old = create_engine(url, future=True)
    with old.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE settings (id TEXT PRIMARY KEY, pa_service_token TEXT)")
        conn.exec_driver_sql(
            "CREATE TABLE assignments (id TEXT PRIMARY KEY, watched_seconds INTEGER)")
        conn.exec_driver_sql(
            "INSERT INTO assignments (id, watched_seconds) VALUES ('a1', 10)")

    monkeypatch.setattr(dbm, "engine", old)
    monkeypatch.setattr(cfg, "DATABASE_URL", url)
    dbm._patch_schema()

    with old.begin() as conn:
        cols = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(assignments)")}
        row = conn.exec_driver_sql(
            "SELECT last_heartbeat_at, failed_attempts FROM assignments").fetchone()
    assert {"last_heartbeat_at", "failed_attempts"} <= cols
    assert row == (None, 0)
