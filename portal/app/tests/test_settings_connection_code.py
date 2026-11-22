"""P10 (6c review S1): changing the portal's PhishAwareness connection in
Settings - its URL, organisation or service token - needs the
administrator's own code, checked by the PhishAwareness the session came
from. Admin sign-in goes where the connection points: an admin session left
open or stolen must not repoint it at a server of its own (and, after the
minute between checks, sign in through it as anyone). The escalation policy,
and the connection sent back as it is (the form sends it with every save),
need no code.
"""
import pytest

import app.db as dbm
from app import models as m
from app import pa_client as pa
from app.config import settings
from app.routes_admin import CONNECTION_CODE, CONNECTION_UNAVAILABLE, NOT_YOUR_ORGANISATION
from app.tests.accounts import admin_sign_in
from app.tests.conftest import auth

SETTINGS = "/api/portal/admin/settings"
ADMIN = "boss@acme.test"
EVIL = "https://evil.example.test"


def _admin(client, fake_pa, role="org_admin"):
    fake_pa.roles[ADMIN] = role
    return auth(admin_sign_in(client, ADMIN)["session"])


def _stored():
    with dbm.SessionLocal() as db:
        s = db.query(m.Setting).first()
        return (s.pa_base_url, s.pa_tenant_id, s.pa_service_token, s.inperson_after_days)


def _save(client, h, **change):
    """What the Settings form sends: the connection as shown, the policy -
    and the change."""
    shown = client.get(SETTINGS, headers=h).json()
    body = {"pa_base_url": shown["pa_base_url"], "pa_tenant_id": shown["pa_tenant_id"],
            "onboarding_floor": shown["onboarding_floor"],
            "inperson_after_days": shown["inperson_after_days"]}
    return client.put(SETTINGS, json={**body, **change}, headers=h)


def test_the_policy_and_the_connection_as_it_is_need_no_code(client, fake_pa):
    h = _admin(client, fake_pa)
    shown = client.get(SETTINGS, headers=h).json()["pa_base_url"]
    r = _save(client, h, inperson_after_days=37, pa_base_url=f" {shown}/ ")     # the same, as typed
    assert r.status_code == 200, r.text
    assert r.json()["inperson_after_days"] == 37
    assert fake_pa.step_ups == []


@pytest.mark.parametrize("change", [{"pa_base_url": EVIL}, {"pa_service_token": "another-token"}])
def test_a_connection_change_without_a_code_is_refused_and_changes_nothing(client, fake_pa, change):
    h = _admin(client, fake_pa)
    before = _stored()
    r = _save(client, h, inperson_after_days=37, **change)
    assert (r.status_code, r.json()["code"], r.json()["detail"]) == (403, "code_needed", CONNECTION_CODE)
    assert fake_pa.step_ups == []
    assert _stored() == before                                  # the policy in the same save neither


def test_with_the_admins_own_code_the_connection_changes(client, fake_pa):
    h = _admin(client, fake_pa)
    own = client.get(SETTINGS, headers=h).json()["pa_base_url"]
    r = _save(client, h, pa_service_token="new-service-token", code=" 123456 ")
    assert r.status_code == 200, r.text
    assert fake_pa.step_ups == [(fake_pa.last_token, "123456", None)]
    assert fake_pa.step_up_ats == ["connection"]
    assert fake_pa.step_up_bases == [own]                       # the session's own PhishAwareness
    assert _stored()[2] == "new-service-token"


def test_a_field_not_sent_keeps_what_was_saved_while_phishawareness_answered(
        client, fake_pa, monkeypatch):
    """The save lands on the settings as they are after the answer: the
    service token, left blank in the form, keeps a token another admin saved
    meanwhile."""
    h = _admin(client, fake_pa)
    asked = pa.portal_step_up

    def rotated_meanwhile(*args, **kwargs):
        asked(*args, **kwargs)
        with dbm.SessionLocal() as db:
            db.query(m.Setting).first().pa_service_token = "rotated-meanwhile"
            db.commit()
    monkeypatch.setattr(pa, "portal_step_up", rotated_meanwhile)
    assert _save(client, h, pa_base_url="https://pa2.acme.test", code="123456").status_code == 200
    assert (_stored()[0], _stored()[2]) == ("https://pa2.acme.test", "rotated-meanwhile")


