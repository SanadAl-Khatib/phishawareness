"""Two administrators save the address of the organisation's GoPhish, or of its LDAP server, at once (the
check of batch K, calls-3; design call N3983) - shared by test_two_addresses_saved_at_once.py and
test_postgres.py.

A name is looked up before its address is saved, and that can take seconds. The route had read the
organisation's row before the look-up and wrote by it after: another administrator's save meanwhile left the
one's address with the other's secret, which went there at once; or its secret was dropped as "for the address
before this one", which it was not. Now the row is read again after the look-up, under the organisation's lock
(tenancy.lock_roster), so of two saves the later one stands whole.

One of the two is paused, while its name is looked up or right before it writes; the other runs meanwhile
until it ends or waits at a lock (campaign_delete_race_cases.at_once). Each case makes its own
organisation.

A call then reads the address and the secret, and it read them one after the other: a save between the two
sent the new address's secret to the address before it. GitHub's Postgres job found it (23 December); both
are read in one statement now (outbound.before_call; N4040), and SENT pauses the first request before each
statement it runs after its commit."""
from __future__ import annotations

import ipaddress
import uuid
from contextlib import contextmanager
from unittest import mock

from sqlalchemy import event

import app.db.base as base
from app.config import settings
from app.db import models as m
from app.integrations import gophish_sync, outbound
from app.tests.campaign_delete_race_cases import _client, at_once
from app.tests.local_run_draft_race_cases import _before
from app.tests.local_runs import signed_in

GP, LDAP = "gophish", "ldap"
FORMS = (GP, LDAP)
# the form's address and secret, their columns, the scheme
_NAMES = {GP: ("base_url", "api_key", m.Tenant.gophish_base_url, m.Tenant.gophish_api_key, "https"),
          LDAP: ("uri", "bind_password", m.Tenant.ldap_uri, m.Tenant.ldap_bind_password, "ldaps")}


class Org:
    """An organisation whose GoPhish or LDAP address is x, saved with the secret "of x"; its administrator."""

    def __init__(self, form: str):
        self.form = form
        self.field, self.secret_field, self.column, self.secret_column, self.scheme = _NAMES[form]
        with base.SessionLocal() as s:
            t = m.Tenant(name=f"Two saves {uuid.uuid4().hex[:6]}",
                         **{self.column.key: self.at("x"), self.secret_column.key: "of x"})
            s.add(t)
            s.commit()
            self.tid = t.id
        self.auth, _ = signed_in(self.tid, "org_admin")
        self.sent = []          # what GoPhish was sent: [(address, key)]

    def at(self, host: str) -> str:
        return f"{self.scheme}://{host}.corp.test"

    def save(self, host: str, secret: str | None = None) -> tuple:
        """The form saved: its status code, and what it says is wrong."""
        body = {self.field: self.at(host), **({self.secret_field: secret} if secret else {})}
        r = _client().post(f"/api/v1/tenants/{self.tid}/manage/integration/{self.form}/config",
                           headers=self.auth, json=body)
        return r.status_code, r.json().get("error")

    def both(self, first, second, *pause) -> tuple:
        """at_once, with every name of corp.test looked up and GoPhish noting what it is sent."""
        def get(url, key, path, verify, **_):
            self.sent.append((url, key))
            return {"campaigns": []}
        with (mock.patch.object(settings, "INTEGRATION_HOST_ALLOWLIST", ".corp.test"),
              mock.patch.object(outbound, "_addresses", _names),
              mock.patch.object(gophish_sync, "_get", get)):
            return at_once(first, second, *pause)

    def stands(self, host: str, secret: str | None) -> None:
        """This address is saved with this secret, and no secret ever went to another's address."""
        with base.SessionLocal() as s:
            kept = s.query(self.column, self.secret_column).filter(m.Tenant.id == self.tid).one()
            rows = s.query(m.AuditLog.detail).filter_by(tenant_id=self.tid, action=f"set_{self.form}_config")
            told = [row.detail[self.field] for row in rows]
        assert tuple(kept) == (self.at(host), secret), kept
        assert set(self.sent) <= {(self.at("x"), "new of x"), (self.at("y"), "of y")}, self.sent
        assert len(told) == 2, told


def _nth_after(n: int):
    """A pause for at_once: right before the `n`-th statement that follows the first one named."""
    @contextmanager
    def pause(prefix: str, act):
        done, since = [], []

        def hook(conn, cursor, statement, parameters, context, executemany):
            if done:
                return
            if since:
                since.append(statement)
            elif statement.lstrip().startswith(prefix):
                since.append(prefix)
            if len(since) == n + 1:
                done.append(True)
                act()
        event.listen(base.engine, "before_cursor_execute", hook)
        try:
            yield done
        finally:
            event.remove(base.engine, "before_cursor_execute", hook)
    return pause


