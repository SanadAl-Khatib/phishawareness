"""Phase 9c, H-b (the final review's CC-1): the events API's `event_metadata` and names of credentials.

"Nothing a target types is kept" - an event's metadata says where it came from. A name that is or holds one of
the 13 words of schemas._FORBIDDEN_KEYS was refused only at the top level and only when it was the whole name:
`{"form": {"password": ...}}` and `{"user_password": ...}` were stored. Now every name is looked at, in
objects and lists at every depth - down to a bound of depth and size, past which the event is refused too:
what is not read cannot be passed. The answer is the 422 it was; it says the word, and never what was sent.
A name has a bound of its own, before anything is worked out of it (chat 73's last check, sec-1; N3667): each
is put in NFKC first, whose time grows with the square of a name of mixed combining marks - one of 300 KB
kept the whole API from answering for 9 s.

What really sends metadata is not refused (SENT, below). Our own writers - the beacon, the landing route, the
demo inbox and a run's send, GoPhish's webhook and its sync - store theirs without this check, so theirs are
the names it must let pass; the demo seed and the generated sample data store none; the integrations the guide
describes (docs/GoPhish_Integration.md, section 6: the download and chatbot surfaces) are shown sending none.

What a value says under an innocent name cannot be known, and is not tried."""
import json
import unicodedata

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import app.db.base as base
from app.api import schemas
from app.db import models as m
from app.main import app
from app.tests.local_runs import organisation, person, signed_in

TYPED = "hunter2-typed"

# the metadata each of our writers stores, name for name (recipients.record_landing_events, sim_runs' send,
# gophish_webhook._store, gophish_sync.sync_tenant)
SENT = [{"source": "beacon"}, {"source": "landing"}, {"source": "inbox"}, {"source": "simulation"},
        {"source": "gophish", "gophish_rid": "AbC123x", "gophish_event": "Clicked Link"},
        {"source": "gophish", "ingest": "sync", "gophish_campaign": "42", "gophish_event": "Submitted Data"}]
# what a surface of a customer's own may well say, whose names only look like one of the words
INNOCENT = [{}, {"source": "chatbot", "turn": 3, "typing": True},
            {"shipping": 1, "spinner": "on", "mapping": {}},
            {"passed": True, "passenger": 1, "passport_page": 2, "compass": "N", "bypassed": False},
            {"prompt_tokens": 120, "tokenizer": "x"}, {"cardinal": 1, "postcard": 1, "discarded": 2},
            {"secretary": "yes"}, {"footprint": 1, "hotpatch": 2}, {"notes": ["a password was asked for"]},
            {"pages": [{"name": "sign-in", "seconds": 3}, {"name": "done"}],
             "browser": {"os": {"name": "x"}}}]


@pytest.fixture
def client(fresh_db):
    return TestClient(app)


@pytest.fixture
def acme(client):
    """(the organisation's id, an operator's header, a campaign of no local run, a person)."""
    tid = organisation("Acme")
    with base.SessionLocal() as s:
        camp = m.Campaign(tenant_id=tid, name="Autumn", tier=1, status=m.CampaignStatus.running,
                          attack_vector=m.AttackVector.credential_harvest)
        s.add(camp)
        s.commit()
        return tid, signed_in(tid, "operator")[0], camp.id, person(tid)


def _post(client, acme, *metadata):
    tid, auth, cid, eid = acme
    return client.post(f"/api/v1/tenants/{tid}/events", headers=auth, json={"events": [
        {"campaign_id": cid, "employee_id": eid, "event_type": "submitted", "event_metadata": x}
        for x in metadata]})


def _stored() -> list:
    with base.SessionLocal() as s:
        return [e.event_metadata for e in s.query(m.InteractionEvent)]


