"""FX49 (Phase 7b review: the React review's R5; the manager's N503; design
call N516): the setting's answer says whether THIS save changed it -
`changed: true` only in the answer to a PUT that wrote the setting (and told
the other administrators); false for a PUT that changed nothing and in every
GET. Before, the console inferred "Saved. The other administrators are told
by email." from a changed `updated_at` - also when another administrator had
just saved the same setting and this save wrote nothing and told nobody. The
console's half (agent C1) says it from this field."""
from __future__ import annotations

from app.main import app
from app.tests import test_sign_in_countries as page
from app.tests.accounts import sent_mail
from app.tests.test_sign_in_countries import ALERT, FR, Browser, _audit

clock, org, table = page.clock, page.org, page.table        # its fixtures
CHANGED = "PhishAwareness: the trusted sign-in countries of Northwind were changed"


def _told(person):
    from app.mail import mailer
    assert mailer.wait_until_sent()
    return [x for x in sent_mail(person["email"]) if x["subject"].startswith(CHANGED)]


def test_a_save_that_changes_the_setting_says_so(org, table, clock):
    r = Browser(org["boss"], FR).put(org["tid"], **ALERT)
    assert (r.status_code, r.json()["changed"]) == (200, True)
    assert len(_told(org["boss2"])) == 1


def test_the_same_save_again_changes_nothing_and_says_so(org, table, clock):
    boss = Browser(org["boss"], FR)
    boss.put(org["tid"], **ALERT)
    r = boss.put(org["tid"], **ALERT)
    assert (r.status_code, r.json()["changed"]) == (200, False)
    assert len(_told(org["boss2"])) == 1 and len(_audit("update_sign_in_countries")) == 1


def test_a_save_another_administrator_made_first_is_not_this_saves(org, table, clock):
    """R5's case: the page showed Alert; another administrator saved Block;
    this one, unaware, saved Block too - nothing was written, nobody told."""
    boss, boss2 = Browser(org["boss"], FR), Browser(org["boss2"], FR)
    boss.put(org["tid"], **ALERT)
    assert boss2.put(org["tid"], **{**ALERT, "mode": "block"}).json()["changed"] is True
    r = boss.put(org["tid"], **{**ALERT, "mode": "block"})
    assert (r.status_code, r.json()["changed"], r.json()["updated_by"]) == (200, False, org["boss2"]["email"])
    assert len(_audit("update_sign_in_countries")) == 2


def test_a_read_never_says_changed(org, table, clock):
    boss = Browser(org["boss"], FR)
    assert boss.get(org["tid"]).json()["changed"] is False              # no setting yet
    boss.put(org["tid"], **ALERT)
    assert boss.get(org["tid"]).json()["changed"] is False              # right after a save


def test_the_field_is_in_the_answers_description():
    props = app.openapi()["components"]["schemas"]["SignInCountriesOut"]["properties"]
    assert props["changed"]["type"] == "boolean"
