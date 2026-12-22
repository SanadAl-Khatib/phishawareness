"""The final security review's po-app-8: a policy or a lesson longer than the
portal keeps is refused, never cut short.

143,927 characters were answered with 200 and "Published", and the stored text
ended in the middle of a sentence - people agreed to a policy whose last rules
they had never seen.
"""
import pytest

import app.db as dbm
from app import models as m
from app.sanitize import MAX_HTML
from app.tests.accounts import admin_sign_in
from app.tests.conftest import auth

LAST = "<p>The last rule.</p>"


def _of_length(n: int) -> str:
    text = "<p>" + "a" * (n - len(LAST) - 7) + "</p>" + LAST
    assert len(text) == n
    return text


@pytest.fixture
def admin(client, fake_pa):
    return auth(admin_sign_in(client, "op@acme.test")["session"])


def _policy(client, admin, text):
    return client.post("/api/portal/admin/policies", headers=admin, json={
        "title": "Long", "body_html": text, "triggers_remediation": False})


def _module(client, admin, text):
    return client.post("/api/portal/admin/modules", headers=admin, json={
        "key": "long", "title": "Long", "lesson_html": text})


@pytest.mark.parametrize("send, table, text_of", [
    (_policy, m.Policy, lambda row: row.body_html), (_module, m.Module, lambda row: row.lesson_html)],
    ids=["a policy", "a lesson"])
def test_the_longest_text_is_kept_whole_and_one_character_more_is_refused(
        client, admin, send, table, text_of):
    def kept():
        with dbm.SessionLocal() as db:
            return [text_of(row) for row in db.query(table).filter_by(title="Long")]
    r = send(client, admin, _of_length(MAX_HTML + 1))
    assert (r.status_code, kept()) == (422, [])
    [problem] = r.json()["detail"]
    assert problem["loc"][-1] in ("body_html", "lesson_html") and "100000 characters" in problem["msg"]
    assert send(client, admin, _of_length(MAX_HTML)).status_code == 200
    assert kept() == [_of_length(MAX_HTML)]