def _refused(client, acme, metadata, word=None) -> None:
    """422, with nothing stored of the batch - its good event neither - and nothing sent in the answer."""
    r = _post(client, acme, {"source": "chatbot"}, metadata)
    assert r.status_code == 422, r.text
    [error] = r.json()["detail"]
    assert error["loc"] == ["body", "events", 1, "event_metadata"]
    assert TYPED not in r.text and _stored() == []
    if word is not None:
        assert f"'{word}'" in error["msg"] and "never receives or stores secrets" in error["msg"]


# --- what is really sent passes, as it is -------------------------------------------------------------------
def test_what_our_writers_and_a_surface_send_is_stored_as_it_came(client, acme):
    r = _post(client, acme, *SENT, *INNOCENT, None)
    assert (r.status_code, r.json()["ingested"]) == (200, len(SENT) + len(INNOCENT) + 1), r.text
    assert sorted(json.dumps(x, sort_keys=True) for x in _stored()) == sorted(
        json.dumps(x, sort_keys=True) for x in [*SENT, *INNOCENT, None])


# --- a credential's name is refused, wherever it stands and whatever stands beside it -----------------------
@pytest.mark.parametrize("word", sorted(schemas._FORBIDDEN_KEYS))
def test_each_word_is_refused_alone_and_held_by_a_name(client, acme, word):
    for name in (word, word.upper(), f" {word} ", f"user_{word}", f"{word}-typed", f"login.{word}.1",
                 f"{word}1"):
        _refused(client, acme, {name: TYPED}, word)


@pytest.mark.parametrize("name, word", [
    ("user_password", "password"), ("login-pwd", "pwd"), ("userPassword", "password"),
    ("USER PASSWORD", "password"), ("userpassword", "password"), ("passwords", "password"),
    ("passwordHash", "password"), ("oldpasswd2", "passwd"), ("clientsecrets", "secret"),
    ("loginpwd", "pwd"), ("usercredentials", "credential"), ("accessToken", "token"), ("APIToken", "token"),
    ("smsOTP", "otp"), ("oTp", "otp"), ("user_tOKEN", "token"), ("cardNumber", "card"),
    ("mfaCode", "mfa_code"), ("the MFA code", "mfa_code"),
    ("token_count", "token"), ("card_id", "card"),      # harmless, and refused too: the documents say so
    ("client_secret", "secret"), ("\uff50\uff41\uff53\uff53\uff57\uff4f\uff52\uff44", "password")])
def test_a_name_that_holds_a_word_is_refused_however_it_is_written(client, acme, name, word):
    _refused(client, acme, {"source": "chatbot", name: TYPED}, word)


@pytest.mark.parametrize("metadata", [
    {"form": {"password": TYPED}}, {"form": {"fields": {"login": {"user_password": TYPED}}}},
    {"fields": [{"name": "email"}, {"password": TYPED}]}, {"rows": [[1, [{"pwd": TYPED}]]]},
    {"password": {"value": TYPED}}, {"form": {"password": None}}],
    ids=["in an object", "four levels down", "in a list", "in a list of lists", "an object of its own",
         "with no value"])
def test_a_name_at_any_depth_is_refused(client, acme, metadata):
    _refused(client, acme, metadata)


# --- a field that is none of the event's own ----------------------------------------------------------------
@pytest.mark.parametrize("name", ["password", "user_password", "metadata"])
def test_a_field_beside_the_events_own_is_dropped_and_the_answer_does_not_say_so(client, acme, name):
    """As SECURITY.md's section 2, the README and the guide say since the last check (critic-3): on the event
    and beside the list of events it is never stored, and the answer is the 200 it would be without it."""
    tid, auth, cid, eid = acme
    ev = {"campaign_id": cid, "employee_id": eid, "event_type": "submitted"}
    for body in ({"events": [{**ev, name: TYPED}]}, {"events": [ev], name: TYPED}):
        r = client.post(f"/api/v1/tenants/{tid}/events", headers=auth, json=body)
        assert (r.status_code, r.json()["ingested"]) == (200, 1) and TYPED not in r.text
    assert _stored() == [None, None] and _kept_nowhere()


