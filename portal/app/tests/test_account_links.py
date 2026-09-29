"""The portal's single-use, expiring account links (Phase 5c): activation,
address confirmation and reset - the backend's design (app/accounts/links.py
there), keyed by the ADDRESS a link was sent to."""
import hashlib
import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

import app.db as dbm
from app import models as m
from app.accounts import links
from app.config import settings

T0 = datetime(2026, 9, 29, 12, 0, tzinfo=timezone.utc)
ANN = "ann@acme.test"


@pytest.fixture
def db():
    s = dbm.SessionLocal()
    yield s
    s.close()


def _user(db, email=ANN):
    u = m.PortalUser(email=email, full_name="Ann A", password_hash="x")
    db.add(u)
    db.commit()
    return u


def test_a_link_is_a_random_token_the_database_keeps_only_the_hash_of(db):
    token, link = links.issue(db, " Ann@Acme.test ", m.LINK_ACTIVATION, now=T0)
    db.commit()
    assert len(token) == 43 and set(token) <= set(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    assert link.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert link.email == ANN and link.purpose == m.LINK_ACTIVATION and link.user_id is None
    row = db.execute(select(m.AccountLink)).scalar_one()
    assert token not in " ".join(str(getattr(row, c.name)) for c in m.AccountLink.__table__.c)
    other, _ = links.issue(db, ANN, m.LINK_ACTIVATION, now=T0)
    assert other != token


@pytest.mark.parametrize("purpose,hours", [(m.LINK_ACTIVATION, 72), (m.LINK_CONFIRM, 24),
                                           (m.LINK_RESET, 1)])
def test_each_purpose_has_its_expiry(db, purpose, hours):
    user = _user(db)
    _, link = links.issue(db, ANN, purpose, user_id=user.id, now=T0)
    assert link.expires_at == T0 + timedelta(hours=hours) and link.user_id == user.id


def test_an_unknown_purpose_is_refused(db):
    with pytest.raises(ValueError):
        links.issue(db, ANN, "setup", now=T0)


def test_the_link_opens_the_portal_with_the_token_in_the_fragment(monkeypatch):
    monkeypatch.setattr(settings, "PORTAL_URL", "https://portal.acme.test/")
    assert links.url("t" * 43) == "https://portal.acme.test/#link=" + "t" * 43


def test_finding_a_link_does_not_use_it_using_it_does(db):
    token, _ = links.issue(db, ANN, m.LINK_ACTIVATION, now=T0)
    db.commit()
    assert links.find(db, token, now=T0).email == ANN
    assert links.find(db, token, now=T0).email == ANN
    used = links.consume(db, token, now=T0 + timedelta(minutes=5))
    db.commit()
    assert used.used_at == T0 + timedelta(minutes=5)
    for step in (links.find, links.consume):
        with pytest.raises(links.LinkInvalid):
            step(db, token, now=T0 + timedelta(minutes=6))


def test_an_expired_link_cannot_be_used(db):
    token, link = links.issue(db, ANN, m.LINK_RESET, now=T0)
    db.commit()
    assert links.find(db, token, now=link.expires_at - timedelta(seconds=1))
    for step in (links.find, links.consume):
        with pytest.raises(links.LinkInvalid):
            step(db, token, now=link.expires_at)


def test_a_link_works_only_for_its_purpose(db):
    token, _ = links.issue(db, ANN, m.LINK_RESET, now=T0)
    db.commit()
    with pytest.raises(links.LinkInvalid):
        links.find(db, token, [m.LINK_ACTIVATION, m.LINK_CONFIRM], now=T0)
    with pytest.raises(links.LinkInvalid):
        links.consume(db, token, [m.LINK_ACTIVATION], now=T0)
    assert links.consume(db, token, [m.LINK_RESET], now=T0)


class _NoDatabase:
    def execute(self, *a, **k):
        raise AssertionError("a malformed token must be refused before any query")


@pytest.mark.parametrize("token", [None, 42, "", "a" * 42, "a" * 44, "a" * 42 + "+",
                                   "a" * 42 + "=", "a" * 42 + "\n", " " + "a" * 42])
def test_a_malformed_token_is_refused_before_any_query(token):
    for step in (links.find, links.consume):
        with pytest.raises(links.LinkInvalid):
            step(_NoDatabase(), token, now=T0)


def test_every_unusable_link_gets_the_same_answer(db):
    used, _ = links.issue(db, ANN, m.LINK_RESET, now=T0)
    old, _ = links.issue(db, ANN, m.LINK_RESET, now=T0 - timedelta(hours=2))
    ended, _ = links.issue(db, "bob@acme.test", m.LINK_RESET, now=T0)
    db.commit()
    links.consume(db, used, now=T0)
    links.revoke(db, "bob@acme.test", now=T0)
    db.commit()
    answers = set()
    for token in (used, old, ended, "x" * 43, "not a token"):
        with pytest.raises(links.LinkInvalid) as caught:
            links.find(db, token, now=T0)
        answers.add(str(caught.value))
    assert len(answers) == 1 and "Ask for a new one" in answers.pop()


def test_ending_links_touches_only_that_address_and_unused_links(db):
    a1, _ = links.issue(db, ANN, m.LINK_ACTIVATION, now=T0)
    a2, _ = links.issue(db, ANN, m.LINK_RESET, now=T0)
    used, _ = links.issue(db, ANN, m.LINK_RESET, now=T0)
    bob, _ = links.issue(db, "bob@acme.test", m.LINK_ACTIVATION, now=T0)
    db.commit()
    links.consume(db, used, now=T0)
    assert links.revoke(db, "ANN@acme.test", m.LINK_RESET, now=T0) == 1   # a2 only
    assert links.find(db, a1, now=T0)
    assert links.revoke(db, ANN, now=T0) == 1                              # a1
    db.commit()
    for token in (a1, a2):
        with pytest.raises(links.LinkInvalid):
            links.find(db, token, now=T0)
    assert links.find(db, bob, now=T0)
    assert db.execute(select(m.AccountLink).where(
        m.AccountLink.used_at.is_not(None))).scalar_one().revoked_at is None


def test_older_than_ends_only_strictly_older_links(db):
    older, _ = links.issue(db, ANN, m.LINK_RESET, now=T0 - timedelta(seconds=1))
    same, row = links.issue(db, ANN, m.LINK_RESET, now=T0)
    newer, _ = links.issue(db, ANN, m.LINK_RESET, now=T0 + timedelta(seconds=1))
    db.commit()
    assert links.revoke(db, ANN, m.LINK_RESET, now=T0, older_than=row.created_at) == 1
    with pytest.raises(links.LinkInvalid):
        links.find(db, older, now=T0)
    assert links.find(db, same, now=T0) and links.find(db, newer, now=T0)


def test_issuing_a_link_ends_no_other_link(db):
    """Self-service links (sign-up, forgot, confirm) never end the others:
    anyone may ask for them, so asking must not cancel a link already in
    the person's mailbox. Using a link is what ends the rest (the routes)."""
    first, _ = links.issue(db, ANN, m.LINK_ACTIVATION, now=T0)
    links.issue(db, ANN, m.LINK_ACTIVATION, now=T0 + timedelta(minutes=1))
    links.issue(db, ANN, m.LINK_RESET, now=T0 + timedelta(minutes=2))
    db.commit()
    assert links.find(db, first, now=T0 + timedelta(minutes=3))


def test_a_rolled_back_use_leaves_the_link_usable(db):
    token, _ = links.issue(db, ANN, m.LINK_RESET, now=T0)
    db.commit()
    links.consume(db, token, now=T0)
    db.rollback()
    assert links.find(db, token, now=T0)


def test_links_made_recently_are_counted_per_address(db):
    for minutes in (0, 20, 50):
        links.issue(db, ANN, m.LINK_RESET, now=T0 + timedelta(minutes=minutes))
    links.issue(db, ANN, m.LINK_ACTIVATION, now=T0 + timedelta(minutes=55))
    links.issue(db, "bob@acme.test", m.LINK_RESET, now=T0 + timedelta(minutes=55))
    db.commit()
    since = T0 + timedelta(minutes=60) - timedelta(hours=1)
    assert links.recent(db, "ANN@acme.test", since=since) == 4
    assert links.recent(db, ANN, since=since + timedelta(minutes=1)) == 3


def test_two_uses_of_one_link_at_once_one_wins(tmp_path):
    """The guarded UPDATE: the second request waits for the first one's
    write, then finds the link used. Deterministic: the first use holds its
    transaction open while the second starts."""
    engine = create_engine(f"sqlite:///{tmp_path / 'race.db'}", future=True,
                           connect_args={"check_same_thread": False, "timeout": 10})
    dbm.Base.metadata.create_all(engine)
    make = sessionmaker(bind=engine, future=True)
    with make() as s:
        token, _ = links.issue(s, ANN, m.LINK_ACTIVATION, now=T0)
        s.commit()
    first, second = make(), make()
    outcome = {}

    def other_request():
        try:
            links.consume(second, token, now=T0)
            second.commit()
            outcome["second"] = "used"
        except links.LinkInvalid:
            second.rollback()
            outcome["second"] = "refused"

    links.consume(first, token, now=T0)          # holds the write, not committed
    t = threading.Thread(target=other_request)
    t.start()
    t.join(0.5)
    assert t.is_alive()                          # waiting for the first request
    first.commit()
    t.join(10)
    assert outcome == {"second": "refused"}
    first.close()
    second.close()
    engine.dispose()
