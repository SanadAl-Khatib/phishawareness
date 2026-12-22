"""Phase 9c, D-b (the fifth adversarial check's rd-4; audit M4): one GoPhish event told twice at the same
moment - two deliveries of a webhook, or a delivery and the sync of the same timeline - is stored once. The
webhook holds the recipient's target row (recipients.hold_target) and the sync its campaign's targets
before the question that decides; a repeat delivery alone writes nothing. Two real connections on the
test's own SQLite file (fresh_db); test_postgres.py runs the same cases on Postgres (gophish_race_cases).

And a recipient gone between the look-up and the hold - the campaign deleted in Manage meanwhile - stores
nothing: the hold finds no row (design call N3521)."""
import pytest
from sqlalchemy.exc import IntegrityError

import app.db.base as base
from app.db import models as m
from app.integrations import gophish_webhook
from app.tests import gophish_race_cases as cases


@pytest.mark.usefixtures("fresh_db")        # a database FILE: two connections see each other's commits
@pytest.mark.parametrize("case", cases.CASES, ids=lambda case: case.__name__)
def test_one_gophish_event_told_twice_is_stored_once(case):
    case()


def test_a_campaign_deleted_between_the_look_up_and_the_hold_stores_nothing(fresh_db):
    """The delivery found its campaign and its recipient; the campaign is deleted, committed, right before the
    delivery holds the recipient: no row to hold, so no event of a deleted campaign - a plain 200 that says it
    was not taken (GoPhish is not asked to send it again), no audit row, no 500."""
    t = cases.Told()

    def deleted():
        with base.SessionLocal() as s:
            s.delete(s.get(m.Campaign, t.cid))
            s.commit()
    with cases._before("UPDATE campaign_targets", deleted) as done:
        assert t.deliver() == (200, "ignored")
    assert done
    assert t.stored() == ([], 0)


def test_a_database_error_with_the_campaign_and_the_person_still_there_is_no_ignored(fresh_db, monkeypatch):
    """Only a campaign or a person that is gone makes a refused write a plain 200: any other is the server's
    fault, raised as before - never told to GoPhish as an event taken care of."""
    t = cases.Told()

    def refused(*_args):
        raise IntegrityError("INSERT", {}, Exception("another rule"))
    monkeypatch.setattr(gophish_webhook, "upsert_recipient", refused)
    code, text = t.deliver()
    assert (code, "ignored" in text) == (500, False)
    assert t.stored() == ([], 0)