def test_a_wrong_code_changes_nothing(client, fake_pa):
    h = _admin(client, fake_pa)
    before = _stored()
    r = _save(client, h, pa_base_url=EVIL, code="000000")
    assert (r.status_code, r.json()["code"]) == (403, "wrong_code")
    assert _stored() == before


def test_no_answer_from_phishawareness_changes_nothing(client, fake_pa):
    h = _admin(client, fake_pa)
    before = _stored()
    fake_pa.step_up_refusal = pa.PAUnavailable("PhishAwareness is unavailable")
    r = _save(client, h, pa_base_url=EVIL, code="123456")
    assert (r.status_code, r.json()["detail"]) == (503, CONNECTION_UNAVAILABLE)
    assert _stored() == before


def test_the_admins_role_is_checked_now_not_within_the_minute(client, fake_pa):
    """An admin made an operator in PhishAwareness a moment ago may not change
    the connection, code or not (acting_org_admin's check, as the reset's)."""
    h = _admin(client, fake_pa)
    before = _stored()
    fake_pa.sessions[fake_pa.last_token]["role"] = "operator"
    r = _save(client, h, pa_base_url=EVIL, code="123456")
    assert r.status_code == 403
    assert fake_pa.step_ups == [] and _stored() == before


# --- P14 (6c Gate 2): an organisation administrator's own organisation only ---------
@pytest.mark.parametrize("code", [None, "123456"])
def test_an_org_admin_may_set_only_their_own_organisation_as_the_tenant(client, fake_pa, code):
    """Another organisation's tenant ID binds the portal there and signs every one
    of this organisation's administrators out (found in the 6c browser check).
    Refused before a code is asked for or spent."""
    h = _admin(client, fake_pa)
    before = _stored()
    r = _save(client, h, pa_tenant_id="T-other", **({"code": code} if code else {}))
    assert (r.status_code, r.json()["detail"]) == (403, NOT_YOUR_ORGANISATION.format(tenant="T1"))
    assert fake_pa.step_ups == [] and _stored() == before


def test_an_org_admin_may_not_unbind_the_portal_either(client, fake_pa, monkeypatch):
    """An empty tenant ID falls back to the boot value - none here: an unbound
    portal, claimed by the next organisation whose administrator signs in."""
    monkeypatch.setattr(settings, "PA_TENANT_ID", "")
    h = _admin(client, fake_pa)
    before = _stored()
    r = _save(client, h, pa_tenant_id="", code="123456")
    assert (r.status_code, r.json()["detail"]) == (403, NOT_YOUR_ORGANISATION.format(tenant="T1"))
    assert fake_pa.step_ups == [] and _stored() == before


def test_an_org_admin_keeps_their_own_tenant_as_typed(client, fake_pa):
    h = _admin(client, fake_pa)
    assert _save(client, h, pa_tenant_id=" T1 ", inperson_after_days=37).status_code == 200
    assert fake_pa.step_ups == []


def test_a_super_administrator_may_set_another_organisation(client, fake_pa):
    fake_pa.tenants[ADMIN] = None
    h = _admin(client, fake_pa, role="super_admin")
    r = _save(client, h, pa_tenant_id="T-other", code="123456")
    assert r.status_code == 200, r.text
    assert fake_pa.step_up_ats == ["connection"]
    assert _stored()[1] == "T-other"


def test_the_role_p14_goes_by_is_the_one_phishawareness_says_now(client, fake_pa):
    """A super administrator made an organisation administrator a moment ago is
    held to their own organisation - acting_org_admin's check, not the
    session's last minute."""
    fake_pa.tenants[ADMIN] = None
    h = _admin(client, fake_pa, role="super_admin")
    fake_pa.sessions[fake_pa.last_token].update(role="org_admin", tenant_id="T1")
    r = _save(client, h, pa_tenant_id="T-other", code="123456")
    assert (r.status_code, r.json()["detail"]) == (403, NOT_YOUR_ORGANISATION.format(tenant="T1"))
    assert fake_pa.step_ups == []
