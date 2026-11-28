"""An employee's sign-in costs one password hash whatever the account's state (Phase 7a,
the login timing fix with design call N9's marker - the backend's _check_password,
audit M14 / its FX19).

Only an account whose stored password is a real hash can be signed in to. Every other
case - an unknown address, a password set aside by its owner ("This wasn't me" stores
security.RESET_BY_OWNER), anything else that is no hash, a wrong password, a password
too long to be one - costs exactly one password hash and gets the same 401, so neither
the timing nor the text says which accounts exist or what state they are in. An
oversized password is not even normalised (bounded work), as in the backend.
"""
import hashlib

import pytest

import app.db as dbm
import app.routes_employee as routes_employee
from app import models as m
from app import security
from app.accounts.passwords import MAX_LENGTH
from app.tests.accounts import PASSWORD, make_employee

LOGIN = "/api/portal/auth/login"
REFUSED = {"detail": "incorrect email or password"}


def _stored(user_id, value):
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, user_id).password_hash = value
        db.commit()


def _departed(user_id):
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, user_id).status = m.STATUS_DEPARTED
        db.commit()


@pytest.fixture
def hashes(monkeypatch):
    calls = []
    real = hashlib.pbkdf2_hmac
    monkeypatch.setattr(security.hashlib, "pbkdf2_hmac", lambda *a, **k: calls.append(1) or real(*a, **k))
    return calls


@pytest.fixture
def people(fake_pa):
    ids = {name: make_employee(fake_pa, f"{name}@acme.test") for name in
           ("ann", "reset", "blank", "locked", "gone")}
    _stored(ids["reset"], security.RESET_BY_OWNER)
    _stored(ids["blank"], "")
    _stored(ids["locked"], "!locked-by-downgrade")
    _departed(ids["gone"])
    return ids


@pytest.mark.parametrize("email, password", [
    ("nobody@acme.test", PASSWORD),                     # no such account
    ("ann@acme.test", "Wrong-Pass-1234"),               # a wrong password
    ("reset@acme.test", PASSWORD),                      # set aside by its owner (N9): the old one typed
    ("reset@acme.test", security.RESET_BY_OWNER),       # ... or the marker itself
    ("blank@acme.test", ""),                            # no password at all
    ("blank@acme.test", PASSWORD),
    ("locked@acme.test", PASSWORD),                     # any other lock
    ("gone@acme.test", "Wrong-Pass-1234"),              # left the organisation, a wrong password
    ("ann@acme.test", "x" * (4 * MAX_LENGTH + 1)),      # too long to be a password
])
def test_every_refusal_costs_one_hash_and_says_the_same(client, people, hashes, email, password):
    r = client.post(LOGIN, json={"email": email, "password": password})
    assert (r.status_code, r.json()) == (401, REFUSED)
    assert hashes == [1], (email, len(hashes))


def test_a_right_password_costs_one_hash_too(client, people, hashes):
    assert client.post(LOGIN, json={"email": "ann@acme.test", "password": PASSWORD}).status_code == 200
    assert hashes == [1]


def test_a_departed_account_with_its_password_is_told_it_is_closed(client, people, hashes):
    """Only whoever knows the password learns that (as before Phase 7a) - at the same cost."""
    r = client.post(LOGIN, json={"email": "gone@acme.test", "password": PASSWORD})
    assert r.status_code == 403 and "closed" in r.json()["detail"]
    assert hashes == [1]


def test_a_password_set_aside_by_its_owner_opens_nothing(client, people):
    for password in (PASSWORD, security.RESET_BY_OWNER, ""):
        r = client.post(LOGIN, json={"email": "reset@acme.test", "password": password})
        assert (r.status_code, r.json()) == (401, REFUSED)
    with dbm.SessionLocal() as db:
        assert db.query(m.PortalSession).filter_by(subject=people["reset"]).count() == 0


def test_an_oversized_password_is_not_normalised(client, people, monkeypatch):
    seen = []
    real = routes_employee.normalise
    monkeypatch.setattr(routes_employee, "normalise", lambda value: seen.append(len(value)) or real(value))
    client.post(LOGIN, json={"email": "ann@acme.test", "password": "x" * 100_000})
    assert all(length <= 4 * MAX_LENGTH for length in seen)


def test_a_longer_spelling_of_a_long_password_still_signs_in(client, fake_pa):
    """The bound is on what is TYPED - four times the longest password: a
    spelling that normalises to the password (here each "e" + a combining
    accent, which NFKC makes one letter) may be longer than the password."""
    make_employee(fake_pa, "long@acme.test", password="é" * MAX_LENGTH)
    typed = "é" * MAX_LENGTH                       # twice as long as typed
    assert client.post(LOGIN, json={"email": "long@acme.test", "password": typed}).status_code == 200


def test_an_empty_or_oversized_password_never_opens_an_account_whose_password_is_empty(client, fake_pa):
    """An account made before 5c keeps whatever its creator typed - even
    nothing: an empty password, or one too long (taken as empty), is no
    password at all."""
    make_employee(fake_pa, "empty@acme.test", password="")
    for typed in ("", "x" * (4 * MAX_LENGTH + 1)):
        r = client.post(LOGIN, json={"email": "empty@acme.test", "password": typed})
        assert (r.status_code, r.json()) == (401, REFUSED)


@pytest.mark.usefixtures("own_outbox")               # its confirmation email: the test's own outbox (FX115)
def test_an_account_made_before_5c_is_matched_as_its_creator_typed_it(client, fake_pa):
    """Its password was never put in the normal form (NFKC): a full-width
    spelling is its own password - the plain one is not."""
    wide = "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in PASSWORD)
    uid = make_employee(fake_pa, "old@acme.test", password=wide)
    with dbm.SessionLocal() as db:
        db.get(m.PortalUser, uid).confirmed_at = None
        db.commit()
    assert client.post(LOGIN, json={"email": "old@acme.test", "password": PASSWORD}).status_code == 401
    r = client.post(LOGIN, json={"email": "old@acme.test", "password": wide})
    assert r.status_code == 403 and "confirm" in r.json()["detail"]        # the right password
    from app.accounts import signup
    from app.mail import mailer
    assert signup.wait_until_done(10) and mailer.wait_until_sent(10)


def test_the_marker_is_no_password_hash():
    assert not security.is_password_hash(security.RESET_BY_OWNER)
    assert not security.is_password_hash("") and not security.is_password_hash(None)
    assert security.is_password_hash(security.hash_password("Kettle-Harbor-Violet-93"))
