"""Account-link checks that run on SQLite (test_account_links.py) and on
Postgres (test_postgres.py) alike. Each takes an engine on a database that is
already at head."""
import threading

from sqlalchemy.orm import Session

from app.accounts import links
from app.db import models as m


def _user(session, email):
    tenant = m.Tenant(name="Acme")
    session.add(tenant)
    session.flush()
    user = m.User(tenant_id=tenant.id, email=email, role=m.UserRole.operator)
    session.add(user)
    session.flush()
    return user


def a_link_is_used_once_even_when_two_requests_race(eng, email="race@acme.test"):
    """Two sessions consume the same link at the same moment: B starts while
    A's use is not yet committed and waits for A's write lock. Exactly one may
    win - a read-then-write implementation (B reads "unused" before A commits,
    then writes after it) lets both through."""
    with Session(eng) as s:
        token, _ = links.issue(s, _user(s, email), m.LinkPurpose.invite, created_by="test")
        s.commit()
    a, b = Session(eng), Session(eng)
    outcome = {}
    b_started = threading.Event()

    def second():
        b_started.set()
        try:
            links.consume(b, token)
            outcome["b"] = "used"
            b.commit()
        except links.LinkInvalid:
            outcome["b"] = "refused"
            b.rollback()
        except Exception as exc:                 # reported by the assert below
            outcome["b"] = f"error: {type(exc).__name__}"
            b.rollback()

    try:
        links.consume(a, token)                  # A holds its write, not committed yet
        worker = threading.Thread(target=second)
        worker.start()
        b_started.wait(5)
        worker.join(0.5)                         # B is now waiting behind A
        a.commit()
        worker.join(30)
        assert not worker.is_alive(), "the second request never finished"
        assert outcome == {"b": "refused"}, f"the second request: {outcome or 'raised'}"
    finally:
        a.close()
        b.close()
