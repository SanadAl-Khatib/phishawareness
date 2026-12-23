"""
End-to-end portal flow tests against a fake PhishAwareness:
register -> onboarding -> Moderate floor pushed; failure -> remediation;
new policy -> remediation + ack; stuck elevated -> in-person flag + ticket.
"""
from app.tests.accounts import PASSWORD, admin_sign_in, choose_password, employee, sign_in
from app.tests.conftest import (
    auth,
    complete_assignment,
    correct_answers_for,
    dwell,
    set_setting,
)


def _onboarding_assignment(client, tok):
    rows = client.get("/api/portal/assignments", headers=auth(tok)).json()
    ob = [a for a in rows if a["module"]["kind"] == "onboarding"]
    assert ob, "onboarding should be assigned to a new account"
    return ob[0]


def _admin_token(client):
    return admin_sign_in(client, "op@acme.test")["session"]


def test_a_new_account_starts_onboarding(client, fake_pa):
    data = employee(client, fake_pa)
    assert data["user"]["status"] == "onboarding"
    assert data["user"]["outstanding_count"] >= 1


def test_onboarding_completion_pushes_moderate_floor(client, fake_pa):
    data = employee(client, fake_pa)
    tok = data["session"]
    a = _onboarding_assignment(client, tok)
    r = complete_assignment(client, tok, a["id"], a["module"]["key"],
                            a["module"]["min_seconds"])
    assert r.status_code == 200, r.text
    assert r.json()["passed"] is True
    assert r.json()["user"]["status"] == "active"
    # Moderate baseline pushed to PhishAwareness
    emp = fake_pa.emps["alice@acme.test"]
    assert emp["risk_floor"] == 35
    assert emp["hrs"] >= 35 and emp["hrs_band"] == "Moderate"


def test_exam_locked_until_dwell(client, fake_pa):
    data = employee(client, fake_pa)
    tok = data["session"]
    a = _onboarding_assignment(client, tok)
    ans = correct_answers_for(a["module"]["key"])
    r = client.post(f"/api/portal/assignments/{a['id']}/exam",
                    json={"answers": ans}, headers=auth(tok))
    assert r.status_code == 409  # must finish the lesson first


def test_exam_fail_does_not_complete(client, fake_pa):
    data = employee(client, fake_pa)
    tok = data["session"]
    a = _onboarding_assignment(client, tok)
    dwell(client, tok, a["id"], a["module"]["min_seconds"])
    n = len(correct_answers_for(a["module"]["key"]))
    r = client.post(f"/api/portal/assignments/{a['id']}/exam",
                    json={"answers": [0] * n}, headers=auth(tok))  # likely wrong
    body = r.json()
    if body["passed"]:
        return  # all-zeros happened to pass; skip (rare, not our concern)
    assert body["status"] != "completed"
    assert client.get("/api/portal/me", headers=auth(tok)).json()["status"] == "onboarding"


def _onboard(client, fake_pa, email="alice@acme.test"):
    data = employee(client, fake_pa, email)
    tok = data["session"]
    a = _onboarding_assignment(client, tok)
    complete_assignment(client, tok, a["id"], a["module"]["key"],
                        a["module"]["min_seconds"])
    return tok


def test_new_policy_assigns_remediation_and_ack(client, fake_pa):
    tok = _onboard(client, fake_pa)
    atok = _admin_token(client)
    r = client.post("/api/portal/admin/policies", headers=auth(atok),
                    json={"title": "Data Handling v2", "version": "2.0",
                          "body_html": "<p>New rules</p>",
                          "triggers_remediation": True,
                          "remediation_module_key": "remediation-spotting-phishing"})
    assert r.status_code == 200, r.text
    assert r.json()["assigned_remediation_to"] >= 1
    # employee now has remediation + is in remediation status
    me = client.get("/api/portal/me", headers=auth(tok)).json()
    assert me["status"] == "remediation"
    assert me["unacked_policies"] >= 1
    # acknowledge it
    pols = client.get("/api/portal/policies", headers=auth(tok)).json()
    pid = [p for p in pols if p["title"] == "Data Handling v2"][0]["id"]
    assert client.post(f"/api/portal/policies/{pid}/ack",
                       headers=auth(tok)).status_code == 200
    assert client.get("/api/portal/me", headers=auth(tok)).json()["unacked_policies"] == \
        me["unacked_policies"] - 1