@pytest.mark.parametrize("column, status", [("password", 400), (" Token ", 400), ("user_password", 200)])
def test_a_csv_column_is_refused_when_it_is_such_a_word_and_dropped_when_it_holds_one(client, acme, column,
                                                                                      status):
    tid, auth, cid, eid = acme
    file = f"campaign_id,employee_id,event_type,{column}\n{cid},{eid},submitted,{TYPED}\n"
    r = client.post(f"/api/v1/tenants/{tid}/events/csv", headers=auth,
                    files={"file": ("e.csv", file, "text/csv")})
    assert r.status_code == status and TYPED not in r.text
    assert _stored() == ([] if status == 400 else [None]) and _kept_nowhere()


def _kept_nowhere() -> bool:
    """No event and no audit row holds what was typed."""
    with base.SessionLocal() as s:
        rows = [*s.query(m.InteractionEvent), *s.query(m.AuditLog)]
        return not any(TYPED in repr(vars(row)) for row in rows)


# --- the bounds ---------------------------------------------------------------------------------------------
def _nested(levels: int):
    """An object `levels` levels deep: {"a": {"a": ... 1}}."""
    x = 1
    for _ in range(levels):
        x = {"a": x}
    return x


def test_metadata_is_read_down_to_its_bounds_and_refused_past_them(client, acme):
    deepest, most = schemas.METADATA_LEVELS, schemas.METADATA_ITEMS
    fits = [_nested(deepest), {str(n): n for n in range(most)}, {"a": list(range(most - 1))}]
    assert _post(client, acme, *fits).status_code == 200
    with base.SessionLocal() as s:
        s.query(m.InteractionEvent).delete()
        s.commit()
    for past in (_nested(deepest + 1), {str(n): n for n in range(most + 1)}, {"a": list(range(most))},
                 {"a": [[{}] * 10] * most}):
        _refused(client, acme, past)


def test_a_name_is_read_up_to_its_bound_and_refused_past_it(client, acme):
    """100 characters as they were sent, whatever NFKC makes of them (U+FDFA is 18 in it) - at any depth. The
    answer says the bounds, never the name."""
    fits = [{"n" * 100: 1}, {"form": [{"n" * 100: 1}]}, {chr(0xFDFA) * 100: 1}]
    assert _post(client, acme, *fits).status_code == 200
    with base.SessionLocal() as s:
        s.query(m.InteractionEvent).delete()
        s.commit()
    for past in ({"n" * 101: TYPED}, {"form": [{"n" * 101: TYPED}]}, {"password" * 13: TYPED}):
        _refused(client, acme, past)
        said = _post(client, acme, past).json()["detail"][0]["msg"]
        assert "no name longer than 100 characters" in said and "nnn" not in said and "password" not in said


def test_a_long_name_is_refused_before_anything_is_made_of_it(client, acme, monkeypatch):
    """Of two combining marks in turn, on which NFKC is quadratic. Told by what is put in NFKC, not by a clock
    (2,000 of them take no time either way): the good event's name is, this one never."""
    put, nfkc = [], unicodedata.normalize
    monkeypatch.setattr(schemas.unicodedata, "normalize",
                        lambda form, text: put.append(text) or nfkc(form, text))
    _refused(client, acme, {(chr(0x301) + chr(0x327)) * 1000: TYPED})
    assert "source" in put and max(map(len, put)) <= 100


def test_a_very_deep_one_is_refused_and_costs_no_stack():
    """50,000 levels: read a level at a time, never by a call in a call."""
    with pytest.raises(ValidationError) as refused:
        schemas.EventIn(campaign_id="c", employee_id="e", event_type="submitted",
                        event_metadata=_nested(50_000))
    assert [e["loc"] for e in refused.value.errors(include_input=False, include_context=False)] == [
        ("event_metadata",)]