def _names(host: str) -> set:
    return {ipaddress.ip_address("10.1.2.3")}


@contextmanager
def _while_looked_up(_, act):
    """`act()` once, while the first request's name is looked up."""
    done: list = []

    def names(host):
        if not done:
            done.append(True)
            act()
        return _names(host)
    with mock.patch.object(outbound, "_addresses", names):
        yield done


def the_later_save_stands_whole(form: str):
    """The first saves x, the address on record, with a new secret; the second y with its own while x is
    looked up. The first ends last: x with x's secret."""
    org = Org(form)
    answers = org.both(lambda: org.save("x", "new of x"), lambda: org.save("y", "of y"), "", _while_looked_up)
    assert answers == ((200, None), (200, None)), answers
    org.stands("x", "new of x")


def a_secret_saved_for_the_same_address_meanwhile_is_kept(form: str):
    """Both move to y, and the first has no secret for it. The second's was saved for y: it is kept."""
    org = Org(form)
    answers = org.both(lambda: org.save("y"), lambda: org.save("y", "of y"), "", _while_looked_up)
    assert answers == ((200, None), (200, None)), answers
    org.stands("y", "of y")


def a_save_about_to_be_written_is_waited_for(form: str):
    """The second comes when the first has read the row again and is about to write: it waits, and stands."""
    org = Org(form)
    answers = org.both(lambda: org.save("x", "new of x"), lambda: org.save("y", "of y"),
                       f"UPDATE tenants SET {form}", _before)
    assert answers == ((200, None), (200, None)), answers
    org.stands("y", "of y")


def a_secret_about_to_be_written_for_the_same_address_is_kept(form: str):
    """As above, and both move to y: the second, without a secret, reads the row once it holds it."""
    org = Org(form)
    answers = org.both(lambda: org.save("y", "of y"), lambda: org.save("y"), f"UPDATE tenants SET {form}",
                       _before)
    assert answers == ((200, None), (200, None)), answers
    org.stands("y", "of y")


def what_a_call_needs_is_of_one_moment(form: str):
    """The request has read the row, and another save ends before it calls: the address and the secret are
    both the new ones, never one of each."""
    org = Org(form)
    with base.SessionLocal() as s, base.SessionLocal() as other:
        t = s.get(m.Tenant, org.tid)
        assert getattr(t, org.column.key) == org.at("x")
        moved = other.get(m.Tenant, org.tid)
        setattr(moved, org.column.key, org.at("y"))
        setattr(moved, org.secret_column.key, "of y")
        other.commit()
        caller = outbound.before_call(s, t, org.secret_column.key)
    got = getattr(caller, org.column.key), getattr(caller, org.secret_column.key)
    assert got == (org.at("y"), "of y"), got


CASES = [the_later_save_stands_whole, a_secret_saved_for_the_same_address_meanwhile_is_kept,
         a_save_about_to_be_written_is_waited_for, a_secret_about_to_be_written_for_the_same_address_is_kept,
         what_a_call_needs_is_of_one_moment]


def a_save_after_the_commit_sends_no_secret_elsewhere(n: int):
    """The first has saved x and goes on to its connection test; the second saves y and its key right before
    the `n`-th statement after that. GoPhish at x is never sent the key of y."""
    org = Org(GP)
    answers = org.both(lambda: org.save("x", "new of x"), lambda: org.save("y", "of y"),
                       f"INSERT INTO {m.AuditLog.__tablename__}", _nth_after(n))
    assert answers == ((200, None), (200, None)), answers
    org.stands("y", "of y")


def two_entra_saves_at_once_leave_no_mixture():
    """The first keeps the directory on record and changes the client and its secret; the second moves to
    another directory with its own while the first is about to write. It waits, and stands whole (N4043)."""
    with base.SessionLocal() as s:
        t = m.Tenant(name=f"Two saves {uuid.uuid4().hex[:6]}", entra_tenant_id="one.example",
                     entra_client_id="app-1", entra_client_secret="s-1")
        s.add(t)
        s.commit()
        tid = t.id
    auth, _ = signed_in(tid, "org_admin")

    def save(directory, n):
        return _client().post(f"/api/v1/tenants/{tid}/manage/integration/entra/config", headers=auth, json={
            "tenant_id": directory, "client_id": f"app-{n}", "client_secret": f"s-{n}"}).status_code
    assert at_once(lambda: save("one.example", 2), lambda: save("two.example", 3),
                   "UPDATE tenants SET entra") == (200, 200)
    with base.SessionLocal() as s:
        t = s.get(m.Tenant, tid)
        got = t.entra_tenant_id, t.entra_client_id, t.entra_client_secret
    assert got == ("two.example", "app-3", "s-3"), got


SENT = (1, 2, 3)        # the row read again, whether a key is set, what the call needs