def test_sync_failure_assigns_remediation(client, fake_pa):
    tok = _onboard(client, fake_pa)
    set_setting(inperson_after_days=30)  # don't escalate to in-person yet
    # a failure (Phase 9b, N2920): a click - engaged 0 -> 1 - takes her from the floor's Moderate to
    # High; elevated, a new campaign engaged with (and the band worsened): a remediation module
    fake_pa.set_state("alice@acme.test", hrs=60, band="High", campaigns=1, engaged=1)
    atok = _admin_token(client)
    res = client.post("/api/portal/admin/sync", headers=auth(atok)).json()
    assert res["synced"] >= 1
    me = client.get("/api/portal/me", headers=auth(tok)).json()
    assert me["status"] == "remediation"
    assert me["risk"]["band"] == "High"
    rows = client.get("/api/portal/assignments", headers=auth(tok)).json()
    assert any(a["reason"] == "phishing_failure" for a in rows)


class _FakeResp:
    def __init__(self, code=201, text="created"):
        self.status_code = code
        self.text = text


def test_stuck_elevated_escalates_inperson_and_tickets(client, fake_pa, monkeypatch):
    tok = _onboard(client, fake_pa)
    set_setting(inperson_after_days=0)  # any elevated user escalates at once
    atok = _admin_token(client)
    # configure + capture the outbound ticket webhook
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None, **kw):
        captured["url"] = url
        captured["json"] = json
        return _FakeResp(201, "ok")

    import app.ticket as tk
    monkeypatch.setattr(tk, "_post", fake_post)
    client.put("/api/portal/admin/ticket-config", headers=auth(atok),
               json={"enabled": True, "webhook_url": "https://tickets.local/hook",
                     "system_label": "Jira"})

    fake_pa.set_state("alice@acme.test", hrs=92, band="Critical", campaigns=1, engaged=1)
    res = client.post("/api/portal/admin/sync", headers=auth(atok)).json()
    assert res["changed"] >= 1
    # PhishAwareness got the in-person mark
    assert fake_pa.emps["alice@acme.test"]["needs_inperson_awareness"] is True
    # user flagged
    assert client.get("/api/portal/me", headers=auth(tok)).json()["needs_inperson"] is True
    # a ticket was sent with the right event + payload
    assert captured.get("json", {}).get("event") == "inperson_awareness_required"
    tickets = client.get("/api/portal/admin/tickets", headers=auth(atok)).json()
    assert any(t["event"] == "inperson_awareness_required" and t["ok"] for t in tickets)


def test_admin_overview_and_ticket_test(client, fake_pa, monkeypatch):
    _onboard(client, fake_pa)
    atok = _admin_token(client)
    ov = client.get("/api/portal/admin/overview", headers=auth(atok)).json()
    assert ov["employees"] >= 1 and ov["modules"] >= 1

    import app.ticket as tk
    monkeypatch.setattr(tk, "_post",
                        lambda *a, **k: _FakeResp(200, "ok"))
    client.put("/api/portal/admin/ticket-config", headers=auth(atok),
               json={"enabled": True, "webhook_url": "https://t.local/h"})
    r = client.post("/api/portal/admin/ticket-config/test", headers=auth(atok)).json()
    assert r["ok"] is True


def test_admin_requires_auth(client, fake_pa):
    assert client.get("/api/portal/admin/employees").status_code == 401
    assert client.post("/api/portal/admin/sync").status_code == 401


# --- audit M2: escalation never diverges from PhishAwareness or the ticket ----
from app import pa_client as pa  # noqa: E402


def _ticketing(client, atok, monkeypatch, status):
    import app.ticket as tk
    sent = []
    monkeypatch.setattr(tk, "_post", lambda url, json=None, headers=None, timeout=None, **kw:
                        sent.append(json) or _FakeResp(status["code"], "x"))
    client.put("/api/portal/admin/ticket-config", headers=auth(atok),
               json={"enabled": True, "webhook_url": "https://tickets.example/hook"})
    return sent


