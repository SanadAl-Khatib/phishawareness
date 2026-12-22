"""A campaign linked to another GoPhish number at the same moment as a sync or a webhook of the old one (the
final security review, py-7; design call N3783), shared by the SQLite tests (test_relink_races.py) and
test_postgres.py.

A link moved in Manage, or by the link route, blanks the recipients' rids: beacons from the old landing pages
must stop landing on the campaign. It took no lock. A sync that had found the campaign by its old number wrote
the old rids and events onto it after the edit's commit, and so did a webhook that had looked it up - on
SQLite too. Two requests that wrote several recipients in different orders could also deadlock on Postgres,
one of them a 500.

The edit takes the organisation's lock, which the sync holds for each campaign, and then the campaign's row,
which a webhook holds from its question "is this number still yours?" to its commit. One of the two is paused
as in campaign_delete_race_cases.py; each case makes its own organisation."""
from __future__ import annotations

import app.db.base as base
from app.db import models as m
from app.tests.campaign_delete_race_cases import _after, _audited, _client, at_once
from app.tests.gophish_race_cases import STORE, Told
from app.tests.local_runs import signed_in

NEW = "9001"
HOW = ("Manage's edit", "the link route")


def _relink(told: Told, how: str, ref: str = NEW):
    """The two ways to give the campaign another number, to be called: the answer's status code."""
    auth, _ = signed_in(told.tid, "operator")
    of = f"/api/v1/tenants/{told.tid}"

    def ask():
        if how == HOW[0]:
            return _client().patch(f"{of}/manage/campaigns/{told.cid}", headers=auth,
                                   json={"external_ref": ref}).status_code
        return _client().post(f"{of}/campaigns/{told.cid}/link", headers=auth,
                              json={"external_ref": ref}).status_code
    return ask


def _expect_said(got, want, of) -> None:
    assert got == want, f"{of}: got {got!r}, not {want!r}"


def _left(told: Told) -> tuple:
    """The campaign's number and its recipients' rids."""
    with base.SessionLocal() as s:
        return (s.query(m.Campaign.external_ref).filter_by(id=told.cid).scalar(),
                [rid for (rid,) in s.query(m.CampaignTarget.gophish_rid).filter_by(campaign_id=told.cid)])


def a_link_moved_during_a_sync_waits_for_it_and_leaves_no_old_rid():
    """The sync is about to store the campaign's event: the edit waits for its commit, and blanks what it
    wrote."""
    for how in HOW:
        for known in (True, False):
            told = Told(known=known)
            with told.listed():
                answers = at_once(told.sync, _relink(told, how), STORE)
            _expect_said((answers, _left(told)), (((1, 0), 200), (NEW, [None])), how)


def a_link_moved_before_a_webhooks_store_makes_it_ignored():
    """The webhook has looked its campaign up when the edit comes, and ends before the webhook stores: the
    event is another campaign's now - a plain 200, nothing of it stored, no rid put back."""
    for how in HOW:
        for known in (True, False):
            told = Told(known=known)
            relink, said = _relink(told, how), []
            with _after("SELECT campaigns.", lambda relink=relink, said=said: said.append(relink())) as done:
                answer = told.deliver()
            assert done
            _expect_said((said, answer, _left(told), told.stored()),
                         ([200], (200, "ignored"), (NEW, [None] if known else []), ([], 0)), how)


def a_link_moved_during_a_webhooks_store_waits_for_it_and_leaves_no_old_rid():
    """The webhook is about to store: the edit waits for its commit, then blanks the rid. The first event of
    a person makes their recipient's row, which an edit that did not wait could not see, and so not blank.
    Before that first write SQLite holds nothing: there the edit goes first, and the event is another
    campaign's."""
    for how in HOW:
        for known, statement in ((False, "INSERT INTO campaign_targets"), (False, STORE), (True, STORE)):
            told = Told(known=known)
            answers = at_once(told.deliver, _relink(told, how), statement)
            edit_first = statement != STORE and base.engine.dialect.name == "sqlite"
            _expect_said((answers, _left(told)), (
                ((200, "ignored" if edit_first else "recorded"), 200),
                (NEW, [] if edit_first else [None])), (how, statement))


def a_webhook_during_the_edit_waits_for_it_and_is_ignored():
    """The other way round: the edit has blanked the rids and is not committed yet."""
    for how in HOW:
        for known in (True, False):
            told = Told(known=known)
            answers = at_once(_relink(told, how), told.deliver, "UPDATE campaign_targets", _after)
            _expect_said((answers, _left(told), told.stored()),
                         ((200, (200, "ignored")), (NEW, [None] if known else []), ([], 0)), how)


def two_edits_at_once_leave_the_later_ones_number():
    for how in HOW:
        told = Told()
        answers = at_once(_relink(told, how, "9001"), _relink(told, how, "9002"), "UPDATE campaign_targets",
                          _after)
        _expect_said((answers, _left(told)), ((200, 200), ("9002", [None])), how)
        assert _audited(told, "update_campaign") + _audited(told, "link_gophish") == 2


CASES = [a_link_moved_during_a_sync_waits_for_it_and_leaves_no_old_rid,
         a_link_moved_before_a_webhooks_store_makes_it_ignored,
         a_link_moved_during_a_webhooks_store_waits_for_it_and_leaves_no_old_rid,
         a_webhook_during_the_edit_waits_for_it_and_is_ignored, two_edits_at_once_leave_the_later_ones_number]
