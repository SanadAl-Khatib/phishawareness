"""
Single-use, expiring account links (Phase 5b-1): setup, invite and reset.
The raw token lives only in the email; the database keeps its SHA-256; every
way a link can be unusable is the same error. The race check runs on
Postgres too (test_postgres.py).
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

import hashlib  # noqa: E402
import re  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

import pytest  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.accounts import links  # noqa: E402
from app.config import settings  # noqa: E402
from app.db import models as m  # noqa: E402
from app.db.migrate import migrate_to_head  # noqa: E402
from app.mail import templates  # noqa: E402
from app.tests import link_cases  # noqa: E402

T0 = datetime(2026, 9, 27, 12, 0, tzinfo=timezone.utc)
P = m.LinkPurpose


@pytest.fixture
def eng(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'app.db'}")
    migrate_to_head(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def db(eng):
    with Session(eng) as session:
        tenant = m.Tenant(name="Acme")
        session.add(tenant)
        session.flush()
        session.info["tenant_id"] = tenant.id
        yield session


def _user(db, email="ann@acme.test"):
    user = m.User(tenant_id=db.info["tenant_id"], email=email, role=m.UserRole.operator)
    db.add(user)
    db.flush()
    return user


def _refused(db, token, **kw):
    with pytest.raises(links.LinkInvalid) as caught:
        links.consume(db, token, **kw)
    return str(caught.value)


def test_the_database_keeps_only_the_hash_of_a_long_random_token(db):
    token, link = links.issue(db, _user(db), P.invite, created_by="admin@acme.test", now=T0)
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", token)                  # 256 random bits
    assert link.token_hash == hashlib.sha256(token.encode()).hexdigest()
    dump = " ".join(str(v) for row in db.execute(text("SELECT * FROM account_links")) for v in row)
    assert token not in dump
    assert link.created_by == "admin@acme.test"
    assert links.issue(db, _user(db, "bo@acme.test"), P.invite, created_by="x")[0] != token


@pytest.mark.parametrize(("purpose", "hours"), [(P.setup, 24), (P.invite, 72), (P.reset, 1)])
def test_each_purpose_has_its_own_lifetime(db, purpose, hours):
    _token, link = links.issue(db, _user(db), purpose, created_by="x", now=T0)
    assert link.expires_at - link.created_at == timedelta(hours=hours)   # decision C


def test_a_link_works_until_its_expiry_and_not_at_or_after_it(db):
    token, _ = links.issue(db, _user(db), P.reset, created_by="x", now=T0)
    _refused(db, token, now=T0 + timedelta(hours=1))
    _refused(db, token, now=T0 + timedelta(hours=1, seconds=1))
    assert links.consume(db, token, now=T0 + timedelta(minutes=59, seconds=59)).used_at


def test_a_link_is_used_once(db):
    token, _ = links.issue(db, _user(db), P.invite, created_by="x", now=T0)
    link = links.consume(db, token, now=T0 + timedelta(minutes=1))
    assert link.used_at == T0 + timedelta(minutes=1) and link.revoked_at is None
    _refused(db, token, now=T0 + timedelta(minutes=2))


def test_a_link_for_another_purpose_is_refused_and_stays_usable(db):
    token, _ = links.issue(db, _user(db), P.reset, created_by="x", now=T0)
    _refused(db, token, purposes=(P.invite, P.setup), now=T0)
    assert links.consume(db, token, purposes=(P.reset,), now=T0).purpose == P.reset


def test_issuing_revokes_the_earlier_unused_links_of_that_purpose_only(db):
    ann, bo = _user(db), _user(db, "bo@acme.test")
    old_invite, _ = links.issue(db, ann, P.invite, created_by="x", now=T0)
    used_invite, _ = links.issue(db, ann, P.invite, created_by="x", now=T0)
    links.consume(db, used_invite, now=T0)
    reset, _ = links.issue(db, ann, P.reset, created_by="x", now=T0)
    bo_invite, _ = links.issue(db, bo, P.invite, created_by="x", now=T0)
    new_invite, _ = links.issue(db, ann, P.invite, created_by="x", now=T0 + timedelta(minutes=5))
    _refused(db, old_invite, now=T0 + timedelta(minutes=6))
    used = db.query(m.AccountLink).filter_by(token_hash=links.hash_token(used_invite)).one()
    assert used.revoked_at is None                   # a used link keeps its record as it was
    for token in (reset, bo_invite, new_invite):
        assert links.consume(db, token, now=T0 + timedelta(minutes=6))


def test_a_new_link_can_leave_the_earlier_ones_working_until_it_is_sent(db):
    ann = _user(db)
    t1, t2, t3 = T0, T0 + timedelta(seconds=1), T0 + timedelta(seconds=2)
    first, _ = links.issue(db, ann, P.invite, created_by="x", now=t1)
    second, row = links.issue(db, ann, P.invite, created_by="x", now=t2, revoke_earlier=False)
    assert links.find(db, first, now=t2) and links.find(db, second, now=t2)
    # another request sent a newer link meanwhile (review DB-M2): it must survive
    third, _ = links.issue(db, ann, P.invite, created_by="x", now=t3, revoke_earlier=False)
    assert links.revoke(db, ann.id, P.invite, now=t3, older_than=row.created_at) == 1
    _refused(db, first, now=t3)
    assert links.find(db, second, now=t3) and links.find(db, third, now=t3)
    assert links.consume(db, third, now=t3)


def test_revoke_ends_every_unused_link_of_a_user(db):
    ann = _user(db)
    invite, _ = links.issue(db, ann, P.invite, created_by="x", now=T0)
    reset, _ = links.issue(db, ann, P.reset, created_by="x", now=T0)
    assert links.revoke(db, ann.id, now=T0) == 2
    _refused(db, invite, now=T0)
    _refused(db, reset, now=T0)


def test_find_checks_a_link_without_using_it(db):
    token, _ = links.issue(db, _user(db), P.invite, created_by="x", now=T0)
    assert links.find(db, token, now=T0).used_at is None
    assert links.consume(db, token, now=T0)
    with pytest.raises(links.LinkInvalid):
        links.find(db, token, now=T0)


@pytest.mark.parametrize("junk", ["", "short", "A" * 43 + "=", chr(233) * 43, "a b" * 15, "x" * 10_000,
                                  None, 42])
def test_malformed_tokens_are_refused_without_touching_the_database(db, junk, monkeypatch):
    def no_query(*a, **kw):
        raise AssertionError("a malformed token reached the database")
    monkeypatch.setattr(db, "execute", no_query)
    monkeypatch.setattr(db, "query", no_query)
    _refused(db, junk, now=T0)
    with pytest.raises(links.LinkInvalid):
        links.find(db, junk, now=T0)


def test_every_unusable_link_gets_the_same_answer(db):
    ann = _user(db)
    used, _ = links.issue(db, ann, P.setup, created_by="x", now=T0)
    links.consume(db, used, now=T0)
    revoked, _ = links.issue(db, ann, P.reset, created_by="x", now=T0)
    links.revoke(db, ann.id, now=T0)
    expired, _ = links.issue(db, ann, P.invite, created_by="x", now=T0 - timedelta(days=4))
    wrong, _ = links.issue(db, _user(db, "bo@acme.test"), P.reset, created_by="x", now=T0)
    answers = {_refused(db, used, now=T0), _refused(db, revoked, now=T0),
               _refused(db, expired, now=T0), _refused(db, "B" * 43, now=T0),
               _refused(db, "%%%", now=T0), _refused(db, wrong, purposes=(P.invite,), now=T0)}
    assert len(answers) == 1


def test_the_link_opens_the_console_and_the_email_templates_accept_it(monkeypatch):
    monkeypatch.setattr(settings, "CONSOLE_URL", "https://console.acme.test/pa/")
    url = links.url("T" * 43)
    assert url == "https://console.acme.test/pa/#link=" + "T" * 43    # a fragment: never sent
    mail = templates.invite("new@acme.test", org_name="Acme", role="operator",
                            link=url, expires_hours=72)
    assert url in mail.body


def test_a_link_is_used_once_even_when_two_requests_race(eng):
    link_cases.a_link_is_used_once_even_when_two_requests_race(eng)