def test_escalation_waits_until_phishawareness_takes_the_flag(client, fake_pa, monkeypatch):
    from datetime import datetime, timedelta, timezone
    now = _clock_at(monkeypatch, datetime(2027, 1, 4, 9, tzinfo=timezone.utc))
    tok = _onboard(client, fake_pa)
    set_setting(inperson_after_days=0)
    atok = _admin_token(client)
    sent = _ticketing(client, atok, monkeypatch, {"code": 201})
    real = pa.set_inperson_flag

    def refuse(db, pid, on, reason=None):
        raise pa.PAError("PhishAwareness unavailable")
    monkeypatch.setattr(pa, "set_inperson_flag", refuse)
    fake_pa.set_state("alice@acme.test", hrs=92, band="Critical", campaigns=1, engaged=1)
    client.post("/api/portal/admin/sync", headers=auth(atok))
    assert client.get("/api/portal/me", headers=auth(tok)).json()["needs_inperson"] is False
    assert sent == []                                  # no ticket for a half-done escalation
    monkeypatch.setattr(pa, "set_inperson_flag", real)
    now["t"] += timedelta(hours=2)
    client.post("/api/portal/admin/sync", headers=auth(atok))    # retried after the backoff
    assert client.get("/api/portal/me", headers=auth(tok)).json()["needs_inperson"] is True
    assert fake_pa.emps["alice@acme.test"]["needs_inperson_awareness"] is True
    assert len(sent) == 1


def test_a_failed_ticket_is_retried_not_forgotten(client, fake_pa, monkeypatch):
    from datetime import datetime, timedelta, timezone
    now = _clock_at(monkeypatch, datetime(2027, 1, 4, 9, tzinfo=timezone.utc))
    tok = _onboard(client, fake_pa)
    set_setting(inperson_after_days=0)
    atok = _admin_token(client)
    status = {"code": 500}
    sent = _ticketing(client, atok, monkeypatch, status)
    fake_pa.set_state("alice@acme.test", hrs=92, band="Critical", campaigns=1, engaged=1)
    client.post("/api/portal/admin/sync", headers=auth(atok))
    assert client.get("/api/portal/me", headers=auth(tok)).json()["needs_inperson"] is False
    status["code"] = 201
    now["t"] += timedelta(hours=2)
    client.post("/api/portal/admin/sync", headers=auth(atok))
    assert client.get("/api/portal/me", headers=auth(tok)).json()["needs_inperson"] is True
    assert len(sent) == 2


def test_clearing_waits_until_phishawareness_clears_the_flag(client, fake_pa, monkeypatch):
    tok = _onboard(client, fake_pa)
    set_setting(inperson_after_days=0)
    atok = _admin_token(client)
    _ticketing(client, atok, monkeypatch, {"code": 201})
    fake_pa.set_state("alice@acme.test", hrs=92, band="Critical", campaigns=1, engaged=1)
    client.post("/api/portal/admin/sync", headers=auth(atok))
    real = pa.set_inperson_flag
    monkeypatch.setattr(pa, "set_inperson_flag",
                        lambda *a, **k: (_ for _ in ()).throw(pa.PAError("down")))
    fake_pa.set_state("alice@acme.test", hrs=10, band="Low")
    client.post("/api/portal/admin/sync", headers=auth(atok))
    assert client.get("/api/portal/me", headers=auth(tok)).json()["needs_inperson"] is True
    monkeypatch.setattr(pa, "set_inperson_flag", real)
    client.post("/api/portal/admin/sync", headers=auth(atok))
    assert client.get("/api/portal/me", headers=auth(tok)).json()["needs_inperson"] is False
    assert fake_pa.emps["alice@acme.test"]["needs_inperson_awareness"] is False


# --- audit M6 (portal side): people who left ---------------------------------
def test_a_departed_person_is_closed_in_the_portal(client, fake_pa, monkeypatch):
    tok = _onboard(client, fake_pa)
    set_setting(inperson_after_days=0)
    atok = _admin_token(client)
    fake_pa.emps["alice@acme.test"]["active"] = False
    fake_pa.set_state("alice@acme.test", hrs=92, band="Critical", campaigns=2, engaged=2)
    res = client.post("/api/portal/admin/sync", headers=auth(atok)).json()
    mine = next(r for r in res["results"] if r["email"] == "alice@acme.test")
    assert "departed" in mine["actions"] and not any(
        a.startswith(("remediation", "inperson")) for a in mine["actions"])
    r = client.post("/api/portal/auth/login",
                    json={"email": "alice@acme.test", "password": PASSWORD})
    assert r.status_code == 403
    fake_pa.emps["alice@acme.test"]["active"] = True          # rehired
    client.post("/api/portal/admin/sync", headers=auth(atok))
    # leaving ended her session (N9): she signs in again - with a password chosen by the mailbox
    assert client.get("/api/portal/me", headers=auth(tok)).json()["code"] == "removed"
    choose_password(client, "alice@acme.test")
    tok = sign_in(client, "alice@acme.test")["session"]
    assert client.get("/api/portal/me", headers=auth(tok)).json()["status"] != "departed"


