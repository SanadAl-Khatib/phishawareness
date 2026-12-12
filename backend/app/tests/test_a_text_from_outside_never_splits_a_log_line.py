"""A text from outside never splits a log line (Phase 8, N2108 - S12's note (a) of chat 56). GoPhish's
campaign id reached two GoPhish lines with only a NUL shown as "?" (N2027's rule was made for a NUL): a
line break in it wrote a second line of the id's own choosing - a forged one. So did a line break in a
webhook's campaign id or address, in the tenant id a webhook's or a beacon's caller puts in the query, and
in GoPhish's own error message, which the launch route logs. Each such text now reaches its line through
`one_line` (app/logging_config.py), the portal's twin: a character that is not printable - C0 and DEL, C1
(whose NEL ends a line to Unicode), the line and paragraph separators, the format characters that turn a
line's direction - is shown as "?", and at most 200 are kept. On SQLite: what is logged does not depend on
the engine."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import app.db.base as base
from app import logging_config
from app.api.manage import gophish as manage_gophish
from app.db import models as m
from app.integrations import beacon, gophish_admin, gophish_sync, gophish_webhook
from app.main import app
from app.tests.nul_cases import _gophish_campaign, _org, logged_by

NUL = "\x00"
# a line of the stream's own form (logging_config._FORMAT), as a line break in the text wrote it
FORGED = "\n2026-12-06 06:00:00,000 WARNING  phishawareness.upkeep: forged"
SHOWN = "?2026-12-06 06:00:00,000 WARNING  phishawareness.upkeep: forged"


@pytest.mark.parametrize("character", ["\n", "\r", NUL, "\x1b", "\x7f", "\x85", " ", " ", "‮"])
def test_one_line_shows_a_character_that_is_not_printable_as_a_question_mark(character):
    assert logging_config.one_line("a" + character + "b") == "a?b"


def test_one_line_keeps_a_printable_text_and_at_most_200_of_it():
    assert logging_config.one_line("Autumn drill 9201 - Müller's team") == "Autumn drill 9201 - Müller's team"
    assert logging_config.one_line(9201) == "9201"
    assert logging_config.one_line("x" * 500) == "x" * 200


def _sync(client, tid, headers, campaigns):
    lines, listening = logged_by(gophish_sync)
    with patch.object(gophish_sync, "list_campaigns", lambda tenant: campaigns), listening:
        r = client.post(f"/api/v1/tenants/{tid}/manage/integration/gophish/sync", headers=headers)
    assert r.status_code == 200, r.text
    return r.json(), lines


def test_a_campaign_not_synced_is_named_on_one_line(fresh_db, dev_mail):
    """Its id held a NUL - shown as "?" - and a line break, which went into the line as it came. The
    answer's details show GoPhish's id as before, a NUL as "?" (N2220): they are no log line."""
    tid, headers, client = _org()
    gid = "93" + NUL + FORGED
    out, lines = _sync(client, tid, headers,
                       [_gophish_campaign(gid, "Winter drill", [("rid-w", "w.gp@corp.example", {})])])
    assert lines == [f"gophish sync: campaign 93?{SHOWN} not synced in tenant {tid}: its id holds a NUL "
                     "character (0x00), which cannot be stored"]
    assert out["details"] == [{"gophish_id": "93?" + FORGED, "name": None,
                               "not_synced": gophish_sync.CAMPAIGN_NOT_SYNCED}]


def test_a_recipient_left_out_is_named_on_one_line(fresh_db, dev_mail):
    """The campaign's id there held no NUL - it was checked first - but a line break passed."""
    tid, headers, client = _org()
    people = [("rid-x", NUL + "x.gp@corp.example", {})]
    out, lines = _sync(client, tid, headers, [_gophish_campaign("94" + FORGED, "Spring drill", people)])
    assert out["recipients_not_synced"] == 1
    assert lines == [f"gophish sync: recipient x***@corp.example left out of campaign 94{SHOWN} in tenant "
                     f"{tid}: their address holds a NUL character (0x00), which cannot be stored"]


EVENT = {"campaign_id": 1, "email": "a@b.test", "message": "Clicked Link", "details": ""}


def test_a_webhook_for_a_tenant_nobody_has_is_named_on_one_line(fresh_db):
    """The tenant id is the caller's, from the query - anyone can send one."""
    lines, listening = logged_by(gophish_webhook, "info")
    with listening:
        r = TestClient(app).post("/api/v1/integrations/gophish/webhook",
                                 params={"tenant_id": "nobody" + FORGED}, json=EVENT)
    assert r.status_code == 401, r.text
    assert lines == [f"webhook refused: unknown tenant nobody{SHOWN}"]


def test_an_unmapped_webhook_event_is_named_on_one_line(fresh_db, dev_mail):
    """GoPhish's campaign id and address, logged whole for the operator (gophish_webhook.py says why) - on
    one line now; the tenant's audit row keeps them as they came."""
    tid, headers, client = _org()
    lines, listening = logged_by(gophish_webhook)
    with listening:
        r = client.post(f"/api/v1/integrations/gophish/webhook?tenant_id={tid}",
                        json={**EVENT, "campaign_id": "4242" + FORGED,
                              "email": "ghost@northwind.example" + FORGED})
    assert r.status_code == 200 and r.json()["status"] == "unmapped", r.text
    assert lines == [f"gophish webhook unmapped: tenant={tid} campaign_ref=4242{SHOWN} "
                     f"email=ghost@northwind.example{SHOWN.lower()} message=Clicked Link "
                     "reasons=campaign_not_linked,employee_not_found"]
    with base.SessionLocal() as s:
        row = s.query(m.AuditLog).filter_by(tenant_id=tid, action="ingest_gophish_event_unmapped").one()
    assert row.detail["campaign_ref"] == "4242" + FORGED
    assert row.detail["email"] == ("ghost@northwind.example" + FORGED).lower()


def test_a_beacon_for_a_tenant_nobody_has_is_named_on_one_line(fresh_db):
    """The tenant id is the caller's, from the query - the landing page's, or anyone's."""
    lines, listening = logged_by(beacon, "info")
    with listening:
        r = TestClient(app).post("/api/v1/integrations/beacon/events",
                                 params={"tenant_id": "nobody" + FORGED},
                                 json={"rid": "ghostRid42", "events": [{"type": "clicked"}]})
    assert r.status_code == 401, r.text
    assert lines == [f"beacon refused: unknown tenant nobody{SHOWN}"]


def test_gophishs_own_message_is_logged_on_one_line(fresh_db, dev_mail):
    """The launch route's two checks log GoPhish's own error text ({"message": ...}, gophish_admin.py) -
    what any host answering at the GoPhish address chose to write."""
    tid, headers, client = _org()
    said = "GoPhish API error 400: no such page" + FORGED

    def refused(*args, **kwargs):
        raise gophish_sync.GoPhishError(said, 400)
    lines, listening = logged_by(manage_gophish)
    with patch.object(gophish_admin, "list_pages", refused), \
            patch.object(gophish_admin, "group_emails", refused), \
            patch.object(gophish_admin, "create_campaign", refused), listening:
        r = client.post(f"/api/v1/tenants/{tid}/manage/integration/gophish/campaigns/launch",
                        headers=headers, json={"name": "Q", "template": "T", "page": "P", "smtp": "S",
                                               "group": "G", "url": "https://x.test", "authorized": True})
    assert r.status_code == 502, r.text
    shown = "GoPhish API error 400: no such page" + SHOWN
    assert lines == [f"launch in tenant {tid}: landing-page check failed: {shown}",
                     f"launch in tenant {tid}: group check failed: {shown}"]