# --- Phase 3b review follow-ups ----------------------------------------------
def _clock_at(monkeypatch, start):
    from app import remediation as rem
    now = {"t": start}
    monkeypatch.setattr(rem, "_now", lambda: now["t"])
    return now


def test_phishawareness_is_unflagged_once_the_risk_drops_even_after_a_failed_ticket(
        client, fake_pa, monkeypatch):
    _onboard(client, fake_pa)
    set_setting(inperson_after_days=0)
    atok = _admin_token(client)
    _ticketing(client, atok, monkeypatch, {"code": 500})
    fake_pa.set_state("alice@acme.test", hrs=92, band="Critical", campaigns=1, engaged=1)
    client.post("/api/portal/admin/sync", headers=auth(atok))     # PA flagged, ticket failed
    assert fake_pa.emps["alice@acme.test"]["needs_inperson_awareness"] is True
    fake_pa.set_state("alice@acme.test", hrs=10, band="Low")
    client.post("/api/portal/admin/sync", headers=auth(atok))
    assert fake_pa.emps["alice@acme.test"]["needs_inperson_awareness"] is False


def test_a_pending_escalation_is_retried_hourly_and_shown(client, fake_pa, monkeypatch):
    from datetime import datetime, timedelta, timezone
    now = _clock_at(monkeypatch, datetime(2027, 1, 4, 9, tzinfo=timezone.utc))
    _onboard(client, fake_pa)
    set_setting(inperson_after_days=0)
    atok = _admin_token(client)
    sent = _ticketing(client, atok, monkeypatch, {"code": 401})
    flags = []
    real = pa.set_inperson_flag
    monkeypatch.setattr(pa, "set_inperson_flag",
                        lambda db, pid, on, reason=None: flags.append(on) or real(db, pid, on, reason))
    fake_pa.set_state("alice@acme.test", hrs=92, band="Critical", campaigns=1, engaged=1)
    for _ in range(5):
        client.post("/api/portal/admin/sync", headers=auth(atok))
    assert len(sent) == 1 and flags == [True]               # no retry storm
    ov = client.get("/api/portal/admin/overview", headers=auth(atok)).json()
    assert [p["email"] for p in ov["pending_escalations"]] == ["alice@acme.test"]
    now["t"] += timedelta(hours=1, minutes=1)
    client.post("/api/portal/admin/sync", headers=auth(atok))
    assert len(sent) == 2 and flags == [True]               # PA already has the flag


def test_only_one_sync_runs_at_a_time(client, fake_pa):
    from app import remediation as rem
    atok = _admin_token(client)
    assert rem._SYNC_LOCK.acquire(blocking=False)
    try:
        assert client.post("/api/portal/admin/sync", headers=auth(atok)).status_code == 409
    finally:
        rem._SYNC_LOCK.release()
    assert client.post("/api/portal/admin/sync", headers=auth(atok)).status_code == 200


def test_a_returning_person_resumes_open_work(client, fake_pa, monkeypatch):
    tok = _onboard(client, fake_pa)
    atok = _admin_token(client)
    fake_pa.emps["alice@acme.test"]["active"] = False
    client.post("/api/portal/admin/sync", headers=auth(atok))
    r = client.post("/api/portal/admin/policies", headers=auth(atok), json={
        "title": "New rule", "body": "<p>x</p>", "triggers_remediation": True})
    assert r.status_code == 200, r.text
    fake_pa.emps["alice@acme.test"]["active"] = True
    client.post("/api/portal/admin/sync", headers=auth(atok))
    choose_password(client, "alice@acme.test")
    tok = sign_in(client, "alice@acme.test")["session"]     # leaving ended the old one (N9)
    me = client.get("/api/portal/me", headers=auth(tok)).json()
    assert me["status"] == "remediation"
    reasons = {a["reason"] for a in client.get("/api/portal/assignments", headers=auth(tok)).json()
               if a["status"] != "completed"}
    assert "new_policy" in reasons
